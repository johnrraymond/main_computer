import copy
import json
from types import SimpleNamespace
import pytest
from tools import nanojev_sc26a_execution_smoke as E
from tools import nanojev_sc25_game_smoke as T
from tools import nanojev_sc25_game_replay as R
from test_sc25_game_smoke import native_fixture
from test_sc25a_single_round import MockReader, first_round

S=E.S
TARGETS=dict.fromkeys(S.PHASES,33.)
SETTINGS=dict.fromkeys(E.ROLES,('plus','plus'))

def row():
    r=S.configured_row(36,20,S.DEFAULT_DIALS,'configured');r['phaseGains']=dict.fromkeys(S.PHASES,89.);return r

def test_preview_and_independent_arms(capsys):
    assert E.main(['--institution','military=off,minus'])==0
    p=json.loads(capsys.readouterr().out)
    assert p['arms']==list(E.MODES) and p['estimatedMaxCalls']==13246
    assert p['targetsPP']=={'beginning':33.,'middle':33.,'endgame':51.}
    assert p['institutionArms']['military']==['off','minus'] and p['institutionArms']['ruler']==['plus','plus']
    assert E.stage_config('strategic','military',{'military':('plus','minus')})==('plus','off')
    assert E.stage_config('execution','military',{'military':('plus','minus')})==('off','minus')
    with pytest.raises(SystemExit):E.main(['--institution','military=invalid,plus'])
    with pytest.raises(SystemExit):E.main(['--run'])

@pytest.mark.parametrize('mode',E.MODES)
def test_real_projection_for_restricted_pairs(tmp_path,mode):
    reader=MockReader();sampler=S.Sampler(reader,tmp_path)
    for v,d,o in first_round().values():
        before=copy.deepcopy(d);inc=max(range(len(d['scores'])),key=d['scores'].__getitem__)
        winner,pairs,unsupported,total,extra=E.select(dict(d,sc25View=v,sc25Observation=o),inc,'beginning',0,sampler,row(),0,mode=mode,settings=SETTINGS,targets=TARGETS)
        assert d==before and winner in d['eligibleFinalists'] and (d['securityEligible'] is None or winner in d['securityEligible'])
        assert len(pairs)==total
        for p in pairs:
            assert p['mathGap']==d['scores'][p['xIndex']]-d['scores'][p['yIndex']]
            same=E.activity(v,p['xIndex'])==E.activity(v,p['yIndex'])
            assert same==(p['expressionStage']=='execution')
        if mode=='execution':assert extra['selectedActivity']==extra['mathActivity'] and not extra['strategicChanged']
        if mode=='strategic':assert not extra['executionChanged'] and v['keys'][winner]==extra['conditionalMathKey']
    sampler.restore()
    assert reader.calls==90*sampler.pairs+4


def test_combined_reanchors_after_family_change(monkeypatch):
    # Find a fixture with an alternative family having multiple finalists; use
    # native forecast/projection for both stages, mock the chosen arm readout only.
    v,d,o=first_round()[1];d=copy.deepcopy(d)
    # Synthetic score fixture: make wait the incumbent, leaving both expand
    # alternatives and their real archived forecast/projection data intact.
    d['scores'][0]=max(d['scores'])+.001
    inc=max(range(len(d['scores'])),key=d['scores'].__getitem__);original=E.activity(v,inc)
    reps=E.family_representatives(v,d);family=next(k for k in reps if k!=original and sum(E.activity(v,j)==k for j in d['eligibleFinalists'])>1)
    anchor=reps[family];original_scores=list(d['scores'])
    class Sampler:
        def sample(self,c,ctx,phase):return {}
    def evaluate(c,channels,row,phase):
        win=c['yIndex']==anchor if c['xIndex']==inc else True
        return dict(aggregate=dict(arms={'plus':{'probabilityY':.9 if win else .1}}))
    monkeypatch.setattr(S,'evaluate',evaluate)
    w,p,_,_,e=E.select(dict(d,sc25View=v,sc25Observation=o),inc,'beginning',0,Sampler(),row(),0,mode='combined',settings=SETTINGS,targets=TARGETS)
    assert d['scores']==original_scores and e['strategicChanged'] and e['executionChanged']
    assert e['stages'][1]['anchor']==anchor and w!=anchor and E.activity(v,w)==family
    assert all(x['xIndex']==anchor for x in p if x['expressionStage']=='execution')


def test_disabled_and_zero_target_are_math():
    class Forbidden:
        def sample(self,*a):raise AssertionError('disabled stage sampled')
    v,d,o=first_round()[0];inc=max(range(len(d['scores'])),key=d['scores'].__getitem__)
    for settings,targets in ((dict.fromkeys(E.ROLES,('off','off')),TARGETS),(SETTINGS,dict.fromkeys(S.PHASES,0.))):
        w,p,u,t,e=E.select(dict(d,sc25View=v,sc25Observation=o),inc,'beginning',0,Forbidden(),row(),1,mode='combined',settings=settings,targets=targets)
        assert (w,p,u,t)==(inc,[],0,0) and e['expressionCategory']=='none'


def test_four_campaigns_and_replay(tmp_path,monkeypatch):
    initial=native_fixture(monkeypatch);reader=MockReader();runs=[]
    base=T.G.campaign(tmp_path/'math','directed',S.A.SEED,6,4,'math',planner=T.X.planner_for('relative'))
    for mode in E.MODES:
        def policy(d,inc,phase,turn,sampler,row,limit):return E.select(d,inc,phase,turn,sampler,row,limit,mode=mode,settings=SETTINGS,targets=TARGETS)
        r=T.run_arm(reader,tmp_path/mode,initial,S.A.SEED,'directed',6,row(),mode,1,decision_policy=policy)
        r['summary']=E.summarize(r,base,TARGETS);runs.append(r)
        assert len(r['decisions'])==36 and len(r['restoration'])==2
        assert r['modelCalls']==90*sum(len(d['pairs']) for d in r['decisions'])+4
    report=dict(status='SIMULATION_COMPLETE',plan=dict(turns=6,phaseByRound=[T.phase_at(i,6) for i in range(6)],targetsPP=TARGETS,seed=S.A.SEED,scenario='directed',dials=S.DEFAULT_DIALS,W=list(S.D.W),institutionArms=SETTINGS),configuredRow=row(),math=base,runs=runs,precheck=dict(status='PASS'))
    checks=E.final_check(report);assert all(checks[m]['boundary']=='PASS' for m in E.MODES)
    R.publish(tmp_path,report);html=(tmp_path/'replay.html').read_text();assert 'Conditional math choice' in html and 'expressionStage' in html and '"name":"combined"' in html
    import os,shutil
    if os.environ.get('SC26_TEST_REPLAY'):shutil.copyfile(tmp_path/'replay.html',os.environ['SC26_TEST_REPLAY'])


def test_main_zero_targets_full_orchestration(tmp_path,monkeypatch):
    native_fixture(monkeypatch);reader=MockReader();reader.identity={'fixture':True}
    monkeypatch.setattr(T.S.B.S,'law_hashes',lambda:{})
    monkeypatch.setattr(T.X.P,'source_hashes',lambda:{})
    monkeypatch.setattr(T.X,'source_hashes',lambda:{})
    monkeypatch.setattr(T.A,'load_reader',lambda args:reader)
    monkeypatch.setattr(E,'ROOT',tmp_path)
    assert E.main(['--run','--smoke-routing','--turns','3','--target-pp','0','--target-composed-endgame','0'])==0
    r=json.loads((next(tmp_path.iterdir())/'report.json').read_text())
    assert r['status']=='SIMULATION_COMPLETE' and r['precheck']['status']=='PASS' and r['calibration']['status']=='PASS'
    assert len(r['runs'])==3 and r['modelCalls']==r['precheck']['modelCalls']==reader.calls
    assert all(x['game']['overrides']==0 and x['modelCalls']==0 for x in r['runs'])
