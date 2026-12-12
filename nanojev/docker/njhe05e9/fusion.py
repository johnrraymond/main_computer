"""Fixed Coarse3 stage fusion. Batch two uses disjoint four-token lane groups."""
import math
import numpy as np
from attention_math import pack_heads, pack_probs, causal_slots, lane_values, schedule, WIDTH, LANES
from speed_math import policy

VARIANTS=('control','edges','tail','deep','norm')

def names_for(variant):
    if variant not in VARIANTS: raise ValueError('VARIANT')
    if variant=='control': return schedule('packed',6)
    if variant=='norm': return [x for x in schedule('packed',6) if x!='square4']
    return ['score0','exp_mask']+([] if variant=='deep' else ['initial'])+[f'square{i}' for i in range(4)]+([] if variant in ('tail','deep') else ['square4'])+['square5','context_sum']

def join_lanes(a,b):
    a,b=(np.asarray(x).reshape(WIDTH,LANES) for x in (a,b))
    return np.concatenate((a[:,:4],b[:,:4]),axis=1).reshape(-1)

def pack_pair(xs,packer):
    if len(xs)==1: return packer(xs[0])
    if len(xs)!=2: raise ValueError('BATCH')
    return join_lanes(*(packer(x) for x in xs))

def split_heads(z,group):
    if group not in (0,1): raise ValueError('GROUP')
    return np.asarray(z).reshape(WIDTH,LANES)[:2048,4*group:4*group+4].T.reshape(4,128,16).transpose(0,2,1)

def run_fused(B,requests,variant,ref,*,is_ciphertext,record):
    names=names_for(variant); sp=policy('coarse3'); idx=0
    def stage(name,fn):
        nonlocal idx
        if names[idx]!=name: raise RuntimeError('STAGE_ORDER:'+name)
        B.begin(name); out=fn(); out=out if isinstance(out,list) else [out]; B.finish(name,out); idx+=1
        if not all(is_ciphertext(x) for x in out): raise RuntimeError('STAGE_OUTPUT_NOT_CIPHERTEXT:'+name)
        return out
    q,k,v=[ref(12,initial=pack_pair([r[i] for r in requests],pack_heads)) for i in range(3)]
    def score(j): return B.scale(B.stride_sum(B.mul(q,B.broadcast_token(k,j)),16,128),1/(math.sqrt(128)*64))
    if variant in ('control','norm'):
        first,v=stage('score0',lambda:[score(0),B.scale(v,1.)]); s=[first]
        if not all(is_ciphertext(x) for x in (q,k,v)): raise RuntimeError('INGRESS_QKV_NOT_CIPHERTEXT')
        for j in range(1,4): s.append(stage(f'score{j}',lambda j=j:score(j))[0])
        z=stage('pack_scores',lambda:B.pack_score(s))[0]
    else:
        z,v=stage('score0',lambda:[B.pack_score([score(j) for j in range(4)]),B.scale(v,1.)])
    if not all(is_ciphertext(x) for x in (q,k,v)): raise RuntimeError('INGRESS_QKV_NOT_CIPHERTEXT')
    record['ingress']=dict(stage='score0',q_ciphertext=True,k_ciphertext=True,v_ciphertext=True,v_identity_output=True,later_requester_plaintext_allowed=False)
    def exp(): return B.lane_scale(B.estrin(z,sp['exp']),causal_slots()*lane_values(1/np.arange(1,5)))
    if variant=='deep': p=stage('exp_mask',lambda:B.fast_normalize(exp(),sp['initial'],False))[0]
    else:
        p=stage('exp_mask',exp)[0]; p=stage('initial',lambda:B.fast_normalize(p,sp['initial'],False))[0]
    for i in range(4): p=stage(f'square{i}',lambda i=i:B.fast_normalize(p,sp['squares'][i],True))[0]
    def tail(x): return B.ready(B.fast_normalize(x,sp['squares'][5],True),sp['context_min_level'])
    if variant in ('tail','deep','norm'):
        p=stage('square5',lambda:tail(B.fast_normalize(p,sp['squares'][4],True)))[0]
    else:
        p=stage('square4',lambda:B.fast_normalize(p,sp['squares'][4],True))[0]; p=stage('square5',lambda:tail(p))[0]
    last=record.get('nodes',[]); level=last[-1]['output_levels'][0] if last and last[-1]['node']=='square5' else (p.level() if callable(p.level) else p.level)
    record['shared_probability_refresh']=dict(stage='square5',minimum_level=10,actual_level=level,consumer_count=4)
    if level<10: raise RuntimeError('CONTEXT_LEVEL_CONTRACT')
    def context(j): return B.mul(B.key_probability(p,j),B.broadcast_token(v,j))
    if variant in ('control','norm'):
        cs=[stage(f'context{j}',lambda j=j:context(j))[0] for j in range(4)]; ctx=stage('context_sum',lambda:B.sum_refs(cs))[0]
    else: ctx=stage('context_sum',lambda:B.sum_refs([context(j) for j in range(4)]))[0]
    if idx!=len(names): raise RuntimeError('INCOMPLETE_ATTENTION')
    return p,ctx,v
