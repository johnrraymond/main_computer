import json
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
import pytest
from tools.python3_to_bend2 import proof_watchdog as w
from tools.python3_to_bend2 import proof_current_seh as c, proof_gate as g


def wait_for(test, timeout=8):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if test(): return True
        time.sleep(.05)
    return bool(test())


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_legacy_wsl_watchdog_refuses_launch(tmp_path,monkeypatch):
    def forbidden(*a,**kw):raise AssertionError('direct WSL launch')
    monkeypatch.setattr(w.subprocess,'Popen',forbidden)
    watch=w.ProofWatchdog(tmp_path,interval=1,heartbeat_timeout=15)
    try:
        assert not watch.start()
        assert watch.failure.is_set()
        assert 'DIRECT_WSL_RETIRED' in watch.reason
    finally:watch.finish()


def test_watchdog_stops_new_proofs_and_retains_completed_case(tmp_path,monkeypatch):
    root=Path(__file__).resolve().parents[1]
    import threading
    class FakeWatch:
        def __init__(self,*a,**k):self.failure=threading.Event();self.reason=None;self.events=False
        def start(self):return True
        def boundary(self,case,phase):
            if case=='current_policy' and phase=='END':self.reason='TEST_GUEST_LOSS';self.failure.set()
        def capture_events(self):self.events=True
        def finish(self):return {'status':'INTERRUPTED','failure':self.reason,'events':self.events}
    monkeypatch.setattr(w,'ProofWatchdog',FakeWatch)
    monkeypatch.setattr(c,'sys',SimpleNamespace(platform='win32'))
    monkeypatch.setattr(c.native_execution,'preflight',lambda *a,**k:SimpleNamespace(ready=True,detail=g.VERSION))
    monkeypatch.setattr(c.lifetime,'check_allocator',lambda *a:{'status':'KERNEL_VERIFIED_SERIAL_ALLOCATOR_MODEL'})
    calls=[]
    def checked(name,source,folder,**kw):
        calls.append(name)
        _,samples,laws,files=g.make_bundle(source,folder)
        output='\n'.join(str(v) for _,_,v,_ in samples)+'\n'
        return dict(name=name,expectation='valid',status='VERIFIED_SUBSET',kernel='KERNEL_VERIFIED',native_execution='VERIFIED',checker={'exit':0,'stdout':'ALL PROOFS CHECK\n','stderr':''},files=files,python_samples=len(samples),laws=laws,native_result={'exit':0,'stdout':output,'stderr':''},native_executable_sha256='a'*64,expected_output_sha256=g.digest(output),actual_output_sha256=g.digest(output))
    monkeypatch.setattr(g,'run_case',checked)
    a=SimpleNamespace(source_only=False,systematic=False,wsl=True,bend='bend',timeout=30,resume=None)
    r=c.run(root,tmp_path/'run',a)
    assert calls==['current_policy'] and r['cases'][0]['status']=='VERIFIED_SUBSET'
    assert r['status']=='PAUSED_INFRASTRUCTURE' and r['watchdog']['events']
    assert json.loads((tmp_path/'run'/'report.json').read_text())['cases'][0]['status']=='VERIFIED_SUBSET'
