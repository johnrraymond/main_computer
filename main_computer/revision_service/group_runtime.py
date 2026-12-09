"""Opt-in Viewport-owned group scheduler, not a separate supervisor or listener.
No scheduling on HTTP reads. Uses existing revision registry, scope and journal.
"""
from __future__ import annotations
import inspect
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from main_computer.revision_group_store import GroupStore, GroupError, fail
from main_computer.revision_group_sources import SavedSources
from main_computer.revision_group_runner import GroupRunner
from .group_adapter import RevisionGroupBackend, source_roots
from .service import RevisionService, RevisionError


# Serialize the scheduler's two status publications and the HTTP status reader.
# Windows readers can deny delete-sharing, which makes an otherwise atomic
# os.replace fail. External readers/AV are covered by bounded retry instead.
_STATUS_LOCK = threading.RLock()
_STATUS_FAILURES = {}
_REPLACE_DELAYS = (0.02, 0.05, 0.1, 0.2, 0.4, 0.8)


def atomic_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=None
    try:
        fd,name=tempfile.mkstemp(prefix='.group-status-',dir=path.parent);tmp=Path(name)
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(value,f,sort_keys=True,indent=2);f.flush();os.fsync(f.fileno())
        for attempt in range(len(_REPLACE_DELAYS)+1):
            try:
                os.replace(tmp,path);tmp=None;break
            except OSError as exc:
                if getattr(exc,'winerror',None) not in (5,32,33) or attempt==len(_REPLACE_DELAYS):raise
                time.sleep(_REPLACE_DELAYS[attempt])
    finally:
        if tmp is not None:tmp.unlink(missing_ok=True)


def publish_scheduler_status(paths,record):
    """Publish both copies independently; preserve explicit failure evidence.

    A status I/O failure is not a Git execution failure. Never let it escape
    into the worker's execution or shutdown path. Fail closed for acceptance
    while either status copy is unwritable; retry on the next normal tick.
    """
    paths=tuple(Path(p) for p in paths);key=paths[0].resolve();errors=[]
    with _STATUS_LOCK:
        for path in paths:
            try:atomic_json(path,record)
            except OSError as exc:
                errors.append({'path':str(path),'exception_type':type(exc).__name__,
                               'errno':exc.errno,'winerror':getattr(exc,'winerror',None),
                               'detail':str(exc)[:500]})
        if errors:
            effective={**record,'state':'degraded' if record['state'] in ('starting','running') else record['state'],
                       'scheduler_state':record['state'],'status_write_errors':errors}
            if record['state'] in ('starting','running'):effective['code']='GROUP_STATUS_WRITE_FAILED'
            _STATUS_FAILURES[key]=effective
        else:
            _STATUS_FAILURES.pop(key,None);effective=record
        return effective


def read_scheduler_status(paths):
    """Observe a coherent pair without holding a file open during replacement."""
    paths=tuple(Path(p) for p in paths);records=[]
    with _STATUS_LOCK:
        for path in paths:
            try:
                value=json.loads(path.read_text(encoding='utf-8'))
                if isinstance(value,dict) and type(value.get('updated_at')) in (int,float):records.append(value)
            except (OSError,ValueError):pass
        failure=_STATUS_FAILURES.get(paths[0].resolve())
        if failure is not None:
            # Prefer failure evidence to either older or identically timestamped
            # disk copy. It may be the only record of a blocked/stopped runtime.
            records.insert(0,failure)
    return records

def roots_from_env(key):
    values=[]
    for raw in os.environ.get(key,'').split(os.pathsep):
        if not raw:continue
        p=Path(raw)
        if not p.is_absolute() or not p.is_dir():fail('GROUP_SCOPE_UNVERIFIED','Configured revision scope must be an existing absolute root.',503)
        values.append(p.resolve())
    return values

def service_for_server(server):
    from main_computer.viewport_routes_revision_service import scope_config
    service=scope_config(server)
    if not service.write_roots and not service.production_paths:fail('GROUP_WRITE_SCOPE_REQUIRED','Configure existing isolated revision write roots.',503)
    return service


class GroupRuntime:
    def __init__(self,server,service):
        self.server=server;self.store=GroupStore(service.state_root);self.stop_event=threading.Event();self.thread=None
        roots=source_roots();root=Path(server.debug_root).resolve();journal=None;mode=None
        if not roots:fail('GROUP_SOURCE_ROOT_REQUIRED','No editor source root configured.',503)
        if 'document' in roots and roots['document']!=(root/'runtime'/'mcel_document_candidate_drafts').resolve():fail('GROUP_SOURCE_ROOT_MISMATCH','Document root must match the existing candidate editor backend storage.',403)
        if 'spreadsheet' in roots:
            from main_computer.onlyoffice_secure_runtime import shared_secret,_key,installation_mode
            from main_computer.onlyoffice_durable_journal import DurableSaveJournal
            path=Path(getattr(server.config,'onlyoffice_storage_root',Path('runtime/onlyoffice/workbooks')))
            if not path.is_absolute():path=root/path
            if path.resolve()!=roots['spreadsheet']:fail('GROUP_SOURCE_ROOT_MISMATCH','Workbook root must match existing ONLYOFFICE backend storage.',403)
            journal=DurableSaveJournal(roots['spreadsheet'],_key(shared_secret(server.config),b'journal'));mode=installation_mode()
        self.sources=SavedSources(self.store,roots,journal,mode);self.runner=GroupRunner(self.store,RevisionGroupBackend(service),stopping=self.stop_event.is_set)
        self.report=root/'runtime'/'reports'/'revision-control'/'REVCTRL-02E-scheduler.json'
        self._status_error_marker=None
    def status(self,value):
        record={'tranche':'REVCTRL-02E','pid':os.getpid(),'updated_at':time.time(),**value,'report':str(self.report)}
        effective=publish_scheduler_status((self.store.root/'group-scheduler-status.json',self.report),record)
        errors=effective.get('status_write_errors',[])
        marker=tuple((e['path'],e['errno'],e['winerror']) for e in errors)
        if marker and marker!=self._status_error_marker:
            self.server.signal('revision-groups-status-write-failed',errors=errors,report=str(self.report))
        elif not marker and self._status_error_marker:
            self.server.signal('revision-groups-status-write-recovered',report=str(self.report))
        self._status_error_marker=marker
        return effective
    def run(self):
        previous_errors=None
        try:
            while not self.stop_event.is_set():
                try:
                    observation=self.sources.poll(stopping=self.stop_event.is_set);execution=self.runner.tick() if not self.stop_event.is_set() else {}
                    result={'state':'running','observation':observation,'execution':execution};self.status(result)
                    errors=observation.get('errors',[])+execution.get('errors',[])
                    marker=[(x.get('group_id'),x.get('code')) for x in errors]
                    if marker and marker!=previous_errors:self.server.signal('revision-groups-blocked',errors=errors,report=str(self.report))
                    previous_errors=marker
                except Exception as exc:
                    code=getattr(exc,'code','GROUP_RUNTIME_ERROR');self.status({'state':'degraded','code':code,'exception_type':type(exc).__name__})
                    if code!=previous_errors:self.server.signal('revision-groups-error',code=code,report=str(self.report))
                    previous_errors=code
                self.stop_event.wait(2)
        finally:self.status({'state':'stopped'})
    def start(self):
        self.status({'state':'starting'})
        self.thread=threading.Thread(target=self.run,name='revision-group-scheduler',daemon=True);self.thread.start()
    def stop(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=5)
        if self.thread and self.thread.is_alive():self.server.signal('revision-groups-draining',report=str(self.report))


def start_for_viewport(server):
    if os.environ.get('MAIN_COMPUTER_REVISION_GROUPS_ENABLED')!='1':return
    existing=getattr(server,'revision_group_runtime',None)
    if existing is not None and existing.thread is not None and existing.thread.is_alive():return
    root=Path(server.debug_root).resolve()
    report=root/'runtime/reports/revision-control/REVCTRL-02E-scheduler.json'
    status_path=root/'runtime/revision-service/group-scheduler-status.json'
    try:
        from main_computer.hardened_ingress import enabled
        if not enabled() or getattr(server,'mc_gateway_verifier',None) is None:fail('GROUP_AUTHORITY_REQUIRED','Automatic groups require existing hardened gateway authority.',403)
        service=service_for_server(server);runtime=GroupRuntime(server,service);runtime.start();server.revision_group_runtime=runtime
    except Exception as exc:
        code=getattr(exc,'code','GROUP_RUNTIME_START_REFUSED')
        record={'tranche':'REVCTRL-02E','state':'blocked','code':code,
                'detail':str(exc)[:300] if isinstance(exc,(GroupError,RevisionError)) else type(exc).__name__,
                'exception_type':type(exc).__name__,'pid':os.getpid(),'updated_at':time.time(),'report':str(report)}
        # Startup can fail before the store is constructed. Report the same
        # refusal through both the admitted status route and the retained log.
        # Attempt both independently so one unwritable path cannot hide the other.
        effective=publish_scheduler_status((status_path,report),record)
        server.signal('revision-groups-start-refused',code=code,detail=record['detail'],report=str(report),status_write_errors=effective.get('status_write_errors',[]))
        return
    server.signal('revision-groups-started',report=str(runtime.report))

def stop_for_viewport(server):
    runtime=getattr(server,'revision_group_runtime',None)
    if runtime is not None:runtime.stop()
