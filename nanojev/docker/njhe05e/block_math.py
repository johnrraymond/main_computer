"""Layout, public approximation choices and stage schedule for NJHE05E."""
from functools import lru_cache
import math
import numpy as np
from numpy.polynomial.chebyshev import chebinterpolate, chebval
SLOTS=32768; WIDTH=4096; LANES=8; TILE=1024; HEAD=128; TOKENS=4
NODES=('pre_attn','q','k','v','attn','o','residual1','pre_mlp','gate','up','gated','down','residual2')
# Public fixed softmax policy, not derived from a private input.
SOFTMAX_STEPS=6; SCORE_LIMIT=64.

def pack_tile(x):
    a=np.asarray(x,dtype=np.float64)
    if a.shape!=(TOKENS,TILE): raise ValueError('TILE_SHAPE')
    return np.tile(np.concatenate([a,a],axis=0).T,(4,1)).reshape(-1)

def unpack_tile(z):
    a=np.asarray(z); return a.reshape(WIDTH,LANES)[:TILE,:TOKENS].T

def full_slots(x):
    a=np.asarray(x,dtype=np.float64)
    if a.ndim!=2 or a.shape[0]!=TOKENS or WIDTH%a.shape[1]: raise ValueError('PERIOD_SHAPE')
    return np.tile(np.concatenate([a,a],axis=0).T,(WIDTH//a.shape[1],1)).reshape(-1)

def lane_values(a):
    a=np.asarray(a,dtype=np.float64)
    if a.shape!=(TOKENS,): raise ValueError('LANE_SHAPE')
    return np.tile(np.tile(a,2),WIDTH)

def head_mask(h):
    return ((np.arange(WIDTH)%TILE)//HEAD==h).astype(float)

def rope_coeff(theta):
    # Qwen half-split rotary position embedding.
    inv=theta**(-np.arange(0,HEAD,2,dtype=np.float64)/HEAD)
    ang=np.arange(TOKENS)[:,None]*inv[None,:]
    ang=np.concatenate([ang,ang],axis=1)
    sign=np.r_[-np.ones(HEAD//2),np.ones(HEAD//2)]
    return full_slots(np.cos(ang)),full_slots(np.sin(ang)*sign)

@lru_cache(maxsize=64)
def coefficients(fn,lo,hi,degree):
    f={'rsqrt':lambda x:1/np.sqrt(x),'reciprocal':lambda x:1/x,'exp':np.exp,'silu':lambda x:x/(1+np.exp(-x))}[fn]
    return tuple(chebinterpolate(lambda t:f((hi+lo)/2+(hi-lo)/2*t),degree))

def choose(fn,lo,hi,tol=5e-5,max_degree=63):
    t=np.linspace(-1,1,32769); x=(hi+lo)/2+(hi-lo)/2*t
    f={'rsqrt':lambda x:1/np.sqrt(x),'reciprocal':lambda x:1/x,'exp':np.exp,'silu':lambda x:x/(1+np.exp(-x))}[fn]
    target=f(x)
    for d in range(3,max_degree+1,2):
        c=coefficients(fn,float(lo),float(hi),d); error=np.max(np.abs(chebval(t,c)-target)/(np.maximum(np.abs(target),.1) if fn=='silu' else np.abs(target)))
        if error<=tol: return dict(function=fn,lo=float(lo),hi=float(hi),degree=d,sampled_error=float(error))
    raise ValueError('PUBLIC_POLYNOMIAL_TOLERANCE')

def norm_spec(plan,prefix,width):
    rr=[v for k,v in plan['polynomial_ranges'].items() if (k==prefix if '.head' in prefix else k.startswith(prefix))]
    if not rr: raise ValueError('PUBLIC_RANGE_MISSING:'+prefix)
    lo=min(r['lo'] for r in rr); hi=max(r['hi'] for r in rr)
    if prefix=='layers.0.pre_attn.token': gain=1024.; tol=.001
    else: gain=float(2**round(-math.log2((lo+hi)/2))); tol=5e-5
    return dict(choose('rsqrt',lo*gain,hi*gain,tol=tol),gain=gain,raw_lo=lo,raw_hi=hi,width=width)

def softmax_specs():
    return dict(exp=choose('exp',-1.,1.,tol=1e-8),initial=choose('reciprocal',.35,2.8,tol=1e-5),square=choose('reciprocal',.24,1.05,tol=1e-5))

def poly_numpy(x,spec):
    lo,hi=spec['lo'],spec['hi']; t=(2*x-lo-hi)/(hi-lo)
    return chebval(t,coefficients(spec['function'],lo,hi,spec['degree']))

def softmax_numpy(scores):
    """Same public polynomial strategy as the ciphertext circuit; no clipping."""
    s=np.asarray(scores,dtype=float)
    if s.shape[-2:]!=(4,4): raise ValueError('SCORE_SHAPE')
    sp=softmax_specs(); mask=np.tril(np.ones((4,4))); p=poly_numpy(s/2**SOFTMAX_STEPS,sp['exp'])*mask
    count=np.arange(1,5).reshape(4,1)
    p=p/count*poly_numpy(p.sum(axis=-1,keepdims=True)/count,sp['initial'])
    for _ in range(SOFTMAX_STEPS):
        p=p*p; p=p*poly_numpy(p.sum(axis=-1,keepdims=True),sp['square'])
    return p

def linear_names(name,nin,nout,chunk):
    return [f'{name}_o{o}_i{i}_d{d}' for o in range(nout) for i in range(nin) for d in range(0,TILE,chunk)]

def schedule(scope,chunk):
    if scope not in ('qkv','block') or chunk not in (64,128,256): raise ValueError('SCOPE_CHUNK')
    names=['pre_attn']
    for n,a,b in [('q',1,2),('k',1,1),('v',1,1)]: names+=linear_names(n,a,b,chunk)
    if scope=='qkv': return names
    for h in range(8): names += [f'khead{h}',f'vhead{h}']
    for h in range(16):
        names += [f'qhead{h}']+[f'score{h}_key{j}' for j in range(4)]+[f'prob{h}_initial']+[f'prob{h}_square{i}' for i in range(SOFTMAX_STEPS)]+[f'context{h}']
    names += ['attn_tile0','attn_tile1']+linear_names('o',2,1,chunk)+['residual1','pre_mlp']
    names += linear_names('gate',1,3,chunk)+linear_names('up',1,3,chunk)+[f'gated{i}' for i in range(3)]+linear_names('down',3,1,chunk)+['residual2']
    return names

def acceptable(r):
    return (r.get('status')=='PASS_NODE' and r.get('container_exit')==0 and r.get('accuracy',{}).get('accepted') is True and r.get('intermediate_decryptions')==0 and r.get('total_nodes',0)>0 and r.get('completed_nodes')==r.get('total_nodes'))

def prefix_gate(rows,digest,repeats):
    return bool(digest) and all({r.get('repeat') for r in rows if acceptable(r) and r.get('scope_kind')=='qkv' and r.get('offset')==o and r.get('plan_sha256')==digest} >= set(range(1,repeats+1)) for o in (0,1))
