"""0132: controlled attainable functional targets, exact generation and inverse reconstruction."""
from __future__ import annotations
import argparse, gc, math, time, re, os
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
import torch
from tools import nanojev_gamer_v1_trust_region_rewrite_0131 as T
L=T.L; S=T.S; need=L.need
TAG='G12_0132_PROOF'; FAMILIES=('choice','logp','margin','pres','moment','gram')
MODES={'coarse':('choice','logp','pres'),'precise':('choice','margin','pres'),'calibrated':('choice','margin','pres','moment','gram')}

def emit(k,x): print(TAG+'_'+k+' '+L.json.dumps(x,sort_keys=True,allow_nan=False),flush=True)
def norm(x):return float(x.norm())
def exact(text,answer):
    t=text.strip();a=str(answer).strip()
    if t==a:return True
    if re.fullmatch(r'[+-]?\d+(?:/\d+)?',t) and re.fullmatch(r'[+-]?\d+(?:/\d+)?',a):
        try:return Fraction(t)==Fraction(a)
        except (ValueError,ZeroDivisionError):pass
    return False

def token_metrics(z,ids):
    """Gold-vs-best non-gold margin; positive iff gold is unique greedy winner."""
    ids=torch.as_tensor(ids,device=z.device,dtype=torch.long);gold=z.gather(-1,ids[:,None]).squeeze(-1)
    v,i=z.topk(2,dim=-1);other=torch.where(i[:,0]==ids,v[:,1],v[:,0]);return gold-z.logsumexp(-1),gold-other

def deck(d,items,A):
    return [{'id':A.key(x),'prompt':x['r']['prompt'],'answer':str(x['g']['answer'])} for x in items]

def fresh():
    rows=[]
    for i in range(6):
        x=73941+317*i;z=83+17*i;y=211+19*i
        for q,v in [(f'Calculate the signed integer result of {x} + (-{x+z}).',-z),(f'What is (-{y}) - (-{z})?',z-y)]:
            rows.append({'id':L.digest(q)[:24],'prompt':q,'answer':str(v)})
    return rows

def prompt(tok,row):return L.chat(tok,row['prompt']+'\nGive only the exact answer.')

@torch.no_grad()
def generate(d,rows,budget=20):
    ans=[];pad=d.tok.pad_token_id if d.tok.pad_token_id is not None else d.tok.eos_token_id
    for row in rows:
        seq=prompt(d.tok,row);x=torch.tensor([seq],device=d.device);out=d.model.generate(input_ids=x,attention_mask=torch.ones_like(x),do_sample=False,max_new_tokens=budget,pad_token_id=pad);new=out[0,len(seq):];text=d.tok.decode(new,skip_special_tokens=True).strip();ans.append({'id':row['id'],'correct':exact(text,row['answer']),'text':text,'tokens':int(new.numel()),'budget_exhausted':int(new.numel())>=budget,'marked_correct':marked_answer(text,row['answer'])})
    return ans

def marked_answer(text,answer):
    # Diagnostic only: accept an explicitly marked final answer, never arbitrary matching numbers.
    candidates=re.findall(r"\\boxed\{([^{}]+)\}",text)
    if candidates:return exact(candidates[-1],answer)
    match=re.search(r"(?:final answer|answer)\s*(?:is|:|=)\s*([+-]?\d+(?:/\d+)?)[.\s]*$",text,re.I)
    return bool(match and exact(match.group(1),answer))

@torch.no_grad()
def forced(d,rows):
    ans=[]
    for row in rows:
        seq=prompt(d.tok,row);ids=d.tok.encode(row['answer'],add_special_tokens=False);need(bool(ids),'EMPTY_GOLD');eos=d.tok.eos_token_id;tokens=ids+([eos] if isinstance(eos,int) else []);x=torch.tensor([seq+tokens],device=d.device);z=d.model(input_ids=x,use_cache=False,return_dict=True).logits[0,len(seq)-1:len(seq)-1+len(tokens)].float();lp,ma=token_metrics(z,tokens);m=ma.cpu().tolist();ans.append({'id':row['id'],'gold_tokens':tokens,'logp':lp.cpu().tolist(),'margins':m,'answer_all_greedy':all(v>0 for v in m[:len(ids)]),'eos_greedy':None if len(tokens)==len(ids) else m[-1]>0,'first_failed_position':next((i for i,v in enumerate(m) if v<=0),None)})
    return ans

def correct(rows):return {x['id'] for x in rows if x['correct']}
def gains(rows,base):return sorted(correct(rows)-correct(base))
def losses(rows,base):return sorted(correct(base)-correct(rows))

class Measure:
    """Same prompt and answer tokens for teacher and inverse, with shared original scales."""
    def __init__(self,d,m,fit):
        self.d=d;self.blocks=[];self.ref=[];self.scales=[];self.segments=[]
        offset=0
        for b in m.blocks:
            if b.kind=='answer':
                # 0129 constructs the same chat prompt; verify every prefix below.
                def raw(call,b=b):
                    z=call(input_ids=b.x,attention_mask=b.mask,use_cache=False,return_dict=True).logits.float();lp=[];ma=[]
                    for i,(start,ids) in enumerate(b.answers):
                        p,q=token_metrics(z[i,start-1:start-1+len(ids)],ids);lp.append(p);ma.append(q)
                    return {'logp':torch.cat(lp),'margin':torch.cat(ma)}
                for i,(start,ids) in enumerate(b.answers):
                    row=fit[offset];need(b.x[i,:start].cpu().tolist()==prompt(d.tok,row),'ANSWER_PROMPT_DRIFT');need(ids[:len(d.tok.encode(row['answer'],add_special_tokens=False))]==d.tok.encode(row['answer'],add_special_tokens=False),'ANSWER_TOKEN_DRIFT');offset+=1
            elif b.kind=='choice':
                def raw(call,b=b):return {'choice':b.raw(call,('acq',))['acq']}
            else:
                def raw(call,b=b):return b.raw(call,('pres','moment','gram'))
            self.blocks.append(raw)
            with torch.no_grad():self.ref.append(raw(d.model))
        need(offset==len(fit),'FIT_ALIGNMENT')
        counts={k:sum(v[k].numel() for v in self.ref if k in v) for k in FAMILIES};need(all(counts.values()),'EMPTY_FAMILY')
        self.counts=counts
        for z in self.ref:
            self.scales.append({k:(torch.full_like(v,(2. if k=='pres' else 1.)/math.sqrt(counts[k]))/v.abs().clamp_min(.5) if k in ('moment','gram') else torch.full_like(v,(2. if k=='pres' else 1.)/math.sqrt(counts[k]))) for k,v in z.items()})
    def bind(self,groups,extra=None):
        # Avoid hidden-state instrumentation for output-only arms; raw preservation block is
        # shared across arms, including poles, for consistent coordinates.
        fs=[];mask=[];offset=0;extra=extra or {}
        for raw,z,s in zip(self.blocks,self.ref,self.scales):
            keys=[k for k in groups if k in z]
            if not keys:continue
            def f(call,raw=raw,keys=keys,s=s):
                vals=raw(call);return torch.cat([vals[k]*s[k]*extra.get(k,1.) for k in keys])
            fs.append(f)
            for k in keys:
                n=z[k].numel();mask.append((k,offset,offset+n));offset+=n
        return L.Operator(self.d.model,fs),mask
    @torch.no_grad()
    def capture(self):return [{k:v.detach().cpu().clone() for k,v in raw(self.d.model).items()} for raw in self.blocks]
    def pack(self,values,groups,extra=None):
        extra=extra or {};return torch.cat([v[k].to(self.d.device)*s[k]*extra.get(k,1.) for v,s in zip(values,self.scales) for k in groups if k in v]).double()
    def initial(self):return [{k:v.detach().cpu().clone() for k,v in z.items()} for z in self.ref]

def family(v,segments):
    return {k:math.sqrt(sum(float(v[a:b].square().sum()) for f,a,b in segments if f==k)) for k in dict.fromkeys(f for f,a,b in segments)}

def teacher_target(initial,task):
    out=[]
    for z in initial:
        q={k:v.clone() for k,v in z.items()}
        if task=='acquisition':
            if 'margin' in z:q['margin']=z['margin'].clamp_min(2.)
            if 'choice' in z:q['choice']=z['choice'].clamp_min(1.)
        else:
            # Intentionally reverse all positive signed choice coordinates; no original
            # parameter displacement is ever exposed to the subsequent reconstruction.
            if 'choice' in z:q['choice']=torch.where(z['choice']>0,torch.full_like(z['choice'],-2.),z['choice'])
        out.append(q)
    return out

def cleanup(device):
    gc.collect()
    if device=='cuda':torch.cuda.empty_cache()

def guard(d,c,baseline,prior,limit):
    return L.fit_guard(c.A,d,baseline,prior,limit)

def inverse_direction(op,r,radius,krylov):
    Q,Y=S.basis(lambda u:S.kernel(op,u),r,torch.ones_like(r),krylov)
    B,geo=T.geometry(Q,Y);z,kkt=T.trust(Y.cpu()@B,r.cpu(),radius);u=(Q.cpu()@B@z).to(r.device);step=op.jt(u.float());wn=L.vnorm(step);need(wn>0 and math.isfinite(wn),'ZERO_INVERSE');scale=min(1.,radius/wn);pred=op.j(step).double()*scale
    proj=Y.cpu()@B@z;err=norm(pred.cpu()-proj)/max(norm(proj),1e-12);need(err<=.05,'INDEPENDENT_OPERATOR_MISMATCH:'+str(err))
    return step,scale,pred,{'rank':geo['rank'],'products':Q.shape[1],'kkt':kkt,'operator_relative_error':err,'norm':wn}

def optimize(d,c,M,groups,target_values,base_fit,base_exact,a,mode,extra=None,damage=False):
    """Solver sees current weights, measurement targets, and current-parent snapshots only."""
    op,seg=M.bind(groups,extra);target=M.pack(target_values,groups,extra);initial_residual=target-op.values().double();hist=[];prior=base_fit;previous_exact=base_exact
    count=a.teacher_steps if mode=='reference' else a.steps;radius=a.teacher_radius if mode=='reference' else a.radius
    for i in range(count):
        before=op.values().double();r=target-before;rn=norm(r)
        if rn<=1e-7:break
        if mode=='reference':
            step=op.jt(r.float());wn=L.vnorm(step);need(wn>0 and math.isfinite(wn),'ZERO_REFERENCE_GRADIENT');sc=radius/wn;prediction=None;info={'gradient_norm':wn}
        else:step,sc,prediction,info=inverse_direction(op,r,radius,a.krylov)
        parent=L.Snapshot(d.ps);trials=[];selected=None
        try:
            for alpha in (1.,.5,.25,.125):
                parent.move(step,sc*alpha);after=op.values().double();rem=target-after;ratio=norm(rem)/rn;rec={'alpha':alpha,'ratio':ratio,'families':family(rem,seg),'prediction_error':None if prediction is None else norm(after-before-alpha*prediction),'guard':None,'accepted':False}
                if ratio<1-1e-6:
                    if damage:
                        state=c.A.state(d,'fit',gen=True);g=c.A.graph_state(d)['review'];p=state['preservation'];ok=not p['lost'] and p['mean_kl']<=a.max_kl and g['passed'];detail={'kl':p['mean_kl'],'preservation_lost':p['lost'],'g1_pass':g['passed']}
                    else:ok,state,detail=guard(d,c,base_fit,prior,a.max_kl)
                    exact_rows=generate(d,a.fit_rows);rec['guard']=detail;rec['exact_correct']=len(correct(exact_rows));rec['exact_lost']=losses(exact_rows,previous_exact);rec['accepted']=bool(ok and (damage or not rec['exact_lost']))
                    if rec['accepted']:
                        rec['movement']=parent.diff();rec['accepted']=rec['movement']['l2']<=radius*alpha*1.01
                        if rec['accepted']:prior=state;previous_exact=exact_rows;selected=rec
                trials.append(rec);emit('TRIAL',{'mode':mode,'step':i+1,**{k:v for k,v in rec.items() if k!='movement'}})
                if selected:break
            if selected is None:parent.restore();radius*=.5
            else:radius=min(a.max_radius,radius*1.25)
        except BaseException:parent.restore();raise
        finally:del parent,step;cleanup(a.device)
        hist.append({'step':i+1,'before':rn,'solver':info,'trials':trials,'selected':selected,'next_radius':radius})
        if mode=='reference':
            if damage and (set(x['id'] for x in base_fit['choice'] if x['correct'])-set(x['id'] for x in prior['choice'] if x['correct'])):break
            if not damage and len(gains(previous_exact,base_exact))>=min(2,max(1,len(base_exact)-len(correct(base_exact)))):break
        if radius<1e-6:break
    final_residual=target-op.values().double();return {'history':hist,'initial_family_residuals':family(initial_residual,seg),'initial_residual_norm':norm(initial_residual),'final_residual_norm':norm(final_residual),'final_ratio':norm(final_residual)/max(norm(initial_residual),1e-30),'final_family_residuals':family(final_residual,seg),'fit_exact':generate(d,a.fit_rows),'fit_state':c.A.state(d,'fit',gen=True),'state_sha256':c.A.state_hash(d.ps)}

def calibration(M,source,target):
    # Normalize each pole family relative to observed source->attainable-target movement.
    # Bounded, declared floor prevents amplifying near-zero FP32 noise. Not a hard constraint.
    delta=M.pack(target,FAMILIES)-M.pack(source,FAMILIES);_,seg=M.bind(FAMILIES);n=family(delta,seg);base=max(n['choice'],n['margin'],.01);return {k:min(1000.,base/max(n[k],.001)) for k in ('moment','gram')},n

def evaluate(d,c,a,base=None):
    hist=c.A.observe(d);rows={k:generate(d,v) for k,v in [('fit',a.fit_rows),('dev',a.dev_rows),('fresh',a.fresh_rows)]};long={k:generate(d,v,a.long_budget) for k,v in [('dev',a.dev_rows),('fresh',a.fresh_rows)]};q={'historical':hist,'strict':rows,'long_strict':long,'forced':{k:forced(d,v) for k,v in [('fit',a.fit_rows),('dev',a.dev_rows),('fresh',a.fresh_rows)]}}
    if base is not None:q['historical_safety']=c.A.safety(hist,base['historical'],a.max_kl);q['changes']={k:{'gained':gains(v,base['strict'][k]),'lost':losses(v,base['strict'][k])} for k,v in rows.items()}
    return q

def compare(task,baseline,reference,source,score):
    result={}
    for split in ('fit','dev','fresh'):
        if task=='acquisition':wanted=correct(reference['strict'][split])-correct(source['strict'][split]);observed=correct(score['strict'][split])-correct(source['strict'][split])
        else:wanted=correct(baseline['strict'][split])-correct(source['strict'][split]);observed=correct(score['strict'][split])-correct(source['strict'][split])
        result[split]={'wanted':sorted(wanted),'recovered':sorted(wanted&observed),'other_gains':sorted(observed-wanted),'lost_original':losses(score['strict'][split],baseline['strict'][split])}
        if split!='fresh':
            def choice(q):return {x['id'] for x in q['historical'][split]['choice'] if x['correct']}
            w=choice(reference if task=='acquisition' else baseline)-choice(source);v=choice(score)-choice(source);result[split]['choice_wanted']=sorted(w);result[split]['choice_recovered']=sorted(w&v);result[split]['choice_lost_original']=sorted(choice(baseline)-choice(score))
    safe=not score['historical_safety'] and all(not v['lost_original'] for v in result.values());fit=result['fit'];dev=result['dev'];fresh=result['fresh'];fit_pass=bool(fit['wanted'] and set(fit['wanted'])==set(fit['recovered']));heldout=bool((dev['wanted'] or fresh['wanted']) and all(set(v['wanted'])==set(v['recovered']) for v in (dev,fresh)))
    if task=='recovery':
        fit_pass=fit_pass or bool(fit['choice_wanted'] and fit['choice_wanted']==fit['choice_recovered']);heldout=heldout or bool(dev['choice_wanted'] and dev['choice_wanted']==dev['choice_recovered'])
    return {'splits':result,'preserved':safe,'fit_reconstruction':fit_pass,'heldout_reconstruction':heldout,'fresh_transfer':bool(fresh['wanted'] and fresh['wanted']==fresh['recovered']),'pass':safe and fit_pass and heldout}

def context(a):
    root=Path(a.root).resolve();b=SimpleNamespace(**vars(a));b.output=None;b.krylov=8;b.probes=2;b.radii=[.00025,.0005,.001];b.verify_radius=.001;b.damping=.001;b.batch=2;b.max_kl=.1;lb,c,old,identity=T.context(b);p=L.read(old/'result.json');need(p['status']=='TRUST_REGION_BAKEOFF_COMPLETE' and p['reference_restored'] and not p['confirmation_accessed'] and not p['production_modified'],'0131_NOT_VALID');need(p['identity']==L.digest(identity) and p['fit_lock_sha256']==L.sha(old/'fit-lock.json') and p['reference_sha256']==L.sha(old/'reference.json'),'0131_RECEIPT_DRIFT');lb.batch=a.batch;lb.max_kl=a.max_kl;out=Path(a.output).resolve() if a.output else root/('g1-g2-controlled-rewrite-0132-'+a.task);need(out.parent==root and out.name.startswith('g1-g2-controlled-rewrite-0132'),'OUTPUT_SCOPE');ident={'source':L.sha(__file__),'parent':L.sha(old/'result.json'),'parent_identity':p['identity'],'config':{k:getattr(a,k) for k in ('task','device','batch','steps','teacher_steps','radius','teacher_radius','max_radius','krylov','long_budget','max_kl')},'fresh_digest':L.digest(fresh()),'research_only':True,'confirmation_unused':True};return lb,c,out,ident

def live(a,b,c,out,ident):
    need(not out.exists() or not any(out.iterdir()) or (out/'identity.json').exists(),'OUTPUT_NOT_OURS');L.lock(out/'identity.json',ident)
    if (out/'result.json').exists():emit('REUSED',{'status':L.read(out/'result.json')['status'],'report':str(out/'result.json')});return
    d,m=L.setup(b,c);a.fit_rows=deck(d,d.train,c.A);a.dev_rows=deck(d,d.dev,c.A);a.fresh_rows=fresh();need(not {v['prompt'] for v in a.fresh_rows}&{x['r']['prompt'] for deck_ in (d.train,d.dev,d.pres,d.dp) for x in deck_},'FRESH_COLLISION');L.lock(out/'deck.json',{'fit':a.fit_rows,'dev':a.dev_rows,'fresh':a.fresh_rows});original=L.Snapshot(d.ps);h=c.A.state_hash(d.ps);M=Measure(d,m,a.fit_rows);del m;initial=M.initial();baseline=evaluate(d,c,a);base_fit=baseline['historical']['fit'];base_exact=baseline['strict']['fit'];need(not base_fit['preservation']['lost'] and baseline['historical']['g1']['review']['passed'],'BASE_GUARD');emit('BASELINE',{'strict':{k:len(correct(v)) for k,v in baseline['strict'].items()},'long_strict':{k:len(correct(v)) for k,v in baseline['long_strict'].items()},'long_marked_correct':{k:sum(x['marked_correct'] for x in v) for k,v in baseline['long_strict'].items()},'forced_answer_all_greedy':{k:sum(x['answer_all_greedy'] for x in v) for k,v in baseline['forced'].items()}});L.atomic(out/'baseline.json',baseline);report={'identity':L.digest(ident),'task':a.task,'arms':{},'confirmation_accessed':False,'production_modified':False,'certification':False};source_snap=original
    try:
        task=a.task;tg=teacher_target(initial,task);g=('choice','margin','pres') if task=='acquisition' else ('choice','pres');ref=optimize(d,c,M,g,tg,base_fit,base_exact,a,'reference',damage=task=='recovery');target_now=M.capture();L.atomic(out/'reference-fit.json',ref);refeval=evaluate(d,c,a,baseline);L.atomic(out/'reference-eval.json',refeval)
        if task=='acquisition':
            qualified=bool(gains(ref['fit_exact'],base_exact)) and not refeval['historical_safety'] and all(not losses(refeval['strict'][k],baseline['strict'][k]) for k in ('fit','dev','fresh'));source=baseline;desired=target_now;source_values=initial;original.restore();need(c.A.state_hash(d.ps)==h,'ORIGINAL_RESTORE')
        else:
            good=lambda q:{x['id'] for x in q['choice'] if x['correct']};qualified=bool(good(base_fit)-good(ref['fit_state']));source=refeval;desired=initial;source_values=target_now;source_snap=L.Snapshot(d.ps)
        report['reference_qualified']=qualified;report['reference_state_sha256']=ref['state_sha256'];report['reference_changes']=refeval['changes'];emit('REFERENCE',{'qualified':qualified,'changes':refeval['changes'],'historical_safety':refeval['historical_safety'],'choice_fit_before':sum(x['correct'] for x in base_fit['choice']),'choice_fit_after':sum(x['correct'] for x in ref['fit_state']['choice'])})
        if not qualified:report['status']='BLOCKED_NO_QUALIFIED_REFERENCE'
        elif task=='acquisition' and not any(gains(refeval['strict'][k],baseline['strict'][k]) for k in ('dev','fresh')):
            # A fit-only teacher can still test reproduction, but cannot prove held-out transfer.
            report['reference_scope']='FIT_ONLY'
        else:report['reference_scope']='FIT_AND_DIAGNOSTIC' if task=='acquisition' else 'CONTROLLED_DAMAGE'
        if qualified:
            extra,delta=calibration(M,source_values,desired);report['calibration']={'pole_scales':extra,'target_delta_family_norms':delta};L.lock(out/'target-measurements.json',{'coordinates':[{k:v.tolist() for k,v in z.items()} for z in desired],'source_state_sha256':c.A.state_hash(d.ps),'reference_sha256':ref['state_sha256'] if task=='acquisition' else h,'scales':extra});del target_now,ref
            # Lock every endpoint before scoring any reconstruction. Only student
            # checkpoints are written. Reference weights/update vectors are never saved.
            receipts={};source_hash=c.A.state_hash(d.ps)
            for mode,groups in MODES.items():
                source_snap.restore();need(c.A.state_hash(d.ps)==source_hash,'SOURCE_RESTORE');fit=optimize(d,c,M,groups,desired,source['historical']['fit'],source['strict']['fit'],a,mode,extra if mode=='calibrated' else None)
                folder=out/'arms'/mode;folder.mkdir(parents=True,exist_ok=True);ck=folder/'student.pt';tmp=ck.with_suffix('.tmp');torch.save(tuple(p.detach().cpu() for p in d.ps),tmp);os.replace(tmp,ck);fit['checkpoint_sha256']=L.sha(ck);L.atomic(folder/'fit.json',fit);receipts[mode]={'fit_sha256':L.sha(folder/'fit.json'),'checkpoint_sha256':fit['checkpoint_sha256'],'state_sha256':fit['state_sha256']};emit('FIT_LOCKED',{'mode':mode,'fit_exact':len(correct(fit['fit_exact'])),'state_sha256':fit['state_sha256']});source_snap.restore();cleanup(a.device)
            L.atomic(out/'fit-lock.json',{'identity':L.digest(ident),'target_sha256':L.sha(out/'target-measurements.json'),'source_sha256':source_hash,'arms':receipts});report['fit_lock_sha256']=L.sha(out/'fit-lock.json')
            for mode in MODES:
                folder=out/'arms'/mode;ck=folder/'student.pt';receipt=receipts[mode];need(L.sha(ck)==receipt['checkpoint_sha256'] and L.sha(folder/'fit.json')==receipt['fit_sha256'],'ENDPOINT_TAMPER');weights=torch.load(ck,map_location='cpu',weights_only=True);need(len(weights)==len(d.ps),'ENDPOINT_SHAPE')
                with torch.no_grad():
                    for p,w in zip(d.ps,weights):need(p.shape==w.shape and p.dtype==w.dtype,'ENDPOINT_TENSOR');p.copy_(w)
                del weights;need(c.A.state_hash(d.ps)==receipt['state_sha256'],'ENDPOINT_REPLAY');score=evaluate(d,c,a,baseline);cmp=compare(task,baseline,refeval,source,score);L.atomic(folder/'evaluation.json',{'fit_sha256':receipt['fit_sha256'],'score':score,'comparison':cmp});report['arms'][mode]=cmp;emit('EVAL',{'mode':mode,**cmp});source_snap.restore();need(c.A.state_hash(d.ps)==source_hash,'SOURCE_RESTORE');cleanup(a.device)
            passed=[v for v in report['arms'].values() if v['pass']]
            if passed:report['status']='PASS_CONTROLLED_RECOVERY' if task=='recovery' else ('PASS_CONTROLLED_FUNCTIONAL_RECONSTRUCTION' if any(v['fresh_transfer'] for v in passed) else 'PASS_HISTORICAL_DIAGNOSTIC_RECONSTRUCTION')
            else:report['status']='FIT_ONLY_REFERENCE_NO_TRANSFER_PROOF' if report.get('reference_scope')=='FIT_ONLY' else 'RECONSTRUCTION_NOT_ESTABLISHED'
    finally:original.restore();need(c.A.state_hash(d.ps)==h,'FINAL_REFERENCE_RESTORE')
    report['reference_restored']=True;L.atomic(out/'result.json',report);emit('RESULT',{'status':report['status'],'reference_qualified':report['reference_qualified'],'pass_arms':[k for k,v in report['arms'].items() if v['pass']],'report':str(out/'result.json')})

def selftest(device):
    z=torch.tensor([[1.,3.,2.],[4.,1.,0.]],device=device);lp,m=token_metrics(z,[1,2]);need(torch.allclose(m,torch.tensor([1.,-4.],device=device)),'TOKEN_MARGIN');need(torch.allclose(lp,z.log_softmax(-1)[torch.arange(2,device=device),torch.tensor([1,2],device=device)]),'TOKEN_LOGP');need(marked_answer(r'The result is \boxed{-4}','-4') and not marked_answer('There is a -4 somewhere','-4'),'MARKED_DIAGNOSTIC');need(exact(' -4 ','-4') and exact('2/4','1/2') and not exact('Answer: -4','-4'),'STRICT_SCORE')
    # Top-k margin must support the actual streamed forward/reverse derivative path.
    mm=torch.nn.Linear(3,3).to(device);xx=torch.randn(2,3,device=device);mop=L.Operator(mm,[lambda call:token_metrics(call(xx),[0,1])[1]]);u=torch.tensor([.2,.5],device=device);v=mop.jt(u);j=mop.j(v);need(abs(float(u@j)-L.vnorm(v)**2)<1e-5,'MARGIN_ADJOINT');del mm,mop,v
    torch.manual_seed(1322026);net=torch.nn.Sequential(torch.nn.Linear(3,4),torch.nn.Tanh(),torch.nn.Linear(4,2)).to(device);x=torch.randn(5,3,device=device);op=L.Operator(net,[lambda call:call(x).flatten()]);ss=L.Snapshot(op.ps);y=op.values().double();step=tuple(torch.randn_like(p) for p in op.ps);ss.move(step,.002/L.vnorm(step));target=op.values().double();ss.restore();del step
    for _ in range(4):
        r=target-op.values().double();d,sc,pred,info=inverse_direction(op,r,.01,6);parent=L.Snapshot(op.ps);parent.move(d,sc);need(norm(target-op.values().double())<norm(r),'NONLINEAR_CONTRACTION');del d,parent
        if norm(target-op.values().double())<1e-5:break
    need(norm(target-op.values().double())<.02*norm(target-y),'CONTROLLED_RECONSTRUCTION');ss.restore();need(norm(op.values().double()-y)==0,'RESTORE');emit('SELFTEST',{'device':device,'strict_generation_score':True,'gold_token_margin':True,'independent_operator':True,'known_attainable_nonlinear_target':True,'restoration':True,'live_qwen':False})

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','selftest','run'));p.add_argument('--device',choices=('cpu','cuda'));p.add_argument('--task',choices=('acquisition','recovery'),default='acquisition');p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');p.add_argument('--batch',type=int,default=2);p.add_argument('--teacher-steps',type=int,default=12);p.add_argument('--steps',type=int,default=4);p.add_argument('--teacher-radius',type=float,default=.003);p.add_argument('--radius',type=float,default=.003);p.add_argument('--max-radius',type=float,default=.01);p.add_argument('--krylov',type=int,default=4);p.add_argument('--long-budget',type=int,default=128);p.add_argument('--max-kl',type=float,default=.1);a=p.parse_args();a.device=a.device or ('cpu' if a.command=='selftest' else 'cuda');need(a.device!='cuda' or torch.cuda.is_available(),'CUDA_REQUIRED');need(a.batch>=1 and a.teacher_steps>=1 and a.steps>=1 and a.krylov>=2 and 0<a.radius<=a.max_radius<=.025 and 0<a.teacher_radius<=a.max_radius and 20<a.long_budget<=512 and 0<a.max_kl<=.1,'CONFIG')
    if a.command=='selftest':selftest(a.device);return
    need(a.device=='cuda','LIVE_CUDA_REQUIRED');b,c,out,ident=context(a)
    if a.command=='audit':emit('AUDIT',{'ready':True,'identity':ident,'output':str(out),'modes':MODES,'maximum_kernel_products':len(MODES)*a.steps*a.krylov,'student_checkpoint_bytes_estimate':3*596049920*4,'teacher_weight_access_by_solver':False,'confirmation_unused':True});return
    live(a,b,c,out,ident)
if __name__=='__main__':main()
