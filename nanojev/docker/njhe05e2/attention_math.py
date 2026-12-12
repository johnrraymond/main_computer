"""Public fixed attention bakeoff contracts. No private-data-dependent policy."""
import math, numpy as np
from block_math import (SLOTS, WIDTH, LANES, TOKENS, HEAD, SCORE_LIMIT, full_slots,
                        lane_values, choose, poly_numpy, softmax_specs, rope_coeff)
HEADS=16
PROFILES=((1024,1024),(2048,2048),(4096,4096),(1024,4096),(2048,4096))

def specs(rounds):
    if rounds==6: return softmax_specs()
    if rounds!=5: raise ValueError('ROUNDS')
    a=SCORE_LIMIT/2**rounds
    return dict(exp=choose('exp',-a,a,tol=1e-8),initial=choose('reciprocal',.99*math.exp(-a),1.01*math.exp(a),tol=1e-5),square=softmax_specs()['square'])

def exact_prob(scores):
    x=np.where(np.tril(np.ones((4,4),dtype=bool)),scores,-np.inf); p=np.exp(x-x.max(axis=-1,keepdims=True)); return p/p.sum(axis=-1,keepdims=True)

def approximate(scores,rounds,method="chebyshev"):
    if np.max(np.abs(scores))>SCORE_LIMIT: raise ValueError('PUBLIC_SCORE_BOUND')
    sp=specs(rounds); p=poly_numpy(scores/2**rounds,sp['exp'])*np.tril(np.ones((4,4))); count=np.arange(1,5).reshape(4,1); p=p/count
    def inv(x,s):
        if not np.all((x>=s['lo'])&(x<=s['hi'])): raise ValueError('PUBLIC_RECIPROCAL_BOUND')
        if method=='newton' and s is sp['square']:
            y=poly_numpy(x,dict(s,degree=3))
            for _ in range(2): y=y*(2-x*y)
            return y
        return poly_numpy(x,s)
    p=p*inv(p.sum(axis=-1,keepdims=True),sp['initial'])
    for _ in range(rounds):
        p=p*p; p=p*inv(p.sum(axis=-1,keepdims=True),sp['square'])
    return p

def pack_heads(x):
    a=np.asarray(x); assert a.shape==(4,16,128)
    return full_slots(a.transpose(0,2,1).reshape(4,2048))

def unpack_heads(z): return np.asarray(z).reshape(WIDTH,LANES)[:2048,:4].T.reshape(4,128,16).transpose(0,2,1)

def pack_probs(p):
    # p: [head, query, key]; feature k*16+h, period 64.
    a=np.asarray(p); assert a.shape==(16,4,4)
    return full_slots(a.transpose(1,2,0).reshape(4,64))

def unpack_probs(z): return np.asarray(z).reshape(WIDTH,LANES)[:64,:4].T.reshape(4,4,16).transpose(2,0,1)

def key_mask(j): return ((np.arange(WIDTH)//HEADS)%4==j).astype(float)

def causal_slots():
    a=np.zeros((4,64));
    for j in range(4): a[j:,j*16:(j+1)*16]=1
    return full_slots(a)

def prepare_qkv(raw, W, theta, eps):
    out=[]
    c,s=rope_coeff(theta); c=c.reshape(WIDTH,LANES)[:HEAD,:4].T; s=s.reshape(WIDTH,LANES)[:HEAD,:4].T
    for kind,n in [('q',16),('k',8)]:
        x=np.asarray(raw[kind],dtype=np.float64).reshape(4,n,HEAD); x=x/np.sqrt(np.mean(x*x,axis=-1,keepdims=True)+eps)*W[kind+'_norm']; y=x*c[:,None,:]+np.roll(x,-HEAD//2,axis=-1)*s[:,None,:]; out.append(y if n==16 else np.repeat(y,2,axis=1))
    out.append(np.repeat(np.asarray(raw['v'],dtype=np.float64).reshape(4,8,HEAD),2,axis=1)); return out

def reference(q,k,v):
    s=np.einsum('thd,shd->hts',q,k)/math.sqrt(HEAD); p=exact_prob(s); c=np.einsum('hts,shd->thd',p,v); return s,p,c

def profile_inputs(scores):
    # Isolate exactly the head-13 second probability squaring stage, with
    # public polynomial predecessor, not an idealized arbitrary probability.
    sp=specs(6); p=poly_numpy(scores[13]/64,sp['exp'])*np.tril(np.ones((4,4))); p/=np.arange(1,5)[:,None]; p*=poly_numpy(p.sum(axis=-1,keepdims=True),sp['initial']); p=p*p; p*=poly_numpy(p.sum(axis=-1,keepdims=True),sp['square']); want=p*p; want*=poly_numpy(want.sum(axis=-1,keepdims=True),sp['square']); return p,want

def schedule(kind,rounds=6,cycles=3):
    if kind=='profile': return [f'prob13_square1_replay{i}' for i in range(cycles)]
    if kind=='packed': return [f'score{k}' for k in range(4)]+['pack_scores','exp_mask','initial']+[f'square{i}' for i in range(rounds)]+[f'context{k}' for k in range(4)]+['context_sum']
    raise ValueError('KIND')

def admitted(r):
    return r.get('status')=='PASS_NODE' and r.get('container_exit')==0 and r.get('intermediate_decryptions')==0 and r.get('total_nodes',0)>0 and r.get('completed_nodes')==r.get('total_nodes') and r.get('accuracy',{}).get('accepted') is True

def select_profile(rows):
    good=[r for r in rows if admitted(r) and r.get('kind')=='profile' and r.get('peak_gpu_device_used_bytes') is not None]
    # prioritize VRAM headroom then observed worker time, deterministic tie break
    return min(good,key=lambda r:(r['peak_gpu_device_used_bytes'],r['timing']['worker_seconds'],r['main_vregs'],r['bootstrap_vregs'])) if good else None
