"""NJAD01A: read-only GGUF inventory and direct frozen-weight affine pilot."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
import numpy as np

# Reuse the original frozen-weight derivative and exact affine fusion.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'njhe10i'))
from rewrite import silu_and_derivative, fuse

MODEL = 'qwen4:35b-a3b-q4_K_M'
SCOPE = 'fixed-expert gated-MLP residual subgraph; excludes attention, routing, other experts and backbone normalization; not full-model inference'


def discover(model, explicit):
    if explicit:
        paths = [Path(p).expanduser().resolve() for p in explicit]
    else:
        out = subprocess.check_output(['ollama', 'show', model, '--modelfile'], text=True, timeout=60)
        paths = [Path(m.group(1).strip().strip('"')).expanduser().resolve() for m in re.finditer(r'^FROM\s+([^\r\n]+)', out, re.M)]
    if not paths or len(set(paths)) != len(paths):
        raise ValueError('NO_UNIQUE_DONOR_BLOBS')
    return paths


def inspect_blob(path, gguf, verify):
    st = path.stat()
    with path.open('rb') as f:
        magic = f.read(4)
    result = dict(path=str(path), bytes=st.st_size, mtime_ns=st.st_mtime_ns, magic=magic.hex(),
                  declared_digest=path.name.removeprefix('sha256-') if re.fullmatch(r'sha256-[a-f0-9]{64}', path.name) else None)
    if verify:
        with path.open('rb') as f:
            result['computed_sha256'] = hashlib.file_digest(f, 'sha256').hexdigest()
        if result['declared_digest'] and result['computed_sha256'] != result['declared_digest']:
            raise ValueError('BLOB_DIGEST_MISMATCH: '+str(path))
    if magic != b'GGUF':
        result['role'] = 'non-GGUF; not interpreted'
        return result, None
    reader = gguf.GGUFReader(str(path), mode='r')
    meta = {}
    for name, field in reader.fields.items():
        if name.startswith('tokenizer.'):
            continue
        if field.types and field.types[0].name == 'ARRAY':
            continue
        v = field.contents()
        if isinstance(v, np.generic): v = v.item()
        if isinstance(v, (str, int, float, bool)) or v is None: meta[name] = v
    result['metadata'] = meta
    result['tensors'] = [dict(name=t.name, shape=[int(x) for x in t.shape], quant=t.tensor_type.name,
                              elements=int(t.n_elements), bytes=int(t.n_bytes)) for t in reader.tensors]
    result['tensor_bytes'] = sum(t['bytes'] for t in result['tensors'])
    return result, reader


def rows(t, gguf, start, stop, expert=None):
    shape = tuple(int(x) for x in reversed(t.shape))
    if expert is not None:
        if len(shape) != 3 or not 0 <= expert < shape[0]: raise ValueError('EXPERT_SHAPE: '+t.name)
        raw = t.data[expert, start:stop]
        expected = (stop-start, shape[-1])
    else:
        if len(shape) != 2: raise ValueError('MATRIX_SHAPE: '+t.name)
        raw = t.data[start:stop]
        expected = (stop-start, shape[-1])
    # Quantized byte rows remain mapped; dequantize only the requested slice.
    out = np.asarray(gguf.dequantize(raw, t.tensor_type), dtype=np.float32)
    if out.shape != expected or not np.isfinite(out).all(): raise ValueError('DEQUANT_SHAPE_OR_FINITE: '+t.name)
    return out


def matrix(t, gguf, expert, max_bytes):
    shape = tuple(int(x) for x in reversed(t.shape))
    if len(shape) != (3 if expert is not None else 2): raise ValueError('MATRIX_RANK: '+t.name)
    if np.prod(shape[-2:], dtype=np.int64)*4 > max_bytes: raise ValueError('MATRIX_MEMORY_BUDGET: '+t.name)
    return rows(t, gguf, 0, shape[-2], expert)


def expert_specs(tensors):
    found = []
    for name in tensors:
        m = re.fullmatch(r'blk\.(\d+)\.ffn_gate(_exps)?\.weight', name)
        if not m: continue
        i, suffix = int(m[1]), m[2] or ''
        names = [f'blk.{i}.ffn_{kind}{suffix}.weight' for kind in ('gate','up','down')]
        if all(n in tensors for n in names): found.append((i, suffix == '_exps', names))
    # Prefer explicit expert triplets if both appear in a block.
    unique = {}
    for spec in sorted(found, key=lambda s:(s[0],s[1])): unique[spec[0]] = spec
    return list(unique.values())


def tangent(gate, up, down, ref, U):
    if gate.shape != up.shape or gate.shape[1] != len(ref) or down.shape != (len(ref), gate.shape[0]):
        raise ValueError('GATED_MLP_DIMENSIONS')
    g, u = gate @ ref, up @ ref
    s, ds = silu_and_derivative(g)
    value = ref + down @ (s*u)
    derivative = U + down @ ((ds*u)[:,None]*(gate@U) + s[:,None]*(up@U))
    return value, (U.T @ derivative).T


def nonlinear(x, gate, up, down):
    s, _ = silu_and_derivative(x @ gate.T)
    return x + (s*(x @ up.T)) @ down.T


def project_table(t, gguf, U, chunk, center=None):
    vocab, hidden = map(int, reversed(t.shape))
    if hidden != U.shape[0]: raise ValueError('TABLE_HIDDEN_DIMENSIONS')
    table = np.empty((vocab, U.shape[1]), dtype=np.float32)
    bias = np.empty(vocab, dtype=np.float32) if center is not None else None
    for start in range(0, vocab, chunk):
        stop = min(vocab, start+chunk)
        w = rows(t, gguf, start, stop)
        table[start:stop] = w @ U
        if bias is not None: bias[start:stop] = w @ center
    return table, bias


def file_sha256(path):
    with path.open("rb") as f: return hashlib.file_digest(f, "sha256").hexdigest()


def save_report(path, report):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
    tmp.replace(path)


def pilot(reader, gguf, args, out, report):
    ts = {t.name:t for t in reader.tensors}
    emb = ts['token_embd.weight']
    head = ts.get('output.weight', emb)
    report['output_head_source']=head.name
    report['tied_head_assumed']='output.weight' not in ts
    vocab, hidden = map(int, reversed(emb.shape))
    if tuple(map(int, reversed(head.shape))) != (vocab,hidden): raise ValueError('OUTPUT_HEAD_SHAPE')
    if args.rank >= min(hidden, args.calibration) or args.calibration+args.holdout > vocab: raise ValueError('RANK_OR_SAMPLE_BUDGET')
    if 4*(2*vocab*args.rank+vocab) > args.max_artifact_mib*1024**2: raise ValueError('ARTIFACT_MEMORY_BUDGET')
    specs = expert_specs(ts)
    if not specs: raise ValueError('UNSUPPORTED_ARCHITECTURE_NO_EXPLICIT_GATE_UP_DOWN_TRIPLETS')
    if args.layers is None: specs = specs[:2]
    else:
        want = set(args.layers); specs = [s for s in specs if s[0] in want]
        if {s[0] for s in specs} != want: raise ValueError('REQUESTED_LAYERS_UNSUPPORTED')
    rng = np.random.default_rng(args.seed)
    ids = rng.choice(vocab, args.calibration+args.holdout, replace=False)
    samples = np.concatenate([rows(emb,gguf,int(i),int(i)+1) for i in ids])
    cal, test = samples[:args.calibration], samples[args.calibration:]
    origin = cal.mean(0)
    # Frozen-embedding spectral basis, fit on calibration token IDs only.
    _, _, vh = np.linalg.svd(cal-origin, full_matrices=False)
    U = vh[:args.rank].T.copy()
    z = (test-origin)@U
    exact = test.copy(); projected_exact = origin + z@U.T
    ref = origin.copy(); chain = []; diagnostics=[]
    for i, moe, names in specs:
        expert = args.expert if moe else None
        print(f'NJAD01A layer={i} expert={expert}', flush=True)
        estimated = sum(int(np.prod(tuple(map(int, ts[n].shape))[:2]))*4 for n in names)
        if estimated > args.max_matrix_mib*1024**2: raise ValueError('EXPERT_TRIPLET_MEMORY_BUDGET')
        gate, up, down = [matrix(ts[n],gguf,expert,args.max_matrix_mib*1024**2) for n in names]
        newref, A = tangent(gate,up,down,ref,U)
        exact = nonlinear(exact,gate,up,down)
        projected_exact = nonlinear(projected_exact,gate,up,down)
        z = z@A
        chain.append((np.zeros((1,1)), A, np.zeros_like(A), np.zeros(args.rank)))
        ref = newref
        diagnostics.append(dict(layer=i, expert=expert, tensors=names, selected_weight_elements=int(gate.size+up.size+down.size),
                                restricted_hidden_rmse=float(np.sqrt(np.mean((exact-(ref+z@U.T))**2)))))
        del gate, up, down
        report['layers'] = diagnostics; save_report(out/'report.json',report)
    # Exact fusion of the affine chain; reuse NJHE10I's adjoint convention.
    # Matrix product is equivalent to fusing each output coordinate separately.
    fused = np.stack([fuse(chain,np.eye(args.rank)[j:j+1],0.)[0].ravel() for j in range(args.rank)],axis=1).astype(np.float32)
    fused_z = ((test-origin)@U)@fused
    np.testing.assert_allclose(fused_z,z,rtol=2e-4,atol=2e-5)
    print('NJAD01A projecting embedding and full vocabulary head',flush=True)
    E,_ = project_table(emb,gguf,U,args.chunk)
    E -= origin@U
    # Actual output head, without final norm (explicitly excluded from subgraph).
    H,b = project_table(head,gguf,U,args.chunk,ref)
    file = out/'affine.npz'
    np.savez(file,embedding=E,operator=fused,head=H,bias=b)
    del E,H,b
    from inference import Affine
    student=Affine(file)
    # Compare exact restricted full-space head via streaming vocabulary chunks.
    # No donor inference API or teacher logits are fabricated.
    target = np.full(len(test),-np.inf); target_ids=np.zeros(len(test),dtype=int)
    sq=0.; denom=0.; count=0
    begin=time.perf_counter()
    student_z=student.embedding[ids[args.calibration:]]@student.operator
    for start in range(0,vocab,args.chunk):
        stop=min(vocab,start+args.chunk); w=rows(head,gguf,start,stop)
        gold=exact@w.T; pred=student_z@student.head[start:stop].T+student.bias[start:stop]
        local=gold.argmax(1); vals=gold[np.arange(len(test)),local]; better=vals>target
        target[better]=vals[better]; target_ids[better]=start+local[better]
        sq+=float(np.sum((gold-pred).astype(np.float64)**2));denom+=float(np.sum(gold.astype(np.float64)**2));count+=gold.size
    reference_seconds=time.perf_counter()-begin
    start=time.perf_counter(); predictions=np.array([student.next_token(int(i)) for i in ids[args.calibration:]]); latency=time.perf_counter()-start
    report.update(status='PASS_RESTRICTED_AFFINE_PILOT', scope=SCOPE, full_model_qualified=False,
        calibration_token_ids=ids[:args.calibration].tolist(), heldout_token_ids=ids[args.calibration:].tolist(),
        rank=args.rank, hidden=hidden, vocabulary=vocab, artifact=str(file), artifact_bytes=file.stat().st_size,
        artifact_sha256=file_sha256(file),
        student_parameters=int(sum(x.size for x in (student.embedding,student.operator,student.head,student.bias))),
        fusion_max_abs_error=float(np.max(np.abs(fused_z-z))),
        heldout_restricted_top1_agreement=float(np.mean(predictions==target_ids)),
        heldout_restricted_logit_rmse=float(np.sqrt(sq/count)), heldout_restricted_logit_relative_rmse=float(np.sqrt(sq/max(denom,1e-30))),
        heldout_restricted_projected_input_hidden_rmse=float(np.sqrt(np.mean((projected_exact-(ref+fused_z@U.T))**2))),
        heldout_input_projection_rmse=float(np.sqrt(np.mean((test-(origin+(test-origin)@U@U.T))**2))),
        student_single_token_mean_seconds=latency/len(test), restricted_reference_head_batch_seconds=reference_seconds,
        timing_comparable=False, output_norm_included=False, tokenizer_included=False, teacher_full_model_comparison=False,
        full_model_speedup=None, full_model_quality=None)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--model',default=MODEL); p.add_argument('--blob',action='append'); p.add_argument('--primary',type=int)
    p.add_argument('--inventory-only',action='store_true'); p.add_argument('--verify-sha256',action='store_true')
    p.add_argument('--rank',type=int); p.add_argument('--pilot',action='store_true',help='run original NJAD01A single artifact')
    p.add_argument('--legacy-frontier',action='store_true',help='run NJAD01B rank sweep instead of full-width NJAD01B2')
    p.add_argument('--high-fidelity',action='store_true',help='run previous NJAD01B2 instead of NJAD01C')
    p.add_argument('--activation-dir',type=Path,help='external per-expert contextual activation NPZ captures')
    p.add_argument('--basis-experts',type=int,default=4); p.add_argument('--test-experts',type=int,default=2)
    p.add_argument('--ple-samples',type=int,default=4096); p.add_argument('--bake-ranks',type=int,nargs='+',default=[16,32,64,128,256])
    p.add_argument('--target-gb',type=float,nargs='+',default=[7,6.5,6,5.5,5,4.5,4]); p.add_argument('--fidelity-threshold',type=float,default=.99)
    p.add_argument('--factor-ranks',type=int,nargs='+',default=[64,256,512])
    p.add_argument('--calibration',type=int); p.add_argument('--holdout',type=int)
    p.add_argument('--target-ratios',type=int,nargs='+',default=[6,8,12,16,24,32,48,64]); p.add_argument('--residual-ridge',type=float,default=1e-3)
    p.add_argument('--layers',type=int,nargs='+'); p.add_argument('--expert',type=int,default=0); p.add_argument('--chunk',type=int,default=256)
    p.add_argument('--max-matrix-mib',type=int,default=512); p.add_argument('--max-artifact-mib',type=int,default=256); p.add_argument('--seed',type=int,default=62028801)
    p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[3]); a=p.parse_args()
    single=a.pilot or a.rank is not None
    a.rank=32 if a.rank is None else a.rank
    a.calibration=(96 if single else (4096 if a.legacy_frontier or a.high_fidelity else 256)) if a.calibration is None else a.calibration
    a.holdout=(24 if single else (512 if a.high_fidelity else 128)) if a.holdout is None else a.holdout
    if min(a.rank,a.calibration,a.holdout,a.chunk,a.max_matrix_mib,a.max_artifact_mib,*a.target_ratios)<=0 or not np.isfinite(a.residual_ridge) or a.residual_ridge<=0: p.error('positive finite budgets required')
    if len(set(a.target_ratios))!=len(a.target_ratios): p.error('duplicate target ratios')
    if any(not np.isfinite(x) or x<=0 for x in a.target_gb) or len(set(a.target_gb))!=len(a.target_gb) or not 0<a.fidelity_threshold<=1 or min(a.factor_ranks)<=0: p.error('invalid high-fidelity budgets')
    if min(a.basis_experts,a.test_experts,a.ple_samples,*a.bake_ranks)<=0: p.error('positive bake-off sample budgets required')
    phase='NJAD01A' if single or a.inventory_only else ('NJAD01B' if a.legacy_frontier else ('NJAD01B2' if a.high_fidelity else 'NJAD01C'))
    out=a.root/'runtime/reports/nanojev-ad'/phase/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S%fZ');out.mkdir(parents=True)
    r=dict(schema={'NJAD01A':'nanojev.ad01a.v1','NJAD01B':'nanojev.ad01b.v1','NJAD01B2':'nanojev.ad01b2.v1','NJAD01C':'nanojev.ad01c.v1'}[phase],status='RUNNING',model=a.model,production_modified=False,encrypted=False,scope=SCOPE,blobs=[])
    save_report(out/'report.json',r); print(phase+' REPORT',out/'report.json',flush=True)
    try:
        import gguf
        paths=discover(a.model,a.blob); readers=[]
        for path in paths:
            info,reader=inspect_blob(path,gguf,a.verify_sha256);r['blobs'].append(info);readers.append(reader);save_report(out/'report.json',r)
        candidates=[i for i,reader in enumerate(readers) if reader is not None and any(t.name=='token_embd.weight' for t in reader.tensors)]
        if a.primary is not None:
            if a.primary not in candidates: raise ValueError('PRIMARY_HAS_NO_EMBEDDING')
            primary=a.primary
        else:
            if not candidates: raise ValueError('NO_EMBEDDING_BLOB')
            ordered=sorted(candidates,key=lambda i:r['blobs'][i]['tensor_bytes'],reverse=True)
            if len(ordered)>1 and r['blobs'][ordered[0]]['tensor_bytes']==r['blobs'][ordered[1]]['tensor_bytes']: raise ValueError('AMBIGUOUS_PRIMARY_USE_EXPLICIT_INDEX')
            primary=ordered[0]
        r['primary_index']=primary;r['primary_selection']='explicit' if a.primary is not None else 'largest embedding-bearing GGUF by tensor bytes'
        r['donor_total_blob_bytes']=sum(b['bytes'] for b in r['blobs']);r['donor_primary_blob_bytes']=r['blobs'][primary]['bytes'];save_report(out/'report.json',r)
        if a.inventory_only: r['status']='PASS_INVENTORY_ONLY'
        elif single:
            pilot(readers[primary],gguf,a,out,r)
            r['storage_ratio_to_primary_blob_not_equivalent_model']=r['donor_primary_blob_bytes']/r['artifact_bytes']
        else:
            if a.legacy_frontier:
                from frontier import sweep
            elif a.high_fidelity:
                from high_fidelity import sweep
            else:
                from bakeoff import sweep
            sweep(readers[primary],gguf,a,out,r,sys.modules[__name__])
        for path,info in zip(paths,r['blobs']):
            s=path.stat()
            if (s.st_size,s.st_mtime_ns)!=(info['bytes'],info['mtime_ns']): raise ValueError('DONOR_CHANGED_DURING_RUN')
    except Exception as exc:
        r.update(status='FAIL',error_type=type(exc).__name__,error=str(exc)); save_report(out/'report.json',r); print(phase+' FAIL',exc,flush=True);return 1
    save_report(out/'report.json',r);print(phase,r['status'],flush=True);return 0

if __name__=='__main__': raise SystemExit(main())
