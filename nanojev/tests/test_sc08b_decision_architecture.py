import itertools
import json
import numpy as np
import pytest
from tools import nanojev_sc08b_decision_architecture as D

K=[D.WAIT,'route:1:2:food:','route:2:3:energy:','ship:1:2:food:']

def test_screen_size():
    assert len(list(itertools.product(*D.AXES)))==1296
    assert len(list(itertools.product(*D.GATE_AXES)))==192

@pytest.mark.parametrize('mod',D.AXES[1])
def test_half_prior(mod):
    p=D.distribution(K,np.zeros(4),[],('half',mod,'mean','none','recorded','sample'))
    assert np.allclose(p,[.5,.125,.125,.25])

@pytest.mark.parametrize('mod',D.AXES[1])
def test_independent_gates(mod):
    p=D.independent_gates(K,np.zeros(4),[],(.5,mod,'mean','none','recorded'))
    assert np.allclose(p,[.25,.1875,.1875,.375])
    # Identical added alternatives must not change probability of acting in a family.
    q=D.independent_gates(K+['route:2:3:food:'],np.zeros(5),[],(.5,mod,'mean','none','recorded'))
    assert np.allclose([p[0],sum(p[1:3]),p[3]],[q[0],sum(q[[1,2,4]]),q[3]])

def test_modulation_direction():
    cfg=(.5,'exponential','max','none','recorded')
    a=D.independent_gates(K,[.5,.5,.5,.5],[],cfg)
    b=D.independent_gates(K,[.5,1.,1.,.5],[],cfg)
    assert sum(b[1:3])>sum(a[1:3]) and b[0]<a[0]

def test_all_distributions_are_normalized_and_legal():
    for c in itertools.product(*D.AXES):
        p=D.distribution(K,[.3,.7,.1,.9],['route','wait'],c)
        assert len(p)==len(K) and np.isclose(sum(p),1) and np.min(p)>=0
    for c in itertools.product(*D.GATE_AXES):
        p=D.independent_gates(K,[.3,.7,.1,.9],['route','wait'],c)
        assert len(p)==len(K) and np.isclose(sum(p),1) and np.min(p)>=0

def test_forced_wait():
    assert D.distribution([D.WAIT],[0],[],('half','linear','max','none','recorded','mode')).tolist()==[1]
    assert D.independent_gates([D.WAIT],[0],[],(.5,'linear','max','none','recorded')).tolist()==[1]

def test_rank_ties():
    assert np.allclose(D.ranks([5,5,8]),[1/3,1/3,5/6])

def test_forecast_is_input_only():
    prompt='Objective weights for progress, security, welfare, economy, legitimacy: [1,1,1,1,1]. Two matched forecast hypotheses, first with probability 0.65 and second with probability 0.35. Candidate forecasts: '+json.dumps([{'vector':[10]*5},{'vector':[30]*5}])+'. Wait forecasts: []'
    d={'legalKeys':K[:2],'prompts':[[0,'matched_scalar',prompt],[1,'matched_scalar',prompt],[0,'pairwise','ignored']]}
    u,b=D.forecast(d)
    assert np.allclose(u,[17,17]) and np.allclose(b,[10,10])
    d['prompts'].pop(1)
    with pytest.raises(ValueError,match='Incomplete'):D.forecast(d)

def test_suffix_missing_is_not_a_zero_outcome():
    a={k:0. for k in D.METRICS}; b=dict(a,capitalPopulation=2.)
    c={'selected':0,'keys':K[:2],'outcomes':[{'round':a,'final':a},{'round':b,'final':None}]}
    D.prepare(c); r=D.evaluate([c],[np.array([.5,.5])])
    assert r['round']['comparableMass']==1 and r['round']['conditionalMeanDelta']['capitalPopulation']==1
    assert r['final']['comparableMass']==.5 and r['final']['conditionalMeanDelta']['capitalPopulation']==0
