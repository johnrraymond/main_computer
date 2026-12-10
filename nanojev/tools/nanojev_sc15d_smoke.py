"""SC15D: matched SC15C replay, objective admission and shared-prefix bakeoff.
The rejected historical realization is benchmarked only, never admitted as a new
strategic candidate. Reuse the original executor and model scoring authority.
"""
from __future__ import annotations
import argparse, contextlib, json, re, subprocess, time, traceback, zipfile
from pathlib import Path
from tools import nanojev_sc15c_smoke as C
from tools.sc15d_objective import SupplyObjective, path_bound, progress, compact_transient
from tools.nanojev_sc14a_industrial_diagnostic import need, digest, read_campaign
HERE=Path(__file__).resolve().parent
BASELINE='4008a58feae0d24b5f0469fe280c9b9b01d01f0b10b85d73d652d358565177b9'
SC15C_ADAPTER='08eac30546379a96cb8ffa8bd003a1bdaec4c9455c408ecd40343a2935e0273d'


def read_baseline(path, replay_dir):
    need(C.sha(path)==BASELINE,'SC15C_ARCHIVE_DRIFT');replay_dir.mkdir()
    with zipfile.ZipFile(path) as z:
        need(z.testzip() is None,'SC15C_ZIP_INTEGRITY')
        names=z.namelist();need(len(names)==len(set(names)),'DUPLICATE_MEMBER')
        files=sorted(n for n in names if re.fullmatch(r'step-\d{4}\.json',n));need(len(files)==47,'SC15C_CHECKPOINT_COUNT')
        for n in files:(replay_dir/n).write_bytes(z.read(n))
        summary,initial,review=[json.loads(z.read(n)) for n in ('summary.json','initial-valuation.json','interruption-valuation.json')]
    need(summary['status']=='PASS_SMOKE_EXECUTION' and C.verify_chain(replay_dir)==(47,summary['lastHash']),'SC15C_CHAIN_DRIFT')
    return summary,initial,review


def request(file, req):
    t=time.perf_counter();p=subprocess.run(['node',str(HERE/file)],input=json.dumps(req,allow_nan=False),encoding='utf8',capture_output=True,timeout=1800)
    need(p.returncode==0,'SC15D_FORECAST_REFUSED '+p.stderr[-6000:]);return json.loads(p.stdout),time.perf_counter()-t


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--math',type=Path,required=True);p.add_argument('--sc15c',type=Path,required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--base',type=Path,default=C.A.S.BASE);p.add_argument('--math-only',action='store_true');p.add_argument('--skip-replay',action='store_true');a=p.parse_args(argv)
    root=a.root.resolve();root.mkdir(parents=True,exist_ok=True);need(not any(root.iterdir()),'OUTPUT_NOT_EMPTY');started=time.perf_counter();r={'schema':'sc15d.objective-prefix-smoke.v1','status':'STARTED','scope':'matched historical diagnostic, not autonomous campaign; benchmark of rejected path is not strategic admission','seconds':{},'modelCalls':0};timing=r['seconds']
    def measured(label,fn):
        t=time.perf_counter()
        try:return fn()
        finally:timing[label]=time.perf_counter()-t
    def game(op,state,**kw):return C.B.game(op,state,**kw)
    try:
        old,initial,review=read_baseline(a.sc15c,root/'baseline-checkpoints');need(C.sha(a.math)==C.ARCHIVE and old['archiveSHA256']==C.ARCHIVE,'MATH_ARCHIVE_DRIFT')
        plan,origin,records=read_campaign(a.math);need(plan['law']==old['law']==C.A.S.law_hashes() and plan['runtimeSources']==C.A.source_hashes(),'LAW_OR_SOURCE_DRIFT')
        need(all(C.sha(HERE/n)==h for n,h in old['sources'].items() if n!='nanojev_sc15c_smoke.py'),'SC15C_SOURCE_DRIFT');need(C.sha(HERE/'nanojev_sc15c_smoke.py')==SC15C_ADAPTER,'ADAPTER_DRIFT')
        r['sources']={n:C.sha(HERE/n) for n in (*old['sources'],'sc15d_shared_forecast.js','sc15d_objective.py','nanojev_sc15d_smoke.py')};r['baselineSHA256']=BASELINE;r['law']=plan['law'];r['archiveSHA256']=C.ARCHIVE
        def step(i):return json.loads((root/'baseline-checkpoints'/f'step-{i:04d}.json').read_text(encoding='utf8'))['payload']
        state=step(0)['state'];need(digest(state)==digest(records[90][0]),'HISTORICAL_ROOT_DRIFT');actor=records[90][1]['decision']['actor'];polity=state['actors'][actor]['p'];caps=[n['id'] for n in origin['systems'] if n['owner']==polity and n['kind']=='capital'];objective=SupplyObjective(polity,15)
        first,second=initial['bundle'][0]['first'],initial['bundle'][0]['second'];need((first,second)==('route:13:14:energy:','route:14:15:energy:'),'REALIZATION_DRIFT')
        flow=measured('preflightFlow',lambda:game('flow',state,polity=polity))['flow'];pre=path_bound(objective,state,flow,[13,14,15]);r['objective']={'initialProgress':progress(objective,flow),'preflight':pre,'admitted':pre['status']!='PATH_INADEQUATE','physicalCompletion':'NOT_PROVEN'}
        # This exact path must be excluded from strategic admission for the
        # matched test. Unknown or newly adequate geometry requires a new case.
        need(pre['status']=='PATH_INADEQUATE','HISTORICAL_PREFLIGHT_DRIFT');C.write(root/'objective.json',r['objective'])
        def req(s,pairs,atomic=False):
            v=game('legal',s,actor=actor);return dict(state=s,actor=actor,variant='current',capitalIDs=caps,keys=v['keys'],stateHash=v['stateHash'],pairs=pairs,atomic=atomic,width=4)
        def bench(label,q,expected,expected_plan=None):
            ref,ref_time=request('sc15d_shared_forecast.js',dict(q,reuse=False));shared,shared_time=request('sc15d_shared_forecast.js',dict(q,reuse=True))
            need(ref['candidates']==expected==shared['candidates'],'FORECAST_PARITY '+label);need(shared['stateHash']==ref['stateHash']==q['stateHash'] and shared['observationHash']==ref['observationHash'],'ROOT_HASH_DRIFT')
            if expected_plan is not None:need(ref['atomic']==shared['atomic']==expected_plan,'ATOMIC_PLAN_PARITY')
            need(ref['stats']['hits']==0 and ref['stats']['captured']==0,'CONTROL_REUSED_PREFIX')
            stats=shared['stats'];base=shared['atomicStats'];delta={k:stats[k]-base[k] for k in stats};need(delta['hits']==2 and delta['reusedOrders']>0 and delta['reusedTicks']==2,'PREFIX_NOT_REUSED '+label)
            need(delta['executedOrders']+delta['reusedOrders']==sum(len(h['orders']) for x in expected for h in x['paths']),'ORDER_ACCOUNTING '+label)
            need(delta['executedTicks']+delta['reusedTicks']==sum(len(h['values']) for x in expected for h in x['paths']),'TICK_ACCOUNTING '+label)
            C.write(root/(label+'-forecasts.json'),shared);return shared,{'status':'EXACT_PARITY','controlProcessSeconds':ref_time,'controlInternalPairSeconds':ref['seconds']['pairs'],'controlInternalAtomicSeconds':ref['seconds']['atomic'],'controlPairWork':{k:ref['stats'][k]-ref['atomicStats'][k] for k in stats},'sharedProcessSecondsIncludingAtomicIfRequested':shared_time,'sharedInternalPairSeconds':shared['seconds']['pairs'],'sharedInternalAtomicSeconds':shared['seconds']['atomic'],'pairWork':delta,'branches':shared['branches'],'strategicAdmission':False if expected_plan is not None else None}
        q=req(state,[['bundle:AB',first,second]],True);initial_shared,bi=bench('initial',q,initial['bundle'],initial['atomicPlan']);r['initialBenchmark']=bi
        # Only atomic candidates are scored for strategic admission: the rejected
        # bundle is not included. Forced path replay is an independent control.
        committed=step(19)['state'];need(step(19)['event']['type']=='interrupt' and digest(committed)==digest(step(18)['state']),'COMMITTED_ROOT_DRIFT');w=review['arms'][0]['first'];q2=req(committed,[[x['name'],x['first'],x['second']] for x in review['arms']]);need(w==q2['keys'][0],'STOP_REFERENCE_DRIFT')
        shared,br=bench('interruption',q2,review['arms']);r['interruptionBenchmark']=br
        tr=dict(review['decision']['transient']);current=measured('committedFlow',lambda:game('flow',committed,polity=polity))['flow'];tr.update(objective={'polity':objective.polity,'target':objective.target,'good':objective.good},objectiveProgress=progress(objective,current),minimumCoverage=objective.minimum_coverage)
        vals=C.all_values(shared['candidates'],caps);need(vals==review['decision']['rawMathValues'],'INTERRUPTION_MATH_DRIFT')
        view=game('legal',committed,actor=actor);probe=game('apply',committed,actor=actor,key=second,keys=view['keys'],scores=[int(k==second) for k in view['keys']],stateHash=view['stateHash']);need(probe['receipt']['invariants'] is True and probe['receipt']['key']==second,'COST_PROBE_DRIFT');need(tr['remainingCost']['immediateCommerceCreditDelta']==committed['actors'][actor]['credits']-probe['state']['actors'][actor]['credits'],'COST_DRIFT')
        t=time.perf_counter();factory=contextlib.nullcontext(None) if a.math_only else C.A.S.frozen_model(a.base.resolve());influence=0. if a.math_only else 5.
        with factory as model:
            timing['modelLoad']=time.perf_counter()-t;atomic=initial_shared['atomic'];base=measured('atomicScoring',lambda:C.scores(atomic['keys'],atomic['deep'],caps,model,influence));r['modelCalls']+=base['modelCalls'];r['initialSelection']={'atomicWinner':base['winner'],'bundleAdmission':'REFUSED_PATH_INADEQUATE','historicalBundleBenchmarkOnly':True};C.write(root/'initial-scoring.json',base)
            arms=shared['candidates'];finals=[C.candidate(i,x) for i,x in enumerate(arms)];names=[x['name'] for x in arms];res=measured('interruptionScoring',lambda:C.scores(names,finals,caps,model,influence,tr,transient_encoder=compact_transient));r['modelCalls']+=res['modelCalls'];C.write(root/'compact-valuation.json',{'review':res,'transient':tr,'historicalReview':review['review']})
            r['promptExperiment']={'status':'NOT_RUN_MATH_ONLY' if a.math_only else 'EXPERIMENTAL_READOUT','normalWinner':res['winner'],'compactWinner':res.get('transientExperiment',{}).get('winner'),'historicalLongWinner':review['review']['transientExperiment']['winner'],'historicalLongPromptCharacters':[len(x[2]) for x in review['review']['transientExperiment']['prompts']]}
            if model is not None:
                ex=res['transientExperiment'];r['promptExperiment'].update(compactPromptCharacters=[len(x[2]) for x in ex['prompts']],gateActive=ex['gateActive'],compactScores=ex['scores'],historicalLongScores=review['review']['transientExperiment']['scores']);need(r['modelCalls']==model[3].calls,'MODEL_CALL_ACCOUNTING')
        final=step(46);r['objective']['finalProgress']=progress(objective,final['event']['flow']);r['replay']={'status':'NOT_RUN'}
        if not a.skip_replay:r['replay']=measured('independentReplay',lambda:C.replay(root/'baseline-checkpoints',game))
        r['status']='PASS_REFACTOR_SMOKE';r['qualification']={'objectiveAdmission':'STATIC_PATH_ONLY','prefixParity':'PASS','compactUnderstanding':'UNQUALIFIED','physicalCompletion':'NOT_PROVEN','reversalCost':'UNMEASURED','autonomousBundleSelection':'NOT_TESTED','replay':r['replay']['status']};timing['total']=time.perf_counter()-started;C.write(root/'summary.json',r);print('SC15D',json.dumps(r,allow_nan=False),flush=True)
    except Exception as exc:
        timing['total']=time.perf_counter()-started;r.update(status='FAIL',error=str(exc),traceback=traceback.format_exc());C.write(root/'failure.json',r);raise

if __name__=='__main__':main()
