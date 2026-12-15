"""GLR10B3: real isolated publication and separate website credential grants.
Only the HTTPS endpoint is substituted with a disposable local bare remote.
No GitHub access or real user credential acquisition in these tests.
"""
import json
import os
import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service.origin_publication import OriginTransport, resolve_origin
from main_computer.revision_service.publication_preflight import CheckoutGit, trusted
from main_computer.revision_service.remote_ops import RemoteOperations
from main_computer.revision_service.selected import SelectedRevisions
from main_computer.revision_remote import GitRemote
from main_computer.viewport_routes_revision_service import ROOT, dispatch
from test_revision_service_website_production import workspace, refuse
from test_revision_service_revctrl02b1 import git
from test_revision_service_revctrl02b2 import start, wait
from test_revision_control_main02b import change
from test_revision_control_main02a import call

GRANT='MAIN_COMPUTER_REVISION_WEBSITE_ORIGINS'
PRODUCTION='MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS'
DEST='github.com/gtlibrary/backend-frontend'
URL='https://github.com/GtLibrary/Backend-Frontend.git'

@pytest.fixture
def website(workspace,tmp_path,monkeypatch):
    install,site,other,configure=workspace
    s=configure(install,site,other)
    git(site,'remote','add','origin',URL)
    git(other,'remote','add','origin',URL)
    git(site,'remote','add','local-gitea','http://localhost:3000/example/other.git')
    remote=tmp_path/'website.git';remote.mkdir();git(remote,'init','--bare','--initial-branch=main','--template=')
    git(site,'push',str(remote),'HEAD:main')
    monkeypatch.setenv(GRANT,json.dumps({str(site):DEST}))
    p,_=s.register(str(site),'Great Library');q,_=s.register(str(other),'Other')
    calls=[]
    def env(self,target=None,*,objects=None):
        if target:
            assert self.service is s
            assert resolve_origin(s,self.root,target['destination'])==target
            calls.append((self.root,target['destination']))
        return GitRemote.env(self,{'kind':'test-bare'} if target else None,objects=objects)
    def argv(self,repo,args):
        return GitRemote.argv(self,repo,tuple(remote.as_uri() if x==self.target['url'] else x for x in args))
    monkeypatch.setattr(OriginTransport,'env',env);monkeypatch.setattr(OriginTransport,'argv',argv)
    return s,install,site,other,p,q,remote,calls


def body(s,p):
    h=s.git.state(s.boundary(p['path']))
    return {'remote':'origin','destination':DEST,'revision':h['head_oid'],'branch':h['branch'],'expected_version':p['version']}


def plan(s,p,**extra):
    return dispatch(s,'POST',ROOT+'/intents','',{'kind':'publish_revision','project_id':p['id'],**body(s,p),**extra})[1]['plan']


def preflight(s,p,**extra):
    return call(s,p,'publication-preflight','POST',{**body(s,p),**extra})['preflight']


def test_exact_website_publication(website):
    s,install,site,other,p,q,remote,calls=website
    assert not trusted(s,site)
    listing=call(s,p,'remotes'); by={r['name']:r for r in listing['remotes']}
    assert by['origin']['preflight_supported'] and not by['local-gitea']['preflight_supported']
    assert listing['credential_scope']=='explicit_website_origin' and listing['local_commit_identity_required']
    assert not calls and not call(s,q,'remotes')['configured_origin_push_enabled']
    change(site,'qualified independent outgoing commit\n')
    old=git(remote,'rev-parse','HEAD')
    result=preflight(s,p)
    assert result['passed'] and result['locked'] and not result['publication_authorized'] and git(remote,'rev-parse','HEAD')==old
    refuse('WRITE_SCOPE_DENIED',lambda:plan(s,p))
    p=s.transition(p['id'],'unlock',p['version']);q=s.transition(q['id'],'unlock',q['version'])
    paths=[install/'.git/index',site/'.git/index',site/'.git/config',site/'site.json',other/'.git/index',other/'both.txt']
    before=[f.read_bytes() for f in paths]; refs=[git(r,'show-ref') for r in (install,site,other)]
    pl=plan(s,p); assert pl['evidence']['target']['destination']==DEST
    refuse('APPROVAL_REQUIRED',lambda:dispatch(s,'POST',ROOT+'/plans/'+pl['id']+'/execute','',{'digest':pl['digest'],'idempotency_key':'noapproval0123456789','confirm':False}))
    op,key=start(s,pl);r=wait(s,op,timeout=120);assert r['state']=='succeeded',r
    assert r['receipt']['verified'] and git(remote,'rev-parse','HEAD')==git(site,'rev-parse','HEAD')
    assert before==[f.read_bytes() for f in paths] and refs==[git(r,'show-ref') for r in (install,site,other)]
    assert start(s,pl,key)[0]==op
    assert calls and all(c==(site,DEST) for c in calls)


@pytest.mark.parametrize('defect',['no-grant','wrong-repo','wrong-destination','changed-origin','production-revoked','boundary-revoked','duplicate-map','malformed-map','push-rewrite'])
def test_refuse_before_contact(website,monkeypatch,defect):
    s,install,site,other,p,q,remote,calls=website
    p=s.transition(p['id'],'unlock',p['version']);q=s.transition(q['id'],'unlock',q['version'])
    if defect=='no-grant':monkeypatch.delenv(GRANT)
    elif defect=='wrong-repo':p=q
    elif defect=='wrong-destination':monkeypatch.setenv(GRANT,json.dumps({str(site):'github.com/example/different'}))
    elif defect=='changed-origin':git(site,'remote','set-url','origin','https://github.com/example/different.git')
    elif defect=='production-revoked':monkeypatch.setenv(PRODUCTION,str(install))
    elif defect=='boundary-revoked':(site/'.git/info/exclude').write_text('')
    elif defect=='duplicate-map':monkeypatch.setenv(GRANT,'{'+json.dumps(str(site))+':'+json.dumps(DEST)+','+json.dumps(str(site))+':'+json.dumps(DEST)+'}')
    elif defect=='malformed-map':monkeypatch.setenv(GRANT,'[]')
    else:git(site,'config','url.https://github.com/example/.pushInsteadOf','https://github.com/GtLibrary/')
    old=git(remote,'rev-parse','HEAD')
    for operation in (lambda:preflight(s,p),lambda:plan(s,p)):
        with pytest.raises(RevisionError) as err:operation()
        assert err.value.code in {'PREFLIGHT_SCOPE_DENIED','WEBSITE_PRODUCTION_INTENT_REFUSED','ORIGIN_DESTINATION_REFUSED','WRITE_SCOPE_DENIED','INVALID_WEBSITE_ORIGINS'}
    assert not calls and git(remote,'rev-parse','HEAD')==old


def test_no_other_remote_grants(website):
    s,install,site,other,p,q,remote,calls=website;p=s.transition(p['id'],'unlock',p['version'])
    refuse('PREFLIGHT_SCOPE_DENIED',lambda:preflight(s,p,remote='local-gitea'))
    refuse('WEBSITE_PRODUCTION_INTENT_REFUSED',lambda:plan(s,p,remote='local-gitea'))
    refuse('WEBSITE_PRODUCTION_INTENT_REFUSED',lambda:plan(s,p,destination='github.com/example/other'))
    for kind in ('publish_all','publish_checkpoint','fetch_remote_revision','provision_gitea_repository','create_gitea_release','switch_branch'):
        refuse('WEBSITE_PRODUCTION_INTENT_REFUSED',lambda:dispatch(s,'POST',ROOT+'/intents','',{'kind':kind,'project_id':p['id'],**body(s,p)}))
    ro=RemoteOperations(SelectedRevisions(s))
    refuse('REMOTE_WRITE_SCOPE_DENIED',lambda:ro.context(p['id'],p['version'],write=True))
    refuse('REMOTE_WRITE_SCOPE_DENIED',lambda:ro.evidence(p['id'],p['version'],'publish_revision',{'branch':'main','revision':body(s,p)['revision']}))
    assert not calls


@pytest.mark.parametrize('defect',['grant','production','origin','head','boundary'])
def test_approval_invalidated(website,monkeypatch,defect):
    s,install,site,other,p,q,remote,calls=website;p=s.transition(p['id'],'unlock',p['version'])
    change(site,'first approved\n');pl=plan(s,p);old=git(remote,'rev-parse','HEAD');calls.clear()
    if defect=='grant':monkeypatch.delenv(GRANT)
    elif defect=='production':monkeypatch.setenv(PRODUCTION,str(install))
    elif defect=='origin':git(site,'remote','set-url','origin','https://github.com/example/different.git')
    elif defect=='head':change(site,'unapproved revision\n')
    else:(site/'.git/info/exclude').write_text('')
    if defect in ('grant','production','boundary'):
        with pytest.raises(RevisionError) as err:start(s,pl)
        assert err.value.code in ('WRITE_SCOPE_DENIED','WEBSITE_PRODUCTION_INTENT_REFUSED')
    else:
        op,_=start(s,pl);r=wait(s,op);assert r['state']=='failed',r
        assert r['code'] in ('STALE_REVISION','ORIGIN_DESTINATION_REFUSED')
    assert not calls and git(remote,'rev-parse','HEAD')==old


def test_non_fast_forward_refused(website):
    s,install,site,other,p,q,remote,calls=website;p=s.transition(p['id'],'unlock',p['version'])
    change(site,'remote accepted change\n');git(site,'push',str(remote),'HEAD:main');old=git(remote,'rev-parse','HEAD')
    git(site,'reset','--hard','HEAD^');change(site,'divergent change\n')
    refuse('NON_FAST_FORWARD',lambda:plan(s,p));assert git(remote,'rev-parse','HEAD')==old


def test_credential_lookup_scope_and_revocation(website,monkeypatch):
    s,install,site,other,p,q,remote,calls=website
    target=resolve_origin(s,site,DEST);t=OriginTransport(site,target,service=s)
    original=CheckoutGit.run;lookups=[]
    def run(self,root,*args,**kw):
        if args==('-c','credential.useHttpPath=true','credential','fill'):
            assert root==site and kw['stdin_data']==('url='+target['url']+'\n\n').encode()
            lookups.append(root)
            return 0,b'protocol=https\nhost=github.com\npath=gtlibrary/backend-frontend.git\nusername=fixture\npassword=fixture-secret\n'
        assert 'credential' not in args
        return original(self,root,*args,**kw)
    monkeypatch.setattr(CheckoutGit,'run',run)
    assert t.authorization().startswith('Basic ') and len(lookups)==1
    assert t.authorization().startswith('Basic ') and len(lookups)==1
    monkeypatch.delenv(GRANT)
    refuse('REMOTE_WRITE_SCOPE_DENIED',t.authorization)
    refuse('REMOTE_WRITE_SCOPE_DENIED',OriginTransport(site,target,service=s).authorization)
    assert len(lookups)==1


def test_credential_wrong_path_rejected(website,monkeypatch):
    from main_computer.revision_remote import RemoteError
    s,install,site,other,p,q,remote,calls=website
    target=resolve_origin(s,site,DEST);original=CheckoutGit.run
    def run(self,root,*args,**kw):
        if args==('-c','credential.useHttpPath=true','credential','fill'):
            return 0,b'protocol=https\nhost=github.com\npath=example/other.git\nusername=fixture\npassword=fixture-secret\n'
        return original(self,root,*args,**kw)
    monkeypatch.setattr(CheckoutGit,'run',run)
    with pytest.raises(RemoteError) as err:OriginTransport(site,target,service=s).authorization()
    assert err.value.code=='CREDENTIAL_REQUIRED' and 'fixture-secret' not in str(err.value)
