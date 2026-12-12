import json
from types import SimpleNamespace
import pytest
from tools import nanojev_sc25b_temporal_smoke as S
from tools import nanojev_sc25b_replay as R
from test_sc25a_single_round import MockReader, first_round


def test_l32_resolution_v_and_gain_cross():
    m=S.validate_design(S.design())
    assert all({k:r[k] for k in S.FACTORS[:-1]}=={k:q[k] for k in S.FACTORS[:-1]} for r,q in zip(m[:16],m[16:]))
    assert m[15]['gain']==33 and m[31]['gain']==89
    assert all(m[15][k] for k in S.FACTORS[:-1])
    assert all(m[31][k] for k in S.FACTORS[:-1])
    for i,phase in enumerate(S.PHASES):
        assert S.phase_for(i)==phase
        row=dict.fromkeys(S.FACTORS,False)|{phase:True}
        assert S.active(row,phase)==['phase']
        assert all(not S.active(row,p) for p in S.PHASES if p!=phase)


def test_integration_and_routing():
    assert S.integral([0,1,2,3,4])==2
    assert S.integral([0,0,1,0,0])==.25
    channels={c:{w:dict(neutral=.03,plus=.03+(i+1)*.01,minus=.03-(i+1)*.01) for w in S.D.W} for i,c in enumerate(S.CHANNELS)}
    case=dict(mathProbabilityX=.5,xIndex=3,yIndex=7)
    row=dict.fromkeys(S.FACTORS,False)|{'id':1,'gain':33}
    none=S.evaluate(case,channels,row,'beginning');assert none['aggregate']['separationPP']==0 and none['active']==[]
    low=S.evaluate(case,channels,row|{'short':True},'beginning');high=S.evaluate(case,channels,row|{'short':True,'gain':89},'beginning')
    assert low['integral']['plus']==pytest.approx(.02)
    assert high['aggregate']['separationPP']>low['aggregate']['separationPP']>low['nativeSeparationPP']>0
    combined=S.evaluate(case,channels,row|{'beginning':True,'long':True},'beginning')
    assert combined['integral']['plus']==pytest.approx(.02)
    assert combined['allFiveOpposed']
    assert R.bracket_readouts(case,combined)[2]['separationPP']==pytest.approx(combined['aggregate']['separationPP'])


def test_prompt_and_raw_receipts(tmp_path):
    v,d,o=first_round()[0];case=S.A.cases_for(v,d,o)[0];ctx=S.A.project(case,v,d,o,S.A.forecasts(case,d));ps=S.prompts(case,ctx,'beginning')
    assert all(len(x)==10 and len(set(x.values()))==10 for x in ps.values())
    assert len({q for v in ps.values() for q in v.values()})==30
    assert all('mathProbabilityX' not in q for v in ps.values() for q in v.values())
    reader=MockReader();sampler=S.Sampler(reader,tmp_path);channels=sampler.sample(case,ctx,'beginning');assert reader.calls==92
    assert len((tmp_path/'predictions.jsonl').read_text().splitlines())==90
    assert len(sampler.restore())==1 and reader.calls==93
    assert all(len(v)==5 for v in channels.values())
    assert len([S.evaluate(case,channels,r,'beginning') for r in S.design()])==32


def test_native_hooks_three_phases_and_replay_companion(tmp_path,monkeypatch):
    deck=first_round();reader=MockReader();matrix=S.design();initial={}
    class Game:
        def call(self,op,state,actor):return deck[actor][2]
        def close(self):pass
    def planner(w,model):return deck[w.actor][:2]
    # Explicitly mocked native boundary; real SC19E asserts native replay.
    totals=[dict(id=i,**dict.fromkeys(S.METRICS,1)) for i in range(3)]
    ticks=[dict(totals=totals,stateHash=f'hash-{t}') for t in range(3)]
    def campaign(folder,scenario,seed,turns,width,policy,*,planner,scorer):
        folder.mkdir();calls=0;records=[]
        for t in range(3):
            for actor in [(i+t)%18 for i in range(18)]:
                extra=None;key='opponent';math_key=None
                if actor<6:
                    v,d=planner(SimpleNamespace(actor=actor,state=initial),None);scores,extra,used=scorer(d,[],actor);calls+=used
                    assert extra['appliedWinner'] in d['eligibleFinalists']
                    assert all(scores[i]==d['scores'][i] for i in range(len(scores)) if i not in d['eligibleFinalists'])
                    key=v['keys'][extra['appliedWinner']];math_key=v['keys'][extra['incumbent']]
                records.append(dict(kind='action',actor=actor,key=key,capitalHeld=True,detail=dict(experimental=extra,mathWinner=math_key)))
            records.append(dict(kind='tick',capitalHeld=True,summary=ticks[t]))
        (folder/'records.jsonl').write_text('\n'.join(json.dumps(r) for r in records))
        return dict(replayTransitions=57,modelCalls=calls,turns=3,ticks=ticks,final=totals[0],finalRivals=totals[1:])
    monkeypatch.setattr(S.G,'Game',Game);monkeypatch.setattr(S.X,'planner_for',lambda arm:planner);monkeypatch.setattr(S.G,'campaign',campaign)
    result=S.native_run(reader,tmp_path/'row-16',S.A.SEED,'directed',matrix[15],matrix,initial)
    assert reader.calls==274 and result['game']['modelCalls']==272
    assert [d['phase'] for d in result['decisions'] if d['sampled']]==list(S.PHASES)
    assert all(len(d['configurations'])==32 for d in result['decisions'] if d['sampled'])
    assert len(result['decisions'])==18
    assert len(R.read_actions(tmp_path/'row-16/game/records.jsonl'))==57
    (tmp_path/'math').mkdir();(tmp_path/'math/records.jsonl').write_bytes((tmp_path/'row-16/game/records.jsonl').read_bytes())
    result.update(name='row-16',replay='row-16/game/records.jsonl',outcomeDeltas=S.outcome_deltas(result['game'],result['game']))
    report=dict(status='MOCK',plan=dict(design=matrix,phaseRouting='fixture',horizonRouting='fixture'),math=result['game'],runs=[result])
    html=R.publish(tmp_path,report);doc=html.read_text();data=json.loads(doc.split('<script id="evidence" type="application/json">')[1].split('</script>')[0])
    assert len(data['runs'][0]['decisions'])==3 and len(data['runs'][0]['actions'])==57
    assert len(data['runs'][0]['decisions'][0]['configurations'][0]['brackets'])==4
    assert '__DATA__' not in doc


def test_factorial_recovers_known_effects():
    m=S.design();v={r['id']:10+3*(1 if r['beginning'] else -1)+2*(1 if r['gain']==89 else -1)*(1 if r['short'] else -1) for r in m}
    effects=S.factorial_effects(m,v)
    assert effects['beginning']==6 and effects['short*gain']==4
    assert all(abs(v)<1e-12 for k,v in effects.items() if k not in ('beginning','short*gain'))
    with pytest.raises(ValueError,match='INCOMPLETE_FACTORIAL'):S.factorial_effects(m,{1:1})


def test_double_everything_is_raw_displacement_not_normalized_away():
    channels={c:{w:dict(neutral=.1,plus=.1+(i+1)*.01,minus=.1-(i+1)*.01) for w in S.D.W} for i,c in enumerate(S.CHANNELS)}
    case=dict(mathProbabilityX=.5,xIndex=0,yIndex=1)
    rows=S.extra_rows(S.DEFAULT_DIALS,20.)
    for regular,double in ((S.design()[15],rows[0]),(S.design()[31],rows[1])):
        for phase in S.PHASES:
            a=S.evaluate(case,channels,regular,phase);b=S.evaluate(case,channels,double,phase)
            assert b['gain']==a['gain']
            assert b['integral']['plus']==pytest.approx(2*a['integral']['plus'])
            assert b['integral']['minus']==pytest.approx(2*a['integral']['minus'])
            assert set(b['weights'].values())=={2.}
    assert rows[2]['gain']==rows[3]['gain']==20.
    with pytest.raises(ValueError,match='INVALID_DIAL_STRENGTH'):S.extra_rows(S.DEFAULT_DIALS|{'short':float('nan')},20)
    with pytest.raises(ValueError,match='INVALID_GAIN'):S.extra_rows(S.DEFAULT_DIALS,-1)


def test_configurable_defaults_and_precheck_plan(capsys):
    assert S.main([])==0
    plan=json.loads(capsys.readouterr().out)
    assert plan['settings']==dict(dials=S.DEFAULT_DIALS,gain=20.,precheckGain=20)
    assert plan['liveRows']==[35,None,16,32,33,34]
    assert plan['expectedCalls']==1644
    assert S.main(['--start-game','--beginning','.5','--middle','0','--long','1.25','--gain','89','--double-everything'])==0
    plan=json.loads(capsys.readouterr().out)
    assert plan['liveRows']==[35,36] and plan['expectedCalls']==548
    assert plan['settings']['dials']==dict(beginning=1.,middle=0.,endgame=2.,short=2.,long=2.5)
    precheck,game=plan['supplemental'][-2:]
    assert precheck['gain']==20 and game['gain']==89
    assert all(precheck[k]==game[k] for k in S.FACTORS[:5])


@pytest.mark.parametrize('valid,target',[(True,None),(False,None),(True,33),(True,100)])
def test_precheck_gates_configured_game(tmp_path,monkeypatch,valid,target):
    seen=[];reader=SimpleNamespace(calls=0,identity={'mock':True})
    totals=dict.fromkeys(S.METRICS,1)
    base=dict(status='COMPLETE',modelCalls=0,replayTransitions=57,turns=3,continuousCapital=True,capitalLossCheckpoints=0,ticks=[dict(totals=[totals]*3,invariants=True)]*3,final=totals)
    def campaign(root,*args,**kwargs):
        root.mkdir();(root/'initial.json').write_text('{}');return base
    def run(reader,root,seed,scenario,row,matrix,initial,**kwargs):
        seen.append((row['id'],row['gain']));reader.calls+=274
        game=base if valid else base|{'continuousCapital':False,'capitalLossCheckpoints':1}
        delta=.00001 if target==100 else .02
        channels={c:{w:dict(neutral=0.,plus=delta,minus=-delta) for w in S.D.W} for c in S.CHANNELS}
        ds=[dict(sampled=True,phase=phase,case=dict(id=phase,mathProbabilityX=.5,xIndex=0,yIndex=1),channels=channels) for phase in S.PHASES]
        return dict(row=row,game=game,restoration=[dict(maxLogitDelta=0.)]*2,modelCalls=274,decisions=ds)
    monkeypatch.setattr(S,'ROOT',tmp_path);monkeypatch.setattr(S.B.S,'law_hashes',lambda:{});monkeypatch.setattr(S.X.P,'source_hashes',lambda:{});monkeypatch.setattr(S.X,'source_hashes',lambda:{});monkeypatch.setattr(S.X,'planner_for',lambda *a:None);monkeypatch.setattr(S.G,'campaign',campaign);monkeypatch.setattr(S.A,'load_reader',lambda a:reader);monkeypatch.setattr(S,'native_run',run);monkeypatch.setattr(R,'publish',lambda *args:None)
    result=S.main(['--run','--smoke-routing','--start-game','--gain','89']+(['--target-pp',str(target)] if target is not None else []))
    report=json.loads(next(tmp_path.glob('*/report.json')).read_text())
    admitted=valid and target!=100
    assert seen==([(35,20),(36,89)] if admitted else [(35,20)])
    assert result==(0 if admitted else 1)
    assert report['precheck']['status']==('PASS' if valid else 'FAIL')
    assert report['modelCalls']==(548 if admitted else 274)
    if target==33:
        assert report['inverseCalibration']['status']=='PASS'
        assert set(report['configuredCalibrationRow']['phaseGains'])==set(S.PHASES)
        assert report['calibrationObserved']['status']=='PASS'
    if target==100:
        assert report['inverseCalibration']['status']=='FAIL'
        assert 'CALIBRATION_TARGET_UNVERIFIED' in report['error']
