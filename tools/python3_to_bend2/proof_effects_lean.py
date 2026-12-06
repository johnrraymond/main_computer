"""Lean effect-law gate for SEH and Stable Hub (no deployment or live funds).

Runs current source in isolated modules with deterministic effect witnesses,
then asks Lean to prove each observed law and explicit mutant counterexample.
Abstract inductive laws are separately audited; finite Python correspondence
is NOT a universal Python refinement proof.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
from concurrent.futures import ThreadPoolExecutor
import subprocess
import sys
import threading
import types
import uuid

from .docker_guest import atomic_json

ROOT = Path(__file__).resolve().parents[2]
RELAY = 'main_computer/seh/relay.py'
WRITER = 'main_computer/seh/stream_writer.py'
LEDGER = 'main_computer/stable_hub_worker_sessions.py'
FILES = (RELAY, WRITER, LEDGER)
FIXTURES = ('deploy/hub-topology/dev-topology.json', 'tests/test_stable_hub_fdb_atomic_accounting.py')
MODEL_THEOREMS = ('initial','preserves','history','missing_hold_record_violates',
                  'lost_release_violates','premature_release_violates','send_uses_owner',
                  'absent_refused','payout_initial','payout_preserves','payout_history','double_payout_violates')

# These are actual Python source edits, not mutations of a hand-written law.
MUTANTS = (
    ('wrong_destination', 'routing', RELAY, 'target.send(_frame(payload))', 'self._slh.send(_frame(payload))'),
    ('stale_tunnel_allowed', 'routing', RELAY, 'if target is None or target is not tunnel:', 'if target is None:'),
    ('lost_shared_release', 'writer', WRITER,
     '                    if self._shared_budget is not None:\n                        self._shared_budget.release(len(data))\n                self._queue.task_done()',
     '                    if self._shared_budget is not None:\n                        pass\n                self._queue.task_done()'),
    ('lost_drain_release', 'writer', WRITER,
     '            if self._shared_budget is not None:\n                self._shared_budget.release(len(data))\n            self._queue.task_done()',
     '            if self._shared_budget is not None:\n                pass\n            self._queue.task_done()'),
    ('missing_hold_record', 'hold', LEDGER,
     '            holds[hold_id] = hold\n            self._event(data, "stable.work.payout.held"',
     '            pass\n            self._event(data, "stable.work.payout.held"'),
    ('transaction_bypass', 'atomic', LEDGER,
     '            return atomic(lambda: method(self, *args, **kwargs))',
     '            return method(self, *args, **kwargs)'),
    ('wallet_double_payout', 'payout', LEDGER,
     '                raise StableHubWorkerSessionError("wallet_settlement_already_credited")', '                pass'),
    ('payout_retry_key_bypass', 'payout', LEDGER,
     '                    if str(existing.get("idempotency_key") or "").strip() != clean_key:\n                        raise StableHubWorkerSessionError("bridge_payout_batch_conflict")',
     '                    if False:\n                        raise StableHubWorkerSessionError("bridge_payout_batch_conflict")'),
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_sources(root):
    return {p: (root / p).read_text(encoding='utf-8-sig') for p in FILES}


@contextmanager
def loaded(rel, source, root):
    # Execute the exact exported module in a private namespace. Never replace
    # canonical sys.modules entries, and never start a server or open a DB.
    package = rel.rsplit('/', 1)[0].replace('/', '.')
    name = package + '._effect_witness_' + uuid.uuid4().hex
    mod = types.ModuleType(name)
    mod.__package__ = package
    mod.__file__ = str(root / rel)
    sys.modules[name] = mod
    try:
        exec(compile(source, str(root / rel), 'exec'), mod.__dict__)
        yield mod
    finally:
        sys.modules.pop(name, None)


def observation(rows, name, actual, expected):
    # Encode numeric effects, not just the test's pass bit. Oracle values are
    # independently computed from the test input, never copied from output.
    a, e = list(actual), list(expected)
    if not all(type(x) is int for x in a + e):
        raise TypeError('Non-integer effect witness: ' + name)
    if len(a) != len(e):
        raise ValueError('Effect witness arity mismatch: ' + name)
    rows.append({'name': name, 'actual': a, 'expected': e, 'matches': a == e})


def routing(m, root):
    rows = []
    # Identity classes: absent, primary, laboratory, obsolete/foreign.
    # Presence and identity are independent. Record actual destination and
    # frame content, including refusal cases with no permitted send.
    for lab in (False, True):
        for primary_present in (False, True):
            for lab_present in (False, True):
                for supplied in (0, 1, 2, 3):
                    calls = []
                    class Endpoint:
                        def __init__(self, tag): self.tag = tag
                        def send(self, value): calls.append((self.tag, value))
                    endpoints = [None, Endpoint(1), Endpoint(2), Endpoint(3)]
                    p = endpoints[1] if primary_present else None
                    l = endpoints[2] if lab_present else None
                    r = object.__new__(m.SEHRelay)
                    r._lock = threading.Lock(); r._send_lock = threading.Lock()
                    r._slh = p; r._lab_slhs = {'lab': l} if l else {}
                    payload = {'stream': 'fixture', 'seq': 7}
                    refused = 0
                    try: r._send_slh(payload, tunnel=endpoints[supplied], lab_id='lab' if lab else None)
                    except ConnectionError: refused = 1
                    except AttributeError:
                        # Calling send on an absent target is an implementation
                        # failure, not a valid refusal; encode separately.
                        refused = 2
                    dest = 2 if lab and lab_present else 1 if not lab and primary_present else 0
                    allowed = dest != 0 and supplied == dest
                    actual = [refused, len(calls), calls[0][0] if calls else 0,
                              int(bool(calls) and json.loads(calls[0][1]) == payload)]
                    expected = [0, 1, dest, 1] if allowed else [1, 0, 0, 0]
                    observation(rows, f'route_{int(lab)}{int(primary_present)}{int(lab_present)}_{supplied}', actual, expected)
    return rows


class DeferredThread:
    def __init__(self, *, target, **kwargs): self.target = target
    def start(self): pass


def writer(m, root):
    rows = []
    # Deterministic schedules of the actual writer: reserve, send, close,
    # failure, queue overflow, and two writers sharing the same budget.
    m.threading = types.SimpleNamespace(Lock=threading.Lock, Event=threading.Event, Thread=DeferredThread)
    for size in (1, 3, 9, 64):
        for mode in ('success', 'failure', 'close', 'overflow', 'close_inflight'):
            budget = m.SharedWriteBudget(size * 3)
            sent = []; inflight = []; failures = []
            payloads = [b'a' * size, b'b' * size]
            def send(data):
                sent.append(data); inflight.append(budget.snapshot()['used_bytes'])
                if mode == 'failure': raise OSError('injected send failure')
                if mode == 'close_inflight':
                    w.close(); inflight.append(budget.snapshot()['used_bytes'])
                if len(sent) == 2: w.close()
            w = m.StreamWriter(send, lambda: failures.append(1), max_items=2,
                               max_pending_bytes=size * 3, shared_budget=budget)
            offered = [int(w.offer(x)) for x in payloads]
            before = [budget.snapshot()['used_bytes'], w._pending_bytes]
            if mode == 'close': w.close()
            elif mode == 'overflow': offered.append(int(w.offer(b'c' * size)))
            else: w._run()
            expected_sent = [1, 2] if mode == 'success' else [1] if mode in ('failure','close_inflight') else []
            actual_sent = [1 if x == payloads[0] else 2 if x == payloads[1] else 99 for x in sent]
            observation(rows, f'writer_{mode}_{size}',
                        offered + before + [budget.snapshot()['used_bytes'], w._pending_bytes, w._queue.unfinished_tasks, len(failures)] +
                        [len(sent), * (actual_sent+[0,0])[:2], len(inflight), *(inflight+[0,0])[:2]],
                        [1,1] + ([0] if mode == 'overflow' else []) + [2*size,2*size,0,0,0,int(mode in ('failure','overflow')),len(expected_sent),*(expected_sent+[0,0])[:2],
                         *([2,2*size,size] if mode in ('success','close_inflight') else [1,2*size,0] if mode=='failure' else [0,0,0])])
        budget = m.SharedWriteBudget(2*size)
        a = m.StreamWriter(lambda _: None, lambda: None, shared_budget=budget)
        b = m.StreamWriter(lambda _: None, lambda: None, shared_budget=budget)
        accepted = [int(a.offer(b'a'*size)), int(b.offer(b'b'*size)), int(b.offer(b'c'*size))]
        after = budget.snapshot()['used_bytes']; a.close(); b.close()
        observation(rows, f'shared_limit_{size}', accepted + [after,budget.snapshot()['used_bytes']], [1,1,0,size,0])
    return rows


WALLET = '0x' + 'ab' * 20
UNIT = 10**18


def ledger(m, root, store):
    from main_computer.stable_hub_topology import load_stable_hub_topology
    topology = load_stable_hub_topology(root / 'deploy/hub-topology/dev-topology.json')
    return m.StableHubPayoutLedgerDirectory(topology=topology, hub_id='dev-hub1', store=store)


def reserve(l, amount, request='effect-one'):
    return l.create_hold(account_id='effect-account', wallet_address=WALLET, request_id=request,
                         session_id='effect-session', worker_id='effect-worker',
                         selected_price={'amount': str(amount), 'unit': 'credit'},
                         run_id='effect-run', partition='effect-partition',
                         requester_max_price={'amount': str(amount), 'unit': 'credit'})


def balance(store):
    data = store.load(); a = data['payout_accounts']['effect-account']
    holds = [h for h in data.get('payout_holds', {}).values() if h['account_id'] == 'effect-account' and h['status'] == 'held']
    return [int(a['available_credit_wei']),int(a['held_credit_wei']),sum(int(h['credit_wei']) for h in holds),len(holds)]


def hold(m, root):
    rows=[]
    for funding, amount in ((1,1),(2,1),(10,3),(100,99)):
        s=m.InMemoryStableWorkerSessionStore(); l=ledger(m,root,s)
        l.fund_account(account_id='effect-account',wallet_address=WALLET,credits=str(funding),replace=True)
        h=reserve(l,amount)
        want=[(funding-amount)*UNIT,amount*UNIT,amount*UNIT,1]
        observation(rows,f'hold_commit_{funding}_{amount}',balance(s),want)
        # Do not let a missing hold suppress the counterexample: first record
        # the violation, then separately observe whether the retry debits again.
        try:
            again=reserve(l,amount); replay=int(again['hold_id']==h['hold_id'])
        except m.StableHubWorkerSessionError: replay=0
        observation(rows,f'hold_retry_{funding}_{amount}',balance(s)+[replay],want+[1])
        released=0
        try:
            l.release_hold(hold_id=h['hold_id'],session_id='effect-session')
            l.release_hold(hold_id=h['hold_id'],session_id='effect-session'); released=1
        except m.StableHubWorkerSessionError: pass
        observation(rows,f'hold_release_{funding}_{amount}',balance(s)+[released],[funding*UNIT,0,0,0,1])
    # An attempted hold exceeding available credits must change neither
    # the balance nor the reservation registry.
    for funding, amount in ((1,2),(3,4),(10,11)):
        s=m.InMemoryStableWorkerSessionStore(); l=ledger(m,root,s)
        l.fund_account(account_id='effect-account',wallet_address=WALLET,credits=str(funding),replace=True)
        before=s.load(); refused=0
        try: reserve(l,amount)
        except m.StableHubWorkerSessionError as e: refused=int(str(e)=='requester_funds_unavailable')
        observation(rows,f'hold_insufficient_{funding}_{amount}',balance(s)+[refused,int(s.load()==before)],
                    [funding*UNIT,0,0,0,1,1])
    return rows


def atomic(m, root):
    rows=[]
    # Explicit fake transactional contract: post-save failure discards the
    # staged document. It witnesses the real decorator's callback boundary;
    # does not pretend to prove the FoundationDB implementation.
    class InjectedFailure(Exception): pass
    class Store(m.InMemoryStableWorkerSessionStore):
        active=False; calls=0; writes_outside=0; fail=False
        def atomic(self, callback):
            self.calls+=1; self.active=True; before=self.load()
            try: return callback()
            except BaseException:
                super().save(before); raise
            finally: self.active=False
        def save(self, data):
            if not self.active: self.writes_outside+=1
            super().save(data)
            if self.fail: raise InjectedFailure('after write')
    for fail in (False, True):
        s=Store(); l=ledger(m,root,s)
        l.fund_account(account_id='effect-account',wallet_address=WALLET,credits='3',replace=True)
        s.calls=s.writes_outside=0; s.fail=fail
        before=s.load(); thrown=0
        try: reserve(l,1)
        except InjectedFailure: thrown=1
        expected_balance=[3*UNIT,0,0,0] if fail else [2*UNIT,UNIT,UNIT,1]
        observation(rows,f'atomic_{int(fail)}', [s.calls,s.writes_outside,thrown,int(s.load()==before)]+balance(s),
                    [1,0,int(fail),int(fail)]+expected_balance)
    # Exercise the actual FDB store's transaction callback using the existing
    # optimistic-conflict fixture. Two independent Hub locks contend on the
    # same initial document. The second admission must re-read after conflict.
    fixture=runpy.run_path(str(root / FIXTURES[1]))
    db=fixture['_FakeDatabase'](); fake=fixture['_FakeFdb']()
    stores=[]; ledgers=[]
    for _ in range(2):
        s=m.FoundationDbStableWorkerSessionStore(cluster_file='disposable.cluster',namespace='effect-proof')
        s._opened=True; s._db=db; s._fdb=fake
        stores.append(s); ledgers.append(ledger(m,root,s))
        ledgers[-1]._lock=threading.Lock()
    stores[0].atomic(lambda: ledgers[0].fund_account(account_id='effect-account',wallet_address=WALLET,credits='3',replace=True))
    db.force_collision()
    def contend(index):
        try: reserve(ledgers[index],2,request=f'effect-race-{index}'); return 1
        except m.StableHubWorkerSessionError as e:
            return 0 if str(e)=='requester_funds_unavailable' else 2
        except RuntimeError as e:
            if 'save requires store.atomic' not in str(e): raise
            return 3  # Fail-closed adapter defense; required operation did not complete.
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes=sorted(pool.map(contend,(0,1)))
    observation(rows,'atomic_conflicting_holds', outcomes+balance(stores[0])+[int(db.conflicts>=1)],
                [0,1,UNIT,2*UNIT,2*UNIT,1,1])
    return rows


def payout(m, root):
    rows=[]
    for worker in (WALLET,'effect-worker'):
        s=m.InMemoryStableWorkerSessionStore({'payout_settlements':{'batch':{
            'worker_id':worker,'status':'settled','total_credit_wei_published':str(UNIT),
            'unit':'credit','claim_ids':[]}}})
        l=ledger(m,root,s); wallet=worker==WALLET
        for index,key in enumerate(('key-one','key-one','key-two')):
            refused=0
            try: l.request_bridge_payout(worker_id=worker,batch_id='batch',idempotency_key=key)
            except m.StableHubWorkerSessionError as e:
                refused=1 if str(e) in ('wallet_settlement_already_credited','bridge_payout_batch_conflict') else 2
            payouts=s.load().get('bridge_payouts',{})
            total=sum(int(v['credit_wei']) for v in payouts.values())
            observation(rows,f'payout_{int(wallet)}_{index}',[refused,len(payouts),total],
                        [1,0,0] if wallet else [int(index==2),1,UNIT])
    return rows


FAMILIES = {'routing':(RELAY,routing), 'writer':(WRITER,writer), 'hold':(LEDGER,hold),
            'atomic':(LEDGER,atomic), 'payout':(LEDGER,payout)}


def evaluate(root, sources):
    positives={}; controls={}; errors={}
    for family,(rel,fn) in FAMILIES.items():
        try:
            with loaded(rel,sources[rel],root) as m: positives[family]=fn(m,root)
        except Exception as exc:
            errors[family]=f'{type(exc).__name__}: {exc}'
            positives[family]=[]
    for name,family,rel,old,new in MUTANTS:
        text=sources[rel]
        if text.count(old)!=1:
            controls[name]={'family':family,'status':'MUTATION_TARGET_DRIFT','occurrences':text.count(old)}
            continue
        mutated=text.replace(old,new,1)
        try:
            with loaded(rel,mutated,root) as m: rows=FAMILIES[family][1](m,root)
        except Exception as exc:
            controls[name]={'family':family,'status':'EXECUTION_ERROR_NOT_COUNTEREXAMPLE','diagnostic':f'{type(exc).__name__}: {exc}'}
            continue
        if family in errors:
            controls[name]={'family':family,'status':'BASELINE_OBSERVATION_ERROR'}
            continue
        # Require same inputs and oracle under production and mutation.
        if [(r['name'],r['expected']) for r in rows] != [(r['name'],r['expected']) for r in positives[family]]:
            raise RuntimeError('Mutation altered oracle: '+name)
        counterexamples=[r for r in rows if not r['matches']]
        controls[name]={'family':family,'source':rel,'mutation_sha256':sha(mutated.encode()),
                        'status':'COUNTEREXAMPLE_OBSERVED' if counterexamples else 'SURVIVED',
                        'counterexamples':counterexamples,'observations':rows}
    return positives,controls,errors


def lean_int(n): return str(n) if n>=0 else f'({n})'


def lean_list(xs): return '('+'['+', '.join(lean_int(x) for x in xs)+'] : List Int)'


def witness_book(positives, controls):
    lines=['import Lean','set_option autoImplicit false','namespace EffectWitnesses']
    names=[]
    def theorem(name,row):
        names.append(name)
        relation='=' if row['matches'] else '≠'
        lines.append(f'theorem {name} : {lean_list(row["actual"])} {relation} {lean_list(row["expected"])} := by decide')
    for family,rows in positives.items():
        for i,row in enumerate(rows): theorem(f'production_{family}_{i}',row)
    for name,control in controls.items():
        # Every detected mutant must have a positive proof of inequality.
        for i,row in enumerate(control.get('counterexamples',[])):
            theorem(f'mutant_{name}_{i}',row)
    lines += ['#print axioms '+n for n in names]+['end EffectWitnesses','']
    return '\n'.join(lines), ['EffectWitnesses.'+n for n in names]


def kernel(path, names, timeout):
    v=subprocess.run(['lean','--version'],capture_output=True,text=True,timeout=30,check=False)
    if v.returncode or v.stderr.strip() or not re.match(r'Lean \(version 4\.34\.0(?:,|\s)',v.stdout):
        raise RuntimeError('Unexpected Lean version: '+v.stdout+v.stderr)
    r=subprocess.run(['lean',str(path)],capture_output=True,text=True,timeout=timeout,check=False)
    path.with_suffix('.stdout.txt').write_text(r.stdout,encoding='utf-8')
    path.with_suffix('.stderr.txt').write_text(r.stderr,encoding='utf-8')
    found={}
    for line in r.stdout.splitlines():
        match=re.fullmatch(r"'([^']+)' (?:depends on axioms: \[(.*?)\]|does not depend on any axioms)\.?",line.strip())
        if match:
            if match[1] in found: raise RuntimeError('Duplicate theorem audit: '+match[1])
            found[match[1]]=sorted(x.strip() for x in (match[2] or '').split(',') if x.strip())
    ok=(r.returncode==0 and not r.stderr.strip() and not re.search(r'\b(?:error|warning):|sorryAx',r.stdout,re.I)
        and set(found)==set(names) and all(set(a)<={'propext','Classical.choice','Quot.sound'} for a in found.values()))
    return {'status':'KERNEL_OK' if ok else 'KERNEL_NOT_VERIFIED','version':v.stdout.strip(),'exit':r.returncode,
            'theorems':found,'expected_theorems':names,'artifact_sha256':sha(path.read_bytes())}


def prior_books(root):
    from tools import seh_lifetime_certify as lifetime
    from . import proof_stable_hub as slh
    from .service_ledger_proof import _render
    allocator=lifetime.allocator_book(root)
    arithmetic, mutants, _, meta=slh.inventory(root)
    lines=['import Lean','set_option autoImplicit false','namespace ArithmeticCounterexamples']
    names=[]
    for name, _, row in mutants:
        variables=row['variables']; values=row['counterexample']
        if values is None or set(values)!=set(variables):
            raise RuntimeError('Missing arithmetic counterexample: '+name)
        pre=_render(row['pre'],'lean'); post=_render(row['post'],'lean')
        # Lean verifies the admitted precondition and negated postcondition
        # positively, rather than interpreting a checker failure as detection.
        lines.append(f'theorem {name} : ∃ ({" ".join(variables)} : Int), {pre} ∧ ¬ ({post}) := by')
        lines.append('  exact ⟨'+', '.join(lean_int(values[v]) for v in variables)+', by decide⟩')
        names.append(name)
    if set(names)!={'reserve_available','release_held','pinky_credit'}:
        raise RuntimeError('Prior arithmetic mutation inventory changed')
    lines+=['#print axioms '+name for name in names]+['end ArithmeticCounterexamples','']
    return {
        'Allocator': (allocator,['SEHPythonLifetime.'+n for n in lifetime.ALLOC_THEOREMS]),
        'StableHubLaws': (arithmetic,['StableHubLaws.all_laws']),
        'ArithmeticCounterexamples': ('\n'.join(lines),['ArithmeticCounterexamples.'+n for n in names]),
    }, meta


def run(root,folder,source_only=False,timeout=180):
    folder.mkdir(parents=True,exist_ok=False)
    report={'schema':'py2bend.lean-effect-laws.v1','status':'NOT_OK','production_promotion':False,
            'scope':'FIVE_EFFECT_FAMILIES_FINITE_IMPLEMENTATION_WITNESSES_AND_ABSTRACT_INDUCTION',
            'whole_service_proof':'NOT_ESTABLISHED','source_to_model_universal_refinement':'NOT_ESTABLISHED',
            'external_contracts':['Fake transaction rollback and forced optimistic conflict; no live FoundationDB refinement', 'Deterministic writer schedules; no arbitrary concurrent Python interleaving proof', 'Bridge batch fixture; no external payout executed', 'Other critical operations remain outside this effect gate'],
            'image_id':os.environ.get('PY2BEND_IMAGE_ID')}
    def save(): atomic_json(folder/'report.json',report)
    try:
        sources=read_sources(root)
        report['source_sha256']={p:sha(s.encode()) for p,s in sources.items()}
        report['fixture_sha256']={p:sha((root/p).read_bytes()) for p in FIXTURES}
        report['harness_sha256']=sha(Path(__file__).read_bytes())
        positives,controls,errors=evaluate(root,sources)
        report['observation_errors']=errors
        report['production']=positives; report['mutations']=controls
        failures=[{'family':f,**r} for f,rs in positives.items() for r in rs if not r['matches']]
        report['implementation_violations']=failures
        report['unresolved_mutants']=[n for n,c in controls.items() if c['status']!='COUNTEREXAMPLE_OBSERVED']
        for f,rs in positives.items(): print('LEAN_EFFECT',f,'OBSERVED',sum(r['matches'] for r in rs),'/',len(rs),flush=True)
        for n,c in controls.items(): print('LEAN_EFFECT',n,c['status'],flush=True)
        save()
        text,names=witness_book(positives,controls)
        witness=folder/'EffectWitnesses.lean'; witness.write_text(text,encoding='utf-8')
        model=Path(__file__).with_name('EffectHistory.lean'); model_text=model.read_text(encoding='utf-8')
        model_names=re.findall(r'^#print axioms (\w+)$',model_text,re.M)
        if tuple(model_names)!=MODEL_THEOREMS: raise RuntimeError('Missing or changed inductive law inventory')
        model_file=folder/'EffectHistory.lean'; model_file.write_text(model_text,encoding='utf-8')
        save()
        if not source_only:
            report['witness_kernel']=kernel(witness,names,timeout);save()
            report['model_kernel']=kernel(model_file,['EffectHistory.'+n for n in model_names],timeout)
        # The earlier universal arithmetic and serial allocator proofs remain
        # required; their existing source links are not weakened or replaced.
        prior, meta=prior_books(root)
        report['prior_source_links']=meta['input_sha256']
        report['prior_lean_laws']={'allocator':len(prior['Allocator'][1]),'stable_hub_arithmetic':len(meta['arithmetic_laws']),
                                   'arithmetic_negative_controls':len(prior['ArithmeticCounterexamples'][1])}
        report['prior_kernels']={}
        for name,(text,expected) in prior.items():
            p=folder/(name+'.lean'); p.write_text(text,encoding='utf-8')
            if not source_only:
                report['prior_kernels'][name]=kernel(p,expected,timeout); save()
        same_prior, same_meta=prior_books(root)
        report['source_integrity']='PASS' if read_sources(root)==sources and same_prior==prior and same_meta==meta and model.read_text(encoding='utf-8')==model_text and all(sha((root/p).read_bytes())==v for p,v in report['fixture_sha256'].items()) and sha(Path(__file__).read_bytes())==report['harness_sha256'] else 'FAIL'
        ok=not errors and not failures and not report['unresolved_mutants'] and report['source_integrity']=='PASS'
        if ok and not source_only and all(report[k]['status']=='KERNEL_OK' for k in ('witness_kernel','model_kernel')) and all(k['status']=='KERNEL_OK' for k in report['prior_kernels'].values()):
            report['status']='LEAN_EFFECT_LAWS_SCOPED_OK'
        elif ok and source_only: report['status']='SOURCE_ONLY_PREPARED'
    except Exception as e:
        report['diagnostic']=f'{type(e).__name__}: {e}'
    save();print('LEAN_EFFECT',report['status'],flush=True);print('REPORT',folder/'report.json',flush=True)
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-only',action='store_true');p.add_argument('--timeout',type=int,default=180)
    args=p.parse_args(argv)
    if args.timeout<=0:p.error('timeout must be positive')
    if not args.source_only:
        from .docker_toolchain import route_campaign
        routed=route_campaign('proof_effects_lean',argv)
        if routed is not None:return routed
    r=run(ROOT,ROOT/'runtime/reports/py2bend_lean_effects'/uuid.uuid4().hex[:16],args.source_only,args.timeout)
    return 0 if r['status']=='LEAN_EFFECT_LAWS_SCOPED_OK' else 2


if __name__=='__main__':raise SystemExit(main())
