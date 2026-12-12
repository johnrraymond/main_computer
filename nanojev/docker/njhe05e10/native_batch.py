"""Actual FP32 GPU batch-two comparator; same post-RoPE Q/K/V scope as E8."""
import argparse, hashlib, math, statistics, sys, time
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent/x) for x in ('njhe05e2','njhe05e','njhe05')]
import numpy as np
from bench_common import save, load, require
from attention_math import prepare_qkv, reference


def run(f,report):
    import torch
    require(torch.cuda.is_available() and torch.cuda.get_device_capability(0)==(8,6),'GPU_SCOPE')
    torch.backends.cuda.matmul.allow_tf32=False
    plan=load(f/'plan.json'); W={k:np.load(f/'weights'/('layers.0.'+k+'.npy'),allow_pickle=False).astype(np.float64) for k in ('q_norm','k_norm')}
    rows=[]
    with np.load(f/'fixtures.npz',allow_pickle=False) as z, torch.inference_mode():
        for offsets in ((0,1),(1,0)):
            requests=[]; want=[]; hashes=[]
            for o in offsets:
                raw={k:z[k][o] for k in ('q','k','v')}; q,k,v=prepare_qkv(raw,W,plan['theta'],plan['eps']); _,_,c=reference(q,k,v)
                ref=z['attn'][o]; require(float(np.linalg.norm(c.reshape(4,2048)-ref)/np.linalg.norm(ref))<=1e-4,'NATIVE_REFERENCE_GATE')
                requests.append((q,k,v)); want.append(c); hashes.append(hashlib.sha256(b''.join(np.ascontiguousarray(raw[name]).tobytes() for name in ('q','k','v'))).hexdigest())
            qt,kt,vt=[torch.as_tensor(np.stack([r[i].transpose(1,0,2) for r in requests]),dtype=torch.float32,device='cuda') for i in range(3)]
            mask=torch.ones((4,4),dtype=torch.bool,device='cuda').tril()
            def eager(): return torch.softmax((qt@kt.transpose(-1,-2)/math.sqrt(128)).masked_fill(~mask,float('-inf')),dim=-1)@vt
            y=eager().transpose(1,2).cpu().numpy(); errors=[float(np.linalg.norm(x-c)/np.linalg.norm(c)) for x,c in zip(y,want)]; require(all(e<=1e-4 for e in errors),'NATIVE_BATCH_ACCURACY')
            for _ in range(20): eager()
            torch.cuda.synchronize(); wall=[]; events=[]
            for _ in range(50):
                st=torch.cuda.Event(enable_timing=True); en=torch.cuda.Event(enable_timing=True)
                t=time.perf_counter(); st.record(); eager(); en.record(); torch.cuda.synchronize(); wall.append(time.perf_counter()-t); events.append(st.elapsed_time(en)/1000)
            rows.append(dict(offsets=list(offsets),input_sha256s=hashes,eager=dict(wall_seconds=statistics.median(wall),cuda_event_seconds=statistics.median(events),wall_samples=wall,event_samples=events,per_request_relative_l2=errors)))
    save(report,dict(status='PASS_NATIVE_BATCH_ATTENTION',scope='resident post-RoPE Q,K,V to causal attention context, actual batch two',precision='FP32',gpu=torch.cuda.get_device_name(0),rows=rows))

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--fixture',required=True); p.add_argument('--report',required=True); a=p.parse_args(); run(Path(a.fixture),Path(a.report))
