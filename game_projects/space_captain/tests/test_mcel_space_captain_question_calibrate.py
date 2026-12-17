from collections import Counter, defaultdict
from game_projects.space_captain.tools import mcel_space_captain_question_calibrate as q
from game_projects.space_captain.tools import mcel_space_captain_semantic_mine as m
from test_mcel_space_captain_semantic_mine import fixture


def sample(kind, family, **features):
    return dict(kind=kind,family=family,identity=['captain',None,kind],features=dict(noveltyBits=0,agencyLogAlternatives=1,persistenceClocks=0,observedChange=0,forecastSurvivalGain=None,**{})|features)


def test_competition_dwell_and_disappearance():
    a=sample('travel','exploration',noveltyBits=1); b=sample('survey','discovery',noveltyBits=3)
    prior=dict(family='exploration',since=0)
    assert q.choose([a,b],'novelty',0,0,prior)['family']=='discovery'
    assert q.choose([a,b],'novelty',1,0,prior)['family']=='exploration'
    assert q.choose([b],'novelty',2,0,prior)['family']=='discovery'
    assert q.choose([],'stable',2,0,prior)['family'] is None


def test_unknown_forecast_not_zero_and_stable_fallback():
    a=sample('travel','exploration'); b=sample('ship','logistics',forecastSurvivalGain=-4)
    r=q.choose([a,b],'forecast-survival',0,1,dict(family='exploration',since=0))
    assert r['strength']=={'exploration':None,'logistics':-4}
    assert r['family']=='logistics'
    assert q.choose([a],'forecast-survival',0,1,dict(family=None,since=0))['reason']=='unknown_scores_stable_fallback'


def test_no_additive_advantage_for_duplicate_family():
    rows=[sample('a','one',noveltyBits=2),sample('b','one',noveltyBits=2),sample('c','two',noveltyBits=3)]
    assert q.choose(rows,'novelty',0,1,dict(family=None,since=0))['family']=='two'


def test_features_ignore_historical_choice_and_future():
    question=dict(kind='travel',family='exploration',question='Where?',role='captain',alternatives=[{'kind':'travel','target':1}])
    def history():return dict(active=defaultdict(dict),openings=defaultdict(Counter))
    frame=dict(frame=0,clock=0,polity=0,delta=None,decision={'selected':'secret'})
    a=q.features(frame,None,[question],history()); frame['decision']={'selected':'changed'}
    assert a==q.features(frame,None,[question],history())


def test_reconciliation_never_claims_absence_or_qualification(tmp_path):
    (tmp_path/'a.js').write_text('const x = "travel";\n')
    req=dict(repositoryAnchors=[dict(anchors={'surface':dict(path='a.js',sha256='old')})],requirements=[dict(id='capability:captain/travel',type='capability',name='captain/travel',seeds=[1],evidenceEdges=[],anchorCandidates=['surface']),dict(id='capability:captain/refuel',type='capability',name='captain/refuel',seeds=[1],evidenceEdges=[],anchorCandidates=['surface'])])
    r=q.reconcile(req,tmp_path,dict(nodes=[],edges=[])); assert r['anchors']['surface']['status']=='PRESENT_CAPTURE_DRIFT'; assert r['requirements'][0]['matches'][0]['examples'][0]['line']==1; assert r['requirements'][1]['status']=='NO_MATCH_IN_INSPECTED_ANCHORS'; assert all(x['qualification']=='UNQUALIFIED' for x in r['requirements'])


def test_end_to_end_actual_j3_schema(tmp_path):
    root=tmp_path/'capture'; root.mkdir(); meta=fixture(root/'campaign'); meta.update(folder='campaign',journalDigest='fixture')
    m.save(root/'report.json',dict(schema='sc29j2.semantic-calibration.v1',status='CALIBRATION_CAPTURE_COMPLETE',runs=[meta])); m.save(root/'repository-anchors.json',{})
    mined=tmp_path/'mined'; m.main(['--source',str(root),'--output',str(mined)])
    out=tmp_path/'j4'; q.main(['--source',str(mined),'--output',str(out)])
    r=m.read(out/'report.json'); assert r['status']=='QUESTION_COMPETITION_EXPERIMENT_COMPLETE'; assert r['arms']==21 and r['distinctSeeds']==[7] and not r['learnedPriority']; data=m.read(out/'comparison.json')[0]
    assert all(x['counts']['recordedNonWaitRepresentable']==1 for x in data['policies'])
    assert all(x['pacing']['every-receipt']['stops']==4 for x in data['policies'])
    assert all(x['questionService']['episodes']>=2 for x in data['policies'])
