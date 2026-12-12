"""Preserve the exact Coarse3 public polynomial, rewrite only its evaluation DAG."""
import math
import numpy as np
from attention_math import pack_heads,causal_slots,lane_values,schedule,key_mask,LANES
from speed_math import policy
from reduction_math import METHODS,RAW_METHODS,FUSED_METHODS,raw_spec

class ReductionAlgebra:
    reduction_method='control'
    def estrin(self,x,spec):
        if self.reduction_method in RAW_METHODS and (self.reduction_method!='raw_cubic' or spec['degree']==3): spec=raw_spec(spec)
        return super().estrin(x,spec)

    def scaled_stride_sum(self,x,stride,n,factor):
        # Same lifted key-switch scale as the qualified stride_sum. Encode
        # the desired public scalar rather than one at the dropped prime.
        # Rotations and sums are linear; rescale once after the reduction.
        x=self.ready(x,4); l=x.level()
        z=x*self.pt(float(factor),28,l,self.primes[l-1])
        for i in range(n.bit_length()-1): z=z+self.raw_rotate(z,LANES*stride*(1<<i))
        return self.unlift(z)

    def fast_normalize(self,x,spec,square):
        if self.reduction_method not in FUSED_METHODS:
            return super().fast_normalize(x,spec,square)
        if square: x=self.mul(x,x)
        lo,hi=spec['lo'],spec['hi']
        t=self.scaled_stride_sum(x,16,4,2/(hi-lo))
        t=self.shift(t,-(lo+hi)/(hi-lo))
        # Feed the normalized coordinate directly; the polynomial coefficients
        # and their public interval remain the original Coarse3 policy.
        return self.mul(x,self.estrin(t,dict(spec,lo=-1.,hi=1.)))

def run_reduction(B,q,k,v,method,ref,*,is_ciphertext,record):
    if method not in METHODS: raise ValueError('METHOD')
    B.reduction_method=method; sp=policy('coarse3'); names=schedule('packed',6); idx=0
    def stage(name,fn):
        nonlocal idx
        if names[idx]!=name: raise RuntimeError('STAGE_ORDER:'+name)
        B.begin(name); out=fn(); out=out if isinstance(out,list) else [out]; B.finish(name,out); idx+=1
        if not all(is_ciphertext(x) for x in out): raise RuntimeError('STAGE_OUTPUT_NOT_CIPHERTEXT:'+name)
        return out
    fused=method in ('fused_pack','fused_pack_early'); gain=1/(math.sqrt(128)*64)
    q,k,v=[ref(12,initial=pack_heads(x)) for x in (q,k,v)]
    def score(j):
        x=B.stride_sum(B.mul(q,B.broadcast_token(k,j)),16,128)
        return x if fused else B.scale(x,gain)
    first,v=stage('score0',lambda:[score(0),B.scale(v,1.)]); s=[first]
    if not all(is_ciphertext(x) for x in (q,k,v)): raise RuntimeError('INGRESS_QKV_NOT_CIPHERTEXT')
    record['ingress']=dict(stage='score0',q_ciphertext=True,k_ciphertext=True,v_ciphertext=True,v_identity_output=True,later_requester_plaintext_allowed=False)
    for j in range(1,4): s.append(stage(f'score{j}',lambda j=j:score(j))[0])
    # No small-domain bootstrap on unscaled dot products.
    if fused and any(n['bootstrap_calls'] for n in record.get('nodes',[]) if n['node'].startswith('score')): raise RuntimeError('UNSCALED_SCORE_REFRESH')
    if fused and any((x.level() if callable(x.level) else x.level)<4 for x in s): raise RuntimeError('UNSCALED_SCORE_LEVEL_TOO_LOW')
    z=stage('pack_scores',lambda:B.sum_refs([B.scale(x,key_mask(j)*gain) for j,x in enumerate(s)]) if fused else B.pack_score(s))[0]
    if fused and any(n['bootstrap_calls'] for n in record.get('nodes',[]) if n['node']=='pack_scores'): raise RuntimeError('UNSCALED_PACK_REFRESH')
    def exp():
        x=B.ready(z,12) if method=='fused_pack_early' else z
        return B.lane_scale(B.estrin(x,sp['exp']),causal_slots()*lane_values(1/np.arange(1,5)))
    p=stage('exp_mask',exp)[0]; p=stage('initial',lambda:B.fast_normalize(p,sp['initial'],False))[0]
    for i,spec in enumerate(sp['squares']):
        def step(i=i,spec=spec):
            x=B.fast_normalize(p,spec,True)
            return B.ready(x,sp['context_min_level']) if i==5 else x
        p=stage(f'square{i}',step)[0]
    last=record.get('nodes',[]); level=last[-1]['output_levels'][0] if last and last[-1]['node']=='square5' else (p.level() if callable(p.level) else p.level)
    record['shared_probability_refresh']=dict(stage='square5',minimum_level=10,actual_level=level,consumer_count=4)
    if level<10: raise RuntimeError('CONTEXT_LEVEL_CONTRACT')
    contexts=[]
    for j in range(4):
        if not all(is_ciphertext(x) for x in (p,v)): raise RuntimeError('CONTEXT_INPUT_NOT_CIPHERTEXT')
        contexts.append(stage(f'context{j}',lambda j=j:B.mul(B.key_probability(p,j),B.broadcast_token(v,j)))[0])
    ctx=stage('context_sum',lambda:B.sum_refs(contexts))[0]
    if idx!=len(names): raise RuntimeError('INCOMPLETE_ATTENTION')
    return p,ctx,v
