"""SC27H: bounded, headless inference-kernel diagnosis from a completed SC27G1 report.
No campaign, precheck generation, training, runtime admission or scheduler changes.
"""
from __future__ import annotations
import argparse, gc, hashlib, json, math, statistics, time
from collections import defaultdict
from pathlib import Path
from tools import nanojev_sc27_schedule_bakeoff as B
from tools import sc27_scheduler as M
A,H,S,T=B.A,B.H,B.S,B.T
ROOT=M.ROOT.parent/'SC27H-inference'
PRECISIONS=('fp32','tf32','fp16','bf16')
SIZES=(1,2,4,8,16)
# Research screen only. Existing SC27 gate is evaluated separately and unchanged.
PP_LIMIT=.1
MASS_LIMIT=.001
LOGIT_LIMIT=.05


def source_identity():
    return dict(M.sources(), **{Path(__file__).name:S.C.sha(Path(__file__))})


def load_evidence(path):
    report=B.read_json(path)
    A.need(report['status'] in ('SEQUENTIAL_ONLY','PARTIAL_SCOPE_QUALIFIED') and report['precheck']['status']=='PASS' and report['calibration']['status']=='PASS','SC27H_REFERENCE_NOT_COMPLETE')
    A.need(report['sources']==M.sources(),'SC27H_REFERENCE_SOURCE_DRIFT')
    binding=report['binding']; row=binding['row']; folder=path.parent/report['preparation']/'precheck-20x'
    A.need(B.manifest(folder)==binding['precheckFiles'],'SC27H_REFERENCE_RECEIPT_DRIFT')
    items,contexts=B.precheck_workload(folder,row)
    donor=B.read_json(folder/'intervention.json')
    A.need(donor['layer']==H.LAYER and donor['strength']==H.STRENGTH and donor['donors']==list(H.DONORS) and H.digest(donor['delta'])==donor['deltaSHA256'],'SC27H_DONOR_DRIFT')
    return report,items,contexts,row,donor


def select_screen(items):
    # One full channel/direction/order triplet per scale, across every phase.
    # All five scales retained for final confirmation; no claims from this screen.
    return [i for i in items if i['expected']['W']==100]


def make_groups(items,encoded,engine,size):
    if engine=='branch':
        bins=defaultdict(list)
        for i in items:
            e=i['expected'];bins[(e['id'],e['channel'],e['W'],e['reverse'])].append(i)
        groups=list(bins.values())
        A.need(all(len(g)==3 and {i['request'][1] for i in g}=={0,1,-1} for g in groups),'SC27H_BRANCH_TRIPLET_REQUIRED')
        return groups
    if engine=='bucket':
        items=sorted(items,key=lambda i:len(encoded[i['index']][0]))
    return [items[k:k+size] for k in range(0,len(items),size)]


def pack(reader, group, encoded):
    torch=reader.torch; pairs=[encoded[i['index']] for i in group]
    lengths=[len(ids) for ids,_ in pairs]; width=max(lengths);pad=reader.tok.pad_token_id
    if pad is None:pad=reader.tok.eos_token_id
    A.need(type(pad) is int and min(lengths)>0,'SC27H_PAD_INPUT')
    # One CPU construction and transfer per tensor; no row-wise GPU writes.
    x=torch.tensor([ids+[pad]*(width-len(ids)) for ids,_ in pairs],dtype=torch.long,device='cpu').to(reader.device)
    mask=torch.tensor([[1]*n+[0]*(width-n) for n in lengths],dtype=torch.long,device='cpu').to(reader.device)
    last=torch.tensor([n-1 for n in lengths],device='cpu').to(reader.device)
    labels=torch.tensor([labels for _,labels in pairs],device='cpu').to(reader.device)
    return x,mask,last,labels,pairs,lengths


def hidden(out):return out[0] if isinstance(out,tuple) else out


def readout(reader,z,labels,pairs):
    torch=reader.torch; z=z.float(); ab=z.gather(1,labels)
    mass=(ab.logsumexp(1)-z.logsumexp(1)).exp()
    # Single host copy for all logits and masses, not 3 synchronizations/row.
    vals=torch.cat((ab,mass[:,None]),dim=1).cpu().tolist()
    A.need(all(all(math.isfinite(v) for v in r) and 0<=r[2]<=1 for r in vals),'SC27H_NONFINITE')
    return [dict(logits=v[:2],choiceProbabilityMass=v[2],labelTokenIDs=lab,inputSHA256=H.digest(ids)) for v,(ids,lab) in zip(vals,pairs)]


class Marks:
    """GPU event timings for diagnostic stages; one synchronization at end."""
    def __init__(self,reader):
        self.cuda=reader.torch.cuda if str(reader.device).startswith('cuda') else None;self.points=[]
    def mark(self,name):
        if self.cuda:
            ev=self.cuda.Event(enable_timing=True);ev.record();self.points.append((name,ev))
        else:self.points.append((name,time.perf_counter()))
    def result(self):
        if self.cuda:self.cuda.synchronize()
        return {b: (x.elapsed_time(y)/1000 if self.cuda else y-x) for (a,x),(b,y) in zip(self.points,self.points[1:])}


def optimized(reader,group,encoded,engine):
    torch=reader.torch;mark=Marks(reader);mark.mark('start')
    x,mask,last,labels,pairs,lengths=pack(reader,group,encoded);mark.mark('pack')
    n=len(group);rows=torch.arange(n,device=reader.device)
    levels=[i['request'][1] for i in group]
    def hook(_module,_args,out):
        t=hidden(out); A.need(tuple(t.shape[:2])==tuple(x.shape),'SC27H_RESIDUAL_SHAPE')
        scale=torch.tensor(levels,device='cpu',dtype=t.dtype).to(t.device)[:,None]
        z=t.clone();z[rows,last]=z[rows,last]+scale*reader.delta.to(t.device,t.dtype)
        return (z,*out[1:]) if isinstance(out,tuple) else z
    handle=reader.layer.register_forward_hook(hook) if any(levels) else None
    try:
        with torch.inference_mode():
            if engine=='vector':
                # Same union-of-positions projection as SC27G1; vectorized I/O.
                positions=sorted(set(k-1 for k in lengths));select=torch.tensor(positions,device=reader.device)
                z=reader.model(input_ids=x,attention_mask=mask,use_cache=False,return_dict=True,logits_to_keep=select).logits
                idx=torch.tensor([positions.index(k-1) for k in lengths],device=reader.device);z=z[rows,idx];mark.mark('backboneAndHead')
            else:
                out=reader.model.model(input_ids=x,attention_mask=mask,use_cache=False,return_dict=True)
                mark.mark('backbone');z=reader.model.lm_head(out.last_hidden_state[rows,last]);mark.mark('head')
            vals=readout(reader,z,labels,pairs);mark.mark('readout')
        reader.calls+=n
        return vals,mark.result(),dict(prefixRows=n,suffixRows=n,paddedTokens=n*max(lengths),realTokens=sum(lengths),vocabPositions=n*(len(set(lengths)) if engine=='vector' else 1))
    finally:
        if handle:handle.remove()


def expand_arg(x,n,torch):
    # Single-prompt suffix arguments can broadcast over the two branches.
    # Never share mutable KV cache/state. Unknown objects fail closed.
    if x is None or isinstance(x,(bool,int,float,str)):return x
    if torch.is_tensor(x):return x.expand(n,*x.shape[1:]) if x.ndim>=2 and x.shape[0]==1 else x
    if isinstance(x,tuple):return tuple(expand_arg(v,n,torch) for v in x)
    if isinstance(x,list):return [expand_arg(v,n,torch) for v in x]
    if isinstance(x,dict):return {k:expand_arg(v,n,torch) for k,v in x.items()}
    raise ValueError('SC27H_UNSUPPORTED_SUFFIX_ARGUMENT '+type(x).__name__)


def split_call(args,kwargs):
    kw=dict(kwargs)
    if args:
        A.need('hidden_states' not in kw,'SC27H_DUPLICATE_HIDDEN');return args[0],tuple(args[1:]),kw,False
    A.need('hidden_states' in kw,'SC27H_HIDDEN_ARGUMENT');return kw.pop('hidden_states'),(),kw,True


def branch(reader,group,encoded):
    """One neutral forward supplies prefix activation and actual per-layer call
    templates. Replay only suffix layers for +/- rows; no assumed mask/rope API.
    Neutral suffix runs once, +/- suffix once as a two-row batch. Prefix runs once.
    """
    torch=reader.torch;mark=Marks(reader);mark.mark('start')
    ordered=sorted(group,key=lambda i:{0:0,1:1,-1:2}[i['request'][1]])
    neutral=ordered[0];x,mask,last,labels,pairs,lengths=pack(reader,[neutral],encoded)
    A.need(all(encoded[i['index']]==pairs[0] for i in ordered),'SC27H_BRANCH_TOKEN_MISMATCH')
    mark.mark('pack');layers=list(reader.model.model.layers);site=next(j for j,m in enumerate(layers) if m is reader.layer)
    A.need(site+1<len(layers),'SC27H_NO_SUFFIX');templates=[];saved=[]
    def capture(_m,_a,out):saved.append(hidden(out))
    def template(module,args,kwargs):
        _,tail,kw,by_keyword=split_call(args,kwargs);templates.append((module,tail,kw,by_keyword))
    handles=[reader.layer.register_forward_hook(capture)]+[m.register_forward_pre_hook(template,with_kwargs=True) for m in layers[site+1:]]
    try:
        with torch.inference_mode():
            out=reader.model.model(input_ids=x,attention_mask=mask,use_cache=False,return_dict=True)
        mark.mark('neutralBackbone')
    finally:
        for h in handles:h.remove()
    A.need(len(saved)==1 and [m for m,*_ in templates]==layers[site+1:],'SC27H_SUFFIX_CAPTURE_COVERAGE')
    with torch.inference_mode():
        z=saved[0].expand(2,-1,-1).clone();delta=reader.delta.to(z.device,z.dtype)
        z[0,-1]=z[0,-1]+delta;z[1,-1]=z[1,-1]-delta
        for module,tail,kw,by_keyword in templates:
            A.need(not any(kw.get(k) is not None for k in ('past_key_value','past_key_values')) and not kw.get('use_cache',False),'SC27H_MUTABLE_CACHE')
            tail=expand_arg(tail,2,torch);kw=expand_arg(kw,2,torch)
            z=hidden(module(*tail,hidden_states=z,**kw) if by_keyword else module(z,*tail,**kw))
            A.need(z.ndim==3 and z.shape[0]==2,'SC27H_SUFFIX_SHAPE')
        z=reader.model.model.norm(z);mark.mark('branchedSuffix')
        z=reader.model.lm_head(torch.cat((out.last_hidden_state[:,-1],z[:,-1]),0));mark.mark('head')
        vals=readout(reader,z,labels.expand(3,-1),pairs*3);mark.mark('readout')
    reader.calls+=3
    by={i['index']:v for i,v in zip(ordered,vals)}
    return [by[i['index']] for i in group],mark.result(),dict(prefixRows=1,suffixRows=3,paddedTokens=3*lengths[0],realTokens=3*lengths[0],vocabPositions=3,sharedPrefixLayers=site+1,totalLayers=len(layers))


def metrics(items,values,contexts,row,full):
    identity=True;maxlog=maxmass=0.;finite=True
    for i in items:
        old=i['expected'];new=values[i['index']];identity &= all(old[k]==new[k] for k in ('inputSHA256','labelTokenIDs'))
        maxlog=max(maxlog,*[abs(a-b) for a,b in zip(old['logits'],new['logits'])]);maxmass=max(maxmass,abs(old['choiceProbabilityMass']-new['choiceProbabilityMass']))
        finite &= all(math.isfinite(v) for v in new['logits']+[new['choiceProbabilityMass']])
    p=dict(inputIdentity=bool(identity),finite=bool(finite),maxLogitError=maxlog,maxChoiceMassError=maxmass,scope='full' if full else 'screen_raw_only')
    if full:
        q=B.frozen_parity(items,values,contexts,row);p.update(q);p['originalGatePassed']=q['passed']
        p['researchParityPassed']=bool(identity and finite and q['directionParity'] and q['pairWinnerParity'] and q['maxProbabilityPPError']<=PP_LIMIT and maxmass<=MASS_LIMIT and maxlog<=LOGIT_LIMIT)
    else:p['researchParityPassed']=None
    return p


def sweep(reader,items,encoded,contexts,row,engine,size,full,folder):
    groups=make_groups(items,encoded,engine,size);cuda=reader.torch.cuda if str(reader.device).startswith('cuda') else None
    path=folder/'checkpoint.json';folder.mkdir(parents=True,exist_ok=True)
    sig=H.digest([[i['index'] for i in g] for g in groups]);ck=B.read_json(path) if path.exists() else dict(signature=sig,batches=[])
    A.need(ck['signature']==sig and len(ck['batches'])<=len(groups),'SC27H_CHECKPOINT_DRIFT')
    for g,b in zip(groups,ck['batches']):
        A.need(b['indices']==[i['index'] for i in g] and len(b['values'])==len(g) and b['seconds']>0,'SC27H_CHECKPOINT_COVERAGE')
    if 'result' in ck:return ck['result']
    def execute(g):
        before=reader.calls
        if engine=='legacy':
            vals=M.batch_forward(reader,[i['request'] for i in g]);parts={};lengths=[len(encoded[i['index']][0]) for i in g];counts=dict(prefixRows=len(g),suffixRows=len(g),paddedTokens=len(g)*max(lengths),realTokens=sum(lengths))
        elif engine=='branch':vals,parts,counts=branch(reader,g,encoded)
        else:vals,parts,counts=optimized(reader,g,encoded,engine)
        A.need(len(vals)==len(g)==reader.calls-before,'SC27H_CALL_ACCOUNTING');return vals,parts,counts
    try:
        if groups and len(ck['batches'])<len(groups):
            # Warm up a largest-width batch; exclude from throughput, report cost.
            g=max(groups,key=lambda g:len(g)*max(len(encoded[i['index']][0]) for i in g));start=time.perf_counter();execute(g)
            if cuda:cuda.synchronize()
            ck['warmupSeconds']=ck.get('warmupSeconds',0)+time.perf_counter()-start
        for n in range(len(ck['batches']),len(groups)):
            g=groups[n]
            if cuda:cuda.synchronize();cuda.reset_peak_memory_stats()
            start=time.perf_counter();vals,parts,counts=execute(g)
            if cuda:cuda.synchronize()
            elapsed=time.perf_counter()-start
            ck['batches'].append(dict(indices=[i['index'] for i in g],values=vals,seconds=elapsed,parts=parts,counts=counts,peakAllocatedBytes=cuda.max_memory_allocated() if cuda else None,peakReservedBytes=cuda.max_memory_reserved() if cuda else None))
            H.save(path,ck)
            if (n+1)%10==0 or n+1==len(groups):print('SC27H PROGRESS',folder.name,n+1,'/',len(groups),flush=True)
    except Exception as e:
        status='OOM' if isinstance(e,reader.torch.OutOfMemoryError) else 'BLOCKED';ck['result']=dict(status=status,error=f'{type(e).__name__}: {e}',completedGroups=len(ck['batches']));H.save(path,ck)
        if cuda:cuda.empty_cache()
        return ck['result']
    values={};parts=defaultdict(float);counts=defaultdict(int)
    for g,b in zip(groups,ck['batches']):
        A.need(b['indices']==[i['index'] for i in g] and len(b['values'])==len(g) and b['seconds']>0,'SC27H_CHECKPOINT_COVERAGE')
        values.update(zip(b['indices'],b['values']));
        for k,v in b['parts'].items():parts[k]+=v
        for k,v in b['counts'].items():
            if k not in ('sharedPrefixLayers','totalLayers'):counts[k]+=v
    A.need(len(values)==len(items),'SC27H_COVERAGE');elapsed=sum(b['seconds'] for b in ck['batches'])
    p=metrics(items,values,contexts,row,full)
    ck['result']=dict(status='MEASURED',requests=len(items),groups=len(groups),seconds=elapsed,requestsPerSecond=len(items)/elapsed,parity=p,stageSeconds=dict(parts),counts=dict(counts),warmupSeconds=ck.get('warmupSeconds',0),timingScope='includes original tokenization' if engine=='legacy' else 'pretokenized; includes tensor packing and host readout; tokenization reported separately',peakAllocatedBytes=max((b['peakAllocatedBytes'] or 0 for b in ck['batches']),default=0) if cuda else None,peakReservedBytes=max((b['peakReservedBytes'] or 0 for b in ck['batches']),default=0) if cuda else None)
    H.save(path,ck);return ck['result']


def configurations(precision,sizes):
    # FP32 ablations isolate old readout, vectorized I/O, final-token projection,
    # padding and shared prefix. Other precisions test optimized paths only.
    engines=('legacy','vector','gather','bucket') if precision=='fp32' else ('gather','bucket')
    return [(e,s) for e in engines for s in sizes if not(e=='legacy' and s not in (1,8))]+[('branch',3)]


def latest_reference():
    paths=sorted(M.ROOT.glob('run-*/schedule-report.json'),key=lambda p:p.stat().st_mtime,reverse=True)
    for p in paths:
        try:
            r=B.read_json(p)
            if r.get('status') in ('SEQUENTIAL_ONLY','PARTIAL_SCOPE_QUALIFIED') and r.get('sources')==M.sources() and r.get('frozenRequests')==270:return p
        except (OSError,ValueError):pass
    raise ValueError('SC27H_NO_COMPATIBLE_REFERENCE; pass --reference exact schedule-report.json')


def run(args,root):
    root.mkdir(parents=True,exist_ok=True);path=root/'report.json';ref=(args.reference or latest_reference()).resolve()
    reference,items,contexts,row,donor=load_evidence(ref);screen=select_screen(items);A.need(len(screen)==54,'SC27H_SCREEN_COVERAGE')
    plan=dict(reference=str(ref),referenceSHA256=S.C.sha(ref),sources=source_identity(),precisions=args.precisions,sizes=args.batch_sizes,threads=args.threads,device=args.device,fullAll=args.full_all,screenOnly=args.screen_only,screenRequests=len(screen),fullRequests=len(items),researchLimits=dict(probabilityPP=PP_LIMIT,choiceMass=MASS_LIMIT,logits=LOGIT_LIMIT))
    report=B.read_json(path) if path.exists() else dict(schema='nanojev.sc27h.inference-bakeoff.v1',plan=plan,status='RUNNING',screen=[],full=[],neutral=[],legacy=reference['frozen'],productionAdmitted=False,campaignsRun=0,prechecksRun=0)
    A.need(report['plan']==plan,'SC27H_RESUME_PLAN_DRIFT');report['status']='RUNNING';H.save(path,report);print('SC27H REPORT',path,flush=True)
    import torch
    oldprecision=torch.get_float32_matmul_precision();oldtf32=torch.backends.cuda.matmul.allow_tf32
    try:
        for precision in args.precisions:
            if precision=='bf16' and args.device=='cuda' and not torch.cuda.is_bf16_supported():
                report.setdefault('unsupported',{})[precision]='CUDA BF16 unavailable';H.save(path,report);continue
            torch.set_float32_matmul_precision('highest');torch.backends.cuda.matmul.allow_tf32=False
            reader=A.load_reader(args)
            try:
                identity=T.PC.runtime_identity(reader,args);A.need(identity==reference['runtimeIdentity'],'SC27H_REFERENCE_RUNTIME_DRIFT')
                reader.delta=torch.tensor(donor['delta'],device=reader.device,dtype=torch.float32)
                A.need(H.digest(reader.delta.cpu().tolist())==donor['deltaSHA256'],'SC27H_DONOR_TENSOR_DRIFT')
                if precision=='tf32':torch.set_float32_matmul_precision('high');torch.backends.cuda.matmul.allow_tf32=True
                elif precision in ('fp16','bf16'):reader.model.to(dtype={'fp16':torch.float16,'bf16':torch.bfloat16}[precision])
                actual=dict(dtype=str(next(reader.model.parameters()).dtype),matmulPrecision=torch.get_float32_matmul_precision(),allowTF32=torch.backends.cuda.matmul.allow_tf32)
                # Tokenize once, with original exact label-boundary checks; timed separately.
                start=time.perf_counter();cache={};encoded={}
                for i in items:
                    q=i['request'][0]
                    if q not in cache:cache[q]=H.encode_choice(reader.tok,q)
                    ids,lab=cache[q];A.need(H.digest(ids)==i['expected']['inputSHA256'] and lab==i['expected']['labelTokenIDs'],'SC27H_TOKEN_BINDING');encoded[i['index']]=cache[q]
                report.setdefault('runtime',{})[precision]=dict(**actual,uniquePrompts=len(cache),tokenizationSeconds=time.perf_counter()-start);H.save(path,report)
                def cell(section,subset,engine,size,full=False):
                    name=f'{section}-{precision}-{engine}-{size}';folder=root/'cells'/name
                    m=sweep(reader,subset,encoded,contexts,row,engine,size,full,folder)
                    r=dict(precision=precision,engine=engine,batchSize=size,**m)
                    if full and m['status']=='MEASURED':
                        baseline=next((x for x in reference['frozen'] if x.get('policy')=='institutional' and x.get('batchSize')==1 and x.get('status')=='PASS'),None)
                        if baseline:r['historicalSpeedup']=baseline['seconds']/m['seconds']
                        if engine!='legacy':
                            r['secondsIncludingOneTimeFullTokenization']=m['seconds']+report['runtime'][precision]['tokenizationSeconds']
                            if baseline:r['historicalSpeedupIncludingTokenization']=baseline['seconds']/r['secondsIncludingOneTimeFullTokenization']
                    report[section]=[x for x in report[section] if (x['precision'],x['engine'],x['batchSize'])!=(precision,engine,size)]+[r];H.save(path,report)
                    print('SC27H CELL',name,m['status'],m.get('requestsPerSecond'),m.get('parity',{}).get('researchParityPassed'),flush=True);return r
                if precision=='fp32':
                    neutral=[i for i in screen if i['request'][1]==0]
                    for e in ('legacy','gather'):
                        for s in (1,max(args.batch_sizes)):cell('neutral',neutral,e,s)
                candidates=[]
                for e,s in configurations(precision,args.batch_sizes):
                    r=cell('screen',screen,e,s)
                    if r['status']=='MEASURED':candidates.append(r)
                # Confirm fastest promising arm per precision, plus the FP32
                # branch/nonbranch comparator. Screen-only is an explicit option.
                # Prefer raw-compatible screens; report the fastest diagnostic
                # even if none pass raw bounds, rather than hide the failure.
                def fastest(pool):
                    ok=[r for r in pool if r['parity']['inputIdentity'] and r['parity']['finite'] and r['parity']['maxLogitError']<=LOGIT_LIMIT and r['parity']['maxChoiceMassError']<=MASS_LIMIT]
                    return max(ok or pool,key=lambda r:r['requestsPerSecond'])
                if args.screen_only:selected=[]
                elif args.full_all:selected=candidates
                else:
                    pools=([r for r in candidates if r['engine']!='branch'],[r for r in candidates if r['engine']=='branch']) if precision=='fp32' else (candidates,)
                    selected=[fastest(pool) for pool in pools if pool]
                for r in selected:cell('full',items,r['engine'],r['batchSize'],True)
                reader.assert_frozen()
            finally:
                del reader;gc.collect()
                if args.device=='cuda':torch.cuda.empty_cache()
        report['status']=('SCREEN_COMPLETE' if args.screen_only else 'DIAGNOSTIC_COMPLETE') if any(r['status']=='MEASURED' for r in report['screen']) else 'BLOCKED_NO_MEASUREMENTS';report['researchParityCandidates']=[dict(precision=r['precision'],engine=r['engine'],batchSize=r['batchSize'],requestsPerSecond=r['requestsPerSecond']) for r in report['full'] if r.get('parity',{}).get('researchParityPassed')]
    except KeyboardInterrupt:report['status']='INTERRUPTED';H.save(path,report);print('SC27H RESUME --resume',root,flush=True);return 130
    except Exception as e:report.update(status='BLOCKED',error=f'{type(e).__name__}: {e}')
    finally:torch.set_float32_matmul_precision(oldprecision);torch.backends.cuda.matmul.allow_tf32=oldtf32
    H.save(path,report);print('SC27H RESULT',report['status'],path,flush=True);return int(report['status'] not in ('DIAGNOSTIC_COMPLETE','SCREEN_COMPLETE'))


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true');p.add_argument('--reference',type=Path);p.add_argument('--resume',type=Path);p.add_argument('--device',choices=('cpu','cuda'),default='cuda');p.add_argument('--threads',type=int,default=4);p.add_argument('--precisions',choices=PRECISIONS,nargs='+',default=list(PRECISIONS));p.add_argument('--batch-sizes',type=int,nargs='+',default=list(SIZES));p.add_argument('--full-all',action='store_true',help='Confirm every measured screen cell (expensive).');p.add_argument('--screen-only',action='store_true',help='Run diagnostic screen without full parity confirmation.');a=p.parse_args(argv)
    if a.full_all and a.screen_only:p.error('Choose --full-all or --screen-only, not both')
    if a.threads<1 or sorted(set(a.batch_sizes))!=a.batch_sizes or any(s not in SIZES for s in a.batch_sizes) or len(set(a.precisions))!=len(a.precisions):p.error('Invalid sweep bounds')
    if not a.run:print(json.dumps(dict(precisions=a.precisions,batchSizes=a.batch_sizes,screenRequests=54,fullRequests=270,headless=True,campaigns=0,precheck=0),indent=2));return 0
    if a.resume:
        if not (a.resume/'report.json').is_file():p.error('Resume needs existing report directory')
        if not a.reference:a.reference=Path(B.read_json(a.resume/'report.json')['plan']['reference'])
    return run(a,a.resume or ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}')

if __name__=='__main__':raise SystemExit(main())
