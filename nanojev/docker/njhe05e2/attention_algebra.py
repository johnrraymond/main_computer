"""Packed encrypted attention kernel: post-head-norm/RoPE Q,K and V input."""
from attention_math import *

class PackedAttention:
    def stride_sum(self,x,stride,n):
        z=self.lift(x)
        for i in range(n.bit_length()-1): z=z+self.raw_rotate(z,LANES*stride*(1<<i))
        return self.unlift(z)
    def pack_score(self,refs): return self.sum_refs([self.scale(x,key_mask(j)) for j,x in enumerate(refs)])
    def packed_normalize(self,x,spec,initial=False,method="chebyshev"):
        if method=="early": x=self.ready(x,12) # candidate public level-based refresh, not a secret branch
        if initial: x=self.lane_scale(x,lane_values(1/np.arange(1,5)))
        else: x=self.mul(x,x)
        den=self.stride_sum(x,16,4)
        if method=="newton" and not initial:
            inv=self.poly_eval(den,dict(spec,degree=3))
            for _ in range(2): inv=self.mul(inv,self.shift(self.scale(self.mul(den,inv),-1.),2.))
        else: inv=self.poly_eval(den,spec)
        return self.mul(x,inv)
    def key_probability(self,x,j):
        return self.stride_sum(self.scale(x,key_mask(j)),16,4)

def run_packed(B,q,k,v,rounds,ref,method="chebyshev"):
    names=schedule('packed',rounds); idx=0
    def stage(name,fn):
        nonlocal idx
        if names[idx]!=name: raise RuntimeError('STAGE_ORDER')
        B.begin(name); out=[fn()]; B.finish(name,out); idx+=1; return out[0]
    q,k,v=[ref(12,initial=pack_heads(x)) for x in (q,k,v)]; s=[]; sp=specs(rounds)
    for j in range(4):
        s.append(stage(f'score{j}',lambda j=j:B.scale(B.stride_sum(B.mul(q,B.broadcast_token(k,j)),16,128),1/(math.sqrt(128)*2**rounds))))
    z=stage('pack_scores',lambda:B.pack_score(s)); p=stage('exp_mask',lambda:B.lane_scale(B.poly_eval(z,sp['exp']),causal_slots()))
    p=stage('initial',lambda:B.packed_normalize(p,sp['initial'],True,method))
    for i in range(rounds): p=stage(f'square{i}',lambda:B.packed_normalize(p,sp['square'],method=method))
    contexts=[]
    for j in range(4): contexts.append(stage(f'context{j}',lambda j=j:B.mul(B.key_probability(p,j),B.broadcast_token(v,j))))
    ctx=stage('context_sum',lambda:B.sum_refs(contexts)); assert idx==len(names); return p,ctx
