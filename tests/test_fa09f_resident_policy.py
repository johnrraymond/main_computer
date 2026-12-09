"""FA09F: actual SQLite policy authority with isolated simulated transport."""
from copy import deepcopy
from types import SimpleNamespace
from threading import RLock
import pytest
from tools.slh_seh_lab import resident_requester_live as f
from main_computer.slh.public_requests import PublicRequests
from main_computer.slh.authority import SLHError


class Client:
    def __init__(self, db, mode='normal'):
        self.db, self.mode, self.writes = db, mode, []
    def request(self, method, path, token):
        assert (method,path,token)==('GET',f.POLICY,'admin')
        return self.db.policy()
    def _pinned_request(self,method,path,token,body,authentication=False):
        assert (method,path,token,authentication)==('PATCH',f.POLICY,'admin',False)
        self.writes.append(deepcopy(body))
        if self.mode=='conflict' and len(self.writes)==1:
            self.db.configure({**body,'budget_credit_wei':str(f.PRICE*2)})
        result=self.db.configure(body)
        if (self.mode=='lost-activation' and len(self.writes)==1) or (self.mode=='lost-restoration' and len(self.writes)==2):
            raise TimeoutError('ack lost')
        return result


def make_db(tmp_path, used=0):
    db=PublicRequests(tmp_path,SimpleNamespace(wallet_service=None,_lock=RLock()))
    if used: admit(db,'prior',used)
    return db


def admit(db,rid,amount):
    with db._db() as conn:
        conn.execute('INSERT INTO admissions(request_id,device_id,digest,max_credit,hub_url,hub_id,cluster_id,chain_id,account_id) VALUES(?,?,?,?,?,?,?,?,?)',
                     (rid,'device','digest',str(amount),'hub','id','cluster','chain','account'))


@pytest.mark.parametrize('used',[0, 2*f.PRICE])
@pytest.mark.parametrize('initial_enabled',[False,True])
@pytest.mark.parametrize('mode',['normal','lost-restoration'])
def test_policy_grant_and_restore(tmp_path,used,initial_enabled,mode):
    db=make_db(tmp_path,used)
    if initial_enabled:
        db.configure({'expected_revision':0,'enabled':True,'max_request_credit_wei':str(3*f.PRICE),'budget_credit_wei':str(used+4*f.PRICE)})
    original=db.policy(); c=Client(db,mode); row={'before_policy':original,'policy_change_authorized':True}; journal=[]
    window=f.TemporaryRequesterPolicy(c,'admin',original,row,lambda stage:journal.append((stage,deepcopy(row),len(c.writes))))
    active=window.enable(); row['active_policy']=active
    assert active['enabled'] and int(active['max_request_credit_wei'])==f.PRICE
    assert int(active['budget_credit_wei'])-int(active['reserved_ceiling_credit_wei'])==f.PRICE
    admit(db,'test',f.PRICE); row['after_policy']=db.policy()
    window.restore()
    assert db.policy()=={**original,'revision':original['revision']+2,'reserved_ceiling_credit_wei':str(used+f.PRICE)}
    assert f.policy_transition_valid(row)
    assert [n for _,_,n in journal]==[0,1]
    assert journal[0][1]['requester_policy_transition']['status']=='ACTIVATION_PENDING'
    assert journal[1][1]['requester_policy_transition']['status']=='RESTORATION_PENDING'
    for key in ['policy_change_authorized','active_policy','after_policy']:
        bad=deepcopy(row); bad.pop(key); assert not f.policy_transition_valid(bad)
    bad=deepcopy(row); bad['requester_policy_transition']['final']['reserved_ceiling_credit_wei']=str(used); assert not f.policy_transition_valid(bad)


def test_lost_activation_restores_without_resubmission(tmp_path):
    db=make_db(tmp_path); original=db.policy(); c=Client(db,'lost-activation'); row={}
    w=f.TemporaryRequesterPolicy(c,'admin',original,row,lambda stage:None)
    with pytest.raises(TimeoutError): w.enable()
    w.restore()
    assert db.policy()=={**original,'revision':2}
    assert len(c.writes)==2


@pytest.mark.parametrize('when',['activation','restoration'])
def test_concurrent_admin_edit_not_overwritten(tmp_path,when):
    db=make_db(tmp_path); original=db.policy(); c=Client(db,'conflict' if when=='activation' else 'normal'); row={}
    w=f.TemporaryRequesterPolicy(c,'admin',original,row,lambda stage:None)
    if when=='activation':
        with pytest.raises(SLHError): w.enable()
    else:
        active=w.enable()
        db.configure({'expected_revision':active['revision'],'enabled':False,'max_request_credit_wei':'0','budget_credit_wei':'0'})
    expected=db.policy()
    with pytest.raises(RuntimeError): w.restore()
    assert db.policy()==expected and len(c.writes)==1


def test_already_bounded(tmp_path):
    db=make_db(tmp_path); db.configure({'expected_revision':0,'enabled':True,'max_request_credit_wei':str(f.PRICE),'budget_credit_wei':str(f.PRICE)})
    original=db.policy(); c=Client(db); row={'before_policy':original,'policy_change_authorized':True}
    w=f.TemporaryRequesterPolicy(c,'admin',original,row,lambda stage:None)
    row['active_policy']=w.enable(); admit(db,'test',f.PRICE); row['after_policy']=db.policy(); w.restore()
    assert not c.writes and f.policy_transition_valid(row)


def test_prior_disabled_policy_preflight_retryable():
    row={'schema':f.SCHEMA,'lane':'resident-requester','network':'mainnet','status':'BLOCKED','authorized':True,
         'stage':'start','stages':['start'],'finished_at':'done','reason':'RESIDENT_REQUESTER_POLICY_DISABLED',
         'checks':{'admin_logged_out':True,'resident_binding':True}}
    assert f.retryable(row)
    assert not f.retryable({**row,'requester_policy_transition':{}})
    assert not f.retryable({**row,'stage':'resident-requester-policy-activation-pending'})
