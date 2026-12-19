"""Debug-only lane safety, real fixture lifecycle, and report selection."""
from pathlib import Path
import json
import pytest
from tools import glr10b6_debug as debug
from tools import glr10b6_acceptance as driver


def test_exact_debug_browser_boundary():
    site='glr10-debug-'+'1'*32
    observation=debug.query(debug.REV+'website-observation',site=site,revision='a'*64)
    assert debug.browser_allowed(debug.ORIGIN+observation,'GET',site)
    assert debug.browser_allowed(debug.ORIGIN+debug.query('/applications/web-studio',site=site),'GET',site)
    for url in ('https://dev.main-computer.localhost:8875'+observation,
                'https://debug.main-computer.localhost:8875'+observation,
                debug.ORIGIN+observation.replace(site,'great-library'),
                debug.ORIGIN+'/api/revision/repositories',
                debug.ORIGIN+'/applications/revision-control',
                'http://127.0.0.1:28865'+observation):
        assert not debug.browser_allowed(url,'GET',site)
    assert not debug.browser_allowed(debug.ORIGIN+observation,'POST',site)


def test_fixture_cleanup_and_existing_website_unchanged(tmp_path):
    root=tmp_path.resolve(); parent=root/'runtime/websites'; parent.mkdir(parents=True)
    existing=parent/'great-library'; existing.mkdir(); (existing/'site.json').write_bytes(b'existing')
    with pytest.raises(RuntimeError,match='test failure'):
        with debug.fixture(root) as (site, path):
            assert path.parent==parent and path.name==site and path!=existing
            assert debug.git(path,'status','--porcelain')==b''
            assert debug.git(path,'check-ignore','site.json').strip()==b'site.json'
            (path/debug.SAVE_PROBE).write_bytes(b'edited\n')
            assert debug.SAVE_PROBE.encode() in debug.git(path,'status','--porcelain')
            raise RuntimeError('test failure')
    assert list(parent.iterdir())==[existing] and (existing/'site.json').read_bytes()==b'existing'


def test_fingerprint_detects_changed_source(tmp_path,monkeypatch):
    monkeypatch.setattr(debug,'SOURCE_FILES',('source.py',))
    path=tmp_path/'source.py';path.write_bytes(b'1');before=debug.source_fingerprint(tmp_path)
    path.write_bytes(b'2');assert debug.source_fingerprint(tmp_path)!=before
    path.unlink()
    with pytest.raises(FileNotFoundError): debug.source_fingerprint(tmp_path)


def test_debug_port_pair_refuses_partial_or_foreign():
    assert debug.listener_pair({}) is None
    assert debug.listener_pair({28875:12,28865:13})==(12,13)
    for value in ({28875:1},{28865:2},{8875:3,8765:4}):
        with pytest.raises(RuntimeError,match='NO_TAKEOVER'):
            debug.listener_pair(value)


def test_start_env_is_local_debug_not_development(tmp_path,monkeypatch):
    monkeypatch.setenv('MAIN_COMPUTER_CONTROL_PORT','8765')
    monkeypatch.setenv('MAIN_COMPUTER_DEPLOYMENT_MANAGED','1')
    site=tmp_path/'runtime/websites/great-library'
    monkeypatch.setenv('MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS',str(site)+debug.os.pathsep+str(tmp_path/'other'))
    monkeypatch.setenv('MAIN_COMPUTER_REVISION_WEBSITE_ORIGINS',json.dumps({str(site):'github.com/gtlibrary/backend-frontend',str(tmp_path/'other'):'other'}))
    monkeypatch.setenv('MAIN_COMPUTER_REVISION_ISOLATED_WRITE_ROOTS','foreign')
    monkeypatch.setenv('PYTHONPATH','foreign')
    env=debug.launch_env(tmp_path,tmp_path/'run')
    assert env['MAIN_COMPUTER_CONTROL_PORT']=='28865'
    assert env['MAIN_COMPUTER_INSTALLATION_MODE']==env['MAIN_COMPUTER_PRIMARY_OWNER']=='debug'
    assert env['MAIN_COMPUTER_WORKSPACE']==str(tmp_path)
    assert env['LOCALAPPDATA']==str(tmp_path/'run/profile')
    assert env['MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS']==str(site)
    assert json.loads(env['MAIN_COMPUTER_REVISION_WEBSITE_ORIGINS'])=={str(site):'github.com/gtlibrary/backend-frontend'}
    assert not {'MAIN_COMPUTER_DEPLOYMENT_MANAGED','MAIN_COMPUTER_REVISION_ISOLATED_WRITE_ROOTS','PYTHONPATH'} & env.keys()


def test_existing_source_reused_without_starting_or_stopping(tmp_path,monkeypatch):
    root=tmp_path.resolve(); pair={28875:8,28865:9}; seen=[]
    monkeypatch.setattr(debug,'listeners',lambda:pair)
    monkeypatch.setattr(debug,'existing_source_state',lambda r,p:(root/'auth','existing-managed-source-debug'))
    def no_start(*a,**kw):raise AssertionError('must not start a peer')
    monkeypatch.setattr(debug.subprocess,'Popen',no_start)
    report={'checks':{}}
    with debug.source_host(root,report,seen.append) as (state,owners):
        assert state==root/'auth' and owners==(8,9)
    assert seen==['existing-source-debug-selected']


def test_existing_foreign_source_refuses_without_start(tmp_path,monkeypatch):
    monkeypatch.setattr(debug,'listeners',lambda:{28875:8,28865:9})
    def refuse(*a): raise RuntimeError('DEBUG_PORTS_OWNED_BY_OTHER_OR_UNPROVEN_INSTANCE_NO_TAKEOVER')
    monkeypatch.setattr(debug,'existing_source_state',refuse)
    def unproven(*a): raise RuntimeError('DEBUG_PORTS_OWNED_BY_OTHER_OR_UNPROVEN_INSTANCE_NO_TAKEOVER')
    monkeypatch.setattr(debug,'stop_installed_debug',unproven)
    monkeypatch.setattr(debug.subprocess,'Popen',lambda *a,**kw:pytest.fail('must not start'))
    with pytest.raises(RuntimeError,match='NO_TAKEOVER'):
        with debug.source_host(tmp_path,{'checks':{}},lambda _:None):pytest.fail('must not test peer')


def test_free_ports_starts_candidate_and_cleans_owned_child(tmp_path,monkeypatch):
    root=tmp_path.resolve(); calls=[]; seen=[]; snapshots=iter([{}, {28875:10,28865:10}])
    monkeypatch.setattr(debug,'listeners',lambda:next(snapshots))
    monkeypatch.setattr(debug,'source_fingerprint',lambda root:{'file':'expected'})
    class FakeChild:
        returncode=None
        def __init__(self,args,**kwargs):
            calls.append((args,kwargs));self.run=Path(args[-1]);self.stdin=self
            (self.run/debug.READY).write_text(json.dumps({'schema':'glr10b6.source-debug.v1','root':str(root),
                'mode':'debug','pid':10,'fingerprint':{'file':'expected'}}))
            debug.auth_state(self.run).mkdir(parents=True)
        def poll(self):return self.returncode
        def close(self):(self.run/debug.READY).unlink();self.returncode=0
        def wait(self,timeout):return self.returncode
    monkeypatch.setattr(debug.subprocess,'Popen',FakeChild)
    report={'checks':{}}
    with debug.source_host(root,report,seen.append) as (state,owners):
        assert state.is_dir() and owners==(10,10)
        assert calls[0][1]['cwd']==root and calls[0][1]['env']['MAIN_COMPUTER_INSTALLATION_MODE']=='debug'
        assert calls[0][0][2:5]==['-m','tools.glr10b6_debug','--serve-source']
    assert seen==['debug-ports-free','source-debug-started','test-owned-debug-stopped']
    assert not state.exists()


def test_debug_explicit_only(tmp_path,monkeypatch):
    monkeypatch.setattr(driver,'ROOT',tmp_path)
    monkeypatch.setattr(driver,'tests',lambda *a:{'status':'PASS'})
    monkeypatch.setattr(driver,'installed',lambda *a:{'status':'PASS'})
    calls=[]
    def run(root):
        calls.append(root);return {'status':'INCOMPLETE','reason':'debug unavailable'}
    monkeypatch.setattr(debug,'run',run)
    assert driver.main([])==0 and calls==[]
    assert driver.main(['--stage','D'])==1 and calls==[tmp_path]
    reports=[json.loads(p.read_text()) for p in tmp_path.glob('runtime/reports/glr10b6/*/report.json')]
    report=next(r for r in reports if r['requested_stages']==['D'])
    assert report['status']=='INCOMPLETE' and all(report['stages'][s]['status']=='NOT_RUN' for s in 'ABC')
    assert not report['qualification']['complete_campaign_qualified']


def test_wrong_live_identity_refused(tmp_path):
    class Endpoint:
        def req(self,*args,**kwargs):
            return 200,{},json.dumps({'ok':True,'schema':'revctrl.development-runtime.v1','source_root':str(tmp_path),'runtime_root':str(tmp_path),'pid':10}).encode()
    debug.identity(Endpoint(),'dummy',tmp_path.resolve(),10)
    with pytest.raises(RuntimeError,match='WRONG_DEBUG_RUNTIME_IDENTITY'):
        debug.identity(Endpoint(),'dummy',tmp_path.resolve(),11)
    with pytest.raises(RuntimeError,match='WRONG_DEBUG_RUNTIME_IDENTITY'):
        debug.identity(Endpoint(),'dummy',(tmp_path/'different').resolve(),10)


def test_actual_great_library_observation_is_read_only(tmp_path):
    root=tmp_path.resolve();site=root/'runtime/websites/great-library';site.mkdir(parents=True)
    (site/'site.json').write_text('{"id":"great-library"}')
    debug.git(site,'init','--template=','--initial-branch=main')
    for k,v in [('user.name','Fixture'),('user.email','fixture@example.invalid'),('core.autocrlf','false')]:debug.git(site,'config','--local',k,v)
    (site/'.git/info').mkdir(exist_ok=True);(site/'.git/info/exclude').write_text('/site.json\n')
    (site/'tracked.txt').write_text('original\n');debug.git(site,'add','.');debug.git(site,'commit','-m','fixture')
    (site/'tracked.txt').write_text('user work\n');head=debug.git(site,'rev-parse','HEAD').decode().strip()
    calls=[];seen=[]
    class EP:
        def req(self,path,**kwargs):
            calls.append(path)
            if path.startswith(debug.BASE+'/open?'):v={'revision':'a'*64}
            elif path.startswith(debug.REV+'website-observation?'):v={'ownership':'independent','repository':str(site),'path_prefix':'','head_oid':head,'branch':'main','registration':'registered'}
            elif path.startswith(debug.REV+'website-scope?'):v={'project':{'path':str(site),'write_scope_admitted':True,'locked':False},'project_id':'fixture'}
            else:pytest.fail('unexpected request')
            return 200,{},json.dumps({'ok':True,**v}).encode()
    result=debug.observe_great_library(EP(),'dummy',root,seen.append)
    assert result['registration']=='registered' and len(calls)==3
    assert (site/'tracked.txt').read_text()=='user work\n'
    assert seen[-1]=='actual-great-library-head-index-manifest-status-preserved'


@pytest.fixture
def installed_shutdown(tmp_path,monkeypatch):
    from main_computer import gateway_domains as domains, onlyoffice_deployment as deployment
    from main_computer.bootstrap import upgrade
    root=tmp_path.resolve()/'source'; root.mkdir()
    installed=root.parent/'installed-debug'; installed.mkdir()
    policy={'mode':'hardened','gateway_domain':'debug','primary':'debug','roots':{'debug':str(installed)}}
    owners={28875:8,28865:9}; calls=[]
    monkeypatch.setattr(domains,'base_state',lambda:tmp_path.resolve()/'AuthBootstrap')
    monkeypatch.setattr(domains,'installed_mode',lambda path:'debug' if path==installed else None)
    monkeypatch.setattr(deployment,'read_policy',lambda path:policy)
    monkeypatch.setattr(debug,'listeners',lambda:dict(owners))
    def stop(path,mode):
        calls.append((path,mode));owners.clear()
    monkeypatch.setattr(upgrade,'stop_selected_installation',stop)
    return root,installed,policy,owners,calls


def test_verified_installed_debug_stop_uses_existing_helper(installed_shutdown):
    root,installed,policy,owners,calls=installed_shutdown;seen=[];report={}
    debug.stop_installed_debug(root,(8,9),report,seen.append)
    assert calls==[(installed,'debug')] and not owners
    assert report['installed_debug_shutdown']=={'root':str(installed),'status':'PASS'}
    assert seen==['installed-debug-stopped']


@pytest.mark.parametrize('case',['wrong_lane','source_root','changed_listener'])
def test_installed_shutdown_refuses_unverified_target(installed_shutdown,case):
    root,installed,policy,owners,calls=installed_shutdown
    if case=='wrong_lane':policy['primary']='dev'
    elif case=='source_root':policy['roots']['debug']=str(root)
    else:owners[28875]=42
    with pytest.raises(RuntimeError):debug.stop_installed_debug(root,(8,9),{},lambda _:None)
    assert not calls and owners


def test_shutdown_failure_blocks_source_start(installed_shutdown,monkeypatch):
    from main_computer.bootstrap import upgrade
    root,installed,policy,owners,calls=installed_shutdown
    monkeypatch.setattr(debug,'existing_source_state',lambda *a:(_ for _ in ()).throw(RuntimeError('DEBUG_PORTS_OWNED_BY_OTHER_OR_UNPROVEN_INSTANCE_NO_TAKEOVER')))
    monkeypatch.setattr(upgrade,'stop_selected_installation',lambda *a:None)
    monkeypatch.setattr(debug.subprocess,'Popen',lambda *a,**kw:pytest.fail('must not start while ports occupied'))
    report={'checks':{}}
    with pytest.raises(RuntimeError,match='DEBUG_PORTS_STILL_OCCUPIED_AFTER_SHUTDOWN'):
        with debug.source_host(root,report,lambda _:None):pytest.fail('must not test installed host')
    assert report['installed_debug_shutdown']['status']=='NOT_VERIFIED'


def test_installed_debug_stopped_before_source_start(installed_shutdown,monkeypatch):
    root,installed,policy,owners,calls=installed_shutdown;seen=[]
    monkeypatch.setattr(debug,'existing_source_state',lambda *a:(_ for _ in ()).throw(RuntimeError('DEBUG_PORTS_OWNED_BY_OTHER_OR_UNPROVEN_INSTANCE_NO_TAKEOVER')))
    monkeypatch.setattr(debug,'source_fingerprint',lambda root:{'file':'expected'})
    class Child:
        returncode=None
        def __init__(self,args,**kwargs):
            assert calls==[(installed,'debug')] and not owners
            self.run=Path(args[-1]);self.stdin=self
            owners.update({28875:10,28865:10})
            (self.run/debug.READY).write_text(json.dumps({'schema':'glr10b6.source-debug.v1','root':str(root),'mode':'debug','pid':10,'fingerprint':{'file':'expected'}}))
            debug.auth_state(self.run).mkdir(parents=True)
        def poll(self):return self.returncode
        def close(self):owners.clear();(self.run/debug.READY).unlink();self.returncode=0
        def wait(self,timeout):return self.returncode
    monkeypatch.setattr(debug.subprocess,'Popen',Child)
    report={'checks':{}}
    with debug.source_host(root,report,seen.append) as (state,pair):assert pair==(10,10)
    assert seen==['installed-debug-stopped','debug-ports-free','source-debug-started','test-owned-debug-stopped']
    assert not owners


def test_readonly_git_object_cleanup(tmp_path, monkeypatch):
    import os
    import stat
    path = tmp_path.resolve() / 'fixture'; path.mkdir()
    obj = path / 'object'; obj.write_bytes(b'disposable')
    obj.chmod(stat.S_IREAD)
    real_rmtree = debug.shutil.rmtree
    def simulate_windows(root, *, onerror):
        assert root == path
        exc = PermissionError(13, 'simulated readonly')
        onerror(os.unlink, str(obj), (PermissionError, exc, None))
        assert not obj.exists()
        real_rmtree(root)
    monkeypatch.setattr(debug.shutil, 'rmtree', simulate_windows)
    debug.remove_owned_tree(path)
    assert not path.exists()


def test_cleanup_permission_failure_not_suppressed(tmp_path, monkeypatch):
    import os
    path = tmp_path.resolve() / 'fixture'; path.mkdir()
    obj = path / 'writable'; obj.write_bytes(b'disposable')
    def fail(root, *, onerror):
        exc = PermissionError(13, 'simulated unrelated denial')
        onerror(os.unlink, str(obj), (PermissionError, exc, None))
    monkeypatch.setattr(debug.shutil, 'rmtree', fail)
    with pytest.raises(PermissionError): debug.remove_owned_tree(path)
    assert obj.read_bytes() == b'disposable'


def test_cleanup_failure_details_preserve_original():
    try:
        try: raise RuntimeError('DEBUG_API_FAILED_SAVE_400')
        finally: raise PermissionError(13, 'private request details')
    except PermissionError as exc:
        details = debug.failure_details(exc)
    assert [x['type'] for x in details] == ['PermissionError', 'RuntimeError']
    assert details[0]['errno'] == 13 and details[1]['code'] == 'DEBUG_API_FAILED_SAVE_400'
    assert details[0]['frames'] and details[1]['frames']
    assert 'private request details' not in json.dumps(details)


def test_debug_save_uses_real_disposable_observer(tmp_path):
    import hashlib
    from main_computer import mcel_editor_save_stall_probe as probe
    from main_computer import mcel_project_edit_transaction as engine
    root=tmp_path.resolve(); (root/'runtime/websites').mkdir(parents=True)
    assert probe.is_disposable_save_path(debug.SAVE_PROBE)
    with debug.fixture(root) as (_,checkout):
        target=checkout/debug.SAVE_PROBE
        old=target.read_bytes()
        assert old==debug.SAVE_BEFORE.encode()
        with probe.observe_save(root,debug.SAVE_PROBE):
            prepared=engine.prepare_project_edit_transaction(repo_root=checkout,project_root='.',
                changes=[{'operation':'modify','path':debug.SAVE_PROBE,
                    'expected_before_sha256':hashlib.sha256(old).hexdigest(),
                    'replacement_text':debug.SAVE_AFTER}],output_dir=root/'outside-output',
                project_manifest_scope=engine.SINGLE_MODIFY_SCOPE,
                patch_tool=Path(debug.__file__).resolve().parents[1]/'new_patch.py')
            engine.apply_project_edit_transaction(repo_root=checkout,transaction=prepared,reviewed=True)
        assert target.read_bytes()==debug.SAVE_AFTER.encode()
        traces=debug.save_traces(root,debug.os.getpid())
        assert len(traces)==1 and traces[0]['lastEvent']=='request_complete'
        assert any(s['stage']=='prepare.new_patch_dry_run' for s in traces[0]['stageTimings'])
        assert any(s['stage']=='apply.atomic_replacement' for s in traces[0]['stageTimings'])


def test_save_502_retains_timing_and_new_backend_trace_without_payload(tmp_path,monkeypatch):
    root=tmp_path.resolve(); (root/'runtime/websites').mkdir(parents=True)
    old={'id':'old','serverPid':7}; new={'id':'new','serverPid':7,'status':'active',
        'lastStage':'prepare.new_patch_dry_run'}
    snapshots=iter([[old],[old,new]])
    monkeypatch.setattr(debug,'save_traces',lambda root,pid:next(snapshots))
    class Endpoint:
        def req(self,path,**kwargs):
            assert path==debug.EDITOR+'project/file/save' and kwargs['method']=='POST'
            return 502,{},b'{"error":"MC_BACKEND_UNAVAILABLE","private":"DO NOT LOG"}'
    with debug.fixture(root) as (_,checkout):
        evidence={}
        with pytest.raises(RuntimeError,match='DEBUG_API_FAILED_SAVE_502'):
            debug.observed_save(Endpoint(),'secret',root,7,checkout,{},evidence)
        assert evidence['http_status']==502 and evidence['gateway_error']=='MC_BACKEND_UNAVAILABLE'
        assert evidence['file_state_at_response']=='unchanged' and evidence['elapsed_seconds']>=0
        assert evidence['backend_traces']==[new] and 'DO NOT LOG' not in json.dumps(evidence)


def test_uncertain_save_defers_fixture_cleanup(tmp_path):
    root=tmp_path.resolve(); (root/'runtime/websites').mkdir(parents=True)
    evidence={}
    with pytest.raises(RuntimeError,match='simulated gateway failure'):
        with debug.fixture(root,evidence) as (_,checkout):
            evidence['outcome_uncertain']=True
            raise RuntimeError('simulated gateway failure')
    assert (root/evidence['deferred_fixture'])==checkout and checkout.is_dir()
    debug.cleanup_fixture(root,checkout)
    assert not checkout.exists()


def test_cleanup_fixture_rejects_real_website(tmp_path):
    root=tmp_path.resolve(); real=root/'runtime/websites/great-library'; real.mkdir(parents=True)
    with pytest.raises(RuntimeError,match='DEBUG_FIXTURE_CLEANUP_SCOPE_REFUSED'):
        debug.cleanup_fixture(root,real)
    assert real.is_dir()


def test_save_dry_run_timeout_records_structured_failure_without_source(tmp_path,monkeypatch):
    root=tmp_path.resolve(); (root/'runtime/websites').mkdir(parents=True)
    monkeypatch.setattr(debug,'save_traces',lambda root,pid:[])
    class Endpoint:
        def req(self,path,**kwargs):
            return 400,{},json.dumps({'ok':False,'failed_stage':'dry_run',
                'details':{'dry_run':{'timed_out':True,'stdout':'PRIVATE SOURCE'}}}).encode()
    with debug.fixture(root) as (_,checkout):
        evidence={}
        with pytest.raises(RuntimeError,match='DEBUG_API_FAILED_SAVE_400'):
            debug.observed_save(Endpoint(),'secret',root,7,checkout,{},evidence)
        assert evidence['backend_failed_stage']=='dry_run'
        assert evidence['validator_timed_out'] is True
        assert evidence['outcome_uncertain'] is False
        assert evidence['file_state_at_response']=='unchanged'
        assert 'PRIVATE SOURCE' not in json.dumps(evidence)


def test_browser_loopback_mapping_does_not_disable_tls():
    args=debug.browser_args()
    assert '--host-resolver-rules=MAP debug.main-computer.localhost 127.0.0.1' in args
    assert '--no-proxy-server' in args
    assert not any('ignore-certificate-errors' in arg for arg in args)
    assert not any('8875' in arg or 'dev.main-computer' in arg for arg in args)


@pytest.mark.parametrize('failure_phase',[None,'document_response','dom_content_loaded'])
def test_navigation_phase_evidence(failure_phase):
    from types import SimpleNamespace
    url=debug.ORIGIN+'/applications/web-studio?site=fixture'
    class Page:
        def __init__(self): self.handlers={}
        def on(self,event,handler): self.handlers[event]=handler
        def goto(self,target,*,wait_until,timeout):
            assert target==url and wait_until=='commit' and timeout==30000
            request=SimpleNamespace(url=url,is_navigation_request=lambda:True,failure='net::ERR_TIMED_OUT')
            self.handlers['request'](request)
            if failure_phase=='document_response':
                self.handlers['requestfailed'](request)
                raise TimeoutError('private request details')
            response=SimpleNamespace(request=request,status=200)
            self.handlers['response'](response)
            return response
        def wait_for_load_state(self,state,*,timeout):
            assert state=='domcontentloaded' and 0<timeout<=30000
            if failure_phase=='dom_content_loaded': raise TimeoutError('private request details')
    evidence={}
    if failure_phase:
        with pytest.raises(TimeoutError):debug.navigate_web_studio(Page(),url,evidence)
        assert evidence['phase']==failure_phase
    else:
        debug.navigate_web_studio(Page(),url,evidence)
        assert evidence['phase']=='semantic_mount'
        assert 'dom_content_loaded_seconds' in evidence
    assert ('document_status' in evidence)==(failure_phase!='document_response')
    assert 'private' not in json.dumps(evidence) and url not in json.dumps(evidence)


def test_gateway_page_probe_keeps_only_metadata():
    class Endpoint:
        def req(self,path,*,cookie):
            assert path=='/applications/web-studio?site=fixture' and cookie=='private-cookie'
            return 502,{'Content-Type':'application/json','Set-Cookie':'private-cookie'},b'{"error":"MC_BACKEND_UNAVAILABLE","detail":"private-detail"}'
    evidence={}
    debug.gateway_page_probe(Endpoint(),'private-cookie','fixture',evidence)
    probe=evidence['gateway_page_probe']
    assert probe['http_status']==502 and probe['gateway_error']=='MC_BACKEND_UNAVAILABLE'
    assert 'private' not in json.dumps(evidence)


@pytest.mark.skipif(__import__('os').environ.get('MCEL_WS07_LIVE_NAVIGATION')!='1',reason='Opt-in real loopback navigation gate')
def test_browser_real_pinned_https_document(tmp_path):
    from tools.mcel_localhost_cookie_gateway_smoke import certificate,running_server,QuietHandler
    from tools.mcel_phase2b_browser import browser_launch_options
    from playwright.sync_api import sync_playwright
    cert,key,pin=certificate(tmp_path,debug.HOST,'debug-fixture')
    args=debug.browser_args(cert)
    assert '--ignore-certificate-errors-spki-list='+pin in args
    class Handler(QuietHandler):
        def do_GET(self):
            self.respond(200,b'<!doctype html><title>Debug navigation fixture</title>',{'Content-Type':'text/html'})
    with running_server(Handler,cert=cert,key=key) as server, sync_playwright() as pw:
        browser=None
        for _,options in browser_launch_options():
            try:
                browser=pw.chromium.launch(headless=True,args=args,**options)
                break
            except Exception: continue
        assert browser is not None,'Chromium required for pinned HTTPS navigation test'
        try:
            page=browser.new_page()
            evidence={}
            debug.navigate_web_studio(page,f'https://{debug.HOST}:{server.server_port}/applications/web-studio?site=fixture',evidence)
            assert page.title()=='Debug navigation fixture'
            assert evidence['document_status']==200 and evidence['phase']=='semantic_mount'
        finally:browser.close()


def test_native_frame_and_exact_child_boundary():
    site='glr10-debug-'+'1'*32
    expected=debug.ORIGIN+debug.query('/applications/web-studio',site=site,**{'mcel-shell-child':'1'})
    assert debug.browser_allowed(expected,'GET',site)
    assert not debug.browser_allowed(expected.replace(site,'great-library'),'GET',site)
    assert not debug.browser_allowed(expected+'&other=1','GET',site)
    assert not debug.browser_allowed(expected,'POST',site)
    class Frame:
        url=expected
    frame=Frame()
    class Locator:
        def wait_for(self,*,state,timeout):
            assert state=='attached' and timeout==30000
        def locator(self,selector):
            assert selector=='#mcel-workbench'
            return self
        def element_handle(self):return self
        def content_frame(self):return frame
    class Page:
        def locator(self,selector):
            assert selector in ('body[data-mcel-shell-ready="true"][data-mcel-shell-active-app="web-studio"]',
                                '#mcel-shell-frame')
            return Locator()
        def frame_locator(self,selector):
            assert selector=='#mcel-shell-frame'
            return Locator()
        def wait_for_function(self,source,*,arg,timeout):
            assert arg==[expected,site] and '__mcelAppMountReady' in source and '!root.inert' in source
            assert timeout==30000
    evidence={}
    assert debug.native_web_studio_frame(Page(),site,evidence) is frame
    assert evidence['phase']=='semantic_mount'
    frame.url=expected+'&other=1'
    with pytest.raises(RuntimeError,match='NATIVE_FRAME_IDENTITY_MISMATCH'):
        debug.native_web_studio_frame(Page(),site,{})


def test_gateway_timing_only_known_numeric_fields():
    assert debug.gateway_timings({'Server-Timing':'auth;dur=1.25, upstream;dur=83.5, body;dur=2, gateway;dur=87, private;dur=9, junk;desc="SECRET"'}) == {'auth':1.25,'upstream':83.5,'body':2.0,'gateway':87.0}
    assert debug.gateway_timings({'server-timing':'auth;dur=1;desc="PRIVATE", body;dur=nan'})=={}


def test_actual_shell_and_native_documents_are_distinct():
    from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
    from main_computer.mcel_web_studio_application import render_web_studio_page
    parent=render_applications_shell_candidate(canonical_promoted=True)
    child=render_web_studio_page()
    assert 'data-mcel-shell-canonical-promoted="true"' in parent and 'id="mcel-shell-frame"' in parent
    assert 'id="mcel-workbench-ir"' not in parent
    assert 'id="mcel-workbench-ir"' in child and 'McelWebStudioBootstrap.start()' in child
    assert 'id="mcel-shell-frame"' not in child


def test_observation_witness_exact_identity_and_redaction():
    site='glr10-debug-'+'1'*32
    expected=dict(site_id=site,revision='a'*64,ownership='independent',repository='private-path',
                  counts={'total':1},registration='unregistered')
    url=debug.ORIGIN+debug.query(debug.REV+'website-observation',site=site,revision=expected['revision'])
    assert debug.observation_request(url,'GET',site,expected['revision'])
    for other,method in [(url,'POST'),(url+'&x=1','GET'),(url.replace('a'*64,'b'*64),'GET'),(url.replace(site,'great-library'),'GET')]:
        assert not debug.observation_request(other,method,site,expected['revision'])
    summary=debug.observation_summary(dict(expected,ok=True,private='secret'),expected)
    assert all(summary.values()) and 'private' not in json.dumps(summary) and 'secret' not in json.dumps(summary)
    assert not debug.observation_summary(dict(expected,ok=True,counts={'total':2}),expected)['counts_match']
    assert debug.observation_summary(None,expected)=={'valid_object':False}


@pytest.mark.parametrize('mode',['success','failed_receipt','no_response','bad_state','bad_response','unavailable_context','baseline_context_lost'])
def test_repository_readout_requires_real_settlement_and_response(mode,monkeypatch):
    from types import SimpleNamespace
    import playwright.sync_api
    site='glr10-debug-'+'1'*32
    expected=dict(site_id=site,revision='a'*64,ownership='independent',repository='private-path',
                  counts={'total':1},registration='unregistered',ok=True)
    url=debug.ORIGIN+debug.query(debug.REV+'website-observation',site=site,revision=expected['revision'])
    handlers={}; calls=[]; settled=False
    class Page:
        def on(self,event,fn):handlers[event]=fn
        def remove_listener(self,event,fn):assert handlers.pop(event)==fn
        def evaluate(self,source,arg):
            assert source==debug._READOUT_SNAPSHOT
            assert arg[0] in (None,9)
            if mode=='baseline_context_lost':raise RuntimeError('Execution context was destroyed: private')
            return dict(frame_identity_matches=True,app_available=mode!='unavailable_context',root_ready=True,
                        latest_sequence=9,source_site_matches=True,source_revision_matches=True,receipt_count=int(settled),
                        receipt_disposition=('failed' if mode=='failed_receipt' else 'completed') if settled else None,
                        report_available=settled,report_site_matches=True,report_revision_matches=True,
                        report_owner_matches=mode!='bad_state',report_repository_matches=True,report_total_matches=True)
        def wait_for_function(self,source,*,arg,timeout):
            nonlocal settled
            assert arg[0]==9 and timeout==65000
            settled=True
    class Locator:
        def locator(self,selector):return self
        def get_by_role(self,role,*,name):assert name=='Refresh repository state';return self
        def evaluate(self,source):return True
        def click(self):
            calls.append('click')
            if len(calls)==2:
                req=SimpleNamespace(url=url,method='GET')
                handlers['request'](req)
                if mode!='no_response':
                    value=dict(expected,ownership='native') if mode=='bad_response' else expected
                    status=503 if mode=='failed_receipt' else 200
                    if mode=='failed_receipt':value={'ok':False,'code':'GIT_READ_TIMEOUT','error':'private error'}
                    handlers['response'](SimpleNamespace(request=req,status=status,headers={'server-timing':'gateway;dur=50'},json=lambda:value))
    class Frame:
        def get_by_role(self,role,*,name,exact):return Locator()
        def locator(self,selector):return Locator()
    class Expect:
        def to_contain_text(self,*args,**kwargs):calls.append('render')
    monkeypatch.setattr(playwright.sync_api,'expect',lambda locator:Expect())
    evidence={}
    if mode=='success':
        debug.verify_repository_readout(Page(),Frame(),site,expected,evidence)
        assert evidence['repository_refresh']['phase']=='complete' and calls.count('render')==3
    else:
        pattern={'unavailable_context':'DEBUG_WEB_STUDIO_READOUT_CONTEXT_UNAVAILABLE',
                 'baseline_context_lost':'Execution context was destroyed'}.get(mode,'DEBUG_WEB_STUDIO_REPOSITORY_')
        with pytest.raises(RuntimeError,match=pattern):
            debug.verify_repository_readout(Page(),Frame(),site,expected,evidence)
        assert 'render' not in calls
    assert not handlers and 'private' not in json.dumps(evidence)
    if mode=='failed_receipt':assert evidence['repository_refresh']['backend_error']=='GIT_READ_TIMEOUT'
    if mode=='baseline_context_lost':
        assert not calls and evidence['repository_refresh']['failure_kind']=='execution_context_destroyed'
    if mode=='unavailable_context':
        assert not calls and evidence['repository_refresh']['phase']=='baseline'



def test_repository_readout_parent_expression(tmp_path):
    """Exercise the exact JavaScript, independently of Python Playwright mocks."""
    import os,shutil,subprocess
    node=os.environ.get('MCEL_NODE_EXECUTABLE') or shutil.which('node')
    if not node:pytest.skip('Node.js unavailable')
    script=tmp_path/'readout.cjs'
    script.write_text("const snapshot="+debug._READOUT_SNAPSHOT+";\n"+r"""
const assert=require('node:assert/strict');
const expected={child_url:'https://debug.example/child',site:'fixture',revision:'rev',repository:'repo',total:'1'};
const root={inert:false};
let result=null, receipts=[{sequence:4,intentId:'intent:inspect-repository',disposition:'completed'}];
const child={location:{href:expected.child_url},document:{
  getElementById:id=>id==='mcel-workbench'?root:null,
  querySelector:()=>result?{textContent:result.owner}:null
},__mcelWorkbench:{appId:'web-studio',app:{
  readState:id=>id==='state:source'?{site:'fixture',revision:'rev'}:result,
  receipts:()=>receipts
}}};
let frame={contentWindow:child};
global.document={querySelector:s=>s==='#mcel-shell-frame'?frame:null};
const before=snapshot([null,expected]);
assert.equal(before.latest_sequence,4);
assert.equal(before.receipt_count,0);
assert.equal(before.root_ready,true);
assert.equal(before.source_revision_matches,true);
const settledPredicate=args=>snapshot(args).receipt_count>0;
assert.equal(settledPredicate([4,expected]),false);
result={site:'fixture',revision:'rev',owner:'Independent website repository',repository:'repo',total:'1'};
receipts.push({sequence:5,intentId:'intent:inspect-repository',disposition:'completed'});
const observed=snapshot([4,expected]);
assert.equal(settledPredicate([4,expected]),true);
assert.equal(observed.receipt_count,1);
assert.equal(observed.receipt_disposition,'completed');
for(const k of ['report_site_matches','report_revision_matches','report_owner_matches','report_repository_matches','report_total_matches','owner_metric_matches'])assert.equal(observed[k],true);
root.inert=true;
assert.equal(snapshot([4,expected]).root_ready,false);
child.location.href='https://debug.example/other';
assert.equal(snapshot([4,expected]).frame_identity_matches,false);
child.location.href=expected.child_url;
child.__mcelWorkbench.app.receipts=null;
assert.equal(snapshot([4,expected]).app_available,false);
frame=null;
assert.equal(snapshot([4,expected]).frame_identity_matches,false);
""",encoding='utf-8')
    # Short local script; no browser or service/network calls.
    subprocess.run([node,str(script)],check=True,timeout=20)


def test_observation_probe_scopes_exact_disposable_reads():
    from tools import glr10b6_observation_probe as probe
    site='glr10-debug-'+'1'*32
    url=debug.query(debug.REV+'website-observation',site=site,revision='a'*64)
    selected=probe.selection('GET',url)
    assert selected==(probe.site_key(site),probe.request_key(url),'repository-observation')
    for method,path in [('POST',url),('GET',url.replace(site,'great-library')),
                        ('GET',url+'&extra=1'),('GET',url+'&site='+site),
                        ('GET',url.replace('a'*64,'bad')),('GET',debug.ORIGIN+url)]:
        assert probe.selection(method,path) is None
    assert probe.selection('GET',debug.query(debug.BASE+'/runtime',site=site))[2]=='website-runtime'


def test_observation_probe_real_revision_path(tmp_path):
    """Real revision route and Git underneath test-only transport witnesses."""
    from tools import glr10b6_observation_probe as probe
    from main_computer import viewport_routes_revision_service as routes
    from main_computer.website_project_manifest import read_website_project_files
    from types import SimpleNamespace
    from urllib.parse import urlsplit
    from main_computer.revision_service.service import Git
    root=tmp_path.resolve()
    (root/'runtime/websites').mkdir(parents=True)
    trace_directory=root/'traces'
    class Viewport:
        def __init__(self,path,headers):
            self.path=path;self.headers=headers
        def send_response(self,code):self.status=code
        def _send_json(self,value,status=200):self.send_response(status);self.value=value
        def do_GET(self):
            u=urlsplit(self.path)
            service=routes.scope_config(SimpleNamespace(debug_root=root))
            status,value=routes.dispatch(service,'GET',u.path,u.query)
            self._send_json(value,status)
    class Gateway:
        def _authorized(self):return True
        def send_response(self,code):self.status=code
        def _proxy(self,method):
            assert self._authorized()
            peer=Viewport(self.path,self.headers);peer.do_GET()
            self.send_response(peer.status)
            return peer.value
    original=Git.run
    with debug.fixture(root) as (site,checkout):
        (checkout/debug.SAVE_PROBE).write_bytes(debug.SAVE_AFTER.encode())
        revision=read_website_project_files(root,site)['revision']
        path=debug.query(debug.REV+'website-observation',site=site,revision=revision)
        with probe.install(trace_directory,Gateway,Viewport):
            for headers in ({},{'Sec-Fetch-Site':'same-origin','Sec-Fetch-Mode':'cors','Cookie':'secret-cookie'}):
                handler=Gateway();handler.path=path;handler.headers=headers
                value=handler._proxy('GET')
                assert handler.status==200 and value['counts']['total']==1
        assert Git.run is original and probe.ACTIVE.get() is None
        evidence=probe.collect(trace_directory,site)
        traces=evidence['traces']
        assert evidence['available'] and len(traces)==4
        assert {t['role'] for t in traces}=={'gateway','viewport'}
        assert {t['source'] for t in traces}=={'browser','direct-or-unknown'}
        assert all(t['status']=='settled' and t['http_status']==200 for t in traces)
        assert {t['request_key'] for t in traces}=={probe.request_key(path)}
        for t in traces:
            if t['role']=='viewport':
                labels={name for row in t['stage_timings'] for name in row['stages']}
                assert {'revision.scope_config','revision.dispatch','revision.observe',
                        'website.authority_acquire','website.revision_hash','git.status'}<=labels
        assert 'secret-cookie' not in json.dumps(evidence) and str(checkout) not in json.dumps(evidence)


def test_observation_probe_active_trace_and_uncertain_read_cleanup(tmp_path):
    from tools import glr10b6_observation_probe as probe
    root=tmp_path.resolve();(root/'runtime/websites').mkdir(parents=True)
    trace_directory=root/'traces';trace_directory.mkdir()
    evidence={'outcome_uncertain':True}
    with debug.fixture(root,observation_evidence=evidence,trace_directory=trace_directory) as (site,checkout):
        path=debug.query(debug.REV+'website-observation',site=site,revision='a'*64)
        import time
        original_interval=probe.SAMPLE_INTERVAL
        probe.SAMPLE_INTERVAL=.02
        recorder=None
        try:
            recorder=probe.Recorder(trace_directory,probe.selection('GET',path),'viewport','browser')
            with recorder.stage('git.status'):
                deadline=time.monotonic()+2
                while True:
                    collected=probe.collect(trace_directory,site)['traces'][0]
                    if (collected.get('sample') or {}).get('stages')==['git.status']:break
                    assert time.monotonic()<deadline,'watchdog did not sample active stage'
                    time.sleep(.02)
                assert collected['status']=='active'
        finally:
            if recorder is not None:recorder.close('completed')
            probe.SAMPLE_INTERVAL=original_interval
    assert evidence['available'] and evidence['traces'][0]['status']=='settled'
    assert root/evidence['deferred_fixture']==checkout and checkout.exists()
    debug.cleanup_fixture(root,checkout)
    assert not checkout.exists()


def test_observation_probe_bounded_events_and_exception(tmp_path):
    from tools import glr10b6_observation_probe as probe
    site='glr10-debug-'+'2'*32
    path=debug.query(debug.REV+'website-observation',site=site,revision='a'*64)
    recorder=probe.Recorder(tmp_path,probe.selection('GET',path),'viewport','browser')
    try:
        for _ in range(probe.MAX_EVENTS+10):
            with recorder.stage('git.status'):pass
        try:
            with recorder.stage('git.state'):
                raise ValueError('private-data')
        except ValueError as exc:
            assert str(exc)=='private-data'
    finally:
        recorder.close('error')
    rows=recorder.path.read_text().splitlines()
    assert len(rows)<=probe.MAX_EVENTS and recorder.path.stat().st_size<=probe.MAX_TRACE_BYTES
    assert 'private-data' not in '\n'.join(rows)
    terminal=json.loads(rows[-1])
    assert terminal['event']=='request_error' and terminal['dropped_events']>0
