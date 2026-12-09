"""GS03A1: bounded screening revision. Read-only reuse of the original sealed GS03A deck and cache."""
from __future__ import annotations
import argparse, collections, hashlib, math, os, shutil, time, traceback
from pathlib import Path
from types import SimpleNamespace
from contextlib import nullcontext
import numpy as np
from tools import nanojev_sc08b_gs03a as A
from tools.nanojev_sc08b_gs03a import (need, digest, sha, read, write, seal, rng_for, signed_log, inv, groups, deck_audit, capture_features, atomic_npz, feature, metrics, objective, indices, ridge, geometric, strategic_centered_ridge, rank, METRICS, FEATURES, FAMILIES, SPLITS)
SCHEMA='nanojev.gs03a.screen.v1'
STEPS=(0,50,100,200,300)
PARENT_SOURCE='96162358c262658c4f878ad6d1f5f6506971b119863991de4ca71312844118fd'
# Hard row caps, not independent prompt counts. Complete groups only.
CAPS={'train':600,'dev':180,'exam':240,'regression':120}
QUOTAS={
 'train':{'new_exact_fraction':204,'AI15_native_scalar':96,'historical_certified':72,'new_certified_game':78,'authoritative_counterfactual':150},
 'dev':{'new_exact_fraction':50,'AI15_native_scalar':32,'historical_certified':15,'new_certified_game':33,'authoritative_counterfactual':50},
 'exam':{'new_exact_fraction':85,'AI15_native_scalar':40,'new_certified_game':45,'authoritative_counterfactual':70},
 'regression':{'historical_certified':36,'authoritative_counterfactual':84},
}
def log(*v):print('GS03A1',*v,flush=True)

def source_parent(parent):
    need(sha(A.__file__)==PARENT_SOURCE,'ORIGINAL_GS03A_SOURCE_DRIFT')
    plan=read(parent/'plan.json');receipt=read(parent/'deck-receipt.json');path=parent/'deck.json'
    need(plan['schema']==A.SCHEMA and plan['sources']==A.sources(),'PARENT_PLAN_SOURCE_DRIFT')
    need(receipt['plan']==digest(plan) and receipt['sha256']==sha(path),'PARENT_DECK_DRIFT')
    rows=read(path);deck_audit(rows)
    return plan,rows,receipt

def select_screen(rows,seed):
    """Deterministic label-blind sampling of whole groups. Prioritize task diversity and
    small strategic positions; never prune individual legal alternatives or look at labels."""
    chosen=set()
    for split,cap in CAPS.items():
        by=groups(rows,split); left=cap
        # Round-robin by task, then world within task. Strategic ruler/military
        # regression positions are intentionally prioritized, not selected by results.
        def pick(source,budget):
            nonlocal left
            pool=collections.defaultdict(list)
            for g,j in by.items():
                if g in chosen or rows[j[0]]['source']!=source:continue
                r=rows[j[0]];pool[r['family']].append((g,j))
            for f,items in pool.items():
                items.sort(key=lambda gj:(len(gj[1]) if source=='authoritative_counterfactual' and split!='regression' else 0,digest([seed,split,gj[0]])))
            priority=lambda f:(0 if split=='regression' and f in ('strategic:ruler','strategic:military') else 1, digest([seed,split,f]))
            order=sorted(pool,key=priority)
            if source=='authoritative_counterfactual' and split=='regression':
                order=[f for f in order if f in ('strategic:ruler','strategic:military')]+[f for f in order if f not in ('strategic:ruler','strategic:military')]
                # First retain all affordable ruler and military regression groups.
                for f in order:
                    if f not in ('strategic:ruler','strategic:military'):continue
                    for g,j in pool[f][:]:
                        if len(j)<=min(budget,left):chosen.add(g);budget-=len(j);left-=len(j);pool[f].remove((g,j))
            while budget>0 and left>0:
                any_added=False
                for f in order:
                    items=pool[f];k=next((k for k,(_,j) in enumerate(items) if len(j)<=min(budget,left)),None)
                    if k is None:continue
                    g,j=items.pop(k);chosen.add(g);budget-=len(j);left-=len(j);any_added=True
                if not any_added:break
        for source,budget in QUOTAS[split].items():pick(source,budget)
        # Spend small remainder on already represented types; no increase over cap.
        for source in ('new_exact_fraction','AI15_native_scalar','new_certified_game','historical_certified','authoritative_counterfactual'):
            if source in QUOTAS[split] and left:pick(source,left)
    out=[r for r in rows if r['group'] in chosen];audit=deck_audit(out)
    for split,cap in CAPS.items():
        rr=[r for r in out if r['split']==split];need(0<len(rr)<=cap,'SCREEN_BUDGET_FAILURE '+split)
        strategic={r['group'] for r in rr if 'truth' in r}
        need(len(strategic)>=(2 if split=='train' else 1),'SCREEN_STRATEGIC_GROUPS_MISSING '+split)
        if split!='regression':need(set(FAMILIES)<=set(r['family'] for r in rr),'SCREEN_SYNTHETIC_FAMILY_MISSING '+split)
    return out

def coverage(rows):
    return {s:{k:{'rows':len(rr),'groups':len({r['group'] for r in rr}),'families':len({r['family'] for r in rr})} for k in QUOTAS[s] for rr in [[r for r in rows if r['split']==s and r['source']==k]]} for s in CAPS}

def import_parent_chunks(parent,old_prompts,selected,mode,ident,token_hash):
    """Read and verify only matching committed blocks. Never copy or edit parent files."""
    result={};selected=set(selected);folder=parent/'features'/mode
    for start in range(0,len(old_prompts),32):
        ps=old_prompts[start:start+32];want=[i for i,p in enumerate(ps) if p in selected]
        if not want:continue
        p=folder/f'{start:06d}.npz';m=p.with_suffix('.json')
        if not m.exists():continue # no committed receipt, so not reusable
        r=read(m);need(r['key']==digest([ident,mode,start,ps]) and p.exists() and sha(p)==r['sha256'],'PARENT_FEATURE_CACHE_DRIFT '+str(p))
        need(r['conditioningTokens']==0 and len(r['inputHashes'])==len(ps),'PARENT_TOKEN_RECEIPT_DRIFT '+str(p))
        with np.load(p,allow_pickle=False) as z:x=z['x'];scores=z['scores']
        need(x.ndim==3 and x.shape[:2]==(len(ps),4) and scores.shape==(len(ps),) and np.isfinite(x).all() and np.isfinite(scores).all(),'PARENT_FEATURE_SHAPE_DRIFT '+str(p))
        for i in want:
            need(r['inputHashes'][i]==token_hash(ps[i]),'PARENT_INPUT_TOKEN_DRIFT '+str(p));result[ps[i]]=(x[i].copy(),float(scores[i]),r['inputHashes'][i])
    return result

def cache_capture(head,rows,root,plan,parent,parent_rows,parent_plan):
    from tools import nanojev_ai15_native as N
    from tools import nanojev_qwen_c0_compressive_train as C
    torch=head.torch;model=head.model;tok=head.tok;device=head.a.device;context=plan['context'];prompts=list(dict.fromkeys(r['prompt'] for r in rows));old_prompts=list(dict.fromkeys(r['prompt'] for r in parent_rows));idx={p:i for i,p in enumerate(prompts)};reindex=np.array([idx[r['prompt']] for r in rows]);allfeatures={};native=None;capture_report={}
    need(hasattr(model,'disable_adapter'),'BASE_ADAPTER_DISABLE_UNAVAILABLE');need(head.identity==plan['headIdentity'],'HEAD_IDENTITY_DRIFT');need(shutil.disk_usage(root).free>4*1024**3+2*len(prompts)*4*int(model.config.hidden_size)*4,'INSUFFICIENT_CAPTURE_DISK_RESERVE')
    h=hashlib.sha256()
    for name,t in model.state_dict().items():
        h.update(name.encode());h.update(str(t.dtype).encode());h.update(str(tuple(t.shape)).encode());h.update(t.detach().cpu().contiguous().reshape(-1).view(torch.uint8).numpy().tobytes())
    common={'head':head.identity,'modelTensorSHA256':h.hexdigest(),'tokenizer':N.tok_signature(tok),'context':context,'dtype':str(next(model.parameters()).dtype)}
    parent_ident={**common,'deck':digest(parent_rows),'source':parent_plan['sources']};ident={**common,'deck':digest(rows),'source':plan['sources']};seal(root/'capture-identity.json',ident)
    prior=parent/'capture-identity.json';has_parent=prior.exists()
    if has_parent:need(read(prior)==parent_ident,'PARENT_CAPTURE_IDENTITY_DRIFT')
    else:need(not any((parent/'features').glob('*/*.json')),'PARENT_CAPTURE_IDENTITY_MISSING')
    def token_hash(p):return digest(N.native_ids(tok,p,[],0,special=True,max_length=context))
    for mode in ('lora','base'):
        chunks=[];scores=[];live=0;reused=0;imported=0;seconds=0.;folder=root/'features'/mode;folder.mkdir(parents=True,exist_ok=True)
        # Skip import for already committed local blocks.
        missing=[p for start in range(0,len(prompts),32) if not (folder/f'{start:06d}.json').exists() for p in prompts[start:start+32]]
        imports=import_parent_chunks(parent,old_prompts,missing,mode,parent_ident,token_hash) if has_parent else {}
        with (model.disable_adapter() if mode=='base' else nullcontext()):
            for start in range(0,len(prompts),32):
                ps=prompts[start:start+32];p=folder/f'{start:06d}.npz';m=p.with_suffix('.json');key=digest([ident,mode,start,ps])
                if m.exists():
                    receipt=read(m);need(receipt['key']==key and p.exists() and sha(p)==receipt['sha256'],'FEATURE_CACHE_DRIFT '+str(p))
                    need(receipt['conditioningTokens']==0 and receipt['inputHashes']==[token_hash(q) for q in ps],'LOCAL_TOKEN_RECEIPT_DRIFT '+str(p))
                    with np.load(p,allow_pickle=False) as z:x=z['x'];s=z['scores']
                    reused+=len(ps);seconds+=receipt['seconds']
                else:
                    need(shutil.disk_usage(root).free>4*1024**3,'DISK_RESERVE_CAPTURE');aa=[];ss=[];ids=[];new=[];started=time.monotonic();import_count=0
                    for prompt in ps:
                        if prompt in imports:
                            v,score,ih=imports.pop(prompt);aa.append(v);ss.append(score);ids.append(ih);imported+=1;import_count+=1
                        else:
                            v,ih=capture_features(torch,model,tok,prompt,device,context,N.native_ids);new.append(len(aa));aa.append(v);ss.append(0.);ids.append(ih);live+=1
                    x=np.stack(aa);s=np.array(ss,dtype=float)
                    if mode=='lora' and new:s[new]=C.eval_heads(torch,head.net,x[new,0],None,0.,1.,device,1)[0]
                    atomic_npz(p,x=x,scores=s);elapsed=time.monotonic()-started;seconds+=elapsed;write(m,{'key':key,'sha256':sha(p),'inputHashes':ids,'conditioningTokens':0,'seconds':elapsed,'importedParent':import_count,'newNativeCalls':len(new)})
                need(x.ndim==3 and x.shape[:2]==(len(ps),4) and x.shape[2]==int(model.config.hidden_size) and s.shape==(len(ps),) and np.isfinite(x).all() and np.isfinite(s).all(),'CACHE_SHAPE_DRIFT');chunks.append(x);scores.append(s);log('CAPTURE',mode,min(start+len(ps),len(prompts)),len(prompts),'imported',imported,'live',live,'local',reused)
        capture_report[mode]={'liveCallsThisInvocation':live,'reusedLocalThisInvocation':reused,'importedParentThisInvocation':imported,'uniquePrompts':len(prompts),'cumulativeCaptureSeconds':seconds,'hiddenWidth':int(chunks[0].shape[2])};allfeatures[mode]=np.concatenate(chunks)[reindex]
        if mode=='lora':native=np.concatenate(scores)[reindex]
    write(root/'capture-report.json',{'status':'COMPLETE','identity':ident,'modes':capture_report});return allfeatures,native

def train_arm(torch,C,x,rows,kind,initial,root,plan,device):
    """Real gradient training. Same seeded grouped minibatches for matched arms.
    Independent sign/magnitude networks, pairwise difference objective, joint objective.
    No arithmetic features, targets or family routing enter a network at inference."""
    started=time.monotonic();nn=torch.nn;fn=nn.functional;train=indices(rows,'train');dev=indices(rows,'dev');ys=np.array([r['target'] for r in rows],dtype=float);absolute=kind!='pairwise';strategic=kind=='outcome';multi=kind=='consequences'
    if strategic or multi:
        train=np.array([i for i in train if 'truth' in rows[i]],dtype=int);dev=np.array([i for i in dev if 'truth' in rows[i]],dtype=int);ys=np.array([r.get('truth',r['target']) for r in rows]);absolute=True
    need(len(train)>0 and len(dev)>0,'EMPTY_TRAIN_OR_DEV');torch.manual_seed(plan['seed']);width=x.shape[1]
    class Head(nn.Module):
        def __init__(self):
            super().__init__();self.body=nn.Sequential(nn.LayerNorm(width),nn.Linear(width,512),nn.GELU(),nn.Linear(512,128),nn.GELU());self.value=nn.Linear(128,1);self.sign=nn.Linear(128,3);self.mag=nn.Linear(128,1)
        def forward(self,x):
            h=self.body(x);return self.value(h).flatten(),self.sign(h),self.mag(h).flatten()
    if kind in ('wide','continued','revised','outcome'):
        net=C.make_network(torch,width,C.VARIANTS['wide'])
        if initial is not None:net.load_state_dict(initial,strict=True)
    elif kind=='separate':net=nn.ModuleDict({'sign':Head(),'magnitude':Head()})
    elif multi:net=nn.Sequential(nn.LayerNorm(width),nn.Linear(width,512),nn.GELU(),nn.Linear(512,len(METRICS)))
    else:net=Head()
    net.to(device);opt=torch.optim.AdamW(net.parameters(),lr=2e-4,weight_decay=1e-4);root.mkdir(parents=True,exist_ok=True);binding=digest([plan,kind,root.name,x.shape]);latest=root/'latest.pt';best=root/'best.pt';progress=root/'progress.json';history=[];step=0;bestloss=float('inf');beststate=None;beststep=None
    # One atomic resume bundle carries both current and selected state; no cross-file crash window.
    if latest.exists():
        st=torch.load(latest,map_location=device,weights_only=True);need(st['binding']==binding,'TRAIN_RESUME_DRIFT');net.load_state_dict(st['net']);opt.load_state_dict(st['opt']);step=st['step'];history=st['history'];bestloss=st['bestloss'];beststate=st['beststate'];beststep=st['beststep'];del st
    train_groups=collections.defaultdict(list)
    for i in train:train_groups[rows[i]['group']].append(int(i))
    fam=collections.defaultdict(list)
    for g,j in train_groups.items():fam[rows[j[0]]['family']].append(g)
    families=sorted(fam);buckets=collections.defaultdict(list)
    for f in families:buckets[f.split(':')[0] if ':' in f else 'synthetic'].append(f)
    population=sorted(buckets);T=torch.tensor(x,dtype=torch.float32);target=torch.tensor(signed_log(ys),dtype=torch.float32);sign=torch.tensor(np.sign(ys)+1,dtype=torch.long)
    target_metrics=torch.tensor(signed_log(np.array([[r.get('metrics',{}).get(m,0) for m in METRICS] for r in rows],dtype=float)),dtype=torch.float32)
    def forward(z):
        if kind in ('wide','continued','revised','outcome'):return net(z)
        if kind=='separate':return net['sign'](z)[1],net['magnitude'](z)[2]
        return net(z)
    def pred(ii):
        net.eval();out=[]
        with torch.inference_mode():
            for j in np.array_split(ii,max(1,math.ceil(len(ii)/128))):
                q=forward(T[j].to(device))
                if kind=='separate':v=(q[0].argmax(1)-1).float()*torch.expm1(q[1].clamp(0,35))
                elif multi:v=q
                elif kind=='pairwise':v=q[0]
                else:v=torch.sign(q[0])*torch.expm1(q[0].abs().clamp(0,35))
                out.append(v.cpu().numpy())
        return np.concatenate(out)
    def evaluate(ii):
        p=pred(ii)
        if multi:
            ys0=np.array([[rows[i]['metrics'][m] for m in METRICS] for i in ii]);pp=inv(p);gg=collections.defaultdict(list)
            for k,i in enumerate(ii):gg[rows[i]['group']].append(k)
            by={}
            for j,m in enumerate(METRICS):
                vals=[rank(pp[g,j],ys0[g,j]) for g in gg.values()];vals=[v for v in vals if v is not None];by[m]={'mae':float(abs(pp[:,j]-ys0[:,j]).mean()),'informativePositions':len(vals),'meanPairAccuracy':float(np.mean(vals)) if vals else None}
            return {'metricResults':by,'loss':float(np.mean(abs(pp-ys0)/np.maximum(1,abs(ys0))))}
        if strategic:
            m=metrics(rows,ii,p,absolute=False);m['truthMAE']=float(np.mean(abs(p-np.array([rows[i]['truth'] for i in ii]))));return m
        return metrics(rows,ii,p,absolute=absolute)
    def save(path,val):
        t=path.with_suffix('.tmp');torch.save(val,t);t.replace(path)
    for s in range(step,plan['steps']+1):
        if (s==0 and not history) or (s>step and (s in STEPS or s==plan['steps'])):
            m=evaluate(dev);loss=m['loss'] if multi else (m['strategicSummary']['meanRegret'] if strategic else objective(m,absolute));need(math.isfinite(loss),'NONFINITE_DEV');history.append({'step':s,'devSelectionLoss':loss,'dev':m});
            if loss<bestloss:bestloss=loss;beststep=s;beststate={k:v.detach().cpu().clone() for k,v in net.state_dict().items()}
            need(shutil.disk_usage(root).free>4*1024**3,'DISK_RESERVE_TRAIN');save(latest,{'binding':binding,'net':net.state_dict(),'opt':opt.state_dict(),'step':s,'bestloss':bestloss,'history':history,'beststate':beststate,'beststep':beststep});write(progress,{'step':s,'bestDevLoss':bestloss});log('TRAIN',root.name,s,'dev',round(loss,5))
        if s==plan['steps']:break
        net.train();r=rng_for(plan['seed'],'batch',s);a=[];b=[]
        for _ in range(plan['batch_groups']):
            f=r.choice(buckets[r.choice(population)]);g=r.choice(fam[f]);j=train_groups[g];u=r.choice(j);v=r.choice(j);a.append(u);b.append(v)
        batch=np.array(a+b);z=T[batch].to(device);t=target[batch].to(device);sig=sign[batch].to(device);q=forward(z);n=len(a);delta=t[:n]-t[n:]
        if kind in ('wide','continued','revised','outcome'):
            loss=C.neural_loss(torch,q[0],q[1],t,beta=1.,aux_weight=.25)
            if kind=='revised':
                loss=loss+fn.smooth_l1_loss(q[0][:n]-q[0][n:],delta)
                nonzero=sig!=1;zero=sig==1
                if nonzero.any():loss=loss+.25*fn.softplus(-t[nonzero].sign()*q[0][nonzero]).mean()
                if zero.any():loss=loss+.25*fn.smooth_l1_loss(q[0][zero],t[zero])
        elif kind=='separate':loss=fn.cross_entropy(q[0],sig)+fn.smooth_l1_loss(q[1],t.abs())
        elif kind=='pairwise':
            diff=q[0][:n]-q[0][n:];mask=delta.abs()>1e-8;loss=fn.softplus(-delta[mask].sign()*diff[mask]).mean() if mask.any() else (diff**2).mean()
            if (~mask).any():loss=loss+.1*(diff[~mask]**2).mean()
        elif multi:loss=fn.smooth_l1_loss(q,target_metrics[batch].to(device))
        else:loss=fn.smooth_l1_loss(q[0],t)+fn.cross_entropy(q[1],sig)+.5*fn.smooth_l1_loss(q[2],t.abs())+.5*fn.smooth_l1_loss(q[0][:n]-q[0][n:],delta)
        need(bool(torch.isfinite(loss)),'NONFINITE_TRAIN_LOSS');opt.zero_grad(set_to_none=True);loss.backward();nn.utils.clip_grad_norm_(net.parameters(),1.);opt.step()
    need(beststate is not None,'NO_SELECTED_STATE');net.load_state_dict(beststate);save(best,{'binding':binding,'net':beststate,'step':beststep,'kind':kind,'inputWidth':width});report={'kind':kind,'sessionSeconds':time.monotonic()-started,'parameters':sum(p.numel() for p in net.parameters()),'bestStep':beststep,'history':history,'checkpoint':str(best),'sha256':sha(best),'absolute':absolute,'splits':{}}
    for split in ('exam','regression'):
        ii=indices(rows,split)
        if strategic or multi:ii=np.array([i for i in ii if 'truth' in rows[i]],dtype=int)
        report['splits'][split]=evaluate(ii)
    write(root/'report.json',report);return report
def run(a):
    from tools import nanojev_sc08b_gs03 as D
    from tools import nanojev_qwen_c0_compressive_train as C
    root=a.root.resolve();parent=a.screen_from.resolve();campaigns=a.campaigns.resolve();gs03=a.gs03.resolve();p=D.R.ReplayStore(campaigns).plan;ref=p['headIdentity'];gamer=Path(ref['run']);historical_path=gamer/'certified_pairs.jsonl';need(historical_path.exists() and sha(historical_path)==ref['dataset_sha256'],'ORIGINAL_DATASET_DRIFT')
    for src in (campaigns,gs03,gamer,parent):need(root!=src and root not in src.parents and src not in root.parents,'OUTPUT_MUST_BE_SEPARATE')
    with D.H.lock(parent), D.H.lock(root):
        try:
            parent_plan,parent_rows,parent_receipt=source_parent(parent)
            need(parent_plan['headIdentity']==ref and parent_plan['campaignPlan']==digest(p) and parent_plan['gs03Plan']==sha(gs03/'plan.json') and parent_plan['gs03ReportSHA']==sha(gs03/'report.json') and parent_plan['ai16PlanSHA']==sha(Path(p['ai16Plan'])) and parent_plan['context']==p['context'] and parent_plan['device']==p['device'] and parent_plan['threads']==p['threads'],'PARENT_EXPERIMENT_DRIFT')
            plan={'schema':SCHEMA,'seed':a.seed,'caps':CAPS,'quotas':QUOTAS,'evaluationSteps':list(STEPS),'steps':a.steps,'batch_groups':a.batch_groups,'device':p['device'],'threads':p['threads'],'context':p['context'],'headIdentity':ref,'campaignPlan':digest(p),'gs03Plan':sha(gs03/'plan.json'),'gs03ReportSHA':sha(gs03/'report.json'),'ai16PlanSHA':sha(Path(p['ai16Plan'])),'parentPlan':digest(parent_plan),'parentDeckSHA':parent_receipt['sha256'],'parentPath':str(parent),'sources':{**A.sources(),'GS03A1':sha(__file__)},'conditioning':'NONE_EMPTY_TOKEN_SEQUENCE','qualification':'SMALL_SCREEN_NOT_PRODUCTION_ADMISSION'}
            seal(root/'plan.json',plan);path=root/'deck.json';receipt=root/'deck-receipt.json'
            if receipt.exists():need(sha(path)==read(receipt)['sha256'] and read(receipt)['plan']==digest(plan),'DECK_DRIFT');rows=read(path)
            else:
                rows=select_screen(parent_rows,a.seed);write(path,rows);write(receipt,{'sha256':sha(path),'plan':digest(plan)})
            audit=deck_audit(rows);write(root/'prepare-report.json',{'status':'COMPLETE','audit':audit,'coverage':coverage(rows),'hardRowCaps':CAPS,'modelCallsUpperBound':2*audit['uniquePrompts'],'parentUniquePrompts':len({r['prompt'] for r in parent_rows}),'qualification':plan['qualification'],'trainingStepsPerArm':a.steps,'evaluationSteps':list(STEPS)});log('PREPARED',audit['counts'],'unique',audit['uniquePrompts'],'capture upper bound',2*audit['uniquePrompts'])
            if a.stage=='prepare':return
            os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';ctx,_=D.B.native_head(SimpleNamespace(device=p['device'],threads=p['threads'],ai16_plan=Path(p['ai16Plan'])))
            with ctx as head:
                need(D.U.configure(head,p['context'],1)==p['execution'],'EXECUTION_DRIFT');features,native=cache_capture(head,rows,root,plan,parent,parent_rows,parent_plan);initial={k:v.detach().cpu().clone() for k,v in head.net.state_dict().items()};torch=head.torch
            # Release frozen model before training. References must be dropped explicitly.
            del head,ctx
            import gc;gc.collect()
            if torch.cuda.is_available():torch.cuda.empty_cache()
            if a.stage=='capture':return
            y=np.array([r['target'] for r in rows]);tr=indices(rows,'train');dv=indices(rows,'dev');report={'schema':SCHEMA,'status':'COMPLETE','planHash':digest(plan),'qualification':plan['qualification'],'audit':audit,'arms':{},'representations':{},'controls':{}}
            def evaluate(p,absolute=True):return {s:metrics(rows,indices(rows,s),p[indices(rows,s)],absolute=absolute) for s in ('dev','exam','regression')}
            report['controls']['nativeWide']=evaluate(native)
            prior=read(gs03/'report.json');need(prior['status']=='COMPLETE' and prior['planHash']==D.R.envelope(gs03/'plan.json')['binding'],'GS03_REPORT_DRIFT');report['controls']['historicalGS03']={k:v['summary'] for k,v in prior['arms'].items()}
            report['controls']['randomStrategic']={}
            for split in ('exam','regression'):
                rr=[]
                for j in groups(rows,split).values():
                    if 'truth' not in rows[j[0]]:continue
                    t=np.array([rows[i]['truth'] for i in j]);c=[rows[i]['metrics']['minCapitals'] for i in j];g=[rows[i]['metrics']['minTerritory'] for i in j];rr.append({'regret':float(t.max()-t.mean()),'capitalLossProbability':float(np.mean(np.array(c)<max(c))),'territoryLossProbability':float(np.mean(np.array(g)<max(g)))})
                report['controls']['randomStrategic'][split]={'positions':len(rr),'expectedRegret':float(np.mean([r['regret'] for r in rr])),'expectedAvoidableCapitalLossPositions':sum(r['capitalLossProbability'] for r in rr),'expectedAvoidableTerritoryLossPositions':sum(r['territoryLossProbability'] for r in rr)}
            report['controls']['exactArithmeticStrategic']={s:metrics(rows,np.array([i for i in indices(rows,s) if 'truth' in rows[i]]),np.array([y[i] for i in indices(rows,s) if 'truth' in rows[i]]),absolute=False) for s in ('exam','regression')}
            for mode,raw in features.items():
                scores={};report['representations'][mode]={}
                for name in FEATURES:
                    x=feature(raw,name);pr,coef=ridge(torch,x,y,tr,p['device']);d=metrics(rows,dv,pr[dv]);scores[name]=objective(d);atomic_npz(root/'readouts'/f'{mode}-{name}-ridge.npz',**coef);report['representations'][mode][name]={'devSelectionLoss':scores[name],'scores':evaluate(pr)};log('RIDGE',mode,name,round(scores[name],5))
                chosen=min(scores,key=scores.get);report['representations'][mode]['selectedByDev']=chosen
                x=feature(raw,chosen)
                for target in ('arithmetic','truth'):
                    pr,coef=strategic_centered_ridge(x,rows,target);atomic_npz(root/'readouts'/f'{mode}-{chosen}-centered-{target}.npz',coef=coef);report['arms'][mode+'-centered-'+target]={'representation':chosen,'absolute':False,'splits':{}}
                    for split in ('dev','exam','regression'):
                        ii=np.array([i for i in indices(rows,split) if 'truth' in rows[i]],dtype=int);report['arms'][mode+'-centered-'+target]['splits'][split]=metrics(rows,ii,pr[ii],absolute=False)
                pr,coef=geometric(x,y,tr);atomic_npz(root/'readouts'/f'{mode}-{chosen}-geometric.npz',**coef);report['arms'][mode+'-geometric']=evaluate(pr)
                arms=[('fresh-wide-final','wide','final_last',None),('revised-wide-final','revised','final_last',None),('separate','separate',chosen,None),('pairwise','pairwise',chosen,None),('joint','joint',chosen,None),('outcome','outcome',chosen,None),('consequences','consequences',chosen,None)]
                if chosen!='final_last':arms.append(('fresh-wide-selected','wide',chosen,None))
                if mode=='lora':arms.extend([('continued-wide','continued','final_last',initial),('continued-revised','revised','final_last',initial)])
                for label,kind,f,init in arms:
                    key=mode+'-'+label;folder=root/'training'/key;report['arms'][key]=train_arm(torch,C,feature(raw,f),rows,kind,init,folder,plan,p['device']);report['arms'][key]['representation']=f;write(root/'partial-report.json',{**report,'status':'RUNNING'});log('ARM_COMPLETE',key)
            report['coverage']=coverage(rows);report['limitations']=['Screening subset of the original sealed deck; not all 146 game families or historical regression positions are included. Whole groups retained and sampled without using targets; prior examination labels are not used for fitting. Small per-family counts are not statistical qualification.','One seed per neural arm; diagnosis, not final independent qualification.','Base adapter disabled under the same loaded checkpoint and precision; no alternative backbone trained.','Fresh synthetic prompts use distinct templates and operand regimes; certified game questions use fresh operands but existing objective families.','Strategic exam worlds and scenarios are excluded from fitting, but share the same map topology and continuation laws. Truth denotes declared responsive counterfactuals, not certain futures.','Scalar AI15 subset only: unit, symbolic, coordinate and other non-scalar answers outside scope unless their native target is numeric.','Only last token and token means at final and hidden_states[9], plus combined features; not the expensive 100-token expanded head.','Pairwise and centered readouts are relative scores, not calibrated scalar answers.','All exam results are diagnostic; Run 3 needs a new sealed examination.']
            report['artifactBytes']=sum(f.stat().st_size for f in root.rglob('*') if f.is_file());write(root/'report.json',report);log('COMPLETE',root/'report.json')
        except Exception as e:write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--campaigns',type=Path,required=True);p.add_argument('--gs03',type=Path,required=True);p.add_argument('--screen-from',type=Path,required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--stage',choices=('prepare','capture','run'),default='run');p.add_argument('--seed',type=int,default=20261210);p.add_argument('--steps',type=int,default=300);p.add_argument('--batch-groups',type=int,default=12);a=p.parse_args(argv);need(0<a.steps<=300 and a.batch_groups>0,'INVALID_SCREEN_BUDGET')
    try:run(a)
    except KeyboardInterrupt:log('INTERRUPTED',a.root);return 130
    return 0
if __name__=='__main__':raise SystemExit(main())
