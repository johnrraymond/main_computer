"""Real Git discovery and API dispatch; outbound GitHub exchange simulated."""
from pathlib import Path
from types import SimpleNamespace
import pytest
from main_computer.revision_service import RevisionError, RevisionService
from main_computer.revision_service.publication_preflight import CheckoutGit
from main_computer.viewport_routes_revision_service import ROOT, dispatch, scope_config, register_main_for_viewport
from test_revision_service_revctrl02b1 import commit_fixture, git, enroll

ORIGIN='https://github.com/example/main_computer.git'

@pytest.fixture
def checkout(tmp_path,monkeypatch):
    home=tmp_path/'home';home.mkdir();root=home/'main_computer';root.mkdir()
    install=home/'installed';install.mkdir()
    monkeypatch.setenv('HOME',str(home));monkeypatch.setenv('USERPROFILE',str(home))
    monkeypatch.setenv('XDG_CONFIG_HOME',str(home/'xdg'))
    monkeypatch.setattr(Path,'home',classmethod(lambda cls:home))
    for k in ('MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS','MAIN_COMPUTER_REVISION_ISOLATED_WRITE_ROOTS','MAIN_COMPUTER_REVISION_READ_ROOTS'):
        monkeypatch.delenv(k,raising=False)
    commit_fixture(root)
    git(root,'remote','add','origin',ORIGIN)
    git(root,'remote','add','local-gitea','http://localhost:3000/mc/main_computer.git')
    git(root,'config','branch.main.remote','origin');git(root,'config','branch.main.merge','refs/heads/main')
    server=SimpleNamespace(debug_root=install,revision_discover_user_checkout=True,signal=lambda *a,**k:None)
    service=scope_config(server);project=register_main_for_viewport(server)['project']
    return service,root,project


def call(s,p,kind,method='GET',body=None):
    return dispatch(s,method,f'{ROOT}/repositories/{p["id"]}/{kind}','',body)[1]


def payload(s,p):
    h=call(s,p,'remotes')['head']
    return {'remote':'origin','expected_version':p['version'],'revision':h['head_oid'],'branch':h['branch'],'destination':'github.com/example/main_computer'}


def test_discover(checkout):
    s,root,p=checkout;before=(root/'.git/config').read_bytes()
    result=call(s,p,'remotes');by={r['name']:r for r in result['remotes']}
    assert result['project']['locked'] and not result['network_contacted']
    assert result['head']['branch']=='main' and result['head']['head_state']=='attached'
    assert by['origin']['push'][0]['destination']=='github.com/example/main_computer'
    assert by['origin']['preflight_supported'] and not by['local-gitea']['preflight_supported']
    assert by['local-gitea']['push'][0]['repository']=='mc/main_computer.git'
    assert by['local-gitea']['push'][0]['port']==3000
    assert result['tracking']=={'remote':'origin','ref':'refs/heads/main'}
    assert result['local_commit_identity_configured'] and not result['local_commit_identity_required']
    assert result['effective_identity']['author']=={'available':True,'name':'Fixture Author','email':'fixture@example.invalid'}
    assert result['effective_identity']['committer']['available']
    assert (root/'.git/config').read_bytes()==before
    assert 'publication.preflight.github_origin' in dispatch(s,'GET',ROOT+'/remote-capabilities','')[1]['features']


def test_dry_run(checkout,monkeypatch):
    s,root,p=checkout;body=payload(s,p);seen=[];original=CheckoutGit.run;exit_code=0
    def run(self,root,*args,**kw):
        if args[0]!='push':return original(self,root,*args,**kw)
        argv,env=self.command(root,args);seen.append((args,argv,env))
        return exit_code,b'SECRET_NEVER_RETURNED'
    monkeypatch.setattr(CheckoutGit,'run',run)
    files=[root/'.git/config',root/'.git/index',root/'.git/HEAD',root/'.git/refs/heads/main',root/'both.txt']
    before=[f.read_bytes() for f in files]
    result=call(s,p,'publication-preflight','POST',body)['preflight']
    assert result['passed'] and result['state']=='PASS_ORIGIN_PUSH_DRY_RUN'
    assert result['locked'] and not result['publication_authorized'] and not result['live_push_verified']
    assert not result['outgoing_security_scan_completed'] and 'SECRET' not in str(result)
    args,argv,env=seen[0]
    assert args==('push','--dry-run','--no-verify','--no-signed','--no-follow-tags','--recurse-submodules=no','--porcelain','origin',body['revision']+':refs/heads/main')
    assert '--force' not in argv and '-u' not in argv
    assert env['GIT_TERMINAL_PROMPT']=='0' and env['GCM_INTERACTIVE']=='Never' and env['GIT_ALLOW_PROTOCOL']=='https'
    assert 'GIT_CONFIG_NOSYSTEM' not in env and 'GIT_CONFIG_GLOBAL' not in env
    assert [f.read_bytes() for f in files]==before and s.get(p['id'])==p
    exit_code=128
    result=call(s,p,'publication-preflight','POST',body)['preflight']
    assert not result['passed'] and result['git_exit_code']==128 and 'SECRET' not in str(result)


def test_refusals(checkout,monkeypatch):
    s,root,p=checkout;body=payload(s,p);original=CheckoutGit.run
    def run(self,root,*args,**kw):
        assert args[0]!='push','network attempted'
        return original(self,root,*args,**kw)
    monkeypatch.setattr(CheckoutGit,'run',run)
    def refuse(code,change={}):
        with pytest.raises(RevisionError) as e:call(s,p,'publication-preflight','POST',{**body,**change})
        assert e.value.code==code
    for change,code in [({'expected_version':99},'STALE_VERSION'),({'revision':'0'*40},'STALE_REVISION'),({'branch':'other'},'STALE_REVISION'),({'destination':'github.com/other/repo'},'STALE_DESTINATION'),({'remote':'unrecognized'},'PREFLIGHT_REMOTE_UNSUPPORTED'),({'remote':'local-gitea'},'GITEA_DESTINATION_REFUSED'),({'url':'https://evil.invalid'},'INVALID_FIELDS')]:refuse(code,change)
    for url in ['https://user:secret@github.com/example/main_computer.git','https://evil.invalid/example/main_computer.git','https://github.com/example/main_computer.git?secret=abc']:
        git(root,'remote','set-url','origin',url);refuse('ORIGIN_DESTINATION_REFUSED');assert 'secret' not in str(call(s,p,'remotes'))
    git(root,'remote','set-url','origin',ORIGIN)
    git(root,'config','--add','remote.origin.pushurl',ORIGIN);git(root,'config','--add','remote.origin.pushurl','https://github.com/example/other.git');refuse('ORIGIN_DESTINATION_REFUSED')
    git(root,'config','--unset-all','remote.origin.pushurl');git(root,'config','url.https://github.com/other/.pushInsteadOf','https://github.com/example/');refuse('ORIGIN_DESTINATION_REFUSED')


def test_scope(checkout):
    s,root,p=checkout;body=payload(s,p)
    other=s.main_root/'other';other.mkdir();commit_fixture(other);git(other,'remote','add','origin',ORIGIN)
    other_project=enroll(s,other,'Other')
    assert call(s,other_project,'remotes')['effective_identity'] is None
    with pytest.raises(RevisionError) as e:call(s,other_project,'publication-preflight','POST',body)
    assert e.value.code=='PREFLIGHT_SCOPE_DENIED'
    disabled=RevisionService(s.state_root,s.roots,main_root=s.main_root,checkout_root=root)
    with pytest.raises(RevisionError) as e:call(disabled,p,'publication-preflight','POST',body)
    assert e.value.code=='PREFLIGHT_SCOPE_DENIED'
    archived=s.transition(p['id'],'archive',p['version'])
    with pytest.raises(RevisionError) as e:call(s,archived,'publication-preflight','POST',{**body,'expected_version':archived['version']})
    assert e.value.code=='PREFLIGHT_SCOPE_DENIED'


def test_inflight_change(checkout,monkeypatch):
    s,root,p=checkout;body=payload(s,p);original=CheckoutGit.run
    def run(self,root,*args,**kw):
        if args[0]=='push':
            git(root,'commit','--allow-empty','-m','changed concurrently');return 0,b''
        return original(self,root,*args,**kw)
    monkeypatch.setattr(CheckoutGit,'run',run)
    with pytest.raises(RevisionError) as e:call(s,p,'publication-preflight','POST',body)
    assert e.value.code=='STALE_PREFLIGHT'


def test_global_identity_discovered_for_trusted_checkout(checkout):
    s,root,p=checkout
    git(root,'config','--global','user.name','Global Author');git(root,'config','--global','user.email','global@example.invalid')
    git(root,'config','--local','--unset','user.name');git(root,'config','--local','--unset','user.email')
    observed=call(s,p,'remotes')
    assert observed['effective_identity']['author']['name']=='Global Author'
    assert not observed['local_commit_identity_configured'] and not observed['local_commit_identity_required']
