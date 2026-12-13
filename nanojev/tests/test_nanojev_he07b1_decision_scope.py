import copy
import json
import math
import statistics
import sys
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'docker/njhe07b1')]
import decision_contract as D
# Avoid the ambiguous host.py module name in other HE test suites.
import importlib.util
spec=importlib.util.spec_from_file_location('njhe07b1_host',ROOT/'docker/njhe07b1/host.py')
B=importlib.util.module_from_spec(spec);spec.loader.exec_module(B)
from test_sc25a_single_round import first_round,MockReader
S,A,E,P=D.S,D.A,D.E,D.P


def row(active=(1,1,1),gain=33):
    return S.configured_row(36,gain,dict(beginning=active[0],middle=active[0],endgame=active[0],short=active[1],long=active[2]),'test')


def readings():
    out=[]
    for ci,c in enumerate(S.CHANNELS):
        for wi,w in enumerate(S.D.W):
            for a,l in S.D.ARMS.items():
                for rev in (False,True):
                    m=.1*(wi-2)+.07*ci+.04*l*(ci+1)*(wi-1)
                    out.append(dict(channel=c,W=w,arm=a,reverse=rev,logits=[1-m if rev else 1+m,1.],labelTokenIDs=[10,11],inputSHA256=f'{c}-{w}-{rev}',promptSHA256=f'{c}-{w}-{rev}',sequence_tokens=400+ci))
    return out


def full(rows):
    ix=D.index(rows)
    return {c:{w:{a:statistics.mean((ix[c,w,a,False]['logits'][0]-ix[c,w,a,False]['logits'][1],ix[c,w,a,True]['logits'][1]-ix[c,w,a,True]['logits'][0])) for a in S.D.ARMS} for w in S.D.W} for c in S.CHANNELS}


@pytest.mark.parametrize('active,arm,count',[
    ((1,1,1),'plus',60),((1,1,1),'minus',60),((1,1,1),'neutral',10),((1,1,1),'off',0),
    ((0,1,1),'plus',50),((0,1,0),'minus',30),((1,0,0),'plus',20),((0,0,1),'neutral',10),((0,0,0),'plus',0),((0,0,0),'neutral',0)])
def test_dependency_count(active,arm,count):
    r=row(active);keys=D.required(r,'beginning',arm);assert len(keys)==count
    assert not keys or all(('phase',w,'neutral',rev) in keys for w in S.D.W for rev in (False,True))


@pytest.mark.parametrize('arm',['plus','minus','neutral'])
@pytest.mark.parametrize('active',[(1,1,1),(0,2,3),(1,0,0),(0,0,4)])
@pytest.mark.parametrize('channel_gains',[False,True])
def test_reduced_math_exact_parity(arm,active,channel_gains):
    r=row(active);r['phaseGains']={'beginning':89.}
    if channel_gains:r['channelGains']={'beginning':20.,'short':0.,'long':33.}
    x=readings();c=dict(id='case',mathProbabilityX=.62,xIndex=0,yIndex=1,yScore=.02)
    ref=S.evaluate(c,full(x),r,'beginning')['aggregate']['arms'][arm]
    q=D.plan_pair(c,r,'beginning',arm,x,ref)
    assert q['selected']['aggregate']['arms'][arm]==ref
    assert sum(len(g) for g in q['shared_input_groups'])==q['required_readouts']
    assert not q['full_vocabulary_mass'] and all('choiceProbabilityMass' not in v for v in q['readouts'])
    # Unused readouts can be removed entirely from the selected scorer.
    subset=[z for z in x if D.key(z) in D.required(r,'beginning',arm)]
    assert D.selected(c,r,'beginning',arm,subset)==q['selected']
    with pytest.raises(ValueError,match='COVERAGE'):D.selected(c,r,'beginning',arm,subset[1:])
    with pytest.raises(ValueError,match='COVERAGE'):D.selected(c,r,'beginning',arm,x)


def test_same_input_guard():
    x=readings();r=row();c=dict(mathProbabilityX=.5)
    next(z for z in x if D.key(z)==('phase',120,'plus',False))['inputSHA256']='changed'
    with pytest.raises(ValueError,match='INTERVENTION_INPUT_DRIFT'):D.plan_pair(c,r,'beginning','plus',x)


def test_selection_and_disabled_stage():
    c=P.defaults();r=row();role='ruler'
    assert D.stage_arms(c,role,'beginning',r)==('off','off')
    c['assisted']=[role];c['institutionArms'][role]=['minus','neutral']
    assert D.stage_arms(c,role,'beginning',r)==('minus','neutral')
    c['mode']='execution';assert D.stage_arms(c,role,'beginning',r)==('off','neutral')
    c['targetsPP']['beginning']=0;assert D.stage_arms(c,role,'beginning',r)==('off','off')
    c['targetsPP']['beginning']=33;assert D.stage_arms(c,role,'beginning',row((0,0,0)))==('off','off')
    pairs=[dict(xIndex=0,yIndex=i,yScore=s,aggregate={'arms':{'plus':{'probabilityY':p}}}) for i,s,p in [(2,1,.6),(1,1,.6),(3,2,.6),(4,5,.5)]]
    assert D.choose(pairs,0,'plus')==3
    assert D.choose(pairs[:2],0,'plus')==1
    assert D.choose([],0,'off')==0


def test_play_receipts_actual_selector(tmp_path):
    # Real SC26A selection, real archived game observation/forecast fixture,
    # mocked neural reader. No live model or native game execution claim.
    c=P.defaults();c['turns']=3;c['targetsPP'].update(middle=0,endgame=0)
    c['assisted']=['ruler'];c['institutionArms']['ruler']=['plus','neutral']
    r=row();r['phaseGains']=dict.fromkeys(S.PHASES,33.)
    folder=tmp_path/'play';folder.mkdir();reader=MockReader();sampler=S.Sampler(reader,folder);ds=[]
    for turn in range(3):
        phase=P.T.phase_at(turn,3)
        for actor,(v,d,o) in first_round().items():
            inc=max(range(len(d['scores'])),key=d['scores'].__getitem__);role=o['actor']['role'];mode=P.role_mode(c,role)
            winner,pairs,u,t,extra=E.select(dict(d,sc25View=v,sc25Observation=o),inc,phase,turn,sampler,r,1,mode=mode,settings=c['institutionArms'],targets=c['targetsPP'])
            ds.append(dict(round=turn+1,phase=phase,actor=actor,role=role,incumbent=inc,eligible=d['eligibleFinalists'],securityEligible=d['securityEligible'],appliedWinner=winner,neuralRecommendedIndex=winner,pairs=pairs,**extra))
    assert sampler.pairs>0
    B.H.save(folder/'decisions.json',ds)
    plan=dict(schema='nanojev.sc26a.play.v1',seed=c['seed'],scenario=c['scenario'],turns=c['turns'],expressionMode=c['mode'],pairsPerDecision=c['pairsPerDecision'],dials=c['dials'],targetsPP=c['targetsPP'],institutionArms=c['institutionArms'],manualRoles=c['manual'],assistedRoles=c['assisted'])
    report=dict(status='SIMULATION_COMPLETE',plan=plan,configuredRow=r,runnerSources={Path(f).name:h for f,h in B.sources().items()},identity=dict(model='Qwen/Qwen3-0.6B',revision=B.PIN,tokenizer='c25e44064ae1657c3bcc2e4b0b4b0b2205dfb8b5af8160ad77ce2cfc34d9d462'),calibration=dict(status='PASS',phaseGains=r['phaseGains']),precheck=dict(status='PASS'),runs=[dict(name='play',row=r,decisions=ds,game=dict(modelCalls=reader.calls))])
    path=tmp_path/'report.json';B.H.save(path,report);q=B.replay_play(path)
    assert len(q['decisions'])==18 and len(q['pairs'])==sampler.pairs
    assert all(v['role']=='ruler' and v['phase']=='beginning' for v in q['decisions'] if any(s['pairs'] for s in v['stages']))
    assert all(p['required_readouts'] in (10,60) for p in q['pairs'])
    assert sum(p['required_readouts'] for p in q['pairs'])<90*sampler.pairs
    assert all('prompt' in v for p in q['pairs'] for v in p['readouts'])
    report['runnerSources']['nanojev_sc26a_play.py']='bad';B.H.save(path,report)
    with pytest.raises(ValueError,match='PLAY_SOURCE_DRIFT'):B.replay_play(path)


def test_reference_provenance_is_distinct_from_receipt_parity(monkeypatch):
    manifest=json.loads((ROOT/'docker/njhe06/source_manifest.json').read_text())
    original=B.normalized
    changed=B.DECISION_FILES[0]
    monkeypatch.setattr(B,'normalized',lambda p:'changed' if p==ROOT/changed else original(p))
    assert B.decision_source_drift(manifest)=={changed:{'expected':manifest[changed],'actual':'changed'}}
    case=dict(mathProbabilityX=.62,xIndex=0,yIndex=1,yScore=.02)
    r=row();x=readings();result=D.plan_pair(case,r,'beginning','plus',x)['selected']
    winner=D.choose([result],0,'plus')
    original_result=copy.deepcopy(result)
    receipt=dict(gain=33.,agreement=True,native=original_result,encrypted=copy.deepcopy(result),native_winners={'plus':winner},encrypted_winners={'plus':winner})
    report=dict(decisions=[dict(stage='strategic',repeat=1,accepted=True,fixed_gain_rows=[receipt])])
    archived=B.archived_decision(report,'strategic',1,33.)
    B.verify_archived_arm(result,case,'plus',archived,'native')
    B.verify_archived_arm(result,case,'plus',archived,'encrypted')
    with pytest.raises(ValueError,match='ARCHIVED_FIXED_GAIN_REQUIRED'):B.archived_decision(report,'strategic',1,42.)
    receipt['native']['aggregate']['arms']['plus']['probabilityX']+=.001
    with pytest.raises(ValueError,match='ARCHIVED_NATIVE_DECISION_MATH_DRIFT'):B.verify_archived_arm(result,case,'plus',archived,'native')
    receipt['encrypted_winners']['plus']=1-winner
    with pytest.raises(ValueError,match='ARCHIVED_ENCRYPTED_WINNER_DRIFT'):B.verify_archived_arm(result,case,'plus',archived,'encrypted')
