import json
from pathlib import Path
from tools.native_managed import guest


def line(event, target=2, pending=1):
    return (json.dumps(dict(event=event, ticket=2, target=target, **{'from':0,'to':1}, pending=pending))+'\n').encode()


def test_bridge_range_and_counts(tmp_path):
    p=tmp_path/'bridge-trace.jsonl'
    prefix=line('submit',3)
    body=b''.join(line(event) for event in ('submit','claim','reply','collect'))
    p.write_bytes(prefix+body+line('submit',4))
    s=guest.bridge_summary(p,len(prefix),len(prefix)+len(body))
    assert s['events']==dict(submit=1,claim=1,reply=1,collect=1)
    assert s['targets']==[dict(target=2,**{'from':0,'to':1},submit=1,claim=1,reply=1,collect=1)]
    assert not s['truncated'] and s['malformed_records']==0 and s['partial_records']==0


def test_partial_and_truncation(tmp_path,monkeypatch):
    p=tmp_path/'bridge-trace.jsonl'; data=line('submit')+line('claim')+line('reply');p.write_bytes(data)
    s=guest.bridge_summary(p,2,len(data)-2)
    assert s['events']=={'claim':1} and s['partial_records']==2
    monkeypatch.setattr(guest,'TRACE_LIMIT',len(line('submit')))
    s=guest.bridge_summary(p,0,len(data));assert s['truncated'] and s['events']=={'submit':1}


def test_diagnostic_cwd_isolation(tmp_path,monkeypatch):
    monkeypatch.setattr(guest,'WORK',tmp_path);monkeypatch.setattr(guest,'OUT',tmp_path)
    monkeypatch.setattr(guest,'REPORT',{'diagnostic_profile':guest.MSK_DIAGNOSTIC,'processes':[]})
    import sys, os
    a=guest.Owned('a',[sys.executable,'-c','open("bridge-trace.jsonl","w").write("a")'],expected=Path('slh-linux-x86_64'),env=os.environ.copy()).start()
    b=guest.Owned('b',[sys.executable,'-c','open("bridge-trace.jsonl","w").write("b")'],expected=Path('slh-linux-x86_64'),env=os.environ.copy()).start()
    try:
        assert a.p.wait(timeout=5)==b.p.wait(timeout=5)==0
        assert a.cwd!=b.cwd
        assert (a.cwd/'bridge-trace.jsonl').read_text()=='a'
        assert (b.cwd/'bridge-trace.jsonl').read_text()=='b'
    finally:a.stop();b.stop()


def test_thread_cpu_self():
    import os
    s=guest.thread_cpu(os.getpid());assert str(os.getpid()) in s
    assert s[str(os.getpid())]['cpu_seconds']>=0


def test_summary_resolves_target_and_checks_manifest(tmp_path):
    import hashlib
    import pytest
    from tools.native_managed.msk_profile_summary import summarize
    mod=tmp_path/'main_computer';mod.mkdir();(mod/'test.py').write_text('def work(): pass\n')
    label='SOF.f'+hashlib.sha256(b'main_computer.test:work').hexdigest()[:20]
    manifest=tmp_path/'manifest.json';manifest.write_text(json.dumps({'specs':{label:{'id':2}}}))
    gate={'status':'FAIL','diagnostic_samples':[{'elapsed_seconds':0,'hubs':{'hub':{'cpu_seconds':0,'threads':{}}}},{'elapsed_seconds':2,'hubs':{'hub':{'cpu_seconds':2,'threads':{'10':{'cpu_seconds':1}}}}}], 'bridge_activity':{'hub':{'targets':[{'target':2,'submit':4}], 'events':{'submit':4}}}}
    r={'full_build_evidence':{'partition_manifest':{'path':'manifest.json','sha256':hashlib.sha256(manifest.read_bytes()).hexdigest()}},'gates':{'combined':{'guest':{'executable_sha256':{'slh':'test'},'diagnostic_profile':guest.MSK_DIAGNOSTIC,'gates':{'SLH_CROSS_HUB_MSK':gate,'SLH_WORKER_SESSION':gate}}}}}
    report=tmp_path/'report.json';report.write_text(json.dumps(r))
    s=summarize(tmp_path,report)['gates']['SLH_CROSS_HUB_MSK']['hubs']['hub']
    assert s['cpu_cores']==1 and s['top_targets'][0]['source_function']=='main_computer.test.work'
    manifest.write_text('{}')
    with pytest.raises(ValueError,match='identity mismatch'):summarize(tmp_path,report)
