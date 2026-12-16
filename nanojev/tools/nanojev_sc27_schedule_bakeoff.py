"""SC27B–G headless batch sweep, policy characterization, live qualification.
Run on the target hardware. No simulated measurements are admitted.
"""
from __future__ import annotations
import argparse,json,time,hashlib
from pathlib import Path
from tools import nanojev_sc27a_schedule_bakeoff as B
from tools import sc27_scheduler as M
E,T,S,A,G,H=B.E,B.T,B.S,B.A,B.G,B.H


def workload(folder,run):
    contexts={p.stem:json.loads(p.read_text(encoding='utf-8')) for p in (folder/'contexts').glob('*.json')}
    owners={p['id']:(d['actor'],d['round'],p['expressionStage']) for d in run['decisions'] for p in d['pairs']}
    A.need(set(contexts)==set(owners),'SC27_CONTEXT_COVERAGE')
    items=[];seen=set()
    for r in B.rows_at(folder/'predictions.jsonl') if contexts else []:
        c=contexts[r['id']];a,t,stage=owners[r['id']];w=r['W'];ch=r['channel'];rev=r['reverse'];arm=r['arm']
        entry=next(x for x in c['prompts'][ch] if x['W']==w);q=entry['reverse' if rev else 'forward'];key=(r['id'],ch,w,arm,rev)
        A.need(key not in seen and H.digest(q)==r['promptSHA256'],'SC27_PROMPT_BINDING');seen.add(key)
        items.append(dict(index=len(items),actor=a,round=t,stage=stage,request=(q,S.D.ARMS[arm]),expected=r))
    A.need(len(items)==90*len(contexts),'SC27_WORKLOAD_COVERAGE')
    return items,contexts


def parity(items,results,contexts,run,records):
    maxlog=maxmass=maxpp=0.;channels={};identity=True
    for i in items:
        old=i['expected'];new=results[i['index']]
        identity &= all(old[k]==new[k] for k in ('inputSHA256','labelTokenIDs'))
        maxlog=max(maxlog,*[abs(a-b) for a,b in zip(old['logits'],new['logits'])]);maxmass=max(maxmass,abs(old['choiceProbabilityMass']-new['choiceProbabilityMass']))
        a,b=new['logits'];channels.setdefault(old['id'],{}).setdefault(old['channel'],{}).setdefault(old['W'],{}).setdefault(old['arm'],[]).append(b-a if old['reverse'] else a-b)
    decisions={(r['detail']['experimental']['round'],r['actor']):r['detail']['mathScores'] for r in records if r['kind']=='action' and r['actor']<6}
    choices=0;stages=0;direction=True
    for d in run['decisions']:
        recomputed=[]
        for old in d['pairs']:
            c=contexts[old['id']];raw=channels[old['id']]
            reduced={ch:{w:{arm:sum(v)/2 for arm,v in arms.items()} for w,arms in ws.items()} for ch,ws in raw.items()}
            new=dict(c['case'],**S.evaluate(c['case'],reduced,run['row'],c['phase']),expressionStage=old['expressionStage'])
            maxpp=max(maxpp,abs(new['aggregate']['separationPP']-old['aggregate']['separationPP']))
            for arm in S.ARMS:
                a=new['aggregate']['arms'][arm]['probabilityY'];b=old['aggregate']['arms'][arm]['probabilityY']
                maxpp=max(maxpp,100*abs(a-b));direction &= (a>.5)==(b>.5)
            recomputed.append(new)
        for stage in d['stages']:
            if stage['arm']=='off':continue
            p=[x for x in recomputed if x['expressionStage']==stage['stage']]
            winner=A.choose(decisions[d['round'],d['actor']],stage['anchor'],p,stage['arm']);stages+=1;choices+=winner==stage['selected']
    return dict(inputIdentity=bool(identity),maxLogitError=maxlog,maxChoiceMassError=maxmass,maxProbabilityPPError=maxpp,directionParity=bool(direction),stageChoices=choices,stages=stages,
                passed=bool(identity and direction and maxlog<=M.LOGIT_TOL and maxmass<=M.LOGIT_TOL and maxpp<=M.PP_TOL and choices==stages))


def live_parity(folder,items,contexts,run,records):
    def key(r):return (r['id'],r['channel'],r['W'],r['arm'],r['reverse'])
    actual={key(r):r for r in B.rows_at(folder/'predictions.jsonl')}
    if len(actual)!=len(items):return False
    values={}
    for i in items:
        old=i['expected'];new=actual.get(key(old))
        if new is None or new['promptSHA256']!=old['promptSHA256']:return False
        values[i['index']]=new
    return parity(items,values,contexts,run,records)['passed']


def precheck_workload(folder,row):
    """Three complete paired comparisons from the already validated SC25 cache."""
    ds=json.loads((folder/'decisions.json').read_text(encoding='utf-8'))
    owners={d['case']['id']:d for d in ds if d['sampled']}
    contexts={p.stem:json.loads(p.read_text(encoding='utf-8')) for p in (folder/'contexts').glob('*.json')}
    A.need(len(owners)==3 and set(owners)==set(contexts) and {d['phase'] for d in owners.values()}==set(S.PHASES),'SC27_PRECHECK_SAMPLE_COVERAGE')
    items=[];seen=set()
    for r in B.rows_at(folder/'predictions.jsonl'):
        c=contexts[r['id']];d=owners[r['id']];w=r['W'];ch=r['channel'];rev=r['reverse'];arm=r['arm']
        q=next(x for x in c['prompts'][ch] if x['W']==w)['reverse' if rev else 'forward']
        key=(r['id'],ch,w,arm,rev)
        A.need(key not in seen and H.digest(q)==r['promptSHA256'],'SC27_PRECHECK_PROMPT_BINDING');seen.add(key)
        items.append(dict(index=len(items),actor=d['actor'],round=d['round'],stage='precheck',request=(q,S.D.ARMS[arm]),expected=r))
    expected={(k,ch,w,a,rev) for k in contexts for ch in S.CHANNELS for w in S.D.W for a in S.ARMS for rev in (False,True)}
    A.need(len(items)==270 and seen==expected,'SC27_PRECHECK_REQUEST_COVERAGE')
    return items,contexts


def frozen_parity(items,values,contexts,row):
    maxlog=maxmass=maxpp=0.;identity=True;directions=True;winners=True;channels={}
    for i in items:
        old=i['expected'];new=values[i['index']]
        identity &= all(old[k]==new[k] for k in ('inputSHA256','labelTokenIDs'))
        maxlog=max(maxlog,*[abs(a-b) for a,b in zip(old['logits'],new['logits'])]);maxmass=max(maxmass,abs(old['choiceProbabilityMass']-new['choiceProbabilityMass']))
        a,b=new['logits'];channels.setdefault(old['id'],{}).setdefault(old['channel'],{}).setdefault(old['W'],{}).setdefault(old['arm'],[]).append(b-a if old['reverse'] else a-b)
    for k,c in contexts.items():
        reduced={ch:{w:{a:sum(v)/2 for a,v in arms.items()} for w,arms in ws.items()} for ch,ws in channels[k].items()}
        prior={ch:{int(w):arms for w,arms in ws.items()} for ch,ws in c['channels'].items()}
        old=S.evaluate(c['case'],prior,row,c['phase']);new=S.evaluate(c['case'],reduced,row,c['phase'])
        maxpp=max(maxpp,abs(old['aggregate']['separationPP']-new['aggregate']['separationPP']))
        for a in S.ARMS:
            x=old['aggregate']['arms'][a]['probabilityY'];y=new['aggregate']['arms'][a]['probabilityY']
            maxpp=max(maxpp,100*abs(x-y));directions &= (x>.5)==(y>.5)
        winners &= old['winner']==new['winner']
    return dict(inputIdentity=bool(identity),maxLogitError=maxlog,maxChoiceMassError=maxmass,maxProbabilityPPError=maxpp,directionParity=bool(directions),pairWinnerParity=bool(winners),passed=bool(identity and directions and winners and maxlog<=M.LOGIT_TOL and maxmass<=M.LOGIT_TOL and maxpp<=M.PP_TOL))


def group_plan(items,policy,size):
    # Greedy live scope is a ready stage, not the whole campaign. Other
    # groupings are frozen-only. Exact ordered batch plans may share evidence.
    if size==1 and policy!='rival':return [[i] for i in items]
    if policy=='greedy':
        stages={}
        for i in items:stages.setdefault((i['round'],i['actor'],i['stage']),[]).append(i)
        return [g for stage in stages.values() for g in M.groups(stage,policy,size)]
    return M.groups(items,policy,size)


def batch_signature(groups):
    return H.digest([[i['index'] for i in g] for g in groups])


def read_json(p):return json.loads(p.read_text(encoding='utf-8'))


def manifest(folder):
    return {p.relative_to(folder).as_posix():S.C.sha(p) for p in sorted(folder.rglob('*')) if p.is_file()}


def sweep(reader,items,contexts,row,groups,folder):
    """Checkpoint after each successful GPU forward. Resume exact batch plan.
    Timing excludes report I/O; synchronized elapsed time includes tokenization.
    A failed batch is not counted or silently replayed with a different size.
    """
    folder.mkdir(parents=True,exist_ok=True);signature=batch_signature(groups);path=folder/'checkpoint.json'
    ck=read_json(path) if path.exists() else dict(signature=signature,batches=[],status='RUNNING')
    A.need(ck['signature']==signature and len(ck['batches'])<=len(groups),'SC27_CHECKPOINT_PLAN_DRIFT')
    values={};elapsed=0.;peak_a=peak_r=None
    for n,b in enumerate(ck['batches']):
        g=groups[n];A.need(b['indices']==[i['index'] for i in g] and len(b['values'])==len(g) and b['seconds']>0,'SC27_CHECKPOINT_COVERAGE')
        for i,v in zip(g,b['values']):values[i['index']]=v
        elapsed+=b['seconds'];peak_a=max(peak_a or 0,b['peakAllocatedBytes'] or 0) if b['peakAllocatedBytes'] is not None else None;peak_r=max(peak_r or 0,b['peakReservedBytes'] or 0) if b['peakReservedBytes'] is not None else None
    if ck['status'] in ('OOM','BLOCKED'):return ck['result']
    cuda=reader.torch.cuda if str(reader.device).startswith('cuda') else None
    print('SC27 SWEEP',folder.name,'resume',len(ck['batches']),'/',len(groups),'requests',len(values),'/',len(items),flush=True)
    for n in range(len(ck['batches']),len(groups)):
        g=groups[n];before=reader.calls
        try:
            if cuda is not None:cuda.synchronize();cuda.reset_peak_memory_stats()
            start=time.perf_counter();out=M.batch_forward(reader,[i['request'] for i in g])
            if cuda is not None:cuda.synchronize()
            seconds=time.perf_counter()-start
            A.need(len(out)==len(g)==reader.calls-before,'SC27_BATCH_ACCOUNTING')
            a=cuda.max_memory_allocated() if cuda is not None else None;r=cuda.max_memory_reserved() if cuda is not None else None
        except Exception as exc:
            if cuda is not None:cuda.empty_cache()
            status='OOM' if isinstance(exc,reader.torch.OutOfMemoryError) else 'BLOCKED'
            result=dict(status=status,requests=len(values),forwards=n,error=f'{type(exc).__name__}: {exc}')
            ck.update(status=status,result=result);H.save(path,ck);return result
        for i,v in zip(g,out):values[i['index']]=v
        elapsed+=seconds;peak_a=max(peak_a or 0,a) if a is not None else None;peak_r=max(peak_r or 0,r) if r is not None else None
        ck['batches'].append(dict(indices=[i['index'] for i in g],values=out,seconds=seconds,peakAllocatedBytes=a,peakReservedBytes=r));H.save(path,ck)
        # Avoid flooding the console on the sequential sample; at least one
        # update every 10 forwards, and every actual multi-prompt batch.
        if len(g)>1 or (n+1)%10==0 or n+1==len(groups):print('SC27 BATCH',folder.name,n+1,'/',len(groups),'requests',len(values),'/',len(items),'req/s',round(len(values)/elapsed,2),flush=True)
    A.need(len(values)==len(items),'SC27_FROZEN_RESULT_COVERAGE')
    p=frozen_parity(items,values,contexts,row)
    result=dict(status='PASS' if p['passed'] else 'PARITY_FAIL',requests=len(values),forwards=len(groups),seconds=elapsed,requestsPerSecond=len(values)/elapsed,parity=p,peakAllocatedBytes=peak_a,peakReservedBytes=peak_r)
    ck.update(status='COMPLETE',result=result);H.save(path,ck);return result


def run(args,root):
    from itertools import permutations
    root.mkdir(parents=True,exist_ok=True)
    targets=dict(beginning=33.,middle=33.,endgame=51.);settings={r:('plus','plus') for r in E.ROLES}
    args.arms=['sequential'];args.pairs_per_decision=args.pairs;args.calibration_tolerance_pp=T.Q.TOLERANCE
    phase_route=['beginning'] if args.turns==1 else [T.phase_at(i,args.turns) for i in range(args.turns)]
    plan=dict(schema='nanojev.sc27.bounded-bakeoff.v2',seed=args.seed,scenario=args.scenario,turns=args.turns,width=4,arms=args.arms,pairsPerDecision=args.pairs,dials=dict(S.DEFAULT_DIALS),targetsPP=targets,phaseByRound=phase_route,institutionArms=settings,batchSizes=args.batch_sizes,device=args.device,threads=args.threads)
    plan=json.loads(json.dumps(plan,allow_nan=False))
    path=root/'schedule-report.json';sources=M.sources()
    result=read_json(path) if path.exists() else dict(schema='nanojev.sc27.bakeoff.v1',status='RUNNING',sources=sources,plan=plan,frozen=[],campaigns={},blockedLive=M.BLOCKED,noWinner=True,admitted={},switches=[])
    A.need(result.get('sources')==sources and result.get('plan')==plan,'SC27_RESUME_PLAN_OR_SOURCE_DRIFT')
    def save():H.save(path,result)
    result['status']='RUNNING';result.pop('error',None);save()
    print('SC27 REPORT',path,flush=True)
    retained={}
    def select(d,inc,phase,turn,sampler,row,limit):return E.select(d,inc,phase,turn,sampler,row,limit,mode='combined',settings=settings,targets=targets)
    def prepared(reader,initial,row,report):retained.update(reader=reader,initial=initial,row=row,report=report)
    def attempt(name):
        parent=root/name;parent.mkdir(exist_ok=True)
        out=parent/f'attempt-{time.time_ns()}';out.mkdir();return out
    def campaign(policy,admitted=None,transition=False):
        # Preserve abandoned attempts; only a completed, hash-verified arm is reused.
        parent=root/'live'/policy;parent.mkdir(parents=True,exist_ok=True);done=parent/'complete.json'
        if done.exists():
            c=read_json(done);folder=parent/c['attempt'];A.need(c['files']==manifest(folder) and c['admitted']==admitted and c['transition']==transition,'SC27_LIVE_CHECKPOINT_DRIFT')
            print('SC27 LIVE REUSE',policy,flush=True);return read_json(folder/'arm.json'),B.rows_at(folder/'game/records.jsonl'),c['metrics'],folder
        folder=parent/f'attempt-{time.time_ns()}';runtime=M.Runtime(policy,admitted=admitted);events=[]
        # Rival actions have no model calls. Test both directed transitions
        # around actual native commits without paying for a fourth campaign.
        # Subject actions always use the measured policy.
        policies=list(runtime.admitted);seq=[p for pair in permutations(policies,2) for p in pair] if transition else []
        rival_index=0
        def begin(actor,t):
            nonlocal rival_index
            if seq and actor>=6:runtime.request(seq[rival_index%len(seq)]);rival_index+=1
            else:runtime.request(policy)
            runtime.begin(actor,t)
        def timing(e):events.append(e);runtime.timing(e)
        print('SC27 LIVE BEGIN',policy,'rounds',args.turns,flush=True)
        arm=T.run_arm(reader,folder,retained['initial'],args.seed,args.scenario,args.turns,retained['row'],policy,args.pairs,decision_policy=select,on_timing=timing,before_action=begin,sampler_factory=lambda r,p:M.Sampler(r,p,runtime),phase_route=phase_route)
        game=arm['game'];ds=arm['decisions']
        A.need(game['replayTransitions']==19*args.turns and all(t['invariants'] for t in game['ticks']) and len(ds)==6*args.turns and game['overrides']==sum(d['incumbent']!=d['appliedWinner'] for d in ds),'SC27_NATIVE_EXECUTION_DRIFT')
        A.need(all(d['appliedWinner'] in d['eligible'] and (d['securityEligible'] is None or d['appliedWinner'] in d['securityEligible']) for d in ds),'SC27_FINAL_FRONTIER_DRIFT')
        records=B.rows_at(folder/'game/records.jsonl');metrics=B.summarize(events,records,game);metrics.update(scheduler=policy,runtime=runtime.snapshot(),batchForwards=len(runtime.batches),batchedForwards=sum(b['size']>1 for b in runtime.batches),switches=runtime.events)
        H.save(folder/'schedule-timings.json',events);H.save(folder/'arm.json',arm);H.save(done,dict(attempt=folder.name,files=manifest(folder),metrics=metrics,admitted=admitted,transition=transition));return arm,records,metrics,folder
    try:
        # This uses the existing verified precheck cache, calibration and
        # model loader. It deliberately does NOT generate a matched campaign.
        prep=attempt('preparation')
        rc=T.execute(args,prep,plan,source_modules=(E,M),publish_replay=False,prepared_callback=prepared)
        A.need(rc==0,'SC27_PRECHECK_BLOCKED');reader=retained['reader'];row=retained['row'];identity=T.PC.runtime_identity(reader,args);A.need(identity is not None,'SC27_RUNTIME_IDENTITY_REQUIRED')
        binding=dict(runtimeIdentity=identity,nativeLaw=retained['report']['nativeLaw'],mathematicalSources=retained['report']['mathematicalSources'],row=row,precheckFiles=manifest(prep/'precheck-20x'))
        binding=json.loads(json.dumps(binding,allow_nan=False))
        if 'binding' in result:A.need(result['binding']==binding,'SC27_RESUME_EVIDENCE_DRIFT')
        else:result['binding']=binding
        result['runtimeIdentity']=identity;result['precheck']=retained['report']['precheck'];result['calibration']=retained['report']['calibration'];result['preparation']=str(prep.relative_to(root));save()
        items,contexts=precheck_workload(prep/'precheck-20x',row);result['frozenRequests']=len(items);result['frozenScope']='three complete retained SC25 precheck comparisons; one per phase; all 90 requests per pair; subject only';save()
        donor=reader.prepare();A.need(donor['deltaSHA256']==read_json(prep/'precheck-20x/intervention.json')['deltaSHA256'],'SC27_DONOR_DRIFT')
        # One exact ordered batch plan = one measurement, independent of the
        # label attached to it. Size 1 is the shared sequential timing sample.
        by={p:[] for p in M.POLICIES};frozen=[];measured={};stopped=set()
        for size in sorted(set([1,*args.batch_sizes])):
            for policy in ('institutional','greedy','civilization','global'):
                if policy in stopped:continue
                groups=group_plan(items,policy,size);sig=batch_signature(groups);folder=root/'sweeps'/sig
                if sig not in measured:measured[sig]=sweep(reader,items,contexts,row,groups,folder)
                else:print('SC27 ALIAS',policy,size,sig[:12],flush=True)
                p=dict(measured[sig],policy=policy,batchSize=size,batchPlanSHA256=sig,sharedMeasurement=str(folder.relative_to(root)))
                by[policy].append(p);frozen.append(p);result['frozen']=frozen;save();print('SC27 FROZEN',policy,size,p['status'],p.get('requestsPerSecond'),flush=True)
                if p['status']=='OOM':stopped.add(policy)
                if size==1:A.need(p['status']=='PASS','SC27_SEQUENTIAL_REFERENCE_DRIFT')
        result['frozen']=frozen+[dict(policy='rival',status='NOT_APPLICABLE_NO_RIVAL_NEURAL_REQUESTS',requests=0)];result['uniqueFrozenMeasurements']=len(measured);save()
        candidate={p:max([r for r in by[p] if r['status']=='PASS' and r['batchSize']>1],key=lambda r:r['requestsPerSecond'])['batchSize'] for p in ('institutional','greedy') if any(r['status']=='PASS' and r['batchSize']>1 for r in by[p])}
        admitted={'sequential':1}
        if candidate:
            ref,records,metrics,folder=campaign('sequential');result['campaigns']['sequential']=metrics;save();liveitems,livectx=workload(folder,ref)
            baseline=[(r['kind'],r.get('actor'),r.get('key'),r.get('summary',{}).get('stateHash')) for r in records]
            for policy,size in candidate.items():
                try:
                    r,rs,metrics,folder=campaign(policy,admitted=candidate,transition=True)
                    same=baseline==[(x['kind'],x.get('actor'),x.get('key'),x.get('summary',{}).get('stateHash')) for x in rs]
                    metrics['decisionAndTickParity']=same;metrics['batchSize']=size;metrics['liveNumericalParity']=same and live_parity(folder,liveitems,livectx,ref,records);result['campaigns'][policy]=metrics
                    if same and metrics['liveNumericalParity'] and metrics['batchedForwards']:admitted[policy]=size
                except Exception as exc:result['campaigns'][policy]=dict(status='BLOCKED',error=f'{type(exc).__name__}: {exc}')
                save()
            # Directed handoffs in the actual live native action stream, plus
            # targeted real inference at a handoff for each admitted direction.
            if len(admitted)>1:
                covered={(e['previous'],e['policy']) for p in admitted if p!='sequential' for e in result['campaigns'][p]['switches']}
                expected=set(permutations(admitted,2));checks=[]
                # Use two real requests, including both option orders; full
                # paired/calibrated parity has already been checked above.
                sample=items[:2]
                for a,b in sorted(expected):
                    runtime=M.Runtime(a,admitted=admitted);runtime.begin(sample[0]['actor'],0);runtime.request(b);A.need(runtime.active==a,'SC27_EARLY_SWITCH');runtime.begin(sample[0]['actor'],0)
                    vals=runtime.stage(reader,sample);ok=runtime.active==b and all(all(vals[i['index']][k]==i['expected'][k] for k in ('inputSHA256','labelTokenIDs')) and max(abs(x-y) for x,y in zip(vals[i['index']]['logits'],i['expected']['logits']))<=M.LOGIT_TOL and abs(vals[i['index']]['choiceProbabilityMass']-i['expected']['choiceProbabilityMass'])<=M.LOGIT_TOL for i in sample)
                    checks.append(dict(previous=a,policy=b,passed=ok));print('SC27 SWITCH',a,b,ok,flush=True)
                ok=expected<=covered and all(c['passed'] for c in checks)
                result['campaigns']['switching']=dict(liveNumericalParity=ok,allDirectedTransitions=expected<=covered,transitionCoverage=sorted([list(x) for x in covered]),targetedInference=checks,scope='native rival commit boundaries plus targeted real inference; no extra campaign')
                if not ok:admitted={'sequential':1}
        else:print('SC27 NO BATCH CANDIDATES; skipping live neural campaigns',flush=True)
        reader.assert_frozen();result['admitted']=admitted;result['status']='PARTIAL_SCOPE_QUALIFIED' if len(admitted)>1 else 'SEQUENTIAL_ONLY';save()
        if len(admitted)>1:
            profile=dict(schema='nanojev.sc27.admission.v1',sources=sources,runtimeIdentity=identity,nativeLaw=binding['nativeLaw'],mathematicalSources=binding['mathematicalSources'],admitted=admitted,report=str(path.resolve()),reportSHA256=hashlib.sha256(path.read_bytes()).hexdigest())
            M.PROFILE.parent.mkdir(parents=True,exist_ok=True);H.save(M.PROFILE,profile)
    except KeyboardInterrupt:
        result['status']='INTERRUPTED';save();print('SC27 INTERRUPTED — resume with --resume',str(root),flush=True);return 130
    except Exception as exc:result.update(status='BLOCKED',error=f'{type(exc).__name__}: {exc}');save()
    print('SC27 RESULT',result['status'],'REPORT',path,flush=True);return int(result['status'] not in ('PARTIAL_SCOPE_QUALIFIED','SEQUENTIAL_ONLY'))


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true');p.add_argument('--smoke-routing',action='store_true');p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4);p.add_argument('--turns',type=int,default=1,help='Live rounds per policy; default 1. Precheck remains three phases.');p.add_argument('--seed',type=int,default=A.SEED);p.add_argument('--scenario',choices=G.SCENARIOS,default='directed');p.add_argument('--pairs',type=int,default=1);p.add_argument('--batch-sizes',type=int,nargs='+',default=list(M.SIZES));p.add_argument('--resume',type=Path,help='Resume the exact run directory printed by SC27 REPORT.');a=p.parse_args(argv)
    if not (a.turns==1 or 3<=a.turns<=30) or not 1<=a.pairs<=4 or a.threads<1 or not a.batch_sizes or sorted(set(a.batch_sizes))!=a.batch_sizes or any(x not in M.SIZES for x in a.batch_sizes):p.error('Invalid sweep bounds')
    if not a.run:print(json.dumps(dict(policies=M.POLICIES,liveCandidates=M.LIVE,blockedLive=M.BLOCKED,batchSizes=a.batch_sizes,liveRounds=a.turns,frozenRequests=270,headless=True,noWinner=True),indent=2));return 0
    if not a.smoke_routing:p.error('Explicit --smoke-routing required')
    if a.resume is not None and not (a.resume/'schedule-report.json').is_file():p.error('Resume requires an existing SC27 bounded bakeoff run directory')
    return run(a,a.resume or M.ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}')

if __name__=='__main__':raise SystemExit(main())
