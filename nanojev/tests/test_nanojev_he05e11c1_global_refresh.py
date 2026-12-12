from pathlib import Path
import sys,copy
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
for name in ('njhe05e','njhe05e1','njhe05e2','njhe05e3','njhe05e4','njhe05e11c','njhe05e11c1'):
    sys.path.insert(0,str(ROOT/'docker'/name))
from planner import STAGES,control_path,simulate,build,compare_trace,schedule_id,Model,Value
from global_algebra import GlobalAlgebra
from reduction_algebra import ReductionAlgebra,run_reduction
from speed_math import approximate_speed
from speed_algebra import FastAttention
from attention_math import reference,pack_probs,pack_heads,schedule
from test_nanojev_he05e3_attention_ingress import BoundaryMock,ref,is_ct,inputs
from test_nanojev_he05e11c_bootstrap_reduction import fake
from level_ledger import reconcile
from schedule_evidence import acceptable,gain

@pytest.fixture(scope='module')
def plan(): return build()

# Compact metadata fixtures extracted from E11C live report; these are not
# cryptographic qualification data, only regression targets for the planner.
@pytest.mark.parametrize('start,fused,early,expected',[
    (5,False,False,[(4,3),(1,6),(1,6),(1,6),(1,6),(1,6),(1,3),(3,11)]),
    (5,True,False,[(4,3),(1,7),(2,8),(4,14),(1,8),(4,14),(2,8),(7,14)]),
    (6,True,False,[(4,4),(2,8),(4,14),(1,8),(4,14),(1,8),(5,14),(4,17)]),
    (6,True,True,[(1,7),(3,4),(1,4),(1,4),(1,4),(1,4),(2,11),(4,17)])])
def test_model_calibrated(start,fused,early,expected):
    l=start; actual=[]
    for n in STAGES:
        row=simulate(n,l,{'fused':fused and n!='exp_mask','sites':['entry'] if early and n=='exp_mask' else []}); l=row['output_level']; actual.append((row['bootstraps'],l))
    assert actual==expected

def test_identity_not_equal_levels():
    b=Model('initial',{}); a=Value(3); c=Value(3)
    assert b.ready(a,6) is b.ready(a,4)
    assert b.ready(c,6) is not b.ready(a,6) and b.boots==2

def test_search_minimum_and_continuity(plan):
    assert plan['transitions']==4008 and len(plan['candidates'])==2
    assert sum(r['bootstraps'] for r in plan['control'])==13
    for p in plan['candidates'].values():
        rows=p['stages']; assert p['predicted_bootstraps']==10 and p['sha256']==schedule_id(rows)
        assert rows[0]['input_level']==5 and rows[-1]['output_level']>=10
        for a,b in zip(rows,rows[1:]): assert a['output_level']==b['input_level']
        for row in rows: assert row==simulate(row['node'],row['input_level'],row['choice'])

class Mock(GlobalAlgebra,ReductionAlgebra,FastAttention,BoundaryMock):
    def begin(self,name):
        super().begin(name); self.active=name; self.choice=self.path.get(name,{}).get('choice',{})

@pytest.mark.parametrize('candidate',['global_0','global_1'])
@pytest.mark.parametrize('seed',[13,17,91])
def test_full_slot_equivalence(plan,candidate,seed):
    q,k,v=inputs(seed); scores,p,c=reference(q,k,v); b=Mock(); b.path={x['node']:x for x in plan['candidates'][candidate]['stages']}; r={}
    out,ctx,carried=run_reduction(b,q,k,v,'control',ref,is_ciphertext=is_ct,record=r)
    approx,_=approximate_speed(scores,'coarse3')
    np.testing.assert_allclose(out.v,pack_probs(approx),atol=2e-8,rtol=2e-8)
    np.testing.assert_allclose(ctx.v,pack_heads(np.einsum('hts,shd->thd',approx,v)),atol=2e-8,rtol=2e-8)
    np.testing.assert_allclose(carried.v,pack_heads(v),atol=1e-14)
    assert b.names==schedule('packed',6) and b.ingress_count==3

def candidate_row(plan,offset=0):
    p=plan['candidates']['global_0']; r=fake(offset=offset,worker=25); r.update(method='global_0',global_schedule=copy.deepcopy(p),schedule_checked_stages=list(STAGES),bootstrap_calls=10)
    by={x['node']:x for x in p['stages']}; ledger=[]
    for n in r['nodes']:
        name=n['node']; x=by.get(name); n['bootstrap_calls']=x['bootstraps'] if x else 0
        if x: n['output_levels']=[x['output_level']]
        elif name=='pack_scores': n['output_levels']=[5]
        ledger.append(dict(seq=len(ledger),node=name,op='ready',inputs=[dict(level=6,scale=56)],output=dict(level=6,scale=56),bootstrap_delta=0))
        for _ in range(n['bootstrap_calls']): ledger.append(dict(seq=len(ledger),node=name,op='refresh',inputs=[dict(level=3,scale=56)],output=dict(level=17,scale=56),bootstrap_delta=1))
    r['shared_probability_refresh']['actual_level']=p['stages'][-1]['output_level']; r['level_ledger']=ledger; r['ledger_summary']=reconcile(r); return r

def test_admit_and_speed_gate(plan):
    rows=[candidate_row(plan,o) for o in (0,1)]; assert all(acceptable(r) for r in rows); controls=[fake(offset=o) for o in (0,1)]; assert gain(rows,controls); assert not gain(rows[:1],controls)
    rows[0]['timing']['worker_seconds']=30; assert not gain(rows,controls)

@pytest.mark.parametrize('field,value',[('intermediate_decryptions',1),('bootstrap_calls',13),('schedule_checked_stages',[]),('ledger_summary',{}),('container_exit',1),('completed_nodes',17)])
def test_reject_invalid(plan,field,value):
    r=candidate_row(plan); r[field]=value; assert not acceptable(r)

def test_reject_tampered_schedule(plan):
    r=candidate_row(plan); r['global_schedule']['stages'][0]['output_level']+=1; assert not acceptable(r)

def test_reject_wrong_ingress_level(plan):
    r=candidate_row(plan); next(n for n in r['nodes'] if n['node']=='pack_scores')['output_levels']=[6]; assert not compare_trace(r['global_schedule']['stages'],r)
