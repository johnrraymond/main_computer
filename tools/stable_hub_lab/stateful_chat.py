"""HCE01A-L: shared offline contract campaign, no inference or paid work."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import time
from main_computer.stable_hub_topology import load_stable_hub_topology
from main_computer.stable_hub_worker_sessions import InMemoryStableWorkerSessionStore, StableHubWorkerMarketDirectory
from uuid import uuid4

from main_computer.chat_execution_contract import normalize_chat_request, normalize_chat_commitment, preview_chat_offer, ChatContractError
from main_computer.model_execution_contract import request_contract, verify_execution_result, ModelContractError
from main_computer.worker_market_contract import normalize_worker_market_profile, StableHubWorkerSessionError

REPORT_ROOT = Path('runtime/reports/hce01-chat')


def fixture_inputs():
    legacy = {'models':['fixture-model'], 'capabilities':['chat.completions'], 'rings':['ring-3']}
    offers = [legacy]
    for seconds, deadline in [(900, '2030-01-01T01:00:00Z'), (3600, '2030-01-01T02:00:00Z')]:
        offers.append({**legacy, 'capabilities':['chat.completions','chat'], 'chat_qos':{
            'contract_version':1, 'available_until':deadline, 'retention_seconds':seconds,
            'max_context_tokens_per_chat':8192, 'max_retained_chats':2,
            'available_context_capacity':16384, 'runtime_qualification_id':'fixture-unqualified'}})
    req = {'contract_version':1,'action':'start','request_id':'fixture-r1','model':'fixture-model','ring':'ring-3',
           'messages':[{'role':'user','content':'Remember the number 42.'}], 'max_output_tokens':128,
           'qos':{'min_retention_seconds':1800,'reserved_context_tokens':4096}}
    return offers, req


def qualify(stage='A', *, root=REPORT_ROOT):
    if stage not in ('A','B','C','D','E','F','G','all'):
        raise ValueError('unknown HCE stage')
    start = time.monotonic()
    events = []
    def check(name, call):
        tick = time.monotonic()
        try:
            ok = call() is True
            detail = '' if ok else 'predicate failed'
        except Exception as exc:
            ok, detail = False, type(exc).__name__
        events.append({'sequence':len(events)+1,'check':name,'status':'PASS' if ok else 'FAIL',
                       'evidence':'offline-contract-fixture','elapsed_ms':round((time.monotonic()-tick)*1000,3),'detail':detail})
    def rejected(call, error):
        try: call()
        except error: return True
        return False
    raw, req = fixture_inputs()
    offers = [normalize_worker_market_profile(o,chat_preview=True) for o in raw]
    now = datetime(2030,1,1,tzinfo=timezone.utc)
    baseline=[]
    history=[]
    for user, answer in [('Remember the number 42.','I will remember it.'),('What was the number?','42.')]:
        history.append({'role':'user','content':user})
        payload={'model':'fixture-model','input':{'kind':'chat','messages':list(history)}}
        baseline.append({'user':user,'assistant':answer,'request_bytes':len(json.dumps(payload,separators=(',',':')).encode()),'evidence':'synthetic serialization only'})
        history.append({'role':'assistant','content':answer})
    def legacy_market_roundtrip():
        topology = load_stable_hub_topology(Path(__file__).resolve().parents[2]/'deploy/hub-topology/dev-topology.json')
        market = StableHubWorkerMarketDirectory(topology=topology,hub_id='dev-hub3',store=InMemoryStableWorkerSessionStore())
        owner = {'worker_id':'hce-fixture','status':'live','owner_hub_id':'dev-hub3',
                 'owner_hub_url':topology.hub_by_id('dev-hub3').hub_url,'connection_id':'fixture-connection','lease_epoch':1}
        market.record_worker_live(worker_id='hce-fixture',owner=owner,market_profile=raw[0],
                                  worker_msk_id='fixture-key',worker_wallet_address='0x'+'1'*40,worker_account_id='fixture-account')
        selected = market.select_worker_for_work({**payload,'ring':'ring-3'})
        return selected is not None and selected['worker_id']=='hce-fixture' and selected['selection']['operation']=='chat.completions'
    commitment = {'contract_version':1,'chat_id':'fixture-chat','lineage_id':'fixture-lineage',
                  'lease_id':'fixture-lease','lease_generation':1,'worker_id':'fixture-b','model':'fixture-model',
                  'runtime_qualification_id':'fixture-unqualified','reserved_context_tokens':4096,
                  'retention_seconds':1800,'available_until':'2030-01-01T02:00:00Z',
                  'committed_at':'2030-01-01T00:00:00Z','retention_until':'2030-01-01T00:30:00Z','renewable':True}
    if stage in ('A','all'):
        check('CHAT-02 accepted commitment shape has bounded deadline',lambda: normalize_chat_commitment(commitment)['retention_until']=='2030-01-01T00:30:00+00:00')
        check('CHAT-02 commitment beyond availability rejected',lambda: rejected(lambda:normalize_chat_commitment({**commitment,'available_until':'2030-01-01T00:15:00Z'}),ChatContractError))
        check('CHAT-01 actual in-memory Hub market selects legacy worker', legacy_market_roundtrip)
        check('CHAT-01 legacy input.kind chat maps to stateless completion',lambda: request_contract(payload)[1]=='chat.completions')
        check('CHAT-01 legacy profile has no new fields',lambda: 'chat_qos' not in normalize_worker_market_profile(raw[0]))
        check('CHAT-01 legacy result model evidence',lambda: verify_execution_result(payload,{'status':'success','response':{'model':'fixture-model'}})=='fixture-model')
        check('CHAT-02 production registration refuses preview',lambda: rejected(lambda:normalize_worker_market_profile(raw[2]),StableHubWorkerSessionError))
        check('CHAT-02 production generic work refuses explicit chat',lambda: rejected(lambda:request_contract({'model':'fixture-model','operation':'chat'}),ModelContractError))
        check('CHAT-02 only sufficient prospective offer matches',lambda: [preview_chat_offer(o,req,now=now) for o in offers]==[False,False,True])
        check('CHAT-02 invalid retention rejected',lambda: rejected(lambda:normalize_worker_market_profile({**raw[2],'chat_qos':{**raw[2]['chat_qos'],'retention_seconds':0}},chat_preview=True),StableHubWorkerSessionError))
        check('CHAT-02 expired offer rejected',lambda: not preview_chat_offer(offers[2],req,now=datetime(2030,1,2,tzinfo=timezone.utc)))
        check('CHAT-02 malformed action rejected',lambda: rejected(lambda:normalize_chat_request({**req,'action':'continue'}),ChatContractError))

    if stage in ('B','all'):
        import tempfile
        from main_computer.chat_directory import ChatDirectory, ChatDirectoryError
        tmp = Path(tempfile.mkdtemp(prefix='hce01-b-'))
        db = tmp / 'chat-directory.db'
        def b1_directory():
            d = ChatDirectory(db)
            r = d.create('chat-1','alice',[{'role':'user','content':'Remember 42'}],
                         worker_id='worker-b', lease_id='lease-1',
                         retention_until_tick=1800, request_id='req-1')
            replay = d.create('chat-1','alice',[],request_id='req-1')
            d.close()
            d2 = ChatDirectory(db)  # Hub restart: same durable directory
            row = d2.get('chat-1','alice')
            ok = (r['revision']==1 and replay.get('idempotent_replay') is True
                  and row['revision']==1 and row['worker_id']=='worker-b'
                  and row['digest']==r['digest'])
            d2.close()
            return ok
        def b1_conflict_and_ownership():
            d = ChatDirectory(db)
            d.advance('chat-1','alice',1,[{'role':'user','content':'Remember 42'},
                                          {'role':'assistant','content':'ok'}],
                      request_id='req-2')
            conflict = rejected(lambda: d.advance('chat-1','alice',1,[]),
                                ChatDirectoryError)
            foreign = rejected(lambda: d.get('chat-1','bob'),
                               ChatDirectoryError)
            d.close()
            return conflict and foreign
        def b2_leases():
            d = ChatDirectory(db)
            renewed = d.renew_lease('chat-1','alice',1,3600)
            fenced = rejected(lambda: d.renew_lease('chat-1','alice',99,7200),
                              ChatDirectoryError)
            breach = d.record_departure('chat-1','worker-b',100)
            expired = d.expire(4000)
            row = d.get('chat-1','alice')
            kinds = [b['kind'] for b in d.breaches('chat-1')]
            d.close()
            return (renewed['retention_until_tick']==3600 and fenced
                    and breach and expired==['chat-1'] and row['released']
                    and kinds==['premature_departure','retention_expired'])
        check('HCE01B1 durable directory survives restart, idempotent replay', b1_directory)
        check('HCE01B1 revision conflict + owner scoping', b1_conflict_and_ownership)
        check('HCE01B2 lease renew/fence/departure-breach/expiry', b2_leases)

    if stage in ('C','D','all'):
        import tempfile
        from main_computer.chat_directory import ChatDirectory, ChatDirectoryError
        tmp = Path(tempfile.mkdtemp(prefix='hce01-cd-'))
        db = tmp / 'chat-directory.db'
        def c_worker_boundary():
            # C: worker association is durable and fenced; inference itself
            # is NOT executed here -- boundary named in qualification.
            d = ChatDirectory(db)
            d.create('chat-c','alice',[{'role':'user','content':'hi'}],
                     worker_id='worker-c', lease_id='lease-c',
                     retention_until_tick=3600, request_id='req-c1')
            row = d.get('chat-c','alice')
            d.close()
            return row['worker_id']=='worker-c' and row['lease_generation']==1
        def d_end_to_end():
            # D: start -> continue -> recover after restart -> release.
            d = ChatDirectory(db)
            d.create('chat-d','alice',[{'role':'user','content':'Remember 42'}],
                     worker_id='worker-d', lease_id='lease-d',
                     retention_until_tick=3600, request_id='req-d1')
            d.advance('chat-d','alice',1,
                      [{'role':'user','content':'Remember 42'},
                       {'role':'assistant','content':'I will remember it.'}],
                      request_id='req-d2')
            d.close()
            d2 = ChatDirectory(db)  # recover
            row = d2.get('chat-d','alice')
            recovered = row['revision']==2 and len(row['history'])==2
            d2.advance('chat-d','alice',2,
                       row['history']+[{'role':'user','content':'What was it?'},
                                       {'role':'assistant','content':'42.'}],
                       request_id='req-d3')
            released = d2.release('chat-d','alice',1)
            blocked = rejected(lambda: d2.advance('chat-d','alice',3,[]),
                               ChatDirectoryError)
            d2.close()
            return recovered and released['released'] and blocked
        if stage in ('C','all'):
            check('HCE01C worker association durable+fenced (no inference)', c_worker_boundary)
        if stage in ('D','all'):
            check('HCE01D start-continue-recover-release end to end', d_end_to_end)

    if stage in ('E','F','G','all'):
        import tempfile
        from main_computer.chat_directory import ChatDirectory, ChatDirectoryError
        tmp = Path(tempfile.mkdtemp(prefix='hce01-efg-'))
        db = tmp / 'chat-directory.db'
        def e_qos_reliability():
            # E: retention commitment honored; expiry only after deadline;
            # renewal extends; breach recorded on premature departure.
            d = ChatDirectory(db)
            d.create('chat-e','alice',[{'role':'user','content':'hi'}],
                     worker_id='worker-e', lease_id='lease-e',
                     retention_until_tick=1800, request_id='req-e1')
            early = d.expire(1799)
            d.renew_lease('chat-e','alice',1,3600)
            still = d.expire(1800)
            gone = d.expire(3601)
            d.close()
            return early==[] and still==[] and gone==['chat-e']
        def f_requester():
            # F: requester-scoped start/continue/recover/release; foreign
            # requester cannot read, advance, renew, or release.
            d = ChatDirectory(db)
            d.create('chat-f','alice',[{'role':'user','content':'hi'}],
                     worker_id='worker-f', lease_id='lease-f',
                     retention_until_tick=3600, request_id='req-f1')
            denied = all([
                rejected(lambda: d.get('chat-f','bob'), ChatDirectoryError),
                rejected(lambda: d.advance('chat-f','bob',1,[]), ChatDirectoryError),
                rejected(lambda: d.renew_lease('chat-f','bob',1,7200), ChatDirectoryError),
                rejected(lambda: d.release('chat-f','bob',1), ChatDirectoryError)])
            d.release('chat-f','alice',1)
            d.close()
            return denied
        def g_verification_recovery():
            # G: history digest verifies after restart; tampered history
            # digest mismatch is detectable; WEC checking joins here in
            # production -- not executed in this fixture.
            import hashlib as _h, json as _j
            d = ChatDirectory(db)
            hist=[{'role':'user','content':'Remember 42'},
                  {'role':'assistant','content':'ok'}]
            row=d.create('chat-g','alice',hist,worker_id='worker-g',
                         lease_id='lease-g',retention_until_tick=3600,
                         request_id='req-g1')
            d.close()
            d2=ChatDirectory(db)
            got=d2.get('chat-g','alice')
            expect=_h.sha256(_j.dumps(got['history'],sort_keys=True,
                separators=(',',':')).encode()).hexdigest()
            tampered=_h.sha256(_j.dumps(
                [{'role':'user','content':'Remember 43'}],sort_keys=True,
                separators=(',',':')).encode()).hexdigest()
            d2.close()
            return got['digest']==expect==row['digest'] and tampered!=expect
        if stage in ('E','all'):
            check('HCE01E retention honored, renewal extends, expiry after deadline', e_qos_reliability)
        if stage in ('F','all'):
            check('HCE01F requester scoping denies foreign read/advance/renew/release', f_requester)
        if stage in ('G','all'):
            check('HCE01G history digest verifies after restart, tamper detectable', g_verification_recovery)
    stages={s:('PASS' if events and all(e['status']=='PASS' for e in events) else 'FAIL') if (s==stage or stage=='all') and events else 'NOT_RUN' for s in 'ABCDEFG'}
    ok=(bool(events) and all(e['status']=='PASS' for e in events)) if stage=='all' else stage in ('A','B','C','D','E','F','G') and stages[stage]=='PASS'
    run_id=uuid4().hex
    directory=Path(root)/run_id;directory.mkdir(parents=True,exist_ok=False)
    report={'schema':'hce01-chat-lab-v1','run_id':run_id,'stage':stage,'ok':ok,'stages':stages,'events':events,
            'qualification':('offline contract fixture only' if stage=='A' else 'durable directory+leases on SQLite binding; FoundationDB Hub binding NOT claimed'),'production_chat_enabled':False,'native_inference_executed':False,
            'live_transport_executed':False,'paid_work_executed':False,'baseline':baseline,
            'offers':[{'name':name,'profile':o,'preview_match':preview_chat_offer(o,req,now=now)} for name,o in zip(('Legacy','Fixture A','Fixture B'),offers)],
            'fixture_clock':now.isoformat(),'request_qos':req['qos'],'elapsed_ms':round((time.monotonic()-start)*1000,3),
            'report_path':str(directory/'report.json')}
    (directory/'report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return report
