"""Local harness verification only; no public requests, real funds or model inference."""
import json
from pathlib import Path
import threading
from types import SimpleNamespace

import pytest

from tools import mcel_worker_employment_acceptance as r03


def test_paid_defaults_to_testnet_captain_only():
    assert r03.parse(['--network','testnet','--authorize-paid-work']).requester_officer == 'o0'
    with pytest.raises(SystemExit):
        r03.parse(['--network','mainnet','--authorize-paid-work'])
    assert not r03.parse(['--network','testnet']).authorize_paid_work


def test_exact_accounting_and_claim():
    a = r03.AMOUNT
    before = {'available_credit_wei':2*a,'held_credit_wei':0,'spent_credit_wei':0}
    after = {'available_credit_wei':a,'held_credit_wei':0,'spent_credit_wei':a}
    assert r03.verify_charge(before, after)['charged_credit_wei'] == str(a)
    for field in after:
        with pytest.raises(r03.GateError):
            r03.verify_charge(before,{**after,field:after[field]+1})
    claim={'worker_id':'wallet','earning_ids':['earn'],'claimed_credit_wei':str(a),'status':'claimed','claim_id':'id'}
    assert r03.validate_claim(claim,'wallet','earn')['settlement_status']=='NOT_SETTLED'
    for change in ({'earning_ids':['other']},{'worker_id':'other'},{'claimed_credit_wei':'0'},{'status':'empty'}):
        with pytest.raises(r03.GateError): r03.validate_claim({**claim,**change},'wallet','earn')


def test_continuation_refuses_other_origin_and_session():
    from main_computer.stable_hub_worker_sessions import new_session_id
    sid=new_session_id(); owner='mainneta-hub1'; url=r03.hub_url(owner,'mainnet')
    row={'ok':True,'accepted':True,'request_id':'r03-test','session_id':sid,
         'execution_hub':{'hub_id':owner,'hub_url':url},
         'continuation_url':url+f'/api/hub/v1/work/sessions/{sid}/stream','continuation_token':'SECRET'}
    assert r03.continuation(row,'mainnet',owner,'r03-test')[0]==sid
    for change in ({'continuation_url':'https://example.org'},{'request_id':'other'}, {'continuation_token':''}):
        with pytest.raises(r03.GateError): r03.continuation({**row,**change},'mainnet',owner,'r03-test')


def test_executor_refuses_unrelated_and_duplicate_work():
    from main_computer.models import ChatResponse
    provider=SimpleNamespace(chat=lambda _: ChatResponse(content='28',provider='test',model='test-model'))
    ex=r03.RunExecutor('r03-test','test-model','r03.isolation','question','28',provider)
    offer={'request_id':'r03-test','session_id':'sid','work':{'model':'test-model','capabilities':['chat.completions','r03.isolation'],
        'messages':[{'role':'user','content':'question'}]}}
    with pytest.raises(r03.GateError): ex(offer)
    ex.armed=True
    with pytest.raises(r03.GateError): ex({**offer,'request_id':'other'})
    assert ex.calls==0
    assert ex(offer)['response']['content']=='28'
    with pytest.raises(r03.GateError): ex(offer)
    assert ex.calls==1


@pytest.mark.parametrize("mode", ["paid", "offer-only", "unfunded", "reserve-funded", "ambiguous-submit", "model-failed"])
def test_live_lane_contract_with_real_local_hub_and_seh(tmp_path,monkeypatch,mode):
    """Only simulated public HTTPS transport, synthetic isolated FDB substitute and model response.
    All enrollment, MSKs, sockets, request routing, holds, claim and cleanup use actual code.
    """
    from main_computer.hub_networks import load_hub_network_registry
    from main_computer.stable_hub import create_stable_hub_server
    from main_computer.stable_hub_msk import InMemoryStableMultiSessionKeyStore
    from main_computer.stable_hub_worker_sessions import InMemoryStableWorkerSessionStore
    from main_computer.stable_hub_topology import load_stable_hub_topology
    from main_computer.slh.organization_wallet import HubCreditReader
    from main_computer.slh.managed_gateway import SLHMarketplaceProxy
    from main_computer.slh import seh_transport
    from main_computer.seh.relay import SEHRelay
    from main_computer.slh.authenticator import generate_identity
    from main_computer.multisession_key_signing import private_key_to_address
    from main_computer.hub_credit_indexer import wallet_account_id
    from main_computer.models import ChatResponse
    from main_computer import captain_cli
    from main_computer.providers import ollama
    from tools.slh_seh_lab import dual_employment
    profile=load_hub_network_registry().get('testnet')
    canonical=r03.hub_url('testnetb-hub1','testnet')
    doc=json.loads((r03.ROOT/'deploy/hub-topology/dev-topology.json').read_text())
    doc['cluster_id']='main-computer-testnet-hubs'
    doc['network'].update(network_key='testnet',network_kind='testnet',chain_id=str(profile.chain_id),chain_rpc_url=profile.chain_rpc_url)
    doc['entry_urls']=[profile.hub_url]
    doc['hubs']=[{'hub_id':'testnetb-hub1','hub_url':canonical,'public_url':canonical,'roles':['entry','execution']}]
    p=tmp_path/'topology.json'; p.write_text(json.dumps(doc))
    server=create_stable_hub_server(topology=load_stable_hub_topology(p),hub_id='testnetb-hub1',bind_host='127.0.0.1',bind_port=0,
        multisession_key_store=InMemoryStableMultiSessionKeyStore(),worker_session_store=InMemoryStableWorkerSessionStore())
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    key,public=generate_identity(); relay=SEHRelay(slh_public_key=public,host='127.0.0.1',port=0).start()
    try:
        local_url=f'http://127.0.0.1:{server.server_port}'
        local=HubCreditReader(local_url); original=HubCreditReader.request
        paid_posts=[]
        def local_transport(self,method,path,data=None,*,bearer_token=''):
            assert self.host in ('testnet-hub.greatlibrary.io','testnetb-hub1.greatlibrary.io')
            if method=='POST' and path=='/api/hub/v1/work/requests':
                paid_posts.append(data['request_id'])
                if mode=='ambiguous-submit':
                    # Refuse before reaching isolated Hub; from the test runner's
                    # perspective the transport outcome is unknown, never retry.
                    raise TimeoutError('test transport failure')
            return original(local,method,path,data,bearer_token=bearer_token)
        monkeypatch.setattr(HubCreditReader,'request',local_transport)
        connect=SLHMarketplaceProxy.connect_device
        def proxy_connect(self,device_id,*,hub_url,auth):
            assert hub_url==profile.hub_url
            return connect(self,device_id,hub_url=local_url,auth=auth)
        monkeypatch.setattr(SLHMarketplaceProxy,'connect_device',proxy_connect)
        connector=seh_transport.SLHSEHConnector; adapter=seh_transport.SEHLocalClientAdapter
        monkeypatch.setattr(seh_transport,'SLHSEHConnector',lambda **kw:connector(**kw,allow_lab=True))
        monkeypatch.setattr(seh_transport,'SEHLocalClientAdapter',lambda *a,**kw:adapter(*a,**kw,allow_lab=True))
        monkeypatch.setattr(dual_employment,'relay_observation',lambda *a,**kw:{'slh_connected':True})
        private='0x'+'12'*32; address=private_key_to_address(private)
        if mode not in ('unfunded','reserve-funded'):
            server.payout_ledger_directory.fund_account(account_id=wallet_account_id(address),wallet_address=address,credits='1',replace=True)
        monkeypatch.setattr(captain_cli,'resolve_captain_wallet',lambda *a,**kw:SimpleNamespace(address=address,private_key=private))
        class LocalModel:
            def __init__(self,*,model,**kw): self.model=model
            def chat(self,messages):
                if mode == "model-failed":
                    raise TimeoutError("private diagnostic detail")
                n=int(messages[0].content.split()[1])
                return ChatResponse(content=str(n+17),provider='test-double',model=self.model)
        monkeypatch.setattr(ollama,'OllamaProvider',LocalModel)
        monkeypatch.setattr(r03,'ROOT',tmp_path)
        monkeypatch.delenv('SLH_PINKY_SWEEP_SIGNER_FILE',raising=False)
        from tools import worker_captain_reserve_siphon as reserve
        reserve_calls = []
        def replenish(**kw):
            assert mode == 'reserve-funded'
            assert kw['expected_wallet_address'] == address and kw['execute'] and kw['required_wei'] == r03.AMOUNT
            reserve_calls.append(kw)
            assert not paid_posts
            server.payout_ledger_directory.fund_account(account_id=wallet_account_id(address),wallet_address=address,credits='0.075',replace=True)
            return {'ok':True,'status':'funded','topUpCreditWei':'75000000000000000','proposalId':1}
        monkeypatch.setattr(reserve,'run',replenish)
        flags=['--authorize-worker-offer'] if mode=='offer-only' else ['--authorize-paid-work','--requester-officer','o0' if mode=='reserve-funded' else 'o3']
        args=r03.parse(['--network','testnet','--model','test-model','--timeout','25',*flags])
        report={'run_id':'a'*24,'checks':{k:{'status':'NOT_RUN'} for k in r03.GATES},'paid_submission_attempted':False}
        hub=r03.identity(r03.reader(profile.hub_url),profile)
        invoke=lambda:r03.live_lane(args,report,profile,hub,(f'ws://127.0.0.1:{relay.port}',key))
        if mode in ('unfunded','ambiguous-submit','model-failed'):
            with pytest.raises(r03.GateError): invoke()
        else:
            invoke()
        assert report['checks']['org_wallet_and_msk']['status']=='PASS'
        assert report['checks']['disposable_msk_revocation']['status']=='PASS'
        for k in ('worker_enrollment','seh_worker_connection','public_marketplace_registration','worker_withdrawal','disposable_worker_revocation'):
            assert report['checks'][k]['status']==('NOT_RUN' if mode=='unfunded' else 'PASS')
        assert len(reserve_calls)==int(mode=='reserve-funded')
        assert report['checks']['canonical_mcel_paid_execution']['status']=='NOT_RUN'
        state=server.payout_ledger_directory.store.load()
        if mode in ('paid','reserve-funded'):
            assert all(report['checks'][k]['status']=='PASS' for k in ('requester_funding','paid_request_accepted','execution_owner','actual_model_result',
                'requester_charge_and_hold','idempotent_replay','org_earning_claim'))
            assert len(state['payout_charges'])==len(state['worker_earnings'])==len(state['worker_claims'])==1
            assert len(paid_posts)==2 and paid_posts[0]==paid_posts[1]
            assert report['paid_outcome']=='CLAIMED'
        else:
            assert not state.get('payout_charges') and not state.get('worker_earnings')
            assert report['checks']['org_earning_claim']['status']=='NOT_RUN'
            if mode=='model-failed':
                assert len(paid_posts)==1 and report['paid_outcome']=='TERMINAL_FAILED'
                assert report['execution_diagnostics']['executor']['failure']['reason']=='INFERENCE_TIMEOUT'
                assert report['failed_job_accounting']['status']=='PASS'
                assert 'private diagnostic detail' not in json.dumps(report)
            elif mode=='ambiguous-submit':
                assert len(paid_posts)==1 and report['paid_outcome']=='SUBMISSION_UNCERTAIN'
            else:
                assert paid_posts==[] and report['paid_submission_attempted'] is False
            if mode=='unfunded':
                assert report['checks']['requester_funding']['status']=='BLOCKED'
        assert (tmp_path/report['protected_state']).is_dir()
    finally:
        relay.stop(); server.shutdown();server.server_close();thread.join(timeout=5)


def test_default_run_never_opens_live_employment_lane(tmp_path, monkeypatch):
    from tools import mcel_worker_identity_live_acceptance as ui
    from tools.slh_seh_lab import org_msk_passthrough, dual_employment
    monkeypatch.setattr(ui,'run',lambda:{'status':'PASS','stage':'complete'})
    monkeypatch.setattr(org_msk_passthrough,'resident',lambda:{'status':'PASS_PREFLIGHT_ONLY','stage':'complete'})
    monkeypatch.setattr(dual_employment,'canonical_relay',lambda _:('wss://example.invalid',object()))
    monkeypatch.setattr(r03,'model_preflight',lambda model:{'model':model})
    monkeypatch.setattr(r03,'reader',lambda url:url)
    def identity(client,profile,expected_id=None):
        return {'hub_id':expected_id or 'testnetb-hub1'}
    monkeypatch.setattr(r03,'identity',identity)
    def forbidden(*a,**kw):
        pytest.fail('read-only run must not create or register a live Worker')
    monkeypatch.setattr(r03,'live_lane',forbidden)
    monkeypatch.setattr(r03,'ROOT',tmp_path)
    report=r03.run(r03.parse(['--network','testnet']))
    assert report['status']=='PASS_PREFLIGHT_ONLY' and not report['r03_complete']
    assert report['checks']['public_marketplace_registration']['status']=='NOT_RUN'
    assert not report['paid_submission_attempted']
    path=tmp_path/'runtime'/'reports'/'mcel_worker_employment_acceptance'/report['run_id']/'report.json'
    assert json.loads(path.read_text())==report


def test_executor_failure_evidence_is_sanitized():
    def fail(_):
        raise TimeoutError('private diagnostic detail')
    ex = r03.RunExecutor('r03-test','test-model','r03.isolation','question','28',SimpleNamespace(chat=fail))
    ex.armed = True
    offer = {'request_id':'r03-test','session_id':'sid','work':{'model':'test-model','capabilities':['chat.completions','r03.isolation'],'messages':[{'role':'user','content':'question'}]}}
    with pytest.raises(TimeoutError): ex(offer)
    evidence = r03.terminal_diagnostics({'status':'failed','worker_failure':{'reason_code':'worker_failed','secret':'private diagnostic detail'}}, ex)
    assert evidence['executor']['failure']['reason'] == 'INFERENCE_TIMEOUT'
    assert evidence['hub_failure_code'] == 'worker_failed'
    assert 'private diagnostic detail' not in json.dumps(evidence)


def test_local_model_probe_only(tmp_path, monkeypatch):
    from main_computer.models import ChatResponse
    from main_computer.providers import ollama
    monkeypatch.setattr(r03, 'ROOT', tmp_path)
    monkeypatch.setattr(r03, 'model_preflight', lambda model: {'model': model})
    class LocalModel:
        def __init__(self, *, model, **kwargs): self.model = model
        def chat(self, messages):
            return ChatResponse(content=str(int(messages[0].content.split()[1])+17), provider='test', model=self.model)
    monkeypatch.setattr(ollama, 'OllamaProvider', LocalModel)
    report = r03.model_probe(r03.parse(['--network','testnet','--model-probe-only']))
    assert report['status']=='PASS_LOCAL_INFERENCE_ONLY'
    assert report['local_execution']['stage']=='result_ready'
    assert report['paid_submission_attempted'] is False
    with pytest.raises(SystemExit):
        r03.parse(['--network','testnet','--model-probe-only','--authorize-paid-work','--requester-officer','o0'])


def test_report_retries_transient_permission_error(tmp_path, monkeypatch):
    monkeypatch.setattr(r03, 'ROOT', tmp_path)
    original = Path.replace
    attempts = []
    def transient(self, target):
        attempts.append(1)
        if len(attempts)<3: raise PermissionError('locked')
        return original(self, target)
    monkeypatch.setattr(Path, 'replace', transient)
    monkeypatch.setattr(r03.time, 'sleep', lambda _: None)
    report = {'schema':'mcel.worker.employment.acceptance.v1','run_id':'a'*24}
    assert json.loads(r03.save_report(report).read_text()) == report
    assert len(attempts)==3


@pytest.mark.parametrize('network,officer,available,held,mode', [
    ('testnet','o0',r03.AMOUNT,0,'existing'),
    ('testnet','o0',0,1,'held'),
    ('mainnet','o0',0,0,'blocked'),
    ('testnet','o3',0,0,'blocked'),
    ('testnet','o0',0,0,'refused'),
    ('testnet','o0',0,0,'uncertain'),
    ('testnet','o0',0,0,'still-underfunded'),
])
def test_funding_policy(monkeypatch,network,officer,available,held,mode):
    from tools import worker_captain_reserve_siphon as reserve
    args=r03.parse(['--network',network,'--authorize-paid-work','--requester-officer',officer])
    report={}
    calls=[]
    def replenish(**kw):
        calls.append(kw)
        if mode=='refused': raise reserve.SiphonRefused('reserve_daily_siphon_limit')
        if mode=='uncertain': raise TimeoutError('uncertain payout')
        if mode=='still-underfunded': return {'ok':True,'status':'funded'}
        pytest.fail('unauthorized or unnecessary reserve payout')
    monkeypatch.setattr(reserve,'run',replenish)
    read=lambda:{'available_credit_wei':available,'held_credit_wei':held,'spent_credit_wei':0}
    if mode=='existing':
        assert r03.ensure_requester_funded(args,report,'wallet',read)==read()
        assert report['requester_replenishment']['status']=='NOT_NEEDED'
    else:
        with pytest.raises(r03.GateError) as exc:
            r03.ensure_requester_funded(args,report,'wallet',read)
        assert exc.value.status=='BLOCKED'
    assert len(calls)==int(mode in ('refused','uncertain','still-underfunded'))
