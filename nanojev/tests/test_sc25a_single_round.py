import copy
import json
from types import SimpleNamespace
import pytest
from tools import nanojev_sc25a_single_round as S
from tools import nanojev_sc24d_scaled_pair_sampling as D


def first_round():
    initial,records=D.C.load_fixture();out={}
    for r in records[:6]:
        a=r['actor'];obs=copy.deepcopy(initial);obs['actor']=obs['actors'][a];obs['polity']=obs['polities'][0]
        for n in obs['systems']:
            n.update(observedAt=0,verified=n['owner']==0,blockaded=False)
            if n['owner']!=0:n.update(stock=None,population=None,fleet=None,damage=None,project=None,observedAt=None)
        def decode(k):
            kind,i,j,g,role=k.split(':');v={'k':kind}
            if int(i)>=0:v['i']=int(i)
            if int(j)>=0:v['j']=int(j)
            if g:v['g']=g
            if role:v['role']=role
            return v
        view=dict(keys=r['keys'],orders=[decode(k) for k in r['keys']]);raw=r['detail']
        def finalist(i):
            trace=[{}]+[dict.fromkeys(D.C.FIELDS,10) | {'fleet':10+i,'population':100-i} for _ in range(4)]
            return dict(index=i,paths=[dict(trace=trace,responseHypothesis=h) for h in ('a','b')])
        d=dict(scores=r['scores'],observationHash=raw['observationHash'],eligibleFinalists=raw['eligible'],securityEligible=raw['securityEligible'],finalists=[finalist(i) for i in raw['eligible']])
        out[a]=(view,d,obs)
    return out


class MockReader:
    def __init__(self,position_only=False):self.calls=0;self.position_only=position_only
    def prepare(self):self.calls+=2;return {'mock':True}
    def forward(self,q,level=0):
        self.calls+=1
        a,b=q.split('Option A: ')[1].split('. Option B: ');b=b.split('. Which option')[0]
        sign=1 if a<b else -1
        m=2+level*.3 if self.position_only else 2+sign*(.1+level*.3)
        return dict(logits=[m,0.],choiceProbabilityMass=.1,inputSHA256=D.H.digest(q),labelTokenIDs=[1,2])
    def assert_frozen(self):pass


def test_all_eligible_pairs_and_projection():
    n=0;extra=0
    for view,d,obs in first_round().values():
        cases=S.cases_for(view,d,obs);assert len(cases)==len(d['eligibleFinalists'])-1
        assert {c['yIndex'] for c in cases}==set(d['eligibleFinalists'])-{max(range(len(d['scores'])),key=d['scores'].__getitem__)}
        for c in cases:
            paths=S.forecasts(c,d);ctx=S.project(c,view,d,obs,paths);n+=1
            assert len({D.H.digest(D.scaled(ctx,w)) for w in D.W})==5
            for w in D.W:
                q=D.prompt(c,ctx,w,False);assert 'mathProbabilityX' not in q and 'mathWinner' not in q
            assert S.semantic(paths)['label']=='fleet-population-tradeoff'
            if 'offer' in c['family']:
                extra+=1;assert 'diplomacy' in ctx['fixed']
    assert n==16 and extra>=1


def test_semantic_proxy_distinguishes_tradeoff_and_nontradeoff():
    view,d,obs=first_round()[0];c=S.cases_for(view,d,obs)[0];paths=S.forecasts(c,d)
    a=S.semantic(paths);assert a['expectedPlusDirection'] in (-1,1)
    assert S.semantic({'x':paths['y'],'y':paths['x']})['expectedPlusDirection']==-a['expectedPlusDirection']
    assert S.semantic({'x':paths['x'],'y':paths['x']})['label']=='no-measured-axis-difference'
    other=copy.deepcopy(paths);other['y'][0]['hypothesis']='wrong'
    with pytest.raises(ValueError,match='HYPOTHESIS_ALIGNMENT'):S.semantic(other)


def test_no_security_frontier_escape():
    v,d,o=first_round()[0];d=dict(d,securityEligible=[])
    with pytest.raises(ValueError,match='SECURITY_DRIFT'):S.cases_for(v,d,o)


@pytest.mark.parametrize('position_only',[False,True])
def test_sampling_matches_sc24d_formula(tmp_path,position_only):
    v,d,o=first_round()[0];c=S.cases_for(v,d,o)[0];paths=S.forecasts(c,d);ctx=S.project(c,v,d,o,paths)
    (tmp_path/'contexts').mkdir();r=MockReader(position_only);s=S.Sampling(r,tmp_path);result=s.sample(c,ctx,S.semantic(paths))
    for a in D.ARMS:
        expected=sum(D.readout(c['mathProbabilityX'],x['margins'],20)[a]['signal'] for x in result['samples'])/5
        assert result['aggregate']['arms'][a]['signal']==pytest.approx(expected)
    assert result['allFiveOpposed'] is not position_only
    assert len(s.restore())==1 and r.calls==33
    assert len((tmp_path/'predictions.jsonl').read_text().splitlines())==30


def test_strict_pairwise_winner_and_tie():
    def pair(i,p):return dict(yIndex=i,aggregate={'arms':{'plus':{'probabilityY':p}}})
    assert S.choose([4,3,2],0,[pair(1,.5),pair(2,.4)],'plus')==0
    assert S.choose([4,3,2],0,[pair(1,.6),pair(2,.7)],'plus')==2
    assert S.choose([4,3,2],0,[pair(1,.7),pair(2,.7)],'plus')==1


@pytest.mark.parametrize('arm',['plus','math'])
def test_single_round_hook_and_call_accounting(tmp_path,monkeypatch,arm):
    deck=first_round();r=MockReader()
    class Game:
        def call(self,op,state,actor):assert op=='view';return deck[actor][2]
        def close(self):pass
    def planner(w,model):return deck[w.actor][:2]
    def campaign(folder,scenario,seed,turns,width,policy,*,planner,scorer):
        assert turns==1 and width==4;calls=0
        for actor in range(6):
            v,d=planner(SimpleNamespace(actor=actor,state={}),None);scores,receipt,used=scorer(d,[],actor);calls+=used
            assert receipt['appliedWinner'] in d['eligibleFinalists']
            assert max(range(len(scores)),key=scores.__getitem__)==receipt['appliedWinner']
            assert all(scores[i]==d['scores'][i] for i in range(len(scores)) if i not in d['eligibleFinalists'])
            if arm=='math':assert scores==d['scores']
        return dict(replayTransitions=19,modelCalls=calls,finalState={})
    monkeypatch.setattr(S.G,'Game',Game);monkeypatch.setattr(S.X,'planner_for',lambda arm:planner);monkeypatch.setattr(S.G,'campaign',campaign)
    report={};S.live(r,tmp_path,S.SEED,'directed',arm,report)
    assert report['status']=='ROUND_OBSERVATION_COMPLETE' and report['summary']['pairs']==16
    assert report['modelCalls']==484 and report['campaignModelCalls']==482 and len(report['restore'])==2
    assert len(report['decisions'])==6 and len(report['byRole'])==6
    assert len(json.loads((tmp_path/'pair-observations.json').read_text()))==16
