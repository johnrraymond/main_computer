"""0133: direct random damage and measurement-only functional recovery (research only)."""
from __future__ import annotations
import argparse, math, os, time
from pathlib import Path
from types import SimpleNamespace
import torch
from tools import nanojev_gamer_v1_controlled_rewrite_0132 as P
L=P.L; S=P.S; T=P.T; need=L.need
TAG='G12_0133_RECOVERY'
SEED=1332026
LEVELS=(.01,.03,.1,.2,.4)
MODES=P.MODES
CHUNK=1048576

def emit(k,v):print(TAG+'_'+k+' '+L.json.dumps(v,sort_keys=True,allow_nan=False),flush=True)

def fresh():
    rows=[]
    for i in range(8):
        x=51371+709*i; y=137+23*i; z=317+29*i
        for q,a in [(f'Calculate {x} - ({x+y}). Give the signed integer.',-y),
                    (f'Evaluate (-{z}) - (-{y}).',y-z)]:
            rows.append({'id':L.digest(q)[:24],'prompt':q,'answer':str(a)})
    return rows

@torch.no_grad()
def perturb(ps,level,seed):
    """Coordinator only. IID Gaussian noise relative to each tensor's RMS.
    No direction retained; bounded temporary allocations, all tensors eligible.
    Same noise realization at each magnitude. Call on clean source only.
    """
    g=torch.Generator(device=ps[0].device).manual_seed(seed)
    energy=0.; changed=0; total=0; details=[]
    for p in ps:
        need(p.is_contiguous() and p.dtype==torch.float32,'PERTURB_FP32_CONTIGUOUS')
        v=p.view(-1); rms=max(float(torch.linalg.vector_norm(v))/math.sqrt(v.numel()),1e-6)
        e=0.;n=0
        for x in v.split(CHUNK):
            before=x.clone();noise=torch.randn(x.shape,device=x.device,dtype=x.dtype,generator=g)
            x.add_(noise,alpha=level*rms);delta=x-before
            e+=float(delta.double().square().sum());n+=int(torch.count_nonzero(delta))
        total+=v.numel();changed+=n;energy+=e;details.append({'eligible':v.numel(),'changed':n,'rms_before':rms,'l2':math.sqrt(e)})
    return {'level_tensor_relative_rms':level,'actual_l2':math.sqrt(energy),'changed':changed,'eligible':total,'tensors':details}


def fit_eval(d,c,a,long=False):
    q={'historical':c.A.state(d,'fit',gen=True),'strict':P.generate(d,a.fit_rows)}
    if long:q['long']=P.generate(d,a.fit_rows,a.long_budget)
    return q


def sets(q):
    out={k:{x['id'] for x in q['historical'][k] if x['correct']} for k in ('choice','free')}
    out['strict']=P.correct(q['strict']);out['marked']={x['id'] for x in q.get('long',[]) if x['marked_correct']}
    # Baseline-correct preservation cases, from the historical receipt.
    p=q['historical']['preservation'];out['preservation']={x['id'] for x in p['scores'] if x['baseline_margin']>0 and x['current_margin']>0}
    return out


def score_sets(base,damaged,after):
    out={}
    for k,b in base.items():
        s=damaged[k];t=after[k];lost=b-s
        out[k]={'baseline_correct':len(b),'damaged_correct':len(s),'reconstructed_correct':len(t),'damage_ids':sorted(lost),'recovered_ids':sorted(lost&t),'unrecovered_ids':sorted(lost-t),'newly_lost_ids':sorted((b&s)-t),'other_gains':sorted(t-b),'recovery_fraction':len(lost&t)/len(lost) if lost else None}
    return out


def fit_guard(base,prior,after,limit):
    """Damage is permitted at source. Never demand recovery before accepting step 1.
    Protect still-intact and already-recovered original answers, not damage-created answers.
    Above KL budget allow non-worsening KL; final gate still requires the original budget.
    """
    b,p,t=sets(base),sets(prior),sets(after)
    lost={k:sorted((b[k]&p[k])-t[k]) for k in ('choice','free','strict','preservation')}
    pk=prior['historical']['preservation']['mean_kl'];ak=after['historical']['preservation']['mean_kl']
    ok=not any(lost.values()) and ak<=max(limit,pk)+1e-7
    return ok,{'new_original_losses':lost,'prior_kl':pk,'kl':ak,'kl_ceiling':max(limit,pk)}


def direction(op,r,radius,krylov):
    Q,Y=S.basis(lambda u:S.kernel(op,u),r,torch.ones_like(r),krylov,
                announce=lambda i:emit('PRODUCT',{'product':i,'budget':krylov}))
    B,g=T.geometry(Q,Y);z,kkt=T.trust(Y.cpu()@B,r.cpu(),radius)
    u=(Q.cpu()@B@z).to(r.device);step=op.jt(u.float());wn=L.vnorm(step)
    need(wn>0 and math.isfinite(wn),'ZERO_DIRECTION');sc=min(1.,radius/wn)
    pred=op.j(step).double()*sc;proj=Y.cpu()@B@z
    err=P.norm(pred.cpu()-proj)/max(P.norm(proj),1e-12)
    need(err<=.05,'INDEPENDENT_OPERATOR_MISMATCH:'+str(err))
    return step,sc,pred,{'products':Q.shape[1],'rank':g['rank'],'kkt':kkt,'operator_relative_error':err}


def reconstruct(d,c,M,groups,target_values,base,source,a,extra):
    # Only current damaged tensors, fit measurements and target coordinates enter here.
    # Original snapshot and perturbation seed/direction are not arguments or captured closures.
    op,seg=M.bind(groups,extra);target=M.pack(target_values,groups,extra);initial=target-op.values().double();radius=a.radius;prior=source;hist=[]
    for i in range(a.steps):
        before=op.values().double();r=target-before;rn=P.norm(r)
        if rn<1e-7:break
        emit('STEP_BEGIN',{'step':i+1,'residual':rn,'radius':radius,'groups':groups})
        step,sc,pred,info=direction(op,r,radius,a.krylov);snap=L.Snapshot(d.ps);trials=[];selected=None
        try:
            for alpha in (1.,.5,.25,.125):
                snap.move(step,sc*alpha);y=op.values().double();rem=target-y;ratio=P.norm(rem)/rn
                rec={'alpha':alpha,'residual_ratio':ratio,'families':P.family(rem,seg),'prediction_error':P.norm(y-before-alpha*pred),'accepted':False}
                if ratio<1-1e-6:
                    after=fit_eval(d,c,a);ok,detail=fit_guard(base,prior,after,a.max_kl);rec['guard']=detail
                    if ok:
                        movement=snap.diff();rec['movement']={k:movement[k] for k in ('l2','changed','eligible')}
                        ok=movement['l2']<=radius*alpha*1.01
                    if ok:rec['accepted']=True;prior=after;selected=rec
                trials.append(rec);emit('TRIAL',{'step':i+1,**rec})
                if selected:break
            if selected is None:snap.restore();radius*=.5
            else:radius=min(a.max_radius,radius*1.5)
        except BaseException:snap.restore();raise
        finally:del step,snap;P.cleanup(a.device)
        hist.append({'step':i+1,'before':rn,'solver':info,'trials':trials,'selected':selected,'next_radius':radius})
        if radius<1e-6:break
    rem=target-op.values().double();return {'history':hist,'initial_residual':P.norm(initial),'final_residual':P.norm(rem),'ratio':P.norm(rem)/max(P.norm(initial),1e-30),'initial_families':P.family(initial,seg),'final_families':P.family(rem,seg),'state_sha256':c.A.state_hash(d.ps),'fit':fit_eval(d,c,a,long=True)}


def observe(d,c,a):
    # Called only after endpoint lock, never from the recovery optimizer.
    hist=c.A.observe(d);out={}
    for k,rows in [('fit',a.fit_rows),('dev',a.dev_rows),('fresh',a.fresh_rows)]:
        out[k]={'historical':hist[k] if k!='fresh' else {'choice':[],'free':[],'preservation':{'scores':[]}},'strict':P.generate(d,rows),'long':P.generate(d,rows,a.long_budget)}
    return {'splits':out,'historical':hist}


def comparison(base,source,after,c,limit):
    splits={k:score_sets(sets(base['splits'][k]),sets(source['splits'][k]),sets(after['splits'][k])) for k in ('fit','dev','fresh')}
    safety=c.A.safety(after['historical'],base['historical'],limit)
    # Count binary historical decisions and generated answers separately. Marked answers
    # are a distinct, weaker diagnostic, not strict generation or evidence of novel acquisition.
    primary=('choice','free','strict');all_primary=[v[k] for v in splits.values() for k in primary]
    def count(split,keys,field):return sum(len(splits[s][k][field]) for s in split for k in keys)
    fit_d=count(('fit',),primary,'damage_ids');held_d=count(('dev','fresh'),primary,'damage_ids')
    fit_r=count(('fit',),primary,'recovered_ids');held_r=count(('dev','fresh'),primary,'recovered_ids')
    no_primary_loss=all(not x['newly_lost_ids'] and not x['unrecovered_ids'] for x in all_primary)
    passed=bool(fit_d and held_d and fit_r==fit_d and held_r==held_d and no_primary_loss and not safety)
    return {'splits':splits,'historical_safety':safety,'fit_damage_count':fit_d,'fit_recovered_count':fit_r,'heldout_damage_count':held_d,'heldout_recovered_count':held_r,'heldout_exact_generation_damage_count':count(('dev','fresh'),('free','strict'),'damage_ids'),'heldout_exact_generation_recovered_count':count(('dev','fresh'),('free','strict'),'recovered_ids'),'heldout_marked_damage_count':count(('dev','fresh'),('marked',),'damage_ids'),'heldout_marked_recovered_count':count(('dev','fresh'),('marked',),'recovered_ids'),'pass':passed}


def context(a):
    b=SimpleNamespace(**vars(a));b.output=None;b.task='recovery';b.teacher_steps=12;b.teacher_radius=.003
    lb,c,_,parent=P.context(b);root=Path(a.root).resolve();out=Path(a.output).resolve() if a.output else root/'g1-g2-perturbation-recovery-0133'
    need(out.parent==root and out.name.startswith('g1-g2-perturbation-recovery-0133'),'OUTPUT_SCOPE')
    ident={'source':L.sha(__file__),'0132_source':L.sha(P.__file__),'inherited':parent,'config':{k:getattr(a,k) for k in ('device','batch','levels','recover_levels','modes','steps','krylov','radius','max_radius','max_kl','long_budget')},'fresh_digest':L.digest(fresh()),'perturbation_seed_commitment':L.digest(SEED),'research_only':True,'confirmation_unused':True}
    return lb,c,out,ident


def save_checkpoint(path,ps):
    path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.tmp');torch.save(tuple(p.detach().cpu() for p in ps),tmp);os.replace(tmp,path);return L.sha(path)


def load_checkpoint(path,ps,sha):
    need(L.sha(path)==sha,'CHECKPOINT_DRIFT');v=torch.load(path,map_location='cpu',weights_only=True);need(len(v)==len(ps),'CHECKPOINT_COUNT')
    with torch.no_grad():
        for p,x in zip(ps,v):need(x.shape==p.shape and x.dtype==p.dtype,'CHECKPOINT_SHAPE');p.copy_(x)


def live(a,b,c,out,ident):
    need(not out.exists() or not any(out.iterdir()) or (out/'identity.json').exists(),'OUTPUT_NOT_OURS');L.lock(out/'identity.json',ident)
    if (out/'result.json').exists():emit('REUSED',{'status':L.read(out/'result.json')['status'],'report':str(out/'result.json')});return
    start=time.monotonic();d,m=L.setup(b,c);a.fit_rows=P.deck(d,d.train,c.A);a.dev_rows=P.deck(d,d.dev,c.A);a.fresh_rows=fresh()
    need(not {x['prompt'] for x in a.fresh_rows}&{x['r']['prompt'] for cohort in (d.train,d.dev,d.pres,d.dp) for x in cohort},'FRESH_COLLISION')
    L.lock(out/'deck.json',{'fit':a.fit_rows,'dev':a.dev_rows,'fresh':a.fresh_rows});original=L.Snapshot(d.ps);h=c.A.state_hash(d.ps);M=P.Measure(d,m,a.fit_rows);del m;desired=M.initial();base=fit_eval(d,c,a,long=True)
    need(not base['historical']['preservation']['lost'] and c.A.graph_state(d)['review']['passed'],'BASE_GUARD')
    emit('BASELINE',{'correct':{k:len(v) for k,v in sets(base).items()}})
    report={'identity':L.digest(ident),'confirmation_accessed':False,'production_modified':False,'certification':False,'screen':[],'arms':{},'original_state_sha256':h}
    try:
        L.atomic(out/'baseline-fit.json',base);L.lock(out/'target-measurements.json',{'coordinates':[{k:v.tolist() for k,v in z.items()} for z in desired],'original_state_sha256':h})
        qualified=[]
        for level in a.levels:
            original.restore();stats=perturb(d.ps,level,SEED);q=fit_eval(d,c,a,long=True);sc=score_sets(sets(base),sets(q),sets(q));n=sum(len(sc[k]['damage_ids']) for k in ('choice','free','strict'));row={'level':level,'stats':stats,'state_sha256':c.A.state_hash(d.ps),'fit_scores':sc,'fit_primary_damage':n,'fit_kl':q['historical']['preservation']['mean_kl'],'qualified':n>0}
            report['screen'].append(row);L.atomic(out/'damage-screen.json',report['screen']);emit('DAMAGE',{'level':level,'actual_l2':stats['actual_l2'],'changed':stats['changed'],'primary_damage':n,'kl':row['fit_kl'],'qualified':row['qualified'],'losses':{k:len(v['damage_ids']) for k,v in sc.items()}})
            if n:qualified.append(row)
        chosen=qualified[:a.recover_levels];L.lock(out/'selection.json',{'levels':[x['level'] for x in chosen],'rule':'first ascending levels with at least one fit historical choice/free or strict generation loss; no diagnostic scoring','modes':a.modes})
        emit('SELECTED',{'levels':[x['level'] for x in chosen],'modes':a.modes})
        if not chosen:report['status']='BLOCKED_NO_MEASURABLE_FIT_DAMAGE'
        else:
            receipts={}
            for row in chosen:
                level=row['level'];original.restore();perturb(d.ps,level,SEED);source_hash=c.A.state_hash(d.ps);need(source_hash==row['state_sha256'],'DAMAGE_REPLAY');source=fit_eval(d,c,a,long=True);source_snap=L.Snapshot(d.ps);source_values=M.capture();extra,delta=P.calibration(M,source_values,desired)
                for mode in a.modes:
                    name=f'{level:g}-{mode}';folder=out/'arms'/name;folder.mkdir(parents=True,exist_ok=True);ck=folder/'student.pt';receipt=folder/'receipt.json';source_snap.restore();need(c.A.state_hash(d.ps)==source_hash,'SOURCE_RESTORE')
                    if receipt.exists():
                        rr=L.read(receipt);need(rr['identity']==report['identity'] and rr['source_sha256']==source_hash and rr['target_sha256']==L.sha(out/'target-measurements.json') and rr['fit_sha256']==L.sha(folder/'fit.json') and rr['checkpoint_sha256']==L.sha(ck),'RESUME_DRIFT');emit('FIT_REUSED',{'arm':name})
                    else:
                        emit('RECONSTRUCT_BEGIN',{'arm':name,'calibration':extra if mode=='calibrated' else {},'target_delta_norms':delta})
                        solve_args=SimpleNamespace(**{k:getattr(a,k) for k in ('device','radius','max_radius','steps','krylov','max_kl','long_budget','fit_rows')});fit=reconstruct(d,c,M,MODES[mode],desired,base,source,solve_args,extra if mode=='calibrated' else {});L.atomic(folder/'fit.json',fit);ckhash=save_checkpoint(ck,d.ps);rr={'identity':report['identity'],'source_sha256':source_hash,'target_sha256':L.sha(out/'target-measurements.json'),'fit_sha256':L.sha(folder/'fit.json'),'checkpoint_sha256':ckhash,'state_sha256':fit['state_sha256']};L.lock(receipt,rr);emit('FIT_LOCKED',{'arm':name,'ratio':fit['ratio'],'state_sha256':fit['state_sha256']})
                    receipts[name]=rr;source_snap.restore();P.cleanup(a.device)
                del source_snap,source_values;P.cleanup(a.device)
            L.lock(out/'fit-lock.json',{'identity':report['identity'],'arms':receipts});report['fit_lock_sha256']=L.sha(out/'fit-lock.json')
            original.restore();need(c.A.state_hash(d.ps)==h,'ORIGINAL_RESTORE');base_eval=observe(d,c,a);L.atomic(out/'baseline-eval.json',base_eval)
            for row in chosen:
                level=row['level'];original.restore();perturb(d.ps,level,SEED);need(c.A.state_hash(d.ps)==row['state_sha256'],'DAMAGE_EVAL_REPLAY');damaged=observe(d,c,a);L.atomic(out/f'damage-{level:g}-eval.json',damaged)
                for mode in a.modes:
                    name=f'{level:g}-{mode}';folder=out/'arms'/name;rr=receipts[name];load_checkpoint(folder/'student.pt',d.ps,rr['checkpoint_sha256']);need(c.A.state_hash(d.ps)==rr['state_sha256'],'ENDPOINT_REPLAY');after=observe(d,c,a);cmp=comparison(base_eval,damaged,after,c,a.max_kl);L.atomic(folder/'evaluation.json',{'receipt':rr,'score':after,'comparison':cmp});report['arms'][name]=cmp;emit('EVAL',{'arm':name,**{k:v for k,v in cmp.items() if k!='splits'}});P.cleanup(a.device)
            passed=[v for v in report['arms'].values() if v['pass']];report['status']=('PASS_CONTROLLED_GENERATION_RECOVERY' if any(v['heldout_exact_generation_damage_count']>0 for v in passed) else 'PASS_CONTROLLED_CHOICE_RECOVERY') if passed else 'FUNCTIONAL_RECOVERY_NOT_ESTABLISHED'
    finally:original.restore();need(c.A.state_hash(d.ps)==h,'FINAL_ORIGINAL_RESTORE')
    report['reference_restored']=True;report['seconds']=time.monotonic()-start;L.atomic(out/'result.json',report);emit('RESULT',{'status':report['status'],'pass_arms':[k for k,v in report['arms'].items() if v['pass']],'reference_restored':True,'report':str(out/'result.json')})


def selftest(device):
    torch.manual_seed(SEED);net=torch.nn.Sequential(torch.nn.Linear(3,5),torch.nn.Tanh(),torch.nn.Linear(5,2)).to(device);ps=tuple(net.parameters());x=torch.randn(8,3,device=device);op=L.Operator(net,[lambda call:call(x).flatten()]);original=L.Snapshot(ps);y=op.values().double();a=perturb(ps,.03,SEED);dam=op.values().double();need(a['changed']==a['eligible'] and P.norm(y-dam)>0,'DAMAGE');original.restore();perturb(ps,.03,SEED);need(torch.equal(dam,op.values().double()),'DAMAGE_REPLAY');initial=P.norm(y-dam)
    for _ in range(6):
        r=y-op.values().double()
        if P.norm(r)<1e-7:break
        step,sc,pred,info=direction(op,r,.2,8);parent=L.Snapshot(ps);parent.move(step,sc);need(P.norm(y-op.values().double())<P.norm(r),'RECOVERY_CONTRACTION');del step,parent
    ratio=P.norm(y-op.values().double())/initial;need(ratio<.02,'RECOVERY_ORACLE');original.restore();need(torch.equal(y,op.values().double()),'RESTORATION')
    # Identity-based scoring cannot award credit for replacing one lost answer with another.
    b={'choice':{'a','b'}};s={'choice':{'a','c'}};q={'choice':{'b','c'}};r=score_sets(b,s,q)['choice'];need(r['recovered_ids']==['b'] and r['newly_lost_ids']==['a'],'IDENTITY_SCORE')
    # Check that a damaged source above the final KL ceiling can make progress,
    # but an intact baseline decision cannot be sacrificed for a different one.
    def fixture(ids,kl):
        return {'historical':{'choice':[{'id':k,'correct':True} for k in ids],'free':[],'preservation':{'scores':[],'mean_kl':kl}},'strict':[]}
    base=fixture(['a','b'],0.);src=fixture(['a','x'],.5)
    need(fit_guard(base,src,fixture(['a','b'],.3),.1)[0],'DAMAGE_AWARE_GUARD')
    need(not fit_guard(base,src,fixture(['b','x'],.3),.1)[0],'INTACT_ID_GUARD')
    need(not fit_guard(base,src,fixture(['a','b'],.6),.1)[0],'KL_GUARD')
    # Actual endpoint save, hash and replay, using the same routine as CUDA.
    import tempfile
    with tempfile.TemporaryDirectory() as temp:
        ck=Path(temp)/'test.pt';ch=save_checkpoint(ck,ps);perturb(ps,.03,SEED);load_checkpoint(ck,ps,ch);need(torch.equal(y,op.values().double()),'CHECKPOINT_REPLAY')
    emit('SELFTEST',{'damage_aware_guard':True,'checkpoint_replay':True,'device':device,'direct_damage':True,'damage_replay':True,'all_coordinates_perturbed':True,'measurement_only_nonlinear_recovery':True,'residual_ratio':ratio,'identity_scoring':True,'restoration':True,'live_qwen':False})


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','selftest','run'));p.add_argument('--device',choices=('cpu','cuda'));p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');p.add_argument('--batch',type=int,default=2);p.add_argument('--levels',type=float,nargs='+',default=list(LEVELS));p.add_argument('--recover-levels',type=int,default=2);p.add_argument('--modes',nargs='+',choices=tuple(MODES),default=['precise']);p.add_argument('--steps',type=int,default=4);p.add_argument('--krylov',type=int,default=4);p.add_argument('--radius',type=float,default=.003);p.add_argument('--max-radius',type=float,default=.025);p.add_argument('--max-kl',type=float,default=.1);p.add_argument('--long-budget',type=int,default=128);a=p.parse_args();a.device=a.device or ('cpu' if a.command=='selftest' else 'cuda');need(a.device!='cuda' or torch.cuda.is_available(),'CUDA_REQUIRED');need(a.levels==sorted(set(a.levels)) and all(0<v<=.5 for v in a.levels) and 1<=a.recover_levels<=len(a.levels) and len(set(a.modes))==len(a.modes) and a.batch>=1 and a.steps>=1 and a.krylov>=2 and 0<a.radius<=a.max_radius<=.1 and 0<a.max_kl<=.1 and 20<a.long_budget<=512,'CONFIG')
    if a.command=='selftest':selftest(a.device);return
    need(a.device=='cuda','LIVE_CUDA_REQUIRED');b,c,out,ident=context(a)
    if a.command=='audit':emit('AUDIT',{'ready':True,'identity':ident,'output':str(out),'levels':a.levels,'max_recovery_arms':a.recover_levels*len(a.modes),'max_kernel_products':a.recover_levels*len(a.modes)*a.steps*a.krylov,'checkpoint_bytes_estimate':a.recover_levels*len(a.modes)*596049920*4,'reference_training':False,'confirmation_unused':True});return
    live(a,b,c,out,ident)
if __name__=='__main__':main()
