import copy, math
import numpy as np
import pytest
import torch
from docker.njhe09b import arithmetic as Q, graph as X, cost as C, host as H
from docker.njhe07b2.decision_graph import build
from docker.njhe07b3.native_ranges import run_graph
from tools import nanojev_he_qwen_compiler as ir
from test_nanojev_he_qwen_compiler import fixture

@pytest.mark.parametrize('b',[2,4,6,8])
def test_dyadic_weight_quantization(b):
    x=torch.tensor([[.02,-.13,1.1],[0.,0.,0.]])
    q,s=Q.integer_weight(x,b,torch)
    assert q.dtype==torch.int8 and q.abs().max()<=2**(b-1)-1
    assert torch.equal(s.log2(),s.log2().round())
    assert torch.equal(Q.quant_weight(x,b,torch),q.float()*s)
    assert torch.isfinite(s).all()

@pytest.mark.parametrize('b',[4,6,8])
def test_fixed_activation(b):
    x=torch.tensor([-.3,.04,.5,10.]);y,limit=Q.quant_activation(x,b,1.,torch)
    assert y.abs().max()<=limit and y[-1]==limit
    assert limit>=1

@pytest.mark.parametrize('fn,a,b',[('rsqrt',.5,2.),('silu',-2.,2.),('exp_half',-2.,0.),('reciprocal',.25,2.25)])
def test_balanced_evaluator(fn,a,b):
    p=Q.fit(fn,a,b,15);x=torch.linspace(a,b,100,dtype=torch.float64);want=np.polynomial.chebyshev.chebval((2*x.numpy()-a-b)/(b-a),p['coefficients']);np.testing.assert_allclose(Q.poly(x,p),want,rtol=1e-10,atol=1e-10)
    c=Q.poly_cost(p);assert c['ct_product_depth']<=math.ceil(math.log2(p['degree'])) and c['ct_products']<=p['degree']-1

def small():
    m=fixture();m.model.layers.append(copy.deepcopy(m.model.layers[0]));m.config.num_hidden_layers=3
    p,w=ir.compile_backbone(m,sequence_tokens=9,strict=False);g=build(p,9,[0,1],[1,3],intervention=0);rng=np.random.default_rng(8);x=torch.tensor(rng.normal(size=(9,p['hidden'])),dtype=torch.float32);delta=torch.tensor(rng.normal(size=p['hidden'])*.02,dtype=torch.float32);head=torch.tensor(rng.normal(size=(5,p['hidden'])),dtype=torch.float32)
    return p,g,{k:torch.tensor(v) for k,v in w.items()},x,delta,head

def test_m0_graph_matches_prior():
    p,g,w,x,delta,head=small()
    with torch.inference_mode():
        a=X.run_graph(g,p,w,x,delta,head,torch,Q.Policy('M0',torch));b=run_graph(g,p,w,x,delta,head,torch)
    assert a==b

@pytest.mark.parametrize('kind',Q.CANDIDATES[1:])
def test_all_candidate_graphs(kind):
    p,g,w,x,delta,head=small();collector=Q.Collector(torch)
    with torch.inference_mode():
        X.run_graph(g,p,w,x,delta,head,torch,Q.Policy('M0',torch,observe=collector));fixed=Q.freeze(collector.result());policy=Q.Policy(kind,torch,fixed);got=X.run_graph(g,p,w,x,delta,head,torch,policy)
    assert set(got)=={'0','1'} and all(math.isfinite(v) for a in got.values() for v in a)
    r=C.graph_cost(g,p,kind,fixed);assert r['counts']['linear_scalar_products']>0
    assert bool(r['secret_round_clip_values'])==(kind in ('M1','M2','M3','M4','M5'))
    assert (r['ct_product_depth_upper_bound'] is not None)==(kind in ('M6','M6q','M8'))
    if kind in ('M7','M8'):assert r['counts'].get('norm_scalar_squares',0)==0
    if kind in ('M6','M6q','M8'):assert r['counts']['polynomial_scalar_products']>0

@pytest.mark.parametrize('n',[2,394,862])
def test_quadratic_causal_rows(n):
    ranges={'a.scores':[-100.,100.],'a.logmeanexp':[-100.,100.]};p=Q.freeze(ranges);assert 'a' in p['exp_policy_errors'];pol=Q.Policy('M6q',torch,p);score=torch.linspace(-100,100,n).reshape(1,1,n);mask=torch.ones(1,n,dtype=torch.bool);z=pol.attention('a',score,mask);assert torch.isfinite(z).all() and abs(float(z.sum())-1)<.03;assert sum(v['outside'] for v in pol.diagnostics().values())==0

def test_runtime_diff_and_gate():
    assert H.runtime_differences({'a':{'x':1,'y':2}},{'a':{'x':1,'y':3}})=={'a.y':{'recorded':2,'current':3}}
    x=dict(stage_agreement=True,pair_agreement=2,pairs=2,max_probability_error_pp=2.9);assert H.accepted(x,3) and not H.accepted(x,2)

@pytest.mark.parametrize('fn',['reciprocal','rsqrt'])
def test_positive_domain_endpoint_cancellation(fn):
    # Previous midpoint mapping mapped this strictly positive lower endpoint
    # to zero. Poor approximation is a measured failure, not a NaN or warning.
    with np.errstate(all='raise'):
        p=Q.fit(fn,1e-24,1.,15)
    assert math.isfinite(p['sampled_local_error'])
    assert p['sampled_local_error']>0.03 and not p['local_target_met']
    assert all(math.isfinite(x) for x in p['coefficients'])

@pytest.mark.parametrize('bounds',[(0.,1.),(-1.,1.),(float('nan'),1.),(1.,1.)])
def test_invalid_reciprocal_still_rejected(bounds):
    with pytest.raises(ValueError):Q.fit('reciprocal',*bounds)

def test_b1_shared_control_drift_not_a_candidate_pass():
    x=dict(stage_agreement=True,pair_agreement=5,pairs=5,max_probability_error_pp=3.945209301554764,max_raw_preference_error_pp=.2780129453611335)
    assert not H.accepted(x,3.)
    assert H.shared_control_gate(x,3.)==dict(usable_for_exploration=True,absolute_probability_gate_passed=False,raw_preference_limit_pp=3.,status='PROCEED_WITH_CALIBRATION_DRIFT')
    for changes in (dict(stage_agreement=False),dict(pair_agreement=4),dict(pairs=0,pair_agreement=0),dict(max_raw_preference_error_pp=3.1),dict(max_raw_preference_error_pp=float('nan')),dict(max_probability_error_pp=float('inf'))):
        assert not H.shared_control_gate(dict(x,**changes),3.)['usable_for_exploration']

def resume_fixture(tmp_path):
    import json
    r=tmp_path/'report.json'
    current={k:'same-'+k for k in H.RESUME_BINDINGS}
    current['heldout_stages']=[dict(stage='strategic',turn=0,actor=0),dict(stage='execution',turn=0,actor=1)]
    current['sources']=dict(graph_py='unused',**{'graph.py':'graph','cost.py':'cost'})
    p=tmp_path/'decision-contract.json';p.write_text('{}');current['decision_contract_sha256']=H.A.sha(p)
    q=tmp_path/'ranges.json';q.write_text('{"x": [0.1, 2]}')
    stages=[dict(**v,stage_agreement=True,pair_agreements=1,pairs=1,max_probability_error_pp=.77,max_raw_preference_error_pp=.29) for v in current['heldout_stages']]
    native=H.summarize(stages,14.6);base=H.summarize([dict(v,max_probability_error_pp=3.945,max_raw_preference_error_pp=.278) for v in stages],132.65)
    old=dict(current,schema='nanojev.he09b.fast3.arithmetic.v1',status='BLOCKED',error='ValueError: SHARED_GRAPH_CONTROL_DRIFT',candidates=[],ranges_sha256=H.A.sha(q),fast3_control=native,shared_graph_control=base)
    old['sources']={**H.B1_CONTROL_SOURCES,'graph.py':'graph','cost.py':'cost'}
    r.write_text(json.dumps(old));return r,current,old

def test_resume_reuses_bound_control(tmp_path):
    r,current,old=resume_fixture(tmp_path)
    got,ranges=H.reuse_control(r,current,3.)
    assert got==old and ranges=={'x':[.1,2]}

@pytest.mark.parametrize('key',H.RESUME_BINDINGS)
def test_resume_rejects_binding_changes(tmp_path,key):
    r,current,_=resume_fixture(tmp_path);current[key]='changed'
    with pytest.raises(ValueError,match='RESUME_BINDING_DRIFT:'+key):H.reuse_control(r,current,3.)

def test_resume_rejects_tampered_ranges(tmp_path):
    r,current,_=resume_fixture(tmp_path);(tmp_path/'ranges.json').write_text('{}')
    with pytest.raises(ValueError,match='RESUME_ARTIFACT_DRIFT:ranges.json'):H.reuse_control(r,current,3.)

def test_resume_rejects_changed_source_and_summary(tmp_path):
    import json
    r,current,old=resume_fixture(tmp_path);old['sources']['arithmetic.py']='unknown';r.write_text(json.dumps(old))
    with pytest.raises(ValueError,match='RESUME_CONTROL_SOURCE_DRIFT'):H.reuse_control(r,current,3.)
    old['sources']['arithmetic.py']=H.B1_CONTROL_SOURCES['arithmetic.py'];old['shared_graph_control']['max_probability_error_pp']=0.;r.write_text(json.dumps(old))
    with pytest.raises(ValueError,match='RESUME_CONTROL_SUMMARY_DRIFT'):H.reuse_control(r,current,3.)
