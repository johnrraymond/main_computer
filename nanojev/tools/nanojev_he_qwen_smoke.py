"""NJHE03: original Qwen3-0.6B, all decoder layers, encrypted execution frontier.
Client retains private key and embeddings. Public worker receives only ciphertext,
public evaluation keys and a checkpoint-bound compiled plan. No plaintext fallback.
"""
from __future__ import annotations
import argparse
import gc
from collections.abc import Mapping
from types import SimpleNamespace
from datetime import datetime,timezone
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import traceback

from tools import nanojev_he_qwen_compiler as ir

MODEL='Qwen/Qwen3-0.6B'
REVISION='c1899de289a04d12100db370d81485cdf75e47ca'
CALIBRATION=('A small bird rests on a branch near water.', 'Seven stones lie beside a quiet road.', 'The green book is on the table.', 'A curious fox runs across the meadow.', 'Please explain how a machine works.', 'Mathematics describes patterns in nature.', 'We can build something new together.', 'Yesterday the weather was unusually cold.', 'One two three four five six.', 'A blue boat crosses the river.')
PROMPTS=('The red key opens the door.', 'The blue key closes the door.')


def write_json(path,obj):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.tmp'); tmp.write_text(json.dumps(obj,indent=2,allow_nan=False)+'\n',encoding='utf-8'); os.replace(tmp,path)


def read_json(path): return json.loads(Path(path).read_text(encoding='utf-8'))


def metric(a,b):
    import numpy as np
    a=np.asarray(a,dtype=np.float64); b=np.asarray(b,dtype=np.float64)
    ir.require(a.shape==b.shape and np.isfinite(a).all() and np.isfinite(b).all(),'NONFINITE_OR_SHAPE_DIFFERENTIAL')
    # Per-token worst case; prevent a good token from hiding a failed one.
    norms=np.linalg.norm(a,axis=-1); refs=np.linalg.norm(b,axis=-1)
    ir.require(bool((refs>0).all() and (norms>0).all()),'ZERO_CONTEXT')
    nrmse=np.linalg.norm(a-b,axis=-1)/refs
    cosine=(a*b).sum(axis=-1)/(norms*refs)
    return dict(max_abs=float(np.abs(a-b).max()),worst_token_relative_l2=float(nrmse.max()),min_token_cosine=float(cosine.min()))


def accept(m,rel,cos): return m['worst_token_relative_l2']<=rel and m['min_token_cosine']>=cos


def load_model(model_id,revision,device):
    import torch
    from transformers import AutoModelForCausalLM
    model=AutoModelForCausalLM.from_pretrained(model_id,revision=revision,local_files_only=True,trust_remote_code=False,dtype=torch.float32,attn_implementation='eager')
    model=model.to(device).eval(); model.requires_grad_(False)
    ir.require(model.config.model_type=='qwen3','MODEL_TYPE')
    resolved=getattr(model.config,'_commit_hash',None)
    ir.require(resolved==revision,'CHECKPOINT_REVISION_MISMATCH:'+str(resolved))
    return model


def compile_live(args,report,folder,weight_dir=None):
    import numpy as np
    import torch
    from transformers import AutoTokenizer
    model=load_model(args.model_id,args.revision,args.device)
    tok=AutoTokenizer.from_pretrained(args.model_id,revision=args.revision,local_files_only=True,trust_remote_code=False,use_fast=True)
    def input_for(text):
        ids=tok(text,add_special_tokens=False,return_tensors='pt')['input_ids']
        ir.require(ids.shape[1]>=args.full_tokens,'PROMPT_TOO_SHORT')
        # Full unsliced hidden width, fixed public short sequence length.
        ids=ids[:,:args.full_tokens].to(args.device)
        with torch.no_grad(): x=model.model.embed_tokens(ids)
        return x
    def native(x):
        if args.device.startswith('cuda'): torch.cuda.synchronize()
        t=time.perf_counter()
        with torch.no_grad(): y=model.model(inputs_embeds=x,use_cache=False,return_dict=True).last_hidden_state
        if args.device.startswith('cuda'): torch.cuda.synchronize()
        return y[0].detach().float().cpu().numpy(),time.perf_counter()-t
    report['stage']='compile_graph'; write_json(folder/'report.json',report)
    t=time.perf_counter(); plan,weights=ir.compile_backbone(model,sequence_tokens=args.full_tokens,degree=args.full_degree)
    plan.update(model_id=args.model_id,revision=args.revision)
    report['compile_graph_seconds']=time.perf_counter()-t
    report['graph']={'layers':plan['layers'],'hidden':plan['hidden'],'intermediate':plan['intermediate'],'sequence_tokens':plan['sequence_tokens'],'slots':plan['slots'],'nodes':len(plan['nodes']),'weight_tensors':len(weights),'parameter_count_decoder_and_norm':sum(v.size for v in weights.values()),'model_parameter_count':sum(p.numel() for p in model.parameters())}
    report['graph']['softmax_normalize_square_steps_by_layer']=[node['softmax_steps'] for node in plan['nodes'] if node['op']=='attention']
    report['stage']='public_calibration'; write_json(folder/'report.json',report)
    print('NJHE03 GRAPH LOWERED',json.dumps(report['graph']),flush=True)
    backend=ir.PlainBackend(plan,collect=True)
    for n,prompt in enumerate(CALIBRATION):
        x=input_for(prompt)[0].detach().float().cpu().numpy()
        ir.execute(plan,weights,[backend.vector(v) for v in x],backend,lambda node: print('NJHE03 CALIBRATE',n,node,flush=True) if node.endswith('pre_attn') else None)
    ir.finalize_ranges(plan,backend.observed)
    plan_path=folder/'compiled_backbone.json'; write_json(plan_path,plan)
    report['plan_sha256']=ir.digest(plan); report['compiled_plan']=str(plan_path); report['polynomial_sites']=len(plan['polynomial_ranges']); report['rsqrt_refined_sites']=sum(bool(r.get('newton_steps')) for r in plan['polynomial_ranges'].values()); report['bounded_silu_sites']=sum('tanh_doublings' in r for r in plan['polynomial_ranges'].values()); report['worst_calibrated_site']=max(plan['polynomial_ranges'].items(),key=lambda kv:kv[1]['sampled_normalized_error']); report['stage']='native_differential'
    write_json(folder/'report.json',report)
    inputs=[]; refs=[]; approx_refs=[]; cases=[]; native_seconds=[]
    for n,prompt in enumerate(PROMPTS):
        x=input_for(prompt); ref,sec=native(x); x=x[0].detach().float().cpu().numpy()
        exact=ir.PlainBackend(plan); exact_nodes={}; layer_drift=[]
        def exact_observer(key,values):
            if key.endswith('.residual2') or key=='output': exact_nodes[key]=np.stack(values)
        def poly_observer(key,values):
            if key in exact_nodes:
                a=np.stack(values); b=exact_nodes[key]
                delta=np.linalg.norm(a-b,axis=-1)/np.maximum(np.linalg.norm(b,axis=-1),1e-15)
                layer_drift.append(dict(site=key,worst_token_relative_l2=float(delta.max())))
        lowered=np.stack(ir.execute(plan,weights,[exact.vector(v) for v in x],exact,observe=exact_observer))
        m=metric(lowered,ref); ir.require(accept(m,.005,.9999),'NATIVE_IR_DIFFERENTIAL:'+str(m))
        case={'prompt_index':n,'native_vs_exact_ir':m,'native_seconds':sec}; b=None
        try:
            with np.errstate(over='raise',invalid='raise',divide='raise'):
                b=ir.PlainBackend(plan,approximate=True); approx=np.stack(ir.execute(plan,weights,[b.vector(v) for v in x],b,observe=poly_observer))
            pm=metric(approx,ref); case['native_vs_polynomial_ir']=pm; case['polynomial_accuracy_pass']=accept(pm,args.full_rel_l2,args.full_cosine); case['polynomial_worst_local_site']=b.worst_local_site; case['polynomial_max_local_normalized_error']=b.max_local_relative_error
        except (FloatingPointError,RuntimeError,OverflowError,ValueError) as exc:
            # Preserve an explicit numerical frontier; never certify a surrogate.
            approx=np.full_like(ref,np.nan); case.update(polynomial_accuracy_pass=False,polynomial_error=str(exc),polynomial_last_site=getattr(b,'last_site',None),polynomial_first_range_exit=getattr(b,'first_range_exit',None),polynomial_worst_local_site=getattr(b,'worst_local_site',None),polynomial_max_local_normalized_error=getattr(b,'max_local_relative_error',None))
        case['polynomial_layer_drift']=layer_drift
        case['polynomial_first_layer_over_relative_l2']=next((v for v in layer_drift if v['worst_token_relative_l2']>args.full_rel_l2),None)
        cases.append(case); inputs.append(x); refs.append(ref); approx_refs.append(approx); native_seconds.append(sec)
        print('NJHE03 NATIVE CHECK',json.dumps(case),flush=True)
        report['native_cases']=cases; write_json(folder/'report.json',report)
    ir.require(not np.array_equal(inputs[0],inputs[1]),'EVALUATION_INPUTS_IDENTICAL')
    report['stage']='compile_complete'; report['compiler_status']='PASS_FULL_GRAPH_NATIVE_DIFFERENTIAL'; report['polynomial_oracle_pass']=all(c['polynomial_accuracy_pass'] for c in cases)
    write_json(folder/'report.json',report)
    if weight_dir is not None:
        report['stage']='export_public_weights'; write_json(folder/'report.json',report)
        required=sum(v.nbytes for v in weights.values())
        ir.require(shutil.disk_usage(weight_dir).free>=required+args.full_disk_reserve_mib*1024**2,'DISK_RESERVE_PUBLIC_WEIGHT_EXPORT')
        export_public_weights(plan,weights,weight_dir)
        report['public_weight_artifact']={'tensors':len(weights),'bytes':required,'format':'npy float32, memory mapped read-only, per-tensor SHA-256','temporary':True}
        write_json(folder/'report.json',report)
    del model,weights
    if args.device.startswith('cuda'): torch.cuda.empty_cache()
    return plan_path,np.stack(inputs),np.stack(refs),np.stack(approx_refs),native_seconds


def memory_snapshot():
    import psutil
    vm=psutil.virtual_memory()
    data=dict(vm_total_bytes=int(vm.total),vm_available_bytes=int(vm.available),
              process_rss_bytes=int(psutil.Process().memory_info().rss))
    avail=int(vm.available)
    # In a memory-limited Linux container, inactive file-backed pages are
    # reclaimable. Do not treat our temporary mmap files as anonymous RAM.
    try:
        cg=Path('/sys/fs/cgroup')
        limit=(cg/'memory.max').read_text().strip()
        current=int((cg/'memory.current').read_text())
        stats=dict(line.split() for line in (cg/'memory.stat').read_text().splitlines())
        inactive=min(current,int(stats.get('inactive_file','0')))
        data.update(cgroup_current_bytes=current,cgroup_inactive_file_bytes=inactive,
                    cgroup_anon_bytes=int(stats.get('anon','0')))
        if limit!='max':
            data['cgroup_limit_bytes']=int(limit)
            avail=min(avail,max(0,int(limit)-current+inactive))
    except (OSError,ValueError): pass
    data['available_bytes']=avail
    return data


def ram_available(): return memory_snapshot()['available_bytes']


def weight_file(folder,name):
    ir.require(bool(name) and all(c.isalnum() or c in '._' for c in name) and '..' not in name and not name.startswith('.'),'WEIGHT_FILE_NAME')
    return folder/(name+'.npy')


def export_public_weights(plan,weights,folder):
    import numpy as np
    folder=Path(folder)
    ir.require(set(weights)==set(plan['weights']),'WEIGHT_EXPORT_KEYS')
    for name,meta in plan['weights'].items():
        w=np.asarray(weights[name],dtype='<f4',order='C')
        ir.require(list(w.shape)==meta['shape'] and ir.weight_digest(w)==meta['sha256'],'WEIGHT_EXPORT_DIGEST:'+name)
        np.save(weight_file(folder,name),w,allow_pickle=False)


class MappedWeights(Mapping):
    """Read only, hash checked, original full compiler weights. Never imports torch."""
    def __init__(self,plan,folder):
        self.meta=plan['weights']; self.folder=Path(folder); self.verified=set()
        ir.require(all(weight_file(self.folder,n).is_file() for n in self.meta),'MISSING_COMPILED_WEIGHT')
    def __len__(self): return len(self.meta)
    def __iter__(self): return iter(self.meta)
    def __getitem__(self,name):
        import numpy as np
        meta=self.meta[name]
        a=np.load(weight_file(self.folder,name),mmap_mode='r',allow_pickle=False)
        ir.require(a.dtype==np.dtype('<f4') and list(a.shape)==meta['shape'] and a.flags.c_contiguous,'MAPPED_WEIGHT_SHAPE_OR_DTYPE:'+name)
        if name not in self.verified:
            ir.require(ir.weight_digest(a)==meta['sha256'],'MAPPED_WEIGHT_DIGEST:'+name)
            self.verified.add(name)
        return a


def release_client_evaluation_keys(cc):
    # Decryption requires the secret key, not the public multiplication or
    # automorphism evaluation keys. Keep the secret in the client process.
    import openfhe as f
    released=[]
    for owner,name in ((f,'ClearEvalMultKeys'),(cc,'ClearEvalAutomorphismKeys'),(cc,'ClearBootstrapPrecom')):
        fn=getattr(owner,name,None)
        if callable(fn):
            fn(); released.append(name)
    gc.collect()
    if sys.platform.startswith('linux'):
        import ctypes
        try: ctypes.CDLL('libc.so.6').malloc_trim(0)
        except (OSError,AttributeError): pass
    return released


def compile_stage(config_path):
    import numpy as np
    config=read_json(config_path); folder=Path(config['folder']); work=Path(config['work'])
    args=SimpleNamespace(**config['args']); report=read_json(folder/'report.json')
    try:
        plan,x,refs,approx,native=compile_live(args,report,folder,None if args.full_compile_only else work/'weights')
        np.savez(work/'compiled_inputs.npz',inputs=x,refs=refs,approx=approx,native=native)
    except Exception as exc:
        report.update(error=f'{type(exc).__name__}: {exc}',traceback=traceback.format_exc())
        write_json(folder/'report.json',report); raise
    return 0


def stop_tree(proc):
    import psutil
    try: children=psutil.Process(proc.pid).children(recursive=True)
    except psutil.NoSuchProcess: children=[]
    for child in reversed(children):
        try: child.kill()
        except psutil.NoSuchProcess: pass
    if proc.poll() is None: proc.kill()
    proc.wait()


def worker(public,weight_dir):
    from tools import nanojev_he_qwen_ckks as fhe
    cfg=read_json(public/'request.json'); plan=read_json(public/'plan.json')
    ir.require(set(cfg)=={'plan_sha256','batch','depth','bootstrap_scale','bootstrap_budget'},'WORKER_REQUEST_SCHEMA')
    ir.require(ir.digest(plan)==cfg['plan_sha256'],'PLAN_DIGEST')
    def stage(op):
        write_json(public/'worker_progress.json',{'operation':op,'completed_requests':completed,'memory':memory_snapshot()})
        if '.head' not in op: print('NJHE03 WORKER',op,flush=True)
    current_op='open_compiled_weights'
    def graph_stage(op):
        nonlocal current_op
        current_op=op; stage(op)
    def linear_progress(info):
        write_json(public/'worker_progress.json',{'operation':current_op,'completed_requests':completed,'memory':memory_snapshot(),'linear_progress':info})
        print('NJHE03 WORKER LINEAR',current_op,json.dumps(info),flush=True)
    completed=0; stage('open_compiled_weights')
    ir.require(plan['model_id']==MODEL and plan['revision']==REVISION and plan['layers']==28,'WORKER_CHECKPOINT_IDENTITY')
    weights=MappedWeights(plan,weight_dir)
    stage('load_public_context'); cc=fhe.load_public(public,plan['slots'],stage=stage,budget=cfg['bootstrap_budget']); B=fhe.CKKSBackend(cc,plan,cfg['depth'],bootstrap_scale=cfg['bootstrap_scale'],linear_progress=linear_progress)
    t=time.perf_counter()
    for i in range(cfg['batch']):
        xs=[fhe.load_ct(public/f'in-{i}-{j}.bin') for j in range(plan['sequence_tokens'])]
        ys=ir.execute(plan,weights,xs,B,lambda op:graph_stage(f'request{i}.{op}'))
        for j,y in enumerate(ys): fhe.save_ct(public/f'out-{i}-{j}.bin',y)
        completed+=1; stage('request_complete')
    ir.require(weights.verified==set(weights.meta),'INCOMPLETE_WEIGHT_COVERAGE')
    write_json(public/'worker_result.json',dict(weight_tensors_verified=len(weights.verified),completed_requests=completed,evaluation_seconds=time.perf_counter()-t,bootstrap_count=B.bootstrap_count,linear_diagonals=B.linear_diagonals,linear_rotations=B.linear_rotations,plan_sha256=cfg['plan_sha256']))


def client(private):
    import numpy as np
    from tools import nanojev_he_qwen_ckks as fhe
    cfg=read_json(private/'config.json'); public=private/'public'; public.mkdir()
    plan=read_json(cfg['plan']); write_json(public/'plan.json',plan)
    progress=private/'progress.json'
    def stage(op):
        snapshot=memory_snapshot()
        sizes={p.name:p.stat().st_size for p in public.glob('*.bin') if p.name in ('context.bin','mult.bin','rotate.bin')}
        write_json(progress,{'operation':op,'memory':snapshot,'serialized_key_bytes':sizes})
        print('NJHE03 CLIENT',op,json.dumps({'memory':snapshot,'serialized_key_bytes':sizes}),flush=True)
    with np.load(private/'inputs.npz',allow_pickle=False) as f: xs=f['inputs']; refs=f['refs']; approx=f['approx']
    stage('key_generation'); t=time.perf_counter(); cc,kp,depth=fhe.setup_client(plan['slots'],cfg['levels'],stage=stage,scaling_bits=cfg.get('scaling_bits',50),expected_ring_dimension=cfg['expected_ring_dimension'],budget=cfg['bootstrap_budget']); keygen=time.perf_counter()-t
    ir.require(int(cc.GetRingDimension())==cfg['expected_ring_dimension'],'CKKS_PROFILE_RING_DRIFT')
    ir.require(depth==cfg['expected_depth'],'CKKS_PROFILE_DEPTH_DRIFT')
    stage('public_key_serialization'); t=time.perf_counter(); fhe.serialize_public(cc,public,stage=stage); setup_serial=time.perf_counter()-t
    print('NJHE03 CKKS PARAMETERS',json.dumps(dict(ring_dimension=cc.GetRingDimension(),depth=depth,slots=plan['slots'],scaling_mod_bits=cfg.get('scaling_bits',50),first_mod_bits=cfg.get('scaling_bits',50)+10,bootstrap_budget=cfg['bootstrap_budget'],application_rotation_keys=fhe.application_rotation_keys(plan['slots']),client_bootstrap_precompute=False)),flush=True)
    stage('release_client_evaluation_keys')
    before_release=memory_snapshot(); released=release_client_evaluation_keys(cc); after_release=memory_snapshot()
    print('NJHE03 CLIENT KEY CACHE RELEASE',json.dumps(dict(released=released,before=before_release,after=after_release)),flush=True)
    write_json(public/'request.json',dict(plan_sha256=ir.digest(plan),batch=cfg['batch'],depth=depth,bootstrap_scale=cfg['bootstrap_scale'],bootstrap_budget=cfg['bootstrap_budget']))
    stage('encrypt'); t=time.perf_counter()
    for i in range(cfg['batch']):
        for j,x in enumerate(xs[(i+cfg['prompt_offset'])%len(xs)]):
            v=np.zeros(plan['slots']); v[:len(x)]=x
            c=cc.Encrypt(kp.publicKey,cc.MakeCKKSPackedPlaintext(v.tolist(),1,0,None,plan['slots']))
            fhe.save_ct(public/f'in-{i}-{j}.bin',c)
    enc=time.perf_counter()-t
    request_bytes=sum(p.stat().st_size for p in public.glob('in-*.bin'))
    eval_key_bytes=sum((public/n).stat().st_size for n in ('context.bin','mult.bin','rotate.bin'))
    del c
    stage('evaluate'); t=time.perf_counter()
    proc=subprocess.run([sys.executable,'-u','-m','tools.nanojev_he_qwen_smoke','--worker',str(public),cfg['weight_dir']],check=False)
    worker_wall=time.perf_counter()-t
    ir.require(proc.returncode==0,'PUBLIC_WORKER_FAILED:'+str(proc.returncode))
    w=read_json(public/'worker_result.json'); ir.require(w['completed_requests']==cfg['batch'] and w['plan_sha256']==ir.digest(plan),'WORKER_RECEIPT')
    stage('decrypt'); t=time.perf_counter(); cases=[]
    for i in range(cfg['batch']):
        rows=[]
        for j in range(plan['sequence_tokens']):
            c=fhe.load_ct(public/f'out-{i}-{j}.bin'); pt=cc.Decrypt(kp.secretKey,c); pt.SetLength(plan['hidden'])
            rows.append(np.real(np.asarray(pt.GetCKKSPackedValue()))[:plan['hidden']])
        y=np.stack(rows); ref=refs[(i+cfg['prompt_offset'])%len(refs)]; m=metric(y,ref)
        case={'request':i,'prompt_index':(i+cfg['prompt_offset'])%len(refs),'encrypted_vs_native':m,'accuracy_pass':accept(m,cfg['rel_l2'],cfg['cosine'])}
        if np.isfinite(approx[(i+cfg['prompt_offset'])%len(approx)]).all(): case['encrypted_vs_polynomial_ir']=metric(y,approx[(i+cfg['prompt_offset'])%len(approx)])
        cases.append(case)
    dec=time.perf_counter()-t; response_bytes=sum(p.stat().st_size for p in public.glob('out-*.bin'))
    result=dict(**w,client_evaluation_key_release=dict(released=released,before=before_release,after=after_release),batch_size=cfg['batch'],ring_dimension=cc.GetRingDimension(),keygen_seconds=keygen,public_setup_serialization_seconds=setup_serial,request_bytes=request_bytes,evaluation_key_bytes=eval_key_bytes,response_bytes=response_bytes,encryption_seconds=enc,worker_wall_seconds=worker_wall,decryption_seconds=dec,end_to_end_seconds=enc+worker_wall+dec,worker_to_requester_ratio=w['evaluation_seconds']/(enc+dec),cases=cases,all_accuracy_pass=all(c['accuracy_pass'] for c in cases),private_key_serialized=False,plaintext_activations_sent_to_worker=False)
    write_json(private/'result.json',result); stage('complete')
    return 0 if result['all_accuracy_pass'] else 2


def full_run(args,report,folder):
    with tempfile.TemporaryDirectory(prefix='njhe03-compiled-',dir=folder) as tmp:
        work=Path(tmp); (work/'weights').mkdir()
        return full_run_isolated(args,report,folder,work)


def memory_profile_exclusion(p):
    if p.get('status')!='PASS': return 'CONTEXT_NOT_CONSTRUCTED'
    if p['ring_dimension']>65536: return 'RING_TOO_LARGE'
    # H measured a 16 GiB automorphism-key file and a RAM guard at
    # bootstrap precompute. Changing bit width alone at the same ring,
    # depth and collapsed FFT budget does not reduce the number of limbs
    # or transforms. Avoid this known failure family in automatic mode.
    if p['ring_dimension']==65536 and p['bootstrap_budget']==[2,2] and p['depth']>=30:
        return 'KNOWN_H_BOOTSTRAP_MEMORY_FAMILY'
    return None


def select_context_profile(probes, requested='auto'):
    good=[p for p in probes if p.get('status')=='PASS']
    if requested!='auto':
        return next((p for p in good if p['scaling_mod_bits']==int(requested)),None)
    compact=[p for p in good if memory_profile_exclusion(p) is None]
    # Larger, balanced level budgets reduce collapsed FFT rotation/diagonal
    # counts. This is a heuristic, not a measured memory or precision result.
    def rank(p):
        budget=p['bootstrap_budget']
        return (-p['ring_dimension'],min(budget),sum(budget),
                p['scaling_mod_bits'],-p['depth'],p['levels_after_bootstrap'])
    return max(compact,key=rank,default=None)


def profile_candidates(requested,levels):
    from tools.nanojev_he_qwen_ckks import PROFILE_BITS,BOOTSTRAP_BUDGETS
    if requested!='auto':
        # Preserve the explicit NJHE03G escape hatch: original bootstrap budget.
        return [(int(requested),levels,BOOTSTRAP_BUDGETS[0])]
    # Probe the complete grid; selection ranks memory-oriented budgets.
    # The 127-degree lowering requires ten levels by the existing ready() rule.
    # Twelve requested levels is an experimental lower floor, not a guarantee.
    return [(bits,l,budget) for bits in PROFILE_BITS
            for l in dict.fromkeys((levels,12)) for budget in BOOTSTRAP_BUDGETS]


def probe_context_profiles(args,plan,folder,work):
    probes=[]
    for b,levels,budget in profile_candidates(args.full_ckks_profile,args.full_levels):
        name=f'profile-{b}-l{levels}-b{budget[0]}{budget[1]}'
        target=work/(name+'.json'); log=folder/(name+'.log')
        identity=dict(scaling_mod_bits=b,levels_after_bootstrap=levels,bootstrap_budget=list(budget))
        try:
            with log.open('w',encoding='utf-8') as out:
                proc=subprocess.run([sys.executable,'-u','-m','tools.nanojev_he_qwen_smoke',
                    '--context-probe',str(plan['slots']),str(levels),str(b),str(budget[0]),str(budget[1]),str(target)],
                    stdout=out,stderr=subprocess.STDOUT,timeout=120,check=False)
            if proc.returncode==0 and target.is_file():
                result=read_json(target)
                ir.require(all(result.get(k)==v for k,v in identity.items()),'CONTEXT_PROFILE_IDENTITY')
                result['status']='PASS'
            else:
                result=dict(**identity,status='FAIL',returncode=proc.returncode)
        except subprocess.TimeoutExpired:
            result=dict(**identity,status='LIMIT',reason='TIME_BUDGET')
        probes.append(result)
        print('NJHE03 CONTEXT PROFILE',json.dumps(result),flush=True)
    return probes,select_context_profile(probes,args.full_ckks_profile)


def full_run_isolated(args,report,folder,work):
    import numpy as np
    import psutil
    ir.require(args.model_id==MODEL and args.revision==REVISION,'EXPECTED_ACCEPTED_QWEN_REVISION')
    ir.require(2<=args.full_tokens<=6 and args.full_batch_max>=1 and args.full_repeats>=2 and math.isfinite(args.full_seconds) and args.full_seconds>0 and args.full_levels>=12 and args.full_disk_reserve_mib>=0 and args.batch_ram_reserve_mib>=0 and math.isfinite(args.full_bootstrap_scale) and args.full_bootstrap_scale>0,'FULL_CONFIGURATION')
    ir.require(0<args.full_rel_l2<=.1 and .99<=args.full_cosine<=1,'ACCURACY_CONFIGURATION')
    report.update(status='FAIL',scope='Real checkpoint, all 28 decoder blocks and final norm; client token embedding lookup; no LM vocabulary projection, no generation',backend='OpenFHE CKKS reference CPU',limits=dict(seconds_per_attempt=args.full_seconds,batch_ceiling=args.full_batch_max,ram_reserve_mib=args.batch_ram_reserve_mib,disk_reserve_mib=args.full_disk_reserve_mib,relative_l2=args.full_rel_l2,min_cosine=args.full_cosine),attempts=[])
    report['stage']='model_load'; write_json(folder/'report.json',report)
    ir.require(ram_available()>args.batch_ram_reserve_mib*1024**2+3*1024**3,'RAM_PREFLIGHT_FOR_MODEL')
    # Compiler is a disposable process: torch, original checkpoint, float32
    # copies and BLAS allocations exit before cryptographic key generation.
    config=work/'compile_config.json'
    names=('model_id','revision','device','full_tokens','full_degree','full_rel_l2','full_cosine','full_compile_only','full_disk_reserve_mib')
    write_json(config,dict(folder=str(folder.resolve()),work=str(work.resolve()),args={n:getattr(args,n) for n in names}))
    proc=subprocess.run([sys.executable,'-u','-m','tools.nanojev_he_qwen_smoke','--compile-stage',str(config)],check=False)
    report.update(read_json(folder/'report.json'))
    ir.require(proc.returncode==0,'COMPILER_PROCESS_FAILED:'+str(proc.returncode))
    plan_path=folder/'compiled_backbone.json'
    with np.load(work/'compiled_inputs.npz',allow_pickle=False) as data:
        x,refs,approx,native_times=(data[n] for n in ('inputs','refs','approx','native'))
    report['post_compiler_memory']=memory_snapshot()
    report['compiler_process_isolated']=True
    report['cryptographic_memory_policy']={'client_bootstrap_precompute':False,'application_rotation_basis':'positive powers of two modulo slots','bootstrap_keys':'complete OpenFHE-generated set','client_release_before_encryption':True,'security_level':'HEStd_128_classic','scaling_mod_bits':50,'first_mod_bits':60,'bootstrap_budget':[4,4],'levels_after_bootstrap_requested':args.full_levels}
    print('NJHE03 POST COMPILER MEMORY',json.dumps(report['post_compiler_memory']),flush=True)
    if args.full_compile_only:
        report['status']='COMPILED_NOT_ENCRYPTED'; report['stage']='compile_only'; return
    if importlib.util.find_spec('openfhe') is None:
        report.update(status='BLOCKED_OPENFHE_UNAVAILABLE',stage='backend_preflight',error='OpenFHE Python bindings not installed for this interpreter; run with an environment supporting OpenFHE and local cached Qwen checkpoint.'); return
    try: import openfhe
    except Exception as e:
        report.update(status='BLOCKED_OPENFHE_IMPORT',stage='backend_preflight',error=str(e)); return
    report['stage']='encrypted_attempts'; write_json(folder/'report.json',report)
    # A failing plaintext polynomial oracle is already a compiler frontier.
    # Do not spend hours on cryptography for a known-invalid plan by default.
    if not report['polynomial_oracle_pass'] and not args.full_attempt_failed_oracle:
        report.update(status='FRONTIER_POLYNOMIAL_ACCURACY_FAIL',stage='polynomial_oracle',error='Full graph polynomial differential failed; see native_cases for the first diagnosed site.'); return
    plan=read_json(plan_path)
    report['stage']='context_profile_probe'; write_json(folder/'report.json',report)
    probes,selected=probe_context_profiles(args,plan,folder,work)
    report['context_profiles']=probes
    report['context_profile_selection']={'policy':'complete_grid_balanced_bootstrap_budget_first',
        'exclusions':[dict(profile=p,reason=memory_profile_exclusion(p)) for p in probes if memory_profile_exclusion(p) is not None],
        'note':'Rank is a memory heuristic; live bootstrap allocation and accuracy remain acceptance gates.'} if args.full_ckks_profile=='auto' else {'policy':'explicit_profile'}
    report['selected_context_profile']=selected
    if selected is None:
        report.update(status='FRONTIER_NO_COMPACT_CONTEXT',stage='context_profile_probe',
                      error='No secure context profile qualified outside the known bootstrap-memory failure family; see context_profiles and context_profile_selection.')
        return
    report['cryptographic_memory_policy'].update(
        scaling_mod_bits=selected['scaling_mod_bits'],first_mod_bits=selected['first_mod_bits'],
        ring_dimension=selected['ring_dimension'],bootstrap_budget=selected['bootstrap_budget'],levels_after_bootstrap_selected=selected['levels_after_bootstrap'],depth=selected['depth'])
    print('NJHE03 SELECTED CONTEXT PROFILE',json.dumps(selected),flush=True)
    report['stage']='encrypted_attempts'; write_json(folder/'report.json',report)
    def trial(size,phase):
        record={'batch_size':size,'phase':phase,'status':'FAIL'}; report['attempts'].append(record); write_json(folder/'report.json',report)
        with tempfile.TemporaryDirectory(prefix='njhe03-',dir=folder) as td:
            p=Path(td); np.savez(p/'inputs.npz',inputs=x,refs=refs,approx=approx)
            write_json(p/'config.json',dict(plan=str(plan_path.resolve()),weight_dir=str((work/'weights').resolve()),batch=size,prompt_offset=(len(report['attempts'])-1)%len(x),levels=selected['levels_after_bootstrap'],bootstrap_budget=selected['bootstrap_budget'],scaling_bits=selected['scaling_mod_bits'],expected_ring_dimension=selected['ring_dimension'],expected_depth=selected['depth'],bootstrap_scale=args.full_bootstrap_scale,rel_l2=args.full_rel_l2,cosine=args.full_cosine))
            log=folder/f'attempt-{len(report["attempts"]):03d}.log'; record['log']=str(log)
            t=time.perf_counter(); lowest_memory=memory_snapshot(); min_ram=lowest_memory['available_bytes']; limit=None
            with log.open('w',encoding='utf-8') as out:
                proc=subprocess.Popen([sys.executable,'-u','-m','tools.nanojev_he_qwen_smoke','--client',str(p)],stdout=out,stderr=subprocess.STDOUT)
                while proc.poll() is None:
                    mem=memory_snapshot()
                    if mem['available_bytes']<min_ram: lowest_memory=mem; min_ram=mem['available_bytes']
                    if min_ram<args.batch_ram_reserve_mib*1024**2: limit='RAM_RESERVE'
                    elif shutil.disk_usage(folder).free<args.full_disk_reserve_mib*1024**2: limit='DISK_RESERVE'
                    elif time.perf_counter()-t>=args.full_seconds: limit='TIME_BUDGET'
                    if limit: stop_tree(proc); break
                    time.sleep(.5)
            for key,file in [('client_frontier',p/'progress.json'),('worker_frontier',p/'public'/'worker_progress.json')]:
                if file.exists(): record[key]=read_json(file)
            record.update(elapsed_seconds=time.perf_counter()-t,minimum_available_ram_bytes=min_ram,lowest_memory_snapshot=lowest_memory,returncode=proc.returncode)
            if limit: record.update(status='LIMIT',reason=limit)
            elif (p/'result.json').exists():
                result=read_json(p/'result.json'); record.update(result=result,status='PASS' if result['all_accuracy_pass'] and proc.returncode==0 else 'ACCURACY_FAIL')
            else: record.update(status='BACKEND_FAIL',reason='SEE_ATTEMPT_LOG')
            print('NJHE03 ATTEMPT',size,record['status'],record.get('reason',''),record.get('worker_frontier',record.get('client_frontier','')),flush=True)
            write_json(folder/'report.json',report)
        return record
    lo=0; hi=None; n=1; failed=None
    while True:
        r=trial(n,'doubling')
        if r['status']!='PASS': failed=r; hi=n; break
        lo=n
        if n==args.full_batch_max: break
        n=min(n*2,args.full_batch_max)
    if failed and failed['status']=='LIMIT' and lo:
        while hi-lo>1:
            m=(hi+lo)//2; r=trial(m,'boundary_search')
            if r['status']=='PASS': lo=m
            elif r['status']=='LIMIT': hi=m
            else: failed=r; break
    confirmations=[]
    if lo:
        for _ in range(args.full_repeats):
            r=trial(lo,'confirmation')
            if r['status']!='PASS': failed=r; confirmations=[]; break
            confirmations.append(r['result'])
    report['batch_saturation']=dict(maximum_successful_batch=lo,maximum_confirmed_batch=lo if confirmations else 0,first_failed_batch=hi,boundary_status='LIMIT_BOUNDARY' if hi and failed and failed['status']=='LIMIT' else 'CEILING_REACHED' if hi is None else 'EXECUTION_OR_ACCURACY_FAILURE')
    if confirmations:
        names=('encryption_seconds','evaluation_seconds','decryption_seconds','end_to_end_seconds','keygen_seconds','worker_wall_seconds','worker_to_requester_ratio')
        baseline={k:statistics.median(r[k] for r in confirmations) for k in names}; baseline.update(batch_size=lo,requests_per_second=lo/baseline['end_to_end_seconds'],worker_requests_per_second=lo/baseline['evaluation_seconds'],native_single_request_mean_seconds=statistics.mean(native_times)); report['batch_saturation']['baseline']=baseline
        if failed and failed['status'] not in ('LIMIT',): report['status']='FULL_RUN_PASS_SATURATION_FAILURE'
        else: report['status']='PASS_FULL_ENCRYPTED_BACKBONE'
    elif failed: report['status']='FRONTIER_'+failed['status']
    else: report['status']='FRONTIER_UNCONFIRMED'
    report['stage']='complete'; report['private_key_sent_to_worker']=False; report['plaintext_activations_sent_to_worker']=False


def add_arguments(p):
    p.add_argument('--full-tokens',type=int,default=4)
    p.add_argument('--full-degree',type=int,default=31)
    p.add_argument('--full-levels',type=int,default=14)
    p.add_argument('--full-ckks-profile',choices=('auto','50','45','40','35'),default='auto',help='Auto probes the complete grid and prioritizes memory-oriented bootstrap budgets for secure ring <=65536; explicit profile uses original budget.')
    p.add_argument('--full-seconds',type=float,default=1800)
    p.add_argument('--full-batch-max',type=int,default=64)
    p.add_argument('--full-repeats',type=int,default=2)
    p.add_argument('--full-disk-reserve-mib',type=int,default=4096)
    p.add_argument('--full-bootstrap-scale',type=float,default=64.)
    p.add_argument('--full-rel-l2',type=float,default=.05)
    p.add_argument('--full-cosine',type=float,default=.995)
    p.add_argument('--full-attempt-failed-oracle',action='store_true',help='Research override: attempt real encrypted execution despite failed plaintext oracle; never waive final accuracy')
    p.add_argument('--full-compile-only',action='store_true')


def main():
    if len(sys.argv)==8 and sys.argv[1]=='--context-probe':
        from tools.nanojev_he_qwen_ckks import context_profile
        write_json(Path(sys.argv[7]),context_profile(*map(int,sys.argv[2:5]),budget=list(map(int,sys.argv[5:7]))))
        return 0
    if len(sys.argv)==4 and sys.argv[1]=='--worker': worker(Path(sys.argv[2]),Path(sys.argv[3])); return 0
    if len(sys.argv)==3 and sys.argv[1]=='--compile-stage': return compile_stage(Path(sys.argv[2]))
    if len(sys.argv)==3 and sys.argv[1]=='--client': return client(Path(sys.argv[2]))
    raise SystemExit('Run through tools.nanojev_he02_compiler_smoke --mode full-backbone')

if __name__=='__main__': sys.exit(main())
