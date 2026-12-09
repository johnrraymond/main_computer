from __future__ import annotations

import ast
from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import uuid
from types import SimpleNamespace

import pytest

from main_computer.hardened_ingress import AssertionVerifier, issue_assertion, HEADER
from main_computer.revision_service import RevisionError, RevisionService
from main_computer.viewport_routes_revision_service import ROOT, candidate, dispatch
from tools.revision_service_mount import prepare

REPO = Path(__file__).resolve().parents[1]


def git(path,*args):
    command=['git','-C',str(path),*args]
    result=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=False)
    assert result.returncode==0, {'command':command,'exit_status':result.returncode,
                                'stdout':result.stdout.decode('utf-8','replace'),
                                'stderr':result.stderr.decode('utf-8','replace')}
    return result.stdout


@pytest.fixture
def setup(tmp_path):
    if not shutil.which('git'):
        pytest.fail('Git executable required for REVCTRL acceptance')
    root=tmp_path/'projects'; root.mkdir()
    a=root/'a'; a.mkdir()
    b=root/'b'; b.mkdir()
    service=RevisionService(tmp_path/'state',[root],write_roots=[root],main_root=a)
    return service,a,b


def enroll(service,path,name='Project'):
    return service.register(str(path),name)[0]


def commit_fixture(a):
    git(a,'init','--template=','--initial-branch=main')
    git(a,'config','user.name','Fixture Author'); git(a,'config','user.email','fixture@example.invalid')
    git(a,'config','core.autocrlf','false')
    for name in ('old.txt','deleted.txt','both.txt'):
        (a/name).write_bytes(b'original\n')
    (a/'.gitignore').write_bytes(b'ignored.txt\n')
    git(a,'add','--','.')
    git(a,'commit','-m','base')


def test_registry_demand_driven_duplicate_restart(setup,monkeypatch):
    s,a,b=setup
    def denied(*args,**kwargs): raise AssertionError('registry called Git')
    monkeypatch.setattr(s.git,'run',denied)
    row=enroll(s,a)
    assert row['is_main_computer'] and not (a/'.git').exists()
    assert s.register(str(a),'Project')==(row,False)
    with pytest.raises(RevisionError,match='another name'): s.register(str(a),'different')
    second=enroll(s,b,'Other'); assert not second['is_main_computer']
    restarted=RevisionService(s.state_root,s.roots,write_roots=s.write_roots,main_root=a)
    assert restarted.get(row['id'])==row
    first=restarted.list(limit=1); assert len(first['projects'])==1 and first['next_cursor']
    assert len(restarted.list(after=first['next_cursor'],limit=1)['projects'])==1


def test_scope_and_version(setup,tmp_path):
    s,a,b=setup
    with pytest.raises(RevisionError) as e: s.register(str(tmp_path),'escape')
    assert e.value.status==403
    r=enroll(s,a); pid=r['id']
    locked=s.transition(pid,'lock',1); assert locked['locked'] and locked['version']==2
    with pytest.raises(RevisionError) as e: s.transition(pid,'unlock',1)
    assert e.value.status==412
    with pytest.raises(RevisionError) as e: s.initialize(pid,2,confirm=True)
    assert e.value.status==403 and not (a/'.git').exists()
    archived=s.transition(pid,'archive',2); assert archived['archived'] and archived['locked']
    restored=s.transition(pid,'restore',3); assert not restored['archived'] and restored['locked']
    assert not s.transition(pid,'unlock',4)['locked']
    assert s.observe(pid,'evidence')['kind']=='not_repository'


def test_concurrent_registry(setup):
    s,a,b=setup
    with ThreadPoolExecutor(max_workers=8) as pool:
        rows=list(pool.map(lambda _:s.register(str(a),'same'),range(12)))
    assert len({r[0]['id'] for r in rows})==1 and sum(r[1] for r in rows)==1
    pid=rows[0][0]['id']
    def lock(_):
        try: return s.transition(pid,'lock',1)['version']
        except RevisionError as e: return e.code
    with ThreadPoolExecutor(max_workers=8) as pool: out=list(pool.map(lock,range(8)))
    assert out.count(2)==1 and out.count('STALE_VERSION')==7


def test_initialization_effect_and_refusal(setup):
    s,a,b=setup
    r=enroll(s,a); pid=r['id']
    with pytest.raises(RevisionError): s.initialize(pid,1,confirm=False)
    restricted=RevisionService(s.state_root,s.roots)
    with pytest.raises(RevisionError) as e: restricted.initialize(pid,1,confirm=True)
    assert e.value.code=='WRITE_SCOPE_DENIED'
    assert s.initialize(pid,1,confirm=True)['created']
    assert git(a,'symbolic-ref','HEAD').strip()==b'refs/heads/main'
    assert not s.initialize(pid,1,confirm=True)['created']
    assert s.observe(pid,'status')['head_state']=='unborn'
    (b/'important.txt').write_text('keep')
    r=enroll(s,b,'other')
    with pytest.raises(RevisionError) as e: s.initialize(r['id'],1,confirm=True)
    assert e.value.code=='INITIALIZATION_BLOCKED' and (b/'important.txt').read_text()=='keep'


def test_boundary_evidence(setup):
    s,a,b=setup
    commit_fixture(a)
    inside=a/'nested'; inside.mkdir()
    assert s.observe(enroll(s,inside,'nested')['id'],'evidence')['kind']=='inside_parent_repository'
    r=enroll(s,a); pid=r['id']
    head=git(a,'rev-parse','HEAD').strip().decode()
    assert s.observe(pid,'evidence')['head_oid']==head
    git(a,'checkout','--detach',head)
    assert s.observe(pid,'status')['head_state']=='detached'
    (b/'.git').write_text('gitdir: nowhere\n')
    assert s.observe(enroll(s,b,'indirect')['id'],'evidence')['kind']=='linked_or_indirect_metadata'
    shutil.rmtree(b)
    assert s.observe(enroll(s,a)['id'],'evidence')['kind']=='repository'


def test_status_read_only_and_rename(setup):
    s,a,b=setup; commit_fixture(a)
    git(a,'mv','old.txt','renamed.txt')
    (a/'deleted.txt').unlink()
    (a/'both.txt').write_text('staged\n'); git(a,'add','both.txt')
    (a/'both.txt').write_text('unstaged\n')
    (a/'new file.txt').write_text('new'); (a/'ignored.txt').write_text('ignored')
    pid=enroll(s,a)['id']
    tracked=[a/'.git/index',a/'.git/config',a/'.git/HEAD',a/'both.txt',a/'renamed.txt',a/'new file.txt']
    before=[hashlib.sha256(p.read_bytes()).hexdigest() for p in tracked]
    result=s.observe(pid,'changes',ignored=True)
    by={r['path']:r for r in result['changes']}
    assert by['renamed.txt']['original_path']=='old.txt' and by['renamed.txt']['index_status']=='R'
    assert by['deleted.txt']['worktree_status']=='D'
    assert (by['both.txt']['index_status'],by['both.txt']['worktree_status'])==('M','M')
    assert by['new file.txt']['kind']=='untracked' and by['ignored.txt']['kind']=='ignored'
    assert s.observe(pid,'identity')['identity']['user.name']['local']=='Fixture Author'
    assert [hashlib.sha256(p.read_bytes()).hexdigest() for p in tracked]==before
    assert git(a,'rev-parse','HEAD').strip().decode()==s.observe(pid,'status')['head_oid']


def test_filter_config_refused_without_execution(setup):
    s,a,b=setup; commit_fixture(a); pid=enroll(s,a)['id']
    git(a,'config','filter.example.clean','touch SHOULD_NOT_EXECUTE')
    assert s.observe(pid,'evidence')['kind']=='unsupported_repository_config'
    with pytest.raises(RevisionError): s.observe(pid,'changes')
    assert not (a/'SHOULD_NOT_EXECUTE').exists()


def test_path_and_pagination(setup):
    s,a,b=setup; commit_fixture(a); pid=enroll(s,a)['id']
    for name in ('1.txt','2.txt','3.txt'): (a/name).write_text(name)
    path=f'{ROOT}/repositories/{pid}/changes'
    status,page=dispatch(s,'GET',path,'limit=1')
    assert status==200 and page['next_offset']==1 and not page['token_is_write_authorization']
    query=f"limit=1&offset=1&token={page['observation_token']}"
    assert dispatch(s,'GET',path,query)[1]['changes'][0]['path']!=page['changes'][0]['path']
    (a/'4.txt').write_text('4')
    with pytest.raises(RevisionError) as e: dispatch(s,'GET',path,query)
    assert e.value.status==412
    for bad in ('limit=1&limit=2','ignored=maybe','arbitrary=1'):
        with pytest.raises(RevisionError): dispatch(s,'GET',path,bad)


def test_mount_preserves_other_source_and_is_idempotent(tmp_path):
    root=tmp_path; target=root/'main_computer'/'viewport_server.py'; target.parent.mkdir()
    # Use the actual exported handler source (installed or uninstalled).
    original=(REPO/'main_computer'/'viewport_server.py').read_text()
    target.write_text(original+'\n# unrelated local change\n')
    path,old,new=prepare(root)
    assert b'# unrelated local change' in new and path==target
    target.write_bytes(new)
    assert prepare(root)[1:]==(new,new)
    (target.parent/'collision.py').write_text('ROUTE = "/api/revision/conflict"\n')
    with pytest.raises(RuntimeError,match='ROUTE_COLLISION'): prepare(root)


def test_route_matcher():
    assert candidate('/api/revision') and candidate('/api/revision/projects?limit=2')
    assert candidate('/api/revision%2fprojects') and candidate('/api/revision/../projects')
    assert not candidate('/api/revisions/status') and not candidate('/api/revision-control')
    assert not candidate('/revision') and not candidate('/api/applications/git/status')


def test_signed_ingress_and_dispatch(tmp_path,monkeypatch):
    # Exercise the actual mounted GET/POST methods, real assertion verification,
    # HTTP framing and service, without launching unrelated viewport subsystems.
    monkeypatch.setenv('MAIN_COMPUTER_HARDENED_CANDIDATE','1')
    monkeypatch.delenv('MAIN_COMPUTER_REVISION_READ_ROOTS',raising=False)
    monkeypatch.delenv('MAIN_COMPUTER_REVISION_ISOLATED_WRITE_ROOTS',raising=False)
    key=b'fixture-key-32-bytes-xxxxxxxxxxxx'; sessions=SimpleNamespace(valid=lambda token: token=='valid')
    verifier=AssertionVerifier(SimpleNamespace(key=key,sessions=sessions))
    root=tmp_path/'install'; root.mkdir(); project=root/'project'; project.mkdir()
    temp=tmp_path/'mount'; target=temp/'main_computer'/'viewport_server.py'; target.parent.mkdir(parents=True)
    target.write_bytes((REPO/'main_computer'/'viewport_server.py').read_bytes())
    mounted=prepare(temp)[2].decode(); tree=ast.parse(mounted)
    klass=next(x for x in tree.body if isinstance(x,ast.ClassDef) and x.name=='ViewportHandler')
    methods=[n for n in klass.body if isinstance(n,ast.FunctionDef) and n.name in ('do_GET','do_POST')]
    def fallback(handler): handler._send_json({'legacy':True})
    namespace={'dispatch_get':fallback,'dispatch_post':fallback}
    exec(compile(ast.Module(body=methods,type_ignores=[]),'<mounted-viewport>','exec'),namespace)
    class Handler(BaseHTTPRequestHandler):
        do_GET=namespace['do_GET']; do_POST=namespace['do_POST']
        def _send_json(self,data,status=200):
            content=json.dumps(data).encode(); self.send_response(status); self.send_header('Content-Length',str(len(content))); self.end_headers(); self.wfile.write(content)
        def log_message(self,*args): pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler); server.debug_root=root; server.mc_gateway_verifier=verifier
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    host=f'127.0.0.1:{server.server_port}'
    def request(method,path,body=None,token='valid',signed=True,assertion=None):
        raw=json.dumps(body).encode() if body is not None else b''
        headers={'Host':host}
        if signed: headers[HEADER]=assertion or issue_assertion(key,session=token,method=method,path=path,body=raw,host=host)
        connection=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=10)
        try:
            connection.request(method,path,body=raw if method=='POST' else None,headers=headers)
            response=connection.getresponse(); return response.status,json.loads(response.read())
        finally: connection.close()
    try:
        assert request('GET',ROOT,signed=False)[0]==401
        assert request('GET',ROOT,token='revoked')[0]==401
        assert request('GET',ROOT)[1]['tranche']=='REVCTRL-02C'
        assert 'intents.preserve_selected_work.isolated' in request('GET',ROOT)[1]['capabilities']
        assert not (root/'runtime').exists()
        assert request('GET','/api/revisions/status')==(200,{'legacy':True})
        assert request('GET',ROOT+'/unknown')[0]==404
        assert request('GET',ROOT+'/')[0]==400
        assert request('GET',ROOT+'%2fprojects')[0]==400
        assert request('GET',ROOT+'/projects?limit=1&limit=2')[0]==400
        status,res=request('POST',ROOT+'/projects',{'path':str(project),'name':'Fixture'})
        assert status==201; pid=res['project']['id']
        assert request('POST',ROOT+f'/repositories/{pid}/initialize',{'expected_version':1,'confirm':True})[0]==403
        assert request('POST',ROOT+f'/projects/{pid}/lock',{'expected_version':1})[1]['project']['locked']
        assertion=issue_assertion(key,session='valid',method='GET',path=ROOT,body=b'',host=host)
        assert request('GET',ROOT,assertion=assertion)[0]==200
        assert request('GET',ROOT,assertion=assertion)[0]==401
        # B2: actual signed request path, not merely a direct dispatcher call.
        isolated=tmp_path/'isolated';isolated.mkdir(); writable=isolated/'repo';writable.mkdir()
        commit_fixture(writable)
        (writable/'both.txt').write_bytes(b'signed revision')
        monkeypatch.setenv('MAIN_COMPUTER_REVISION_READ_ROOTS',str(isolated))
        monkeypatch.setenv('MAIN_COMPUTER_REVISION_ISOLATED_WRITE_ROOTS',str(isolated))
        status,res=request('POST',ROOT+'/projects',{'path':str(writable),'name':'Writable fixture'})
        assert status==201
        payload={'kind':'preserve_selected_work','project_id':res['project']['id'],'expected_version':1,'paths':['both.txt'],'source':'worktree','message':'Signed revision'}
        assert request('POST',ROOT+'/intents',payload,signed=False)[0]==401
        status,res=request('POST',ROOT+'/intents',payload)
        assert status==201; plan=res['plan']
        approval={'digest':plan['digest'],'confirm':True,'idempotency_key':uuid.uuid4().hex}
        path=ROOT+'/plans/'+plan['id']+'/execute'
        assert request('POST',path,approval,token='revoked')[0]==401
        status,res=request('POST',path,approval)
        assert status==202; op=res['operation']['id']
        until=time.monotonic()+30
        while time.monotonic()<until:
            status,res=request('GET',ROOT+'/operations/'+op)
            assert status==200
            if res['operation']['state'] not in ('queued','running','prepared'):break
            time.sleep(.05)
        assert res['operation']['state']=='succeeded',res
        assert git(writable,'show','HEAD:both.txt')==b'signed revision'
        # B3: historical retrieval and restore travel through the same signed ingress.
        import base64
        from urllib.parse import urlencode
        pid=plan['project_id'];old=git(writable,'rev-parse','HEAD^').strip().decode()
        repo_path=ROOT+'/repositories/'+pid
        assert request('GET',repo_path+'/history',signed=False)[0]==401
        status,res=request('GET',repo_path+'/history')
        assert status==200 and res['revisions'][1]['oid']==old
        status,res=request('GET',repo_path+'/content?'+urlencode({'oid':old,'path':'both.txt'}))
        assert status==200 and base64.b64decode(res['data'])==b'original\n'
        status,res=request('POST',ROOT+'/intents',{'kind':'restore_historical_file','project_id':pid,'expected_version':1,'revision':old,'path':'both.txt'})
        assert status==201; restore=res['plan']
        status,res=request('POST',ROOT+'/plans/'+restore['id']+'/execute',{'digest':restore['digest'],'confirm':True,'idempotency_key':uuid.uuid4().hex})
        assert status==202; op=res['operation']['id']
        until=time.monotonic()+45
        while time.monotonic()<until:
            status,res=request('GET',ROOT+'/operations/'+op)
            assert status==200
            if res['operation']['state'] not in ('queued','running','prepared'):break
            time.sleep(.05)
        assert res['operation']['state']=='succeeded',res
        assert (writable/'both.txt').read_bytes()==b'original\n' and git(writable,'show','HEAD:both.txt')==b'signed revision'
        # C: persistent change sets and atomic branch creation through signed ingress.
        status,res=request('POST',repo_path+'/changesets',{'name':'Signed campaign','paths':['both.txt']})
        assert status==201;changeset=res['changeset']
        assert request('GET',repo_path+'/changesets')[1]['changesets']==[changeset]
        head=git(writable,'rev-parse','HEAD').strip().decode()
        status,res=request('POST',ROOT+'/intents',{'kind':'create_branch','project_id':pid,'expected_version':1,'name':'signed-branch','revision':head})
        assert status==201;branch=res['plan']
        status,res=request('POST',ROOT+'/plans/'+branch['id']+'/execute',{'digest':branch['digest'],'confirm':True,'idempotency_key':uuid.uuid4().hex})
        assert status==202;op=res['operation']['id']
        until=time.monotonic()+60
        while time.monotonic()<until:
            status,res=request('GET',ROOT+'/operations/'+op)
            assert status==200
            if res['operation']['state'] not in ('queued','running','prepared'):break
            time.sleep(.05)
        assert res['operation']['state']=='succeeded',res
        assert git(writable,'rev-parse','signed-branch').strip().decode()==head
        assert any(r['ref']=='refs/heads/signed-branch' for r in request('GET',repo_path+'/branches')[1]['branches'])
        assert request('GET','/api/revisions/status')==(200,{'legacy':True})
        monkeypatch.setenv('MAIN_COMPUTER_HARDENED_CANDIDATE','0')
        assert request('GET',ROOT,signed=False)[0]==403
    finally:
        server.shutdown(); server.server_close();thread.join()


def test_isolated_service_no_legacy(tmp_path):
    script='''import sys, importlib.abc, tempfile, pathlib
class Deny(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname in ('main_computer.git_tools','main_computer.viewport_routes_git','main_computer.viewport_state'):
            raise ImportError('legacy unavailable')
sys.meta_path.insert(0,Deny())
from main_computer.revision_service import RevisionService
with tempfile.TemporaryDirectory() as td:
    p=pathlib.Path(td); r=p/'repos'; r.mkdir(); a=r/'a'; a.mkdir()
    s=RevisionService(p/'state',[r],write_roots=[r]); row,_=s.register(str(a),'fixture')
    assert s.initialize(row['id'],1,confirm=True)['created']
    assert s.observe(row['id'],'status')['head_state']=='unborn'
'''
    subprocess.run([sys.executable,'-c',script],cwd=REPO,check=True,timeout=30)


def test_identity_set_local_only(setup,tmp_path,monkeypatch):
    s,a,b=setup; commit_fixture(a); pid=enroll(s,a)['id']
    home=tmp_path/'home'; home.mkdir(); global_config=home/'.gitconfig'
    global_config.write_text('[user]\n\tname = Global Fixture\n\temail = global@example.invalid\n')
    monkeypatch.setenv('HOME',str(home)); monkeypatch.setenv('USERPROFILE',str(home))
    before=global_config.read_bytes()
    path=f'{ROOT}/repositories/{pid}/identity/set'
    body={'expected_version':1,'field':'user.name','value':'New Local Author','expected_local':'Fixture Author','confirm':True}
    with pytest.raises(RevisionError) as e: dispatch(RevisionService(s.state_root,s.roots),'POST',path,'',body)
    assert e.value.code=='WRITE_SCOPE_DENIED'
    assert dispatch(s,'POST',path,'',body)[1]['changed']
    assert git(a,'config','--local','--get','user.name').strip()==b'New Local Author'
    assert global_config.read_bytes()==before
    with pytest.raises(RevisionError) as e: dispatch(s,'POST',path,'',body)
    assert e.value.code=='STALE_IDENTITY'
    assert not dispatch(s,'POST',path,'',{**body,'expected_local':'New Local Author'})[1]['changed']
    with pytest.raises(RevisionError): dispatch(s,'POST',path,'',{**body,'field':'core.hooksPath'})


def test_tracked_binary_summary(setup):
    s,a,b=setup; commit_fixture(a)
    (a/'binary.bin').write_bytes(b'\x00\x01\x02'); git(a,'add','binary.bin'); git(a,'commit','-m','binary')
    (a/'binary.bin').write_bytes(b'\x00\xff\x03'); git(a,'add','binary.bin')
    (a/'both.txt').write_text('line 1\nline 2\n')
    result=s.observe(enroll(s,a)['id'],'changes')
    rows={r['path']:r for r in result['changes']}
    assert rows['binary.bin']['staged_summary']['binary'] is True
    assert rows['both.txt']['unstaged_summary']=={'binary':False,'added':2,'deleted':1}
