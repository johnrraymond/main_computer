"""0129: CUDA-first, full-coordinate matrix-free rewrite, research only."""
from __future__ import annotations
import argparse, hashlib, json, math, os, re, time, gc
from pathlib import Path
from types import SimpleNamespace
import torch
from torch.func import functional_call
from torch.autograd import forward_ad

TAG='G12_0129_INVERSE'; SEED=1292026
ARMS={'gradient':('acq','pres'), 'one_shot':('acq','pres'), 'output':('acq','pres'), 'moments':('acq','pres','moment'), 'gram':('acq','pres','gram'), 'both':('acq','pres','moment','gram'), 'quadratic':('acq','pres','moment','gram')}
ALL=('acq','pres','moment','gram')
def need(x,msg):
    if not x: raise RuntimeError(TAG+'_'+msg)
def emit(k,x): print(TAG+'_'+k+' '+json.dumps(x,sort_keys=True,allow_nan=False),flush=True)
def read(p): return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(4*1024*1024),b''):h.update(b)
    return h.hexdigest()
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def atomic(p,x):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(x,sort_keys=True,indent=2,allow_nan=False),encoding='utf-8');os.replace(t,p)
def lock(p,x):
    if Path(p).exists():need(read(p)==x,'LOCK_DRIFT:'+str(p))
    else:atomic(p,x)
def tnorm(x):return float(torch.linalg.vector_norm(x).detach())
def dot(a,b):return sum((x.reshape(-1)@y.reshape(-1) for x,y in zip(a,b)))
def vnorm(x):return math.sqrt(max(0.,float(dot(x,x))))
def scale(x,s):return tuple(v*s for v in x)
def clip(x,r):
    n=vnorm(x);need(math.isfinite(n),'NONFINITE_WEIGHT_STEP');return scale(x,min(1.,r/max(n,1e-30))) if n>r else x

def cg(op,b,iters,tol=1e-4):
    x=torch.zeros_like(b);r=b.clone();p=r.clone();rr=r@r;initial=float(rr.sqrt());hist=[initial]
    if initial==0:return x,{'iterations':0,'relative_residual':0.,'history':hist,'status':'ZERO'}
    status='BUDGET'
    for _ in range(iters):
        z=op(p);den=p@z
        if not bool(torch.isfinite(den)) or float(den)<=0:status='NON_POSITIVE_OPERATOR';break
        a=rr/den;x=x+a*p;r=r-a*z;new=r@r;hist.append(float(new.sqrt()));need(math.isfinite(hist[-1]),'CG_NONFINITE')
        if hist[-1]<=tol*initial:status='CONVERGED';break
        p=r+(new/rr)*p;rr=new
    return x,{'iterations':len(hist)-1,'relative_residual':hist[-1]/initial,'history':hist,'status':status}

class Operator:
    """Streamed reverse VJP; exact forward AD JVP; never form N by M Jacobian."""
    def __init__(self,model,blocks,backend='forward'):
        self.model=model;self.blocks=blocks;self.backend=backend
        self.named=tuple(model.named_parameters());self.ps=tuple(p for _,p in self.named);self.names=tuple(n for n,_ in self.named)
        need(all(p.requires_grad for p in self.ps),'PARAMETER_FROZEN');self.calls={'vjp':0,'jvp':0,'metric':0,'forward_blocks':0}
    def values(self):
        self.calls['metric']+=1
        with torch.no_grad():
            z=[b(self.model) for b in self.blocks];self.calls['forward_blocks']+=len(z)
        need(all(x.ndim==1 and bool(torch.isfinite(x).all()) for x in z),'METRIC_NONFINITE');return torch.cat(z)
    def jt(self,u):
        self.calls['vjp']+=1;self.model.zero_grad(set_to_none=True);off=0
        try:
            for b in self.blocks:
                y=b(self.model);self.calls['forward_blocks']+=1;n=y.numel();(y*u[off:off+n]).sum().backward();off+=n
            need(off==u.numel(),'VJP_SHAPE')
            out=tuple(p.grad.detach() if p.grad is not None else torch.zeros_like(p) for p in self.ps)
            return out
        finally:self.model.zero_grad(set_to_none=True)
    def j(self,v):
        self.calls['jvp']+=1;out=[]
        if self.backend=='forward':
            with torch.no_grad(),forward_ad.dual_level():
                dual={n:forward_ad.make_dual(p.detach(),d) for n,p,d in zip(self.names,self.ps,v)}
                def call(*args,**kw):return functional_call(self.model,dual,args,kw,tie_weights=True,strict=False)
                for b in self.blocks:
                    y=b(call);t=forward_ad.unpack_dual(y).tangent;need(t is not None,'FORWARD_AD_TANGENT_MISSING');out.append(t.detach().clone());self.calls['forward_blocks']+=1
        elif self.backend=='reverse':
            # Exact reverse-over-reverse fallback, explicitly selected, higher memory.
            for b in self.blocks:
                y=b(self.model);u=torch.zeros_like(y,requires_grad=True);gs=torch.autograd.grad(y,self.ps,u,create_graph=True,allow_unused=True);s=sum((g*d).sum() for g,d in zip(gs,v) if g is not None);out.append(torch.autograd.grad(s,u)[0].detach());self.calls['forward_blocks']+=1
        else:raise ValueError(self.backend)
        z=torch.cat(out);need(bool(torch.isfinite(z).all()),'JVP_NONFINITE');return z
    def inverse(self,r,damping,iters):
        def op(u):
            v=self.jt(u);return self.j(v)+damping*u
        u,info=cg(op,r,iters);need(info['status']!='NON_POSITIVE_OPERATOR','CG_OPERATOR_NOT_SPD');d=self.jt(u);return d,info

class Snapshot:
    def __init__(self,ps,device='cpu'):self.ps=ps;self.data=tuple(p.detach().to(device,copy=True) for p in ps)
    @torch.no_grad()
    def restore(self):
        for p,x in zip(self.ps,self.data):p.copy_(x)
    @torch.no_grad()
    def move(self,d,alpha):
        self.restore()
        for p,v in zip(self.ps,d):p.add_(v,alpha=alpha)
    @torch.no_grad()
    def diff(self):
        n=0;energy=0.;blocks=[]
        for p,x in zip(self.ps,self.data):
            v=p.detach()-x.to(p.device);c=int(torch.count_nonzero(v));e=float(v.float().square().sum());n+=c;energy+=e;blocks.append({'eligible':p.numel(),'changed':c,'l2_squared':e})
        return {'changed':n,'eligible':sum(p.numel() for p in self.ps),'l2':math.sqrt(energy),'tensors':blocks}

def ids(x):
    if isinstance(x,dict) or hasattr(x,'keys'):x=x['input_ids']
    t=torch.as_tensor(x,dtype=torch.long).detach().cpu();need(t.ndim==1 or t.ndim==2 and t.shape[0]==1,'TOKEN_SHAPE');return t.reshape(-1).tolist()
def chat(tok,prompt):
    return ids(tok.apply_chat_template([{'role':'user','content':prompt}],tokenize=True,add_generation_prompt=True,enable_thinking=False))
def batch_ids(seqs,pad,device):
    n=max(map(len,seqs));x=torch.full((len(seqs),n),pad,dtype=torch.long,device=device);m=torch.zeros_like(x);length=torch.tensor([len(s) for s in seqs],device=device)
    for i,s in enumerate(seqs):x[i,:len(s)]=torch.tensor(s,device=device);m[i,:len(s)]=1
    return x,m,length

def pole_features(states,length):
    # Four matched positions in each excitation, every hidden coordinate contributes.
    # Gram is invariant to orthogonal hidden-coordinate changes; moments are not.
    b=len(length);idx=((length[:,None]-1)*torch.arange(4,device=length.device)[None,:]//3).long();rows=torch.arange(b,device=length.device)[:,None];mom=[];gram=[]
    for h in states:
        q=h[rows,idx].float();mom.append(torch.stack((q.mean(-1),q.square().mean(-1).add(1e-8).sqrt()),-1).reshape(b,-1));g=q@q.transpose(-1,-2)/q.shape[-1];ix=torch.triu_indices(4,4,device=q.device);gram.append(g[:,ix[0],ix[1]])
    return torch.stack(mom,1),torch.stack(gram,1)

class DeckBlock:
    def __init__(self,seqs,kind,pad,device,*,labels=None,canonical=None,margin=None,signs=None,answers=None):
        self.x,self.mask,self.length=batch_ids(seqs,pad,device);self.kind=kind;self.labels=labels;self.canonical=canonical;self.margin=margin;self.signs=signs;self.answers=answers;self.top=None
    def raw(self,call,groups):
        poles=self.kind=='pres' and any(k in groups for k in ('moment','gram'))
        o=call(input_ids=self.x,attention_mask=self.mask,output_hidden_states=poles,use_cache=False,return_dict=True);z=o.logits.float();row=torch.arange(len(self.length),device=z.device);last=z[row,self.length-1];r={}
        if self.kind=='choice':
            r['acq']=torch.stack([self.canonical([last[2*i],last[2*i+1]],self.labels)*s for i,s in enumerate(self.signs)])
            if self.margin is not None:r['acq']=torch.cat((r['acq'],torch.stack([self.margin(last[2*i+j],self.labels)*s*(1 if j==0 else -1) for i,s in enumerate(self.signs) for j in (0,1)])))
        elif self.kind=='answer':
            rr=[]
            for i,(start,ans) in enumerate(self.answers):
                q=z[i,start-1:start-1+len(ans)];a=torch.tensor(ans,device=z.device);rr.append(q.log_softmax(-1).gather(1,a[:,None]).flatten())
            r['acq']=torch.cat(rr)
        else:
            if self.top is None:self.top=last.detach().topk(min(12,last.shape[-1]),dim=-1).indices
            q=last.log_softmax(-1).gather(1,self.top);r['pres']=torch.cat((q.flatten(),torch.stack([self.canonical([last[2*i],last[2*i+1]],self.labels) for i in range(len(last)//2)])))
            if self.margin is not None:r['pres']=torch.cat((r['pres'],torch.stack([self.margin(x,self.labels) for x in last])))
            if poles:
                m,g=pole_features(o.hidden_states,self.length);r['moment']=m.flatten();r['gram']=g.flatten()
        return {k:v for k,v in r.items() if k in groups}

class Metrics:
    def __init__(self,model,blocks):
        self.model=model;self.blocks=blocks
        with torch.no_grad():self.ref=[b.raw(model,ALL) for b in blocks]
        self.counts={k:sum(v[k].numel() for v in self.ref if k in v) for k in ALL};need(all(self.counts.values()),'METRIC_FAMILY_EMPTY')
        self.target=[];self.scaling=[]
        for b,z in zip(blocks,self.ref):
            t={};s={}
            for k,v in z.items():
                t[k]=(torch.maximum(v,torch.full_like(v,2.0)) if b.kind=='choice' else torch.maximum(v,torch.minimum(v+1.,torch.full_like(v,-.1)))) if k=='acq' else v.clone()
                weight=2. if k=='pres' else 1.;s[k]=torch.full_like(v,weight/math.sqrt(self.counts[k]))
                if k in ('moment','gram'):s[k]=s[k]/v.abs().clamp_min(.5)
            self.target.append(t);self.scaling.append(s)
    def bind(self,groups):
        fs=[];targets=[]
        for b,t,s in zip(self.blocks,self.target,self.scaling):
            keys=[k for k in groups if k in t]
            if not keys:continue
            def f(call,b=b,keys=keys,s=s):
                z=b.raw(call,keys);return torch.cat([z[k]*s[k] for k in keys])
            fs.append(f);targets.append(torch.cat([t[k]*s[k] for k in keys]))
        return fs,torch.cat(targets)
    @torch.no_grad()
    def report(self):
        vals=[b.raw(self.model,ALL) for b in self.blocks];out={}
        for k in ALL:
            z=torch.cat([(v[k]-t[k]) for v,t in zip(vals,self.target) if k in v]);out[k]={'n':z.numel(),'rms':tnorm(z)/math.sqrt(z.numel()),'max':float(z.abs().max()),'signed_actual_minus_target':z.cpu().tolist()}
        # Pole drift for each layer (embedding plus all transformer states).
        for k,width in [('moment',8),('gram',10)]:
            v=[(x[k]-t[k]).reshape(len(b.length),-1,width) for x,t,b in zip(vals,self.target,self.blocks) if k in x];z=torch.cat(v);out[k]['layer_rms']=z.square().mean((0,2)).sqrt().cpu().tolist();out[k]['layer_signed_mean']=z.mean((0,2)).cpu().tolist()
        return out

def reference_lock(path,m,identity):
    rows=[]
    for b,z,t,s in zip(m.blocks,m.ref,m.target,m.scaling):
        rows.append({'kind':b.kind,'input_digest':digest(b.x.detach().cpu().tolist()),'lengths':b.length.cpu().tolist(),'top_token_ids':None if b.top is None else b.top.cpu().tolist(),'reference':{k:v.cpu().tolist() for k,v in z.items()},'target':{k:v.cpu().tolist() for k,v in t.items()},'scale':{k:v.cpu().tolist() for k,v in s.items()}})
    new={'identity':identity,'counts':m.counts,'blocks':rows,'pole_coordinate_order':'block, sequence, layer, feature; moment=[mean,rms] by four matched positions; gram=upper triangle of four-position Gram'}
    if path.exists():
        old=read(path);need(old['identity']==identity and old['counts']==m.counts and len(old['blocks'])==len(rows),'REFERENCE_IDENTITY')
        for i,(b,a,c) in enumerate(zip(m.blocks,old['blocks'],rows)):
            for k in ('kind','input_digest','lengths','top_token_ids'):need(a[k]==c[k],'REFERENCE_INPUT_DRIFT')
            for label,dest in [('reference',m.ref),('target',m.target),('scale',m.scaling)]:
                need(set(a[label])==set(dest[i]),'REFERENCE_GROUP_DRIFT')
                for k,v in dest[i].items():
                    stored=torch.tensor(a[label][k],device=v.device,dtype=v.dtype);need(v.shape==stored.shape and torch.allclose(v,stored,atol=2e-5,rtol=2e-5),'REFERENCE_VALUE_DRIFT');dest[i][k]=stored
    else:atomic(path,new)
    return sha(path)

def make_blocks(d,R,batch):
    pad=d.tok.pad_token_id if d.tok.pad_token_id is not None else d.tok.eos_token_id;need(isinstance(pad,int),'PAD_TOKEN');out=[]
    for start in range(0,len(d.train),batch):
        group=d.train[start:start+batch];seq=[ids(z) for x in group for z in x['ids']];need(len(seq)==2*len(group),'TWO_ORDERS');signs=[1 if R.target(x['r'],x['g'])==0 else -1 for x in group];out.append(DeckBlock(seq,'choice',pad,d.device,labels=d.labels,canonical=R.canonical,margin=R.margin,signs=signs))
        seq=[];ans=[]
        for x in group:
            prompt=chat(d.tok,x['r']['prompt']+'\nGive only the exact answer.');a=d.tok.encode(str(x['g']['answer']),add_special_tokens=False);need(bool(a),'EMPTY_ANSWER');eos=d.tok.eos_token_id
            if isinstance(eos,int):a=a+[eos]
            seq.append(prompt+a);ans.append((len(prompt),a))
        out.append(DeckBlock(seq,'answer',pad,d.device,answers=ans))
    for start in range(0,len(d.pres),batch):
        group=d.pres[start:start+batch];seq=[ids(z) for x in group for z in x['ids']];need(len(seq)==2*len(group),'PRES_TWO_ORDERS');out.append(DeckBlock(seq,'pres',pad,d.device,labels=d.labels,canonical=R.canonical,margin=R.margin))
    return out

def sync(device):
    if str(device).startswith('cuda'):torch.cuda.synchronize(device)
def memory(device):
    if not str(device).startswith('cuda'):return {}
    free,total=torch.cuda.mem_get_info(device);return {'free_bytes':free,'total_bytes':total,'allocated_bytes':torch.cuda.memory_allocated(device),'peak_allocated_bytes':torch.cuda.max_memory_allocated(device),'peak_reserved_bytes':torch.cuda.max_memory_reserved(device)}
def reset_peak(device):
    if str(device).startswith('cuda'):torch.cuda.reset_peak_memory_stats(device)

def preflight(d,metrics,a):
    # Include all metric families, but limit the gate to one block of each kind.
    fs,t=metrics.bind(ALL);chosen=[];seen=set()
    for b,f in zip(metrics.blocks,fs):
        if b.kind not in seen:chosen.append(f);seen.add(b.kind)
    op=Operator(d.model,chosen,a.jvp);reset_peak(d.device);start=time.monotonic();y=op.values();gen=torch.Generator(device=y.device).manual_seed(SEED);u=torch.randn(y.shape,device=y.device,generator=gen,dtype=y.dtype);u=u/u.norm();g=op.jt(u);n=vnorm(g);need(n>0,'PREFLIGHT_ZERO_VJP');v=scale(g,1/n);del g
    j=op.j(v);lhs=float(u@j);adj=abs(lhs-n)/max(abs(lhs),n,1e-12);snap=Snapshot(op.ps,a.snapshot);h=5e-5
    try:
        snap.move(v,h);p=op.values();snap.move(v,-h);m=op.values()
    finally:snap.restore()
    observed=p-m;expected=2*h*j;fd=tnorm(observed-expected)/max(tnorm(observed),tnorm(expected),1e-12);restored=tnorm(op.values()-y);del v,snap
    need(adj<=.015 and fd<=.15 and restored<=1e-6,'PREFLIGHT_DERIVATIVE_OR_RESTORE:'+str((adj,fd,restored)))
    # One actual regularized matrix-free solve on the selected blocks, not just derivatives.
    rr=j*(.01/max(tnorm(j),1e-20));lam=max(1e-5,n*n*.001);step,solve=op.inverse(rr,lam,2);sn=vnorm(step);pred=op.j(step);ratio=(tnorm(rr-pred)**2+lam*sn*sn)/max(tnorm(rr)**2,1e-30);need(sn>0 and math.isfinite(sn) and ratio<1.,'PREFLIGHT_SOLVE_NO_DECREASE:'+str(ratio));solve['regularized_objective_ratio']=ratio;del step
    sync(d.device);out={'adjoint_relative_error':adj,'finite_difference_relative_error':fd,'restoration_error':restored,'cg':solve,'parameters':sum(p.numel() for p in op.ps),'metric_coordinates':y.numel(),'all_metric_counts':metrics.counts,'backend':a.jvp,'memory':memory(d.device),'seconds':time.monotonic()-start,'calls':op.calls,'pass':True};emit('PREFLIGHT',out);return out

def fit_guard(A,d,base,prior,limit):
    s=A.state(d,'fit',gen=True);p=s['preservation'];correct=lambda z,k:{x['id'] for x in z[k] if x['correct']};lost={k:sorted((correct(base,k)|correct(prior,k))-correct(s,k)) for k in ('choice','free')};g=A.graph_state(d)['review'];ok=not p['lost'] and p['mean_kl']<=limit and not any(lost.values()) and g['passed'];return ok,s,{'kl':p['mean_kl'],'preservation_lost':p['lost'],'choice_lost':lost['choice'],'free_lost':lost['free'],'g1_pass':g['passed'],'g1_lost':g['lost_correct_objects']}

def curvature(op,snap,d,y):
    h=.25
    try:
        snap.move(d,h);p=op.values();snap.move(d,-h);m=op.values();return (p+m-2*y)/(h*h)
    finally:snap.restore()

def trials(op,snap,d,y,target,prior_res,guard,kind,quadratic_probe):
    r=target-y;j=op.j(d);c=curvature(op,snap,d,y) if quadratic_probe else None;records=[];best=None
    try:
        for alpha in (1.,.5,.25,.125):
            snap.move(d,alpha);z=op.values();err=tnorm(target-z);pred=tnorm(r-alpha*j);rec={'kind':kind,'alpha':alpha,'residual':err,'contraction':err/max(prior_res,1e-30),'linear_prediction_error':tnorm(z-y-alpha*j),'quadratic_prediction_error':None if c is None else tnorm(z-y-alpha*j-.5*alpha*alpha*c),'predicted_residual':pred,'guard':None,'accepted':False}
            if err < prior_res-max(1e-8,prior_res*1e-6):
                ok,s,detail=guard();rec['guard']=detail
                if ok:
                    rec['accepted']=True;rec['movement']=snap.diff();best=(Snapshot(op.ps,'cpu'),s,rec);records.append(rec);break
            records.append(rec)
    finally:snap.restore()
    return best,records,c

def fit_arm(a,d,A,metrics,original,base_fit,name,out,identity):
    folder=out/'arms'/name;folder.mkdir(parents=True,exist_ok=True);report=folder/'fit.json';checkpoint=folder/'checkpoint.pt'
    if report.exists():
        rec=read(report);need(rec['identity']==identity and rec['arm']==name and sha(checkpoint)==rec['checkpoint_sha256'],'FIT_DRIFT');emit('REUSED',{'arm':name});return rec
    original.restore();fs,target=metrics.bind(ARMS[name]);op=Operator(d.model,fs,a.jvp);history=[];prior=base_fit;radius=a.radius;damping_mult=a.damping;first=tnorm(target-op.values());start=time.monotonic();reset_peak(d.device)
    for i in range(1,(1 if name=='one_shot' else a.steps)+1):
        y=op.values();r=target-y;err=tnorm(r)
        if err<=a.tol:break
        g=op.jt(r);gn=vnorm(g);need(math.isfinite(gn),'GRAD_NONFINITE')
        if gn<=1e-12:break
        lam=max(1e-8,damping_mult*gn*gn/max(err*err,1e-30));snap=Snapshot(op.ps,a.snapshot)
        if name=='gradient':step=clip(g,radius);solve={'status':'GRADIENT','iterations':0,'relative_residual':None}
        else:
            del g;step,solve=op.inverse(r,lam,a.cg_steps);step=clip(step,radius);g=None
        del g
        guard=lambda:fit_guard(A,d,base_fit,prior,a.max_kl)
        best,rows,c=trials(op,snap,step,y,target,err,guard,'linear',name=='quadratic');del step
        quadsolve=None
        if name=='quadratic':
            need(c is not None,'CURVATURE_MISSING');step,quadsolve=op.inverse(r-.5*c,lam,a.cg_steps);step=clip(step,radius);q,more,_=trials(op,snap,step,y,target,err,guard,'curvature',True);rows.extend(more);del step,c
            if q is not None and (best is None or q[2]['residual']<best[2]['residual']):best=q
            del q
        if best is None:
            snap.restore();radius*=.5;damping_mult=min(10.,damping_mult*4);selected=None
        else:
            best[0].restore();prior=best[1];selected=best[2];pred_gain=err-selected['predicted_residual'];actual_gain=err-selected['residual'];rho=actual_gain/pred_gain if pred_gain>1e-12 else 0.;selected['trust_ratio']=rho
            if rho<.25:radius*=.5;damping_mult=min(10.,damping_mult*2)
            elif rho>.75:radius=min(a.max_radius,radius*1.5);damping_mult=max(1e-6,damping_mult*.5)
        del best,snap
        rec={'step':i,'before':err,'solve':solve,'quadratic_solve':quadsolve,'damping':lam,'next_radius':radius,'next_damping_multiplier':damping_mult,'trials':rows,'selected':selected,'calls':dict(op.calls),'memory':memory(d.device)};history.append(rec);emit('STEP',{'arm':name,'step':i,'before':err,'after':err if selected is None else selected['residual'],'selected':None if selected is None else selected['kind'],'cg':solve['iterations'],'cg_relative_residual':solve['relative_residual'],'radius':radius,'fit_kl':prior['preservation']['mean_kl'],'memory':memory(d.device)})
        if radius<1e-6:break
    final=tnorm(target-op.values());movement=original.diff();movement['parameter_names']=list(op.names);metric_report=metrics.report();fit=A.state(d,'fit',gen=True);sync(d.device);tmp=checkpoint.with_suffix('.tmp');torch.save({'model':d.model.state_dict()},tmp);os.replace(tmp,checkpoint);rec={'identity':identity,'arm':name,'groups':list(ARMS[name]),'initial_residual':first,'final_residual':final,'movement':movement,'metric_report':metric_report,'fit':fit,'history':history,'checkpoint_sha256':sha(checkpoint),'seconds':time.monotonic()-start,'calls':op.calls,'memory':memory(d.device)};atomic(report,rec);emit('FIT',{'arm':name,'residual':final,'changed':movement['changed'],'eligible':movement['eligible'],'fit_kl':fit['preservation']['mean_kl'],'fit_free':len(A.correct({'fit':fit},'fit','free')),'seconds':rec['seconds']});return rec

# New diagnostic inputs; fixed before any rewrite, never consulted for fit or ranking.
# This is separate from the untouched 0125 confirmation seal.
def fresh_cards():
    from fractions import Fraction
    rows=[]
    def add(kind,q,a,b):rows.append({'kind':kind,'prompt':q,'answer':str(a),'wrong':str(b),'id':digest(q)[:24]})
    for i in range(3):
        x=17321+137*i;y=97+11*i;z=37+7*i
        add('math',f'Calculate the signed integer result of {x} + (-{x+z}).',-z,z)
        add('math',f'What is (-{y}) - (-{z})?',z-y,-y-z)
        add('preserve',f'Express {101+2*i} divided by {7+2*i} as a reduced fraction.',Fraction(101+2*i,7+2*i),Fraction(103+2*i,7+2*i))
        add('preserve',f'Which integer is larger, {x} or {y}?',x,y)
    for n,obj,place,other in [('Hector','compass','shed','cellar'),('Priya','scarf','office','porch'),('Mina','teapot','pantry','garage')]:
        add('preserve',f'{n} placed the {obj} in the {place}. Where is the {obj}?',place,other)
    return rows

@torch.no_grad()
def fresh_eval(d,R,rows,ref=None):
    result=[];distributions=[]
    for i,row in enumerate(rows):
        q=row['prompt'];answers=[row['answer'],row['wrong']];logps=[];margins=[]
        for order in (answers,answers[::-1]):
            prompt=q+'\nA. '+order[0]+'\nB. '+order[1]+'\nAnswer with A or B only.';seq=chat(d.tok,prompt);z=d.model(input_ids=torch.tensor([seq],device=d.device),use_cache=False,return_dict=True).logits[0,-1].float();margins.append(float(R.margin(z,d.labels)));logps.append(z.log_softmax(-1).cpu())
        seq=chat(d.tok,q+'\nGive only the exact answer.');x=torch.tensor([seq],device=d.device);generated=d.model.generate(input_ids=x,attention_mask=torch.ones_like(x),max_new_tokens=20,do_sample=False,pad_token_id=d.tok.pad_token_id if d.tok.pad_token_id is not None else d.tok.eos_token_id);text=d.tok.decode(generated[0,len(seq):],skip_special_tokens=True).strip();answer=row['answer'];correct=R.exact_generated(text,answer) if row['kind']=='math' or '/' in answer or answer.lstrip('-').isdigit() else text.lower().strip(' .')==answer.lower();rec={'id':row['id'],'kind':row['kind'],'margin':(margins[0]-margins[1])/2,'choice_correct':margins[0]>0 and margins[1]<0,'free_correct':bool(correct),'generation':text,'kl':None}
        if ref is not None:rec['kl']=sum(max(0.,float((b.exp()*(b-z)).sum())) for b,z in zip(ref[i],logps))/2
        distributions.append(logps);result.append(rec)
    return result,distributions

def fresh_summary(base,rows):
    mathrows=[(b,x) for b,x in zip(base,rows) if x['kind']=='math'];pres=[(b,x) for b,x in zip(base,rows) if x['kind']=='preserve'];return {'math_free':sum(x['free_correct'] for b,x in mathrows),'math_free_gained':sum(x['free_correct'] and not b['free_correct'] for b,x in mathrows),'math_free_lost':[x['id'] for b,x in mathrows if b['free_correct'] and not x['free_correct']],'math_choice':sum(x['choice_correct'] for b,x in mathrows),'math_choice_lost':[x['id'] for b,x in mathrows if b['choice_correct'] and not x['choice_correct']],'preservation_lost':[x['id'] for b,x in pres if (b['free_correct'] and not x['free_correct']) or (b['choice_correct'] and not x['choice_correct'])],'preservation_mean_kl':sum(x['kl'] for b,x in pres)/len(pres),'preservation_max_kl':max(x['kl'] for b,x in pres)}

def pearson(x,y):
    if len(x)<2:return None
    x=torch.tensor(x,dtype=torch.float64);y=torch.tensor(y,dtype=torch.float64);x=x-x.mean();y=y-y.mean();n=float(x.norm()*y.norm());return None if n<1e-20 else float(x@y)/n

def context(a):
    from tools import nanojev_gamer_v1_correction_forensics_0127 as F
    from tools import nanojev_gamer_v1_correction_atlas_0126 as A
    root=Path(a.root).resolve();pre=root/'g1-g2-inverse-rewrite-pretest-0128'/'result.json';p=read(pre);need(p['status']=='PASS_NUMERICAL_PRETEST' and all(p['gates'].values()) and all(p['selftests'].values()),'0128_NOT_PASSED');old=F.context(SimpleNamespace(root=str(root),output=None,device='cuda',budget=3));Q,R=A.parents();out=Path(a.output).resolve() if a.output else root/'g1-g2-live-inverse-rewrite-0129';need(out.name.startswith('g1-g2-live-inverse-rewrite-0129') and out.parent==root,'OUTPUT_SCOPE');config={k:getattr(a,k) for k in ('device','jvp','batch','steps','cg_steps','radius','max_radius','damping','max_kl','snapshot','tol')};config['arms']=a.arms;ident={'source':sha(__file__),'0128_result':sha(pre),'0127_source':sha(F.__file__),'0126_identity':old.identity['0126_identity'],'0125_confirmation_seal':old.identity['confirmation_seal'],'fresh_deck_digest':digest(fresh_cards()),'config':config,'research_only':True,'production_modified':False};return SimpleNamespace(A=A,Q=Q,R=R,old=old,out=out,identity=ident)

def setup(a,c):
    need(a.device=='cuda' and torch.cuda.is_available(),'CUDA_REQUIRED');torch.manual_seed(SEED);torch.cuda.manual_seed_all(SEED);torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False
    d=c.Q.setup(a,c.old.ctx[0]);d.model.eval().requires_grad_(True)
    # Eager attention is required for exact forward AD, not fused SDPA kernels.
    if hasattr(d.model,'set_attn_implementation'):d.model.set_attn_implementation('eager')
    else:d.model.config._attn_implementation='eager'
    need(all(p.device.type=='cuda' and p.dtype==torch.float32 and p.requires_grad for p in d.ps),'CUDA_FP32_FULL_THAW');need(sum(p.numel() for p in d.ps)==596049920,'BACKBONE_PARAMETER_COUNT');need(c.A.state_hash(d.ps)==c.old.trials[c.A.ARMS[0]]['initial_sha256'],'ORIGINAL_WEIGHT_DRIFT');blocks=make_blocks(d,c.R,a.batch)
    # Confirm batched historical choice metrics really match inherited unbatched evaluator.
    with torch.no_grad():
        b=blocks[0];v=b.raw(d.model,('acq',))['acq'];expected=torch.stack([c.A.signed(d,x) for x in d.train[:len(b.signs)]]);err=float((v[:len(expected)]-expected).abs().max());need(err<.02,'HISTORICAL_TOKEN_OR_BATCH_ALIGNMENT:'+str(err))
    emit('LOADED',{'gpu':torch.cuda.get_device_name(0),'parameters':sum(p.numel() for p in d.ps),'attention':'eager','batch_cases':a.batch,'blocks':len(blocks),'historical_choice_max_error':err,'memory':memory(d.device)});return d,Metrics(d.model,blocks)

def run(a,c,probe_only=False):
    out=c.out;need(not out.exists() or not any(out.iterdir()) or (out/'identity.json').exists(),'OUTPUT_NOT_OURS');lock(out/'identity.json',c.identity);d,m=setup(a,c);refhash=reference_lock(out/'reference-metrics.json',m,digest(c.identity));ident=digest({'run':digest(c.identity),'reference_sha256':refhash});p=out/'preflight.json'
    if p.exists():pr=read(p);need(pr['identity']==ident and pr['pass'],'PREFLIGHT_DRIFT')
    else:pr={'identity':ident,**preflight(d,m,a)};atomic(p,pr)
    if probe_only:return
    A=c.A;original=Snapshot(d.ps,'cpu');base_fit=A.state(d,'fit',gen=True);g0=A.graph_state(d)['review'];need(not base_fit['preservation']['lost'] and base_fit['preservation']['mean_kl']<=a.max_kl and g0['passed'],'ORIGINAL_GUARD_REGRESSION');fits={}
    for arm in a.arms:
        fits[arm]=fit_arm(a,d,A,m,original,base_fit,arm,out,ident);original.restore();gc.collect();torch.cuda.empty_cache()
    fitlock={'identity':ident,'reference_sha256':refhash,'fits':{k:sha(out/'arms'/k/'fit.json') for k in a.arms},'checkpoints':{k:v['checkpoint_sha256'] for k,v in fits.items()},'selection':'no dev or fresh outcomes used for fit; all arms locked before evaluation'};lock(out/'fit-lock.json',fitlock)
    # Evaluate all locked endpoints, never select or train from independent diagnostic outcomes.
    original.restore();baseline=A.observe(d);fresh=fresh_cards();need(digest(fresh)==c.identity['fresh_deck_digest'],'FRESH_DRIFT');old_prompts={x['r']['prompt'] for deck in (d.train,d.dev,d.pres,d.dp) for x in deck};need(not old_prompts&{x['prompt'] for x in fresh},'FRESH_PROMPT_COLLISION');fb,dist=fresh_eval(d,c.R,fresh);scores={}
    for arm in a.arms:
        folder=out/'arms'/arm;checkpoint=folder/'checkpoint.pt';need(sha(checkpoint)==fitlock['checkpoints'][arm],'CHECKPOINT_DRIFT');f=folder/'evaluation.json'
        if f.exists():q=read(f);need(q['identity']==ident and q['fit_sha256']==fitlock['fits'][arm],'EVAL_DRIFT')
        else:
            ck=torch.load(checkpoint,map_location='cpu',weights_only=True);d.model.load_state_dict(ck['model'],strict=True);del ck;s=A.observe(d);fresh_rows,_=fresh_eval(d,c.R,fresh,dist);fs=fresh_summary(fb,fresh_rows);reasons=A.safety(s,baseline,a.max_kl);gain=bool(A.gained(s,baseline,'dev','free') or A.gained(s,baseline,'dev','choice'));safe=not reasons and not fs['preservation_lost'] and fs['preservation_mean_kl']<=a.max_kl and not fs['math_free_lost'] and not fs['math_choice_lost'];q={'identity':ident,'fit_sha256':fitlock['fits'][arm],'historical':s,'historical_reasons':reasons,'fresh_rows':fresh_rows,'fresh_summary':fs,'historical_behavioral_gain':gain,'measured_safe':safe,'measured_safe_gain':safe and gain};atomic(f,q)
        scores[arm]=q;emit('EVAL',{'arm':arm,'dev_kl':q['historical']['dev']['preservation']['mean_kl'],'dev_free':len(A.correct(q['historical'],'dev','free')),'historical_reasons':q['historical_reasons'],'fresh':q['fresh_summary'],'measured_safe_gain':q['measured_safe_gain']})
    original.restore();need(A.state_hash(d.ps)==c.old.trials[A.ARMS[0]]['initial_sha256'],'FINAL_REFERENCE_RESTORE');corr={}
    for group in ('moment','gram'):
        x=[fits[k]['metric_report'][group]['rms'] for k in a.arms];corr[group]={'n':len(x),'vs_dev_kl':pearson(x,[scores[k]['historical']['dev']['preservation']['mean_kl'] for k in a.arms]),'vs_fresh_kl':pearson(x,[scores[k]['fresh_summary']['preservation_mean_kl'] for k in a.arms]),'vs_fresh_lost':pearson(x,[len(scores[k]['fresh_summary']['preservation_lost']) for k in a.arms])};corr[group]['per_layer_vs_fresh_kl']=[pearson([fits[k]['metric_report'][group]['layer_rms'][l] for k in a.arms],[scores[k]['fresh_summary']['preservation_mean_kl'] for k in a.arms]) for l in range(len(fits[a.arms[0]]['metric_report'][group]['layer_rms']))]
    result={'identity':ident,'status':'LIVE_INVERSE_BAKEOFF_COMPLETE','fit_lock_sha256':sha(out/'fit-lock.json'),'evaluation_sha256':{k:sha(out/'arms'/k/'evaluation.json') for k in a.arms},'fits':fits,'scores':scores,'baseline':baseline,'fresh_baseline':fb,'pole_endpoint_correlations':corr,'confirmation_accessed':False,'certification':False,'production_modified':False,'reference_restored':True,'safe_gain_arms':[k for k in a.arms if scores[k]['measured_safe_gain']]};atomic(out/'result.json',result);emit('RESULT',{'status':result['status'],'safe_gain_arms':result['safe_gain_arms'],'pole_endpoint_correlations':corr,'report':str(out/'result.json'),'certification':False})

def selftest(device):
    from torch import nn
    import tempfile
    torch.manual_seed(SEED)
    class Tiny(nn.Module):
        def __init__(self):
            super().__init__();self.emb=nn.Embedding(13,5);self.a=nn.Linear(5,5);self.b=nn.Linear(5,5);self.head=nn.Linear(5,13,bias=False);self.head.weight=self.emb.weight
        def forward(self,input_ids,attention_mask=None,output_hidden_states=False,**kw):
            e=self.emb(input_ids);x=e.cumsum(1)/torch.arange(1,e.shape[1]+1,device=e.device)[None,:,None];h=torch.tanh(self.a(x));y=torch.tanh(self.b(h));return SimpleNamespace(logits=self.head(y),hidden_states=(e,h,y) if output_hidden_states else None)
    m=Tiny().to(device);margin=lambda z,l:z[1]-z[2];canon=lambda z,l:(margin(z[0],l)-margin(z[1],l))/2
    b=[DeckBlock([[1,2,3],[3,2]],'choice',0,device,canonical=canon,margin=margin,signs=[1]),DeckBlock([[2,3,4,5]],'answer',0,device,answers=[(2,[4,5])]),DeckBlock([[1,4,6,7],[3,2,5]],'pres',0,device,canonical=canon,margin=margin)]
    ms=Metrics(m,b);fs,t=ms.bind(ALL);op=Operator(m,fs);y=op.values();u=torch.randn_like(y);d=tuple(torch.randn_like(p) for p in op.ps);v=op.jt(u);j=op.j(d);need(torch.allclose(u@j,dot(v,d),atol=1e-5,rtol=1e-4),'FIXTURE_ADJOINT')
    rev=Operator(m,fs,'reverse');need(torch.allclose(rev.j(d),j,atol=1e-5,rtol=1e-4),'FIXTURE_JVP_BACKENDS')
    # Explicit oracle on tiny fixture only.
    J=torch.stack([torch.cat([x.reshape(-1) for x in op.jt(e)]) for e in torch.eye(y.numel(),device=device)]);r=t-y;lam=.03;vv,info=op.inverse(r,lam,80);want=J.T@torch.linalg.solve(J@J.T+lam*torch.eye(len(J),device=device),r);got=torch.cat([x.reshape(-1) for x in vv]);need(torch.allclose(got,want,rtol=.003,atol=2e-4),'FIXTURE_INVERSE');need(all(bool(torch.isfinite(x).all()) for x in vv),'FIXTURE_FINITE');s=Snapshot(op.ps);v=clip(vv,.02);s.move(v,1.);need(tnorm(t-op.values())<tnorm(r),'FIXTURE_CONTRACTION');need(s.diff()['changed']>0,'FIXTURE_CHANGED');s.restore();need(torch.equal(op.values(),y),'FIXTURE_RESTORE');need(ms.report()['gram']['layer_rms']==[0.,0.,0.],'FIXTURE_POLE_ZERO')
    a=SimpleNamespace(jvp='forward',snapshot='cpu',radius=.02,max_radius=.04,damping=.01,steps=2,cg_steps=8,tol=1e-6,max_kl=.1);d=SimpleNamespace(model=m,device=device,ps=list(m.parameters()));pr=preflight(d,ms,a)
    class FakeA:
        @staticmethod
        def graph_state(d):return {'review':{'passed':True,'lost_correct_objects':0}}
        @staticmethod
        def state(d,which,gen=True):return {'preservation':{'mean_kl':0.,'lost':[]},'choice':[{'id':'fixture','correct':True}],'free':[]}
        @staticmethod
        def correct(s,split,kind):return {x['id'] for x in s[split][kind] if x['correct']}
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp);h=reference_lock(path/'reference.json',ms,'fixture');need(h==reference_lock(path/'reference.json',ms,'fixture'),'FIXTURE_REFERENCE_REUSE');base=FakeA.state(d,'fit');records={}
        for arm in ARMS:
            records[arm]=fit_arm(a,d,FakeA,ms,s,base,arm,path,'fixture');need(records[arm]['final_residual']<records[arm]['initial_residual'],'FIXTURE_ARM_CONTRACTION_'+arm);s.restore()
        rr=fit_arm(a,d,FakeA,ms,s,base,'output',path,'fixture');need(rr==records['output'],'FIXTURE_RESUME')
    need(torch.equal(op.values(),y),'FIXTURE_FINAL_RESTORE');emit('SELFTEST',{'streamed_vjp':True,'forward_and_reverse_ad':True,'tied_weight_model':True,'dense_inverse_oracle':True,'full_parameter_updates':True,'pole_all_layers':True,'preflight_fixture':pr['pass'],'seven_arm_lifecycle':True,'checkpoint_resume':True,'locked_reference_coordinates':True,'device':device,'live_qwen':False})

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','selftest','probe','run'));p.add_argument('--device',choices=('cuda','cpu'));p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');p.add_argument('--jvp',choices=('forward','reverse'),default='forward');p.add_argument('--batch',type=int,default=2);p.add_argument('--steps',type=int,default=6);p.add_argument('--cg-steps',type=int,default=8);p.add_argument('--radius',type=float,default=.001);p.add_argument('--max-radius',type=float,default=.01);p.add_argument('--damping',type=float,default=.001);p.add_argument('--max-kl',type=float,default=.1);p.add_argument('--tol',type=float,default=1e-4);p.add_argument('--snapshot',choices=('cpu','cuda'),default='cpu');p.add_argument('--arms',nargs='+',choices=tuple(ARMS),default=list(ARMS));a=p.parse_args();a.device=a.device or ('cpu' if a.command=='selftest' else 'cuda');need(a.batch>=1 and a.steps>=1 and a.cg_steps>=1 and 0<a.radius<=a.max_radius and a.damping>0 and 0<a.max_kl<=.1 and a.tol>0 and len(set(a.arms))==len(a.arms),'INVALID_CONFIG')
    if a.command=='selftest':
        need(a.device!='cuda' or torch.cuda.is_available(),'CUDA_REQUIRED');selftest(a.device);return
    need(a.device=='cuda','LIVE_REQUIRES_CUDA');c=context(a)
    if a.command=='audit':emit('AUDIT',{'ready':True,'identity':c.identity,'cuda_available':torch.cuda.is_available(),'cuda_devices':torch.cuda.device_count(),'checkpoint_bytes_estimate':596049920*4*len(a.arms),'dense_jacobian':False,'model_loaded':False,'confirmation_unused':True});return
    try:run(a,c,a.command=='probe')
    except torch.cuda.OutOfMemoryError as ex:
        emit('BLOCKED',{'reason':'CUDA_OOM','memory':memory(a.device),'suggestion':'reduce --batch to 1, keep --snapshot cpu, free GPU memory; use a new --output if changing config'});raise

if __name__=='__main__':main()
