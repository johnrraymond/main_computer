"""Factored public polynomials and score scaling fused into packing."""
import math
import numpy as np
from attention_math import pack_heads,causal_slots,lane_values,schedule,key_mask
from speed_algebra import FastAttention
from depth_math import policy

class DepthAttention(FastAttention):
    def factor_eval(self,x,spec):
        fs=spec['factors']; x2=self.mul(x,x) if any(len(f)==3 for f in fs) else None
        vals=[]
        for f in fs:
            if len(f)==2: y=self.scale(x,float(f[1]))
            elif len(f)==3: y=self.add(self.scale(x,float(f[1])),self.scale(x2,float(f[2])))
            else: raise ValueError('FACTOR_DEGREE')
            vals.append(self.shift(y,float(f[0])))
        # Balanced products, pairing the shorter linear factor with a quadratic.
        while len(vals)>1:
            vals=[self.mul(vals[i],vals[i+1]) if i+1<len(vals) else vals[i] for i in range(0,len(vals),2)]
        return vals[0]
    def depth_normalize(self,x,spec,square):
        if square: x=self.mul(x,x)
        den=self.stride_sum(x,16,4)
        return self.mul(x,self.factor_eval(den,spec))

def run_depth(B,q,k,v,method,ref,*,is_ciphertext,record):
    sp=policy(method); rounds=sp['rounds']; names=schedule('packed',rounds); idx=0
    def stage(name,fn):
        nonlocal idx
        if names[idx]!=name: raise RuntimeError('STAGE_ORDER:'+name)
        B.begin(name); out=fn(); out=out if isinstance(out,list) else [out]; B.finish(name,out); idx+=1
        if not all(is_ciphertext(x) for x in out): raise RuntimeError('STAGE_OUTPUT_NOT_CIPHERTEXT:'+name)
        return out
    q,k,v=[ref(12,initial=pack_heads(x)) for x in (q,k,v)]
    def score(j): return B.stride_sum(B.mul(q,B.broadcast_token(k,j)),16,128)
    first,v=stage('score0',lambda:[score(0),B.scale(v,1.)]); s=[first]
    if not all(is_ciphertext(x) for x in (q,k,v)): raise RuntimeError('INGRESS_QKV_NOT_CIPHERTEXT')
    record['ingress']={'stage':'score0','q_ciphertext':True,'k_ciphertext':True,'v_ciphertext':True,'v_identity_output':True,'later_requester_plaintext_allowed':False}
    for j in range(1,4): s.append(stage(f'score{j}',lambda j=j:score(j))[0])
    # Unscaled scores must not encounter the small-domain bootstrap.
    if any(n.get('bootstrap_calls',0) for n in record.get('nodes',[]) if n['node'].startswith('score')): raise RuntimeError('UNSCALED_SCORE_REFRESH')
    scale=1/(math.sqrt(128)*2**rounds)
    z=stage('pack_scores',lambda:B.sum_refs([B.scale(x,key_mask(j)*scale) for j,x in enumerate(s)]))[0]
    def exponential():
        x=B.ready(z,sp['exp_refresh_level']) if sp['exp_refresh_level'] else z
        return B.lane_scale(B.factor_eval(x,sp['exp']),causal_slots()*lane_values(1/np.arange(1,5)))
    p=stage('exp_mask',exponential)[0]; p=stage('initial',lambda:B.depth_normalize(p,sp['initial'],False))[0]
    for i,spec in enumerate(sp['squares']):
        def step(i=i,spec=spec):
            x=B.depth_normalize(p,spec,True)
            return B.ready(x,sp['context_min_level']) if i==rounds-1 else x
        p=stage(f'square{i}',step)[0]
    final=f'square{rounds-1}'; last=record.get('nodes',[])
    level=last[-1]['output_levels'][0] if last and last[-1]['node']==final else (p.level() if callable(p.level) else p.level)
    record['shared_probability_refresh']=dict(stage=final,minimum_level=10,actual_level=level,consumer_count=4)
    if level<10: raise RuntimeError('CONTEXT_LEVEL_CONTRACT')
    contexts=[]
    for j in range(4):
        if not all(is_ciphertext(x) for x in (p,v)): raise RuntimeError('CONTEXT_INPUT_NOT_CIPHERTEXT')
        contexts.append(stage(f'context{j}',lambda j=j:B.mul(B.key_probability(p,j),B.broadcast_token(v,j)))[0])
    ctx=stage('context_sum',lambda:B.sum_refs(contexts))[0]
    if idx!=len(names): raise RuntimeError('INCOMPLETE_ATTENTION')
    return p,ctx,v
