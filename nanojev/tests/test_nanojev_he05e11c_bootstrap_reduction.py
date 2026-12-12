from pathlib import Path
import sys
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
for p in ('njhe05e','njhe05e1','njhe05e2','njhe05e3','njhe05e4','njhe05e11c'): sys.path.insert(0,str(ROOT/'docker'/p))
from reduction_math import METHODS,RAW_METHODS,raw_spec,raw_policy,build_raw
from reduction_algebra import ReductionAlgebra,run_reduction
from speed_math import policy,evaluate,approximate_speed
from speed_algebra import FastAttention
from level_ledger import Ledger,metadata,reconcile
from attention_math import pack_heads,pack_probs,reference,schedule
from test_nanojev_he05e3_attention_ingress import BoundaryMock,ref,is_ct,inputs
from test_nanojev_he05e_continuous_block import Sym
from reduction_evidence import acceptable,gain

class Mock(ReductionAlgebra,FastAttention,BoundaryMock): pass

@pytest.mark.parametrize('method',METHODS)
@pytest.mark.parametrize('seed',[13,17,91])
def test_full_slot_equivalence(method,seed):
    q,k,v=inputs(seed); scores,p,c=reference(q,k,v); b=Mock(); record={}
    out,ctx,carried=run_reduction(b,q,k,v,method,ref,is_ciphertext=is_ct,record=record)
    approx,_=approximate_speed(scores,'coarse3')
    np.testing.assert_allclose(out.v,pack_probs(approx),atol=2e-8,rtol=2e-8)
    np.testing.assert_allclose(ctx.v,pack_heads(np.einsum('hts,shd->thd',approx,v)),atol=2e-8,rtol=2e-8)
    np.testing.assert_allclose(carried.v,pack_heads(v),atol=1e-14)
    assert b.names==schedule('packed',6) and b.ingress_count==3 and b.output_counts==[2]+[1]*17
    assert record['shared_probability_refresh']['actual_level']>=10

@pytest.mark.parametrize('i',range(8))
def test_raw_basis(i):
    s=policy('coarse3'); spec=([s['exp'],s['initial']]+s['squares'])[i]
    x=np.linspace(spec['lo'],spec['hi'],32769)
    np.testing.assert_allclose(evaluate(x,raw_spec(spec)),evaluate(x,spec),atol=2e-9,rtol=2e-9)

def test_serialized_policy_matches_build():
    s=build_raw(); r=raw_policy()
    for a,b in zip([s['exp'],s['initial']]+s['squares'],[r['exp'],r['initial']]+r['squares']):
        np.testing.assert_allclose(a['coefficients'],b['coefficients'],rtol=1e-13,atol=1e-13)

class Value:
    def __init__(self,l,s=56): self.l=l; self.s=s
    def level(self): return self.l
    def scale(self): return self.s
class Runtime:
    def __init__(self): self.r={}; self.active='initial'; self.bootstrap_calls=0; self.cache={}
    def refresh(self,x):
        if x not in self.cache: self.bootstrap_calls+=1; self.cache[x]=Value(17)
        return self.cache[x]
    def ready(self,x,need): return self.refresh(x) if x.level()<need else x
class Traced(Ledger,Runtime): pass

def test_ledger_counts_only_actual_refreshes():
    b=Traced(); x=Value(3); y=b.ready(x,6); assert b.ready(x,6) is y; assert b.ready(y,6) is y
    assert b.bootstrap_calls==1
    assert [r['bootstrap_delta'] for r in b.r['level_ledger'] if r['op']=='refresh']==[1,0]
    row=dict(**b.r,nodes=[dict(node='initial',bootstrap_calls=1,output_levels=[17])],bootstrap_calls=1)
    s=reconcile(row)['initial']; assert s['actual_bootstraps']==1 and s['cached_refreshes']==1 and s['refresh_input_levels']==[3]
    assert metadata(x)==dict(level=3,scale=56)
    row['bootstrap_calls']=2
    with pytest.raises(ValueError,match='BOOTSTRAP_LEDGER_TOTAL'): reconcile(row)

def fake(method='control',offset=0,boots=13,worker=32):
    names=schedule('packed',6); nodes=[dict(node=n,output_levels=[6,11] if i==0 else [11] if n=='square5' else [6],bootstrap_calls=boots if n=='exp_mask' else 0) for i,n in enumerate(names)]
    ledger=[]
    for n in nodes:
        ledger.append(dict(seq=len(ledger),node=n['node'],op='ready',inputs=[dict(level=6,scale=56)],output=dict(level=6,scale=56),bootstrap_delta=0))
        for _ in range(n['bootstrap_calls']): ledger.append(dict(seq=len(ledger),node=n['node'],op='refresh',inputs=[dict(level=3,scale=56)],output=dict(level=17,scale=56),bootstrap_delta=1))
    r=dict(status='PASS_NODE',container_exit=0,intermediate_decryptions=0,completed_nodes=18,total_nodes=18,kind='packed',rounds=6,method=method,offset=offset,terminal_checks_only=True,main_vregs=2048,bootstrap_vregs=2048,bootstrap_calls=boots,nodes=nodes,level_ledger=ledger,public_polynomials=policy('coarse3'),raw_policy=raw_policy() if method in RAW_METHODS else None,public_probability_approximation_max_abs=.0001,ingress=dict(stage='score0',q_ciphertext=True,k_ciphertext=True,v_ciphertext=True,v_identity_output=True,later_requester_plaintext_allowed=False),shared_probability_refresh=dict(stage='square5',minimum_level=10,actual_level=11,consumer_count=4),compiled_register_profiles=[dict(program='main_1gpus',vregs=2048),dict(program='bootstrap_32Kslots_33levels_1gpus',vregs=2048)],accuracy=dict(accepted=True,worst_token_relative_l2=.0004,min_token_cosine=.999999,**{k:dict(accepted=True) for k in ('v_identity_slot_checks','probability_slot_checks','context_slot_checks')}),peak_gpu_device_used_bytes=1,timing=dict(worker_seconds=worker,worker_load_seconds=50))
    r['ledger_summary']=reconcile(r); return r

@pytest.mark.parametrize('key,val',[('intermediate_decryptions',1),('bootstrap_calls',12),('raw_policy',{}),('ledger_summary',{}),('level_ledger',[]),('container_exit',1),('completed_nodes',17),('shared_probability_refresh',{})])
def test_gate(key,val):
    r=fake(); assert acceptable(r); r[key]=val; assert not acceptable(r)

def test_gain_requires_both_fixtures_and_fewer_boots_and_speed():
    ctrl=[fake(offset=o) for o in (0,1)]
    good=[fake('raw',o,9,25) for o in (0,1)]
    assert gain(good,ctrl); assert not gain(good[:1],ctrl)
    assert not gain([fake('raw',0,13,25),good[1]],ctrl)
    assert not gain([fake('raw',0,9,31),good[1]],ctrl)


def test_scaled_reduction_removes_one_level_without_changing_result():
    class LevelMock(Mock):
        def ready(self,x,need):
            assert x.level()>=need
            return x
        def scale(self,x,y): return Sym(x.v*y,x.l-1,x.b)
        def lift(self,x): return Sym(x.v,x.l,84)
    b=LevelMock(); x=Sym(np.random.default_rng(44).normal(size=32768),12,56)
    old=b.scale(b.stride_sum(x,16,4),1.5625)
    new=b.scaled_stride_sum(x,16,4,1.5625)
    assert old.level()==10 and new.level()==11 and new.scale()==old.scale()==56
    np.testing.assert_allclose(old.v,new.v,atol=1e-14,rtol=1e-14)

def test_ledger_cause_is_ready_and_requested_level():
    b=Traced(); b.ready(Value(3),6)
    summary=reconcile(dict(**b.r,nodes=[dict(node='initial',bootstrap_calls=1,output_levels=[17])],bootstrap_calls=1))['initial']
    assert summary['refresh_causes'][0]['parent_operation']=='ready'
    assert summary['refresh_causes'][0]['requested_level']==6
