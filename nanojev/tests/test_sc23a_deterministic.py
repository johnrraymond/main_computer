from copy import deepcopy
from types import SimpleNamespace
import random
import pytest
from tools import nanojev_sc23a_deterministic as T
from tools import nanojev_sc22_probability as S
from tools import nanojev_sc19e_bias_math as M
from tools import space_captain_preferences as P

def panel(a,b):
    return {'view':{'weights':[1,2,3,4,5]},'candidates':{'0':{'forecasts':{k:[{'vector':v} for v in b] for k in ('one','responsive')}},'1':{'forecasts':{k:[{'vector':v} for v in a] for k in ('one','responsive')}}}}

@pytest.mark.parametrize('seed',range(20))
def test_condensed_probability_design(seed):
    rng=random.Random(seed);d=panel([[rng.randrange(101) for _ in range(5)] for _ in range(2)],[[rng.randrange(101) for _ in range(5)] for _ in range(2)])
    assert len(T.qualify_design(d,1))==43

@pytest.mark.parametrize('seed',range(20))
def test_condensed_preference(seed):
    rng=random.Random(seed);a=M.random_option(rng);b=M.random_option(rng);w=[rng.randrange(7) for _ in range(7)];op={'contrast':list(M.contrast(a,b))};assert T.mock('preference',op,T.profile(weights=w))==float(M.difference(a,b,M.shard(w)))
    assert T.mock('preference',{'contrast':[-v for v in op['contrast']]},T.profile(weights=w))==-T.mock('preference',op,T.profile(weights=w))

@pytest.mark.parametrize('head',T.HEADS)
def test_invalid_head_values(head):
    for v in (float('nan'),float('inf'),None,True,999999):
        with pytest.raises(ValueError):T.checked(head,v)

def test_opposite_context():
    a=panel([[100,0,0,0,0]]*2,[[0,100,100,100,100]]*2);b=panel([[0,100,100,100,100]]*2,[[100,0,0,0,0]]*2)
    shim=T.profile([1,0,0,0,0]);neutral=T.profile()
    for d,direction in ((a,1),(b,-1)):
        op=T.operands(d,1,'component_probability');assert direction*(T.mock('component_probability',op,shim)-T.mock('component_probability',op,neutral))>0
    # Independent deterministic personality: output changes with context, not constant bias.
    assert T.mock('component_probability',T.operands(a,1,'component_probability'),shim)+T.mock('component_probability',T.operands(b,1,'component_probability'),shim)==pytest.approx(1)

def fixture(monkeypatch):
    # Native trace quantization boundary is tested separately in real campaigns.
    monkeypatch.setattr(P,'quantized',lambda paths,caps:paths)
    a=[[80]*5,[20]*5];b=[[50]*5]*2
    data=panel(a,b);data['candidates']['2']={'forecasts':{k:[{'vector':v} for v in a[::-1]] for k in ('one','responsive')}}
    data['view'].update(initial={'capitals':1,'territory':6},horizon=4)
    for c in data['candidates'].values():
        for f in c['forecasts']['responsive']:f['metrics']={'minCapitals':1,'minTerritory':6}
    vals=[[[100]*7 for _ in range(4)] for _ in range(2)];v2=[[[200]*7 for _ in range(4)] for _ in range(2)]
    comp={k:[.5,.5] for k in ('utility','geometric','bottleneck','trajectory','minimax')};comp['utility']=[.5,.51]
    return dict(scores=[-2.,.5,.5075],eligibleFinalists=[1,2],securityEligible=[1,2],trialComposition={'eligible':[1,2],'components':comp,'control':False},sc22=data,finalists=[{'index':0,'paths':vals},{'index':1,'paths':v2},{'index':2,'paths':vals}])

@pytest.mark.parametrize('active',[(),*[(h,) for h in T.HEADS],T.HEADS])
def test_neutral_parity_and_receipt(active,monkeypatch):
    d=fixture(monkeypatch);score,r=T.score(d,[0],active=active,audit=True);old,oracle,_=S.evaluate(d,'probability-math');assert score==old;assert r['winner']==oracle['winner']==1;assert r['mockCalls']==2*len(active)
    assert score[0]==d['scores'][0]

def test_head_has_real_authority_and_invalid_refused(monkeypatch):
    d=fixture(monkeypatch);values=iter([0.,1.]);seen=[]
    def reader(h,op,shim):
        seen.append((h,op,shim));return next(values)
    score,r=T.score(d,[0],active=('component_probability',),engine=reader);assert r['winner']==2;assert score==d['scores'];assert len(seen)==2
    assert all('exact' not in op and 'index' not in op for _,op,_ in seen)
    with pytest.raises(ValueError,match='HEAD_RANGE'):T.score(d,[0],active=('component_probability',),engine=lambda *_:1.2)
    d['securityEligible']=[2]
    with pytest.raises(ValueError,match='SECURITY'):T.score(d,[0])

def test_profile_isolation(monkeypatch):
    d=fixture(monkeypatch);old=deepcopy(d);T.score(d,[0],T.PROFILES['security'],audit=True);assert d==old
    assert T.profile()==T.NEUTRAL
    with pytest.raises(ValueError):T.profile([2]*5)

@pytest.mark.parametrize('head',['geometric_capability','faculty_trajectory'])
def test_stable_neutral_uniform_and_shim_reversal(head):
    from tools import nanojev_sc23a_stable_base as V
    a=V.contract(head,[[.9,.1,.5,.5,.5,.5,.5]]*8)
    b=V.contract(head,[[.1,.9,.5,.5,.5,.5,.5]]*8)
    neutral=(1,)*7; positive=(3,1,1,1,1,1,1)
    assert V.mock(head,a,neutral)==pytest.approx(V.mock(head,b,neutral))
    assert V.mock(head,a,positive)>V.mock(head,a,neutral)
    assert V.mock(head,b,positive)<V.mock(head,b,neutral)
    with pytest.raises(ValueError): V.mock(head,a,(0,)*7)
