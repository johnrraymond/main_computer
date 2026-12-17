"""NJAD01B: budget-matched, restricted frozen-weight fidelity frontier.

No full-model scores, no donor-sized artifact writes. The size coordinate is the
exact FP32 array payload of the specified restricted student, not installed size.
"""
from __future__ import annotations
import csv
import math
import time
from pathlib import Path
import numpy as np

TARGETS = (6, 8, 12, 16, 24, 32, 48, 64)
FAMILIES = ('pure_affine', 'affine_residual_fit', 'projected_nonlinear')


def payload_bytes(vocab, rank, widths, family):
    # E, H, head bias. Affine residual is consolidated into A and latent bias.
    n = 2*vocab*rank + vocab
    if family == 'pure_affine': n += rank*rank
    elif family == 'affine_residual_fit': n += rank*rank + rank
    elif family == 'projected_nonlinear': n += sum(3*m*rank+2*m for m in widths)
    else: raise ValueError('UNKNOWN_FAMILY')
    return 4*n


def budget_rank(vocab, hidden, widths, family, budget):
    lo, hi = 0, hidden
    while lo < hi:
        mid = (lo+hi+1)//2
        if payload_bytes(vocab, mid, widths, family) <= budget: lo = mid
        else: hi = mid-1
    return lo


def plan(vocab, hidden, widths, primary_bytes, ratios):
    result=[]
    for family in FAMILIES:
        for ratio in ratios:
            budget=primary_bytes//ratio
            rank=budget_rank(vocab,hidden,widths,family,budget)
            size=payload_bytes(vocab,rank,widths,family) if rank else None
            result.append(dict(family=family,target_ratio=ratio,target_bytes=budget,rank=rank,
                               restricted_payload_bytes=size, budget_utilization=size/budget if size is not None else None,
                               budget_status='NO_FEASIBLE_RANK' if not rank else ('WIDTH_CAPPED' if rank==hidden else 'RANK_SELECTED'),
                               full_model_quality=None,full_model_speedup=None))
    return result


def _rmse(x): return float(np.sqrt(np.mean(np.square(x,dtype=np.float64))))


def _fit_residual(z, target, fused, ridge):
    # Fit only on calibration inputs; fold affine correction into one operator.
    err=target-z@fused
    zm=z.mean(0); em=err.mean(0)
    x=z-zm; y=err-em
    gram=x.T@x
    scale=max(float(np.trace(gram))/len(gram),1e-12)
    gram.flat[::len(gram)+1] += ridge*scale
    delta=np.linalg.solve(gram,x.T@y).astype(np.float32)
    return fused+delta, em-zm@delta


def sweep(reader, gguf, args, out, report, api):
    ts={t.name:t for t in reader.tensors}; emb=ts['token_embd.weight']; head=ts.get('output.weight',emb)
    vocab,hidden=map(int,reversed(emb.shape))
    if tuple(map(int,reversed(head.shape))) != (vocab,hidden): raise ValueError('OUTPUT_HEAD_SHAPE')
    if args.calibration <= hidden or args.calibration+args.holdout>vocab: raise ValueError('FRONTIER_REQUIRES_CALIBRATION_GT_HIDDEN_AND_DISJOINT_HOLDOUT')
    specs=api.expert_specs(ts)
    if args.layers is None: specs=specs[:2]
    else:
        want=set(args.layers); specs=[s for s in specs if s[0] in want]
        if {s[0] for s in specs}!=want: raise ValueError('REQUESTED_LAYERS_UNSUPPORTED')
    if not specs: raise ValueError('NO_SUPPORTED_LAYERS')
    widths=[int(ts[names[0]].shape[1]) for _,_,names in specs]
    primary=report['donor_primary_blob_bytes']
    rows=plan(vocab,hidden,widths,primary,args.target_ratios)
    # One full-width control for each family, irrespective of target budgets.
    for family in FAMILIES:
        rows.append(dict(family=family,target_ratio=None,target_bytes=None,rank=hidden,
                         restricted_payload_bytes=payload_bytes(vocab,hidden,widths,family),budget_utilization=None,
                         budget_status='FULL_WIDTH_CONTROL',full_model_quality=None,full_model_speedup=None))
    report.update(schema='nanojev.ad01b.v1',status='RUNNING_FRONTIER',scope=api.SCOPE,
                  target_ratios=list(args.target_ratios),candidate_budgets=rows,full_model_qualified=False,
                  full_model_intelligence_curve=None,full_model_speedup=None,tokenizer_included=False,
                  storage_basis='exact theoretical FP32 array payload; excludes container and tokenizer; not installed model size',
                  timing_comparable=False,hidden=hidden,vocabulary=vocab,selected_layers=[i for i,_,_ in specs],
                  expert=args.expert,residual_ridge=args.residual_ridge)
    api.save_report(out/'report.json',report)
    rng=np.random.default_rng(args.seed)
    ids=rng.choice(vocab,args.calibration+args.holdout,replace=False)
    samples=np.concatenate([api.rows(emb,gguf,int(i),int(i)+1) for i in ids]); cal=samples[:args.calibration]; test=samples[args.calibration:]
    origin=cal.mean(0); centered=cal-origin
    print('NJAD01B fitting shared calibration basis',flush=True)
    eig,basis=np.linalg.eigh(centered.T@centered)
    basis=basis[:,::-1].copy().astype(np.float32)
    report.update(calibration_token_ids=ids[:args.calibration].tolist(),heldout_token_ids=ids[args.calibration:].tolist(),
                  basis_eigenvalues_descending=eig[::-1].astype(float).tolist())
    # Read selected weights once. Bound their aggregate dequantized footprint.
    layers=[]; ref=origin.copy(); exact_cal=cal.copy(); exact=test.copy(); used=0
    for i,moe,names in specs:
        est=sum(int(np.prod(tuple(map(int,ts[n].shape))[:2]))*4 for n in names)
        used+=est
        if used>args.max_matrix_mib*1024**2: raise ValueError('FRONTIER_AGGREGATE_EXPERT_MEMORY_BUDGET')
        g,u,d=[api.matrix(ts[n],gguf,args.expert if moe else None,args.max_matrix_mib*1024**2) for n in names]
        if g.shape!=u.shape or d.shape!=(hidden,g.shape[0]) or g.shape[1]!=hidden: raise ValueError('GATED_MLP_DIMENSIONS')
        newref=api.nonlinear(ref,g,u,d)
        layers.append((g,u,d,ref,newref));ref=newref
        exact_cal=api.nonlinear(exact_cal,g,u,d);exact=api.nonlinear(exact,g,u,d)
        print(f'NJAD01B reference layer={i}',flush=True)
    rank_families={}
    for row in rows:
        if row['rank']: rank_families.setdefault(row['rank'],set()).add(row['family'])
    predictions={}; metrics={}; timings={}
    for rank in sorted(rank_families):
        print(f'NJAD01B rank={rank} families={sorted(rank_families[rank])}',flush=True)
        begin=time.perf_counter(); U=basis[:,:rank].copy(); z=(test-origin)@U; zcal=centered@U
        proj_rmse=_rmse(test-(origin+z@U.T)); fused=np.eye(rank,dtype=np.float32); seq=z.copy(); hybrid=z.copy()
        for g,u,d,old,new in layers:
            _, A=api.tangent(g,u,d,old,U); fused=fused@A; seq=seq@A
            if 'projected_nonlinear' in rank_families[rank]:
                gr=g@old; ur=u@old; gp=g@U; up=u@U; dp=d.T@U
                s,_=api.silu_and_derivative(hybrid@gp.T+gr); base,_=api.silu_and_derivative(gr)
                hybrid=hybrid+((s*(hybrid@up.T+ur))-base*ur)@dp
        pure=z@fused
        np.testing.assert_allclose(pure,seq,rtol=3e-4,atol=3e-5)
        for family in sorted(rank_families[rank]):
            if family=='pure_affine': pred=pure
            elif family=='projected_nonlinear': pred=hybrid
            else:
                fitted,bias=_fit_residual(zcal,(exact_cal-ref)@U,fused,args.residual_ridge)
                pred=z@fitted+bias
            h=ref+pred@U.T
            if not np.isfinite(h).all(): raise ValueError('NONFINITE_CANDIDATE')
            key=(family,rank);predictions[key]=h
            metrics[key]=dict(heldout_hidden_rmse=_rmse(exact-h),heldout_input_projection_rmse=proj_rmse,
                              fusion_max_abs_error=float(np.max(np.abs(pure-seq))) if family!='projected_nonlinear' else None)
        timings[rank]=time.perf_counter()-begin
        report['completed_rank_builds']=sorted(timings)
        api.save_report(out/'report.json',report)
    # Evaluate full-vocabulary logits against the same exact restricted teacher.
    # Mathematically identical to multiplying by the projected head, but avoids
    # materializing multi-GB embedding/head arrays and does not benchmark inference.
    keys=list(predictions); batch=np.concatenate([predictions[k] for k in keys]); n=len(test)
    best=np.full((len(keys),n),-np.inf); top=np.zeros((len(keys),n),dtype=np.int64)
    gold_best=np.full(n,-np.inf); gold_top=np.zeros(n,dtype=np.int64); sq=np.zeros(len(keys)); denom=0.; count=0
    for start in range(0,vocab,args.chunk):
        stop=min(vocab,start+args.chunk); w=api.rows(head,gguf,start,stop)
        gold=exact@w.T; pred=(batch@w.T).reshape(len(keys),n,stop-start)
        if not np.isfinite(gold).all() or not np.isfinite(pred).all(): raise ValueError('NONFINITE_LOGITS')
        li=gold.argmax(1); val=gold[np.arange(n),li]; improve=val>gold_best; gold_best[improve]=val[improve];gold_top[improve]=start+li[improve]
        li=pred.argmax(2); val=np.take_along_axis(pred,li[:,:,None],axis=2)[:,:,0]; improve=val>best;best[improve]=val[improve];top[improve]=start+li[improve]
        for j in range(len(keys)): sq[j]+=float(np.sum(np.square(gold-pred[j],dtype=np.float64)))
        denom+=float(np.sum(np.square(gold,dtype=np.float64))); count+=gold.size
        if start%(args.chunk*64)==0: print(f'NJAD01B vocabulary {stop}/{vocab}',flush=True)
    for j,key in enumerate(keys):
        metrics[key].update(heldout_restricted_top1_agreement=float(np.mean(top[j]==gold_top)),
                            heldout_restricted_logit_rmse=float(np.sqrt(sq[j]/count)),
                            heldout_restricted_logit_relative_rmse=float(np.sqrt(sq[j]/max(denom,1e-30))))
    for row in rows:
        key=(row['family'],row['rank'])
        if key in metrics:
            row.update(metrics[key]);row['actual_payload_ratio_to_primary_not_equivalent_model']=primary/row['restricted_payload_bytes']
            row['rank_group_build_seconds']=timings[row['rank']]
    report['status']='PASS_RESTRICTED_FRONTIER_MEASURED';report['unique_evaluations']=len(keys)
    report['teacher_full_model_comparison']=False;report['independent_artifacts_exported']=False
    report['candidate_budgets']=rows; report['restricted_pareto_frontier']=pareto(rows)
    write_outputs(out,rows);api.save_report(out/'report.json',report)


def pareto(rows):
    # Maximize top-1 and minimize payload; eliminate duplicate points.
    seen=set(); result=[]; best=-1.
    for r in sorted((r for r in rows if 'heldout_restricted_top1_agreement' in r),key=lambda r:(r['restricted_payload_bytes'],-r['heldout_restricted_top1_agreement'])):
        point=(r['restricted_payload_bytes'],r['heldout_restricted_top1_agreement'])
        if point not in seen and point[1]>best:
            result.append(dict(family=r['family'],rank=r['rank'],restricted_payload_bytes=point[0],heldout_restricted_top1_agreement=point[1]));best=point[1]
        seen.add(point)
    return result


def write_outputs(out,rows):
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with (out/'frontier.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
    valid=[r for r in rows if 'heldout_restricted_top1_agreement' in r]
    if not valid: return
    # Dependency-free SVG; plot actual candidate payload rather than target budget.
    sizes=[r['restricted_payload_bytes']/1e9 for r in valid]; xmin=math.log10(min(sizes));xmax=math.log10(max(sizes));span=max(xmax-xmin,.01)
    colors={'pure_affine':'#2463a5','affine_residual_fit':'#2b8a55','projected_nonlinear':'#b36a26'}
    for field,name,label in [('heldout_restricted_top1_agreement','frontier_agreement.svg','Restricted top-1 agreement (%)'),('heldout_restricted_logit_relative_rmse','frontier_error.svg','Restricted relative logit RMSE (%)')]:
        ymax=max(100.,max(r[field]*100 for r in valid)); svg=['<svg xmlns="http://www.w3.org/2000/svg" width="900" height="490" viewBox="0 0 900 490">','<rect width="900" height="490" fill="white"/>','<g font-family="sans-serif" font-size="13" fill="#222">',f'<text x="450" y="25" text-anchor="middle" font-size="17">NJAD01B — {label}</text>','<text x="450" y="46" text-anchor="middle">Restricted subgraph; NOT full-model intelligence</text>']
        for j in range(5):
            y=390-j*75;v=ymax*j/4;svg.append(f'<path d="M85 {y} H850" stroke="#ddd"/><text x="77" y="{y+4}" text-anchor="end">{v:.1f}</text>')
        for j in range(6):
            x=85+j*153;v=10**(xmin+span*j/5);svg.append(f'<path d="M{x} 90 V390" stroke="#eee"/><text x="{x}" y="408" text-anchor="middle">{v:.2f}</text>')
        svg.append('<text x="465" y="435" text-anchor="middle">Restricted FP32 payload (GB, logarithmic scale)</text>')
        for j,(family,color) in enumerate(colors.items()):
            points=sorted({(r['restricted_payload_bytes']/1e9,r[field]*100) for r in valid if r['family']==family})
            coords=[(85+765*(math.log10(x)-xmin)/span,390-300*y/ymax) for x,y in points]
            svg.append(f'<polyline fill="none" stroke="{color}" stroke-width="2" points="'+ ' '.join(f'{x:.2f},{y:.2f}' for x,y in coords)+'"/>')
            for x,y in coords: svg.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4" fill="{color}"/>')
            svg.append(f'<text x="{85+j*250}" y="465" fill="{color}">{family}</text>')
        svg.append('</g></svg>');(out/name).write_text('\n'.join(svg),encoding='utf-8')
