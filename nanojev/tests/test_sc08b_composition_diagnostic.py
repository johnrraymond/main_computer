import numpy as np
import pytest
from tools import nanojev_sc08b_composition_diagnostic as Q
from tools import nanojev_sc08b_composition_trial as C


def test_existing_features_ragged_scenarios():
    a=np.full((2,4,7),.4); b=np.full((4,4,7),.8)
    f=Q.component_scores([a,b],[.5,.6])
    for k in Q.FEATURES:assert np.allclose(f[k],[.4,.8])
    assert np.allclose(f['utility'],[.5,.6])


def test_fixed_composition_exact():
    f={k:np.array([.4,.8]) for k in Q.FEATURES};f['utility']=np.array([.6,.5])
    assert np.allclose(Q.compositions(f)['utility+all-four-raw-25'],[.55,.575])
    assert len(Q.compositions(f))==60


def test_excluded_order_cannot_win():
    d={'shortScores':[.2,2.,.3]};trial={'eligible':[0,2],'values':[.4,.5]}
    # Historical short scores can never exceed ~1. This synthetic vector
    # reaches the margin; the actual scoring still keeps it below winner.
    assert np.argmax(C.selection(d,trial))==2


def test_missing_suffix_separate():
    a={'capitalPopulation':30,'capitalHeld':1,'territory':4};b={**a,'capitalPopulation':31}
    rows=[{'x':{'recorded':0,'alternative':1},'actualIndex':0,'candidates':[{'next':a,'final':a},{'next':b,'final':None}]}]
    x=Q.aggregate(rows,'x')['alternative'];assert x['next']['capitalImproved']==1 and x['final']['comparable']==0

@pytest.mark.parametrize('variant',['current','restructured'])
def test_trial_first_order_and_resume(variant,tmp_path):
    import time
    plan=C.plan_for(variant,62027015,1,tmp_path,False,4);w=C.World(tmp_path,plan)
    view,d=C.infer(w);w.action(view,d,'inferred',time.monotonic())
    assert d['modelCalls']==0 and max(range(len(view['keys'])),key=d['scores'].__getitem__) in d['eligibleFinalists']
    assert C.World(tmp_path,plan).step==1
    assert C.Store(tmp_path).load(C.RUN)['verifiedSteps']==1
