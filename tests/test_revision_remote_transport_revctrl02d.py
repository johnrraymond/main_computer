"""Standalone real Git and incumbent extraction witnesses, no production endpoints."""
import ast
import base64
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import pytest
from main_computer.gitea_lifecycle import ExistingGitea
from main_computer.revision_remote import GitRemote, Gitea, Targets, RemoteError, digest
from tools.revision_remote_mount import extract_lifecycle, route_extension, executor_extension

ROOT=Path(__file__).resolve().parents[1]
POLICY={'version':0,'blocked_names':[],'deny_patterns':{}}

def git(path,*args):
    return subprocess.check_output(['git','-C',str(path),*args],stderr=subprocess.DEVNULL).strip()

def commit(path,text='initial',content=b'normal data\n'):
    (path/'file.txt').write_bytes(content);git(path,'add','file.txt');git(path,'commit','-m',text);return git(path,'rev-parse','HEAD').decode()

@pytest.fixture
def repos(tmp_path):
    if not shutil.which('git'):pytest.fail('Git required for REVCTRL acceptance')
    local=tmp_path/'repo';local.mkdir();git(local,'init','--initial-branch=main','--template=');git(local,'config','user.name','Fixture');git(local,'config','user.email','fixture@example.invalid');git(local,'config','core.autocrlf','false')
    initial=commit(local)
    remotes=tmp_path/'remotes';remotes.mkdir();remote=remotes/'origin.git';remote.mkdir();git(remote,'init','--bare','--initial-branch=main','--template=')
    env={'MAIN_COMPUTER_REVISION_REMOTE_TARGETS':json.dumps({'fixture':{'kind':'test-bare','path':str(remote)}}),'MAIN_COMPUTER_REVISION_REMOTE_TEST_ROOT':str(remotes)}
    state=tmp_path/'state';state.mkdir();transport=GitRemote(Targets(env));target=transport.targets.get('fixture')
    return local,remote,state,transport,target,initial

def push(local,state,t,e):
    with t.scratch(local,state) as (repo,fmt):
        result=subprocess.run(t.push_args(repo,e),env=t.env(e['target']),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
        assert result.returncode==0,(result.returncode,result.stderr.decode('utf-8','replace'))
        assert t.remote_ref(repo,e['target'],e['ref'])==e['new_oid']

def test_exact_initial_and_incremental_publication(repos):
    local,remote,state,t,target,first=repos
    second=commit(local,'second',b'next bytes\n');idx=(local/'.git/index').read_bytes();refs=git(local,'show-ref')
    p=t.publication(local,state,target,'main',second,POLICY)
    assert p['old_oid'] is None and set(p['outgoing_commits'])=={first,second} and p['security']['status']=='passed'
    push(local,state,t,p);assert git(remote,'rev-parse','refs/heads/main').decode()==second
    assert (local/'.git/index').read_bytes()==idx and git(local,'show-ref')==refs
    third=commit(local,'third',b'more\n');p=t.publication(local,state,target,'main',third,POLICY)
    assert p['old_oid']==second and p['outgoing_commits']==[third];push(local,state,t,p)
    assert t.compare(local,state,target,'main')['state']=='equal'


def test_outgoing_secret_removed_later_still_blocked(repos):
    local,remote,state,t,target,first=repos
    push(local,state,t,t.publication(local,state,target,'main',first,POLICY))
    value=b'-----BEGIN PRIVATE KEY-----\nfictional fixture only';secret=commit(local,'secret fixture',value);last=commit(local,'removed',b'ordinary\n')
    p=t.publication(local,state,target,'main',last,POLICY)
    assert p['security']['status']=='blocked' and any(f['commit']==secret and f['rule']=='private_key' for f in p['security']['findings'])
    assert value.decode() not in json.dumps(p) and git(remote,'rev-parse','refs/heads/main').decode()==first


def test_policy_and_commit_metadata_scan(repos):
    local,remote,state,t,target,first=repos
    latest=commit(local,'contains fixture_marker',b'normal\n');policy={'version':1,'blocked_names':['file.txt'],'deny_patterns':{'fixture_rule':'fixture_marker'}}
    p=t.publication(local,state,target,'main',latest,policy);assert p['security']['status']=='blocked' and p['policy_digest']==digest(policy)
    assert {'blocked_path','fixture_rule'}<={x['rule'] for x in p['security']['findings']}
    assert 'fixture_marker' not in json.dumps(p)


def test_concurrent_remote_advance_refuses_exact_lease(repos):
    local,remote,state,t,target,first=repos
    push(local,state,t,t.publication(local,state,target,'main',first,POLICY));second=commit(local,'second',b'second')
    plan=t.publication(local,state,target,'main',second,POLICY)
    third=commit(local,'third',b'third');push(local,state,t,t.publication(local,state,target,'main',third,POLICY))
    with t.scratch(local,state) as (scratch,fmt):
        r=subprocess.run(t.push_args(scratch,plan),env=t.env(target),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
        assert r.returncode!=0
    assert git(remote,'rev-parse','refs/heads/main').decode()==third
    with pytest.raises(RemoteError) as e:t.publication(local,state,target,'main',second,POLICY)
    assert e.value.code=='NON_FAST_FORWARD'


def test_fetch_objects_without_worktree_or_index_mutation(repos):
    local,remote,state,t,target,first=repos
    push(local,state,t,t.publication(local,state,target,'main',first,POLICY))
    external=state/'other';external.mkdir();git(external,'init','--initial-branch=main','--template=');git(external,'config','user.name','Other');git(external,'config','user.email','other@example.invalid');git(external,'fetch',str(remote),'main');git(external,'reset','--hard','FETCH_HEAD')
    new=commit(external,'other update',b'remote only\n');git(external,'push',str(remote),'HEAD:main')
    assert t.compare(local,state,target,'main')['state']=='fetch_required';idx=(local/'.git/index').read_bytes();refs=git(local,'show-ref')
    with t.scratch(local,state,write_objects=True) as (scratch,fmt):
        t.run(scratch,'fetch','--no-tags','--no-write-fetch-head','--no-auto-maintenance','--no-recurse-submodules',target['url'],'refs/heads/main:refs/heads/incoming',target=target,objects=local/'.git/objects',timeout=30)
        assert t.run(scratch,'rev-parse','refs/heads/incoming',objects=local/'.git/objects')[1].strip().decode()==new
    assert t.compare(local,state,target,'main')['state']=='behind';assert (local/'.git/index').read_bytes()==idx and git(local,'show-ref')==refs and (local/'file.txt').read_bytes()==b'normal data\n'


def test_publish_lightweight_checkpoint_no_overwrite(repos):
    local,remote,state,t,target,first=repos
    git(local,'tag','milestone',first);p=t.publication(local,state,target,'milestone',first,POLICY,tag=True);push(local,state,t,p)
    assert git(remote,'rev-parse','refs/tags/milestone').decode()==first
    with pytest.raises(RemoteError) as e:t.publication(local,state,target,'milestone',first,POLICY,tag=True)
    assert e.value.code=='REMOTE_TAG_EXISTS'


def test_targets_and_credentials_are_operator_scoped(tmp_path):
    with pytest.raises(RemoteError):Targets({}).get('not-configured')
    with pytest.raises(RemoteError):Gitea({}).auth()
    env={'MAIN_COMPUTER_GIT_SERVER_LOCAL_PASSWORD':'existing-test-password'};g=Gitea(env)
    assert g.auth().startswith('Basic ') and base64.b64decode(g.auth()[6:]).decode()=='local:existing-test-password'
    t=Targets({'MAIN_COMPUTER_REVISION_REMOTE_TARGETS':json.dumps({'outside':{'kind':'https','url':'https://user:pass@example.invalid/a/b.git'}})})
    with pytest.raises(RemoteError):t.get('outside')
    t=Targets({'MAIN_COMPUTER_REVISION_REMOTE_TARGETS':json.dumps({'external':{'kind':'https','url':'https://example.invalid/a/b.git','username':'existing','credential_env':'EXISTING_GIT_TOKEN'}}),'EXISTING_GIT_TOKEN':'test-only-secret'})
    target=t.get('external');transport=GitRemote(t);env=transport.env(target)
    assert env['GIT_ALLOW_PROTOCOL']=='https' and 'test-only-secret' not in json.dumps(target)
    assert 'test-only-secret' not in json.dumps(transport.argv(tmp_path,('ls-remote',target['url'])))


def test_gitea_http_inventory_provision_and_no_credential_leak():
    calls=[];repos={};releases={};password='existing-fixture-password';auth='Basic '+base64.b64encode(('local:'+password).encode()).decode()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def reply(self,status,obj):
            b=json.dumps(obj).encode();self.send_response(status);self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
        def do_GET(self):
            calls.append(('GET',self.path))
            if self.path=='/api/v1/version':return self.reply(200,{'version':'1.24-fixture'})
            if self.headers.get('Authorization')!=auth:return self.reply(401,{'error':'secret response '+password})
            if self.path=='/api/v1/user':return self.reply(200,{'id':9,'login':'local','password':password})
            if '/push_mirrors?' in self.path:return self.reply(200,[{'remote_name':'mirror','interval':'8h','remote_address':'https://secret:credential@example.invalid','remote_password':password,'last_error':password}])
            if self.path=='/api/v1/repos/local/fixture/releases/tags/milestone':return self.reply(200,releases['milestone']) if 'milestone' in releases else self.reply(404,{})
            if self.path=='/api/v1/repos/local/fixture':return self.reply(200,repos['fixture']) if 'fixture' in repos else self.reply(404,{})
            return self.reply(404,{})
        def do_POST(self):
            calls.append(('POST',self.path));body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if self.headers.get('Authorization')!=auth:return self.reply(401,{})
            if self.path=='/api/v1/repos/local/fixture/releases':
                assert body=={'tag_name':'milestone','target_commitish':'a'*40,'name':'Fixture release','body':'','draft':True,'prerelease':False}
                releases['milestone']={'id':123,'tag_name':'milestone','name':'Fixture release','draft':True,'prerelease':False};return self.reply(201,releases['milestone'])
            assert body=={'name':'fixture','private':True,'auto_init':False,'default_branch':'main'}
            repos['fixture']={'id':91,'name':'fixture','full_name':'local/fixture','private':True,'empty':True,'default_branch':'main'};self.reply(201,repos['fixture'])
    srv=ThreadingHTTPServer(('127.0.0.1',0),Handler);th=threading.Thread(target=srv.serve_forever,daemon=True);th.start()
    try:
        g=Gitea({'MAIN_COMPUTER_GITEA_HTTP_PORT':str(srv.server_port),'MAIN_COMPUTER_GIT_SERVER_LOCAL_PASSWORD':password})
        assert g.health()['version']=='1.24-fixture';assert g.repository('local','fixture') is None
        assert g.provision('local','fixture')['id']==91
        with pytest.raises(RemoteError) as e:g.provision('local','fixture')
        assert e.value.code=='REMOTE_EXISTS' and len([c for c in calls if c[0]=='POST'])==1
        assert g.create_release('local','fixture','milestone','a'*40,'Fixture release',True)['id']==123
        with pytest.raises(RemoteError) as e:g.create_release('local','fixture','milestone','a'*40,'Fixture release',True)
        assert e.value.code=='RELEASE_EXISTS'
        result=g.inventory('local','fixture','push_mirrors');assert result[0]['remote_name']=='mirror' and password not in json.dumps(result) and 'credential' not in json.dumps(result)
    finally:srv.shutdown();srv.server_close();th.join()


def test_shared_lifecycle_extraction_and_never_install_on_new_start(tmp_path):
    original=(ROOT/'main_computer/git_tools.py').read_text();migrated=extract_lifecycle(ROOT,original)
    assert extract_lifecycle(ROOT,migrated)==migrated
    node=next(n for n in ast.parse(migrated).body if isinstance(n,ast.ClassDef) and n.name=='GitToolsService')
    assert node.bases[0].id=='GiteaLifecycle' and not any(isinstance(n,ast.FunctionDef) and n.name=='git_server_status' for n in node.body)
    lifecycle=ExistingGitea(tmp_path);calls=[]
    def fake(args,**kwargs):
        calls.append(args);return {'returncode':0,'stdout':'','stderr':''}
    lifecycle._run_docker_compose=fake
    assert lifecycle.start_existing()['ok'] is False and calls==[['ps','-a','-q','gitea']]
    calls.clear()
    def existing(args,**kwargs):
        calls.append(args);return {'returncode':0,'stdout':'existing-container' if args[0]=='ps' else '','stderr':''}
    lifecycle._run_docker_compose=existing
    assert lifecycle.start_existing()=={'ok':True,'installed':False,'returncode':0} and calls==[['ps','-a','-q','gitea'],['start','gitea']]


def test_guarded_mount_recognizes_exact_anchors_and_refuses_drift():
    # Minimal syntax witness, not a substitute for the installed C source.
    route="""def dispatch(service, method, path, query, body=None):
    parts = []
    if any(not SEGMENT.fullmatch(p) for p in parts):
        error('INVALID_PATH','Noncanonical revision path.')
    if method == 'GET':
        return {'tranche':'REVCTRL-02C'}
"""
    patched=route_extension(route);assert route_extension(patched)==patched and 'dispatch_remote(service, method, parts, query, body)' in patched
    with pytest.raises(RuntimeError):route_extension(route.replace('SEGMENT.fullmatch','OTHER.fullmatch'))
    worker="""class SelectedRevisions:
    def worker(self, op):
        try:
            if True:
                if True:
                    if plan['kind']=='switch_branch':
                        pass
        finally:
            pass
    def reconcile(self, op, confirm):
        if plan['kind']=='switch_branch':
            pass
"""
    result=executor_extension(worker);ast.parse(result);assert executor_extension(result)==result
