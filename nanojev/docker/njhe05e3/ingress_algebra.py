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

def run_packed(B,q,k,v,rounds,ref,method="chebyshev",*,is_ciphertext,record):
    """Only score0 may admit requester plaintext. V is carried as ciphertext
    from score0, not lazily encrypted on first use at context0.
    """
    names=schedule('packed',rounds); idx=0
    def stage(name,fn):
        nonlocal idx
        if names[idx]!=name: raise RuntimeError('STAGE_ORDER')
        B.begin(name); out=fn(); out=out if isinstance(out,list) else [out]
        B.finish(name,out); idx+=1
        if not all(is_ciphertext(x) for x in out): raise RuntimeError('STAGE_OUTPUT_NOT_CIPHERTEXT:'+name)
        return out
    q,k,v=[ref(12,initial=pack_heads(x)) for x in (q,k,v)]; s=[]; sp=specs(rounds)
    def score(j):
        return B.scale(B.stride_sum(B.mul(q,B.broadcast_token(k,j)),16,128),1/(math.sqrt(128)*2**rounds))
    # Explicit ciphertext identity output; uses an existing, qualified
    # multiply-by-public-one path. No fresh requester input after score0.
    first,v=stage('score0',lambda:[score(0),B.scale(v,1.)]); s.append(first)
    if not all(is_ciphertext(x) for x in (q,k,v)): raise RuntimeError('INGRESS_QKV_NOT_CIPHERTEXT')
    record['ingress']={'stage':'score0','q_ciphertext':True,'k_ciphertext':True,'v_ciphertext':True,'v_identity_output':True,'later_requester_plaintext_allowed':False}
    for j in range(1,4):
        s.append(stage(f'score{j}',lambda j=j:score(j))[0])
    z=stage('pack_scores',lambda:B.pack_score(s))[0]; p=stage('exp_mask',lambda:B.lane_scale(B.poly_eval(z,sp['exp']),causal_slots()))[0]
    p=stage('initial',lambda:B.packed_normalize(p,sp['initial'],True,method))[0]
    for i in range(rounds): p=stage(f'square{i}',lambda:B.packed_normalize(p,sp['square'],method=method))[0]
    contexts=[]
    for j in range(4):
        if not all(is_ciphertext(x) for x in (p,v)): raise RuntimeError('CONTEXT_INPUT_NOT_CIPHERTEXT')
        contexts.append(stage(f'context{j}',lambda j=j:B.mul(B.key_probability(p,j),B.broadcast_token(v,j)))[0])
    ctx=stage('context_sum',lambda:B.sum_refs(contexts))[0]; assert idx==len(names); return p,ctx,v
