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
    stages={s:('PASS' if all(e['status']=='PASS' for e in events) else 'FAIL') if s=='A' and events else 'NOT_RUN' for s in 'ABCDEFG'}
    ok=stage=='A' and stages['A']=='PASS'
    run_id=uuid4().hex
    directory=Path(root)/run_id;directory.mkdir(parents=True,exist_ok=False)
    report={'schema':'hce01-chat-lab-v1','run_id':run_id,'stage':stage,'ok':ok,'stages':stages,'events':events,
            'qualification':'offline contract fixture only','production_chat_enabled':False,'native_inference_executed':False,
            'live_transport_executed':False,'paid_work_executed':False,'baseline':baseline,
            'offers':[{'name':name,'profile':o,'preview_match':preview_chat_offer(o,req,now=now)} for name,o in zip(('Legacy','Fixture A','Fixture B'),offers)],
            'fixture_clock':now.isoformat(),'request_qos':req['qos'],'elapsed_ms':round((time.monotonic()-start)*1000,3),
            'report_path':str(directory/'report.json')}
    (directory/'report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return report
