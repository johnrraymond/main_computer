"""Windows status sharing regression: atomic updates, coherent reads, recovery."""
import errno
import json
import os
from pathlib import Path
import threading
import time
from types import SimpleNamespace

import pytest
from main_computer.revision_service import group_runtime as runtime
from main_computer.revision_service.group_routes import dispatch_groups
from main_computer.viewport_routes_revision_service import scope_config
from tools import revision_control_live_acceptance as live


def sharing_violation(src,dst,winerror=5):
    exc=PermissionError(errno.EACCES,'injected Windows sharing collision',str(src),None,str(dst))
    exc.winerror=winerror
    return exc


@pytest.mark.parametrize('winerror',[5,32,33])
def test_atomic_status_retries_windows_sharing_violation(tmp_path,monkeypatch,winerror):
    target=tmp_path/'status.json';runtime.atomic_json(target,{'old':True});replace=os.replace;calls=[]
    def flaky(src,dst):
        if Path(dst)==target:
            calls.append(Path(src))
            if len(calls)<=2:
                assert json.loads(target.read_text())=={'old':True}
                raise sharing_violation(src,dst,winerror)
        return replace(src,dst)
    monkeypatch.setattr(runtime.os,'replace',flaky)
    monkeypatch.setattr(runtime,'_REPLACE_DELAYS',(0,0,0))
    runtime.atomic_json(target,{'new':True})
    assert len(calls)==3 and len(set(calls))==1
    assert json.loads(target.read_text())=={'new':True}
    assert not list(tmp_path.glob('.group-status-*'))


def test_status_reader_cannot_overlap_atomic_replacement(tmp_path,monkeypatch):
    paths=(tmp_path/'status.json',tmp_path/'report.json');record={'state':'running','pid':os.getpid(),'updated_at':time.time()}
    runtime.publish_scheduler_status(paths,record)
    entered=threading.Event();release=threading.Event();replace_entered=threading.Event();read=Path.read_text;replace=os.replace
    def slow_read(path,*a,**kw):
        if path==paths[0] and threading.current_thread().name=='held-status-reader':
            with path.open('r',encoding='utf-8') as handle:
                entered.set();assert release.wait(5);return handle.read()
        return read(path,*a,**kw)
    def observe_replace(src,dst):
        if Path(dst) in paths:replace_entered.set()
        return replace(src,dst)
    monkeypatch.setattr(Path,'read_text',slow_read);monkeypatch.setattr(runtime.os,'replace',observe_replace)
    observed=[];written=[]
    reader=threading.Thread(target=lambda:observed.extend(runtime.read_scheduler_status(paths)),name='held-status-reader')
    new={**record,'state':'stopped','updated_at':time.time()};writer=threading.Thread(target=lambda:written.append(runtime.publish_scheduler_status(paths,new)))
    try:
        reader.start();assert entered.wait(5);writer.start();assert not replace_entered.wait(.1),'writer entered while reader held a file open'
    finally:
        release.set();reader.join(5);writer.join(5)
    assert not reader.is_alive() and not writer.is_alive()
    assert observed==[record,record] and written==[new]
    assert runtime.read_scheduler_status(paths)==[new,new]


def test_failed_status_publication_does_not_kill_scheduler_and_recovers(tmp_path,monkeypatch):
    root=(tmp_path/'checkout').resolve();root.mkdir();source=root/'runtime/mcel_document_candidate_drafts';source.mkdir(parents=True)
    outside=(tmp_path/'revision-fixtures').resolve();outside.mkdir();monkeypatch.chdir(root)
    for k,v in {'MAIN_COMPUTER_HARDENED_CANDIDATE':'1','MAIN_COMPUTER_REVISION_GROUPS_ENABLED':'1',
                'MAIN_COMPUTER_REVISION_READ_ROOTS':str(outside),'MAIN_COMPUTER_REVISION_ISOLATED_WRITE_ROOTS':str(outside),
                'MAIN_COMPUTER_REVISION_GROUP_DOCUMENT_ROOT':str(source)}.items():monkeypatch.setenv(k,v)
    for k in ('MAIN_COMPUTER_REVISION_GROUP_WORKBOOK_ROOT','MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS'):monkeypatch.delenv(k,raising=False)
    signals=[];server=SimpleNamespace(debug_root=root,mc_gateway_verifier=object(),signal=lambda n,**kw:signals.append((n,kw)))
    paths=(root/'runtime/revision-service/group-scheduler-status.json',root/'runtime/reports/revision-control/REVCTRL-02E-scheduler.json')
    blocked=threading.Event();blocked.set();replace=os.replace;attempts=[]
    def collide(src,dst):
        if Path(dst) in paths and blocked.is_set():
            attempts.append(str(dst));raise sharing_violation(src,dst)
        return replace(src,dst)
    monkeypatch.setattr(runtime.os,'replace',collide);monkeypatch.setattr(runtime,'_REPLACE_DELAYS',(0,.001))
    def call(method='GET',path='/api/revision/group-scheduler'):
        code,value=dispatch_groups(scope_config(server),'GET',['group-scheduler'],'',None)
        assert code==200,value;return value
    try:
        runtime.start_for_viewport(server);worker=server.revision_group_runtime
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            bad=call()
            if bad['status'].get('scheduler_state')=='running':break
            time.sleep(.02)
        assert bad['status']['state']=='degraded' and bad['status']['code']=='GROUP_STATUS_WRITE_FAILED',bad
        assert bad['status']['scheduler_state']=='running' and bad['status']['pid']==os.getpid(),bad
        assert len(bad['status']['status_write_errors'])==2 and worker.thread.is_alive(),bad
        assert {e['winerror'] for e in bad['status']['status_write_errors']}=={5}
        with pytest.raises(RuntimeError,match='LIVE_GROUP_SCHEDULER_REQUIRED'):
            live.require_scheduler(call,{'scheduler':bad},os.getpid())
        blocked.clear();deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            good=call()
            if good['status']['state']=='running':break
            time.sleep(.02)
        assert good['status']['state']=='running' and worker.thread.is_alive(),good
        assert all(json.loads(p.read_text())['state']=='running' for p in paths)
        assert any(n=='revision-groups-status-write-failed' for n,_ in signals),signals
        assert any(n=='revision-groups-status-write-recovered' for n,_ in signals),signals
        blocked.set()
    finally:runtime.stop_for_viewport(server)
    assert not worker.thread.is_alive()
    stopped=call()['status'];assert stopped['state']=='stopped' and stopped['status_write_errors'],stopped
    assert not list(paths[0].parent.glob('.group-status-*'))
    assert not list(paths[1].parent.glob('.group-status-*'))


def test_nonsharing_io_errors_are_not_retried(tmp_path,monkeypatch):
    target=tmp_path/'status.json';calls=[]
    def fail(src,dst):calls.append(dst);raise OSError(errno.ENOSPC,'disk full')
    monkeypatch.setattr(runtime.os,'replace',fail)
    with pytest.raises(OSError,match='disk full'):runtime.atomic_json(target,{'state':'running'})
    assert len(calls)==1 and not list(tmp_path.glob('.group-status-*'))
