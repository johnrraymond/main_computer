"""0138: observe the Wobble and test its association with polar misalignment.
Read-only checkpoint survey plus exact-policy replay of one sealed 0137 block.
No alignment, no changes to the original solver or checkpoint, no holdout scoring.
"""
from __future__ import annotations
import argparse, math, tempfile, time, shutil, json, threading, gc, traceback
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import torch

TAG='G12_0138_WOBBLE'; CHUNK=1_000_000; EPS=1e-30
# Fixed diagnostic excitations, never optimization targets or accuracy cases.
PROBES=(
    'Explain why a sealed empty bottle floats in a lake.',
    'Translate the idea of a delayed departure into a short sentence.',
    'A brass compass lies beside a folded chart on a wooden table.',
    'If a circle expands, describe what happens to its circumference.',
    'Describe a method for sorting three objects by size.',
    'A librarian lends a volume and records its return date.',
    'Distinguish a necessary condition from a sufficient condition.',
    'Continue the sequence of weekdays after Thursday.',
    'Consider a network with two independent paths between nodes.',
    'Explain the difference between an observation and an inference.',
    'A garden contains a shaded path and a sunlit path.',
    'Describe a reversible operation on a pair of integers.',
    'Compare the words before and after in a temporal statement.',
    'A container is moved from the upper shelf to the lower shelf.',
    'Describe what a map scale represents.',
    'Explain the purpose of a checksum without performing a calculation.',
)

def need(ok,msg):
    if not ok: raise RuntimeError(msg)

def emit(k,v):print(TAG+'_'+k+' '+json.dumps(v,sort_keys=True,allow_nan=False),flush=True)
class Progress:
    """Console-only heartbeat. Never touches model state or solver policy."""
    def __init__(self):
        self.stage='starting';self.started=time.monotonic();self.stage_started=self.started
        self.stop=threading.Event();self.lock=threading.Lock();self.thread=None
    def mark(self,stage):
        with self.lock:
            self.stage=stage;self.stage_started=time.monotonic()
            emit('STAGE',{'stage':stage,'elapsed_seconds':round(self.stage_started-self.started,1)})
    def beat(self):
        while not self.stop.wait(60):
            with self.lock:
                now=time.monotonic();emit('HEARTBEAT',{'stage':self.stage,'stage_seconds':round(now-self.stage_started,1),'elapsed_seconds':round(now-self.started,1),'note':'process alive; not proof of GPU progress'})
    def __enter__(self):
        global PROGRESS
        PROGRESS=self;self.thread=threading.Thread(target=self.beat,name='wobble-heartbeat',daemon=True);self.thread.start();return self
    def __exit__(self,*args):
        global PROGRESS
        self.stop.set();self.thread.join();PROGRESS=None
PROGRESS=None
def mark(stage):
    if PROGRESS is not None:PROGRESS.mark(stage)

def mean(x):return float(np.mean(x)) if len(x) else None
def norm(x):return float(np.linalg.norm(np.asarray(x,dtype=np.float64)))
def cosine(a,b):
    a=np.asarray(a,dtype=np.float64).ravel();b=np.asarray(b,dtype=np.float64).ravel();den=norm(a)*norm(b)
    return float(np.clip(np.dot(a,b)/den,-1,1)) if den>EPS else None

def corr(a,b):
    if len(a)<3:return None
    a=np.array(a,dtype=np.float64);b=np.array(b,dtype=np.float64)
    return cosine(a-a.mean(),b-b.mean())

def wobble(rows):
    # Original predeclared parity retained; no fitting the phase to outcomes.
    rows=sorted(rows,key=lambda r:r['step']);pairs=[(a,b) for a,b in zip(rows,rows[1:]) if b['step']==a['step']+1 and a['accepted'] and b['accepted']]
    accepted=[r for r in rows if r['accepted']];odd=[r for r in accepted if r['step']%2];even=[r for r in accepted if not r['step']%2]
    keys=('weight_l2','reduction','targeted_residual','kl')
    phase={k:{'odd':mean([r[k] for r in odd]),'even':mean([r[k] for r in even])} for k in keys}
    o,e=phase['weight_l2']['odd'],phase['weight_l2']['even'];ratio=o/e if o is not None and e else None
    agree=[(b['weight_l2']>a['weight_l2'])==bool(b['step']%2) for a,b in pairs if a['weight_l2']!=b['weight_l2']]
    td=[(b['targeted_residual']>a['targeted_residual'])==(not bool(b['step']%2)) for a,b in pairs if a['targeted_residual']!=b['targeted_residual']]
    return {'n':len(rows),'accepted':len(accepted),'odd_count':len(odd),'even_count':len(even),'phase':phase,'odd_even_weight_ratio':ratio,'weight_phase_agreement':mean(agree),'targeted_phase_agreement':mean(td),'adjacent_pairs':len(pairs),'weight_lag1_correlation':corr([a['weight_l2'] for a,b in pairs],[b['weight_l2'] for a,b in pairs]),'observed_wobble':bool(len(pairs)>=7 and min(len(odd),len(even))>=4 and ratio is not None and ratio>=1.5 and mean(agree) is not None and mean(agree)>=.8),'criterion':'at least 7 adjacent accepted pairs, >=4 per parity, odd/even mean L2 >=1.5, >=80% phase agreement; descriptive, not a significance test'}

def row_from_trial(step,t,point):
    return {'step':step,'accepted':True,'weight_l2':t['movement']['l2'],'reduction':1-t['ratio'],'targeted_residual':point['targeted_residual'],'common_residual':point['common_residual'],'kl':t['guard']['kl'],'alpha':t['alpha'],'accuracy':point['accuracy']}

def fit_rows(q):
    points=iter(q['trajectory'][1:]);rows=[]
    for h in q['history']:
        if not h['accepted']:continue
        chosen=[t for t in h['trials'] if t.get('endpoint_selected')];need(len(chosen)==1,'SELECTED_TRIAL_MISSING');rows.append(row_from_trial(h['step'],chosen[0],next(points)))
    need(next(points,None) is None,'TRAJECTORY_COUNT');return rows

def log_rows(path):
    trials={};commits={};steps={}
    for line in Path(path).read_text(encoding='utf-8-sig').splitlines():
        if not line.startswith('G12_0137_CONVERGENCE_'):continue
        k,_,v=line.partition(' ')
        if not v:continue
        x=json.loads(v);s=x.get('step')
        if k.endswith('_TRIAL') and x.get('accepted'):trials[s]=x
        elif k.endswith('_COMMIT'):commits[s]=x
        elif k.endswith('_STEP') and x.get('accepted'):steps[s]=x
    return [row_from_trial(s,trials[s],steps[s]) for s in sorted(steps) if s in trials and s in commits]

def release_diagnostic_memory(device, stage):
    """Drop unreferenced diagnostic allocations, never live solver tensors."""
    gc.collect()
    if torch.device(device).type=='cuda':
        torch.cuda.synchronize(device)
        torch.cuda.empty_cache()
        free,total=torch.cuda.mem_get_info(device)
        emit('MEMORY',{'stage':stage,'allocated_bytes':torch.cuda.memory_allocated(device),'reserved_bytes':torch.cuda.memory_reserved(device),'free_bytes':free,'total_bytes':total})

class WeightTrace:
    """Exact FP32 states and FP64 increments, bounded unbuffered file I/O.

    Avoid multi-GB resident memory mappings competing with WDDM shared memory.
    Scratch files are private, and only one CHUNK of each vector is read at a time.
    """
    def __init__(self,ps,path):
        self.ps=ps;self.n=sum(p.numel() for p in ps);self.ready=False;self.previous_norm=None
        self.prev=(path/'weights.bin').open('w+b',buffering=0)
        try:
            self.delta=(path/'delta.bin').open('w+b',buffering=0)
            try:self.capture(initial=True)
            except BaseException:self.delta.close();raise
        except BaseException:self.prev.close();raise
    @staticmethod
    def read_at(f,offset,n,dtype):
        f.seek(offset);size=n*np.dtype(dtype).itemsize;raw=f.read(size);need(len(raw)==size,'TRACE_SHORT_READ');return np.frombuffer(raw,dtype=dtype)
    @staticmethod
    def write_at(f,offset,z):
        f.seek(offset);raw=memoryview(np.ascontiguousarray(z)).cast('B');need(f.write(raw)==len(raw),'TRACE_SHORT_WRITE')
    @torch.no_grad()
    def capture(self,initial=False):
        off=0;total=dot=last=0.;changed=0;tensors=[]
        for p in self.ps:
            v=p.detach().reshape(-1);energy=dp=oldenergy=0.;count=0
            for i in range(0,v.numel(),CHUNK):
                z=v[i:i+CHUNK].cpu().numpy();j=off+i;n=len(z)
                if not initial:
                    dx=z.astype(np.float64)-self.read_at(self.prev,j*4,n,np.float32).astype(np.float64)
                    energy+=float(np.dot(dx,dx));count+=int(np.count_nonzero(dx))
                    if self.ready:
                        old=self.read_at(self.delta,j*8,n,np.float64);dp+=float(np.dot(dx,old));oldenergy+=float(np.dot(old,old))
                    self.write_at(self.delta,j*8,dx)
                self.write_at(self.prev,j*4,z)
            off+=v.numel();total+=energy;dot+=dp;last+=oldenergy;changed+=count
            if not initial:tensors.append({'eligible':v.numel(),'changed':count,'l2':math.sqrt(energy),'previous_cosine':float(np.clip(dp/math.sqrt(energy*oldenergy),-1,1)) if energy*oldenergy>EPS else None})
        self.prev.flush();self.delta.flush()
        if initial:return None
        n=math.sqrt(total);pn=math.sqrt(last);c=float(np.clip(dot/(n*pn),-1,1)) if self.ready and n*pn>EPS else None
        cancel=1-math.sqrt(max(0,total+last+2*dot))/(n+pn) if self.ready and n*pn>EPS else None
        self.ready=True;self.previous_norm=n
        return {'eligible':self.n,'changed':changed,'l2':n,'previous_cosine':c,'pair_cancellation':cancel,'tensors':tensors}
    def close(self):
        try:self.prev.close()
        finally:self.delta.close()

@torch.no_grad()
def anchors(d,blocks):
    """All hidden coordinates at four deterministic matched positions per sequence."""
    rows=[]
    for b in blocks:
        out=d.model(input_ids=b.x,attention_mask=b.mask,output_hidden_states=True,use_cache=False,return_dict=True)
        idx=(b.length[:,None]-1)*torch.arange(4,device=d.device)[None,:]//3;row=torch.arange(len(b.length),device=d.device)[:,None]
        rows.append(np.stack([h[row,idx].detach().float().cpu().numpy().reshape(-1,h.shape[-1]) for h in out.hidden_states]));del out
    need(bool(rows),'EMPTY_EXCITATION_BANK');return np.concatenate(rows,axis=1)

class PolarReference:
    """Immutable original-coordinate anchors, matched excitation Gram, and four
    leading original centered-excitation axes (fixed coefficients, no sign swaps).
    These are observables, not a claim that the model has unique physical poles.
    """
    def __init__(self,x):
        self.x=x.astype(np.float64);self.coeffs=[];self.axes=[];self.scales=[];self.grams=[];self.moments=[];self.axis_eigenvalues=[]
        for q in self.x:
            z=q-q.mean(0);gram=z@z.T;ev,u=np.linalg.eigh(gram);keep=np.flatnonzero(ev>max(float(ev[-1])*1e-10,1e-12))[-4:][::-1];coeff=u[:,keep];axis=coeff.T@z
            self.coeffs.append(coeff);self.axes.append(axis);self.axis_eigenvalues.append(ev[keep].tolist());self.scales.append(max(norm(q),EPS));self.grams.append(q@q.T/q.shape[-1]);self.moments.append(np.stack((q.mean(-1),np.sqrt((q*q).mean(-1)+1e-8)),axis=-1))
    def measure(self,x):
        need(x.shape==self.x.shape,'ANCHOR_SHAPE_DRIFT');x=x.astype(np.float64);layers=[];signed=[];gramres=[];axisres=[];momentres=[]
        for i,(q,r) in enumerate(zip(x,self.x)):
            d=q-r;g=q@q.T/q.shape[-1];g0=self.grams[i];z=q-q.mean(0);axis=self.coeffs[i].T@z;axis0=self.axes[i];ang=[]
            for a,b in zip(axis,axis0):
                c=cosine(a,b);ang.append(math.degrees(math.acos(c)) if c is not None else None)
            ca=cosine(q.mean(0),r.mean(0));ac=cosine(q,r);sr=d/self.scales[i];gr=(g-g0)/max(norm(g0),EPS);ar=(axis-axis0)/max(norm(axis0),EPS);mom=np.stack((q.mean(-1),np.sqrt((q*q).mean(-1)+1e-8)),axis=-1);mr=(mom-self.moments[i])/np.maximum(np.abs(self.moments[i]),.5);signed.append(sr.ravel());gramres.append(gr.ravel());axisres.append(ar.ravel());momentres.append(mr.ravel());layers.append({'layer':i,'anchor_relative_l2':norm(sr),'anchor_angle_deg':math.degrees(math.acos(ac)) if ac is not None else None,'centroid_angle_deg':math.degrees(math.acos(ca)) if ca is not None else None,'gram_relative_l2':norm(gr),'moment_scaled_rms':norm(mr)/math.sqrt(mr.size),'fixed_axis_relative_l2':norm(ar),'fixed_axis_angles_deg':ang,'reference_axis_eigenvalues':self.axis_eigenvalues[i]})
        vec={'anchors':np.concatenate(signed),'gram':np.concatenate(gramres),'axes':np.concatenate(axisres),'moments':np.concatenate(momentres)/math.sqrt(momentres[0].size)}
        return {'layers':layers,'anchor_relative_rms':norm(vec['anchors'])/math.sqrt(len(layers)),'gram_relative_rms':norm(vec['gram'])/math.sqrt(len(layers)),'axis_relative_rms':norm(vec['axes'])/math.sqrt(len(layers)),'moment_scaled_rms':norm(vec['moments'])/math.sqrt(len(layers))},vec

def changes(old,new,prior_delta=None):
    delta=new-old;valid=(np.abs(old)>1e-7)&(np.abs(new)>1e-7);cross=(old*new<0)&valid
    out={'displacement_l2':norm(delta),'target_crossings':int(cross.sum()),'eligible_nonzero_coordinates':int(valid.sum()),'toward_target_coordinates':int((np.abs(new)<np.abs(old)).sum()),'away_from_target_coordinates':int((np.abs(new)>np.abs(old)).sum()),'previous_increment_cosine':cosine(delta,prior_delta) if prior_delta is not None else None}
    return out,delta

class Observer:
    def __init__(self,d,banks,refs,op,target,segments,targetop,tt,root,weighttrace,margin_readout):
        self.d=d;self.banks=banks;self.refs=refs;self.op=op;self.target=target;self.segments=segments;self.targetop=targetop;self.tt=tt;self.root=root;self.w=weighttrace;self.margin_readout=margin_readout;self.prev={};self.deltas={};self.rows=[]
    def capture(self,step,phase,accepted=True):
        info=self._capture(step,phase,accepted)
        release_diagnostic_memory(self.d.device,f"{phase} {step}: after observation")
        return info
    @torch.no_grad()
    def _capture(self,step,phase,accepted=True):
        mark(f'{phase} {step}: functional readout');start=time.monotonic();r=(self.op.values().double()-self.target).cpu().numpy();t=(self.targetop.values().double()-self.tt).cpu().numpy();margins=self.margin_readout();signed=np.array([v['signed_margin']-v['threshold'] for v in margins],dtype=np.float64);vec={'functional':r,'targeted':t,'signed_target_margin':signed};poles={};arrays={}
        for k,blocks in self.banks.items():
            mark(f'{phase} {step}: {k} polar readout');x=anchors(self.d,blocks);p,z=self.refs[k].measure(x);poles[k]=p;arrays[k+'_hidden']=x
            for j,v in z.items():vec[k+'_'+j]=v
        info={'step':step,'phase':phase,'accepted':accepted,'functional_residual':norm(r),'targeted_residual':norm(t),'poles':poles,'signed_target_margins':margins,'channels':{},'changes':{}}
        for k in sorted({s[0] for s in self.segments}):info['channels'][k]=norm(np.concatenate([r[i:j] for name,i,j in self.segments if name==k]))
        for k,v in vec.items():
            if phase=='replay' and k in self.prev:
                ch,delta=changes(self.prev[k],v,self.deltas.get(k));info['changes'][k]=ch;self.deltas[k]=delta
            if phase=='replay':self.prev[k]=v
        if phase=='replay' and step!=self.start:
            mark(f'replay {step}: full-weight displacement');info['weights']=self.w.capture()
        if phase=='replay' and step==self.start:info['weights']=None
        mark(f'{phase} {step}: saving coordinate evidence');path=self.root/f'{phase}-{step:04d}.npz';tmp=path.with_suffix('.tmp')
        with tmp.open('wb') as f:np.savez_compressed(f,**arrays,functional=r,targeted=t,signed_target_margin=signed)
        tmp.replace(path);info['coordinate_file']=path.name;info['seconds']=time.monotonic()-start;self.rows.append(info)
        emit('OBSERVE',{'step':step,'phase':phase,'functional_residual':info['functional_residual'],'targeted_residual':info['targeted_residual'],'pole_anchor_rms':{k:v['anchor_relative_rms'] for k,v in poles.items()},'pole_axis_rms':{k:v['axis_relative_rms'] for k,v in poles.items()},'weight_cosine':(info.get('weights') or {}).get('previous_cosine'),'seconds':info['seconds']});return info

def summarize_replay(rows):
    rows=[r for r in rows if r['phase']=='replay'];active=[r for r in rows if r.get('weights')];cos=[r['weights']['previous_cosine'] for r in active if r['weights']['previous_cosine'] is not None];out={'successive_weight_cosine_mean':mean(cos),'negative_weight_cosine_count':sum(v<0 for v in cos),'weight_cosine_count':len(cos),'mean_pair_cancellation':mean([r['weights']['pair_cancellation'] for r in active if r['weights']['pair_cancellation'] is not None]),'functional_crossings':sum(r['changes']['functional']['target_crossings'] for r in active),'signed_target_margin_crossings':sum(r['changes']['signed_target_margin']['target_crossings'] for r in active),'families':{}}
    for k in sorted(active[0]['changes']) if active else []:
        q=[r['changes'][k]['previous_increment_cosine'] for r in active if r['changes'][k]['previous_increment_cosine'] is not None];moves=[r['changes'][k]['displacement_l2'] for r in active];out['families'][k]={'mean_increment_cosine':mean(q),'negative_increment_count':sum(v<0 for v in q),'increment_pairs':len(q),'weight_movement_correlation':corr([r['weights']['l2'] for r in active],moves),'odd_mean_movement':mean([v for v,r in zip(moves,active) if r['step']%2]),'even_mean_movement':mean([v for v,r in zip(moves,active) if not r['step']%2])}
    for bank in ('preservation','diagnostic'):
        for metric in ('anchor_relative_rms','gram_relative_rms','axis_relative_rms','moment_scaled_rms'):
            values=[r['poles'][bank][metric] for r in rows];out['families'][bank+'_'+metric]={'initial':values[0],'final':values[-1],'odd_mean':mean([r['poles'][bank][metric] for r in active if r['step']%2]),'even_mean':mean([r['poles'][bank][metric] for r in active if not r['step']%2]),'prior_drift_vs_next_weight_correlation':corr(values[:-1],[r['weights']['l2'] for r in active]) if len(values)==len(active)+1 else None}
    return out

def context(a):
    from tools import nanojev_gamer_v1_extended_aggregate_convergence_0137 as H
    L=H.L;root=Path(a.root).resolve();source=root/'g1-g2-extended-aggregate-convergence-0137';need((source/'result.json').is_file(),'WAIT_FOR_0137_FINAL_REPORT');p=L.read(source/'result.json');need(p['status']=='EXTENDED_AGGREGATE_CONVERGENCE_COMPLETE' and p['final_step']==100 and p['reference_restored'] and not p['production_modified'] and not p['confirmation_accessed'],'0137_NOT_COMPLETED_THROUGH_100')
    mark('verifying inherited 0136 and 0137 identities');hargs=SimpleNamespace(root=str(root),device='cuda',through=100,output=str(source));b,c,old,src,_,ident,pa,parentfit=H.context(hargs);identity=L.digest(ident);lock=L.read(source/'fit-lock.json');need(L.read(source/'identity.json')==ident and p['identity']==lock['identity']==identity and p['fit_lock_sha256']==L.sha(source/'fit-lock.json'),'0137_IDENTITY_DRIFT');need(lock['final_step']==100 and not lock['fresh_accessed_during_fit'],'0137_LOCK_DRIFT');need(all(L.sha(source/n)==h for n,h in p['evaluation_sha256'].items()),'0137_RESULT_ASSET_DRIFT')
    prev=ident['parent_receipt']['checkpoint_sha256'];n=30;blocks={};rows=[]
    for end in range(40,101,10):
        mark(f'verifying sealed checkpoint {end}');folder=H.block_path(source,end);rr,q=H.verify_block(folder,identity,prev,n,end);need(rr==lock['blocks'][str(end)] and rr['end']==end and q['stop']=='STEP_LIMIT','0137_BLOCK_DRIFT');need(all(v['accepted'] for v in q['history']),'REPLAY_REQUIRES_ACCEPTED_BLOCKS');blocks[end]=(folder,rr,q);rows+=fit_rows(q);prev=rr['checkpoint_sha256'];n=end
    need(lock['endpoint']==blocks[100][1],'0137_ENDPOINT_DRIFT');need(a.start in (40,50,60,70,80,90),'REPLAY_START_BLOCK');out=Path(a.output).resolve() if a.output else root/f'g1-g2-wobble-verification-0138-{a.start:03d}';need(out.parent==root and out.name.startswith('g1-g2-wobble-verification-0138') and out!=source,'OUTPUT_SCOPE')
    ii={'source':L.sha(__file__),'0137_identity':identity,'0137_result_sha256':L.sha(source/'result.json'),'0137_lock_sha256':L.sha(source/'fit-lock.json'),'start':a.start,'end':a.start+10,'probes':list(PROBES),'device':a.device,'solver_unchanged':True,'alignment':False,'fresh_accessed':False,'research_only':True}
    return SimpleNamespace(H=H,L=L,b=b,c=c,old=old,src=src,source=source,out=out,ident=ii,pa=pa,parentfit=parentfit,parent=ident['parent_receipt'],blocks=blocks,rows=rows)

def live(a,s):
    H,L=s.H,s.L;P,R,C=H.P,H.R,H.C;out=s.out;need(not out.exists() or not any(out.iterdir()) or (out/'identity.json').exists(),'OUTPUT_NOT_OURS');L.lock(out/'identity.json',s.ident)
    if (out/'result.json').exists():
        q=L.read(out/'result.json');need(q['identity']==L.digest(s.ident) and all(L.sha(out/k)==v for k,v in q['assets'].items()),'RESULT_DRIFT');emit('RESULT_REUSED',{'report':str(out/'result.json'),'status':q['status']});return
    need(shutil.disk_usage(out).free>12*596049920+2_000_000_000,'INSUFFICIENT_DIAGNOSTIC_DISK');mark('loading frozen Qwen reference');d,m=L.setup(s.b,s.c);pa=s.pa;pa.fit_rows=P.deck(d,d.train,s.c.A);pa.dev_rows=P.deck(d,d.dev,s.c.A);pa.fresh_rows=R.fresh();original=L.Snapshot(d.ps);h=s.c.A.state_hash(d.ps);need(h==L.read(s.old/'result.json')['original_state_sha256'],'ORIGINAL_DRIFT')
    mark('building inherited functional measurements');M=P.Measure(d,m,pa.fit_rows);layout=C.case_layout(d,m,s.c.A);target=L.read(s.old/'target-measurements.json');desired=[{k:torch.tensor(v,dtype=torch.float32) for k,v in z.items()} for z in target['coordinates']];need(target['original_state_sha256']==h and len(desired)==len(M.ref) and all(set(x)==set(y) and all(x[k].shape==y[k].shape and torch.allclose(x[k],y[k].cpu(),atol=2e-5,rtol=2e-5) for k in x) for x,y in zip(desired,M.ref)),'TARGET_REPLAY_DRIFT')
    # Separate fixed diagnostic bank; not 0137 fresh cases or 0125 confirmation.
    pad=d.tok.pad_token_id if d.tok.pad_token_id is not None else d.tok.eos_token_id;need(not set(PROBES)&{x['prompt'] for x in H.fresh()},'PROBE_COLLISION');banks={'preservation':[x for x in m.blocks if x.kind=='pres'],'diagnostic':[L.DeckBlock([L.chat(d.tok,p) for p in PROBES[i:i+2]],'diagnostic',pad,d.device) for i in range(0,len(PROBES),2)]};del m
    mark('original reference fitting evaluation');base=R.fit_eval(d,s.c,pa,long=True);mark('original reference polar axes');refs={k:PolarReference(anchors(d,v)) for k,v in banks.items()};L.atomic(out/'reference.json',{'state_sha256':h,'banks':{k:{'shape':list(v.x.shape),'axis_eigenvalues':v.axis_eigenvalues} for k,v in refs.items()},'probes':list(PROBES),'position_rule':'four equally spaced token positions including final token; every hidden layer and coordinate'});common,ct,segments=C.bind(M,C.PRECISE,desired,[{} for _ in desired],{})
    original_emit=H.emit;w=None;obs=None;replay=None;replay_ok=False;endpoint_match=False
    try:
        mark('loading 0133 source for frozen target plan');H.replay_checkpoint(s.c,d,s.old/'arms'/'0.01-precise'/'student.pt',s.parent['parent']);plan_source=R.fit_eval(d,s.c,pa,long=True);spec,manifest=H.target_plan(M,layout,desired,base,plan_source,pa.margin);need(manifest['coordinates']==s.parentfit['target_manifest']['coordinates'],'TARGET_PLAN_DRIFT');targetop,tt=H.targeted_operator(M,spec)
        obs=Observer(d,banks,refs,common,ct,segments,targetop,tt,out,None,lambda:H.target_readout(M,spec));obs.start=a.start
        mark('restoring original for survey');original.restore();obs.capture(0,'survey');mark('loading checkpoint 30');H.replay_checkpoint(s.c,d,s.src/'arms'/H.KEY/'student.pt',s.parent);obs.capture(30,'survey')
        for step,(folder,rr,q) in s.blocks.items():
            mark(f'loading survey checkpoint {step}');H.replay_checkpoint(s.c,d,folder/'student.pt',rr);point=obs.capture(step,'survey');need(H.close(point['functional_residual'],q['trajectory'][-1]['common_residual']),'SURVEY_REPLAY_DRIFT')
        mark(f'loading replay start {a.start}');folder,rr,q=s.blocks[a.start];H.replay_checkpoint(s.c,d,folder/'student.pt',rr);source=R.fit_eval(d,s.c,pa,long=True);need(H.accuracy(base,source)[1]==q['final_counts'],'REPLAY_START_FIT_DRIFT');pa.steps=10
        with tempfile.TemporaryDirectory(prefix='wobble-',dir=out) as tmp:
            mark('initializing full-weight scratch trace');w=WeightTrace(d.ps,Path(tmp));obs.w=w
            try:
                obs.capture(a.start,'replay');expected=s.blocks[a.start+10][2];expected_rows=fit_rows(expected);need(len(expected_rows)==10,'REPLAY_BLOCK_LENGTH')
                def hook(k,v):
                    original_emit(k,v)
                    if k=='STEP_BEGIN':mark(f'replay {v["step"]}: inverse solve and trial evaluation')
                    if k=='STEP':
                        # Called after committed state selection, rollback and solver cleanup.
                        obs.capture(v['step'],'replay',v['accepted']);L.atomic(out/'observations-progress.json',obs.rows)
                H.emit=hook
                try:replay=H.continue_block(d,s.c,M,layout,desired,base,source,plan_source,pa,H.ROW,H.SEED,a.start,q['stale'])
                finally:H.emit=original_emit
                measured=fit_rows(replay);observed={x['step']:x for x in obs.rows if x['phase']=='replay' and x.get('weights')};need(all(math.isclose(x['weight_l2'],observed[x['step']]['weights']['l2'],rel_tol=1e-4,abs_tol=1e-9) for x in measured),'WEIGHT_TRACE_NORM_DRIFT');endpoint_match=replay['state_sha256']==s.blocks[a.start+10][1]['state_sha256'];comparison=[{'step':x['step'],'original':x,'replay':y,'residual_close':H.close(x['common_residual'],y['common_residual']),'targeted_close':H.close(x['targeted_residual'],y['targeted_residual']),'alpha_equal':x['alpha']==y['alpha'],'accuracy_equal':x['accuracy']==y['accuracy'],'weight_norm_close':math.isclose(x['weight_l2'],y['weight_l2'],rel_tol=.02,abs_tol=1e-8),'kl_close':H.close(x['kl'],y['kl'])} for x,y in zip(expected_rows,measured)];replay_ok=len(measured)==10 and all(x['step']==x['replay']['step'] and all(x[k] for k in ('residual_close','targeted_close','alpha_equal','accuracy_equal','weight_norm_close','kl_close')) for x in comparison) and replay['final_counts']==expected['final_counts'] and replay['guard_pass'];L.atomic(out/'replay.json',{'solver':replay,'comparisons':comparison,'endpoint_exact_hash_match':endpoint_match,'trajectory_match':replay_ok,'diagnostic_overhead_in_solver_clock':True})
            finally:w.close()
        L.atomic(out/'observations.json',obs.rows);summary=summarize_replay(obs.rows)
    except BaseException as failure:
        H.emit=original_emit
        # A failed JVP traceback can retain large tensors. Release completed frames
        # before attempting restoration, and never replace the original failure.
        traceback.clear_frames(failure.__traceback__)
        try:
            mark('failure cleanup and reference restoration');release_diagnostic_memory(d.device,'failure cleanup');original.restore();need(s.c.A.state_hash(d.ps)==h,'ORIGINAL_RESTORE_FAILED')
            emit('FAILURE_RESTORE',{'reference_restored':True})
        except BaseException as restore_failure:
            emit('FAILURE_RESTORE',{'reference_restored':False,'error':str(restore_failure),'source_checkpoints_written':False,'process_must_exit':True})
        raise
    else:
        H.emit=original_emit;mark('restoring and verifying original reference');release_diagnostic_memory(d.device,'before final restoration');original.restore();need(s.c.A.state_hash(d.ps)==h,'ORIGINAL_RESTORE_FAILED')
    original_w=wobble([r for r in s.rows if r['step']>=51]);block_w=wobble([r for r in s.rows if a.start<r['step']<=a.start+10]);summary['weight_geometry_replay_qualified']=bool(replay_ok);summary['polar_causality_established']=False
    mark('hashing diagnostic evidence and finalizing result');assets={p.name:L.sha(p) for p in out.iterdir() if p.is_file() and p.name not in ('result.json','observations-progress.json')};report={'identity':L.digest(s.ident),'status':'WOBBLE_DIAGNOSTIC_COMPLETE' if replay_ok else 'REPLAY_DIVERGED_DIAGNOSTIC_ONLY','original_wobble':original_w,'original_replay_block_wobble':block_w,'replay_wobble':wobble(fit_rows(replay)),'replay_endpoint_exact_hash_match':endpoint_match,'replay_trajectory_match':replay_ok,'diagnostics':summary,'reference_restored':True,'alignment_performed':False,'production_modified':False,'confirmation_accessed':False,'fresh_accessed':False,'assets':assets};L.atomic(out/'result.json',report);emit('RESULT',{'report':str(out/'result.json'),'status':report['status'],'original_wobble':original_w['observed_wobble'],'replay_match':replay_ok,'endpoint_exact_hash_match':endpoint_match,'diagnostics':summary})

def selftest(device):
    rows=[{'step':i,'accepted':True,'weight_l2':3. if i%2 else 1.,'reduction':.01,'targeted_residual':2. if i%2 else 3.,'kl':.01} for i in range(1,11)];need(wobble(rows)['observed_wobble'],'PERIOD_TWO_FIXTURE');need(not wobble([{**x,'weight_l2':1.} for x in rows])['observed_wobble'],'FLAT_FALSE_POSITIVE')
    p=torch.nn.Parameter(torch.tensor([1.,2.,3.],device=device));
    with tempfile.TemporaryDirectory() as t:
        w=WeightTrace((p,),Path(t))
        try:
            with torch.no_grad():p.add_(torch.tensor([1.,0.,0.],device=device))
            a=w.capture();need(a['l2']==1 and a['changed']==1,'ACTUAL_DELTA')
            with torch.no_grad():p.sub_(torch.tensor([1.,0.,0.],device=device))
            b=w.capture();need(b['previous_cosine']==-1 and b['pair_cancellation']==1,'OPPOSING_DIRECTION')
        finally:w.close()
    # Exercise multiple chunks and independent tensors; compare every actual
    # increment against an explicit FP64 reference, including zero updates.
    global CHUNK
    old_chunk=CHUNK;CHUNK=2
    try:
        ps=(torch.nn.Parameter(torch.arange(7,dtype=torch.float32,device=device)),torch.nn.Parameter(torch.arange(3,dtype=torch.float32,device=device)))
        prior=np.concatenate([v.detach().cpu().numpy().astype(np.float64) for v in ps]);last=None
        with tempfile.TemporaryDirectory() as t:
            w=WeightTrace(ps,Path(t))
            try:
                for scale in (.25,-.5,0.,.125):
                    with torch.no_grad():
                        for j,v in enumerate(ps):v.add_(torch.arange(v.numel(),device=device)*scale*(j+1))
                    now=np.concatenate([v.detach().cpu().numpy().astype(np.float64) for v in ps]);dx=now-prior;res=w.capture();need(res['changed']==int(np.count_nonzero(dx)) and math.isclose(res['l2'],norm(dx),rel_tol=1e-12,abs_tol=1e-12),'STREAMED_TRACE_NORM');expected=cosine(dx,last) if last is not None else None;actual=res['previous_cosine'];need((expected is None and actual is None) or (expected is not None and actual is not None and math.isclose(expected,actual,abs_tol=1e-12)),'STREAMED_TRACE_COSINE');prior=now;last=dx
                need((Path(t)/'weights.bin').stat().st_size==40 and (Path(t)/'delta.bin').stat().st_size==80,'STREAMED_TRACE_SIZE')
            finally:w.close()
    finally:CHUNK=old_chunk
    rng=np.random.default_rng(138);x=rng.normal(size=(3,8,5));ref=PolarReference(x);m,z=ref.measure(x);need(m['anchor_relative_rms']==0 and m['gram_relative_rms']==0 and m['axis_relative_rms']==0,'REFERENCE_ZERO');q,_=np.linalg.qr(rng.normal(size=(5,5)));m2,z2=ref.measure(x@q);need(m2['gram_relative_rms']<1e-12 and m2['anchor_relative_rms']>.1 and m2['axis_relative_rms']>.1,'ROTATION_DISTINGUISHED_FROM_GRAM');c,dx=changes(np.array([1.,-1.,1.]),np.array([-1.,1.,2.]));need(c['target_crossings']==2,'CROSSINGS');c,_=changes(np.array([-1.,1.,2.]),np.array([1.,-1.,1.]),dx);need(c['previous_increment_cosine']<-.999,'INCREMENT_REVERSAL');
    class Toy(torch.nn.Module):
        def __init__(self):super().__init__();self.p=torch.nn.Parameter(torch.tensor([1.,2.,3.],device=device))
        def forward(self,input_ids,**kw):
            x=input_ids.float().unsqueeze(-1)*self.p;return SimpleNamespace(hidden_states=(x,x.square()))
    model=Toy();d=SimpleNamespace(model=model,device=device);x=torch.tensor([[1,2,3,4],[3,2,1,0]],device=device);block=SimpleNamespace(x=x,mask=torch.tensor([[1,1,1,1],[1,1,1,0]],device=device),length=torch.tensor([4,3],device=device));banks={k:[block] for k in ('preservation','diagnostic')};refs={k:PolarReference(anchors(d,v)) for k,v in banks.items()};op=SimpleNamespace(values=lambda:model.p.detach());target=model.p.detach().clone().double();margin=lambda:[{'id':'fixture','signed_margin':float(model.p[0]),'threshold':1.5}]
    with tempfile.TemporaryDirectory() as t:
        root=Path(t);w=WeightTrace((model.p,),root)
        try:
            obs=Observer(d,banks,refs,op,target,[('choice',0,3)],op,target,root,w,margin);obs.start=0;obs.capture(0,'replay');
            with torch.no_grad():model.p[0].add_(1.)
            obs.capture(1,'replay')
            with torch.no_grad():model.p[0].sub_(1.)
            obs.capture(2,'replay');summary=summarize_replay(obs.rows);need(summary['negative_weight_cosine_count']==1 and summary['signed_target_margin_crossings']==2 and summary['families']['diagnostic_anchor_relative_rms']['final']==0,'OBSERVER_END_TO_END');need(len(list(root.glob('*.npz')))==3,'OBSERVATION_ARTIFACTS')
        finally:w.close()
    emit('SELFTEST',{'device':device,'observer_end_to_end':True,'period_two_detected':True,'flat_control_rejected':True,'full_weight_delta':True,'bounded_streaming_trace':True,'opposition_detected':True,'reference_zero':True,'orthogonal_rotation_detected':True,'gram_rotation_invariance':True,'signed_crossing_detected':True,'live_qwen':False})

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','selftest','run','logs'));p.add_argument('--device',choices=('cpu','cuda'));p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');p.add_argument('--start',type=int,default=90);p.add_argument('--log',action='append',help='console log for CPU-only descriptive analysis; repeat for multiple files');a=p.parse_args();a.device=a.device or ('cpu' if a.command in ('selftest','logs') else 'cuda');need(a.device!='cuda' or torch.cuda.is_available(),'CUDA_REQUIRED')
    if a.command=='selftest':selftest(a.device);return
    if a.command=='logs':
        need(a.log,'LOG_REQUIRED');rows={}
        for path in a.log:
            for r in log_rows(path):
                need(r['step'] not in rows or rows[r['step']]==r,'CONFLICTING_LOG_STEP:'+str(r['step']));rows[r['step']]=r
        need(rows,'NO_ACCEPTED_STEPS');out=Path(a.output).resolve() if a.output else Path(a.root).resolve()/'g1-g2-wobble-verification-0138-logs';out.mkdir(parents=True,exist_ok=True);summary={'rows':[rows[i] for i in sorted(rows)],'all':wobble(list(rows.values())),'stable_phase_51_onward':wobble([r for r in rows.values() if r['step']>=51]),'polar_geometry_measured':False};(out/'log-diagnostics.json').write_text(json.dumps(summary,indent=2,allow_nan=False),encoding='utf-8');emit('LOGS',{'report':str(out/'log-diagnostics.json'),'all':summary['all'],'stable_phase_51_onward':summary['stable_phase_51_onward']});return
    need(a.device=='cuda','LIVE_CUDA_REQUIRED')
    with Progress():
        mark('checking completed 0137 report');s=context(a);emit('AUDIT',{'ready':True,'output':str(s.out),'start':a.start,'end':a.start+10,'checkpoint_survey':[0,30,40,50,60,70,80,90,100],'replay_derivative_pair_budget':50,'parameters':596049920,'scratch_bytes':596049920*12,'diagnostic_excitations':len(PROBES),'time_limit':None,'source_immutable':True,'original_wobble':wobble([r for r in s.rows if r['step']>=51]),'alignment_performed':False,'fresh_accessed':False})
        if a.command=='run':live(a,s)

if __name__=='__main__':main()
