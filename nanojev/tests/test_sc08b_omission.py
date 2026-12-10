import numpy as np
import pytest
from tools import nanojev_sc08b_omission_screen as O
from tools import nanojev_sc08b_omission_trial as T


def fixture():
    keys=['wait:','route:1','route:2','ship:3','offer:','ship:5','ship:6']
    sel={'indices':[1,2,3,4,0],'reason':{'1':'overall-utility','2':'weakest-improvable-local-runway','3':'sustained-capabilities','4':'conditional-opportunity','0':'wait-reference'}}
    # First four nominees address only runway 0. Alternative 5 addresses runway 1.
    local=np.repeat(np.array([[.1,.2],[.5,.2],[.6,.2],[.4,.2],[.1,.2],[.1,.7],[.1,.5]])[:,None,None,:],8,axis=1).reshape(7,2,4,2).tolist()
    f={k:np.array([.1,.8,.7,.5,.4,.6,.9]) for k in ('utility',*O.Q.FEATURES)}
    return keys,sel,local,f


def test_uncovered_runway_only_replaces_sustained_slot():
    keys,sel,local,f=fixture()
    assert O.nominate(keys,sel,local,f,'uncovered-runway')==[1,2,5,4,0]
    assert O.nominate(keys,sel,local,f,'aligned-sustained')==[1,2,6,4,0]
    assert O.nominate(keys,sel,local,f,'v3')==sel['indices']


def test_no_uncovered_opportunity_retains_original():
    keys,sel,local,f=fixture()
    local[5]=local[0];local[6]=local[0]
    assert O.nominate(keys,sel,local,f,'uncovered-runway')==sel['indices']


def test_conditional_sustained_nominee_protected():
    keys,sel,local,f=fixture();keys[3]='accept-trade:'
    for method in O.METHODS:assert O.nominate(keys,sel,local,f,method)==sel['indices']


def test_wait_reference_never_replaced():
    keys,sel,local,f=fixture();sel={'indices':[1,2,0],'reason':{'1':'overall-utility','2':'weakest-improvable-local-runway','0':'sustained-capabilities'}}
    for method in O.METHODS:assert O.nominate(keys,sel,local,f,method)==sel['indices']

@pytest.mark.parametrize('variant',['current','restructured'])
def test_trial_replay_and_reference_parity(variant,tmp_path):
    import time
    p=T.plan_for(variant,62027015,1,tmp_path,'uncovered-runway');w=T.World(tmp_path,p);view,d=T.infer(w)
    original=T.R.game(variant,'plan',state=w.state,actor=w.actor,capitalIDs=w.initial_capitals[0],width=4)
    n=d['nomination'];assert original['selection']==n['baseline'];assert original['short']==d['shortScores'];assert original['rootLocalRunway']==d['rootLocalRunway'];assert len(n['indices'])==len(n['baseline']['indices']);assert len(set(n['indices'])-set(n['baseline']['indices']))<=1
    w.action(view,d,'inferred',time.monotonic());assert T.World(tmp_path,p).step==1;assert T.Store(tmp_path).load(T.RUN)['verifiedSteps']==1;assert d['modelCalls']==0
