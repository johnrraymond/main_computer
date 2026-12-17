"""BA06A: bounded, offline Bastioned Agent recovery/rollback qualification.

The fixture Hub owns transaction identities and reference findings. The Agent
receives opaque transaction IDs, values and affected-transaction notices only.
SQLite transactions model atomic local operations; no live Hub or payment effects.
"""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import uuid

ROOT = Path('runtime/reports/stable-hub-lab/bastion-recovery')
SCHEMA = 'ba06a.work.v1'
# Ordered, bounded addition graph. Names are references, integers are literals.
GRAPH = {'A': (2, 3), 'B': (4, 5), 'C': (6, 7), 'D': ('A', 'B'),
         'E': ('C', 1), 'F': ('D', 'E')}
MAX_STEPS = 32


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


class Bastion:
    """Append-only work snapshots; only the active pointer can be rolled back."""
    def __init__(self, db):
        self.db = db

    def read(self, checkpoint=None):
        if checkpoint is None:
            checkpoint = self.db.execute('SELECT checkpoint FROM head').fetchone()[0]
        row = self.db.execute('SELECT parent,payload,sha FROM checkpoints WHERE id=?', (checkpoint,)).fetchone()
        if row is None:
            raise ValueError('Unknown checkpoint')
        parent, payload, sha = row
        state = json.loads(payload)
        if sha != digest([parent, state]):
            raise ValueError('Checkpoint integrity mismatch')
        return checkpoint, state

    def commit(self, parent, state, action):
        current, _ = self.read()
        if current != parent:
            raise ValueError('Stale work checkpoint')
        new = self.db.execute('INSERT INTO checkpoints(parent,payload,sha,action) VALUES(?,?,?,?)',
                              (parent, encode(state), digest([parent, state]), action)).lastrowid
        self.db.execute('UPDATE head SET checkpoint=?', (new,))
        return new

    def rollback(self, target):
        current, _ = self.read()
        _, state = self.read(target)
        ancestor = current
        while ancestor is not None and ancestor != target:
            ancestor = self.db.execute('SELECT parent FROM checkpoints WHERE id=?', (ancestor,)).fetchone()[0]
        if ancestor != target:
            raise ValueError('Rollback target must be an ancestor of the active branch')
        # A new branch records rollback rather than deleting audit history.
        new = self.db.execute('INSERT INTO checkpoints(parent,payload,sha,action) VALUES(?,?,?,?)',
                              (target, encode(state), digest([target, state]), 'rollback')).lastrowid
        self.db.execute('INSERT INTO rollbacks VALUES(?,?,?)', (current, target, new))
        self.db.execute('UPDATE head SET checkpoint=?', (new,))
        return new


class FixtureHub:
    """Offline Worker selection and qualified arithmetic reference; not a live Hub."""
    def __init__(self, db):
        self.db = db

    def request(self, node, operands):
        banned = self.db.execute('SELECT 1 FROM bans WHERE worker=?', ('fixture-worker-2',)).fetchone()
        worker = 'fixture-worker-2' if node in ('B', 'C') and not banned else 'fixture-worker-1'
        value = sum(operands) + int(worker == 'fixture-worker-2' and node == 'B')
        tx = 'tx-' + uuid.uuid4().hex
        self.db.execute('INSERT INTO receipts VALUES(?,?,?,?,?)', (tx, node, worker, encode(operands), value))
        return {'transaction': tx, 'value': value}

    def verify(self, tx):
        row = self.db.execute('SELECT worker,operands,value FROM receipts WHERE tx=?', (tx,)).fetchone()
        if row is None:
            raise ValueError('Unknown work transaction')
        worker, operands, value = row
        match = sum(json.loads(operands)) == value
        self.db.execute('INSERT OR IGNORE INTO findings VALUES(?,?)', (tx, int(match)))
        if not match:
            self.db.execute('INSERT OR IGNORE INTO bans VALUES(?,?)', (worker, tx))
        return match

    def notices(self):
        # No identity or evaluator answer key crosses into Agent state.
        rows = self.db.execute('''SELECT r.tx,f.matches,b.worker IS NOT NULL FROM receipts r
            LEFT JOIN findings f ON f.tx=r.tx LEFT JOIN bans b ON b.worker=r.worker
            WHERE f.tx IS NOT NULL OR b.worker IS NOT NULL''')
        return {tx: ('verified' if match == 1 else 'defective' if match == 0 else 'recheck')
                for tx, match, _ in rows}


class BastionedAgent:
    def __init__(self, bastion, hub):
        self.bastion, self.hub = bastion, hub

    def step(self):
        parent, state = self.bastion.read()
        work = state['work']
        notices = self.hub.notices()
        # A previous valid computation can still be stale because its input changed.
        # Do not label downstream work defective merely because its ancestor was.
        for node, inputs in GRAPH.items():
            if node not in work:
                continue
            record = work[node]
            if record['status'] == 'stale':
                continue
            if any(isinstance(i, str) and (i not in work or work[i]['status'] in ('defective', 'stale')
                   or record['dependencies'].get(i) != work[i]['transaction']) for i in inputs):
                record['status'] = 'stale'
            else:
                record['status'] = notices.get(record['transaction'], record['status'])
        _, prior = self.bastion.read(parent)
        if state != prior:
            return self.bastion.commit(parent, state, 'reconcile-evidence')
        for node in GRAPH:
            if node in work and work[node]['status'] == 'recheck':
                self.hub.verify(work[node]['transaction'])
                # Finding and next work checkpoint commit atomically in this fixture.
                return self.bastion.commit(parent, state, 'reverify-' + node)
        for node, inputs in GRAPH.items():
            if node in work and work[node]['status'] not in ('stale', 'defective'):
                continue
            if any(isinstance(i, str) and (i not in work or work[i]['status'] in ('stale', 'defective', 'recheck')) for i in inputs):
                continue
            operands = [work[i]['value'] if isinstance(i, str) else i for i in inputs]
            receipt = self.hub.request(node, operands)
            work[node] = {**receipt, 'status': 'provisional',
                          'dependencies': {i: work[i]['transaction'] for i in inputs if isinstance(i, str)}}
            return self.bastion.commit(parent, state, 'execute-' + node)
        if len(work) != len(GRAPH):
            raise ValueError('Work graph cannot advance')
        return None


@contextmanager
def open_run(path, *, create=False):
    path = Path(path)
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive creation: never reset an existing experiment.
        path.open('xb').close()
    elif not path.is_file():
        raise ValueError('Work database not found')
    db = sqlite3.connect(path, timeout=15)
    try:
        db.execute('PRAGMA synchronous=FULL')
        if create:
            db.executescript('''CREATE TABLE metadata(schema TEXT NOT NULL);
                CREATE TABLE checkpoints(id INTEGER PRIMARY KEY,parent INTEGER,payload TEXT NOT NULL,sha TEXT NOT NULL,action TEXT NOT NULL);
                CREATE TABLE head(checkpoint INTEGER NOT NULL);
                CREATE TABLE rollbacks(previous INTEGER,target INTEGER,branch INTEGER);
                CREATE TABLE receipts(tx TEXT PRIMARY KEY,node TEXT,worker TEXT,operands TEXT,value INTEGER);
                CREATE TABLE findings(tx TEXT PRIMARY KEY,matches INTEGER);
                CREATE TABLE bans(worker TEXT PRIMARY KEY,tx TEXT);''')
            state = {'work': {}}
            db.execute('INSERT INTO metadata VALUES(?)', (SCHEMA,))
            db.execute('INSERT INTO checkpoints VALUES(1,NULL,?,?,?)', (encode(state), digest([None,state]), 'initialize'))
            db.execute('INSERT INTO head VALUES(1)')
            db.commit()
        if db.execute('SELECT schema FROM metadata').fetchone() != (SCHEMA,):
            raise ValueError('Unsupported work database schema')
        db.execute('BEGIN IMMEDIATE')
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def initialize(path):
    with open_run(path, create=True):
        pass


def step(path):
    with open_run(path) as db:
        bastion, hub = Bastion(db), FixtureHub(db)
        parent, state = bastion.read()
        # Lab scheduler: delay monitor discovery until the first complete work product.
        # It verifies all B receipts, without inspecting any hidden truth labels.
        if len(state['work']) == len(GRAPH) and not db.execute('SELECT 1 FROM findings LIMIT 1').fetchone():
            hub.verify(state['work']['B']['transaction'])
            return bastion.commit(parent, state, 'monitor-verification')
        result = BastionedAgent(bastion, hub).step()
        if result is not None:
            return result
        # Certify the remaining final graph with independent arithmetic checks.
        for node in GRAPH:
            record = state['work'][node]
            if record['status'] == 'provisional':
                hub.verify(record['transaction'])
                return bastion.commit(parent, state, 'verify-' + node)
        if any(r['status'] != 'verified' for r in state['work'].values()):
            raise ValueError('Final work is not independently verified')
        return None


def inspect(path):
    with open_run(path) as db:
        checkpoint, state = Bastion(db).read()
        return {'checkpoint': checkpoint, **state,
                'checkpoints': [dict(id=i, parent=p, action=a) for i,p,a in db.execute('SELECT id,parent,action FROM checkpoints ORDER BY id')],
                'requests': db.execute('SELECT count(*) FROM receipts').fetchone()[0],
                'verifications': db.execute('SELECT count(*) FROM findings').fetchone()[0],
                'blackballed': db.execute('SELECT count(*) FROM bans').fetchone()[0]}


def finish(path):
    for _ in range(MAX_STEPS):
        if step(path) is None:
            return inspect(path)
    raise ValueError('Work did not converge within bounded fixture')


def evaluator_expected():
    # Independent final-output oracle, used only in qualification.
    return {'A': 5, 'B': 9, 'C': 13, 'D': 14, 'E': 14, 'F': 28}


def verify_final(result):
    return ({n: r['value'] for n,r in result['work'].items()} == evaluator_expected()
            and all(r['status'] == 'verified' for r in result['work'].values()) and result['blackballed'] == 1)


def qualify(root=ROOT):
    directory = Path(root) / uuid.uuid4().hex
    directory.mkdir(parents=True, exist_ok=False)
    original = directory / 'work.sqlite3'
    initialize(original)
    prefixes = []
    original_transactions = None
    for _ in range(MAX_STEPS):
        # Database is closed at every copy; no WAL or open transaction to omit.
        before = inspect(original)
        copy = directory / f"restart-{before['checkpoint']}.sqlite3"
        with closing(sqlite3.connect(original)) as source, closing(sqlite3.connect(copy)) as dest:
            source.backup(dest)
        prefixes.append((before['checkpoint'], copy))
        if len(before['work']) == len(GRAPH) and original_transactions is None:
            original_transactions = {n:r['transaction'] for n,r in before['work'].items()}
            if before['work']['F']['value'] == evaluator_expected()['F']:
                raise ValueError('Fixture did not propagate the defect')
        if step(original) is None:
            break
    else:
        raise ValueError('Original work did not converge')
    final = inspect(original)
    preserved = [n for n,r in final['work'].items() if r['transaction'] == original_transactions[n]]
    if not verify_final(final) or set(preserved) != {'A','C','E'}:
        raise ValueError('Selective recovery failed')
    checks = []
    for checkpoint, copy in prefixes:
        out = subprocess.run([sys.executable, '-m', 'tools.stable_hub_lab.bastion_recovery', 'finish', str(copy)],
                             capture_output=True, text=True, timeout=30, check=True)
        resumed = json.loads(out.stdout)
        ok = verify_final(resumed) and resumed['requests'] == final['requests'] and resumed['verifications'] == final['verifications']
        checks.append({'checkpoint': checkpoint, 'restart': ok})
        if not ok:
            raise ValueError(f'Restart failed at checkpoint {checkpoint}')
        # Fork from the same checkpoint on a copy of the completed run. Durable
        # findings/ban survive; no historical checkpoint is erased.
        branch = directory / f'rollback-{checkpoint}.sqlite3'
        with closing(sqlite3.connect(original)) as source, closing(sqlite3.connect(branch)) as dest:
            source.backup(dest)
        with open_run(branch) as db:
            Bastion(db).rollback(checkpoint)
        out = subprocess.run([sys.executable, '-m', 'tools.stable_hub_lab.bastion_recovery', 'finish', str(branch)],
                             capture_output=True, text=True, timeout=30, check=True)
        rolled = json.loads(out.stdout)
        checks[-1]['rollback'] = (verify_final(rolled) and rolled['checkpoints'][:len(final['checkpoints'])] == final['checkpoints']
                                  and len(rolled['checkpoints']) > len(final['checkpoints']))
        if not checks[-1]['rollback']:
            raise ValueError(f'Rollback failed at checkpoint {checkpoint}')
    report = {'schema': SCHEMA, 'ok': True, 'scope': 'offline synthetic arithmetic only',
              'preserved': preserved, 'rebuilt': [n for n in GRAPH if n not in preserved],
              'final': final, 'checks': checks, 'report': str(directory / 'report.json')}
    (directory / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['qualify','initialize','step','finish','inspect','rollback'])
    parser.add_argument('database', nargs='?', type=Path)
    parser.add_argument('--checkpoint', type=int)
    args = parser.parse_args(argv)
    if args.action == 'qualify':
        result = qualify()
    elif args.database is None:
        parser.error('database is required')
    elif args.action == 'initialize':
        initialize(args.database); result = inspect(args.database)
    elif args.action == 'step':
        step(args.database); result = inspect(args.database)
    elif args.action == 'finish':
        result = finish(args.database)
    elif args.action == 'rollback':
        if args.checkpoint is None:
            parser.error('--checkpoint is required')
        with open_run(args.database) as db:
            Bastion(db).rollback(args.checkpoint)
        result = inspect(args.database)
    else:
        result = inspect(args.database)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
