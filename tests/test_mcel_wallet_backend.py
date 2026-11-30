"""Wallet backend v1: isolated server/RPC fixtures; no external funds."""
import io
import json
from pathlib import Path
from types import SimpleNamespace
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from main_computer import mcel_wallet_backend as b
from main_computer import mcel_wallet_route as route
from main_computer.hub_credit_indexer import wallet_account_id
from main_computer.multisession_key_signing import private_key_to_address, sign_personal_message
from main_computer.org_credit_transfer import canonical_transfer_intent, SCHEMA
from main_computer.stable_hub_topology import load_stable_hub_topology
from main_computer.stable_hub_worker_sessions import InMemoryStableWorkerSessionStore, StableHubPayoutLedgerDirectory
from main_computer.wallet_portfolio import ledger_view, transfer_status

KEY='11'*32
SOURCE=private_key_to_address(KEY)
DEST=private_key_to_address('22'*32)
ROOT=Path(__file__).resolve().parents[1]
CP='0x'+'ab'*32
TX='0x'+'bc'*32
BLOCK='0x'+'cd'*32

@pytest.fixture
def store(tmp_path):
    return b.Store(tmp_path/'owner')

@pytest.fixture
def ledger():
    d=StableHubPayoutLedgerDirectory(topology=load_stable_hub_topology(ROOT/'deploy/hub-topology/dev-topology.json'),hub_id='dev-hub1',store=InMemoryStableWorkerSessionStore())
    d.fund_account(account_id=wallet_account_id(SOURCE),wallet_address=SOURCE,credits='5',replace=True)
    return d


def scoped(ledger):
    return b.scope('dev',SOURCE,b.profile('dev').hub_url,ledger.cluster_id,str(ledger.topology.network['chain_id']))


def observation(ledger,**extra):
    s=scoped(ledger)
    return {'network':s['network'],'wallet_address':SOURCE,'hub':s['hub'],'cluster_id':s['cluster_id'],'chain_id':s['chain_id'],'creditState':'CURRENT','portfolio':ledger_view(ledger,SOURCE),**extra}


def request(ledger,transfer_id='transfer-a',amount='1000000000000000000'):
    s=scoped(ledger)
    intent={'schema':SCHEMA,'transfer_id':transfer_id,'cluster_id':s['cluster_id'],'chain_id':s['chain_id'],'wallet_address':SOURCE,'recipient_wallet_address':DEST,'credit_wei':amount,'expires_at':int(time.time())+300}
    return {'operation':'send','network':'dev','wallet':SOURCE,'intent':intent,'signature':sign_personal_message(canonical_transfer_intent(intent),KEY)}


def test_durable_archive_owner_separation_and_scope(store,tmp_path,ledger):
    x=observation(ledger)
    for _ in range(3): b.observe_result(store,{'operation':'observe','before':''},x)
    records=store.history({},limit=100)['records']
    assert sum(r['type']=='observation' for r in records)==1
    assert sum(r['type']=='ledger-transaction' for r in records)==len(x['portfolio']['transactions'])
    assert b.summary(store)['credit_totals'][0]['available_wei']=='5000000000000000000'
    assert b.Store(store.path.parent).history({})['total']==len(records)
    assert b.Store(tmp_path/'other-owner').history({})['total']==0
    bad=observation(ledger,portfolio={**x['portfolio'],'account_id':'wrong'})
    b.observe_result(store,{'operation':'observe','before':''},bad)
    snap=store.snapshots()[0]
    assert snap['creditState']=='HUB_SCOPE_UNVERIFIED' and 'balance' not in snap
    assert snap['last_verified_balance']['available_credit_wei']=='5000000000000000000'
    assert b.summary(store)['credit_totals']==[]


def test_failed_scope_and_alias_not_double_counted(store,ledger):
    x=observation(ledger,nativeState='CURRENT',nativeWei='7',currency='MCXLAG')
    b.observe_result(store,{'operation':'observe'},x)
    s=scoped(ledger)
    b.observe_result(store,{'operation':'local-observe'},{'state':'CURRENT','binding':{'wallet_address':SOURCE,'hub_url':s['hub'],'cluster_id':s['cluster_id'],'chain_id':s['chain_id'],'account_id':wallet_account_id(SOURCE),'revision':1},'portfolio':x['portfolio']})
    assert b.summary(store)['credit_totals'][0]['available_wei']=='5000000000000000000'
    b.observe_result(store,{'operation':'local-observe'},{'state':'UNBOUND','binding':None})
    b.observe_result(store,{'operation':'observe'},{**x,'cluster_id':'','creditState':'HUB_SCOPE_UNVERIFIED','portfolio':None})
    assert b.summary(store)['credit_totals']==[]
    assert b.summary(store)['native_totals'][0]['balance_wei']=='7'


def test_history_query_cursor_snapshot_export_and_watch(store):
    s=b.scope('dev',SOURCE,cluster='cluster',chain='1')
    for i in range(6): store.record(b.event(s,'test','OBSERVED',{'number':i},source='fixture',event_id=str(i),when=10))
    f={'network':'dev','wallet':SOURCE,'from':10,'to':10,'type':'test'}
    a=store.history(f,2);assert [r['id'] for r in a['records']]==['5','4']
    store.record(b.event(s,'test','OBSERVED',{},source='fixture',event_id='new',when=10))
    c=store.history(f,2,a['next_cursor']);assert [r['id'] for r in c['records']]==['3','2'] and c['total']==6
    with pytest.raises(b.WalletBackendError,match='INVALID_HISTORY_CURSOR'): store.history({'network':'test'},2,a['next_cursor'])
    e=b.execute(None,store,{'operation':'history-export','filters':f,'limit':50,'cursor':''})
    assert e['total']==7 and e['format']=='json' and e['coverage']=='OBSERVED_ONLY'
    assert store.watch('dev',SOURCE,True)==[{'network':'dev','wallet':SOURCE}]
    assert store.watch('dev',SOURCE,True)==[{'network':'dev','wallet':SOURCE}]
    assert store.watch('dev',SOURCE,False)==[]
    assert len(store.history({'type':'watch'})['records'])==2


def test_original_signed_transfer_lost_response_and_recovery(monkeypatch,store,ledger):
    class Reader:
        def __init__(self,*args): pass
        def request(self,method,path,data=None,**kwargs):
            if path.endswith('wallet-scope'): return {'cluster_id':ledger.cluster_id,'chain_id':str(ledger.topology.network['chain_id'])}
            if path.endswith('org-transfers'):
                ledger.transfer_org_credits(**data)
                from main_computer.slh.authority import SLHError
                raise SLHError('RESPONSE_LOST',503)
            if path.endswith('org-transfer-status'): return transfer_status(ledger,**data)
            raise AssertionError(path)
    monkeypatch.setattr('main_computer.slh.organization_wallet.HubCreditReader',Reader)
    d=request(ledger)
    with pytest.raises(Exception,match='RESPONSE_LOST'): route.execute_portfolio_operation(None,d,store=store)
    reopened=b.Store(store.path.parent)
    p=reopened.pending();assert p['request']==d
    assert 'signature' not in json.dumps(b.public_pending(p))
    with pytest.raises(b.WalletBackendError,match='RESOLVE_PENDING_TRANSFER_FIRST'): route.execute_portfolio_operation(None,request(ledger,'another'),store=reopened)
    result=b.execute(None,reopened,{'operation':'credit-status','id':p['id']})
    assert result['status']=='confirmed' and reopened.pending() is None
    assert ledger_view(ledger,SOURCE)['balance']['available_credit_wei']=='4000000000000000000'
    assert ledger_view(ledger,DEST)['balance']['available_credit_wei']=='1000000000000000000'
    assert d['signature'] not in json.dumps(reopened.history({}))
    receipts=reopened.history({'type':'transfer-receipt'})['records'];assert len(receipts)==1 and receipts[0]['status']=='CONFIRMED'
    route.execute_portfolio_operation(None,{**d,'operation':'transfer-status'},store=reopened)
    assert len(reopened.history({'type':'transfer-receipt'})['records'])==1


def test_bad_signature_and_receipt_cannot_release_pending(store,ledger):
    d=request(ledger)
    with pytest.raises(ValueError): b.credit_pending({**d,'signature':'0x'+'00'*65})
    p=store.reserve(b.credit_pending(d))
    assert not b.capture_credit_result(store,p,{'ok':True,'status':'confirmed',**d['intent'],'receipt_id':'invented'})
    assert store.pending()['id']==p['id']
    with pytest.raises(b.WalletBackendError,match='EXPLICIT_RETRY_CONFIRMATION_REQUIRED'): b.execute(None,store,{'operation':'credit-retry','id':p['id'],'confirmed':False})


def test_atomic_pending_competing_drafts(store,ledger):
    ps=[b.credit_pending(request(ledger,'transfer-'+str(i))) for i in range(2)]
    def try_reserve(p):
        try: store.reserve(p);return True
        except b.WalletBackendError: return False
    with ThreadPoolExecutor(max_workers=2) as pool: assert sorted(pool.map(try_reserve,ps))==[False,True]


def review_data(ledger,asset='compute-credit',amount='1'):
    s=scoped(ledger)
    return {'operation':'review','source':{'kind':'user','network':'dev','wallet':SOURCE,'proof':None,'cluster_id':s['cluster_id'],'chain_id':s['chain_id']},'recipient':DEST,'asset':asset,'amount_wei':amount}


def test_review_no_mutation_exact_amount_scope_and_available(monkeypatch,store,ledger):
    monkeypatch.setattr(route,'execute_portfolio_operation',lambda *args,**kw:observation(ledger))
    result=b.execute(None,store,review_data(ledger,amount='1000000000000000001'))
    assert result['reviewable'] and result['fee_wei']=='0' and result['signing_required']
    assert result['amount_wei']=='1000000000000000001'
    assert not b.execute(None,store,review_data(ledger,amount='5000000000000000001'))['reviewable']
    bad=review_data(ledger);bad['source']['cluster_id']='wrong'
    with pytest.raises(b.WalletBackendError,match='WALLET_SCOPE_MISMATCH'): b.execute(None,store,bad)
    assert ledger_view(ledger,SOURCE)['balance']['available_credit_wei']=='5000000000000000000' and store.pending() is None


class RPC:
    unavailable=False
    wrong=False
    prior=False
    mined=True
    def __init__(self,*args,**kwargs): self.chain=args[1]
    def rpc(self,method,args=None):
        if method=='eth_chainId': return hex(self.chain)
        if method=='eth_getBlockByNumber': return {'hash':CP if args[0]=='0x10' else BLOCK,'number':args[0],'timestamp':'0x1234'}
        if method=='eth_estimateGas': return '0x5208'
        if method=='eth_gasPrice': return '0x2'
        if method=='eth_getTransactionByHash':
            if self.unavailable:return None
            return {'hash':TX,'from':SOURCE,'to':SOURCE if self.wrong else DEST,'value':'0x1','input':'0x','blockNumber':'0x10' if self.prior else '0x11','blockHash':BLOCK}
        if method=='eth_getTransactionReceipt':
            return {'transactionHash':TX,'blockNumber':'0x11','blockHash':BLOCK,'status':'0x1','gasUsed':'0x5208','effectiveGasPrice':'0x2'} if self.mined else None
        raise AssertionError(method)


@pytest.fixture
def native(monkeypatch,ledger):
    monkeypatch.setattr(route,'execute_portfolio_operation',lambda *args,**kw:observation(ledger,nativeState='CURRENT',nativeWei='100000',currency='MCXLAG',checkpoint={'number':'0x10','hash':CP}))
    monkeypatch.setattr('main_computer.energy_chain.EnergyChainClient',RPC)
    return review_data(ledger,'native')


def test_native_estimate_prepare_durable_hash_and_canonical_receipt(monkeypatch,store,native):
    r=b.execute(None,store,native);assert r['reviewable'] and r['fee_wei']=='42000' and r['total_debit_wei']=='42001'
    assert not b.execute(None,store,{**native,'amount_wei':'58001'})['reviewable']
    p=b.execute(None,store,{**native,'operation':'native-prepare'});assert p['checkpoint']['hash']==CP
    monkeypatch.setattr(RPC,'unavailable',True)
    result=b.execute(None,store,{'operation':'native-attach','id':p['id'],'hash':TX})
    assert result['status']=='UNVERIFIED' and store.pending()['hash']==TX
    reopened=b.Store(store.path.parent)
    monkeypatch.setattr(RPC,'unavailable',False);monkeypatch.setattr(RPC,'mined',False)
    assert b.execute(None,reopened,{'operation':'native-status','id':p['id']})['status']=='PENDING'
    monkeypatch.setattr(RPC,'mined',True)
    result=b.execute(None,reopened,{'operation':'native-status','id':p['id']})
    assert result['status']=='CONFIRMED' and result['receipt']['evidence']['finality']=='MINED_NOT_FINALIZED' and reopened.pending() is None


def test_native_wrong_old_receipt_and_no_hash_recovery(monkeypatch,store,native):
    p=b.execute(None,store,{**native,'operation':'native-prepare'})
    assert b.execute(None,store,{'operation':'native-status','id':p['id']})['status']=='SUBMISSION_OUTCOME_UNKNOWN'
    with pytest.raises(b.WalletBackendError,match='NATIVE_REJECTION_NOT_ADMITTED'): b.execute(None,store,{'operation':'native-reject','id':p['id'],'provider_code':4001,'confirmed':True})
    monkeypatch.setattr(RPC,'wrong',True)
    with pytest.raises(b.WalletBackendError,match='CHAIN_TRANSACTION_MISMATCH'): b.execute(None,store,{'operation':'native-attach','id':p['id'],'hash':TX})
    monkeypatch.setattr(RPC,'wrong',False);monkeypatch.setattr(RPC,'prior',True)
    with pytest.raises(b.WalletBackendError,match='CHAIN_TRANSACTION_PREDATES_DRAFT'): b.execute(None,store,{'operation':'native-status','id':p['id']})
    assert store.pending() and store.history({'type':'native-receipt'})['total']==0


def test_immediate_rejection_is_not_chain_evidence(store,native):
    p=b.execute(None,store,{**native,'operation':'native-prepare'})
    assert b.execute(None,store,{'operation':'native-reject','id':p['id'],'provider_code':4001,'confirmed':True})['status']=='CANCELLED_CLIENT_REPORTED'
    assert store.pending() is None and store.history({'type':'native-receipt'})['total']==0


class Headers(dict):
    def get_all(self,k,default=None):return [self[k]] if k in self else default


def test_gateway_requires_verified_assertion_and_owner_binding(monkeypatch,tmp_path):
    from main_computer.hardened_ingress import admit, AssertionVerifier, issue_assertion, HEADER
    monkeypatch.setenv('MAIN_COMPUTER_HARDENED_CANDIDATE','1')
    monkeypatch.setenv('MAIN_COMPUTER_INSTALLATION_MODE','dev')
    authority=SimpleNamespace(root=tmp_path,key=b'a'*32,sessions=SimpleNamespace(valid=lambda s:s=='valid'))
    body=b'{"operation":"pending"}'
    h=SimpleNamespace(path=b.ROUTE,rfile=io.BytesIO(body),headers=Headers({'Content-Length':str(len(body)),'Host':'127.0.0.1:8765','Origin':'http://127.0.0.1:8765','Content-Type':'application/json','X-MCEL-Wallet-Operation':'backend'}),client_address=('127.0.0.1',1),server=SimpleNamespace(server_address=('127.0.0.1',8765),mc_gateway_verifier=AssertionVerifier(authority)))
    responses=[];h._send_json=lambda data,status=200:responses.append((status,data))
    assert not admit(h,'POST') and responses[-1][0]==401
    h.rfile=io.BytesIO(body);h.headers[HEADER]=issue_assertion(authority.key,session='valid',method='POST',path=b.ROUTE,body=body,host=h.headers['Host'])
    assert admit(h,'POST');b.handle(h)
    assert responses[-1][0]==200 and responses[-1][1]['result']=={'pending':None}
    owner=h.mc_wallet_owner_root
    assert owner.parent==tmp_path
    # Replayed ticket fails; an origin-only request without verified ingress
    # also cannot read the store.
    h.rfile=io.BytesIO(body);assert not admit(h,'POST')
    assert not hasattr(h,'mc_wallet_owner_root');h.rfile=io.BytesIO(body);b.handle(h);assert responses[-1][0]==401


def test_org_404_preserves_stage_endpoint(monkeypatch,tmp_path):
    from main_computer.mcel_slh_worker_bridge import WorkerBridgeError
    controller=SimpleNamespace(login=lambda **kw:{'access_token':'token','role':'admin'})
    client=SimpleNamespace(request=lambda *a: (_ for _ in ()).throw(WorkerBridgeError('ENDPOINT_NOT_FOUND',404)),logout=lambda t:None)
    d={'target':'local','identity':'admin','address':'','port':'','pin':'','operation':'portfolio','arguments':{'limit':50,'before':''}}
    with pytest.raises(WorkerBridgeError) as err: route.execute_wallet_operation(d,local_controller=controller,local_client=client)
    assert err.value.status==404 and err.value.wallet_stage=='org-service' and err.value.wallet_endpoint=='/v1/wallets/portfolio'


def test_org_binding_verified_before_durable_managed_send(store,ledger):
    s=scoped(ledger);calls=[];d=request(ledger)
    binding={'hub_url':s['hub'],'wallet_address':SOURCE,'cluster_id':s['cluster_id'],'chain_id':s['chain_id'],'account_id':wallet_account_id(SOURCE)}
    controller=SimpleNamespace(login=lambda **kw:{'access_token':'token','role':'admin'})
    def call(method,path,token,body):
        calls.append(path)
        if path=='/v1/wallets': return {'schema':'main-computer.slh-org-wallet.v1','binding':binding}
        assert path=='/v1/wallets/managed-transfer' and store.pending()['scope']['network']=='dev'
        assert body=={'intent':d['intent']}
        return ledger.transfer_org_credits(intent=body['intent'],signature=d['signature'])
    client=SimpleNamespace(request=call,logout=lambda token:None)
    ctx={'target':'local','identity':'admin','address':'','port':'','pin':'','operation':'managed-transfer','arguments':{'intent':d['intent']}}
    b.observe_result(store,{'operation':'observe'},observation(ledger))
    binding['wallet_address']=DEST
    with pytest.raises(b.WalletBackendError,match='ORG_BINDING_UNVERIFIED'): route.execute_wallet_operation(ctx,local_controller=controller,local_client=client,store=store)
    assert store.pending() is None
    binding['wallet_address']=SOURCE
    assert route.execute_wallet_operation(ctx,local_controller=controller,local_client=client,store=store)['status']=='confirmed'
    assert calls==['/v1/wallets','/v1/wallets','/v1/wallets/managed-transfer']
    assert store.pending() is None and b.summary(store)['credit_totals']==[]
    assert store.history({'network':'dev','type':'transfer-receipt'})['total']==1


def test_network_health_distinguishes_hub_404_from_native(monkeypatch,store):
    from main_computer.slh.authority import SLHError
    class Reader:
        def __init__(self,*a):pass
        def request(self,*a):
            e=SLHError('HUB_ACCOUNT_UNAVAILABLE',503);e.upstream_status=404;raise e
    monkeypatch.setattr('main_computer.slh.organization_wallet.HubCreditReader',Reader)
    monkeypatch.setattr('main_computer.energy_chain.EnergyChainClient',RPC)
    result=b.execute(None,store,{'operation':'network-health','network':'dev'})
    assert result['hub_error']['http_status']==404 and result['native_state']=='CHAIN_VERIFIED'
    assert store.history({'type':'network-health'})['total']==1


def test_read_only_hub_does_not_reserve_new_credit_submission(monkeypatch,store,ledger):
    class Reader:
        def __init__(self,*args): pass
        def request(self,method,path,data=None,**kwargs):
            assert path.endswith('wallet-scope')
            return {'cluster_id':ledger.cluster_id,'chain_id':str(ledger.topology.network['chain_id']),'credit_transfer_supported':False}
    monkeypatch.setattr('main_computer.slh.organization_wallet.HubCreditReader',Reader)
    with pytest.raises(b.WalletBackendError,match='HUB_CREDIT_TRANSFER_NOT_SUPPORTED'):
        route.execute_portfolio_operation(None,request(ledger),store=store)
    assert store.pending() is None
