"""0140: unchanged 0137 continuation plus checkpoint-local guarded bakeoff.
Research only; control completes before speculative branches. No holdout selection.
"""
from __future__ import annotations
import argparse, math, shutil, time
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import torch
from scipy.optimize import minimize
from tools import nanojev_gamer_v1_polar_alignment_0139 as A
H,W,L,R,P,C,O=A.H,A.W,A.L,A.R,A.P,A.C,A.O
need=L.need
TAG='G12_0140_BAKEOFF'; START=100; END=200; BLOCK=10; K=4; RADIUS=.0005
METHODS=('null_space','constrained','hierarchical','paired','layer_selective')
# Use margin below the actual 0139 drift gate for nonlinear/rounding error.
PREDICTED_DRIFT=.008; ALPHAS=(1.,.5,.25)

def emit(k,x): print(TAG+'_'+k+' '+L.json.dumps(x,sort_keys=True,allow_nan=False),flush=True)

def fresh():
    rows=[]
    for i in range(8):
        x=481271+1309*i;y=257+23*i;z=61+13*i
        for kind,q,a,b in [('math',f'What is the signed value of {x} minus {x+y}?',-y,y),('math',f'Evaluate the sum of negative {y} and negative {z}.',-y-z,y+z),('preserve',f'Which is numerically greater: {-x} or {-y}?',-y,-x),('preserve',f'Box number {y} contains a lamp; box number {z} contains a cup. Which numbered box contains the lamp?',y,z)]:
            rows.append({'id':L.digest(q)[:24],'kind':kind,'prompt':q,'answer':str(a),'wrong':str(b)})
    return rows

def reduced(method,mat,r,nc,radius,layer_mask=None):
    """Small whitened weight-space problem. r[:nc] is desired functional
    change back to the parent. Hard bound is on final functional displacement.
    Exact null space here means only the *computed reduced* linearized space.
    """
    F=mat[:nc].numpy()*radius; G=mat[nc:].numpy()*radius
    f=r[:nc].numpy();g=r[nc:].numpy();n=F.shape[1]; V=np.eye(n)
    if method in ('null_space','hierarchical'):
        _,sv,vh=np.linalg.svd(F,full_matrices=F.shape[0]<n);s=np.zeros(n);s[:len(sv)]=sv
        if method=='null_space': keep=s<=max(1e-12,float(s.max())*1e-8)
        else: keep=s<=max(1e-12,2*float(s.min()),float(s.max())*1e-3)
        V=vh[keep].T
    if V.shape[1]==0:return None,{'status':'NO_REDUCED_NULL_SPACE','rank':0}
    F=F@V;G=G@V
    selected=np.asarray(layer_mask,dtype=bool) if method=='layer_selective' else np.ones(len(g),dtype=bool)
    J=G[selected];b=g[selected];norm=lambda x:float(np.linalg.norm(x))
    fun=lambda x:.5*float(np.square(J@x-b).sum())
    jac=lambda x:J.T@(J@x-b)
    # Normalize slack so the small functional radius is not lost in SLSQP tolerance.
    drift=lambda x:1-float(np.square((F@x-f)/PREDICTED_DRIFT).sum())
    dj=lambda x:-2*F.T@(F@x-f)/(PREDICTED_DRIFT**2)
    cons=[{'type':'ineq','fun':lambda x:1-float(x@x),'jac':lambda x:-2*x},{'type':'ineq','fun':drift,'jac':dj}]
    sol=minimize(fun,np.zeros(V.shape[1]),jac=jac,constraints=cons,method='SLSQP',options={'ftol':1e-11,'maxiter':200})
    x=sol.x;z=V@x;pred=mat@torch.from_numpy(z.copy()).double()*radius
    valid=bool(sol.success and np.isfinite(x).all() and norm(z)<=1+1e-7 and norm(F@x-f)<=PREDICTED_DRIFT*(1+1e-7) and fun(x)<=fun(np.zeros_like(x))+1e-10)
    gain=1-float((r[nc:]-pred[nc:]).norm())/max(float(r[nc:].norm()),1e-30)
    info={'status':'PREDICTED_FEASIBLE' if valid else 'REDUCED_INFEASIBLE','rank':int(V.shape[1]),'iterations':int(sol.nit),'predicted_axis_gain':gain,'predicted_normalized_drift':norm(F@x-f),'predicted_weight_l2':norm(z)*radius,'message':str(sol.message)}
    if not valid or gain<A.MIN_AXIS_GAIN or norm(z)*radius<1e-15:return None,info
    return torch.from_numpy(z.copy()).double()*radius,info

def basis(op,res,layer_mask):
    """One shared four-product basis: polar, functional leakage, largest
    preservation-layer residual, and remaining Krylov direction. No holdouts.
    """
    mask=O.Masked(op,1.,1402026,float('inf'));qs=[];ys=[]
    polar=res.clone();polar[:op.nc]=0
    layer=polar.clone();layer[op.nc:]*=torch.as_tensor(layer_mask,device=res.device)
    seeds=[polar]
    for _ in range(K):
        q=None
        while seeds:
            v=seeds.pop(0).clone()
            for _ in range(2):
                for u in qs:v-=u*torch.dot(u,v)
            n=float(v.norm())
            if n>1e-12:q=v/n;break
        if q is None:break
        y=mask.kernel(q);qs.append(q);ys.append(y)
        if len(qs)==1:
            leak=y.clone();leak[op.nc:]=0;seeds.extend([leak,layer])
        seeds.append(y)
    if not qs:return None
    Q=torch.stack(qs,1);Y=torch.stack(ys,1)
    if float((Q*Y).sum())<=0:return None
    B,geo=O.T.geometry(Q,Y)
    return Q.cpu()@B,Y.cpu()@B,geo

def layer_selection(ref,res,nc):
    sizes=[x.size for x in ref.axes];v=res[nc:].cpu().numpy();off=0;energy=[]
    for n in sizes:energy.append(float(np.square(v[off:off+n]).sum()));off+=n
    need(off==len(v),'AXIS_LAYOUT');top=sorted(sorted(range(len(sizes)),key=lambda i:(-energy[i],i))[:3]);m=np.concatenate([np.full(n,i in top,dtype=bool) for i,n in enumerate(sizes)])
    return m,top

def screen(d,s,pa,common,ct,banks,refs,base,parent,out,parent_rr):
    """All methods start from the same sealed control state. Save only best
    admitted endpoint; always restore parent, including on exceptions."""
    out.mkdir(parents=True,exist_ok=True);ref=refs['preservation'];blocks=banks['preservation'];pc=common.values().detach().double();rn=P.norm(ct-pc);p0,_=ref.measure(W.anchors(d,blocks));axis0=p0['axis_relative_rms'];parent_hash=s.c.A.state_hash(d.ps)
    need(parent_hash==parent_rr['state_sha256'],'SCREEN_PARENT_DRIFT');snap=L.Snapshot(d.ps);trials=[];solves=[];best=None;best_key=None;ch=None;calls={'jvp':0,'vjp':0};started=time.monotonic()
    if rn<=1e-7 or axis0<=1e-12:return {'selected':None,'status':'NO_RESIDUAL','trials':[],'solves':[],'derivative_calls':calls,'seconds':0.,'parent_state_sha256':parent_hash}
    op=A.AxisJoint(d,common,blocks,ref,1/rn,1/axis0);target=op.target(pc);res=target-op.values().double();need(float(res[:op.nc].norm())<1e-6 and abs(float(res[op.nc:].norm())-1)<.0004,'AXIS_MEASURE_MISMATCH')
    def measure(method,alpha,info):
        value=common.values().double();p,_=ref.measure(W.anchors(d,blocks));mv=snap.diff();rec={'method':method,'alpha':alpha,'radius':RADIUS,'actual_l2':mv['l2'],'changed':mv['changed'],'eligible':mv['eligible'],'axis_before':axis0,'axis_after':p['axis_relative_rms'],'axis_gain':1-p['axis_relative_rms']/axis0,'anchor_before':p0['anchor_relative_rms'],'anchor_after':p['anchor_relative_rms'],'functional_residual_before':rn,'functional_residual_after':P.norm(ct-value),'functional_vector_drift':P.norm(value-pc),'actual_joint_ratio':float((target-op.values().double()).norm()/res.norm()),'predicted':info,'accepted':False}
        # The radius applies to the whole displacement, not the per-candidate line-search fraction.
        guardrec={**rec,'alpha':1.}
        if A.intervention_geometry_ok(guardrec):
            score=R.fit_eval(d,s.c,pa,long=True);ok,guard=H.gate(base,parent,score,pa.max_kl);loss=A.loss_sets(parent,score);rec.update(guard=guard,all_parent_fit_losses=loss,fit_counts=H.accuracy(base,score)[1],accepted=A.intervention_fit_ok(ok,guard,loss,parent['historical']['preservation']['mean_kl']))
        trials.append(rec);emit('TRIAL',rec);return rec
    def nominate(rec):
        nonlocal best,best_key,ch
        key=(rec['axis_gain'],-rec['functional_vector_drift'],-rec['actual_l2'])
        if rec['accepted'] and (best_key is None or key>best_key):
            best=rec;best_key=key;ch=R.save_checkpoint(out/'student.pt',d.ps);best['state_sha256']=s.c.A.state_hash(d.ps)
    def proposal(data,method,r,radius,layers):
        U,M,geo=data;z,info=reduced(method,M,r.cpu(),op.nc,radius,layers);solves.append({'method':method,'radius':radius,'result':info})
        if z is None:return None,None,info
        v=op.jt((U@z).to(d.device).float());n=L.vnorm(v);scale=min(1.,radius/max(n,1e-30));pred=op.j(v).double()*scale
        error=float((pred.cpu()-M@z*scale).norm())/max(float((M@z*scale).norm()),1e-12);info['operator_relative_error']=error
        if error>=.05:del v;return None,None,info
        return v,scale,info
    try:
        W.mark('0140 shared derivative basis');layers,top=layer_selection(ref,res,op.nc);data=basis(op,res,layers)
        if data is not None:
            solves.append({'shared_basis':data[2],'selected_layers':top})
            for method in ('null_space','constrained','hierarchical','layer_selective'):
                W.mark('0140 screen '+method);snap.restore();v,scale,info=proposal(data,method,res,RADIUS,layers)
                if v is None:continue
                for alpha in ALPHAS:
                    snap.move(v,scale*alpha);rec=measure(method,alpha,info)
                    if rec['accepted']:nominate(rec);break
                del v;snap.restore();P.cleanup(pa.device)
            # Paired intervention: two half-radius corrections, relinearizing
            # between them; final displacement/fit measured against original parent.
            W.mark('0140 paired first half');v,scale,info=proposal(data,'constrained',res,RADIUS/2,layers)
            if v is not None:
                snap.move(v,scale);del v;first=measure('paired_first_half',1.,info);P.cleanup(pa.device)
                if first['accepted']:
                    mid=L.Snapshot(d.ps);r2=target-op.values().double();lm,_=layer_selection(ref,r2,op.nc);W.mark('0140 paired relinearization');second=basis(op,r2,lm)
                    if second is not None:
                        v,scale,info=proposal(second,'constrained',r2,RADIUS/2,lm)
                        if v is not None:
                            for alpha in ALPHAS:
                                mid.move(v,scale*alpha);rec=measure('paired',alpha,info)
                                if rec['accepted'] and rec['axis_gain']>first['axis_gain']:nominate(rec);break
                            del v
                    del mid,second
        calls={k:op.calls[k] for k in calls};need(max(calls.values())<=14,'SCREEN_DERIVATIVE_BUDGET')
    finally:
        snap.restore();need(s.c.A.state_hash(d.ps)==parent_hash,'SCREEN_ROLLBACK');P.cleanup(pa.device)
    if best is None and (out/'student.pt').exists():(out/'student.pt').unlink()
    return {'selected':best,'checkpoint_sha256':ch,'status':'QUALIFIED' if best else 'NO_QUALIFIED_CANDIDATE','trials':trials,'solves':solves,'derivative_calls':calls,'seconds':time.monotonic()-started,'parent_state_sha256':parent_hash,'diagnostic_used_for_selection':False}

def context(a):
    root=Path(a.root).resolve();s=A.context(SimpleNamespace(root=str(root),output=None,device=a.device));old=s.out139;report=L.read(old/'result.json');need(report['identity']==L.digest(s.id139) and L.read(old/'identity.json')==s.id139,'0139_IDENTITY_DRIFT');need(report['status']=='NO_QUALIFIED_POLAR_INTERVENTION' and report['reference_restored'] and not report['production_modified'] and not report['confirmation_accessed'] and not report['alignment']['selected'],'0139_NOT_EXPECTED_RESULT');need(all(L.sha(old/n)==v for n,v in report['assets'].items()),'0139_ASSET_DRIFT');need(report['alignment']['state_sha256']==report['alignment']['parent_state_sha256']==s.blocks[100][1]['state_sha256'],'0139_PARENT_DRIFT')
    out=Path(a.output).resolve() if a.output else root/'g1-g2-continuation-bakeoff-0140';need(out.parent==root and out.name.startswith('g1-g2-continuation-bakeoff-0140'),'OUTPUT_SCOPE')
    s.out139=out;s.id139={'source':L.sha(__file__),'0139_result':L.sha(old/'result.json'),'0139_identity':report['identity'],'0139_source':L.sha(A.__file__),'parent':s.blocks[100][1],'start':START,'end':END,'block':BLOCK,'methods':list(METHODS),'radius':RADIUS,'predicted_drift':PREDICTED_DRIFT,'alphas':list(ALPHAS),'basis_products':K,'max_screen_derivatives_each':14,'fresh_digest':L.digest(fresh()),'nomination':'fit axis gain, then drift and norm; one branch/window; extend once only on qualified suppression and noninferior fit','production_modified':False,'confirmation_unused':True};return s

def eligible_extension(c,b):
    e=A.effect(c,b);return bool(e['suppressed'] and b['guard_pass'] and b['common_ratio']<1 and b['trajectory'][-1]['common_residual']<=c['trajectory'][-1]['common_residual'] and b['final_accuracy']>=c['final_accuracy'])

def cost_comparator(control_blocks,offset,target_pairs):
    """First ordinary control attempt meeting or exceeding actual branch cost.
    This is a fitting-trajectory comparison, not a new scored checkpoint."""
    prior_pairs=0;last=None
    for _,(_,rr,q) in sorted(control_blocks.items(),key=lambda x:int(x[0])):
        if rr['start']<offset:continue
        points=iter(q['trajectory'][1:]);point=q['trajectory'][0]
        for row in q['history']:
            if row['accepted']:point=next(points)
            last={'step':row['step'],'pairs':prior_pairs+row['spent_pairs'],'residual':point['common_residual'],'accuracy':point['accuracy'],'kl':point['kl']}
            if last['pairs']>=target_pairs:return {'status':'MATCHED_OR_EXCEEDED','target_pairs':target_pairs,**last}
        prior_pairs+=q['derivative_pairs']
    return {'status':'CONTROL_HORIZON_EXHAUSTED','target_pairs':target_pairs,'last_available':last}


def reserve(out,bytes_needed):need(shutil.disk_usage(out).free>bytes_needed,'INSUFFICIENT_DISK_RESERVE: free space required '+str(bytes_needed))

def block_folder(out,arm,end):return out/arm/f'step-{end}'

def verify_result(out,ident):
    q=L.read(out/'result.json');need(q['identity']==ident and all(L.sha(out/n)==v for n,v in q['assets'].items()),'RESULT_DRIFT');return q

@torch.no_grad()
def evaluate(d,s,pa,original,h,endpoints):
    out=s.out139;need((out/'fit-lock.json').exists(),'EVALUATION_BEFORE_LOCK');deck=fresh();original.restore();need(s.c.A.state_hash(d.ps)==h,'BASE_RESTORE');base,ref=L.fresh_eval(d,s.c.R,deck);L.atomic(out/'independent-original.json',base);scores={};hist={}
    for name,(path,rr) in endpoints.items():
        W.mark('0140 evaluating locked '+name);H.replay_checkpoint(s.c,d,path,rr);rows,_=L.fresh_eval(d,s.c.R,deck,ref);L.atomic(out/f'independent-{name}.json',rows);scores[name]=A.score_channels(rows)
        # Historical safety at every endpoint, including G1, after all locks.
        hist[name]=R.observe(d,s.c,pa);L.atomic(out/f'historical-{name}.json',hist[name])
    original_hist=L.read(s.source/'baseline-eval.json');parent=scores['parent'];base_scores=A.score_channels(base)
    summary={name:{'independent':R.score_sets(base_scores,parent,v),'all_parent_losses':{k:sorted(x-v[k]) for k,x in parent.items()},'historical':R.comparison(original_hist,hist['parent'],hist[name],s.c,pa.max_kl)} for name,v in scores.items() if name!='parent'}
    for name,v in scores.items():
        if not name.startswith('branch-'):continue
        comparator='control-'+name.rsplit('-',1)[1]
        if comparator in scores:
            other=scores[comparator];summary[name]['matched_control']={'name':comparator,'independent':R.score_sets(base_scores,other,v),'all_control_losses':{k:sorted(x-v[k]) for k,x in other.items()},'all_control_gains':{k:sorted(v[k]-x) for k,x in other.items()}}
    return summary


def live(a,s):
    out=s.out139;ident=L.digest(s.id139);need(not out.exists() or not any(out.iterdir()) or (out/'identity.json').exists(),'OUTPUT_NOT_OURS');L.lock(out/'identity.json',s.id139)
    if (out/'result.json').exists():q=verify_result(out,ident);emit('REUSED',{'status':q['status'],'report':str(out/'result.json')});return
    folder,rr,q=s.blocks[START];parent_path=folder/'student.pt';size=parent_path.stat().st_size
    W.mark('loading frozen original');d,m=L.setup(s.b,s.c);pa=s.pa;pa.fit_rows=P.deck(d,d.train,s.c.A);pa.dev_rows=P.deck(d,d.dev,s.c.A);pa.fresh_rows=R.fresh();original=L.Snapshot(d.ps);h=s.c.A.state_hash(d.ps);need(h==L.read(s.old/'result.json')['original_state_sha256'],'ORIGINAL_DRIFT')
    M=P.Measure(d,m,pa.fit_rows);layout=C.case_layout(d,m,s.c.A);target=L.read(s.old/'target-measurements.json');desired=[{k:torch.tensor(v,dtype=torch.float32) for k,v in z.items()} for z in target['coordinates']];need(target['original_state_sha256']==h and len(desired)==len(M.ref) and all(set(x)==set(y) and all(x[k].shape==y[k].shape and torch.allclose(x[k],y[k].cpu(),atol=2e-5,rtol=2e-5) for k in x) for x,y in zip(desired,M.ref)),'TARGET_REPLAY_DRIFT')
    pad=d.tok.pad_token_id if d.tok.pad_token_id is not None else d.tok.eos_token_id;banks={'preservation':[x for x in m.blocks if x.kind=='pres'],'diagnostic':[L.DeckBlock([L.chat(d.tok,p) for p in W.PROBES[i:i+2]],'diagnostic',pad,d.device) for i in range(0,len(W.PROBES),2)]};del m
    refs={k:W.PolarReference(W.anchors(d,v)) for k,v in banks.items()};base=R.fit_eval(d,s.c,pa,long=True);common,ct,_=C.bind(M,C.PRECISE,desired,[{} for _ in desired],{})
    need(not {x['prompt'] for x in fresh()}&({x['prompt'] for x in A.fresh()+H.fresh()+H.D.fresh()+O.fresh()+C.fresh()+R.fresh()+P.fresh()+L.fresh_cards()}|set(W.PROBES)|{x['r']['prompt'] for cohort in (d.train,d.dev,d.pres,d.dp) for x in cohort}),'FRESH_COLLISION')
    controls={START:(parent_path,rr,q)};control_blocks={};branches={};endpoints={'parent':(parent_path,rr)}
    def run(arm,offset,previous,stale):
        if not (block_folder(out,arm,offset+BLOCK)/'receipt.json').exists():need(not (out/'fit-lock.json').exists(),'SEALED_ENDPOINT_CANNOT_CONTINUE');reserve(out,4*size+2_000_000_000)
        br,bq=A.run_block(d,s,pa,M,layout,desired,base,plan_source,common,ct,targetop,tt,spec,banks,refs,arm,offset,previous,stale);return block_folder(out,arm,offset+BLOCK)/'student.pt',br,bq
    try:
        W.mark('reconstructing sealed target plan');H.replay_checkpoint(s.c,d,s.old/'arms'/'0.01-precise'/'student.pt',s.parent['parent']);plan_source=R.fit_eval(d,s.c,pa,long=True);spec,manifest=H.target_plan(M,layout,desired,base,plan_source,pa.margin);need(manifest['coordinates']==s.parentfit['target_manifest']['coordinates'],'TARGET_PLAN_DRIFT');targetop,tt=H.targeted_operator(M,spec)
        H.replay_checkpoint(s.c,d,parent_path,rr);pfit=R.fit_eval(d,s.c,pa,long=True);need(H.accuracy(base,pfit)[1]==q['final_counts'] and H.close(P.norm(ct-common.values().double()),q['trajectory'][-1]['common_residual']) and H.close(pfit['historical']['preservation']['mean_kl'],q['final_guard']['kl']),'PARENT_REPLAY_DRIFT')
        # First complete the control. Even a failed bakeoff cannot interrupt training.
        for offset in range(START,END,BLOCK):
            path,pr,pq=controls[offset];W.mark(f'0140 control {offset+1}–{offset+BLOCK}');v=run('control',offset,pr['checkpoint_sha256'],pq['stale']);bpath,br,bq=v;need(H.close(bq['trajectory'][0]['common_residual'],pq['trajectory'][-1]['common_residual']) and bq['trajectory'][0]['counts']==pq['final_counts'],'CONTROL_START_DRIFT');control_blocks[str(offset+BLOCK)]=v
            if br['end']>offset:controls[br['end']]=v
            if br['end']!=offset+BLOCK or bq['stop']!='STEP_LIMIT':break
        final=max(controls);control_stop=bq['stop'];endpoints[f'control-{final}']=controls[final][:2];emit('CONTROL_COMPLETE',{'step':final,'stop':control_stop,'new_pairs':sum(v[2]['derivative_pairs'] for v in control_blocks.values())})
        for offset in range(START,END,BLOCK):
            if offset+BLOCK not in controls:break
            path,pr,pq=controls[offset];H.replay_checkpoint(s.c,d,path,pr);parent=R.fit_eval(d,s.c,pa,long=True);need(H.accuracy(base,parent)[1]==pq['final_counts'],'BAKEOFF_PARENT_FIT_DRIFT');ad=out/'bakeoffs'/f'from-{offset}';ad.mkdir(parents=True,exist_ok=True);ap=ad/'receipt.json'
            if ap.exists():
                ar=L.read(ap);al=L.read(ad/'screen.json');need(ar['identity']==ident and ar['parent_sha256']==pr['checkpoint_sha256'] and ar['report_sha256']==L.sha(ad/'screen.json') and ar['checkpoint_sha256']==al.get('checkpoint_sha256'),'SCREEN_RECEIPT_DRIFT')
            else:
                need(not (out/'fit-lock.json').exists(),'SEALED_ENDPOINT_CANNOT_SCREEN');reserve(out,5*size+2_000_000_000);W.mark(f'0140 bakeoff from {offset}');al=screen(d,s,pa,common,ct,banks,refs,base,parent,ad,pr);L.atomic(ad/'screen.json',al);ar={'identity':ident,'parent_sha256':pr['checkpoint_sha256'],'report_sha256':L.sha(ad/'screen.json'),'checkpoint_sha256':al.get('checkpoint_sha256'),'state_sha256':al['selected']['state_sha256'] if al['selected'] else pr['state_sha256']};L.lock(ap,ar)
            info={'screen':al,'screen_receipt':ar,'blocks':[]};branches[str(offset)]=info
            if not al['selected']:emit('NO_CANDIDATE',{'step':offset});continue
            H.replay_checkpoint(s.c,d,ad/'student.pt',ar);selected_fit=R.fit_eval(d,s.c,pa,long=True);need(H.accuracy(base,selected_fit)[1]==al['selected']['fit_counts'] and H.close(P.norm(ct-common.values().double()),al['selected']['functional_residual_after']),'SELECTED_REPLAY_DRIFT');poles={k:refs[k].measure(W.anchors(d,v))[0] for k,v in banks.items()};arm=f'branch-{offset}';path,br,bq=run(arm,offset,ar['checkpoint_sha256'],pq['stale']);need(H.close(bq['trajectory'][0]['common_residual'],al['selected']['functional_residual_after']) and bq['trajectory'][0]['counts']==al['selected']['fit_counts'],'BRANCH_START_DRIFT');info['post_intervention_poles']=poles;prior_axis=controls[offset][2].get('pole_end',{}).get('diagnostic',{}).get('axis_relative_rms');prior_axis=prior_axis if prior_axis is not None else s.q138['diagnostics']['families']['diagnostic_axis_relative_rms']['final'];info['independent_axis_gain']=1-poles['diagnostic']['axis_relative_rms']/prior_axis if prior_axis>0 else None;info['blocks'].append(br);info['effect']=A.effect(controls[offset+BLOCK][2],bq);endpoints[f'{arm}-{br["end"]}']=(path,br);endpoints[f'control-{offset+BLOCK}']=controls[offset+BLOCK][:2]
            screen_pairs=max(al['derivative_calls'].values());branch_pairs=bq['derivative_pairs'];info['cost']={'screen_pairs':screen_pairs,'first_branch_pairs':branch_pairs,'control_pairs':controls[offset+BLOCK][2]['derivative_pairs'],'cost_matched_control':cost_comparator(control_blocks,offset,screen_pairs+branch_pairs)}
            info['extension_qualified']=bool(br['end']==offset+BLOCK and offset+2*BLOCK in controls and eligible_extension(controls[offset+BLOCK][2],bq))
            if info['extension_qualified']:
                prior_q=bq;path,br,bq=run(arm,offset+BLOCK,br['checkpoint_sha256'],bq['stale']);need(H.close(bq['trajectory'][0]['common_residual'],prior_q['trajectory'][-1]['common_residual']) and bq['trajectory'][0]['counts']==prior_q['final_counts'],'BRANCH_EXTENSION_START_DRIFT');info['blocks'].append(br);info['extension_effect']=A.effect(controls[offset+2*BLOCK][2],bq);info['cost']['extension_pairs']=bq['derivative_pairs'];info['cost']['extended_cost_matched_control']=cost_comparator(control_blocks,offset,screen_pairs+branch_pairs+bq['derivative_pairs']);endpoints[f'{arm}-{br["end"]}']=(path,br);endpoints[f'control-{offset+2*BLOCK}']=controls[offset+2*BLOCK][:2]
            emit('BAKEOFF_WINDOW',{'step':offset,'selected':al['selected']['method'],'effect':info['effect'],'extended':info['extension_qualified']})
        lock={'identity':ident,'controls':{str(k):v[1] for k,v in controls.items()},'control_blocks':{k:v[1] for k,v in control_blocks.items()},'branches':{k:{'screen':v['screen_receipt'],'blocks':v['blocks']} for k,v in branches.items()},'endpoints':{k:v[1] for k,v in endpoints.items()},'fresh_accessed_during_fit':False};L.lock(out/'fit-lock.json',lock);evaluation=evaluate(d,s,pa,original,h,endpoints)
    finally:original.restore();need(s.c.A.state_hash(d.ps)==h,'ORIGINAL_RESTORE_FAILED')
    report={'identity':ident,'status':'CONTINUATION_BAKEOFF_COMPLETE' if final==END else 'CONTROL_STOPPED_BEFORE_200','final_step':final,'control_stop':control_stop,'new_control_derivative_pairs':sum(v[2]['derivative_pairs'] for v in control_blocks.values()),'control_blocks':{k:v[1] for k,v in control_blocks.items()},'control':{str(k):{'receipt':v[1],'residual':v[2]['trajectory'][-1]['common_residual'],'accuracy':v[2]['final_accuracy'],'kl':v[2]['final_guard']['kl'],'phase':v[2].get('phase'),'geometry':v[2].get('geometry'),'derivative_pairs':v[2]['derivative_pairs']} for k,v in controls.items()},'bakeoffs':branches,'evaluation':evaluation,'reference_restored':True,'production_modified':False,'confirmation_accessed':False,'certification':False};report['assets']={p.relative_to(out).as_posix():L.sha(p) for p in out.rglob('*') if p.is_file() and p.name!='result.json' and not p.name.endswith('.tmp')};L.atomic(out/'result.json',report);emit('RESULT',{'status':report['status'],'final_step':final,'report':str(out/'result.json'),'qualified_windows':sum(bool(x['screen']['selected']) for x in branches.values()),'certification':False})


def selftest(device):
    # Toy reduced Jacobian: one exact functional-null direction, one leaky,
    # and one orthogonal polar direction. All candidates obey hard drift.
    mat=torch.tensor([[30.,0.,0.],[0.,15.,0.],[1000.,1000.,0.],[0.,0.,1000.]],dtype=torch.double);r=torch.tensor([0.,0.,1.,.5],dtype=torch.double)
    for method in ('null_space','constrained','hierarchical','layer_selective'):
        z,info=reduced(method,mat,r,2,.0005,np.array([True,False]) if method=='layer_selective' else None)
        if method=='layer_selective':need(z is not None,'LAYER_FIXTURE')
        if z is not None:need(float((mat@z)[:2].norm())<=PREDICTED_DRIFT*1.000001 and float(z.norm())<=.000500001,'REDUCED_GUARD_FIXTURE')
    z,info=reduced('null_space',mat,r,2,.0005);need(z is not None and float((mat@z)[:2].norm())<1e-10,'NULL_FIXTURE');z,_=reduced('null_space',torch.eye(2,dtype=torch.double),torch.tensor([0.,1.],dtype=torch.double),1,.0005);need(z is None,'MIN_GAIN_FIXTURE')
    need(len({x['id'] for x in fresh()})==32,'DECK_FIXTURE');A.selftest(device);emit('SELFTEST',{'reduced_guard':True,'null_space':True,'layer_selective':True,'fresh_unique':True,'live_qwen':False,'device':device})


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','selftest','run'));p.add_argument('--device',choices=('cpu','cuda'));p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');a=p.parse_args();a.device=a.device or ('cpu' if a.command=='selftest' else 'cuda');need(a.device!='cuda' or torch.cuda.is_available(),'CUDA_REQUIRED')
    if a.command=='selftest':selftest(a.device);return
    need(a.device=='cuda','LIVE_CUDA_REQUIRED')
    with W.Progress():
        W.mark('0140 checking inherited receipts');s=context(a);emit('AUDIT',{'ready':True,'start':START,'through':END,'windows':list(range(110,201,10)),'methods':METHODS,'control_pair_budget':500,'max_screen_pairs_per_window':14,'max_branch_pairs_per_window':100,'production_modified':False,'time_limit':None,'output':str(s.out139)})
        if a.command=='run':live(a,s)

if __name__=='__main__':main()
