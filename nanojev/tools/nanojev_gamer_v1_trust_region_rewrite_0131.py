"""0131: direct trust-region reconstruction in a shared full-weight Krylov subspace."""
from __future__ import annotations
import argparse, math, time, os, gc
from pathlib import Path
from types import SimpleNamespace
import torch
from tools import nanojev_gamer_v1_inverse_solver_quality_0130 as S
L=S.L; need=L.need
TAG='G12_0131_TRUST'; SEED=1302026
PARENT_SHA='fdeb55d347f9c2ea1f7939d6655853e5dac9e4f55acb0792fff1e7db3ccdd77e'
MODES={'output':('acq','pres'),'moments':('acq','pres','moment'),'gram':('acq','pres','gram'),'both':L.ALL}
CONTROLS=('gradient','raw_galerkin_1','scaled_minres_0.1','raw_minres_100','output_radial','joint_radial')
ARMS=CONTROLS+tuple(MODES)
def emit(k,x):print(TAG+'_'+k+' '+L.json.dumps(x,sort_keys=True,allow_nan=False),flush=True)
def norm(x):return float(x.norm())
def masks(m,r):
    segments=S.groups_for(m,L.ALL);need(segments[-1][-1]==len(r),'SEGMENT_SHAPE')
    out={k:torch.zeros(len(r),dtype=torch.bool,device=r.device) for k in L.ALL}
    for _,k,a,b in segments:out[k][a:b]=True
    need(bool(torch.stack(list(out.values())).sum(0).eq(1).all()),'METRIC_PARTITION');return out,segments

def groupmask(ms,groups):return torch.stack([ms[k] for k in groups]).any(0)
def family_norm(z,ms):return {k:norm(z[v]) for k,v in ms.items()}
def build(K,r,ms,segments,n,probes):
    """Three bases, each product returns full metric response, including excluded poles."""
    start=time.monotonic();calls=0;output=groupmask(ms,MODES['output']);allU=[];allY=[];parts={};spec={}
    def count(u):
        nonlocal calls
        z=K(u);calls+=1;emit('PRODUCT',{'number':calls,'seconds':round(time.monotonic()-start,3)});return z
    def embed(u):
        z=torch.zeros_like(r);z[output]=u;return z
    def ko(u):return count(embed(u))[output]
    ro=r[output];one=torch.ones_like(ro)
    # Save full responses of each basis product without a second full derivative pass.
    def add_output(name,scale):
        full=[]
        def k(u):
            z=count(embed(u));full.append(z);return z[output]
        Q,Y=S.basis(k,ro,scale,n);U=torch.zeros(len(r),Q.shape[1],device=r.device,dtype=r.dtype);U[output]=scale[:,None]*Q;Z=torch.stack(full,1);parts[name]=(Q,Y,scale);allU.append(U);allY.append(Z);spec[name]=S.diagnostics(Q,Y,scale)
    add_output('raw',one)
    outsegments=[];off=0
    for i,k,a,b in segments:
        if k in MODES['output']:outsegments.append((i,k,off,off+b-a));off+=b-a
    sc,stats=S.scale_rows(ko,ro,outsegments,probes,SEED);add_output('scaled',sc)
    Q,Y=S.basis(count,r,torch.ones_like(r),n);allU.append(Q);allY.append(Y);spec['joint']=S.diagnostics(Q,Y,torch.ones_like(r))
    U=torch.cat(allU,1);Y=torch.cat(allY,1);need(calls<=3*n+probes,'PRODUCT_BUDGET')
    return U,Y,parts,{'matrix_products':calls,'spectra':spec,'scaling':stats,'basis_columns':U.shape[1]}

def geometry(U,Y):
    # d = J^T U c, ||d||² = c^T U^T K U c. Whiten only in weight norm.
    # FP64 small algebra on CPU avoids relying on GPU SVD support.
    G=(U.T@Y).cpu();sym=(G+G.T)/2;e,V=torch.linalg.eigh(sym);hi=float(e.max());need(hi>0,'ZERO_GRAM');asym=norm(G-G.T)/max(norm(G),1e-30);need(asym<.01 and float(e.min())>=-1e-5*hi,'GRAM_NOT_PSD_OR_ASYMMETRIC')
    keep=e>hi*1e-8;need(bool(keep.any()),'ZERO_EFFECTIVE_RANK');B=V[:,keep]/e[keep].sqrt()[None,:];return B,{'columns':len(e),'rank':int(keep.sum()),'gram_eigenvalues':e.tolist(),'relative_asymmetry':asym,'relative_cutoff':1e-8,'discarded':int((~keep).sum())}

def trust(A,b,radius):
    """min ||Az-b||² subject to ||z||<=radius; exact reduced SVD secular solve."""
    V,s,Wh=torch.linalg.svd(A,full_matrices=False);f=V.T@b;h=s*f;cut=float(s.max())*1e-13 if len(s) else 0.
    def z(mu):
        den=s.square()+mu;return Wh.T@torch.where(den>0,h/den.clamp_min(1e-300),torch.zeros_like(h))
    free=Wh.T@torch.where(s>cut,f/s.clamp_min(1e-300),torch.zeros_like(f));mu=0.;x=free
    if norm(free)>radius:
        lo=0.;hi=max(norm(h)/radius,1e-30)
        for _ in range(80):
            mid=(lo+hi)/2
            if norm(z(mid))>radius:lo=mid
            else:hi=mid
        mu=hi;x=z(mu)
    grad=A.T@(A@x-b)+mu*x;den=max(norm(A.T@b),1e-30);stat=norm(grad)/den
    need(norm(x)<=radius*(1+1e-9) and stat<1e-7,'REDUCED_KKT')
    return x,{'multiplier':mu,'kkt_relative_stationarity':stat,'norm':norm(x),'active':mu>0,'complementarity_relative':abs(mu*(norm(x)-radius))/max(norm(A.T@b)*radius,1e-30),'unrestricted_norm':norm(free)}

def candidates(U,Y,parts,r,ms,radii,damping):
    B,geo=geometry(U,Y);Uc=U.cpu();Yc=Y.cpu();rc=r.cpu();mc={k:v.cpu() for k,v in ms.items()};Yw=Yc@B;Uw=Uc@B;output=groupmask(mc,MODES['output']);Q,Z,sc=parts['raw'];base=max(1e-8,damping*float(Q[:,0]@Z[:,0]));rows=[];vectors={}
    def record(name,rho,u,pred,wn,detail,objective):
        rem=rc-pred;rr=norm(rem[objective])/max(norm(rc[objective]),1e-30);row={'arm':name,'radius':rho,'predicted_weight_norm':wn,'predicted_objective_ratio':rr,'predicted_output_ratio':norm(rem[output])/norm(rc[output]),'predicted_family_norms':family_norm(rem,mc),**detail};rows.append(row);vectors[key(name,rho)]=u;emit('CANDIDATE',row)
    # Prior controls use the SAME 8-step basis/damping recipe as 0130, projected then clipped.
    outmask=groupmask(ms,MODES['output']);ro=r[outmask]
    for rho in radii:
        for name in CONTROLS:
            if name in ('output_radial','joint_radial'):
                # Same objective and retained subspace, only constraint treatment differs.
                mask=output if name=='output_radial' else torch.ones_like(output)
                x=torch.linalg.lstsq(Yw[mask],rc[mask,None],driver='gelsd',rcond=1e-13).solution[:,0];wn=norm(x);alpha=min(1.,rho/max(wn,1e-30));record(name,rho,Uw@(alpha*x),Yw@(alpha*x),alpha*wn,{'method':'same_subspace_radial','unrestricted_norm':wn},mask);continue
            if name=='gradient':
                u=ro;ku=Z[:,0]*ro.norm();wn=math.sqrt(max(0.,float(u@ku)));lam=base
            else:
                basisname,method,factor=name.split('_');q,y,s=parts[basisname];lam=base*float(factor);u,ku,info=S.projected(q,y,s,ro,lam,method);wn=info['weight_norm_predicted']
            alpha=min(1.,rho/max(wn,1e-30));uf=torch.zeros_like(rc);uf[output]=u.cpu()*alpha
            # Use full response for the same coefficients, without new K products.
            typ='scaled' if name.startswith('scaled') else 'raw';q,y,s=parts[typ];start=0 if typ=='raw' else parts['raw'][0].shape[1];stop=start+q.shape[1];coef=q.T@(u/s);pred=Yc[:,start:stop]@(coef.cpu()*alpha)
            record(name,rho,uf,pred,wn*alpha,{'method':'radial_clip','lambda':lam,'unrestricted_norm':wn},output)
        for name,groups in MODES.items():
            mask=groupmask(mc,groups);x,info=trust(Yw[mask],rc[mask],rho);record(name,rho,Uw@x,Yw@x,norm(x),{'method':'direct_trust','kkt':info},mask)
    # Direct trust optimum must weakly dominate feasible radial comparator for its objective.
    for rho in radii:
        q={x['arm']:x for x in rows if x['radius']==rho};need(q['both']['predicted_objective_ratio']<=q['joint_radial']['predicted_objective_ratio']+1e-6,'JOINT_TRUST_DOMINANCE');need(q['output']['predicted_output_ratio']<=q['output_radial']['predicted_output_ratio']+1e-6,'OUTPUT_TRUST_DOMINANCE')
    return rows,vectors,geo

def key(name,radius):return name+'@'+format(radius,'.12g')
def verify(op,r,target,ms,snap,u,row,guard,metrics_report,state_hash):
    """Evaluate from the exact immutable reference, using a separately recomputed Jd."""
    rho=row['radius'];objective=groupmask(ms,MODES.get(row['arm'],L.ALL if row['arm']=='joint_radial' else MODES['output']));outmask=groupmask(ms,MODES['output']);step=op.jt(u.to(device=r.device,dtype=torch.float32));wn=L.vnorm(step);need(math.isfinite(wn),'WEIGHT_NORM_NONFINITE');scale=min(1.,rho/max(wn,1e-30));j=op.j(step).double()*scale;before=target-r;pred=r-j;actual_pred=norm(pred[objective])/norm(r[objective]);err=abs(wn-row['predicted_weight_norm'])/max(wn,row['predicted_weight_norm'],1e-30);rec={'arm':row['arm'],'radius':rho,'verified_weight_norm':wn,'weight_norm_relative_error':err,'verified_prediction_ratio':actual_pred,'projected_prediction_discrepancy':abs(actual_pred-row['predicted_objective_ratio']),'verified_family_norms':family_norm(pred,ms),'trials':[],'selected':None}
    try:
        # No hidden rescue by enlarging the trust region. Numerical drift beyond tolerance is refused.
        if err>.02 or rec['projected_prediction_discrepancy']>.005:
            rec['blocked']='PROJECTED_FULL_OPERATOR_MISMATCH';return rec
        for alpha in (1.,.5,.25):
            snap.move(step,scale*alpha);z=op.values().double();rem=target-z;move=snap.diff();p=r-alpha*j;trial={'alpha':alpha,'applied_scale':scale*alpha,'actual_objective_ratio':norm(rem[objective])/norm(r[objective]),'actual_output_ratio':norm(rem[outmask])/norm(r[outmask]),'predicted_objective_ratio':norm(p[objective])/norm(r[objective]),'family_norms':family_norm(rem,ms),'prediction_error':norm(z-before-alpha*j),'movement':move,'guard':None,'accepted':False}
            if move['l2']<=rho*alpha*1.01 and trial['actual_objective_ratio']<1-1e-6 and trial['actual_output_ratio']<1-1e-6:
                ok,detail=guard();trial['guard']=detail;trial['accepted']=bool(ok)
            rec['trials'].append(trial);emit('TRIAL',{'arm':row['arm'],'radius':rho,**{k:v for k,v in trial.items() if k!='movement'},'changed':move['changed'],'actual_l2':move['l2']})
            if trial['accepted']:
                rec['selected']={'alpha':alpha,'applied_scale':scale*alpha,'state_sha256':state_hash(),'metric_report':metrics_report(),'actual_output_ratio':trial['actual_output_ratio'],'actual_objective_ratio':trial['actual_objective_ratio'],'guard':trial['guard'],'movement':move};break
    finally:
        snap.restore();del step
        rec['restoration_error']=norm(op.values().double()-before);need(rec['restoration_error']<=1e-6,'METRIC_RESTORE')
    return rec

def context(a):
    need(L.sha(S.__file__)==PARENT_SHA,'0130_SOURCE_DRIFT');root=Path(a.root).resolve();b=SimpleNamespace(**vars(a));b.output=None;b.groups='output';b.radius=.001;b.krylov=8;b.probes=2;b.verify=4;b.damping=.001;b.batch=2;b.max_kl=.1;lb,c,parent,pi=S.context(b);old=L.read(parent/'result.json');need(old['identity']==L.digest(pi) and old['status']=='SOLVER_BAKEOFF_COMPLETE' and old['reference_restored'] and not old['confirmation_accessed'] and not old['production_modified'],'0130_RESULT_NOT_VALID');need(L.sha(parent/'rankings.json')==old['rankings_sha256'] and L.sha(parent/'reference.json')==old['reference_sha256'],'0130_RECEIPT_DRIFT');lb.batch=a.batch;lb.max_kl=a.max_kl
    out=Path(a.output).resolve() if a.output else root/'g1-g2-trust-region-rewrite-0131';need(out.parent==root and out.name.startswith('g1-g2-trust-region-rewrite-0131'),'OUTPUT_SCOPE');identity={'source':L.sha(__file__),'parent_0130_result':L.sha(parent/'result.json'),'parent_0130_identity':L.digest(pi),'parent_0129':c.identity,'config':{k:getattr(a,k) for k in ('device','batch','krylov','probes','radii','verify_radius','damping','max_kl')},'research_only':True,'confirmation_unused':True,'production_modified':False};return lb,c,out,identity

def live(a,b,c,out,identity):
    need(not out.exists() or not any(out.iterdir()) or (out/'identity.json').exists(),'OUTPUT_NOT_OURS');L.lock(out/'identity.json',identity);ident=L.digest(identity);start=time.monotonic();d,m=L.setup(b,c);ref=L.reference_lock(out/'reference.json',m,ident);A=c.A;original=L.Snapshot(d.ps);base=A.state(d,'fit',gen=True);need(A.graph_state(d)['review']['passed'] and not base['preservation']['lost'] and base['preservation']['mean_kl']<=a.max_kl,'BASE_GUARD');fs,target=m.bind(L.ALL);op=L.Operator(d.model,fs);target=target.double();r=target-op.values().double();ms,segments=masks(m,r);L.reset_peak(a.device);rankfile=out/'rankings.json';vf=out/'dual-vectors.pt';original_hash=c.old.trials[A.ARMS[0]]['initial_sha256'];need(A.state_hash(d.ps)==original_hash,'ORIGINAL_DRIFT')
    try:
        if rankfile.exists():
            rank=L.read(rankfile);need(rank['identity']==ident and rank['reference']==ref and rank['vectors_sha256']==L.sha(vf),'RANKING_DRIFT');vs=torch.load(vf,map_location='cpu',weights_only=True);emit('RANKINGS_REUSED',{'selected':rank['selected']})
        else:
            U,Y,parts,info=build(lambda u:S.kernel(op,u),r,ms,segments,a.krylov,a.probes);rows,vs,geo=candidates(U,Y,parts,r,ms,a.radii,a.damping);del U,Y,parts;selected=[key(k,a.verify_radius) for k in ARMS];tmp=vf.with_suffix('.tmp');torch.save({k:vs[k].cpu() for k in selected},tmp);os.replace(tmp,vf);rank={'identity':ident,'reference':ref,'projected':info,'geometry':geo,'candidates':rows,'selected':selected,'vectors_sha256':L.sha(vf)};L.lock(rankfile,rank);emit('RANKINGS_LOCKED',{'selected':selected,'matrix_products':info['matrix_products'],'geometry':geo})
        by={key(x['arm'],x['radius']):x for x in rank['candidates']};rankhash=L.sha(rankfile);fits={}
        def guard():
            ok,_,detail=L.fit_guard(A,d,base,base,a.max_kl);return ok,detail
        for k in rank['selected']:
            row=by[k];name=row['arm'];p=out/'fits'/f'{name}.json'
            if p.exists():
                rr=L.read(p);need(rr['rankings_sha256']==rankhash and rr['fit']['arm']==name,'FIT_DRIFT');fit=rr['fit'];emit('FIT_REUSED',{'arm':name})
            else:
                fit=verify(op,r,target,ms,original,vs[k],row,guard,m.report,lambda:A.state_hash(d.ps));L.lock(p,{'rankings_sha256':rankhash,'fit':fit});emit('FIT',{'arm':name,'accepted':fit['selected'] is not None,'verified_prediction_ratio':fit['verified_prediction_ratio'],'weight_norm_relative_error':fit['weight_norm_relative_error']})
            fits[name]=fit;need(A.state_hash(d.ps)==original_hash,'FIT_WEIGHT_RESTORE');gc.collect();torch.cuda.empty_cache()
        fitlock={'identity':ident,'rankings_sha256':rankhash,'fits':{k:L.sha(out/'fits'/f'{k}.json') for k in fits},'selection':'all fit endpoints locked before diagnostic evaluation'};L.lock(out/'fit-lock.json',fitlock)
        # Reproduce only the selected full state. No large checkpoint writes, no promotion.
        # Historical dev and 0129 fresh deck are diagnostic, not unused confirmation.
        with torch.no_grad():
            baseline=A.observe(d);fresh=L.fresh_cards();need(L.digest(fresh)==c.identity['fresh_deck_digest'],'FRESH_DRIFT');old_prompts={x['r']['prompt'] for deck in (d.train,d.dev,d.pres,d.dp) for x in deck};need(not old_prompts&{x['prompt'] for x in fresh},'FRESH_PROMPT_COLLISION');fb,dist=L.fresh_eval(d,c.R,fresh)
        scores={}
        for k in rank['selected']:
            name=by[k]['arm'];sel=fits[name]['selected'];p=out/'evaluation'/f'{name}.json';fh=fitlock['fits'][name]
            if sel is None:continue
            if p.exists():
                q=L.read(p);need(q['fit_sha256']==fh and q['identity']==ident,'EVAL_DRIFT')
            else:
                step=op.jt(vs[k].to(device=r.device,dtype=torch.float32))
                try:
                    original.move(step,sel['applied_scale']);del step
                    actual_hash=A.state_hash(d.ps)
                    if actual_hash!=sel['state_sha256']:
                        q={'identity':ident,'fit_sha256':fh,'status':'BLOCKED_EXACT_REPLAY','expected_state':sel['state_sha256'],'actual_state':actual_hash,'measured_safe_gain':False}
                    else:
                        with torch.no_grad():
                            s=A.observe(d);fr,_=L.fresh_eval(d,c.R,fresh,dist);summary=L.fresh_summary(fb,fr)
                        reasons=A.safety(s,baseline,a.max_kl);gain=bool(A.gained(s,baseline,'dev','free') or A.gained(s,baseline,'dev','choice'));safe=not reasons and not summary['preservation_lost'] and summary['preservation_mean_kl']<=a.max_kl and not summary['math_free_lost'] and not summary['math_choice_lost'];q={'identity':ident,'fit_sha256':fh,'status':'EVALUATED','historical':s,'historical_reasons':reasons,'fresh_rows':fr,'fresh_summary':summary,'measured_safe':safe,'measured_safe_gain':safe and gain}
                    L.lock(p,q)
                finally:original.restore()
            scores[name]=q;emit('EVAL',{'arm':name,'status':q['status'],'fresh':q.get('fresh_summary'),'measured_safe_gain':q['measured_safe_gain']});need(A.state_hash(d.ps)==original_hash,'EVAL_WEIGHT_RESTORE')
        ok=[k for k,v in scores.items() if v['status']=='EVALUATED'];corr={}
        for family in ('moment','gram'):
            corr[family]={'n':len(ok),'vs_fresh_kl':L.pearson([fits[k]['selected']['metric_report'][family]['rms'] for k in ok],[scores[k]['fresh_summary']['preservation_mean_kl'] for k in ok]),'vs_dev_kl':L.pearson([fits[k]['selected']['metric_report'][family]['rms'] for k in ok],[scores[k]['historical']['dev']['preservation']['mean_kl'] for k in ok])}
        comparisons={}
        for name,control in [('output','output_radial'),('both','joint_radial')]:
            v=fits[name]['selected'];w=fits[control]['selected'];comparisons[name]={'control':control,'direct_accepted':v is not None,'radial_accepted':w is not None,'direct_ratio':None if v is None else v['actual_objective_ratio'],'radial_ratio':None if w is None else w['actual_objective_ratio'],'direct_alpha':None if v is None else v['alpha'],'radial_alpha':None if w is None else w['alpha']}
        report={'comparisons':comparisons,'identity':ident,'reference_sha256':ref,'fit_lock_sha256':L.sha(out/'fit-lock.json'),'status':'TRUST_REGION_BAKEOFF_COMPLETE' if all(v['status']=='EVALUATED' for v in scores.values()) else 'TRUST_REGION_EVALUATION_INCOMPLETE','matrix_products':rank['projected']['matrix_products'],'geometry':rank['geometry'],'candidates':rank['candidates'],'fits':fits,'scores':scores,'pole_correlations':corr,'baseline':baseline,'fresh_baseline':fb,'safe_gain_arms':[k for k in ok if scores[k]['measured_safe_gain']],'reference_restored':True,'confirmation_accessed':False,'certification':False,'production_modified':False,'calls':op.calls,'memory':L.memory(a.device),'seconds':time.monotonic()-start}
        L.atomic(out/'result.json',report);emit('RESULT',{'status':report['status'],'report':str(out/'result.json'),'matrix_products':report['matrix_products'],'safe_gain_arms':report['safe_gain_arms'],'fit_ratios':{k:None if v['selected'] is None else v['selected']['actual_output_ratio'] for k,v in fits.items()},'pole_correlations':corr,'comparisons':comparisons,'seconds':report['seconds']})
    finally:original.restore();need(A.state_hash(d.ps)==original_hash,'FINAL_WEIGHT_RESTORE');gc.collect();torch.cuda.empty_cache()

def selftest(device):
    torch.manual_seed(1312026);dt=torch.float64
    # Exact dense trust-region oracle with independent normal-equation bisection.
    J=torch.randn(9,17,dtype=dt);J[0]*=20;b=torch.randn(9,dtype=dt);rho=.13;x,info=trust(J,b,rho);eye=torch.eye(17,dtype=dt);H=J.T@J;g=J.T@b;lo=0.;hi=norm(g)/rho
    for _ in range(80):
        mid=(lo+hi)/2;z=torch.linalg.solve(H+mid*eye,g)
        if norm(z)>rho:lo=mid
        else:hi=mid
    oracle=torch.linalg.solve(H+hi*eye,g);need(torch.allclose(x,oracle,atol=1e-10,rtol=1e-9),'DENSE_TRUST_ORACLE');need(info['active'] and abs(norm(x)-rho)<1e-10,'ACTIVE_TRUST');free,_=trust(J,b,100.);need(norm(J@free-b)<1e-9,'INACTIVE_TRUST');radial=free*rho/norm(free);need(norm(J@x-b)<norm(J@radial-b),'DIRECT_VS_CLIP')
    # Rank deficient weight basis including exact duplicates.
    U=torch.randn(9,5,dtype=dt);U=torch.cat([U,U[:,:1]],1);Y=J@J.T@U;B,geo=geometry(U,Y);need(geo['rank']==5,'DUPLICATE_BASIS');need(torch.allclose(B.T@U.T@Y@B,torch.eye(5,dtype=dt),atol=1e-10),'WEIGHT_NORM_WHITEN')
    # Nonlinear streamed operator and full pole masks, real derivatives, all fit candidates.
    model=torch.nn.Sequential(torch.nn.Linear(3,5),torch.nn.Tanh(),torch.nn.Linear(5,2)).to(device);xx=torch.randn(6,3,device=device)
    def f(call):
        y=call(xx);return torch.cat([y[:2].flatten(),y[2:4].flatten(),y.mean(0), (y.T@y).flatten()])
    op=L.Operator(model,[f]);y=op.values().double();r=torch.zeros_like(y);r[:4]=.02;target=y+r;ms={k:torch.zeros_like(r,dtype=torch.bool) for k in L.ALL};segments=[]
    for k,a,b in [('acq',0,4),('pres',4,8),('moment',8,10),('gram',10,14)]:ms[k][a:b]=True;segments.append((0,k,a,b))
    U,Y,parts,br=build(lambda u:S.kernel(op,u),r,ms,segments,4,1);rows,vs,geo=candidates(U,Y,parts,r,ms,[.002,.01,.03],.001);need(len(rows)==30 and br['matrix_products']<=13,'SHARED_BUDGET');snap=L.Snapshot(op.ps);passed=[]
    import hashlib
    def state():return hashlib.sha256(b''.join(p.detach().cpu().numpy().tobytes() for p in op.ps)).hexdigest()
    h=state()
    for row in rows:
        if row['radius']!=.01:continue
        q=verify(op,r,target,ms,snap,vs[key(row['arm'],row['radius'])],row,lambda:(True,{'fixture':True}),lambda:{'fixture':True},state);need(q['restoration_error']==0 and state()==h,'FIXTURE_RESTORE');need(q['projected_prediction_discrepancy']<.005,'FIXTURE_PREDICTION')
        if q['selected'] is not None:
            step=op.jt(vs[key(row['arm'],row['radius'])].float().to(device));snap.move(step,q['selected']['applied_scale']);need(state()==q['selected']['state_sha256'],'FIXTURE_REPLAY');snap.restore();passed.append(row['arm'])
    need(all(k in passed for k in MODES),'FIXTURE_TRUST_ARMS');emit('SELFTEST',{'device':device,'dense_trust_oracle':True,'active_and_inactive_radius':True,'direct_dominates_radial':True,'rank_deficient_weight_geometry':True,'shared_full_response_budget':True,'all_pole_modes':True,'independent_nonlinear_verification':True,'exact_replay_and_restore':True,'fixture_accepted':passed,'live_qwen':False})

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('audit','selftest','run'));p.add_argument('--device',choices=('cuda','cpu'));p.add_argument('--root',default='../runtime/reports/gamer-v1');p.add_argument('--output');p.add_argument('--batch',type=int,default=2);p.add_argument('--krylov',type=int,default=8);p.add_argument('--probes',type=int,default=2);p.add_argument('--radii',type=float,nargs='+',default=[.00025,.0005,.001]);p.add_argument('--verify-radius',type=float,default=.001);p.add_argument('--damping',type=float,default=.001);p.add_argument('--max-kl',type=float,default=.1);a=p.parse_args();a.device=a.device or ('cpu' if a.command=='selftest' else 'cuda');need(a.batch>=1 and a.krylov>=2 and a.probes>=1 and all(0<x<=.01 for x in a.radii) and len(set(a.radii))==len(a.radii) and a.verify_radius in a.radii and a.damping>0 and 0<a.max_kl<=.1,'CONFIG');need(a.device!='cuda' or torch.cuda.is_available(),'CUDA_REQUIRED')
    if a.command=='selftest':selftest(a.device);return
    need(a.device=='cuda','LIVE_CUDA_REQUIRED');b,c,out,identity=context(a)
    if a.command=='audit':emit('AUDIT',{'ready':True,'identity':identity,'output':str(out),'projected_product_budget':3*a.krylov+a.probes,'independent_product_budget':len(ARMS),'replay_vjp_budget':len(ARMS),'predicted_candidates':len(ARMS)*len(a.radii),'verified_radius':a.verify_radius,'arms':ARMS,'checkpoint_writes':False,'dense_jacobian':False,'confirmation_unused':True});return
    try:live(a,b,c,out,identity)
    except torch.cuda.OutOfMemoryError:emit('BLOCKED',{'reason':'CUDA_OOM','memory':L.memory(a.device),'suggestion':'try --batch 1 with new --output'});raise
if __name__=='__main__':main()
