import copy,json,math
import pytest
from tools import nanojev_sc24c_probability_modulation as P


def deck():return P.sample(*P.load_fixture())

def test_archive_and_stratification():
    initial,records=P.load_fixture();cases=P.sample(initial,records)
    assert len(cases)==12 and len({c['recordIndex'] for c in cases})==12
    assert [c['cohort'] for c in cases]==['tie']*4+['moderate']*4+['strong']*4
    for c in cases:
        r=records[c['recordIndex']];e=r['detail']['eligible'];safe=r['detail']['securityEligible']
        assert c['xIndex'] in e and c['yIndex'] in e
        assert safe is None or set(e)<=set(safe)
        assert c['x']==r['key'];assert c['xScore']==r['scores'][c['xIndex']]
        assert c['yScore']==max(r['scores'][i] for i in e if i!=c['xIndex'])
        assert c['mathProbabilityX']==pytest.approx(1/(1+math.exp(-c['mathGap']/.001)))


def test_fixture_drift(tmp_path):
    for f in P.SHA:(tmp_path/f).write_bytes((P.FIXTURE/f).read_bytes())
    (tmp_path/'initial.json').write_bytes(b'{}')
    with pytest.raises(ValueError,match='ARCHIVE_FIXTURE_DRIFT'):P.load_fixture(tmp_path)


def test_math_and_bounded_modulation():
    assert P.bounded(.7,0)['probabilityX']==.7
    assert P.bounded(.7,1000)['probabilityX']==1
    assert P.bounded(1,-1000)['probabilityX']==.5
    for p in (0,.5,.7,1):
        for m in (-1000,-1,0,1,1000):
            a=P.bounded(p,m);b=P.bounded(1-p,-m)
            assert a['probabilityX']==pytest.approx(b['probabilityY'])
            assert abs(a['appliedShift'])<=.5+1e-12 and abs(a['requestedShift'])<=.5
            assert a['probabilityX']+a['probabilityY']==1


def context(c):return dict(x=dict(order={'k':'wait','id':c['id']+'X'},meaning='X_SENTINEL'),y=dict(order={'k':'wait','id':c['id']+'Y'},meaning='Y_SENTINEL'))


def test_prompt_order_and_no_teacher():
    c=deck()[0];ctx=context(c);f=P.prompt(c,ctx,False);r=P.prompt(c,ctx,True)
    assert f.index('X_SENTINEL')<f.index('Y_SENTINEL') and r.index('X_SENTINEL')>r.index('Y_SENTINEL')
    assert str(c['xScore']) not in f and 'mathProbabilityX' not in f and 'mathWinner' not in f
    assert 'no arithmetic is requested' in f


def test_context_requires_exact_archived_math():
    _,rs=P.load_fixture();c=deck()[0];r=rs[c['recordIndex']];d=r['detail']
    v={'keys':r['keys'],'orders':[{'k':'relief','i':0} for k in r['keys']]}
    trace=[{}]+[{k:1 for k in P.FIELDS} for j in range(4)]
    paths=[dict(trace=trace,responseHypothesis=f'h{j}') for j in range(2)]
    obs={'systems':[{'id':0,'kind':'mine'}]}
    calc=dict(observationHash=d['observationHash'],eligibleFinalists=d['eligible'],securityEligible=d['securityEligible'],scores=r['scores'],finalists=[dict(index=i,paths=paths) for i in d['eligible']])
    out=P.extract_context(c,r,v,calc,obs);assert len(out['x']['forecast'])==2
    assert len(out['x']['forecast'][0]['checkpoints'])==4
    bad=copy.deepcopy(calc);bad['scores'][c['xIndex']]+=1
    with pytest.raises(ValueError,match='FORECAST_SCORE_DRIFT'):P.extract_context(c,r,v,bad,obs)
    bad=copy.deepcopy(calc);bad['eligibleFinalists']=[]
    with pytest.raises(ValueError,match='FORECAST_ELIGIBILITY_DRIFT'):P.extract_context(c,r,v,bad,obs)


class Mock:
    def __init__(self,mode='directional'):self.calls=0;self.mode=mode
    def prepare(self):self.calls+=2;return {'mock':True}
    def forward(self,q,level=0):
        self.calls+=1;sign=1 if q.index('X_SENTINEL')<q.index('Y_SENTINEL') else -1
        # Add positional intercept which cancels only after order orientation.
        raw=(.2+level*.4)*sign+.8 if self.mode=='directional' else .8+level*.5
        return dict(logits=[raw,0.],choiceProbabilityMass=.002,inputSHA256=P.H.digest(q),labelTokenIDs=[1,2])
    def assert_frozen(self):pass


def test_full_mock_observation(tmp_path):
    cases=deck();r=P.evaluate(Mock(),cases,{c['id']:context(c) for c in cases},tmp_path,{})
    assert r['status']=='MODULATION_OBSERVATION_COMPLETE' and r['modelCalls']==76
    assert r['qualification'] is False and r['summary']['all']['opposedRequested']==12
    assert all(z['exact'] for z in r['restore'])
    assert r['summary']['all']['choiceMassBelowOnePercent']==72
    assert len((tmp_path/'predictions.jsonl').read_text().splitlines())==72
    assert len((tmp_path/'probabilities.csv').read_text().splitlines())==13
    for c in r['details']:
        assert c['arms']['neutral']['marginX']==pytest.approx(.2)
        assert c['arms']['plus']['marginX']==pytest.approx(.6)
        assert c['arms']['minus']['marginX']==pytest.approx(-.2)
        assert c['arms']['neutral']['labelIntercept']==pytest.approx(.8)
    assert r['summary']['strong']['opposedApplied']<4 # clipping is reported, not treated as failed inference


def test_position_only_not_directional(tmp_path):
    cases=deck();r=P.evaluate(Mock('position'),cases,{c['id']:context(c) for c in cases},tmp_path,{})
    assert r['summary']['all']['opposedRequested']==0
    assert all(c['arms'][a]['signal']==0 for c in r['details'] for a in ('neutral','plus','minus'))
