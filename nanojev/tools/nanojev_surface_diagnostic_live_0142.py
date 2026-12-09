"""G12-0142 live probes. Only in-memory research copies of hash-verified parents.
No checkpoint writes, no active-training hooks, no confirmation data.
"""
from __future__ import annotations
from concurrent.futures import ProcessPoolExecutor
import gc, hashlib, inspect, math, os, random, time, traceback
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from . import nanojev_surface_diagnostic_math_0142 as N


def emit(k,v): print('G12_0142_'+k+' '+N.json.dumps(N.native(v),sort_keys=True,allow_nan=False),flush=True)

def deck(seed, counts=(4,2,4)):
    """Locked, balanced split by distinct operand tuples and prompt IDs. No prior confirmation."""
    rng=random.Random(seed); seen=set();rows=[]
    for split,n in zip(('fit','dev','test'),counts):
        for family in ('cancellation','mixed','multiply','substitute'):
            for i in range(n):
                while True:
                    a=rng.randrange(14000,90000); b=rng.randrange(12,75); c=rng.randrange(8,67); d=rng.randrange(3,19)
                    if family=='cancellation':
                        q=f'Compute the signed integer difference {a} - {a+b}.';y=-b;wrong=b
                    elif family=='mixed':
                        q=f'Evaluate ({b} + {c}) * {d} - {b}.';y=(b+c)*d-b;wrong=(b+c)*d+b
                    elif family=='multiply':
                        q=f'Calculate the integer product {b} times {c}.';y=b*c;wrong=b*(c+1)
                    else:
                        q=f'For x = {b} and y = -{c}, evaluate {d}*x + y.';y=d*b-c;wrong=d*b+c
                    if q not in seen and y!=wrong:break
                seen.add(q);rows.append({'split':split,'kind':'math','family':family,'id':N.digest(q)[:24],'question':q,'answer':str(y),'wrong':str(wrong)})
        # No training on test rows. Two unrelated semantic relation families.
        for family in ('location','ownership'):
            for i in range(max(2,n//2)):
                a=f'Agent-{rng.randrange(100000,999999)}'; b=f'Item-{rng.randrange(100000,999999)}';c=f'Locker-{rng.randrange(10000,99999)}';d=f'Locker-{rng.randrange(10000,99999)}'
                if c==d:d+='B'
                if family=='location':q=f'{a} put {b} into {c}, leaving {d} empty. Where is {b}?';y=c;wrong=d
                else:
                    other=f'Agent-{rng.randrange(1000000,9999999)}';q=f'{b} belongs to {other}, not to {a}. Who owns {b}?';y=other;wrong=a
                N.require(q not in seen,'FRESH_PROMPT_COLLISION');seen.add(q);rows.append({'split':split,'kind':'preserve','family':family,'id':N.digest(q)[:24],'question':q,'answer':y,'wrong':wrong})
    return rows


def parent_paths(root,source,report):
    root=Path(root);source=Path(source);out={}
    for parent, p in report['parents'].items():
        receipt=p['parent_receipt']; candidates=[source/'parents'/parent/'student.pt']
        if parent=='100':candidates.append(root/'g1-g2-extended-aggregate-convergence-0137'/'checkpoints'/'step-0100'/'student.pt')
        # Only explicit known run paths; never search or open active training directories.
        path=next((x for x in candidates if x.is_file()),None)
        out[parent]={'path':str(path) if path else None,'candidates':[str(x) for x in candidates],'expected_sha256':receipt['checkpoint_sha256'],'expected_state_sha256':receipt['state_sha256']}
    return out


def state_hash(ps):
    h=hashlib.sha256()
    for p in ps:
        for z in p.detach().cpu().contiguous().reshape(-1).split(1048576):h.update(z.numpy().tobytes())
    return h.hexdigest()


def model_receipt(root):
    p=Path(root)/'g1-g2-backbone-competence-0120'/'model-receipt.json'
    if p.is_file():r=N.read(p)
    else:r=N.read(Path(root)/'g1-g2-compensatory-rewrite-0124'/'identity.json')['model']
    N.require(all(r.get(k) for k in ('model_id','commit','tokenizer_sha256','chat_template_sha256')) and r['hidden_size']==1024,'MODEL_RECEIPT_INCOMPATIBLE')
    return r


def load_model(a,root):
    import torch
    from transformers import AutoModelForCausalLM,AutoTokenizer
    r=model_receipt(root); torch.manual_seed(a.seed);torch.set_num_threads(a.threads)
    if a.device=='cuda':
        N.require(torch.cuda.is_available(),'CUDA_UNAVAILABLE')
        free,total=torch.cuda.mem_get_info();emit('GPU_PREFLIGHT',{'free_bytes':free,'total_bytes':total,'required_free_bytes':a.min_free_mib*1048576,'policy':'no interference with other jobs; refuse below capacity'})
        N.require(free>=a.min_free_mib*1048576,'GPU_CAPACITY_BLOCKED_NO_OTHER_PROCESS_TOUCHED')
        torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False
    kw=dict(revision=r['commit'],trust_remote_code=False,local_files_only=True)
    tok=AutoTokenizer.from_pretrained(r['model_id'],use_fast=True,**kw)
    N.require(hashlib.sha256(tok.backend_tokenizer.to_str().encode()).hexdigest()==r['tokenizer_sha256'],'TOKENIZER_DRIFT')
    N.require(N.digest(tok.chat_template)==r['chat_template_sha256'],'CHAT_TEMPLATE_DRIFT')
    model=AutoModelForCausalLM.from_pretrained(r['model_id'],dtype=torch.float32,attn_implementation='eager',**kw).to(a.device).eval().requires_grad_(True)
    N.require(getattr(model.config,'_commit_hash',None)==r['commit'] and model.config.hidden_size==1024,'MODEL_REVISION_DRIFT')
    N.require(sum(p.numel() for p in model.parameters())==596049920 and all(p.dtype==torch.float32 for p in model.parameters()),'MODEL_SHAPE_OR_DTYPE')
    emit('MODEL',{'model_id':r['model_id'],'commit':r['commit'],'parameters':596049920,'device':a.device})
    return model,tok,r


def load_parent(model, info):
    import torch
    path=Path(info['path']); N.require(N.sha(path)==info['expected_sha256'],'PARENT_CHECKPOINT_HASH_MISMATCH')
    try:v=torch.load(path,map_location='cpu',weights_only=True,mmap=True)
    except (TypeError,RuntimeError):v=torch.load(path,map_location='cpu',weights_only=True)
    ps=tuple(model.parameters());N.require(isinstance(v,(tuple,list)) and len(v)==len(ps),'PARENT_CHECKPOINT_NOT_ORDERED_TENSORS')
    N.require(all(isinstance(x,torch.Tensor) and x.shape==p.shape and x.dtype==p.dtype and x.device.type=='cpu' for p,x in zip(ps,v)),'PARENT_TENSOR_SHAPE_OR_DTYPE')
    restore(ps,v);N.require(state_hash(ps)==info['expected_state_sha256'],'PARENT_STATE_HASH_MISMATCH');return v


def restore(ps,snap):
    import torch
    with torch.no_grad():
        for p,x in zip(ps,snap):p.copy_(x)
    for p in ps:p.grad=None


def snapshot(ps):return tuple(p.detach().cpu().clone() for p in ps)


def move(ps,snap,direction,alpha):
    import torch
    restore(ps,snap)
    with torch.no_grad():
        for p,v in zip(ps,direction):p.add_(v,alpha=float(alpha))


def actual_norm(ps,snap):
    import torch
    v=0.
    with torch.no_grad():
        for p,x in zip(ps,snap):
            for a,b in zip(p.detach().reshape(-1).split(1048576),x.reshape(-1).split(1048576)):
                q=a-b.to(a.device);v+=float(q.double().square().sum())
    return math.sqrt(v)


def release(device):
    import torch
    gc.collect()
    if device=='cuda':torch.cuda.empty_cache();torch.cuda.synchronize()


def historical_surface(a,root,model,tok):
    """Rebuild exact 0133/0137 common coordinates from the pinned original and FIT-only seals.
    0141 parent residual is checked again after loading each parent. No confirmation/reader required.
    """
    import torch
    from . import nanojev_gamer_v1_live_inverse_rewrite_0129 as L
    from . import nanojev_gamer_v1_controlled_rewrite_0132 as P
    from . import nanojev_gamer_v1_recovery_continuation_0134 as C
    from . import nanojev_gamer_v1_compensatory_rewrite_0124 as R
    from . import nanojev_gamer_v1_correction_atlas_0126 as A
    root=Path(root); src=root/'g1-g2-compensatory-rewrite-0124'; target=root/'g1-g2-perturbation-recovery-0133'/'target-measurements.json'
    ident=N.read(src/'identity.json');desired_file=N.read(target); original=state_hash(model.parameters());N.require(original==desired_file['original_state_sha256'],'ORIGINAL_STATE_MISMATCH')
    ctx=(root,src,ident); labels=R.C.label_ids(tok,('A','B'),True); train=R.deck(tok,R.rows(ctx,'cards_2_fit',True));pres=[];pres_meta=[]
    names=('binding_fit','native_fit','cards_0_fit','cards_2_fit')
    lock=N.read(src/'reference'/'lock.json') if (src/'reference'/'lock.json').is_file() else None
    for name in names:
        ds=R.deck(tok,R.rows(ctx,name,True));f=R.teacher_path(ctx,name)
        if f.is_file() and lock is not None:
            N.require(lock['identity']==N.digest(ident) and lock['decks'][name]['seal']==N.sha(src/name/'seal.json') and lock['decks'][name]['teacher']==N.sha(f),'HISTORICAL_TEACHER_HASH_DRIFT')
            ts=R.get_teacher(ctx,name); origin='retained_hash_verified'
        else:
            ts=R.teacher_for(model,ds,a.device);origin='recomputed_from_original'
        N.require(len(ts)==len(ds),'HISTORICAL_TEACHER_COUNT')
        n=0
        for item,t in zip(ds,ts):
            if name.startswith('cards_') and (not name.startswith('cards_0_') or item['r'].get('family','').startswith('preserve_math_')):
                sign=1 if R.target(item['r'],item['g'])==0 else -1
                if float(R.canonical(t,labels))*sign<=0:continue
            pres.append(item);n+=1
        pres_meta.append({'name':name,'teacher':origin,'retained_cases':n});del ts
    d=SimpleNamespace(model=model,tok=tok,ps=list(model.parameters()),train=train,pres=pres,device=a.device,labels=labels)
    # Original solver's construction and ordering. No reader or previous arm checkpoint needed.
    m=SimpleNamespace(blocks=L.make_blocks(d,R,a.batch));M=P.Measure(d,m,P.deck(d,train,A));layout=C.case_layout(d,m,A)
    desired=[{k:torch.tensor(v,dtype=torch.float32) for k,v in z.items()} for z in desired_file['coordinates']]
    N.require(len(desired)==len(M.ref) and all(set(x)==set(y) and all(x[k].shape==y[k].shape and torch.allclose(x[k],y[k].cpu(),atol=2e-5,rtol=2e-5) for k in x) for x,y in zip(desired,M.ref)),'HISTORICAL_TARGET_COORDINATE_DRIFT')
    op,t,segments=C.bind(M,C.PRECISE,desired,[{} for _ in desired],{}); group=[];family=[]
    for z,l in zip(desired,layout):
        for k in C.PRECISE:
            if k not in z:continue
            kind='old_pres' if k=='pres' else 'old_math'
            group.extend([kind+':'+str(i) for i in l[k]]);family.extend([kind]*len(l[k]))
    N.require(len(group)==len(t),'HISTORICAL_CASE_LAYOUT_DRIFT')
    return {'op':op,'target':t.detach().cpu().numpy(),'labels':group,'families':family,'metadata':{'status':'ORIGINAL_COORDINATES_RECONSTRUCTED','target_sha256':N.sha(target),'source_sha256':{Path(x.__file__).name:N.sha(x.__file__) for x in (L,P,C,R,A)},'original_state_sha256':original,'cases':len(set(group)),'coordinates':len(group),'preservation_sources':pres_meta,'batch':a.batch},'train':train,'pres':pres,'R':R,'model_labels':labels}


class Fresh:
    def __init__(self,a,model,tok,rows):
        import torch
        from . import nanojev_gamer_v1_live_inverse_rewrite_0129 as L
        self.a=a;self.model=model;self.tok=tok;self.rows=rows;self.L=L;self.device=a.device;self.torch=torch
        self.labels=[]
        for label in ('A','B'):
            ids=set()
            for prefix in ('',' ','\n'):
                z=tok.encode(prefix+label,add_special_tokens=False)
                if len(z)==1 and tok.decode(z,skip_special_tokens=False).strip()==label:ids.add(z[0])
            N.require(ids,'LABEL_TOKEN_MISSING');self.labels.append(sorted(ids))
        N.require(not set(self.labels[0])&set(self.labels[1]),'LABEL_TOKEN_OVERLAP')
        self.logits_kw={'logits_to_keep':1} if 'logits_to_keep' in inspect.signature(model.forward).parameters else {}
        self.pad=tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
        N.require(isinstance(self.pad,int),'PAD_MISSING')
        self.choice={};self.query={};self.lookup={r['id']:r for r in rows}
        for r in rows:
            qs=[r['question']+'\nA. '+x+'\nB. '+y+'\nAnswer with A or B only.' for x,y in ((r['answer'],r['wrong']),(r['wrong'],r['answer']))]
            self.choice[r['id']]=[L.chat(tok,q) for q in qs];self.query[r['id']]=L.chat(tok,r['question']+'\nGive only the exact answer.')
        self.scale=.1/math.sqrt(sum(r['split']=='fit' for r in rows));self.fit=[r for r in rows if r['split']=='fit']
        self.fit_blocks=[self.block(r) for r in self.fit]; self.op=L.Operator(model,self.fit_blocks)
        self.coordinate_labels=[('new_math_'+r['family'] if r['kind']=='math' else 'new_pres_'+r['family'])+':'+r['id'] for r in self.fit]
        self.families=['new_math' if r['kind']=='math' else 'new_pres' for r in self.fit]
    def logits(self,call,seq):
        t=self.torch.tensor([seq],device=self.device);return call(input_ids=t,attention_mask=self.torch.ones_like(t),use_cache=False,return_dict=True,**self.logits_kw).logits[0,-1].float()
    def margins(self,z):return self.torch.logsumexp(z[self.labels[0]],0)-self.torch.logsumexp(z[self.labels[1]],0)
    def block(self,r):
        seqs=self.choice[r['id']]
        def f(call):
            m=[self.margins(self.logits(call,z)) for z in seqs];return ((m[0]-m[1])*.5*self.scale).reshape(1)
        return f
    def target(self):
        b=self.op.values().detach().cpu().double().numpy();return np.array([max(x,.1*self.scale) + .25*self.scale if r['kind']=='math' else x for x,r in zip(b,self.fit)])
    def observe(self,rows,ref=None,generate=False):
        t=self.torch;out={};distrib={};
        with t.no_grad():
            for r in rows:
                k=r['id'];logits=[self.logits(self.model,z) for z in self.choice[k]];m=[float(self.margins(z)) for z in logits];logp=[z.log_softmax(-1).cpu() for z in logits]
                q={'kind':r['kind'],'family':r['family'],'split':r['split'],'margin':(m[0]-m[1])/2,'choice_correct':m[0]>0 and m[1]<0,'order_margins':m}
                if ref is not None:q['kl']=max(0.,sum(float((old.exp()*(old-new)).sum()) for old,new in zip(ref[k],logp))/2)
                if generate is True or isinstance(generate,set) and k in generate:
                    z=self.query[k];x=t.tensor([z],device=self.device);g=self.model.generate(input_ids=x,attention_mask=t.ones_like(x),do_sample=False,max_new_tokens=self.a.generation_budget,pad_token_id=self.pad);text=self.tok.decode(g[0,len(z):],skip_special_tokens=True).strip();q['free_text']=text;q['free_correct']=text.strip(' .')==r['answer'];q['new_tokens']=int(g.shape[-1]-len(z))
                out[k]=q;distrib[k]=logp
        return out,distrib
    def hidden(self,seq,projection):
        t=self.torch
        with t.no_grad():
            x=t.tensor([seq],device=self.device);h=self.model.model(input_ids=x,attention_mask=t.ones_like(x),use_cache=False,return_dict=True).last_hidden_state[0,-1].float().cpu().numpy();return h@projection
    def features(self,projection):return {r['id']:self.hidden(self.query[r['id']],projection).tolist() for r in self.rows if r['kind']=='math'}
    def thinking_cases(self):
        return [r for family in ('multiply','mixed','substitute') for r in [x for x in self.rows if x['split']=='test' and x['family']==family][:self.a.thinking_cases_per_family]]
    def thinking(self,inventory,projection):
        from . import nanojev_thinking_substrate_bakeoff as B
        rows=[]
        # Fit/development never used to select a shard; AI14 source fixed, evaluate new test cases.
        for r in self.thinking_cases():
            family=r['family'];entry=inventory[family+'/reference'];source=inventory[entry['source']];q=r['question']+'\nGive only the exact answer.'
            for name,body,mode in [('empty',None,'empty'),('ordered',source['ids'],'open'),('shuffled',entry['ids'],'open')]:
                seq=B.construct(self.tok,q,mode,body,mode if body is not None else None);h=self.hidden(seq,projection);rows.append({'id':r['id'],'family':family,'mode':name,'prefix_sha256':N.digest(seq),'prefix_tokens':len(seq),'feature':h.tolist()})
        return rows
    def thinking_generate(self,inventory):
        from . import nanojev_thinking_substrate_bakeoff as B
        t=self.torch;out=[];stops=set(self.tok.all_special_ids)&{151643,151645};stops.add(int(self.tok.eos_token_id)) if self.tok.eos_token_id is not None else None
        with t.no_grad():
            for r in self.thinking_cases():
                ent=inventory[r['family']+'/reference'];source=inventory[ent['source']];q=r['question']+'\nGive only the exact answer.'
                for name,body,mode in [('empty',None,'empty'),('ordered',source['ids'],'open'),('shuffled',ent['ids'],'open')]:
                    seq=B.construct(self.tok,q,mode,body,mode if body is not None else None);x=t.tensor([seq],device=self.device);g=self.model.generate(input_ids=x,attention_mask=t.ones_like(x),do_sample=False,max_new_tokens=self.a.thinking_budget,pad_token_id=self.pad)[0,len(seq):].cpu().tolist();_,txt,status,_=B.answer_boundary(self.tok,seq,g,stops,self.a.thinking_budget);v,form=B.numerical_answer(txt,status);out.append({'id':r['id'],'mode':name,'status':status,'correct':v==int(r['answer']),'generated_tokens':len(g),'answer':txt})
        return out


class Surface:
    """One GPU owner. Original streamed VJP/JVP implementation, combined coordinates.
    Avoid unnecessary backward calls on blocks with exactly zero cotangent.
    """
    def __init__(self,model,blocks,device):
        import torch
        from . import nanojev_gamer_v1_live_inverse_rewrite_0129 as L
        self.torch=torch;self.L=L;self.model=model;self.device=device;self.op=L.Operator(model,blocks);self.ps=self.op.ps;self.stats={'jvp':0,'vjp':0,'values':0,'backward_blocks':0,'forward_blocks':0,'product_seconds':0.,'vjp_seconds':0.}
        with torch.no_grad():self.sizes=[int(b(model).numel()) for b in blocks]
    def sync(self):self.L.sync(self.device)
    def values(self):
        self.stats['values']+=1;return self.op.values().detach().cpu().double().numpy()
    def jt(self,u):
        t=self.torch;self.stats['vjp']+=1;start=time.perf_counter();q=t.as_tensor(u,device=self.device,dtype=t.float32);self.model.zero_grad(set_to_none=True);off=0
        try:
            for b,n in zip(self.op.blocks,self.sizes):
                w=q[off:off+n];off+=n
                if not bool(w.count_nonzero()):continue
                y=b(self.model);(y*w).sum().backward();self.stats['backward_blocks']+=1
            N.require(off==len(u),'COTANGENT_SHAPE')
            g=tuple(p.grad.detach() if p.grad is not None else t.zeros_like(p) for p in self.ps)
            self.sync();return g
        finally:self.model.zero_grad(set_to_none=True);self.stats['vjp_seconds']+=time.perf_counter()-start
    def product(self,u):
        start=time.perf_counter();g=self.jt(u)
        try:
            self.stats['jvp']+=1;before=self.op.calls['forward_blocks'];y=self.op.j(g).detach().cpu().double().numpy();self.stats['forward_blocks']+=self.op.calls['forward_blocks']-before;self.sync();N.require(np.isfinite(y).all(),'NONFINITE_PRODUCT');return y
        finally:del g;self.stats['product_seconds']+=time.perf_counter()-start
    def direction(self,u):
        g=self.jt(u);n=self.L.vnorm(g);N.require(math.isfinite(n),'NONFINITE_DIRECTION');return g,n


def guard(base,after,kl_ceiling):
    lost=[k for k,x in base.items() if x['choice_correct'] and not after[k]['choice_correct']]
    free_lost=[k for k,x in base.items() if x.get('free_correct') and not after[k].get('free_correct')]
    p=[x.get('kl',0.) for x in after.values() if x['kind']=='preserve'];mean=float(np.mean(p)) if p else None
    return {'passed':not lost and not free_lost and mean is not None and mean<=kl_ceiling,'lost_choice_ids':lost,'lost_free_ids':free_lost,'preservation_mean_kl':mean,'preservation_max_kl':max(p) if p else None}


def reduced_candidate(U,Y,r,radius,mask=None):
    if mask is None: return N.solve(U,Y,r,radius)
    # Historical reproduction: whiten in old coordinates only, even though Y also
    # contains fresh response rows. All U vectors used here have zero fresh support.
    return N.solve(U,Y,r,radius,mask)


def probe_surface(a,s,r,labels,version,output,old_count=0,executor=None):
    """Four residual-Krylov columns plus real stochastic probes and a held probe.
    Adaptive stopping only after the four specified selection rules have been exercised.
    """
    n=len(r);U=np.empty((n,0));Y=np.empty((n,0));rng=np.random.default_rng(a.seed+int(version[:8],16));info=[];pending=[];serial_receipts=[];worker_errors=[];start=time.perf_counter();serial_time=0.;groups=list(dict.fromkeys(labels));labs=np.asarray(labels)
    old_mask=np.arange(n)<old_count if old_count else np.ones(n,bool);q0=r*old_mask;N.require(N.norm(q0)>0,'ZERO_RESIDUAL')
    reused=0
    if Path(output).exists():
        saved=N.read(output);N.require(saved['state']==version and saved['data_sha256']==N.digest([saved['U'],saved['Y'],saved['columns']]),'PARENT_PRODUCT_JOURNAL_DRIFT')
        U=np.array(saved['U'],float);Y=np.array(saved['Y'],float);info=saved['columns'];reused=U.shape[1]
        N.require(U.shape==Y.shape and U.shape[0]==n and reused==len(info) and reused<=min(a.max_probes,n) and np.isfinite(U).all() and np.isfinite(Y).all(),'PARENT_PRODUCT_JOURNAL_SHAPE')
        if saved['complete']:
            return U,Y,{'columns':info,'streaming':{**saved['streaming'],'product_cache_reused':True,'new_products':0}}
        if executor is not None:
            # Historical worker timings are not recreated as actual overlap evidence.
            for j in range(1,reused+1):pending.append((j,time.perf_counter(),executor.submit(N.streamed_analysis,version,j,U[:,:j].copy(),Y[:,:j].copy())))
    q=q0/N.norm(q0); methods=['krylov']*4+['random_groups','stratified_groups','coupling_diverse','uncertainty_priority','held_random']
    for i in range(reused,min(a.max_probes,n)):
        rng=np.random.default_rng(a.seed+int(version[:8],16)+i*104729)
        method=methods[i] if i<len(methods) else 'adaptive_random';
        if i==0:q=q0/N.norm(q0)
        elif i<4:
            q=N.orthogonal(Y[:,-1]*old_mask,U)
        else:
            # The candidate probe uses only existing data and fitting labels, never test answers.
            if method in ('random_groups','stratified_groups','coupling_diverse','uncertainty_priority'):
                pool=[]
                for g in groups:
                    idx=np.flatnonzero(labs==g);v=np.zeros(n);v[idx]=r[idx];
                    if N.norm(v)<1e-12:v[idx]=1.
                    v/=N.norm(v);coverage=N.norm(U.T@v);pool.append((g,v,coverage,N.norm(r[idx])))
                if method=='random_groups': chosen=[pool[j] for j in rng.choice(len(pool),size=max(1,len(pool)//3),replace=False)]
                elif method=='stratified_groups':
                    chosen=[]
                    for f in sorted(set(g[0].split(':')[0] for g in pool)):
                        pp=[x for x in pool if x[0].split(':')[0]==f];chosen.append(pp[int(rng.integers(len(pp)))])
                elif method=='coupling_diverse':chosen=sorted(pool,key=lambda g:g[2])[:max(1,len(pool)//3)]
                else:chosen=sorted(pool,key=lambda g:g[3]*(1-min(g[2],1.)),reverse=True)[:max(1,len(pool)//3)]
                q=N.orthogonal(sum((rng.choice((-1.,1.))*v for _,v,_,_ in chosen),np.zeros(n)),U)
            else:q=N.orthogonal(rng.choice((-1.,1.),size=n),U)
        if q is None:
            if i<4 and old_count: # preserve historical Krylov contract; breakdown isn't a fake rank four
                q=N.orthogonal(rng.standard_normal(n)*old_mask,U)
            if q is None:q=N.orthogonal(rng.standard_normal(n),U)
        if q is None:break
        predicted=None
        if U.shape[1]:
            try:_,A,_=N.basis(U,Y);predicted=A@(A.T@q)
            except ValueError:pass
        y=s.product(q);err=N.rel(predicted,y) if predicted is not None else None
        U=np.column_stack((U,q));Y=np.column_stack((Y,y));rec={'column':i+1,'method':method,'prior_prediction_error':err,'response_norm':N.norm(y),'state':version,'elapsed_seconds':time.perf_counter()-start};info.append(rec)
        N.atomic(output,{'state':version,'columns':info,'U':U.tolist(),'Y':Y.tolist(),'data_sha256':N.digest([U.tolist(),Y.tolist(),info]),'complete':False})
        emit('PRODUCT',rec)
        if executor is not None:
            # Copies serialize only completed columns. No access to changing GPU memory.
            pending.append((i+1,time.perf_counter(),executor.submit(N.streamed_analysis,version,i+1,U.copy(),Y.copy())))
        if i+1>=9 and err is not None and err<=a.probe_tolerance:break
    elapsed=time.perf_counter()-start;drain=time.perf_counter();worker=[]
    for seq,issued,f in pending:
        try:
            rec=f.result();N.require(rec['sequence']==seq and rec['state']==version and rec['column_sha256']==N.digest([U[:,:seq].tolist(),Y[:,:seq].tolist()]),'STALE_OR_PARTIAL_WORKER_RESULT');worker.append({**rec,'observed_wait_seconds':time.perf_counter()-issued})
        except Exception as e:worker_errors.append({'sequence':seq,'error':str(e)})
    drain=time.perf_counter()-drain
    for i in range(1,U.shape[1]+1):
        t=time.perf_counter()
        try:serial_receipts.append(N.streamed_analysis(version,i,U[:,:i],Y[:,:i]))
        except ValueError as e:serial_receipts.append({'sequence':i,'error':str(e)})
        serial_time+=time.perf_counter()-t
    # Compare numerical equivalence, not seconds fields. The reference is the identical sequence.
    equivalent=bool(worker) and not worker_errors and len(worker)==len(serial_receipts) and all(x['column_sha256']==z.get('column_sha256') and x['geometry']['rank']==z.get('geometry',{}).get('rank') and np.allclose(x['geometry']['eigenvalues'],z['geometry']['eigenvalues'],rtol=1e-9,atol=1e-12) for x,z in zip(worker,serial_receipts))
    streaming={'worker_receipts':worker,'errors':worker_errors,'serial_analysis_seconds':serial_time,'async_drain_seconds':drain,'derivative_loop_seconds':elapsed,'equivalent':equivalent,'reused_products':reused,'new_products':U.shape[1]-reused,'scope':'actual separate CPU consumer overlaps GPU product loop; speedup must include IPC and total runtime, not assumed; cached columns are not new overlap evidence'}
    N.atomic(output,{'state':version,'columns':info,'U':U.tolist(),'Y':Y.tolist(),'data_sha256':N.digest([U.tolist(),Y.tolist(),info]),'complete':True,'streaming':streaming})
    return U,Y,{'columns':info,'streaming':streaming}


def head_diagnostic(rows,h0,h1,seed):
    rng=np.random.default_rng(seed); mathrows=[r for r in rows if r['kind']=='math'];keys=[r['id'] for r in mathrows];X=np.array([h0[k] for k in keys]);D=np.array([h1[k] for k in keys])-X;y=np.array([int(r['answer']) for r in mathrows]);split=np.array([r['split'] for r in mathrows]);
    controls={'backbone':X,'surface_augmented':np.column_stack((X,D)),'dimension_matched_noise':np.column_stack((X,rng.standard_normal(D.shape))),'within_split_permuted_surface':np.column_stack((X,D.copy()))}
    Z=controls['within_split_permuted_surface'];
    for v in ('fit','dev','test'):
        idx=np.flatnonzero(split==v);Z[idx,X.shape[1]:]=D[rng.permutation(idx)]
    out={};
    for name,m in controls.items():out[name]=N.ridge_head(m[split=='fit'],y[split=='fit'],m[split=='dev'],y[split=='dev'],m[split=='test'],y[split=='test'])
    return {'status':'MEASURED_NEW_NUMERICAL_HEAD_PROBE','metrics':out,'test_ids':[r['id'] for r in mathrows if r['split']=='test'],'scope':'question-only backbone and directional finite response from fixed fit-trained perturbation; independent readout, not deployed final head; costs two forwards; no oracle answers/options in features'}


def thinking_diagnostic(before,after,generations):
    B={(x['id'],x['mode']):x for x in before};A={(x['id'],x['mode']):x for x in after};N.require(set(B)==set(A),'THINKING_PAIR_DRIFT');ids=sorted(set(x[0] for x in B));response={};summary={}
    for m in ('empty','ordered','shuffled'):
        a=np.array([A[(i,m)]['feature'] for i in ids]);b=np.array([B[(i,m)]['feature'] for i in ids]);d=a-b;response[m]=d;v=[g for g in generations if g['mode']==m];summary[m]={'directional_response_norm':N.norm(d),'finite_response_gram':(d@d.T).tolist(),'correct':sum(g['correct'] for g in v),'count':len(v)}
    for m in ('ordered','shuffled'):
        summary[m]['response_cosine_vs_empty']=float(np.vdot(response[m],response['empty'])/max(N.norm(response[m])*N.norm(response['empty']),1e-30));summary[m]['gram_relative_change_vs_empty']=N.rel(response[m]@response[m].T,response['empty']@response['empty'].T)
    return {'status':'MEASURED_SUBSTRATE_DIRECTIONAL_RESPONSE','ids':ids,'metrics':summary,'generations':generations,'scope':'same checkpoint, same fit-trained perturbation and question, historical AI14 token body fixed; finite directional response only, not full Jacobian equality'}


def fit_historical_observer(hist, model, tok, a):
    """Historical fit-only baseline: canonical choice, full-vocabulary KL, exact free.
    This is NOT a replacement for the original G1/marked/full acceptance guard.
    """
    if hist is None:return None,None
    R=hist['R'];import torch
    cases=[]
    for kind,items in [('math',hist['train']),('preserve',hist['pres'])]:
        for i,item in enumerate(items):cases.append((f'old-{kind}-{i}',kind,item))
    @torch.no_grad()
    def observe(ref=None, gen=None):
        ans={};dist={}
        for key,kind,item in cases:
            logits=[R.logits(model,x,a.device) for x in item['ids']];lp=[z.log_softmax(-1).cpu() for z in logits];sign=1 if R.target(item['r'],item['g'])==0 else -1
            m=float(R.canonical(logits,hist['model_labels']))*sign
            q={'kind':kind,'margin':m,'choice_correct':m>0,'family':'historical_fit'}
            if ref is not None:q['kl']=max(0.,sum(float((z.exp()*(z-v)).sum()) for z,v in zip(ref[key],lp))/2)
            if kind=='math' and (gen is True or isinstance(gen,set) and key in gen):
                g=R.C.generate(model,tok,R.free_prompt(item['r']),a.device,None,a.generation_budget);q['free_text']=g['text'];q['free_correct']=R.exact_generated(g['text'],item['g']['answer'])
            ans[key]=q;dist[key]=lp
        return ans,dist
    return observe,cases


def gains(before,after):
    out={}
    for kind in ('math','preserve'):
        ids=[k for k in before if before[k]['kind']==kind]
        out[kind]={'n':len(ids)}
        for metric in ('choice_correct','free_correct'):
            out[kind][metric]={'before':sum(bool(before[k].get(metric)) for k in ids),'after':sum(bool(after[k].get(metric)) for k in ids),'gained':[k for k in ids if after[k].get(metric) and not before[k].get(metric)],'lost':[k for k in ids if before[k].get(metric) and not after[k].get(metric)]}
        kl=[after[k]['kl'] for k in ids if 'kl' in after[k]];out[kind]['mean_kl']=float(np.mean(kl)) if kl else None;out[kind]['max_kl']=max(kl) if kl else None
    return out


def compare_coupling(U,Y,Z,labels):
    a=N.response_features(U,Y,labels);b=N.response_features(U,Z,labels);x=np.asarray(a['projected_gram']);y=np.asarray(b['projected_gram']);xc=np.asarray(a['projected_cosine']);yc=np.asarray(b['projected_cosine'])
    return {'status':'MEASURED_SAME_PROBES_AT_TWO_STATES','before':a,'after':b,'response_relative_change':N.rel(Z,Y),'gram_relative_change':N.rel(y,x),'cosine_relative_change':N.rel(yc,xc),'scope':'same cotangent directions, approximated case-level Gram; not intrinsic global rank'}


def load_thinking(a,root):
    try:
        from . import nanojev_thinking_campaign as A
        path=Path(a.thinking_report) if a.thinking_report else Path(root).parent/'nanojev_thinking_substrate_bakeoff'/A.SOURCE_RUN/'report.json'
        if path.is_file():
            r,inv=A.load_reference(path);return inv,{'status':'AI14B_VERIFIED','source_sha256':N.sha(path),'source_run':r['run_id']}
        return None,{'status':'BLOCKED_AI14B_REPORT_MISSING','path':str(path)}
    except Exception as e:return None,{'status':'BLOCKED_AI14B_REFERENCE','reason':str(e)}


def parent_campaign(a,model,tok,rows,report,parent,info,hist,thinking,folder,executor):
    """Each lane forks the SAME in-memory parent or the SAME first endpoint.
    Selection and all adaptive retries precede access to new test outcomes.
    """
    import torch
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);started=time.perf_counter();ps=tuple(model.parameters());parent_snap=load_parent(model,info);result={'parent':parent,'parent_state_sha256':info['expected_state_sha256'],'checkpoint_sha256':info['expected_sha256'],'stages':{},'production_modified':False,'confirmation_accessed':False};stages=result['stages']; F=Fresh(a,model,tok,rows);fitdev=[r for r in rows if r['split']!='test'];test=[r for r in rows if r['split']=='test'];pdata=report['parents'][parent];natural=pdata['arms']['natural'];version=info['expected_state_sha256']
    def stage(name,value):
        stages[name]=N.native(value);N.atomic(folder/'partial.json',result);emit('STAGE',{'parent':parent,'stage':name,'status':value.get('status','MEASURED')})
    def stage_block(name,reason):stage(name,{'status':'BLOCKED','reason':str(reason)})
    try:
        use_hist=hist
        if hist is not None:
            old_base=hist['op'].values().detach().cpu().double().numpy();replay_error=abs(N.norm(hist['target']-old_base)-natural['steps'][0]['common_before']);hist_ok=math.isclose(N.norm(hist['target']-old_base),natural['steps'][0]['common_before'],rel_tol=2e-5,abs_tol=2e-6)
            result['historical_coordinate_replay']={**hist['metadata'],'parent_residual':N.norm(hist['target']-old_base),'historical_residual':natural['steps'][0]['common_before'],'absolute_error':replay_error,'matched':hist_ok}
            if not hist_ok:use_hist=None
        if a.require_historical:N.require(use_hist is not None,'HISTORICAL_COORDINATES_REQUIRED_BUT_UNAVAILABLE')
        result['surface_scope']='HISTORICAL_COORDINATES_PLUS_NEW_FIT_CASES' if use_hist is not None else 'NEW_FIT_CASE_SURFACE_NOT_HISTORICAL_REPLAY'
        fresh_target=F.target();oldn=len(use_hist['target']) if use_hist else 0;target=np.concatenate((use_hist['target'],fresh_target)) if use_hist else fresh_target
        labels=(use_hist['labels'] if use_hist else [])+F.coordinate_labels;families=(use_hist['families'] if use_hist else [])+F.families;S=Surface(model,(use_hist['op'].blocks if use_hist else [])+F.fit_blocks,a.device);f0=S.values();r0=target-f0;N.require(len(f0)==len(labels)==len(target),'SURFACE_COORDINATE_MISMATCH');primary=np.arange(len(r0))<oldn if oldn else np.ones(len(r0),bool);mathmask=np.array([k.endswith('math') for k in families]);presmask=~mathmask
        baseline,ref=F.observe(fitdev,generate=True);free_ids={k for k,x in baseline.items() if x.get('free_correct')};oldobs,oldcases=fit_historical_observer(use_hist,model,tok,a);oldbase,oldref=oldobs(gen=True) if oldobs is not None else ({},{});oldfree={k for k,x in oldbase.items() if x.get('free_correct')}
        def assess():
            b,_=F.observe(fitdev,ref,generate=free_ids);g=guard(baseline,b,a.max_kl)
            if oldobs is not None:
                h,_=oldobs(oldref,gen=oldfree);gg=guard(oldbase,h,a.max_kl);g={'passed':g['passed'] and gg['passed'],'fresh_fit_dev':g,'historical_fit':gg}
            return g
        rng=np.random.default_rng(a.seed);projection=rng.choice((-1.,1.),size=(model.config.hidden_size,a.head_width))/math.sqrt(a.head_width);h0=F.features(projection)
        inv,thinkmeta=thinking;think0=None
        if inv is not None:
            try:think0=F.thinking(inv,projection)
            except Exception as e:thinkmeta={**thinkmeta,'status':'BLOCKED_THINKING_PREFIX','reason':str(e)}
        # Common derivative columns are measured once, journaled and consumed by all diagnostics.
        U,Y,probes=probe_surface(a,S,r0,labels,version,folder/'parent-products.json',oldn,executor);N.require(U.shape[1]>=1,'NO_SURFACE_PRODUCTS')
        stage('B',{'status':'MEASURED_PROJECTED_SAMPLE_COUPLING','coupling':N.response_features(U,Y,labels),'probe_count':U.shape[1],'coordinate_labels':labels,'coordinate_families':families,'scope':result['surface_scope']})
        stage('I',{'status':'MEASURED_STREAMING' if probes['streaming']['equivalent'] else 'INCONCLUSIVE_STREAMING','streaming':probes['streaming'],'stale_read_control':'no weight writes while derivative readers run; state hash and complete-column digest enforced','timing_scope':'actual consumer overlap; compare serial CPU analysis cost; no unsupported GPU concurrency speedup claim'})
        first_k=min(4,U.shape[1]);u0,pr0,geo=N.solve(U[:,:first_k],Y[:,:first_k],r0,a.radius,primary);g0,gn=S.direction(u0);N.require(gn>0,'ZERO_FIRST_DIRECTION')
        # Use actual source schedule, or a declared fit-only first step on the new surface.
        first_sizes={k:pdata['arms'][k]['planned_l2'][0] for k in N.ARMS} if oldn else {'natural':min(a.radius,gn),'suppressed':min(a.radius,gn)*.5,'amplified':min(a.radius,gn)*1.25,'equal':min(a.radius,gn)*.75,'reversed':min(a.radius,gn)*.25}
        first_replay=[];first_t0=time.perf_counter()
        for name,size in first_sizes.items():
            alpha=size/gn;move(ps,parent_snap,g0,alpha);fv=S.values();an=actual_norm(ps,parent_snap);pred=N.norm((r0-alpha*pr0)[primary]);observed=N.norm((target-fv)[primary]);old=pdata['arms'][name]['steps'][0]
            first_replay.append({'arm':name,'planned_l2':size,'actual_l2':an,'alpha':alpha,'predicted_residual':pred,'observed_residual':observed,'historical_residual':old['common_after'] if oldn else None,'historical_match':bool(oldn and math.isclose(observed,old['common_after'],rel_tol=2e-5,abs_tol=2e-6) and math.isclose(an,old['actual_l2'],rel_tol=.02,abs_tol=1e-7))})
        stage('A',{'status':'MEASURED_REUSED_FIRST_DIRECTION','historical_all_arms_replayed':bool(oldn and all(x['historical_match'] for x in first_replay)),'historical_coordinates_matched':bool(oldn),'basis':geo,'one_first_direction_five_scales':first_replay,'seconds_for_five_scaled_readouts':time.perf_counter()-first_t0,'potential_historical_saved_pairs':20 if oldn else None,'scope':'one common actual derivative direction reused across scales; repeated cold solve not timed; no claim of exact historical endpoint if residual replay differs'})
        # Symmetric finite-difference probe of the SAME direction.
        half=.5*first_sizes['natural']/gn;move(ps,parent_snap,g0,half);plus=S.values();move(ps,parent_snap,g0,-half);minus=S.values();curv=plus-2*f0+minus
        stage('C',{'status':'MEASURED_LOCAL_DIMENSION_AND_CURVATURE','geometry':N.basis(U,Y)[2],'krylov_geometry':geo,'column_receipts':probes['columns'],'held_probe_errors':[x for x in probes['columns'] if x['method'] in ('held_random','adaptive_random')],'finite_difference':{'requested_radius':half*gn,'first_order_relative_error':N.rel((plus-minus)/(2*half),pr0),'symmetric_second_difference_norm':N.norm(curv),'second_to_first_difference_ratio':N.norm(curv)/max(N.norm(plus-minus),1e-30),'directional_second_derivative_norm_per_weight_squared':N.norm(curv)/max((half*gn)**2,1e-30)},'scope':'observed spectrum and directional curvature; rank is bounded by measured probe count, not intrinsic math dimension'})
        # Select a guarded first endpoint solely on fit/development. Retain one fixed first perturbation for inference probes.
        accepted=False;first_trials=[];natural_alpha=first_sizes['natural']/gn;alpha0=natural_alpha
        for factor in (1.,.5,.25):
            alpha0=natural_alpha*factor;move(ps,parent_snap,g0,alpha0);f1=S.values();gr=assess();gain=N.norm(r0[primary])-N.norm((target-f1)[primary]);first_trials.append({'factor':factor,'gain':gain,'guard':gr,'actual_norm':actual_norm(ps,parent_snap)})
            if gain>1e-9 and gr['passed']:accepted=True;break
        if not accepted:
            # Still investigate the predeclared scratch natural movement. It is NOT an accepted training update.
            alpha0=natural_alpha;move(ps,parent_snap,g0,alpha0);f1=S.values()
        f1=S.values();l2first=actual_norm(ps,parent_snap);firstsnap=snapshot(ps);first_hash=state_hash(ps);h1=F.features(projection);think1=None
        if think0 is not None:
            try:think1=F.thinking(inv,projection)
            except Exception as e:thinkmeta={**thinkmeta,'status':'BLOCKED_THINKING_RESPONSE','reason':str(e)}
        del g0;release(a.device);result['first_endpoint']={'sha256':first_hash,'alpha':alpha0,'actual_l2':l2first,'qualified':accepted,'trials':first_trials,'functional_delta':(f1-f0).tolist()};N.atomic(folder/'partial.json',result)
        # Actual stochastic column lanes (same parent, same objective/radius).
        restore(ps,parent_snap);stoch=[]
        def try_direction(snap,before,u,pred,tag,scale=1.,do_guard=True):
            restore(ps,snap);start=time.perf_counter();before_stats=dict(S.stats);g,n=S.direction(u)
            try:
                if n<=1e-30:return {'lane':tag,'status':'ZERO_DIRECTION','gain':0.,'guard':{'passed':False},'u':u.tolist(),'scale':0.}
                alpha=float(scale)*min(1.,a.radius/max(abs(scale)*n,1e-30));move(ps,snap,g,alpha);after=S.values();d=after-before;rr=target-before;new=target-after
                gpass=assess() if do_guard else {'passed':False,'status':'NOT_REQUESTED'};an=actual_norm(ps,snap);rec={'lane':tag,'status':'MEASURED','u':u.tolist(),'scale':alpha,'requested_factor':scale,'actual_l2':an,'primary_gain':N.norm(rr[primary])-N.norm(new[primary]),'gain':N.norm(rr)-N.norm(new),'math_gain':N.norm(rr[mathmask])-N.norm(new[mathmask]),'preservation_residual_change':N.norm(new[presmask])-N.norm(rr[presmask]),'predicted_gain':N.norm(rr[primary])-N.norm((rr-alpha*pred)[primary]),'prediction_error_relative':N.rel(alpha*pred,d),'prediction_error_l2':N.norm(d-alpha*pred),'functional_delta':d.tolist(),'guard':gpass,'vjp':S.stats['vjp']-before_stats['vjp'],'jvp':S.stats['jvp']-before_stats['jvp'],'seconds':time.perf_counter()-start,'endpoint_state_sha256':state_hash(ps)}
                return rec
            finally:del g;restore(ps,snap);release(a.device)
        for i,rec in enumerate(probes['columns']):
            if rec['method'] not in ('random_groups','stratified_groups','coupling_diverse','uncertainty_priority'):continue
            cols=list(range(first_k))+[i];u,p,_=N.solve(U[:,cols],Y[:,cols],r0,a.radius);stoch.append(try_direction(parent_snap,f0,u,p,rec['method']))
        u,p,_=N.solve(U[:,:first_k],Y[:,:first_k],r0,a.radius);stoch.insert(0,try_direction(parent_snap,f0,u,p,'deterministic_krylov'))
        stage('E',{'status':'MEASURED_STOCHASTIC_BAKEOFF','live_equal_rank_columns_after_shared_basis':stoch,'row_subsampling':N.subset_bakeoff(U,Y,r0,labels,a.seed,a.radius),'held_derivative_probe_bakeoff':N.sketch_bakeoff(U,Y,r0,labels,a.seed),'scope':'actual stochastic probes + actual trial movements, shared derivatives; reduced-algebra row validation is transductive, not independent math generalization; stochastic lanes add one probe beyond deterministic baseline'})
        restore(ps,firstsnap);N.require(state_hash(ps)==first_hash,'FIRST_STATE_RESTORE_DRIFT');r1=target-f1
        # Re-measure identical directions at the moved state. Fresh second solve is a
        # measured projected reference, not assumed exact global inverse.
        m=min(a.transport_probes,U.shape[1]);U2=U[:,:m];Y0=Y[:,:m];transport_path=folder/'transport-products.json';columns=[];transport_start=time.perf_counter()
        if transport_path.exists():
            c=N.read(transport_path);N.require(c['state']==first_hash and c['U_sha256']==N.digest(U2.tolist()) and c['columns_sha256']==N.digest(c['columns']),'TRANSPORT_JOURNAL_DRIFT');columns=[np.asarray(v,float) for v in c['columns']];N.require(len(columns)<=m and all(v.shape==r1.shape and np.isfinite(v).all() for v in columns),'TRANSPORT_JOURNAL_SHAPE')
        reused=len(columns)
        for j in range(reused,m):
            y=S.product(U2[:,j]);columns.append(y);serialized=[v.tolist() for v in columns];N.atomic(transport_path,{'state':first_hash,'U_sha256':N.digest(U2.tolist()),'columns':serialized,'columns_sha256':N.digest(serialized)});emit('TRANSPORT',{'parent':parent,'probe':j+1,'count':m,'seconds':time.perf_counter()-transport_start})
        Y1=np.column_stack(columns);stage('D',{**compare_coupling(U2,Y0,Y1,labels),'fresh_pairs':m-reused,'reused_pairs':reused,'seconds':time.perf_counter()-transport_start})
        # Stale prediction, secant-transport prediction, and refreshed reference.
        Yadapt_full=N.secant_response(Y,U,u0*alpha0,f1-f0);Yadapt=Yadapt_full[:,:m];transport={'stale_relative_error':N.rel(Y0,Y1),'secant_relative_error':N.rel(Yadapt,Y1),'held_columns':[{'column':j,'stale_relative_error':N.rel(Y0[:,j],Y1[:,j]),'secant_relative_error':N.rel(Yadapt[:,j],Y1[:,j])} for j in range(m)]};corrections={}
        for lane,yy in [('stale',Y0),('secant',Yadapt),('fresh',Y1)]:
            try:u,p,_=N.solve(U2,yy,r1,a.radius,primary);corrections[lane]=try_direction(firstsnap,f1,u,p,lane)
            except ValueError as e:corrections[lane]={'status':'INCONCLUSIVE_NUMERICAL_MODEL','reason':str(e),'guard':{'passed':False}}
        stage('F',{'status':'MEASURED_CORRECTIVE_PREDICTION','transport':transport,'lanes':corrections,'additional_products_required_for_stale_and_secant':0,'fresh_reference_products':m,'scope':'shared parent geometry; new VJP still required to instantiate weights; no prediction uses held-out test labels'})
        # Amplitude/damping/reversal controls at FIXED first state. Reuse one VJP for all factors.
        restore(ps,firstsnap);uf,pf,_=N.solve(U2,Y1,r1,a.radius,primary);gf,nf=S.direction(uf);amp=[]
        try:
            for factor in (-1.,0.,.25,.5,1.,2.,4.):
                scale=factor*min(1.,a.radius/max(abs(factor)*nf,1e-30));move(ps,firstsnap,gf,scale);z=S.values();d=z-f1;gr=assess();an=actual_norm(ps,firstsnap);amp.append({'factor':factor,'actual_l2':an,'effective_scale':scale,'signed_amplitude':(l2first-an)/max(l2first+an,1e-30),'gain':N.norm(r1[primary])-N.norm((target-z)[primary]),'predicted_gain':N.norm(r1[primary])-N.norm((r1-scale*pf)[primary]),'functional_cosine':float(np.vdot(f1-f0,d)/max(N.norm(f1-f0)*N.norm(d),1e-30)),'guard':gr})
        finally:del gf;restore(ps,firstsnap);release(a.device)
        stage('G',{'status':'MEASURED_FIXED_FIRST_AMPLITUDE_CONTROL','amplitude_sweep':amp,'second_direction_vjp_count':1,'scope':'fixed first endpoint; second magnitude and sign vary under a radius cap; total path is not matched (0141 supplies matched-path control); timing/staleness separately tested in F/I'})
        # Self-correct with observed proposal response, including rejected proposal data.
        adaptive={'initial_transport':transport,'updates':[]};base_adapt=Yadapt_full.copy();latest=corrections.get('secant',{});chosen=None
        if latest.get('status')=='MEASURED':
            for iteration in range(2):
                applied=np.asarray(latest['u'])*latest['scale'];obs=np.asarray(latest['functional_delta']);base_adapt=N.secant_response(base_adapt,U,applied,obs);u,p,_=N.solve(U2,base_adapt[:,:m],r1,a.radius,primary);new=try_direction(firstsnap,f1,u,p,'online_feedback_'+str(iteration+1));adaptive['updates'].append({'training_on':latest['lane'],'previous_prediction_error':latest.get('prediction_error_relative'),'new':new});latest=new
                if new.get('status')!='MEASURED':break
                if new.get('status')=='MEASURED' and new['guard']['passed'] and new['primary_gain']>0:chosen=new
        # One further state transition with transported feedback, not merely same-state replay.
        if chosen is None and corrections.get('secant',{}).get('guard',{}).get('passed') and corrections['secant'].get('primary_gain',0)>0:chosen=corrections['secant']
        if chosen is not None:
            restore(ps,firstsnap);g,_=S.direction(np.asarray(chosen['u']));move(ps,firstsnap,g,chosen['scale']);del g;N.require(state_hash(ps)==chosen['endpoint_state_sha256'],'ADAPTIVE_ENDPOINT_REPLAY_DRIFT');f2=S.values();ss2=snapshot(ps);current=target-f2
            try:
                upd=N.secant_response(base_adapt,U,np.asarray(chosen['u'])*chosen['scale'],f2-f1);u,p,_=N.solve(U2,upd[:,:m],current,a.radius,primary);third=try_direction(ss2,f2,u,p,'feedback_next_state');adaptive['next_state']=third
            finally:del ss2;restore(ps,firstsnap);release(a.device)
        else:adaptive['next_state']={'status':'NO_GUARDED_PRODUCTIVE_SECOND_MOVEMENT'}
        stage('H',{'status':'MEASURED_ONLINE_SECANT_UPDATER','controller':adaptive,'scope':'low-rank secant controller, actual measured error fed back; no new derivative products for updates, but actual VJP/guard cost is recorded; no neural-controller superiority claim'})
        # Same measured reference, math-only vs joint objective, explicit preservation gate.
        objective={}
        for lane,mask in [('math_only',mathmask),('joint_math_memory',np.ones(len(r1),bool)),('preservation_only',presmask)]:
            if not bool(mask.any()):continue
            u,p,_=N.solve(U2,Y1,r1,a.radius,mask);objective[lane]=try_direction(firstsnap,f1,u,p,lane)
        # Freeze choices before any independent test observations. All lanes were predeclared.
        fixed={'stale':corrections.get('stale'), 'secant':corrections.get('secant'),'fresh':corrections.get('fresh'),'math_only':objective.get('math_only'),'joint_math_memory':objective.get('joint_math_memory')}
        if chosen is not None:fixed['online_feedback']=chosen
        selected={k:v for k,v in fixed.items() if v and v.get('status')=='MEASURED' and v.get('guard',{}).get('passed') and accepted and (v.get('math_gain',0)>0 if k=='math_only' else v.get('gain',0)>0 if k=='joint_math_memory' else v.get('primary_gain',0)>0)};sealed={'parent':version,'first':first_hash,'first_qualified':accepted,'fixed_endpoints':{k:{'u':v['u'],'scale':v['scale'],'sha256':v['endpoint_state_sha256']} for k,v in selected.items()},'policy':'fit/development residual and guard only; held-out evaluations cannot select a controller or alter weights'};N.atomic(folder/'endpoint-lock.json',sealed)
        # Independent test evaluation of frozen candidate endpoints, no feedback into fitting.
        restore(ps,parent_snap);tb,tr=F.observe(test,generate=True);restore(ps,firstsnap);tf,_=F.observe(test,tr,generate=True);held={'parent':tb,'first':tf,'first_changes':gains(tb,tf),'lanes':{}}
        for name,v in selected.items():
            restore(ps,firstsnap);g,_=S.direction(np.asarray(v['u']));move(ps,firstsnap,g,v['scale']);del g;N.require(state_hash(ps)==v['endpoint_state_sha256'],'INDEPENDENT_ENDPOINT_REPLAY_DRIFT');ta,_=F.observe(test,tr,generate=True);held['lanes'][name]={'changes_vs_parent':gains(tb,ta),'changes_vs_first':gains(tf,ta),'rows':ta}
        stage('L',{'status':'MEASURED_MATH_MEMORY_AND_INDEPENDENT_GENERALIZATION','fit_objectives':objective,'endpoint_lock_sha256':N.sha(folder/'endpoint-lock.json'),'independent':held,'scope':'fresh math cases and semantic relation preservation; exact/free and both-order choice reported separately; NOT general memory certification; original confirmation unopened'})
        stage('J',head_diagnostic(rows,h0,h1,a.seed))
        if think0 is not None and think1 is not None:
            try:
                restore(ps,parent_snap);generations=F.thinking_generate(inv);stage('K',{**thinking_diagnostic(think0,think1,generations),'source':thinkmeta,'tested_at':'parent, plus finite response of first perturbation'})
            except Exception as e:stage_block('K',e)
        else:stage_block('K',thinkmeta)
        result['derivatives_and_cost']=S.stats;result['historical_guard_scope']='parent-relative full-vocabulary KL and fit canonical-choice/free guards plus fresh both-order choice, exact free, fit/dev KL; original graph and full marked-answer acceptance not replayed';result['status']='DIAGNOSTIC_COMPLETE' if all(v.get('status','').startswith('MEASURED') for v in stages.values()) and set(stages)==set(N.STAGES) else 'DIAGNOSTIC_COMPLETE_WITH_INCONCLUSIVE_OR_BLOCKED_STAGES'
    finally:
        restore(ps,parent_snap);result['parent_restored']=state_hash(ps)==version;N.require(result['parent_restored'],'PARENT_RESTORE_FAILED');result['elapsed_seconds']=time.perf_counter()-started;N.atomic(folder/'partial.json',result);release(a.device)
    return N.native(result)
