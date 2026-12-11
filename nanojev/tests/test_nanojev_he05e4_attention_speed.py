import sys,math
from pathlib import Path
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
for p in ('njhe05e','njhe05e1','njhe05e2','njhe05e3','njhe05e4'): sys.path.insert(0,str(ROOT/'docker'/p))
from speed_math import METHODS,policy,reciprocal,evaluate,approximate_speed
from speed_algebra import FastAttention,run_fast
from attention_math import exact_prob,reference,pack_heads,pack_probs,schedule
from speed_evidence import acceptable,gain,comparison
from test_nanojev_he05e3_attention_ingress import BoundaryMock,ref,is_ct,inputs,good
from test_nanojev_he05e_continuous_block import Sym

@pytest.mark.parametrize('method',METHODS)
def test_public_residual_bound(method):
    sp=policy(method); e=sp['initial']['relative_residual_bound']+.002
    for s in [sp['initial']]+sp['squares']:
        x=np.linspace(s['lo'],s['hi'],32769)
        assert np.max(np.abs(x*evaluate(x,s)-1))<=s['relative_residual_bound']+1e-10
        assert np.min(evaluate(x,s))>0
    for s in sp['squares']:
        assert s['lo']<=(1-e)**2/4 and s['hi']>=(1+e)**2
        e=s['relative_residual_bound']+.002

@pytest.mark.parametrize('method',METHODS)
@pytest.mark.parametrize('span',[1,8,40,64])
def test_wide_score_differential(method,span):
    rng=np.random.default_rng(812)
    for i in range(24):
        scores=rng.uniform(-span,span,(16,4,4)); y,d=approximate_speed(scores,method)
        assert len(d)==7 and np.max(np.abs(y-exact_prob(scores)))<=.001
        assert np.all(y>=0) and np.all(y[:,np.triu_indices(4,1)[0],np.triu_indices(4,1)[1]]==0)

@pytest.mark.parametrize('method',METHODS)
def test_extremal_scores(method):
    for a,b in [(-64,64),(64,64),(-64,-64),(64,63.99),(-64,-63.99)]:
        s=np.full((16,4,4),a); s[:,:,0]=b
        p,_=approximate_speed(s,method); assert np.max(np.abs(p-exact_prob(s)))<.001

class FastMock(FastAttention,BoundaryMock): pass

@pytest.mark.parametrize('method',METHODS)
@pytest.mark.parametrize('seed',[13,17])
def test_full_packed_boundary_and_differential(method,seed):
    q,k,v=inputs(seed); scores,p,c=reference(q,k,v); b=FastMock(); r={}
    y,z,carried=run_fast(b,q,k,v,method,ref,is_ciphertext=is_ct,record=r)
    assert b.names==schedule('packed',6) and b.ingress_count==3 and b.output_counts==[2]+[1]*17
    assert r['shared_probability_refresh']['actual_level']>=10
    p_approx,_=approximate_speed(scores,method)
    np.testing.assert_allclose(y.v,pack_probs(p_approx),atol=1e-11,rtol=1e-11)
    np.testing.assert_allclose(y.v,pack_probs(p),atol=.001,rtol=0)
    np.testing.assert_allclose(z.v,pack_heads(c),atol=.003,rtol=.001)
    np.testing.assert_allclose(carried.v,pack_heads(v),atol=1e-14)

@pytest.mark.parametrize('method',METHODS)
def test_polynomial_evaluator(method):
    b=FastMock(); sp=policy(method)
    for s in [sp['exp'],sp['initial']]+sp['squares']:
        x=np.linspace(s['lo'],s['hi'],32768)
        np.testing.assert_allclose(b.estrin(Sym(x),s).v,evaluate(x,s),rtol=1e-11,atol=1e-11)

def speed_row(o=0,rep=1,worker=50,boots=20):
    r=good(); r.update(offset=o,repeat=rep,method='coarse3',public_polynomials=policy('coarse3'),public_probability_approximation_max_abs=.00012,shared_probability_refresh=dict(stage='square5',minimum_level=10,actual_level=12,consumer_count=4),bootstrap_calls=boots,timing=dict(worker_seconds=worker,worker_load_seconds=10.),host_trial_seconds=200.)
    for n in r['nodes']: n['bootstrap_calls']=0
    return r

@pytest.mark.parametrize('key,value',[('intermediate_decryptions',1),('public_probability_approximation_max_abs',.002),('shared_probability_refresh',{}),('public_polynomials',{}),('container_exit',1)])
def test_admission(key,value):
    row=speed_row(); assert acceptable(row); row[key]=value; assert not acceptable(row)

def test_gain_and_ratios():
    a=[speed_row(0),speed_row(1)]; ctrl=[dict(offset=i,worker_seconds=100) for i in (0,1)]
    assert gain(a,ctrl); assert not gain([speed_row(0,worker=91),a[1]],ctrl); assert not gain([speed_row(0,boots=34),a[1]],ctrl)
    native=dict(rows=[dict(offset=i,eager=dict(wall_seconds=.001,cuda_event_seconds=.0001),sdpa={}) for i in (0,1)])
    c=comparison(a[0],native,ctrl); assert c['encrypted_worker_percent_of_native_wall']==5e6 and c['worker_reduction_percent']==50 and c['bootstrap_reduction_percent']==pytest.approx(100*(1-20/34))
