"""R03C integration: real pinned resident TLS API, primary SEH and Stable Hub.

The resident process/financial readiness observations, LMS signer source and
model are isolated test doubles; no public network or actual money is used.
"""
import json
import threading
from types import SimpleNamespace
from contextlib import ExitStack

import pytest

from tools import mcel_worker_employment_acceptance as r03
from tools.slh_seh_lab import resident_paid_service as lane


def test_resident_mode_requires_explicit_mainnet_paid_authorization():
    for argv in (['--network','testnet','--resident-org','--authorize-paid-work'],
                 ['--network','mainnet','--resident-org'],
                 ['--network','mainnet','--resident-org','--authorize-paid-work','--authorize-worker-offer']):
        with pytest.raises(SystemExit): r03.parse(argv)
    a=r03.parse(['--network','mainnet','--resident-org','--authorize-paid-work'])
    assert a.requester_officer=='o0' and a.resident_org


@pytest.mark.parametrize('mode',['paid','unfunded','ambiguous','executor-failed','disabled-paid','disabled-unfunded','disabled-executor-failed','disabled-ambiguous','binding-mismatch'])
def test_resident_primary_seh_real_paid_contract(tmp_path,monkeypatch,mode):
    disabled = mode.startswith('disabled-')
    mode = mode.removeprefix('disabled-')
    from main_computer.hub_networks import load_hub_network_registry
    from main_computer.stable_hub import create_stable_hub_server
    from main_computer.stable_hub_msk import InMemoryStableMultiSessionKeyStore
    from main_computer.stable_hub_worker_sessions import InMemoryStableWorkerSessionStore
    from main_computer.stable_hub_topology import load_stable_hub_topology
    from main_computer.slh.organization_wallet import HubCreditReader
    from main_computer.slh.managed_gateway import SLHManagedGateway,SLHMarketplaceProxy,transport_identity
    from main_computer.slh import seh_transport
    from main_computer.seh.relay import SEHRelay
    from main_computer.slh.authenticator import generate_identity,sign_object
    from main_computer.multisession_key_signing import private_key_to_address
    from main_computer.hub_credit_indexer import wallet_account_id
    from main_computer.hub_cli_live_session import issue_cli_multisession_authorization
    from main_computer import captain_cli, mcel_slh_application as app, mcel_slh_first_run as first
    from main_computer.providers import ollama
    from main_computer.slh.authority import SLHAuthority
    from main_computer.slh.api import SLHAPI
    from main_computer.slh.organization_service import OrganizationHTTPServer,OrganizationHTTPHandler
    from main_computer.slh.organization_state import save_config,DEFAULTS
    from main_computer.slh.marketplace_auto import AutomaticMarketplace,save_authorization,load_authorization
    from main_computer.slh.scheduler_policy import SchedulerPolicyStore
    from main_computer.mcel_slh_worker_bridge import OrganizationWorkerClient
    from tools.slh_seh_connector import service_identity
    from tools.slh_seh_lab import dual_employment
    from tools import worker_captain_reserve_siphon as reserve
    profile=load_hub_network_registry().get('mainnet'); canonical=r03.hub_url('mainneta-hub1','mainnet')
    doc=json.loads((r03.ROOT/'deploy/hub-topology/dev-topology.json').read_text())
    doc['cluster_id']='main-computer-mainnet-hubs'
    doc['network'].update(network_key='mainnet',network_kind='mainnet',chain_id=str(profile.chain_id),chain_rpc_url=profile.chain_rpc_url)
    doc['entry_urls']=[profile.hub_url]
    doc['hubs']=[{'hub_id':'mainneta-hub1','hub_url':canonical,'public_url':canonical,'roles':['entry','execution']}]
    p=tmp_path/'topology.json'; p.write_text(json.dumps(doc))
    with ExitStack() as stack:
        server=create_stable_hub_server(topology=load_stable_hub_topology(p),hub_id='mainneta-hub1',bind_host='127.0.0.1',bind_port=0,
            multisession_key_store=InMemoryStableMultiSessionKeyStore(),worker_session_store=InMemoryStableWorkerSessionStore())
        thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
        stack.callback(thread.join,5); stack.callback(server.server_close); stack.callback(server.shutdown)
        local_url=f'http://127.0.0.1:{server.server_port}'; local=HubCreditReader(local_url); original=HubCreditReader.request
        paid_posts=[]
        def local_transport(self,method,path,data=None,*,bearer_token=''):
            assert self.host in ('mainnet-hub.greatlibrary.io','mainneta-hub1.greatlibrary.io')
            if method=='POST' and path=='/api/hub/v1/work/requests':
                paid_posts.append(data['request_id'])
                if mode=='ambiguous': raise TimeoutError('secret failure detail')
            return original(local,method,path,data,bearer_token=bearer_token)
        monkeypatch.setattr(HubCreditReader,'request',local_transport)
        connect=SLHMarketplaceProxy.connect_device
        monkeypatch.setattr(SLHMarketplaceProxy,'connect_device',lambda self,device_id,*,hub_url,auth:
                            connect(self,device_id,hub_url=local_url,auth=auth))
        adapter=seh_transport.SEHLocalClientAdapter
        monkeypatch.setattr(seh_transport,'SEHLocalClientAdapter',lambda *a,**kw:adapter(*a,**kw,allow_lab=True))
        monkeypatch.setattr(dual_employment,'relay_observation',lambda *a,**kw:{'slh_connected':True})
        monkeypatch.setattr(lane.restart,'process_identity',lambda state:{'pid':42,'created':123.})
        state=tmp_path/'resident'; relay_key, relay_pub=service_identity(state,create=True)
        authority=SLHAuthority(state); admin_key,public=generate_identity()
        statement={'version':1,'action':'slh.admin.bootstrap','admin_id':'resident-owner','device_id':'resident-admin','public_key':public}
        authority.bootstrap({**statement,'admin_name':'Resident Owner','proof':sign_object(admin_key,statement),
                             'bootstrap_secret':(state/'bootstrap.secret').read_text().strip()},loopback=True)
        gateway=SLHManagedGateway(authority,host='127.0.0.1',port=0,allow_seh=False)
        gateway.start_background(); stack.callback(gateway.stop)
        lane.wait_for(lambda:gateway._server is not None,10,'FIXTURE_GATEWAY_NOT_READY')
        relay=SEHRelay(slh_public_key=__import__('base64').b64decode(relay_pub).decode('ascii'),host='127.0.0.1',port=0).start(); stack.callback(relay.stop)
        uri=f'ws://127.0.0.1:{relay.port}'
        tunnel=seh_transport.SLHSEHConnector(seh_url=uri,identity_private_key=relay_key,gateway_port=gateway.port,allow_lab=True).connect()
        stack.callback(tunnel.stop)
        # The real primary tunnel is connected; emulate supervisor diagnostics.
        gateway.seh_connection=SimpleNamespace(connection_diagnostics=lambda:{'connected':tunnel._running.is_set(),'phase':'CONNECTED'},stop=tunnel.stop,mark_worker_authenticated=lambda port:None)
        proxy=SLHMarketplaceProxy(gateway); stack.callback(proxy.close)
        hub=r03.identity(r03.reader(profile.hub_url),profile)
        org_secret='0x'+'34'*32; org_address=private_key_to_address(org_secret)
        org_account=wallet_account_id(org_address)
        auth=issue_cli_multisession_authorization(profile.hub_url,wallet=SimpleNamespace(address=org_address,private_key=org_secret),stable_identity=hub,
                    post_json=lambda path,body:r03.reader(profile.hub_url).request('POST',path,body))
        auth={'kind':'multisession_key','multisession_key_id':auth['multisession_key_id']}; save_authorization(state,auth)
        binding={'wallet_address':org_address,'account_id':('wrong-account' if mode=='binding-mismatch' else org_account),'hub_id':'mainneta-hub1','cluster_id':hub['cluster_id'],
                 'chain_id':str(profile.chain_id),'hub_url':profile.hub_url,'trust_mode':'SYSTEM_TLS'}
        controller=AutomaticMarketplace(proxy,state)
        controller.configure({'hub_url':profile.hub_url,'enabled':not disabled,'interval_seconds':1},0)
        controller.wallet_service=SimpleNamespace(status=lambda:{'schema':'main-computer.slh-org-wallet.v1','state':'CURRENT','binding':binding},reconcile=lambda:None)
        controller.financial_readiness={'state':'READY','network':'mainnet','wallet_address':org_address}
        SchedulerPolicyStore(authority).update({'max_public_percent':100,'min_organization_percent':0,'min_private_idle_percent':0},expected_revision=0,actor='resident-owner')
        controller.start(); stack.callback(controller.stop)
        tls,pin=transport_identity(state)
        org=OrganizationHTTPServer(('127.0.0.1',0),OrganizationHTTPHandler); org.configure_tls(tls)
        org.authority=authority; org.api=SLHAPI(authority); org.fingerprint=pin; org.state_dir=state
        org.gateway=gateway; org.workers_enabled=True; org.seh_enabled=True; org.marketplace=proxy; org.marketplace_controller=controller
        org.public_requests=SimpleNamespace(policy=lambda:{'revision':0,'enabled':False,'max_request_credit_wei':'0','budget_credit_wei':'0'})
        save_config(state,{**DEFAULTS,'configured':True,'enabled':True,'activation_confirmed':True,'host':'127.0.0.1','api_port':org.server_port,
                           'worker_port':gateway.port,'workers_enabled':True,'seh_enabled':True})
        ot=threading.Thread(target=org.serve_forever,daemon=True); ot.start()
        stack.callback(ot.join,5); stack.callback(org.server_close); stack.callback(org.shutdown)
        monkeypatch.setattr(first,'SlhFirstRunController',lambda:SimpleNamespace(state_dir=state,local_port=8897,
            login=lambda device_id:OrganizationWorkerClient(state_dir=state).login_with_signer(device_id,lambda challenge:sign_object(admin_key,challenge))))
        monkeypatch.setattr(app,'observe_lms_slh_identities',lambda **kw:{'schema':app.IDENTITIES_SCHEMA,'state':'AVAILABLE','defaultDeviceId':'resident-admin',
                            'identities':[{'deviceId':'resident-admin','defaultStatus':'DEFAULT'}]})
        private='0x'+'12'*32; address=private_key_to_address(private)
        if mode!='unfunded': server.payout_ledger_directory.fund_account(account_id=wallet_account_id(address),wallet_address=address,credits='1',replace=True)
        monkeypatch.setattr(captain_cli,'resolve_captain_wallet',lambda *a,**kw:SimpleNamespace(address=address,private_key=private))
        monkeypatch.setattr(reserve,'run',lambda **kw:pytest.fail('Mainnet must never use Testnet reserve'))
        monkeypatch.setattr(ollama,'OllamaProvider',lambda **kw:pytest.fail('Resident claim test must not construct an AI provider'))
        if mode=='executor-failed':
            def fail_executor(self, messages):
                raise TimeoutError('secret executor detail')
            monkeypatch.setattr(lane.DeterministicClaimProvider,'chat',fail_executor)
        monkeypatch.setattr(r03,'ROOT',tmp_path)
        args=r03.parse(['--network','mainnet','--resident-org','--authorize-paid-work','--model','test-model','--timeout','25'])
        report={'run_id':'b'*24,'checks':{k:{'status':'NOT_RUN'} for k in r03.GATES},'paid_submission_attempted':False}
        if mode=='paid': lane.exercise(args,report,profile,hub,uri)
        else:
            with pytest.raises(r03.GateError): lane.exercise(args,report,profile,hub,uri)
        if mode=='binding-mismatch':
            assert report['resident_marketplace_readiness']['failed_checks']==['wallet_account_matches']
            assert report['checks']['org_wallet_and_msk']['status']=='BLOCKED'
            assert report['checks']['org_wallet_and_msk']['reason']=='RESIDENT_MAINNET_BINDING_MISMATCH'
            assert report['checks']['primary_seh_preserved']['status']=='PASS'
            assert report['resident_preservation']['failed_checks']==[]
            assert report['checks']['resident_test_session_revoked']['status']=='PASS'
            assert report['checks']['requester_funding']['status']=='NOT_RUN'
            assert report['checks']['worker_enrollment']['status']=='NOT_RUN'
            assert not paid_posts and not report['paid_submission_attempted']
            assert load_authorization(state)==auth and tunnel._running.is_set()
            assert auth['multisession_key_id'] not in json.dumps(report)
            return
        assert report['resident_marketplace_readiness']['activation_required'] is disabled
        cfg = controller.status()['configuration']
        assert cfg['enabled'] is not disabled
        assert cfg['revision'] == (3 if disabled and mode!='unfunded' else 1)
        if mode != 'unfunded':
            assert report['checks']['resident_marketplace_activation']['status']=='PASS'
            assert report['checks']['resident_marketplace_restoration']['status']=='PASS'
            transition=report['resident_marketplace_transition']
            assert transition['status']==('RESTORED' if disabled else 'ALREADY_ENABLED')
            assert report['checks']['primary_seh_preserved']['marketplace_revision_advanced'] is disabled
        else:
            assert 'resident_marketplace_transition' not in report
        assert report['checks']['org_wallet_and_msk']['status']=='PASS'
        assert report['checks']['primary_seh_preserved']['status']=='PASS'
        assert report['checks']['resident_test_session_revoked']['status']=='PASS'
        assert report['checks']['disposable_msk_revocation']['status']=='PASS'
        assert load_authorization(state)==auth
        assert authority.devices()[0]['status']=='active' or any(d['id']=='resident-admin' and d['status']=='active' for d in authority.devices())
        assert tunnel._running.is_set()
        ledger=server.payout_ledger_directory.store.load()
        if mode=='paid':
            assert report['checks']['resident_org_paid_execution']['status']=='PASS'
            assert report['checks']['actual_model_result']['status']=='NOT_RUN'
            assert report['checks']['local_model_available']['status']=='NOT_RUN'
            assert report['checks']['deterministic_paid_result']['ai_inference_performed'] is False
            assert report['checks']['org_earning_claim']['status']=='PASS'
            assert report['execution_diagnostics']['executor']['test_offer_count']==1
            assert report['test_model']=='r03c-claim-fixture-'+report['run_id']
            assert report['checks']['worker_withdrawal']['status']=='PASS'
            assert report['checks']['disposable_worker_revocation']['status']=='PASS'
            assert report['paid_outcome']=='CLAIMED' and len(paid_posts)==2 and paid_posts[0]==paid_posts[1]
            assert len(ledger['payout_charges'])==len(ledger['worker_earnings'])==len(ledger['worker_claims'])==1
            assert next(iter(ledger['worker_earnings'].values()))['worker_id']==org_account
        else:
            assert report['checks']['resident_org_paid_execution']['status']=='NOT_RUN'
            assert not ledger.get('payout_charges') and not ledger.get('worker_earnings')
            if mode=='unfunded':
                assert not paid_posts and report['checks']['worker_enrollment']['status']=='NOT_RUN'
            else:
                assert len(paid_posts)==1 and report['checks']['disposable_worker_revocation']['status']=='PASS'
                assert report['checks']['worker_withdrawal']['status']=='PASS'
                if mode=='executor-failed': assert report['failed_job_accounting']['status']=='PASS'
        assert auth['multisession_key_id'] not in json.dumps(report)
        assert 'secret failure detail' not in json.dumps(report) and 'secret executor detail' not in json.dumps(report)


class FakeMarketplace:
    """Minimal config CAS transport for failure and concurrency edge cases."""
    def __init__(self, *, enabled=False, mode='normal', other=False):
        self.cfg = {'enabled':enabled, 'revision':7, 'hub_url':'https://example.test', 'interval_seconds':30}
        self.mode, self.other = mode, other
        self.writes=[]

    def request(self, method, path, token):
        assert (method,path,token)==('GET',lane.MARKETPLACE_STATUS,'admin')
        return {'automatic':{'configuration':dict(self.cfg)}, 'sessions':{},
                'workers':[{'device_id':'other'}] if self.other else []}

    def _pinned_request(self, method, path, token, body):
        assert (method,path,token)==('PATCH',lane.MARKETPLACE_CONFIG,'admin')
        self.writes.append(body)
        from main_computer.mcel_slh_worker_bridge import WorkerBridgeError
        if self.mode=='enable-conflict' and body['changes']['enabled']:
            self.cfg.update(enabled=True,revision=8)
            raise WorkerBridgeError('MARKETPLACE_REVISION_CONFLICT',409)
        assert self.cfg['revision']==body['expected_revision']
        self.cfg.update(**body['changes'],revision=self.cfg['revision']+1)
        if (self.mode=='lost-enable' and self.cfg['enabled']) or (self.mode=='lost-restore' and not self.cfg['enabled']):
            raise TimeoutError('private transport error')
        return dict(self.cfg)


@pytest.mark.parametrize('mode',['normal','lost-enable','lost-restore','enable-conflict','concurrent-edit','other-worker','already-enabled'])
def test_temporary_marketplace_revision_and_rollback(mode):
    client=FakeMarketplace(mode=mode,other=mode=='other-worker',enabled=mode=='already-enabled')
    original=dict(client.cfg); report={}
    window=lane.TemporaryMarketplace(client,'admin',original,report,'disposable')
    if mode in ('lost-enable','enable-conflict','other-worker'):
        with pytest.raises(Exception): window.enable()
    else:
        window.enable()
    if mode=='concurrent-edit':
        client.cfg.update(interval_seconds=60,revision=9)
    if mode in ('enable-conflict','concurrent-edit'):
        with pytest.raises(r03.GateError): window.restore()
        assert len(client.writes)==1
        assert client.cfg['enabled'] is True
    elif mode in ('other-worker','already-enabled'):
        window.restore()
        assert client.writes==[] and client.cfg==original
    else:
        assert window.restore()['restored'] is True
        assert client.cfg=={**original,'revision':9}
        assert client.writes==[{'changes':{'enabled':True},'expected_revision':7},
                               {'changes':{'enabled':False},'expected_revision':8}]
        assert window.expected_policy({'marketplace':original})['marketplace']==client.cfg
        assert report['resident_marketplace_transition']['status']=='RESTORED'
    assert 'private transport error' not in json.dumps(report)


@pytest.mark.parametrize('mode',['active','already-restored','original','conflict','other-worker','transport-retry'])
def test_recover_failed_resident_transition(mode, monkeypatch):
    from main_computer.mcel_slh_worker_bridge import WorkerBridgeError
    binding={k:'value' for k in ('wallet_address','hub_id','cluster_id','chain_id','account_id','hub_url','trust_mode')}
    client=FakeMarketplace()
    original=dict(client.cfg)
    active={**original,'enabled':True,'revision':8}
    restored={**original,'revision':9}
    client.cfg=dict({'original':original,'already-restored':restored}.get(mode,active))
    if mode=='conflict': client.cfg['revision']=10
    if mode=='other-worker': client.other=True
    request=client.request
    calls=0
    def status(*args):
        nonlocal calls
        calls+=1
        if mode=='transport-retry' and calls==1:
            raise WorkerBridgeError('ORG_TRANSPORT_UNAVAILABLE')
        row=request(*args)
        row['automatic']['organization_wallet']={'binding':binding}
        return row
    monkeypatch.setattr(client,'request',status)
    monkeypatch.setattr(lane.time,'sleep',lambda seconds:None)
    old={'schema':'mcel.worker.employment.acceptance.v1','network':'mainnet',
         'scope':'deployed-resident-ORG-SLH-primary-SEH-managed-worker',
         'run_id':'a'*24,'worker_device_id':'disposable','paid_submission_attempted':False,
         'checks':{'disposable_worker_revocation':{'status':'PASS'},'resident_marketplace_activation':{'status':'PASS'}},
         'resident_baseline':{'binding':binding,'policy':{'marketplace':original}},
         'resident_marketplace_transition':{'status':'RESTORATION_UNVERIFIED','original':original,
              'expected_active':active,'expected_restored':restored}}
    if mode in ('conflict','other-worker'):
        with pytest.raises(r03.GateError): lane.recover_checkpoint(client,'admin',old,None,{})
        assert not client.writes
    else:
        result=lane.recover_checkpoint(client,'admin',old,None,{})
        assert result['marketplace_enabled'] is False and client.cfg['enabled'] is False
        assert len(client.writes)==(1 if mode in ('active','transport-retry') else 0)


def test_recovery_cli_excludes_paid_work():
    a=r03.parse(['--network','mainnet','--restore-resident-marketplace','a'*24])
    assert a.restore_resident_marketplace=='a'*24 and not a.authorize_paid_work
    with pytest.raises(SystemExit):
        r03.parse(['--network','mainnet','--restore-resident-marketplace','a'*24,'--authorize-paid-work'])


@pytest.mark.parametrize('claim_passed', [True, False])
def test_resident_earnings_dispatch_does_not_require_ollama(tmp_path, monkeypatch, claim_passed):
    from tools import mcel_worker_identity_live_acceptance as ui
    from tools.slh_seh_lab import org_msk_passthrough, dual_employment
    monkeypatch.setattr(ui, 'run', lambda: {'status':'PASS'})
    monkeypatch.setattr(org_msk_passthrough, 'resident', lambda: {'status':'PASS_PREFLIGHT_ONLY'})
    monkeypatch.setattr(dual_employment, 'canonical_relay', lambda _: ('wss://example.invalid', object()))
    monkeypatch.setattr(r03, 'reader', lambda url: url)
    monkeypatch.setattr(r03, 'identity', lambda *a: {'hub_id':'mainneta-hub1'})
    monkeypatch.setattr(r03, 'model_preflight', lambda _: pytest.fail('No Ollama preflight in earnings lane'))
    monkeypatch.setattr(r03, 'ROOT', tmp_path)
    def exercise(args, report, *rest):
        for name in ('resident_org_paid_execution','deterministic_paid_result','requester_charge_and_hold',
                     'idempotent_replay','worker_withdrawal','disposable_worker_revocation',
                     'disposable_msk_revocation','primary_seh_preserved','resident_test_session_revoked',
                     'resident_marketplace_activation','resident_marketplace_restoration'):
            report['checks'][name] = {'status':'PASS'}
        if claim_passed:
            report['checks']['org_earning_claim'] = {'status':'PASS'}
    monkeypatch.setattr(lane, 'exercise', exercise)
    report = r03.run(r03.parse(['--network','mainnet','--resident-org','--authorize-paid-work']))
    assert report['status'] == ('PASS_RESIDENT_EARNINGS_ONLY' if claim_passed else 'BLOCKED')
    assert report['execution_mode'] == 'deterministic_test_executor'
    assert report['checks']['local_model_available']['status'] == 'NOT_RUN'
    assert report['checks']['actual_model_result']['status'] == 'NOT_RUN'
    assert not report['r03_complete']


def test_deterministic_claim_executor_is_run_scoped():
    provider = lane.DeterministicClaimProvider('r03c-fixture','prompt','known-result')
    ex = r03.RunExecutor('r03c-run','r03c-fixture','r03.unique','prompt','known-result',provider,deterministic=True)
    offer = {'request_id':'r03c-run','session_id':'sess-test','work':{'model':'r03c-fixture',
             'capabilities':['chat.completions','r03.unique'],'messages':[{'role':'user','content':'prompt'}]}}
    ex.armed = True
    with pytest.raises(r03.GateError):
        ex({**offer,'request_id':'unrelated'})
    assert ex.calls == 0
    result = ex(offer)
    assert result['response']['content'] == 'known-result'
    assert result['response']['provider'] == 'r03c-deterministic-test'
    assert result['response']['metadata']['ai_inference_performed'] is False
    assert ex.diagnostics()['test_offer_count'] == 1
    with pytest.raises(r03.GateError):
        ex(offer)
