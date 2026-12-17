"""NJAD01C: sampled frozen-weight component compression bake-off, research only.

No full Qwen4 runtime is implemented here. All comparisons use the same
frozen quantized donor slices, and sizes are encoded-payload projections.
"""
from __future__ import annotations
import itertools
import json
import time
from pathlib import Path
import numpy as np
from rewrite import ridge, silu_and_derivative, fuse
from high_fidelity import encoded_bytes, roundtrip, write_csv

PREC = ('int4', 'int6', 'int8', 'fp16')
RANKS = (16, 32, 64, 128, 256)
PLE_RANKS = (4, 8, 16, 32, 64, 128)


def relerr(gold, pred):
    g=np.asarray(gold,dtype=np.float64); p=np.asarray(pred,dtype=np.float64)
    if g.shape!=p.shape or not np.isfinite(p).all(): raise ValueError('INVALID_PREDICTION')
    denom=float(np.sum(g*g)); err=float(np.sum((g-p)**2))
    if denom<=1e-30: raise ValueError('UNINFORMATIVE_REFERENCE')
    return float(np.sqrt(err/denom))


def basis(gram):
    _,u=np.linalg.eigh(gram);return u[:,::-1].astype(np.float32).copy()


def oriented(w,i):
    # Gate/up have small output dimension; down has small input dimension.
    return w.T if i<2 else w


def gram_of(w):
    return w.T@w


def compressed(w,u,p):
    return roundtrip(w@u,p),roundtrip(u.T,p)


def factors_for_expert(weights,bases,r,p):
    return [compressed(oriented(w,i),u[:,:r],p) for i,(w,u) in enumerate(zip(weights,bases))]


def factor_expert(x,factors):
    (g,gb),(u,ub),(d,db)=factors
    gate=(x@g)@gb;up=(x@u)@ub
    s,_=silu_and_derivative(gate)
    return ((s*up)@db.T)@d.T


def expert_output(x,weights):
    g,u,d=weights;s,_=silu_and_derivative(x@g.T)
    return (s*(x@u.T))@d.T


def tangent_factors(weights,ref):
    g,u,d=weights;gv=g@ref;uv=u@ref;s,ds=silu_and_derivative(gv)
    left=g.T*(ds*uv)+u.T*s;right=d.T
    b=expert_output(ref[None,:],weights)[0]-(ref@left)@right
    return left,right,b


def compact_svd(l,r):
    # Exact factor SVD without materializing a hidden x hidden matrix.
    ql,rl=np.linalg.qr(l,mode='reduced');qr,rr=np.linalg.qr(r.T,mode='reduced')
    u,s,v=np.linalg.svd(rl@rr.T,full_matrices=False);root=np.sqrt(s)
    return (ql@u)*root,root[:,None]*(v@qr.T)


def residual_fit(x,y,lam):
    # NJHE10I ridge, applied to vector residuals rather than gameplay scores.
    scale=np.maximum(x.std(0),1e-6);w,b=ridge(x/scale,y,lam)
    return (w/scale[:,None]).astype(np.float32),b.astype(np.float32)


def affine_eval(x,l,r,b): return (x@l)@r+b


def precision_candidates(h,m,ranks):
    yield ('native',None,None)
    yield ('identity',None,None)
    yield ('frozen_affine',None,'fp32')
    yield ('calibrated_affine',None,'fp32')
    for p in PREC:
        yield ('requantized_native',None,p)
        yield ('frozen_affine',None,p)
        yield ('calibrated_affine',None,p)
        for r in sorted({min(m,k) for k in ranks}):
            yield ('independent_spectral',r,p)
            yield ('shared_spectral',r,p)
            yield ('factorized_affine',r,p)
            yield ('factorized_affine_residual',r,p)


def expert_candidate(weights,shared,cal,test,configs,lam):
    gold=expert_output(test,weights); calgold=expert_output(cal,weights)
    g,u,d=weights;ref=cal.mean(0);l,r,b=tangent_factors(weights,ref)
    sl,sr=compact_svd(l,r);ind=[basis(gram_of(oriented(w,i))) for i,w in enumerate(weights)]
    delta=l@r;correction,shift=residual_fit(cal,calgold-affine_eval(cal,l,r,b),lam)
    # Fit residual for each factorized precision/rank on calibration only.
    # A compact residual learned in the same output basis, not a new full matrix.
    for family,k,p in configs:
        begin=time.perf_counter()
        if family=='native':
            run=lambda x:expert_output(x,weights)
        elif family=='identity':run=lambda x:np.zeros((len(x),x.shape[1]),dtype=np.float32)
        elif family=='requantized_native':
            wq=[roundtrip(w,p) for w in weights];run=lambda x:expert_output(x,wq)
        elif family=='frozen_affine':
            a,z=roundtrip(l,p),roundtrip(r,p);run=lambda x:affine_eval(x,a,z,b)
        elif family=='calibrated_affine':
            mat=roundtrip(delta+correction,p);offset=b+shift;run=lambda x:x@mat+offset
        elif family in ('independent_spectral','shared_spectral'):
            fs=factors_for_expert(weights,ind if family=='independent_spectral' else shared,k,p);run=lambda x:factor_expert(x,fs)
        else:
            a=roundtrip(sl[:,:k],p);z=roundtrip(sr[:k],p);offset=b
            if family=='factorized_affine_residual':
                # A calibration-only repair in the retained output space.
                target=calgold-affine_eval(cal,a,z,b)
                coeff=(np.linalg.solve((z@z.T).astype(np.float64)+1e-8*np.eye(len(z)),(target@z.T).T)).T.astype(np.float32)
                cw,cb=residual_fit(cal,coeff,lam);a=roundtrip(a+cw,p);offset=b+cb@z
            run=lambda x:affine_eval(x,a,z,offset)
        build=time.perf_counter()-begin
        pred=run(test) # warmup and correctness on identical held-out input
        times=[]
        for _ in range(3):
            t=time.perf_counter();run(test);times.append(time.perf_counter()-t)
        yield dict(family=family,rank=k,precision=p,relative_rmse=relerr(gold,pred),
                   candidate_prepare_seconds=build,decoded_fp32_batch_median_seconds=float(np.median(times)),heldout_rows=len(test))


def expert_cost(shapes,count,family,k,p,native_bytes):
    # Shapes are logical dequantized gate/up/down matrices. Shared basis paid once per layer.
    h=shapes[0][1];m=shapes[0][0]
    if family=='native': return native_bytes
    if family=='identity': return 0
    if family=='requantized_native': return count*sum(encoded_bytes(s,p) for s in shapes)
    if family=='calibrated_affine': return count*(encoded_bytes((h,h),p)+4*h)
    if family=='frozen_affine': k=m
    if family in ('frozen_affine','factorized_affine','factorized_affine_residual'):
        return count*(encoded_bytes((h,k),p)+encoded_bytes((k,h),p)+4*h)
    if family not in ('independent_spectral','shared_spectral'):raise ValueError('UNKNOWN_FAMILY')
    return 3*(count*encoded_bytes((h,k),p)+(1 if family=='shared_spectral' else count)*encoded_bytes((k,m),p))


def compact_bytes(n,d,p,group=16):
    if p=='fp16':return n*d*2
    bits=int(p[3:]);return n*((d+group-1)//group)*(group*bits//8+4)


def compact_quant(x,p,group=16):
    if p=='fp16':return roundtrip(x,p)
    n,d=x.shape;pad=(d+group-1)//group*group;g=np.pad(x,((0,0),(0,pad-d))).reshape(n,-1,group)
    limit=(1<<(int(p[3:])-1))-1;scale=np.max(np.abs(g),axis=2,keepdims=True)/limit;scale=np.where(scale==0,1,scale)
    return (np.clip(np.rint(g/scale),-limit,limit)*scale).reshape(n,pad)[:,:d].astype(np.float32)


def sparse_repair(gold,pred,k):
    # Encoding-time residual of the original stored row, not evaluation-label training.
    err=gold-pred;k=min(k,err.shape[1]);idx=np.argpartition(np.abs(err),-k,axis=1)[:,-k:]
    rr=np.arange(len(err))[:,None];out=pred.copy();out[rr,idx]+=err[rr,idx].astype(np.float16).astype(np.float32)
    return out


def ple_candidates(cal,test,total_rows,native_bytes,ranks):
    d=cal.shape[1];u=basis(gram_of(cal));n=total_rows
    yield dict(family='native',rank=None,precision='native',residual_entries=0,relative_rmse=0.,projected_bytes=native_bytes,control_only=True)
    for p in PREC:
        pred=compact_quant(test,p)
        yield dict(family='requantized',rank=d,precision=p,residual_entries=0,relative_rmse=relerr(test,pred),projected_bytes=compact_bytes(n,d,p),control_only=False)
        for k in sorted({min(d,r) for r in ranks}):
            v=u[:,:k];vq=roundtrip(v.T,p);coeff=compact_quant(test@v,p);pred=coeff@vq
            payload=compact_bytes(n,k,p)+encoded_bytes((k,d),p)
            for residual in (0,4,8):
                corrected=sparse_repair(test,pred,residual) if residual else pred
                # uint16 index + fp16 residual per row, including all source rows.
                yield dict(family='spectral_residual' if residual else 'spectral',rank=k,precision=p,residual_entries=residual,
                           relative_rmse=relerr(test,corrected),projected_bytes=payload+n*min(residual,d)*4,control_only=False)


def sample_rows(t,gguf,ids,api):
    return np.concatenate([api.rows(t,gguf,int(i),int(i)+1) for i in ids])


def contextual_inputs(args,report,h,layer,e,proxy_cal,proxy_test,api):
    if not args.activation_dir:return proxy_cal,proxy_test
    # User-supplied capture contract: per routed expert, pre-MLP input rows.
    # Provenance is explicitly external, never inferred from the NPZ contents.
    f=Path(args.activation_dir)/f'layer_{layer}_expert_{e}.npz'
    with np.load(f,allow_pickle=False) as z:
        cal=np.asarray(z['calibration'],dtype=np.float32);test=np.asarray(z['holdout'],dtype=np.float32)
    if any(x.ndim!=2 or x.shape[1]!=h or len(x)<2 or not np.isfinite(x).all() for x in (cal,test)):raise ValueError('ACTIVATION_SHAPE: '+str(f))
    if set(map(bytes,cal)).intersection(map(bytes,test)):raise ValueError('ACTIVATION_SPLIT_OVERLAP: '+str(f))
    report.setdefault('activation_inputs',[]).append(dict(path=str(f),sha256=api.file_sha256(f),calibration=len(cal),holdout=len(test)))
    return cal,test


def fusion_probe(weights,cal,test,lam):
    # Artificial fixed-expert chain: not the donor's real routed backbone.
    ycal=cal;gold=test;A=np.eye(cal.shape[1],dtype=np.float32);b=np.zeros(cal.shape[1],dtype=np.float32);ops=[]
    for w in weights:
        l,r,off=tangent_factors(w,ycal.mean(0));M=np.eye(len(b),dtype=np.float32)+l@r
        ycal=ycal+expert_output(ycal,w);gold=gold+expert_output(gold,w)
        b=b@M+off;A=A@M;ops.append((np.zeros((1,1)),M,np.zeros_like(M),off))
    tail=np.ones((1,len(b)),dtype=np.float32)/len(b);adj,intercept=fuse(ops,tail,0.)
    pred=test@A+b;np.testing.assert_allclose(pred@tail.T,test@adj.T+intercept,rtol=2e-4,atol=2e-5)
    # Fit on accumulated chain errors, then consolidate into the same affine map.
    corr,shift=residual_fit(cal,ycal-(cal@A+b),lam);D=A-np.eye(len(b),dtype=np.float32)
    # Score only expert-induced delta, never the identity-dominated full state.
    return [dict(family='progressive_fusion',precision=p,relative_rmse=relerr(gold-test,test@roundtrip(D,p)+b),payload_bytes=encoded_bytes(D.shape,p)+4*len(b)) for p in PREC]+[dict(family='progressive_rollout_residual',precision=p,relative_rmse=relerr(gold-test,test@roundtrip(D+corr,p)+b+shift),payload_bytes=encoded_bytes(D.shape,p)+4*len(b)) for p in PREC]


def summarize_experts(records,layouts,primary,threshold):
    groups={}
    for row in records:groups.setdefault((row['family'],row['rank'],row['precision']),[]).append(row)
    result=[]
    for (family,k,p),rs in groups.items():
        # Cost extrapolates the same representation to every inventoried triplet.
        # No sampling extrapolation of quality is treated as measured.
        cost=sum(expert_cost(s,n,family,k,p,b) for s,n,b in layouts)
        worst=max(r['relative_rmse'] for r in rs);mean=float(np.mean([r['relative_rmse'] for r in rs]))
        result.append(dict(family=family,rank=k,precision=p,projected_bytes=cost,relative_rmse=worst,mean_relative_rmse=mean,
                           sampled_experts=len(rs),median_decoded_fp32_batch_seconds=float(np.median([r['decoded_fp32_batch_median_seconds'] for r in rs])),control_only=family in ('native','identity'),sample_fidelity_gate=worst<=1-threshold+1e-12))
    return result


def budget_plan(experts,ple,untouched,aux,targets,threshold):
    combos=[]
    for a,b in itertools.product(experts,ple):
        if a['family']=='identity':continue
        # Native controls allowed as a component in a mixed candidate.
        size=untouched+aux+a['projected_bytes']+b['projected_bytes'];err=max(a['relative_rmse'],b['relative_rmse'])
        combos.append(dict(expert_family=a['family'],expert_rank=a['rank'],expert_precision=a['precision'],ple_family=b['family'],ple_rank=b['rank'],ple_precision=b['precision'],ple_residual_entries=b['residual_entries'],projected_total_bytes=size,worst_sample_relative_rmse=err,component_proxy_gate=err<=1-threshold+1e-12,full_model_intelligence=None,full_model_speedup=None))
    out=[]
    for gb in targets:
        fits=[r for r in combos if r['projected_total_bytes']<=gb*1e9];best=min(fits,key=lambda r:(r['worst_sample_relative_rmse'],r['projected_total_bytes']),default=None)
        qualified=[r for r in fits if r['component_proxy_gate']]
        out.append(dict(target_gb=gb,fit_count=len(fits),proxy_gate_count=len(qualified),best_candidate=best,full_model_status='UNMEASURED'))
    return out,combos


def plots(out,experts,ple,targets,combos,threshold):
    # Actual sampled local errors vs projected component payload; not intelligence.
    for name,rs in [('experts',experts),('ple',ple)]:
        rs=[r for r in rs if r['family']!='identity'];xmax=max(r['projected_bytes'] for r in rs)/1e9;ymax=max(1.,max(r['relative_rmse'] for r in rs));s=['<svg xmlns="http://www.w3.org/2000/svg" width="900" height="470">','<rect width="900" height="470" fill="white"/>','<g font-family="sans-serif" font-size="12" fill="#222">',f'<text x="450" y="24" text-anchor="middle" font-size="18">NJAD01C — {name}: sampled relative reconstruction error</text>','<text x="450" y="44" text-anchor="middle">Projected component payload; NOT full-model intelligence</text>']
        for i in range(6):
            x=80+i*150;y=390-i*62;s.append(f'<path d="M{x} 80 V390 M80 {y} H830" stroke="#ddd"/><text x="{x}" y="410" text-anchor="middle">{xmax*i/5:.1f}</text><text x="72" y="{y+4}" text-anchor="end">{ymax*i/5:.2f}</text>')
        for r in rs:
            x=80+750*r['projected_bytes']/1e9/xmax;y=390-310*r['relative_rmse']/ymax;s.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4" fill="#356da0"><title>{r["family"]} {r["rank"]} {r["precision"]}: {r["relative_rmse"]:.5f}</title></circle>')
        s.append('<text x="450" y="440" text-anchor="middle">Projected component payload (decimal GB)</text></g></svg>');(out/f'{name}_frontier.svg').write_text('\n'.join(s),encoding='utf-8')


def combined_frontier(out,combos,targets,threshold):
    # Extrapolated storage, measured local errors; no synthetic intelligence scores.
    eligible=sorted(combos,key=lambda r:(r['projected_total_bytes'],r['worst_sample_relative_rmse']))
    best=float('inf');front=[]
    for r in eligible:
        if r['worst_sample_relative_rmse']<best:
            best=r['worst_sample_relative_rmse'];front.append(r)
    write_csv(out/'budget_pareto.csv',front)
    xmin=min(targets);xmax=max(targets);ymax=max(1.,max((r['worst_sample_relative_rmse'] for r in combos if xmin<=r['projected_total_bytes']/1e9<=xmax),default=1.))
    s=['<svg xmlns="http://www.w3.org/2000/svg" width="900" height="490">','<rect width="900" height="490" fill="white"/>','<g font-family="sans-serif" font-size="12" fill="#222">','<text x="450" y="25" text-anchor="middle" font-size="18">NJAD01C — combined budget frontier</text>','<text x="450" y="46" text-anchor="middle">Worst sampled component relative RMSE; NOT full-model intelligence</text>']
    span=max(xmax-xmin,1e-6)
    for t in sorted(targets):
        x=80+750*(t-xmin)/span;s.append(f'<path d="M{x} 75 V390" stroke="#ddd"/><text x="{x}" y="409" text-anchor="middle">{t:g}</text>')
    for i in range(6):
        y=390-i*62;s.append(f'<path d="M80 {y} H830" stroke="#ddd"/><text x="72" y="{y+4}" text-anchor="end">{ymax*i/5:.2f}</text>')
    y=390-310*(1-threshold)/ymax;s.append(f'<path d="M80 {y} H830" stroke="#ac342c" stroke-dasharray="5 4"/><text x="825" y="{y-5}" fill="#ac342c" text-anchor="end">{(1-threshold)*100:g}% relative error gate</text>')
    for r in front:
        size=r['projected_total_bytes']/1e9
        if xmin<=size<=xmax:
            x=80+750*(size-xmin)/span;y=390-310*r['worst_sample_relative_rmse']/ymax;s.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4" fill="#356da0"><title>{r["expert_family"]} + {r["ple_family"]}: {size:.3f} GB, {r["worst_sample_relative_rmse"]:.5f}</title></circle>')
    s.append('<text x="450" y="440" text-anchor="middle">Projected total stored weight payload (GB), including retained auxiliary blobs</text><text x="450" y="460" text-anchor="middle">Pareto points only; no independent model export</text></g></svg>');(out/'budget_frontier.svg').write_text('\n'.join(s),encoding='utf-8')
    return front


def sweep(reader,gguf,args,out,report,api):
    ts={t.name:t for t in reader.tensors};emb=ts['token_embd.weight'];v,h=map(int,reversed(emb.shape));ple=ts['per_layer_token_embd.weight'];n,d=map(int,reversed(ple.shape))
    specs=[(i,names) for i,moe,names in api.expert_specs(ts) if moe];layout=[]
    for i,names in specs:
        shapes=[tuple(map(int,reversed(ts[name].shape))) for name in names];counts={s[0] for s in shapes}
        if len(counts)!=1:raise ValueError('EXPERT_COUNT_MISMATCH')
        count=counts.pop();mat=[s[1:] for s in shapes];m=mat[0][0]
        if mat!=[(m,h),(m,h),(h,m)]:raise ValueError('UNSUPPORTED_EXPERT_LAYOUT')
        layout.append((mat,count,sum(int(ts[name].n_bytes) for name in names)))
    if not specs:raise ValueError('NO_ROUTED_EXPERTS')
    # Candidate cost formulas require common widths across layers.
    if any(l[0]!=layout[0][0] for l in layout):raise ValueError('HETEROGENEOUS_EXPERT_LAYOUT')
    layers=set(args.layers) if args.layers is not None else {specs[j][0] for j in (0,min(1,len(specs)-1),len(specs)//2,len(specs)-1)}
    if not layers or not layers.issubset({i for i,_ in specs}):raise ValueError('UNKNOWN_LAYER')
    primary=report['donor_primary_blob_bytes'];aux=report['donor_total_blob_bytes']-primary;expert_bytes=sum(l[2] for l in layout);ple_bytes=int(ple.n_bytes);untouched=primary-expert_bytes-ple_bytes
    if untouched<0 or aux<0:raise ValueError('INVALID_STORAGE_ACCOUNTING')
    rng=np.random.default_rng(args.seed)
    if args.calibration+args.holdout>v or args.ple_samples*2>n:raise ValueError('SAMPLE_BUDGET')
    ids=rng.choice(v,args.calibration+args.holdout,replace=False);x=sample_rows(emb,gguf,ids,api)
    # Non-contextual RMS-normalized token embeddings: stress test on expert output, not logits.
    x=x/np.maximum(np.sqrt(np.mean(x*x,axis=1,keepdims=True)),1e-6);cal=x[:args.calibration];test=x[args.calibration:]
    report.update(schema='nanojev.ad01c.v1',status='RUNNING_BAKEOFF',scope='sampled individual routed expert gated MLP deltas and sampled per-layer embedding rows; fixed artificial chain diagnostic; not full-model inference',
        input_population='external contextual captures (provenance not independently verified)' if args.activation_dir else 'non-contextual RMS-normalized frozen token embeddings; proxy only',
        calibration_token_ids=ids[:args.calibration].tolist(),heldout_token_ids=ids[args.calibration:].tolist(),selected_layers=sorted(layers),expert_total_bytes=expert_bytes,ple_total_bytes=ple_bytes,untouched_primary_bytes=untouched,retained_auxiliary_blob_bytes=aux,
        full_model_intelligence=None,full_model_quality=None,full_model_speedup=None,full_model_qualified=False,independent_artifacts_exported=False,threshold=args.fidelity_threshold,seed=args.seed,component_gate_definition='worst sampled expert delta relative RMSE and sampled PLE row relative RMSE <= 1-threshold; not intelligence',
        projected_storage_definition='all inventoried routed expert triplets and PLE rows at proposed encoded payload sizes; untouched primary and all auxiliary blobs retained; excludes new file/runtime overhead',methods_reused=['NJHE10I SiLU derivative and ridge, exact adjoint fusion','NJHE11C residual reconstruction principle','NJHE12A calibration-only residual consolidation principle (no gameplay training)','NJAD01B2 quantized coefficient simulation'],expert_records=[],sampled_expert_ids={})
    api.save_report(out/'report.json',report)
    print('NJAD01C per-layer embedding sample',flush=True)
    pi=rng.choice(n,args.ple_samples*2,replace=False);px=sample_rows(ple,gguf,pi,api);prs=list(ple_candidates(px[:args.ple_samples],px[args.ple_samples:],n,ple_bytes,PLE_RANKS));report['ple_calibration_rows']=pi[:args.ple_samples].tolist();report['ple_holdout_rows']=pi[args.ple_samples:].tolist();report['ple_candidates']=prs;api.save_report(out/'report.json',report)
    records=[];chain=[]
    for (layer,names),(shapes,count,_) in zip(specs,layout):
        if layer not in layers:continue
        if args.basis_experts+args.test_experts>count:raise ValueError('EXPERT_SAMPLE_BUDGET')
        sample=rng.choice(count,args.basis_experts+args.test_experts,replace=False);report['sampled_expert_ids'][str(layer)]=dict(basis=sample[:args.basis_experts].tolist(),evaluation=sample[args.basis_experts:].tolist())
    api.save_report(out/'report.json',report)
    for (layer,names),(shapes,count,_) in zip(specs,layout):
        if layer not in layers:continue
        fit=report['sampled_expert_ids'][str(layer)]['basis'];hold=report['sampled_expert_ids'][str(layer)]['evaluation']
        m=shapes[0][0];grams=[np.zeros((m,m),dtype=np.float32) for _ in names];max_bytes=args.max_matrix_mib*1024**2
        if sum(np.prod(s)*4 for s in shapes)>max_bytes:raise ValueError('EXPERT_TRIPLET_MEMORY_BUDGET')
        def load(e):return [api.matrix(ts[name],gguf,int(e),max_bytes) for name in names]
        print(f'NJAD01C layer={layer} fitting shared bases',flush=True)
        for e in fit:
            for j,w in enumerate(load(e)):grams[j]+=gram_of(oriented(w,j))
        shared=[basis(g) for g in grams];configs=list(precision_candidates(h,m,args.bake_ranks))
        for e in hold:
            print(f'NJAD01C layer={layer} expert={e} candidates={len(configs)}',flush=True);weights=load(e)
            xc,xt=contextual_inputs(args,report,h,layer,int(e),cal,test,api)
            for r in expert_candidate(weights,shared,xc,xt,configs,args.residual_ridge):records.append(dict(layer=layer,expert=int(e),**r))
            if len(chain)<2 and (not chain or chain[-1][0]!=layer):chain.append((layer,weights))
            report['expert_records']=records;api.save_report(out/'report.json',report)
    er=summarize_experts(records,layout,primary,args.fidelity_threshold)
    fp=fusion_probe([w for _,w in chain],cal,test,args.residual_ridge) if len(chain)==2 else []
    plan,combos=budget_plan(er,prs,untouched,aux,args.target_gb,args.fidelity_threshold)
    report.update(status='PASS_SAMPLED_COMPONENT_BAKEOFF_MEASURED',expert_candidates=er,progressive_fusion_diagnostic=fp,progressive_fusion_layers=[i for i,_ in chain],target_budgets=plan,combination_count=len(combos),full_model_intelligence_curve=None,timing_scope='warmed median of three decoded FP32 expert batch computations; excludes packing, dequantization, routing and rest of backbone; not inference speedup')
    write_csv(out/'expert_samples.csv',records);write_csv(out/'expert_frontier.csv',er);write_csv(out/'ple_frontier.csv',prs);write_csv(out/'budget_combinations.csv',combos)
    write_csv(out/'target_budgets.csv',[{**{k:v for k,v in r.items() if k!='best_candidate'},**(r['best_candidate'] or {})} for r in plan]);
    if fp:write_csv(out/'fusion_diagnostic.csv',fp)
    plots(out,er,prs,args.target_gb,combos,args.fidelity_threshold);report['projected_budget_pareto']=combined_frontier(out,combos,args.target_gb,args.fidelity_threshold);api.save_report(out/'report.json',report)
