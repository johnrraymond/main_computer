import sys, math, json
from pathlib import Path
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
for p in ('njhe05e','njhe05e1','njhe05e2','njhe05e3','njhe05e4','njhe05e5'): sys.path.insert(0,str(ROOT/'docker'/p))
from depth_math import METHODS,policy,build_policy,approximate_depth,rounds_for
from depth_algebra import DepthAttention,run_depth
from speed_math import evaluate
from attention_math import reference,exact_prob,pack_heads,pack_probs,schedule
from depth_evidence import acceptable,gain,comparison
from test_nanojev_he05e3_attention_ingress import BoundaryMock,ref,is_ct,inputs,good
from test_nanojev_he05e_continuous_block import Sym

class DepthMock(DepthAttention,BoundaryMock): pass

@pytest.mark.parametrize('method',METHODS)
def test_factored_polynomial(method):
    b=DepthMock(); sp=policy(method)
    for s in [sp['exp'],sp['initial']]+sp['squares']:
        x=np.linspace(s['lo'],s['hi'],32768)
        np.testing.assert_allclose(b.factor_eval(Sym(x),s).v,evaluate(x,s),atol=2e-10,rtol=2e-9)
    e=sp['initial']['relative_residual_bound']+.002
    for s in sp['squares']:
        assert s['lo']<=(1-e)**2/4 and s['hi']>=(1+e)**2
        e=s['relative_residual_bound']+.002

@pytest.mark.parametrize('method',METHODS)
@pytest.mark.parametrize('span',[1,8,40,64])
def test_full_public_domain(method,span):
    rng=np.random.default_rng(255)
    for i in range(32):
        s=rng.uniform(-span,span,(16,4,4)); p,d=approximate_depth(s,method)
        assert len(d)==rounds_for(method)+1
        assert np.max(np.abs(p-exact_prob(s)))<=.001
        assert np.all(p>=0)

@pytest.mark.parametrize('method',METHODS)
def test_extremes(method):
    for a,b in [(-64,64),(64,64),(-64,-64),(64,63.99),(-64,-63.99)]:
        s=np.full((16,4,4),a); s[:,:,0]=b
        p,_=approximate_depth(s,method); assert np.max(np.abs(p-exact_prob(s)))<.001

@pytest.mark.parametrize('method',METHODS)
@pytest.mark.parametrize('seed',[13,17])
def test_continuous_boundary(method,seed):
    q,k,v=inputs(seed); s,p,c=reference(q,k,v); b=DepthMock(); r={}
    y,z,carried=run_depth(b,q,k,v,method,ref,is_ciphertext=is_ct,record=r)
    n=len(schedule('packed',rounds_for(method)))
    assert b.names==schedule('packed',rounds_for(method)) and b.ingress_count==3 and b.output_counts==[2]+[1]*(n-1)
    pp,_=approximate_depth(s,method)
    np.testing.assert_allclose(y.v,pack_probs(pp),atol=2e-10,rtol=2e-9)
    np.testing.assert_allclose(y.v,pack_probs(p),atol=.001,rtol=0)
    np.testing.assert_allclose(z.v,pack_heads(c),atol=.003,rtol=.001)
    np.testing.assert_allclose(carried.v,pack_heads(v),atol=1e-14)

@pytest.mark.parametrize('method',METHODS)
def test_fixed_policy_matches_generator(method):
    a=policy(method); b=build_policy(method)
    for x,y in zip([a['exp'],a['initial']]+a['squares'],[b['exp'],b['initial']]+b['squares']):
        grid=np.linspace(x['lo'],x['hi'],257)
        np.testing.assert_allclose(evaluate(grid,x),evaluate(grid,y),rtol=1e-10,atol=1e-10)

def row(method='factor5',offset=0,worker=20,boots=8):
    r=good(); rounds=rounds_for(method); ns=schedule('packed',rounds)
    r.update(method=method,rounds=rounds,offset=offset,total_nodes=len(ns),completed_nodes=len(ns),public_polynomials=policy(method),public_probability_approximation_max_abs=.00012,shared_probability_refresh=dict(stage=f'square{rounds-1}',minimum_level=10,actual_level=11,consumer_count=4),bootstrap_calls=boots,timing=dict(worker_seconds=worker,worker_load_seconds=10),host_trial_seconds=200)
    r['nodes']=[dict(node=n,output_levels=[6,11] if i==0 else [6],bootstrap_calls=boots if n=='exp_mask' else 0) for i,n in enumerate(ns)]
    return r

@pytest.mark.parametrize('method',METHODS)
def test_admission(method): assert acceptable(row(method))

@pytest.mark.parametrize('key,value',[('intermediate_decryptions',1),('public_probability_approximation_max_abs',.002),('shared_probability_refresh',{}),('public_polynomials',{}),('container_exit',1),('bootstrap_calls',9),('rounds',6)])
def test_admission_reject(key,value):
    r=row(); assert acceptable(r); r[key]=value; assert not acceptable(r)

def test_gain_and_ratios():
    a=[row(offset=0),row(offset=1)]; ctrl=[dict(offset=i,worker_seconds=37.5) for i in (0,1)]
    assert gain(a,ctrl); assert not gain([row(worker=35),a[1]],ctrl); assert not gain([row(boots=13),a[1]],ctrl)
    native=dict(rows=[dict(offset=i,eager=dict(wall_seconds=.001,cuda_event_seconds=.0001),sdpa={}) for i in (0,1)])
    c=comparison(a[0],native,ctrl); assert c['encrypted_worker_percent_of_native_wall']==2e6 and c['bootstrap_reduction_percent']==pytest.approx(100*(1-8/13))

def test_reject_unscaled_score_bootstrap():
    r=row(); r['nodes'][0]['bootstrap_calls']=1; r['bootstrap_calls']+=1
    assert not acceptable(r)

def test_cache_audit_read_only(tmp_path):
    from cache_audit import cache_audit
    p=tmp_path/'njhe05'/'encrypted.py'; p.parent.mkdir(); p.write_text('class Backend:\n    def finish(self):\n        pass\n')
    before=p.read_bytes(); t=dict(compile_seconds=170,public_encoding_and_evalkeys_seconds=19,worker_load_seconds=109)
    a=cache_audit(tmp_path,[dict(timing=t)])
    assert a['status']=='INVENTORY_ONLY_CACHE_NOT_ENABLED' and p.read_bytes()==before
    assert a['files'][0]['functions'][0]['name']=='finish'
    assert 'key identity and parameter set for evaluation keys' in a['required_key_parts']
