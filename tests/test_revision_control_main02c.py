"""Configured Gitea: real Git executor, isolated simulated Gitea API/transport."""
import pytest
from main_computer.revision_remote import Gitea, GitRemote
from main_computer.revision_service import RevisionError
from main_computer.revision_service.local_gitea_publication import configured_target, transport
from main_computer.viewport_routes_revision_service import dispatch
from test_revision_control_main02a import checkout,call
from test_revision_control_main02b import change,intent,unlock
from test_revision_service_revctrl02b1 import git
from test_revision_service_revctrl02b2 import start,wait
from tools.revision_main02b_live_acceptance import exercise,Refused

@pytest.fixture
def local(checkout,tmp_path,monkeypatch):
    s,root,p=checkout;remote=tmp_path/'local.git';remote.mkdir();git(remote,'init','--bare','--initial-branch=main','--template=');git(root,'push',str(remote),'HEAD:main')
    monkeypatch.setenv('MAIN_COMPUTER_GITEA_HTTP_PORT','3000')
    git(root,'remote','set-url','local-gitea','http://localhost:3000/local/main_computer.git')
    state={'id':123,'full_name':'local/main_computer','private':True,'mirror':False,'archived':False,'empty':False,'hooks':[],'push_mirrors':[]}
    def identity(self):
        assert self._incumbent_checkout
        return {'id':7,'login':'local'}
    monkeypatch.setattr(Gitea,'identity',identity)
    monkeypatch.setattr(Gitea,'repository',lambda self,*a:{k:v for k,v in state.items() if k not in ('hooks','push_mirrors')})
    monkeypatch.setattr(Gitea,'inventory',lambda self,o,r,k:state[k])
    original_env=GitRemote.env;original_argv=GitRemote.argv
    def env(self,target=None,*,objects=None):
        return original_env(self,{'kind':'test-bare'} if target and target.get('configured_checkout_gitea') else target,objects=objects)
    def argv(self,repo,args):
        return original_argv(self,repo,tuple(remote.as_uri() if a=='http://localhost:3000/local/main_computer.git' else a for a in args))
    monkeypatch.setattr(GitRemote,'env',env);monkeypatch.setattr(GitRemote,'argv',argv)
    return s,root,p,remote,state

def payload(s,p):
    x=call(s,p,'remotes');r=next(r for r in x['remotes'] if r['name']=='local-gitea');assert r['preflight_supported']
    return dict(remote='local-gitea',destination=r['push'][0]['destination'],expected_version=x['project']['version'],revision=x['head']['head_oid'],branch=x['head']['branch'])

@pytest.mark.parametrize('private',[True,False],ids=['private','public'])
def test_actual_push_and_preserve_origin(local,private):
    s,root,p,remote,state=local;state['private']=private;change(root,'gitea publication witness\n');b=payload(s,p);config=(root/'.git/config').read_bytes();refs=git(root,'show-ref');idx=(root/'.git/index').read_bytes()
    pre=call(s,p,'publication-preflight','POST',b)['preflight'];assert pre['state']=='PASS_GITEA_PUSH_DRY_RUN' and pre['locked'] and pre['remote_repository_id']==123 and pre['private'] is private
    assert git(remote,'rev-parse','HEAD').strip().decode()!=b['revision']
    with pytest.raises(RevisionError) as e:intent(s,p,b)
    assert e.value.code=='WRITE_SCOPE_DENIED'
    p=unlock(s,p);b=payload(s,p);plan=intent(s,p,b);assert plan['evidence']['target']['configured_checkout_gitea'] and plan['evidence']['content_inspection']=='not_performed_by_revision_control' and plan['evidence']['remote_private'] is private
    op,_=start(s,plan);result=wait(s,op,timeout=120);assert result['state']=='succeeded',result
    assert result['receipt']['verified'] and result['receipt']['remote_repository_id']==123
    assert git(remote,'rev-parse','HEAD').strip().decode()==b['revision']
    assert state['private'] is private
    assert (root/'.git/config').read_bytes()==config and git(root,'show-ref')==refs and (root/'.git/index').read_bytes()==idx

@pytest.mark.parametrize('field,value,code',[('private',None,'REMOTE_UNVERIFIED'),('archived',True,'REMOTE_READ_ONLY'),('mirror',True,'REMOTE_READ_ONLY'),('push_mirrors',[{}],'REMOTE_FANOUT_UNPROVEN'),('hooks',[{'active':True}],'REMOTE_FANOUT_UNPROVEN')])
def test_policy(local,field,value,code):
    s,root,p,remote,state=local;state[field]=value
    with pytest.raises(RevisionError) as e:call(s,p,'publication-preflight','POST',payload(s,p))
    assert e.value.code==code
    p=unlock(s,p)
    with pytest.raises(RevisionError) as e:intent(s,p,payload(s,p))
    assert e.value.code==code

def test_destination_refusal(local):
    s,root,p,remote,state=local;b=payload(s,p)
    with pytest.raises(RevisionError) as e:call(s,p,'publication-preflight','POST',{**b,'destination':'localhost:3000/local/other'})
    assert e.value.code=='STALE_DESTINATION'
    git(root,'config','--add','remote.local-gitea.pushurl','http://localhost:3000/local/main_computer.git');git(root,'config','--add','remote.local-gitea.pushurl','http://example.invalid/local/main_computer.git')
    with pytest.raises(RevisionError) as e:configured_target(s,root)
    assert e.value.code=='GITEA_DESTINATION_REFUSED'

def test_identity_change_refusal(local):
    s,root,p,remote,state=local;change(root,'new\n');p=unlock(s,p);plan=intent(s,p,payload(s,p));state['id']=999
    op,_=start(s,plan);result=wait(s,op);assert result['state']=='failed' and result['code']=='STALE_PLAN',result

@pytest.mark.parametrize('private',[True,False],ids=['private','public'])
@pytest.mark.parametrize('outgoing',[True,False])
def test_runner(local,outgoing,private):
    s,root,p,remote,state=local;state['private']=private
    if outgoing:change(root,'runner witness\n')
    before=git(remote,'rev-parse','HEAD');report={'checks':{}}
    def api(method,path,body=None):
        try:return dispatch(s,method,path,'',body)[1]
        except RevisionError as e:raise Refused(e.code,e.status)
    assert exercise(api,report,root,confirm_lock_cycle=True,remote='local-gitea')==('PASS_PLAN_ONLY' if outgoing else 'PASS_NO_OUTGOING')
    assert report['checks']['original_lock_restored']=='PASS' and s.get(p['id'])['locked'] and git(remote,'rev-parse','HEAD')==before
    assert report['preflight']['private'] is private and state['private'] is private
    if outgoing:assert report['plan']['remote_private'] is private

def test_credential_scope(local,monkeypatch):
    s,root,p,remote,state=local
    from main_computer.gitea_lifecycle import GiteaLifecycle
    monkeypatch.delenv('MAIN_COMPUTER_GITEA_TOKEN',raising=False);monkeypatch.delenv(GiteaLifecycle.GIT_SERVER_LOCAL_PASSWORD_ENV,raising=False)
    from main_computer.revision_remote import RemoteError
    with pytest.raises(RemoteError):Gitea().credential_source()
    assert transport(configured_target(s,root)).targets.gitea.credential_source()=='incumbent-local-default'

def test_ui_contract():
    from pathlib import Path
    from main_computer.mcel_revision_control_application import compile_revision_control
    ir=compile_revision_control(Path(__file__).resolve().parents[1]);assert 'publish-local-gitea' in str(ir) and 'gitea-preflight' in str(ir)
