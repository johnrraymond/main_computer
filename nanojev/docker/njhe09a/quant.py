"""Native integer linear arithmetic candidates; not an encrypted implementation."""
from contextlib import contextmanager
import math

CANDIDATES=('w8a8-dynamic','w8a8-fixed','w4a8-fixed','torchao-w4a16')

def accumulator_bound(k,wb,ab=8):
    if k<1 or not 2<=wb<=8 or not 2<=ab<=8:raise ValueError('INTEGER_BOUND')
    b=k*((1<<(wb-1))-1)*((1<<(ab-1))-1)
    return dict(absolute_bound=b,signed_bits=b.bit_length()+1,minimum_centered_plaintext_modulus=2*b+1,int32_safe=b<2**31)

def linear_sites(model):
    import torch
    # Quantize only real decoder linears. Keep embeddings, RMSNorm, tied
    # vocabulary weights, donor and all nonlinear/attention code unchanged.
    sites=[]
    for i,layer in enumerate(model.model.layers):
        for name,m in layer.named_modules():
            if isinstance(m,torch.nn.Linear):
                if not name or m.bias is not None:raise ValueError('UNEXPECTED_LINEAR_ABI')
                sites.append((f'{i}.{name}',layer,name,m))
    if len(sites)!=28*7:raise ValueError(f'QWEN_LINEAR_COVERAGE:{len(sites)}')
    return sites

def integer_linear(x,qw,ws,scale=None):
    import torch
    # True integer GEMM (no float fallback). Dynamic scales are a native-only
    # comparator. Fixed scales are public after calibration on separate inputs.
    shape=x.shape;flat=x.reshape(-1,shape[-1]).float()
    if scale is None:scale=flat.abs().amax(1,keepdim=True).clamp_min(1e-12)/127
    q=(flat/scale).round().clamp(-127,127).to(torch.int8)
    n=q.shape[0];pad=(-n)%8
    if n+pad<16:pad=16-n
    if pad:q=torch.nn.functional.pad(q,(0,0,0,pad))
    # Private PyTorch op, unavailable kernels are BLOCKED, never simulated.
    result=torch._int_mm(q.contiguous(),qw)[:n]
    if result.dtype!=torch.int32:raise ValueError('INTEGER_ACCUMULATOR_DTYPE')
    return (result.float()*scale*ws).reshape(*shape[:-1],qw.shape[1]).to(torch.float16)

@contextmanager
def calibration(sites):
    ranges={};handles=[]
    def hook(name):
        def f(m,args):
            v=args[0].detach().abs().amax().float()
            ranges[name]=torch.maximum(ranges[name],v) if name in ranges else v
        return f
    import torch
    try:
        for name,_,_,m in sites:handles.append(m.register_forward_pre_hook(hook(name)))
        yield ranges
    finally:
        for h in handles:h.remove()

def fixed_scales(ranges,sites,headroom=1.25):
    if set(ranges)!={n for n,*_ in sites}:raise ValueError('CALIBRATION_COVERAGE')
    out={n:max(float(v.item())*headroom/127,1e-12) for n,v in ranges.items()}
    if not all(math.isfinite(v) and v>0 for v in out.values()):raise ValueError('NONFINITE_SCALE')
    return out

@contextmanager
def install(sites,kind,scales):
    import torch
    if kind not in CANDIDATES:raise ValueError('UNKNOWN_QUANTIZATION')
    originals=[];stats={};audit={};clip={};seen={};checking=[False]
    try:
        if kind=='torchao-w4a16':
            from torchao.quantization import Int4WeightOnlyConfig,quantize_
            # Isolated copies; restore original parameter objects on all exits.
            for name,_,_,m in sites:
                originals.append((m,m.forward,m.weight));quantize_(m,Int4WeightOnlyConfig(group_size=128,set_inductor_config=False))
                if type(m.weight) is torch.nn.Parameter and m.weight.dtype==torch.float32:raise ValueError('TORCHAO_UNCHANGED_WEIGHT:'+name)
            audit['kernel']='torchao_int4_weight_only';audit['he_transfer']='NOT_FIXED_INTEGER_ARITHMETIC'
        else:
            wb=4 if kind.startswith('w4') else 8;limit=(1<<(wb-1))-1
            if not callable(getattr(torch,'_int_mm',None)):raise ValueError('CUDA_INT_MM_UNAVAILABLE')
            audit['kernel']='torch._int_mm';audit['weight_bits']=wb;audit['activation_bits']=8;audit['he_transfer']='FIXED_PUBLIC_SCALE_CANDIDATE' if kind.endswith('fixed') else 'NATIVE_ONLY_SECRET_DEPENDENT_SCALE'
            for name,_,_,m in sites:
                w=m.weight.detach().float();ws=w.abs().amax(1).clamp_min(1e-12)/limit
                qw=(w/ws[:,None]).round().clamp(-limit,limit).to(torch.int8).t().contiguous();del w
                # The INT4 candidate still uses int8 storage/kernel; no claim
                # of a packed INT4 speedup. This screens accuracy and bounds.
                bound=accumulator_bound(qw.shape[0],wb)
                if not bound['int32_safe']:raise ValueError('ACCUMULATOR_OVERFLOW')
                scale=scales[name] if kind.endswith('fixed') else None
                def forward(x,_q=qw,_w=ws,_s=scale,_n=name):
                    if checking[0] and _s is not None:
                        c=(x.detach().abs()>127*_s).sum();clip[_n]=clip.get(_n,0)+c;seen[_n]=seen.get(_n,0)+x.numel()
                    return integer_linear(x,_q,_w,_s)
                originals.append((m,m.forward,m.weight));m.forward=forward
                stats[name]=dict(**bound,weight_integer_bytes=qw.numel(),weight_scale_bytes=ws.numel()*ws.element_size(),public_activation_scale=scale)
        yield dict(audit=audit,sites=stats,clip=clip,seen=seen,checking=checking)
    finally:
        for m,f,w in reversed(originals):m.forward=f;m.weight=w
