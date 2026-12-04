"""Adversarial objective gate: production effects, mutant witnesses, Lean histories.

No live services, real funds, or network I/O. Full service refinement is not
claimed. The existing B03S gate remains mandatory, not superseded by this one.
"""
from __future__ import annotations
import argparse
import ast
import base64
import json
import os
import re
from pathlib import Path
from types import SimpleNamespace
import uuid
from . import proof_effects_lean as e
from .docker_guest import atomic_json

ROOT=e.ROOT
R=e.RELAY
L=e.LEDGER
H='main_computer/stable_hub.py'
K='main_computer/stable_hub_recovery.py'
A='main_computer/slh/authenticator.py'
W='0x'+'cd'*20
U=e.UNIT

# Each objective is stated independently of a particular function. The explicit
# outstanding list prevents the narrower executable checks from implying closure.
OBJECTIVES={
 'tunnel_authority': {'prohibited':'Unauthenticated or replayed challenge publishes a tunnel', 'families':['auth'], 'unresolved':['cryptographic security and entropy across process restart','end-to-end SLH device authorization']},
 'stream_isolation': {'prohibited':'Foreign tunnel sends to or cleans up another tunnel generation', 'families':['inbound','routing','writer'], 'unresolved':['arbitrary thread interleavings','cross-process stream uniqueness']},
 'economic_backing': {'prohibited':'Charges and earnings exceed reserved or available funding', 'families':['charge','receipt','hold','atomic'], 'unresolved':['all funding and withdrawal paths','live FDB refinement and ambiguous commits','requester identity at every HTTP entry','legacy receipts without stored partition or price ceiling cannot establish historical equality of those fields']},
 'settlement_uniqueness': {'prohibited':'A charge/earning/claim yields more than one payable settlement or wrong beneficiary', 'families':['settlement','payout','http_authority'], 'unresolved':['external chain finality and reconciliation','cross-ledger global conservation','real MSK cryptographic validation and revocation']},
 'generation_fencing': {'prohibited':'Stale worker connection or recovery modifies a newer owner generation', 'families':['lease','recovery'], 'unresolved':['arbitrary concurrent owner and session updates','process crash during actual durable commit','recovery of all accepted work and payload effects']},
 'availability': {'prohibited':'An unauthorized or failed operation consumes unbounded shared resources', 'families':['writer'], 'unresolved':['admission/timer capacity across all schedules','socket, CPU and persistent storage exhaustion','starvation and liveness']},
}


def auth(m,root):
    from main_computer.slh.authenticator import generate_identity,sign_object
    priv,pub=generate_identity(); wrong,_=generate_identity()
    rows=[]
    for lab in (None,'a'*32):
        for mode in ('valid','foreign_key','old_nonce','wrong_scope','wrong_action','wrong_type','malformed'):
            relay=m.SEHRelay(slh_public_key=pub)
            # Capture the real emitted challenge. Sign a different statement
            # in negative controls; no crypto primitive is mocked.
            class Socket:
                def __init__(self): self.sent=[]; self.closes=[]
                def send(self,text): self.sent.append(json.loads(text))
                def recv(self,timeout):
                    s=dict(self.sent[0]['statement']); key=priv
                    if mode=='foreign_key': key=wrong
                    if mode=='old_nonce': s['nonce']='different-previous-challenge'
                    if mode=='wrong_scope':
                        if 'lab_id' in s: s.pop('lab_id')
                        else: s['lab_id']='a'*32
                    if mode=='wrong_action': s['action']='other.action'
                    if mode=='malformed': return 'not-json'
                    return json.dumps({'type':'wrong' if mode=='wrong_type' else 'seh.auth.proof','signature':sign_object(key,s)})
                def __iter__(self): return iter(())
                def close(self,**kw): self.closes.append(kw)
            ws=Socket(); relay._handle_slh(ws,lab_id=lab)
            actual=[relay.authenticated_slh_count,sum(x.get('type')=='seh.auth.accepted' for x in ws.sent),len(ws.closes),int(relay._slh is None and not relay._lab_slhs)]
            e.observation(rows,f'auth_{bool(lab)}_{mode}',actual,[1,1,0,1] if mode=='valid' else [0,0,1,1])
    return rows


def inbound(m,root):
    from main_computer.slh.authenticator import generate_identity,sign_object
    priv,pub=generate_identity(); rows=[]
    for lab in (None,'a'*32):
        for owner in ('current','foreign'):
            for op in ('authenticated','data','close'):
                relay=m.SEHRelay(slh_public_key=pub); sid='test-stream'; key=(lab,sid)
                observed=[]; other=object(); client=object()
                class Timer:
                    def cancel(self): observed.append('cancel')
                class Socket:
                    def send(self,text): self.challenge=json.loads(text) if 'challenge' in text else self.challenge
                    def recv(self,timeout): return json.dumps({'type':'seh.auth.proof','signature':sign_object(priv,self.challenge['statement'])})
                    def __iter__(self):
                        yield json.dumps({'id':sid,'op':op,'data':base64.b64encode(b'fixture').decode()})
                    def close(self,**kw): pass
                ws=Socket()
                relay._client_tunnels[key]=ws if owner=='current' else other
                relay._pending_clients[key]=Timer()
                if lab: relay._lab_clients[key]=client
                else: relay._clients[sid]=client
                def offer(data): observed.append('data' if data==b'fixture' else 'bad');return True
                relay._client_writers[key]=SimpleNamespace(offer=offer)
                relay._schedule_client_close=lambda c,**kw: observed.append('close' if c is client else 'wrong')
                relay._stream_event=lambda *a,**kw: None
                relay._handle_slh(ws,lab_id=lab)
                # Current tunnel may retire its timer and close its streams on
                # disconnect; a foreign generation may perform neither effect.
                if owner=='current': expected=[int(op=='data'),1,1+int(op=='close'),0,0]
                else: expected=[0,0,0,1,0]
                e.observation(rows,f'inbound_{bool(lab)}_{owner}_{op}',[observed.count('data'),observed.count('cancel'),observed.count('close'),int(key in relay._pending_clients),observed.count('bad')+observed.count('wrong')],expected)
    return rows


def money_state(s):
    d=s.load(); a=d['payout_accounts']['effect-account']; h=d.get('payout_holds',{}); c=d.get('payout_charges',{}); earn=d.get('worker_earnings',{})
    return [int(a['available_credit_wei']),int(a['held_credit_wei']),int(a['spent_credit_wei']),sum(int(x['credit_wei']) for x in h.values() if x['status']=='held'),len(c),sum(int(x['charged_credit_wei']) for x in c.values()),len(earn),sum(int(x['earned_credit_wei']) for x in earn.values()),sum(int(x.get('charge_id') not in c or c[x['charge_id']].get('worker_earning_id')!=x['earning_id'] or c[x['charge_id']].get('worker_id')!=x['worker_id']) for x in earn.values())]


def fresh(m,root,amount=5):
    s=m.InMemoryStableWorkerSessionStore(); l=e.ledger(m,root,s)
    l.fund_account(account_id='effect-account',wallet_address=e.WALLET,credits=str(amount),replace=True)
    return s,l


def spend(l,**kw):
    args=dict(account_id='effect-account',wallet_address=e.WALLET,request_id='effect-one',session_id='effect-session',run_id='effect-run',worker_id='effect-worker',worker_account_id=W,selected_price={'amount':'2','unit':'credit'},requester_max_price={'amount':'2','unit':'credit'},partition='effect-partition')
    args.update(kw);return l.spend_request_credit(**args)


def refused(m,fn):
    try: fn();return 0
    except m.StableHubWorkerSessionError: return 1


def charge(m,root):
    rows=[]
    for mode in ('direct','reserved'):
        for conflict in ('retry','session','worker','amount','foreign_hold','max_price'):
            s,l=fresh(m,root); h=e.reserve(l,2) if mode=='reserved' else None
            args={'hold_id':h['hold_id']} if h else {}
            # Independent hold must survive unrelated successful/failed charges.
            e.reserve(l,1,request='other-request')
            expected=[2*U,U,2*U,U,1,2*U,1,2*U,0]
            spend(l,**args)
            e.observation(rows,f'{mode}_{conflict}_initial',money_state(s),expected)
            changes={'retry':{},'session':{'session_id':'other-session'},'worker':{'worker_id':'other-worker'},'amount':{'selected_price':{'amount':'1','unit':'credit'}},'foreign_hold':{'hold_id':'absent'},'max_price':{'requester_max_price':{'amount':'1','unit':'credit'}}}[conflict]
            r=refused(m,lambda:spend(l,**{**args,**changes}))
            e.observation(rows,f'{mode}_{conflict}_replay',[r]+money_state(s),[int(conflict!='retry')]+expected)
    for mode in ('session','worker','request','amount','wallet'):
        s,l=fresh(m,root);h=e.reserve(l,2)
        changes={'session':{'session_id':'other-session'},'worker':{'worker_id':'other-worker'},'request':{'request_id':'other-request'},'amount':{'selected_price':{'amount':'1','unit':'credit'}},'wallet':{'wallet_address':W}}[mode]
        r=refused(m,lambda:spend(l,hold_id=h['hold_id'],**changes))
        e.observation(rows,f'hold_binding_{mode}',[r]+money_state(s),[1,3*U,2*U,0,2*U,0,0,0,0,0])
    return rows


def receipt(m,root):
    # Check the entire persisted document and original receipt on every retry.
    rows=[]
    for mode in ('direct','reserved'):
        for case in ('identical','wallet','beneficiary','run','unit','partition','cap','hold',
                     'charge_link','charge_status','charge_amount','charge_owner','earning_link','earning_owner',
                     'earning_amount','missing_earning','audit_wallet','missing_audit','legacy'):
            store,l=fresh(m,root); h=e.reserve(l,2) if mode=='reserved' else None
            args={'hold_id':h['hold_id']} if h else {}
            original=spend(l,**args)
            d=store.load(); c=d['payout_charges'][original['charge']['charge_id']]
            earning=d['worker_earnings'][original['worker_earning']['earning_id']]
            audit=next(x for x in d['bridge_audit'].values() if x['event_type']=='hub.request.charged')
            changes={'wallet':{'wallet_address':W},'beneficiary':{'worker_account_id':e.WALLET},
                     'run':{'run_id':'other-run'},'unit':{'selected_price':{'amount':'2','unit':'other'},'requester_max_price':{'amount':'2','unit':'other'}},
                     'partition':{'partition':'other-partition'},'cap':{'requester_max_price':{'amount':'3','unit':'credit'}},
                     'hold':{'hold_id':'absent'}}.get(case,{})
            if case=='charge_link':c['worker_earning_id']='incorrect'
            if case=='charge_status':c['status']='released'
            if case=='charge_amount':c['charged_credit_wei']='1'
            if case=='charge_owner':c['worker_account_id']='incorrect'
            if case=='earning_link':earning['charge_id']='incorrect'
            if case=='earning_owner':earning['worker_account_id']='incorrect'
            if case=='earning_amount':earning['earned_credit_wei']='1'
            if case=='missing_earning':d['worker_earnings'].clear()
            if case=='audit_wallet':audit['wallet_address']=W
            if case=='missing_audit':d['bridge_audit'].clear()
            if case=='legacy':
                for key in ('intent_version','partition','requester_max_price'):c.pop(key)
            store.save(d); before=store.load(); expected_success=case in ('identical','legacy')
            try:
                response=spend(l,**{**args,**changes}); accepted=1
                same=int(response['idempotent'] is True and response['charge']==c and response['worker_earning']==earning)
            except m.StableHubWorkerSessionError:accepted=0;same=0
            e.observation(rows,f'{mode}_{case}',[accepted,same,int(store.load()==before)],[int(expected_success),int(expected_success),1])
    for case in ('missing','released','foreign','amount'):
        store,l=fresh(m,root); h=e.reserve(l,2); spend(l,hold_id=h['hold_id'])
        d=store.load(); committed=d['payout_holds'][h['hold_id']]
        if case=='missing':d['payout_holds'].clear()
        elif case=='released':committed['status']='released'
        elif case=='foreign':committed['account_id']='foreign'
        else:committed['credit_wei']='1'
        store.save(d);before=store.load()
        e.observation(rows,'committed_hold_'+case,[refused(m,lambda:spend(l,hold_id=h['hold_id'])),int(store.load()==before)],[1,1])
    store,l=fresh(m,root);before=store.load()
    e.observation(rows,'initial_foreign_wallet',[refused(m,lambda:spend(l,wallet_address=W)),int(store.load()==before)],[1,1])
    store,l=fresh(m,root);spend(l);d=store.load();d['payout_charges'].clear();store.save(d);before=store.load()
    e.observation(rows,'orphan_earning',[refused(m,lambda:spend(l)),int(store.load()==before)],[1,1])
    return rows


def settlement(m,root):
    rows=[]
    for mode in ('foreign_claim','duplicate_earning','new_claim_key','foreign_batch','duplicate_claim','new_batch_key','settle_retry','settle_conflict'):
        s,l=fresh(m,root); payment=spend(l); eid=payment['worker_earning']['earning_id']
        claim=lambda **kw:l.record_worker_claim(**{**dict(worker_id=W,earning_ids=[eid],idempotency_key='claim-one'),**kw})
        if mode=='foreign_claim':
            r=refused(m,lambda:claim(worker_id=e.WALLET));e.observation(rows,mode,[r,len(s.load().get('worker_claims',{}))],[1,0]);continue
        c=claim(earning_ids=[eid,eid] if mode=='duplicate_earning' else [eid]); cid=c['claim_id']
        if mode=='new_claim_key': claim(idempotency_key='claim-two')
        d=s.load();claims=d.get('worker_claims',{});
        e.observation(rows,mode+'_claim',[len(claims),sum(int(x['claimed_credit_wei']) for x in claims.values()),sum(len(x['earning_ids']) for x in claims.values())],[1,2*U,1])
        batch=lambda **kw:l.create_worker_settlement_batch(**{**dict(worker_id=W,claim_ids=[cid],idempotency_key='batch-one'),**kw})
        if mode in ('foreign_batch','duplicate_claim'):
            r=refused(m,lambda:batch(**({'worker_id':e.WALLET} if mode=='foreign_batch' else {'claim_ids':[cid,cid]})))
            e.observation(rows,mode,[r,len(s.load().get('payout_settlements',{}))],[1,0]);continue
        b=batch();bid=b['batch_id']
        if mode=='new_batch_key':
            r=refused(m,lambda:batch(idempotency_key='batch-two'));e.observation(rows,mode,[r,len(s.load()['payout_settlements'])],[1,1])
        l.settle_worker_settlement_batch(batch_id=bid,settlement_reference='trusted-reference',idempotency_key='settle-one')
        if mode in ('settle_retry','settle_conflict'):
            r=refused(m,lambda:l.settle_worker_settlement_batch(batch_id=bid,settlement_reference='trusted-reference' if mode=='settle_retry' else 'different-reference',idempotency_key='settle-one'))
            e.observation(rows,mode,[r],[int(mode=='settle_conflict')])
        d=s.load(); a=d.get('payout_accounts',{}).get(W,{}); batches=d['payout_settlements']
        e.observation(rows,mode+'_paid',[int(a.get('available_credit_wei',0)),len(batches),sum(int(x['total_credit_wei_published']) for x in batches.values() if x['status']=='settled')],[2*U,1,2*U])
    return rows


def http_authority(m,root):
    # Actual HTTP methods, stubbed MSK validation and transport. No HTTP socket.
    # Cryptographic validation is explicitly a separate external obligation.
    rows=[]
    for route in ('claim','settlement','bridge_payout'):
        for mode in ('valid','invalid','wrong_wallet','wrong_account','assert_settled'):
            calls=[]; responses=[]
            validation={'valid':mode!='invalid','wallet_address':e.WALLET if mode=='wrong_wallet' else W,'account_id':e.WALLET if mode=='wrong_account' else W}
            class Stub:
                _validate_worker_payout_authorization=m.StableHubRequestHandler._validate_worker_payout_authorization
                def _read_json(self): return {'settlement_reference':'untrusted-reference'} if mode=='assert_settled' else {}
                def _send_json(self,status,body): responses.append(status)
            stub=Stub()
            def action(**kw): calls.append(kw);return {}
            stub.server=SimpleNamespace(multisession_key_service=SimpleNamespace(validate_key=lambda _:validation),payout_ledger_directory=SimpleNamespace(record_worker_claim=action,create_worker_settlement_batch=action,request_bridge_payout=action),hub=SimpleNamespace(hub_id='fixture'),topology=SimpleNamespace(cluster_id='fixture'))
            getattr(m.StableHubRequestHandler,'_handle_worker_'+('payout_'+route if route!='bridge_payout' else route))(stub,W)
            ok=mode=='valid' or (mode=='assert_settled' and route!='settlement')
            e.observation(rows,f'http_{route}_{mode}',[len(calls),responses[0],int(bool(calls) and calls[0].get('worker_id')==W)],[1,200,1] if ok else [0,400 if mode=='assert_settled' else 403,0])
    return rows


def owners(m,root):
    from main_computer.stable_hub_topology import load_stable_hub_topology
    t=load_stable_hub_topology(root/e.FIXTURES[0]);s=m.InMemoryStableWorkerSessionStore()
    return s,[m.StableHubWorkerSessionDirectory(topology=t,hub_id='dev-hub'+str(i),store=s) for i in (1,2)]


def connect(d,c): return d.record_connected(worker_id='effect-worker',connection_id=c,multisession_key_id='fixture',wallet_address=W,account_id=W)


def lease(m,root):
    rows=[]
    for mode in ('old_pong','old_close','foreign_pong','foreign_close','closed_pong','valid_pong'):
        s,(a,b)=owners(m,root);connect(a,'old');connect(b,'new');before=b.get_owner('effect-worker')
        if mode=='closed_pong':b.record_closed(worker_id='effect-worker',connection_id='new');before=b.get_owner('effect-worker')
        who=a if mode.startswith('foreign') else b;cid='old' if mode.startswith('old') else 'new'
        fn=who.record_pong if mode.endswith('pong') else who.record_closed
        r=refused(m,lambda:fn(worker_id='effect-worker',connection_id=cid));after=b.get_owner('effect-worker')
        expected_refusal=int(mode.endswith('pong') and mode!='valid_pong')
        e.observation(rows,mode,[r,int(after['connection_id']=='new'),after['lease_epoch'],int(after['status']=='live'),int(after==before) if mode!='valid_pong' else int({k:v for k,v in after.items() if k!='last_pong_at'}=={k:v for k,v in before.items() if k!='last_pong_at'} and after['last_pong_at']>=before['last_pong_at'])],[expected_refusal,1,2,int(mode!='closed_pong'),1])
    return rows


def recovery(m,root):
    from main_computer import stable_hub_worker_sessions as lm
    from datetime import datetime,timezone,timedelta
    rows=[]
    for mode in ('old_connection','old_epoch','recent','expired','expired_retry'):
        s,(a,b)=owners(lm,root);connect(a,'old');connect(b,'new');before=b.get_owner('effect-worker')
        now=datetime.now(timezone.utc)+timedelta(hours=2 if mode!='recent' else 0)
        server=SimpleNamespace(worker_session_directory=b,worker_market_directory=SimpleNamespace(store=s),accepted_work_session_directory=SimpleNamespace(store=s),payout_ledger_directory=SimpleNamespace(store=s),topology=b.topology,hub=b.hub,get_live_worker_session=lambda _:None)
        args=dict(worker_id='effect-worker',connection_id='old' if mode=='old_connection' else 'new',lease_epoch=1 if mode=='old_epoch' else 2,now=now)
        out=m.recover_expired_worker_lease(server,**args)
        if mode=='expired_retry':out=m.recover_expired_worker_lease(server,**args)
        after=b.get_owner('effect-worker');ok=mode.startswith('expired')
        e.observation(rows,mode,[int(out['recovered']),int(after['status']=='closed'),after['lease_epoch'],int(after['connection_id']=='new'),int(after==before) if not ok else 0],[int(ok),int(ok),2,1,int(not ok)])
    return rows

FAMILIES={'auth':(R,auth),'inbound':(R,inbound),'charge':(L,charge),'receipt':(L,receipt),'settlement':(L,settlement),'http_authority':(H,http_authority),'lease':(L,lease),'recovery':(K,recovery)}
MUTANTS=(
 ('replay_substitutes_hold', 'receipt', 'main_computer/stable_hub_worker_sessions.py', '                if existing_charge.get("hold_id") != hold_id:', '                hold_id = existing_charge.get("hold_id")\n                if existing_charge.get("hold_id") != hold_id:'),
 ('replay_charge_link_ignored', 'receipt', 'main_computer/stable_hub_worker_sessions.py', 'or existing_charge.get("worker_earning_id") != earning_id', 'or False'),
 ('replay_charge_status_ignored', 'receipt', 'main_computer/stable_hub_worker_sessions.py', 'or existing_charge.get("status") != "charged"', 'or False'),
 ('replay_charge_amount_ignored', 'receipt', 'main_computer/stable_hub_worker_sessions.py', 'or existing_charge.get("charged_credit_wei") != str(amount_wei)', 'or False'),
 ('replay_charge_fields_ignored', 'receipt', 'main_computer/stable_hub_worker_sessions.py', 'if existing_charge.get(field) != value:', 'if False:'),
 ('replay_earning_fields_ignored', 'receipt', 'main_computer/stable_hub_worker_sessions.py', 'if existing_earning.get(field) != value:', 'if False:'),
 ('replay_earning_link_ignored', 'receipt', 'main_computer/stable_hub_worker_sessions.py', 'or existing_earning.get("charge_id") != charge_id', 'or False'),
 ('replay_earning_amount_ignored', 'receipt', 'main_computer/stable_hub_worker_sessions.py', 'or existing_earning.get("earned_credit_wei") != str(amount_wei)', 'or False'),
 ('replay_partition_ignored', 'receipt', 'main_computer/stable_hub_worker_sessions.py', 'or existing_charge.get("partition") != str(partition)', 'or False'),
 ('replay_cap_ignored', 'receipt', 'main_computer/stable_hub_worker_sessions.py', 'or existing_charge.get("requester_max_price") != dict(max_price or {})', 'or False'),
 ('replay_wallet_ignored', 'receipt', 'main_computer/stable_hub_worker_sessions.py', 'audit.get("wallet_address") != normalize_address(wallet_address)', 'False'),
 ('replay_hold_status_ignored', 'receipt', 'main_computer/stable_hub_worker_sessions.py', 'or committed_hold.get("status") != "charged"', 'or False'),
 ('replay_hold_owner_ignored', 'receipt', 'main_computer/stable_hub_worker_sessions.py', 'or committed_hold.get("account_id") != clean_account', 'or False'),
 ('replay_hold_amount_ignored', 'receipt', 'main_computer/stable_hub_worker_sessions.py', 'or committed_hold.get("credit_wei") != str(amount_wei)', 'or False'),
 ('initial_wallet_ignored', 'receipt', 'main_computer/stable_hub_worker_sessions.py', 'if normalize_address(account.get("wallet_address") or account.get("owner_address") or "") != normalize_address(wallet_address):', 'if False:'),
 ('orphan_earning_ignored', 'receipt', 'main_computer/stable_hub_worker_sessions.py', '            if isinstance(existing_earning, dict):\n                raise StableHubWorkerSessionError("request_charge_earning_inconsistent")', '            if False:\n                raise StableHubWorkerSessionError("request_charge_earning_inconsistent")'),
 ('auth_signature_ignored','auth',R,"or not verify_object(\n                    self.slh_public_key, statement, result.get('signature', ''))",'or False'),
 ('inbound_owner_ignored','inbound',R,'if self._client_tunnels.get((lab_id, sid)) is not ws:', 'if False:'),
 ('cleanup_foreign_timer','inbound',R,'if self._client_tunnels.get(key) is ws]','if True]'),
 ('charge_missing_earning','charge',L,'data.setdefault("worker_earnings", {})[earning_id] = earning','pass'),
 ('charge_wrong_amount','charge',L,'spent_credit_wei=int(account.get("spent_credit_wei", "0") or 0) + amount_wei,','spent_credit_wei=int(account.get("spent_credit_wei", "0") or 0),'),
 ('charge_hold_wrong_worker','charge',L,'or str(reservation.get("worker_id")) != worker_id','or False'),
 ('claim_foreign_worker','settlement',L,'if not isinstance(earning, dict) or earning.get("worker_id") != worker_id:', 'if not isinstance(earning, dict):'),
 ('claim_reuse','settlement',L,'if earning.get("claim_status") != "unclaimed" or earning.get("status") != "earned":','if earning.get("status") != "earned":'),
 ('batch_duplicate_claim','settlement',L,'if len(selected_ids) != len(set(selected_ids)):', 'if False:'),
 ('batch_reuse','settlement',L,'if claim_id in already_batched or str(claim.get("settlement_status") or "not_settled") != "not_settled":','if False:'),
 ('http_account_binding','http_authority',H,'if account_id != worker_id or str(validation.get("account_id") or "") != account_id:', 'if False:'),
 ('http_invalid_msk','http_authority',H,'if validation.get("valid") is not True:\n            raise StableHubWorkerSessionError("worker_payout_msk_invalid")','if False:\n            raise StableHubWorkerSessionError("worker_payout_msk_invalid")'),
 ('http_self_finalize_guard','http_authority',H,'if any(field in body for field in (\n                "settle", "settlement_reference", "settlement_tx_hash",\n                "settlement_proof", "settlement_proof_id", "chain_execution",\n            )):', 'if False:'),
 ('lease_closed_pong','lease',L,'if record.get("status") != "live":\n                raise StableHubWorkerSessionError("worker_owner_lease_fenced")','if False:\n                raise StableHubWorkerSessionError("worker_owner_lease_fenced")'),
 ('lease_stale_close','lease',L,'if record.get("connection_id") != connection_id:\n                return dict(record)\n            if record.get("owner_hub_id") != self.hub.hub_id:', 'if False:\n                return dict(record)\n            if record.get("owner_hub_id") != self.hub.hub_id:'),
 ('recovery_stale_epoch','recovery',K,'or int(owner.get("lease_epoch") or 0) != lease_epoch','or False'),
 ('recovery_recent','recovery',K,'if not _expired(owner, now=moment, lease_seconds=lease_seconds):','if False:'),
)


def evaluate(root,sources):
    # Keep prior harness untouched; use its oracle and isolated-module protocol.
    positives={};controls={};errors={}
    for family,(rel,fn) in FAMILIES.items():
        try:
            with e.loaded(rel,sources[rel],root) as m: positives[family]=fn(m,root)
        except Exception as exc: errors[family]=f'{type(exc).__name__}: {exc}';positives[family]=[]
    for name,family,rel,old,new in MUTANTS:
        text=sources[rel]
        if text.count(old)!=1:
            controls[name]={'status':'MUTATION_TARGET_DRIFT','occurrences':text.count(old)};continue
        try:
            with e.loaded(rel,text.replace(old,new,1),root) as m: rows=FAMILIES[family][1](m,root)
            if [(r['name'],r['expected']) for r in rows]!=[(r['name'],r['expected']) for r in positives[family]]:raise RuntimeError('oracle/input inventory changed')
            counter=[r for r in rows if not r['matches'] and next(p for p in positives[family] if p['name']==r['name'])['matches']]
            controls[name]={'status':'COUNTEREXAMPLE_OBSERVED' if counter else 'SURVIVED','family':family,'source':rel,'counterexamples':counter,'mutation_sha256':e.sha(text.replace(old,new,1).encode())}
        except Exception as exc:controls[name]={'status':'EXECUTION_ERROR_NOT_COUNTEREXAMPLE','diagnostic':f'{type(exc).__name__}: {exc}'}
    return positives,controls,errors

THEOREMS=('initial','preserves','history','no_unbacked_payment','fabricated_earning','duplicated_claim','duplicated_batch','duplicated_payment','no_foreign_owner','no_foreign_scope','no_stale_generation','no_revoked_authority','foreign_fence_inert','stale_fence_inert','fence_never_resurrects','replay_binds_reservation','changed_reservation_rejected','receipt_exact_intent','receipt_identical','receipt_conflicting_intent','receipt_beneficiary_binding','receipt_wallet_binding','receipt_hold_binding')
EXPECTED_COUNTS={'auth':14,'inbound':12,'charge':29,'receipt':44,'settlement':18,'http_authority':15,'lease':6,'recovery':5}

# Function-level census, not a claim of complete dataflow or semantic coverage.
# Include the service HTTP, authentication, recovery, storage, bridge, network
# and worker modules, so changes cannot disappear behind the test enrollment.
ENROLLED={R:{'_handle_slh':['auth','inbound'],'_send_slh':['prior:routing'],'_handle_client':['prior:allocator (partial)']},L:{'create_hold':['prior:hold','prior:atomic'],'release_hold':['prior:hold'],'spend_request_credit':['charge','receipt'],'record_worker_claim':['settlement'],'create_worker_settlement_batch':['settlement'],'settle_worker_settlement_batch':['settlement'],'request_bridge_payout':['prior:payout'],'record_connected':['lease','recovery'],'record_pong':['lease'],'record_closed':['lease']},H:{'_validate_worker_payout_authorization':['http_authority'],'_handle_worker_payout_claim':['http_authority'],'_handle_worker_payout_settlement':['http_authority'],'_handle_worker_bridge_payout':['http_authority']},K:{'recover_expired_worker_lease':['recovery']},e.WRITER:{'offer':['prior:writer'],'_run':['prior:writer'],'close':['prior:writer']}}

def inventory(root):
    base=root/'main_computer'
    paths=set(base.glob('stable_hub*.py'))|set(base.glob('hub_credit*.py'))|set(base.glob('hub_bridge*.py'))|set(base.glob('hub_security*.py'))|set(base.glob('hub_worker*.py'))|set(base.glob('hub_http*.py'))|set((base/'seh').glob('*.py'))|set((base/'slh').glob('*.py'))
    paths={p for p in paths if not p.name.startswith('proof') and p.name!='__init__.py'}
    rows=[];hashes={}
    for path in sorted(paths):
        rel=path.relative_to(root).as_posix(); raw=path.read_bytes(); hashes[rel]=e.sha(raw)
        tree=ast.parse(raw,filename=rel)
        for node in ast.walk(tree):
            if not isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):continue
            # Conservative candidate census: every function included. Signals
            # are prioritization aids, never a reason to exclude a function.
            signals=sorted({n.attr for n in ast.walk(node) if isinstance(n,ast.Attribute) and n.attr in {'save','atomic','send','close','verify','release','reserve','commit','pop','append','clear','write','request','validate_key','setdefault'}})
            enrollment=ENROLLED.get(rel,{}).get(node.name,[])
            rows.append({'source':rel,'name':node.name,'line':node.lineno,'effect_signals':signals,'evidence':enrollment,'coverage':'PARTIAL_WITNESSES' if enrollment else 'UNREVIEWED'})
    return {'files':hashes,'functions':rows,'unreviewed':sum(r['coverage']=='UNREVIEWED' for r in rows),'semantic_closure':'NOT_ESTABLISHED'}


def sources(root):return {p:(root/p).read_text(encoding='utf-8-sig') for p in {x[0] for x in FAMILIES.values()}}


def run(root,folder,source_only=False,timeout=180):
    folder.mkdir(parents=True,exist_ok=False)
    report={'schema':'py2bend.adversarial-laws.v1','status':'NOT_OK','production_promotion':False,'whole_service_proof':'NOT_ESTABLISHED','source_to_model_universal_refinement':'NOT_ESTABLISHED','objectives':OBJECTIVES,'execution_mode':'SOURCE_ONLY' if source_only else 'LEAN_KERNEL','kernel_certified':False,'image_id':os.environ.get('PY2BEND_IMAGE_ID')}
    def save():atomic_json(folder/'report.json',report)
    try:
        report['inventory']=inventory(root);s=sources(root)
        evidence_files=(Path(__file__),Path(__file__).with_name('AdversarialHistory.lean'),Path(e.__file__),Path(e.__file__).with_name('EffectHistory.lean'),*(root/p for p in e.FIXTURES))
        pins={str(p):e.sha(p.read_bytes()) for p in evidence_files};report['evidence_sha256']=pins
        print('LEAN_ADVERSARIAL INVENTORY',len(report['inventory']['files']),'files',len(report['inventory']['functions']),'functions',flush=True)
        positives,controls,errors=evaluate(root,s)
        report.update(production=positives,mutations=controls,observation_errors=errors)
        report['implementation_violations']=[{'family':f,**r} for f,rs in positives.items() for r in rs if not r['matches']]
        report['unresolved_mutants']=[n for n,c in controls.items() if c['status']!='COUNTEREXAMPLE_OBSERVED']
        report['inventory_match']={k:len(v) for k,v in positives.items()}==EXPECTED_COUNTS
        for f,rs in positives.items():print('LEAN_ADVERSARIAL',f,sum(r['matches'] for r in rs),'/',len(rs),flush=True)
        for row in report['implementation_violations']:print('LEAN_ADVERSARIAL IMPLEMENTATION_VIOLATION',row['family'],row['name'],flush=True)
        for n,c in controls.items():print('LEAN_ADVERSARIAL',n,c['status'],flush=True)
        save()
        # A failing production witness is positively certified as inequality;
        # it can never be treated as a successful production law.
        text,names=e.witness_book(positives,controls)
        for family,rows in positives.items():
            for i,row in enumerate(rows):
                if not row['matches']:
                    old=f'production_{family}_{i}';new=f'violation_{family}_{i}'
                    text=re.sub(r'\b'+old+r'\b',new,text);names=[n.replace('.'+old,'.'+new) if n.endswith('.'+old) else n for n in names]
        book=folder/'AdversarialWitnesses.lean';book.write_text(text,encoding='utf-8')
        model=folder/'AdversarialHistory.lean';model.write_bytes(Path(__file__).with_name(model.name).read_bytes())
        if tuple(re.findall(r'^#print axioms (\w+)$',model.read_text(encoding='utf-8'),re.M))!=THEOREMS:raise RuntimeError('Model theorem inventory drift')
        if not source_only:
            report['witness_kernel']=e.kernel(book,names,timeout);save()
            report['model_kernel']=e.kernel(model,['AdversarialHistory.'+n for n in THEOREMS],timeout);save()
        # Re-run the prior gate, including its prior Lean proofs. Do not trust a
        # previous receipt or suppress this run if the new laws find a defect.
        prior=e.run(root,folder/'prior_effects',source_only,timeout)
        report['prior_status']=prior['status'];report['prior_report']='prior_effects/report.json'
        report['source_integrity']='PASS' if inventory(root)==report['inventory'] and sources(root)==s and all(e.sha(Path(p).read_bytes())==h for p,h in pins.items()) else 'FAIL'
        ok=not errors and report['inventory_match'] and not report['unresolved_mutants'] and report['source_integrity']=='PASS'
        if not source_only:
            report['kernel_certified']=all(report[k]['status']=='KERNEL_OK' for k in ('model_kernel','witness_kernel')) and prior['status']=='LEAN_EFFECT_LAWS_SCOPED_OK'
            ok=ok and report['kernel_certified']
        else:ok=ok and prior['status']=='SOURCE_ONLY_PREPARED'
        if ok and report['implementation_violations']:report['status']='IMPLEMENTATION_VIOLATIONS_DETECTED'
        elif ok:report['status']='SOURCE_ONLY_PREPARED' if source_only else 'LEAN_ADVERSARIAL_LAWS_SCOPED_OK'
    except Exception as exc:report['diagnostic']=f'{type(exc).__name__}: {exc}'
    save();print('LEAN_ADVERSARIAL',report['status'],'kernel_certified='+str(report['kernel_certified']),'whole_service_proof=NOT_ESTABLISHED',flush=True);print('REPORT',folder/'report.json',flush=True)
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-only',action='store_true');p.add_argument('--timeout',type=int,default=180);args=p.parse_args(argv)
    if args.timeout<=0:p.error('timeout must be positive')
    if not args.source_only:
        from .docker_toolchain import route_campaign
        routed=route_campaign('proof_adversarial_lean',argv)
        if routed is not None:return routed
    r=run(ROOT,ROOT/'runtime/reports/py2bend_lean_adversarial'/uuid.uuid4().hex[:16],args.source_only,args.timeout)
    return 0 if r['status']=='LEAN_ADVERSARIAL_LAWS_SCOPED_OK' else 2

if __name__=='__main__':raise SystemExit(main())
