from copy import deepcopy
import pytest
from tools import sc28h_captain_preferences as C
from tools import nanojev_sc19e_bias_math as B


def candidate(i, value):
    return {'index':i,'paths':[[[0,0,0,0,0,0,value] for _ in range(4)] for _ in range(2)]}


def person(weights):
    return {'biasShard':B.shard(weights),'biasId':'test-bias','generationId':'test-person'}


def detail(scores=(0.,0.)):
    return {'scores':list(scores),'eligibleFinalists':[0,1],'securityEligible':[0,1],
            'finalists':[candidate(0,0),candidate(1,1000)]}


def test_individual_preferences_not_forced(monkeypatch):
    monkeypatch.setattr(C.S,'quantized',lambda paths,caps: paths)
    d=detail();before=deepcopy(d)
    assert C.review(d,[0],person([0,0,0,0,0,0,6]),0)['chosenIndex']==1
    assert C.review(d,[0],person([1]*7),0)['chosenIndex']==0
    assert C.review(d,[0],person([6,6,6,6,6,6,0]),0)['chosenIndex']==0
    assert C.review(detail((1.,0.)),[0],person([0,0,0,0,0,0,6]),0)['chosenIndex']==1 # eligible frontier, not institution score, limits veto
    assert d==before


def test_security_frontier_and_quota_selection(monkeypatch):
    monkeypatch.setattr(C.S,'quantized',lambda paths,caps: paths)
    d=detail();d['securityEligible']=[0]
    with pytest.raises(ValueError):C.review(d,[0],person([0,0,0,0,0,0,6]),0)
    d['eligibleFinalists']=[0]
    assert C.review(d,[0],person([0,0,0,0,0,0,6]),0)['chosenIndex']==0
    with pytest.raises(ValueError):C.review(d,[0],person([1]*7),1)


def test_profiles_are_stable_and_distinct():
    a=C.S.individual(62028417,101);b=C.S.individual(62028417,102)
    assert a==C.S.individual(62028417,101) and a['generationId']!=b['generationId']
    assert a['biasId']!=b['biasId']
