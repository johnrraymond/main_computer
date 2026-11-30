"""Read adapter verification without real FDB or financial writes."""
import time
from types import SimpleNamespace
from threading import RLock
import pytest
from main_computer.exp_wallet_read import portfolio_request, wallet_scope
from main_computer.hub_credit_models import HubCreditAccount, HubCreditTransaction
from main_computer.wallet_portfolio import canonical_read
from main_computer.multisession_key_signing import private_key_to_address, sign_personal_message
from main_computer.exp_fdb_hub import ExperimentalFoundationDbHubServerHandler
from main_computer import mcel_wallet_backend as backend
from urllib.error import URLError

KEY='11'*32
W=private_key_to_address(KEY)
OTHER=private_key_to_address('22'*32)

@pytest.fixture
def handler():
    account=HubCreditAccount(account_id=W,owner_address=W,available_credit_wei=1234567890123456789)
    rows=[HubCreditTransaction(transaction_id=x,account_id=wallet,transaction_type='bridge_deposit_completed',credits=0,credit_wei=1,created_at='2026-01-01',metadata={'private':'hidden'}).as_dict() for x,wallet in [('a',W),('b',W),('c',OTHER)]]
    ledger=SimpleNamespace(fdb=SimpleNamespace(transactional=lambda fn:fn),db=None,
        _account_from_payload=lambda payload,aid: account if aid==W else HubCreditAccount(account_id=aid),
        _read_dict=lambda *args:None,_list_dicts=lambda *args:rows)
    server=SimpleNamespace(stable_topology=SimpleNamespace(cluster_id='exp-test',network={'chain_id':42424242}),credit_ledger=ledger,multisession_key_store_lock=RLock())
    h=SimpleNamespace(server=server,headers={},_load_multisession_key_store_unlocked=lambda:{'keys':{'key-fixture':{'status':'active','wallet_address':W,'chain_id':'42424242'}}})
    return h


def test_public_scope_route(handler):
    handler.path='/api/hub/v1/credits/wallet-scope'
    captured=[]
    handler._send_json=lambda body,**kw: captured.append(body)
    ExperimentalFoundationDbHubServerHandler.do_GET(handler)
    assert captured==[{'ok':True,'cluster_id':'exp-test','chain_id':'42424242','credit_transfer_supported':False}]


def test_signed_read_and_pagination(handler):
    intent={'schema':'main-computer.wallet-read.v1','cluster_id':'exp-test','chain_id':'42424242','wallet_address':W,'expires_at':int(time.time())+300}
    req={'intent':intent,'signature':sign_personal_message(canonical_read(intent),KEY),'limit':1,'before':''}
    view=portfolio_request(handler,req)
    assert view['balance']['available_credit_wei']=='1234567890123456789'
    assert view['transactions'][0]['transaction_id']=='b' and view['next_cursor']=='b'
    assert 'metadata' not in view['transactions'][0]
    assert portfolio_request(handler,{**req,'before':'b'})['transactions'][0]['transaction_id']=='a'
    assert view['bridge_deposit_coverage']=='NOT_IMPLEMENTED'
    with pytest.raises(PermissionError): portfolio_request(handler,{**req,'intent':{**intent,'wallet_address':OTHER}})
    with pytest.raises(PermissionError): portfolio_request(handler,{**req,'intent':{**intent,'cluster_id':'different'}})


def test_msk_scope_and_unsigned_denial(handler):
    req={'wallet_address':W,'limit':50,'before':''}
    with pytest.raises(PermissionError): portfolio_request(handler,req)
    handler.headers['Authorization']='Bearer key-fixture'
    assert portfolio_request(handler,req)['wallet_address']==W
    with pytest.raises(PermissionError): portfolio_request(handler,{**req,'wallet_address':OTHER})
    handler._load_multisession_key_store_unlocked=lambda:{'keys':{'key-fixture':{'status':'revoked','wallet_address':W,'chain_id':'42424242'}}}
    with pytest.raises(PermissionError): portfolio_request(handler,req)


def test_post_dispatch_preserves_auth(handler):
    handler.path='/api/hub/v1/credits/wallet-portfolio'
    handler._preflight_post=lambda:True
    handler._read_json=lambda:{'wallet_address':W,'limit':50,'before':''}
    got=[]
    handler._send_json=lambda body,status=200:got.append((status,body))
    ExperimentalFoundationDbHubServerHandler.do_POST(handler)
    assert got[0][0]==403
    handler.headers['Authorization']='Bearer key-fixture'
    ExperimentalFoundationDbHubServerHandler.do_POST(handler)
    assert got[1][0]==200 and got[1][1]['wallet_address']==W


def test_connection_refusal_is_distinct_from_wrong_chain():
    assert backend._connection_refused(URLError(ConnectionRefusedError(111,'refused')))
    assert not backend._connection_refused(TimeoutError())
    assert not backend._connection_refused(ValueError('RPC_CHAIN_MISMATCH'))


def test_optional_network_requires_both_connections_refused(monkeypatch):
    from main_computer.slh.authority import SLHError
    class Reader:
        def __init__(self,*args): pass
        def request(self,*args):
            raise SLHError('HUB_ACCOUNT_UNAVAILABLE',503) from ConnectionRefusedError(111,'refused')
    class RPC:
        def __init__(self,*args,**kwargs): pass
        def rpc(self,*args): raise URLError(ConnectionRefusedError(111,'refused'))
    monkeypatch.setattr('main_computer.slh.organization_wallet.HubCreditReader',Reader)
    monkeypatch.setattr('main_computer.energy_chain.EnergyChainClient',RPC)
    assert backend.network_health('test')['network_state']=='NOT_RUNNING'
    assert 'network_state' not in backend.network_health('dev')
    def http_503(self,*args):
        err=SLHError('HUB_ACCOUNT_UNAVAILABLE',503);err.upstream_status=503;raise err
    monkeypatch.setattr(Reader,'request',http_503)
    assert 'network_state' not in backend.network_health('test')
