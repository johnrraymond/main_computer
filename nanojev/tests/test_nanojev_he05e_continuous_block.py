from pathlib import Path
import sys, math
import numpy as np
import pytest
P=Path(__file__).resolve().parents[1]/'docker'/'njhe05e'; sys.path.insert(0,str(P))
from block_math import *
from block_algebra import BlockAlgebra, execute

class Sym:
    def __init__(self,v,level=12,bits=56): self.v=np.asarray(v,dtype=float); self.l=level; self.b=bits
    def level(self): return self.l
    def scale(self): return self.b
    def __mul__(self,o): return Sym(self.v*o.v,self.l,self.b+o.b)
    def __add__(self,o): return Sym(self.v+o.v,self.l,self.b)
    def rescale(self): return Sym(self.v,self.l-1,self.b-28)

class Mock(BlockAlgebra):
    def __init__(self):
        self.constants={}; self.primes=[216137729]*25; self.plan={'eps':1e-6}; self.d=self; self.names=[]
    def ready(self,x,need): return Sym(x.v)
    def pt(self,v,bits,l,scale): return Sym(np.repeat(v,8) if np.ndim(v) else v,l,bits)
    def PlaintextInput(self,name,bits,l,scalar=False): return Sym(self.constants[name][0],l,bits)
    def raw_rotate(self,x,k): return Sym(np.roll(x.v,-k),x.l,x.b)
    def unlift(self,x): return x.rescale()
    def rot(self,x,k): return self.raw_rotate(x,k*LANES)
    def add(self,x,y): return Sym(x.v+y.v)
    def mul(self,x,y): return Sym(x.v*y.v)
    def shift(self,x,y): return Sym(x.v+y)
    def scale(self,x,y): return Sym(x.v*(np.repeat(y,8) if np.ndim(y) else y))
    def reduce_lifted(self,x,n): return Sym(sum(np.roll(x.v,-k*LANES) for k in range(n)))
    def periodic_linear(self,x,w,offsets):
        a=unpack_tile(x.v); z=np.zeros_like(a); i=np.arange(1024)
        for k in offsets:
            j=(i+k)%1024; z+=a[:,j]*w[i,j]
        return Sym(pack_tile(z))
    def begin(self,name): self.names.append(name); self.constants.clear()
    def finish(self,name,out): assert all(isinstance(x,Sym) and x.v.shape==(32768,) for x in out)

def ref_factory(level,initial): return Sym(initial,level)

def test_pack_duplicate_and_periodic():
    x=np.arange(4096).reshape(4,1024); z=pack_tile(x).reshape(4096,8)
    for i in range(4):
        np.testing.assert_array_equal(z[i*1024:(i+1)*1024,:4],x.T)
        np.testing.assert_array_equal(z[i*1024:(i+1)*1024,4:],x.T)
    np.testing.assert_array_equal(unpack_tile(z.reshape(-1)),x)

@pytest.mark.parametrize('h',range(8))
def test_head_extract(h):
    x=np.random.default_rng(5).normal(size=(4,1024)); y=Mock().extract_head(Sym(pack_tile(x)),h)
    np.testing.assert_array_equal(y.v,full_slots(x[:,h*128:(h+1)*128]))

@pytest.mark.parametrize('j',range(4))
def test_broadcast_no_cross_feature(j):
    x=np.random.default_rng(5).normal(size=(4,128)); b=Mock(); y=b.broadcast_token(Sym(full_slots(x)),j)
    np.testing.assert_array_equal(y.v,full_slots(np.repeat(x[j:j+1],4,axis=0)))

def test_rope():
    x=np.random.default_rng(12).normal(size=(4,128)); b=Mock(); y=b.rope(Sym(full_slots(x)),1e6)
    inv=1e6**(-np.arange(0,128,2)/128); angles=np.arange(4)[:,None]*inv; angles=np.concatenate([angles,angles],axis=1)
    want=x*np.cos(angles)+np.concatenate([-x[:,64:],x[:,:64]],axis=1)*np.sin(angles)
    np.testing.assert_allclose(y.v,full_slots(want),atol=1e-14)

@pytest.mark.parametrize('fn,lo,hi',[('rsqrt',.32,1.71),('exp',-1.,1.),('reciprocal',.24,1.05),('silu',-8.21,5.49)])
def test_balanced_chebyshev(fn,lo,hi):
    x=np.linspace(lo,hi,32768); spec=choose(fn,lo,hi); y=Mock().poly_eval(Sym(x),spec)
    np.testing.assert_allclose(y.v,poly_numpy(x,spec),atol=1e-12,rtol=1e-12)

def test_norm_period():
    rng=np.random.default_rng(21); x=rng.normal(size=(4,1024))*.025; w=rng.normal(size=1024); spec=dict(choose('rsqrt',.3,1.5),gain=1024.,width=1024)
    y=Mock().norm_period(Sym(pack_tile(x)),w,spec); want=x*w/np.sqrt(np.mean(x*x,axis=1,keepdims=True)+1e-6)
    np.testing.assert_allclose(y.v,pack_tile(want),rtol=1e-4,atol=1e-8)

@pytest.mark.parametrize('span',[1,8,64])
def test_softmax_causal(span):
    rng=np.random.default_rng(42); s=rng.uniform(-span,span,(16,4,4)); mask=np.tril(np.ones((4,4))); u=np.where(mask,s,-np.inf); e=np.exp(u-u.max(axis=-1,keepdims=True)); e/=e.sum(axis=-1,keepdims=True)
    np.testing.assert_allclose(softmax_numpy(s),e,atol=.001,rtol=.001)

def test_attention_encrypted_algebra_plaintext():
    rng=np.random.default_rng(123); q=rng.normal(size=(4,128)); k=rng.normal(size=(4,128)); v=rng.normal(size=(4,128)); b=Mock(); qh=Sym(full_slots(q)); kh=Sym(full_slots(k)); vh=Sym(full_slots(v)); sp=softmax_specs(); p=[]
    for j in range(4):
        dot=b.reduce_lifted(b.mul(qh,b.broadcast_token(kh,j)),128); z=b.poly_eval(b.scale(dot,1/(math.sqrt(128)*2**SOFTMAX_STEPS)),sp['exp']); p.append(b.lane_scale(z,lane_values(np.arange(4)>=j)))
    p=b.probabilities(p,sp['initial'],True)
    for _ in range(SOFTMAX_STEPS): p=b.probabilities(p,sp['square'])
    context=b.sum_refs([b.mul(p[j],b.broadcast_token(vh,j)) for j in range(4)])
    s=q@k.T/math.sqrt(128); mask=np.tril(np.ones((4,4))); u=np.where(mask,s,-np.inf); e=np.exp(u-u.max(axis=-1,keepdims=True)); e/=e.sum(axis=-1,keepdims=True)
    np.testing.assert_allclose(context.v,full_slots(e@v),atol=.001,rtol=.001)

def test_complete_prefix_actual_shapes_and_schedule():
    rng=np.random.default_rng(38); x=rng.normal(size=(4,1024))*.025; W={'input_layernorm':rng.uniform(.7,1.3,1024),'q_proj':rng.normal(size=(2048,1024))*.01,'k_proj':rng.normal(size=(1024,1024))*.01,'v_proj':rng.normal(size=(1024,1024))*.01}; p={'eps':1e-6,'polynomial_ranges':{'layers.0.pre_attn.token0':{'lo':.0003,'hi':.0015}}}; b=Mock(); got=execute(b,'qkv',128,x,W,p,{'public_polynomials':{}},ref_factory); assert b.names==schedule('qkv',128)
    n=x*W['input_layernorm']/np.sqrt(np.mean(x*x,axis=1,keepdims=True)+1e-6)
    for k in ('q','k','v'):
        y=np.concatenate([unpack_tile(z.v) for z in got[k]],axis=1); want=n@W[k+'_proj'].T; np.testing.assert_allclose(y,want,rtol=.001,atol=.001)

@pytest.mark.parametrize('chunk',[64,128,256])
def test_schedule_complete(chunk):
    p=schedule('qkv',chunk); b=schedule('block',chunk); assert b[:len(p)]==p and len(set(b))==len(b) and b[-1]=='residual2'; assert len(p)==1+4*1024//chunk

def row(o,rep): return dict(scope_kind='qkv',offset=o,repeat=rep,status='PASS_NODE',container_exit=0,accuracy={'accepted':True},intermediate_decryptions=0,total_nodes=33,completed_nodes=33,plan_sha256='p')

def test_prefix_gate():
    rows=[row(o,r) for o in (0,1) for r in (1,2)]; assert prefix_gate(rows,'p',2); assert not prefix_gate(rows[:-1],'p',2); rows[-1]['intermediate_decryptions']=1; assert not prefix_gate(rows,'p',2); assert not prefix_gate(rows,'other',2)

def test_full_block_symbolic_against_independent_dense_reference():
    rng=np.random.default_rng(144); x=rng.normal(size=(4,1024))*.025; eps=1e-6; W={}
    for name,shape,scale in [('q_proj',(2048,1024),.01),('k_proj',(1024,1024),.01),('v_proj',(1024,1024),.01),('o_proj',(1024,2048),.004),('gate_proj',(3072,1024),.007),('up_proj',(3072,1024),.007),('down_proj',(1024,3072),.004)]: W[name]=rng.normal(size=shape)*scale
    for name,n in [('input_layernorm',1024),('post_attention_layernorm',1024),('q_norm',128),('k_norm',128)]: W[name]=rng.uniform(.8,1.2,n)
    p={'eps':eps,'theta':1e6,'polynomial_ranges':{}}; R=p['polynomial_ranges']; ref={}
    def rms(x,w,key):
        var=np.mean(x*x,axis=-1,keepdims=True)+eps; R[key]={'lo':float(var.min()*.65),'hi':float(var.max()*1.55)}; return x*w/np.sqrt(var)
    ref['pre_attn']=rms(x,W['input_layernorm'],'layers.0.pre_attn.token0')
    for n in ('q','k','v'): ref[n]=ref['pre_attn']@W[n+'_proj'].T
    h={}; ang=np.arange(4)[:,None]*(1e6**(-np.arange(0,128,2)/128)); ang=np.concatenate([ang,ang],axis=-1)
    for n,num in [('q',16),('k',8)]:
        z=ref[n].reshape(4,num,128); z=np.stack([rms(z[:,j],W[n+'_norm'],f'layers.0.attn.{n}norm.head{j}') for j in range(num)],axis=1); h[n]=z*np.cos(ang)[:,None,:]+np.concatenate([-z[:,:,64:],z[:,:,:64]],axis=-1)*np.sin(ang)[:,None,:]
    scores=np.einsum('thd,shd->hts',h['q'],np.repeat(h['k'],2,axis=1))/math.sqrt(128); scores=np.where(np.tril(np.ones((4,4))),scores,-np.inf); prob=np.exp(scores-scores.max(axis=-1,keepdims=True)); prob/=prob.sum(axis=-1,keepdims=True)
    ref['attn']=np.einsum('hts,shd->thd',prob,np.repeat(ref['v'].reshape(4,8,128),2,axis=1)).reshape(4,2048); ref['o']=ref['attn']@W['o_proj'].T; ref['residual1']=x+ref['o']; ref['pre_mlp']=rms(ref['residual1'],W['post_attention_layernorm'],'layers.0.pre_mlp.token0')
    for n in ('gate','up'): ref[n]=ref['pre_mlp']@W[n+'_proj'].T
    R['layers.0.gated']={'lo':-3.,'hi':3.}; ref['gated']=ref['gate']/(1+np.exp(-ref['gate']))*ref['up']; ref['down']=ref['gated']@W['down_proj'].T; ref['residual2']=ref['residual1']+ref['down']
    b=Mock(); got=execute(b,'block',128,x,W,p,{'public_polynomials':{}},ref_factory); assert b.names==schedule('block',128) and tuple(got)==NODES
    for name,tiles in got.items():
        y=np.concatenate([unpack_tile(z.v) for z in tiles],axis=1); err=np.linalg.norm(y-ref[name],axis=1)/np.linalg.norm(ref[name],axis=1); assert np.max(err)<.01,(name,err)
        for i,z in enumerate(tiles): np.testing.assert_allclose(z.v,pack_tile(y[:,i*1024:(i+1)*1024]),atol=1e-12)
