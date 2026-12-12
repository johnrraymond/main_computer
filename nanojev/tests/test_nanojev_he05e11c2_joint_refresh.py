from pathlib import Path
import sys, copy
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
for name in ('njhe05e','njhe05e1','njhe05e2','njhe05e3','njhe05e4','njhe05e11c','njhe05e11c1','njhe05e11c2'):
    sys.path.insert(0,str(ROOT/'docker'/name))
from joint_planner import build,simulate,STAGES,schedule_id
from joint_math import joint_policy,approximate
from joint_algebra import JointAlgebra
from joint_run import run_joint
from joint_evidence import acceptable,gain,baseline_rows
from reduction_algebra import ReductionAlgebra
from speed_algebra import FastAttention
from speed_math import evaluate,policy
from attention_math import reference,pack_probs,pack_heads,schedule
from test_nanojev_he05e3_attention_ingress import BoundaryMock,ref,is_ct,inputs
from test_nanojev_he05e11c_bootstrap_reduction import fake
from test_nanojev_he05e11c1_global_refresh import candidate_row
from planner import build as old_build
from level_ledger import reconcile

@pytest.fixture(scope='module')
def plan(): return build()

def test_original_and_reduced_minima(plan):
    assert plan['original_minimum_bootstraps']==10 and plan['minimum_bootstraps']==9
    assert plan['transitions']==47346 and len(plan['candidates'])==3
    for c in plan['candidates'].values():
        rows=c['stages']; assert c['predicted_bootstraps']==9==sum(r['bootstraps'] for r in rows)
        assert c['sha256']==schedule_id(rows) and rows[0]['input_level']==5 and rows[-1]['output_level']>=10
        assert all(a['output_level']==b['input_level'] for a,b in zip(rows,rows[1:]))
        assert all(r==simulate(r['node'],r['input_level'],r['choice']) for r in rows)

def test_only_final_reciprocal_changed():
    p=copy.deepcopy(joint_policy()); s=p['squares'][-1]; assert s['degree']==7
    x=np.linspace(s['lo'],s['hi'],32769)
    assert np.max(np.abs(1-x*evaluate(x,s)))<=s['relative_residual_bound']+1e-12<.001
    p['squares'][-1]=policy('coarse3')['squares'][-1]
    assert p==policy('coarse3')

class Mock(JointAlgebra,ReductionAlgebra,FastAttention,BoundaryMock):
    def begin(self,name):
        super().begin(name); self.active=name; self.choice=self.path.get(name,{}).get('choice',{})

@pytest.mark.parametrize('candidate',['global_joint_0','global_joint_1','global_joint_2'])
@pytest.mark.parametrize('seed',[13,17,91])
def test_full_slots(plan,candidate,seed):
    q,k,v=inputs(seed); scores,p,c=reference(q,k,v); b=Mock(); b.path={x['node']:x for x in plan['candidates'][candidate]['stages']}; r={}
    out,ctx,carried=run_joint(b,q,k,v,ref,is_ciphertext=is_ct,record=r)
    approx,_=approximate(scores)
    np.testing.assert_allclose(out.v,pack_probs(approx),atol=2e-8,rtol=2e-8)
    np.testing.assert_allclose(ctx.v,pack_heads(np.einsum('hts,shd->thd',approx,v)),atol=2e-8,rtol=2e-8)
    np.testing.assert_allclose(carried.v,pack_heads(v),atol=1e-14)
    assert np.max(np.abs(approx-p))<.001
    assert b.names==schedule('packed',6) and b.ingress_count==3

def row(plan,offset=0):
    p=plan['candidates']['global_joint_0']; r=fake(offset=offset,worker=20); r.update(method='global_joint_0',global_schedule=copy.deepcopy(p),schedule_checked_stages=list(STAGES),bootstrap_calls=9,public_polynomials=joint_policy())
    by={x['node']:x for x in p['stages']}; ledger=[]
    for n in r['nodes']:
        x=by.get(n['node']); n['bootstrap_calls']=x['bootstraps'] if x else 0
        if x: n['output_levels']=[x['output_level']]
        elif n['node']=='pack_scores': n['output_levels']=[5]
        ledger.append(dict(seq=len(ledger),node=n['node'],op='ready',inputs=[dict(level=6,scale=56)],output=dict(level=6,scale=56),bootstrap_delta=0))
        for _ in range(n['bootstrap_calls']): ledger.append(dict(seq=len(ledger),node=n['node'],op='refresh',inputs=[dict(level=3,scale=56)],output=dict(level=17,scale=56),bootstrap_delta=1))
    r['shared_probability_refresh']['actual_level']=p['stages'][-1]['output_level']; r['level_ledger']=ledger; r['ledger_summary']=reconcile(r); return r

def test_gain_vs_qualified_10(plan):
    rows=[row(plan,o) for o in (0,1)]; base=[candidate_row(old_build(),o) for o in (0,1)]
    assert all(acceptable(x) for x in rows) and gain(rows,base)
    rows[0]['timing']['worker_seconds']=24; assert not gain(rows,base)

@pytest.mark.parametrize('field,value',[('bootstrap_calls',10),('intermediate_decryptions',1),('schedule_checked_stages',[]),('ledger_summary',{}),('public_polynomials',{}),('public_probability_approximation_max_abs',.002)])
def test_reject(plan,field,value):
    r=row(plan); r[field]=value; assert not acceptable(r)

def test_prior_coverage():
    p=old_build(); rows=[]
    for o in (0,1):
        for rep in (1,2):
            r=candidate_row(p,o); r.update(repeat=rep,case=f'c{o}_{rep}'); rows.append(r)
    report=dict(schema='nanojev.he05e11c1.global_refresh.v1',status='PASS_GLOBAL_REFRESH_SCHEDULE',confirmed_max_bootstraps=10,selected_candidate={'method':'global_0'},trials=rows,symbolic_search=p,confirmation_cases=['c0_2','c1_2'])
    assert len(baseline_rows(report))==4
    report['trials'].pop();
    with pytest.raises(ValueError,match='C1_BASELINE_COVERAGE'): baseline_rows(report)

def test_public_domain_stress():
    from attention_math import exact_prob
    rng=np.random.default_rng(123)
    for _ in range(500):
        scores=rng.uniform(-64,64,(16,4,4))
        p,_=approximate(scores)
        assert np.max(np.abs(p-exact_prob(scores)))<.001
