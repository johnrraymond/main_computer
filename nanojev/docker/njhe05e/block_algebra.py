"""Shared ciphertext algebra; unit-tested with a plaintext symbolic backend."""
import math
import numpy as np
from block_math import *

def _require(ok,msg):
    if not ok: raise RuntimeError(msg)

class BlockAlgebra:
    def lane_product(self,x,values):
        x=self.ready(x,4); l=x.level(); a=np.asarray(values,dtype=np.float64)
        _require(a.shape==(SLOTS,),'FULL_SLOT_CONSTANT_SHAPE')
        name=f'p{len(self.constants)}'; self.constants[name]=(a,float(self.primes[l-1]))
        return x*self.d.PlaintextInput(name,28,l,scalar=False)
    def lane_scale(self,x,values): return self.unlift(self.lane_product(x,values))
    def extract_head(self,x,h):
        x=self.ready(x,4); l=x.level(); z=x*self.pt(head_mask(h),28,l,self.primes[l-1]); z=self.raw_rotate(z,h*HEAD*LANES)
        for step in (HEAD,2*HEAD,4*HEAD): z=z+self.raw_rotate(z,step*LANES)
        return self.unlift(z)
    def broadcast_token(self,x,j):
        mask=lane_values(np.arange(TOKENS)==j); z=self.lane_product(x,mask); out=None
        for t in range(TOKENS):
            v=self.raw_rotate(z,j-t); out=v if out is None else out+v
        return self.unlift(out)
    def poly_eval(self,x,spec):
        lo,hi=spec['lo'],spec['hi']; c=coefficients(spec['function'],lo,hi,spec['degree'])
        t=self.shift(self.scale(x,2/(hi-lo)),-(lo+hi)/(hi-lo)); memo={1:t}
        def T(n):
            if n in memo: return memo[n]
            a=n//2; b=n-a; p=self.scale(self.mul(T(a),T(b)),2.)
            memo[n]=self.shift(p,-1.) if a==b else self.add(p,self.scale(T(b-a),-1.))
            return memo[n]
        out=None
        for n,v in enumerate(c[1:],1):
            if abs(v)<1e-18: continue
            term=self.scale(T(n),float(v)); out=term if out is None else self.add(out,term)
        _require(out is not None,'POLY_CONSTANT'); return self.shift(out,float(c[0]))
    def norm_period(self,x,w,spec):
        width=spec['width']; gain=spec['gain']; z=self.reduce_lifted(self.mul(x,x),width)
        if gain!=width: z=self.scale(z,gain/width)
        v=self.shift(z,gain*self.plan['eps']); inv=self.poly_eval(v,spec)
        return self.mul(x,self.scale(inv,np.tile(w,WIDTH//width)*math.sqrt(gain)))
    def rope(self,x,theta):
        c,s=rope_coeff(theta); return self.add(self.lane_scale(x,c),self.lane_scale(self.rot(x,HEAD//2),s))
    def sum_refs(self,refs):
        _require(bool(refs),'EMPTY_SUM'); z=refs[0]
        for v in refs[1:]: z=self.add(z,v)
        return z
    def probabilities(self,p,recip,initial=False):
        if initial:
            invcount=lane_values(1/np.arange(1,5)); p=[self.lane_scale(v,invcount) for v in p]
        else: p=[self.mul(v,v) for v in p]
        gain=self.poly_eval(self.sum_refs(p),recip)
        return [self.mul(v,gain) for v in p]


def execute(B,scope,chunk,raw,W,plan,record,ref_factory):
    names=schedule(scope,chunk); pos=0; captured={}
    def stage(name,fn):
        nonlocal pos
        _require(pos<len(names) and names[pos]==name,'STAGE_ORDER:'+name)
        B.begin(name); out=fn(); out=out if isinstance(out,list) else [out]
        B.finish(name,out); pos+=1; return out
    def keep(name,refs):
        captured[name]=refs; return refs
    def linear(name,x,w):
        _require(w.shape[1]==len(x)*TILE and w.shape[0]%TILE==0,'LINEAR_TILE_SHAPE')
        result=[]
        for o in range(w.shape[0]//TILE):
            acc=None
            for i,src in enumerate(x):
                tile=w[o*TILE:(o+1)*TILE,i*TILE:(i+1)*TILE]
                for d in range(0,TILE,chunk):
                    def part(src=src,tile=tile,d=d,acc=acc):
                        z=B.periodic_linear(src,tile,range(d,d+chunk)); return z if acc is None else B.add(acc,z)
                    acc=stage(f'{name}_o{o}_i{i}_d{d}',part)[0]
            result.append(acc)
        return keep(name,result)
    def norm(name,x,w,prefix):
        spec=norm_spec(plan,prefix,TILE); record['public_polynomials'][name]=spec
        return keep(name,stage(name,lambda:B.norm_period(x[0],w,spec)))
    # Exactly four tokens; duplicate within the same ciphertext, no zero padding
    # or plaintext reinjection at any stage. Periodic layout starts at embeddings.
    embedding=[ref_factory(12,initial=pack_tile(raw))]
    n=norm('pre_attn',embedding,W['input_layernorm'],'layers.0.pre_attn.token')
    q=linear('q',n,W['q_proj']); k=linear('k',n,W['k_proj']); v=linear('v',n,W['v_proj'])
    if scope=='qkv': _require(pos==len(names),'INCOMPLETE_PREFIX'); return captured
    sp=softmax_specs(); record['public_polynomials']['softmax']=sp
    kh=[]; vh=[]
    for h in range(8):
        spec=norm_spec(plan,f'layers.0.attn.knorm.head{h}',HEAD); record['public_polynomials'][f'khead{h}']=spec
        kh.append(stage(f'khead{h}',lambda h=h,spec=spec:B.rope(B.norm_period(B.extract_head(k[0],h),W['k_norm'],spec),plan['theta']))[0])
        vh.append(stage(f'vhead{h}',lambda h=h:B.extract_head(v[0],h))[0])
    heads=[]
    for h in range(16):
        spec=norm_spec(plan,f'layers.0.attn.qnorm.head{h}',HEAD); record['public_polynomials'][f'qhead{h}']=spec
        qh=stage(f'qhead{h}',lambda h=h,spec=spec:B.rope(B.norm_period(B.extract_head(q[h//8],h%8),W['q_norm'],spec),plan['theta']))[0]
        p=[]
        for j in range(TOKENS):
            def score(j=j):
                dot=B.reduce_lifted(B.mul(qh,B.broadcast_token(kh[h//2],j)),HEAD)
                z=B.poly_eval(B.scale(dot,1/(math.sqrt(HEAD)*2**SOFTMAX_STEPS)),sp['exp'])
                return B.lane_scale(z,lane_values(np.arange(TOKENS)>=j))
            p.append(stage(f'score{h}_key{j}',score)[0])
        p=stage(f'prob{h}_initial',lambda:B.probabilities(p,sp['initial'],initial=True))
        for i in range(SOFTMAX_STEPS): p=stage(f'prob{h}_square{i}',lambda:B.probabilities(p,sp['square']))
        heads.append(stage(f'context{h}',lambda:B.sum_refs([B.mul(p[j],B.broadcast_token(vh[h//2],j)) for j in range(TOKENS)]))[0])
    attn=keep('attn',[stage(f'attn_tile{i}',lambda i=i:B.sum_refs([B.scale(heads[i*8+h],head_mask(h)) for h in range(8)]))[0] for i in range(2)])
    o=linear('o',attn,W['o_proj'])
    residual=keep('residual1',stage('residual1',lambda:B.add(embedding[0],o[0])))
    n=norm('pre_mlp',residual,W['post_attention_layernorm'],'layers.0.pre_mlp.token')
    gate=linear('gate',n,W['gate_proj']); up=linear('up',n,W['up_proj'])
    rr=plan['polynomial_ranges']['layers.0.gated']; spec=choose('silu',rr['lo'],rr['hi'],tol=5e-5); record['public_polynomials']['gated']=spec
    gated=keep('gated',[stage(f'gated{i}',lambda i=i:B.mul(B.poly_eval(gate[i],spec),up[i]))[0] for i in range(3)])
    down=linear('down',gated,W['down_proj']); keep('residual2',stage('residual2',lambda:B.add(residual[0],down[0])))
    _require(pos==len(names) and tuple(captured)==NODES,'INCOMPLETE_BLOCK'); return captured
