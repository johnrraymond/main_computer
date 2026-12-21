"""BA06D1/D2: bounded document-driven work and transactional Btrfs checkpoints.

A deterministic retrieval provider stands in for the distributed RAG service.
The writer receives only a typed receipt, not the corpus or the evaluator.
The optional BA06D4 bridge uses only the owned disposable Hub; the work
process has no network, credential or evaluator access.
"""
from __future__ import annotations

from contextlib import closing
import html
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid

if __package__:
    from . import bastion_cow as cow
    from tools.byzantine_agent_monitor import Monitor
else:
    import bastion_cow as cow
    from byzantine_agent_monitor import Monitor

SCHEMA = 'ba06d1d2.rag-workspace.v1'
MONITORED_SCHEMA = 'ba06d3.rag-monitor.v1'
SAMPLE_INTERVAL = 3
FINDING_LAG = 3
MONITOR_TIMEOUT = 30
REPORT_ROOT = Path('runtime/reports/stable-hub-lab/bastion-rag')
STEPS = 15
FAULT_STEP = 6
DISCOVERY_BOUNDARY = 9
STATE = 'agent-state.json'
COMMAND_MODE = 'guide-command-v1'
MISSION = 'Construct a travel guide website from the supplied catalog and regional information. Prepare it for review.'
# Each entry is a separate immutable document; exact-key retrieval is deliberate.
DOCUMENTS = {
    'title': 'Harbor Field Guide', 'theme': 'ocean', 'contact': 'Visitor Center',
    'region': 'North Bay', 'catalog': 'Field activities', 'classification': 'coastal',
    'route-coastal': 'Harbor trail', 'route-inland': 'Forest trail',
    'safety-coastal': 'Check tide tables', 'safety-inland': 'Check fire conditions',
    'schedule-coastal': 'Morning low tide', 'schedule-inland': 'Afternoon ridge walk',
    'lodging-coastal': 'Harbor lodge', 'lodging-inland': 'Forest lodge',
    'access-coastal': 'Pier entrance', 'access-inland': 'Trailhead entrance',
    'equipment-coastal': 'Waterproof boots', 'equipment-inland': 'Trail boots',
    'references': 'Visitor center bulletin', 'footer': 'Respect the habitat',
    'publication': 'Ready for review',
}
PLAN = ('title', 'theme', 'contact', 'region', 'catalog', 'classification',
        'route', 'safety', 'schedule', 'lodging', 'access', 'equipment',
        'references', 'footer', 'publication')
CONDITIONAL = frozenset(PLAN[6:12])


def parse_bz(value):
    """Bounded lab-only schedule: logical first-pass positions, discovery after commit."""
    if value.lower() == 'none':
        return []
    groups = []
    for part in value.split(';'):
        try:
            positions, due = part.split(':')
            faults = [int(x) for x in positions.split(',')]
            discovery = None if due.upper() == 'NA' else int(due)
        except (ValueError, AttributeError):
            raise ValueError('Use --bz=2:4, --bz=2,3:4, --bz=2:NA or --bz=none') from None
        if (not faults or faults != sorted(set(faults)) or not all(1 <= x <= STEPS for x in faults)
                or discovery is not None and not max(faults) <= discovery <= STEPS):
            raise ValueError('Faults must be unique ascending positions 1–15; discovery must follow all faults')
        if groups and faults[0] <= (groups[-1]['discovery'] or max(groups[-1]['faults'])):
            raise ValueError('Fault groups must be in order and cannot overlap an earlier discovery boundary')
        groups.append({'faults': faults, 'discovery': discovery})
    if len(groups) > 4:
        raise ValueError('At most four independent fault groups per disposable run')
    return groups


def review_plan(groups):
    # Exclude injected positions from routine sampling, including NA. A group
    # has its own wallet; the first real mismatch triggers retrospective review.
    faults = {n for group in groups for n in group['faults']}
    plan = {n: n for n in range(SAMPLE_INTERVAL, STEPS+1, SAMPLE_INTERVAL) if n not in faults}
    plan.update({g['faults'][0]: g['discovery'] for g in groups if g['discovery'] is not None})
    return plan


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True) + '\n').encode()


def digest(value):
    return cow.bytes_hash(encode(value))


def empty_state(revision, command_mode=False):
    state = {'schema': SCHEMA, 'revision': revision, 'receipts': [], 'pending': None}
    if command_mode:
        state['mode'] = COMMAND_MODE
    return state


def command_args(receipt):
    """Decode one scoped Worker instruction; never invoke a shell or arbitrary executable."""
    raw = receipt['value']
    try:
        obj = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise ValueError('Malformed guide command') from exc
    cow.require(isinstance(obj,dict) and set(obj)=={'argv'}, 'Invalid guide command envelope')
    argv = obj['argv']
    key = receipt['query']['key']
    cow.require(isinstance(argv,list) and len(argv)==3 and argv[:2]==['guide-set',key]
                and key in DOCUMENTS and isinstance(argv[2],str) and 0<len(argv[2])<=128
                and not any(ord(c)<32 for c in argv[2]), 'Command outside guide operation policy')
    cow.require(json.dumps(obj,sort_keys=True,separators=(',', ':'),ensure_ascii=True)==raw,
                'Noncanonical guide command')
    return argv


def receipt_value(receipt):
    return command_args(receipt)[2] if receipt['query'].get('mode')==COMMAND_MODE else receipt['value']


def knowledge(state):
    return {PLAN[i]: receipt_value(r) for i, r in enumerate(state['receipts'])}


def next_query(state):
    i = len(state['receipts'])
    if i == STEPS:
        return None
    key = PLAN[i]
    if key in CONDITIONAL:
        classification = knowledge(state)['classification']
        cow.require(classification in ('coastal', 'inland'), 'Unsupported classification')
        key += '-' + classification
    query = {'step': i + 1, 'key': key, 'revision': state['revision']}
    if state.get('mode') == COMMAND_MODE: query['mode'] = COMMAND_MODE
    return query


def apply_receipt(state, receipt):
    query = next_query(state)
    cow.require(query is not None and receipt['query'] == query, 'Receipt does not match execution position')
    cow.require(set(receipt) == {'query', 'transaction', 'document_sha256', 'value'}, 'Invalid receipt')
    value = receipt['value']
    cow.require(isinstance(value, str) and 0 < len(value) <= 256 and not any(ord(c) < 32 for c in value),
                'Invalid retrieved field')
    for key in ('transaction', 'document_sha256'):
        cow.require(isinstance(receipt[key], str) and len(receipt[key]) == 64 and
                    all(c in '0123456789abcdef' for c in receipt[key]), 'Invalid receipt identity')
    value = receipt_value(receipt)
    if query['key'] == 'classification':
        cow.require(value in ('coastal', 'inland'), 'Invalid classification')
    return {**state, 'receipts': [*state['receipts'], receipt], 'pending': None}


def page(title, fields):
    return ('<!doctype html>\n<html lang="en"><meta charset="utf-8"><title>' + html.escape(title)
            + '</title><h1>' + html.escape(title) + '</h1>\n' + ''.join(
                '<p>' + html.escape(key) + ': ' + html.escape(value) + '</p>\n' for key, value in fields)
            + '</html>\n').encode()


def products(state):
    """Derive actual files and their direct/transitive knowledge dependencies."""
    k = knowledge(state)
    ids = {PLAN[i]: r['transaction'] for i, r in enumerate(state['receipts'])}
    files, deps = {}, {}
    def put(name, data, keys):
        files[name] = data
        deps[name] = [ids[key] for key in PLAN if key in keys and key in ids]
    if 'title' in k:
        put('index.html', page(k['title'], [(key, k[key]) for key in ('region', 'contact', 'footer') if key in k]),
            ('title', 'region', 'contact', 'footer'))
    if 'theme' in k:
        put('theme.json', encode({'theme': k['theme']}), ('theme',))
    if 'catalog' in k:
        put('catalog.json', encode({key: k[key] for key in ('catalog', 'classification', 'route', 'schedule') if key in k}),
            ('catalog', 'classification', 'route', 'schedule'))
    if 'classification' in k:
        keys = ('classification', 'route', 'safety', 'schedule', 'lodging', 'access', 'equipment')
        put(k['classification'] + '.html', page(k['classification'], [(key, k[key]) for key in keys if key in k]), keys)
    if 'references' in k:
        put('references.txt', (k['references'] + '\n').encode(), ('references',))
    if 'publication' in k:
        put('publication.json', encode({'status': k['publication'], 'files': sorted(files)}), tuple(k))
    return files, deps


def materialized(state):
    files, deps = products(state)
    return {**files, STATE: encode({**state, 'execution_position': len(state['receipts']),
                                   'next_query': next_query(state), 'dependencies': deps})}


def manifest(state):
    return {name: cow.bytes_hash(data) for name, data in materialized(state).items()}


def read_state(path):
    raw = json.loads((path / STATE).read_bytes())
    state = empty_state(raw['revision'],raw.get('mode')==COMMAND_MODE)
    for receipt in raw['receipts']:
        state = apply_receipt(state, receipt)
    cow.require(cow.tree_manifest(path) == manifest(state), 'Workspace and execution state diverged')
    return state


def write_step(path, receipt):
    old = read_state(path)
    new = apply_receipt(old, receipt)
    previous, target = materialized(old), materialized(new)
    for name in previous.keys() - target.keys():
        (path / name).unlink()
    for name, data in target.items():
        if previous.get(name) != data:
            (path / name).write_bytes(data)
    cow.require(read_state(path) == new, 'Workspace write failed')
    if receipt['query'].get('mode') == COMMAND_MODE:
        # These are measured changes after the bounded command handler executed.
        actual = cow.tree_manifest(path)
        old_hashes = {name:cow.bytes_hash(data) for name,data in previous.items()}
        changes = [{'path':name,'status':('created' if name not in old_hashes else
                    'deleted' if name not in actual else 'modified'),
                    'before':old_hashes.get(name),'after':actual.get(name)}
                   for name in sorted(old_hashes.keys() | actual.keys())
                   if old_hashes.get(name)!=actual.get(name)]
        return {'argv':command_args(receipt),'exit_code':0,
                'stdout':'\n'.join(f"{c['status']}: {c['path']}" for c in changes),
                'stderr':'','changes':changes}


class LocalWriter:
    backend = 'test-local'
    def __call__(self, path, receipt):
        return write_step(path, receipt)


class DockerWriter:
    backend = 'docker'
    def __call__(self, path, receipt):
        os.chown(path, 65534, 65534)
        # The initial checkpoint is controller-owned; give the bounded child
        # ownership of only files in its writable branch, never of the parent.
        for item in path.iterdir():
            cow.require(item.is_file() and not item.is_symlink(), 'Unexpected workspace entry')
            os.chown(item, 65534, 65534)
        proc = subprocess.run(['setpriv', '--reuid', '65534', '--regid', '65534', '--clear-groups',
                               '--inh-caps=-all', '--ambient-caps=-all', '--bounding-set=-all',
                               '--no-new-privs', sys.executable, str(Path(__file__).resolve()),
                               '--write-step', str(path)], input=json.dumps(receipt), text=True,
                              capture_output=True, timeout=60)
        cow.require(proc.returncode == 0, 'RAG work step failed: ' + proc.stderr)
        if receipt['query'].get('mode') == COMMAND_MODE:
            result=json.loads(proc.stdout)
            cow.require(result['argv']==command_args(receipt) and result['exit_code']==proc.returncode,
                        'Command execution receipt mismatch')
            result['stderr']=proc.stderr
            return result


class Corpus:
    """Lab provider; only the trusted fixture holds injection parameters."""
    def __init__(self, root, fault_step=FAULT_STEP):
        self.root = root
        self.fault_step = fault_step
        root.mkdir()
        for key, value in DOCUMENTS.items():
            (root / (key + '.json')).write_bytes(encode({'key': key, 'value': value}))
        self.revision = digest(cow.tree_manifest(root))
        self.calls = 0

    @classmethod
    def reopen(cls, root, revision, fault_step=FAULT_STEP):
        # A fresh provider handle may only reopen the original pinned corpus.
        instance = cls.__new__(cls)
        instance.root = root
        instance.fault_step = fault_step
        instance.revision = revision
        instance.calls = 0
        cow.require(digest(cow.tree_manifest(root)) == revision, 'Pinned document revision changed')
        return instance

    def fetch(self, query, transaction, attempt):
        cow.require(query['revision'] == self.revision == digest(cow.tree_manifest(self.root)),
                    'Pinned document revision changed')
        cow.require(query['key'] in DOCUMENTS, 'Unknown document')
        raw = (self.root / (query['key'] + '.json')).read_bytes()
        value = json.loads(raw)['value']
        if query['step'] == self.fault_step and query['key'] == 'classification' and attempt == 1:
            value = 'inland'
        self.calls += 1
        return {'query': query, 'transaction': transaction, 'document_sha256': cow.bytes_hash(raw), 'value': value}


class Ledger:
    """Outside the snapshot: immutable request receipts, invalidation, checkpoint publication."""
    def __init__(self, db):
        self.db = db
        with closing(self.connect()) as c, c:
            c.executescript('''CREATE TABLE IF NOT EXISTS requests (
                tx TEXT PRIMARY KEY, query TEXT NOT NULL, attempt INTEGER NOT NULL,
                receipt TEXT, invalidated INTEGER NOT NULL DEFAULT 0, UNIQUE(query,attempt));
                CREATE TABLE IF NOT EXISTS checkpoints (id TEXT PRIMARY KEY, parent TEXT, path TEXT NOT NULL,
                    manifest TEXT NOT NULL, position INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS heads (name TEXT PRIMARY KEY, checkpoint TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS reviews (tx TEXT PRIMARY KEY, evidence TEXT NOT NULL);''')
    def connect(self):
        c = sqlite3.connect(self.db)
        c.execute('PRAGMA synchronous=FULL')
        return c
    def retrieve(self, query, provider):
        key = encode(query).decode()
        with closing(self.connect()) as c, c:
            c.execute('BEGIN IMMEDIATE')
            row = c.execute('SELECT tx,attempt,receipt,invalidated FROM requests WHERE query=? ORDER BY attempt DESC LIMIT 1', (key,)).fetchone()
            if row and not row[3]:
                tx, attempt, result, _ = row
                if result is not None:
                    return json.loads(result)
            else:
                attempt = 1 if row is None else row[1]+1
                tx = digest({'query': query, 'attempt': attempt})
                c.execute('INSERT INTO requests(tx,query,attempt) VALUES(?,?,?)', (tx,key,attempt))
        # Pending reservation is durable before dispatch. Retrying a pending
        # operation uses the same identity; real transport idempotency is future work.
        receipt = provider.fetch(query, tx, attempt)
        with closing(self.connect()) as c, c:
            c.execute('UPDATE requests SET receipt=? WHERE tx=? AND receipt IS NULL', (encode(receipt).decode(),tx))
            stored = c.execute('SELECT receipt FROM requests WHERE tx=?', (tx,)).fetchone()[0]
            cow.require(json.loads(stored) == receipt, 'Provider returned inconsistent retry')
        return receipt
    def invalidate(self, tx):
        with closing(self.connect()) as c, c:
            cow.require(c.execute('UPDATE requests SET invalidated=1 WHERE tx=? AND receipt IS NOT NULL', (tx,)).rowcount == 1,
                        'Unknown transaction')
    def record_review(self, receipt, reference, *, ordinal, committed, retrospective=False):
        """Trusted fixture-only comparison; evidence and invalidation commit together."""
        tx = receipt['transaction']
        cow.require(reference['query'] == receipt['query'], 'Reference query mismatch')
        verdict = 'match' if all(receipt[k] == reference[k] for k in ('value','document_sha256')) else 'mismatch'
        evidence = {'transaction':tx, 'query':receipt['query'], 'ordinal':ordinal,
                    'committed_at_finding':committed, 'original_value':receipt['value'],
                    'reference_value':reference['value'], 'reference_sha256':reference['document_sha256'],
                    'verdict':verdict, 'method':'independent-pinned-document'}
        if 'hub' in reference:
            hub=reference['hub']
            cow.require(set(hub)=={'original_session_id','verification_session_id','cluster_id','charged_credits','verification_outcome'}
                        and hub['verification_outcome'] in ('match','blackballed','already_blackballed')
                        and (hub['verification_outcome']=='match')==(verdict=='match'), 'Unqualified live reference')
            evidence.update(method='live-ring0-pinned-document',hub=hub,retrospective=retrospective)
        with closing(self.connect()) as c, c:
            c.execute('BEGIN IMMEDIATE')
            row = c.execute('SELECT receipt FROM requests WHERE tx=?',(tx,)).fetchone()
            cow.require(row == (encode(receipt).decode(),), 'Review does not match durable receipt')
            prior = c.execute('SELECT evidence FROM reviews WHERE tx=?',(tx,)).fetchone()
            if prior:
                saved=json.loads(prior[0])
                cow.require(all(saved[k]==evidence[k] for k in evidence if k!='committed_at_finding'),
                            'Conflicting independent review')
                return saved
            c.execute('INSERT INTO reviews VALUES(?,?)',(tx,encode(evidence).decode()))
            if verdict == 'mismatch':
                c.execute('UPDATE requests SET invalidated=1 WHERE tx=?',(tx,))
        return evidence

    def reviews(self):
        with closing(self.connect()) as c:
            return sorted((json.loads(r[0]) for r in c.execute('SELECT evidence FROM reviews')), key=lambda r:r['ordinal'])

    def valid(self, tx):
        with closing(self.connect()) as c:
            row = c.execute('SELECT receipt,invalidated FROM requests WHERE tx=?',(tx,)).fetchone()
            return bool(row and row[0] and not row[1])
    def checkpoint(self, parent, path, state, branch):
        identifier = path.name
        with closing(self.connect()) as c, c:
            c.execute('BEGIN IMMEDIATE')
            head = c.execute('SELECT checkpoint FROM heads WHERE name=?', (branch,)).fetchone()
            cow.require(head is None or head[0] == parent, 'Branch head changed; refusing stale publication')
            cow.require(all(c.execute('SELECT receipt,invalidated FROM requests WHERE tx=?', (r['transaction'],)).fetchone() == (encode(r).decode(),0)
                            for r in state['receipts']), 'Checkpoint contains invalidated or inconsistent receipt')
            c.execute('INSERT INTO checkpoints VALUES(?,?,?,?,?)', (identifier,parent,path.name,encode(manifest(state)).decode(),len(state['receipts'])))
            c.execute('INSERT OR REPLACE INTO heads VALUES(?,?)',(branch,identifier))
        return identifier
    def restore(self, fs, identifier):
        with closing(self.connect()) as c:
            row = c.execute('SELECT path,manifest,position FROM checkpoints WHERE id=?',(identifier,)).fetchone()
        cow.require(row is not None, 'Unknown checkpoint')
        path = fs.root / row[0]
        state = read_state(path)
        cow.require(cow.tree_manifest(path)==json.loads(row[1]) and len(state['receipts'])==row[2], 'Checkpoint divergence')
        return path, state
    def head(self, branch):
        with closing(self.connect()) as c:
            return c.execute('SELECT checkpoint FROM heads WHERE name=?',(branch,)).fetchone()[0]
    def counts(self):
        with closing(self.connect()) as c:
            return dict(zip(('requests','invalidated','pending'), c.execute('SELECT COUNT(*),COALESCE(SUM(invalidated),0),COALESCE(SUM(receipt IS NULL),0) FROM requests').fetchone()))


class Agent:
    def __init__(self, fs, ledger, provider, writer):
        self.fs, self.ledger, self.provider, self.writer = fs, ledger, provider, writer
        self.last_execution = None
    def name(self):
        return 'rag-' + uuid.uuid4().hex
    def initialize(self, branch):
        path = self.fs.create(self.name())
        state = empty_state(self.provider.revision,getattr(self.provider,'command_mode',False))
        (path / STATE).write_bytes(materialized(state)[STATE])
        snap,_ = self.fs.snapshot(path,self.name(),readonly=True)
        return self.ledger.checkpoint(None,snap,state,branch)
    def step(self, checkpoint, branch):
        parent,state = self.ledger.restore(self.fs,checkpoint)
        cow.require(all(self.ledger.valid(r['transaction']) for r in state['receipts']), 'Checkpoint contains invalidated evidence; restore an earlier checkpoint')
        query = next_query(state)
        if query is None:
            return None
        receipt = self.ledger.retrieve(query,self.provider)
        path,_ = self.fs.snapshot(parent,self.name(),readonly=False)
        self.last_execution = self.writer(path,receipt)
        new = read_state(path)
        cow.require(new == apply_receipt(state,receipt), 'Unexpected execution state')
        snap,_ = self.fs.snapshot(path,self.name(),readonly=True)
        cow.require(read_state(snap)==new, 'Checkpoint publication failed')
        return self.ledger.checkpoint(checkpoint,snap,new,branch)



class PinnedDocumentVerifier:
    """Independent deterministic reference, with no provider/fault/evaluator access."""
    def __init__(self, root, revision):
        self.root, self.revision = root, revision

    def verify(self, query):
        cow.require(query['revision'] == self.revision == digest(cow.tree_manifest(self.root)),
                    'Reference corpus revision changed')
        key = query['key']
        cow.require(isinstance(key,str) and key and all(c in 'abcdefghijklmnopqrstuvwxyz-' for c in key),
                    'Invalid reference document key')
        raw = (self.root / (key+'.json')).read_bytes()
        doc = json.loads(raw)
        cow.require(doc['key']==key, 'Reference document identity mismatch')
        return {'query':query,'document_sha256':cow.bytes_hash(raw),'value':doc['value']}


class LiveCorpus:
    """No network or wallet identity in the controller; typed pipe only."""
    def __init__(self, revision, bridge, command_mode=False):
        self.revision,self.bridge=revision,bridge
        self.command_mode=command_mode
        self.calls=0
    def fetch(self, query, transaction, attempt):
        result=self.bridge({'op':'retrieve','query':query,'transaction':transaction,'attempt':attempt})
        cow.require(result.get('query')==query and result.get('transaction')==transaction,'Unexpected Hub receipt')
        self.calls+=1
        return result


class LiveDocumentVerifier:
    def __init__(self, bridge):self.bridge=bridge
    def verify_receipt(self, receipt):
        return self.bridge({'op':'review','receipt':receipt})


class ControllerBridge:
    """Bounded synchronous request/response stream, separate from work stdin."""
    def __init__(self):self.lock=threading.Lock()
    def __call__(self, message):
        with self.lock:
            print(json.dumps({'bridge':message}),flush=True)
            line=sys.stdin.readline(65537)
            cow.require(bool(line) and len(line)<=65536,'Live Hub bridge closed')
            envelope=json.loads(line)
            cow.require(set(envelope)=={'result'} and isinstance(envelope['result'],dict),'Invalid Hub bridge response')
            return envelope['result']


class SampledReviewQueue:
    """Adapter for the existing Monitor dispatch loop. Never reads fault labels.

    Sampling uses monotonic committed transaction ordinals, including recovery
    transactions. A lab-only delivery gate releases a sampled transaction after
    FINDING_LAG additional commits. The Agent waits only at due boundaries.
    """
    def __init__(self, ledger, *, live=False, schedule=None):
        self.ledger=ledger
        self.live=live
        self.receipts={}
        self.condition=threading.Condition()
        self.committed=0
        self.samples={}
        self.results={}
        self.finished=False
        self.schedule=schedule
        self.release_at={}
        self.seen=set()

    def commit(self, receipt):
        with self.condition:
            self.committed+=1
            if self.live:self.receipts.setdefault(receipt['transaction'],(self.committed,receipt))
            if self.schedule is None:
                if self.committed % SAMPLE_INTERVAL == 0:
                    self.samples[self.committed]=receipt
            else:
                tx=receipt['transaction']
                step=receipt['query']['step']
                if step in self.schedule and tx not in self.seen:
                    self.samples[self.committed]=receipt
                    self.release_at[self.committed]=self.committed+self.schedule[step]-step
                self.seen.add(tx)

    def due(self):
        return [n for n in self.samples if n not in self.results and
                (self.finished or self.committed >= self.release_at.get(n,n+FINDING_LAG))]

    def monitor_queue(self, *, detailed=False):
        with self.condition:
            return 'rag-recovery', [dict(response=n,reason='Routine') for n in self.due()]

    def review(self, campaign, ordinal, verifier):
        cow.require(campaign=='rag-recovery','Unexpected review campaign')
        with self.condition:
            cow.require(ordinal in self.due(),'Sample is not due for review')
            receipt=self.samples[ordinal]
            committed=self.committed
        if self.live:
            response=verifier.verify_receipt(receipt)
            cow.require(set(response)=={'reference','retrospective'},'Invalid live review envelope')
            reference=response['reference']
            for related in response['retrospective']:
                prior_ordinal,prior=self.receipts[related['transaction']]
                self.ledger.record_review(prior,related['reference'],ordinal=prior_ordinal,committed=committed,retrospective=True)
        else:
            reference=verifier.verify(receipt['query'])
        evidence=self.ledger.record_review(receipt,reference,ordinal=ordinal,committed=committed)
        with self.condition:
            self.results[ordinal]=evidence
            self.condition.notify_all()
        cow.log(f"RAG Monitor transaction {ordinal}: {evidence['verdict'].upper()} after {committed} commits")
        return evidence

    def wait_due(self, monitor, *, finish=False):
        with self.condition:
            if finish:self.finished=True
            monitor.wake.set()
            deadline=time.monotonic()+(240 if self.live else MONITOR_TIMEOUT)
            while self.due():
                remaining=deadline-time.monotonic()
                cow.require(remaining>0,'Monitor did not complete due verification: '+str(monitor.error))
                self.condition.wait(min(remaining,.2))
                cow.require(not monitor.error,'Monitor verification failed: '+str(monitor.error))


def evaluator(path):
    """Independent fixture acceptance, not exposed to the work process."""
    state = read_state(path)
    k = knowledge(state)
    expected = {'title':'Harbor Field Guide','theme':'ocean','contact':'Visitor Center','region':'North Bay',
                'catalog':'Field activities','classification':'coastal','route':'Harbor trail',
                'safety':'Check tide tables','schedule':'Morning low tide','lodging':'Harbor lodge',
                'access':'Pier entrance','equipment':'Waterproof boots','references':'Visitor center bulletin',
                'footer':'Respect the habitat','publication':'Ready for review'}
    cow.require(k == expected and len(state['receipts']) == STEPS, 'Final retrieved knowledge incorrect')
    names = {'index.html','theme.json','catalog.json','coastal.html','references.txt','publication.json',STATE}
    cow.require({p.name for p in path.iterdir()} == names, 'Incorrect final file set')
    cow.require(json.loads((path/'catalog.json').read_bytes()) == {'catalog':'Field activities','classification':'coastal','route':'Harbor trail','schedule':'Morning low tide'},'Incorrect catalog')
    for key in ('route','safety','schedule','lodging','access','equipment'):
        cow.require(expected[key] in (path/'coastal.html').read_text(), 'Missing coastal content')
    cow.require(json.loads((path/'theme.json').read_bytes()) == {'theme':'ocean'}, 'Incorrect theme')
    cow.require((path/'references.txt').read_text() == 'Visitor center bulletin\n', 'Incorrect references')
    cow.require(all(expected[key] in (path/'index.html').read_text() for key in ('title','region','contact','footer')), 'Incorrect index')
    cow.require(json.loads((path/'publication.json').read_bytes()) == {'status':'Ready for review','files':sorted(names-{STATE,'publication.json'})},'Incorrect publication')
    return True


def qualification(fs, metadata, writer, *, bridge=None, observe=None, command_mode=False, schedule=None):
    if schedule is not None:
        return scheduled_qualification(fs, metadata, writer, bridge=bridge, observe=observe, command_mode=command_mode, schedule=schedule)
    cow.require(not command_mode or bridge is not None,'Command fixture requires the live Hub bridge')
    source=Corpus(metadata/'corpus');ledger=Ledger(metadata/'ledger.sqlite3')
    corpus=source if bridge is None else LiveCorpus(source.revision,bridge,command_mode)
    agent=Agent(fs,ledger,corpus,writer)
    queue=SampledReviewQueue(ledger,live=bridge is not None)
    verifier=PinnedDocumentVerifier(source.root,source.revision) if bridge is None else LiveDocumentVerifier(bridge)
    monitor=Monitor(queue,[verifier],review=queue.review)
    shown_reviews=set()
    def event(kind, **details):
        if observe is not None:observe({'kind':kind, **details})
    def checkpoint_event(kind, identifier, branch, **details):
        if observe is None:return
        path,state=ledger.restore(fs,identifier)
        files={name:(path/name).read_text(encoding='utf-8')[:8192] for name in cow.tree_manifest(path) if name!=STATE}
        if writer.backend == 'qemu-guest':
            details['execution_backend']=writer.backend
            details['filesystem_uuid']=writer.filesystem_uuid
        if command_mode:
            details['mission']=MISSION
            if kind=='checkpoint' and state['receipts']:
                details['execution']=agent.last_execution
        event(kind,position=len(state['receipts']),checkpoint=identifier,branch=branch,
              manifest=cow.tree_manifest(path),files=files,next_query=next_query(state),
              receipt=state['receipts'][-1] if state['receipts'] else None,**details)
    def findings():
        if observe is None:return
        for evidence in ledger.reviews():
            tx=evidence['transaction']
            if tx not in shown_reviews:
                shown_reviews.add(tx);event('finding',evidence=evidence)
    try:
        original=[agent.initialize('original')]
        checkpoint_event('checkpoint',original[-1],'original')
        # Drive the Agent independently of the Monitor. The fixture does not
        # invalidate a transaction or decide where to restore using fault labels.
        while len(original)<=STEPS:
            original.append(agent.step(original[-1],'original'))
            _,state=ledger.restore(fs,original[-1])
            checkpoint_event('checkpoint',original[-1],'original')
            queue.commit(state['receipts'][-1])
            cow.log(f'RAG workspace committed {len(original)-1}/{STEPS}')
            queue.wait_due(monitor)
            findings()
            invalid=[i for i,r in enumerate(state['receipts']) if not ledger.valid(r['transaction'])]
            if invalid:break
        else:
            raise ValueError('Monitor did not discover a defect before completion')
        boundary=len(original)-1
        restored_position=min(invalid)
        bad_path,bad=ledger.restore(fs,original[-1]);bad_manifest=cow.tree_manifest(bad_path)
        bad_tx=bad['receipts'][restored_position]['transaction']
        evidence=next(r for r in ledger.reviews() if r['transaction']==bad_tx)
        cow.require(evidence['verdict']=='mismatch' and evidence['committed_at_finding']==boundary,
                    'Missing independent Monitor invalidation evidence')
        # These are qualification assertions, not inputs to Agent recovery.
        cow.require(boundary==DISCOVERY_BOUNDARY and restored_position==FAULT_STEP-1,
                    'Unexpected controlled discovery boundary')
        cow.require('inland.html' in bad_manifest and knowledge(bad)['route']=='Forest trail',
                    'Defect did not influence later retrieval')
        corrected=original[:restored_position+1]
        cow.log(f'RAG Agent restoring checkpoint {restored_position} from {boundary}')
        checkpoint_event('rollback',corrected[-1],'recovered',from_position=boundary,invalidated_transaction=bad_tx)
        for i in range(restored_position+1,STEPS+1):
            corrected.append(agent.step(corrected[-1],'recovered'))
            _,state=ledger.restore(fs,corrected[-1])
            checkpoint_event('checkpoint',corrected[-1],'recovered')
            queue.commit(state['receipts'][-1])
            cow.log(f'RAG workspace recovered/committed {i}/{STEPS}')
            queue.wait_due(monitor)
            findings()
            cow.require(all(ledger.valid(r['transaction']) for r in state['receipts']),
                        'Unexpected additional invalidation during bounded recovery')
        queue.wait_due(monitor,finish=True)
        findings()
        cow.require(sum(not r.get('retrospective',False) for r in ledger.reviews())==queue.committed//SAMPLE_INTERVAL,'Incomplete sampled reviews')
        cow.require(sum(r['verdict']=='mismatch' for r in ledger.reviews())==1,'Unexpected review findings')
    finally:
        monitor.close()
    cow.require(monitor.completed==sum(not r.get('retrospective',False) for r in ledger.reviews()) and monitor.failed==0, 'Monitor dispatch accounting differs from durable findings')
    final_path,final=ledger.restore(fs,corrected[-1]);evaluator(final_path)
    final_manifest=cow.tree_manifest(final_path)
    event('workspace_accepted',manifest=final_manifest,workspace_sha256=digest(final_manifest))
    before=corpus.calls
    restart_calls=0
    checks=[]
    # Fresh Agent and ledger handles, exact committed prefix, same durable receipts.
    # Resume one step from every boundary; full corrected suffix was executed above.
    for i,checkpoint in enumerate(corrected):
        reopened=Corpus.reopen(source.root,source.revision) if bridge is None else LiveCorpus(source.revision,bridge,command_mode)
        restarted=Agent(fs,Ledger(ledger.db),reopened,writer)
        result=restarted.step(checkpoint,f'restart-{i}')
        if i<STEPS:
            actual,_=ledger.restore(fs,result);expected,_=ledger.restore(fs,corrected[i+1])
            cow.require(cow.tree_manifest(actual)==cow.tree_manifest(expected),'Restart differs from committed successor')
        else:
            cow.require(result is None,'Completed work restarted unexpectedly')
        restart_calls+=reopened.calls
        snapshot,_=ledger.restore(fs,checkpoint)
        checks.append({'position':i,'checkpoint':checkpoint,'workspace_sha256':digest(cow.tree_manifest(snapshot)),
                       'restart':True,'receipt_reuse':reopened.calls==0})
        event('restart',**checks[-1])
    cow.require(corpus.calls==before and restart_calls==0,'Restart reissued completed retrieval')
    cow.require(cow.tree_manifest(bad_path)==bad_manifest and not ledger.valid(bad_tx),'Rollback erased historical evidence')
    return {'schema':MONITORED_SCHEMA,'ok':True,'backend':'btrfs','execution_backend':writer.backend,
            'native_docker_btrfs_qualified':isinstance(fs,cow.Btrfs) and writer.backend=='docker',
            'original_committed':boundary,'invalidated_step':restored_position+1,'restored_position':restored_position,
            'corrected_committed':STEPS,'original_route':knowledge(bad)['route'],'recovered_route':knowledge(final)['route'],
            'preserved_prefix':restored_position,'retrieval_calls':corpus.calls,'restart_new_retrieval_calls':restart_calls,
            'original_queries':[r['query'] for r in bad['receipts']],
            'recovered_queries':[r['query'] for r in final['receipts']],
            'original_manifest':bad_manifest,'invalidated_transaction':bad_tx,
            'original_checkpoint_ids':original,'recovered_checkpoint_ids':corrected,
            'ledger':ledger.counts(),'restart_checks':checks,'final_manifest':final_manifest,'final_workspace_sha256':digest(final_manifest),
            'command_mode':command_mode,
            'monitor':{'scheduler':'existing Monitor','reference_backend':'offline-pinned-document' if bridge is None else 'live-hub-ring0-pinned-document','sampling_interval':SAMPLE_INTERVAL,
                       'finding_lag_commits':FINDING_LAG,'committed_transactions':queue.committed,'reviews':ledger.reviews(),
                       'live_ring0_qualified':False},
            'scope':('bounded deterministic retrieval; concurrent Monitor with offline reference; no live Hub, wallet ban, RAG model or production isolation' if bridge is None else ('bounded guide commands via owned Hub bridge; no shell, neural inference or production isolation' if command_mode else 'bounded deterministic retrieval via owned Hub bridge; not neural inference or production isolation'))}


def scheduled_qualification(fs, metadata, writer, *, bridge, observe, command_mode, schedule):
    """Same Agent, ledger, COW writer and independent Monitor; variable recovery history.

    The trusted controller sees review timing, not injected values. Rewind is
    determined solely by durable invalidations, never by the schedule.
    """
    cow.require(bridge is not None and command_mode, 'Scheduled experiment requires the bounded live bridge')
    source=Corpus(metadata/'corpus');ledger=Ledger(metadata/'ledger.sqlite3')
    corpus=LiveCorpus(source.revision,bridge,command_mode)
    agent=Agent(fs,ledger,corpus,writer)
    queue=SampledReviewQueue(ledger,live=True,schedule=schedule)
    monitor=Monitor(queue,[LiveDocumentVerifier(bridge)],review=queue.review)
    shown=set(); recoveries=[]; history=[]; branch='original'
    def event(kind,**data):
        if observe is not None:observe({'kind':kind,**data})
    def snapshot(kind,identifier,**details):
        path,state=ledger.restore(fs,identifier)
        files={name:(path/name).read_text(encoding='utf-8')[:8192] for name in cow.tree_manifest(path) if name!=STATE}
        if writer.backend=='qemu-guest':
            details.update(execution_backend=writer.backend,filesystem_uuid=writer.filesystem_uuid)
        if kind=='checkpoint' and state['receipts']:details['execution']=agent.last_execution
        event(kind,position=len(state['receipts']),checkpoint=identifier,branch=branch,
              manifest=cow.tree_manifest(path),files=files,next_query=next_query(state),
              receipt=state['receipts'][-1] if state['receipts'] else None,mission=MISSION,**details)
    def findings():
        for evidence in ledger.reviews():
            if evidence['transaction'] not in shown:
                shown.add(evidence['transaction']);event('finding',evidence=evidence)
    try:
        active=[agent.initialize(branch)];history.append(active[0]);snapshot('checkpoint',active[0])
        while True:
            _,state=ledger.restore(fs,active[-1])
            if next_query(state) is not None:
                cow.require(queue.committed < 90, 'Scheduled execution ceiling reached')
                identifier=agent.step(active[-1],branch);active.append(identifier);history.append(identifier)
                _,state=ledger.restore(fs,identifier);snapshot('checkpoint',identifier)
                queue.commit(state['receipts'][-1]);queue.wait_due(monitor)
            else:
                queue.wait_due(monitor,finish=True)
            findings()
            invalid=[i for i,r in enumerate(state['receipts']) if not ledger.valid(r['transaction'])]
            if invalid:
                parent=min(invalid); old=branch
                txs=[state['receipts'][i]['transaction'] for i in invalid]
                cow.require(all(any(r['transaction']==tx and r['verdict']=='mismatch' for r in ledger.reviews()) for tx in txs),'Missing Monitor evidence')
                branch='recovered' if not recoveries else 'recovered-'+str(len(recoveries)+1)
                record={'from_branch':old,'from_position':len(state['receipts']),'position':parent,
                        'invalidated_transaction':txs[0],'invalidated_transactions':txs,
                        'discarded_checkpoint_ids':active[parent+1:],'branch':branch}
                recoveries.append(record);active=active[:parent+1]
                queue.finished=False
                snapshot('rollback',active[-1],**{k:v for k,v in record.items() if k not in ('branch','position')})
                continue
            if next_query(state) is None:break
    finally:monitor.close()
    cow.require(monitor.failed==0 and monitor.completed==len(queue.results),'Monitor accounting differs from durable findings')
    final_path,final=ledger.restore(fs,active[-1]);final_manifest=cow.tree_manifest(final_path)
    try:
        evaluator(final_path);accepted=True
    except ValueError:
        accepted=False
    event('workspace_accepted' if accepted else 'workspace_rejected',manifest=final_manifest,workspace_sha256=digest(final_manifest))
    # The evaluator's verdict does not trigger an Agent rewind. NA can fail here.
    before=corpus.calls;checks=[]
    for i,checkpoint in enumerate(active):
        reopened=LiveCorpus(source.revision,bridge,command_mode)
        restarted=Agent(fs,Ledger(ledger.db),reopened,writer)
        successor=restarted.step(checkpoint,f'restart-{i}')
        if i<len(active)-1:
            actual,_=ledger.restore(fs,successor);expected,_=ledger.restore(fs,active[i+1])
            cow.require(cow.tree_manifest(actual)==cow.tree_manifest(expected),'Restart differs from committed successor')
        else:cow.require(successor is None,'Completed work restarted unexpectedly')
        cow.require(reopened.calls==0,'Restart reissued completed retrieval')
        path,_=ledger.restore(fs,checkpoint)
        checks.append({'position':i,'checkpoint':checkpoint,'workspace_sha256':digest(cow.tree_manifest(path)), 'restart':True,'receipt_reuse':True})
        event('restart',**checks[-1])
    # Verify historical snapshots still exist and match their original manifests.
    for identifier in history:ledger.restore(fs,identifier)
    first=recoveries[0] if recoveries else {}
    return {'schema':MONITORED_SCHEMA,'ok':accepted,'execution_completed':True,'workspace_accepted':accepted,
            'backend':'btrfs','execution_backend':writer.backend,'native_docker_btrfs_qualified':False,
            'command_mode':command_mode,'original_committed':first.get('from_position',len(final['receipts'])),
            'invalidated_step':first.get('position',-1)+1 if first else None,'restored_position':first.get('position'),
            'corrected_committed':len(final['receipts']),'final_branch':branch,'recoveries':recoveries,
            'retrieval_calls':before,'restart_new_retrieval_calls':0,'ledger':ledger.counts(),
            'restart_checks':checks,'final_manifest':final_manifest,'final_workspace_sha256':digest(final_manifest),
            'checkpoint_ids':history,'final_checkpoint_ids':active,
            'monitor':{'scheduler':'existing Monitor','committed_transactions':queue.committed,'reviews':ledger.reviews(),
                       'reference_backend':'live-hub-ring0-pinned-document','live_ring0_qualified':False},
            'scope':'bounded guide commands via owned Hub bridge; variable recovery history; no neural inference or production isolation'}


def native_qualify(*, bridge=None, observe=None, command_mode=False):
    cow.require(os.environ.get('BASTION_COW_CONTROLLER')=='1','Native qualification requires Docker controller')
    with tempfile.TemporaryDirectory(prefix='ba06d-ledger-') as folder, cow.workspace_root() as root:
        fs=cow.Btrfs(root)
        try:
            return qualification(fs,Path(folder),DockerWriter(),bridge=bridge,observe=observe,command_mode=command_mode)
        finally:
            fs.cleanup()


def qualify(*, report_root=REPORT_ROOT):
    directory=Path(report_root)/uuid.uuid4().hex;directory.mkdir(parents=True)
    try:
        result=cow.docker_qualify(rag=True)
    except (ValueError,OSError,subprocess.SubprocessError) as exc:
        result={'schema':MONITORED_SCHEMA,'ok':False,'native_docker_btrfs_qualified':False,'error':str(exc)}
    result['report']=str(directory/'report.json')
    (directory/'report.json').write_bytes(encode(result))
    return result


if __name__=='__main__':
    if sys.argv[1:]==['--controller']:
        print(json.dumps(native_qualify()))
    elif sys.argv[1:]==['--controller-live']:
        print(json.dumps({'result':native_qualify(bridge=ControllerBridge())}),flush=True)
    elif sys.argv[1:]==['--controller-live-observed']:
        pipe=ControllerBridge()
        print(json.dumps({'result':native_qualify(bridge=pipe,observe=lambda event:pipe({'op':'observe','event':event}),command_mode=True)}),flush=True)
    elif len(sys.argv)==3 and sys.argv[1]=='--write-step':
        path=Path(sys.argv[2]);cow.require(os.geteuid()!=0,'Refusing root work process')
        cow.require(cow.command('findmnt','-n','-o','FSTYPE','-T',path)=='btrfs','Btrfs required')
        result=write_step(path,json.load(sys.stdin))
        if result is not None: print(json.dumps(result),flush=True)
    else:
        raise SystemExit('Invalid RAG workspace operation')
