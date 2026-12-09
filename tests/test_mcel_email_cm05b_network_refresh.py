"""CM05B network-only renewal: strict admission and no premature write."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from tools import mcel_email_cm05b_acceptance as b
from tools.mcel_email_full_functional_acceptance import Blocked

BASE={'a':'incumbent@example.test'}
OLD={'id':'container','networks':{'default':'old'},'mounts':['volume|/data']}
NEW={'id':'container','networks':{'default':'new'},'mounts':['volume|/data']}

@pytest.fixture
def setup(monkeypatch):
    j=SimpleNamespace(data={'baseline':deepcopy(BASE),'gofer_identity':deepcopy(OLD),'cleanup_verified':True},set=Mock())
    state={'identity':deepcopy(NEW),'inventory':deepcopy(BASE),'pending':False}
    remote=object()
    def admit(root,view,source,host,net,base):
        assert view.data['gofer_identity']==state['identity']
        assert view.data['baseline']==BASE
        b.require(view.data['cleanup_verified'],'PRIOR_CLEANUP')
        return remote,{'fixture':'private'}
    monkeypatch.setattr(b.h,'gofer_identity',lambda _:deepcopy(state['identity']))
    monkeypatch.setattr(b,'inventory',lambda _:deepcopy(state['inventory']))
    monkeypatch.setattr(b.cred,'pending',lambda _:state['pending'])
    monkeypatch.setattr(b.cm05,'admit',Mock(side_effect=admit))
    return j,state,remote

def call(j,authorized=True,base=BASE):
    return b.admit_fixture(None,j,{},'coolify-b','testnet',base,authorized)

def test_refresh_requires_explicit_authorization(setup):
    j,_,_=setup
    with pytest.raises(Blocked,match='AUTHORIZATION_REQUIRED'):call(j,False)
    b.cm05.admit.assert_not_called();j.set.assert_not_called()

def test_network_only_provisional_refresh(setup):
    j,_,remote=setup
    r,pws,refresh=call(j)
    assert r is remote and refresh=={'previous':OLD,'current':NEW,'changed_network_count':1}
    assert j.data['gofer_identity']==OLD
    assert b.cm05.admit.call_args.args[1] is not j
    j.set.assert_not_called()

def test_no_refresh_for_identical_identity(setup):
    j,state,_=setup;state['identity']=deepcopy(OLD)
    assert call(j,False)[2] is None
    assert b.cm05.admit.call_args.args[1] is j

@pytest.mark.parametrize('field,value,error',[
    ('id','different','CONTAINER_OR_MOUNTS_CHANGED'),
    ('mounts',['new|/data'],'CONTAINER_OR_MOUNTS_CHANGED'),
    ('networks',{'different':'new'},'NETWORK_MEMBERSHIP_CHANGED'),
    ('networks',{'default':'new','extra':'id'},'NETWORK_MEMBERSHIP_CHANGED'),
    ('networks',{'default':None},'NETWORK_MEMBERSHIP_CHANGED'),
])
def test_refuse_other_drift(setup,field,value,error):
    j,state,_=setup;state['identity'][field]=value
    with pytest.raises(Blocked,match=error):call(j)
    b.cm05.admit.assert_not_called();j.set.assert_not_called()

def test_refuse_account_drift(setup):
    j,_,_=setup
    with pytest.raises(Blocked,match='INCUMBENT_ACCOUNTS_CHANGED'):call(j,base={})
    b.cm05.admit.assert_not_called();j.set.assert_not_called()

def test_refuse_dirty_or_pending_fixture(setup):
    j,state,_=setup;j.data['cleanup_verified']=False
    with pytest.raises(Blocked,match='PRIOR_CLEANUP'):call(j)
    j.data['cleanup_verified']=True;state['pending']=True
    with pytest.raises(Blocked,match='MANAGED_RECOVERY_PENDING'):call(j)
    assert j.data['gofer_identity']==OLD;j.set.assert_not_called()

def test_refuse_drift_during_admission(setup,monkeypatch):
    j,state,_=setup
    monkeypatch.setattr(b.h,'gofer_identity',Mock(side_effect=[NEW,OLD]))
    with pytest.raises(Blocked,match='IDENTITY_CHANGED_DURING_ADMISSION'):call(j)
    j.set.assert_not_called()

def test_refuse_account_change_during_admission(setup):
    j,state,_=setup;state['inventory']={}
    with pytest.raises(Blocked,match='ACCOUNTS_CHANGED_DURING_ADMISSION'):call(j)
    j.set.assert_not_called()
