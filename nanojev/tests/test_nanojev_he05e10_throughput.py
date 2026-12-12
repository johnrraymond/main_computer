import sys,copy
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1]
for p in ('njhe05e','njhe05e1','njhe05e2','njhe05e3','njhe05e4','njhe05e6','njhe05e7','njhe05e8','njhe05e9','njhe05e10'): sys.path.insert(0,str(ROOT/'docker'/p))
from throughput_evidence import accepted_request,stage_metrics,batch_result,profile_comparison,verify_e9,PROFILES
from gpu_samples import parse
from test_nanojev_he05e9_fusion import row

@pytest.mark.parametrize('p',PROFILES)
@pytest.mark.parametrize('cold',[True,False])
def test_profile_gate(p,cold):
    r=row('control',cold,2); r['bootstrap_vregs']=p
    for b in r['compiled_register_profiles']:
        b['vregs']=p if b['program'].startswith('bootstrap') else 2048
    assert accepted_request(r,'control',cold,p)
    if p!=2048: assert not accepted_request(r,'control',cold,2048)
    for b in r['compiled_register_profiles']:
        if b['program'].startswith('bootstrap'): b['vregs']=4096 if p!=4096 else 2048; break
    assert not accepted_request(r,'control',cold,p)

@pytest.mark.parametrize('defect',['partial','keys','cache','accuracy','ingress','boots'])
def test_gate_not_weakened(defect):
    r=row('control',False,2)
    if defect=='partial': r['completed_nodes']-=1
    if defect=='keys': r['canonical']['events'][-1]['artifact']='different'
    if defect=='cache': r['cache']['compile_misses']=1
    if defect=='accuracy': r['accuracy']['per_request'][1]['worst_token_relative_l2']=.02
    if defect=='ingress': r['ingress']['v_ciphertext']=False
    if defect=='boots': r['bootstrap_calls']=12
    assert not accepted_request(r,'control',False)

def test_stage_metrics():
    r={'nodes':[dict(node='x',bootstrap_calls=13,timing=dict(worker_seconds=26.,worker_load_seconds=8.)),dict(node='y',bootstrap_calls=0,timing=dict(worker_seconds=1.,worker_load_seconds=2.))]}
    p=stage_metrics(r); assert p['stage_seconds_per_bootstrap']==2 and p['nonbootstrap_worker_seconds']==1 and p['bootstrap_bearing_load_seconds']==8
    r['nodes'][0]['timing']['worker_seconds']=float('nan')
    with pytest.raises(RuntimeError): stage_metrics(r)

def rows():
    return [dict(offsets=list(k),batch=len(k),cold=False,wall_seconds=100.,worker_seconds=30.,stage_profile=dict(bootstrap_bearing_worker_seconds=29.)) for k in [(0,),(1,),(0,1),(1,0)]]

def native(): return {'rows':[dict(offsets=list(k),eager=dict(wall_seconds=.0002)) for k in [(0,1),(1,0)]]}

def test_batch_measured_native_and_latency():
    r=batch_result(rows(),native()); assert r['status']=='PASS_TWO_REQUEST_PACKING' and r['maximum_confirmed_batch']==2 and r['throughput_speedup']==2 and r['amortized_seconds_per_request']==50 and r['rows'][-1]['batch_wall_percent_of_native']==50_000_000

def test_batch_rejects_missing_order():
    a=rows(); a[-1]['offsets']=[0,1]
    with pytest.raises(RuntimeError): batch_result(a,native())

def test_batch_slow_still_correct_batch():
    a=rows(); a[-1]['wall_seconds']=201
    r=batch_result(a,native()); assert r['maximum_confirmed_batch']==2 and r['status']=='FRONTIER_BATCH_THROUGHPUT'

def test_profile_requires_each_order_and_no_wall_regression():
    a=rows(); b=copy.deepcopy(a)
    for r in b: r['stage_profile']['bootstrap_bearing_worker_seconds']=25.; r['wall_seconds']=90.
    assert profile_comparison(a,b)['status']=='PASS_BOOTSTRAP_PROFILE_SPEED'
    b[-1]['wall_seconds']=101.; assert profile_comparison(a,b)['status']=='FRONTIER_BOOTSTRAP_PROFILE_SPEED'
    b[-1]['wall_seconds']=90.; b[-1]['stage_profile']['bootstrap_bearing_worker_seconds']=28.; assert profile_comparison(a,b)['status']=='FRONTIER_BOOTSTRAP_PROFILE_SPEED'

def test_gpu_parse():
    r=parse('5120, 100, 72, 1350, 6000, 99, 90, [N/A], P0'); assert r['used_bytes']==5120*1024**2 and r['graphics_mhz']==1350 and r['power_w'] is None and r['pstate']=='P0'
    assert parse('bad')['sample_error']=='GPU_FIELD_COUNT'

def test_pinned_e9(): verify_e9(ROOT/'docker'/'njhe05e9')

def test_gpu_summary(tmp_path):
    import json
    from gpu_samples import summarize
    p=tmp_path/'samples.jsonl'; p.write_text('\n'.join(json.dumps(x) for x in [dict(case='c',node='square0',phase='worker_evaluate',graphics_mhz=1000,pstate='P0'),dict(case='c',node='square0',phase='worker_evaluate',graphics_mhz=1200,pstate='P0'),dict(sample_error='unavailable')]))
    r=summarize(p); assert r['samples']==3 and r['sample_errors']==1 and r['groups'][0]['metrics']['graphics_mhz']['median']==1100
    assert summarize(tmp_path/'missing')['status']=='UNAVAILABLE'
