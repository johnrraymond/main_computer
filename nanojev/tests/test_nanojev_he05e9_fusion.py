import sys,copy
from pathlib import Path
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
for p in ('njhe05e','njhe05e1','njhe05e2','njhe05e3','njhe05e4','njhe05e6','njhe05e7','njhe05e8','njhe05e9'): sys.path.insert(0,str(ROOT/'docker'/p))
from fusion import VARIANTS,names_for,run_fused,pack_pair,split_heads
from fusion_evidence import accepted_request,compare,batch_comparison,verify_e8,request_sequence
from attention_math import reference,pack_probs,pack_heads
from speed_math import approximate_speed,policy
from test_nanojev_he05e4_attention_speed import FastMock
from test_nanojev_he05e3_attention_ingress import inputs,ref,is_ct,good

@pytest.mark.parametrize('variant',VARIANTS)
@pytest.mark.parametrize('batch',[1,2])
@pytest.mark.parametrize('seeds',[(13,17),(17,13)])
def test_fused_full_slots(variant,batch,seeds):
    req=[inputs(s) for s in seeds[:batch]]; b=FastMock(); r={}
    p,c,v=run_fused(b,req,variant,ref,is_ciphertext=is_ct,record=r)
    want=[reference(*x) for x in req]
    pp=[approximate_speed(x[0],'coarse3')[0] for x in want]
    np.testing.assert_allclose(p.v,pack_pair(pp,pack_probs),rtol=1e-10,atol=1e-10)
    np.testing.assert_allclose(c.v,pack_pair([x[2] for x in want],pack_heads),rtol=.001,atol=.003)
    np.testing.assert_allclose(v.v,pack_pair([x[2] for x in req],pack_heads),rtol=1e-12,atol=1e-12)
    for i,x in enumerate(want): np.testing.assert_allclose(split_heads(c.v,i),x[2],rtol=.001,atol=.003)
    assert b.names==names_for(variant) and b.ingress_count==3 and b.output_counts==[2]+[1]*(len(b.names)-1)
    assert r['shared_probability_refresh']['actual_level']>=10

def row(variant='tail',cold=False,batch=1):
    r=good(); names=names_for(variant); n=len(names); group=[f'square{i}' for i in range(4)]; r.update(fusion_variant=variant,batch=batch,offsets=list(range(batch)),input_sha256s=['x','y'][:batch],total_nodes=n,completed_nodes=n,method='coarse3',public_polynomials=policy('coarse3'),public_probability_approximation_max_abs=.0001,bootstrap_calls=13,trial_wall_seconds=70.,request_ciphertext_sha256='cipher',timing=dict(worker_seconds=31.,worker_load_seconds=20.),packing=dict(independent_requests=batch,replicated_tokens=batch==1),shared_probability_refresh=dict(stage='square5',minimum_level=10,actual_level=11,consumer_count=4),nodes=[dict(node=x,output_levels=([5,11] if i==0 else [11] if x=='square5' else [6]),bootstrap_calls=13 if x=='square5' else 0) for i,x in enumerate(names)])
    r['accuracy']['per_request']=[dict(worst_token_relative_l2=.0004,min_token_cosine=.99999) for _ in range(batch)]
    r['cache']=dict(mode='cold' if cold else 'warm',compile_hits=3 if cold else n,compile_misses=n-3 if cold else 0,encoding_hits=3 if cold else n,bootstrap_hit=not cold)
    r['canonical']=dict(cache_entries=n-3,events=[dict(node=x,cache_key='square0',signature='sig',artifact='digest',compiled=cold and x=='square0') for x in group])
    r['residency']=dict(variant='cold' if cold else 'resident',hits=0 if cold else 3,loads=n if cold else n-3,events=[dict(node=x,action='reuse' if not cold and x in group[1:] else 'load',loaded_from='square0',signature='sig',artifact='digest') for x in names])
    return r

@pytest.mark.parametrize('variant',VARIANTS)
@pytest.mark.parametrize('cold',[False,True])
def test_gate(variant,cold): assert accepted_request(row(variant,cold),variant,cold)

@pytest.mark.parametrize('defect',['decrypt','boots','level','artifact','reuse','partial','batch','accuracy','cache'])
def test_gate_rejects(defect):
    r=row(batch=2)
    if defect=='decrypt': r['intermediate_decryptions']=1
    if defect=='boots': r['bootstrap_calls']=14
    if defect=='level': r['shared_probability_refresh']['actual_level']=9
    if defect=='artifact': r['canonical']['events'][1]['artifact']='other'
    if defect=='reuse': r['residency']['hits']=0
    if defect=='partial': r['completed_nodes']-=1
    if defect=='batch': r['packing']['replicated_tokens']=True
    if defect=='accuracy': r['accuracy']['per_request'][1]['worst_token_relative_l2']=.02
    if defect=='cache': r['cache']['compile_misses']=1
    assert not accepted_request(r,'tail',False)

def test_speed_requires_both_fixtures_and_repeats():
    a=[dict(cold=False,offsets=[i],wall_seconds=100.,load_seconds=50.,loads=15) for i in (0,1,0,1)]
    b=[dict(x,wall_seconds=70.,load_seconds=20.,loads=6) for x in a]
    assert compare(a,b)['status']=='PASS_STAGE_FUSION'
    b[-1]['wall_seconds']=95.
    assert compare(a,b)['status']=='FRONTIER_FUSION_SPEED_GAIN'

def test_batch_latency_not_single_speedup():
    rows=[dict(cold=False,batch=1,wall_seconds=100.),dict(cold=False,batch=1,wall_seconds=90.),dict(cold=False,batch=2,wall_seconds=100.),dict(cold=False,batch=2,wall_seconds=110.)]
    r=batch_comparison(rows); assert r['status']=='PASS_TWO_REQUEST_PACKING' and r['throughput_speedup']==190/105 and r['maximum_confirmed_batch']==2

def test_pinned_e8(): verify_e8(ROOT/'docker'/'njhe05e8')

def test_stage_counts():
    assert [len(names_for(x)) for x in VARIANTS]==[18,10,9,8,17]
    assert request_sequence(True)[-2:]==[(0,1),(1,0)]
