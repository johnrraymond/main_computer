"""Exercise the actual CLI lifecycle and scheduler startup evidence, not an installer."""
import json
import os
from pathlib import Path
from types import SimpleNamespace
import time

import pytest
from main_computer import cli, viewport, viewport_server
from main_computer.revision_service.group_runtime import start_for_viewport, stop_for_viewport, atomic_json
from main_computer.revision_service.group_routes import dispatch_groups
from main_computer.viewport_routes_revision_service import scope_config
from tools import revision_control_live_acceptance as live


@pytest.fixture
def configured(tmp_path, monkeypatch):
    root=(tmp_path/'checkout').resolve(); root.mkdir()
    source=root/'runtime/mcel_document_candidate_drafts';source.mkdir(parents=True)
    outside=(tmp_path/'revision-fixtures').resolve();outside.mkdir()
    monkeypatch.chdir(root)
    for key,value in {
        'MAIN_COMPUTER_HARDENED_CANDIDATE':'1',
        'MAIN_COMPUTER_REVISION_GROUPS_ENABLED':'1',
        'MAIN_COMPUTER_REVISION_READ_ROOTS':str(outside),
        'MAIN_COMPUTER_REVISION_ISOLATED_WRITE_ROOTS':str(outside),
        'MAIN_COMPUTER_REVISION_GROUP_DOCUMENT_ROOT':str(source),
    }.items():monkeypatch.setenv(key,value)
    for key in ('MAIN_COMPUTER_REVISION_GROUP_WORKBOOK_ROOT','MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS'):
        monkeypatch.delenv(key,raising=False)
    return root,source,outside


def state(server):
    status,value=dispatch_groups(scope_config(server),'GET',['group-scheduler'],'',None)
    assert status==200,value
    return value


def test_cli_and_canonical_lifecycle(configured,monkeypatch):
    root,_,_=configured
    assert cli.serve is viewport.serve, 'CLI changed entry point; test the new path explicitly'
    for module in (viewport,viewport_server):
        events=[];servers=[]
        class Server:
            def __init__(self,address,config,verbose=True):
                self.debug_root=root;self.config=config;self.server_port=address[1];self.provider_name='fixture';self.mc_gateway_verifier=object();servers.append(self)
                self.worker_runtime_supervisor=SimpleNamespace(start=lambda **kw:events.append('worker-start'),stop=lambda:events.append('worker-stop'))
            def signal(self,name,**fields):events.append(name)
            def serve_forever(self):
                deadline=time.monotonic()+10
                while time.monotonic()<deadline:
                    observed=state(self)
                    if observed['status']['state']=='running':break
                    if observed['status']['state']=='blocked':pytest.fail(str(observed))
                    time.sleep(.02)
                assert observed['configured'] and observed['status']['state']=='running' and observed['status']['pid']==os.getpid(),observed
                assert self.revision_group_runtime.thread.is_alive()
                events.append('serving');raise KeyboardInterrupt
            def server_close(self):
                assert not self.revision_group_runtime.thread.is_alive()
                assert state(self)['status']['state']=='stopped'
                events.append('closed')
        monkeypatch.setattr(module,'ViewportServer',Server)
        monkeypatch.setattr(module,'ensure_heartbeat_service',lambda *args,**kwargs:None)
        cfg=SimpleNamespace(fallback=False,model='fixture',patch_level='fixture',workspace=root)
        (cli.serve if module is viewport else module.serve)(cfg,port=8765,verbose=False)
        assert len(servers)==1 and events.count('revision-groups-started')==1,events
        assert events.index('revision-groups-started')<events.index('serving')<events.index('closed'),events


def test_start_refusal_visible_to_authenticated_status(configured,monkeypatch):
    root,source,_=configured;source.rmdir();signals=[]
    s=SimpleNamespace(debug_root=root,mc_gateway_verifier=object(),signal=lambda name,**kw:signals.append((name,kw)))
    start_for_viewport(s)
    observed=state(s);status=observed['status']
    assert observed['configured'] and status['state']=='blocked' and status['code']=='GROUP_SOURCE_ROOT_UNVERIFIED',observed
    assert status['pid']==os.getpid() and 'existing absolute directory' in status['detail'],status
    assert json.loads(Path(status['report']).read_text())==status
    assert signals[-1][0]=='revision-groups-start-refused' and signals[-1][1]['code']==status['code'],signals
    assert not hasattr(s,'revision_group_runtime')
    # Even if canonical status storage cannot be read, the retained refusal
    # from this same process is visible; no silent not_observed substitution.
    (root/'runtime/revision-service/group-scheduler-status.json').unlink()
    assert state(s)['status']==status


def test_previous_process_status_never_counts_as_running(configured,monkeypatch):
    root,_,_=configured;s=SimpleNamespace(debug_root=root)
    path=root/'runtime/revision-service/group-scheduler-status.json'
    atomic_json(path,{'pid':os.getpid()+1,'state':'running','updated_at':time.time()})
    assert state(s)['status']['code']=='GROUP_STATUS_PROCESS_MISMATCH'
    monkeypatch.setenv('MAIN_COMPUTER_REVISION_GROUPS_ENABLED','0')
    assert state(s)['status']['state']=='disabled'


def test_runtime_is_opt_in_and_duplicate_start_does_not_spawn(configured,monkeypatch):
    root,_,_=configured;s=SimpleNamespace(debug_root=root,mc_gateway_verifier=object(),signal=lambda *a,**kw:None)
    monkeypatch.setenv('MAIN_COMPUTER_REVISION_GROUPS_ENABLED','0');start_for_viewport(s)
    assert not hasattr(s,'revision_group_runtime')
    monkeypatch.setenv('MAIN_COMPUTER_REVISION_GROUPS_ENABLED','1')
    try:
        start_for_viewport(s);runtime=s.revision_group_runtime;start_for_viewport(s)
        assert s.revision_group_runtime is runtime and runtime.thread.is_alive()
    finally:stop_for_viewport(s)
    assert not runtime.thread.is_alive()


def test_acceptance_requires_same_process_and_waits_only_for_starting(monkeypatch):
    def response(state,pid=123):return {'ok':True,'configured':True,'status':{'state':state,'pid':pid}}
    report={'scheduler':response('starting')};calls=[]
    monkeypatch.setattr(live.time,'sleep',lambda s:None)
    def call(method,path):calls.append((method,path));return response('running')
    live.require_scheduler(call,report,123);assert len(calls)==1 and report['scheduler']['status']['state']=='running'
    for bad in (response('blocked'),response('running',999),response('not_observed'),response('stale')):
        with pytest.raises(RuntimeError,match='LIVE_GROUP_SCHEDULER_REQUIRED') as error:
            live.require_scheduler(lambda *_:pytest.fail('unexpected poll'),{'scheduler':bad},123)
        assert json.loads(str(error.value))['observed']==bad


def test_running_scheduler_preserves_live_harness_fixture(configured,monkeypatch):
    from urllib.parse import urlsplit
    from main_computer.mcel_document_candidate_drafts import handle_candidate_draft
    from main_computer.viewport_routes_revision_service import dispatch
    root,_,outside=configured;monkeypatch.setattr(live,'ROOT',root)
    server=SimpleNamespace(debug_root=root,mc_gateway_verifier=object(),signal=lambda *a,**kw:None)
    def call(method,path,body=None):
        if path=='/api/applications/docs/candidate-draft/write':
            out=[]
            handler=SimpleNamespace(server=server,_read_json=lambda:body,
                _docs_drafts_root=lambda:root/'runtime/legacy-drafts',
                _send_json=lambda payload,status=200:out.append((status,payload)))
            handle_candidate_draft(handler,write=True);status,value=out[0]
        else:
            parsed=urlsplit(path);status,value=dispatch(scope_config(server),method,parsed.path,parsed.query,body)
        assert 200<=status<300 and value.get('ok'),{'path':path,'status':status,'response':value}
        return value
    try:
        start_for_viewport(server);report={'checks':{},'scheduler':state(server)}
        live.require_scheduler(call,report,os.getpid())
        live.fixture(None,call,SimpleNamespace(fixture_root=str(outside),gitea_target=None,timeout=240),report)
        assert report['checks']['scheduler_editor_group']=='PASS',report
        assert report['fixture_job']['state']=='succeeded' and report['fixture_job']['commit_revision'],report
    finally:stop_for_viewport(server)
