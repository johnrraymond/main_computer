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
