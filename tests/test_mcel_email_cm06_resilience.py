"""Lease and real subprocess-death regression; no live providers or Docker."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from main_computer import mcel_email_task_lease as lease
from main_computer import mcel_email_managed_servers as m
from main_computer import mcel_email_coolify_deployment as d
from tools import mcel_email_cm06_acceptance as cm
from tools.mcel_email_full_functional_acceptance import Blocked

UID='a'*24

@pytest.fixture
def journal(tmp_path,monkeypatch):
    monkeypatch.setattr(m.g,'private_state',lambda root:Path(root)/'private'/'service.json')
    place={'server_uuid':'server-123','project_uuid':'project-123','environment_uuid':'environment-123','environment_name':'mail','environment_id':7}
    p=d.make_plan(UID,'coolify-b','testnet',33,'http://controller.internal:8000',place,'sample-mail.example.dev','mail.sample-mail.example.dev','192.0.2.5',{'imap':993,'tls':465,'starttls':587},managed=True)
    j=d.Journal(tmp_path,UID);j.create(p);j.set(state='READY',create_intent=True,start_intent=True,resource='resource-123',cm03_task={'action':'diagnostics','state':'RUNNING'})
    return tmp_path,j


def test_stale_receipt_persisted(journal):
    root,j=journal
    result=m.public(root,j)
    assert result['task']['state']=='INTERRUPTED'
    fresh=m.journal(root,UID)
    assert fresh.data['cm03_task']['state']=='INTERRUPTED'
    assert fresh.data['resource']=='resource-123' and fresh.data['state']=='READY'
    assert fresh.data['password']==j.data['password']


@pytest.mark.parametrize('directory',['cm03-task-lock','cm02-lifecycle-lock'])
def test_live_lock_prevents_false_interruption(journal,directory):
    root,j=journal
    with lease.attempt(root,directory) as lock:
        assert lock is not None
        assert m.public(root,j)['task']['state']=='RUNNING'
        assert m.journal(root,UID).data['cm03_task']['state']=='RUNNING'
    assert m.public(root,j)['task']['state']=='INTERRUPTED'


def test_stale_reader_never_overwrites_newer_receipt(journal):
    root,j=journal
    fresh=m.journal(root,UID);fresh.set(cm03_task={'action':'recover','state':'PASS'},state='READY')
    assert m.public(root,j)['task']=={'action':'recover','state':'PASS'}
    assert m.journal(root,UID).data['cm03_task']=={'action':'recover','state':'PASS'}


def test_other_process_lock_and_abrupt_exit(journal):
    root,j=journal
    code='''from pathlib import Path
import os,sys,time
from main_computer import mcel_email_task_lease as l
from main_computer import mcel_email_managed_servers as m
root=Path(sys.argv[1]);m.g.private_state=lambda r:root/'private'/'service.json'
h=l.acquire(root,'cm03-task-lock');assert h is not None
(root/'held').write_text('yes')
while True:time.sleep(.2)
'''
    proc=subprocess.Popen([sys.executable,'-c',code,str(root)],cwd=Path(__file__).resolve().parents[1],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        deadline=time.monotonic()+20
        while not (root/'held').exists() and proc.poll() is None and time.monotonic()<deadline:time.sleep(.05)
        assert (root/'held').exists()
        assert m.public(root,j)['task']['state']=='RUNNING'
        with pytest.raises(m.r.RFCError,match='OPERATION_RUNNING'):
            m.operation(root,{'action':'rfc-cm03-diagnostics','server_id':UID},'owner')
        proc.kill();proc.wait(timeout=10)
        assert m.public(root,j)['task']['state']=='INTERRUPTED'
        assert m.journal(root,UID).data['cm03_task']['state']=='INTERRUPTED'
    finally:
        if proc.poll() is None:proc.kill();proc.wait(timeout=10)


def test_real_task_worker_abrupt_exit(journal):
    root,j=journal
    code='''from pathlib import Path
import os,sys,time
from main_computer import mcel_email_managed_servers as m
root=Path(sys.argv[1]);m.g.private_state=lambda r:root/'private'/'service.json'
m.binding=lambda *a,**k:None
m.d.status=lambda *a,**k:os._exit(71)
m.operation(root,{'action':'rfc-cm03-diagnostics','server_id':sys.argv[2]},'owner')
time.sleep(30)
'''
    child=subprocess.run([sys.executable,'-c',code,str(root),UID],cwd=Path(__file__).resolve().parents[1],timeout=35,capture_output=True)
    assert child.returncode==71
    fresh=m.journal(root,UID);assert fresh.data['cm03_task']['state']=='RUNNING'
    assert m.reconcile_task(root,fresh).data['cm03_task']['state']=='INTERRUPTED'


def test_thread_start_failure_releases_lease(journal,monkeypatch):
    root,j=journal
    thread=Mock();thread.start.side_effect=RuntimeError('thread failed')
    monkeypatch.setattr(m.threading,'Thread',lambda **kw:thread)
    with pytest.raises(RuntimeError):m.operation(root,{'action':'rfc-cm03-diagnostics','server_id':UID},'owner')
    assert m.journal(root,UID).data['cm03_task']['state']=='INTERRUPTED'
    with lease.attempt(root,'cm03-task-lock') as lock:assert lock is not None


def test_exact_inventory_no_extra_account(monkeypatch):
    j=SimpleNamespace(data={'baseline':{'one':'incumbent'},'gofer_identity':{'id':'same'}})
    monkeypatch.setattr(cm.b,'inventory',lambda root:{'one':'incumbent','two':'fixture','extra':'bad'})
    with pytest.raises(Blocked,match='INVENTORY_CHANGED'):cm.inventory(None,j,{'two':'fixture'})


def test_fault_child_refuses_unadmitted_run(monkeypatch):
    j=SimpleNamespace(data={'cleanup_verified':True,'tag':UID,'server_id':UID,'cm06':{'run_id':UID,'state':'TASK_CRASH_INTENT'}})
    monkeypatch.setattr(cm.h,'Journal',lambda *a:j)
    remote=Mock();monkeypatch.setattr(cm.m,'journal',remote)
    with pytest.raises(Blocked,match='CHILD_ADMISSION_REFUSED'):cm.child(None,UID,UID,'task')
    remote.assert_not_called()
