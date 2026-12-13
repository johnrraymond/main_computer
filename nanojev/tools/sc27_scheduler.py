"""SC27 reusable inference batching and scheduler policy boundaries.
No native execution authority. A logical call is one prompt, not one GPU forward.
"""
from __future__ import annotations
from collections import defaultdict
from pathlib import Path
import hashlib
import json
import math
import threading
import time
from tools import nanojev_sc25b_temporal_smoke as S

H,A=S.H,S.A
POLICIES=('sequential','institutional','civilization','rival','global','greedy')
LIVE=('sequential','institutional','greedy')
SIZES=(1,2,4,8,16,32,64,128)
LOGIT_TOL=1e-5
PP_TOL=.01
ROOT=S.ROOT.parent/'SC27-scheduling'
PROFILE=ROOT/'latest-admission.json'
BLOCKED={
    'civilization':'Future institutional plans require the preceding native orders to commit.',
    'rival':'The retained rival policies make no neural requests; future native actors are not authorized to plan.',
    'global':'Cross-actor preparation requires a separately qualified speculative-state contract.'}


def sources():
    here=Path(__file__).parent
    names=('sc27_scheduler.py','nanojev_sc27_schedule_bakeoff.py','nanojev_sc24_logit_pilot.py','nanojev_sc25b_temporal_smoke.py','nanojev_sc25_game_smoke.py','nanojev_sc26a_execution_smoke.py','nanojev_sc19e_campaign.py')
    return {name:hashlib.sha256((here/name).read_bytes()).hexdigest() for name in names}


def batch_forward(reader,requests):
    """One real masked tensor forward; row-specific final token intervention.
    Right padding preserves the native unpadded position indices. Never mix
    readers/models/donor directions. No training, generation or KV cache.
    """
    if not requests:return []
    if len(requests)==1:return [reader.forward(*requests[0])]
    torch=reader.torch
    encoded=[H.encode_choice(reader.tok,q) for q,_ in requests]
    lengths=[len(ids) for ids,_ in encoded]
    if not all(lengths):raise ValueError('SC27_EMPTY_INPUT')
    pad=reader.tok.pad_token_id
    if pad is None:pad=reader.tok.eos_token_id
    if type(pad) is not int:raise ValueError('SC27_PAD_TOKEN_UNAVAILABLE')
    width=max(lengths); n=len(requests)
    x=torch.full((n,width),pad,dtype=torch.long,device=reader.device)
    mask=torch.zeros_like(x)
    for i,(ids,_) in enumerate(encoded):
        x[i,:len(ids)]=torch.tensor(ids,device=reader.device);mask[i,:len(ids)]=1
    rows=torch.arange(n,device=reader.device);last=torch.tensor(lengths,device=reader.device)-1
    levels=[level for _,level in requests]
    def hook(_module,_args,out):
        t=out[0] if isinstance(out,tuple) else out
        A.need(t.ndim==3 and tuple(t.shape[:2])==(n,width),'SC27_RESIDUAL_SHAPE')
        A.need(reader.delta is not None,'MISSING_DONOR_DIRECTION')
        z=t.clone(); scale=torch.tensor(levels,dtype=t.dtype,device=t.device)[:,None]
        z[rows,last]=z[rows,last]+scale*reader.delta.to(device=t.device,dtype=t.dtype)
        return (z,*out[1:]) if isinstance(out,tuple) else z
    handle=reader.layer.register_forward_hook(hook) if any(levels) else None
    try:
        with torch.inference_mode():
            # Qwen's native causal LM supports logits_to_keep. Select the union
            # of true last-token positions, avoiding a full padded vocab tensor.
            import inspect
            if 'logits_to_keep' in inspect.signature(reader.model.forward).parameters:
                positions=sorted(set(i-1 for i in lengths)); select=torch.tensor(positions,device=reader.device)
                logits=reader.model(input_ids=x,attention_mask=mask,use_cache=False,return_dict=True,logits_to_keep=select).logits
                index=torch.tensor([positions.index(i-1) for i in lengths],device=reader.device)
                z=logits[rows,index].float()
            else:
                z=reader.model(input_ids=x,attention_mask=mask,use_cache=False,return_dict=True).logits[rows,last].float()
            out=[]
            for i,(ids,labels) in enumerate(encoded):
                a,b=(float(z[i,j]) for j in labels)
                mass=float(torch.exp(torch.logsumexp(z[i,labels],dim=0)-torch.logsumexp(z[i],dim=0)))
                A.need(all(math.isfinite(v) for v in (a,b,mass)) and 0<=mass<=1,'SC27_NONFINITE_LOGITS')
                out.append(dict(logits=[a,b],labelTokenIDs=labels,choiceProbabilityMass=mass,inputSHA256=H.digest(ids)))
            reader.calls+=n
            return out
    finally:
        if handle is not None:handle.remove()


def groups(items,policy,size):
    """Frozen workload grouping. No future actor is authorized by this helper.
    Each item includes request, original position, actor, round and stage.
    """
    if policy not in POLICIES or type(size) is not int or size not in SIZES:raise ValueError('SC27_INVALID_POLICY')
    if policy=='sequential':return [[i] for i in items]
    bins=defaultdict(list)
    for i in items:
        if policy=='institutional':key=(i['round'],i['actor'],i['stage'])
        elif policy=='civilization':key=(i['round'],i['actor']//6)
        elif policy=='rival':
            if i['actor']<6:continue
            key=(i['round'],)
        elif policy=='global':key=(i['round'],)
        else:key=() # all ready work; shortest prompts first to reduce padding
        bins[key].append(i)
    out=[]
    for group in bins.values():
        if policy=='greedy':group=sorted(group,key=lambda i:len(i['request'][0]))
        out.extend(group[j:j+size] for j in range(0,len(group),size))
    return out


def dispatch(reader,items,policy,size):
    results={};batches=[]
    for group in groups(items,policy,size):
        start=time.perf_counter_ns();values=batch_forward(reader,[i['request'] for i in group]);elapsed=time.perf_counter_ns()-start
        A.need(len(values)==len(group),'SC27_BATCH_COVERAGE')
        for i,v in zip(group,values):
            A.need(i['index'] not in results,'SC27_DUPLICATE_RESULT');results[i['index']]=v
        batches.append(dict(size=len(group),elapsedNs=elapsed))
    return results,batches


class Runtime:
    """Requested policy changes are latched only at native action boundaries."""
    def __init__(self,policy='sequential',speed=100,admitted=None):
        self.lock=threading.RLock();self.admitted={'sequential':1,**(admitted or {})}
        if any(k not in LIVE or v not in SIZES or (k!='sequential' and v<2) for k,v in self.admitted.items()):raise ValueError('SC27_INVALID_ADMISSION')
        self.active='sequential';self.requested='sequential';self.speed=100;self.events=[];self.timings=[];self.batches=[]
        self.request(policy,speed)
    def request(self,policy=None,speed=None):
        with self.lock:
            if policy is not None and policy not in self.admitted:raise ValueError(BLOCKED.get(policy,'Scheduler requires a matching headless admission report'))
            if speed is not None and (type(speed) is not int or not 10<=speed<=100):raise ValueError('Game speed must be 10–100 percent')
            if policy is not None:self.requested=policy
            if speed is not None:self.speed=speed
    def begin(self,actor,round_index):
        with self.lock:
            if self.active!=self.requested:
                self.events.append(dict(previous=self.active,policy=self.requested,actor=actor,round=round_index+1));self.active=self.requested
            return self.active
    def stage(self,reader,items):
        with self.lock:policy=self.active;size=self.admitted[policy]
        # Only the current actor's ready stage may reach live dispatch.
        A.need(policy in LIVE and len({(i['round'],i['actor'],i['stage']) for i in items})<=1,'SC27_LIVE_SCOPE')
        values,batches=dispatch(reader,items,policy,size)
        with self.lock:self.batches.extend(dict(policy=policy,**b) for b in batches)
        return values
    def timing(self,event,manual_ns=0):
        if event['kind']!='action':return 0.
        with self.lock:
            elapsed=max(0,event['elapsedNs']-manual_ns)/1e9
            self.timings.append(dict(policy=self.active,actor=event['actor'],round=event['round'],seconds=elapsed))
            return elapsed
    def snapshot(self):
        with self.lock:
            profiles={}
            for policy in self.admitted:
                samples=[r['seconds'] for r in self.timings if r['policy']==policy and r['seconds']>0]
                profiles[policy]=dict(actions=len(samples),actionsPerSecond=len(samples)/sum(samples) if samples else None)
            return dict(active=self.active,requested=self.requested,speed=self.speed,available=list(self.admitted),profiles=profiles,
                        unavailable={p:BLOCKED.get(p,'Headless numerical and campaign qualification required') for p in POLICIES if p not in self.admitted})


class Sampler(S.Sampler):
    """Batch all independent comparisons within the currently ready SC26A stage.
    Preserve native prompt receipts, per-prompt call accounting, and restoration.
    """
    def __init__(self,reader,root,runtime):
        super().__init__(reader,root);self.runtime=runtime
    def sample_many(self,cases,phase,actor,turn,stage):
        if not cases:return []
        if self.runtime.active=='sequential':return [super(Sampler,self).sample(c,ctx,phase) for c,ctx in cases]
        if not self.prepared:
            H.save(self.root/'intervention.json',self.reader.prepare());self.prepared=True
        prompts=[S.prompts(c,ctx,phase) for c,ctx in cases];items=[]
        for j,ps in enumerate(prompts):
            for channel in S.CHANNELS:
                for w in S.D.W:
                    for arm,level in S.D.ARMS.items():
                        for rev in (False,True):
                            items.append(dict(index=len(items),case=j,channel=channel,W=w,arm=arm,reverse=rev,request=(ps[channel][w,rev],level),round=turn+1,actor=actor,stage=stage))
        results=self.runtime.stage(self.reader,items);outputs=[];rows=[];references={}
        for j,(case,ctx) in enumerate(cases):
            channels={c:{w:{a:[] for a in S.ARMS} for w in S.D.W} for c in S.CHANNELS}
            for i in (x for x in items if x['case']==j):
                z=results[i['index']];a,b=z['logits'];q,level=i['request'];ch,w,arm,rev=(i[k] for k in ('channel','W','arm','reverse'))
                rec=dict(z,id=case['id'],channel=ch,W=w,arm=arm,reverse=rev,marginX=b-a if rev else a-b,promptSHA256=H.digest(q))
                key=(j,ch,w,rev);ident=tuple(rec[k] for k in ('inputSHA256','labelTokenIDs','promptSHA256'))
                if arm=='neutral':references[key]=ident
                else:A.need(references[key]==ident,'INPUT_DRIFT')
                channels[ch][w][arm].append(rec['marginX']);rows.append(rec)
                if ch=='phase' and w==100 and arm=='neutral' and not rev:self.controls=[(q,rec)] if not self.controls else [self.controls[0],(q,rec)]
            for ch in channels:
                for w in channels[ch]:
                    for arm,v in channels[ch][w].items():channels[ch][w][arm]=sum(v)/2
            ps=prompts[j]
            H.save(self.root/'contexts'/f'{case["id"]}.json',dict(case=case,context=ctx,phase=phase,prompts={k:[dict(W=w,forward=v[w,False],reverse=v[w,True]) for w in S.D.W] for k,v in ps.items()},channels=channels))
            outputs.append(channels);self.pairs+=1
        with (self.root/'predictions.jsonl').open('a',encoding='utf-8') as f:
            for r in rows:f.write(json.dumps(r,allow_nan=False)+'\n')
        return outputs


def read_profile(path=None):
    try:
        p=json.loads(Path(path or PROFILE).read_text(encoding='utf-8'))
        if p.get('schema')!='nanojev.sc27.admission.v1' or p.get('sources')!=sources():return None
        admitted=p['admitted']
        if admitted.get('sequential')!=1 or any(k not in LIVE or type(v) is not int or v not in SIZES or (k!='sequential' and v<2) for k,v in admitted.items()):return None
        raw=Path(p['report']).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=p['reportSHA256']:return None
        evidence=json.loads(raw)
        if evidence.get('status')!='PARTIAL_SCOPE_QUALIFIED' or evidence.get('admitted')!=admitted or evidence.get('sources')!=p['sources'] or evidence.get('runtimeIdentity')!=p['runtimeIdentity']:return None
        if not evidence.get('campaigns',{}).get('switching',{}).get('liveNumericalParity'):return None
        for k,v in admitted.items():
            if k=='sequential':continue
            c=evidence['campaigns'][k]
            if not c.get('decisionAndTickParity') or not c.get('liveNumericalParity') or not c.get('batchedForwards') or c.get('batchSize')!=v:return None
        return p
    except (OSError,ValueError,KeyError,TypeError):return None
