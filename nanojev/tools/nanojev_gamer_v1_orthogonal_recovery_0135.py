"""0135: two-level, time-budgeted recovery screening; no production writes."""
from __future__ import annotations
import argparse, itertools, math, random, time
from pathlib import Path
from types import SimpleNamespace
import torch
from tools import nanojev_gamer_v1_recovery_continuation_0134 as C
R=C.R; P=C.P; L=C.L; T=R.T; need=L.need
TAG='G12_0135_ORTHOGONAL'
FACTORS=('magnitude','inverse','participation','hard','poles','line_search','adaptive')
CHANNELS=('choice','free','strict','marked','preservation')


def emit(k,v): print(TAG+'_'+k+' '+L.json.dumps(v,sort_keys=True,allow_nan=False),flush=True)


def design(size,active,fixed):
    """Walsh binary OA; L16/32 odd-parity columns avoid main/two-factor alias."""
    cols={4:[1,2,3],8:list(range(1,8)),16:[1,2,4,8,7,11,13],32:[1,2,4,8,16,7,11]}
    need(len(set(active))==len(active) and not set(active)&set(fixed),'FACTOR_DUPLICATE_OR_FIXED')
    if size==128:
        rows=[dict(zip(active,bits)) for bits in itertools.product((0,1),repeat=len(active))]; col={f:1<<i for i,f in enumerate(active)}
    else:
        need(len(active)<=len(cols[size]),'TOO_MANY_FACTORS_FOR_ARRAY');col=dict(zip(active,cols[size]));rows=[{f:(i&v).bit_count()%2 for f,v in col.items()} for i in range(size)]
    rows=[{**dict.fromkeys(FACTORS,0),**fixed,**r} for r in rows]
    # With fewer active factors a larger array intentionally contains replicates.
    for f in active:need(sum(r[f] for r in rows)*2==len(rows),'UNBALANCED')
    for f,g in itertools.combinations(active,2):need(all(sum(r[f]==i and r[g]==j for r in rows)*4==len(rows) for i,j in itertools.product((0,1),repeat=2)),'NOT_ORTHOGONAL')
    aliases={}
    for f,v in col.items():aliases.setdefault(v,[]).append(f)
    for f,g in itertools.combinations(active,2):aliases.setdefault(col[f]^col[g],[]).append(f+'*'+g)
    return rows,{str(k):v for k,v in sorted(aliases.items()) if len(v)>1}


def fresh():
    rows=[]
    def add(k,q,a,b):rows.append({'kind':k,'id':L.digest(q)[:24],'prompt':q,'answer':str(a),'wrong':str(b)})
    for i in range(8):
        x=91357+211*i;y=61+13*i;z=19+3*i
        add('math',f'Compute the signed difference when {x+y} is subtracted from {x}.',-y,y)
        add('math',f'Compute {z} plus negative {y}.',z-y,y-z)
        add('preserve',f'Which integer is less, {-x} or {-y}?',-x,-y)
    for n,o,p,w in [('Faye','kettle','scullery','porch'),('Omar','brush','workshop','lobby'),('Lina','map','suitcase','desk'),('Hugo','key','basket','shelf')]:
        add('preserve',f'{n} stored the {o} in the {p}. Where was the {o} stored?',p,w)
    return rows


def accuracy(base,score):
    b,s=R.sets(base),R.sets(score);counts={k:{'retained':len(b[k]&s[k]),'total':len(b[k]),'missing':sorted(b[k]-s[k]),'other_gains':sorted(s[k]-b[k])} for k in CHANNELS}
    vals=[v['retained']/v['total'] for v in counts.values() if v['total']]
    need(bool(vals),'NO_BASELINE_CAPABILITIES');return sum(vals)/len(vals),counts


def gate(base,prior,after,limit):
    ok,detail=R.fit_guard(base,prior,after,limit);b,p,t=map(R.sets,(base,prior,after));lost=sorted((b['marked']&p['marked'])-t['marked']);detail['new_original_losses']['marked']=lost
    return ok and not lost,detail


def auc(points,horizon):
    """Zero-order hold: a completed correction becomes available at its measured time."""
    prev=0.;val=points[0]['accuracy'];area=0.
    for p in points[1:]:
        t=min(horizon,p['seconds']);area+=max(0.,t-prev)*val;prev=t
        if p['seconds']>horizon:break
        val=p['accuracy']
    return (area+max(0.,horizon-prev)*val)/horizon


class BudgetEnd(Exception):pass
class Masked:
    """Fixed mask within a linear solve, refreshed per iteration. J M J^T, not J J^T then mask."""
    def __init__(self,op,p,seed,deadline):self.op=op;self.p=p;self.seed=seed;self.deadline=deadline;self.products=0
    def check(self):
        if time.monotonic()>=self.deadline:raise BudgetEnd()
    def jt(self,u):
        self.check();v=self.op.jt(u.float())
        if self.p<1:
            g=torch.Generator(device=v[0].device).manual_seed(self.seed)
            with torch.no_grad():
                for x in v:
                    need(x.is_contiguous(),'MASK_NONCONTIGUOUS_GRADIENT')
                    for chunk in x.view(-1).split(R.CHUNK):chunk.mul_(torch.rand(chunk.shape,device=chunk.device,generator=g)<self.p)
        return v
    def j(self,v):self.check();return self.op.j(v).double()
    def kernel(self,u):
        v=self.jt(u);z=self.j(v);del v;self.products+=1;return z


def protected(M,layout,groups,desired,current,base,prior,extra):
    """Index signed canonical margins, not the per-order margins or log probabilities.
    Preservation raw canonical sign is supplied by the original reference.
    All still-correct original choice/preservation cases get linear inequalities.
    """
    b,p=R.sets(base),R.sets(prior);out=[];off=0
    for i,(z,now,sc) in enumerate(zip(desired,current,M.scales)):
        for k in groups:
            if k not in z:continue
            n=z[k].numel();ids=layout[i][k] if k in ('choice','pres') else []
            if ids:
                # choice: n=3*c; pres: n=(2*top+3)*c; layout stores canonical IDs between top and per-order margins.
                if k=='choice': count=n//3;start=0
                else:
                    count=len(set(ids));need(count>0 and n>=3*count,'PRES_LAYOUT');start=n-3*count
                for j in range(start,start+count):
                    name=ids[j];factor=float(sc[k][j])*extra.get(k,1.);target=float(z[k][j]);v=float(now[k][j]);sign=1. if k=='choice' or target>0 else -1.
                    cat='choice' if k=='choice' else 'preservation'
                    if name not in b[cat]&p[cat]:continue
                    m=sign*v*factor;need(m>0,'PROTECTED_MARGIN_SIGN_MISMATCH:'+name)
                    # Preserve at least 10% of the present positive margin, so zero is feasible.
                    out.append((off+j,sign,m*.9,name))
            off+=n
    return out


def reduced(A,r,radius,constraints,gradient=False):
    """Small convex trust-region problem with hard linearized margins.
    In gradient mode project the Cauchy step onto the feasible reduced space.
    Solve in radius-normalized coordinates, validate feasibility independently.
    """
    import numpy as np
    from scipy.optimize import minimize
    if not constraints:
        z,receipt=T.trust(A,r,radius);return z,{'status':'UNCONSTRAINED','trust':receipt}
    H=A.numpy()*radius;b=r.numpy();scale=max(float(np.linalg.norm(b)),1e-12);H=H/scale;b=b/scale
    idx=[v[0] for v in constraints];sg=np.array([v[1] for v in constraints]);room=np.array([v[2] for v in constraints]);G=sg[:,None]*A[idx].numpy()*radius
    norm=np.maximum(np.maximum(np.linalg.norm(G,axis=1),room),1e-12);G=G/norm[:,None];room=room/norm
    if gradient:
        # Direction in first basis column is not necessarily pure gradient after whitening.
        # Project the full-space Cauchy step (A.T r = weight-coordinate gradient).
        g=H.T@b;den=float(np.linalg.norm(H@g)**2);alpha=min(1/max(float(np.linalg.norm(g)),1e-30),float(g@g)/max(den,1e-30));goal=alpha*g
        fun=lambda x:.5*float((x-goal)@(x-goal));jac=lambda x:x-goal
    else:
        fun=lambda x:.5*float((H@x-b)@(H@x-b));jac=lambda x:H.T@(H@x-b)
    z0=np.zeros(A.shape[1]);cons=[{'type':'ineq','fun':lambda x:1-float(x@x),'jac':lambda x:-2*x},{'type':'ineq','fun':lambda x:room+G@x,'jac':lambda x:G}]
    sol=minimize(fun,z0,jac=jac,constraints=cons,method='SLSQP',options={'ftol':1e-11,'maxiter':200});x=sol.x;feasible=bool(np.isfinite(x).all() and np.linalg.norm(x)<=1+1e-7 and np.min(room+G@x)>=-1e-7 and fun(x)<=fun(z0)+1e-10)
    if not sol.success or not feasible:return torch.zeros(A.shape[1],dtype=torch.float64),{'status':'CONSTRAINED_SOLVE_FAILED','message':str(sol.message),'feasible':feasible}
    return torch.from_numpy(x.copy())*radius,{'status':'CONSTRAINED_FEASIBLE','iterations':int(sol.nit),'min_normalized_slack':float(np.min(room+G@x)),'protected_count':len(idx),'radius_fraction':float(np.linalg.norm(x))}


def propose(mask,r,radius,k,hard,inverse):
    if not inverse and not hard:
        g=mask.jt(r);j=mask.j(g);wn=L.vnorm(g);sc=min(radius/max(wn,1e-30),max(0.,float(r@j)/max(float(j@j),1e-30)));return g,sc,j*sc,{'status':'CAUCHY','products':1}
    # Start with residual, then use most endangered constraint normal(s), then Krylov.
    qs=[];ys=[];seeds=[];rn=float(r.norm());need(rn>0,'ZERO_RESIDUAL')
    # Estimate danger using actual first kernel response; seed weakest predicted slack.
    q=r/rn
    for i in range(k):
        y=mask.kernel(q);qs.append(q);ys.append(y)
        if i==0 and hard:
            scale=min(radius/math.sqrt(max(float(q@y),1e-30)),max(0.,float(r@y)/max(float(y@y),1e-30)))
            # Worst predicted relative margin loss first, including the known blocker if it is endangered.
            ranked=sorted(hard,key=lambda v:(v[1]*float(y[v[0]])*scale+v[2])/max(v[2],1e-12))
            for idx,sign,room,name in ranked[:max(0,k-1) if not inverse else min(2,k-1)]:
                s=torch.zeros_like(r);s[idx]=sign;seeds.append(s)
        Q=torch.stack(qs,1); candidates=seeds+[y] if inverse else seeds
        q=None
        while candidates:
            w=candidates.pop(0);seeds=[s for s in candidates if s is not y]
            for _ in range(2):w=w-Q@(Q.T@w)
            wn=float(w.norm())
            if wn>1e-10:q=w/wn;break
        if q is None:break
    Q=torch.stack(qs,1);Y=torch.stack(ys,1);B,geo=T.geometry(Q,Y);A=Y.cpu()@B;z,receipt=reduced(A,r.cpu(),radius,hard,gradient=not inverse)
    if float(z.norm())<1e-15:return None,0.,torch.zeros_like(r),{'status':receipt['status'],'reduced':receipt,'rank':geo['rank'],'products':len(qs)}
    u=(Q.cpu()@B@z).to(r.device);g=mask.jt(u);wn=L.vnorm(g);sc=min(1.,radius/max(wn,1e-30));pred=mask.j(g)*sc;err=float((pred.cpu()-A@z).norm())/max(float((A@z).norm()),1e-12)
    need(err<.05,'MASKED_OPERATOR_MISMATCH');return g,sc,pred,{'status':receipt['status'],'reduced':receipt,'rank':geo['rank'],'products':len(qs),'operator_relative_error':err}


def solve(d,c,M,layout,desired,base,source,a,row,seed):
    start=time.monotonic();deadline=start+a.seconds;current=M.capture();groups=C.BOTH if row['poles'] else C.PRECISE;extra={}
    if row['poles']:extra,_=P.calibration(M,current,desired);extra={k:min(a.pole_cap,v) for k,v in extra.items()}
    op,target,seg=C.bind(M,groups,desired,[{} for _ in current],extra);common,ct,cs=C.bind(M,C.PRECISE,desired,[{} for _ in current],{});common0=P.norm(ct-common.values().double());radius=a.high_radius if row['magnitude'] else a.low_radius;initial_radius=radius;participation=a.high_participation if row['participation'] else a.low_participation;prior=source;score,counts=accuracy(base,source);points=[{'seconds':0.,'accuracy':score,'counts':counts,'kl':source['historical']['preservation']['mean_kl']}];hist=[];spent=0;stale=0;stop='STEP_LIMIT';limit=a.steps*(a.krylov+1) if not row['inverse'] else a.steps;budget=a.steps*(a.krylov+1)
    for i in range(limit):
        if time.monotonic()>=deadline:stop='TIME_BUDGET';break
        left=budget-spent;want=a.krylov if row['inverse'] else min(3,a.krylov) if row['hard'] else 0
        if left<(want+1 if want else 1):stop='PAIR_BUDGET';break
        if stale>=3:stop='STALLED';break
        before=op.values().double();r=target-before;rn=P.norm(r)
        if rn<=1e-7:stop='RESIDUAL_TOLERANCE';break
        hard=protected(M,layout,groups,desired,M.capture(),base,prior,extra) if row['hard'] else []
        mask=Masked(op,participation,seed+i*1000003,deadline);calls=dict(op.calls);trials=[];selected=None;snap=None;g=None;receipt={}
        applied_alpha=None;last_trial_cost=None
        try:
            g,sc,pred,receipt=propose(mask,r,radius,want or 1,hard,bool(row['inverse']))
            if g is not None and sc>0:
                snap=L.Snapshot(d.ps)
                # Each trial is relative to the SAME step parent. A validated
                # in-budget incumbent is logically committed immediately;
                # later trials are speculative and cannot erase it on timeout.
                cap=radius/max(L.vnorm(g)*sc,1e-30)
                alphas=list(dict.fromkeys(min(cap,v) for v in (a.extended_alphas if row['line_search'] else (1.,.5,.25,.125)) if v>0))
                for alpha in alphas:
                    mask.check()
                    # A measured previous trial is a planning estimate, not a hard bound.
                    # Do not spend the rest of a row on a likely late speculative trial.
                    if selected is not None and last_trial_cost is not None and deadline-time.monotonic()<last_trial_cost:
                        stop='TIME_BUDGET_FORECAST';emit('SEARCH_CUTOFF',{'step':i+1,'remaining_seconds':max(0.,deadline-time.monotonic()),'previous_trial_seconds':last_trial_cost,'incumbent_alpha':selected[0]['alpha']});break
                    trial_start=time.monotonic()
                    if hard and any(room+sg*float(pred[idx])*alpha < -1e-6*max(room,1e-6) for idx,sg,room,_ in hard):
                        trials.append({'alpha':alpha,'accepted':False,'reason':'LINEAR_MARGIN_CONSTRAINT'});continue
                    snap.move(g,sc*alpha);applied_alpha=alpha;now=op.values().double();rr=P.norm(target-now)/rn;rec={'alpha':alpha,'ratio':rr,'predicted_ratio':P.norm(r-alpha*pred)/rn,'prediction_error':P.norm(now-before-alpha*pred),'accepted':False,'feasible':False}
                    if rr<1-1e-6:
                        after=R.fit_eval(d,c,a,long=True)
                        # Retain all original-correct identities already restored by
                        # an earlier committed trial, not merely the step parent.
                        ok,detail=gate(base,selected[1] if selected is not None else prior,after,a.max_kl);rec['guard']=detail
                        if ok:
                            mv=snap.diff();ok=mv['l2']<=radius*1.01;rec['movement']={k:mv[k] for k in ('l2','changed','eligible')}
                        if ok:
                            rec['feasible']=True;rec['accuracy'],rec['counts']=accuracy(base,after)
                    L.sync(d.device);ready=time.monotonic();last_trial_cost=ready-trial_start
                    rec['ready_seconds']=ready-start;rec['trial_seconds']=last_trial_cost;rec['within_budget']=ready<=deadline
                    if rec['feasible'] and rec['within_budget'] and (selected is None or (rec['accuracy'],-rr)>(selected[0]['accuracy'],-selected[0]['ratio'])):
                        if selected is not None:selected[0]['superseded']=True
                        rec['accepted']=True;rec['committed_seconds']=ready-start;selected=(rec,after)
                        points.append({'seconds':ready-start,'accuracy':rec['accuracy'],'counts':rec['counts'],'kl':rec['guard']['kl']})
                        emit('COMMIT',{'step':i+1,'alpha':alpha,'seconds':ready-start,'accuracy':rec['accuracy'],'ratio':rr})
                    if not rec['within_budget']:rec['reason']='LATE_TRIAL_NO_CREDIT';stop='TIME_BUDGET'
                    trials.append(rec);emit('TRIAL',{'step':i+1,**{k:v for k,v in rec.items() if k!='counts'}})
                    if stop=='TIME_BUDGET' or (selected and not row['line_search']):break
            else:stale+=1;radius=radius*.5 if row['adaptive'] else radius
        except BudgetEnd:
            # Expiry during speculative work is not a reason to discard a
            # candidate that already passed and was committed in time.
            stop='TIME_BUDGET'
        except BaseException:
            if snap is not None:snap.restore()
            snap=None;selected=None
            raise
        finally:
            if snap is not None:
                if selected is not None:
                    rec,chosen=selected
                    # Administrative replay of the committed candidate (not a
                    # new optimization result). No second AUC credit on replay.
                    if applied_alpha!=rec['alpha']:snap.move(g,sc*rec['alpha'])
                    L.sync(d.device);rec['endpoint_selected']=True;prior=chosen;stale=0
                    if row['adaptive']:radius=min(a.max_radius,radius*1.5) if rec['alpha']>=1 else radius*.5
                else:
                    snap.restore();L.sync(d.device);stale+=1;radius=radius*.5 if row['adaptive'] else radius
            used=max(op.calls['jvp']-calls['jvp'],op.calls['vjp']-calls['vjp']);spent+=used;need(spent<=budget,'PAIR_BUDGET_EXCEEDED');del g,snap;P.cleanup(a.device)
        hist.append({'step':i+1,'trials':trials,'solver':receipt,'accepted':bool(selected),'spent_pairs':spent,'radius':radius,'seconds':time.monotonic()-start})
        emit('STEP',{'step':i+1,'accepted':bool(selected),'accuracy':points[-1]['accuracy'],'last_accepted_seconds':points[-1]['seconds'],'elapsed_seconds':time.monotonic()-start,'pairs':spent,'radius':radius,'common_residual':P.norm(ct-common.values().double())})
        if stop in ('TIME_BUDGET','TIME_BUDGET_FORECAST'):break
    end=P.norm(ct-common.values().double());final=R.fit_eval(d,c,a,long=True);final_accuracy,final_counts=accuracy(base,final);need(final_counts==points[-1]['counts'],'FIT_REPLAY_DRIFT');final_ok,final_guard=gate(base,source,final,a.max_kl)
    return {'factors':row,'mask_seed':seed,'participation':participation,'initial_radius':initial_radius,'pole_scales':extra,'history':hist,'trajectory':points,'accuracy_auc':auc(points,a.seconds),'channel_auc':{k:auc([{'seconds':p['seconds'],'accuracy':p['counts'][k]['retained']/p['counts'][k]['total']} for p in points],a.seconds) for k in CHANNELS if points[0]['counts'][k]['total']},'initial_accuracy':points[0]['accuracy'],'final_accuracy':final_accuracy,'final_counts':final_counts,'final_guard':final_guard,'guard_pass':final_ok,'common_ratio':end/max(common0,1e-30),'calls':dict(op.calls),'derivative_pairs':spent,'stop':stop,'seconds':time.monotonic()-start,'state_sha256':c.A.state_hash(d.ps)}


def effects(rows,active,results):
    """Descriptive high-minus-low contrasts, not de-aliased causal effects."""
    out={}
    for f in active:
        d={}
        for k in ('accuracy_auc','final_accuracy','common_ratio'):
            low=[q[k] for q in results if not q['factors'][f]];high=[q[k] for q in results if q['factors'][f]]
            d[k]={'low_mean':sum(low)/len(low),'high_mean':sum(high)/len(high),'high_minus_low':sum(high)/len(high)-sum(low)/len(low)}
        out[f]=d
    return out


def context(a,rows,aliases):
    root=Path(a.root).resolve();pa=SimpleNamespace(root=str(root),output=None,device=a.device,batch=2,parents=a.parents,arms=list(C.ARMS),steps=4,krylov=4,radius=.003,max_radius=.025,max_kl=.1,long_budget=128,target_boost=4.,pole_cap=1000.)
    b,c,old,_,parent=C.context(pa);cfg={k:v for k,v in vars(a).items() if k not in ('command','root','output')};ident={'source':L.sha(__file__),'0134_source':L.sha(C.__file__),'parent':parent,'config':cfg,'design':rows,'aliases':aliases,'fresh_digest':L.digest(fresh()),'research_only':True,'confirmation_unused':True}
    out=Path(a.output).resolve() if a.output else root/('g1-g2-orthogonal-recovery-0135-'+L.digest(ident)[:12]);need(out.parent==root and out.name.startswith('g1-g2-orthogonal-recovery-0135'),'OUTPUT_SCOPE');return b,c,old,out,ident


def live(a,b,c,old,out,ident):
    need(not out.exists() or not any(out.iterdir()) or (out/'identity.json').exists(),'OUTPUT_NOT_OURS');L.lock(out/'identity.json',ident);identity=L.digest(ident);rows=ident['design'];deck=fresh();jobs=[(i,seed) for i in range(len(rows)) for seed in a.mask_seeds];random.Random(a.order_seed).shuffle(jobs);L.lock(out/'execution-order.json',{'jobs':[list(j) for j in jobs]});parents=ident['parent']['parents']
    if (out/'result.json').exists():
        q=L.read(out/'result.json');locked=L.read(out/'fit-lock.json');need(q['identity']==locked['identity']==identity and q['fit_lock_sha256']==L.sha(out/'fit-lock.json'),'RESULT_DRIFT');need(set(locked['arms'])=={f'{n}/r{i:03d}-s{s}' for n in parents for i,s in jobs},'LOCK_COVERAGE')
        for key,rr in locked['arms'].items():
            dest=out/'arms'/key;need(L.read(dest/'receipt.json')==rr and L.sha(dest/'fit.json')==rr['fit_sha256'] and L.sha(dest/'student.pt')==rr['checkpoint_sha256'] and L.sha(dest/'evaluation.json')==q['evaluation_sha256'][key],'COMPLETED_ARM_DRIFT:'+key)
        emit('RESULT_REUSED',{'report':str(out/'result.json'),'status':q['status']});return
    start=time.monotonic();d,m=L.setup(b,c);a.fit_rows=P.deck(d,d.train,c.A);a.dev_rows=P.deck(d,d.dev,c.A);a.fresh_rows=R.fresh();need(not {x['prompt'] for x in deck}&({x['r']['prompt'] for s in (d.train,d.dev,d.pres,d.dp) for x in s}|{x['prompt'] for x in C.fresh()+R.fresh()+P.fresh()+L.fresh_cards()}),'FRESH_COLLISION');L.lock(out/'deck.json',{'fresh':deck});original=L.Snapshot(d.ps);h=c.A.state_hash(d.ps);need(h==L.read(old/'result.json')['original_state_sha256'],'ORIGINAL_DRIFT');M=P.Measure(d,m,a.fit_rows);layout=C.case_layout(d,m,c.A);del m;target=L.read(old/'target-measurements.json');desired=[{k:torch.tensor(v,dtype=torch.float32) for k,v in z.items()} for z in target['coordinates']];need(target['original_state_sha256']==h and len(desired)==len(M.ref) and all(set(x)==set(y) and all(x[k].shape==y[k].shape and torch.allclose(x[k],y[k].cpu(),atol=2e-5,rtol=2e-5) for k in x) for x,y in zip(desired,M.ref)),'TARGET_REPLAY_DRIFT');base=R.fit_eval(d,c,a,long=True);need(not base['historical']['preservation']['lost'] and c.A.graph_state(d)['review']['passed'],'BASE_GUARD');receipts={};fitrows={};controls={};results={};summary={}
    try:
        for name,pr in parents.items():
            folder=old/'arms'/name;R.load_checkpoint(folder/'student.pt',d.ps,pr['checkpoint_sha256']);need(c.A.state_hash(d.ps)==pr['state_sha256'],'PARENT_STATE');source=R.fit_eval(d,c,a,long=True);score,counts=accuracy(base,source);controls[name]={'accuracy_auc':score,'final_accuracy':score,'counts':counts,'state_sha256':pr['state_sha256'],'kl':source['historical']['preservation']['mean_kl']};L.lock(out/f'{name}-control.json',controls[name]);fitrows[name]=[]
            for i,seed in jobs:
                key=f'{name}/r{i:03d}-s{seed}';dest=out/'arms'/key;rp=dest/'receipt.json';ck=dest/'student.pt'
                if rp.exists():
                    rr=L.read(rp);need(rr['identity']==identity and rr['parent']==pr and rr['factors']==rows[i] and rr['mask_seed']==seed and L.sha(dest/'fit.json')==rr['fit_sha256'] and L.sha(ck)==rr['checkpoint_sha256'],'RESUME_DRIFT:'+key);q=L.read(dest/'fit.json');need(q['state_sha256']==rr['state_sha256'],'RESUME_STATE_DRIFT');emit('REUSED',{'arm':key})
                else:
                    R.load_checkpoint(folder/'student.pt',d.ps,pr['checkpoint_sha256']);need(c.A.state_hash(d.ps)==pr['state_sha256'],'PARENT_RESTORE');emit('ARM_BEGIN',{'arm':key,'factors':rows[i],'seed':seed,'seconds_budget':a.seconds,'pair_budget':a.steps*(a.krylov+1)})
                    q=solve(d,c,M,layout,desired,base,source,a,rows[i],seed);L.atomic(dest/'fit.json',q);ch=R.save_checkpoint(ck,d.ps);rr={'identity':identity,'parent':pr,'factors':rows[i],'mask_seed':seed,'fit_sha256':L.sha(dest/'fit.json'),'checkpoint_sha256':ch,'state_sha256':q['state_sha256']};L.lock(rp,rr);emit('FIT_LOCKED',{'arm':key,'accuracy_auc':q['accuracy_auc'],'final_accuracy':q['final_accuracy'],'common_ratio':q['common_ratio'],'pairs':q['derivative_pairs'],'seconds':q['seconds'],'stop':q['stop']})
                receipts[key]=rr;fitrows[name].append({'arm':key,'factors':rows[i],'seed':seed,**{k:q[k] for k in ('accuracy_auc','final_accuracy','common_ratio','guard_pass','seconds','derivative_pairs','stop')}});P.cleanup(a.device)
        # Fit-only selection BEFORE any development or fresh scoring.
        for name,qs in fitrows.items():
            byrow=[]
            for i,row in enumerate(rows):
                rs=[q for q in qs if q['arm'].split('/')[1].startswith(f'r{i:03d}-')];need(len(rs)==len(a.mask_seeds),'REPLICATE_COVERAGE');byrow.append({'row':i,'factors':row,'all_fit_guards_pass':all(q['guard_pass'] for q in rs),**{k:sum(q[k] for q in rs)/len(rs) for k in ('accuracy_auc','final_accuracy','common_ratio')}})
            ranked=sorted((q for q in byrow if q['all_fit_guards_pass']),key=lambda q:(-q['accuracy_auc'],-q['final_accuracy'],q['common_ratio'],q['row']));winner=ranked[0] if ranked and (ranked[0]['accuracy_auc'],ranked[0]['final_accuracy'])>(controls[name]['accuracy_auc'],controls[name]['final_accuracy']) else None
            summary[name]={'unchanged':controls[name],'rows':byrow,'descriptive_effects':effects(rows,a.factors,byrow),'fit_ranked_rows':[q['row'] for q in ranked],'fit_nominated_row':winner['row'] if winner else None}
        L.lock(out/'fit-ranking.json',{'identity':identity,'summary':summary,'selection':'fit_accuracy_auc_then_final_accuracy_then_common_residual','fresh_accessed':False});L.lock(out/'fit-lock.json',{'identity':identity,'arms':receipts,'ranking_sha256':L.sha(out/'fit-ranking.json'),'fresh_digest':ident['fresh_digest']})
        original.restore();need(c.A.state_hash(d.ps)==h,'ORIGINAL_RESTORE');base_eval,ref=C.observe(d,c,a,deck);L.atomic(out/'baseline-eval.json',base_eval)
        for name,pr in parents.items():
            folder=old/'arms'/name;original.restore();R.perturb(d.ps,float(name.split('-')[0]),R.SEED);need(c.A.state_hash(d.ps)==pr['source_sha256'],'DAMAGE_REPLAY');damaged,_=C.observe(d,c,a,deck,ref);L.atomic(out/f'{name}-damage-eval.json',damaged);R.load_checkpoint(folder/'student.pt',d.ps,pr['checkpoint_sha256']);need(c.A.state_hash(d.ps)==pr['state_sha256'],'CONTROL_REPLAY');parent,_=C.observe(d,c,a,deck,ref);L.atomic(out/f'{name}-parent-eval.json',parent)
            for i,seed in jobs:
                key=f'{name}/r{i:03d}-s{seed}';dest=out/'arms'/key;rr=receipts[key];R.load_checkpoint(dest/'student.pt',d.ps,rr['checkpoint_sha256']);need(c.A.state_hash(d.ps)==rr['state_sha256'],'ENDPOINT_REPLAY');after,_=C.observe(d,c,a,deck,ref);hist=R.comparison(base_eval,damaged,after,c,a.max_kl);cont=R.comparison(base_eval,parent,after,c,a.max_kl);new=C.fresh_scores(base_eval['new_fresh'],damaged['new_fresh'],parent['new_fresh'],after['new_fresh']);marked_complete=all(not hist['splits'][split]['marked']['unrecovered_ids'] and not hist['splits'][split]['marked']['newly_lost_ids'] for split in ('fit','dev','fresh'));passed=bool(hist['pass'] and marked_complete and new['damage_count'] and not new['remaining_losses'] and not new['new_losses'] and new['mean_kl']<=a.max_kl and not new['both_order_diagnostic']['newly_lost_ids'] and not new['both_order_diagnostic']['unrecovered_ids']);q={'historical':hist,'continuation':cont,'new_fresh':new,'historical_marked_complete':marked_complete,'pass':passed};L.atomic(dest/'evaluation.json',{'receipt':rr,'score':after,'comparison':q});results[key]=q;emit('EVAL',{'arm':key,'historical_safety':hist['historical_safety'],'fresh_damage':new['damage_count'],'fresh_recovered':new['recovered_count'],'fresh_new_losses':new['new_losses'],'additional_historical_recovery':cont['heldout_recovered_count'],'pass':passed});P.cleanup(a.device)
    finally:original.restore();need(c.A.state_hash(d.ps)==h,'FINAL_ORIGINAL_RESTORE')
    passed=[k for k,q in results.items() if q['pass']];report={'identity':identity,'fit_lock_sha256':L.sha(out/'fit-lock.json'),'status':'ORTHOGONAL_SCREEN_COMPLETE','summary':summary,'fit_rows':fitrows,'aliases':ident['aliases'],'pass_arms':passed,'arms':results,'evaluation_sha256':{k:L.sha(out/'arms'/k/'evaluation.json') for k in results},'reference_restored':True,'confirmation_accessed':False,'production_modified':False,'certification':False,'seconds':time.monotonic()-start};L.atomic(out/'result.json',report);emit('RESULT',{'status':report['status'],'report':str(out/'result.json'),'fit_nominations':{k:v['fit_nominated_row'] for k,v in summary.items()},'pass_arms':passed,'reference_restored':True})


def selftest(device):
    global time
    for n in (4,8,16,32,128):
        rows,alias=design(n,FACTORS[:3] if n==4 else FACTORS,{});need(len(rows)==n,'OA_LENGTH');need(bool(alias)==(n!=128),'ALIAS_TABLE')
    rows,alias=design(8,FACTORS[:2],{'hard':1});need(len(rows)==8 and all(r['hard'] for r in rows),'FIXED_FACTOR')
    need(abs(auc([{'seconds':0,'accuracy':.5},{'seconds':2,'accuracy':1.}],4)-.75)<1e-10,'AUC');need(auc([{'seconds':0,'accuracy':.5},{'seconds':5,'accuracy':1.}],4)==.5,'AUC_DEADLINE')
    # Known two-dimensional conflict: unconstrained minimum violates second coordinate; constrained optimum preserves it.
    A=torch.tensor([[1.,1.],[0.,1.]],dtype=torch.float64);r=torch.tensor([2.,-2.],dtype=torch.float64);z,rc=reduced(A,r,1.,[(1,1.,.1,'protected')]);need(rc['status']=='CONSTRAINED_FEASIBLE' and float((A@z)[1])>=-.1000001 and float((r-A@z).norm())<float(r.norm()),'CONSTRAINED_QP')
    torch.manual_seed(1352026);model=torch.nn.Sequential(torch.nn.Linear(3,4),torch.nn.Tanh(),torch.nn.Linear(4,2)).to(device);x=torch.randn(4,3,device=device);ps=tuple(model.parameters());d=SimpleNamespace(model=model,ps=ps,device=device);M=object.__new__(P.Measure);M.d=d
    def raw(call):
        v=call(x).flatten();return {'choice':v[:3]+2,'margin':v[3:4],'logp':v[3:4],'pres':v[4:7]+2,'moment':v[7:8],'gram':v[7:8].square()}
    M.blocks=[raw];M.scales=[{k:torch.ones_like(v) for k,v in raw(model).items()}];M.ref=M.capture();desired=M.initial();layout=[{'choice':['a','a','a'],'pres':['b','b','b']}];orig=L.Snapshot(ps);R.perturb(ps,.03,1352026);parent=L.Snapshot(ps)
    def fit():return {'historical':{'choice':[{'id':'a','correct':True}],'free':[],'preservation':{'scores':[{'id':'b','baseline_margin':1.,'current_margin':1.}],'mean_kl':0.}},'strict':[],'long':[]}
    c=SimpleNamespace(A=SimpleNamespace(state_hash=lambda ps:L.digest([p.detach().cpu().tolist() for p in ps])));a=SimpleNamespace(device=device,seconds=30.,steps=1,krylov=3,low_radius=.05,high_radius=.15,max_radius=.2,low_participation=.25,high_participation=1.,pole_cap=1000.,max_kl=.1,extended_alphas=[2.,1.,.5,.25,.125,.0625]);oldfit=R.fit_eval;R.fit_eval=lambda *args,**kwargs:fit()
    try:
        op,t,_=C.bind(M,C.PRECISE,desired,[{}],{});v=Masked(op,.25,1352026,time.monotonic()+30);g=v.jt(t.float());g2=v.jt(t.float());need(all(torch.equal(x,y) for x,y in zip(g,g2)),'MASK_REPEAT');need(any(int(torch.count_nonzero(x))<x.numel() for x in g),'MASK_ACTIVE');y=v.j(g);need(abs(float(t@y)-float(L.dot(g,g)))<1e-4*max(1.,float(L.dot(g,g))),'MASKED_KERNEL_ENERGY');del g,g2
        src=fit();before=fit();before['long']=[{'id':'marked','marked_correct':True}];need(accuracy(before,src)[0]<1 and not gate(before,before,src,.1)[0],'MARKED_FUNCTIONAL_GUARD')
        for row in design(8,FACTORS,{})[0]:
            parent.restore();q=solve(d,c,M,layout,desired,fit(),fit(),a,row,1352026);need(q['derivative_pairs']<=4 and q['guard_pass'] and q['accuracy_auc']==1.,'FIXTURE_LIFECYCLE');need(q['common_ratio']<1.000001 or row['poles'],'FIXTURE_COMMON')
        # Deterministic deadline regression using the actual solve loop. In
        # each scenario scoring advances a local clock, not wall-clock time.
        # Verify weights, trajectory timestamps, selected trial and late receipt.
        real_time=time;original_fit=R.fit_eval
        row=dict.fromkeys(FACTORS,0);row.update(participation=1,line_search=1)
        ta=SimpleNamespace(**vars(a));ta.seconds=10.;ta.steps=1;ta.extended_alphas=[1.,.5]
        for scenario,advance,expected in [('late_alternative',[4.,11.],True),('late_better_alternative',[4.,11.],True),('late_first',[11.],False),('forecast_cutoff',[6.],True)]:
            parent.restore();clock=[0.];evaluated=[];expected_state=[];before=fit();baseline=fit();baseline['long']=[{'id':'marked','marked_correct':True}];source_state=c.A.state_hash(ps)
            ta.extended_alphas=[.5,1.] if scenario=='late_better_alternative' else [1.,.5]
            def timed_fit(*args,**kwargs):
                if len(evaluated)<len(advance):
                    clock[0]=advance[len(evaluated)];evaluated.append(clock[0]);expected_state.append(c.A.state_hash(ps))
                score=fit()
                if c.A.state_hash(ps)!=source_state:score['long']=[{'id':'marked','marked_correct':True}]
                return score
            time=SimpleNamespace(monotonic=lambda:clock[0]);R.fit_eval=timed_fit
            try:q=solve(d,c,M,layout,desired,baseline,before,ta,row,1352026)
            finally:time=real_time;R.fit_eval=original_fit
            need(bool(q['history'][0]['accepted'])==expected,'DEADLINE_COMMIT:'+scenario)
            need(q['state_sha256']==(expected_state[0] if expected else source_state),'DEADLINE_ENDPOINT:'+scenario)
            need(len(q['trajectory'])==(2 if expected else 1),'DEADLINE_TRAJECTORY:'+scenario)
            if expected:need(q['trajectory'][-1]['seconds']==advance[0] and q['common_ratio']<1.,'DEADLINE_TIMESTAMP:'+scenario)
            want_auc=(advance[0]*(2/3)+(10.-advance[0]))/10. if expected else 2/3
            need(abs(q['accuracy_auc']-want_auc)<1e-10 and q['final_accuracy']==(1. if expected else 2/3),'DEADLINE_ACCURACY_CREDIT:'+scenario)
            trials=q['history'][0]['trials']
            if scenario=='late_better_alternative':need(trials[-1]['ratio']<trials[0]['ratio'],'LATE_BETTER_TEST')
            if scenario.startswith('late'):
                need(q['stop']=='TIME_BUDGET' and trials[-1]['reason']=='LATE_TRIAL_NO_CREDIT' and not trials[-1]['accepted'] and trials[-1]['feasible'],'DEADLINE_LATE_RECEIPT:'+scenario)
            else:need(q['stop']=='TIME_BUDGET_FORECAST' and len(trials)==1,'DEADLINE_FORECAST')

    finally:R.fit_eval=oldfit;orig.restore()
    need(all(torch.equal(p.cpu(),v) for p,v in zip(ps,orig.data)),'RESTORE');need(len(fresh())==len({q['id'] for q in fresh()}),'FRESH_UNIQUE');emit('SELFTEST',{'device':device,'orthogonal_arrays':True,'alias_detection':True,'fixed_factors':True,'time_auc':True,'deadline_incumbent_replay':True,'late_better_no_credit':True,'late_first_no_credit':True,'forecast_cutoff':True,'hard_constraint_fixture':True,'masked_replay':True,'eight_arm_fixture':True,'restoration':True,'live_qwen':False})


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','selftest','run','design'));p.add_argument('--device',choices=('cpu','cuda'));p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');p.add_argument('--array',choices=('L4','L8','L16','L32','full'),default='L8');p.add_argument('--factors',nargs='+',choices=FACTORS);p.add_argument('--fixed',nargs='*',default=[]);p.add_argument('--parents',nargs='+',choices=tuple(C.PARENTS),default=['0.01-precise']);p.add_argument('--steps',type=int,default=2);p.add_argument('--krylov',type=int,default=4);p.add_argument('--seconds',type=float,default=1200.);p.add_argument('--low-radius',type=float,default=.0005);p.add_argument('--high-radius',type=float,default=.005);p.add_argument('--max-radius',type=float,default=.025);p.add_argument('--low-participation',type=float,default=.25);p.add_argument('--high-participation',type=float,default=1.);p.add_argument('--max-kl',type=float,default=.1);p.add_argument('--long-budget',type=int,default=128);p.add_argument('--pole-cap',type=float,default=1000.);p.add_argument('--extended-alphas',type=float,nargs='+',default=[1.,2.,4.,.5,.25,.125,.0625,.015625,.00390625]);p.add_argument('--mask-seeds',type=int,nargs='+',default=[1352026]);p.add_argument('--order-seed',type=int,default=1352027);a=p.parse_args();a.device=a.device or ('cpu' if a.command in ('selftest','design') else 'cuda');need(a.device!='cuda' or torch.cuda.is_available(),'CUDA_REQUIRED');need(a.steps>=1 and a.krylov>=2 and a.seconds>0 and math.isfinite(a.seconds) and 0<a.low_radius<a.high_radius<=a.max_radius<=.1 and 0<a.low_participation<a.high_participation<=1 and 0<a.max_kl<=.1 and 20<a.long_budget<=512 and 1<=a.pole_cap<=1000 and all(math.isfinite(x) and x>0 for x in a.extended_alphas) and len(set(a.parents))==len(a.parents) and len(set(a.mask_seeds))==len(a.mask_seeds) and all(0<=s<2**63-100000000 for s in a.mask_seeds),'CONFIG')
    if a.command=='selftest':selftest(a.device);return
    fixed={}
    for v in a.fixed:
        f,sep,z=v.partition('=');need(sep and f in FACTORS and z in ('low','high') and f not in fixed,'FIXED_SYNTAX_FACTOR=low|high');fixed[f]=int(z=='high')
    a.fixed=fixed;size=128 if a.array=='full' else int(a.array[1:]);a.factors=a.factors or [f for f in FACTORS if f not in fixed][:3 if size==4 else 7];need(bool(a.factors),'NO_ACTIVE_FACTORS');rows,aliases=design(size,a.factors,fixed);n=len(rows)*len(a.parents)*len(a.mask_seeds);info={'array':a.array,'active':a.factors,'fixed':fixed,'design':rows,'aliases':aliases,'arms':n,'max_derivative_pairs':n*a.steps*(a.krylov+1),'nominal_optimizer_seconds':n*a.seconds,'max_checkpoint_bytes':n*596049920*4,'fresh_cases':len(fresh()),'confirmation_unused':True,'low_high':{'magnitude':[a.low_radius,a.high_radius],'participation':[a.low_participation,a.high_participation]},'time_limit':'cooperative; validated in-budget incumbents survive cutoff; late trials recorded without credit; setup/final evaluation/checkpoint I/O excluded'}
    if a.command=='design':emit('DESIGN',info);return
    need(a.device=='cuda','LIVE_CUDA_REQUIRED')
    if any(r['hard'] for r in rows):
        try:import scipy.optimize
        except ImportError as e:raise RuntimeError('0135 hard-constraint rows require scipy in the active Python environment') from e
    b,c,old,out,ident=context(a,rows,aliases)
    if a.command=='audit':emit('AUDIT',{'ready':True,'identity':ident,'output':str(out),**info});return
    live(a,b,c,old,out,ident)

if __name__=='__main__':main()
