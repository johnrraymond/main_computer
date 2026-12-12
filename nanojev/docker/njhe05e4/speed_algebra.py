"""Packed attention with cheaper intermediate normalization and one shared refresh."""
import math
import numpy as np
from attention_math import pack_heads, causal_slots, lane_values, schedule
from ingress_algebra import PackedAttention
from speed_math import policy

class FastAttention(PackedAttention):
    def estrin(self,x,spec):
        lo,hi=spec['lo'],spec['hi']; scale=2/(hi-lo); shift=-(lo+hi)/(hi-lo)
        t=x if scale==1. else self.scale(x,scale)
        if shift: t=self.shift(t,shift)
        c=spec['coefficients']; powers={1:t}
        def power(n):
            if n not in powers: powers[n]=self.mul(power(n//2),power(n//2))
            return powers[n]
        def rec(cs):
            if len(cs)==1: return self.shift(self.scale(t,0.),float(cs[0]))
            if len(cs)==2: return self.shift(self.scale(t,float(cs[1])),float(cs[0]))
            split=1 << ((len(cs)-1).bit_length()-1)
            # Avoid constructing a ciphertext for the scalar tail.
            tail=cs[split:]; z=power(split)
            hi=self.scale(z,float(tail[0])) if len(tail)==1 else self.mul(z,rec(tail))
            return self.add(rec(cs[:split]),hi)
        return rec(c)
    def fast_normalize(self,x,spec,square):
        if square: x=self.mul(x,x)
        den=self.stride_sum(x,16,4)
        return self.mul(x,self.estrin(den,spec))


def run_fast(B,q,k,v,method,ref,*,is_ciphertext,record):
    names=schedule('packed',6); sp=policy(method); idx=0
    def stage(name,fn):
        nonlocal idx
        if names[idx]!=name: raise RuntimeError('STAGE_ORDER:'+name)
        B.begin(name); out=fn(); out=out if isinstance(out,list) else [out]; B.finish(name,out); idx+=1
        if not all(is_ciphertext(x) for x in out): raise RuntimeError('STAGE_OUTPUT_NOT_CIPHERTEXT:'+name)
        return out
    q,k,v=[ref(12,initial=pack_heads(x)) for x in (q,k,v)]
    def score(j): return B.scale(B.stride_sum(B.mul(q,B.broadcast_token(k,j)),16,128),1/(math.sqrt(128)*64))
    first,v=stage('score0',lambda:[score(0),B.scale(v,1.)]); s=[first]
    if not all(is_ciphertext(x) for x in (q,k,v)): raise RuntimeError('INGRESS_QKV_NOT_CIPHERTEXT')
    record['ingress']={'stage':'score0','q_ciphertext':True,'k_ciphertext':True,'v_ciphertext':True,'v_identity_output':True,'later_requester_plaintext_allowed':False}
    for j in range(1,4): s.append(stage(f'score{j}',lambda j=j:score(j))[0])
    z=stage('pack_scores',lambda:B.pack_score(s))[0]
    # Fuse causal masking and the public division by visible-key count.
    p=stage('exp_mask',lambda:B.lane_scale(B.estrin(z,sp['exp']),causal_slots()*lane_values(1/np.arange(1,5))))[0]
    p=stage('initial',lambda:B.fast_normalize(p,sp['initial'],False))[0]
    for i,spec in enumerate(sp['squares']):
        def step(spec=spec,i=i):
            x=B.fast_normalize(p,spec,True)
            # Carry one sufficiently deep ciphertext to all four contexts.
            return B.ready(x,sp['context_min_level']) if i==5 else x
        p=stage(f'square{i}',step)[0]
    last=record.get('nodes',[])
    level=last[-1]['output_levels'][0] if last and last[-1]['node']=='square5' else (p.level() if callable(p.level) else p.level)
    record['shared_probability_refresh']=dict(stage='square5',minimum_level=sp['context_min_level'],actual_level=level,consumer_count=4)
    if record['shared_probability_refresh']['actual_level']<sp['context_min_level']: raise RuntimeError('CONTEXT_LEVEL_CONTRACT')
    contexts=[]
    for j in range(4):
        if not all(is_ciphertext(x) for x in (p,v)): raise RuntimeError('CONTEXT_INPUT_NOT_CIPHERTEXT')
        contexts.append(stage(f'context{j}',lambda j=j:B.mul(B.key_probability(p,j),B.broadcast_token(v,j)))[0])
    ctx=stage('context_sum',lambda:B.sum_refs(contexts))[0]
    if idx!=len(names): raise RuntimeError('INCOMPLETE_ATTENTION')
    return p,ctx,v
