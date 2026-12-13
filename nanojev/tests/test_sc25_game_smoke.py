import json
from types import SimpleNamespace
import pytest
from tools import nanojev_sc25_game_smoke as T
from tools import nanojev_sc25_game_replay as R
from test_sc25a_single_round import MockReader, first_round

S=T.S


def test_phase_routing_and_preview(capsys):
    assert [T.phase_at(i,6) for i in range(6)]==['beginning']*2+['middle']*2+['endgame']*2
    assert [T.phase_at(i,5) for i in range(5)]==['beginning','beginning','middle','middle','endgame']
    assert T.main(['--turns','6','--target-composed-endgame','51'])==0
    p=json.loads(capsys.readouterr().out);assert p['targetsPP']=={'beginning':33.,'middle':33.,'endgame':51.}
    assert p['estimatedMaxCalls']==6762 and p['precheckGain']==20
    assert not p['qualification'] and not p['productionAdmitted']
    with pytest.raises(SystemExit):T.main(['--run'])


def test_case_coverage_and_budget():
    for v,d,o in first_round().values():
        all_cases,unsupported,count=T.supported_cases(v,d,o,0)
        one,_,_=T.supported_cases(v,d,o,1)
        assert len(all_cases)==count and len(one)==min(count,1)
        assert len(all_cases)+unsupported==len(S.A.cases_for(v,d,o))
        assert one==all_cases[:1]
        assert [c['yScore'] for c in all_cases]==sorted([c['yScore'] for c in all_cases],reverse=True)


def native_fixture(monkeypatch):
    deck=first_round();initial={'fixture':True};totals=[dict(id=i,**dict.fromkeys(S.METRICS,1)) for i in range(3)]
    class Game:
        def call(self,op,state,actor):return deck[actor][2]
        def close(self):pass
    def planner(w,model):return deck[w.actor][:2]
    def campaign(folder,scenario,seed,turns,width,policy,*,planner,scorer=None,on_commit=None,on_timing=None,before_action=None):
        folder.mkdir();(folder/'initial.json').write_text(json.dumps(initial));calls=0;records=[];ticks=[];overrides=0
        for t in range(turns):
            for actor in [(i+t)%18 for i in range(18)]:
                if before_action:before_action(actor,t)
                extra=None;key='opponent';math_key=None
                if actor<6:
                    v,d=planner(SimpleNamespace(actor=actor,state=initial),None);inc=max(range(len(d['scores'])),key=d['scores'].__getitem__);math_key=v['keys'][inc];key=math_key
                    if scorer:
                        scores,extra,used=scorer(d,[],actor);calls+=used
                        winner=max(range(len(scores)),key=scores.__getitem__)
                        assert extra['appliedWinner']==winner
                        assert winner in d['eligibleFinalists']
                        assert d['securityEligible'] is None or winner in d['securityEligible']
                        assert all(scores[i]==d['scores'][i] for i in range(len(scores)) if i not in d['eligibleFinalists'])
                        key=v['keys'][winner];overrides+=winner!=inc
                records.append(dict(kind='action',actor=actor,key=key,capitalHeld=True,detail=dict(experimental=extra,mathWinner=math_key)))
                if on_commit:on_commit(initial,records[-1],len(records),actor if actor<6 else 0)
            tick=dict(totals=totals,stateHash=f'hash-{t}',invariants=True);ticks.append(tick);records.append(dict(kind='tick',capitalHeld=True,summary=tick))
            if on_commit:on_commit(initial,records[-1],len(records),0)
        (folder/'records.jsonl').write_text('\n'.join(json.dumps(r) for r in records),encoding='utf-8')
        return dict(status='COMPLETE',replayTransitions=19*turns,modelCalls=calls,turns=turns,ticks=ticks,final=totals[0],finalRivals=totals[1:],overrides=overrides,continuousCapital=True,capitalLossCheckpoints=0)
    monkeypatch.setattr(T.G,'Game',Game);monkeypatch.setattr(T.X,'planner_for',lambda arm:planner);monkeypatch.setattr(T.G,'campaign',campaign)
    return initial


def test_six_round_native_hook_and_replay(tmp_path,monkeypatch):
    initial=native_fixture(monkeypatch);reader=MockReader();row=S.configured_row(36,20,S.DEFAULT_DIALS,'configured');row['phaseGains']={'beginning':85.,'middle':11.,'endgame':35.}
    base=T.G.campaign(tmp_path/'math','directed',S.A.SEED,6,4,'math',planner=T.X.planner_for('relative'))
    targets={'beginning':33.,'middle':33.,'endgame':51.}
    runs=[]
    for arm in ('plus','minus'):
        r=T.run_arm(reader,tmp_path/arm,initial,S.A.SEED,'directed',6,row,arm,1)
        assert len(r['decisions'])==36 and r['game']['replayTransitions']==114
        pairs=[p for d in r['decisions'] for p in d['pairs']]
        assert 0<len(pairs)<=36 and r['modelCalls']==90*len(pairs)+4
        assert len({p['id'] for p in pairs})==len(pairs)
        assert all(d['appliedWinner']==d['winners'][arm] for d in r['decisions'])
        assert all(p['gain']==row['phaseGains'][d['phase']] for d in r['decisions'] for p in d['pairs'])
        r['summary']=T.summarize(r,base,targets);assert all(v['decisions']==12 for v in r['summary']['phases'].values());runs.append(r)
    report=dict(status='SIMULATION_COMPLETE',plan=dict(turns=6,phaseByRound=[T.phase_at(i,6) for i in range(6)],targetsPP=targets,seed=S.A.SEED,scenario='directed',dials=S.DEFAULT_DIALS,W=list(S.D.W)),configuredRow=row,math=base,runs=runs,precheck=dict(status='PASS'))
    data=R.payload(tmp_path,report);assert len(data['math']['actions'])==114 and len(data['runs'])==2
    assert len(data['runs'][0]['actions'])==114
    R.publish(tmp_path,report);html=(tmp_path/'replay.html').read_text();assert '__DATA__' not in html and 'Calibrated campaign replay' in html
    # Optional test export for local browser validation.
    import os, shutil
    if os.environ.get('SC25_TEST_REPLAY'):shutil.copyfile(tmp_path/'replay.html',os.environ['SC25_TEST_REPLAY'])


def test_precheck_and_calibration_fail_closed(tmp_path,monkeypatch):
    initial=native_fixture(monkeypatch)
    monkeypatch.setattr(T.S.B.S,'law_hashes',lambda:{})
    monkeypatch.setattr(T.X.P,'source_hashes',lambda:{})
    monkeypatch.setattr(T.X,'source_hashes',lambda:{})
    reader=MockReader();reader.identity={'fixture':True}
    monkeypatch.setattr(T.A,'load_reader',lambda args:reader)
    monkeypatch.setattr(T.S,'native_run',lambda *a,**kw:dict(modelCalls=0,game=dict(final={})))
    def forbidden(*args,**kw):raise AssertionError('configured game ran despite failed gate')
    monkeypatch.setattr(T,'run_arm',forbidden)
    args=SimpleNamespace(scenario='directed',seed=S.A.SEED,turns=6,arms=['plus'],pairs_per_decision=1,calibration_tolerance_pp=2)
    plan=dict(dials=S.DEFAULT_DIALS,targetsPP=dict.fromkeys(S.PHASES,33))
    monkeypatch.setattr(T.S,'precheck_pass',lambda *a:False);monkeypatch.setattr(T.Q,'calibrate',forbidden)
    root=tmp_path/'precheck-fail';root.mkdir();assert T.execute(args,root,plan)==1
    r=json.loads((root/'report.json').read_text());assert r['error'].endswith('PRECHECK_FAILED') and not r['runs'] and 'math' not in r
    monkeypatch.setattr(T.S,'precheck_pass',lambda *a:True);monkeypatch.setattr(T.Q,'calibrate',lambda *a,**kw:dict(status='FAIL'))
    root=tmp_path/'calibration-fail';root.mkdir();assert T.execute(args,root,plan)==1
    r=json.loads((root/'report.json').read_text());assert r['error'].endswith('CALIBRATION_TARGET_UNVERIFIED') and not r['runs'] and 'math' not in r


def test_complete_orchestration_with_real_calibration_and_sampler(tmp_path,monkeypatch):
    native_fixture(monkeypatch)
    monkeypatch.setattr(T.S.B.S,'law_hashes',lambda:{})
    monkeypatch.setattr(T.X.P,'source_hashes',lambda:{})
    monkeypatch.setattr(T.X,'source_hashes',lambda:{})
    reader=MockReader();reader.identity={'fixture':True}
    monkeypatch.setattr(T.A,'load_reader',lambda args:reader)
    monkeypatch.setattr(T,'ROOT',tmp_path)
    assert T.main(['--run','--smoke-routing','--turns','3','--arms','plus','--target-pp','0'])==0
    root=next(tmp_path.iterdir());r=json.loads((root/'report.json').read_text())
    assert r['status']=='SIMULATION_COMPLETE' and r['precheck']['status']=='PASS' and r['calibration']['status']=='PASS'
    assert r['configuredRow']['phaseGains']==dict.fromkeys(S.PHASES,0.)
    assert r['modelCalls']==r['precheck']['modelCalls']+r['runs'][0]['modelCalls']==reader.calls
    assert (root/'replay.html').is_file()
    assert all(p['observedPP']==0 for p in r['runs'][0]['summary']['phases'].values())
