"""SC26A: four matched research campaigns, independent activity/parameter expression.
Uses SC25's native campaign, calibration, paired sampler and replay. No new game law.
"""
from __future__ import annotations
import argparse
import json
import math
import statistics
import sys
import time
from pathlib import Path
from tools import nanojev_sc25_game_smoke as T

S,A,G,X,H,Q=T.S,T.A,T.G,T.X,T.H,T.Q
ROOT=T.ROOT.parent/'SC26A-execution-smoke'
ROLES=('ruler','industry','military','civic','intelligence','commerce')
MODES=('strategic','execution','combined')
ARMS=('off','plus','minus','neutral')


def activity(view,i):
    # Native action kind, not a guessed semantic equivalence class.
    return view['orders'][i]['k']


def family_representatives(view,d):
    scores=d['scores']; result={}
    for i in sorted(d['eligibleFinalists'],key=lambda i:(-scores[i],i)):
        result.setdefault(activity(view,i),i)
    return result


def stage_config(mode,role,settings):
    strategic,execution=settings[role]
    return (strategic if mode in ('strategic','combined') else 'off',
            execution if mode in ('execution','combined') else 'off')


def conditional_detail(d,anchor,indices):
    """Restricted projection for the existing incumbent-based pair API.
    In-family scores and forecasts are untouched; outside-family scores cannot
    become the comparison anchor. Never passed to native execution.
    """
    scores=list(d['scores']); allowed=set(indices)
    A.need(anchor in allowed and anchor==min(allowed,key=lambda i:(-scores[i],i)), 'CONDITIONAL_ANCHOR_DRIFT')
    floor=math.nextafter(scores[anchor],-math.inf)
    A.need(math.isfinite(floor),'CONDITIONAL_SCORE_RANGE')
    return dict(d,scores=[v if i in allowed else min(v,floor) for i,v in enumerate(scores)],eligibleFinalists=sorted(allowed))


def select(d,inc,phase,turn,sampler,row,pair_limit,*,mode,settings,targets):
    view=d['sc25View']; obs=d['sc25Observation']; role=obs['actor']['role']; scores=d['scores']
    A.need(role in ROLES,'UNKNOWN_INSTITUTION')
    # Validate the original frontier even when both stages are disabled.
    A.cases_for(view,d,obs)
    reps=family_representatives(view,d); original=activity(view,inc)
    A.need(reps[original]==inc,'ORIGINAL_ANCHOR_DRIFT')
    strategic_arm,execution_arm=stage_config(mode,role,settings)
    if targets[phase]==0 or not S.active(row,phase): strategic_arm=execution_arm='off'
    pairs=[]; stages=[]
    def stage(name,anchor,indices,arm):
        indices=sorted(set(indices)); local=conditional_detail(d,anchor,indices)
        cases,unsupported,total=T.supported_cases(view,local,obs,pair_limit)
        if arm=='off':
            chosen=anchor; results=[]; reason='DISABLED'
        else:
            results=[]
            prepared=[]
            for c in cases:
                case=dict(c,id=f'T{turn+1:02}-{name}-{c["id"]}')
                ctx=A.project(case,view,local,obs,A.forecasts(case,local))
                prepared.append((case,ctx))
            if prepared:
                if hasattr(sampler,'sample_many'):
                    sampled=sampler.sample_many(prepared,phase,obs['actor']['id'],turn,name)
                else:sampled=[sampler.sample(case,ctx,phase) for case,ctx in prepared]
                A.need(len(sampled)==len(prepared),'SC27_SAMPLE_COVERAGE')
                for (case,ctx),channels in zip(prepared,sampled):
                    results.append(dict(case,**S.evaluate(case,channels,row,phase),expressionStage=name))
            chosen=A.choose(scores,anchor,results,arm)
            reason='SAMPLED' if results else 'NO_SUPPORTED_ALTERNATIVE'
        A.need(chosen in indices,'STAGE_OUTSIDE_AUTHORITY')
        pairs.extend(results)
        stages.append(dict(stage=name,arm=arm,anchor=anchor,selected=chosen,eligible=indices,
            anchorKey=view['keys'][anchor],selectedKey=view['keys'][chosen],supportedPairs=total,
            unsupportedPairs=unsupported,sampledPairs=len(results),reason=reason))
        return chosen
    tactical=stage('strategic',inc,reps.values(),strategic_arm)
    family=activity(view,tactical)
    conditional=[i for i in d['eligibleFinalists'] if activity(view,i)==family]
    A.need(reps[family]==tactical,'STRATEGIC_NOT_FAMILY_MATH_REPRESENTATIVE')
    winner=stage('execution',tactical,conditional,execution_arm)
    A.need(activity(view,winner)==family,'EXECUTION_ACTIVITY_CHANGED')
    A.need(mode!='execution' or family==original,'EXECUTION_MODE_ACTIVITY_CHANGED')
    A.need(mode!='strategic' or winner==tactical,'STRATEGIC_MODE_PARAMETER_OVERRIDE')
    strategic_changed=tactical!=inc; execution_changed=winner!=tactical
    detail=dict(expressionMode=mode,mathActivity=original,selectedActivity=family,
        conditionalMathKey=view['keys'][tactical],strategicChanged=strategic_changed,
        executionChanged=execution_changed,expressionCategory=('both' if strategic_changed and execution_changed else 'strategic' if strategic_changed else 'execution' if execution_changed else 'none'),stages=stages)
    return winner,pairs,sum(s['unsupportedPairs'] for s in stages if s['arm']!='off'),sum(s['supportedPairs'] for s in stages if s['arm']!='off'),detail


def summarize(run,base,targets):
    result=T.summarize(run,base,targets); decisions=run['decisions']
    def counts(ds):
        out=dict(decisions=len(ds),strategicChanges=sum(d['strategicChanged'] for d in ds),executionChanges=sum(d['executionChanged'] for d in ds),overrides=sum(d['incumbent']!=d['appliedWinner'] for d in ds))
        for stage in ('strategic','execution'):
            ps=[p for d in ds for p in d['pairs'] if p['expressionStage']==stage]
            out[stage]=dict(pairs=len(ps),observedPP=statistics.mean(p['aggregate']['separationPP'] for p in ps) if ps else None,
                noAlternative=sum(s['reason']=='NO_SUPPORTED_ALTERNATIVE' for d in ds for s in d['stages'] if s['stage']==stage),disabled=sum(s['arm']=='off' for d in ds for s in d['stages'] if s['stage']==stage))
        return out
    result['expression']=counts(decisions)
    result['institutions']={r:counts([d for d in decisions if d['role']==r]) for r in ROLES}
    result['expressionByPhase']={p:counts([d for d in decisions if d['phase']==p]) for p in S.PHASES}
    return result


def final_check(report):
    runs={r['name']:r for r in report['runs']}; checks={}
    for mode,r in runs.items():
        ds=r['decisions']; e=r['summary']['expression']; game=r['game']
        A.need(game['replayTransitions']==19*report['plan']['turns'] and all(t['invariants'] for t in game['ticks']),'NATIVE_EXECUTION_DRIFT')
        A.need(e['overrides']==game['overrides'],'OVERRIDE_ACCOUNTING_DRIFT')
        A.need(all(d['appliedWinner'] in d['eligible'] and (d['securityEligible'] is None or d['appliedWinner'] in d['securityEligible']) for d in ds),'FINAL_FRONTIER_DRIFT')
        A.need(mode!='execution' or e['strategicChanges']==0,'EXECUTION_BOUNDARY_DRIFT')
        A.need(mode!='strategic' or e['executionChanges']==0,'STRATEGIC_BOUNDARY_DRIFT')
        checks[mode]=dict(boundary='PASS',actionBudget='PASS',nativeInvariants='PASS',restoration='PASS' if r['restoration'] else 'NOT_SAMPLED',
            strategicExpression='OBSERVED' if e['strategicChanges'] else 'NOT_OBSERVED',executionExpression='OBSERVED' if e['executionChanges'] else 'NOT_OBSERVED')
    # Reproduce the archived six-round SC25 baseline only on its exact source
    # identities. Other seeds/horizons/source revisions use the matched control.
    expected=['ce64ad9504d56d5f0c10b5e7c5584d7b34f5103e5559d12606e57e14fc2fb957',
        '4c6aed11995e90697dd6dd6250fb63b64308b3b78d81b6cf4f8a8623d13ed4c4',
        '460adea927bac181501c83d65ddcce9df34b34a90373b5fb803ca2e230e9f27b',
        'e4503eaa2e9168b265a3cd0b6c0e1e06b44bfb5a3bc490e16300d2e092a5500a',
        '1ed2d36ca1c6e2b06cb26f9998dbe1ffbccd1b265efaf11e88419e0280d7b81f',
        'd1a1a56d4b2642d3e58a457092f7bfb5204442115ff1522e5e1fb03b0773eb0f']
    plan=report['plan']; applicable=(plan['seed']==62028411 and plan['scenario']=='directed' and plan['turns']==6
        and H.digest(report.get('nativeLaw',{}))=='9ef5016785c328c84c5660d141ae53e8a566d8cf0f6ee4f1a88988c341ce59cc'
        and H.digest(report.get('mathematicalSources',{}))=='41368bb8d654d4b7b2b263f94416fcec5391de5b07bbdf4a7293f946be67aaf6')
    A.need(not applicable or [t['stateHash'] for t in report['math']['ticks']]==expected,'ARCHIVED_MATH_BASELINE_DRIFT')
    checks['archivedBaseline']='PASS' if applicable else 'NOT_APPLICABLE_SOURCE_OR_PLAN_CHANGED'
    return checks


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',action='store_true');p.add_argument('--smoke-routing',action='store_true')
    p.add_argument('--turns',type=int,default=6);p.add_argument('--seed',type=int,default=A.SEED);p.add_argument('--scenario',choices=G.SCENARIOS,default='directed')
    p.add_argument('--pairs-per-decision',type=int,default=1,help='Per enabled stage, 0 = all supported finalists/representatives.')
    p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4)
    p.add_argument('--target-pp',type=float,default=33.)
    for phase in S.PHASES:p.add_argument('--target-composed-'+phase,type=float,default=51. if phase=='endgame' else None)
    for k in S.FACTORS[:5]:p.add_argument('--'+k,type=float,default=1.)
    p.add_argument('--calibration-tolerance-pp',type=float,default=Q.TOLERANCE)
    p.add_argument('--institution',action='append',default=[],metavar='ROLE=STRATEGIC,EXECUTION',help='Independent stage arms: off, plus, minus, neutral. Default plus,plus.')
    a=p.parse_args(argv);a.arms=list(MODES)
    targets={k:getattr(a,'target_composed_'+k) for k in S.PHASES};targets={k:a.target_pp if v is None else v for k,v in targets.items()}
    dials={k:getattr(a,k) for k in S.FACTORS[:5]};settings={r:('plus','plus') for r in ROLES};seen=set()
    for item in a.institution:
        role,sep,value=item.partition('=');arms=tuple(value.split(','))
        if not sep or role not in ROLES or role in seen or len(arms)!=2 or not set(arms)<=set(ARMS):p.error('Invalid or repeated --institution '+item)
        settings[role]=arms;seen.add(role)
    if not (3<=a.turns<=30 and 0<=a.pairs_per_decision<=4 and a.threads>=1 and all(math.isfinite(x) and 0<=x<=100 for x in targets.values()) and 0<a.calibration_tolerance_pp<=10):p.error('Invalid game settings')
    try:S.configured_row(36,20.,dials,'game')
    except ValueError as e:p.error(str(e))
    plan=dict(schema='nanojev.sc26a.execution-smoke.v1',seed=a.seed,scenario=a.scenario,turns=a.turns,width=4,arms=a.arms,pairsPerDecision=a.pairs_per_decision,dials=dials,targetsPP=targets,precheckGain=20,calibrationTolerancePP=a.calibration_tolerance_pp,
        phaseRouting='explicit research thirds; NOT native phase authority',phaseByRound=[T.phase_at(i,a.turns) for i in range(a.turns)],horizonRouting='SC25B checkpoint 1 / 1..4 prompt channels; not native horizon dispatch',W=list(S.D.W),
        method='SC25 frozen sampler/calibration; native activity kind representatives then conditional same-kind execution',institutionArms=settings,estimatedMaxCalls=274+4*90*6*a.turns*a.pairs_per_decision+12 if a.pairs_per_decision else None,
        trainingSteps=0,productionAdmitted=False,qualification=False)
    if not a.run:print(json.dumps(plan,indent=2));return 0
    if not a.smoke_routing:p.error('Explicit --smoke-routing required: game-native phase/horizon authority is not exported.')
    root=ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}';root.mkdir(parents=True)
    def campaign_runner(reader,root,initial,seed,scenario,turns,row,mode,pair_limit):
        def policy(d,inc,phase,turn,sampler,row,limit):return select(d,inc,phase,turn,sampler,row,limit,mode=mode,settings=settings,targets=targets)
        return T.run_arm(reader,root,initial,seed,scenario,turns,row,mode,pair_limit,decision_policy=policy)
    return T.execute(a,root,plan,campaign_runner=campaign_runner,summary_fn=summarize,final_check=final_check,source_modules=(sys.modules[__name__],))

if __name__=='__main__':raise SystemExit(main())
