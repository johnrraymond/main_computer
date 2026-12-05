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
from .service import RevisionService


def atomic_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=None
    try:
        fd,name=tempfile.mkstemp(prefix='.group-status-',dir=path.parent);tmp=Path(name)
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(value,f,sort_keys=True,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path);tmp=None
    finally:
        if tmp is not None:tmp.unlink(missing_ok=True)

def roots_from_env(key):
    values=[]
    for raw in os.environ.get(key,'').split(os.pathsep):
        if not raw:continue
        p=Path(raw)
        if not p.is_absolute() or not p.is_dir():fail('GROUP_SCOPE_UNVERIFIED','Configured revision scope must be an existing absolute root.',503)
        values.append(p.resolve())
    return values

def service_for_server(server):
    # B1's registry and isolated scopes are the governing authority. Refuse
    # new registries or divergent constructor contracts. Reuse an existing
    # server service instance when present; otherwise open the same database.
    root=Path(server.debug_root).resolve();state=root/'runtime'/'revision-service'
    if not (state/'registry.sqlite3').is_file():fail('GROUP_REGISTRY_REQUIRED','Initialize the existing revision registry first; no parallel registry created.',503)
    for v in vars(server).values():
        if isinstance(v,RevisionService):
            if Path(v.state_root).resolve()!=state:fail('GROUP_REGISTRY_MISMATCH','Existing revision service uses a different registry.',503)
            return v
    reads=[root,*roots_from_env('MAIN_COMPUTER_REVISION_READ_ROOTS')];writes=roots_from_env('MAIN_COMPUTER_REVISION_ISOLATED_WRITE_ROOTS')
    if not writes:fail('GROUP_WRITE_SCOPE_REQUIRED','Configure the existing isolated revision write roots.',503)
    try:inspect.signature(RevisionService).bind(state,reads,write_roots=writes,main_root=root)
    except TypeError:fail('GROUP_REGISTRY_CONTRACT_CHANGED','Installed RevisionService constructor requires integration review.',503)
    return RevisionService(state,reads,write_roots=writes,main_root=root)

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
    def status(self,value):
        record={'tranche':'REVCTRL-02E','pid':os.getpid(),'updated_at':time.time(),**value,'report':str(self.report)}
        atomic_json(self.store.root/'group-scheduler-status.json',record);atomic_json(self.report,record)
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
        self.thread=threading.Thread(target=self.run,name='revision-group-scheduler',daemon=True);self.thread.start()
    def stop(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=5)
        if self.thread and self.thread.is_alive():self.server.signal('revision-groups-draining',report=str(self.report))


def start_for_viewport(server):
    if os.environ.get('MAIN_COMPUTER_REVISION_GROUPS_ENABLED')!='1':return
    try:
        from main_computer.hardened_ingress import enabled
        if not enabled() or getattr(server,'mc_gateway_verifier',None) is None:fail('GROUP_AUTHORITY_REQUIRED','Automatic groups require existing hardened gateway authority.',403)
        service=service_for_server(server);runtime=GroupRuntime(server,service);server.revision_group_runtime=runtime;runtime.start()
        server.signal('revision-groups-started',report=str(runtime.report))
    except Exception as exc:
        report=Path(server.debug_root)/'runtime/reports/revision-control/REVCTRL-02E-scheduler.json'
        code=getattr(exc,'code','GROUP_RUNTIME_START_REFUSED')
        atomic_json(report,{'tranche':'REVCTRL-02E','state':'blocked','code':code,'detail':str(exc)[:300] if isinstance(exc,GroupError) else type(exc).__name__,'updated_at':time.time(),'report':str(report)})
        server.signal('revision-groups-start-refused',code=code,report=str(report))

def stop_for_viewport(server):
    runtime=getattr(server,'revision_group_runtime',None)
    if runtime is not None:runtime.stop()
