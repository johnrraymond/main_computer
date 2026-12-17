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
            (path/'probe.txt').write_bytes(b'edited\n')
            assert b'probe.txt' in debug.git(path,'status','--porcelain')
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
