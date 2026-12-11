"""SC20C: bounded strategic ablation and explicit game-intelligence closeout.
Uses the maintained SC18 forecast authority and the existing SC17L mechanisms.
No production promotion; matched evidence is required before admission.
"""
from __future__ import annotations
import argparse, copy, json, math, zipfile
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_sc19e_campaign as C
from tools import nanojev_sc20_campaign as H
P,B=C.P,C.B
ARMS=('math','offense','relative','recon','combined')


def source_hashes():
    names=('nanojev_sc20_closeout.py','nanojev_sc17l_synthesis.py','sc17l_synthesis.js','sc17a_competitive_probe.js','sc17b_security_v2_probe.js','sc17c_security_probe.js','sc17e_offense_probe.js','sc17f_relative_probe.js')
    return {name:B.S.sha(Path(__file__).with_name(name)) for name in names}


def ablate(p,j,keys,caps,spec,arm):
    """Change only the selected SC17L mechanism; validate common forecasts."""
    base=P.compose_plan(p,keys,caps,spec);old=base['scores'];inc=max(range(len(keys)),key=old.__getitem__)
    if arm=='math' or j is None:return base
    if arm not in ARMS:raise ValueError('UNKNOWN_ABLATION')
    if j['keys']!=keys or j['stateHash']!=p['stateHash'] or j['observationHash']!=p['observationHash'] or j['short']!=p['short']:
        raise ValueError('ABLATION_COMMON_FORECAST_DRIFT')
    allowed=base['securityEligible'] if p['security'] is not None else list(range(len(keys)))
    if p['security'] is not None and (j.get('security')!=p['security'] or j.get('securityEligible')!=allowed):
        raise ValueError('ABLATION_SECURITY_ENVELOPE_DRIFT')
    frontier=copy.deepcopy(p['deep']);by={c['index']:c for c in frontier};added=[]
    for c in j['deep']:
        i=c['index']
        if i in by:
            if c['paths']!=by[i]['paths'] or c['score']!=by[i]['score']:raise ValueError('ABLATION_PATH_DRIFT')
        elif i in allowed and ((arm in ('offense','combined') and c.get('nomination')=='offensive-opportunity') or (arm in ('recon','combined') and c.get('nomination')=='decision-sensitive-recon')):
            frontier.append(copy.deepcopy(c));added.append(i)
    # Only recompute ordinary dominance inside the unchanged best security tier.
    admissible=[c for c in frontier if c['index'] in allowed]
    eligible=[admissible[k]['index'] for k in B.R.eligible_finalists(admissible)]
    dd=dict(base,finalists=admissible,deepMathScores=[c['score'] for c in admissible],eligibleFinalists=eligible)
    trial=B.C.compose(dd,caps,spec['compositionControl'])
    rel={int(k):float(v) for k,v in j.get('relative',{}).items()}
    if arm in ('relative','combined') and p['security'] is not None:
        if not all(i in rel and math.isfinite(rel[i]) for i in eligible):raise ValueError('ABLATION_RELATIVE_MISSING')
        trial=dict(trial,values=[v+.4*rel[i] for i,v in zip(eligible,trial['values'])])
    # Preserve SC18 score exactly when the eligible set and relative contribution have not changed.
    if not added and (arm not in ('relative','combined') or not rel):scores=old.copy()
    else:
        scores=B.C.selection(dd,trial);floor=min(trial['values'])-1
        scores=[float(x if i in eligible else min(x,floor)) for i,x in enumerate(scores)]
    winner=max(range(len(keys)),key=scores.__getitem__)
    if winner not in eligible or winner not in allowed:raise ValueError('ABLATION_SECURITY_DRIFT')
    chosen=next(c for c in frontier if c['index']==winner)
    return dict(base,scores=scores,eligibleFinalists=eligible,finalists=frontier,
                deepMathScores=[c['score'] for c in frontier],trialComposition=trial,
                selectedPlan=[dict(hypothesis=k,responseHypothesis=h['responseHypothesis'],conditionalOrders=h['orders'],potential=h['values']) for k,h in enumerate(chosen['paths'])],
                plannerExperiment=dict(arm=arm,sc18Winner=keys[inc],winner=keys[winner],added=[keys[i] for i in added],
                    securityEligible=allowed,eligible=eligible,relative=rel if arm in ('relative','combined') else {},
                    coefficient=.4 if arm in ('relative','combined') else 0.,sc18Scores=old,composedScores=scores))


def planner_for(arm):
    def planner(w,model):
        if model is not None:raise ValueError('ABLATION_MATH_ONLY')
        view=B.game(w.variant,'legal',state=w.state,actor=w.actor);keys=view['keys']
        if len(keys)==1:return view,{'scores':[0.],'modelCalls':0,'appliedPolicy':'forced'}
        caps=w.initial_capitals[w.actor//6];p=P.forecast(w.state,w.actor,caps,w.spec['width'])
        if p['keys']!=keys or p['stateHash']!=view['stateHash']:raise ValueError('ABLATION_ROOT_DRIFT')
        role=w.state['actors'][w.actor]['role'];j=None
        # SC17L's historical synthesis uses width 4. Keep budgets identical.
        if w.spec['width']!=4:raise ValueError('SC17L_ABLATION_WIDTH_MUST_BE_4')
        if (role=='military' and p['security'] is not None and arm in ('offense','relative','combined')) or (role=='intelligence' and arm in ('recon','combined')):
            g=C.Game()
            try:j=g.call('plan',state=w.state,actor=w.actor,mode='synthesis',bound=12)
            finally:g.close()
        return view,ablate(p,j,keys,caps,w.spec,arm)
    return planner


def first_divergence(sc18,sc17l):
    """Reconstruct the same initial position and prefix from archived receipts."""
    with zipfile.ZipFile(sc18) as z:a=[json.loads(x) for x in z.read('evidence/directed/records.jsonl').splitlines()]
    with zipfile.ZipFile(sc17l) as z:b=[json.loads(x) for x in z.read('evidence/directed_synthesis/records.jsonl').splitlines()]
    if a[0]['state']!=b[0]['state']:raise ValueError('ARCHIVE_INITIAL_DRIFT')
    state=a[0]['state'];seed=state['seed'];caps=[n['id'] for n in state['systems'] if n['owner']==0 and n['kind']=='capital'];g=C.Game()
    try:
        for step,(x,y) in enumerate(zip(a[1:],b[1:]),1):
            if x['kind']!=y['kind']:raise ValueError('ARCHIVE_SCHEDULE_DRIFT')
            if x['kind']=='tick':
                r=g.call('tick',state=state)
                if r['hash']!=y['hash'] or r['summary']!=x['summary']:raise ValueError('ARCHIVE_TICK_DRIFT')
            else:
                if x['actor']!=y['actor']:raise ValueError('ARCHIVE_ACTOR_DRIFT')
                if x['key']!=y['key']:
                    actor=x['actor'];spec=P.plan_for(seed,8,B.S.BASE,4)['spec'];p=P.forecast(state,actor,caps,4);j=g.call('plan',state=state,actor=actor,mode='synthesis',bound=12);keys=p['keys']
                    arms={}
                    for arm in ARMS:
                        d=ablate(p,j,keys,caps,spec,arm);win=max(range(len(keys)),key=d['scores'].__getitem__)
                        arms[arm]=dict(selected=keys[win],eligible=[keys[i] for i in d['eligibleFinalists']],scores={keys[i]:d['scores'][i] for i in d['eligibleFinalists']},detail=d.get('plannerExperiment'))
                    if arms['math']['selected']!=x['key'] or arms['combined']['selected']!=y['key']:raise ValueError('ARCHIVE_DIVERGENCE_NOT_REPRODUCED')
                    return dict(status='FIRST_DIVERGENCE_REPRODUCED',seed=seed,step=step,turn=state['t'],actor=actor,sc18=x['key'],sc17l=y['key'],arms=arms,verifiedPrefix=step-1,limitations='Same-state attribution only; not proof of long-run causal effect.')
                r=g.call('apply',state=state,actor=x['actor'],key=x['key'])
                if r['receipt']!=y['receipt']:raise ValueError('ARCHIVE_ACTION_DRIFT')
            state=r['state']
    finally:g.close()
    raise ValueError('NO_ARCHIVE_DIVERGENCE')


def gate(reports):
    """Conservative closeout: no automatic release; report missing or adverse evidence."""
    controls={(r['scenario'],r['seed']):r for r in reports if r['policy']=='math'}
    out={}
    for arm in ARMS[1:]:
        rows=[r for r in reports if r['policy']==arm];failures=[];gains=0;seen=set()
        for r in rows:
            k=(r['scenario'],r['seed']);base=controls.get(k)
            if base is None or k in seen:failures.append({'case':k,'reason':'MISSING_OR_DUPLICATE_CONTROL'});continue
            seen.add(k)
            if r['turns']!=base['turns'] or r['width']!=base['width'] or r['turns']<8:failures.append({'case':k,'reason':'INSUFFICIENT_MATCHED_HORIZON'})
            if r['replayTransitions']!=19*r['turns'] or not r['continuousCapital'] or r['capitalLossCheckpoints']>base['capitalLossCheckpoints']:failures.append({'case':k,'reason':'SECURITY_OR_REPLAY_REGRESSION'})
            fields=('population','effectiveCapacity','legitimacy','credits','inventory','territory','fleet')
            delta={f:r['final'][f]-base['final'][f] for f in fields}
            bad=[f for f in ('population','effectiveCapacity','legitimacy') if delta[f]<0]
            if bad:failures.append({'case':k,'reason':'FOUNDATION_REGRESSION','metrics':bad,'delta':delta})
            if any(delta[f]<0 for f in ('credits','inventory','territory','fleet')):failures.append({'case':k,'reason':'TRADEOFF_REQUIRES_REVIEW','delta':delta})
            if r['scenario']=='directed' and delta['territory']>0:gains+=1
        if any(len({s for c,s in seen if c==scenario})<2 for scenario in C.SCENARIOS) or seen!=set(controls):failures.append({'reason':'INSUFFICIENT_CAMPAIGN_COVERAGE'})
        if gains<2:failures.append({'reason':'DIRECTED_HOSTILITY_GAIN_NOT_REPLICATED'})
        out[arm]=dict(status='CANDIDATE_FOR_REVIEW' if not failures else 'WITHHELD',failures=failures,directedTerritoryGains=gains)
    return dict(status='NO_AUTOMATIC_ADMISSION',arms=out,remaining=['Individual preference strategic usefulness and learned shard substitution require independent evidence.','Sustained economic sufficiency and joint threat coverage are separate open gates.','Full playable game/UI not present in supplied NanoJev export.'])


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--seeds',type=int,nargs='+',default=[62027160,62027170]);p.add_argument('--scenarios',choices=C.SCENARIOS,nargs='+',default=list(C.SCENARIOS));p.add_argument('--arms',choices=ARMS,nargs='+',default=list(ARMS));p.add_argument('--turns',type=int,default=8);p.add_argument('--sc18-evidence',type=Path);p.add_argument('--sc17l-evidence',type=Path);p.add_argument('--audit-only',action='store_true');a=p.parse_args(argv)
    if not 1<=a.turns<=30 or 'math' not in a.arms or any(len(set(x))!=len(x) for x in (a.seeds,a.scenarios,a.arms)):p.error('Invalid design')
    if bool(a.sc18_evidence)!=bool(a.sc17l_evidence) or a.audit_only and not a.sc18_evidence:p.error('Both archives required for audit')
    if a.audit_only:
        result=first_divergence(a.sc18_evidence,a.sc17l_evidence);a.root.mkdir(parents=True,exist_ok=False);B.S.write(a.root/'divergence.json',result);print(json.dumps(result,indent=2));return 0
    result=H.run(a.root,a.seeds,a.scenarios,a.arms,a.turns,4,extra_planners={arm:planner_for(arm) for arm in a.arms if arm!='math'})
    if a.sc18_evidence:B.S.write(a.root/'divergence.json',first_divergence(a.sc18_evidence,a.sc17l_evidence))
    B.S.write(a.root/'closeout.json',gate(result['reports']));return 0
if __name__=='__main__':raise SystemExit(main())
