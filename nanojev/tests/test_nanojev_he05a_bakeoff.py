import importlib.util
import sys
from pathlib import Path
import numpy as np
import pytest
BASE=Path(__file__).resolve().parents[1]/'docker'/'njhe05a'
sys.path.insert(0,str(BASE)); sys.path.insert(0,str(BASE.parent/'njhe05'))
from math_ops import CASES, normalization_ranges, periodic_input, periodic_diagonal, groups_for
from bench_common import unpack
spec=importlib.util.spec_from_file_location('njhe05a_host_test',BASE/'host.py'); host=importlib.util.module_from_spec(spec); spec.loader.exec_module(host)

def sample_plan():
    pairs=[(.0003377347211787154,.001405410116655012),(.00031565633234742284,.0016658524886922496),(.00043751104631556295,.0012532951205923013),(.00037085834194781973,.0013678379430695498)]
    return {'polynomial_ranges':{f'layers.0.pre_attn.token{i}':dict(lo=lo,hi=hi,degree=31,newton_steps=0) for i,(lo,hi) in enumerate(pairs)}}

@pytest.mark.parametrize('packed',[False,True])
def test_reduced_range(packed):
    p=sample_plan(); ranges=normalization_ranges(p,packed,True)
    assert len(ranges)==(1 if packed else 4)
    for r in ranges:
        assert r['degree']<31 and r['sampled_relative_rsqrt_error']<=.001
    assert all(r['degree']==31 for r in p['polynomial_ranges'].values())

def test_common_envelope():
    p=sample_plan(); r=normalization_ranges(p,True,False)[0]
    assert r['lo']==min(x['lo'] for x in p['polynomial_ranges'].values())
    assert r['hi']==max(x['hi'] for x in p['polynomial_ranges'].values())

def test_periodic_pack_independence():
    a=np.arange(4096).reshape(4,1024); y=periodic_input(a).reshape(4096,8)
    for i in range(4):
        assert np.array_equal(y[i*1024:(i+1)*1024,:4],a.T)
        assert not y[i*1024:(i+1)*1024,4:].any()
    assert np.array_equal(unpack(y.reshape(-1),4,1024),a)

@pytest.mark.parametrize('chunk',[1024,256,128,64])
def test_chunked_periodic_bsgs_full_query(chunk):
    # Actual 2048 x 1024 shape, four independent lanes. Simulate the same
    # 4096-feature cyclic geometry reduced to its proven 1024 period.
    rng=np.random.default_rng(432); x=rng.normal(size=(1024,4)); w=rng.normal(size=(2048,1024)); all_outputs=[]
    for tile in (w[:1024],w[1024:]):
        total=np.zeros_like(x)
        for offsets in groups_for(chunk):
            groups={}
            for k in offsets:
                b=k%16; g=k-b; d=periodic_diagonal(tile,k,g)[:1024,None]
                val=np.roll(x,-b,axis=0)*d
                groups[g]=groups.get(g,0)+val
            total+=sum(np.roll(v,-g,axis=0) for g,v in groups.items())
        all_outputs.append(total)
    np.testing.assert_allclose(np.concatenate(all_outputs),w@x,atol=1e-9,rtol=1e-9)

def trial():
    return dict(status='PASS_NODE',case='norm_packed',offset=0,accuracy={'accepted':True},intermediate_decryptions=0,completed_nodes=1,total_nodes=1,plan_sha256='same',timing=dict(worker_seconds=2,worker_load_seconds=1,encrypt_seconds=.2,decrypt_seconds=.1),peak_stage_runtime_bytes=400,peak_gpu_device_used_bytes=30)

def native():
    return dict(plan_sha256='same',rows=[dict(norm=dict(wall_seconds=.01,cuda_event_seconds=.005))],checkpoint_file_bytes=100,native_device_used_bytes=10)

def test_ratios_use_wall_and_not_event():
    r=host.ratios(native(),trial()); assert r['worker_latency_percent_of_native_wall']==20000; assert r['worker_throughput_percent_of_native_wall']==.5; assert r['peak_stage_artifacts_percent_of_full_checkpoint']==400

@pytest.mark.parametrize('change',[dict(status='FRONTIER_NODE'),dict(accuracy={'accepted':False}),dict(intermediate_decryptions=1),dict(completed_nodes=0),dict(plan_sha256='wrong')])
def test_no_unaccepted_comparison(change):
    t=trial(); t.update(change); assert host.ratios(native(),t) is None

def test_all_cases_unique():
    assert len(CASES)==len(set(CASES))==9
