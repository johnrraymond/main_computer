"""NJAD01B2: full-width, precision-preserving restricted affine experiment.

The donor's quantized tables can be retained unchanged. Requantized arrays are
simulated by encode/decode; byte counts include group scales and bit padding,
not file headers. No full-model candidate or speedup is implied.
"""
from __future__ import annotations
import csv
import math
import time
from pathlib import Path
import numpy as np
from frontier import _fit_residual, _rmse

TARGET_GB = (7, 6.5, 6, 5.5, 5, 4.5, 4)
PRECISIONS = ('fp32','fp16','int8','int6','int4')
GROUP = 64


def encoded_bytes(shape, precision):
    rows, cols = map(int, shape)
    if precision == 'fp32': return rows*cols*4
    if precision == 'fp16': return rows*cols*2
    bits = int(precision[3:])
    # Each row's groups contain padded codes plus one FP32 scale per group.
    return rows*((cols+GROUP-1)//GROUP)*(GROUP*bits//8+4)


def roundtrip(x, precision):
    x = np.asarray(x,dtype=np.float32)
    if x.ndim != 2: raise ValueError('EXPECTED_MATRIX')
    if precision in ('native','fp32'): return x
    if precision == 'fp16':
        y = x.astype(np.float16).astype(np.float32)
        if not np.isfinite(y).all(): raise ValueError('FP16_OVERFLOW')
        return y
    if precision not in PRECISIONS: raise ValueError('UNKNOWN_PRECISION')
    qmax = (1 << (int(precision[3:])-1))-1
    n,m=x.shape; padded=((m+GROUP-1)//GROUP)*GROUP
    g=np.pad(x,((0,0),(0,padded-m))).reshape(n,-1,GROUP)
    scale=np.max(np.abs(g),axis=-1,keepdims=True)/qmax
    scale=np.where(scale==0,1.,scale).astype(np.float32)
    q=np.clip(np.rint(g/scale),-qmax,qmax).astype(np.int8)
    return (q.astype(np.float32)*scale).reshape(n,padded)[:,:m].copy()


def affine(z, delta, bias):
    return z + z@delta + bias


def factorize(delta):
    u,s,v=np.linalg.svd(delta,full_matrices=False)
    # Store balanced factors; keep the identity exact rather than quantizing it.
    root=np.sqrt(s)
    return u*root,root[:,None]*v


def selected_specs(ts,args,api):
    specs=api.expert_specs(ts)
    if args.layers is None: specs=specs[:2]
    else:
        want=set(args.layers); specs=[s for s in specs if s[0] in want]
        if {s[0] for s in specs}!=want: raise ValueError('REQUESTED_LAYERS_UNSUPPORTED')
    if not specs: raise ValueError('NO_SUPPORTED_LAYERS')
    return specs


def scope_accounting(ts,emb,head,specs):
    names={emb.name,head.name}; tables=sum(int(ts[n].n_bytes) for n in names)
    selected=0
    for _,moe,triplet in specs:
        for n in triplet:
            t=ts[n]; count=int(t.shape[-1]) if moe else 1
            if int(t.n_bytes)%count: raise ValueError('EXPERT_BYTE_ALIGNMENT')
            selected+=int(t.n_bytes)//count
    return tables,selected


def storage_inventory(ts):
    groups={}
    for name,t in ts.items():
        if name=='per_layer_token_embd.weight': key='per_layer_token_embedding'
        elif name in ('token_embd.weight','output.weight'): key='token_embedding_and_output'
        elif '_exps.weight' in name: key='routed_expert_weights'
        elif '_shexp.weight' in name or '.ffn_gate_inp.weight' in name: key='shared_experts_and_router'
        elif '.hc_' in name or name.startswith('output_hc_'): key='hyperconnections'
        elif '.attn_' in name or '.ssm_' in name or '.indexer.' in name: key='attention_and_state_space'
        elif '.ple_' in name: key='per_layer_embedding_transforms'
        else: key='other'
        g=groups.setdefault(key,{'tensor_count':0,'bytes':0});g['tensor_count']+=1;g['bytes']+=int(t.n_bytes)
    return groups


def wilson_lower(matches,n):
    # Two-sided 95% Wilson interval lower endpoint, descriptive only: this
    # token sample is not a representative population of model workloads.
    p=matches/n;z=1.959963984540054;d=1+z*z/n
    return max(0.,(p+z*z/(2*n)-z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/d)


def budgets(primary,scope_bytes,rows,targets=TARGET_GB):
    # Replacing only the tested slice cannot compress the rest of the donor.
    # This is an accounting thought experiment, not an executable hybrid.
    untouched=primary-scope_bytes
    if untouched<0: raise ValueError('INVALID_SCOPE_BYTES')
    result=[]
    for gb in targets:
        target=int(gb*1e9)
        eligible=[r for r in rows if r['restricted_payload_bytes']<=target and r['restricted_fidelity_gate'] and not r['control_only'] and r['improves_identity_hidden_rmse']]
        best=min(eligible,key=lambda r:r['restricted_payload_bytes'],default=None)
        remaining=target-best['restricted_payload_bytes'] if best else None
        result.append(dict(target_gb=gb,target_bytes=target,target_ratio_to_primary=primary/target,
            best_restricted_candidate=best['candidate'] if best else None,
            best_restricted_payload_bytes=best['restricted_payload_bytes'] if best else None,
            untouched_primary_bytes=untouched,remaining_budget_for_untested_components=remaining,
            required_reduction_of_untested_components=(untouched/remaining if remaining and remaining>0 else None),
            full_model_quality=None,full_model_speedup=None,full_model_budget_status='UNMEASURED_FULL_MODEL'))
    return result


def sweep(reader,gguf,args,out,report,api):
    ts={t.name:t for t in reader.tensors};emb=ts['token_embd.weight'];head=ts.get('output.weight',emb)
    vocab,h=map(int,reversed(emb.shape))
    if tuple(map(int,reversed(head.shape)))!=(vocab,h): raise ValueError('OUTPUT_HEAD_SHAPE')
    if args.calibration<=h or args.calibration+args.holdout>vocab: raise ValueError('REQUIRES_DISJOINT_CALIBRATION_GT_HIDDEN')
    specs=selected_specs(ts,args,api); tables,expert_bytes=scope_accounting(ts,emb,head,specs); scope=tables+expert_bytes
    primary=report['donor_primary_blob_bytes']; threshold=args.fidelity_threshold
    report.update(schema='nanojev.ad01b2.v1',status='RUNNING_HIGH_FIDELITY',scope=api.SCOPE,
        hidden=h,vocabulary=vocab,selected_layers=[i for i,_,_ in specs],expert=args.expert,
        full_model_qualified=False,full_model_quality=None,full_model_speedup=None,
        teacher_full_model_comparison=False,independent_artifacts_exported=False,
        target_gb=list(args.target_gb),fidelity_threshold=threshold,tokenizer_included=False,
        precision_storage_basis='encoded array payload estimate including padded integer groups and FP32 scales; native tables use actual donor tensor bytes; no file/runtime overhead',
        equivalent_restricted_donor_bytes=scope,native_table_bytes=tables,selected_expert_bytes=expert_bytes,
        primary_bytes_outside_restricted_scope=primary-scope,primary_tensor_storage_inventory=storage_inventory(ts),holdout_population='uniform disjoint vocabulary token embeddings; not contextual activations or engineering tasks',
        timing_comparable=False)
    rng=np.random.default_rng(args.seed);ids=rng.choice(vocab,args.calibration+args.holdout,replace=False)
    samples=np.concatenate([api.rows(emb,gguf,int(i),int(i)+1) for i in ids]);cal=samples[:args.calibration];test=samples[args.calibration:]
    report.update(calibration_token_ids=ids[:args.calibration].tolist(),heldout_token_ids=ids[args.calibration:].tolist())
    api.save_report(out/'report.json',report)
    origin=cal.mean(0);ref=origin.copy();exact=test.copy();exact_cal=cal.copy();I=np.eye(h,dtype=np.float32);A=I.copy();seq=test-origin;used=0
    for i,moe,names in specs:
        used+=sum(int(np.prod(tuple(map(int,ts[n].shape))[:2]))*4 for n in names)
        if used>args.max_matrix_mib*1024**2: raise ValueError('AGGREGATE_EXPERT_MEMORY_BUDGET')
        g,u,d=[api.matrix(ts[n],gguf,args.expert if moe else None,args.max_matrix_mib*1024**2) for n in names]
        ref,M=api.tangent(g,u,d,ref,I);A=A@M;seq=seq@M
        exact=api.nonlinear(exact,g,u,d);exact_cal=api.nonlinear(exact_cal,g,u,d)
        print(f'NJAD01B2 reference layer={i}',flush=True)
    fused_error=float(np.max(np.abs((test-origin)@A-seq)))
    np.testing.assert_allclose((test-origin)@A,seq,atol=3e-5,rtol=3e-4)
    # In original coordinates: y = x + x@(A-I) + b. No PCA truncation.
    delta=A-I; bias=ref-origin@A
    fitted,shift=_fit_residual(cal-origin,exact_cal-ref,A,args.residual_ridge)
    fit_delta=fitted-I;fit_bias=ref-origin@fitted+shift
    left,right=factorize(delta)
    rows=[];predictions=[]
    def add(name,kind,table_precision,operator_precision,rank,pred,operator_bytes,control=False):
        if not np.isfinite(pred).all(): raise ValueError('NONFINITE_CANDIDATE')
        if table_precision=='native': table_bytes=tables
        else:
            table_bytes=encoded_bytes((vocab,h),table_precision)*(1 if head.name==emb.name else 2)
        size=table_bytes+operator_bytes
        rows.append(dict(candidate=name,family=kind,rank=h,operator_factor_rank=rank,table_precision=table_precision,
            operator_precision=operator_precision,restricted_payload_bytes=size,table_bytes=table_bytes,operator_bytes=operator_bytes,
            equivalent_scope_compression=scope/size,ratio_to_primary_not_equivalent_model=primary/size,
            control_only=control,heldout_hidden_rmse=_rmse(exact-pred),full_model_quality=None,full_model_speedup=None))
        predictions.append(pred)
    add('exact_native','control','native','native',None,exact,expert_bytes,True)
    add('identity_native','control','native','none',None,test,0,True)
    # Dense and factorized residual operators, with original quantized tables.
    for p in PRECISIONS:
        add('affine_native_'+p,'affine','native',p,None,affine(test,roundtrip(delta,p),bias),encoded_bytes((h,h),p)+4*h)
    add('calibrated_native_fp32','calibrated_affine','native','fp32',None,affine(test,fit_delta,fit_bias),encoded_bytes((h,h),'fp32')+4*h)
    for rank in sorted({min(h,r) for r in args.factor_ranks}):
        for p in ('fp16','int8'):
            l=roundtrip(left[:,:rank],p);r=roundtrip(right[:rank],p)
            add(f'factor_native_{rank}_{p}','factorized_affine','native',p,rank,test+(test@l)@r+bias,encoded_bytes((h,rank),p)+encoded_bytes((rank,h),p)+4*h)
    # Table precision sweep, holding the dense FP32 residual constant. This
    # isolates table quantization from operator quantization and hidden rank.
    for p in PRECISIONS:
        x=roundtrip(test,p)
        add('affine_tables_'+p,'table_precision',p,'fp32',None,affine(x,delta,bias),encoded_bytes((h,h),'fp32')+4*h)
    n=len(test);k=len(rows);top=np.zeros((k,n),dtype=np.int64);best=np.full((k,n),-np.inf);sq=np.zeros(k);denom=0.;count=0
    groups={}
    for j,row in enumerate(rows): groups.setdefault(row['table_precision'],[]).append(j)
    batches={p:np.concatenate([predictions[j] for j in js]) for p,js in groups.items()}
    report['fusion_max_abs_error']=fused_error;report['candidate_count']=k;report['planned_candidates']=rows;api.save_report(out/'report.json',report)
    start_time=time.perf_counter()
    for start in range(0,vocab,args.chunk):
        stop=min(vocab,start+args.chunk);w=api.rows(head,gguf,start,stop);gold=exact@w.T
        denom+=float(np.sum(np.square(gold,dtype=np.float64)));count+=gold.size
        for p,js in groups.items():
            scores=(batches[p]@roundtrip(w,p).T).reshape(len(js),n,stop-start)
            if not np.isfinite(scores).all(): raise ValueError('NONFINITE_LOGITS')
            for pos,j in enumerate(js):
                pred=scores[pos] if j else gold;idx=pred.argmax(1);vals=pred[np.arange(n),idx];improve=vals>best[j]
                top[j,improve]=start+idx[improve];best[j,improve]=vals[improve]
                sq[j]+=float(np.sum(np.square(gold-pred,dtype=np.float64)))
        if start%(args.chunk*32)==0:
            print(f'NJAD01B2 vocabulary {stop}/{vocab} elapsed={time.perf_counter()-start_time:.1f}s',flush=True)
            report['completed_vocabulary_rows']=stop;api.save_report(out/'report.json',report)
    if not np.allclose(sq[0],0,atol=1e-10): raise ValueError('EXACT_CONTROL_MISMATCH')
    identity_error=_rmse(exact-test)
    for j,row in enumerate(rows):
        matches=int(np.count_nonzero(top[j]==top[0]));agree=matches/n
        # Gate is an observed restricted-sample threshold, not a confidence bound.
        row.update(heldout_count=n,heldout_matches=matches,heldout_restricted_top1_agreement=agree,
            heldout_restricted_logit_relative_rmse=float(np.sqrt(sq[j]/max(denom,1e-30))),
            restricted_fidelity_gate=agree>=threshold,observed_agreement_wilson_95_lower=wilson_lower(matches,n),
            improves_identity_hidden_rmse=row['heldout_hidden_rmse']<identity_error,
            full_model_intelligence_gate=None)
    report.update(status='PASS_RESTRICTED_HIGH_FIDELITY_MEASURED',candidates=rows,
        target_budgets=budgets(primary,scope,rows,args.target_gb),completed_vocabulary_rows=vocab,
        restricted_threshold_candidates=[r['candidate'] for r in rows if r['restricted_fidelity_gate'] and not r['control_only']],
        restricted_qualified_and_smaller_than_equivalent_donor=[r['candidate'] for r in rows if r['restricted_fidelity_gate'] and not r['control_only'] and r['equivalent_scope_compression']>1 and r['improves_identity_hidden_rmse']],
        identity_hidden_rmse=identity_error,vocabulary_evaluation_seconds=time.perf_counter()-start_time,full_model_intelligence_curve=None)
    report.pop('planned_candidates',None)
    write_outputs(out,rows,report['target_budgets'],threshold)
    api.save_report(out/'report.json',report)


def write_csv(path,rows):
    with path.open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)));writer.writeheader();writer.writerows(rows)


def write_outputs(out,rows,budget_rows,threshold):
    write_csv(out/'frontier.csv',rows);write_csv(out/'target_budgets.csv',budget_rows)
    # Use actual equivalent-scope coordinates and show the quality gate.
    xmin=min(r['restricted_payload_bytes'] for r in rows)/1e9;xmax=max(r['restricted_payload_bytes'] for r in rows)/1e9
    span=max(xmax-xmin,1e-12);colors={'control':'#555','affine':'#2463a5','calibrated_affine':'#813ca2','factorized_affine':'#2b8a55','table_precision':'#b36a26'}
    for field,file,label in [('heldout_restricted_top1_agreement','frontier_agreement.svg','Restricted top-1 agreement (%)'),('heldout_restricted_logit_relative_rmse','frontier_error.svg','Restricted relative logit RMSE (%)')]:
        ymax=max(100.,max(r[field]*100 for r in rows));s=['<svg xmlns="http://www.w3.org/2000/svg" width="960" height="490" viewBox="0 0 960 490">','<rect width="960" height="490" fill="white"/>','<g font-family="sans-serif" font-size="13" fill="#222">',f'<text x="480" y="25" text-anchor="middle" font-size="17">NJAD01B2 — {label}</text>','<text x="480" y="46" text-anchor="middle">Restricted subgraph; NOT full-model intelligence</text>']
        for i in range(5):
            y=390-75*i;s.append(f'<path d="M85 {y} H900" stroke="#ddd"/><text x="77" y="{y+4}" text-anchor="end">{ymax*i/4:.1f}</text>')
        for i in range(6):
            x=85+163*i;s.append(f'<path d="M{x} 90 V390" stroke="#eee"/><text x="{x}" y="408" text-anchor="middle">{xmin+span*i/5:.2f}</text>')
        if field.endswith('agreement'):
            y=390-300*threshold*100/ymax;s.append(f'<path d="M85 {y} H900" stroke="#a22" stroke-dasharray="5 4"/><text x="90" y="{y-7}" fill="#a22">{threshold*100:g}% gate</text>')
        for r in rows:
            x=85+815*(r['restricted_payload_bytes']/1e9-xmin)/span;y=390-300*r[field]*100/ymax
            s.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4" fill="{colors[r["family"]]}"><title>{r["candidate"]}: {r[field]*100:.4f}%</title></circle>')
        s.append('<text x="480" y="435" text-anchor="middle">Estimated restricted encoded payload (GB)</text>')
        for i,(f,c) in enumerate(colors.items()): s.append(f'<text x="{85+i*175}" y="465" fill="{c}">{f}</text>')
        s.append('</g></svg>');(out/file).write_text('\n'.join(s),encoding='utf-8')
