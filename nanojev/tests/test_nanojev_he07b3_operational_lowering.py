"""Static candidate and native graph differential, no real model/GPU."""
import copy,math
import numpy as np
import pytest
import torch
from numpy.polynomial.chebyshev import chebval
from docker.njhe07b3.lowering import approximate,reciprocal,attention_policy,poly_loss,freeze,depth_graph
from docker.njhe07b3.native_ranges import run_graph,RangeCollector
from docker.njhe07b2.decision_graph import build,execute
from tools import nanojev_he_qwen_compiler as ir
from test_nanojev_he_qwen_compiler import fixture

def ev(x,s):return chebval((2*x-s['lo']-s['hi'])/(s['hi']-s['lo']),s['coefficients'])

@pytest.mark.parametrize('n',[2,4,64,399,862])
def test_long_causal_reciprocal(n):
    p=attention_policy(n,6)
    for s in [p['initial']]+p['squares']:
        x=np.geomspace(s['lo'],s['hi'],8193);assert np.max(np.abs(x*ev(x,s)-1))<=s['error']+1e-10
    rng=np.random.default_rng(n)
    for raw in (np.zeros(n),np.linspace(-64,64,n),rng.uniform(-64,64,n),np.r_[64.,np.full(n-1,-64.)]):
        z=ev(raw/64,p['exp'])/n
        for i,s in enumerate([p['initial']]+p['squares']):
            if i:z=z*z
            d=z.sum();assert s['lo']<=d<=s['hi'];z*=ev(d,s)
        target=np.exp(raw-raw.max());target/=target.sum();assert np.max(abs(z-target))<2e-5

@pytest.mark.parametrize('n',[1,2,9,73])
@pytest.mark.parametrize('arms',[[0],[0,1],[-1,0]])
def test_vectorized_native_graph(n,arms):
    m=fixture();m.model.layers.append(copy.deepcopy(m.model.layers[0]));m.config.num_hidden_layers=3
    p,w=ir.compile_backbone(m,sequence_tokens=n,strict=False);g=build(p,n,arms,[1,3],intervention=0)
    rng=np.random.default_rng(7);x=rng.normal(size=(n,p['hidden'])).astype('f');delta=rng.normal(size=p['hidden']).astype('f')*.1;head=rng.normal(size=(5,p['hidden'])).astype('f')
    B=ir.PlainBackend(p);want=execute(g,p,w,x,delta,B,lambda v,l:head[l]@v)
    obs=RangeCollector(torch)
    with torch.inference_mode():got=run_graph(g,p,{k:torch.tensor(v) for k,v in w.items()},torch.tensor(x),torch.tensor(delta),torch.tensor(head),torch,obs)
    for a in arms:np.testing.assert_allclose(got[str(a)],want[str(a)],atol=2e-5,rtol=2e-5)
    ranges=obs.result();assert 'layers.0.pre_attn.first' in ranges
    assert ('layers.0.pre_attn.rest' in ranges)==(n>1)
    assert ('layers.0.attn.scores' in ranges)==(n>1)
    assert 'layers.2.pre_attn.first' in ranges if n>1 else True

def test_cheb_support_depth():
    assert poly_loss(dict(degree=1,coefficients=[1,1]))==2
    assert poly_loss(dict(degree=2,coefficients=[1,0,1]))==6
    assert poly_loss(dict(degree=3,coefficients=[1,0,0,1]))==10
    assert poly_loss(dict(degree=3,coefficients=[1,1,0,0]))==2

@pytest.mark.parametrize('fn,lo,hi',[('rsqrt',.05,5.),('rsqrt',10000.,80000.),('silu',-30.,30.),('exp',-1.,1.)])
def test_fixed_coefficients(fn,lo,hi):
    p=approximate(fn,lo,hi);assert p['error']<=5e-5;assert len(p['coefficients'])==p['degree']+1

def fake_plan(n=862):
    m=fixture();m.model.layers.append(copy.deepcopy(m.model.layers[0]));m.config.num_hidden_layers=3
    p,_=ir.compile_backbone(m,sequence_tokens=n,strict=False)
    # The symbolic packing model has the real feature/head dimensions;
    # topology is synthetic. No weight values enter the level analyzer.
    p.update(hidden=1024,head_dim=128,q_heads=16,kv_heads=8,intermediate=3072)
    for v in p['nodes']:
        if v['op']=='attention':v['softmax_steps']=10
    return p

def test_fixed_candidate_depth_and_capacity():
    p=fake_plan();g=build(p,862,[0,1],[1,2],intervention=0);r={}
    for v in g['nodes']:
        op=v['op'];s=v['site']
        if op=='attention' and v['stop']>1:r[s+'.scores']=[-50.,50.]
        if op not in ('rms','qk','silu_mul'):continue
        if op=='qk':s+='.'+v['kind']+'norm'
        a=[-5.,5.] if op=='silu_mul' else [.1,1.]
        if v['start']==0:r[s+'.first']=a
        if v['stop']>max(v['start'],1):r[s+'.rest']=a
    f=freeze(r,p,[399,862]);assert f['attention']['layers.0.attn']['steps']==6
    assert list(f['attention']['layers.0.attn']['rows'])[-1]=='862'
    d=depth_graph(g,f,p);assert d['minimum_initial_level']==max(d['output_depths'].values())+3
    assert d['bootstrap_calls']==0 and d['hardware_status']=='NO_BOOTSTRAP_PARAMETER_COUNT_REJECTED'
    assert d['ingress_rns_bytes']==862*d['uint32_rns_ciphertext_bytes']
    assert len(d['stages'])==len(g['nodes'])
