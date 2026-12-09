"""CPU-only numerical primitives for the G12-0142 diagnostic (no model IO)."""
from __future__ import annotations
import hashlib, json, math, os, time
from pathlib import Path
import numpy as np

ARMS = ('natural','suppressed','amplified','equal','reversed')
PARENTS = ('100','112','118')
IDENTITY = 'ef284e68b06c4305c74cfa8473b4a94becf49d8ebdf2b97df91d0d40410018d9'
REPORT_DIGEST = '6956f5f5c413878e6d0fa0869749c3a99139096fa7b2090a7ed63a7d7f6be32b'
STAGES = dict(zip('ABCDEFGHIJKL', (
    'shared first solve', 'sample coupling', 'surface dimension and curvature',
    'coupling persistence', 'stochastic sampling', 'corrective prediction',
    'wobble control', 'adaptive updater', 'versioned concurrent sampling',
    'question-only numerical head', 'thinking substrate coupling',
    'mathematics versus memory preservation')))

def require(ok, message):
    if not ok: raise ValueError(message)

def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def sha(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for chunk in iter(lambda:f.read(4*1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def read(path): return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def atomic(path, value):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.tmp'); temp.write_text(json.dumps(value,sort_keys=True,indent=2,allow_nan=False),encoding='utf-8'); os.replace(temp,path)

def native(x):
    if isinstance(x,np.ndarray): return x.tolist()
    if isinstance(x,np.generic): return x.item()
    if isinstance(x,dict): return {str(k):native(v) for k,v in x.items()}
    if isinstance(x,(tuple,list)): return [native(v) for v in x]
    return x

def norm(x): return float(np.linalg.norm(x))
def rel(x,y): return norm(x-y)/max(norm(y),1e-30)

def validate_report(r, strict=True):
    require(r.get('identity')==IDENTITY,'0141_IDENTITY_MISMATCH')
    if strict: require(digest(r)==REPORT_DIGEST,'0141_REPORT_DIGEST_MISMATCH')
    require(r.get('status')=='MATCHED_COUNTERFACTUALS_COMPLETE' and r.get('reference_restored') is True and r.get('production_modified') is False and r.get('confirmation_accessed') is False,'0141_INCOMPLETE_OR_UNSAFE')
    require(set(r['parents'])==set(PARENTS),'0141_PARENT_SET')
    for parent,p in r['parents'].items():
        require(set(p['arms'])==set(ARMS),'0141_ARM_SET')
        for arm,a in p['arms'].items():
            require(a['qualified'] and len(a['steps'])==2,'0141_UNQUALIFIED_ARM')
            require(a['parent_state_sha256']==p['parent_receipt']['state_sha256'],'0141_PARENT_STATE_DRIFT')
            require(all(s['guard_pass'] and s['movement_matched'] and s['status']=='MEASURED' and (arm!='natural' or (s['sealed_coordinates_match'] and s['natural_replay_match'])) for s in a['steps']),'0141_GUARD_OR_COORDINATE')
            require(math.isclose(a['steps'][0]['common_after'],a['steps'][1]['common_before'],abs_tol=1e-12),'0141_CONTINUITY')
    return r

def offline(r, root=None):
    validate_report(r)
    rows=[]; moves=[]; margins={}; findings={}; assets={}
    for parent,p in r['parents'].items():
        natural=p['arms']['natural']; ref=natural['steps'][0]['solver']; endpoints=[]
        for arm,a in p['arms'].items():
            s,t=a['steps']; q=a['summary']; scale=t['norm_attempts'][-1]['scale'];
            rows.append(dict(parent=parent,arm=arm,amplitude=q['signed_amplitude'],functional_gain=q['functional_gain'],weight_cosine=q['weight_cosine'],functional_cosine=q['functional_increment_cosine'],first_l2=s['actual_l2'],second_l2=t['actual_l2'],first_gain=s['common_before']-s['common_after'],second_gain=t['common_before']-t['common_after'],second_scale=scale,first_seconds=s['seconds'],second_seconds=t['seconds'],second_prediction_error=t['prediction_error'],first_solver_same=s['solver']==ref,final_kl=q['final_kl'],fit_accuracy=q['final_accuracy'],targeted_change=q['targeted_change'],independent_changes=a['independent_vs_parent']))
            for i,m in enumerate(a['steps'],1):
                moves.append(dict(parent=parent,arm=arm,move=i,actual_before=m['common_before'],actual_after=m['common_after'],predicted_after=m['predicted_common_after'],prediction_error=m['prediction_error'],seconds=m['seconds'],pairs=m['pairs'],rank=m['solver']['rank'],guard=m['guard_pass'],matched=m['movement_matched'],norm=m['actual_l2'],functional_l2=m['functional_delta_l2'],unrestricted_norm=m['solver']['reduced']['trust']['unrestricted_norm']))
            rr={x['id']:x for x in a['independent_rows']}; require(len(rr)==len(a['independent_rows']),'DUPLICATE_INDEPENDENT_ID'); endpoints.append((arm,rr))
        ids=sorted(endpoints[0][1]); require(all(sorted(v)==ids for _,v in endpoints),'INDEPENDENT_ID_DRIFT')
        arr=np.array([[v[i]['margin'] for i in ids] for _,v in endpoints],float)
        # Contrasts relative to the natural endpoint, NOT derivatives, nor independent replicates.
        diff=arr-arr[[i for i,(a,_) in enumerate(endpoints) if a=='natural'][0]]
        matrix=diff.T@diff
        margins[parent]={'ids':ids,'kinds':[endpoints[0][1][i]['kind'] for i in ids],'arms':[x[0] for x in endpoints],'endpoint_margins':arr,'contrast_to_natural':diff,'contrast_gram':matrix,'spectrum':np.linalg.svd(diff,compute_uv=False),'scope':'endpoint contrast geometry; not J J^T; rank limited by four contrasts'}
        findings[parent]={'natural_gain':natural['summary']['functional_gain'],'best_arm':max(p['arms'],key=lambda k:p['arms'][k]['summary']['functional_gain']),'independent_counts':{kind:{metric:sum(x[metric] for x in natural['independent_rows'] if x['kind']==kind) for metric in ('choice_correct','free_correct')} for kind in ('math','preserve')},'independent_denominators':{kind:sum(x['kind']==kind for x in natural['independent_rows']) for kind in ('math','preserve')}}
    if root is not None:
        base=Path(root); manifest=r['assets']
        for name,expected in manifest.items():
            f=(base/name).resolve(); require(base.resolve() in f.parents,'ASSET_PATH_ESCAPE')
            if not f.is_file(): status='MISSING'
            elif f.stat().st_size>64*1024*1024: status='LARGE_HASH_DEFERRED_UNTIL_LOAD'
            else: status='MATCH' if sha(f)==expected else 'HASH_MISMATCH'
            assets[name]={'expected_sha256':expected,'status':status,'bytes':f.stat().st_size if f.is_file() else None}
    # Exploratory leave-one-parent-out threshold; choose thresholds on other parents ONLY.
    lopo=[]
    for parent in PARENTS:
        train=[x for x in rows if x['parent']!=parent]; test=[x for x in rows if x['parent']==parent]
        values=sorted(set(x['second_scale'] for x in train)); thresholds=[0.,*[.5*(a+b) for a,b in zip(values,values[1:])],values[-1]+1]
        threshold=max(thresholds,key=lambda q:(sum((x['second_scale']<=q)==(x['second_gain']>0) for x in train),-q))
        lopo.append({'held_parent':parent,'threshold':threshold,'predictions':[{'arm':x['arm'],'predicted_gain_positive':x['second_scale']<=threshold,'observed_gain_positive':x['second_gain']>0} for x in test]})
    signs=sum((x['actual_after']<x['actual_before'])==(x['predicted_after']<x['actual_before']) for x in moves)
    return native({'source_identity':r['identity'],'canonical_report_sha256':digest(r),'rows':rows,'moves':moves,'parents':findings,'endpoint_contrast_geometry':margins,'asset_inventory':assets,'summary':{'moves':len(moves),'qualified_arms':len(rows),'pairs':sum(x['pairs'] for x in moves),'solver_seconds':sum(x['seconds'] for x in moves),'first_move_seconds':sum(x['first_seconds'] for x in rows),'sign_prediction_correct':signs,'median_reported_prediction_error':float(np.median([x['prediction_error'] for x in moves])),'first_solver_diagnostics_identical':all(x['first_solver_same'] for x in rows),'potential_duplicate_pairs':(len(rows)-len(PARENTS))*5,'independent_changes_empty':all(not any(v['gained'] or v['lost'] for v in x['independent_changes'].values()) for x in rows),'threshold_correct':sum(x['predicted_gain_positive']==x['observed_gain_positive'] for v in lopo for x in v['predictions'])},'lopo_threshold':lopo,'limitations':['Selected historical checkpoints are not independent random replicates.','Second scale is post-solve telemetry, not a pre-solve predictor.','Endpoint margin contrasts cannot recover a Jacobian or its intrinsic rank.','Prediction_error is a reported metric, not assumed percent.']})

def orthogonal(v,Q,tol=1e-10):
    v=np.asarray(v,float).copy()
    for _ in range(2):
        if Q.size: v-=Q@(Q.T@v)
    n=norm(v); return None if n<=tol else v/n

def basis(U,Y,cut=1e-8):
    """Weight-normalized columns J^T U B; A = J J^T U B. All small algebra FP64."""
    U=np.asarray(U,float);Y=np.asarray(Y,float); require(U.ndim==2 and U.shape==Y.shape and U.shape[1]>0,'BAD_BASIS')
    G=U.T@Y; sym=(G+G.T)*.5; e,V=np.linalg.eigh(sym); hi=float(e[-1]);
    require(hi>0 and float(e[0])>=-1e-4*hi and rel(G,G.T)<.02,'NON_PSD_OR_ASYMMETRIC')
    keep=e>hi*cut; B=V[:,keep]/np.sqrt(e[keep]); A=Y@B; W=U@B
    return W,A,{'eigenvalues':e.tolist(),'rank':int(keep.sum()),'columns':U.shape[1],'relative_asymmetry':rel(G,G.T),'response_singular_values':np.linalg.svd(A,compute_uv=False).tolist()}

def trust(A,r,radius):
    require(radius>0 and np.isfinite(A).all() and np.isfinite(r).all(),'BAD_TRUST_INPUT')
    V,s,Wh=np.linalg.svd(A,full_matrices=False); f=V.T@r; h=s*f
    free=np.divide(f,s,out=np.zeros_like(f),where=s>max(s.max(initial=0)*1e-13,1e-30)); z=Wh.T@free
    if norm(z)<=radius: return z
    lo=0.;hi=max(norm(h)/radius,1e-30)
    for _ in range(80):
        mid=(lo+hi)/2; z=Wh.T@(h/np.maximum(s*s+mid,1e-300))
        if norm(z)>radius:lo=mid
        else:hi=mid
    return Wh.T@(h/np.maximum(s*s+hi,1e-300))

def solve(U,Y,r,radius,mask=None):
    W,A,geo=basis(U,Y); z=trust(A if mask is None else A[mask],r if mask is None else r[mask],radius)
    return W@z,A@z,{**geo,'predicted_weight_norm':norm(z),'predicted_residual':norm(r-A@z)}

def nystrom(U,Y):
    _,A,info=basis(U,Y);return A@A.T,info

def secant_response(Y,U,u,delta,ridge=1e-8):
    """Update low-rank response map with a measured secant. No dense coordinate kernel.
    The displacement was formed at the old state; this is a transport heuristic,
    NOT an observation of J_new J_new^T. Re-probe to establish transport fidelity.
    """
    # Solve U c = u, then project the correction into the observed coefficient span.
    c=np.linalg.lstsq(U,u,rcond=1e-10)[0]; residual=delta-Y@c
    out=Y+np.outer(residual,c)/(float(c@c)+ridge*max(float(c@c),1e-30))
    # Enforce projected symmetry/PSD in the original orthonormalized column span.
    Q,R=np.linalg.qr(U,mode='reduced'); require(np.linalg.matrix_rank(R)==len(R),'SECANT_DEPENDENT_BASIS')
    Z=out@np.linalg.inv(R); G=Q.T@Z; e,V=np.linalg.eigh((G+G.T)*.5); G2=(V*np.maximum(e,0.))@V.T
    Z+=Q@(G2-G); return Z@R

def response_features(U,Y,labels):
    """Approximate sample-level projected coupling; each sample label maps coordinates."""
    labels=list(labels); unique=list(dict.fromkeys(labels)); require(len(labels)==U.shape[0],'LAYOUT_SIZE')
    _,A,geo=basis(U,Y); S=np.zeros((len(unique),A.shape[1])); groups=[]
    for i,k in enumerate(unique):
        idx=np.flatnonzero(np.array(labels)==k); groups.append(idx); S[i]=A[idx].sum(0)/math.sqrt(len(idx))
    # This is the projection with uniform normalized within-case directions. Signed cancellations are real;
    # report block Frobenius norms as well to reveal cancellation hiding interactions.
    G=S@S.T; C=np.zeros_like(G)
    blocks=[A[idx].T@A[idx] for idx in groups]
    for i,bi in enumerate(blocks):
        for j,bj in enumerate(blocks):C[i,j]=math.sqrt(max(0.,float(np.sum(bi*bj))))
    den=np.sqrt(np.maximum(np.diag(G),0)); cosine=G/np.maximum(den[:,None]*den[None,:],1e-30)
    return {'sample_ids':unique,'projected_gram':G,'projected_cosine':cosine,'block_frobenius':C,'geometry':geo,'scope':'Nyström approximation from measured columns, not exact unobserved coupling'}

def subset_bakeoff(U,Y,r,labels,seed,radius=.0005):
    """Real derivative columns, offline row-subsampling with disjoint validation rows.
    A shared basis defines reference; this tests stochastic reduced algebra, not saved AD calls."""
    W,A,info=basis(U,Y); groups=list(dict.fromkeys(labels)); labels=np.asarray(labels); rng=np.random.default_rng(seed)
    if len(groups)<4:return {'status':'INSUFFICIENT_GROUPS'}
    order=rng.permutation(len(groups)); validation=[groups[i] for i in order[:max(1,len(groups)//4)]]; pool=[g for g in groups if g not in validation]; test=np.isin(labels,validation); tr=~test
    zfull=trust(A[tr],r[tr],radius); ref=A@zfull; result=[]
    # Selection based only on training groups and basis features. Coupling-aware picks diverse group vectors.
    stats={g:A[labels==g].mean(0) for g in pool}; energy={g:norm(r[labels==g]) for g in pool}
    for n in sorted(set([max(1,len(pool)//4),max(1,len(pool)//2),len(pool)])):
        for rep in range(3):
            random_order=list(rng.permutation(pool)); strat=sorted(pool,key=lambda g:(g.split(':')[0],g)); buckets={k:[g for g in strat if g.split(':')[0]==k] for k in sorted(set(g.split(':')[0] for g in strat))}; strat=[]
            while any(buckets.values()):
                for b in buckets.values():
                    if b:strat.append(b.pop(int(rng.integers(len(b)))))
            diverse=[]; remaining=list(pool)
            while remaining:
                if not diverse:best=max(remaining,key=lambda g:norm(stats[g]))
                else:best=max(remaining,key=lambda g:min(1-abs(float(stats[g]@stats[h]))/max(norm(stats[g])*norm(stats[h]),1e-30) for h in diverse))
                diverse.append(best);remaining.remove(best)
            uncertain=sorted(pool,key=lambda g:energy[g]*max(norm(stats[g]),1e-30),reverse=True)
            for name,ordered in [('random',random_order),('stratified',strat),('coupling_diverse',diverse),('residual_priority',uncertain)]:
                chosen=ordered[:n]; m=np.isin(labels,chosen); z=trust(A[m],r[m],radius); p=A@z
                result.append({'strategy':name,'groups':chosen,'fraction':n/len(pool),'rep':rep,'fit_rows':int(m.sum()),'validation_gain':norm(r[test])-norm((r-p)[test]),'validation_prediction_error_vs_full_training':rel(p[test],ref[test]),'full_prediction_error_vs_full_training':rel(p,ref)})
    return {'status':'MEASURED_REDUCED_ALGEBRA','validation_groups':validation,'full_training_validation_gain':norm(r[test])-norm((r-ref)[test]),'rows':result,'basis':info}

def sketch_bakeoff(U,Y,r,labels,seed,radius=.0005):
    """Choose actual measured probe columns (not imaginary Jacobian data). Hold one
    measured probe out and compare predictions of its full response at equal budgets."""
    n=U.shape[1]
    if n<4:return {'status':'INSUFFICIENT_PROBES'}
    rng=np.random.default_rng(seed);rows=[]
    for held in range(1,n):
        pool=[i for i in range(n) if i!=held]; truth=Y[:,held]; q=U[:,held]
        for k in sorted({1,min(2,len(pool)),len(pool)}):
            for rep in range(3):
                random=list(rng.permutation(pool)); energy=sorted(pool,key=lambda j:abs(float(U[:,j]@r)),reverse=True)
                diverse=[];rem=pool.copy()
                while rem:
                    j=max(rem,key=lambda j:norm(Y[:,j]) if not diverse else min(1-abs(float(Y[:,j]@Y[:,i]))/max(norm(Y[:,j])*norm(Y[:,i]),1e-30) for i in diverse)); diverse.append(j);rem.remove(j)
                for name,order in [('random',random),('residual_aligned',energy),('response_diverse',diverse)]:
                    cols=order[:k]
                    try:
                        _,A,_=basis(U[:,cols],Y[:,cols]); pred=A@(A.T@q)
                        rows.append({'strategy':name,'held_column':held,'budget':k,'rep':rep,'columns':cols,'relative_error':rel(pred,truth)})
                    except ValueError as e:rows.append({'strategy':name,'held_column':held,'budget':k,'rep':rep,'status':str(e)})
    return {'status':'MEASURED_HELD_PROBE_PREDICTION','rows':rows,'scope':'selection among already measured columns; acquisition overhead and leakage into selection must be measured live'}

def streamed_analysis(state, sequence, U,Y):
    """Process worker: immutable versioned columns in, reduced surface receipt out."""
    start=time.perf_counter(); U=np.array(U,float); Y=np.array(Y,float)
    require(U.shape==Y.shape and U.shape[1]==sequence,'UNPUBLISHED_OR_PARTIAL_COLUMN')
    W,A,info=basis(U,Y)
    return {'state':state,'sequence':sequence,'column_sha256':digest([U.tolist(),Y.tolist()]),'geometry':info,'seconds':time.perf_counter()-start}

def ridge_head(train_x,train_y,dev_x,dev_y,test_x,test_y):
    """No test labels used in training or alpha selection; standardized input, dual ridge."""
    x=np.asarray(train_x,float); y=np.asarray(train_y,float); mu=x.mean(0); sd=x.std(0);sd=np.where(sd>1e-8,sd,1.); x=(x-mu)/sd; d=(np.asarray(dev_x)-mu)/sd; t=(np.asarray(test_x)-mu)/sd
    ym=float(y.mean()); centered=y-ym;K=x@x.T/max(x.shape[1],1); cross=lambda z:z@x.T/max(x.shape[1],1)
    choices=[]
    for a in (.001,.01,.1,1.,10.):
        beta=np.linalg.solve(K+a*np.eye(len(x)),centered);p=cross(d)@beta+ym;choices.append((float(np.mean((p-dev_y)**2)),a,beta))
    loss,a,beta=min(choices,key=lambda p:(p[0],p[1]));p=cross(t)@beta+ym; rounded=np.rint(p)
    return {'alpha':a,'dev_rmse':math.sqrt(loss),'test_rmse':float(np.sqrt(np.mean((p-test_y)**2))),'exact_rounded':int(np.sum(rounded==test_y)),'test_count':len(test_y),'predictions':p.tolist(),'rounded':rounded.tolist()}
