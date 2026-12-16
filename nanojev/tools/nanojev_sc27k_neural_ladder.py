"""M7: start at one neural measurement, then add independent sampling techniques.
Experimental native-game trajectory smoke; no training or admission.
"""
from __future__ import annotations
import argparse, contextlib, gc, json, math, statistics, threading, time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, asdict, replace
from pathlib import Path
from tools import nanojev_sc27j_trajectory_smoke as J
from tools import nanojev_sc27i_recovery_bakeoff as I
from tools import sc27l_inference_components as L
K,H,S,A,T,E=J.K,J.H,J.S,J.A,J.T,J.E
ROOT=J.ROOT.parent/'SC27L-neural-ladder'
PRECISIONS=('fp32','tf32','fp16-autocast','fp16-weights','bf16-autocast','bf16-weights')
WIDTHS=(1,2,4,8,16)

@dataclass(frozen=True)
class Profile:
    name:str
    batch:bool=False
    reverse:bool=False
    directed:bool=False
    branch:bool=False
    scales:tuple=(100,)
    channels:tuple=('phase',)
    mode:str='strategic'
    @property
    def requests(self):return (2 if self.reverse else 1)*(3 if self.directed else 1)*len(self.scales)*len(self.channels)

p=Profile('single-100')
PROFILES=[p]
for name,changes in [('batched-100',dict(batch=True)),('paired-100',dict(reverse=True)),('directed-100',dict(directed=True)),('shared-prefix-100',dict(branch=True)),('three-scales',dict(scales=(120,100,80))),('five-scales',dict(scales=tuple(S.D.W))),('short-channel',dict(channels=('phase','short'))),('long-channel',dict(channels=tuple(S.CHANNELS))),('execution',dict(mode='combined'))]:
    p=replace(p,name=name,**changes);PROFILES.append(p)

@contextlib.contextmanager
def precision(reader,name):
    # Weight precision is fixed at model load. Autocast wraps the whole batch.
    if name.endswith('-weights'):kind='fp32'
    else:kind=name.removesuffix('-autocast')
    with I.execution(reader,kind,'default'):yield


def load(args,reference,donor,name):
    import torch
    torch.set_float32_matmul_precision('highest');torch.backends.cuda.matmul.allow_tf32=False
    r=A.load_reader(args)
    A.need(T.PC.runtime_identity(r,args)==reference['runtimeIdentity'],'SC27K_RUNTIME_DRIFT')
    r.delta=torch.tensor(donor['delta'],device=r.device,dtype=torch.float32)
    A.need(H.digest(r.delta.cpu().tolist())==donor['deltaSHA256'],'SC27K_DONOR_DRIFT')
    if name.endswith('-weights'):r.model.to(dtype={'fp16-weights':torch.float16,'bf16-weights':torch.bfloat16}[name])
    return r


def read_group(reader,group,encoded,branch=False):
    before=reader.calls;start=time.perf_counter()
    vals,_,_=K.branch(reader,group,encoded) if branch else K.optimized(reader,group,encoded,'gather')
    elapsed=time.perf_counter()-start
    A.need(len(vals)==len(group)==reader.calls-before,'SC27K_CALL_COUNT')
    for i,v in zip(group,vals):
        ids,labels=encoded[i['index']];A.need(v['inputSHA256']==H.digest(ids) and v['labelTokenIDs']==labels and all(math.isfinite(x) for x in v['logits']+[v['choiceProbabilityMass']]) and 0<=v['choiceProbabilityMass']<=1,'SC27K_READOUT')
    return vals,elapsed


def screen_cell(r,spec,items,encoded,width,repeats,root):
    groups=L.groups_for(items,encoded,spec,width);values=[];elapsed=0.;cuda=r.torch.cuda;executor=L.Executor(r,spec);executor.prepare(encoded)
    # Warmup separately. Every measured request is a real forward or branch;
    # no output memoization. Setup caused by later new shapes is timed.
    start=time.perf_counter();executor.read(max(groups,key=len),encoded);warm=time.perf_counter()-start
    warm_stats=executor.stats();cuda.reset_peak_memory_stats()
    for _ in range(repeats):
        for group in groups:
            v,secs=executor.read(group,encoded);elapsed+=secs
            values.extend(zip(group,v))
    errors=[];signs=0;mass=[]
    for i,z in values:
        a,b=z['logits'];x,y=i['expected']['logits'];delta=lambda m:math.tanh(m/2)*50
        errors.append(abs(delta(a-b)-delta(x-y)));signs+=int((a>b)!=(x>y));mass.append(abs(z['choiceProbabilityMass']-i['expected']['choiceProbabilityMass']))
    stats={k:v-warm_stats[k] for k,v in executor.stats().items()};logical=len(values)
    result=dict(status='MEASURED',spec=asdict(spec),precision=spec.precision,batch=width,widthUnit='triplets' if spec.engine=='branch' else 'requests',requests=logical,forwardBatches=len(groups)*repeats,seconds=elapsed,warmupSeconds=warm,warmupStats=warm_stats,requestsPerSecond=logical/elapsed,requestsPerSecondIncludingWarmup=logical/(elapsed+warm),maxRawPreferenceErrorPP=max(errors),rawPreferenceReversals=signs,maxChoiceMassError=max(mass),peakAllocatedBytes=cuda.max_memory_allocated(),parameterDtype=str(next(r.model.parameters()).dtype),actualGroupWidths=sorted({len(g) for g in groups}),averageTokens=statistics.mean(len(encoded[i['index']][0]) for i in items),**stats)
    H.save(root/f'{spec.name}-b{width}.json',dict(result=result,rows=[dict(index=i['index'],value=z) for i,z in values]));return result


def benchmark(args,reference,donor,items,contexts,root,report):
    root.mkdir();directed=[i for i in items if i['expected']['W']==100];neutral=[i for i in directed if i['expected']['arm']=='neutral'];A.need(len(neutral)==18 and len(directed)==54,'SC27L_SCREEN_COVERAGE')
    A.need(len({i['request'][0] for i in neutral})==18,'SC27L_DUPLICATE_SCREEN_PROMPTS')
    seen=set();r=None;storage=None
    def release():
        nonlocal r,storage
        r=None;storage=None
        import torch
        # Compiled graphs may keep model references beyond the cell.
        if hasattr(torch,'_dynamo'):torch._dynamo.reset()
        gc.collect();torch.cuda.empty_cache()
    def sweep(spec,widths,repeats=None):
        nonlocal r,storage
        rows=directed if spec.engine=='branch' else neutral
        for width in widths:
            if (spec,width) in seen:continue
            seen.add((spec,width));result=dict(status='BLOCKED',spec=asdict(spec),precision=spec.precision,batch=width)
            try:
                if storage!=spec.storage:
                    release();r=load(args,reference,donor,spec.storage);storage=spec.storage
                if spec.engine=='compile' and args.skip_compile:raise ValueError('SC27L_OPERATOR_SKIPPED_COMPILE')
                # Form changes intentionally change token identity; retain both hashes.
                start=time.perf_counter();enc,_=I.encode(r,rows,contexts,spec.form);tokenization=time.perf_counter()-start
                result=screen_cell(r,spec,rows,enc,width,args.repeats if repeats is None else repeats,root);result['tokenizationSeconds']=tokenization
                result['requestsPerSecondIncludingTokenization']=result['requests']/(result['seconds']+tokenization)
                receipt=root/f'{spec.name}-b{width}.json';result['receipt']=receipt.name;result['receiptSHA256']=S.C.sha(receipt)
                r.assert_frozen()
            except Exception as ex:
                result.update(status='BLOCKED',error=f'{type(ex).__name__}: {ex}');release()
            report['screen'].append(result);H.save(root.parent/'report.json',report);print('SC27L SCREEN',spec.name,width,result['status'],result.get('requestsPerSecond'),result.get('error',''),flush=True)
    def measured(predicate):return [x for x in report['screen'] if x['status']=='MEASURED' and predicate(x)]
    def best(xs):A.need(xs,'SC27L_NO_ENGINE');return max(xs,key=lambda x:x['requestsPerSecond'])
    try:
        # All precision engines get all five widths; select singletons globally.
        for name in PRECISIONS:sweep(L.Spec(name),WIDTHS)
        baseline=measured(lambda x:True);fast=L.Spec(**best([x for x in baseline if x['batch']==1])['spec'])
        widths={p:best([x for x in baseline if x['precision']==p])['batch'] for p in PRECISIONS if any(x['precision']==p for x in baseline)}
        # Every missing component gets its own matched experiment. Reuse the
        # best baseline width for its precision, not an exhaustive product.
        for spec in L.component_specs(fast):
            sweep(spec,(1,) if spec.engine=='legacy' else (1,max(2,widths.get(spec.precision,widths.get(fast.precision,2)))))
        # Bounded recomposition: combine independently measured winners, then
        # actually measure the composition. No predicted speed is treated as measured.
        candidates=measured(lambda x:True)
        for w in (1,max(2,widths.get(fast.precision,2))):
            poolw=[x for x in candidates if x['batch']==w]
            if not poolw:continue
            def choose(pred,default):
                xs=[x for x in poolw if pred(x['spec'])];return L.Spec(**best(xs)['spec']) if xs else default
            baseline_spec=choose(lambda x:x['engine']=='gather' and x['kernel']=='default' and x['form']=='original',fast)
            engine=choose(lambda x:x['precision']==fast.precision and x['kernel']=='default' and x['form']=='original' and x['engine'] not in ('legacy',),fast)
            attention=choose(lambda x:x['engine']=='gather' and x['form']=='original',baseline_spec)
            form=choose(lambda x:x['engine']=='gather' and x['kernel']=='default' and x['precision']==fast.precision,fast)
            for combo in dict.fromkeys((replace(engine,precision=baseline_spec.precision),replace(engine,form=form.form),replace(engine,precision=attention.precision,kernel=attention.kernel,form=form.form))):
                if combo.engine in ('graph','compile') and (combo.kernel!='default' or '-' in combo.kind):continue
                sweep(combo,(w,))
        # Independently select actual fastest singleton and true multirow batch.
        pool=measured(lambda x:x['spec']['engine']!='branch');single=best([x for x in pool if x['batch']==1]);batch=best([x for x in pool if x['batch']>1]);batch_spec=L.Spec(**batch['spec'])
        # Probe direction under selected batched engine, including all levels.
        # A failed directed path is not silently replaced: select an explicitly
        # measured alternative and report the changed executor at that rung.
        direction=None
        for candidate in sorted(pool,key=lambda x:x['requestsPerSecond'],reverse=True):
            if candidate['batch']<=1:continue
            spec=L.Spec(**candidate['spec']);probe=directed[:6];A.need({i['request'][1] for i in probe}=={0,1,-1},'SC27L_DIRECTION_PROBE_COVERAGE')
            try:
                if storage!=spec.storage:release();r=load(args,reference,donor,spec.storage);storage=spec.storage
                enc,_=I.encode(r,probe,contexts,spec.form);executor=L.Executor(r,spec);executor.prepare(enc)
                for g in L.groups_for(probe,enc,spec,candidate['batch']):executor.read(g,enc)
                direction=candidate;report.setdefault('directedProbes',[]).append(dict(spec=asdict(spec),batch=candidate['batch'],status='MEASURED',requests=len(probe)));break
            except Exception as ex:
                report.setdefault('directedProbes',[]).append(dict(spec=asdict(spec),batch=candidate['batch'],status='BLOCKED',error=f'{type(ex).__name__}: {ex}'));release()
            finally:
                executor=None
                H.save(root.parent/'report.json',report)
        # Branching cannot be measured with one neutral sample. The first
        # legitimate branch comparison uses complete signed triplets at W=100.
        # Test whole precision choices, independent prefix/suffix, and the
        # selected batch's attention/form. Width is number of distinct triplets.
        for spec in dict.fromkeys([L.Spec(p,'branch') for p in (*PRECISIONS,'bf16-prefix','bf16-suffix','fp16-prefix','fp16-suffix','tf32-prefix','tf32-suffix')]+[replace(batch_spec,engine='branch')]+([replace(L.Spec(**direction['spec']),engine='branch')] if direction else [])):
            sweep(spec,(1,),repeats=1)
        branches=measured(lambda x:x['spec']['engine']=='branch')
        finalists=[L.Spec(**x['spec']) for x in sorted(branches,key=lambda x:x['requestsPerSecond'],reverse=True)[:2]]
        if direction:finalists.append(replace(L.Spec(**direction['spec']),engine='branch'))
        for spec in dict.fromkeys(finalists):sweep(spec,(2,4,8,16),repeats=1)
        branches=measured(lambda x:x['spec']['engine']=='branch');branch=best(branches) if branches else None
        return single,batch,direction,branch
    finally:release()

def requests(case,ctx,phase,profile):
    # Only format actual selected prompts. Full S.prompts materializes all 30
    # orientations/scales/channels and is unnecessary for the first rung.
    import copy
    for ch in profile.channels:
        projected=ctx
        if ch=='short':
            projected=copy.deepcopy(ctx)
            for side in ('x','y'):
                for hypothesis in projected[side]['referenceForecast']:hypothesis['checkpoints']=hypothesis['checkpoints'][:1]
        prefix={'phase':f'Current campaign phase: {phase}. Consider the whole supplied forecast. ','short':'Consider the immediate forecast checkpoint. ','long':'Consider the entire supplied forecast trajectory. '}[ch]
        for w in profile.scales:
            for rev in ((False,True) if profile.reverse else (False,)):
                q=prefix+S.D.prompt(case,projected,w,rev).replace('original archived circumstances','original pre-action circumstances')
                for arm in (S.ARMS if profile.directed else ('neutral',)):
                    yield q,dict(id=case['id'],channel=ch,W=w,reverse=rev,arm=arm)


def compose(case,channels,row,phase,profile):
    # Preserve the original neutral bounded probability rule; only use observed
    # contrasts. No fabricated reverse/negative/channel values.
    p=case['mathProbabilityX'];arms=S.ARMS if profile.directed else ('neutral',)
    if profile.directed and profile.scales==tuple(S.D.W) and profile.channels==tuple(S.CHANNELS):return S.evaluate(case,channels,row,phase)
    active=[ch for ch in S.active(row,phase) if ch in profile.channels];gain=row.get('phaseGains',{}).get(phase,row['gain']);samples=[]
    for w in profile.scales:
        base=channels['phase'][w]['neutral'];result={}
        for arm in arms:
            m=base
            if arm!='neutral' and active:
                m+=statistics.mean(float(row[phase if ch=='phase' else ch])*row.get('channelGains',{}).get(phase if ch=='phase' else ch,gain)*(channels[ch][w][arm]-channels[ch][w]['neutral']) for ch in active)
            result[arm]=S.D.C.bounded(p,m)
        samples.append(dict(W=w,amplified=result))
    result={a:S.D.bounded_signal(p,statistics.mean(x['amplified'][a]['signal'] for x in samples)) for a in arms}
    return dict(samples=samples,aggregate=dict(arms=result,**(S.D.contrast(result) if profile.directed else {})))


class Sampler:
    def __init__(self,reader,root,name,scales,lock,profile,width,spec=None):
        self.reader,self.root,self.name,self.lock,self.profile,self.width=reader,root,name,lock,profile,width
        self.spec=spec or L.Spec(name,'branch' if profile.branch else 'gather');self.executor=L.Executor(reader,self.spec)
        self.scales=scales;self.pairs=self.calls=self.batches=self.backboneForwards=0;self.seconds=self.encodingSeconds=0.;self.widths={};self.requests_per_pair=profile.requests
    def sample_many(self,prepared,phase):
        start=time.perf_counter();items=[];encoded={};cache={};by={c['id']:{} for c,_ in prepared}
        for c,ctx in prepared:
            for q,e in requests(c,ctx,phase,self.profile):
                if self.spec.form!='original':q=I.compact_prompt(c,ctx,phase,e['channel'],e['W'],e['reverse'],self.spec.form)
                i=len(items);items.append(dict(index=i,request=(q,S.D.ARMS[e['arm']]),expected=e))
                if q not in cache:cache[q]=H.encode_choice(self.reader.tok,q)
                encoded[i]=cache[q]
        self.encodingSeconds+=time.perf_counter()-start
        self.executor.prepare(encoded);groups=L.groups_for(items,encoded,self.spec,self.width);rows=[]
        with self.lock:
            for group in groups:
                start=time.perf_counter()
                vals,_=self.executor.read(group,encoded)
                self.seconds+=time.perf_counter()-start;self.batches+=1;self.backboneForwards+=1;self.widths[len(group)]=self.widths.get(len(group),0)+1
                for i,z in zip(group,vals):
                    e=i['expected'];a,b=z['logits'];m=b-a if e['reverse'] else a-b
                    by[e['id']].setdefault(e['channel'],{}).setdefault(e['W'],{}).setdefault(e['arm'],[]).append(m)
                    rows.append(dict(e,**z,marginX=m,promptSHA256=H.digest(i['request'][0])))
        self.calls+=len(rows);self.pairs+=len(prepared);A.need(len(rows)==len(prepared)*self.requests_per_pair,'SC27K_SAMPLE_COUNT')
        with (self.root/'predictions.jsonl').open('a',encoding='utf-8') as f:
            for r in rows:J.jsonline(f,r)
        result=[]
        for c,ctx in prepared:
            m={ch:{w:{a:statistics.mean(v) for a,v in av.items()} for w,av in ws.items()} for ch,ws in by[c['id']].items()};result.append(m)
            (self.root/'contexts').mkdir(exist_ok=True);H.save(self.root/'contexts'/f'{c["id"]}.json',dict(case=c,context=ctx,phase=phase,channels=m,profile=asdict(self.profile)))
        return result
    def diagnostics(self):
        return dict(profile=asdict(self.profile),requestedBatchWidth=self.width,actualGroupWidths=self.widths,executorSpec=asdict(self.spec),physicalBackboneForwards=self.executor.backboneForwards,suffixReplays=self.executor.suffixReplays,componentStats=self.executor.stats(),requestsPerPair=self.requests_per_pair,requestsPerSecond=self.calls/self.seconds if self.seconds else None)


def select(d,inc,phase,turn,sampler,row,limit,mode,targets):
    view=d['sc25View'];obs=d['sc25Observation'];scores=d['scores'];A.cases_for(view,d,obs);reps=E.family_representatives(view,d);profile=sampler.profile
    A.need(reps[E.activity(view,inc)]==inc,'SC27K_ANCHOR')
    def stage(name,anchor,indices):
        local=E.conditional_detail(d,anchor,indices);cases,_,_=T.supported_cases(view,local,obs,limit);prepared=[]
        for c in cases:
            c=dict(c,id=f'T{turn+1:02}-{name}-{c["id"]}');prepared.append((c,A.project(c,view,local,obs,A.forecasts(c,local))))
        if not prepared:return anchor
        channels=sampler.sample_many(prepared,phase)
        results=[dict(c,**compose(c,m,row,phase,profile)) for (c,_),m in zip(prepared,channels)]
        arm='plus' if profile.directed else 'neutral';chosen=A.choose(scores,anchor,results,arm);A.need(chosen in indices,'SC27K_AUTHORITY')
        with (sampler.root/'decisions.jsonl').open('a',encoding='utf-8') as f:J.jsonline(f,dict(turn=turn,actor=obs['actor']['id'],phase=phase,stage=name,anchor=anchor,selected=chosen,arm=arm,pairs=results))
        return chosen
    # Keep calibrated phase enablement fixed for every rung, including neutral.
    if not targets[phase] or not S.active(row,phase):return inc
    tactical=stage('strategic',inc,sorted(reps.values()))
    if mode=='strategic':return tactical
    family=E.activity(view,tactical);A.need(reps[family]==tactical,'SC27K_FAMILY')
    return stage('execution',tactical,[i for i in d['eligibleFinalists'] if E.activity(view,i)==family])


def run(args,root):
    root.mkdir(parents=True);path=root/'report.json';report=dict(schema='nanojev.sc27l.neural-ladder.v1',status='RUNNING',productionAdmitted=False,trainingSteps=0,calibrationCalls=0,seed=args.seed,turns=args.turns,pairLimit=args.pairs,screen=[],worlds=[],comparisons=[],sources=K.source_identity()|{p.name:S.C.sha(p) for p in (Path(__file__),Path(J.__file__),Path(I.__file__),Path(L.__file__),Path(L.__file__).with_name('sc27l_triton_readout.py'))});H.save(path,report);print('SC27L REPORT',path,flush=True)
    try:
        ref=(args.reference or K.latest_reference()).resolve();reference,items,contexts,row,donor=K.load_evidence(ref);A.need(args.seed!=reference['plan']['seed'],'SC27K_SEED_REUSE');report.update(reference=str(ref),referenceSHA256=S.C.sha(ref));targets=reference['plan']['targetsPP']
        report['historicalDecisionHead']=dict(status='BLOCKED_MATCHED_CONTRACT',reason='Original trained head/source and signed strategic readout contract are not available. Separate historical-only replay is supported; not comparable or selectable as the strategic engine.')
        if args.screen_report:
            prior=K.B.read_json(args.screen_report);A.need(prior['status']=='SCREEN_COMPLETE' and prior['schema']==report['schema'] and prior['sources']==report['sources'] and prior['referenceSHA256']==report['referenceSHA256'],'SC27L_SCREEN_RECEIPT_DRIFT')
            single,batch,direction,branch=(prior[k] for k in ('selectedSingle','selectedBatch','selectedDirected','selectedBranch'))
            for cell in (single,batch,direction,branch):
                if cell is not None:
                    A.need(cell in prior['screen'] and cell['status']=='MEASURED','SC27L_INVALID_SELECTION_RECEIPT')
                    receipt=args.screen_report.parent/'screen'/cell['receipt'];A.need(S.C.sha(receipt)==cell['receiptSHA256'],'SC27L_CELL_RECEIPT_DRIFT')
            report['screen']=prior['screen'];report['screenReceipt']=dict(path=str(args.screen_report),sha256=S.C.sha(args.screen_report))
        else:single,batch,direction,branch=benchmark(args,reference,donor,items,contexts,root/'screen',report)
        report.update(selectedSingle=single,selectedBatch=batch,selectedDirected=direction,selectedBranch=branch,batchingImprovesThroughput=batch['requestsPerSecond']>single['requestsPerSecond'],selectionPolicy='fastest measured valid singleton and independent multirow; direction viability separately probed; fastest measured signed triplet engine; no numerical admission');H.save(path,report);print('SC27L FASTEST',single['spec'],single['requestsPerSecond'],'batch',batch['spec'],batch['batch'],batch['requestsPerSecond'],flush=True)
        if not args.screen_only:
            r=None;storage=None;lock=threading.Lock();g=J.Resident()
            try:initial=g.call('start',seed=args.seed,scenario=args.scenario)
            finally:g.close()
            H.save(root/'initial.json',initial);report.update(nativeLaw=S.B.S.law_hashes(),mathematicalSources=J.X.P.source_hashes()|J.X.source_hashes());H.save(path,report)
            def world(profile):
                nonlocal r,storage
                selected=branch if profile.branch else direction if profile.directed else batch if profile.batch else single
                A.need(selected is not None,'SC27L_REQUIRED_ENGINE_BLOCKED '+profile.name)
                spec=L.Spec(**selected['spec']);w=selected['batch'];print('SC27L WORLD',profile.name,asdict(spec),'width',w,flush=True)
                if storage!=spec.storage:
                    r=None;gc.collect();import torch;torch.cuda.empty_cache();r=load(args,reference,donor,spec.storage);storage=spec.storage
                before=r.calls
                result=J.run_world(root/profile.name,profile.name,args,initial,r,lock,row,targets,profile=(spec.precision,profile.mode,profile.scales),sampler_factory=lambda *a:Sampler(*a,profile,w,spec),selector=select)
                A.need(r.calls-before==result[0]['modelCalls'],'SC27L_WORLD_ACCOUNTING');r.assert_frozen();return result
            def record(a,b):
                comparison=J.compare_worlds(a,b,initial);name2=b[0]['level'];H.save(root/name2/'comparison.json',comparison);report['comparisons'].append(dict(A=a[0]['level'],B=name2,executorChanged=a[0].get('executorSpec')!=b[0].get('executorSpec'),**{k:v for k,v in comparison.items() if k!='rows'}));H.save(path,report)
            # First independent worlds run concurrently; subsequent comparisons
            # reuse completed trajectories rather than rerunning a prior rung.
            start=time.perf_counter()
            with ThreadPoolExecutor(max_workers=2) as pool:
                fa=pool.submit(J.run_world,root/'math','math',args,initial,None,None,None,None);fb=pool.submit(world,PROFILES[0]);base,prev=fa.result(),fb.result()
            report['initialPairWallSeconds']=time.perf_counter()-start;report['worlds']=[base[0],prev[0]];record(base,prev)
            for profile in PROFILES[1:args.through+1]:
                print('SC27L RUNG',profile.name,'requests/pair',profile.requests,flush=True);cur=world(profile);report['worlds'].append(cur[0]);record(prev,cur)
                if prev is not base:
                    vs=J.compare_worlds(base,cur,initial);H.save(root/profile.name/'vs-math.json',vs);report.setdefault('vsMath',[]).append(dict(level=profile.name,**{k:v for k,v in vs.items() if k!='rows'}));H.save(path,report)
                prev=cur
            if r is not None:r.assert_frozen()
            report['neuralCoverage']=all(w['modelCalls']>0 for w in report['worlds'][1:]);report['liveBatchCoverage']=any(int(k)>1 for w in report['worlds'][1:] if w['level']=='batched-100' for k in w['actualGroupWidths'])
        report['status']='SCREEN_COMPLETE' if args.screen_only else ('SMOKE_COMPLETE' if report['neuralCoverage'] else 'SMOKE_INCOMPLETE_NO_NEURAL_COVERAGE')
    except KeyboardInterrupt:report['status']='INTERRUPTED'
    except Exception as ex:report.update(status='BLOCKED',error=f'{type(ex).__name__}: {ex}')
    H.save(path,report);print('SC27L RESULT',report['status'],path,report.get('error',''),flush=True);return int(report['status'] not in ('SMOKE_COMPLETE','SCREEN_COMPLETE'))


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true');p.add_argument('--reference',type=Path);p.add_argument('--seed',type=int,default=62028415);p.add_argument('--scenario',choices=J.G.SCENARIOS,default='directed');p.add_argument('--turns',type=int,default=1);p.add_argument('--pairs',type=int,default=4);p.add_argument('--threads',type=int,default=4);p.add_argument('--device',choices=('cuda',),default='cuda');p.add_argument('--repeats',type=int,default=2);p.add_argument('--through',type=int,choices=range(len(PROFILES)),default=len(PROFILES)-1);p.add_argument('--screen-only',action='store_true');p.add_argument('--screen-report',type=Path);p.add_argument('--skip-compile',action='store_true');p.add_argument('--historical-only',action='store_true');p.add_argument('--historical-request',type=Path,default=Path.home()/'archive'/'unit_ai_test.json');p.add_argument('--historical-root',type=Path,default=Path.home()/'NanoJev');a=p.parse_args(argv)
    if not 1<=a.turns<=30 or not 1<=a.pairs or not 1<=a.threads or not 1<=a.repeats<=10:p.error('invalid smoke bounds')
    if a.screen_only and a.screen_report:p.error('screen-only cannot reuse a completed screen')
    if not a.run:print(json.dumps(dict(profiles=[dict(asdict(x),requestsPerPair=x.requests) for x in PROFILES[:a.through+1]],precisions=PRECISIONS,batches=WIDTHS,additionalComponents=[asdict(x) for x in L.component_specs(L.Spec())],branchWidthsInTriplets=WIDTHS,historicalHead='separate historical-only contract; not eligible for strategic selection',compileEnabled=not a.skip_compile),indent=2));return 0
    root=ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}'
    return I.historical(a,root) if a.historical_only else run(a,root)

if __name__=='__main__':raise SystemExit(main())
