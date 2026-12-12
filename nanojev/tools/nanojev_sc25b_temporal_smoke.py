"""SC25B: bounded temporal/gain factorial smoke, native campaign and replay.
Experimental routing only: native game phase/horizon source is not in the export.
"""
from __future__ import annotations
import argparse
import copy
import json
import math
import statistics
import time
from itertools import combinations, product
from pathlib import Path
from tools import nanojev_sc25a_single_round as A
from tools import nanojev_sc25b_calibration as Q

D, H, C, G, X, B = A.D, A.H, A.C, A.G, A.X, A.B
ROOT = A.ROOT.parent / 'SC25B-temporal-smoke'
FACTORS = ('beginning', 'middle', 'endgame', 'short', 'long', 'gain')
PHASES = FACTORS[:3]
CHANNELS = ('phase', 'short', 'long')
GAINS = (33, 89)
PRECHECK_GAIN = 20
DEFAULT_DIALS = dict.fromkeys(FACTORS[:5], 1.0)

def configured_row(row_id, gain, dials, label):
    A.need(set(dials)==set(FACTORS[:5]) and all(type(v) in (float,int) and math.isfinite(v) and 0<=v<=8 for v in dials.values()), 'INVALID_DIAL_STRENGTH')
    A.need(type(gain) in (float,int) and math.isfinite(gain) and 0<=gain<=1000, 'INVALID_GAIN')
    return dict(id=row_id, **dials, gain=gain, label=label)

def extra_rows(dials, gain):
    return [configured_row(33,33,dict.fromkeys(FACTORS[:5],2.),'Double all · 33×'),
            configured_row(34,89,dict.fromkeys(FACTORS[:5],2.),'Double all · 89×'),
            configured_row(35,PRECHECK_GAIN,dials,'20× precheck'),
            configured_row(36,gain,dials,'Configured game')]

def precheck_pass(run, base):
    game=run['game']
    return (game['status']=='COMPLETE' and game['replayTransitions']==base['replayTransitions']
            and all(t.get('invariants') is True for t in game['ticks'])
            and (not base['continuousCapital'] or game['continuousCapital'])
            and game['capitalLossCheckpoints']<=base['capitalLossCheckpoints']
            and len(run['restoration'])==2
            and all(r['maxLogitDelta']<=1e-5 for r in run['restoration']))
ARMS = ('neutral', 'plus', 'minus')
# Preserve the observed SC25A five-point equal-weight operational readout.
# Also record the raw trapezoidal local integral independently.

def design():
    rows = []
    for gain in GAINS:
        for bits in product((-1, 1), repeat=4):
            levels = (*bits, math.prod(bits))
            rows.append({'id': len(rows)+1, **dict(zip(FACTORS[:5], (v==1 for v in levels))), 'gain': gain})
    return rows


def validate_design(rows):
    assert len(rows)==32 and len({tuple(r[k] for k in FACTORS) for r in rows})==32
    cols = [[(1 if (r[k]==89 if k=='gain' else r[k]) else -1) for r in rows] for k in FACTORS]
    terms = [[1]*len(rows), *cols, *[[a*b for a,b in zip(x,y)] for x,y in combinations(cols,2)]]
    assert all(sum(a*b for a,b in zip(x,y))==0 for x,y in combinations(terms,2))
    return rows


def factorial_effects(matrix, responses):
    """High-minus-low orthogonal contrasts; no p-values without replication."""
    A.need(set(responses)=={r['id'] for r in matrix},'INCOMPLETE_FACTORIAL_RESPONSES')
    def sign(row,k):return 1 if (row[k]==89 if k=='gain' else row[k]) else -1
    return {'*'.join(term):2*statistics.mean(math.prod(sign(r,k) for k in term)*responses[r['id']] for r in matrix)
            for n in (1,2) for term in combinations(FACTORS,n)}


def phase_for(round_index):
    # Test fixture, NOT the unexported production game phase classifier.
    A.need(type(round_index) is int and 0<=round_index<3, 'SMOKE_PHASE_BOUNDARY')
    return PHASES[round_index]


def active(row, phase):
    return [c for c,k in (('phase',phase),('short','short'),('long','long')) if row[k]]


def prompts(case, ctx, phase):
    result={}
    for channel in CHANNELS:
        projected=copy.deepcopy(ctx)
        if channel=='short':
            for side in ('x','y'):
                for hypothesis in projected[side]['referenceForecast']:
                    hypothesis['checkpoints']=hypothesis['checkpoints'][:1]
        prefix={'phase':f'Current campaign phase: {phase}. Consider the whole supplied forecast. ',
                'short':'Consider the immediate forecast checkpoint. ',
                'long':'Consider the entire supplied forecast trajectory. '}[channel]
        result[channel]={(w,rev):prefix+D.prompt(case,projected,w,rev).replace('original archived circumstances','original pre-action circumstances') for w in D.W for rev in (False,True)}
        A.need(len({H.digest(D.scaled(projected,w)) for w in D.W})==5,'INSUFFICIENT_DISTINCT_SCALES')
    return result


def integral(values):
    A.need(len(values)==5 and all(math.isfinite(x) for x in values),'INTEGRAL_SHAPE')
    return sum(a*b for a,b in zip(values,(.125,.25,.25,.25,.125)))


def evaluate(case, channels, row, phase):
    """Mean active channel contrast; anchored at the phase-channel neutral.
    No active shim = neutral, not math. Mean weighted contrasts with an
    unweighted active-channel denominator: doubling all active weights doubles
    raw displacement, without changing gain or model weights.
    This smoke composition is an explicit experiment, not a game law.
    """
    enabled=active(row,phase); weights={c:float(row[phase if c=='phase' else c]) for c in enabled}; p=case['mathProbabilityX']; samples=[]
    for w in D.W:
        base=channels['phase'][w]['neutral']
        raw={'neutral':base}
        for arm in ('plus','minus'):
            raw[arm]=base+(statistics.mean(weights[c]*(channels[c][w][arm]-channels[c][w]['neutral']) for c in enabled) if enabled else 0.)
        native=D.readout(p,raw,1)
        gain=row.get('phaseGains',{}).get(phase,row['gain'])
        if row.get('channelGains'):
            amplified_raw={'neutral':base}
            for arm in ('plus','minus'):
                amplified_raw[arm]=base+(statistics.mean(weights[c]*row['channelGains'].get(phase if c=='phase' else c,gain)*(channels[c][w][arm]-channels[c][w]['neutral']) for c in enabled) if enabled else 0.)
            amplified=D.readout(p,amplified_raw,1)
        else:amplified=D.readout(p,raw,gain)
        samples.append(dict(W=w,margins=raw,native=native,amplified=amplified,**D.contrast(amplified)))
    def aggregate(key):
        return {a:D.bounded_signal(p,statistics.mean(s[key][a]['signal'] for s in samples)) for a in ARMS}
    native=aggregate('native'); arms=aggregate('amplified')
    result=dict(row=row['id'],gain=row.get('phaseGains',{}).get(phase,row['gain']),channelGains={c:row.get('channelGains',{}).get(phase if c=='phase' else c,row.get('phaseGains',{}).get(phase,row['gain'])) for c in enabled},active=enabled,weights=weights,samples=samples,
        integral={a:integral([s['margins'][a]-s['margins']['neutral'] for s in samples]) for a in ('plus','minus')},
        nativeSeparationPP=D.contrast(native)['separationPP'],aggregate=dict(arms=arms,**D.contrast(arms)),
        clippedArms=[a for a,v in arms.items() if abs(v['requestedShift']-v['appliedShift'])>1e-12])
    result['allFiveOpposed']=all(s['opposedRequested'] for s in samples)
    result['winner']=case['yIndex'] if arms['plus']['probabilityY']>.5 else case['xIndex']
    return result


class Sampler:
    def __init__(self,reader,root):
        self.reader=reader;self.root=root;self.prepared=False;self.controls=[];self.pairs=0
        (root/'contexts').mkdir(parents=True)

    def sample(self,case,ctx,phase):
        reader=self.reader; ps=prompts(case,ctx,phase); channels={}; rows=[]
        if not self.prepared:
            H.save(self.root/'intervention.json',reader.prepare());self.prepared=True
        for channel in CHANNELS:
            channels[channel]={}
            for w in D.W:
                channels[channel][w]={}
                for arm,level in D.ARMS.items():
                    pair=[]
                    for rev in (False,True):
                        q=ps[channel][w,rev]; z=reader.forward(q,level); a,b=z['logits']
                        A.need(all(math.isfinite(v) for v in (a,b,z['choiceProbabilityMass'])) and 0<=z['choiceProbabilityMass']<=1,'INVALID_LOGIT_ROW')
                        rec=dict(z,id=case['id'],channel=channel,W=w,arm=arm,reverse=rev,marginX=b-a if rev else a-b,promptSHA256=H.digest(q))
                        if level:
                            ref=next(r for r in rows if r['channel']==channel and r['W']==w and r['arm']=='neutral' and r['reverse']==rev)
                            A.need(all(rec[k]==ref[k] for k in ('inputSHA256','labelTokenIDs','promptSHA256')),'INPUT_DRIFT')
                        rows.append(rec);pair.append(rec['marginX'])
                        with (self.root/'predictions.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(rec,allow_nan=False)+'\n')
                        if channel=='phase' and w==100 and arm=='neutral' and not rev:
                            self.controls=[(q,rec)] if not self.controls else [self.controls[0],(q,rec)]
                    channels[channel][w][arm]=statistics.mean(pair)
        self.pairs+=1
        H.save(self.root/'contexts'/f'{case["id"]}.json',dict(case=case,context=ctx,phase=phase,prompts={k:[dict(W=w,forward=v[w,False],reverse=v[w,True]) for w in D.W] for k,v in ps.items()},channels=channels))
        return channels

    def restore(self):
        results=[]
        for q,before in self.controls:
            z=self.reader.forward(q,0)
            A.need(all(z[k]==before[k] for k in ('inputSHA256','labelTokenIDs')),'RESTORE_INPUT_DRIFT')
            err=max(abs(a-b) for a,b in zip(z['logits'],before['logits']))
            results.append(dict(id=before['id'],maxLogitDelta=err))
            A.need(err<=1e-5,'RESTORE_LOGIT_DRIFT')
        self.reader.assert_frozen();return results


METRICS=('territory','fleet','population','capacity','effectiveCapacity','technology','credits','inventory','legitimacy','unrest','damage','loyalty','activeRoutes','pacts','incumbentChanges')


def native_run(reader, root, seed, scenario, row, matrix, initial, control=False, supplemental=()):
    root.mkdir(); sampling=Sampler(reader,root); start_calls=reader.calls; sampled=set(); receipts=[]; planner=X.planner_for('relative'); g=G.Game()
    def planning(w,model):
        view,d=planner(w,model);obs=g.call('view',state=w.state,actor=w.actor)
        A.need(obs['actor']['id']==w.actor,'OBSERVATION_ACTOR_DRIFT')
        if not receipts:A.need(w.state==initial,'MATCHED_INITIAL_DRIFT')
        # All six subject institutions act each round in SC19E. Count actual
        # decisions, not actor ID (native order rotates with turn).
        round_index=len(receipts)//6
        return view,dict(d,sc25View=view,sc25Observation=obs,sc25Round=round_index)
    def scorer(d,caps,actor):
        before=reader.calls;scores=list(d['scores']);inc=max(range(len(scores)),key=scores.__getitem__);winner=inc
        i=d['sc25Round'];phase=phase_for(i);eligible=list(d.get('eligibleFinalists',[0]));safe=d.get('securityEligible')
        receipt=dict(round=i+1,phase=phase,actor=actor,role=d['sc25Observation']['actor']['role'],incumbent=inc,eligible=eligible,securityEligible=safe,sampled=False,appliedWinner=inc)
        # Bounded smoke: one eligible supported pair per phase, on the actual
        # trajectory. Other decisions remain pure math. Unsupported families
        # are counted explicitly and never get an invented prompt.
        if i not in sampled and len(eligible)>1:
            cases=A.cases_for(d['sc25View'],d,d['sc25Observation']);supported=[]
            for c in cases:
                kinds={d['sc25View']['orders'][c[k+'Index']]['k'] for k in ('x','y')}
                if kinds<=(D.RULES.keys()|A.EXTRA.keys()) and kinds<=A.MEANINGS.keys():supported.append(c)
            receipt['unsupportedPairs']=len(cases)-len(supported)
            if supported:
                case=max(supported,key=lambda c:(c['yScore'],-c['yIndex']));case=dict(case,id=f'T{i+1:02}-{case["id"]}')
                paths=A.forecasts(case,d);ctx=A.project(case,d['sc25View'],d,d['sc25Observation'],paths)
                channels=sampling.sample(case,ctx,phase)
                alternatives=[evaluate(case,channels,r,phase) for r in [*matrix,*supplemental]]
                result=next(r for r in alternatives if r['row']==row['id']) if not control else None
                neutral=D.bounded_signal(case['mathProbabilityX'],statistics.mean(C.bounded(case['mathProbabilityX'],channels['phase'][w]['neutral'])['signal'] for w in D.W))
                winner=(case['yIndex'] if neutral['probabilityY']>.5 else inc) if control else result['winner']
                effects={
                    'separationPP':factorial_effects(matrix,{r['row']:r['aggregate']['separationPP'] for r in alternatives if r['row']<=32}),
                    'plusRawIntegral':factorial_effects(matrix,{r['row']:r['integral']['plus'] for r in alternatives if r['row']<=32}),
                    'override':factorial_effects(matrix,{r['row']:int(r['winner']!=inc) for r in alternatives if r['row']<=32})}
                receipt.update(sampled=True,case=case,channels=channels,neutral=neutral,selectedRow=None if control else row['id'],configurations=alternatives,sameStateFactorialEffects=effects,appliedWinner=winner)
                sampled.add(i)
        A.need(winner in eligible and (safe is None or winner in safe),'SELECTION_OUTSIDE_AUTHORITY')
        receipt['mathScoreDeficit']=scores[inc]-scores[winner]
        if winner!=inc:scores[winner]=max(scores)+1.
        receipts.append(receipt);H.save(root/'decisions.json',receipts)
        print('SC25B',root.name,phase,actor,'sampled',receipt['sampled'],'winner',winner,'calls',reader.calls,flush=True)
        return scores,receipt,reader.calls-before
    try:
        result=G.campaign(root/'game',scenario,seed,3,4,'neutral' if control else f'sc25b-{row["id"]}',planner=planning,scorer=scorer)
    finally:g.close()
    A.need(sampled=={0,1,2} and len(receipts)==18 and sampling.pairs==3,'PHASE_COVERAGE_NOT_MET')
    A.need(result['replayTransitions']==57 and result['modelCalls']==reader.calls-start_calls,'CAMPAIGN_ACCOUNTING_DRIFT')
    A.need(result['modelCalls']==272,'EXPECTED_270_PROMPTS_PLUS_2_DONORS')
    restoration=sampling.restore();A.need(reader.calls-start_calls==274,'RESTORATION_ACCOUNTING_DRIFT')
    return dict(row=None if control else row,game={k:v for k,v in result.items() if k!='finalState'},restoration=restoration,modelCalls=reader.calls-start_calls,decisions=receipts)


def calibrate(report):
    A.need(report['status']=='ROUND_OBSERVATION_COMPLETE','INVALID_SC25A_REPORT')
    out=[]
    for gain in (1,20,*GAINS):
        vals=[];clipped=0
        for case in report['details']:
            p=case['mathProbabilityX']; rows=[D.readout(p,s['margins'],gain) for s in case['samples']]
            agg={a:D.bounded_signal(p,statistics.mean(r[a]['signal'] for r in rows)) for a in ARMS}
            vals.append(D.contrast(agg)['separationPP']);clipped+=any(abs(v['requestedShift']-v['appliedShift'])>1e-12 for v in agg.values())
        out.append(dict(gain=gain,meanSeparationPP=statistics.mean(vals),clippedPairs=clipped,pairs=len(vals)))
    return out


def outcome_deltas(game,base):
    A.need(game['turns']==base['turns'],'MATCHED_HORIZON_DRIFT')
    return [dict(round=i+1,phase=phase_for(i),subject={k:t['totals'][0][k]-b['totals'][0][k] for k in METRICS},
        rivals=[{k:x[k]-y[k] for k in METRICS} for x,y in zip(t['totals'][1:],b['totals'][1:])]) for i,(t,b) in enumerate(zip(game['ticks'],base['ticks']))]


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',action='store_true')
    p.add_argument('--smoke-routing',action='store_true',help='Explicitly accept one round per phase and experimental forecast channels, not native boundaries.')
    p.add_argument('--rows',nargs='+',type=int,default=[16,32,33,34])
    p.add_argument('--all',action='store_true',help='Execute all 32 orthogonal rows and both double-all supplements.')
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--precheck-only',action='store_true')
    mode.add_argument('--start-game',action='store_true',help='Run a fresh configured research game only after a successful 20x precheck. No production launch.')
    for key,value in DEFAULT_DIALS.items():p.add_argument('--'+key,type=float,default=value)
    p.add_argument('--gain',type=float,default=20.)
    p.add_argument('--target-pp',type=float,help='Requested composed mean separation in every phase (pp).')
    for k in FACTORS[:5]:p.add_argument('--target-'+k,type=float,help='Requested isolated channel mean separation (pp).')
    for k in PHASES:p.add_argument('--target-composed-'+k,type=float,help='Override composed target for this phase (pp).')
    p.add_argument('--calibration-tolerance-pp',type=float,default=Q.TOLERANCE)
    p.add_argument('--calibration-report',type=Path,help='Offline calibration of an existing SC25B precheck report; no GPU.')
    p.add_argument('--double-everything',action='store_true',help='Double all five selected temporal strengths; gain is independently configured.')
    p.add_argument('--seed',type=int,default=A.SEED);p.add_argument('--scenario',choices=G.SCENARIOS,default='directed');p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4);p.add_argument('--calibrate',type=Path)
    a=p.parse_args(argv)
    requested={k:getattr(a,'target_'+k) for k in FACTORS[:5] if getattr(a,'target_'+k) is not None}
    composed={k:getattr(a,'target_composed_'+k) if getattr(a,'target_composed_'+k) is not None else a.target_pp for k in PHASES}
    composed={k:v for k,v in composed.items() if v is not None}
    if requested and composed:p.error('Choose isolated channel targets OR composed phase targets, not both')
    if not all(math.isfinite(v) and 0<=v<=100 for v in [*requested.values(),*composed.values()]):p.error('Targets must be finite percentage points in 0..100')
    if not math.isfinite(a.calibration_tolerance_pp) or not 0<a.calibration_tolerance_pp<=10:p.error('Calibration tolerance must be in (0,10] pp')
    if (requested or composed) and not (a.start_game or a.precheck_only or a.calibration_report):p.error('Targets require --start-game, --precheck-only or --calibration-report')
    matrix=validate_design(design());ids=list(range(1,35)) if a.all else a.rows
    if len(set(ids))!=len(ids) or not set(ids)<=set(range(1,35)):p.error('Unique rows 1..34 required')
    dials={k:getattr(a,k)*(2 if a.double_everything else 1) for k in FACTORS[:5]}
    try:supplemental=extra_rows(dials,a.gain)
    except ValueError as e:p.error(str(e))
    rows={r['id']:r for r in [*matrix,*supplemental]}
    if a.calibration_report:
        old=json.loads(a.calibration_report.read_text(encoding='utf-8-sig'))
        pre=next(r for r in old['runs'] if r['row'] and r['row']['id']==35)
        A.need(old['precheck']['status']=='PASS','SOURCE_PRECHECK_FAILED')
        result=Q.calibrate(pre,dials,requested,composed,a.calibration_tolerance_pp)
        print(json.dumps(result,indent=2,allow_nan=False));return int(result['status']!='PASS')
    # One selected configuration at fixed gain, first; no production start.
    # The actual selected game starts from the original seed, not the endpoint.
    order=[35] if a.precheck_only else [35,36] if a.start_game else [35,None,*ids]
    plan=dict(schema='nanojev.sc25b.temporal-smoke.v2',seed=a.seed,scenario=a.scenario,turns=3,width=4,design=matrix,supplemental=supplemental,liveRows=order,settings=dict(dials=dials,gain=a.gain,precheckGain=PRECHECK_GAIN),phaseRouting='explicit smoke fixture, one round each; not native phase authority',horizonRouting='native forecast checkpoints 1 and 1..4; experimental prompts, not native horizon dispatch',composition='mean active weighted channel contrasts, phase neutral anchor; doubled weights double raw contrasts',W=list(D.W),sample='first supported eligible pair each round; all L32 and supplemental rows shadow-scored at that state',operationalIntegration='SC25A equal mean of bounded signals',rawIntegral='trapezoid weights 1,2,2,2,1 / 8',expectedCalls=274*len(order),trainingSteps=0,qualification=False,productionAdmitted=False)
    plan['inverseCalibration']=dict(channelTargets=requested,composedTargets=composed,tolerancePP=a.calibration_tolerance_pp,referenceTargetsPP=list(Q.BRACKETS),gainSweep=list(Q.TRAIN),model='quadratic least squares; verified local quadratic fallback',required=True)
    if a.calibrate:plan['calibration']=calibrate(json.loads(a.calibrate.read_text(encoding='utf-8-sig')))
    if not a.run:print(json.dumps(plan,indent=2));return 0
    if not a.smoke_routing:p.error('Native phase/horizon sources not bound: use --smoke-routing explicitly for this disposable smoke fixture')
    root=ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}';root.mkdir(parents=True);report=dict(status='BLOCKED',plan=plan,runs=[],precheck=dict(status='NOT_RUN',gain=PRECHECK_GAIN,settings=dials),qualification=False,productionAdmitted=False,whitelistModified=False);reader=None
    H.save(root/'plan.json',plan);H.save(root/'report.json',report)
    try:
        report['nativeLaw']=B.S.law_hashes();report['mathematicalSources']=X.P.source_hashes()|X.source_hashes();report['runnerSources']={Path(m.__file__).name:C.sha(Path(m.__file__)) for m in (A,D,C,H,X,G,Q)}|{Path(__file__).name:C.sha(Path(__file__))}
        base=G.campaign(root/'math',a.scenario,a.seed,3,4,'math',planner=X.planner_for('relative'));A.need(base['modelCalls']==0 and base['replayTransitions']==57,'MATH_CONTROL_DRIFT');initial=json.loads((root/'math/initial.json').read_text(encoding='utf-8'))
        report['math']={k:v for k,v in base.items() if k!='finalState'};H.save(root/'report.json',report)
        reader=A.load_reader(a);report['identity']=reader.identity
        for rid in order:
            if rid!=35:
                A.need(report['precheck']['status']=='PASS','PRECHECK_REQUIRED')
                A.need(report['inverseCalibration']['status']=='PASS','CALIBRATION_REQUIRED')
            name={35:'precheck-20x',36:'configured-game',33:'double-33x',34:'double-89x',None:'neutral'}.get(rid,f'row-{rid:02}' if rid is not None else 'neutral')
            if rid==35:
                report['precheck']['status']='RUNNING';H.save(root/'report.json',report)
            r=native_run(reader,root/name,a.seed,a.scenario,None if rid is None else rows[rid],matrix,initial,control=rid is None,supplemental=supplemental)
            r['name']=name;r['outcomeDeltas']=outcome_deltas(r['game'],base);r['replay']=f'{name}/game/records.jsonl';report['runs'].append(r);report['modelCalls']=reader.calls
            if rid==35:
                passed=precheck_pass(r,base)
                report['precheck'].update(status='PASS' if passed else 'FAIL',receipt=r['replay'],final=r['game']['final'],baseline=base['final'],outcomeDeltas=r['outcomeDeltas'],modelCalls=r['modelCalls'])
                print('SC25B PRECHECK',report['precheck']['status'],'gain',PRECHECK_GAIN,flush=True)
                if passed:
                    print('SC25B CALIBRATION fitting raw precheck samples',flush=True)
                    q=Q.calibrate(r,dials,requested,composed,a.calibration_tolerance_pp)
                    report['inverseCalibration']=q
                    rows[36].update(channelGains=q['channelGains'],phaseGains=q['phaseGains'])
                    # Supplemental rows share the row object; persist effective settings.
                    report['configuredCalibrationRow']=rows[36]
                    for key,fit in q['curves'].items():
                        print('SC25B CALIBRATION',key,[(t['targetPP'],t['status'],t['gain']) for t in fit['targets']],flush=True)
                    print('SC25B CALIBRATION',q['status'],flush=True)
            elif rid==36:
                report['calibrationObserved']=Q.observed(r,report['inverseCalibration'],rows[36])
                print('SC25B CALIBRATION OBSERVED',report['calibrationObserved']['status'],flush=True)
            H.save(root/'report.json',report)
            from tools.nanojev_sc25b_replay import publish
            publish(root,report)
            if rid==35:
                A.need(passed,'PRECHECK_FAILED')
                A.need(report['inverseCalibration']['status']=='PASS','CALIBRATION_TARGET_UNVERIFIED')
        A.need(reader.calls==plan['expectedCalls'],'TOTAL_CALL_ACCOUNTING_DRIFT')
        if not (a.precheck_only or a.start_game) and set(range(1,33))<=set(ids):
            by={r['row']['id']:r for r in report['runs'] if r['row'] is not None}
            report['closedLoopFactorialEffects']=[dict(round=i+1,phase=phase_for(i),subject={k:factorial_effects(matrix,{rid:by[rid]['outcomeDeltas'][i]['subject'][k] for rid in range(1,33)}) for k in METRICS}) for i in range(3)]
        report['status']='SMOKE_COMPLETE';report['nativeTemporalBinding']=False
    except Exception as e:
        if report['precheck']['status']=='RUNNING':report['precheck']['status']='BLOCKED'
        report.update(status='PARTIAL_BLOCKED' if report['runs'] or 'math' in report else 'BLOCKED',error=f'{type(e).__name__}: {e}',modelCalls=reader.calls if reader else 0)
        print('SC25B BLOCKER',report['error'],flush=True)
    H.save(root/'report.json',report)
    if 'math' in report:
        from tools.nanojev_sc25b_replay import publish
        publish(root,report)
    print('SC25B RESULT',report['status'],'calls',report.get('modelCalls',0),'REPORT',root/'report.json',flush=True)
    return int(report['status']!='SMOKE_COMPLETE')

if __name__=='__main__':raise SystemExit(main())
