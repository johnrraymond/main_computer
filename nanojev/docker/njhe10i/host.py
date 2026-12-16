"""NJHE10I: frozen-weight rewriting, staged reconstruction and affine fusion."""
from __future__ import annotations
import argparse, gc, hashlib, importlib.util, json, os, subprocess, sys, time, uuid
from pathlib import Path
for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):os.environ.setdefault(k,'2')
import numpy as np
from rewrite import (ridge,causal,weight_operators,direct_op,corrected_op,apply,run,fuse,artifact,evaluate,packed,correction)
HERE=Path(__file__).resolve().parent; NANO=HERE.parents[1]; ROOT=NANO.parent/'runtime/reports/nanojev-he/NJHE10I'
sys.path.insert(0,str(HERE.parent/'njhe10h'))
spec=importlib.util.spec_from_file_location('njhe10h_host',HERE.parent/'njhe10h'/'host.py');h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
from experiment import deck,save,digest
from survey import schedule
SEEDS=tuple(range(62028700,62028707));TARGETS={2:('contrast',128),10:('contrast',255),15:('mean',128),18:('contrast',64),26:('weighted',128),27:('contrast',255)}
DEPTHS=sorted(TARGETS); FINE=16

def splits(rows):
    return {k:np.array([i for i,r in enumerate(rows) if r['seed'] in ss]) for k,ss in [('probe',SEEDS[:2]),('fit',SEEDS[2:4]),('screen',SEEDS[4:5]),('confirm',SEEDS[5:])]}

def teacher_probe(x,tr,gold,rank):
    x=np.asarray(x,float);mu=x[tr].mean(0);_,s,v=np.linalg.svd(x[tr]-mu,full_matrices=False);k=min(rank,int(np.sum(s>max(s[0]*1e-10,1e-12))))
    if not k: return np.zeros(len(x)),0
    z=(x-mu)@v[:k].T;std=np.maximum(z[tr].std(0),1e-6);z=(z-z[tr].mean(0))/std;w,b=ridge(z[tr],gold[tr],.1);return z@w+b,k

class Live(h.Live):
    def batches(self,rows):
        t=self.t;tok=self.tok;m=self.model
        for i in range(0,len(rows),self.batch):
            texts=[tok.apply_chat_template([{'role':'user','content':r['prompt']}],tokenize=False,add_generation_prompt=True,enable_thinking=False) for r in rows[i:i+self.batch]]
            ids=[tok.encode(s,add_special_tokens=False) for s in texts];lens=[len(z) for z in ids];pad=tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
            data=t.tensor([z+[pad]*(max(lens)-len(z)) for z in ids],device=self.device);mask=t.arange(data.shape[1],device=self.device)[None,:]<t.tensor(lens,device=self.device)[:,None]
            with t.inference_mode():
                yield i,lens,data,mask
    def bases(self,rows,maxrank):
        # One weight-derived basis, one activation-derived basis; calibration only.
        spectral=self.basis()['spectral'][:,:maxrank];samples=[];t=self.t
        for i,lens,data,mask in self.batches(rows[:32]):
            with t.inference_mode():
                o=self.model.model(input_ids=data,attention_mask=mask,use_cache=False,return_dict=True,output_hidden_states=True)
                for l in (0,*DEPTHS):
                    v=o.hidden_states[l].float();m=v[mask];q=m[::max(1,len(m)//128)];q=q/(q.square().mean().sqrt().clamp_min(1e-6));samples.append(q.cpu().numpy())
                del o
        a=np.concatenate(samples).astype(float);a-=a.mean(0);_,v=np.linalg.eigh(a.T@a)
        return {'spectral':spectral,'activation':v[:,-maxrank:][:,::-1].copy()}
    def capture_rewrite(self,rows,bases,fit,only_targets=False):
        t=self.t;m=self.model.model;n=len(rows);L=28;H=self.h
        pooled={l:np.empty((n,H),np.float32) for l in DEPTHS};counts=np.empty((n,FINE),np.float32)
        # Combined projection in a single model forward, then split on CPU.
        names=list(bases);sizes=[bases[k].shape[1] for k in names];U=np.concatenate(list(bases.values()),axis=1) if names else None
        P=t.as_tensor(U,dtype=t.float32,device=self.device) if names else None
        states={k:np.empty((L,n,FINE,sizes[j]),np.float32) for j,k in enumerate(names)}
        refs=np.zeros((L,H),float);post=np.zeros_like(refs);token_count=0;fitset=set(fit.tolist());active=[None];hooks=[]
        def hook(l):
            def capture(mod,args):
                mask=active[0]
                if mask is not None and mask.any():post[l]+=args[0].float()[mask].sum(0).cpu().numpy()
            return capture
        if names:
            for l,layer in enumerate(m.layers):hooks.append(layer.post_attention_layernorm.register_forward_pre_hook(hook(l)))
        start=time.perf_counter()
        try:
            for i,lens,data,mask in self.batches(rows):
                tmask=mask & t.tensor([i+j in fitset for j in range(len(lens))],device=self.device)[:,None];active[0]=tmask if names else None;token_count+=int(tmask.sum().item())
                with t.inference_mode():
                    o=m(input_ids=data,attention_mask=mask,use_cache=False,return_dict=True,output_hidden_states=True)
                    if names:
                        reducer=np.zeros((len(lens),FINE,data.shape[1]),np.float32)
                        for j,num in enumerate(lens):
                            parts=np.array_split(np.arange(num),FINE);counts[i+j]=[len(p) for p in parts]
                            for k,p in enumerate(parts):
                                if len(p):reducer[j,k,p]=1/len(p)
                        reducer=t.as_tensor(reducer,device=self.device)
                    for l in (range(L) if names else DEPTHS):
                        v=o.hidden_states[l].float()
                        if names and tmask.any():refs[l]+=v[tmask].sum(0).cpu().numpy()
                        if l in TARGETS:
                            typ=TARGETS[l][0];out=[]
                            for j,num in enumerate(lens):
                                a=v[j,:num];
                                if typ=='mean':q=a.mean(0)
                                elif typ=='weighted':w=t.arange(1,num+1,device=self.device,dtype=t.float32);q=(a*w[:,None]).sum(0)/w.sum()
                                else:q=a[num//2:].mean(0)-a[:num//2].mean(0)
                                out.append(q)
                            pooled[l][i:i+len(lens)]=t.stack(out).cpu().numpy()
                        if names:
                            q=v@P;z=t.bmm(reducer,q).cpu().numpy();off=0
                            for k,s in zip(names,sizes):states[k][l,i:i+len(lens)]=z[:,:,off:off+s];off+=s
                    del o
                if i==0 or (i+len(lens))%64==0 or i+len(lens)==n:print('NJHE10I CAPTURE',i+len(lens),'/',n,flush=True)
        finally:
            for hook_ in hooks:hook_.remove()
        if names and not token_count:raise ValueError('NO_CALIBRATION_REFERENCE')
        return states,counts,pooled,refs/max(token_count,1),post/max(token_count,1),time.perf_counter()-start
    def operators(self,U,refs,post):
        out=[]
        for l in range(max(DEPTHS)):
            out.append(weight_operators(self.model.model.layers[l],U,refs[l],post[l],self.t,self.device))
        return out

class Fixture:
    h=16;identity={'fixture':True,'not_pretrained':True}
    def bases(self,rows,maxrank):return {'spectral':np.eye(16)[:,:maxrank],'activation':np.linalg.qr(np.random.default_rng(17).normal(size=(16,16)))[0][:,:maxrank]}
    def capture_rewrite(self,rows,bases,fit,only_targets=False):
        rng=np.random.default_rng(112);n=len(rows);g=np.array([r['gold'] for r in rows]);x=rng.normal(size=(n,FINE,16));x[:,:,0]+=g[:,None]*2
        c=causal(FINE,'prefix');A=np.eye(16)*.015;M=np.eye(16)*.005;allstates=[x]
        for l in range(27):allstates.append((allstates[-1]+(c@allstates[-1])@A)@(np.eye(16)+M))
        full=np.stack(allstates);pooled={l:full[l].mean(1) for l in DEPTHS}
        if not bases:pooled={l:rng.normal(size=(n,16)) for l in DEPTHS}
        return {k:(full@U).astype('float32') for k,U in bases.items()},np.ones((n,FINE)),pooled,np.zeros((28,16)),np.zeros((28,16)),0.
    def operators(self,U,refs,post):return [(U.T@(np.eye(16)*.015)@U,U.T@(np.eye(16)*.005)@U) for _ in range(27)]
    def randomize(self,seed):self.identity={'fixture_random':True,'seed':seed}

def coarsen(states,counts,bins):
    if bins==FINE:return states
    l,n,_,r=states.shape;g=FINE//bins;c=counts.reshape(n,bins,g)
    return ((states.reshape(l,n,bins,g,r)*c[None,:,:,:,None]).sum(3)/np.maximum(c.sum(2)[None,:,:,None],1)).astype('float32')

def endpoints(stride):
    # Respect each target checkpoint while fusing intermediate groups.
    out=[];start=0
    for end in DEPTHS:
        while start<end:
            nxt=min(start+stride,end);out.append((start,nxt));start=nxt
    return out

def metrics(y,rows):return h.quality(y,rows)
def pair_acc(q):return q['swap_corrected']['pair_accuracy']
def paired_agreement(y,t,rows):return float(np.mean(np.sign(h.antisym(y,rows))==np.sign(h.antisym(t,rows))))
def match(y,t,rows):return dict(teacher_agreement=float(np.mean(np.sign(y)==np.sign(t))),paired_teacher_agreement=paired_agreement(y,t,rows),teacher_mae=float(np.mean(abs(y-t))))
def artifact_hash(p):return h.sha_arrays(*(p[k] for k in sorted(p)))
def qualified(q,t,a):return pair_acc(q)>=a.min_pair and pair_acc(q)>=pair_acc(t)-a.max_loss and q['paired_teacher_agreement']>=a.min_agreement

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--fixture',action='store_true');p.add_argument('--device',choices=['cuda','cpu'],default='cuda');p.add_argument('--batch',type=int,default=4);p.add_argument('--threads',type=int,default=4);p.add_argument('--cases',type=int,default=16);p.add_argument('--ranks',nargs='+',type=int,default=[16,32,64,128]);p.add_argument('--bins',nargs='+',type=int,default=[8,16]);p.add_argument('--shortlist',type=int,default=6);p.add_argument('--min-pair',type=float,default=.70);p.add_argument('--max-loss',type=float,default=.10);p.add_argument('--min-agreement',type=float,default=.80);p.add_argument('--min-gain',type=float,default=.05);p.add_argument('--clear-only',action='store_true');p.add_argument('--he-timeout',type=int,default=3600);p.add_argument('--output-root',type=Path,default=ROOT);a=p.parse_args()
    if a.fixture:a.cases=2;a.ranks=[4,8];a.bins=[8];a.shortlist=3
    if not 2<=a.cases<=64 or not all(1<=r<=256 for r in a.ranks) or not all(b in (4,8,16) for b in a.bins) or not 1<=a.shortlist<=12 or not 0<=a.min_pair<=1 or not 0<=a.max_loss<=1 or not 0<=a.min_agreement<=1 or not 0<=a.min_gain<=1 or min(a.batch,a.threads,a.he_timeout)<1:p.error('INVALID_BOUNDS')
    root=(a.output_root/('run-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex[:8])).resolve();root.mkdir(parents=True)
    report=dict(schema='nanojev.he10i.weight-rewrite.v1',status='RUNNING',production_admitted=False,fixture=a.fixture,seeds=dict(probe=SEEDS[:2],fit=SEEDS[2:4],screen=SEEDS[4:5],confirm=SEEDS[5:]),thresholds=dict(min_swap_accuracy=a.min_pair,max_teacher_accuracy_loss=a.max_loss,min_paired_teacher_agreement=a.min_agreement,min_teacher_gain_over_random=a.min_gain),source_hashes={str(f.relative_to(NANO)):digest(f) for f in [Path(__file__),HERE/'rewrite.py',HERE.parent/'njhe10h'/'host.py',HERE.parent/'njhe10'/'he.py',HERE.parent/'njhe10'/'survey.py',HERE.parent/'njhe09e'/'experiment.py']},limits=['Q/K attention softmax and rotary dynamics replaced by fixed causal kernels; V/O and MLP derivatives use actual frozen weights','RMSNorm and gated SiLU linearized at calibration means','fixed contiguous bin encoding, not exact per-token transformer','paired decisions require two encrypted invocations','public fixed embedding/projection and pooling at requester; no contextual backbone','not closed-loop game or full language model qualification','quadratic correction is a separate fitted alternative, not a full nonlinear weight rewrite','affine fusion does not increase linear expressivity; its benefit if any comes from pretrained structure and intermediate calibration','timings exclude tokenization, public input projection, setup and transport'],candidates=[])
    def persist():save(root/'report.json',report)
    persist();print('NJHE10I REPORT',root/'report.json',flush=True)
    try:
        d=deck(SEEDS,a.cases);rows=sum([d[s] for s in SEEDS],[]);idx=splits(rows);tr,ft,sc,cf=[idx[k] for k in ('probe','fit','screen','confirm')];sr=[rows[i] for i in sc];fr=[rows[i] for i in cf];gold=np.array([r['gold'] for r in rows]);save(root/'deck.json',rows);report['deck_sha256']=digest(root/'deck.json');report['rows_per_split']={k:len(v) for k,v in idx.items()}
        source=Fixture() if a.fixture else Live(a);report['source']=source.identity.copy();bases=source.bases([rows[i] for i in tr],max(a.ranks));states,counts,pooled,refs,post,elapsed=source.capture_rewrite(rows,bases,ft);report['capture_seconds']=elapsed;report['basis_hashes']={k:h.sha_arrays(v) for k,v in bases.items()}
        teachers={};report['teachers']={}
        for dep,(pool,rank) in TARGETS.items():
            y,k=teacher_probe(pooled[dep],tr,gold,rank);teachers[dep]=y;report['teachers'][str(dep)]=dict(pool=pool,requested_rank=rank,effective_rank=k,screen=metrics(y[sc],sr))
        del pooled;gc.collect();weightbank={k:source.operators(U,refs,post) for k,U in bases.items()};persist()
        # Matched randomized transformer readouts. No hidden state is needed online.
        source.randomize(62028799);report['random_source']=source.identity.copy();_,_,randpool,_,_,_=source.capture_rewrite(rows,{},ft,True);randoms={}
        for dep,(pool,rank) in TARGETS.items():
            y,k=teacher_probe(randpool[dep],tr,gold,rank);randoms[dep]=y;report['teachers'][str(dep)]['random_screen']=metrics(y[sc],sr);report['teachers'][str(dep)]['random_effective_rank']=k
        del randpool,source;gc.collect();persist()
        # Store only compact fused scorers and selected-input views; no model exports.
        artifacts={};seen={};control={};screen_teacher={dep:metrics(teachers[dep][sc],sr) for dep in DEPTHS}
        def add(ident,meta,x,p_,dep,chain_error=None,stage_count=None):
            rec=dict(id=ident,**meta,target_layer=dep,status='FAILED');report['candidates'].append(rec)
            try:
                y=evaluate(x[sc],p_);s=schedule(p_);q=dict(metrics(y,sr),**match(y,teachers[dep][sc],sr));hash_=artifact_hash(p_);key=(meta['basis'],meta['bins'],meta['rank'],dep,hash_);err=float(np.max(abs(packed(x[sc[:2]],p_)-y[:2])));rec.update(screen=q,schedule=s,artifact_hash=hash_,packed_clear_max_abs_error=err,rollout_relative_rmse=chain_error,stages=stage_count,online_contextual_layers=0,public_projection_coefficients=int(bases[meta['basis']].shape[0]*meta['rank']),paired_invocations=2)
                if not np.allclose(packed(x[sc[:2]],p_),y[:2],rtol=1e-7,atol=1e-7):raise ValueError('PACKED_DIFFERENTIAL')
                if key in seen:rec.update(status='DUPLICATE',duplicate_of=seen[key]);return
                seen[key]=ident;rec['status']='SCREENED';artifacts[ident]=p_
            except Exception as e:rec['error']=repr(e)
        # Keep a fixed grid and record failures explicitly. Reuse all target checkpoints in each chain.
        for basis,allstates in states.items():
            for bins in sorted(set(a.bins)):
                coarse=coarsen(allstates,counts,bins)
                for rank in sorted(set(a.ranks)):
                    if rank>coarse.shape[-1]:continue
                    z=coarse[:,:,:,:rank];x=z[0];flat=x.reshape(len(rows),-1);wbank=[(A[:rank,:rank],M[:rank,:rank]) for A,M in weightbank[basis]];common=dict(basis=basis,bins=bins,rank=rank)
                    # direct student and gold control use identical public input and ridge strength.
                    w,b=ridge(flat[ft],gold[ft],.1);p_=artifact(w,b);control[(basis,bins,rank)]=p_
                    for dep in DEPTHS:
                        w,b=ridge(flat[ft],teachers[dep][ft],.1);add(f'{basis}-{bins}-{rank}-direct-{dep}',dict(common,mode='direct-teacher-control'),x,artifact(w,b),dep)
                    # Fixed-kernel alternatives are actual different operators.
                    for kernel in ('prefix','recent'):
                        c=causal(bins,kernel)
                        for mode,stride in [('weight',1),('hybrid',1),('rollout',1),('group',2),('group',4),('group-rollout',4),('group-rollout',8)]:
                            ident=f'{basis}-{bins}-{rank}-{kernel}-{mode}-{stride}';ops=[];zs=z[0,ft].astype(float);error=[]
                            try:
                                for i,j in endpoints(stride):
                                    a0=z[i,ft].astype(float);target=z[j,ft].astype(float)
                                    if mode in ('weight','hybrid','rollout'):
                                        prior=direct_op(*wbank[i],c,a0,target);op=prior if mode=='weight' else corrected_op(zs if mode=='rollout' else a0,target,c,1.,prior)
                                    else:op=corrected_op(zs if mode=='group-rollout' else a0,target,c,1.)
                                    zs=apply(zs,op);ops.append(op);relative=float(np.sqrt(np.mean((zs-target)**2))/max(np.sqrt(np.mean(target**2)),1e-12));error.append(relative)
                                    if not np.isfinite(zs).all() or relative>1e8:raise ValueError('UNSTABLE_ROLLOUT')
                                    if j not in TARGETS:continue
                                    # Tail learns only from true teacher checkpoint, never from test data.
                                    w,b=ridge(target.reshape(len(ft),-1),teachers[j][ft],.1);w=w.reshape(bins,rank);wf,bf=fuse(ops,w,b);p_=artifact(wf,bf)
                                    actual=(run(x[sc[:2]].astype(float),ops)*w).sum((1,2))+b
                                    if not np.allclose(actual,evaluate(x[sc[:2]],p_),rtol=1e-6,atol=1e-6):raise ValueError('FUSION_DIFFERENTIAL')
                                    add(f'{ident}-{j}',dict(common,mode=mode,kernel=kernel,stride=stride),x,p_,j,relative,len(ops))
                            except Exception as exc:report['candidates'].append(dict(id=ident,**common,mode=mode,kernel=kernel,stride=stride,status='CHAIN_FAILED',failed_stage=[i,j],error=repr(exc)))
                    print('NJHE10I GRID',basis,bins,rank,'records',len(report['candidates']),flush=True);persist()
                del coarse
        def key(r):return (-pair_acc(r['screen']),-r['screen']['paired_teacher_agreement'],r['schedule']['proxy_cost'],r['id'])
        screened=[r for r in report['candidates'] if r['status']=='SCREENED'];best=sorted([r for r in screened if r['mode']!='direct-teacher-control'],key=key)
        # Adaptive nonlinear alternatives only for best screen candidates, selected without confirmation.
        for r in best[:12]:
            basis,bins,rank,dep=[r[k] for k in ('basis','bins','rank','target_layer')];x=coarsen(states[basis][:1],counts,bins)[0,:,:,:rank]
            for terms in (2,4):
                p_=correction(x[ft],teachers[dep][ft],artifacts[r['id']],terms,.1);add(r['id']+f'-q{terms}',dict(basis=basis,bins=bins,rank=rank,mode='quadratic-correction',parent=r['id']),x,p_,dep)
        screened=[r for r in report['candidates'] if r['status']=='SCREENED'];report['screened_count']=len(screened);report['duplicate_count']=sum(r['status']=='DUPLICATE' for r in report['candidates']);report['control_screen']={f'{b}-{n}-{k}':metrics(evaluate(coarsen(states[b][:1],counts,n)[0,sc,:,:k],p_),sr) for (b,n,k),p_ in control.items()}
        def teacher_valid(dep):return pair_acc(screen_teacher[dep])-pair_acc(report['teachers'][str(dep)]['random_screen'])>=a.min_gain
        eligible=sorted([r for r in screened if r['mode']!='direct-teacher-control' and teacher_valid(r['target_layer']) and qualified(r['screen'],screen_teacher[r['target_layer']],a)],key=key)
        # Include diagnostic finalists even if no candidate clears the gate; never run HE on them.
        order=eligible or sorted([r for r in screened if r['mode']!='direct-teacher-control'],key=key)
        frontier=[r for r in order if not any(q['schedule']['proxy_cost']<=r['schedule']['proxy_cost'] and pair_acc(q['screen'])>=pair_acc(r['screen']) and (q['schedule']['proxy_cost']<r['schedule']['proxy_cost'] or pair_acc(q['screen'])>pair_acc(r['screen'])) for q in order)]
        report['screen_frontier']=[r['id'] for r in frontier];chosen=[];families=set()
        if order:chosen.append(order[0]);families.add((order[0]['mode'],order[0]['target_layer']))
        if frontier:
            low=min(frontier,key=lambda r:(r['schedule']['proxy_cost'],*key(r)))
            if low not in chosen:chosen.append(low);families.add((low['mode'],low['target_layer']))
        for r in order:
            group=(r['mode'],r['target_layer'])
            if group not in families:chosen.append(r);families.add(group)
        chosen=(chosen+[r for r in order if r not in chosen])[:a.shortlist]
        save(root/'frozen-selection.json',dict(ids=[r['id'] for r in chosen],eligible=[r['id'] for r in eligible]));report['selection_sha256']=digest(root/'frozen-selection.json');report['screen_eligible_count']=len(eligible);persist()
        for dep in DEPTHS:
            report['teachers'][str(dep)].update(confirmation=metrics(teachers[dep][cf],fr),random_confirmation=metrics(randoms[dep][cf],fr))
        req=[];report['confirmation']={};report['qualified_count']=0
        for r in chosen:
            b,n,k,dep=[r[v] for v in ('basis','bins','rank','target_layer')];x=coarsen(states[b][:1],counts,n)[0,:,:,:k];p_=artifacts[r['id']];y=evaluate(x[cf],p_);q=dict(metrics(y,fr),**match(y,teachers[dep][cf],fr));q['direct_gold_control']=metrics(evaluate(x[cf],control[(b,n,k)]),fr);direct_id=f'{b}-{n}-{k}-direct-{dep}';q['direct_teacher_control']=metrics(evaluate(x[cf],artifacts[direct_id]),fr) if direct_id in artifacts else None;q['per_seed']={};valid=r in eligible
            for seed in SEEDS[5:]:
                ix=np.array([i for i in cf if rows[i]['seed']==seed]);rr=[rows[i] for i in ix];yy=evaluate(x[ix],p_);tq=metrics(teachers[dep][ix],rr);rq=metrics(randoms[dep][ix],rr);sq=dict(metrics(yy,rr),**match(yy,teachers[dep][ix],rr));sq.update(teacher=tq,random_teacher=rq);q['per_seed'][str(seed)]=sq;valid=valid and qualified(sq,tq,a) and pair_acc(tq)-pair_acc(rq)>=a.min_gain
            q['qualified']=bool(valid);q['gain_over_direct_gold']=pair_acc(q)-pair_acc(q['direct_gold_control']);q['gain_over_direct_teacher']=pair_acc(q)-pair_acc(q['direct_teacher_control']) if q['direct_teacher_control'] is not None else None;report['confirmation'][r['id']]=q;file=root/(r['id']+'.npz');np.savez(file,**p_,basis=bases[b][:,:k],bins=np.array(n));r.update(file=file.name,sha256=digest(file))
            if valid:
                ix=[int(i) for i in cf if int(rows[i]['pair'].rsplit(':',1)[1])==0];hefile=root/(r['id']+'-he.npz');np.savez(hefile,x=x[ix].reshape(len(ix),-1),**p_);req.append(dict(id=r['id'],file=hefile.name,sha256=digest(hefile)));q['he_indices']=ix
        report['qualified_count']=0 if a.fixture else len(req);report['fixture_qualified_count']=len(req) if a.fixture else None;report['he']='NOT_RUN_FIXTURE' if a.fixture else 'NOT_RUN_CLEAR_ONLY' if a.clear_only else 'NOT_RUN_NO_QUALIFIED';persist()
        if req and not a.fixture and not a.clear_only:
            save(root/'he-request.json',dict(candidates=req,repeats=2));name='njhe10i-'+uuid.uuid4().hex[:10];cmd=['docker','run','--rm','--name',name,'--network','none','--mount',f'type=bind,source={HERE.parent/"njhe10"},target=/code,readonly','--mount',f'type=bind,source={root},target=/out','-e',f'OMP_NUM_THREADS={a.threads}','nanojev-njhe03-openfhe:1.5.1-ubuntu24.04','python','-u','/code/he.py','/out']
            try:
                rc=subprocess.run(cmd,timeout=a.he_timeout,check=False).returncode;path=root/'he-report.json';report['he']={'exit_code':rc,'status':'MISSING_REPORT'}
                if path.is_file():
                    he=json.loads(path.read_text());report['he']=dict(exit_code=rc,report=path.name,sha256=digest(path),**he)
                    for trial in he['trials']:
                        if trial['status']=='PASS':
                            ix=report['confirmation'][trial['id']]['he_indices'];trial['encrypted_metrics']=metrics(trial['terminal_margins'],[rows[i] for i in ix]);trial['paired_component_median_sum_seconds']=2*sum(trial[f'median_{part}_seconds'] for part in ('encrypt','eval','decrypt'))
            except subprocess.TimeoutExpired:subprocess.run(['docker','rm','-f',name],timeout=30,check=False);report['he']='TIMEOUT'
            except OSError as e:report['he']={'status':'BLOCKED','error':repr(e)}
        report['status']='FIXTURE_COMPLETE' if a.fixture else 'RESEARCH_COMPLETE_NO_QUALIFIED_TRANSLATION' if not req else 'RESEARCH_COMPLETE_GAME_UNQUALIFIED';persist();return 0
    except BaseException as e:report.update(status='BLOCKED_OR_INTERRUPTED',error=f'{type(e).__name__}: {e}');raise
    finally:persist();print('NJHE10I',report['status'],'REPORT',root/'report.json',flush=True)
if __name__=='__main__':raise SystemExit(main())
