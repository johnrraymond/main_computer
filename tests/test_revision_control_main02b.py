"""Real API journal and bare Git publication; substitute only GitHub transport."""
import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service.origin_publication import OriginTransport
from main_computer.revision_service.publication_preflight import CheckoutGit
from main_computer.revision_remote import GitRemote
from main_computer.viewport_routes_revision_service import ROOT, dispatch
from test_revision_control_main02a import checkout, payload
from test_revision_service_revctrl02b1 import git
from test_revision_service_revctrl02b2 import start, wait

def intent(s,p,body):
    return dispatch(s,'POST',ROOT+'/intents','',{'kind':'publish_revision','project_id':p['id'],**body})[1]['plan']

def unlock(s,p):return s.transition(p['id'],'unlock',p['version'])

@pytest.fixture
def bare(checkout,tmp_path,monkeypatch):
    s,root,p=checkout;remote=tmp_path/'remote.git';remote.mkdir();git(remote,'init','--bare','--initial-branch=main','--template=')
    git(root,'push',str(remote),'HEAD:main')
    def env(self,target=None,*,objects=None):
        return GitRemote.env(self,{'kind':'test-bare'} if target else None,objects=objects)
    def argv(self,repo,args):
        return GitRemote.argv(self,repo,tuple(remote.as_uri() if x==self.target['url'] else x for x in args))
    monkeypatch.setattr(OriginTransport,'env',env);monkeypatch.setattr(OriginTransport,'argv',argv)
    return s,root,p,remote

def change(root,text):
    (root/'both.txt').write_text(text);git(root,'add','both.txt');git(root,'commit','-m','fixture change')

def test_origin_publication(bare):
    s,root,p,remote=bare;change(root,'publish this\n');body=payload(s,p)
    with pytest.raises(RevisionError) as e:intent(s,p,body)
    assert e.value.code=='WRITE_SCOPE_DENIED'
    p=unlock(s,p);body=payload(s,p);config=(root/'.git/config').read_bytes();idx=(root/'.git/index').read_bytes();refs=git(root,'show-ref')
    plan=intent(s,p,body);assert plan['evidence']['target']['kind']=='github-origin' and plan['evidence']['content_inspection']=='not_performed_by_revision_control'
    op,key=start(s,plan);result=wait(s,op,timeout=120);assert result['state']=='succeeded',result
    assert result['receipt']['verified'] and result['receipt']['new_oid']==body['revision']
    assert git(remote,'rev-parse','refs/heads/main').strip().decode()==body['revision']
    assert git(root,'show-ref')==refs and (root/'.git/config').read_bytes()==config and (root/'.git/index').read_bytes()==idx
    assert start(s,plan,key)[0]==op

def test_stale_revision(bare):
    s,root,p,remote=bare;p=unlock(s,p);old=git(remote,'rev-parse','refs/heads/main');change(root,'first\n');plan=intent(s,p,payload(s,p));change(root,'second\n')
    op,_=start(s,plan);result=wait(s,op);assert result['state']=='failed' and result['code']=='STALE_REVISION',result
    assert git(remote,'rev-parse','refs/heads/main')==old

def test_wrong_destination(bare):
    s,root,p,remote=bare;p=unlock(s,p);change(root,'next\n');body=payload(s,p)
    with pytest.raises(RevisionError) as e:intent(s,p,{**body,'destination':'github.com/example/wrong'})
    assert e.value.code=='STALE_DESTINATION'

def test_global_identity_commit(checkout):
    s,root,p=checkout;p=unlock(s,p)
    git(root,'config','--global','user.name','Global Author');git(root,'config','--global','user.email','global@example.invalid')
    git(root,'config','--local','--unset','user.name');git(root,'config','--local','--unset','user.email');config=(root/'.git/config').read_bytes()
    (root/'both.txt').write_text('global identity witness\n')
    plan=dispatch(s,'POST',ROOT+'/intents','',{'kind':'preserve_selected_work','project_id':p['id'],'expected_version':p['version'],'paths':['both.txt'],'source':'worktree','message':'Global identity witness'})[1]['plan']
    op,_=start(s,plan);result=wait(s,op);assert result['state']=='succeeded',result
    assert git(root,'show','-s','--format=%an <%ae>|%cn <%ce>','HEAD').strip()==b'Global Author <global@example.invalid>|Global Author <global@example.invalid>'
    assert (root/'.git/config').read_bytes()==config

def test_credential_helper_boundary(checkout,monkeypatch):
    s,root,p=checkout;target={'alias':'origin','kind':'github-origin','url':'https://github.com/example/main_computer.git','destination':'github.com/example/main_computer'}
    original=CheckoutGit.run;calls=[]
    def run(self,root,*args,**kw):
        if args[0]=='credential':
            calls.append(kw['stdin_data']);assert args==('credential','fill')
            return 0,b'protocol=https\nhost=github.com\nusername=fixture\npassword=fixture-secret\n'
        return original(self,root,*args,**kw)
    monkeypatch.setattr(CheckoutGit,'run',run)
    t=OriginTransport(root,target);env=t.env(target);assert env['GIT_CONFIG_GLOBAL'] and env['GIT_CONFIG_NOSYSTEM']=='1';assert env['GIT_ALLOW_PROTOCOL']=='https'
    assert any(v.startswith('Authorization: Basic ') for v in env.values());assert 'fixture-secret' not in str(target)
    assert len(calls)==1 and b'github.com/example/main_computer.git' in calls[0]
