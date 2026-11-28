"""0126: full-dimensional directional reconstruction and paired correction forensics.
Research only. Uses immutable 0124 reference and completed 0125 evidence.
"""
from __future__ import annotations
import argparse, gc, hashlib, json, math, re, subprocess, sys, time
from pathlib import Path
from types import SimpleNamespace
import torch
from torch.nn import functional as F

TAG='G12_0126_ATLAS'; MODULE='tools.nanojev_gamer_v1_correction_atlas_0126'
ARMS=('A_joint_control','B_adaptive_weight','C_margin_constraints','D_projected','E_multidirection_fuzz','F_targeted_g1','G_combined')
SEED=1262026
R=Q=None

def parents():
    global R,Q
    if Q is None:
        from tools import nanojev_gamer_v1_rewrite_radius_0125 as q
        Q=q;R=q.R
    return Q,R

def need(x,msg):
    if not x:raise RuntimeError(TAG+'_'+msg)
def emit(k,v):print(TAG+'_'+k+' '+json.dumps(v,sort_keys=True,allow_nan=False),flush=True)
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()
def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def imm(p,v):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():need(read(p)==v,'IMMUTABLE_'+str(p));return
    import os,tempfile
    fd,t=tempfile.mkstemp(dir=p.parent,suffix='.tmp')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(v,f,sort_keys=True,indent=2,allow_nan=False)
        os.replace(t,p)
    finally:
        if os.path.exists(t):os.unlink(t)

def context(a):
    Q,R=parents();root=Path(a.root).resolve();prev=root/'g1-g2-rewrite-radius-0125';i=read(prev/'identity.json');pa=SimpleNamespace(root=str(root),output=str(prev),device=a.device,steps=i['steps'],max_radii=i['max_radii'],max_kl=i['max_kl']);p=Q.context(pa);need(p[2]==i,'0125_IDENTITY');Q.valid_identity(p);sel=Q.validate_selection(p);res=read(prev/'result.json');need(res['identity']==R.digest(i) and res['status']=='NO_SAFE_IMPROVING_CANDIDATE' and res['winner'] is None and sel['winner'] is None and res['confirmation'] is None and not res['production_modified'] and not res['certification'],'0125_NOT_NEGATIVE_COMPLETE');need(not (prev/'prediction-lock.json').exists() and not (prev/'predictions.json').exists(),'CONFIRMATION_ALREADY_EXPOSED')
    out=Path(a.output).resolve() if a.output else root/'g1-g2-correction-atlas-0126';need(out.name.startswith('g1-g2-correction-atlas-0126') and out!=root and out not in root.parents and (root not in out.parents or out.parent==root),'OUTPUT_SCOPE');need(out!=prev and prev not in out.parents and out not in prev.parents,'OUTPUT_OVERLAP')
    ident={'source':sha(__file__),'0125_source':sha(Q.__file__),'0124_source':sha(R.__file__),'0125_identity':sha(prev/'identity.json'),'0125_result':sha(prev/'result.json'),'0125_selection':sha(prev/'selection.json'),'confirmation_seal':sha(prev/'confirmation'/'seal.json'),'device':a.device,'steps':a.steps,'radius':a.radius,'max_kl':a.max_kl,'repair_factor':a.repair_factor,'arms':list(ARMS),'seed':SEED,'research_only':True,'retain_deltas':a.retain_deltas,'confirmation':'unused_0125_confirmation','stage':2,'dtype':'fp32'}
    return p,out,ident

def prepare(ctx):
    _,out,i=ctx;need(not out.exists() or not any(out.iterdir()) or (out/'identity.json').exists() and read(out/'identity.json')==i,'OUTPUT_NOT_OURS');imm(out/'identity.json',i)

def dot(a,b):
    return sum(float((u.double()*v.double()).sum()) for x,y in zip(a,b) if x is not None and y is not None for u,v in zip(x.reshape(-1).split(1048576),y.reshape(-1).split(1048576)))
def norm(a):return math.sqrt(max(0.,dot(a,a)))
def unit(a):
    n=norm(a);need(math.isfinite(n),'NONFINITE_DIRECTION');return ([x.div_(n) if x is not None and n>0 else x for x in a],n)
def combine(vectors,coeff):
    out=[]
    for parts in zip(*vectors):
        y=None
        for x,c in zip(parts,coeff):
            if x is not None and c!=0:
                if y is None:y=x.mul(float(c))
                else:y.add_(x,alpha=float(c))
        out.append(y)
    return out

def grad(d,fn):
    R.clear(d.ps);value=fn();v=R.gradvec(d.ps);R.clear(d.ps);return v,value

def acqgrad(d):return grad(d,lambda:R.acquisition(d.model,d.net,2,d.train,[],d.device,d.labels,True)[0])
def klgrad(d):return grad(d,lambda:R.preservation_loss(d.model,d.pres,d.teach,d.device))

def key(item):return item['r'].get('id',item['r'].get('case_id'))
def signed(d,item):
    z=[R.logits(d.model,x,d.device) for x in item['ids']];return R.canonical(z,d.labels)*(1 if R.target(item['r'],item['g'])==0 else -1)

@torch.no_grad()
def state(d,which,gen=True):
    items=d.train if which=='fit' else d.dev;pres=d.pres if which=='fit' else d.dp;teach=d.teach if which=='fit' else d.dt
    q=Q.measure(d,which);choice=[];free=[]
    for x in items:
        m=float(signed(d,x));choice.append({'id':key(x),'margin':m,'correct':m>0})
        if gen:
            g=R.C.generate(d.model,d.tok,R.free_prompt(x['r']),d.device,None,20);free.append({'id':key(x),'correct':R.exact_generated(g['text'],x['g']['answer']),'generation':g})
    return {'loss':q['loss'],'choice':choice,'free':free,'preservation':q['preservation']}

@torch.no_grad()
def graph_state(d):
    pp=R.graph_preds(SimpleNamespace(device=d.device),d.model,d.tok,d.gnet,d.gt,d.grows);return {'review':R.graph_review(d.pctx,pp),'predictions':pp}

def observe(d):return {'fit':state(d,'fit'),'dev':state(d,'dev'),'g1':graph_state(d)}
def correct(s,split,kind):return {x['id'] for x in s[split][kind] if x['correct']}
def gained(s,base,split,kind):return correct(s,split,kind)-correct(base,split,kind)
def safety(s,base,limit,prior=None,dev=True):
    splits=('fit','dev') if dev else ('fit',);reasons=[]
    for k in splits:
        p=s[k]['preservation'];
        if p['lost']:reasons.append(k+'_lost_preservation')
        if p['mean_kl']>limit:reasons.append(k+'_kl')
        for mode in ('choice','free'):
            if correct(base,k,mode)-correct(s,k,mode):reasons.append(k+'_baseline_'+mode+'_lost')
            if prior is not None and correct(prior,k,mode)-correct(s,k,mode):reasons.append(k+'_prior_'+mode+'_lost')
    if not s['g1']['review']['passed']:reasons.append('g1_regression')
    return reasons

def transition(before,after,base):
    out={}
    for split in ('fit','dev'):
        b=before[split];c=after[split];pb=b['preservation'];pc=c['preservation'];kb=pb['mean_kl'];kc=pc['mean_kl'];v={'kl_before':kb,'kl_after':kc,'recovery':None if kb<=1e-12 else (kb-kc)/kb,'loss_before':b['loss'],'loss_after':c['loss'],'loss_delta':c['loss']-b['loss'],'preservation_recovered_ids':sorted(set(pb['lost'])-set(pc['lost'])),'preservation_newly_lost_ids':sorted(set(pc['lost'])-set(pb['lost']))}
        for mode in ('choice','free'):
            x=correct(before,split,mode);y=correct(after,split,mode);acq=x-correct(base,split,mode);v[mode]={'retained_ids':sorted(x&y),'lost_ids':sorted(x-y),'gained_ids':sorted(y-x),'acquired_before_ids':sorted(acq),'acquired_retained_ids':sorted(acq&y),'acquired_lost_ids':sorted(acq-y),'new_acquisition_ids':sorted(y-correct(base,split,mode)-x),'retention':len(acq&y)/len(acq) if acq else None}
        out[split]=v
    gb=before['g1']['review'];ga=after['g1']['review'];out['g1']={'lost_before':gb['lost_correct_objects'],'lost_after':ga['lost_correct_objects'],'fp_before':gb['current_fp'],'fp_after':ga['current_fp'],'pass_before':gb['passed'],'pass_after':ga['passed'],'before_details':gb.get('details',[]),'after_details':ga.get('details',[])};return out

def block(name):
    m=re.search(r'(?:^|\.)layers\.(\d+)(?:\.|$)',name)
    if m:return 'layer_'+m.group(1)
    return name.split('.')[0]+'.'+name.split('.')[1] if '.' in name else name

def features(d,ss,ga=None,gp=None):
    """Actual FP32 delta, layer energy, dot products, digest; bounded chunk memory."""
    n=0;nn=0.;ag=0.;pg=0.;layers={};h=hashlib.sha256();mx=0.
    for i,((name,p),x) in enumerate(zip(d.model.named_parameters(),ss)):
        z=p.detach().cpu().reshape(-1);x=x.reshape(-1);k=block(name);r=layers.setdefault(k,{'l2_squared':0.,'changed':0,'eligible':0,'parameter_tensors':0});r['parameter_tensors']+=1;r['eligible']+=z.numel();h.update(name.encode());g=None if ga is None or ga[i] is None else ga[i].reshape(-1);j=None if gp is None or gp[i] is None else gp[i].reshape(-1)
        for off in range(0,z.numel(),1048576):
            v=(z[off:off+1048576]-x[off:off+1048576]);w=v.double();e=float(w.square().sum());cnt=int(torch.count_nonzero(v));n+=cnt;nn+=e;r['l2_squared']+=e;r['changed']+=cnt;mx=max(mx,float(v.abs().max()));h.update(v.numpy().tobytes());
            if g is not None:ag+=float((w*g[off:off+len(w)].double()).sum())
            if j is not None:pg+=float((w*j[off:off+len(w)].double()).sum())
    total=math.sqrt(nn);an=norm(ga) if ga is not None else 0.;pn=norm(gp) if gp is not None else 0.;return {'actual_l2':total,'changed_parameters':n,'eligible_parameters':sum(x.numel() for x in ss),'max_abs':mx,'delta_sha256':h.hexdigest(),'acq_linear_delta':ag if ga is not None else None,'kl_linear_delta':pg if gp is not None else None,'acq_cosine':ag/(total*an) if an and total else None,'kl_cosine':pg/(total*pn) if pn and total else None,'layers':{k:{**v,'energy_fraction':v['l2_squared']/nn if nn else 0.} for k,v in layers.items()}}

def g1_logits(d,r):
    ids,keys,idx=R.P.token_prepare(d.tok,r['prompt'],16);h=R.P.hidden(d.model,ids,d.gnet,d.device);f,g=d.gnet.spans(h,idx.to(d.device));return d.gnet.objects(f).float()

def g1_grad(d,refs):
    def work():
        loss=0.
        for r,t in zip(d.grows,refs):
            z=g1_logits(d,r);t=t.to(z);need(z.shape==t.shape and z.requires_grad,'G1_GRADIENT_PATH');# Preserve raw object scores and original strongest-class margins.
            flat=(z-t).reshape(-1);k=min(64,flat.numel());v=flat.square().mean()+flat.abs().topk(k).values.square().mean();
            if z.ndim>=2 and z.shape[-1]>=2:
                ix=t.topk(2,dim=-1).indices;bm=t.gather(-1,ix);cm=z.gather(-1,ix);v=v+((cm[...,0]-cm[...,1])-(bm[...,0]-bm[...,1])).square().mean()
            v=v/len(refs);v.backward();loss+=float(v.detach())
        return loss
    return grad(d,work)

def margin_grad(d,before):
    # Individual worst relative margins, never use dev labels in gradient.
    base={x['id']:x for x in before['fit']['preservation']['scores']};c=[x for x in d.pres if key(x) in base and base[key(x)]['baseline_margin']>0];c.sort(key=lambda x:(0 if base[key(x)]['current_margin']<=0 else 1,base[key(x)]['current_margin']/max(.01,base[key(x)]['baseline_margin'])))
    if not c:return None,None
    x=c[0]
    def work():
        m=signed(d,x);(-m).backward();return float(-m.detach())
    v,_=grad(d,work);return v,key(x)

def coeff_project(ga,constraints):
    """Project onto simultaneous local tangent constraints using small Gram matrix."""
    if not constraints:return [1.]
    gram=torch.tensor([[dot(x,y) for y in constraints] for x in constraints],dtype=torch.float64);rhs=torch.tensor([dot(x,ga) for x in constraints],dtype=torch.float64);c=torch.linalg.pinv(gram,rtol=1e-7)@rhs;return [1.,*[-float(x) for x in c]]

def vector_response(s):
    # Scaled individual preservation KL, signed margin deficits, and graph count proxy.
    # Smooth G1 raw response is handled separately by g1_grad, not count FD.
    vals=[]
    for x in s['fit']['preservation']['scores']:
        vals.append(math.sqrt(max(0.,x['kl'])))
        if x['baseline_margin']>0:vals.append(max(0.,min(.1,.5*x['baseline_margin'])-x['current_margin']))
    return torch.tensor(vals,dtype=torch.float64)

@torch.no_grad()
def fit_response(d):
    p=Q.measure(d,'fit')['preservation'];return vector_response({'fit':{'preservation':p}})

def directional_solve(d,ss,dirs,r):
    e=fit_response(d);cols=[];probe=r*.15
    for v in dirs:
        Q.exact_restore(d.ps,ss);R.move(d.ps,v,probe);a=fit_response(d);Q.exact_restore(d.ps,ss);R.move(d.ps,v,-probe);b=fit_response(d);Q.exact_restore(d.ps,ss);cols.append((a-b)/(2*probe))
    J=torch.stack(cols,dim=1);G=J.T@J;reg=max(1e-10,float(G.diag().mean())*.001);c=torch.linalg.solve(G+reg*torch.eye(len(dirs),dtype=torch.float64),-J.T@e);c=c.clamp(-r,r);return c.tolist(),{'probe_radius':probe,'coefficients':c.tolist(),'residual_norm':float(e.norm()),'predicted_residual_norm':float((e+J@c).norm()),'residual_vector':e.tolist(),'predicted_residual_delta':(J@c).tolist(),'directions':len(dirs)}

def priority(s):
    p=s['fit']['preservation'];g=s['g1']['review'];return (len(p['lost'])+g['lost_correct_objects'],max(0,g['current_fp']-g['baseline_fp']),p['mean_kl'])

def acceptable_repair(before,after,base):
    # Compare same IDs, not just count; development remains diagnostic only.
    return all(not (correct(before,'fit',m)-correct(after,'fit',m)) for m in ('choice','free')) and after['fit']['loss']<=before['fit']['loss']+.03 and priority(after)<priority(before)

def correction_candidates(d,arm,before,ss,ga,gp,r,refs,prior_ss):
    """Yield candidate corrections; gradients computed at same no-repair state."""
    u,ng=unit([x.clone() if x is not None else None for x in gp]);v,na=unit([x.clone() if x is not None else None for x in ga]);need(na>0,'ZERO_ACQ');dirs=[];names=[]
    if ng>1e-12:dirs.append(u);names.append('preservation_kl')
    if arm=='B_adaptive_weight':
        if ng>1e-12:
            for factor in (1.,2.):yield 'weighted_kl_'+str(factor),u,-r*factor,{'kind':'gradient'}
        return
    mg,mid=margin_grad(d,before);m=None
    if mg is not None:
        m,n=unit(mg)
        if n>1e-12:dirs.append(m);names.append('margin:'+str(mid))
    if arm=='C_margin_constraints':
        if m is not None:yield 'individual_margin',m,-r,{'target':mid}
        if ng>1e-12:yield 'kl_control',u,-r,{}
        return
    if arm in ('F_targeted_g1','G_combined'):
        w,loss=g1_grad(d,refs);w,n=unit(w)
        if n>1e-12:dirs.append(w);names.append('g1_raw_logit_distillation')
        if arm=='F_targeted_g1':
            if n>1e-12:yield 'g1_targeted',w,-r,{'raw_drift_loss':loss,'proxy':'top64 raw score drift plus mean squared drift and original top-two margin distillation'}
            if m is not None:yield 'individual_margin',m,-r,{'target':mid}
            return
    if arm in ('D_projected','G_combined') and dirs:
        # Remove normal components from the actual raw acquisition displacement.
        # Constraints are linearized at the no-correction state; nonlinear test follows.
        raw=[x-y for x,y in zip(ss,prior_ss)];co=coeff_project(raw,dirs);del raw
        proj=combine(dirs,co[1:]);proj,pn=unit(proj)
        if pn>1e-10:yield 'normal_component_removal',proj,min(pn,r),{'constraints':names,'projection_coefficients':co,'normal_component_norm':pn}
        del proj
    if arm in ('E_multidirection_fuzz','G_combined') and dirs:
        # Basis spans full parameter tensors; dimension count deliberately bounded.
        basis=[*dirs,v];coef,info=directional_solve(d,ss,basis,r);f=combine(basis,coef);f,n=unit(f)
        if n>1e-12:yield 'finite_difference_reconstruction',f,min(n,r),{**info,'basis':names+['acquisition'],'coefficient_l2':n}
        del f
    if ng>1e-12:yield 'kl_control',u,-r,{}

def state_hash(ps):
    h=hashlib.sha256()
    for p in ps:
        z=p.detach().cpu().contiguous().reshape(-1)
        for c in z.split(1048576):h.update(c.numpy().tobytes())
    return h.hexdigest()

def retained_delta(path,d,ss):
    # Store exact candidate tensors, not a rounded subtract-and-add reconstruction.
    # Optional because each full state is ~2.4 GB.
    R.atomic_pt(path,{'model':d.model.state_dict()});return sha(path)

def trial_dir(ctx,arm):return ctx[1]/'arms'/arm

def valid_trial(ctx,arm):
    p=trial_dir(ctx,arm);v=read(p/'fit.json');need(v['identity']==digest(ctx[2]) and v['arm']==arm,'TRIAL_IDENTITY');base=p/v['attempt'];need(base.parent==p,'ATTEMPT_PATH');need(all(sha(base/f)==h for f,h in v['journal'].items()),'ATLAS_DRIFT');need(v['checkpoint'] is None or sha(p/'checkpoint.pt')==v['checkpoint'],'CHECKPOINT_DRIFT');return v

def no_loss(before,after,split):return all(not (correct(before,split,k)-correct(after,split,k)) for k in ('choice','free'))

def fit_rank(s):return (len(correct(s,'fit','free')),len(correct(s,'fit','choice')),-s['fit']['loss'],-s['fit']['preservation']['mean_kl'])
def dev_rank(s):return (len(correct(s,'dev','free')),len(correct(s,'dev','choice')),-s['dev']['loss'],-s['dev']['preservation']['mean_kl'])

def acquisition_direction(d,arm,prior,limit):
    ga,_=acqgrad(d);na=norm(ga);need(na>0,'ZERO_ACQUISITION_GRADIENT');gp,_=klgrad(d);np=norm(gp);weight=1.
    if arm=='B_adaptive_weight':
        # Increase penalty smoothly as preservation budget is consumed.
        ratio=prior['fit']['preservation']['mean_kl']/limit;weight=max(1.,min(32.,1.+8.*ratio*ratio))
    z=combine([ga,gp],[1.,weight]);v,n=unit(z);return v,{'acquisition_gradient_norm':na,'preservation_gradient_norm':np,'gradient_cosine':dot(ga,gp)/(na*np) if np else None,'preservation_weight':weight,'combined_norm':n}

def trial(a,ctx,arm):
    p=trial_dir(ctx,arm);p.mkdir(parents=True,exist_ok=True)
    if (p/'fit.json').exists():return valid_trial(ctx,arm)
    k=1
    while (p/f'attempt-{k:03}').exists():k+=1
    name=f'attempt-{k:03}';out=p/name;out.mkdir();d=Q.setup(a,ctx[0]);need(all(x.requires_grad and x.dtype==torch.float32 for x in d.ps),'FULL_THAW');d.gnet.eval().requires_grad_(False)
    initial=observe(d);need(not safety(initial,initial,a.max_kl),'REFERENCE_REGRESSION');prior=initial;initial_hash=state_hash(d.ps);imm(out/'initial.json',{'state':initial,'model_sha256':initial_hash});journal={'initial.json':sha(out/'initial.json')};start=time.monotonic();history=[];last_selected=None;no_progress=0;live_radius=a.radius
    with torch.no_grad():refs=[g1_logits(d,r).detach().cpu() for r in d.grows] if arm in ('F_targeted_g1','G_combined') else []
    for step in range(1,a.steps+1):
        tick=time.monotonic();ss=R.snapshot(d.ps);before_hash=state_hash(d.ps);v,acqinfo=acquisition_direction(d,arm,prior,a.max_kl);R.move(d.ps,v,-live_radius);del v;uncorrected=observe(d);raw_hash=state_hash(d.ps);raw_features=features(d,ss);raw_ss=R.snapshot(d.ps) if arm!=ARMS[0] else None
        raw_file=None
        if a.retain_deltas:
            f=out/f'step-{step:03}-uncorrected.pt';raw_file={'path':f.name,'sha256':retained_delta(f,d,ss)};journal[f.name]=raw_file['sha256']
        records=[];selected=None;best=None;best_recipe=None;best_state=None;raw_ok=not safety(uncorrected,initial,a.max_kl,prior,dev=False) and uncorrected['fit']['loss']<prior['fit']['loss']-1e-7
        if arm==ARMS[0] or raw_ok:best=uncorrected;best_recipe='no_correction';best_state=raw_hash
        if arm!=ARMS[0]:
            ga,_=acqgrad(d);gp,_=klgrad(d);na=norm(ga);ng=norm(gp)
            # Same no-repair state is restored before each candidate and before generator resumption.
            for method,direction,amount,info in correction_candidates(d,arm,uncorrected,raw_ss,ga,gp,live_radius*a.repair_factor,refs,ss):
                for scale in (1.,.25):
                    Q.exact_restore(d.ps,raw_ss);R.move(d.ps,direction,amount*scale);after=observe(d);feat=features(d,raw_ss,ga,gp);metrics=transition(uncorrected,after,initial);reasons=safety(after,initial,a.max_kl,prior,dev=False);repair_ok=acceptable_repair(uncorrected,after,initial);acq_ok=after['fit']['loss']<prior['fit']['loss']-1e-7;eligible=repair_ok and not reasons and acq_ok;cid=f'{step:03}-{len(records):02}-{method}';fhash=state_hash(d.ps);delta_file=None;fd_quality=None
                    if 'residual_vector' in info:
                        ev=torch.tensor(info['residual_vector'],dtype=torch.float64);dv=torch.tensor(info['predicted_residual_delta'],dtype=torch.float64);ratio=abs(amount*scale)/info['coefficient_l2'];actual=vector_response(after);predicted=ev+dv*ratio;fd_quality={'initial_norm':float(ev.norm()),'predicted_norm_at_actual_scale':float(predicted.norm()),'actual_norm':float(actual.norm()),'response_prediction_error_norm':float((actual-predicted).norm())}
                    if a.retain_deltas:
                        f=out/(cid+'.pt');delta_file={'path':f.name,'sha256':retained_delta(f,d,raw_ss)};journal[f.name]=delta_file['sha256']
                    rec={'id':cid,'method':method,'scale':scale,'requested_l2':abs(amount*scale),'signed_amount':amount*scale,'recipe':info,'finite_difference_quality':fd_quality,'features':feat,'before_sha256':raw_hash,'after_sha256':fhash,'after':after,'quality':metrics,'eligible_fit':eligible,'repair_improved':repair_ok,'fit_rejection_reasons':reasons+([] if repair_ok else ['not_repair_or_acquisition_lost'])+([] if acq_ok else ['no_acquisition_progress']),'state_file':delta_file};records.append(rec)
                    # Record every correction attempt before selection, including failures.
                    imm(out/(cid+'.json'),rec);journal[cid+'.json']=sha(out/(cid+'.json'))
                    if eligible and (best is None or fit_rank(after)>fit_rank(best)):
                        best=after;best_recipe=cid;best_state=fhash;selected=(direction,amount*scale)
                    Q.exact_restore(d.ps,raw_ss)
                emit('CORRECTIONS',{'arm':arm,'step':step,'method':method,'attempts':len(records),'eligible':sum(x['eligible_fit'] for x in records)})
            del ga,gp
        if best is None:
            Q.exact_restore(d.ps,ss);current=prior;decision='rollback';no_progress+=1;live_radius=max(1e-7,live_radius*.5)
        elif best_recipe=='no_correction':
            if raw_ss is not None:Q.exact_restore(d.ps,raw_ss)
            current=best;decision='no_correction';no_progress=0
        else:
            Q.exact_restore(d.ps,raw_ss);R.move(d.ps,selected[0],selected[1]);current=best;decision=best_recipe;no_progress=0
        after_hash=state_hash(d.ps);need(after_hash==(before_hash if best is None else best_state),'SELECTED_STATE_REPLAY_MISMATCH')
        # Delayed stability for last step's accepted correction (next committed model).
        stability=None if last_selected is None else {'prior_correction':last_selected['id'],'next_step':step,'retention':transition(last_selected['after'],current,initial)}
        last_selected=next((x for x in records if x['id']==decision),None)
        entry={'identity':digest(ctx[2]),'arm':arm,'step':step,'radius_used':raw_features['actual_l2'],'acquisition':acqinfo,'prior':prior,'prior_sha256':before_hash,'no_correction':uncorrected,'no_correction_sha256':raw_hash,'no_correction_features':raw_features,'no_correction_checkpoint':raw_file,'no_correction_fit_safe':raw_ok,'attempts':[x['id'] for x in records],'selected':decision,'selected_sha256':after_hash,'committed':current,'next_step_stability':stability,'seconds':time.monotonic()-tick}
        if a.retain_deltas:
            # Exact committed branch checkpoints; original remains in model cache.
            f=out/f'step-{step:03}-committed.pt';entry['committed_checkpoint']={'path':f.name,'sha256':retained_delta(f,d,ss)};journal[f.name]=entry['committed_checkpoint']['sha256']
        sf=f'step-{step:03}.json';imm(out/sf,entry);journal[sf]=sha(out/sf);history.append({'step':step,'selected':decision,'attempt_count':len(records),'fit_loss':current['fit']['loss'],'dev_loss':current['dev']['loss'],'fit_kl':current['fit']['preservation']['mean_kl'],'dev_kl':current['dev']['preservation']['mean_kl'],'dev_free':len(correct(current,'dev','free')),'fit_lost':len(current['fit']['preservation']['lost']),'dev_lost':len(current['dev']['preservation']['lost']),'g1_lost':current['g1']['review']['lost_correct_objects'],'sha256':after_hash});prior=current;emit('STEP',{'arm':arm,**history[-1],'next_radius':live_radius});del ss,raw_ss,selected,records
        gc.collect()
        if no_progress>=3:break
    final=prior;reasons=safety(final,initial,a.max_kl);improved=bool(gained(final,initial,'dev','free') or gained(final,initial,'dev','choice'));loss_improved=final['dev']['loss']<initial['dev']['loss']-1e-6;ck=None
    # Keep exact final checkpoints for all arms, even failures (one per arm).
    R.atomic_pt(p/'checkpoint.pt',{'model':d.model.state_dict()});ck=sha(p/'checkpoint.pt');v={'identity':digest(ctx[2]),'arm':arm,'attempt':name,'journal':journal,'checkpoint':ck,'initial_sha256':initial_hash,'final_sha256':state_hash(d.ps),'initial':initial,'final':final,'history':history,'safe':not reasons,'rejection_reasons':reasons,'behavioral_gain':improved,'loss_improved':loss_improved,'seconds':time.monotonic()-start};imm(p/'fit.json',v);emit('TRIAL',{'arm':arm,'safe':v['safe'],'behavioral_gain':improved,'loss_improved':loss_improved,'rejection_reasons':reasons,'checkpoint':ck,'steps':len(history),'dev_free':len(correct(final,'dev','free')),'dev_kl':final['dev']['preservation']['mean_kl']});return v

def pearson(x,y):
    if len(x)<3:return None
    a=torch.tensor(x,dtype=torch.float64);b=torch.tensor(y,dtype=torch.float64);a-=a.mean();b-=b.mean();n=float(a.norm()*b.norm());return float((a@b)/n) if n>1e-12 else None

def atlas_analysis(ctx):
    rows=[];stability=[]
    for arm in ARMS:
        tr=valid_trial(ctx,arm);p=trial_dir(ctx,arm)/tr['attempt']
        for h in tr['history']:
            q=read(p/f"step-{h['step']:03}.json")
            if q['next_step_stability'] is not None:stability.append({'arm':arm,**q['next_step_stability']})
            for cid in q['attempts']:
                r=read(p/(cid+'.json'));f=r['features'];v=r['quality']['dev'];fit=r['quality']['fit'];rows.append({'arm':arm,'step':q['step'],'id':cid,'method':r['method'],'selected':q['selected']==cid,'eligible_fit':r['eligible_fit'],'actual_l2':f['actual_l2'],'changed_parameters':f['changed_parameters'],'acq_cosine':f['acq_cosine'],'kl_cosine':f['kl_cosine'],'predicted_kl_delta':f['kl_linear_delta'],'actual_fit_kl_delta':fit['kl_after']-fit['kl_before'],'predicted_acq_delta':f['acq_linear_delta'],'actual_fit_acq_delta':fit['loss_delta'],'dev_kl_before':v['kl_before'],'dev_recovery':v['recovery'],'dev_choice_retention':v['choice']['retention'],'dev_free_retention':v['free']['retention'],'dev_acquired_choice_count':len(v['choice']['acquired_before_ids']),'dev_acquired_free_count':len(v['free']['acquired_before_ids']),'dev_choice_lost':len(v['choice']['lost_ids']),'dev_free_lost':len(v['free']['lost_ids']),'dev_loss_delta':v['loss_delta'],'finite_difference_quality':r.get('finite_difference_quality'),'g1_lost_delta':r['quality']['g1']['lost_after']-r['quality']['g1']['lost_before'],'layers':f['layers']})
    def corr(a,b,subset=rows):
        z=[(r[a],r[b]) for r in subset if r[a] is not None and r[b] is not None];return {'n':len(z),'pearson':pearson([x for x,y in z],[y for x,y in z])}
    pairs=[('predicted_kl_delta','actual_fit_kl_delta'),('predicted_acq_delta','actual_fit_acq_delta'),('actual_l2','dev_recovery'),('acq_cosine','dev_free_retention'),('kl_cosine','dev_recovery'),('dev_recovery','dev_free_retention'),('dev_recovery','dev_choice_retention'),('dev_kl_before','dev_recovery'),('actual_l2','dev_loss_delta')]
    # Within-arm/step centering: proposals share the same no-correction state.
    def centered(a,b):
        x=[];y=[];groups={}
        for r in rows:
            if r[a] is not None and r[b] is not None:groups.setdefault((r['arm'],r['step']),[]).append((r[a],r[b]))
        for z in groups.values():
            if len(z)<2:continue
            ma=sum(v for v,w in z)/len(z);mb=sum(w for v,w in z)/len(z);x.extend(v-ma for v,w in z);y.extend(w-mb for v,w in z)
        return {'n':len(x),'groups':sum(len(z)>=2 for z in groups.values()),'pearson':pearson(x,y)}
    correlations={a+'__'+b:{'pooled':corr(a,b),'within_same_parent':centered(a,b),'per_arm':{m:corr(a,b,[r for r in rows if r['arm']==m]) for m in ARMS}} for a,b in pairs}
    # A compact predictive pilot: leave-one-arm-out ridge regression, grouped by arm.
    # Predict continuous dev recovery and acquisition-loss delta independently; not used in training.
    def predict_quality(target):
        keys=('actual_l2','acq_cosine','kl_cosine','predicted_kl_delta','predicted_acq_delta','dev_kl_before');eligible=[r for r in rows if r[target] is not None and all(r[k] is not None for k in keys)];folds=[]
        for arm in ARMS:
            train=[r for r in eligible if r['arm']!=arm];test=[r for r in eligible if r['arm']==arm]
            if len(train)<max(12,len(keys)+2) or not test:continue
            X=torch.tensor([[r[k] for k in keys] for r in train],dtype=torch.float64);Y=torch.tensor([r[target] for r in train],dtype=torch.float64);T=torch.tensor([[r[k] for k in keys] for r in test],dtype=torch.float64);mu=X.mean(0);sd=X.std(0,unbiased=False).clamp_min(1e-9);X=(X-mu)/sd;T=(T-mu)/sd;X=torch.cat([torch.ones(len(X),1,dtype=X.dtype),X],1);T=torch.cat([torch.ones(len(T),1,dtype=T.dtype),T],1);reg=torch.eye(X.shape[1],dtype=X.dtype);reg[0,0]=0;w=torch.linalg.solve(X.T@X+reg,X.T@Y);pred=T@w;actual=torch.tensor([r[target] for r in test],dtype=X.dtype);folds.append({'held_out_arm':arm,'train_n':len(train),'test_n':len(test),'mae':float((pred-actual).abs().mean()),'mean_baseline_mae':float((Y.mean()-actual).abs().mean()),'prediction_correlation':pearson(pred.tolist(),actual.tolist()),'predictions':[{'id':r['id'],'actual':float(y),'predicted':float(p)} for r,y,p in zip(test,actual,pred)]})
        return {'features':list(keys),'folds':folds,'scope':'exploratory_grouped_prediction_not_independent_certification'}
    layers=sorted({k for r in rows for k in r['layers']});layer_correlations={}
    for layer in layers:
        layer_correlations[layer]={}
        for metric in ('dev_recovery','dev_free_retention','dev_choice_retention'):
            z=[(r['layers'].get(layer,{}).get('energy_fraction',0.),r[metric]) for r in rows if r[metric] is not None];layer_correlations[layer][metric]={'n':len(z),'pearson':pearson([x for x,y in z],[y for x,y in z])}
    prediction_errors={}
    for p,t in (('predicted_kl_delta','actual_fit_kl_delta'),('predicted_acq_delta','actual_fit_acq_delta')):
        z=[(r[p],r[t]) for r in rows if r[p] is not None];prediction_errors[p]={'n':len(z),'mae':sum(abs(x-y) for x,y in z)/len(z) if z else None,'sign_agreement':sum((x>0)==(y>0) for x,y in z)/len(z) if z else None}
    return {'layer_correlations':layer_correlations,'prediction_errors':prediction_errors,'attempts':len(rows),'accepted':sum(r['selected'] for r in rows),'rejected':sum(not r['selected'] for r in rows),'rows':rows,'correlations':correlations,'delayed_stability':stability,'predictive_pilot':{k:predict_quality(k) for k in ('dev_recovery','dev_loss_delta','dev_free_retention')},'interpretation':'Correlations are exploratory; proposals share parent states. Undefined acquisition retention is null, not 100%. Matched nonlinear branches support causal comparisons within each parent.'}

def selection(ctx):
    out=ctx[1];trials={m:valid_trial(ctx,m) for m in ARMS};eligible=[x for x in trials.values() if x['safe'] and x['behavioral_gain']];win=max(eligible,key=lambda x:dev_rank(x['final'])) if eligible else None;v={'identity':digest(ctx[2]),'trials':{m:sha(trial_dir(ctx,m)/'fit.json') for m in ARMS},'winner':None if win is None else {'arm':win['arm'],'checkpoint':win['checkpoint']},'confirmation_seal':ctx[2]['confirmation_seal']};imm(out/'selection.json',v);emit('SELECTED',v['winner']);return v

def validate_selection(ctx):
    v=read(ctx[1]/'selection.json');need(v['identity']==digest(ctx[2]) and v['confirmation_seal']==ctx[2]['confirmation_seal'],'SELECTION_DRIFT');need(set(v['trials'])==set(ARMS),'TRIAL_SET')
    for m,h in v['trials'].items():need(sha(trial_dir(ctx,m)/'fit.json')==h,'FIT_DRIFT');valid_trial(ctx,m)
    if v['winner']:need(v['winner']['checkpoint']==sha(trial_dir(ctx,v['winner']['arm'])/'checkpoint.pt'),'WINNER_DRIFT')
    return v

@torch.no_grad()
def predict(a,ctx):
    out=ctx[1];v=validate_selection(ctx);need(v['winner'],'NO_WINNER');lock=out/'prediction-lock.json'
    def receipt():return {'identity':digest(ctx[2]),'selection':sha(out/'selection.json'),'predictions':sha(out/'predictions.json'),'confirmation_seal':ctx[2]['confirmation_seal']}
    if lock.exists():need(read(lock)==receipt(),'PREDICTION_DRIFT');return
    R.C.guard();p=ctx[0];pctx=p[0];model,tok,net=R.load(a,pctx);labels=R.C.label_ids(tok,('A','B'),True);names=('binding_fit','native_blind','cards_0_blind','cards_2_blind');decks={n:R.rows(pctx,n) for n in names};decks['confirmation']=R.rows(Q.sc(p),'confirmation');base={};refs={}
    for n,rr in decks.items():
        base[n]=[];refs[n]=[]
        for r in rr:
            gen=n=='cards_2_blind' or (n=='confirmation' and r['kind'] in ('math','preserve_math'));pr,t=Q.capture(model,tok,r,a.device,labels,gen);base[n].append(pr);refs[n].append(t)
    ck=torch.load(trial_dir(ctx,v['winner']['arm'])/'checkpoint.pt',map_location='cpu',weights_only=True);model.load_state_dict(ck['model'],strict=True);del ck;model.eval().requires_grad_(False);pred={}
    for n,rr in decks.items():
        arr=[]
        for r,b,t in zip(rr,base[n],refs[n]):
            pr,s=Q.capture(model,tok,r,a.device,labels,'generation' in b);pr['reference']=b;pr['kl']=[max(0.,float(F.kl_div(x,y,reduction='sum',log_target=True))) for x,y in zip(s,t)];arr.append(pr)
        pred[n]=arr;emit('PREDICT',{'deck':n,'cases':len(arr)})
    gn,gt=R.graph_reader(a,pctx,model);pred['graph_exposed']=R.graph_preds(a,model,tok,gn,gt,R.rows(pctx,'graph_exposed'));imm(out/'predictions.json',pred);imm(lock,receipt());emit('LOCKED',{'decks':list(pred)})

def finish(ctx):
    out=ctx[1];sel=validate_selection(ctx);atlas=atlas_analysis(ctx);imm(out/'correction-atlas.json',atlas);confirmation=None;status='NO_SAFE_BEHAVIORAL_GAIN'
    if sel['winner']:
        need(read(out/'prediction-lock.json')=={'identity':digest(ctx[2]),'selection':sha(out/'selection.json'),'predictions':sha(out/'predictions.json'),'confirmation_seal':ctx[2]['confirmation_seal']},'PREDICTION_DRIFT');confirmation=Q.evaluate_predictions(ctx[0],read(out/'predictions.json'));imm(out/'confirmation-result.json',confirmation);status='FRESH_GATE_PASSED_RESEARCH_ONLY' if confirmation['fresh_gate_passed'] else 'FRESH_GATE_NOT_PASSED'
    report={'identity':digest(ctx[2]),'status':status,'winner':sel['winner'],'atlas_sha256':sha(out/'correction-atlas.json'),'atlas_attempts':atlas['attempts'],'atlas_selected':atlas['accepted'],'no_correction_steps':sum(h['selected']=='no_correction' for m in ARMS for h in valid_trial(ctx,m)['history']),'rolled_back_steps':sum(h['selected']=='rollback' for m in ARMS for h in valid_trial(ctx,m)['history']),'correlations':atlas['correlations'],'trials':[{k:v for k,v in valid_trial(ctx,m).items() if k in ('arm','safe','behavioral_gain','loss_improved','rejection_reasons','history','checkpoint','seconds')} for m in ARMS],'confirmation':None if confirmation is None else {'groups':confirmation['groups'],'fresh_gate_passed':confirmation['fresh_gate_passed']},'certification':False,'production_modified':False};imm(out/'result.json',report);emit('RESULT',report)

def lifecycle_fixture():
    """Exercise the actual trial, journaling, scoring and analysis on tiny real tensors.
    Only model/prompt-facing functions are replaced with deterministic fixture objectives.
    """
    import tempfile,contextlib,io
    global R,Q
    previous=(R,Q);names=('observe','acqgrad','klgrad','margin_grad','g1_grad','g1_logits','fit_response');old={k:globals()[k] for k in names}
    def setup(a,ctx):
        model=torch.nn.Linear(3,1,bias=False)
        with torch.no_grad():model.weight.zero_()
        gn=torch.nn.Linear(1,1,bias=False)
        return SimpleNamespace(model=model,ps=list(model.parameters()),gnet=gn,grows=[{}])
    def coord(d):return d.ps[0].reshape(-1)
    def calc(d):
        x=coord(d);return (x[0]-.3).square()+.15*(x[1]-.2).square()+.02*(x[2]-.1).square(),4*x[0].square()+x[1].square()+x[2].square()
    def obs(d):
        x=coord(d).detach();a,b=calc(d);v=float(b.detach());loss=float(a.detach());margin=.1-float(x[0]);s={'loss':loss,'choice':[{'id':'old','correct':True},{'id':'new','correct':float(x[0])>.005}], 'free':[{'id':'answer','correct':float(x[0])>.005}], 'preservation':{'mean_kl':v,'lost':[] if margin>0 else ['p'],'scores':[{'id':'p','baseline_margin':.1,'current_margin':margin,'kl':v}]}};return {'fit':s,'dev':s,'g1':{'review':{'passed':abs(float(x[1]))<.09,'lost_correct_objects':0 if abs(float(x[1]))<.09 else 1,'current_fp':0,'baseline_fp':0},'predictions':[]}}
    def gd(d,k):
        v=calc(d)[k];return [torch.autograd.grad(v,d.ps)[0].detach().clone()],float(v.detach())
    def mg(d,b):return [torch.tensor([[1.,0.,0.]])],'p'
    def gg(d,r):return [torch.tensor([[0.,1.,0.]])],.1
    def gl(d,r):return coord(d)[None,:]
    def fr(d):return vector_response(obs(d))
    def move(ps,vs,a):
        with torch.no_grad():
            for p,v in zip(ps,vs):
                if v is not None:p.add_(v,alpha=float(a))
    def restore(ps,ss):
        with torch.no_grad():
            for p,x in zip(ps,ss):p.copy_(x)
        need(all(torch.equal(p,x) for p,x in zip(ps,ss)),'FIXTURE_RESTORE')
    def atomic(path,obj):path.parent.mkdir(parents=True,exist_ok=True);torch.save(obj,path)
    R=SimpleNamespace(snapshot=lambda ps:[x.detach().cpu().clone() for x in ps],move=move,atomic_pt=atomic);Q=SimpleNamespace(setup=setup,exact_restore=restore)
    globals().update(observe=obs,acqgrad=lambda d:gd(d,0),klgrad=lambda d:gd(d,1),margin_grad=mg,g1_grad=gg,g1_logits=gl,fit_response=fr)
    try:
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):
            out=Path(tmp);ctx=(None,out,{'fixture':True,'confirmation_seal':'fixture'});a=SimpleNamespace(device='cpu',steps=2,radius=.02,repair_factor=2.,max_kl=.1,retain_deltas=False)
            for m in ARMS:
                tr=trial(a,ctx,m);need(valid_trial(ctx,m)==tr and trial(a,ctx,m)==tr,'FIXTURE_RESUME');need(len(tr['history'])==2,'FIXTURE_STEPS')
            sl=selection(ctx);need(validate_selection(ctx)==sl,'FIXTURE_SELECTION');atlas=atlas_analysis(ctx);need(atlas['attempts']>0 and any(r['finite_difference_quality'] is not None for r in atlas['rows']),'FIXTURE_ATLAS')
            m=ARMS[1];tr=valid_trial(ctx,m);f=trial_dir(ctx,m)/tr['attempt']/'step-001.json';f.write_text('{}')
            try:valid_trial(ctx,m)
            except RuntimeError:pass
            else:raise AssertionError('FIXTURE_TAMPER_ACCEPTED')
    finally:R,Q=previous;globals().update(old)


def selftest():
    """Local CPU mechanism tests without requiring historical model files."""
    import tempfile,copy
    torch.set_num_threads(1);torch.manual_seed(SEED)
    def fake_state(choice=('x','y'),free=('a',),kl=.1,loss=2.,lost=(),g1=0):
        def split():return {'loss':loss,'choice':[{'id':i,'correct':i in choice} for i in ('x','y','z')],'free':[{'id':i,'correct':i in free} for i in ('a','b')],'preservation':{'mean_kl':kl,'lost':list(lost),'scores':[]}}
        return {'fit':split(),'dev':split(),'g1':{'review':{'passed':g1==0,'lost_correct_objects':g1,'current_fp':0,'baseline_fp':0}}}
    base=fake_state(('x',),(),0.,10.);raw=fake_state(('x','y'),('a',),.2);swapped=fake_state(('x','z'),('b',),.05);good=fake_state(('x','y'),('a',),.05,1.99);t=transition(raw,swapped,base);need(t['dev']['free']['retention']==0. and t['dev']['choice']['acquired_lost_ids']==['y'],'SAME_COUNT_SWAP');need(not acceptable_repair(raw,swapped,base) and acceptable_repair(raw,good,base),'IDENTITY_RETENTION_GATE');need(transition(base,base,base)['fit']['free']['retention'] is None,'UNDEFINED_RETENTION');need(safety(good,base,.1)==[] and safety(swapped,base,.1,raw),'PRESERVATION_GATE')
    va=[torch.tensor([1.,2.,3.]),torch.tensor([4.])];u,_=unit([torch.tensor([1.,0.,0.]),torch.tensor([0.])]);v,_=unit([torch.tensor([1.,1.,0.]),torch.tensor([0.])]);co=coeff_project(va,[u,v]);projected=combine([va,u,v],co);need(abs(dot(projected,u))<1e-5 and abs(dot(projected,v))<1e-5,'MULTI_CONSTRAINT_PROJECTION');need(abs(pearson([1,2,3],[3,2,1])+1)<1e-10 and pearson([1,1,1],[1,2,3]) is None,'CORRELATION')
    # Real parameter gradients, matched branch restoration, layer-level displacement.
    m=torch.nn.Module();m.layers=torch.nn.ModuleList([torch.nn.Linear(2,1,bias=False),torch.nn.Linear(1,1,bias=False)]);ps=list(m.parameters());ss=[x.detach().clone() for x in ps];d=SimpleNamespace(model=m,ps=ps);g=[torch.ones_like(x) for x in ps];h=state_hash(ps)
    with torch.no_grad():
        for x,y in zip(ps,g):x.add_(y,alpha=.01)
    f=features(d,ss,g,g);need(f['changed_parameters']==3 and abs(f['actual_l2']-math.sqrt(3)*.01)<1e-6 and set(f['layers'])=={'layer_0','layer_1'} and abs(f['acq_cosine']-1)<1e-6,'ACTUAL_DELTA_FEATURES')
    with torch.no_grad():
        for x,y in zip(ps,ss):x.copy_(y)
    need(state_hash(ps)==h,'EXACT_RESTORATION')
    # Actual centered finite-difference recovery on a nonlinear two-dimensional torch model.
    global R,Q
    old=(R,Q);model=torch.nn.Linear(2,1,bias=False);ps=list(model.parameters());d=SimpleNamespace(model=model,ps=ps);snap=[p.detach().clone() for p in ps]
    def restore(ps,ss):
        with torch.no_grad():
            for p,x in zip(ps,ss):p.copy_(x)
    def move(ps,vs,a):
        with torch.no_grad():
            for p,v in zip(ps,vs):
                if v is not None:p.add_(v,alpha=float(a))
    def response(d):
        x=d.ps[0].detach().double().reshape(-1);return torch.stack([x[0]-.2,x[1]+.1])
    R=SimpleNamespace(move=move);Q=SimpleNamespace(exact_restore=restore);old_response=globals()['fit_response'];globals()['fit_response']=response
    try:
        dirs=[[torch.tensor([[1.,0.]])],[torch.tensor([[0.,1.]])]];c,info=directional_solve(d,snap,dirs,.5);need(all(torch.equal(p,x) for p,x in zip(ps,snap)),'FD_RESTORE');before=float(response(d).norm());move(ps,combine(dirs,c),1.);need(float(response(d).norm())<before,'FD_REPAIR');restore(ps,snap)
    finally:R,Q=old;globals()['fit_response']=old_response
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/'r.json';imm(p,{'f':f});need(read(p)=={'f':f},'JSON_ROUNDTRIP');oldh=sha(p);p.write_text('{}');need(sha(p)!=oldh,'TAMPER_RECEIPT')
    lifecycle_fixture()
    emit('SELFTEST',{'seven_arm_tiny_model_lifecycle':True,'same_answer_identity_retention':True,'same_count_swap_rejected':True,'undefined_retention_null':True,'multi_constraint_projection':True,'actual_layerwise_fp32_delta':True,'exact_state_restoration':True,'centered_finite_difference_repair':True,'correlation_degenerate_handling':True,'journal_hash_tamper':True,'live_qwen_cuda':False,'installed_0124_integration':False})

def main():
    global Q,R
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','selftest','run','prepare','trial','select','predict','finish'),nargs='?',default='audit');p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');p.add_argument('--device',default='cuda');p.add_argument('--steps',type=int,default=12);p.add_argument('--radius',type=float,default=.001);p.add_argument('--max-kl',type=float,default=.1);p.add_argument('--repair-factor',type=float,default=2.);p.add_argument('--retain-deltas',action='store_true',help='retain exact full state of every candidate; very large disk usage');p.add_argument('--arm',choices=ARMS);a=p.parse_args();torch.set_num_threads(min(4,torch.get_num_threads()))
    if a.command=='selftest':return selftest()
    need(a.steps>=1 and math.isfinite(a.radius) and 0<a.radius<=.0025 and math.isfinite(a.repair_factor) and 0<a.repair_factor<=4 and a.max_kl==.1,'CONFIG');Q,R=parents();ctx=context(a);out=ctx[1]
    if a.command=='audit':emit('AUDIT',{'ready':True,'identity':ctx[2],'full_dimensions_eligible':True,'reference_immutable':True,'confirmation_not_previously_predicted':True,'model_loaded':False,'retained_final_checkpoints':len(ARMS)});return
    if a.command=='prepare':return prepare(ctx)
    if a.command=='run':
        args=['--root',str(ctx[0][0][0]),'--output',str(out),'--device',a.device,'--steps',str(a.steps),'--radius',str(a.radius),'--repair-factor',str(a.repair_factor),'--max-kl',str(a.max_kl)]+(['--retain-deltas'] if a.retain_deltas else [])
        def phase(cmd,extra=()):subprocess.run([sys.executable,'-u','-m',MODULE,cmd,*args,*extra],check=True)
        phase('prepare')
        for arm in ARMS:phase('trial',('--arm',arm))
        phase('select')
        if read(out/'selection.json')['winner']:phase('predict')
        phase('finish');return
    need(read(out/'identity.json')==ctx[2],'IDENTITY_DRIFT')
    if a.command=='trial':need(a.arm is not None,'ARM_REQUIRED');return trial(a,ctx,a.arm)
    if a.command=='select':return selection(ctx)
    if a.command=='predict':return predict(a,ctx)
    return finish(ctx)
if __name__=='__main__':main()
