"""Host-side baseline pin, reporting and idle handoff checks."""
import hashlib
from pathlib import Path
import threading
from types import SimpleNamespace
import pytest
from tools.python3_to_bend2.experimental_baseline import (
    lower_experimental_baseline, verify_experimental_runtime, baseline_record,
    GENERATED_SHA, NAME, POLICY, EVIDENCE_RUN)
from tools.python3_to_bend2.bakeoff_lowering import effect_files
from tools.python3_to_bend2.production_lowering import lower_production
from tools.python3_to_bend2 import seh_bakeoff_docker as bake
from tools.python3_to_bend2 import seh_profile_docker as profile
ROOT=Path(__file__).resolve().parents[1]
DIR=ROOT/'tools/python3_to_bend2'


def historical():
    return lower_production(*[(ROOT/p).read_text(encoding='utf-8') for p in ('main_computer/seh/relay.py','main_computer/slh/authenticator.py','main_computer/seh/stream_writer.py')],port=8080)


def test_exact_baseline_and_effects(tmp_path):
    old=historical();code=lower_experimental_baseline(old)
    assert hashlib.sha256(code.encode()).hexdigest()==GENERATED_SHA
    assert code!=old
    assert baseline_record()['evidence_run']==EVIDENCE_RUN
    assert baseline_record()['production_promotion'] is False
    effect_files(tmp_path,code)
    (tmp_path/'native_crypto.c').write_bytes((DIR/'native_crypto.c').read_bytes())
    assert verify_experimental_runtime(tmp_path)==baseline_record()['runtime_sha256']
    with pytest.raises(ValueError,match='historical control source drift'):lower_experimental_baseline(old+'\n')
    (tmp_path/'bakeoff_effects.c').write_text('drift')
    with pytest.raises(ValueError,match='runtime drift'):verify_experimental_runtime(tmp_path)


@pytest.mark.parametrize('baseline_only',[True,False])
@pytest.mark.parametrize('baseline_pass',[True,False])
def test_pinned_baseline_even_if_new_poll_wins(tmp_path,monkeypatch,baseline_only,baseline_pass):
    fake=SimpleNamespace(token='test',call=lambda *a,**k:SimpleNamespace(stdout='base:test\n'))
    calls=[]
    monkeypatch.setattr(bake,'run_native_prototypes',lambda *a:None)
    monkeypatch.setattr(bake,'run_micros',lambda *a:None)
    def build(d,w,b,c,name,policy,receive,b64,r):
        calls.append((name,policy,receive,b64));return name
    def reg(d,ref,image,name,source,r,oracle):
        ok=name!=NAME or baseline_pass
        r['service_regressions'].append({'variant':name,'status':'VERIFIED' if ok else 'FAIL'})
        return {'x':True} if ok else None
    def matrix(d,ref,images,source,r,repeats):
        if not baseline_pass:assert NAME not in images
        for n in images:
            r['service_idle'].append({'variant':n,'status':'MEASURED','average_cpu_cores':.01})
            for label,*_ in bake.WORKLOADS:
                r['service_cases'].append({'variant':n,'workload':label,'status':'MEASURED','result':{'median_roundtrip_ms':.5 if n=='poll_1' else 2,'p95_roundtrip_ms':3,'aggregate_payload_bytes_per_second':100},'resource_after':{'memory_peak_bytes':100}})
    monkeypatch.setattr(bake,'build_service',build);monkeypatch.setattr(bake,'run_regression',reg);monkeypatch.setattr(bake,'run_matrix',matrix)
    report={'bend_version':'bend 2.0.40','service_gate':'BLOCKED_NOT_LINKED'}
    bake.run_bakeoff(fake,ROOT,tmp_path,'native',report,repeats=1,baseline_only=baseline_only)
    assert (NAME,POLICY,True,True) in calls
    assert report['bakeoff_baseline_sha256']==GENERATED_SHA
    assert report['production_promotion'] is False
    if baseline_pass:
        assert report['performance_relative_to_experimental_baseline'][NAME]['workloads']['baseline']['throughput_ratio']==1
    else:assert report['performance_relative_to_experimental_baseline']=={}
    assert report['baseline_correctness_gate']==('VERIFIED' if baseline_pass else 'FAIL')
    if baseline_only:
        assert len(calls)==2
        assert report['baseline_gate']==('VERIFIED' if baseline_pass else 'EXPERIMENTS_INCOMPLETE')
    else:
        assert report['observed_scheduling_policy']=='poll_1'
        assert report['selected_experimental_policy']==POLICY


def test_idle_release_after_sample(monkeypatch):
    started=threading.Event();released=threading.Event();sampled=threading.Event()
    def call(*a,**kw):
        if a[0]=='run':
            assert 'seh-profile-idle-release' in kw['input'];started.set()
            assert released.wait(3)
            return SimpleNamespace(returncode=0,stdout='PROFILE_IDLE_COMPLETE',stderr='')
        if a[0]=='logs':
            assert started.wait(3)
            return SimpleNamespace(returncode=0,stdout='PROFILE_IDLE_READY')
        if a[0]=='exec':
            assert sampled.is_set();assert a[-1]=='/tmp/seh-profile-idle-release';released.set()
        return SimpleNamespace(returncode=0,stdout='',stderr='')
    def sample(*a,**kw):
        assert not released.is_set();sampled.set();return {'average_cpu_cores':.01}
    fake=SimpleNamespace(call=call,run_args=lambda n:['run','--network','none'])
    monkeypatch.setattr(profile,'idle_sample',sample)
    assert profile.connected_idle(fake,'reference','server','probe','source','private')['average_cpu_cores']==.01
    assert released.is_set()
