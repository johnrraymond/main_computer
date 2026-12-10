"""Pinned native fixture, weights and public-domain preflight for a full first block."""
import argparse, sys, time, statistics
from pathlib import Path
HERE=Path(__file__).resolve().parent; sys.path.insert(0,str(HERE.parent/'njhe05'))
from bench_common import require, save, load, REVISION, PROMPTS
from block_math import *

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',required=True); p.add_argument('--checkpoint',required=True); p.add_argument('--plan',required=True); p.add_argument('--scratch',required=True); p.add_argument('--report',required=True); a=p.parse_args()
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    sys.path.insert(0,str(Path(a.root)/'nanojev')); from tools import nanojev_he_qwen_compiler as ir
    plan=load(a.plan); ck=Path(a.checkpoint); scratch=Path(a.scratch); require(ck.name==REVISION and plan['revision']==REVISION and len(plan['nodes'])==365,'PINNED_SCOPE')
    require(torch.cuda.is_available() and torch.cuda.get_device_capability(0)==(8,6),'GPU_SCOPE'); torch.backends.cuda.matmul.allow_tf32=False
    m=AutoModelForCausalLM.from_pretrained(str(ck),local_files_only=True,trust_remote_code=False,torch_dtype=torch.float32,attn_implementation='eager').eval().requires_grad_(False)
    require(sum(p.numel() for p in m.parameters())==596049920,'MODEL_SIZE'); L=m.model.layers[0]; A=L.self_attn; M=L.mlp
    modules={'input_layernorm':L.input_layernorm,'q_proj':A.q_proj,'k_proj':A.k_proj,'v_proj':A.v_proj,'q_norm':A.q_norm,'k_norm':A.k_norm,'o_proj':A.o_proj,'post_attention_layernorm':L.post_attention_layernorm,'gate_proj':M.gate_proj,'up_proj':M.up_proj,'down_proj':M.down_proj}
    wd=scratch/'weights'; wd.mkdir(); W={}
    for name,mod in modules.items():
        w=mod.weight.detach().float().cpu().numpy(); key='layers.0.'+name; require(ir.weight_digest(w)==plan['weights'][key]['sha256'],'WEIGHT_DIGEST:'+key); np.save(wd/(key+'.npy'),w,allow_pickle=False); W[name]=w.astype(np.float64)
    tok=AutoTokenizer.from_pretrained(str(ck),local_files_only=True,trust_remote_code=False)
    ids=torch.cat([tok(t,add_special_tokens=False,return_tensors='pt')['input_ids'][:,:4] for t in PROMPTS]); require(tuple(ids.shape)==(2,4),'TOKEN_SCOPE')
    m=m.to('cuda'); ids=ids.to('cuda'); torch.cuda.synchronize()
    def timed(fn):
        for _ in range(3): fn()
        torch.cuda.synchronize(); wall=[]; events=[]
        for _ in range(7):
            st=torch.cuda.Event(enable_timing=True); en=torch.cuda.Event(enable_timing=True); t=time.perf_counter(); st.record(); fn(); en.record(); torch.cuda.synchronize(); wall.append(time.perf_counter()-t); events.append(st.elapsed_time(en)/1000)
        return dict(wall_seconds=statistics.median(wall),cuda_event_seconds=statistics.median(events),wall_samples=wall,event_samples=events)
    rows=[]; vals={k:[] for k in ('embedding',)+NODES}; domains=[]
    with torch.inference_mode():
        for offset in range(2):
            v={}; layer_call={}; handles=[]
            def tensor(x): return x[0] if isinstance(x,(tuple,list)) else x
            def capture(k,x):
                a=tensor(x); require(tuple(a.shape[:2])==(1,4),'NATIVE_SHAPE:'+k); v[k]=a.detach().float().cpu().numpy()[0].copy()
            def layer_in(mod,args,kwargs):
                layer_call.update(args=args,kwargs=kwargs); x=args[0] if args else kwargs['hidden_states']; capture('embedding',x)
            handles.append(L.register_forward_pre_hook(layer_in,with_kwargs=True))
            for k,mod in [('pre_attn',L.input_layernorm),('q',A.q_proj),('k',A.k_proj),('v',A.v_proj),('o',A.o_proj),('pre_mlp',L.post_attention_layernorm),('gate',M.gate_proj),('up',M.up_proj),('down',M.down_proj),('residual2',L)]:
                handles.append(mod.register_forward_hook(lambda mod,args,out,k=k:capture(k,out)))
            for k,mod in [('attn',A.o_proj),('residual1',L.post_attention_layernorm),('gated',M.down_proj)]:
                handles.append(mod.register_forward_pre_hook(lambda mod,args,k=k:capture(k,args[0])))
            try: m.model(input_ids=ids[offset:offset+1],use_cache=False,return_dict=True)
            finally:
                for h in handles: h.remove()
            require(set(v)==set(vals),'NATIVE_REFERENCE_SCOPE'); x=layer_call['args'][0] if layer_call['args'] else layer_call['kwargs']['hidden_states']
            def qkv():
                h=L.input_layernorm(x); return A.q_proj(h),A.k_proj(h),A.v_proj(h)
            rows.append(dict(offset=offset,qkv=timed(qkv),block=timed(lambda:L(*layer_call['args'],**layer_call['kwargs']))))
            for k in vals: vals[k].append(v[k])
            # Public fixture validation only, not a worker-side secret branch.
            def check_norm(name,x,spec):
                z=np.mean(x.astype(np.float64)**2,axis=-1)+plan['eps']; return dict(node=name,minimum=float(z.min()),maximum=float(z.max()),lo=spec['raw_lo'],hi=spec['raw_hi'],accepted=bool(np.all((z>=spec['raw_lo'])&(z<=spec['raw_hi']))))
            checks=[check_norm('pre_attn',v['embedding'],norm_spec(plan,'layers.0.pre_attn.token',TILE)),check_norm('pre_mlp',v['residual1'],norm_spec(plan,'layers.0.pre_mlp.token',TILE))]
            heads={}
            for kind,n in [('q',16),('k',8)]:
                xh=v[kind].astype(np.float64).reshape(4,n,HEAD); y=xh/np.sqrt(np.mean(xh*xh,axis=-1,keepdims=True)+plan['eps'])*W[kind+'_norm']; c,s=rope_coeff(plan['theta']); c=c.reshape(WIDTH,LANES)[:HEAD,:4].T; s=s.reshape(WIDTH,LANES)[:HEAD,:4].T
                heads[kind]=y*c[:,None,:]+np.roll(y,-HEAD//2,axis=-1)*s[:,None,:]
                for h in range(n): checks.append(check_norm(f'{kind}head{h}',xh[:,h],norm_spec(plan,f'layers.0.attn.{kind}norm.head{h}',HEAD)))
            scores=np.einsum('thd,shd->hts',heads['q'],np.repeat(heads['k'],2,axis=1))/math.sqrt(HEAD); valid=np.abs(scores)<=SCORE_LIMIT
            ptrue=np.exp(np.where(np.tril(np.ones((4,4))),scores,-np.inf)-np.max(np.where(np.tril(np.ones((4,4))),scores,-np.inf),axis=-1,keepdims=True)); ptrue/=ptrue.sum(axis=-1,keepdims=True); pp=softmax_numpy(scores); soft_err=float(np.max(np.abs(pp-ptrue)))
            checks.append(dict(node='softmax',max_abs_score=float(np.max(np.abs(scores))),bound=SCORE_LIMIT,plaintext_approximation_max_abs_error=soft_err,accepted=bool(np.all(valid) and soft_err<=.001)))
            g=plan['polynomial_ranges']['layers.0.gated']; checks.append(dict(node='silu',minimum=float(v['gate'].min()),maximum=float(v['gate'].max()),lo=g['lo'],hi=g['hi'],accepted=bool(np.all((v['gate']>=g['lo'])&(v['gate']<=g['hi'])))))
            domains.append(dict(offset=offset,checks=checks,prefix_accepted=checks[0]['accepted'],block_accepted=all(c['accepted'] for c in checks)))
    np.savez(scratch/'fixtures.npz',**{k:np.stack(v) for k,v in vals.items()}); save(scratch/'plan.json',plan)
    save(a.report,dict(status='PASS_NATIVE',plan_sha256=ir.digest(plan),gpu=torch.cuda.get_device_name(0),checkpoint_file_bytes=sum(f.stat().st_size for f in ck.glob('*.safetensors')),precision='FP32',rows=rows,public_fixture_domains=domains,native_device_used_bytes=int(torch.cuda.mem_get_info()[1]-torch.cuda.mem_get_info()[0])))
if __name__=='__main__': main()
