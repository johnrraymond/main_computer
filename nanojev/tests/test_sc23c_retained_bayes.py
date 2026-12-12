import math
from types import SimpleNamespace
import pytest
from tools import nanojev_sc23c_retained_bayes as C

@pytest.mark.parametrize('a,b',[(0,0),(0,7),(7,0),(3,4),(12.6,7.2),(19.8,14.4),(100,101)])
def test_exact_native_share(a,b):
    op=C.operands(a,b)
    if a+b==0:assert op is None
    else:
        assert set(op)=={'prior','l_true','l_false'} and op['prior']==.5
        assert all(0<=v<=1 for v in op.values())
        assert C.mock(op)==pytest.approx(a/(a+b),abs=1e-12)

def test_lattice_and_scale():
    assert C.operands(6,12)==C.operands(3,6)
    for a,b in [(-1,2),(float('nan'),1),(.11,2)]:
        with pytest.raises(ValueError):C.operands(a,b)

def path(a,b):
    return [dict(own=[a,6,6],rivals=[[b,6,6],[b,5,5]]) for a,b in zip(a,b)]

def position():
    p0=[path([5,5,5,5,5],[5,5,5,5,5])]*2
    p1=[path([5,6,7,8,9],[5,5,5,5,5])]*2
    rel={0:C.relative(p0,C.mock),1:C.relative(p1,C.mock)}
    # Choose a small native margin for a genuine replacement witness.
    base=[.5,.5+.4*rel[1],-.5]
    d=dict(scores=base,eligibleFinalists=[0,1],securityEligible=[0,1],plannerExperiment={'relative':rel})
    data=dict(rows=[dict(index=0,paths=p0),dict(index=1,paths=p1)])
    return d,data

def test_actual_operator_authority_and_neutral_parity():
    d,data=position();scores,rec=C.selection(d,data,C.mock,True);assert scores==d['scores'] and rec['winner']==1
    scores,rec=C.selection(d,data,lambda x:1-C.mock(x));assert rec['winner']==0 and scores[2]==d['scores'][2]
    with pytest.raises(ValueError,match='INVALID_POSTERIOR'):C.selection(d,data,lambda x:2.)

def test_gate_rejects_invalid_constant_and_reverse():
    d,data=position();p=dict(base=d['scores'],eligible=d['eligibleFinalists'],securityEligible=d['securityEligible'],relative=d['plannerExperiment']['relative'],data=data,winner=1,actor=2,turn=0)
    assert C.gates([p],C.mock)['passGate']
    for fn in [lambda x:None,lambda x:.5,lambda x:1-C.mock(x)]:assert not C.gates([p],fn)['passGate']
    assert not C.gates([],C.mock)['passGate']

def test_existing_head_route_not_new_head():
    p=C.D.read(C.D.POLICY);r=C.D.route(C.FAMILY,shadow=True,policy=p)
    assert r['method']=='baseline' and r['head']=='wide' and r['status']=='SHADOW_ONLY'
    assert p['families'][C.FAMILY]['methods']['baseline']['within_5pct_mean']==1

def test_sealed_backend_receipt_and_control():
    from tools import nanojev_sc23c_live as L
    report=C.D.read(L.FIXTURE);summary=C.D.read(L.FIXTURE.parent.parent/'summary.json')
    assert C.D.sha(L.FIXTURE)==summary['mockReportSHA256'] and C.sources()==summary['sources'] and C.C.B.S.law_hashes()==summary['law']
    assert report['replayTransitions']==38 and report['counts']=={'positions':6,'operatorCalls':1260,'overrides':0}
    assert len(C.deck(report['positions']))==152
    assert all(z['capitalLossCheckpoints']==0 and z['positions']==2 for z in report['byCivilization'].values())
    assert C.gates(report['positions'],C.mock)['passGate']
    assert not C.gates(report['positions'],lambda op:.5)['passGate']
    assert not C.gates(report['positions'],lambda op:1-C.mock(op))['passGate']

def test_native_prompt_precision():
    from tools.nanojev_sc23c_live import check_prompt
    p='A hidden condition is present with prior probability 0.455. A signal is observed with probability 0.695 when that condition is present, and probability 0.095 when it is absent. Given that the signal occurred, what is the posterior probability that the condition is present?'
    check_prompt(p,dict(prior=.455,l_true=.695,l_false=.095))
    with pytest.raises(ValueError,match='NATIVE_PROMPT_PRECISION'):check_prompt(p,dict(prior=.455,l_true=.695,l_false=.096))
