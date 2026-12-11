from fractions import Fraction as Q
from types import SimpleNamespace
import pytest
from tools import space_captain_preferences as S
from tools import nanojev_sc19e_bias_math as M
from tools import nanojev_space_captain_planner as P

def test_residual_identity_exchange_and_neutrality():
    a=M.constant([100,800,300,400,500,600,400]);b=M.constant([100,400,300,400,500,600,800])
    assert S.preference(a,b,M.shard([1]*7))==S.preference(a,b,M.shard([0]*7))==0
    for k in range(1,6):
        w=M.shard([1,1+k,1,1,1,1,1]);z=M.shard([1,1,1,1,1,1,1+k])
        assert S.preference(a,b,w)==Q(400*k,42000)
        assert S.preference(a,b,w)==-S.preference(a,b,z)==-S.preference(b,a,w)
    with pytest.raises(ValueError):S.preference(a,b,M.shard([7]*7))

def test_individual_identity_is_deterministic_and_separate():
    x=S.individual(2,0);y=S.individual(2,1)
    assert x==S.individual(2,0) and x['affixId']!=y['affixId'] and x['biasId']!=y['biasId']
    assert len(x['words'])==88

def test_native_adapter_and_bounded_insertion():
    B=P.B;s=B.game('current','start',seed=62027166)['state'];caps={p:[n['id'] for n in s['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(3)}
    _,d=P.infer(SimpleNamespace(variant='current',state=s,actor=0,initial_capitals=caps,spec=P.plan_for(62027166,1,B.S.BASE,4)['spec']),None)
    assert S.score(d,caps[0],S.NEUTRAL)[0]==d['scores']
    values,r=S.score(d,caps[0],S.individual(2,0)['biasShard'])
    assert len(r['rows'])==len(d['eligibleFinalists'])
    for row in r['rows']:
        i=row['index'];offset=Q(row['offset'])
        assert abs(offset)<=S.MAX_OFFSET and values[i]==d['scores'][i]+float(offset)
        assert Q(row['rawDifference'])==M.difference(row['forecast'],r['referenceForecast'],r['bias'])
    assert all(values[i]==v for i,v in enumerate(d['scores']) if i not in d['eligibleFinalists'])
    assert max(range(len(values)),key=values.__getitem__) in d['eligibleFinalists']
