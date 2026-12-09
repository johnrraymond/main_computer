"""Full pinned Qwen backbone on the host GPU; prepares public fixture and weights."""
import argparse
import gc
from pathlib import Path
import shutil
import statistics
import sys
import time

from bench_common import *

def gpu_used(torch):
    free, total = torch.cuda.mem_get_info()
    return int(total-free)

def benchmark(model, embeddings, refs, max_batch, torch):
    import numpy as np
    rows = []
    for batch in range(1, max_batch+1):
        try:
            torch.cuda.synchronize(); torch.cuda.reset_peak_memory_stats()
            by_offset={}; peak=gpu_used(torch)
            for offset in (0,1):
                ids=(torch.arange(batch,device='cuda')+offset)%embeddings.shape[0]
                x=embeddings[ids]
                with torch.inference_mode():
                    for _ in range(2):
                        y=model.model(inputs_embeds=x,use_cache=False,return_dict=True).last_hidden_state
                    torch.cuda.synchronize(); ts=[]
                    for _ in range(5):
                        t=time.perf_counter()
                        y=model.model(inputs_embeds=x,use_cache=False,return_dict=True).last_hidden_state
                        torch.cuda.synchronize(); ts.append(time.perf_counter()-t)
                        peak=max(peak,gpu_used(torch))
                    out=y.detach().float().cpu().numpy()
                ref=refs[(np.arange(batch)+offset)%len(refs)]
                m=accuracy(out,ref); require(m['accepted'],'NATIVE_BATCH_DIFFERENTIAL')
                med=statistics.median(ts)
                by_offset[str(offset)]=dict(median_worker_seconds=med,samples_seconds=ts,requests_per_second=batch/med,accuracy=m)
                del x,y,out
            rows.append(dict(batch=batch,status='PASS',**by_offset['0'],by_offset=by_offset,
                             peak_torch_allocated_bytes=int(torch.cuda.max_memory_allocated()),
                             peak_torch_reserved_bytes=int(torch.cuda.max_memory_reserved()),
                             sampled_gpu_device_used_bytes=peak))
        except torch.cuda.OutOfMemoryError as exc:
            rows.append(dict(batch=batch,status='GPU_OOM',error=str(exc)))
            gc.collect(); torch.cuda.empty_cache(); break
    return rows

def node_profile(model,plan,embeddings,torch):
    """Separate CUDA-event profile: exact corresponding native modules only.
    Do not time attention or residual nodes with nonmatching module boundaries.
    """
    modules={}; mapping={'.q':'q_proj','.k':'k_proj','.v':'v_proj','.o':'o_proj','.gate':'gate_proj','.up':'up_proj','.down':'down_proj'}
    for n in plan['nodes']:
        name=n['out']
        if name=='output': modules[name]=model.model.norm; continue
        if n['op'] not in ('linear','rms'): continue
        _,i,suffix=name.split('.'); layer=model.model.layers[int(i)]
        if suffix=='pre_attn': modules[name]=layer.input_layernorm
        elif suffix=='pre_mlp': modules[name]=layer.post_attention_layernorm
        elif '.'+suffix in mapping:
            owner=layer.self_attn if suffix in ('q','k','v','o') else layer.mlp
            modules[name]=getattr(owner,mapping['.'+suffix])
    result={}
    for offset in (0,1):
        samples={k:[] for k in modules}; handles=[]; start={}; finish={}
        def before(k):
            def f(_m,_args): start[k]=torch.cuda.Event(enable_timing=True); start[k].record()
            return f
        def after(k):
            def f(_m,_args,_out): finish[k]=torch.cuda.Event(enable_timing=True); finish[k].record()
            return f
        try:
            for k,m in modules.items(): handles += [m.register_forward_pre_hook(before(k)),m.register_forward_hook(after(k))]
            with torch.inference_mode():
                for _ in range(3):
                    start.clear(); finish.clear()
                    model.model(inputs_embeds=embeddings[offset:offset+1],use_cache=False,return_dict=True)
                    torch.cuda.synchronize()
                    require(set(start)==set(modules)==set(finish),'NATIVE_NODE_PROFILE_COVERAGE')
                    for k in modules: samples[k].append(start[k].elapsed_time(finish[k])/1000)
            result[str(offset)]={k:statistics.median(v) for k,v in samples.items()}
        finally:
            for h in handles: h.remove()
    return result

def checkpoint_storage(files):
    counts={}
    for f in files:
        with f.open('rb') as h:
            n=int.from_bytes(h.read(8),'little'); require(0<n<100*1024**2,'SAFETENSORS_HEADER_SIZE')
            header=json.loads(h.read(n))
        for k,v in header.items():
            if k=='__metadata__': continue
            dt=v['dtype']; start,end=v['data_offsets']; counts[dt]=counts.get(dt,0)+(end-start)
    return counts

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',required=True); p.add_argument('--report',required=True); p.add_argument('--scratch',required=True); p.add_argument('--plan',required=True); p.add_argument('--checkpoint'); p.add_argument('--batch-max',type=int,default=8); p.add_argument('--native-max',type=int,default=32)
    a=p.parse_args(); report=Path(a.report); scratch=Path(a.scratch)
    sys.path.insert(0, str(Path(a.root)/'nanojev'))
    import numpy as np
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from huggingface_hub import snapshot_download
    from tools import nanojev_he_qwen_compiler as ir
    require(torch.cuda.is_available(),'HOST_CUDA_TORCH_UNAVAILABLE')
    require(torch.cuda.get_device_capability(0)==(8,6),'GPU_ARCHITECTURE_NOT_QUALIFIED')
    torch.backends.cuda.matmul.allow_tf32=False
    torch.backends.cudnn.allow_tf32=False
    ckpt=Path(a.checkpoint or snapshot_download(MODEL,revision=REVISION,local_files_only=True))
    require(ckpt.name==REVISION,'CHECKPOINT_REVISION_PATH_MISMATCH')
    weight_files=list(ckpt.glob('*.safetensors'))
    require(weight_files,'PINNED_CHECKPOINT_WEIGHTS_MISSING')
    plan=load(a.plan)
    require(plan['revision']==REVISION and plan['model_id']==MODEL and plan['sequence_tokens']==TOKENS and plan['layers']==28 and len(plan['nodes'])==365,'ACCEPTED_PLAN_SCOPE_MISMATCH')
    require(shutil.disk_usage(scratch).free >= 6*1024**3,'INSUFFICIENT_DISK_FOR_PUBLIC_WEIGHT_EXPORT')
    r=dict(status='RUNNING', model=MODEL, revision=REVISION, plan_sha256=ir.digest(plan), checkpoint_file_bytes=sum(f.stat().st_size for f in weight_files),
           gpu=torch.cuda.get_device_name(0), torch_version=torch.__version__, gpu_total_bytes=int(torch.cuda.get_device_properties(0).total_memory),
           tokens=TOKENS, precision='FP32', scope='28 decoder blocks + final norm; embeddings outside timed worker; no vocabulary projection', batches=[])
    save(report,r)
    t_load=time.perf_counter()
    model=AutoModelForCausalLM.from_pretrained(str(ckpt), local_files_only=True, trust_remote_code=False, torch_dtype=torch.float32, attn_implementation='eager').eval().requires_grad_(False)
    r['native_cpu_model_load_seconds']=time.perf_counter()-t_load
    tok=AutoTokenizer.from_pretrained(str(ckpt),local_files_only=True,trust_remote_code=False)
    shape_plan,weights=ir.compile_backbone(model,sequence_tokens=TOKENS,degree=plan['degree'])
    for k in ('schema','hidden','head_dim','q_heads','kv_heads','intermediate','layers','sequence_tokens','nodes','weights','eps','theta'):
        require(shape_plan[k]==plan[k], 'PLAN_CHECKPOINT_MISMATCH:'+k)
    r['model_parameter_count']=sum(p.numel() for p in model.parameters()); r['decoder_parameter_count']=sum(w.size for w in weights.values())
    require(r['model_parameter_count']==596049920 and r['decoder_parameter_count']==440467456,'PARAMETER_COUNT_MISMATCH')
    r['checkpoint_tensor_bytes_by_dtype']=checkpoint_storage(weight_files)
    r['raw_model_fp32_bytes']=r['model_parameter_count']*4; r['decoder_fp32_bytes']=r['decoder_parameter_count']*4
    wd=scratch/'weights'; wd.mkdir()
    for k,w in weights.items():
        np.save(wd/(k+'.npy'),w,allow_pickle=False)
    del weights
    gc.collect()
    save(scratch/'plan.json',plan)
    t_load=time.perf_counter(); model=model.to('cuda'); torch.cuda.synchronize(); r['native_gpu_model_transfer_seconds']=time.perf_counter()-t_load
    ids=torch.cat([tok(s,add_special_tokens=False,return_tensors='pt')['input_ids'][:,:TOKENS] for s in PROMPTS]).to('cuda')
    require(tuple(ids.shape)==(2,TOKENS) and not torch.equal(ids[0],ids[1]),'FIXTURE_TOKEN_SHAPE')
    with torch.inference_mode():
        x=model.model.embed_tokens(ids)
        refs=model.model(inputs_embeds=x,use_cache=False,return_dict=True).last_hidden_state.detach().float().cpu().numpy()
        # Independent diagnostic for the actual first graph node, not a surrogate full pass.
        first=model.model.layers[0].input_layernorm(x).detach().float().cpu().numpy()
    np.savez(scratch/'fixtures.npz', embeddings=x.detach().float().cpu().numpy(), reference=refs, first_norm=first)
    r['batches']=benchmark(model,x,refs,max(a.batch_max,a.native_max),torch)
    save(report,r)
    try: r['native_node_cuda_event_seconds_batch1']=node_profile(model,plan,x,torch)
    except (RuntimeError,ValueError) as exc: r['native_node_profile_error']=repr(exc)
    r['max_native_batch_observed']=max((v['batch'] for v in r['batches'] if v['status']=='PASS'),default=0)
    r['native_boundary']='GPU_OOM' if r['batches'][-1]['status']=='GPU_OOM' else 'CONFIGURED_CEILING_NOT_SATURATION'
    require(r['max_native_batch_observed']>=1,'NATIVE_BASELINE_FAILED')
    # Preserve the FP32 numerical reference; also time the actual checkpoint
    # precision if it is uniform and supported on the device.
    dtype_map={'BF16':torch.bfloat16,'F16':torch.float16,'F32':torch.float32}
    types=set(r['checkpoint_tensor_bytes_by_dtype'])
    if len(types)==1 and next(iter(types)) in dtype_map:
        dt=next(iter(types)); r['checkpoint_precision']=dt
        if dt=='F32': r['checkpoint_precision_benchmark']={'status':'PASS','batches':r['batches']}
        elif dt=='BF16' and not torch.cuda.is_bf16_supported():
            r['checkpoint_precision_benchmark']={'status':'BLOCKED_DEVICE_DTYPE'}
        else:
            try:
                model.to(dtype=dtype_map[dt]); x=x.to(dtype=dtype_map[dt]); torch.cuda.empty_cache()
                rows=benchmark(model,x,refs,max(a.batch_max,a.native_max),torch)
                r['checkpoint_precision_benchmark']={'status':'PASS' if rows and rows[0]['status']=='PASS' else 'FRONTIER','batches':rows}
            except (RuntimeError,ValueError) as exc:
                r['checkpoint_precision_benchmark']={'status':'FRONTIER','error':repr(exc)}
    else: r['checkpoint_precision_benchmark']={'status':'MIXED_OR_UNSUPPORTED_CHECKPOINT_PRECISION'}
    try:
        import psutil
        pinfo=psutil.Process().memory_info()
        r['native_process_rss_bytes_at_end']=int(pinfo.rss)
        r['native_process_peak_working_set_bytes']=getattr(pinfo,'peak_wset',None)
    except ImportError: pass
    r['status']='PASS_NATIVE_FULL'; save(report,r); print('NJHE05 NATIVE',r['max_native_batch_observed'],r['native_boundary'],flush=True)

if __name__=='__main__': main()
