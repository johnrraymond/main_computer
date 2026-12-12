import copy
import json
import math
from pathlib import Path
import pytest
from tools import nanojev_sc24d_scaled_pair_sampling as D
from tools import nanojev_sc24c_probability_modulation as C


def fixture_contexts():
    initial,records=C.load_fixture();cases=C.sample(initial,records);contexts={}
    for c in cases:
        r=records[c['recordIndex']];d=r['detail'];obs=copy.deepcopy(initial)
        obs['actor']=obs['actors'][c['actor']];obs['polity']=obs['polities'][obs['actor']['p']]
        obs['t']=4
        for n in obs['systems']:
            n.update(observedAt=1,verified=n['owner']==0,blockaded=False)
            if n['owner']!=0:n.update(stock=None,population=None,fleet=None,damage=None,project=None,observedAt=None)
        def decode(k):
            kind,i,j,g,role=k.split(':');out={'k':kind}
            if int(i)>=0:out['i']=int(i)
            if int(j)>=0:out['j']=int(j)
            if g:out['g']=g
            if role:out['role']=role
            return out
        view=dict(keys=r['keys'],orders=[decode(k) for k in r['keys']])
        trace=[{}]+[{k:1 for k in C.FIELDS} for _ in range(4)]
        paths=[dict(trace=trace,responseHypothesis=f'h{j}') for j in range(2)]
        calc=dict(observationHash=d['observationHash'],eligibleFinalists=d['eligible'],securityEligible=d['securityEligible'],scores=r['scores'],finalists=[dict(index=i,paths=paths) for i in d['eligible']])
        contexts[c['id']]=D.extract_context(c,r,view,calc,obs)
    return cases,contexts


def test_projection_and_scaling():
    cases,ctxs=fixture_contexts()
    for c in cases:
        ctx=ctxs[c['id']];snapshot=copy.deepcopy(ctx)
        for w in D.W:
            s=D.scaled(ctx,w)
            assert s['fixed']==ctx['fixed']
            for k,v in ctx['scalable'].items():
                expected=v['value']*w/100
                if v['upperBound'] is not None:expected=min(v['upperBound'],expected)
                assert s['currentQuantities'][k]==pytest.approx(expected,abs=1e-6)
            assert s['currentQuantities'].keys()==ctx['scalable'].keys()
        assert len({D.H.digest(D.scaled(ctx,w)) for w in D.W})==5
        assert ctx==snapshot
        assert all('observedSystems' not in ctx[k] for k in ('x','y'))
        assert set(D.SECURITY)<=set(ctx['forecastFields'])
    expand=ctxs['C001'];assert 'system.0.stock.energy' in expand['scalable']
    assert 'system.0.stock.parts' in expand['scalable'] and 'system.0.stock.food' not in expand['scalable']
    recon=ctxs['C004'];assert 'system.6.observedFleet' in recon['fixed']['unknown']
    assert 'system.6.observedFleet' not in recon['scalable']
    grant=ctxs['C090'];assert 'recipient.1.loyaltyDeficit' in grant['scalable']
    assert 'polity.unrest' in ctxs['C036']['scalable']


def test_prompt_pairing_and_no_teacher():
    cases,contexts=fixture_contexts();c=cases[0];ctx=contexts[c['id']]
    for w in D.W:
        f=D.prompt(c,ctx,w,False);r=D.prompt(c,ctx,w,True)
        common,options=f.split('Option A: ');common2,options2=r.split('Option A: ')
        assert common==common2
        a,b=options.split('. Option B: ');b=b.split('. Which option')[0]
        br,ar=options2.split('. Option B: ');ar=ar.split('. Which option')[0]
        assert a==ar and b==br
        assert str(c['xScore']) not in f and 'mathProbabilityX' not in f and 'mathWinner' not in f
        assert 'not recomputed' in f
    assert D.prompt(c,ctx,120,False)!=D.prompt(c,ctx,80,False)


class Mock:
    def __init__(self, position_only=False): self.calls=0;self.position_only=position_only
    def prepare(self): self.calls+=2;return {'mock':True}
    def forward(self,q,level=0):
        self.calls+=1
        a,b=q.split('Option A: ')[1].split('. Option B: ');b=b.split('. Which option')[0]
        # Order-invariant variation depends on current scaled observations.
        state=json.loads(q.split('not observed): ')[1].split('. Reference forecast')[0]);credit=state['currentQuantities']['institution.credits']
        sign=1 if a<b else -1
        margin=1.5+level*.3 if self.position_only else 1.5+sign*(credit/100+level*.12)
        return dict(logits=[margin,0.],choiceProbabilityMass=.1,inputSHA256=D.H.digest(q),labelTokenIDs=[1,2])
    def assert_frozen(self):pass


def test_full_mock(tmp_path):
    cases,contexts=fixture_contexts();r=D.evaluate(Mock(),cases,contexts,tmp_path,{})
    assert r['status']=='SCALED_SAMPLING_OBSERVATION_COMPLETE' and r['modelCalls']==364 and not r['qualification']
    assert r['summary']['1']['opposedRequestedSamples']==60
    assert r['summary']['1']['allFiveOpposed']==12
    assert r['summary']['1']['consistentDirectionAllFive']==12
    assert r['summary']['20']['meanAggregateSeparationPP']>r['summary']['1']['meanAggregateSeparationPP']
    assert r['summary']['1']['meanNeutralSignalRange']>0
    assert all(z['exact'] for z in r['restore'])
    raw=[json.loads(s) for s in (tmp_path/'predictions.jsonl').read_text().splitlines()]
    assert len(raw)==360 and len({(z['id'],z['W'],z['level'],z['reverse']) for z in raw})==360
    assert len((tmp_path/'probabilities.csv').read_text().splitlines())==217
    for d in r['details']:
        p=d['mathProbabilityX'];assert [s['W'] for s in d['samples']]==list(D.W)
        assert d['distinctPromptStates']==5
        for gain in map(str,D.GAINS):
            for arm in D.ARMS:
                v=d['aggregate'][gain]['arms'][arm];mean=sum(s['gains'][gain]['arms'][arm]['signal'] for s in d['samples'])/5
                assert v['signal']==pytest.approx(mean)
                assert abs(v['probabilityX']-p)<=.5+1e-12 and v['probabilityX']+v['probabilityY']==1
            assert d['aggregate'][gain]['arms']['neutral']==d['aggregate']['1']['arms']['neutral']


def test_position_only_does_not_pass(tmp_path):
    cases,contexts=fixture_contexts();r=D.evaluate(Mock(True),cases,contexts,tmp_path,{})
    assert all(z['opposedRequestedSamples']==0 and z['opposedAggregate']==0 for z in r['summary'].values())
    assert all(d['aggregate']['20']['arms']['plus']['signal']==0 for d in r['details'])


def test_gain_uses_neutral_centered_logits_and_limit():
    m=dict(neutral=.2,plus=.3,minus=.1);p=.8
    x=D.readout(p,m,20)
    assert x['neutral']==C.bounded(p,.2)
    assert x['plus']['signal']==pytest.approx(math.tanh(2.2/2))
    assert x['minus']['signal']==pytest.approx(math.tanh(-1.8/2))
    assert x['plus']['probabilityX']==1
    assert x['minus']['probabilityX']>=.3
