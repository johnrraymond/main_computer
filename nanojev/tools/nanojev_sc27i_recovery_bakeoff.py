"""SC27I: controlled throughput recovery, retained directional competence and new-state shadow confirmation.
No training, recalibration, game-policy changes, scheduler admission or fallback.
"""
from __future__ import annotations
import argparse, contextlib, copy, json, math, statistics, time, urllib.request
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_sc27h_inference_bakeoff as K
B,H,S,A,T=K.B,K.H,K.S,K.A,K.T
ROOT=K.ROOT.parent/'SC27I-recovery'
# One-factor contrasts against the branch control; no wholesale Cartesian grid.
CELLS={
 'fp32-control':('fp32','default','original'),
 'bf16-autocast':('bf16','default','original'),
 'fp16-autocast':('fp16','default','original'),
 'bf16-prefix':('bf16-prefix','default','original'),
 'bf16-suffix':('bf16-suffix','default','original'),
 'fp16-prefix':('fp16-prefix','default','original'),
 'fp16-suffix':('fp16-suffix','default','original'),
 'tf32-prefix':('tf32-prefix','default','original'),
 'tf32-suffix':('tf32-suffix','default','original'),
 'sdpa-math':('fp32','MATH','original'),
 'sdpa-flash':('fp32','FLASH_ATTENTION','original'),
 'sdpa-efficient':('fp32','EFFICIENT_ATTENTION','original'),
 'bf16-flash':('bf16','FLASH_ATTENTION','original'),
 'bf16-efficient':('bf16','EFFICIENT_ATTENTION','original'),
 'fp16-flash':('fp16','FLASH_ATTENTION','original'),
 'fp16-efficient':('fp16','EFFICIENT_ATTENTION','original'),
 'compact-prose':('fp32','default','prose'),
 'compact-records':('fp32','default','records'),
}


def j(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)


def compact_prompt(c,ctx,phase,ch,w,rev,form):
    """No observations, forecast rows, action laws, meanings or objectives removed.
    New natural-language representation, not token equivalence or a codec claim.
    """
    projected=copy.deepcopy(ctx)
    if ch=='short':
        for side in ('x','y'):
            for hypothesis in projected[side]['referenceForecast']:
                hypothesis['checkpoints']=hypothesis['checkpoints'][:1]
    x,y=(projected[k] for k in (('y','x') if rev else ('x','y')))
    obs=S.D.scaled(projected,w)
    cols=','.join(('future tick',*projected['forecastFields']))
    route={'phase':f'Campaign phase: {phase}; whole forecast.','short':'Immediate forecast checkpoint.','long':'Entire forecast trajectory.'}[ch]
    lead=f'{route} You are the {c["role"]} institution. Objective: {c["objective"]}. Choose your strategic preference, not arithmetic. Current observations may be hypothetical; null/unknown is unobserved. Forecasts are conditional pre-action paths, not guaranteed or recomputed for hypothetical observations. Consider how current observations affect preference. Columns: {cols}. '
    if form=='prose':
        return lead+f'Observations: {j(obs)}. Option A: {j(x)}. Option B: {j(y)}. Answer A or B.'
    A.need(form=='records','SC27I_UNKNOWN_PROMPT_FORM')
    keys=('order','meaning','fixedLaw','referenceForecast')
    def pack(v):
        A.need(set(v)==set(keys),'SC27I_OPTION_SCHEMA_DRIFT')
        fs=v['referenceForecast'];A.need(all(set(h)=={'hypothesis','checkpoints'} for h in fs),'SC27I_FORECAST_SCHEMA_DRIFT')
        return [v['order'],v['meaning'],v['fixedLaw'],[[h['hypothesis'],h['checkpoints']] for h in fs]]
    return lead+f'Observations: {j(obs)}. Options are [order,meaning,fixedLaw,referenceForecast]; forecast entries [hypothesis,checkpoints]. A: {j(pack(x))}. B: {j(pack(y))}. Answer A or B.'


def encode(reader,items,contexts,form):
    out={};cache={};started=time.perf_counter()
    for i in items:
        e=i['expected'];c=contexts[e['id']];q=i['request'][0]
        if form!='original':q=compact_prompt(c['case'],c['context'],c['phase'],e['channel'],e['W'],e['reverse'],form)
        if q not in cache:cache[q]=H.encode_choice(reader.tok,q)
        ids,labels=cache[q];out[i['index']]=(ids,labels)
        if form=='original' and 'inputSHA256' in e:A.need(H.digest(ids)==e['inputSHA256'] and labels==e['labelTokenIDs'],'SC27I_TOKEN_DRIFT')
    return out,time.perf_counter()-started


@contextlib.contextmanager
def execution(reader,precision,kernel):
    """Keep FP32 parameter storage. Layer-local autocast/TF32 is deliberately
    separate from SC27H's blanket weight conversion. Restore on exceptions.
    """
    torch=reader.torch;dev=str(reader.device).split(':')[0];handles=[];stack=[];observed={}
    old=torch.get_float32_matmul_precision();oldtf=torch.backends.cuda.matmul.allow_tf32
    config=getattr(reader.model,'config',None);backend=getattr(config,'_attn_implementation',None)
    def set_tf(v):
        torch.set_float32_matmul_precision('high' if v else 'highest');torch.backends.cuda.matmul.allow_tf32=v
    def tf_context():
        @contextlib.contextmanager
        def ctx():
            p=torch.get_float32_matmul_precision();v=torch.backends.cuda.matmul.allow_tf32
            set_tf(True)
            try:yield
            finally:torch.set_float32_matmul_precision(p);torch.backends.cuda.matmul.allow_tf32=v
        return ctx()
    def mode(name):
        if name=='tf32':return tf_context()
        return torch.autocast(device_type=dev,dtype={'bf16':torch.bfloat16,'fp16':torch.float16}[name],cache_enabled=True)
    try:
        set_tf(False)
        if precision.startswith('bf16') and dev=='cuda':A.need(torch.cuda.is_bf16_supported(),'SC27I_BF16_UNAVAILABLE')
        if precision.startswith('tf32'):A.need(dev=='cuda','SC27I_TF32_REQUIRES_CUDA')
        with contextlib.ExitStack() as outer:
            if kernel!='default':
                A.need(dev=='cuda' and backend=='sdpa','SC27I_FORCED_SDPA_BACKEND_UNAVAILABLE '+str(backend))
                from torch.nn.attention import SDPBackend,sdpa_kernel
                outer.enter_context(sdpa_kernel(getattr(SDPBackend,kernel)))
            if precision in ('bf16','fp16'):outer.enter_context(mode(precision))
            elif '-' in precision:
                kind,side=precision.split('-');layers=list(reader.model.model.layers);site=layers.index(reader.layer)
                selected=layers[:site+1] if side=='prefix' else layers[site+1:]
                # Layer-local contexts allow the same intervention and suffix
                # replay to execute without casting the persistent parameters.
                def pre(m,args):
                    cm=mode(kind);cm.__enter__();stack.append((m,cm))
                def post(m,args,out):
                    A.need(stack and stack[-1][0] is m,'SC27I_PRECISION_STACK');_,cm=stack.pop();cm.__exit__(None,None,None)
                for layer in selected:
                    handles.extend((layer.register_forward_pre_hook(pre),layer.register_forward_hook(post,always_call=True)))
            def capture(m,args,out):
                z=K.hidden(out)
                observed[str(m is reader.layer)]=str(z.dtype)
            handles.append(reader.layer.register_forward_hook(capture))
            yield dict(attentionImplementation=backend,forcedSDPAKernel=kernel,parameterDtype=str(next(reader.model.parameters()).dtype),residualDtypes=observed)
    finally:
        for h in handles:h.remove()
        while stack:stack.pop()[1].__exit__(None,None,None)
        torch.set_float32_matmul_precision(old);torch.backends.cuda.matmul.allow_tf32=oldtf


def compare(items,actual,reference,contexts,row,encoded,allow_changed=False):
    """Preserve per-scale, per-channel and composed behavior; winner-only parity
    can conceal large directional or probability changes. No ground-truth claim.
    """
    raw=[{},{}];maxlog=maxmass=0.;same_inputs=True;valid=True
    for i in items:
        idx=i['index'];e=i['expected'];old=reference[idx];new=actual[idx];ids,labels=encoded[idx]
        valid &= new['inputSHA256']==H.digest(ids) and new['labelTokenIDs']==labels and all(math.isfinite(v) for v in new['logits']+[new['choiceProbabilityMass']]) and 0<=new['choiceProbabilityMass']<=1
        same_inputs &= all(old[k]==new[k] for k in ('inputSHA256','labelTokenIDs'))
        maxlog=max(maxlog,*[abs(a-b) for a,b in zip(old['logits'],new['logits'])]);maxmass=max(maxmass,abs(old['choiceProbabilityMass']-new['choiceProbabilityMass']))
        for side,v in zip(raw,(old,new)):
            a,b=v['logits'];side.setdefault(e['id'],{}).setdefault(e['channel'],{}).setdefault(e['W'],{}).setdefault(e['arm'],[]).append(b-a if e['reverse'] else a-b)
    def reduce(d):return {ch:{w:{a:statistics.mean(v) for a,v in arms.items()} for w,arms in ws.items()} for ch,ws in d.items()}
    def sign(v):return (v>0)-(v<0)
    # Near-zero contrasts are reported separately, not turned into errors of
    # consequence by arbitrary numerical sign flips. Material = 0.1 pp in
    # amplified composed probabilities (existing SC27H research threshold).
    cases=[];maxpp=maxscale=maxchannel=0.;winner_changes=direction_changes=0;channel_sign_changes=0
    for cid,c in contexts.items():
        old,new=[reduce(side[cid]) for side in raw];p=c['case']['mathProbabilityX'];phase=c['phase'];gain=row.get('phaseGains',{}).get(phase,row['gain'])
        for ch in S.CHANNELS:
            for w in S.D.W:
                a,b=[S.D.readout(p,m[ch][w],gain) for m in (old,new)]
                for arm in S.ARMS:maxchannel=max(maxchannel,100*abs(a[arm]['probabilityY']-b[arm]['probabilityY']))
                for arm in ('plus','minus'):
                    x=100*(a[arm]['probabilityY']-a['neutral']['probabilityY']);y=100*(b[arm]['probabilityY']-b['neutral']['probabilityY'])
                    if abs(x)>K.PP_LIMIT and sign(x)!=sign(y):channel_sign_changes+=1
        a,b=[S.evaluate(c['case'],v,row,phase) for v in (old,new)]
        aa,bb=a['aggregate']['arms'],b['aggregate']['arms'];err=max(abs(a['aggregate']['separationPP']-b['aggregate']['separationPP']),*(100*abs(aa[k]['probabilityY']-bb[k]['probabilityY']) for k in S.ARMS));maxpp=max(maxpp,err)
        win=a['winner']!=b['winner'];winner_changes+=int(win)
        for arm in S.ARMS:direction_changes+=int((aa[arm]['probabilityY']>.5)!=(bb[arm]['probabilityY']>.5))
        for ar,br in zip(a['samples'],b['samples']):
            for k in S.ARMS:maxscale=max(maxscale,100*abs(ar['amplified'][k]['probabilityY']-br['amplified'][k]['probabilityY']))
        cases.append(dict(id=cid,phase=phase,role=c['case']['role'],referenceWinner=a['winner'],candidateWinner=b['winner'],aggregateErrorPP=err,referenceSeparationPP=a['aggregate']['separationPP'],candidateSeparationPP=b['aggregate']['separationPP'],referenceOpposed=a['allFiveOpposed'],candidateOpposed=b['allFiveOpposed']))
    numerical=valid and same_inputs and maxlog<=K.LOGIT_LIMIT and maxmass<=K.MASS_LIMIT
    behavioral=valid and (same_inputs or allow_changed) and maxpp<=K.PP_LIMIT and maxscale<=K.PP_LIMIT and maxchannel<=K.PP_LIMIT and winner_changes==direction_changes==channel_sign_changes==0 and all(c['referenceOpposed']==c['candidateOpposed'] for c in cases)
    return dict(inputIdentity=bool(same_inputs),valid=bool(valid),maxLogitError=maxlog,maxChoiceMassError=maxmass,maxAggregatePPError=maxpp,maxScalePPError=maxscale,maxChannelPPError=maxchannel,winnerChanges=winner_changes,aggregateDirectionChanges=direction_changes,materialChannelSignChanges=channel_sign_changes,numericGatePassed=bool(numerical),behaviorGatePassed=bool(behavioral),researchGatePassed=bool(behavioral and (numerical or (allow_changed and maxmass<=K.MASS_LIMIT))),cases=cases)


def measure(reader,items,contexts,form,precision,kernel,folder):
    folder.mkdir(parents=True,exist_ok=True);path=folder/'checkpoint.json';encoded,tok_seconds=encode(reader,items,contexts,form);groups=K.make_groups(items,encoded,'branch',3)
    signature=H.digest(dict(groups=[[i['index'] for i in g] for g in groups],encoded=[encoded[i['index']] for i in items],precision=precision,kernel=kernel,form=form))
    ck=B.read_json(path) if path.exists() else dict(signature=signature,batches=[])
    A.need(ck['signature']==signature and len(ck['batches'])<=len(groups),'SC27I_CELL_DRIFT')
    for g,b in zip(groups,ck['batches']):A.need(b['indices']==[i['index'] for i in g] and len(b['values'])==len(g) and b['seconds']>0,'SC27I_RECEIPT_DRIFT')
    cuda=reader.torch.cuda if str(reader.device).startswith('cuda') else None
    if 'result' not in ck:
        try:
            with execution(reader,precision,kernel) as meta:
                if len(ck['batches'])<len(groups):K.branch(reader,max(groups,key=lambda g:len(encoded[g[0]['index']][0])),encoded)
                for n in range(len(ck['batches']),len(groups)):
                    g=groups[n]
                    if cuda:cuda.synchronize();cuda.reset_peak_memory_stats()
                    start=time.perf_counter();values,parts,counts=K.branch(reader,g,encoded)
                    if cuda:cuda.synchronize()
                    ck['batches'].append(dict(indices=[i['index'] for i in g],values=values,seconds=time.perf_counter()-start,parts=parts,peakAllocatedBytes=cuda.max_memory_allocated() if cuda else None));H.save(path,ck)
                    if (n+1)%10==0 or n+1==len(groups):print('SC27I PROGRESS',folder.name,n+1,'/',len(groups),flush=True)
                seconds=sum(b['seconds'] for b in ck['batches']);tokens=sum(len(encoded[i['index']][0]) for i in items)
                ck['result']=dict(status='MEASURED',seconds=seconds,requests=len(items),requestsPerSecond=len(items)/seconds,requestsPerSecondIncludingTokenization=len(items)/(seconds+tok_seconds),tokenizationSeconds=tok_seconds,tokens=tokens,averageTokens=tokens/len(items),pairSeconds=seconds/(len(items)/90),peakAllocatedBytes=max((b['peakAllocatedBytes'] or 0 for b in ck['batches']),default=0),runtime=meta)
        except Exception as e:
            ck['result']=dict(status='BLOCKED',error=f'{type(e).__name__}: {e}',completedGroups=len(ck['batches']));
            if cuda:cuda.empty_cache()
        H.save(path,ck)
    values={idx:v for b in ck['batches'] for idx,v in zip(b['indices'],b['values'])}
    return ck['result'],values,encoded


def fresh_contexts(root,seed,row,reference):
    """Three independent native initial worlds and ordered pre-action states.
    Earlier actors take legal wait actions; no campaign/strategic outcome claim.
    Research phase labels exercise the current temporal routing, not game age.
    Each phase uses a different seed and preferred institutional actor.
    """
    path=root/'holdout-contexts.json';law=reference['binding']['nativeLaw'];math_sources=reference['binding']['mathematicalSources']
    A.need(S.B.S.law_hashes()==law and (T.X.P.source_hashes()|T.X.source_hashes())==math_sources,'SC27I_NATIVE_SOURCE_DRIFT')
    binding=dict(seed=seed,nativeLaw=law,mathematicalSources=math_sources,scope='three independent initial worlds; native ordered wait prefix; research phase labels')
    receipt=B.read_json(path) if path.exists() else dict(binding=binding,contexts={},attempts=[])
    A.need(receipt['binding']==binding,'SC27I_HOLDOUT_BINDING');contexts=receipt['contexts'];game=T.G.Game();planner=T.X.planner_for('relative')
    try:
        for n,phase in enumerate(S.PHASES):
            if any(c['phase']==phase for c in contexts.values()):continue
            # At most two predetermined actors per world. Wait actions are
            # applied in native order, never inferred, and no neural action commits.
            world_seed=seed+n;state=game.call('start',seed=world_seed,scenario='directed');initial_hash=H.digest(state)
            caps={p:[x['id'] for x in state['systems'] if x['owner']==p and x['kind']=='capital'] for p in range(3)}
            spec=T.G.spec_for(world_seed,3,4);prefix=[]
            for actor in range(n+2):
                if actor>=n:
                    if not any(x['phase']==phase and x['actor']==actor for x in receipt['attempts']):
                        print('SC27I HOLDOUT PLAN',phase,world_seed,actor,flush=True)
                        obs=game.call('view',state=state,actor=actor);w=SimpleNamespace(variant='current',state=state,actor=actor,initial_capitals=caps,spec=spec)
                        view,d=planner(w,None);cases=[]
                        if 'eligibleFinalists' in d:cases,_,_=T.supported_cases(view,d,obs,1)
                        if cases:
                            case=dict(cases[0],id=f'H{n+1:02}-{cases[0]["id"]}');ctx=A.project(case,view,d,obs,A.forecasts(case,d));S.prompts(case,ctx,phase)
                            contexts[case['id']]=dict(case=case,context=ctx,phase=phase,seed=world_seed,initialSHA256=initial_hash,stateSHA256=H.digest(state),waitPrefix=prefix.copy())
                        receipt['attempts'].append(dict(phase=phase,actor=actor,found=bool(cases)));H.save(path,receipt)
                        if cases:break
                if actor==n+1:break
                view=T.G.B.game('current','legal',state=state,actor=actor);keys=view['keys'];wait=next((k for k in keys if k.split(':',1)[0]=='wait'),None);A.need(wait is not None,'SC27I_NATIVE_WAIT_UNAVAILABLE')
                result=T.G.B.game('current','apply',state=state,actor=actor,key=wait,keys=keys,scores=[float(k==wait) for k in keys],stateHash=view['stateHash']);state=result['state'];T.G.B.validate_state(state);prefix.append(dict(actor=actor,key=wait,receipt=result['receipt']))
        A.need(len(contexts)==3 and {c['phase'] for c in contexts.values()}==set(S.PHASES),'SC27I_HOLDOUT_COVERAGE')
    finally:game.close()
    return contexts


def items_for(contexts):
    items=[]
    for cid,c in contexts.items():
        p=S.prompts(c['case'],c['context'],c['phase'])
        for ch in S.CHANNELS:
            for w in S.D.W:
                for arm,level in S.D.ARMS.items():
                    for rev in (False,True):items.append(dict(index=len(items),request=(p[ch][w,rev],level),expected=dict(id=cid,channel=ch,W=w,arm=arm,reverse=rev)))
    return items


def sampling_audit(contexts,row):
    """Offline cost/competence ablations, no loss of paired order symmetry.
    Center and three-point approximations use equal-weight means; existing
    evaluator receives repeated entries only to express those means for center.
    Three-point mean computed directly by composing samples and averaging.
    """
    out=[]
    for label,ws,channels in [('center-only',[100],S.CHANNELS),('three-scales',[110,100,90],S.CHANNELS),('phase-only',list(S.D.W),('phase',)),('phase-plus-short',list(S.D.W),('phase','short')),('phase-plus-long',list(S.D.W),('phase','long'))]:
        changes=0;maxerr=0.;details=[]
        for cid,c in contexts.items():
            values={ch:{int(w):v for w,v in m.items()} for ch,m in c['channels'].items()};phase=c['phase'];r=dict(row)
            for ch,k in [('phase',phase),('short','short'),('long','long')]:
                if ch not in channels:r[k]=0.
            original=S.evaluate(c['case'],values,row,phase);res=S.evaluate(c['case'],values,r,phase);selected=[v for v in res['samples'] if v['W'] in ws];p=c['case']['mathProbabilityX'];arms={a:S.D.bounded_signal(p,statistics.mean(v['amplified'][a]['signal'] for v in selected)) for a in S.ARMS}
            base=original['aggregate']['arms'];winner=c['case']['yIndex'] if arms['plus']['probabilityY']>.5 else c['case']['xIndex'];err=max(100*abs(base[a]['probabilityY']-arms[a]['probabilityY']) for a in S.ARMS);changes+=int(winner!=original['winner']);maxerr=max(maxerr,err);details.append(dict(id=cid,errorPP=err,winnerChanged=winner!=original['winner']))
        out.append(dict(name=label,requestsPerPair=6*len(ws)*len(channels),baselineRequestsPerPair=90,maxAggregatePPError=maxerr,winnerChanges=changes,details=details,admission=False))
    return out


def historical(args,root):
    """Reproduce historical request on an already-running original localhost
    server. No boot, deployment, or fallback to current CLEF API accepted.
    This measures old task latency, NOT same-state competence.
    """
    root.mkdir(parents=True,exist_ok=True);path=root/'historical-report.json';p=args.historical_request
    report=dict(status='BLOCKED',scope='historical task reproduction only; no directional competence claim',request=str(p),sourceInventory={})
    try:
        for base in (args.historical_root,args.historical_root/'source'):
            for name in ('serve_decisions.py','predict_toy_decisions.py','train_toy_decisions.py'):
                f=base/'scripts'/name
                if f.is_file():
                    report['sourceInventory'][str(f)]=S.C.sha(f)
                    dest=root/'historical-source'/base.name/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(f.read_bytes())
        data=p.read_bytes();report['requestSHA256']=S.C.sha(p);payload=json.loads(data);A.need('states' in payload,'SC27I_HISTORICAL_REQUEST_SCHEMA')
        def call():
            req=urllib.request.Request('http://127.0.0.1:9765/api/evaluate',data=data,headers={'Content-Type':'application/json'},method='POST');start=time.perf_counter()
            with urllib.request.urlopen(req,timeout=120) as r:v=json.load(r)
            elapsed=time.perf_counter()-start;A.need(v.get('schema')=='openjev-toy-inference-v1','SC27I_NOT_HISTORICAL_ENGINE');return elapsed,v
        warm,first=call();report['warmupSeconds']=warm;report['firstResponse']=first;timings=[];responses=[]
        for _ in range(10):
            secs,res=call();timings.append(secs);responses.append(res);report['seconds']=timings;H.save(path,report)
        report.update(status='HISTORICAL_TASK_MEASURED',medianSeconds=statistics.median(timings),requestsPerSecond=1/statistics.mean(timings),responses=responses)
    except Exception as e:report['error']=f'{type(e).__name__}: {e}'
    H.save(path,report);print('SC27I HISTORICAL',report['status'],path,flush=True);return int(report['status']=='BLOCKED')


def latest_h(reference,explicit=None):
    for path in ([explicit] if explicit else sorted(K.ROOT.glob('run-*/report.json'),key=lambda p:p.stat().st_mtime,reverse=True)):
        try:
            r=B.read_json(path)
            if r['status']=='DIAGNOSTIC_COMPLETE' and r['plan']['referenceSHA256']==S.C.sha(reference) and r['plan']['sources']==K.source_identity():return path,r
        except (OSError,ValueError,KeyError):pass
    raise ValueError('SC27I_COMPLETED_SC27H_REQUIRED')


def run(args,root):
    root.mkdir(parents=True,exist_ok=True);path=root/'report.json';ref=(args.reference or K.latest_reference()).resolve();reference,items,contexts,row,donor=K.load_evidence(ref);hp,prior=latest_h(ref,args.prior);A.need(reference['plan']['seed'] not in range(args.seed,args.seed+3),'SC27I_HOLDOUT_SEED_REUSES_CALIBRATION')
    plan=dict(reference=str(ref),referenceSHA256=S.C.sha(ref),prior=str(hp),priorSHA256=S.C.sha(hp),sources=K.source_identity()|{Path(__file__).name:S.C.sha(Path(__file__))},cells=args.cells,seed=args.seed,device=args.device,threads=args.threads,holdout=not args.retained_only,limits=dict(pp=K.PP_LIMIT,mass=K.MASS_LIMIT,logits=K.LOGIT_LIMIT))
    report=B.read_json(path) if path.exists() else dict(schema='nanojev.sc27i.recovery.v1',plan=plan,status='RUNNING',retained={},holdout={},priorFull=prior['full'],priorScreen=prior['screen'],sampling=sampling_audit(contexts,row),historicalHead=dict(status='BLOCKED_MATCHED_CONTRACT',reason='Original DecisionModel source and trained head not in supplied repository. Separate --historical-only reproduces old API task; no common signed intervention/readout contract yet.'),productionAdmitted=False,trainingSteps=0,calibrationCalls=0)
    A.need(report['plan']==plan,'SC27I_RESUME_DRIFT');report['status']='RUNNING';report.pop('error',None);H.save(path,report);print('SC27I REPORT',path,flush=True)
    try:
        import torch
        torch.set_float32_matmul_precision('highest');torch.backends.cuda.matmul.allow_tf32=False
        reader=A.load_reader(args);A.need(T.PC.runtime_identity(reader,args)==reference['runtimeIdentity'],'SC27I_RUNTIME_DRIFT')
        reader.delta=torch.tensor(donor['delta'],device=reader.device,dtype=torch.float32);A.need(H.digest(reader.delta.cpu().tolist())==donor['deltaSHA256'],'SC27I_DONOR_DRIFT')
        base={i['index']:i['expected'] for i in items}
        for name in args.cells:
            precision,kernel,form=CELLS[name];m,vals,enc=measure(reader,items,contexts,form,precision,kernel,root/'retained'/name);r=dict(m)
            if r['status']=='MEASURED':r['competence']=compare(items,vals,base,contexts,row,enc,form!='original')
            report['retained'][name]=r;H.save(path,report);print('SC27I CELL',name,r['status'],r.get('requestsPerSecond'),r.get('competence',{}).get('researchGatePassed'),flush=True)
        ctrl=report['retained']['fp32-control'];A.need(ctrl['status']=='MEASURED','SC27I_CONTROL_BLOCKED')
        for r in report['retained'].values():
            if r['status']=='MEASURED':r['speedupVsMatchedBranch']=r['requestsPerSecond']/ctrl['requestsPerSecond']
        # The branch control itself must satisfy the stricter per-scale/channel
        # criteria to interpret retention; holdout reference is the original
        # single forward (not the candidate). No winner selection from screen.
        passed=[n for n,r in report['retained'].items() if n!='fp32-control' and r.get('competence',{}).get('researchGatePassed') and r.get('speedupVsMatchedBranch',0)>1]
        report['holdoutCandidates']=passed;H.save(path,report)
        if not args.retained_only:
            fresh=fresh_contexts(root,args.seed,row,reference);newitems=items_for(fresh)
            # Exact original single inference, including input tokenization.
            # Retain raw independent control in one checkpoint per request.
            bp=root/'holdout-original.json';sig=H.digest([(i['request'],i['expected']) for i in newitems]);ck=B.read_json(bp) if bp.exists() else dict(signature=sig,rows=[]);A.need(ck['signature']==sig and len(ck['rows'])<=len(newitems),'SC27I_HOLDOUT_REFERENCE_DRIFT')
            for i,b in zip(newitems,ck['rows']):A.need(i['index']==b['index'] and b['seconds']>0,'SC27I_HOLDOUT_REFERENCE_COVERAGE')
            for i in newitems[len(ck['rows']):]:
                start=time.perf_counter();v=reader.forward(*i['request']);ck['rows'].append(dict(index=i['index'],seconds=time.perf_counter()-start,value=v));H.save(bp,ck)
                if (i['index']+1)%30==0:print('SC27I HOLDOUT ORIGINAL',i['index']+1,'/',len(newitems),flush=True)
            newbase={b['index']:b['value'] for b in ck['rows']};report['holdoutOriginalRequestsPerSecond']=len(newitems)/sum(b['seconds'] for b in ck['rows'])
            for name in ['fp32-control',*passed]:
                precision,kernel,form=CELLS[name];m,vals,enc=measure(reader,newitems,fresh,form,precision,kernel,root/'holdout'/name);r=dict(m)
                if r['status']=='MEASURED':r['competence']=compare(newitems,vals,newbase,fresh,row,enc,form!='original')
                report['holdout'][name]=r;H.save(path,report);print('SC27I HOLDOUT',name,r['status'],r.get('requestsPerSecond'),r.get('competence',{}).get('researchGatePassed'),flush=True)
        report['branchControlHeldoutPassed']=report['holdout'].get('fp32-control',{}).get('competence',{}).get('researchGatePassed')
        report['researchCandidates']=[n for n in passed if report['holdout'].get(n,{}).get('competence',{}).get('researchGatePassed') and report['holdout'].get(n,{}).get('requestsPerSecond',0)>report['holdout'].get('fp32-control',{}).get('requestsPerSecond',float('inf'))]
        reader.assert_frozen();report['status']='DIAGNOSTIC_COMPLETE'
    except KeyboardInterrupt:report['status']='INTERRUPTED';H.save(path,report);print('SC27I RESUME --resume',root,flush=True);return 130
    except Exception as e:report.update(status='BLOCKED',error=f'{type(e).__name__}: {e}')
    H.save(path,report);print('SC27I RESULT',report['status'],path,flush=True);return int(report['status']!='DIAGNOSTIC_COMPLETE')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true');p.add_argument('--reference',type=Path);p.add_argument('--prior',type=Path);p.add_argument('--resume',type=Path);p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4);p.add_argument('--seed',type=int,default=62028412);p.add_argument('--cells',nargs='+',choices=list(CELLS),default=[n for n in CELLS if n not in ('fp16-flash','fp16-efficient')]);p.add_argument('--retained-only',action='store_true');p.add_argument('--historical-only',action='store_true');p.add_argument('--historical-request',type=Path,default=Path.home()/'archive'/'unit_ai_test.json');p.add_argument('--historical-root',type=Path,default=Path.home()/'NanoJev');a=p.parse_args(argv)
    if a.threads<1 or len(set(a.cells))!=len(a.cells) or 'fp32-control' not in a.cells:p.error('Unique cells including fp32-control required')
    if not a.run:print(json.dumps(dict(cells=a.cells,retainedRequestsPerCell=270,holdoutRequestsPerCell=270,historicalOnly=a.historical_only),indent=2));return 0
    root=a.resume or ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}'
    if a.resume:
        if a.historical_only or not (root/'report.json').is_file():p.error('Resume requires existing recovery report')
        bound=B.read_json(root/'report.json')['plan']
        if not a.reference:a.reference=Path(bound['reference'])
        if not a.prior:a.prior=Path(bound['prior'])
    return historical(a,root) if a.historical_only else run(a,root)

if __name__=='__main__':raise SystemExit(main())
