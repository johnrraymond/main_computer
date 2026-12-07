"""MAIN02D: one digest/operation, two independent real Git publication outcomes."""
import json
import subprocess
from pathlib import Path
import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service.remote_ops import RemoteOperations
from main_computer.revision_service.origin_publication import OriginTransport
from main_computer.revision_service.selected import SelectedRevisions
from main_computer.revision_remote import GitRemote
from main_computer.viewport_routes_revision_service import dispatch, ROOT
from test_revision_control_main02a import checkout, call
from test_revision_control_main02b import change, unlock
from test_revision_control_main02c import local
from test_revision_service_revctrl02b1 import git
from test_revision_service_revctrl02b2 import start, wait


@pytest.fixture
def dual(local,tmp_path,monkeypatch):
    s,root,p,gitea,state=local
    origin=tmp_path/'origin.git';origin.mkdir();git(origin,'init','--bare','--initial-branch=main','--template=');git(root,'push',str(origin),'HEAD:main')
    def env(self,target=None,*,objects=None):return GitRemote.env(self,{'kind':'test-bare'} if target else None,objects=objects)
    def argv(self,repo,args):return GitRemote.argv(self,repo,tuple(origin.as_uri() if x==self.target['url'] else x for x in args))
    monkeypatch.setattr(OriginTransport,'env',env);monkeypatch.setattr(OriginTransport,'argv',argv)
    return s,root,p,origin,gitea,state


def head(root):return git(root,'rev-parse','HEAD').strip().decode()


def body(s,p):
    x=call(s,p,'remotes');by={r['name']:r for r in x['remotes']}
    return {'kind':'publish_all','project_id':p['id'],'expected_version':x['project']['version'],'branch':x['head']['branch'],'revision':x['head']['head_oid'],'destinations':{k:by[k]['push'][0]['destination'] for k in ('origin','local-gitea')}}


def plan(s,p):return dispatch(s,'POST',ROOT+'/intents','',body(s,p))[1]['plan']


@pytest.mark.parametrize('already_current',[False,True],ids=['both-outgoing','origin-current'])
def test_push_all(dual,already_current):
    s,root,p,origin,gitea,state=dual;old=head(root);change(root,'dual publication witness\n');new=head(root)
    if already_current:git(root,'push',str(origin),'HEAD:main')
    with pytest.raises(RevisionError) as err:plan(s,p)
    assert err.value.code=='WRITE_SCOPE_DENIED'
    p=unlock(s,p);before=[git(root,'show-ref'),(root/'.git/config').read_bytes(),(root/'.git/index').read_bytes(),(root/'both.txt').read_bytes()]
    pl=plan(s,p);legs=pl['evidence']['destinations'];assert set(legs)=={'origin','local-gitea'} and all(v['state']=='ready' for v in legs.values())
    assert legs['origin']['evidence']['new_oid']==legs['local-gitea']['evidence']['new_oid']==new
    assert head(gitea)==old and head(origin)==(new if already_current else old)
    with pytest.raises(RevisionError) as err:dispatch(s,'POST',ROOT+'/plans/'+pl['id']+'/execute','',{'digest':pl['digest'],'idempotency_key':'noapproval0123456789','confirm':False})
    assert err.value.code=='APPROVAL_REQUIRED'
    op,key=start(s,pl);result=wait(s,op,timeout=120);assert result['state']=='succeeded',result
    r=result['receipt'];assert r['verified'] and r['revision']==new and head(origin)==head(gitea)==new
    assert all(v['state']=='succeeded' and v['receipt']['verified'] for v in r['destinations'].values())
    assert r['destinations']['origin']['receipt'].get('already_synchronized',False) is already_current
    assert (s.state_root/'remote-receipts'/f'{op}-local-gitea').is_file()
    assert (s.state_root/'remote-receipts'/f'{op}-origin').is_file() is not already_current
    assert [git(root,'show-ref'),(root/'.git/config').read_bytes(),(root/'.git/index').read_bytes(),(root/'both.txt').read_bytes()]==before
    assert start(s,pl,key)[0]==op


def test_partial_failure_continues(dual):
    s,root,p,origin,gitea,state=dual;old=head(root);change(root,'publish with stale origin\n');new=head(root);p=unlock(s,p);pl=plan(s,p)
    # External ref moves after approval; no overwrite, but Gitea can succeed.
    git(root,'push',str(origin),'HEAD:main')
    op,_=start(s,pl);result=wait(s,op,timeout=120);assert result['state']=='failed' and result['code']=='PARTIAL_PUBLICATION',result
    legs=result['receipt']['destinations'];assert legs['origin']['state']=='failed' and legs['origin']['code']=='STALE_PLAN';assert legs['local-gitea']['receipt']['verified'] and head(gitea)==new


def test_blocked_destination_visible_in_plan(dual):
    s,root,p,origin,gitea,state=dual;old=head(root);change(root,'publish only admitted origin\n');p=unlock(s,p);state['archived']=True
    pl=plan(s,p);assert pl['evidence']['destinations']['local-gitea']=={'state':'blocked','code':'REMOTE_READ_ONLY'}
    op,_=start(s,pl);result=wait(s,op,timeout=120);assert result['code']=='PARTIAL_PUBLICATION',result
    assert head(origin)==head(root) and head(gitea)==old


def test_changed_head_refuses_both(dual):
    s,root,p,origin,gitea,state=dual;old=head(root);p=unlock(s,p);change(root,'first\n');pl=plan(s,p);change(root,'later\n')
    op,_=start(s,pl);result=wait(s,op,timeout=120);assert result['state']=='failed' and result['code']=='PUBLICATION_FAILED',result
    assert all(v['code']=='STALE_REVISION' for v in result['destinations'].values());assert head(origin)==head(gitea)==old


def test_reconcile_one_unknown_without_replaying_other(dual,monkeypatch):
    s,root,p,origin,gitea,state=dual;p=unlock(s,p);change(root,'recovery witness\n');pl=plan(s,p)
    original=RemoteOperations.gated
    def gated(self,op,plan,argv,env):
        original(self,op,plan,argv,env)
        if plan.get('remote')=='origin':raise RevisionError('REMOTE_OUTCOME_UNKNOWN','simulated interrupted readback',409)
    monkeypatch.setattr(RemoteOperations,'gated',gated)
    op,_=start(s,pl);result=wait(s,op,timeout=120);assert result['state']=='recovery_required',result
    assert result['destinations']['local-gitea']['state']=='succeeded' and result['destinations']['origin']['state']=='recovery_required'
    assert head(origin)==head(gitea)==head(root)
    receipt=result['destinations']['local-gitea']['receipt']
    monkeypatch.setattr(RemoteOperations,'gated',lambda *a,**k:pytest.fail('reconciliation attempted a push'))
    # Child process has exited; marker proves completion. PID can be reused on
    # some systems, so explicitly mark the simulated exited process as absent.
    monkeypatch.setattr('main_computer.revision_service.remote_ops.process_may_be_alive',lambda pid:False)
    final=dispatch(s,'POST',ROOT+'/operations/'+op+'/reconcile','',{'confirm':True})[1]['operation']
    assert final['state']=='succeeded' and final['receipt']['verified'],final
    assert final['destinations']['local-gitea']['receipt']==receipt
    assert final['destinations']['origin']['receipt']['reconciled']


def test_bad_destination_refused(dual):
    s,root,p,origin,gitea,state=dual;p=unlock(s,p);b=body(s,p);b['destinations']['origin']='github.com/elsewhere/project'
    with pytest.raises(RevisionError) as err:dispatch(s,'POST',ROOT+'/intents','',b)
    assert err.value.code=='STALE_DESTINATION'


def test_native_progress_port():
    root=Path(__file__).resolve().parents[1]
    result=subprocess.run(['node',str(root/'tests/revision_control_main02d_progress.cjs')],cwd=root,capture_output=True,text=True,timeout=30)
    assert result.returncode==0,result.stdout+'\n'+result.stderr
