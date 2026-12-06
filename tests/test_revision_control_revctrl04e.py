"""Self-contained acceptance grants and real HTTP Git publication through scheduler.
Gitea REST is a bounded local protocol fixture, not the incumbent service.
"""
from __future__ import annotations
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import threading
import time
from types import SimpleNamespace
from urllib.parse import urlsplit, unquote
import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service import live_fixture as grants
from main_computer.revision_service.remote_ops import RemoteOperations
from main_computer.revision_service.selected import SelectedRevisions
from main_computer.viewport_routes_revision_service import scope_config, dispatch, ROOT as API
from main_computer.revision_service.group_runtime import start_for_viewport,stop_for_viewport
from tools import revision_control_live_acceptance as live
from test_revision_control_revctrl04c import configured, state
from test_revision_service_revctrl02b1 import git, enroll


@pytest.fixture
def gitea_http(tmp_path,monkeypatch,request):
    remote_root=tmp_path/'remotes';(remote_root/'local').mkdir(parents=True)
    repos={};calls=[];errors=[]
    use_incumbent=getattr(request,'param',None)=='incumbent'
    from main_computer.gitea_lifecycle import GiteaLifecycle
    password=GiteaLifecycle.GIT_SERVER_LOCAL_PASSWORD_DEFAULT if use_incumbent else 'isolated-fixture-password';auth='Basic '+base64.b64encode(('local:'+password).encode()).decode()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def reply(self,status,value):
            data=json.dumps(value).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
        def do_GET(self):self.handle_request('GET')
        def do_POST(self):self.handle_request('POST')
        def handle_request(self,method):
            url=urlsplit(self.path);path=url.path;calls.append((method,path))
            body=self.rfile.read(int(self.headers.get('Content-Length','0')))
            try:
                if self.headers.get('Authorization')!=auth:return self.reply(401,{})
                if path=='/api/v1/user':return self.reply(200,{'id':12,'login':'local'})
                if method=='POST' and path=='/api/v1/user/repos':
                    b=json.loads(body);name=b['name'];assert grants.RUN.fullmatch(name) and b=={'name':name,'private':True,'auto_init':False,'default_branch':'main'},b
                    if name in repos:return self.reply(409,{})
                    dest=remote_root/'local'/(name+'.git');dest.mkdir();git(dest,'init','--bare','--template=','--initial-branch=main');git(dest,'config','http.receivepack','true')
                    repos[name]={'id':100+len(repos),'name':name,'full_name':'local/'+name,'private':True,'empty':True,'mirror':False,'archived':False,'default_branch':'main'}
                    return self.reply(201,repos[name])
                if path.startswith('/api/v1/repos/local/'):
                    name,*tail=path[len('/api/v1/repos/local/'):].split('/')
                    if name not in repos:return self.reply(404,{})
                    if tail in (['hooks'],['push_mirrors']):return self.reply(200,[])
                    if tail:return self.reply(404,{})
                    dest=remote_root/'local'/(name+'.git');repos[name]['empty']=not bool(git(dest,'for-each-ref'))
                    return self.reply(200,repos[name])
                if path.startswith('/local/') and '.git/' in path:
                    name=path.split('/')[2].removesuffix('.git');assert name in repos
                    env={k:v for k,v in os.environ.items() if not k.upper().startswith('GIT_')}
                    env.update(GIT_PROJECT_ROOT=str(remote_root),GIT_HTTP_EXPORT_ALL='1',REQUEST_METHOD=method,PATH_INFO=unquote(path),QUERY_STRING=url.query,CONTENT_TYPE=self.headers.get('Content-Type',''),CONTENT_LENGTH=str(len(body)),REMOTE_USER='local',GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull)
                    r=subprocess.run(['git','http-backend'],env=env,input=body,capture_output=True,timeout=30)
                    assert r.returncode==0,{'exit':r.returncode,'stderr':r.stderr.decode(errors='replace')}
                    head,sep,data=r.stdout.partition(b'\r\n\r\n')
                    if not sep:head,sep,data=r.stdout.partition(b'\n\n')
                    assert sep, r.stdout[:300]
                    headers=[line.split(b':',1) for line in head.splitlines()];code=next((int(v.strip().split()[0]) for k,v in headers if k.lower()==b'status'),200)
                    self.send_response(code)
                    for k,v in headers:
                        if k.lower() not in (b'status',b'content-length'):self.send_header(k.decode(),v.strip().decode())
                    self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data);return
                return self.reply(404,{})
            except Exception as e:errors.append(repr(e));self.reply(500,{'error':'fixture server error'})
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    for k,v in {'MAIN_COMPUTER_GITEA_HTTP_PORT':str(server.server_port),'MAIN_COMPUTER_GIT_SERVER_LOCAL_PASSWORD':password,'MAIN_COMPUTER_REVISION_REMOTE_TARGETS':'{}','MAIN_COMPUTER_REVISION_REMOTE_WRITE_TARGETS':''}.items():monkeypatch.setenv(k,v)
    monkeypatch.delenv('MAIN_COMPUTER_GITEA_TOKEN',raising=False)
    if use_incumbent:monkeypatch.delenv('MAIN_COMPUTER_GIT_SERVER_LOCAL_PASSWORD',raising=False)
    try:yield remote_root,repos,calls,errors
    finally:server.shutdown();server.server_close();thread.join()


def fresh(configured,suffix='a'*12):
    root,_,outside=configured;s=scope_config(SimpleNamespace(debug_root=root));name='revctrl-fixture-'+suffix;p=outside/name;p.mkdir();git(p,'init','--template=','--initial-branch=main');git(p,'config','user.name','Acceptance');git(p,'config','user.email','fixture@example.invalid');git(p,'config','core.autocrlf','false');return s,p,enroll(s,p,name)['id']


def post(s,pid,action='',body=None):return dispatch(s,'POST',API+'/repositories/'+pid+'/live-fixture'+action,'',body if body is not None else {'expected_version':1,'confirm':True})[1]


def test_fixture_grant_is_exact_private_expiring_and_revocable(configured,gitea_http,monkeypatch):
    s,p,pid=fresh(configured);r=post(s,pid);alias=r['binding']['target'];remote=r['repository'];assert remote['private'] and remote['empty']
    assert os.environ['MAIN_COMPUTER_REVISION_REMOTE_TARGETS']=='{}' and os.environ['MAIN_COMPUTER_REVISION_REMOTE_WRITE_TARGETS']==''
    t=RemoteOperations(SelectedRevisions(s));binding=r['binding'];target=t.target(binding,write=True,root=p,pid=pid);assert target['fixture_repository_id']==remote['id']
    s,other,other_id=fresh(configured,'b'*12)
    with pytest.raises(RevisionError,match='grant'):t.target(binding,write=True,root=other,pid=other_id)
    with pytest.raises(RevisionError) as e:post(s,pid)
    assert e.value.code=='LIVE_FIXTURE_ALREADY_RESERVED'
    _,repos,calls,_=gitea_http;repos[p.name]['id']+=1
    with pytest.raises(RevisionError) as e:t.target(binding,write=True,root=p,pid=pid)
    assert e.value.code=='LIVE_FIXTURE_REMOTE_UNVERIFIED';repos[p.name]['id']-=1
    with s.db(write=True) as db:db.execute('UPDATE revision_live_fixtures SET expires=? WHERE pid=?',(time.time()-1,pid))
    with pytest.raises(RevisionError) as e:t.target(binding,write=True,root=p,pid=pid)
    assert e.value.code=='LIVE_FIXTURE_AUTHORIZATION_EXPIRED'
    out=post(s,pid,'/revoke',{'confirm':True});assert out['authorization_revoked'] and out['repository_id']==remote['id']
    assert post(s,pid,'/revoke',{'confirm':True})==out
    assert len([v for v in calls if v==('POST','/api/v1/user/repos')])==1


def test_refuses_unapproved_nonempty_and_existing_remote(configured,gitea_http):
    s,p,pid=fresh(configured)
    with pytest.raises(RevisionError) as e:post(s,pid,body={'expected_version':1,'confirm':False})
    assert e.value.code=='APPROVAL_REQUIRED'
    (p/'content.txt').write_text('not an empty acceptance project')
    with pytest.raises(RevisionError) as e:post(s,pid)
    assert e.value.code=='LIVE_FIXTURE_NOT_FRESH'
    (p/'content.txt').unlink()
    # Pre-existing target with matching name must not be touched.
    from main_computer.revision_remote import Gitea
    existing=Gitea().provision('local',p.name)
    with pytest.raises(RevisionError) as e:post(s,pid)
    assert e.value.code=='REMOTE_EXISTS'
    assert Gitea().repository('local',p.name)['id']==existing['id']
    out=post(s,pid,'/revoke',{'confirm':True});assert out['repository_id'] is None and out['authorization_revoked']


def test_reserved_alias_not_bindable_or_usable_for_other_intents(configured,gitea_http):
    s,p,pid=fresh(configured);r=post(s,pid);alias=r['binding']['target'];s,other,other_id=fresh(configured,'b'*12)
    with pytest.raises(RevisionError) as e:dispatch(s,'POST',API+'/repositories/'+other_id+'/remote-binding','',{'target':alias,'expected_version':1,'expected_binding_version':0})
    assert e.value.code=='LIVE_FIXTURE_SCOPE_DENIED'
    for kind,extra in [('publish_revision',{'branch':'other','revision':'a'*40}),('fetch_remote_revision',{'branch':'main'}),('provision_gitea_repository',{})]:
        with pytest.raises(RevisionError) as e:dispatch(s,'POST',API+'/intents','',{'project_id':pid,'expected_version':1,'kind':kind,**extra})
        assert e.value.code=='LIVE_FIXTURE_SCOPE_DENIED'


@pytest.mark.parametrize("gitea_http",["configured","incumbent"],indirect=True)
def test_full_harness_publishes_real_git_http_and_cleans_up(configured,gitea_http,monkeypatch):
    from main_computer.mcel_document_candidate_drafts import handle_candidate_draft
    root,_,outside=configured;monkeypatch.setattr(live,'ROOT',root)
    server=SimpleNamespace(debug_root=root,mc_gateway_verifier=object(),signal=lambda *a,**kw:None)
    def call(method,path,body=None):
        if path=='/api/applications/docs/candidate-draft/write':
            out=[];handler=SimpleNamespace(server=server,_read_json=lambda:body,_docs_drafts_root=lambda:root/'runtime/legacy-drafts',_send_json=lambda payload,status=200:out.append((status,payload)))
            handle_candidate_draft(handler,write=True);status,value=out[0]
        else:
            parsed=urlsplit(path);status,value=dispatch(scope_config(server),method,parsed.path,parsed.query,body)
        assert 200<=status<300 and value.get('ok'),{'path':path,'status':status,'response':value};return value
    try:
        start_for_viewport(server);report={'checks':{},'scheduler':state(server)};live.require_scheduler(call,report,os.getpid())
        live.fixture(None,call,SimpleNamespace(fixture_root=str(outside),gitea_target=None,auto_gitea=True,timeout=240),report)
        assert report['checks']=={'scheduler_editor_group':'PASS','live_gitea_publication':'PASS','fixture_cleanup':'PASS'},report
        expected_source='configured-password' if os.environ.get('MAIN_COMPUTER_GIT_SERVER_LOCAL_PASSWORD') else 'incumbent-local-default'
        assert report['gitea_fixture_preflight']['credential_source']==expected_source,report['gitea_fixture_preflight']
        assert report['fixture_authorization_cleanup']['authorization_revoked'] and report['fixture_group_cleanup']=='paused',report
        remote_root,repos,calls,errors=gitea_http;assert not errors,errors
        dest=remote_root/'local'/(Path(report['fixture_repository']).name+'.git')
        assert git(dest,'rev-parse','refs/heads/main').decode().strip()==report['fixture_job']['commit_revision']
        assert git(dest,'show','refs/heads/main:document.json')==git(Path(report['fixture_repository']),'show','HEAD:document.json')
        assert not any(method=='DELETE' for method,_ in calls)
        with pytest.raises(RevisionError) as e:call('GET',API+'/repositories/'+report['fixture_project_id']+'/remote-status?branch=main')
        assert e.value.code=='LIVE_FIXTURE_AUTHORIZATION_EXPIRED'
    finally:stop_for_viewport(server)


def test_lost_provision_response_attempts_revocation_and_group_pause(monkeypatch):
    report={'checks':{}};calls=[]
    def failed(*a):
        report.update(fixture_project_id='a'*32,fixture_group_id='b'*32,fixture_grant_requested=True)
        raise RuntimeError('lost response')
    monkeypatch.setattr(live,'_fixture',failed)
    def call(method,path,body=None):
        calls.append((method,path,body))
        if path.endswith('/revoke'):return {'authorization_revoked':True,'state':'revoked'}
        if method=='GET':return {'group':{'paused':False,'archived':False,'version':3}}
        return {'group':{'paused':True,'archived':False}}
    with pytest.raises(RuntimeError,match='lost response'):live.fixture(None,call,None,report)
    assert calls[0][1].endswith('/revoke') and calls[-1][1].endswith('/pause') and report['checks']['fixture_cleanup']=='PASS'


def test_authentication_preflight_before_any_fixture_mutation(configured,gitea_http,monkeypatch):
    root,_,outside=configured;monkeypatch.setattr(live,'ROOT',root)
    monkeypatch.delenv('MAIN_COMPUTER_GITEA_TOKEN',raising=False);monkeypatch.delenv('MAIN_COMPUTER_GIT_SERVER_LOCAL_PASSWORD',raising=False)
    s=scope_config(SimpleNamespace(debug_root=root));calls=[];report={'checks':{}}
    def call(method,path,body=None):
        calls.append((method,path));return dispatch(s,method,path,'',body)[1]
    with pytest.raises(RevisionError) as e:live.fixture(None,call,SimpleNamespace(fixture_root=str(outside),gitea_target=None,auto_gitea=True,timeout=240),report)
    assert e.value.code=='GITEA_AUTHENTICATION_REFUSED'
    assert 'HTTP 401' in str(e.value) and 'incumbent-local-default' in str(e.value)
    assert gitea_http[2]==[('GET','/api/v1/user')],gitea_http[2]
    assert calls==[('GET',API+'/live-fixture-capabilities')] and not list(outside.iterdir())
    assert not report.get('fixture_project_id')


def test_revoked_plan_cannot_release_git_child(configured,gitea_http):
    from test_revision_service_revctrl02d import intent,execute
    s,p,pid=fresh(configured);grant=post(s,pid)
    (p/'document.json').write_text('{"fixture":true}');git(p,'add','document.json');git(p,'commit','-m','acceptance');head=git(p,'rev-parse','HEAD').decode().strip()
    plan=intent(s,pid,'publish_revision',branch='main',revision=head)
    post(s,pid,'/revoke',{'confirm':True})
    operation,_=execute(s,plan)
    assert operation['state']=='failed' and operation['code']=='LIVE_FIXTURE_AUTHORIZATION_EXPIRED',operation
    remote_root,_,calls,errors=gitea_http;assert not git(remote_root/'local'/(p.name+'.git'),'for-each-ref') and not errors
    assert not any(path.endswith('/git-receive-pack') for _,path in calls)


def test_revocation_after_prepare_prevents_child_release(configured,gitea_http,monkeypatch):
    from test_revision_service_revctrl02d import intent,execute
    s,p,pid=fresh(configured);post(s,pid)
    (p/'document.json').write_text('{"fixture":true}');git(p,'add','document.json');git(p,'commit','-m','acceptance');head=git(p,'rev-parse','HEAD').decode().strip()
    plan=intent(s,pid,'publish_revision',branch='main',revision=head);original=RemoteOperations.gated
    def revoke_at_gate(self,op,plan,argv,env):
        assert post(s,pid,'/revoke',{'confirm':True})['active_operation_present']
        return original(self,op,plan,argv,env)
    monkeypatch.setattr(RemoteOperations,'gated',revoke_at_gate)
    operation,_=execute(s,plan);assert operation['state']=='recovery_required' and operation['code']=='LIVE_FIXTURE_AUTHORIZATION_EXPIRED',operation
    remote_root,_,calls,errors=gitea_http;assert not errors and not git(remote_root/'local'/(p.name+'.git'),'for-each-ref')
    assert (s.state_root/'remote-receipts'/operation['id']).read_text()=='not_released'
    assert not any(path.endswith('/git-receive-pack') for _,path in calls)
