"""Shape-specialized Qwen3 dense backbone compiler and reference interpreter.
Public checkpoint weights only; no training, head or intermediate decrypt.
The IR is an executable sequence of operations, not a torch graph export.
"""
from __future__ import annotations
import hashlib
from functools import lru_cache
import json
import math
import numpy as np

SCHEMA = 'nanojev.he.qwen3.ir.v2'


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def digest(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def weight_digest(a):
    return hashlib.sha256(np.ascontiguousarray(a, dtype='<f4').tobytes()).hexdigest()


def compile_backbone(model, *, sequence_tokens, degree=31, strict=True):
    """Lower actual Qwen3 module topology, with checkpoint weight references.
    Returns (serializable plan, public weight arrays). Shapes are never sliced.
    """
    c = model.config
    require(c.model_type == 'qwen3', 'UNSUPPORTED_MODEL_TYPE')
    require(c.hidden_act == 'silu', 'UNSUPPORTED_ACTIVATION')
    require(not getattr(c, 'use_sliding_window', False), 'UNSUPPORTED_SLIDING_WINDOW')
    require(not any(x != 'full_attention' for x in (getattr(c, 'layer_types', None) or [])), 'UNSUPPORTED_LAYER_TYPE')
    rope = getattr(c, 'rope_parameters', None) or getattr(c, 'rope_scaling', None) or {}
    require(rope.get('rope_type', rope.get('type', 'default')) == 'default', 'UNSUPPORTED_ROPE_TYPE')
    h, qh, kh = int(c.hidden_size), int(c.num_attention_heads), int(c.num_key_value_heads)
    d, ff, layers = int(c.head_dim), int(c.intermediate_size), int(c.num_hidden_layers)
    require(qh % kh == 0 and d % 2 == 0 and h > 0 and sequence_tokens > 0, 'MODEL_SHAPE')
    require(3 <= degree <= 127, 'POLYNOMIAL_DEGREE')
    if strict:
        require((h,qh,kh,d,ff,layers) == (1024,16,8,128,3072,28), 'NOT_FULL_QWEN3_0_6B')
    base = model.model
    require(len(base.layers) == layers, 'LAYER_COUNT')
    weights = {}
    def get(name, tensor, shape):
        a = tensor.detach().float().cpu().numpy().copy()
        require(a.shape == shape and np.isfinite(a).all(), 'WEIGHT_SHAPE_OR_FINITE:'+name)
        weights[name] = a
        return name
    def linear(name, module, inn, out):
        require(module.bias is None, 'UNSUPPORTED_BIAS:'+name)
        return get(name, module.weight, (out,inn))
    nodes = []
    def emit(op, out, ins, **kw):
        nodes.append(dict(op=op, out=out, inputs=list(ins), **kw))
        return out
    x = 'embedding'
    for i, layer in enumerate(base.layers):
        p = f'layers.{i}'; a = layer.self_attn; m = layer.mlp
        require(type(layer).__name__ == 'Qwen3DecoderLayer' or not strict, 'UNSUPPORTED_LAYER:'+p)
        require(type(a).__name__ == 'Qwen3Attention' or not strict, 'UNSUPPORTED_ATTENTION:'+p)
        require(type(m).__name__ == 'Qwen3MLP' or not strict, 'UNSUPPORTED_MLP:'+p)
        norm = emit('rms',p+'.pre_attn',[x],weight=get(p+'.input_layernorm',layer.input_layernorm.weight,(h,)),width=h)
        q = emit('linear',p+'.q',[norm],weight=linear(p+'.q_proj',a.q_proj,h,qh*d))
        k = emit('linear',p+'.k',[norm],weight=linear(p+'.k_proj',a.k_proj,h,kh*d))
        v = emit('linear',p+'.v',[norm],weight=linear(p+'.v_proj',a.v_proj,h,kh*d))
        qnorm=get(p+'.q_norm',a.q_norm.weight,(d,)); knorm=get(p+'.k_norm',a.k_norm.weight,(d,))
        att = emit('attention',p+'.attn',[q,k,v],qnorm=qnorm,knorm=knorm,softmax_steps=softmax_steps(weights[qnorm],weights[knorm],d))
        o = emit('linear',p+'.o',[att],weight=linear(p+'.o_proj',a.o_proj,qh*d,h))
        y = emit('add',p+'.residual1',[x,o])
        n = emit('rms',p+'.pre_mlp',[y],weight=get(p+'.post_attention_layernorm',layer.post_attention_layernorm.weight,(h,)),width=h)
        g = emit('linear',p+'.gate',[n],weight=linear(p+'.gate_proj',m.gate_proj,h,ff))
        u = emit('linear',p+'.up',[n],weight=linear(p+'.up_proj',m.up_proj,h,ff))
        z = emit('silu_mul',p+'.gated',[g,u],width=ff)
        down = emit('linear',p+'.down',[z],weight=linear(p+'.down_proj',m.down_proj,ff,h))
        x = emit('add',p+'.residual2',[y,down])
    y = emit('rms','output',[x],weight=get('final_norm',base.norm.weight,(h,)),width=h)
    require(y == 'output', 'OUTPUT')
    theta = float(rope.get('rope_theta',getattr(c,'rope_theta',1000000.)))
    require(math.isfinite(theta) and theta > 0, 'ROPE_THETA')
    # Validate against the real module's rotary frequencies if available.
    if hasattr(base, 'rotary_emb') and hasattr(base.rotary_emb, 'inv_freq'):
        expected = theta ** (-np.arange(0,d,2,dtype=np.float64)/d)
        actual = base.rotary_emb.inv_freq.detach().float().cpu().numpy()
        require(np.allclose(actual,expected,rtol=1e-5,atol=1e-8), 'ROPE_FREQUENCY_MISMATCH')
    slots = 1 << (max(h,qh*d,kh*d,ff)-1).bit_length()
    plan = dict(schema=SCHEMA, model_type='qwen3', sequence_tokens=sequence_tokens, hidden=h, q_heads=qh, kv_heads=kh, head_dim=d, intermediate=ff, layers=layers, slots=slots, eps=float(c.rms_norm_eps), theta=theta, degree=degree, nodes=nodes, output=y, weights={k:dict(shape=list(v.shape),sha256=weight_digest(v)) for k,v in weights.items()}, polynomial_ranges={})
    return plan, weights


def functions(name):
    if name == 'rsqrt': return lambda x: 1/math.sqrt(x)
    if name == 'exp': return math.exp
    if name == 'tanh': return math.tanh
    if name == 'reciprocal': return lambda x: 1/x
    if name == 'silu': return lambda x: x/(1+math.exp(-x)) if x >= 0 else x*math.exp(x)/(1+math.exp(x))
    raise RuntimeError('UNKNOWN_FUNCTION:'+name)


class PlainBackend:
    """Exact operations, or a plaintext polynomial oracle, for compiler diagnostics."""
    def __init__(self, plan, collect=False, approximate=False):
        self.plan=plan; self.collect=collect; self.approximate=approximate; self.observed={}; self.polys={}; self.last_site=None; self.first_range_exit=None; self.max_local_relative_error=0.; self.worst_local_site=None
    def vector(self,x): return np.asarray(x,dtype=np.float64)
    def add(self,x,y): return x+y
    def mul(self,x,y): return x*y
    def scale(self,x,s): return x*s
    def shift(self,x,s): return x+s
    def linear(self,x,w): return w.astype(np.float64)@x
    def split(self,x,start,width): return x[start:start+width]
    def join(self,xs,width): return np.concatenate(xs)
    def total(self,x,width): return float(np.sum(x[:width]))
    def dot(self,x,y,width): return self.total(x*y,width)
    def rope(self,x,pos,theta,width):
        ang=pos*theta**(-np.arange(0,width,2,dtype=np.float64)/width)
        cos=np.tile(np.cos(ang),2); sin=np.tile(np.sin(ang),2)
        return x*cos+np.concatenate((-x[width//2:],x[:width//2]))*sin
    def poly(self,name,x,key):
        self.last_site=key
        if self.collect:
            a,b=float(np.min(x)),float(np.max(x)); prev=self.observed.get(key,(name,a,b))
            require(prev[0]==name and math.isfinite(a) and math.isfinite(b),'CALIBRATION_NONFINITE:'+key)
            self.observed[key]=(name,min(a,prev[1]),max(b,prev[2]))
        if self.approximate:
            from numpy.polynomial.chebyshev import chebinterpolate,chebval
            r=self.plan['polynomial_ranges'][key]; lo,hi=r['lo'],r['hi']
            a,b=float(np.min(x)),float(np.max(x))
            require(math.isfinite(a) and math.isfinite(b),'POLYNOMIAL_NONFINITE_INPUT:'+key)
            if a<lo or b>hi:
                detail=dict(site=key,function=name,input_min=a,input_max=b,lo=lo,hi=hi)
                if self.first_range_exit is None: self.first_range_exit=detail
                # Never silently extrapolate a high-degree Chebyshev series.
                raise RuntimeError('POLYNOMIAL_RANGE_EXIT:'+json.dumps(detail))
            if key not in self.polys:
                self.polys[key]=coefficients(name,lo,hi,r.get('degree',self.plan['degree']))
            y=chebval((2*x-lo-hi)/(hi-lo),self.polys[key])
            require(np.isfinite(y).all(),'POLYNOMIAL_NONFINITE_OUTPUT:'+key)
            # Local comparison at the actual oracle input, not a secret-dependent runtime branch.
            a_exact=np.asarray([functions(name)(float(v)) for v in np.asarray(x).reshape(-1)]).reshape(np.shape(x))
            denominator=np.maximum(np.abs(a_exact),1e-300) if name in ('reciprocal','rsqrt','exp') else max(1e-12,float(np.max(np.abs(a_exact))))
            err=float(np.max(np.abs(y-a_exact)/denominator))
            if err>self.max_local_relative_error:
                self.max_local_relative_error=err; self.worst_local_site=key
            return y
        if name=='rsqrt': return 1/np.sqrt(x)
        if name=='exp': return np.exp(x)
        if name=='tanh': return np.tanh(x)
        if name=='reciprocal': return 1/x
        if name=='silu': return x/(1+np.exp(-np.clip(x,-700,700)))
        raise RuntimeError(name)


@lru_cache(maxsize=32768)
def coefficients(name,lo,hi,degree):
    from numpy.polynomial.chebyshev import chebinterpolate
    f=functions(name)
    return chebinterpolate(lambda t: np.array([f(float(v)) for v in (lo+hi)/2+(hi-lo)/2*t]),degree)


def softmax_steps(qnorm, knorm, width):
    # RMS normalized vectors have L2 <= sqrt(width) before learned gains.
    # RoPE is orthogonal. Cauchy-Schwarz gives this public score bound.
    bound=math.sqrt(width)*float(np.max(np.abs(qnorm)))*float(np.max(np.abs(knorm)))
    require(math.isfinite(bound),'SOFTMAX_SCORE_BOUND')
    # Factor two margin for upstream approximation and numerical error.
    return max(0,math.ceil(math.log2(max(1.,2*bound))))


def stable_softmax(scores,B,key,steps):
    """Same softmax in exact arithmetic; no secret-dependent shift/branch.
    Normalize exp(scores/2**steps), then repeatedly square and renormalize.
    Each normalized square sum is in [1/n, 1] for a probability vector.
    """
    n=len(scores)
    require(n>=2 and 0<=steps<=30,'SOFTMAX_CONFIGURATION')
    def normalize(values,site):
        total=values[0]
        for v in values[1:]: total=B.add(total,v)
        inv=B.poly('reciprocal',total,site)
        return [B.mul(v,inv) for v in values]
    values=[B.poly('exp',B.scale(s,2.**(-steps)),key+'.softmax.initial.exp') for s in scores]
    values=normalize(values,key+'.softmax.initial.reciprocal')
    for i in range(steps):
        values=normalize([B.mul(v,v) for v in values],key+f'.softmax.square{i}.reciprocal')
    return values


def finalize_ranges(plan, observed):
    """Public calibration only; choose per-site degree from sampled approximation error.
    Sampled error is a diagnostic, not a mathematical global bound.
    """
    for key,(name,a,b) in observed.items():
        if '.softmax.' in key:
            # Domain derived from public causal sequence length and normalized
            # probabilities, not from held-out prompts or a secret maximum.
            n=int(key.split('.token')[-1].split('.')[0])+1
            if key.endswith('.initial.exp'): lo,hi=-1.,1.
            elif key.endswith('.initial.reciprocal'): lo,hi=.95*n/math.e,1.05*n*math.e
            else: lo,hi=.9/n,1.1
            require(lo<=a<=b<=hi,'SOFTMAX_PUBLIC_DOMAIN:'+key)
        elif name in ('rsqrt','reciprocal'):
            require(a>0,'CALIBRATION_DOMAIN:'+key)
            lo=max(a*0.65,1e-15); hi=max(b*1.55,lo*1.5)
        else:
            margin=max(0.5,(b-a)*0.25,abs(a)*0.1,abs(b)*0.1)
            lo,hi=a-margin,b+margin
            if name=='silu': lo,hi=min(lo,0.),max(hi,0.) # padded CKKS slots
        require(math.isfinite(lo) and math.isfinite(hi) and lo<hi,'CALIBRATION_RANGE:'+key)
        degree,err=select_degree(name,lo,hi,plan['degree'])
        r=dict(function=name,lo=lo,hi=hi,public_min=a,public_max=b,degree=degree,sampled_normalized_error=err)
        plan['polynomial_ranges'][key]=r
        if name=='rsqrt':
            # Newton refinement: e_next = -1.5 e^2 - .5 e^3,
            # where e = y*sqrt(x)-1. Fixed, public iteration count.
            estimate=err; count=0
            require(estimate<.5,'RSQRT_SEED_ACCURACY:'+key)
            while estimate>1e-12 and count<4:
                estimate=1.5*estimate**2+.5*estimate**3; count+=1
            r.update(newton_steps=count,sampled_refined_error_estimate=estimate)
        if name=='silu' and err>1e-9:
            # SiLU(x)=x(1+tanh(x/2))/2. Reconstruct tanh by
            # bounded double-angle recurrences instead of one wide polynomial.
            steps=max(0,math.ceil(math.log2(max(1.,max(abs(lo),abs(hi))/2))))
            r['tanh_doublings']=steps
            for suffix,fn,l,h in [('.bounded_tanh','tanh',-1.,1.),('.bounded_reciprocal','reciprocal',.95,2.05)]:
                deg,e=select_degree(fn,l,h,plan['degree'])
                plan['polynomial_ranges'][key+suffix]=dict(function=fn,lo=l,hi=h,degree=deg,sampled_normalized_error=e)



@lru_cache(maxsize=32768)
def select_degree(name,lo,hi,base_degree):
    from numpy.polynomial.chebyshev import chebval
    # Include endpoint-dense Chebyshev and logarithmic grids in addition to
    # uniform samples, so steep positive-domain functions are not overlooked.
    t=np.unique(np.concatenate([np.linspace(-1,1,513),np.cos(np.linspace(0,np.pi,513))]))
    if name in ('rsqrt','reciprocal'):
        t=np.unique(np.concatenate([t,(2*np.geomspace(lo,hi,513)-lo-hi)/(hi-lo)]))
    points=(lo+hi)/2+(hi-lo)/2*t
    exact=np.array([functions(name)(float(v)) for v in points])
    denom=np.abs(exact) if name in ('rsqrt','reciprocal','exp') else max(1e-12,float(np.max(np.abs(exact))))
    for degree in sorted(set([base_degree,max(63,base_degree),127])):
        c=coefficients(name,lo,hi,degree)
        err=float(np.max(np.abs(chebval(t,c)-exact)/denom))
        if err<=1e-8: break
    return degree,err



def refined_rsqrt(x,B,key):
    y=B.poly('rsqrt',x,key)
    if isinstance(B,PlainBackend) and not B.approximate: return y
    r=B.plan['polynomial_ranges'].get(key,{})
    for _ in range(r.get('newton_steps',0)):
        # y * (3 - x*y*y)/2. No secret-dependent branching or division.
        y=B.mul(y,B.shift(B.scale(B.mul(x,B.mul(y,y)),-.5),1.5))
    return y


def lowered_silu(x,B,key):
    if isinstance(B,PlainBackend) and not B.approximate: return B.poly('silu',x,key)
    r=B.plan['polynomial_ranges'].get(key,{})
    if 'tanh_doublings' not in r:
        return B.poly('silu',x,key)
    k=r['tanh_doublings']
    t=B.poly('tanh',B.scale(x,2.**(-k-1)),key+'.bounded_tanh')
    for _ in range(k):
        inv=B.poly('reciprocal',B.shift(B.mul(t,t),1.),key+'.bounded_reciprocal')
        t=B.scale(B.mul(t,inv),2.)
    return B.mul(x,B.shift(B.scale(t,.5),.5))


def execute(plan, weights, xs, B, progress=lambda op:None, observe=lambda op,values:None):
    """Run the exact same full lowered graph on plaintext or ciphertext vectors.
    The encrypted backend does not implement a decryption operation.
    One ciphertext per token vector; scalar reductions are broadcast ciphertexts.
    """
    require(plan['schema']==SCHEMA and len(xs)==plan['sequence_tokens'],'IR_INPUT')
    h,d,qh,kh=plan['hidden'],plan['head_dim'],plan['q_heads'],plan['kv_heads']
    eps=plan['eps']; theta=plan['theta']; seq=len(xs)
    def rms(x,w,n,key):
        s=B.shift(B.scale(B.dot(x,x,n),1/n),eps)
        return B.mul(B.mul(x,refined_rsqrt(s,B,key)),B.vector(w))
    env={'embedding':xs}
    remaining={}
    for node in plan['nodes']:
        for i in node['inputs']: remaining[i]=remaining.get(i,0)+1
    for node in plan['nodes']:
        op,key=node['op'],node['out']; progress(key)
        inputs=[env[i] for i in node['inputs']]
        if op=='linear': out=[B.linear(x,weights[node['weight']]) for x in inputs[0]]
        elif op=='add': out=[B.add(x,y) for x,y in zip(*inputs)]
        elif op=='rms': out=[rms(x,weights[node['weight']],node['width'],key+f'.token{i}') for i,x in enumerate(inputs[0])]
        elif op=='silu_mul': out=[B.mul(lowered_silu(x,B,key),y) for x,y in zip(*inputs)]
        elif op=='attention':
            Q,K,V=inputs
            steps=node['softmax_steps']
            q=[[B.rope(rms(B.split(x,j*d,d),weights[node['qnorm']],d,key+f'.qnorm.head{j}'),i,theta,d) for j in range(qh)] for i,x in enumerate(Q)]
            k=[[B.rope(rms(B.split(x,j*d,d),weights[node['knorm']],d,key+f'.knorm.head{j}'),i,theta,d) for j in range(kh)] for i,x in enumerate(K)]
            v=[[B.split(x,j*d,d) for j in range(kh)] for x in V]
            out=[]
            for t in range(seq):
                heads=[]
                for j in range(qh):
                    progress(key+f'.token{t}.head{j}')
                    group=j//(qh//kh)
                    if t==0:
                        heads.append(v[0][group]); continue
                    scores=[B.scale(B.dot(q[t][j],k[s][group],d),1/math.sqrt(d)) for s in range(t+1)]
                    probabilities=stable_softmax(scores,B,key+f'.token{t}.head{j}',steps)
                    terms=[B.mul(e,v[s][group]) for s,e in enumerate(probabilities)]
                    agg=terms[0]
                    for e in terms[1:]: agg=B.add(agg,e)
                    heads.append(agg)
                out.append(B.join(heads,d))
        else: raise RuntimeError('UNSUPPORTED_IR_OPERATION:'+op)
        observe(key,out)
        env[key]=out
        for i in node['inputs']:
            remaining[i]-=1
            if remaining[i]==0: del env[i]
    return env[plan['output']]
