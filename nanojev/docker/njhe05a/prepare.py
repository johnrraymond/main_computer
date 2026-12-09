"""Native reference from the pinned model, two real prompts, identical scopes."""
import sys, argparse, time, statistics
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'njhe05'))
from bench_common import *

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',required=True); p.add_argument('--checkpoint',required=True); p.add_argument('--plan',required=True); p.add_argument('--scratch',required=True); p.add_argument('--report',required=True); a=p.parse_args()
    import numpy as np, torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    sys.path.insert(0,str(Path(a.root)/'nanojev')); from tools import nanojev_he_qwen_compiler as ir
    plan=load(a.plan); s=Path(a.scratch); ck=Path(a.checkpoint)
    require(ck.name==REVISION and plan['revision']==REVISION and len(plan['nodes'])==365,'PINNED_SCOPE')
    require(torch.cuda.is_available() and torch.cuda.get_device_capability(0)==(8,6),'GPU_SCOPE')
    torch.backends.cuda.matmul.allow_tf32=False
    m=AutoModelForCausalLM.from_pretrained(str(ck),local_files_only=True,trust_remote_code=False,torch_dtype=torch.float32,attn_implementation='eager').eval().requires_grad_(False)
    require(sum(p.numel() for p in m.parameters())==596049920,'MODEL_SIZE')
    layer=m.model.layers[0]; norm=layer.input_layernorm; q=layer.self_attn.q_proj
    wd=s/'weights'; wd.mkdir()
    for node,mod in zip(plan['nodes'][:2],(norm,q)):
        w=mod.weight.detach().float().cpu().numpy(); key=node['weight']; require(ir.weight_digest(w)==plan['weights'][key]['sha256'],'WEIGHT_DIGEST'); np.save(wd/(key+'.npy'),w,allow_pickle=False)
    tok=AutoTokenizer.from_pretrained(str(ck),local_files_only=True,trust_remote_code=False)
    ids=torch.cat([tok(text,add_special_tokens=False,return_tensors='pt')['input_ids'][:,:4] for text in PROMPTS]); require(tuple(ids.shape)==(2,4),'TOKEN_SCOPE')
    m=m.to('cuda'); ids=ids.to('cuda'); torch.cuda.synchronize()
    def timed(fn):
        for _ in range(5): fn()
        torch.cuda.synchronize(); ts=[]; ev=[]
        for _ in range(11):
            start=torch.cuda.Event(enable_timing=True); end=torch.cuda.Event(enable_timing=True); t=time.perf_counter(); start.record(); y=fn(); end.record(); torch.cuda.synchronize(); ts.append(time.perf_counter()-t); ev.append(start.elapsed_time(end)/1000)
        return dict(wall_seconds=statistics.median(ts),cuda_event_seconds=statistics.median(ev),wall_samples=ts,event_samples=ev)
    with torch.inference_mode():
        x=m.model.embed_tokens(ids); n=norm(x); y=q(n)
        rows=[]
        for i in range(2):
            z=x[i:i+1]; h=n[i:i+1]
            rows.append(dict(offset=i,norm=timed(lambda:norm(z)),q=timed(lambda:q(h)),chain=timed(lambda:q(norm(z))),full=timed(lambda:m.model(inputs_embeds=z,use_cache=False,return_dict=True).last_hidden_state)))
        np.savez(s/'fixtures.npz',embeddings=x.cpu().numpy(),first_norm=n.cpu().numpy(),query=y.cpu().numpy())
    save(s/'plan.json',plan)
    save(a.report,dict(status='PASS_NATIVE',plan_sha256=ir.digest(plan),gpu=torch.cuda.get_device_name(0),checkpoint_file_bytes=sum(f.stat().st_size for f in ck.glob('*.safetensors')),precision='FP32',rows=rows,native_device_used_bytes=int(torch.cuda.mem_get_info()[1]-torch.cuda.mem_get_info()[0])))
if __name__=='__main__': main()
