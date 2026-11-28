"""0127: matched correction forensics on acquired 0126 checkpoints. Research only.
No acquisition campaign, no confirmation access, no production writes.
"""
from __future__ import annotations
import argparse, gc, json, math, random, tempfile, time
from pathlib import Path
from types import SimpleNamespace
import torch
from tools import nanojev_gamer_v1_correction_atlas_0126 as A

TAG='G12_0127_FORENSICS'
SEED=1272026
PARENTS=('A_final','B_final','A_next','B_next')
RADII=(.000125,.0005,.001)
H=.00005
METHODS=('blind','linear','quadratic','atlas_informed')
DIRECTIONS=('kl_descent','g1_targeted','individual_margin','acquisition_orthogonal_kl','toward_original','random_dense')
KEYS=('actual_l2','acq_cosine','kl_cosine','predicted_kl_delta','predicted_acq_delta','dev_kl_before')
Q=R=None

def need(x,m):
    if not x:raise RuntimeError(TAG+'_'+m)
def emit(k,v):print(TAG+'_'+k+' '+json.dumps(v,sort_keys=True,allow_nan=False),flush=True)
read,sha,imm,digest=A.read,A.sha,A.imm,A.digest

def context(a):
    global Q,R
    Q,R=A.parents();root=Path(a.root).resolve();old=root/'g1-g2-correction-atlas-0126';i=read(old/'identity.json')
    pa=SimpleNamespace(root=str(root),output=str(old),device=a.device,steps=i['steps'],radius=i['radius'],max_kl=i['max_kl'],repair_factor=i['repair_factor'],retain_deltas=i['retain_deltas'])
    ctx=A.context(pa);need(ctx[2]==i,'0126_IDENTITY_DRIFT');res=read(old/'result.json');sel=read(old/'selection.json');atlas=read(old/'correction-atlas.json')
    need(res['identity']==digest(i) and res['status']=='NO_SAFE_BEHAVIORAL_GAIN' and res['winner'] is None and res['confirmation'] is None and not res['certification'] and not res['production_modified'],'PARENT_NOT_NEGATIVE_COMPLETE')
    need(sel['identity']==digest(i) and sel['winner'] is None and sel['confirmation_seal']==i['confirmation_seal'],'PARENT_SELECTION')
    need(not (old/'predictions.json').exists() and not (old/'prediction-lock.json').exists(),'CONFIRMATION_ALREADY_USED')
    need(res['atlas_sha256']==sha(old/'correction-atlas.json') and atlas['attempts']==res['atlas_attempts']==len(atlas['rows']),'ATLAS_DRIFT')
    trials={};parents={};receipts={}
    for arm in A.ARMS:
        p=old/'arms'/arm;need(sha(p/'fit.json')==sel['trials'][arm],'FIT_DRIFT');t=read(p/'fit.json');need(t['arm']==arm and t['identity']==digest(i),'FIT_IDENTITY');trials[arm]=t
        ad=p/t['attempt'];need(ad.parent==p,'ATTEMPT_PATH')
        for row in t['history']:
            f=f"step-{row['step']:03}.json";need(sha(ad/f)==t['journal'][f],'JOURNAL_DRIFT');j=read(ad/f);parents[(arm,row['step'])]=j['no_correction_sha256']
        if arm in A.ARMS[:2]:receipts[arm]={'checkpoint':t['checkpoint'],'state':t['final_sha256'],'fit':sha(p/'fit.json')}
    need(all((r['arm'],r['step']) in parents for r in atlas['rows']),'ATLAS_PARENT_JOIN')
    out=Path(a.output).resolve() if a.output else root/'g1-g2-correction-forensics-0127'
    need(out.name.startswith('g1-g2-correction-forensics-0127') and out!=root and out not in root.parents and (root not in out.parents or out.parent==root) and out!=old and old not in out.parents,'OUTPUT_SCOPE')
    ident={'source':sha(__file__),'0126_source':sha(A.__file__),'0126_identity':sha(old/'identity.json'),'0126_result':sha(old/'result.json'),'0126_atlas':sha(old/'correction-atlas.json'),'0126_selection':sha(old/'selection.json'),'checkpoint_receipts':receipts,'confirmation_seal':i['confirmation_seal'],'device':a.device,'parents':list(PARENTS),'radii':list(RADII),'probe_h':H,'directions':list(DIRECTIONS),'methods':list(METHODS),'seed':SEED,'budget':a.budget,'research_only':True,'max_kl':i['max_kl'],'dtype':'fp32','selection':'prelocked_fit_probes_and_exposed_historical_atlas_only'}
    return SimpleNamespace(ctx=ctx,old=old,out=out,identity=ident,atlas=atlas,trials=trials,parents=parents)

def prepare(c):
    need(not c.out.exists() or not any(c.out.iterdir()) or (c.out/'identity.json').exists() and read(c.out/'identity.json')==c.identity,'OUTPUT_NOT_OURS');imm(c.out/'identity.json',c.identity)

def clean():
    gc.collect()
    if torch.cuda.is_available():torch.cuda.empty_cache()

def scalar_fit(d):
    s=Q.measure(d,'fit');return {'acq':float(s['loss']),'kl':float(s['preservation']['mean_kl'])}

def centered(z,plus,minus,h):return (plus-minus)/(2*h),(plus+minus-2*z)/(h*h)

def sign(x,tol=1e-8):return 1 if x>tol else (-1 if x< -tol else 0)

def pred_stats(rows,pred,actual):
    pairs=[(r[pred],r[actual]) for r in rows if r.get(pred) is not None and r.get(actual) is not None]
    if not pairs:return {'n':0,'mae':None,'pearson':None,'sign_agreement':None,'resolved_sign_n':0}
    x,y=zip(*pairs);resolved=[(u,v) for u,v in pairs if sign(v)!=0]
    return {'n':len(pairs),'mae':sum(abs(u-v) for u,v in pairs)/len(pairs),'pearson':A.pearson(x,y),'resolved_sign_n':len(resolved),'sign_agreement':sum(sign(u)==sign(v) for u,v in resolved)/len(resolved) if resolved else None,'bias':sum(u-v for u,v in pairs)/len(pairs)}

def realized_coordinate(d,ss,v):
    # Unit direction dot actual stored FP32 delta; unlike requested step this
    # accounts for rounding, including tensors with no effective movement.
    acc=0.
    for p,x,u in zip(d.ps,ss,v):
        if u is None:continue
        z=p.detach().cpu().reshape(-1);x=x.reshape(-1);u=u.reshape(-1)
        for i in range(0,len(z),1048576):
            acc+=float(((z[i:i+1048576]-x[i:i+1048576]).double()*u[i:i+1048576].double()).sum())
    return acc

def empirical(z,p,m,tp,tm):
    if tp<=1e-15 or tm>=-1e-15:return None,None
    a=(p-z)/tp;b=(m-z)/tm;c=2*(a-b)/(tp-tm);return a-.5*c*tp,c

def probe(d,ss,v,h,ga,gp):
    Q.exact_restore(d.ps,ss);R.move(d.ps,v,h)
    try:
        val=scalar_fit(d);f=A.features(d,ss,ga,gp);return {'requested':h,'actual_l2':f['actual_l2'],'coordinate':realized_coordinate(d,ss,v),'actual_acq_dot':f['acq_linear_delta'],'actual_kl_dot':f['kl_linear_delta'],**val}
    finally:Q.exact_restore(d.ps,ss)

def direction_probes(d,ss,v,ga,gp,z):
    exact={'acq':A.dot(ga,v),'kl':A.dot(gp,v)};records=[]
    for h in (H,H/2):
        p=probe(d,ss,v,h,ga,gp);m=probe(d,ss,v,-h,ga,gp);out={'h':h,'plus':p,'minus':m,'metrics':{}}
        for k in ('acq','kl'):
            g,raw_curv=centered(z[k],p[k],m[k],h);actual=p[k]-m[k];projected=p['actual_'+k+'_dot']-m['actual_'+k+'_dot'];den=.5*(p['coordinate']**2+m['coordinate']**2);curv=((p[k]-z[k]-p['actual_'+k+'_dot'])+(m[k]-z[k]-m['actual_'+k+'_dot']))/den if den>1e-30 else 0.;eg,ec=empirical(z[k],p[k],m[k],p['coordinate'],m['coordinate']);out['metrics'][k]={'autograd_directional':exact[k],'centered_directional':g,'raw_curvature':raw_curv,'curvature':curv,'empirical_gradient':eg,'empirical_curvature':ec,'curvature_resolved':den>1e-30,'derivative_error':g-exact[k],'actual_symmetric_difference':actual,'predicted_symmetric_difference':projected,'resolved_sign_agreement':sign(actual)==sign(projected) if sign(actual)!=0 else None,'rounding_aware_difference_error':actual-projected}
        records.append(out)
    # Larger stencil is predeclared for curvature estimate to reduce FP32 cancellation.
    # Smaller stencil is an independent consistency check, not a tuned selection.
    return records

def vectors(d,ss,original,refs,ga,gp,before):
    # All directions use full tensors. CPU copies only as needed.
    u,n=A.unit([None if x is None else -x.clone() for x in gp]);
    if n>1e-12:yield 'kl_descent',u
    del u
    w,_=A.g1_grad(d,refs);w,n=A.unit([None if x is None else -x for x in w]);
    if n>1e-12:yield 'g1_targeted',w
    del w
    w,mid=A.margin_grad(d,before);
    if w is not None:
        w,n=A.unit([None if x is None else -x for x in w]);
        if n>1e-12:yield 'individual_margin',w
    del w
    ag,na=A.unit([None if x is None else x.clone() for x in ga]);
    if na>1e-12:
        coeff=A.dot(gp,ag);w,n=A.unit(A.combine([gp,ag],[-1.,coeff]));
        if n>1e-12:yield 'acquisition_orthogonal_kl',w
        del w
    del ag
    w,n=A.unit([x-y for x,y in zip(original,ss)]);
    if n>1e-12:yield 'toward_original',w
    del w
    rng=torch.Generator(device='cpu');rng.manual_seed(SEED);w,n=A.unit([torch.randn(x.shape,generator=rng,dtype=x.dtype) for x in ss]);need(n>0,'RANDOM_ZERO');yield 'random_dense',w

def old_training(c,excluded):
    # Exclude exact parent matches, including across different historical arms.
    # De-duplicate repeated identical interventions on same weight state.
    rows=[];seen=set();skip=0
    for r in c.atlas['rows']:
        parent=c.parents[(r['arm'],r['step'])]
        if parent in excluded or getattr(c,'historical_after',{}).get((r['arm'],r['step'],r.get('id'))) in excluded or r['arm'] in A.ARMS[:2]:skip+=1;continue
        if any(r.get(k) is None for k in KEYS) or r.get('dev_recovery') is None or r.get('dev_loss_delta') is None:continue
        k=(parent,*(r[x] for x in KEYS),r['dev_recovery'],r['dev_loss_delta'])
        if k in seen:continue
        seen.add(k);rows.append({**r,'parent':parent})
    return rows,skip

def fit_predictor(rows):
    need(len(rows)>=12,'INSUFFICIENT_ATLAS_TRAINING')
    X=torch.tensor([[r[k] for k in KEYS] for r in rows],dtype=torch.float64);Y=torch.tensor([[r['dev_recovery'],r['dev_loss_delta']] for r in rows],dtype=torch.float64);mu=X.mean(0);sd=X.std(0,unbiased=False).clamp_min(1e-9);X=(X-mu)/sd;X=torch.cat([torch.ones((len(X),1),dtype=X.dtype),X],1)
    # Equal total weight per historical parent, not per perturbation.
    counts={p:sum(r['parent']==p for r in rows) for p in {r['parent'] for r in rows}};w=torch.tensor([1/counts[r['parent']] for r in rows],dtype=X.dtype);w=w/w.mean();reg=torch.eye(X.shape[1],dtype=X.dtype);reg[0,0]=0;coef=torch.linalg.solve(X.T@(w[:,None]*X)+reg,X.T@(w[:,None]*Y));return {'features':list(KEYS),'mu':mu.tolist(),'sd':sd.tolist(),'coef':coef.tolist(),'train_n':len(rows),'parent_n':len(counts),'targets':['dev_recovery','dev_loss_delta'],'ridge':1.,'mean_targets':(w[:,None]*Y).sum(0).div(w.sum()).tolist()}

def atlas_predict(model,row):
    if any(row.get(k) is None for k in KEYS):return None
    X=torch.tensor([row[k] for k in KEYS],dtype=torch.float64);z=(X-torch.tensor(model['mu'],dtype=X.dtype))/torch.tensor(model['sd'],dtype=X.dtype);y=torch.cat([torch.ones(1,dtype=X.dtype),z])@torch.tensor(model['coef'],dtype=X.dtype);return {'dev_recovery':float(y[0]),'dev_loss_delta':float(y[1]),'baseline_dev_recovery':model['mean_targets'][0],'baseline_dev_loss_delta':model['mean_targets'][1]}

def scores(row,before):
    # All predictions represent signed after-minus-before changes; lower is better.
    # Normalize against current objective scales, with fixed acquisition penalty.
    k=max(.01,before['fit']['preservation']['mean_kl']);l=max(.1,before['fit']['loss'])
    dk=max(.01,before['dev']['preservation']['mean_kl']);dl=max(.1,before['dev']['loss'])
    lin=row['predicted_kl_delta']/k+2*max(0.,row['predicted_acq_delta']/l)
    quad=row['quadratic_kl_delta']/k+2*max(0.,row['quadratic_acq_delta']/l)
    p=row['atlas_prediction'];atlas=quad if p is None else .5*quad+.5*(-p['dev_recovery']*before['dev']['preservation']['mean_kl']/dk+2*max(0.,p['dev_loss_delta']/dl))
    return {'linear':lin,'quadratic':quad,'atlas_informed':atlas}

def rank_plan(rows,before,budget,seed):
    need(len(rows)>=budget and len({r['id'] for r in rows})==len(rows),'POOL_COUNT');ids=[r['id'] for r in rows];rng=random.Random(seed);rng.shuffle(ids);plan={'blind':ids[:budget]}
    for m in METHODS[1:]:plan[m]=[r['id'] for r in sorted(rows,key=lambda r:(scores(r,before)[m],r['id']))[:budget]]
    return plan

def candidate_row(d,ss,v,ga,gp,method,t,probes,before,model):
    Q.exact_restore(d.ps,ss);R.move(d.ps,v,t)
    try:
        f=A.features(d,ss,ga,gp);# Use realized FP32 delta for linear term; intended signed coordinate for curvature.
        curv=probes[0]['metrics'];t_real=realized_coordinate(d,ss,v);r={'id':method+'@'+format(t,'.8f'),'direction':method,'amount':t,'realized_coordinate':t_real,'off_axis_l2':math.sqrt(max(0.,f['actual_l2']**2-t_real**2)),'state_sha256':A.state_hash(d.ps),'features':f,'actual_l2':f['actual_l2'],'acq_cosine':f['acq_cosine'],'kl_cosine':f['kl_cosine'],'predicted_kl_delta':f['kl_linear_delta'],'predicted_acq_delta':f['acq_linear_delta'],'quadratic_kl_delta':f['kl_linear_delta']+.5*t_real*t_real*curv['kl']['curvature'],'quadratic_acq_delta':f['acq_linear_delta']+.5*t_real*t_real*curv['acq']['curvature'],'dev_kl_before':before['dev']['preservation']['mean_kl']}
        
        for k in ('kl','acq'):
            q=curv[k];r['empirical_'+k+'_delta']=None if q['empirical_gradient'] is None else t_real*q['empirical_gradient'];r['empirical_quadratic_'+k+'_delta']=None if q['empirical_gradient'] is None else t_real*q['empirical_gradient']+.5*t_real*t_real*q['empirical_curvature']
        r['atlas_prediction']=None if model is None else atlas_predict(model,r);return r
    finally:Q.exact_restore(d.ps,ss)

def fit_pick(ids,outcomes):
    # Deployment-like choice uses fit observations only; no development ranking.
    # Requiring retention of the same parent's fit answers, not just the same count.
    safe=[x for x in ids if outcomes[x]['fit_eligible']]
    return min(safe,key=lambda x:(*outcomes[x]['fit_rank'],x)) if safe else None

@torch.no_grad()
def g1_proxy(d,refs):
    total=0.
    for r,t in zip(d.grows,refs):
        z=A.g1_logits(d,r);t=t.to(z);need(z.shape==t.shape,'G1_PROXY_SHAPE');flat=(z-t).reshape(-1);k=min(64,flat.numel());v=flat.square().mean()+flat.abs().topk(k).values.square().mean()
        if z.ndim>=2 and z.shape[-1]>=2:
            ix=t.topk(2,dim=-1).indices;bm=t.gather(-1,ix);cm=z.gather(-1,ix);v=v+((cm[...,0]-cm[...,1])-(bm[...,0]-bm[...,1])).square().mean()
        total+=float(v)/len(refs)
    return total

def outcome(d,base,before,row,refs,proxy_before):
    after=A.observe(d);proxy_after=g1_proxy(d,refs);t=A.transition(before,after,base);fit=t['fit'];dev=t['dev'];g=t['g1'];reasons=A.safety(after,base,.1,prior=before);fit_reasons=A.safety(after,base,.1,prior=before,dev=False)
    # A useful correction must preserve parent acquisitions and not merely lower KL by erasing them.
    gain=bool(A.gained(after,base,'dev','free') or A.gained(after,base,'dev','choice'))
    # Ranking does not use any development outcomes. G1 is the exposed graph guard.
    eligible=A.no_loss(before,after,'fit') and not fit_reasons and fit['loss_delta']<=.03 and A.priority(after)<A.priority(before)
    return {'state_sha256':row['state_sha256'],'after':after,'quality':t,'actual_fit_kl_delta':fit['kl_after']-fit['kl_before'],'actual_fit_acq_delta':fit['loss_delta'],'dev_recovery':dev['recovery'],'dev_loss_delta':dev['loss_delta'],'fit_eligible':eligible,'fit_rank':[after['fit']['preservation']['mean_kl'],after['fit']['loss']], 'full_gate':not reasons and gain,'full_gate_reasons':reasons,'behavioral_gain':gain,'dev_new_free_retained':dev['free']['retention'],'dev_new_choice_retained':dev['choice']['retention'],'dev_acquired_free_lost':dev['free']['acquired_lost_ids'],'dev_acquired_choice_lost':dev['choice']['acquired_lost_ids'],'g1_proxy_delta':proxy_after-proxy_before,'g1_lost_delta':g['lost_after']-g['lost_before'],'g1_proxy_before':proxy_before,'g1_proxy_after':proxy_after}

def run_parent(a,c,name):
    p=c.out/name;p.mkdir(parents=True,exist_ok=True);done=p/'result.json';started=time.monotonic()
    if done.exists():
        rec=read(done);need(rec['identity']==digest(c.identity) and rec['parent']==name and rec['plan_sha256']==sha(p/'plan.json') and rec['outcomes_sha256']==sha(p/'outcomes.json'),'PARENT_RESULT_DRIFT');return rec
    need(not (p/'plan.json').exists() or not (p/'outcomes.json').exists() or read(p/'plan.json')['identity']==digest(c.identity),'PARTIAL_DRIFT')
    arm=A.ARMS[0 if name.startswith('A') else 1];t=c.trials[arm];cp=c.old/'arms'/arm/'checkpoint.pt';need(sha(cp)==t['checkpoint'],'CHECKPOINT_HASH')
    d=Q.setup(a,c.ctx[0]);d.gnet.eval().requires_grad_(False);original=R.snapshot(d.ps);base=A.observe(d);need(A.state_hash(d.ps)==t['initial_sha256'],'ORIGINAL_STATE_DRIFT')
    with torch.no_grad():refs=[A.g1_logits(d,r).detach().cpu() for r in d.grows]
    ck=torch.load(cp,map_location='cpu',weights_only=True);d.model.load_state_dict(ck['model'],strict=True);del ck;need(A.state_hash(d.ps)==t['final_sha256'],'CHECKPOINT_STATE_DRIFT');d.model.eval().requires_grad_(True)
    if name.endswith('_next'):
        # Fixed, tiny additional joint update; never selected using dev outcomes.
        v,_=A.acquisition_direction(d,A.ARMS[0],t['final'],.1);R.move(d.ps,v,-.000125);del v
    before=A.observe(d);proxy_before=g1_proxy(d,refs);parent_hash=A.state_hash(d.ps);ss=R.snapshot(d.ps)
    excluded={parent_hash,*[x['final_sha256'] for x in (c.trials[A.ARMS[0]],c.trials[A.ARMS[1]])]};train,skipped=old_training(c,excluded);model=None
    emit('PARENT',{'name':name,'state':parent_hash,'exact_parent_seen_in_atlas':parent_hash in c.parents.values(),'dev_acquired_free':sorted(A.gained(before,base,'dev','free')),'dev_acquired_choice':sorted(A.gained(before,base,'dev','choice')),'fit_kl':before['fit']['preservation']['mean_kl'],'dev_kl':before['dev']['preservation']['mean_kl'],'atlas_training_n':len(train),'excluded_parent_rows':skipped})
    ga,_=A.acqgrad(d);gp,_=A.klgrad(d);z=scalar_fit(d);records=[];probe_rows={};probe_seconds={};candidate_seconds={}
    # Scratch direction files preserve exact numerical replay across the ranking lock.
    # They are deleted automatically; no full candidate checkpoint copies.
    with tempfile.TemporaryDirectory(prefix='directions-',dir=p) as scratch:
        scratch=Path(scratch);files={}
        for method,v in vectors(d,ss,original,refs,ga,gp,before):
            tick=time.monotonic();need(all(x is None or x.device.type=='cpu' for x in v),'CPU_DIRECTION_REQUIRED');f=scratch/(method+'.pt');torch.save(v,f);files[method]=f
            pp=direction_probes(d,ss,v,ga,gp,z);probe_rows[method]=pp
            for radius in RADII:
                records.append(candidate_row(d,ss,v,ga,gp,method,radius,pp,before,model))
            # Matched reverse perturbation at middle radius; helps diagnose sign/curvature.
            records.append(candidate_row(d,ss,v,ga,gp,method,-RADII[1],pp,before,model));probe_seconds[method]=time.monotonic()-tick;emit('PROBES',{'parent':name,'direction':method,'count':len(records),'fit_kl_directional':pp[0]['metrics']['kl']})
        del v,original,ga,gp;clean()
        # Exclude overlaps with the candidate pool as well, before fitting final predictor.
        train,skipped=old_training(c,excluded|{r['state_sha256'] for r in records});model=fit_predictor(train)
        for r in records:r['atlas_prediction']=atlas_predict(model,r)
        rankings=rank_plan(records,before,a.budget,SEED+PARENTS.index(name));plan={'identity':digest(c.identity),'parent':name,'parent_sha256':parent_hash,'source_checkpoint':t['checkpoint'],'base':base,'before':before,'atlas_model':model,'atlas_excluded_rows':skipped,'atlas_exact_parent_match':parent_hash in c.parents.values(),'probes':probe_rows,'pool':records,'rankings':rankings,'budget_per_method':a.budget,'development_candidate_outcomes_used_in_rankings':False}
        imm(p/'plan.json',plan);ph=sha(p/'plan.json');emit('RANKINGS_LOCKED',{'parent':name,'sha256':ph,'rankings':rankings})
        # No candidate outcome was evaluated until this lock. Evaluate all for forensics;
        # budgeted comparisons only expose the nominated candidates to fit_pick.
        outcomes={};cache=p/'candidate-outcomes';cache.mkdir(exist_ok=True)
        for method,f in files.items():
            v=torch.load(f,map_location='cpu',weights_only=True)
            for row in [x for x in records if x['direction']==method]:
                tick=time.monotonic();part=cache/(row['id']+'.json')
                if part.exists():
                    receipt=read(part);need(receipt['plan_sha256']==ph and receipt['outcome']['state_sha256']==row['state_sha256'] and receipt['outcome_sha256']==digest(receipt['outcome']),'CANDIDATE_CACHE_DRIFT');outcomes[row['id']]=receipt['outcome']
                else:
                    Q.exact_restore(d.ps,ss);R.move(d.ps,v,row['amount'])
                    try:
                        need(A.state_hash(d.ps)==row['state_sha256'],'CANDIDATE_REPLAY_DRIFT');outcomes[row['id']]=outcome(d,base,before,row,refs,proxy_before)
                    finally:Q.exact_restore(d.ps,ss)
                    imm(part,{'plan_sha256':ph,'outcome':outcomes[row['id']],'outcome_sha256':digest(outcomes[row['id']])})
                candidate_seconds[row['id']]=time.monotonic()-tick;x=outcomes[row['id']];emit('CORRECTION',{'parent':name,'id':row['id'],'dev_recovery':x['dev_recovery'],'dev_free_retention':x['dev_new_free_retained'],'fit_eligible':x['fit_eligible'],'full_gate':x['full_gate'],'g1_lost_delta':x['g1_lost_delta']})
            del v;f.unlink();clean()
        need(sha(p/'plan.json')==ph and A.state_hash(d.ps)==parent_hash,'PLAN_OR_RESTORE_DRIFT');imm(p/'outcomes.json',{'plan_sha256':ph,'rows':outcomes})
    rows=[{**r,**{k:v for k,v in outcomes[r['id']].items() if k not in ('after','quality')}} for r in records]
    comparisons={}
    for m,ids in rankings.items():
        chosen=fit_pick(ids,outcomes);x=None if chosen is None else outcomes[chosen];comparisons[m]={'nominated':ids,'fit_selected':chosen,'selected_full_gate':False if x is None else x['full_gate'],'selected_dev_recovery':None if x is None else x['dev_recovery'],'selected_dev_free_retention':None if x is None else x['dev_new_free_retained'],'selected_dev_choice_retention':None if x is None else x['dev_new_choice_retained'],'selected_dev_loss_delta':None if x is None else x['dev_loss_delta'],'n_full_gate_in_budget':sum(outcomes[i]['full_gate'] for i in ids),'n_fit_eligible_in_budget':sum(outcomes[i]['fit_eligible'] for i in ids)}
    rec={'identity':digest(c.identity),'parent':name,'parent_sha256':parent_hash,'plan_sha256':ph,'outcomes_sha256':sha(p/'outcomes.json'),'comparisons':comparisons,'candidate_n':len(rows),'restored_exactly':True,'parent_dev_acquired_free':sorted(A.gained(before,base,'dev','free')),'parent_dev_acquired_choice':sorted(A.gained(before,base,'dev','choice')),'rows':rows,'timing':{'direction_probe_seconds':probe_seconds,'candidate_evaluation_seconds':candidate_seconds,'total_seconds':time.monotonic()-started}};imm(done,rec);emit('PARENT_COMPLETE',{'parent':name,'candidate_n':len(rows),'comparisons':comparisons});return rec

def historical_audit(c):
    """Verify historical telemetry arithmetic against original attempt journals.
    This does not recompute old gradients: intermediate exact states were not retained.
    """
    rows=[];c.historical_after={}
    for arm in A.ARMS:
        t=c.trials[arm];p=c.old/'arms'/arm/t['attempt']
        for h in t['history']:
            j=read(p/f"step-{h['step']:03}.json")
            for cid in j['attempts']:
                f=cid+'.json';need(sha(p/f)==t['journal'][f],'ATTEMPT_JOURNAL_DRIFT');r=read(p/f);v=r['quality']['fit'];ft=r['features'];need(r['before_sha256']==j['no_correction_sha256'],'ATTEMPT_PARENT_DRIFT');need(abs(v['kl_before']-j['no_correction']['fit']['preservation']['mean_kl'])<1e-10 and abs(v['kl_after']-r['after']['fit']['preservation']['mean_kl'])<1e-10,'KL_ENDPOINT_ARITHMETIC');c.historical_after[(arm,h['step'],cid)]=r['after_sha256'];rows.append({'arm':arm,'step':h['step'],'id':cid,'predicted_kl_delta':ft['kl_linear_delta'],'actual_fit_kl_delta':v['kl_after']-v['kl_before'],'predicted_acq_delta':ft['acq_linear_delta'],'actual_fit_acq_delta':v['loss_delta']})
    idx={(r['arm'],r['step'],r['id']):r for r in rows};need(len(idx)==len(rows)==len(c.atlas['rows']),'HISTORICAL_COUNT');
    for r in c.atlas['rows']:
        z=idx[(r['arm'],r['step'],r['id'])];need(all(z[k]==r[k] for k in ('predicted_kl_delta','actual_fit_kl_delta','predicted_acq_delta','actual_fit_acq_delta')),'HISTORICAL_TELEMETRY_DRIFT')
    return {'rows':len(rows),'endpoint_and_signed_delta_arithmetic_verified':True,'old_gradient_recomputed':False,'reason':'0126 did not retain exact intermediate weights; 0127 tests new derivatives directly','pooled':{k:pred_stats(rows,k,'actual_fit_'+('kl' if 'kl' in k else 'acq')+'_delta') for k in ('predicted_kl_delta','predicted_acq_delta')},'per_arm':{arm:{k:pred_stats([r for r in rows if r['arm']==arm],k,'actual_fit_'+('kl' if 'kl' in k else 'acq')+'_delta') for k in ('predicted_kl_delta','predicted_acq_delta')} for arm in A.ARMS}}

def summarize(c,results):
    import itertools
    rows=[];probes=[];groups=[];comparison={m:[] for m in METHODS};bydir={}
    for rec in results:
        p=c.out/rec['parent'];plan=read(p/'plan.json');out=read(p/'outcomes.json')['rows'];name=rec['parent'];rows.extend({**r,'parent':name} for r in rec['rows']);
        for method,pp in plan['probes'].items():
            for q in pp:
                for k,v in q['metrics'].items():probes.append({'parent':name,'direction':method,'metric':k,'h':q['h'],**v})
        for m in METHODS:comparison[m].append({'parent':name,**rec['comparisons'][m]})
        # Exact random-subset baseline, same number of candidate evaluations.
        ids=list(out);budget=plan['budget_per_method'];count=0;pass_count=0;any_count=0;sel_count=0
        for subset in itertools.combinations(ids,budget):
            count+=1;chosen=fit_pick(subset,out);sel_count+=chosen is not None;pass_count+=chosen is not None and out[chosen]['full_gate'];any_count+=any(out[x]['full_gate'] for x in subset)
        groups.append({'parent':name,'parent_sha256':rec['parent_sha256'],'acquired_free_ids':rec['parent_dev_acquired_free'],'acquired_choice_ids':rec['parent_dev_acquired_choice'],'candidate_count':len(ids),'probe_forward_measurements':4*len(plan['probes']),'timing':rec['timing'],'full_gate_count':sum(x['full_gate'] for x in out.values()),'fit_eligible_count':sum(x['fit_eligible'] for x in out.values()),'random_subset_count':count,'random_probability_fit_pick_full_gate':pass_count/count,'random_probability_any_full_gate':any_count/count,'random_probability_fit_pick_exists':sel_count/count,'candidate_states_seen_in_historical_parent_set':sum(x['state_sha256'] in c.parents.values() for x in out.values())})
    for d in DIRECTIONS:
        z=[r for r in rows if r['direction']==d];ret=[r['dev_new_free_retained'] for r in z if r['dev_new_free_retained'] is not None];recover=[r['dev_recovery'] for r in z if r['dev_recovery'] is not None];bydir[d]={'n':len(z),'full_gate':sum(r['full_gate'] for r in z),'fit_eligible':sum(r['fit_eligible'] for r in z),'mean_dev_recovery':sum(recover)/len(recover) if recover else None,'mean_acquired_free_retention':sum(ret)/len(ret) if ret else None,'retention_observations':len(ret),'g1_recovered_count':sum(r['g1_lost_delta']<0 for r in z),'mean_g1_proxy_delta':sum(r['g1_proxy_after']-r['g1_proxy_before'] for r in z)/len(z) if z else None,'linear_kl':pred_stats(z,'predicted_kl_delta','actual_fit_kl_delta'),'quadratic_kl':pred_stats(z,'quadratic_kl_delta','actual_fit_kl_delta')}
    pairs=[]
    for name in PARENTS:
        for amount in (*RADII,-RADII[1]):
            z={r['direction']:r for r in rows if r['parent']==name and r['amount']==amount}
            if 'g1_targeted' not in z or 'kl_descent' not in z:continue
            g,k=z['g1_targeted'],z['kl_descent'];pairs.append({'parent':name,'amount':amount,'targeted_g1':{x:g[x] for x in ('actual_fit_kl_delta','predicted_kl_delta','quadratic_kl_delta','dev_recovery','dev_loss_delta','dev_new_free_retained','g1_proxy_before','g1_proxy_after','g1_lost_delta')},'kl_descent':{x:k[x] for x in ('actual_fit_kl_delta','predicted_kl_delta','quadratic_kl_delta','dev_recovery','dev_loss_delta','dev_new_free_retained','g1_proxy_before','g1_proxy_after','g1_lost_delta')}})
    def metric_report(z):return {k:{'linear':pred_stats(z,'predicted_'+k+'_delta','actual_fit_'+k+'_delta'),'quadratic':pred_stats(z,'quadratic_'+k+'_delta','actual_fit_'+k+'_delta'),'empirical_linear':pred_stats(z,'empirical_'+k+'_delta','actual_fit_'+k+'_delta'),'empirical_quadratic':pred_stats(z,'empirical_quadratic_'+k+'_delta','actual_fit_'+k+'_delta')} for k in ('kl','acq')}
    fd={}
    for h in (H,H/2):
        fd[str(h)]={}
        for k in ('kl','acq'):
            z=[r for r in probes if r['h']==h and r['metric']==k];fd[str(h)][k]={'directional':pred_stats(z,'autograd_directional','centered_directional'),'realized_fp32_symmetric_difference':pred_stats(z,'predicted_symmetric_difference','actual_symmetric_difference')}
    # Compare correction qualities within exact new parent; report missing retention as null.
    corrs={}
    for x,y in [('actual_l2','dev_recovery'),('acq_cosine','dev_new_free_retained'),('dev_recovery','dev_new_free_retained'),('dev_recovery','dev_new_choice_retained'),('g1_proxy_delta','dev_recovery'),('g1_proxy_delta','dev_new_free_retained'),('actual_l2','dev_loss_delta'),('kl_cosine','dev_recovery')]:
        z=[r for r in rows if r.get(x) is not None and r.get(y) is not None];cx=[];cy=[];n=0
        for name in PARENTS:
            g=[r for r in z if r['parent']==name]
            if len(g)<2:continue
            u=sum(r[x] for r in g)/len(g);v=sum(r[y] for r in g)/len(g);cx.extend(r[x]-u for r in g);cy.extend(r[y]-v for r in g);n+=1
        corrs[x+'__'+y]={'n':len(z),'pooled':A.pearson([r[x] for r in z],[r[y] for r in z]),'within_parent':A.pearson(cx,cy),'within_parent_groups':n}
    layers=sorted({k for r in rows for k in r['features']['layers']});layer_correlations={}
    for layer in layers:
        layer_correlations[layer]={}
        for metric in ('dev_recovery','dev_loss_delta','dev_new_free_retained','dev_new_choice_retained'):
            z=[(r['features']['layers'].get(layer,{}).get('energy_fraction',0.),r[metric]) for r in rows if r.get(metric) is not None];layer_correlations[layer][metric]={'n':len(z),'pearson':A.pearson([x for x,y in z],[y for x,y in z])}
    # Atlas predicted outcomes evaluated only after the fixed rankings lock.
    predicted=[{**r,'atlas_dev_recovery':r['atlas_prediction']['dev_recovery'],'atlas_dev_loss_delta':r['atlas_prediction']['dev_loss_delta'],'baseline_dev_recovery':r['atlas_prediction']['baseline_dev_recovery'],'baseline_dev_loss_delta':r['atlas_prediction']['baseline_dev_loss_delta']} for r in rows if r['atlas_prediction'] is not None]
    report={'identity':digest(c.identity),'status':'FORENSICS_COMPLETE','research_only':True,'production_modified':False,'certification':False,'confirmation_accessed':False,'parent_groups':groups,'candidate_attempts':len(rows),'candidate_results_locked':{r['parent']:sha(c.out/r['parent']/'result.json') for r in results},'retention_observations':sum(r['dev_new_free_retained'] is not None for r in rows),'choice_retention_observations':sum(r['dev_new_choice_retained'] is not None for r in rows),'retention_parent_groups':sum(bool(r['parent_dev_acquired_free']) for r in results),'historical_audit':historical_audit(c),'finite_difference_audit':fd,'finite_difference_audit_by_direction':{d:{k:{str(h):pred_stats([r for r in probes if r['direction']==d and r['metric']==k and r['h']==h],'predicted_symmetric_difference','actual_symmetric_difference') for h in (H,H/2)} for k in ('kl','acq')} for d in DIRECTIONS},'prediction_quality':metric_report(rows),'prediction_quality_by_parent':{p:metric_report([r for r in rows if r['parent']==p]) for p in PARENTS},'matched_direction_quality':bydir,'matched_g1_vs_kl_pairs':pairs,'prediction_quality_by_signed_radius':{str(r):metric_report([x for x in rows if x['amount']==r]) for r in (*RADII,-RADII[1])},'correlations':corrs,'layer_correlations':layer_correlations,'atlas_prediction_quality':{'dev_recovery':pred_stats(predicted,'atlas_dev_recovery','dev_recovery'),'dev_loss_delta':pred_stats(predicted,'atlas_dev_loss_delta','dev_loss_delta'),'mean_baseline_recovery':pred_stats(predicted,'baseline_dev_recovery','dev_recovery'),'mean_baseline_loss':pred_stats(predicted,'baseline_dev_loss_delta','dev_loss_delta')},'selector_comparisons':{m:{'parents':comparison[m],'fit_selected_full_gate_count':sum(r['selected_full_gate'] for r in comparison[m]),'fit_selected_count':sum(r['fit_selected'] is not None for r in comparison[m]),'total_nominated':sum(len(r['nominated']) for r in comparison[m]),'total_full_gate_nominated':sum(r['n_full_gate_in_budget'] for r in comparison[m])} for m in METHODS},'limitations':['Four related parent states in two acquisition lineages, not independent pretrained models. Historical A/B arms and exact matching parent or outcome state hashes are excluded from atlas training; other related states and exposed development tasks remain in training.','All selectors have equal candidate nomination/evaluation counts; analytical methods spend additional gradients and fit finite-difference probes; atlas training has historical cost. This is not a wall-clock matched comparison.','All candidate outcomes are evaluated for research after ranking lock. Fit-only selection within nominations is distinct from retrospective full-gate count.','No independent confirmation is opened, no generalization or production certificate. Retention is immediate; durable survival of repeated subsequent rewrites is not tested in this laboratory.','First-order gradients refer to fit objective; development outcomes are diagnostic. Directional curvature uses the residual after subtracting realized FP32 linear terms and realized direction coordinates; both raw and rounding-corrected estimates are retained. An independent empirical two-sided model is also scored. A wrong gradient can contaminate the adjusted curvature.']}
    imm(c.out/'result.json',report);emit('RESULT',report);return report

def lifecycle_fixture():
    """Actual checkpoint reload, paired scoring, ranking lock, resume and reporting.
    Historical/live Qwen-facing functions replaced by a tiny differentiable fixture.
    """
    import contextlib,io
    global Q,R
    old=(Q,R,A.Q,A.R);names=('observe','acqgrad','klgrad','margin_grad','g1_grad','g1_logits','acquisition_direction');saved={k:getattr(A,k) for k in names}
    def setup(a,ctx):
        m=torch.nn.Linear(3,1,bias=False);gn=torch.nn.Linear(1,1,bias=False)
        with torch.no_grad():m.weight.zero_()
        return SimpleNamespace(model=m,ps=list(m.parameters()),gnet=gn,grows=[{}])
    def coords(d):return d.ps[0].reshape(-1)
    def values(d):
        x=coords(d).double();return ((x[0]-.01)**2+(x[1]-.002)**2+x[2]**2,3*x[0]**2+5*x[1]**2+x[2]**2)
    def measure(d,split):
        l,k=values(d);return {'loss':float(l.detach()),'preservation':{'mean_kl':float(k.detach())}}
    def gd(d,k):
        v=values(d)[k];return [torch.autograd.grad(v,d.ps)[0].detach().clone()],float(v.detach())
    def obs(d):
        x=coords(d).detach();l,k=values(d);l=float(l.detach());k=float(k.detach());s={'loss':l,'choice':[{'id':'old','correct':True},{'id':'new','correct':float(x[0])>.001}], 'free':[{'id':'answer','correct':float(x[0])>.001}], 'preservation':{'mean_kl':k,'lost':['p'] if float(x[1])>.001 else [],'scores':[{'id':'p','baseline_margin':.1,'current_margin':.1-float(x[1])*100,'kl':k}]}};return {'fit':s,'dev':s,'g1':{'review':{'passed':float(x[1])<=.001,'lost_correct_objects':int(float(x[1])>.001),'current_fp':0,'baseline_fp':0},'predictions':[]}}
    def move(ps,vs,a):
        with torch.no_grad():
            for p,v in zip(ps,vs):
                if v is not None:p.add_(v,alpha=float(a))
    def restore(ps,ss):
        with torch.no_grad():
            for p,x in zip(ps,ss):p.copy_(x)
        need(all(torch.equal(p,x) for p,x in zip(ps,ss)),'FIXTURE_RESTORE')
    Q=SimpleNamespace(setup=setup,measure=measure,exact_restore=restore);R=SimpleNamespace(snapshot=lambda ps:[x.detach().cpu().clone() for x in ps],move=move);A.Q=Q;A.R=R
    A.observe=obs;A.acqgrad=lambda d:gd(d,0);A.klgrad=lambda d:gd(d,1);A.margin_grad=lambda d,b:([torch.tensor([[0.,1.,0.]])],'p');A.g1_grad=lambda d,r:([torch.tensor([[0.,1.,0.]])],.1);A.g1_logits=lambda d,r:coords(d)[None,:];A.acquisition_direction=lambda d,arm,prior,limit:(A.unit(gd(d,0)[0])[0],{})
    try:
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):
            root=Path(tmp);out=root/'out';out.mkdir();oldpath=root/'old';trials={};d=setup(None,None);initial=A.state_hash(d.ps);base=obs(d)
            for i,arm in enumerate(A.ARMS[:2]):
                with torch.no_grad():d.ps[0].copy_(torch.tensor([[.004+.001*i,.002,.0001]]))
                p=oldpath/'arms'/arm;p.mkdir(parents=True);torch.save({'model':d.model.state_dict()},p/'checkpoint.pt');trials[arm]={'checkpoint':sha(p/'checkpoint.pt'),'initial_sha256':initial,'final_sha256':A.state_hash(d.ps),'final':obs(d)}
            train=[];parents={}
            for i in range(24):
                x=(i+1)/100;arm=A.ARMS[2+i%4];parents[(arm,i)]='historical-'+str(i//4);train.append({'id':str(i),'arm':arm,'step':i,**dict(zip(KEYS,[x,.1*x,.2*x,.3*x,.4*x,.5*x])),'dev_recovery':x,'dev_loss_delta':-x})
            c=SimpleNamespace(out=out,old=oldpath,identity={'fixture':True},ctx=(None,),trials=trials,parents=parents,atlas={'rows':train});a=SimpleNamespace(device='cpu',budget=3)
            result=run_parent(a,c,'A_final');need(result['candidate_n']==24 and result['parent_dev_acquired_free']==['answer'],'LIFECYCLE_COUNT');need(run_parent(a,c,'A_final')==result,'LIFECYCLE_RESUME');plan=read(out/'A_final'/'plan.json');q=read(out/'A_final'/'outcomes.json');need(q['plan_sha256']==sha(out/'A_final'/'plan.json') and all(v['state_sha256']==r['state_sha256'] for r in plan['pool'] for v in [q['rows'][r['id']]]),'LIFECYCLE_REPLAY_LOCK');need(len(q['rows'])==24 and any(v['dev_new_free_retained']==1. for v in q['rows'].values()),'LIFECYCLE_RETENTION')
            r2=run_parent(a,c,'B_next');need(r2['parent_sha256']!=trials[A.ARMS[1]]['final_sha256'],'LIFECYCLE_NEW_STATE')
            f=out/'A_final'/'outcomes.json';f.write_text('{}')
            try:run_parent(a,c,'A_final')
            except RuntimeError:pass
            else:raise AssertionError('LIFECYCLE_TAMPER')
    finally:
        Q,R,A.Q,A.R=old
        for k,v in saved.items():setattr(A,k,v)

def selftest():
    # Actual numerical fixture tests of the directional audit and predictor/ranker.
    global Q,R
    old=(Q,R,A.Q,A.R);torch.set_num_threads(1)
    m=torch.nn.Linear(2,1,bias=False);ps=list(m.parameters());
    with torch.no_grad():ps[0].copy_(torch.tensor([[.25,-.125]]))
    d=SimpleNamespace(model=m,ps=ps);ss=[ps[0].detach().clone()];v=[torch.tensor([[1.,0.]])]
    def measure(d,split):
        x,y=d.ps[0].detach().double().reshape(-1);return {'loss':float((x-1)**2+y*y),'preservation':{'mean_kl':float(3*x*x+y*y)}}
    def restore(ps,ss):
        with torch.no_grad():
            for p,x in zip(ps,ss):p.copy_(x)
        need(all(torch.equal(p,x) for p,x in zip(ps,ss)),'TEST_RESTORE')
    def move(ps,v,h):
        with torch.no_grad():
            for p,x in zip(ps,v):
                if x is not None:p.add_(x,alpha=h)
    Q=SimpleNamespace(measure=measure,exact_restore=restore);R=SimpleNamespace(move=move);A.Q=Q;A.R=R
    try:
        ga=[torch.tensor([[-1.5,-.25]])];gp=[torch.tensor([[1.5,-.25]])];z=scalar_fit(d);pp=direction_probes(d,ss,v,ga,gp,z);need(all(abs(q['metrics']['kl']['centered_directional']-1.5)<.002 and q['metrics']['kl']['resolved_sign_agreement'] for q in pp),'FD_SIGN');need(all(abs(q['metrics']['kl']['curvature']-6)<.01 for q in pp),'FD_CURVATURE');need(torch.equal(ps[0],ss[0]),'FD_RESTORE')
        # Exact quadratic prediction wins at a held-out displacement.
        r=.001;actual=probe(d,ss,v,r,ga,gp)['kl']-z['kl'];linear=1.5*r;quad=linear+3*r*r;need(abs(quad-actual)<abs(linear-actual),'QUADRATIC_HELDOUT')
        training=[]
        for i in range(20):
            x=i/20;training.append({**dict(zip(KEYS,[x,.1*x,.2*x,.3*x,.4*x,.5*x])),'parent':'p'+str(i//4),'dev_recovery':x,'dev_loss_delta':-x})
        mod=fit_predictor(training);need(mod['train_n']==20 and mod['parent_n']==5,'RIDGE_TRAINING');pred=atlas_predict(mod,training[10]);need(abs(pred['dev_recovery']-.5)<.1,'RIDGE_PREDICT')
        before={'fit':{'loss':2.,'preservation':{'mean_kl':.1}},'dev':{'loss':2.,'preservation':{'mean_kl':.1}}};rows=[{'id':str(i),'predicted_kl_delta':-i*.01,'predicted_acq_delta':0.,'quadratic_kl_delta':-i*.01,'quadratic_acq_delta':0.,'atlas_prediction':{'dev_recovery':i*.1,'dev_loss_delta':0.}} for i in range(6)];rank=rank_plan(rows,before,3,SEED);need(rank['linear']==['5','4','3'] and rank['quadratic']==rank['linear'] and rank['atlas_informed']==rank['linear'] and len(rank['blind'])==3,'RANK_LOCK');out={str(i):{'fit_eligible':i!=5,'fit_rank':[-i,0.],'full_gate':i==3} for i in range(6)};need(fit_pick(rank['linear'],out)=='4','FIT_PICK_NOT_DEV_ORACLE');need(pred_stats([{'x':1.,'y':-1.}],'x','y')['sign_agreement']==0.,'SIGN_INVERSION');need(pred_stats([{'x':0.,'y':0.}],'x','y')['sign_agreement'] is None,'UNRESOLVED_SIGN')
        c=SimpleNamespace(atlas={'rows':[{'arm':'a','step':1,**training[0]},{'arm':'b','step':1,**training[1]},{'arm':'c','step':1,**training[1]}]},parents={('a',1):'heldout',('b',1):'train',('c',1):'train'});z,n=old_training(c,{'heldout'});need(n==1 and len(z)==1,'EXACT_PARENT_EXCLUSION_AND_DEDUP')
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'plan.json';imm(p,rank);h=sha(p);need(read(p)==rank,'PLAN_LOCK');p.write_text('{}');need(sha(p)!=h,'LOCK_TAMPER')
    finally:Q,R,A.Q,A.R=old
    lifecycle_fixture()
    emit('SELFTEST',{'checkpoint_to_ranked_candidate_lifecycle':True,'actual_tensor_centered_gradient_sign':True,'second_order_heldout_prediction':True,'exact_restoration':True,'unresolved_sign_handling':True,'group_weighted_ridge':True,'exact_parent_exclusion_and_dedup':True,'equal_budget_preselection':True,'fit_only_candidate_selection':True,'lock_tamper':True,'live_qwen_cuda':False,'full_installed_0124_integration':False})

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','selftest','run','parent','finish'),nargs='?',default='audit');p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');p.add_argument('--device',default='cuda');p.add_argument('--budget',type=int,default=3);p.add_argument('--parent',choices=PARENTS);a=p.parse_args();torch.set_num_threads(min(4,torch.get_num_threads()))
    if a.command=='selftest':return selftest()
    need(1<=a.budget<=4,'BUDGET_RANGE');c=context(a)
    if a.command=='audit':
        for arm in A.ARMS[:2]:need((c.old/'arms'/arm/'checkpoint.pt').is_file(),'CHECKPOINT_MISSING')
        h=historical_audit(c);emit('AUDIT',{'ready':True,'identity':c.identity,'historical_attempts':h['rows'],'historical_signed_delta_arithmetic_verified':True,'checkpoint_file_presence':True,'checkpoint_hash_checked_at_parent_load':True,'confirmation_unused':True,'model_loaded':False,'maximum_candidates':len(PARENTS)*len(DIRECTIONS)*(len(RADII)+1),'max_scratch_direction_bytes':6*596049920*4});return
    prepare(c)
    if a.command in ('parent','run'):
        ha=historical_audit(c);imm(c.out/'historical-audit.json',ha);emit('HISTORICAL_AUDIT',ha)
    if a.command=='parent':need(a.parent is not None,'PARENT_REQUIRED');return run_parent(a,c,a.parent)
    if a.command=='run':
        for name in PARENTS:run_parent(a,c,name);clean()
    results=[]
    for name in PARENTS:
        p=c.out/name;r=read(p/'result.json');need(r['identity']==digest(c.identity) and r['plan_sha256']==sha(p/'plan.json') and r['outcomes_sha256']==sha(p/'outcomes.json'),'PARENT_RESULT_DRIFT');results.append(r)
    return summarize(c,results)
if __name__=='__main__':main()
