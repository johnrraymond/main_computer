from copy import deepcopy
import numpy as np
import pytest
from tools import nanojev_sc22_probability as S


def data():
    def c(x,y):
        return {'forecasts':{'one':[{'vector':v} for v in x], 'responsive':[{'vector':v,'metrics':{'minCapitals':1,'minTerritory':6}} for v in y]}}
    wait=[[50]*5]*2
    return {'view':{'weights':[1]*5,'horizon':4,'initial':{'capitals':1,'territory':6}},'candidates':{'0':c(wait,wait),'1':c([[80]*5,[20]*5],[[80]*5,[20]*5]),'2':c([[20]*5,[80]*5],[[20]*5,[80]*5])}}


def decision():
    # Same native scores on two alternatives, except a small utility preference.
    # An explicit security exclusion has a lower numeric score.
    f={k:[.5,.5] for k in ('utility','geometric','bottleneck','trajectory','minimax')};f['utility']=[.5,.51]
    return dict(scores=[-2.,.5,.5075],eligibleFinalists=[1,2],securityEligible=[1,2],trialComposition={'eligible':[1,2],'components':f,'control':False},sc22=data())


@pytest.mark.parametrize('mode',S.MODES)
def test_exact_reference_and_symmetry(mode):
    d=data();assert S.formulation(d,0,mode)[1]==pytest.approx(.5)
    assert S.formulation(d,1,mode)[1]==pytest.approx(.65)
    assert S.formulation(d,2,mode)[1]==pytest.approx(.35)
    assert S.formulation(d,1,mode)[1]+S.formulation(d,2,mode)[1]==pytest.approx(1.)


@pytest.mark.parametrize('seed',range(10))
def test_independent_oracle_random(seed):
    rng=np.random.default_rng(seed);d=data();d['view']['weights']=rng.integers(1,20,5).tolist()
    for c in d['candidates'].values():
        for rows in c['forecasts'].values():
            for r in rows:r['vector']=rng.integers(0,101,5).tolist()
    for i in range(3):
        for mode in S.MODES:
            p,v=S.formulation(d,i,mode);assert 0<=v<=1 and 'Return only' in p


def test_probability_composition_real_replacement_and_security():
    d=decision();scores,rec,calls=S.evaluate(d,'probability-math');assert calls==0 and rec['winner']==1 and rec['incumbent']==2
    assert rec['exactValues']==pytest.approx([.51875,.48875]);assert scores[0]==d['scores'][0]
    def reader(kind,mode,prompt):return {'raw':0. if '80,80,80,80,80' in prompt else 1.}
    # Explicitly force both readouts to disagree with oracle on the two candidates.
    vals=iter([0.,1.]);scores,e,calls=S.evaluate(d,'component-ridge',lambda *args:{'raw':next(vals)})
    assert calls==2 and e['winner']==2 and e['exactWinner']==1
    assert e['rows'][0]['used']['component_probability']==0 and e['rows'][0]['used']['trajectory']==pytest.approx(.65)
    assert scores[0]==d['scores'][0]
    vals=iter([0.,1.,1.,0.]);_,e,calls=S.evaluate(d,'both-ridge',lambda *args:{'raw':next(vals)})
    assert calls==4 and all(len(r['readouts'])==2 for r in e['rows'])


def test_invalid_range_is_explicit_fallback():
    d=decision();scores,e,calls=S.evaluate(d,'component-geometric',lambda *args:{'raw':1.1})
    assert e['fallback'] and e['winner']==e['incumbent']==2 and scores==d['scores'] and calls==2
    with pytest.raises(ValueError,match='NONFINITE'):S.evaluate(d,'component-ridge',lambda *args:{'raw':float('nan')})


def test_retained_relative_and_no_silent_comp_drift():
    d=decision();d['plannerExperiment']={'relative':{1:.1}};d['scores'][1]+=.04
    _,e,_=S.evaluate(d,'probability-math');assert e['exactValues'][0]==pytest.approx(.55875)
    d['scores'][1]+=.001
    with pytest.raises(ValueError,match='COMPOSITION_DRIFT'):S.evaluate(d,'probability-math')
    d=decision();d['securityEligible']=[2]
    with pytest.raises(ValueError,match='SECURITY'):S.evaluate(d,'probability-math')


def test_no_generic_wide_fallback(tmp_path):
    with pytest.raises(SystemExit):S.main(['--root',str(tmp_path/'r'),'--arms','math','probability-math','component-ridge'])
    assert not (tmp_path/'r').exists()
