"""0130: matched full-dimensional inverse-solver quality, no production writes."""
from __future__ import annotations
import argparse, gc, math, time, os
from pathlib import Path
from types import SimpleNamespace
import torch
from tools import nanojev_gamer_v1_live_inverse_rewrite_0129 as L
TAG='G12_0130_SOLVER'
BASE_SHA='defa844f40b4e16b423599762adf0ccc8e3274f72b34646d7887a4186676adb8'

def emit(k,v): print(TAG+'_'+k+' '+L.json.dumps(v,sort_keys=True,allow_nan=False),flush=True)
need=L.need

def kernel(op,u):
    # Only one full-sized direction at a time; reduced algebra in FP64.
    v=op.jt(u.to(dtype=torch.float32)); z=op.j(v).double(); del v
    need(bool(torch.isfinite(z).all()),'KERNEL_NONFINITE');return z

def basis(K,b,S,n,announce=lambda *a:None):
    """Fully reorthogonalized Krylov basis for S K S, store actual K S q."""
    r=S*b; need(float(r.norm())>0,'ZERO_RHS'); q=r/r.norm(); qs=[]; ys=[]
    for i in range(n):
        z=K(S*q); qs.append(q);ys.append(z);announce(i+1)
        Q=torch.stack(qs,1); w=S*z
        for _ in range(2):w=w-Q@(Q.T@w)
        size=float(w.norm());
        if size<=1e-11*max(1.,float((S*z).norm())):break
        q=w/size
    Q=torch.stack(qs,1);Y=torch.stack(ys,1);return Q,Y

def projected(Q,Y,S,r,lam,method):
    U=S[:,None]*Q; B=Y+lam*U
    H=U.T@B; Hs=(H+H.T)*.5
    if method=='galerkin':
        c=torch.linalg.solve(Hs,U.T@r)
    elif method=='minres':
        # QR/SVD least squares on the small projected system, original residual.
        c=torch.linalg.lstsq(B.cpu(),r[:,None].cpu(),driver='gelsd').solution[:,0].to(r.device)
    else:raise ValueError(method)
    u=U@c; ku=Y@c; reg=lam*float(u@ku); residual=r-ku
    return u,ku,{'dual_relative_residual':float((r-ku-lam*u).norm()/r.norm()),'primal_relative_residual':float(residual.norm()/r.norm()),'regularized_objective_ratio':(float(residual@residual)+reg)/float(r@r),'weight_norm_predicted':math.sqrt(max(0.,float(u@ku))),'kernel_energy':float(u@ku),'projection_asymmetry':float((H-H.T).norm()/H.norm().clamp_min(1e-30))}

def diagnostics(Q,Y,S):
    H=Q.T@(S[:,None]*Y); Hs=(H+H.T)/2;e=torch.linalg.eigvalsh(Hs);return {'dimension':len(e),'ritz_min':float(e.min()),'ritz_max':float(e.max()),'ritz_values':e.tolist(),'ritz_condition_positive':float(e.max()/e.min()) if float(e.min())>0 else None,'relative_asymmetry':float((H-H.T).norm()/H.norm().clamp_min(1e-30)),'orthogonality_error':float((Q.T@Q-torch.eye(Q.shape[1],device=Q.device,dtype=Q.dtype)).norm())}

def groups_for(m,groups):
    # Exact same coordinate order as 0129 Metrics.bind.
    names=[];off=0
    for i,t in enumerate(m.target):
        for k in groups:
            if k not in t:continue
            n=t[k].numel();names.append((i,k,off,off+n));off+=n
    return names

def scale_rows(K,r,segments,probes,seed):
    # Estimate row RMS of K from signed probes. Block pooled, not full whitening.
    gen=torch.Generator(device=r.device).manual_seed(seed);acc=torch.zeros_like(r)
    for i in range(probes):
        z=(torch.randint(0,2,r.shape,device=r.device,generator=gen)*2-1).double();k=K(z);acc+=k.square();emit('SCALE_PROBE',{'index':i+1,'total':probes})
    rms=(acc/probes).sqrt();vals=[];s=torch.ones_like(r);global_rms=float(rms.square().mean().sqrt());need(global_rms>0,'ZERO_KERNEL_SCALE')
    for i,k,a,b in segments:
        v=float(rms[a:b].square().mean().sqrt());factor=min(10.,max(.1,math.sqrt(global_rms/max(v,global_rms*1e-6))));s[a:b]=factor;vals.append({'block':i,'family':k,'n':b-a,'row_rms':v,'scale':factor})
    return s,vals

def bake(K,r,segments,n,probes,radius,damping,seed):
    calls=0;start=time.monotonic()
    def count(u):
        nonlocal calls
        z=K(u);calls+=1;emit('PRODUCT',{'number':calls,'seconds':round(time.monotonic()-start,3)});return z
    one=torch.ones_like(r);Q,Y=basis(count,r,one,n);rayleigh=float(Q[:,0]@Y[:,0]);need(rayleigh>0,'NONPOSITIVE_INITIAL_RAYLEIGH');base_lam=max(1e-8,damping*rayleigh);spec={'raw':diagnostics(Q,Y,one)};bases={'raw':(Q,Y,one)}
    S,stats=scale_rows(count,r,segments,probes,seed);Q,Y=basis(count,r,S,n);bases['scaled']=(Q,Y,S);spec['scaled']=diagnostics(Q,Y,S)
    rows=[];vecs={};histories={}
    for typ,(Q,Y,S) in bases.items():
        histories[typ]=[]
        for i in range(1,Q.shape[1]+1):
            _,_,h=projected(Q[:,:i],Y[:,:i],S,r,base_lam,'galerkin');histories[typ].append({'products':i,**h})
        for method in ('galerkin','minres'):
            for factor in (.1,1.,10.,100.):
                lam=base_lam*factor;name=f'{typ}_{method}_{factor:g}';u,ku,rec=projected(Q,Y,S,r,lam,method);wn=rec['weight_norm_predicted'];alpha=min(1.,radius/max(wn,1e-30));pred=r-alpha*ku;rec.update({'id':name,'basis':typ,'method':method,'lambda':lam,'lambda_factor':factor,'radius_scale':alpha,'predicted_trust_residual_ratio':float(pred.norm()/r.norm()),'common_objective_ratio':(float(pred@pred)+base_lam*(alpha*wn)**2)/float(r@r),'basis_products':Q.shape[1],'positive_energy':rec['kernel_energy']>0})
                need(all(math.isfinite(v) for v in rec.values() if isinstance(v,float)),'NONFINITE_PROJECTED');rows.append(rec);vecs[name]=u;emit('CANDIDATE',rec)
    # Matched gradient control, no additional kernel products.
    q=bases['raw'][0][:,0];z=bases['raw'][1][:,0];u=r;ku=z*r.norm();wn=math.sqrt(max(0.,float(u@ku)));alpha=min(1.,radius/max(wn,1e-30));pred=r-alpha*ku;rec={'id':'gradient','basis':'raw','method':'gradient','lambda':base_lam,'lambda_factor':1.,'weight_norm_predicted':wn,'radius_scale':alpha,'predicted_trust_residual_ratio':float(pred.norm()/r.norm()),'common_objective_ratio':(float(pred@pred)+base_lam*(alpha*wn)**2)/float(r@r),'positive_energy':wn>0,'basis_products':1};rows.append(rec);vecs['gradient']=u;emit('CANDIDATE',rec)
    return {'base_lambda':base_lam,'matrix_products':calls,'spectra':spec,'scaling':stats,'convergence_history':histories,'candidates':rows},vecs

def select(rows,n):
    # Baseline + gradient + best predicted trust-constrained inverse(s), no behavioral/dev feedback.
    good=sorted((r for r in rows if r['positive_energy'] and r['id']!='gradient' and r['projection_asymmetry']<=.02),key=lambda r:(r['common_objective_ratio'],r['dual_relative_residual'],r['id']))
    ids=['gradient','raw_galerkin_1']
    for typ in ('scaled','raw'):
        best=next((r['id'] for r in good if r['basis']==typ and r['id'] not in ids),None)
        if best is not None:ids.append(best)
    ids.extend(r['id'] for r in good if r['id'] not in ids);return ids[:n]

def verify(op,r,target,snap,rec,u,radius,guard):
    # Independently recompute J J^T u instead of trusting the projected fit.
    step=op.jt(u.float());wn=L.vnorm(step);j=op.j(step).double();lam=rec['lambda'];dual=float((r-j-lam*u).norm()/r.norm());alpha=min(1.,radius/max(wn,1e-30));pred=r-alpha*j
    before=op.values().double();out={'id':rec['id'],'verified_dual_relative_residual':dual,'verified_primal_relative_residual':float((r-j).norm()/r.norm()),'verified_objective_ratio':(float((r-j).square().sum())+lam*wn*wn)/float(r@r),'weight_norm':wn,'predicted_trust_residual_ratio':float(pred.norm()/r.norm()),'predicted_actual_discrepancy':abs(float(pred.norm()/r.norm())-rec['predicted_trust_residual_ratio']),'projected_vs_verified_weight_norm_relative_error':abs(wn-rec['weight_norm_predicted'])/max(wn,1e-30),'trials':[]}
    try:
        for a in (1.,.5,.25):
            snap.move(step,alpha*a);z=op.values().double();actual=float((target-z).norm()/r.norm());prediction=float((r-alpha*a*j).norm()/r.norm());row={'alpha':a,'actual_residual_ratio':actual,'linear_residual_ratio':prediction,'prediction_error':float((z-before-alpha*a*j).norm()),'guard':None,'accepted':False}
            if actual<1.-1e-6:
                ok,detail=guard();row['guard']=detail;row['accepted']=bool(ok)
                if ok:row['movement']=snap.diff()
            out['trials'].append(row);emit('TRIAL',{'id':rec['id'],**{k:v for k,v in row.items() if k!='movement'}})
            if row['accepted']:break
    finally:snap.restore();del step
    out['restoration_error']=float((op.values().double()-before).norm());need(out['restoration_error']<=1e-6,'RESTORE_METRIC');return out

def context(a):
    need(L.sha(L.__file__)==BASE_SHA,'0129_SOURCE_DRIFT');root=Path(a.root).resolve();b=SimpleNamespace(**vars(a));b.output=None;b.steps=6;b.cg_steps=8;b.max_radius=.01;b.snapshot='cpu';b.tol=1e-4;b.arms=list(L.ARMS);b.jvp='forward';c=L.context(b);out=Path(a.output).resolve() if a.output else root/'g1-g2-inverse-solver-quality-0130';need(out.parent==root and out.name.startswith('g1-g2-inverse-solver-quality-0130'),'OUTPUT_SCOPE');identity={'source':L.sha(__file__),'parent_0129':c.identity,'config':{k:getattr(a,k) for k in ('device','batch','groups','krylov','probes','verify','radius','damping','max_kl')},'confirmation_unused':True,'research_only':True};return b,c,out,identity

def live(a,b,c,out,identity):
    L.lock(out/'identity.json',identity)
    if (out/'result.json').exists():
        old=L.read(out/'result.json');need(old['identity']==L.digest(identity) and old['reference_sha256']==L.sha(out/'reference.json'),'RESULT_DRIFT');emit('REUSED',{'report':str(out/'result.json'),'status':old['status']});return
    d,m=L.setup(b,c);ref=L.reference_lock(out/'reference.json',m,L.digest(identity));original=L.Snapshot(d.ps,'cpu');base=c.A.state(d,'fit',gen=True);need(c.A.graph_state(d)['review']['passed'] and not base['preservation']['lost'] and base['preservation']['mean_kl']<=a.max_kl,'BASE_GUARD');groups=('acq','pres') if a.groups=='output' else L.ALL;fs,target=m.bind(groups);op=L.Operator(d.model,fs,'forward');target=target.double();r=target-op.values().double();segments=groups_for(m,groups);need(segments[-1][-1]==len(r),'SEGMENT_SHAPE');start=time.monotonic();L.reset_peak(a.device)
    try:
        rankfile=out/'rankings.json';vf=out/'dual-vectors.pt'
        if rankfile.exists():
            lock=L.read(rankfile);need(lock['identity']==L.digest(identity) and lock['reference']==ref and lock['vectors_sha256']==L.sha(vf),'RANKING_DRIFT');result=lock['projected'];chosen=lock['selected'];vecs=torch.load(vf,map_location=a.device,weights_only=True);emit('RANKINGS_REUSED',{'selected':chosen})
        else:
            result,vecs=bake(lambda u:kernel(op,u),r,segments,a.krylov,a.probes,a.radius,a.damping,1302026);chosen=select(result['candidates'],a.verify);tmp=vf.with_suffix('.tmp');torch.save({k:vecs[k].cpu() for k in chosen},tmp);os.replace(tmp,vf);lock={'identity':L.digest(identity),'reference':ref,'selected':chosen,'projected':result,'vectors_sha256':L.sha(vf)};L.lock(rankfile,lock);emit('RANKINGS_LOCKED',{'selected':chosen,'matrix_products':result['matrix_products'],'spectra':result['spectra']})
        by={x['id']:x for x in result['candidates']};evaluations=[];rankhash=L.sha(rankfile)
        def guard():
            ok,_,detail=L.fit_guard(c.A,d,base,base,a.max_kl);return ok,detail
        for name in chosen:
            path=out/'verified'/f'{name}.json'
            if path.exists():
                record=L.read(path);need(record['rankings_sha256']==rankhash and record['row']['id']==name,'VERIFICATION_DRIFT');row=record['row'];emit('VERIFICATION_REUSED',{'id':name})
            else:
                row=verify(op,r,target,original,by[name],vecs[name],a.radius,guard);L.atomic(path,{'rankings_sha256':rankhash,'row':row});emit('VERIFIED',{k:v for k,v in row.items() if k!='trials'})
            evaluations.append(row)
    finally:original.restore();gc.collect();torch.cuda.empty_cache()
    need(c.A.state_hash(d.ps)==c.old.trials[c.A.ARMS[0]]['initial_sha256'],'FINAL_WEIGHT_RESTORE');baseline=next(x for x in evaluations if x['id']=='raw_galerkin_1');gradient=next(x for x in evaluations if x['id']=='gradient')
    def accepted_ratio(x):return min((t['actual_residual_ratio'] for t in x['trials'] if t['accepted']),default=1.)
    quality=[]
    for x in evaluations:
        if x['id']=='gradient':continue
        quality.append({'id':x['id'],'dual_resolved_0p1':x['verified_dual_relative_residual']<=.1,'dual_improvement_vs_raw':baseline['verified_dual_relative_residual']/max(x['verified_dual_relative_residual'],1e-30),'actual_guarded_ratio':accepted_ratio(x),'beats_gradient_guarded':accepted_ratio(x)<accepted_ratio(gradient),'beats_raw_guarded':accepted_ratio(x)<accepted_ratio(baseline)})
    report={'quality':quality,'rankings_sha256':rankhash,'identity':L.digest(identity),'reference_sha256':ref,'status':'SOLVER_BAKEOFF_COMPLETE','parameters':sum(p.numel() for p in d.ps),'metric_coordinates':len(r),'groups':groups,'projected':result,'verified':evaluations,'selection':chosen,'calls':op.calls,'memory':L.memory(a.device),'seconds':time.monotonic()-start,'reference_restored':True,'confirmation_accessed':False,'production_modified':False,'certification':False};L.atomic(out/'result.json',report);emit('RESULT',{'status':report['status'],'report':str(out/'result.json'),'selected':chosen,'matrix_products':result['matrix_products'],'reference_restored':True,'quality':quality,'seconds':report['seconds']})

def selftest(device):
    torch.manual_seed(1302026);dt=torch.float64;J=torch.randn(12,27,device=device,dtype=dt)*torch.logspace(-2,2,12,device=device,dtype=dt)[:,None];K=J@J.T;r=torch.randn(12,device=device,dtype=dt);S=torch.logspace(-1,1,12,device=device,dtype=dt);lam=.2;Q,Y=basis(lambda u:K@u,r,S,12);oracle=torch.linalg.solve(K+lam*torch.eye(12,device=device,dtype=dt),r)
    for meth in ('galerkin','minres'):
        u,ku,info=projected(Q,Y,S,r,lam,meth);need(torch.allclose(u,oracle,rtol=1e-6,atol=1e-7),'DENSE_ORACLE_'+meth);need(info['dual_relative_residual']<1e-7,'TRUE_DUAL_RESIDUAL');need(torch.allclose(ku,K@u,rtol=1e-7,atol=1e-8),'PROJECTED_PRODUCT')
    q0,y0=basis(lambda u:K@u,r,torch.ones_like(r),5);uc,_,_=projected(q0,y0,torch.ones_like(r),r,lam,'galerkin');ucg,_=L.cg(lambda u:K@u+lam*u,r,5,tol=1e-15);need(torch.allclose(uc,ucg,rtol=1e-5,atol=1e-7),'CG_EQUIVALENCE');
    report,vecs=bake(lambda u:K@u,r,[(0,'acq',0,6),(1,'pres',6,12)],6,2,.01,.001,1302026);need(report['matrix_products']==14 and len(report['candidates'])==17,'MATCHED_PRODUCT_BUDGET');need(len(select(report['candidates'],3))==3,'SELECTION');
    # Actual nonlinear torch model, same streamed JVP/VJP and restoration paths as live.
    model=torch.nn.Sequential(torch.nn.Linear(3,5),torch.nn.Tanh(),torch.nn.Linear(5,2)).to(device);x=torch.randn(4,3,device=device);op=L.Operator(model,[lambda f:f(x).reshape(-1)]);y=op.values().double();target=y+.02;rr=target-y;out,vs=bake(lambda u:kernel(op,u),rr,[(0,'acq',0,4),(1,'pres',4,8)],4,1,.03,.001,1302026);snap=L.Snapshot(op.ps);name=select(out['candidates'],3)[-1];rec=next(x for x in out['candidates'] if x['id']==name);v=verify(op,rr,target,snap,rec,vs[name],.03,lambda:(True,{'fixture':True}));need(v['restoration_error']==0 and v['trials'][0]['actual_residual_ratio']<1,'NONLINEAR_FIXTURE');need(v['predicted_actual_discrepancy']<1e-4,'INDEPENDENT_PRODUCT');need(torch.equal(op.values().double(),y),'FIXTURE_RESTORE');emit('SELFTEST',{'dense_ill_conditioned_oracle':True,'scaled_equivalent_system':True,'cg_equivalent_projection':True,'projected_minres':True,'shared_damping_budget':True,'nonlinear_streamed_jvp_vjp':True,'independent_product_verification':True,'exact_restoration':True,'device':device,'live_qwen':False})

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','selftest','run'));p.add_argument('--device',choices=('cpu','cuda'));p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');p.add_argument('--groups',choices=('output','both'),default='output');p.add_argument('--batch',type=int,default=2);p.add_argument('--krylov',type=int,default=8);p.add_argument('--probes',type=int,default=2);p.add_argument('--verify',type=int,default=4);p.add_argument('--radius',type=float,default=.001);p.add_argument('--damping',type=float,default=.001);p.add_argument('--max-kl',type=float,default=.1);a=p.parse_args();a.device=a.device or ('cpu' if a.command=='selftest' else 'cuda');need(a.batch>=1 and a.krylov>=2 and a.probes>=1 and 2<=a.verify<=17 and 0<a.radius<=.01 and a.damping>0 and 0<a.max_kl<=.1,'CONFIG');need(a.device!='cuda' or torch.cuda.is_available(),'CUDA_REQUIRED')
    if a.command=='selftest':selftest(a.device);return
    need(a.device=='cuda','LIVE_CUDA_REQUIRED');b,c,out,identity=context(a)
    if a.command=='audit':emit('AUDIT',{'ready':True,'identity':identity,'output':str(out),'projected_product_budget':2*a.krylov+a.probes,'additional_independent_products':a.verify,'checkpoint_writes':False,'dense_jacobian':False,'cuda_available':True});return
    try:live(a,b,c,out,identity)
    except torch.cuda.OutOfMemoryError:emit('BLOCKED',{'reason':'CUDA_OOM','memory':L.memory(a.device),'suggestion':'try --batch 1 with a new output directory'});raise
if __name__=='__main__':main()
