"""SC27A: headless sequential reference for selectable scheduling policies."""
from __future__ import annotations
import argparse, json, math, os, platform, statistics, sys, time
from pathlib import Path
from tools import nanojev_sc26a_execution_smoke as E

T,S,A,G,X,H,Q=E.T,E.S,E.A,E.G,E.X,E.H,E.Q
ROOT=T.ROOT.parent/'SC27A-scheduling'
SCHEMA='nanojev.sc27a.schedule-baseline.v1'
POLICIES={'sequential':'REFERENCE','institutional':'PLANNED','civilization':'PLANNED',
          'rival':'PLANNED','global':'PLANNED','greedy':'PLANNED'}


def inventory():
    here=Path(__file__).resolve().parent
    names=('nanojev_sc19e_campaign.py','nanojev_sc25_game_smoke.py','nanojev_sc26a_execution_smoke.py',
           'nanojev_sc24_logit_pilot.py','nanojev_sc25b_temporal_smoke.py','nanojev_sc25_precheck_cache.py',
           'nanojev_sc14b_experiment.py','sc08b_runtime.py','nanojev_register_online_neural.py',Path(__file__).name)
    return dict(sources={n:S.C.sha(here/n) for n in names},policies=POLICIES,
        nativeOrder='actor=(offset+roundIndex)%18; six actions per polity; one economic tick',
        subject='SC20 relative math; SC26A strategic/execution expression when enabled',
        rivals='native opponent policies; zero model calls; no neural rival path in current campaign',
        nativeReader='SC24 Native.forward: batch dimension 1; final-token residual intervention',
        sampler='3 channels x 5 scales x 3 interventions x 2 orderings = 90 requests/pair',
        existingBatchHelpers=['sc08b_runtime.batch_predict (Wide head)',
            'nanojev_register_online_neural.extract_batched (hidden-state extraction)'],
        transitionRequirement='request anytime; handoff at safe commit/queue boundary; retain only exact compatible uncommitted work',
        noSchedulerWinner=True,runtimeSwitchingRequired=True,inferenceBatchingAndCommitOrderIndependent=True)


def write_row(path,row):
    with path.open('a',encoding='utf-8') as f:
        f.write(json.dumps(row,allow_nan=False,sort_keys=True)+'\n');f.flush()


def rows_at(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]


def stats(ns):
    if not ns:return None
    v=sorted(x/1e9 for x in ns)
    return dict(count=len(v),minSeconds=v[0],medianSeconds=statistics.median(v),
                p95Seconds=v[math.ceil(.95*len(v))-1],maxSeconds=v[-1],totalSeconds=sum(v))


def summarize(events,records,report):
    """Require a bijection between timing events and committed native receipts."""
    turns=report['turns'];actions=[e for e in events if e['kind']=='action']
    transitions=[e for e in events if e['kind'] in ('action','tick')]
    rounds=[e for e in events if e['kind']=='round']
    init=[e for e in events if e['kind']=='initial'];replay=[e for e in events if e['kind']=='replay']
    A.need(report['status']=='COMPLETE' and report['replayTransitions']==19*turns and
           len(records)==len(transitions)==19*turns and len(actions)==18*turns and
           len(rounds)==turns and len(init)==len(replay)==1 and replay[0]['transitions']==len(records),
           'SC27_TIMING_COVERAGE')
    for i,(e,r) in enumerate(zip(transitions,records),1):
        A.need(e['step']==i and e['kind']==r['kind'] and e['round']==(i-1)//19+1,'SC27_RECEIPT_ORDER')
        if e['kind']=='action':
            A.need(e['actor']==r['actor']==((i-1)%19+(i-1)//19)%18 and e['key']==r['key'] and e['polity']==e['actor']//6,'SC27_ACTION_IDENTITY')
            A.need(e['elapsedNs']==e['decisionNs']+e['commitNs']+e['recordNs'] and e['planningNs']+e['scoringNs']<=e['decisionNs'],'SC27_TIME_ACCOUNTING')
            A.need(e['modelCalls']==0 if e['polity'] else e['modelCalls']>=0,'SC27_RIVAL_INFERENCE_DRIFT')
    A.need(all(e['elapsedNs']>=0 and e['sinceStartNs']>=e['elapsedNs'] for e in events)
           and all(a['sinceStartNs']<=b['sinceStartNs'] for a,b in zip(events,events[1:])), 'SC27_CLOCK_DRIFT')
    A.need(sum(e['modelCalls'] for e in actions)==report['modelCalls'],'SC27_MODEL_CALL_ACCOUNTING')
    by_polity={}
    for p in range(3):
        pa=[e for e in actions if e['polity']==p];per_round=[];spans=[]
        for t in range(1,turns+1):
            aa=[e for e in pa if e['round']==t];A.need(len(aa)==6,'SC27_ACTION_BUDGET')
            per_round.append(sum(e['elapsedNs'] for e in aa))
            spans.append(aa[-1]['sinceStartNs']-(aa[0]['sinceStartNs']-aa[0]['elapsedNs']))
        by_polity[str(p)]=dict(policyPath=pa[0]['policyPath'],modelCalls=sum(e['modelCalls'] for e in pa),
            institutionalAction=stats([e['elapsedNs'] for e in pa]),activeTurn=stats(per_round),firstToLastTurn=stats(spans),
            decision=stats([e['decisionNs'] for e in pa]),planning=stats([e['planningNs'] for e in pa]),
            scoring=stats([e['scoringNs'] for e in pa]),commit=stats([e['commitNs'] for e in pa]))
    elapsed=sum(e['elapsedNs'] for e in rounds)/1e9;A.need(elapsed>0,'SC27_ZERO_ROUND_TIME')
    return dict(status='REFERENCE_MEASURED',scheduler='sequential',actions=len(actions),ticks=turns,
        modelCalls=report['modelCalls'],initialSeconds=init[0]['elapsedNs']/1e9,firstActionSeconds=actions[0]['sinceStartNs']/1e9,
        firstActionAfterInitializationSeconds=(actions[0]['sinceStartNs']-init[0]['sinceStartNs'])/1e9,
        replayVerificationSeconds=replay[0]['elapsedNs']/1e9,round=stats([e['elapsedNs'] for e in rounds]),
        committedActionsPerSecond=len(actions)/elapsed,roundsPerMinute=60*turns/elapsed,
        tick=stats([e['elapsedNs'] for e in transitions if e['kind']=='tick']),polity=by_polity,
        fastestObservedCivilizationActiveTurnSeconds=min(p['activeTurn']['minSeconds'] for p in by_polity.values()),
        meanObservedRoundSeconds=elapsed/turns,steadyStateScope='measured native rounds; excludes initialization, model load, precheck and replay; no pacing',
        speedAdmission=False,nativeReplay='PASS')


class TimedReader:
    """Observe the retained reader; donor preparation internally performs two forwards."""
    def __init__(self,reader,path):
        self.reader,self.path=reader,path
        self.cuda=reader.torch.cuda if str(reader.device).startswith('cuda') else None
        if self.cuda is not None:self.cuda.synchronize();self.cuda.reset_peak_memory_stats()
        self.initialMemory=self.memory()

    def __getattr__(self,key):return getattr(self.reader,key)

    def memory(self):
        if self.cuda is None:return None
        return dict(allocatedBytes=self.cuda.memory_allocated(),reservedBytes=self.cuda.memory_reserved(),
                    peakAllocatedBytes=self.cuda.max_memory_allocated(),peakReservedBytes=self.cuda.max_memory_reserved())

    def invoke(self,kind,fn,**detail):
        if self.cuda is not None:self.cuda.synchronize()
        started=time.perf_counter_ns();before=self.reader.calls
        result=fn()
        if self.cuda is not None:self.cuda.synchronize()
        write_row(self.path,dict(kind=kind,elapsedNs=time.perf_counter_ns()-started,modelCalls=self.reader.calls-before,**detail))
        return result

    def forward(self,question,level=0,capture=False):
        return self.invoke('forward',lambda:self.reader.forward(question,level,capture=capture),promptSHA256=H.digest(question),level=level,capture=capture)

    def prepare(self):return self.invoke('prepare',self.reader.prepare)
    def assert_frozen(self):return self.reader.assert_frozen()

    def summary(self,game_calls,total_calls):
        rows=rows_at(self.path) if self.path.exists() else []
        A.need(sum(r['modelCalls'] for r in rows)==total_calls,'SC27_READER_CALL_ACCOUNTING')
        ordinary=[r for r in rows if r['kind']=='forward'];prep=[r for r in rows if r['kind']=='prepare']
        restore=total_calls-game_calls;A.need(0<=restore<=len(ordinary),'SC27_RESTORATION_COUNT')
        live=ordinary[:len(ordinary)-restore];rest=ordinary[len(ordinary)-restore:]
        measured=sum(r['elapsedNs'] for r in live+prep)/1e9
        return dict(forward=stats([r['elapsedNs'] for r in live]),donorPreparation=stats([r['elapsedNs'] for r in prep]),
            restoration=stats([r['elapsedNs'] for r in rest]),gameplayCalls=game_calls,restorationCalls=restore,
            gameplayRequestsPerSecond=game_calls/measured if measured else None,
            initialMemory=self.initialMemory,finalAndPeakMemory=self.memory())


def workload_index(folder, inference_path, arm):
    """Bind the existing actual SC25 prompt/logit artifacts for the frozen sweep.
    No regenerated prompts or additional inference; no fixture admission implied.
    """
    contexts=sorted((folder/'contexts').glob('*.json'))
    predictions=folder/'predictions.jsonl'
    pairs=sum(len(d['pairs']) for d in arm['decisions'])
    A.need(len(contexts)==pairs,'SC27_CONTEXT_COUNT')
    if not pairs:
        A.need(not predictions.exists(),'SC27_UNEXPECTED_PREDICTIONS')
        return dict(status='NO_SAMPLED_PAIRS',pairs=0,requests=0)
    expected={}
    for path in contexts:
        data=json.loads(path.read_text(encoding='utf-8'));cid=data['case']['id']
        A.need(path.stem==cid,'SC27_CONTEXT_IDENTITY')
        for channel,entries in data['prompts'].items():
            for entry in entries:
                for reverse,label in ((False,'forward'),(True,'reverse')):
                    for name,level in S.D.ARMS.items():
                        key=(cid,channel,entry['W'],name,reverse)
                        A.need(key not in expected,'SC27_DUPLICATE_REQUEST')
                        expected[key]=(H.digest(entry[label]),level)
    rows=rows_at(predictions)
    forwards=[r for r in rows_at(inference_path) if r['kind']=='forward']
    restoration=len(arm['restoration'])
    forwards=forwards[:len(forwards)-restoration]
    A.need(len(rows)==len(forwards)==len(expected)==90*pairs,'SC27_WORKLOAD_COVERAGE')
    for r,f in zip(rows,forwards):
        key=(r['id'],r['channel'],r['W'],r['arm'],r['reverse'])
        A.need(key in expected and expected.pop(key)==(r['promptSHA256'],f['level']) and
               f['promptSHA256']==r['promptSHA256'],'SC27_WORKLOAD_BINDING')
    A.need(not expected,'SC27_UNMATCHED_REQUEST')
    paths=[*contexts,predictions,folder/'intervention.json',folder/'decisions.json',inference_path]
    return dict(status='FROZEN_WORKLOAD_RECORDED',pairs=pairs,requests=len(rows),
                files={p.relative_to(folder.parent).as_posix():S.C.sha(p) for p in paths},
                scope='subject only; existing exact prompts and sequential logits; excludes donor preparation and restoration')


def run(args,root,plan):
    root.mkdir(parents=True,exist_ok=False);H.save(root/'benchmark-plan.json',plan)
    result=dict(schema=SCHEMA,status='RUNNING',plan=plan,campaigns={},stages=[],qualifiedSchedulers=[],
                runtimeSchedulerSwitchingImplemented=False,productionAdmitted=False)
    H.save(root/'benchmark-report.json',result)
    stage_started=time.perf_counter_ns();current_stage=None
    def stage(name):
        nonlocal stage_started,current_stage
        now=time.perf_counter_ns()
        if current_stage is not None:result['stages'].append(dict(stage=current_stage,seconds=(now-stage_started)/1e9))
        current_stage=name;stage_started=now;H.save(root/'benchmark-report.json',result)
        print('SC27A STAGE',name,flush=True)
    def factory(name):
        path=root/f'{name}-timings.jsonl'
        return lambda row:write_row(path,row)
    def consume(name,folder,game):
        result['campaigns'][name]=summarize(rows_at(root/f'{name}-timings.jsonl'),rows_at(folder/'records.jsonl'),game)
        H.save(root/'benchmark-report.json',result)
        print('SC27A MEASURED',name,'actions/sec',result['campaigns'][name]['committedActionsPerSecond'],flush=True)
    try:
        result['nativeLaw']=S.B.S.law_hashes();result['mathematicalSources']=X.P.source_hashes()|X.source_hashes()
        if args.mode=='math':
            stage('MATCHED_CONTROL')
            game=G.campaign(root/'math',args.scenario,args.seed,args.turns,4,'math',planner=X.planner_for('relative'),on_timing=factory('math'))
            consume('math',root/'math',game)
        else:
            def runner(reader,folder,initial,seed,scenario,turns,row,mode,pair_limit):
                result['runtimeIdentity']=T.PC.runtime_identity(reader,args)
                timed=TimedReader(reader,root/f'{mode}-inference-timings.jsonl')
                def policy(d,inc,phase,turn,sampler,row,limit):
                    return E.select(d,inc,phase,turn,sampler,row,limit,mode=mode,settings=plan['institutionArms'],targets=plan['targetsPP'])
                arm=T.run_arm(timed,folder,initial,seed,scenario,turns,row,mode,pair_limit,decision_policy=policy,on_timing=factory(mode))
                consume(mode,folder/'game',arm['game'])
                result['campaigns'][mode]['inference']=timed.summary(arm['game']['modelCalls'],arm['modelCalls'])
                result['campaigns'][mode]['frozenWorkload']=workload_index(folder,timed.path,arm)
                H.save(root/'benchmark-report.json',result);return arm
            rc=T.execute(args,root,plan,campaign_runner=runner,summary_fn=E.summarize,final_check=E.final_check,
                         source_modules=(E,sys.modules[__name__]),progress=stage,timing_factory=factory,publish_replay=False)
            source=json.loads((root/'report.json').read_text(encoding='utf-8'))
            result['precheck']=source.get('precheck');result['modelIdentity']=source.get('identity');result['calibration']=source.get('calibration');result['totalModelCalls']=source['modelCalls']
            if 'math' in source:consume('math',root/'math',source['math'])
            A.need(rc==0,'SC27_NEURAL_REFERENCE_BLOCKED: '+str(source.get('error','unknown')))
        result['status']='REFERENCE_COMPLETE'
    except Exception as exc:
        result.update(status='PARTIAL_BLOCKED' if result['campaigns'] else 'BLOCKED',error=f'{type(exc).__name__}: {exc}')
    finally:
        stage('FINISHED');H.save(root/'benchmark-report.json',result)
        print('SC27A RESULT',result['status'],'REPORT',root/'benchmark-report.json',flush=True)
    return int(result['status']!='REFERENCE_COMPLETE')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',action='store_true');p.add_argument('--smoke-routing',action='store_true')
    p.add_argument('--mode',choices=('math','neural'),default='math');p.add_argument('--turns',type=int,default=3)
    p.add_argument('--seed',type=int,default=A.SEED);p.add_argument('--scenario',choices=G.SCENARIOS,default='directed')
    p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4);p.add_argument('--pairs-per-decision',type=int,default=1)
    p.add_argument('--target-pp',type=float,default=33.)
    for phase in S.PHASES:p.add_argument('--target-composed-'+phase,type=float,default=51. if phase=='endgame' else None)
    p.add_argument('--institution',action='append',default=[],metavar='ROLE=STRATEGIC,EXECUTION')
    p.add_argument('--calibration-tolerance-pp',type=float,default=Q.TOLERANCE)
    for k in S.FACTORS[:5]:p.add_argument('--'+k,type=float,default=1.)
    a=p.parse_args(argv)
    targets={k:getattr(a,'target_composed_'+k) for k in S.PHASES};targets={k:a.target_pp if v is None else v for k,v in targets.items()}
    settings={r:('plus','plus') for r in E.ROLES};seen=set()
    for item in a.institution:
        role,sep,value=item.partition('=');arms=tuple(value.split(','))
        if not sep or role not in settings or role in seen or len(arms)!=2 or not set(arms)<=set(E.ARMS):p.error('Invalid or repeated --institution '+item)
        settings[role]=arms;seen.add(role)
    if not (1<=a.turns<=30 and (a.mode=='math' or a.turns>=3) and 1<=a.pairs_per_decision<=4 and a.threads>=1 and
            all(math.isfinite(x) and 0<=x<=100 for x in targets.values()) and 0<a.calibration_tolerance_pp<=10):
        p.error('Invalid bounded reference settings (neural requires >=3 rounds)')
    a.arms=['combined'];dials={k:getattr(a,k) for k in S.FACTORS[:5]}
    try:S.configured_row(36,20.,dials,'game')
    except ValueError as exc:p.error(str(exc))
    phases=[T.phase_at(i,a.turns) for i in range(a.turns)] if a.turns>=3 else None
    plan=dict(schema=SCHEMA,mode=a.mode,scheduler='sequential',seed=a.seed,scenario=a.scenario,turns=a.turns,width=4,
        arms=a.arms,pairsPerDecision=a.pairs_per_decision,dials=dials,targetsPP=targets,
        precheckGain=20,calibrationTolerancePP=a.calibration_tolerance_pp,phaseRouting='explicit research thirds, not native phase authority',phaseByRound=phases,
        horizonRouting='retained SC25B channels',W=list(S.D.W),institutionArms=settings,
        device=a.device,threads=a.threads,host=dict(platform=platform.platform(),python=platform.python_version(),machine=platform.machine(),processor=platform.processor(),logicalCPUs=os.cpu_count()),
        inventory=inventory(),trainingSteps=0,productionAdmitted=False,qualification=False)
    if not a.run:print(json.dumps(plan,indent=2));return 0
    if a.mode=='neural' and not a.smoke_routing:p.error('Neural reference requires explicit --smoke-routing')
    root=ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}'
    return run(a,root,plan)

if __name__=='__main__':raise SystemExit(main())
