"""NJHE10H: frozen-model extraction tournament and qualified encrypted translation.
All fitted readouts are offline diagnostic probes, not admitted faculties.
"""
from __future__ import annotations
import argparse, gc, hashlib, json, os, re, subprocess, sys, time, uuid
from pathlib import Path
for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ.setdefault(key,'2')
import numpy as np
HERE=Path(__file__).resolve().parent
NANO=HERE.parents[1]; ROOT=NANO.parent/'runtime/reports/nanojev-he/NJHE10H'
sys.path.insert(0,str(HERE.parent/'njhe10'))
from survey import fit as translate, predict, schedule, emulated, configs
sys.path.insert(0,str(HERE.parent/'njhe09e'))
from experiment import deck, metrics, save, digest
import importlib.util
spec=importlib.util.spec_from_file_location('njhe10_previous',HERE.parent/'njhe10'/'host.py')
prev=importlib.util.module_from_spec(spec); spec.loader.exec_module(prev)
SEEDS=tuple(range(62028600,62028607))
POOLS=('last','mean','weighted','contrast')
RANKS=(16,32,64,128,256,512,1024)

def sha_arrays(*arrays):
    h=hashlib.sha256()
    for a in arrays:
        a=np.ascontiguousarray(a); h.update(str((a.shape,a.dtype.str)).encode()); h.update(a.tobytes())
    return h.hexdigest()

def antisym(y,rows):
    y=np.asarray(y,float); out=np.empty_like(y); pairs={}
    for i,r in enumerate(rows): pairs.setdefault(r['pair'],[]).append(i)
    for a,b in pairs.values():
        assert rows[a]['reverse']!=rows[b]['reverse'] and rows[a]['gold']==-rows[b]['gold']
        out[a]=(y[a]-y[b])/2; out[b]=-out[a]
    return out

def quality(y,rows):
    y=np.asarray(y,float); q=metrics(y,rows); q['ties']=int(np.sum(y==0)); q['positive_fraction']=float(np.mean(y>0)); q['margin_std']=float(y.std()); q['swap_corrected']=metrics(antisym(y,rows),rows)
    return q

def ridge(x,y,lam):
    x=np.asarray(x,dtype=np.float64); mean=x.mean(0); v=x-mean; target=y-y.mean()
    w=v.T@np.linalg.solve(v@v.T+lam*np.eye(len(v)),target) if len(v)<v.shape[1] else np.linalg.solve(v.T@v+lam*np.eye(v.shape[1]),v.T@target)
    return w,float(y.mean()-mean@w)

def feature(arr,kind,layers):
    a=arr[list(layers),POOLS.index(kind)]
    return a[0] if len(layers)==1 else np.concatenate(list(a),axis=1)

def projected(x,train,mode,rank,basis=None):
    a=x[train].astype(np.float64); mu=a.mean(0); d=a.shape[1]
    if mode=='dense': return x.astype(np.float64),d
    if mode=='pca':
        _,s,v=np.linalg.svd(a-mu,full_matrices=False); k=min(rank,int(np.sum(s>max(s[0]*1e-10,1e-12)))) if len(s) else 0
        if k==0: return np.zeros((len(x),1)),0
        return (x-mu)@v[:k].T,k
    if mode=='spectral':
        if basis is None or basis.shape[0]!=d: raise ValueError('NO_MATCHED_WEIGHT_BASIS')
        k=min(rank,basis.shape[1]); return x@basis[:,:k],k
    raise ValueError(mode)

class Live(prev.Qwen):
    def randomize(self,seed):
        t=self.t; config=self.model.config; dtype=next(self.model.parameters()).dtype
        del self.model; gc.collect()
        if self.device=='cuda':t.cuda.empty_cache()
        from transformers import AutoModelForCausalLM
        t.manual_seed(seed); self.model=AutoModelForCausalLM.from_config(config,torch_dtype=dtype).to(self.device).eval().requires_grad_(False)
        self.identity={'random_initialized':True,'seed':seed,'architecture':config.model_type,'layers':config.num_hidden_layers,'hidden_size':config.hidden_size,'tokenizer_revision':prev.prior.REVISION,'dtype':str(dtype)}
    def capture(self,rows,gen_indices=()):
        t=self.t;m=self.model;tok=self.tok; n=len(rows); layers=m.config.num_hidden_layers+1
        arr=np.empty((layers,len(POOLS),n,self.h),np.float32); emb=np.empty((n,8,self.h),np.float32); counts=np.empty((n,8),np.float32)
        raw=np.empty(n); legacy=np.empty(n); generated=np.zeros(n); outputs={}; generate_set=set(gen_indices); label_receipt={}
        for i in range(0,n,self.batch):
            chunk=rows[i:i+self.batch]; texts=[tok.apply_chat_template([{'role':'user','content':r['prompt']}],tokenize=False,add_generation_prompt=True,enable_thinking=False) for r in chunk]
            def inputs(texts,left=False):
                ids=[tok.encode(s,add_special_tokens=False) for s in texts]; lens=[len(z) for z in ids]; pad=tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
                data=t.tensor([( [pad]*(max(lens)-len(z))+z if left else z+[pad]*(max(lens)-len(z))) for z in ids],device=self.device)
                positions=t.arange(data.shape[1],device=self.device)[None,:]; lengths=t.tensor(lens,device=self.device)[:,None]; mask=positions>=data.shape[1]-lengths if left else positions<lengths
                return ids,lens,data,mask
            def choices(texts,ids,hs,kind):
                result=[]
                for j,(text,base) in enumerate(zip(texts,ids)):
                    variants=[]
                    for a in ('A','B'):
                        valid=set()
                        for prefix in ('',' ','\n'):
                            full=tok.encode(text+prefix+a,add_special_tokens=False)
                            if full[:-1]==base and len(full)==len(base)+1 and tok.decode([full[-1]]).strip()==a and full[-1] not in tok.all_special_ids:valid.add(full[-1])
                        if kind=='legacy':
                            full=tok.encode(text+' '+a,add_special_tokens=False)
                            if full[:-1]!=base or len(full)!=len(base)+1 or tok.decode([full[-1]]).strip()!=a:raise ValueError('LEGACY_TOKEN_BOUNDARY')
                            valid={full[-1]}
                        if not valid:raise ValueError('NO_VALID_CHOICE_TOKEN:'+kind+':'+a)
                        variants.append(sorted(valid))
                    if set(variants[0])&set(variants[1]):raise ValueError('OVERLAPPING_LABELS')
                    label_receipt[kind]=variants
                    vals=[t.logsumexp(hs[j].float()@m.lm_head.weight[v].float().T,dim=0).item() for v in variants]; result.append(vals[0]-vals[1])
                return result
            with t.inference_mode():
                ids,lens,data,mask=inputs(texts); ix=t.arange(len(chunk),device=self.device); end=t.tensor(lens,device=self.device)-1
                o=m.model(input_ids=data,attention_mask=mask,use_cache=False,return_dict=True,output_hidden_states=True)
                raw[i:i+len(chunk)]=choices(texts,ids,o.last_hidden_state[ix,end],'standard')
                for l,h in enumerate(o.hidden_states):
                    h=h.float(); valid=mask.unsqueeze(-1); pos=t.arange(h.shape[1],device=self.device)[None,:]; length=t.tensor(lens,device=self.device)[:,None]; weight=(pos+1)*mask; early=(pos<length//2)&mask; late=mask&~early
                    avg=lambda w:(h*w.unsqueeze(-1)).sum(1)/w.sum(1).clamp_min(1).unsqueeze(-1)
                    arr[l,:,i:i+len(chunk)]=t.stack((h[ix,end],avg(mask),avg(weight),avg(late)-avg(early))).cpu().numpy()
                # Exact previous runtime boundary, including Choice: suffix.
                del o,h
                old=[s+'Choice:' for s in texts]; ids2,lens2,data2,mask2=inputs(old); ends2=t.tensor(lens2,device=self.device)-1
                e=m.model.embed_tokens(data2).float()
                for j,num in enumerate(lens2):
                    for k,p in enumerate(np.array_split(np.arange(num),8)):
                        counts[i+j,k]=len(p);emb[i+j,k]=e[j,int(p[0]):int(p[-1])+1].mean(0).cpu().numpy() if len(p) else 0
                del e
                o=m.model(input_ids=data2,attention_mask=mask2,use_cache=False,return_dict=True)
                legacy[i:i+len(chunk)]=choices(old,ids2,o.last_hidden_state[ix,ends2],'legacy');del o
                selected=[j for j in range(len(chunk)) if i+j in generate_set]
                if selected:
                    _,_,inp,att=inputs([texts[j] for j in selected],left=True)
                    g=m.generate(input_ids=inp,attention_mask=att,max_new_tokens=8,do_sample=False,pad_token_id=tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id)
                    for j,seq in zip(selected,g[:,inp.shape[1]:]):
                        s=tok.decode(seq,skip_special_tokens=True).strip(); match=re.fullmatch(r'(?:Choice:\s*|Answer:\s*)?([AB])\s*[.!]?',s,re.I); generated[i+j]=1 if match and match[1].upper()=='A' else -1 if match else 0; outputs[str(i+j)]=s
            if i==0 or (i+len(chunk))%64==0 or i+len(chunk)==n:print('NJHE10H CAPTURE',i+len(chunk),'/',n,flush=True)
        return dict(features=arr,raw=raw,legacy=legacy,generated=generated,outputs=outputs,emb=(emb,counts),labels=label_receipt)

class Fixture:
    h=16
    identity={'synthetic':True,'not_pretrained':True}
    def basis(self):return {'spectral':np.eye(self.h)}
    def randomize(self,seed):self.identity={'synthetic_random_control':True,'seed':seed}
    def capture(self,rows,gen_indices=()):
        n=len(rows); rng=np.random.default_rng(13); x=rng.normal(size=(n,8,self.h)).astype('float32'); gold=np.array([r['gold'] for r in rows]); arr=rng.normal(size=(29,4,n,self.h)).astype('float32'); signal=x[:,0,0]+x[:,0,1]; raw=2+signal*.2
        if 'synthetic_random_control' not in self.identity:
            # Fixture checks readout detection only, deliberately injects a separable target.
            arr[8:,:,:,0]+=gold[None,None,:]*3
            x[:,:,0]+=gold[:,None]*3
        g=np.zeros(n);g[list(gen_indices)]=gold[list(gen_indices)]
        return dict(features=arr,raw=raw,legacy=raw,generated=g,outputs={},emb=(x,np.ones((n,8))),labels={})

# Frozen training/screen/confirmation cohorts. No row from confirmation enters fitting or selection.
def split(rows):return {name:np.array([i for i,r in enumerate(rows) if r['seed'] in seeds],dtype=int) for name,seeds in [('probe',SEEDS[:2]),('distill',SEEDS[2:4]),('screen',SEEDS[4:5]),('confirm',SEEDS[5:]) ]}

def scorekey(r):return (-r['screen']['pair_accuracy'],-r['screen']['accuracy'],r.get('rank',0),r['id'])

def tournament(c,rows,idx,basis,report,root,tag,fixture,adaptive_configs=()):
    arr=c['features']; gold=np.array([r['gold'] for r in rows],float); tr=idx['probe']; sc=idx['screen']; sr=[rows[i] for i in sc]; fits={}; rec=[]; seen=set()
    def add(ident,y,meta):
        # Confirmation values are not inspected here.
        hash_=sha_arrays(np.round(y[tr],10),np.round(y[sc],10)); duplicate=hash_ in seen; seen.add(hash_)
        rec.append(dict(id=ident,**meta,screen=quality(y[sc],sr),behavior_hash=hash_,duplicate=duplicate)); fits[ident]=y
    for key in (('raw','legacy','generated') if tag=='pretrained' else ('raw','legacy')):
        add(key,c[key],dict(kind='native',rank=0,layers=[arr.shape[0]-1],pool='last'))
        # Paired input requires two invocations and is not a single-input circuit.
        if key!='generated':add(key+'-swap',antisym(c[key],rows),dict(kind='paired_native',rank=0,layers=[arr.shape[0]-1],pool='last',requires_two_inputs=True))
    def probe(layers,pool,mode,ranks,degrees=(1,),lams=(.1,)):
        x=feature(arr,pool,layers); group='-'.join(map(str,layers)); a=x[tr].astype('float64'); mu=a.mean(0)
        if mode=='pca':
            _,s,v=np.linalg.svd(a-mu,full_matrices=False); available=int(np.sum(s>max(s[0]*1e-10,1e-12))) if len(s) else 0; z=(x-mu)@v[:available].T
        elif mode=='spectral':
            z=x@basis; available=z.shape[1]
        else:z=x; available=x.shape[1]
        used=set()
        for rank in ranks:
            k=min(rank,available)
            if k<1 or k in used:continue
            used.add(k); zz=z[:,:k].astype('float64'); scale=np.maximum(zz[tr].std(0),1e-6); zz=(zz-zz[tr].mean(0))/scale
            for degree in degrees:
                xx=zz if degree==1 else np.concatenate([zz]+[zz**p for p in range(2,degree+1)],axis=1)
                for lam in lams:
                    w,b=ridge(xx[tr],gold[tr],lam); y=xx@w+b; ident=f'{group}:{pool}:{mode}:{k}:d{degree}:l{lam}'
                    add(ident,y,dict(kind='supervised_probe',layers=list(layers),pool=pool,mode=mode,rank=k,requested_rank=rank,degree=degree,lam=lam))
    # Every layer x every pooling; coarse-to-fine ranks. No new neural weights.
    for l in range(arr.shape[0]):
        for p in POOLS:probe((l,),p,'pca',RANKS)
        if l%4==0 or l==arr.shape[0]-1:probe((l,),'last','spectral',(16,64,256,1024))
        if l%4==0:print('NJHE10H PROBES',tag,'layer',l,'candidates',len(rec),flush=True)
    # Matched random model receives the same deterministic first-pass grid.
    base=sorted([r for r in rec if r['kind']=='supervised_probe' and not r['duplicate']],key=scorekey)
    if tag=='pretrained':
        for r in base[:8]:
            ls=tuple(r['layers']); l=ls[0]; p=r['pool'];
            for combo in sorted({(l,),tuple(sorted({max(0,l-1),l,min(arr.shape[0]-1,l+1)})),tuple(sorted({0,l,arr.shape[0]-1}))}):
                probe(combo,p,'pca',(16,64,256),degrees=(2,3),lams=(.1,1.))
    if tag=='random':
        for q in adaptive_configs:
            probe(tuple(q['layers']),q['pool'],q['mode'],(q['requested_rank'],),degrees=(q['degree'],),lams=(q['lam'],))
    # Remove exact repeated IDs from adaptive overlap, not evidence of failed alternatives.
    rec=list({r['id']:r for r in rec}.values()); report[tag]={'screen_candidates':rec,'screen_unique_behaviors':len({r['behavior_hash'] for r in rec})}
    save(root/'report.json',report)
    return rec,fits

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--fixture',action='store_true');p.add_argument('--device',choices=['cuda','cpu'],default='cuda');p.add_argument('--threads',type=int,default=4);p.add_argument('--batch',type=int,default=4);p.add_argument('--cases',type=int,default=16);p.add_argument('--shortlist',type=int,default=6);p.add_argument('--min-pair',type=float,default=.55);p.add_argument('--min-gain',type=float,default=.05);p.add_argument('--clear-only',action='store_true');p.add_argument('--output-root',type=Path,default=ROOT);p.add_argument('--he-timeout',type=int,default=3600);a=p.parse_args()
    if not (2<=a.cases<=64 and 1<=a.shortlist<=12 and 0<=a.min_pair<=1 and 0<=a.min_gain<=1 and a.batch>=1):p.error('INVALID_BOUNDS')
    if a.fixture:a.cases=2
    root=(a.output_root/('run-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex[:8])).resolve();root.mkdir(parents=True)
    report=dict(schema='nanojev.he10h.extraction.v1',status='RUNNING',production_admitted=False,fixture=a.fixture,seeds=dict(probe=SEEDS[:2],distillation=SEEDS[2:4],screen=SEEDS[4:5],confirmation=SEEDS[5:]),source_hashes={str(f.relative_to(NANO)):digest(f) for f in [Path(__file__),HERE.parent/'njhe10'/'host.py',HERE.parent/'njhe10'/'survey.py',HERE.parent/'njhe09e'/'experiment.py']},qualification=dict(min_pair=a.min_pair,min_gain_over_matched_random=a.min_gain,thresholds='provisional diagnostic, not production admission'),coverage_limits=['attention tensors not captured','no pretrained faculty artifact executed: distinct contract and held-out receipts required','no closed-loop game qualification','native generation is greedy non-thinking, eight tokens','fixed public token embedding at requester; no contextual model at online inference'])
    persist=lambda:save(root/'report.json',report);persist();print('NJHE10H REPORT',root/'report.json',flush=True)
    try:
        d=deck(SEEDS,a.cases);rows=sum([d[s] for s in SEEDS],[]);idx=split(rows);gold=np.array([r['gold'] for r in rows],float);sc=idx['screen'];cf=idx['confirm'];dt=idx['distill'];sr=[rows[i] for i in sc];fr=[rows[i] for i in cf];tr=idx['probe']
        save(root/'deck.json',rows);report['deck_sha256']=digest(root/'deck.json');report['rows_per_split']={k:len(v) for k,v in idx.items()};persist()
        source=Fixture() if a.fixture else Live(a);bases=source.basis();report['source']=source.identity.copy();persist()
        # Capture ordered probe, distill, screen and confirmation arrays in memory only;
        # the search receives indices to probe/screen only and never scores confirmation.
        # Native generation is performed for probe/distill too to allow fair distillation.
        c=source.capture(rows,range(len(rows)));report['native_label_tokens']=c['labels'];save(root/'native-generations.json',c['outputs']);report['native_generation_sha256']=digest(root/'native-generations.json')
        rec,fits=tournament(c,rows,idx,bases['spectral'],report,root,'pretrained',a.fixture)
        # Direct fitting from public embedding encoding, matched to translation boundary.
        raw=c['emb'];direct=[];from survey import pool
        for n in (1,2,4,8):
            xx=pool(raw,n);w,b=ridge(xx[tr],gold[tr],.1);y=xx@w+b;direct.append((f'direct-embedding-{n}',y))
        report['direct_controls']={k:dict(screen=quality(y[sc],sr)) for k,y in direct};persist()
        # Release all hidden captures before creating the architecture-matched random model.
        del c;gc.collect();source.randomize(62028699);report['random_source']=source.identity.copy();persist()
        rb=source.basis();r=source.capture(rows,());random_rec,random_fits=tournament(r,rows,idx,rb['spectral'],report,root,'random',a.fixture,[q for q in rec if q.get('degree',1)>1]);del r;gc.collect()
        # Compare exact matched controls when available; effective PCA ranks may
        # differ between checkpoints. Otherwise compare the strongest random screen control.
        rnd={r['id']:r for r in random_rec if r['kind']=='supervised_probe'};best_random=min(rnd.values(),key=scorekey);report['random_screen_reference']=best_random['id'];base=[r for r in rec if not r['duplicate']]
        def ref(r):return rnd.get(r['id'],best_random)
        for r in base:
            rr=ref(r);r['random_reference']=rr['id'];r['random_exact_config_match']=r['id'] in rnd;r['screen_gain_over_random']=r['screen']['pair_accuracy']-rr['screen']['pair_accuracy']
        viable=[r for r in base if r['screen']['pair_accuracy']>=a.min_pair and r['screen_gain_over_random']>=a.min_gain]
        # Diversity: preserve native, each pooling, and early/middle/late extraction if qualified.
        ordered=sorted(viable,key=scorekey);chosen=[];groups=set()
        for r in ordered:
            group=(r['kind'],r['pool'],max(r['layers'])//8)
            if group not in groups:chosen.append(r);groups.add(group)
        chosen=(chosen+[r for r in ordered if r not in chosen])[:a.shortlist]
        # Shuffled paired labels control: one sign flip per whole pair, preserving balance.
        rng=np.random.default_rng(103); flips={key:rng.choice([-1,1]) for key in sorted({rows[i]['pair'] for i in tr})};shuf=gold[tr]*np.array([flips[rows[i]['pair']] for i in tr]);xx=pool(raw,2);w,b=ridge(xx[tr],shuf,.1);shuffled=xx@w+b;report['shuffled_control']={'screen':quality(shuffled[sc],sr)}
        report['extraction_shortlist']=[r['id'] for r in chosen];report['screen_qualified_count']=len(viable);persist()
        # Actual translation bakeoff: reuse existing executable mathematical transforms.
        # Fit on separate distillation data, never the probe-fit rows or screen labels.
        rawdt=tuple(x[dt] for x in raw);rawsc=tuple(x[sc] for x in raw);rawcf=tuple(x[cf] for x in raw);trans=[];artifacts={};outputs={};seen={}
        # Exclude layer-fusion configurations that require hidden captures released above;
        # include real affine/rank/rotation/sparsity/context/polynomial/tensor candidates.
        cfgs=[c for c in configs() if c['kind']!='control' and not c.get('fusion')];report['translation_configs_per_extractor']=len(cfgs);report['deferred_translation_families']=['layer fusion (hidden targets not retained)','independent full-network weight rewrite','alternate ciphertext packing']
        for item in chosen:
            target=fits[item['id']];scale=max(float(np.std(target[dt])),1e-8);teacher=target/scale
            for cfg in cfgs:
                ident=f'T{len(trans):04d}';t=dict(id=ident,extractor=item['id'],config=cfg,status='FAILED');trans.append(t)
                try:
                    pp=translate(rawdt,teacher[dt],bases,cfg);sched=schedule(pp);y=predict(rawsc,pp);h=sha_arrays(*(pp[k] for k in sorted(pp)));t.update(schedule=sched,artifact_hash=h,screen=quality(y,sr),teacher_agreement=float(np.mean(np.sign(y)==np.sign(teacher[sc]))),teacher_mae=float(np.mean(abs(y-teacher[sc]))))
                    if sched['coefficients']>cfg['budget']:t['status']='OVER_BUDGET'
                    elif h in seen:t.update(status='DUPLICATE',duplicate_of=seen[h])
                    else:
                        if not np.allclose(emulated(tuple(x[:2] for x in rawsc),pp),y[:2],rtol=1e-7,atol=1e-7):raise ValueError('PACKED_CLEAR_DIFFERENTIAL')
                        t['status']='SCREENED';seen[h]=ident;artifacts[ident]=pp;outputs[ident]=y
                except Exception as exc:t['error']=f'{type(exc).__name__}: {exc}'
            print('NJHE10H TRANSLATION',item['id'],'total',len(trans),flush=True);report['translations']=trans;persist()
        eligible=[r for r in trans if r['status']=='SCREENED' and r['screen']['pair_accuracy']>=a.min_pair and r['teacher_agreement']>=.8]
        # Cost-quality frontier plus best utility; selection never uses confirmation.
        eligible.sort(key=lambda r:(-r['screen']['pair_accuracy'],-r['screen']['accuracy'],r['schedule']['proxy_cost'],r['id']));front=[r for r in eligible if not any(q['schedule']['proxy_cost']<=r['schedule']['proxy_cost'] and q['screen']['pair_accuracy']>=r['screen']['pair_accuracy'] and (q['schedule']['proxy_cost']<r['schedule']['proxy_cost'] or q['screen']['pair_accuracy']>r['screen']['pair_accuracy']) for q in eligible)]
        sel=list({r['id']:r for r in [*eligible[:2],*sorted(front,key=lambda q:q['schedule']['proxy_cost']),*eligible]}.values())[:a.shortlist]
        frozen=dict(extractors=[r['id'] for r in chosen],translations=[r['id'] for r in sel],random_references={r['id']:ref(r)['id'] for r in chosen});save(root/'frozen-selection.json',frozen);report['selection_sha256']=digest(root/'frozen-selection.json');persist()
        # Confirmation is evaluated only now, including controls and per-seed evidence.
        def confirm(y):return dict(quality(y[cf],fr),per_seed={str(s):quality(y[[i for i in cf if rows[i]['seed']==s]],[r for r in fr if r['seed']==s]) for s in SEEDS[5:]})
        report['confirmation']={r['id']:dict(confirm(fits[r['id']]),random_reference=ref(r)['id'],random_confirmation=confirm(random_fits[ref(r)['id']])) for r in chosen}
        report['native_confirmation']={key:confirm(fits[key]) for key in ('raw','legacy','raw-swap','legacy-swap','generated')};report['direct_confirmation']={k:confirm(y) for k,y in direct};report['shuffled_control']['confirmation']=confirm(shuffled);report['best_random_confirmation']=confirm(random_fits[best_random['id']]);report['translation_confirmation']={};requests=[]
        for r in sel:
            ident=r['id'];pp=artifacts[ident];y=predict(rawcf,pp);q=quality(y,fr);teacher=fits[r['extractor']][cf];q['teacher_agreement']=float(np.mean(np.sign(y)==np.sign(teacher)));q['direct_pair_accuracy_delta']=q['pair_accuracy']-report['direct_confirmation'][f"direct-embedding-{int(pp['pool'])}"]['pair_accuracy'];ex=report['confirmation'][r['extractor']];q['per_seed']={str(s):quality(y[[z['seed']==s for z in fr]],[z for z in fr if z['seed']==s]) for s in SEEDS[5:]};q['qualified']=all(v['pair_accuracy']>=a.min_pair for v in q['per_seed'].values()) and all(v['pair_accuracy']>=a.min_pair for v in ex['per_seed'].values()) and ex['pair_accuracy']-ex['random_confirmation']['pair_accuracy']>=a.min_gain and q['teacher_agreement']>=.8
            report['translation_confirmation'][ident]=q;file=root/(ident+'.npz');np.savez(file,**pp);r['file']=file.name;r['sha256']=digest(file)
            if q['qualified']:
                # One mirrored pair per family per confirmation seed, selected by index only.
                ix=[i for i,z in enumerate(fr) if int(z['pair'].rsplit(':',1)[1])==0];hefile=root/(ident+'-he.npz');np.savez(hefile,x=pool(tuple(x[ix] for x in rawcf),int(pp['pool'])),**pp);requests.append(dict(id=ident,file=hefile.name,sha256=digest(hefile)))
        report['qualified_translation_count']=0 if a.fixture else len(requests);report['fixture_gate_pass_count']=len(requests) if a.fixture else None;report['he']='NOT_RUN_FIXTURE' if a.fixture else 'NOT_RUN_CLEAR_ONLY' if a.clear_only else 'NOT_RUN_NO_QUALIFIED_TRANSLATION';persist()
        if requests and not a.fixture and not a.clear_only:
            save(root/'he-request.json',dict(candidates=requests,repeats=2));name='njhe10h-'+uuid.uuid4().hex[:10];cmd=['docker','run','--rm','--name',name,'--network','none','--mount',f'type=bind,source={HERE.parent/"njhe10"},target=/code,readonly','--mount',f'type=bind,source={root},target=/out','-e',f'OMP_NUM_THREADS={a.threads}','nanojev-njhe03-openfhe:1.5.1-ubuntu24.04','python','-u','/code/he.py','/out']
            try:
                rc=subprocess.run(cmd,timeout=a.he_timeout,check=False).returncode;path=root/'he-report.json';report['he']={'exit_code':rc,'report':path.name,'sha256':digest(path),'trials':json.loads(path.read_text())['trials']} if path.is_file() else {'exit_code':rc,'status':'MISSING_REPORT'}
            except subprocess.TimeoutExpired:subprocess.run(['docker','rm','-f',name],timeout=30,check=False);report['he']='TIMEOUT'
            except OSError as e:report['he']={'status':'BLOCKED','error':str(e)}
        report['status']='FIXTURE_COMPLETE' if a.fixture else 'RESEARCH_COMPLETE_GAME_UNQUALIFIED' if requests else 'RESEARCH_COMPLETE_NO_QUALIFIED_TRANSLATION';persist();return 0
    except BaseException as e:report.update(status='BLOCKED_OR_INTERRUPTED',error=f'{type(e).__name__}: {e}');raise
    finally:persist();print('NJHE10H',report['status'],'REPORT',root/'report.json',flush=True)
if __name__=='__main__':raise SystemExit(main())
