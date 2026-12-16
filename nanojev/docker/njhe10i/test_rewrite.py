import unittest
from types import SimpleNamespace as NS
import numpy as np
from rewrite import *

class RewriteTests(unittest.TestCase):
    def test_fusion_and_packed(self):
        rng=np.random.default_rng(44);x=rng.normal(size=(7,8,4));c=causal(8,'recent');ops=[(c,np.eye(4)+rng.normal(size=(4,4))*.1,rng.normal(size=(4,4))*.1,rng.normal(size=4)) for _ in range(9)];w=rng.normal(size=(8,4));b=.42
        wf,bf=fuse(ops,w,b);p=artifact(wf,bf);expected=(run(x,ops)*w).sum((1,2))+b
        np.testing.assert_allclose(evaluate(x,p),expected,atol=1e-10);np.testing.assert_allclose(packed(x,p),expected,atol=1e-10)
    def test_group_reconstruction(self):
        rng=np.random.default_rng(1);x=rng.normal(size=(100,8,4));c=causal(8,'prefix');a=rng.normal(size=(4,4));b=rng.normal(size=(4,4));y=x@a+(c@x)@b+.1
        op=corrected_op(x[:80],y[:80],c,1e-7);np.testing.assert_allclose(apply(x[80:],op),y[80:],atol=1e-7)
    def test_encoder(self):
        rng=np.random.default_rng(7);x=rng.normal(size=(39,6)).astype(np.float32);u=rng.normal(size=(6,3)).astype(np.float32);fine=encode_tokens(x,u,16);coarse=encode_tokens(x,u,8);counts=np.array([len(z) for z in np.array_split(x,16)]).reshape(8,2);expected=(fine.reshape(8,2,3)*counts[:,:,None]).sum(1)/counts.sum(1)[:,None];np.testing.assert_allclose(coarse,expected,atol=1e-6)
    def test_weight_operators_against_finite_difference(self):
        import torch as t
        rng=np.random.default_rng(5);H=8;r=3;hd=2;kv=2;qh=4;mid=12
        def mat(out,inp):return NS(weight=t.tensor(rng.normal(size=(out,inp))*.2,dtype=t.float32))
        def norm():return NS(weight=t.tensor(rng.uniform(.5,1.5,H),dtype=t.float32),variance_epsilon=1e-6)
        l=NS(input_layernorm=norm(),post_attention_layernorm=norm(),self_attn=NS(head_dim=hd,q_proj=mat(qh*hd,H),v_proj=mat(kv*hd,H),o_proj=mat(H,qh*hd)),mlp=NS(gate_proj=mat(mid,H),up_proj=mat(mid,H),down_proj=mat(H,mid)))
        U=np.linalg.qr(rng.normal(size=(H,r)))[0];mu=rng.normal(size=H);post=rng.normal(size=H);A,M=weight_operators(l,U,mu,post,t,'cpu')
        def rms(x,n):return x*n.weight.numpy()/np.sqrt(np.mean(x*x)+n.variance_epsilon)
        def att(x):
            a=l.self_attn;v=(a.v_proj.weight.numpy()@rms(x,l.input_layernorm)).reshape(kv,hd);return U.T@a.o_proj.weight.numpy()@np.repeat(v,qh//kv,axis=0).ravel()
        def mlp(x):
            m=l.mlp;x=rms(x,l.post_attention_layernorm);g=m.gate_proj.weight.numpy()@x;up=m.up_proj.weight.numpy()@x;return U.T@m.down_proj.weight.numpy()@(g/(1+np.exp(-g))*up)
        eps=1e-4
        for fn,ref,actual in [(att,mu,A),(mlp,post,M)]:
            expected=np.stack([(fn(ref+eps*v)-fn(ref-eps*v))/(2*eps) for v in U.T]);np.testing.assert_allclose(actual,expected,rtol=1e-4,atol=1e-6)
    def test_quadratic_packed(self):
        rng=np.random.default_rng(2);x=rng.normal(size=(80,8,4));p=artifact(np.zeros(32),0);q=correction(x,x[:,0,0]**2,p,4,.1);np.testing.assert_allclose(evaluate(x,q),packed(x,q),atol=1e-9)
if __name__=='__main__':unittest.main()
