"""Only harness controls; no invented live cryptographic evidence."""
import json
from pathlib import Path
import pytest
from docker.njhe08a2 import host as H
from docker.njhe08a1 import host as A


def test_cumulative_worker_time_excludes_setup():
    m=H.Monitor(0,60,180)
    m.line('NJHE_STAGE setup keypair',5)
    m.line('NJHE_STAGE worker fv',15)
    m.line('NJHE_STAGE setup release',50)
    m.line('NJHE_STAGE worker ckks',100)
    assert m.cutoff(124) is None
    assert m.cutoff(125)=='WORKER_LATENCY_CUTOFF'
    assert m.elapsed['worker']==60


def test_memory_peak_guard_and_oom_classification():
    m=H.Monitor(0,60,180)
    m.line(f'NJHE_MEMORY 100 {H.MEM_GUARD}',1)
    assert m.cutoff(1)=='MEMORY_GUARD'
    m.line('oom_kill 1',2)
    assert m.oom_events==1
    assert H.adjudicate({'oom_killed':True,'cutoff':'MEMORY_GUARD'},60)['status']=='BLOCKED_CONFIRMED_OOM'
    assert H.adjudicate({'cutoff':'MEMORY_GUARD'},60)['status']=='REJECT_SCREEN_MEMORY_GUARD'


def test_setup_cutoff():
    m=H.Monitor(0,60,180);m.line('NJHE_STAGE setup matrices',5)
    assert m.cutoff(184) is None
    assert m.cutoff(185)=='SETUP_LATENCY_CUTOFF'


def test_live_markers_record_stage_and_inventory():
    m=H.Monitor(0,60,180)
    m.line('NJHE_MEMORY 1024 2048',1)
    m.line('NJHE_STAGE setup fv_matrices heap=100 sys=200',2)
    m.line('NJHE_PARAMS {"ring":65536,"slots":32768}',3)
    assert m.params['ring']==65536 and m.events[-1]['last_cgroup_bytes']==1024
    assert m.events[-1]['stage']=='fv_matrices'


def test_aes_cannot_run():
    with pytest.raises(ValueError,match='AES_REEXECUTION_FORBIDDEN'):
        H.docker_runner(60,180)('aes',None,None,600,None,1000)


def test_verified_recovery_cannot_bypass_worker_cutoff():
    x=H.adjudicate({'status':'PASS_PAYLOAD_RECOVERY_ONLY','worker_seconds':61,'private_ingress_qualified':False},60)
    assert x['status']=='REJECT_SCREEN_WORKER_LATENCY' and not x['private_ingress_qualified']


def test_recovery_keeps_exact_fixture_and_original_commits(tmp_path,monkeypatch):
    keys=('wire_report_sha256','source_report_sha256','predictions_sha256','payload_sha256','input_sha256','prompt_sha256','budget_bytes')
    meta={k:k for k in keys};meta['budget_bytes']=200;meta['wire_report']='wire.json'
    monkeypatch.setattr(A,'fixture',lambda p:(b'actual',meta.copy()))
    path=tmp_path/'report.json';p=dict(schema='nanojev.he08a1.game_smoke_transciphering.v1',fixture=meta.copy(),candidates=[dict(kind='aes',status='PASS_PAYLOAD_RECOVERY_ONLY'),*[dict(kind=k,status='BLOCKED_UPSTREAM_EXECUTION',upstream_commit='a'*40) for k in H.KINDS]])
    path.write_text(json.dumps(p));assert H.prior_fixture(path)[0]==b'actual'
    p['fixture']['payload_sha256']='wrong';path.write_text(json.dumps(p))
    with pytest.raises(ValueError,match='PRIOR_FIXTURE_DRIFT'): H.prior_fixture(path)
    p['fixture']=meta;p['candidates'][1]['upstream_commit']=None;path.write_text(json.dumps(p))
    with pytest.raises(ValueError,match='MISSING_ORIGINAL_UPSTREAM_COMMIT'): H.prior_fixture(path)


def test_stage_separation_and_original_parameter_profile():
    s=(H.HERE/'rtf_smoke_test.go').read_text()
    assert s.index('ev = nil') < s.index('hb, err := NewHalfBootstrapper')
    assert s.index('kg.GenRotationIndexesForSlotsToCoeffsMat(mats)') < s.index('kg.GenRotationIndexesForHalfBoot')
    assert 'RtFHeraParams[0]' in s and 'RtFRubatoParams[0]' in s
    assert 'SetLogFVSlots(params.LogN())' in s
    assert 'RUBATO128S' in s and 'HalfBoot(ct, false)' in s


def test_parent_trial_allows_recovery_runner_without_aes(tmp_path,monkeypatch):
    monkeypatch.setattr(A.shutil,'disk_usage',lambda p:type('D',(),{'free':20*A.GIB})())
    def runner(kind,stage,log,*args):
        assert kind=='hera' and (stage/'payload.bin').read_bytes()==b'actual'
        log.write_text('signal: killed\n');return {'exit_code':1,'container_status':'EXITED','oom_killed':True,'last_stage':'fv_matrices'}
    x=A.trial('hera',b'actual',{'budget_bytes':200,'plaintext_utf8_bytes':20},tmp_path,600,'a'*40,runner=runner)
    assert H.adjudicate(x,60)['status']=='BLOCKED_CONFIRMED_OOM' and x['last_stage']=='fv_matrices'
    assert not list((tmp_path/'hera').glob('stage-*'))
