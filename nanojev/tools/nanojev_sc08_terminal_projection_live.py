"""Prospective terminal projection against exhaustive CUDA reference; never replace game policy."""
from __future__ import annotations
import argparse, os, subprocess, time, json
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_sc08_terminal_projection as P
from tools import nanojev_sc08b_competitive as B
from tools import nanojev_sc08b_research as S
from tools import nanojev_sc08_set1_honest_smoke as H
from tools import sc08b_runtime as U

SCHEMA='sc08b.terminal-projection.live.v1'
JS=Path(__file__).with_name('sc08_terminal_projection_live.js')

def emit(*a):print('SC08_TERMINAL_LIVE',*a,flush=True)
def need(x,m):
    if not x:raise H.Blocked(m)

def sealed(path,binding,payload=None):
    if path.exists():
        r=B.read(path);need(r['binding']==binding and r['hash']==H.digest(r['payload']),'RECEIPT_DRIFT '+str(path))
        if payload is not None:need(r['payload']==payload,'RECEIPT_CONFLICT '+str(path))
        return r['payload']
    if payload is None:return None
    H.write(path,{'binding':binding,'hash':H.digest(payload),'payload':payload});return payload

def forecast(state,cut,turns,methods):
    req={'state':state,'cut':cut,'turns':turns,'methods':methods}
    p=subprocess.run(['node',str(JS),str(H.LAB)],input=json.dumps(req,allow_nan=False),encoding='utf-8',capture_output=True,check=True,timeout=600)
    rows=json.loads(p.stdout)
    need([r['method'] for r in rows]==list(methods) and all(r['cut']==cut and r['final']['turn']==turns and r['modelEvaluations']==0 for r in rows),'FORECAST_RESULT_DRIFT')
    return rows

def world(head,root,manifest,design,cohort,seat,mode,variant,text,methods,execute=None):
    execute=execute or B.execute_decision
    turns=manifest['turns'];seed=design['gameSeeds'][cohort];tag=f'c{cohort}-s{seat}-{mode}-{variant}'
    folder=root/tag;folder.mkdir(parents=True,exist_ok=True)
    init=B.game({'op':'start','seed':seed,'fixture':manifest['fixture']},folder);state=init['state'];n=len(state['actors'])
    need(n==36 and [a['p'] for a in state['actors']]==[i//6 for i in range(n)],'ACTOR_LAYOUT_DRIFT')
    cut=6*(seat+1);cuts=sorted({0,cut});enemy={p:B.raw(design['enemies'][cohort*5+i]) for i,p in enumerate(p for p in range(6) if p!=seat)};enemy_hash={str(p):H.digest(v) for p,v in enemy.items()}
    binding=H.digest({'manifest':manifest,'design':design,'cohort':cohort,'seat':seat,'mode':mode,'variant':variant,'text':H.digest(text),'enemy':enemy_hash,'initial':init['summary']['stateHash']})
    # Never generate a missing forecast after its suffix has begun. Each forecast is
    # sealed before the next model action, then compared only after the final tick.
    files=sorted(folder.glob('step-*.json'));counts=[0];seconds=[0.];forecasts=[]
    def at_cut(step,state):
        if step not in cuts:return
        path=folder/f'forecast-{step:03d}.json';fb=H.digest({'binding':binding,'state':H.digest(state),'cut':step})
        saved=sealed(path,fb)
        if saved is None:
            need(len(files)<=step,'MISSING_PRE_SUFFIX_FORECAST '+str(path))
            saved=sealed(path,fb,forecast(state,step,turns,methods));emit('FORECAST_COMMITTED',tag,step)
        need([r['method'] for r in saved]==list(methods),'FORECAST_METHOD_DRIFT')
        for r in saved:forecasts.append({**r,'prefixModelCalls':counts[-1],'prefixEvaluationSeconds':seconds[-1]})
    at_cut(0,state)
    for i,path in enumerate(files,1):
        need(path.name==f'step-{i:08d}.json' and i<=turns*(n+1),'STEP_SEQUENCE_DRIFT')
        ck=sealed(path,binding);need(ck['step']==i and ck['previous']==H.digest(state) and ck['stateDigest']==H.digest(ck['state']),'CHECKPOINT_CHAIN_DRIFT')
        state=ck['state'];turn,j=divmod(i-1,n+1)
        if j<n:
            need(ck['kind']=='action' and ck['receipt']['receipt']['actor']==(j+turn)%n,'ACTION_SEQUENCE_DRIFT');d=ck['receipt']['decision'];counts.append(counts[-1]+len(d['keys']));seconds.append(seconds[-1]+d['evaluationSeconds'])
        else:need(ck['kind']=='tick','TICK_SEQUENCE_DRIFT')
        at_cut(i,state)
    if files:emit('RESUMED',tag,len(files))
    for step in range(len(files),turns*(n+1)):
        turn,j=divmod(step,n+1);previous=H.digest(state)
        if j<n:
            actor=(j+turn)%n;p=state['actors'][actor]['p'];state,rec=execute(head,state,actor,text if p==seat else enemy[p],folder,f'{tag}-t{turn}-a{actor}');d=rec['decision'];counts.append(counts[-1]+len(d['keys']));seconds.append(seconds[-1]+d['evaluationSeconds']);item={'kind':'action','receipt':rec}
        else:
            state=B.game({'op':'tick','state':state},folder)['state'];item={'kind':'tick'}
        sealed(folder/f'step-{step+1:08d}.json',binding,{'step':step+1,'previous':previous,'stateDigest':H.digest(state),'state':state,**item});at_cut(step+1,state)
        emit('REFERENCE_PROGRESS',tag,step+1,turns*(n+1))
    actual=B.game({'op':'summary','state':state},folder);truth=P.vector(actual,seat)
    rows=[{**r,'task':f'{manifest["designSeed"]}-{mode}','trajectory':manifest['designSeed'],'mutation':design['mutation'],'cohort':cohort,'seed':seed,'variant':variant,'device':manifest['headIdentity']['device'],'seat':seat,'initialHash':init['summary']['stateHash'],'enemyConditioningHashes':enemy_hash,'predicted':P.vector(r['final'],seat),'actual':truth,'fullModelCalls':counts[-1],'fullEvaluationSeconds':seconds[-1]} for r in forecasts]
    sealed(folder/'complete.json',binding,rows);emit('WORLD_COMPLETE',tag,counts[-1]);return rows

def summarize(rows):
    # Focal-end differs by seat; use an explicit common policy label for comparisons.
    normalized=[{**r,'cut':0 if r['cut']==0 else -1} for r in rows]
    pairs,summary=P.aggregate(normalized);points=[]
    for s in summary:
        cut=s['cut'];method=s['method'];rr=[r for r in normalized if r['cut']==cut and r['method']==method];pp=[p for p in pairs if p['cut']==cut and p['method']==method];nonzero=[p for p in pp if any(abs(x)>1e-9 for x in p['actualDelta'].values())];calls=sum(r['prefixModelCalls'] for r in rr);full=sum(r['fullModelCalls'] for r in rr)
        points.append({'policy':'initial' if cut==0 else 'focal-end-first-round','method':method,'pairs':len(pp),'exactDifferentials':sum(P.exact(p['actualDelta'],p['predictedDelta']) for p in pp),'nonzeroPairs':len(nonzero),'exactNonzeroPairs':sum(P.exact(p['actualDelta'],p['predictedDelta']) for p in nonzero),'exactAbsoluteAndRelativeVectors':sum(P.exact(r['actual'],r['predicted']) for r in rr),'prefixModelCalls':calls,'fullModelCalls':full,'potentialModelCallReduction':1-calls/full,'prefixEvaluationSeconds':sum(r['prefixEvaluationSeconds'] for r in rr),'fullEvaluationSeconds':sum(r['fullEvaluationSeconds'] for r in rr),'projectionSeconds':sum(r['elapsedSeconds'] for r in rr)})
    return pairs,summary,points

def run(a):
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    d,_,_=H.read_fixture();design=B.make_design(d,a.seed,5*len(a.seats),True);fixture=B.read(a.fixture);out=a.root
    source=S.sources();source.update({str(Path(f).name):B.sha(f) for f in (Path(__file__),JS,Path(P.__file__))})
    args=SimpleNamespace(device=a.device,threads=a.threads,mode=a.mode,ai16_plan=a.ai16_plan,fresh_completions=False)
    ctx,ref=B.native_head(args)
    if a.mode!='raw':
        # Completion generator is deliberately separate from the numerical model.
        modes=B.conditionings(args,design,out);ctx,ref=B.native_head(args)
    else:modes=B.conditionings(args,design,out)
    with ctx as head:
        strip=lambda x:{k:v for k,v in x.items() if k not in ('device','torch')}
        need(strip(head.identity)==strip(ref),'WIDE_LINEAGE_MISMATCH');execution=U.configure(head,a.context,1)
        manifest={'schema':SCHEMA,'sources':source,'designSeed':a.seed,'design':design,'fixture':fixture,'seats':a.seats,'turns':a.turns,'mode':a.mode,'conditioningHash':H.digest(modes),'methods':a.methods,'headIdentity':head.identity,'execution':execution,'threads':a.threads,'dictionaryHash':H.digest(d),'policy':'initial-and-focal-end-first-round'}
        mp=out/'manifest.json'
        if mp.exists():need(B.read(mp)==manifest,'LIVE_MANIFEST_DRIFT')
        else:H.write(mp,manifest)
        rows=[]
        for cohort,seat in enumerate(a.seats):
            for mode,subjects in modes.items():
                pair=[]
                for variant in ('base','mutant'):pair.extend(world(head,out/'worlds',manifest,design,cohort,seat,mode,variant,subjects[variant],a.methods))
                rows.extend(pair);save(out,manifest,rows,'RUNNING')
        save(out,manifest,rows,'COMPLETE');emit('COMPLETE',out/'report.json')

def save(out,manifest,rows,status):
    pairs,summary,points=summarize(rows);H.write(out/'report.json',{'schema':SCHEMA,'status':status,'qualification':'PROSPECTIVE_FIXED_AFFIX_BLIND_SUFFIX_NOT_POLICY_ADMISSION','manifestHash':H.digest(manifest),'headIdentity':manifest['headIdentity'],'turns':manifest['turns'],'seats':manifest['seats'],'predictions':rows,'pairs':pairs,'summary':summary,'operatingPoints':points,'reconstructionAdmission':'NONE'});emit('OPERATING_POINTS',points)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--fixture',type=Path,required=True);p.add_argument('--seed',type=int,default=20261207);p.add_argument('--seats',type=int,nargs='+',default=[2,4]);p.add_argument('--turns',type=int,default=1);p.add_argument('--mode',choices=['raw','completion','both'],default='raw');p.add_argument('--device',choices=['cuda','cpu'],default='cuda');p.add_argument('--threads',type=int,default=2);p.add_argument('--context',type=int,default=2048);p.add_argument('--ai16-plan',type=Path,default=B.PLAN);p.add_argument('--methods',nargs='+',choices=['wait','expected-utility'],default=['wait']);a=p.parse_args(argv)
    if not 1<=len(a.seats)<=6 or len(set(a.seats))!=len(a.seats) or any(not 0<=s<=5 for s in a.seats) or min(a.turns,a.threads,a.context)<1 or len(set(a.methods))!=len(a.methods):p.error('invalid configuration')
    with H.lock(a.root):
        try:run(a)
        except H.Blocked as e:emit('BLOCKED',str(e));return 2
        except KeyboardInterrupt:emit('INTERRUPTED',a.root);return 130
    return 0
if __name__=='__main__':raise SystemExit(main())
