"""Space Captain research game: retained SC20 math + SC25 calibrated expression.
No new inference method, training, production admission or calibration experiment.
"""
from __future__ import annotations
import argparse
import json
import math
import statistics
import time
from pathlib import Path
from tools import nanojev_sc25b_temporal_smoke as S

A, G, X, H, Q = S.A, S.G, S.X, S.H, S.Q
ROOT = S.ROOT.parent / 'SC25-game-smoke'


def phase_at(turn, turns):
    # Extended disposable routing, not the unavailable native phase law.
    A.need(3 <= turns <= 30 and 0 <= turn < turns, 'CAMPAIGN_PHASE_RANGE')
    return S.PHASES[3*turn//turns]


def supported_cases(view, detail, observation, limit):
    cases = A.cases_for(view, detail, observation)
    allowed = S.D.RULES.keys() | A.EXTRA.keys()
    supported = [c for c in cases if {view['orders'][c[k+'Index']]['k'] for k in ('x','y')} <= allowed
                 and {view['orders'][c[k+'Index']]['k'] for k in ('x','y')} <= A.MEANINGS.keys()]
    supported.sort(key=lambda c: (-c['yScore'], c['yIndex']))
    return (supported[:limit] if limit else supported), len(cases)-len(supported), len(supported)


def run_arm(reader, root, initial, seed, scenario, turns, row, arm, pair_limit, *, decision_policy=None):
    A.need(decision_policy is not None or arm in ('plus','minus','neutral'), 'INVALID_ARM')
    root.mkdir(); sampler=S.Sampler(reader,root); start=reader.calls
    receipts=[]; planner=X.planner_for('relative'); game=G.Game()
    def planning(w, model):
        view,d=planner(w,model)
        obs=game.call('view',state=w.state,actor=w.actor)
        A.need(obs['actor']['id']==w.actor,'OBSERVATION_ACTOR_DRIFT')
        if not receipts: A.need(w.state==initial,'MATCHED_INITIAL_DRIFT')
        return view,dict(d,sc25View=view,sc25Observation=obs)
    def scorer(d,caps,actor):
        before=reader.calls; scores=list(d['scores']); inc=max(range(len(scores)),key=scores.__getitem__)
        turn=len(receipts)//6; phase=phase_at(turn,turns)
        eligible=list(d.get('eligibleFinalists',[0])); safe=d.get('securityEligible')
        if decision_policy is None:
            cases,unsupported,total=supported_cases(d['sc25View'],d,d['sc25Observation'],pair_limit)
            pairs=[]
            for c in cases:
                case=dict(c,id=f'T{turn+1:02}-{c["id"]}')
                ctx=A.project(case,d['sc25View'],d,d['sc25Observation'],A.forecasts(case,d))
                channels=sampler.sample(case,ctx,phase)
                result=S.evaluate(case,channels,row,phase)
                pairs.append(dict(case,**result))
            winners={key:A.choose(scores,inc,pairs,key) for key in S.ARMS}
            winner=winners[arm]
            policy_detail={}
        else:
            winner,pairs,unsupported,total,policy_detail=decision_policy(d,inc,phase,turn,sampler,row,pair_limit)
            winners={arm:winner}
        A.need(winner in eligible and (safe is None or winner in safe),'SELECTION_OUTSIDE_AUTHORITY')
        receipt=dict(round=turn+1,phase=phase,actor=actor,role=d['sc25Observation']['actor']['role'],
            arm=arm,incumbent=inc,mathKey=d['sc25View']['keys'][inc],selectedKey=d['sc25View']['keys'][winner],
            eligible=eligible,securityEligible=safe,sampled=bool(pairs),pairs=pairs,supportedPairs=total,
            unsupportedPairs=unsupported,unexaminedSupportedPairs=total-len(pairs),winners=winners,
            appliedWinner=winner,mathScoreDeficit=scores[inc]-scores[winner],modelCalls=reader.calls-before,**policy_detail)
        if winner!=inc: scores[winner]=max(scores)+1.
        receipts.append(receipt); H.save(root/'decisions.json',receipts)
        # Avoid duplicating full raw samples into native replay records. They
        # remain in decisions.json and the source-bound context/logit receipts.
        extra={k:v for k,v in receipt.items() if k!='pairs'}
        extra['pairIDs']=[p['id'] for p in pairs]
        print('SC25 GAME',arm,turn+1,phase,receipt['role'],'pairs',len(pairs),'math',inc,'selected',winner,'calls',reader.calls,flush=True)
        return scores,extra,reader.calls-before
    try:
        result=G.campaign(root/'game',scenario,seed,turns,4,'calibrated-'+arm,planner=planning,scorer=scorer)
    finally: game.close()
    A.need(len(receipts)==turns*6 and result['replayTransitions']==turns*19,'GAME_COVERAGE_DRIFT')
    A.need((sampler.pairs>0 or decision_policy is not None) and result['modelCalls']==reader.calls-start==90*sampler.pairs+(2 if sampler.pairs else 0),'GAME_CALL_ACCOUNTING')
    restoration=sampler.restore()
    A.need(reader.calls-start==result['modelCalls']+len(restoration),'RESTORATION_CALL_ACCOUNTING')
    return dict(name=arm,row=row,game={k:v for k,v in result.items() if k!='finalState'},
                decisions=receipts,restoration=restoration,modelCalls=reader.calls-start,replay=f'{arm}/game/records.jsonl')


def summarize(run, base, targets):
    game=run['game']; decisions=run['decisions']; phases={}
    A.need(len(game['ticks'])==len(base['ticks']),'MATCHED_HORIZON_DRIFT')
    for phase in S.PHASES:
        ds=[d for d in decisions if d['phase']==phase]; ps=[p for d in ds for p in d['pairs']]
        observed=statistics.mean(p['aggregate']['separationPP'] for p in ps) if ps else None
        target=targets[phase]
        phases[phase]=dict(targetPP=target,gain=run['row']['phaseGains'][phase],observedPP=observed,
            errorPP=None if observed is None else observed-target,decisions=len(ds),sampledDecisions=sum(d['sampled'] for d in ds),
            pairs=len(ps),overrides=sum(d['appliedWinner']!=d['incumbent'] for d in ds),
            clippedPairs=sum(bool(p['clippedArms']) for p in ps),allFiveOpposed=sum(p['allFiveOpposed'] for p in ps))
    deltas=[]
    for i,(actual,math_tick) in enumerate(zip(game['ticks'],base['ticks'])):
        deltas.append(dict(round=i+1,phase=phase_at(i,game['turns']),polities=[
            dict(id=a['id'],delta={k:a[k]-b[k] for k in S.METRICS}) for a,b in zip(actual['totals'],math_tick['totals'])]))
    return dict(phases=phases,outcomeDeltas=deltas,overrides=game['overrides'],
        unsupportedPairs=sum(d['unsupportedPairs'] for d in decisions),unexaminedSupportedPairs=sum(d['unexaminedSupportedPairs'] for d in decisions),
        mathScoreDeficit=sum(d['mathScoreDeficit'] for d in decisions),continuousCapital=game['continuousCapital'],
        capitalLossCheckpoints=game['capitalLossCheckpoints'])


def execute(args,root,plan, *, campaign_runner=None, summary_fn=None, final_check=None, source_modules=()):
    report=dict(status='RUNNING',plan=plan,trainingSteps=0,productionAdmitted=False,qualification=False,whitelistModified=False,runs=[],modelCalls=0)
    H.save(root/'plan.json',plan); H.save(root/'report.json',report); reader=None
    def save():
        if reader is not None: report['modelCalls']=reader.calls
        H.save(root/'report.json',report)
    try:
        report['nativeLaw']=S.B.S.law_hashes();report['mathematicalSources']=X.P.source_hashes()|X.source_hashes()
        report['runnerSources']={Path(m.__file__).name:S.C.sha(Path(m.__file__)) for m in (S,A,S.D,S.C,H,X,G,Q,*source_modules)}|{Path(__file__).name:S.C.sha(Path(__file__))}
        print('SC25 GAME PRECHECK math',flush=True)
        control=G.campaign(root/'precheck-math',args.scenario,args.seed,3,4,'math',planner=X.planner_for('relative'))
        A.need(control['modelCalls']==0 and control['replayTransitions']==57,'PRECHECK_CONTROL_DRIFT')
        initial=json.loads((root/'precheck-math/initial.json').read_text(encoding='utf-8'))
        reader=A.load_reader(args);report['identity']=reader.identity;save()
        extras=S.extra_rows(plan['dials'],20.);matrix=S.validate_design(S.design())
        pre=S.native_run(reader,root/'precheck-20x',args.seed,args.scenario,extras[2],matrix,initial,supplemental=extras)
        report['precheck']=dict(status='PASS' if S.precheck_pass(pre,control) else 'FAIL',gain=20,modelCalls=pre['modelCalls'],replay='precheck-20x/game/records.jsonl',final=pre['game']['final'])
        save();print('SC25 GAME PRECHECK',report['precheck']['status'],flush=True)
        A.need(report['precheck']['status']=='PASS','PRECHECK_FAILED')
        calibration=Q.calibrate(pre,plan['dials'],composed=plan['targetsPP'],tolerance=args.calibration_tolerance_pp)
        report['calibration']=calibration;save()
        A.need(calibration['status']=='PASS','CALIBRATION_TARGET_UNVERIFIED')
        row=S.configured_row(36,20.,plan['dials'],'Calibrated game');row['phaseGains']=calibration['phaseGains'];report['configuredRow']=row
        print('SC25 GAME CALIBRATED',row['phaseGains'],flush=True)
        # Full-duration mathematical baseline uses identical horizon/seed.
        base=G.campaign(root/'math',args.scenario,args.seed,args.turns,4,'math',planner=X.planner_for('relative'))
        A.need(base['modelCalls']==0 and base['replayTransitions']==19*args.turns,'MATH_CONTROL_DRIFT')
        A.need(json.loads((root/'math/initial.json').read_text(encoding='utf-8'))==initial,'MATH_INITIAL_DRIFT')
        report['math']={k:v for k,v in base.items() if k!='finalState'};save()
        for arm in args.arms:
            r=(campaign_runner or run_arm)(reader,root/arm,initial,args.seed,args.scenario,args.turns,row,arm,args.pairs_per_decision)
            r['summary']=(summary_fn or summarize)(r,base,plan['targetsPP']);report['runs'].append(r);save()
            print('SC25 GAME ARM COMPLETE',arm,r['summary']['phases'],flush=True)
        A.need(reader.calls==pre['modelCalls']+sum(r['modelCalls'] for r in report['runs']),'TOTAL_CALL_ACCOUNTING')
        if final_check is not None: report['smokeChecks']=final_check(report)
        report['status']='SIMULATION_COMPLETE'
    except Exception as e:
        report.update(status='PARTIAL_BLOCKED' if report.get('precheck') or report.get('math') else 'BLOCKED',error=f'{type(e).__name__}: {e}')
        print('SC25 GAME BLOCKER',report['error'],flush=True)
    save()
    if 'math' in report:
        from tools.nanojev_sc25_game_replay import publish
        try:publish(root,report)
        except Exception as e:
            report.update(status='PARTIAL_BLOCKED',replayError=f'{type(e).__name__}: {e}');save()
    print('SC25 GAME RESULT',report['status'],'calls',report['modelCalls'],'REPORT',root/'report.json','REPLAY',root/'replay.html' if (root/'replay.html').exists() else 'NOT_GENERATED',flush=True)
    return int(report['status']!='SIMULATION_COMPLETE')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',action='store_true');p.add_argument('--smoke-routing',action='store_true')
    p.add_argument('--turns',type=int,default=6);p.add_argument('--seed',type=int,default=A.SEED);p.add_argument('--scenario',choices=G.SCENARIOS,default='directed')
    p.add_argument('--arms',nargs='+',choices=('plus','minus','neutral'),default=['plus','minus'])
    p.add_argument('--pairs-per-decision',type=int,default=1,help='Highest mathematical challengers per institution; 0 examines every supported finalist.')
    p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4)
    p.add_argument('--target-pp',type=float,default=33.)
    for phase in S.PHASES:p.add_argument('--target-composed-'+phase,type=float)
    for k in S.FACTORS[:5]:p.add_argument('--'+k,type=float,default=1.)
    p.add_argument('--calibration-tolerance-pp',type=float,default=Q.TOLERANCE)
    a=p.parse_args(argv)
    targets={k:getattr(a,'target_composed_'+k) for k in S.PHASES};targets={k:a.target_pp if v is None else v for k,v in targets.items()}
    dials={k:getattr(a,k) for k in S.FACTORS[:5]}
    if not (3<=a.turns<=30 and 0<=a.pairs_per_decision<=4 and a.threads>=1 and len(set(a.arms))==len(a.arms) and all(math.isfinite(x) and 0<=x<=100 for x in targets.values()) and 0<a.calibration_tolerance_pp<=10):p.error('Invalid game settings')
    try:S.configured_row(36,20.,dials,'game')
    except ValueError as e:p.error(str(e))
    plan=dict(schema='nanojev.sc25.game-smoke.v1',seed=a.seed,scenario=a.scenario,turns=a.turns,width=4,arms=a.arms,pairsPerDecision=a.pairs_per_decision,dials=dials,targetsPP=targets,precheckGain=20,calibrationTolerancePP=a.calibration_tolerance_pp,
        phaseRouting='explicit research thirds; NOT native phase authority',phaseByRound=[phase_at(i,a.turns) for i in range(a.turns)],horizonRouting='SC25B checkpoint 1 / 1..4 prompt channels; not native horizon dispatch',
        W=list(S.D.W),method='SC20 relative mathematical planner + retained SC25 paired intervention + frozen SC25B calibration and composition',
        estimatedMaxCalls=274+len(a.arms)*(90*6*a.turns*a.pairs_per_decision+4) if a.pairs_per_decision else None,trainingSteps=0,productionAdmitted=False,qualification=False)
    if not a.run:print(json.dumps(plan,indent=2));return 0
    if not a.smoke_routing:p.error('Explicit --smoke-routing required: game-native phase/horizon authority is not exported.')
    root=ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}';root.mkdir(parents=True)
    return execute(a,root,plan)

if __name__=='__main__':raise SystemExit(main())
