import math
import pytest
from tools import nanojev_sc25b_temporal_smoke as S
from tools import nanojev_sc25b_calibration as Q


def fixture(delta=.02):
    return dict(decisions=[dict(sampled=True,phase=p,case=dict(id=p,mathProbabilityX=.5,xIndex=0,yIndex=1),channels={c:{w:dict(neutral=0.,plus=delta*(i+1),minus=-delta*(i+1)) for w in S.D.W} for i,c in enumerate(S.CHANNELS)}) for p in S.PHASES])


def test_exact_quadratic_and_inverse():
    f=Q.quadratic_fit([(0.,0.),(10.,19.),(20.,36.)])
    assert Q.predict(f,15)==pytest.approx(27.75)
    assert Q.roots(f,27.75)==pytest.approx([15.])
    assert Q.roots(f,90)==[]


def test_calibration_saturation_and_unreachable():
    c=Q.curve(lambda x: 50*math.tanh(x/25),[0,33,51,90],.5)
    t={r['targetPP']:r for r in c['targets']}
    assert t[0]['status']=='PASS'
    assert t[33]['status']=='PASS' and abs(t[33]['observedPP']-33)<=.5
    assert t[90]['status']=='UNREACHED_IN_SWEEP'
    assert t[51]['status']!='PASS'
    assert all(r['gain'] is None or 0<=r['gain']<=Q.TRAIN[-1] for r in t.values())


def test_individual_and_combined_calibration_and_replay_drift():
    run=fixture(); settings=S.DEFAULT_DIALS
    q=Q.calibrate(run,settings,{'short':33.,'long':51.})
    assert q['status']=='PASS' and q['channelGains']['short']!=q['channelGains']['long']
    assert len(q['curves'])==8 and q['contextCount']==3
    row=S.configured_row(36,20.,settings,'game')|{'channelGains':q['channelGains']}
    d=run['decisions'][0];r=S.evaluate(d['case'],d['channels'],row,'beginning')
    assert r['channelGains']['short']==q['channelGains']['short']
    assert Q.observed(run,q,row)['status']=='PASS'
    assert Q.observed(fixture(.00001),q,row)['status']=='DRIFT'
    joint=Q.calibrate(run,settings,composed={p:33. for p in S.PHASES})
    assert joint['status']=='PASS' and len(joint['phaseGains'])==3
    row=S.configured_row(36,20.,settings,'game')|{'phaseGains':joint['phaseGains']}
    assert Q.observed(run,joint,row)['status']=='PASS'
    assert all(abs(r['separationPP']-33.)<=2 for r in Q.observed(run,joint,row)['composed'])


def test_unavailable_explicit_target_blocks():
    q=Q.calibrate(fixture(0.),S.DEFAULT_DIALS,{'short':51.})
    assert q['status']=='FAIL' and q['channelGains']=={}
    assert Q.calibrate(fixture(0.),S.DEFAULT_DIALS)['status']=='PASS'


def test_calibration_cli_plan(capsys):
    import json
    assert S.main(['--start-game','--target-pp','33','--target-composed-endgame','51'])==0
    p=json.loads(capsys.readouterr().out)
    assert p['inverseCalibration']['composedTargets']==dict(beginning=33,middle=33,endgame=51)
    assert p['expectedCalls']==548 and p['settings']['precheckGain']==20
    with pytest.raises(SystemExit):S.main(['--start-game','--target-pp','33','--target-long','51'])
