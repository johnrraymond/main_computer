"""Match the isolated encrypted scope, not an entire transformer block."""
import argparse, hashlib, math, statistics, sys, time
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent/x) for x in ('njhe05e4','njhe05e2','njhe05e','njhe05')]
from bench_common import save, load, require
from attention_math import prepare_qkv, reference
from depth_math import METHODS, approximate_depth
import numpy as np

def run(f,report):
    import torch
    import torch.nn.functional as F
    require(torch.cuda.is_available() and torch.cuda.get_device_capability(0)==(8,6),'GPU_SCOPE')
    torch.backends.cuda.matmul.allow_tf32=False
    plan=load(f/'plan.json'); W={k:np.load(f/'weights'/('layers.0.'+k+'.npy'),allow_pickle=False).astype(np.float64) for k in ('q_norm','k_norm')}
    rows=[]
    with np.load(f/'fixtures.npz',allow_pickle=False) as z, torch.inference_mode():
        for o in (0,1):
            raw={k:z[k][o] for k in ('q','k','v')}; q,k,v=prepare_qkv(raw,W,plan['theta'],plan['eps']); s,p,c=reference(q,k,v)
            ref=z['attn'][o]; err=float(np.linalg.norm(c.reshape(4,2048)-ref)/np.linalg.norm(ref)); require(err<=1e-4,'NATIVE_REFERENCE_GATE')
            # Resident post-RoPE Q/K/V, same causal 16-head, four-token scope.
            qt,kt,vt=[torch.as_tensor(x.transpose(1,0,2).copy(),dtype=torch.float32,device='cuda').unsqueeze(0) for x in (q,k,v)]
            mask=torch.ones((4,4),dtype=torch.bool,device='cuda').tril()
            def eager(): return torch.softmax((qt@kt.transpose(-1,-2)/math.sqrt(128)).masked_fill(~mask,float('-inf')),dim=-1)@vt
            def sdpa(): return F.scaled_dot_product_attention(qt,kt,vt,is_causal=True,dropout_p=0.)
            def timed(fn):
                y=fn().squeeze(0).transpose(0,1).cpu().numpy(); delta=float(np.linalg.norm(y-c)/np.linalg.norm(c)); require(delta<=1e-4,'NATIVE_ATTENTION_ACCURACY')
                for _ in range(20): fn()
                torch.cuda.synchronize(); wall=[]; events=[]
                for _ in range(50):
                    st=torch.cuda.Event(enable_timing=True); en=torch.cuda.Event(enable_timing=True)
                    t=time.perf_counter(); st.record(); fn(); en.record(); torch.cuda.synchronize(); wall.append(time.perf_counter()-t); events.append(st.elapsed_time(en)/1000)
                return dict(wall_seconds=statistics.median(wall),cuda_event_seconds=statistics.median(events),wall_samples=wall,event_samples=events,relative_l2=delta)
            preflight={}
            for method in METHODS:
                try:
                    pp,domains=approximate_depth(s,method); error=float(np.max(np.abs(pp-p))); preflight[method]=dict(accepted=error<=.001,probability_max_abs_error=error,domains=domains)
                except ValueError as exc: preflight[method]=dict(accepted=False,error=str(exc))
            eager_result=timed(eager)
            try: sdpa_result=timed(sdpa)
            except RuntimeError as exc: sdpa_result=dict(status='UNAVAILABLE',error=str(exc))
            rows.append(dict(offset=o,eager=eager_result,sdpa=sdpa_result,preflight=preflight,public_score_max=float(np.abs(s).max()),input_sha256=hashlib.sha256(b''.join(np.ascontiguousarray(raw[name]).tobytes() for name in ('q','k','v'))).hexdigest()))
    save(report,dict(status='PASS_NATIVE_ATTENTION',scope='resident post-head-normalization/RoPE Q,K,V to causal attention context; one request, 4 tokens, 16 query heads',precision='FP32',gpu=torch.cuda.get_device_name(0),rows=rows))

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--fixture',required=True); p.add_argument('--report',required=True); a=p.parse_args(); run(Path(a.fixture),Path(a.report))
