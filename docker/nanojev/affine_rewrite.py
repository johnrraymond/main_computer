"""Linearized pretrained operators, calibration and exact adjoint fusion.
Row-vector convention. No context-dependent computation at the requester.
"""
from __future__ import annotations
import numpy as np

def ridge(x,y,lam):
    x=np.asarray(x,dtype=np.float64); y=np.asarray(y,dtype=np.float64)
    mu=x.mean(0); my=y.mean(0); a=x-mu; t=y-my
    w=a.T@np.linalg.solve(a@a.T+lam*np.eye(len(a)),t) if len(a)<a.shape[1] else np.linalg.solve(a.T@a+lam*np.eye(a.shape[1]),a.T@t)
    return w,my-mu@w

def causal(bins,mode):
    c=np.tril(np.ones((bins,bins),dtype=float))
    if mode=='recent':c*=np.exp(-np.maximum(0,np.arange(bins)[:,None]-np.arange(bins)[None,:])/2)
    elif mode!='prefix':raise ValueError(mode)
    return c/c.sum(1,keepdims=True)

def norm_tangent(mu,scale,eps,U):
    """JVP of frozen RMSNorm at an offline reference, columns are directions."""
    s=np.sqrt(np.mean(mu**2)+eps)
    return scale[:,None]*(U/s-mu[:,None]*(mu@U)[None,:]/(len(mu)*s**3))

def silu_and_derivative(x):
    p=1/(1+np.exp(-np.clip(x,-60,60)))
    return x*p,p+x*p*(1-p)

def weight_operators(layer,U,mu,post,torch,device):
    """Projected frozen V/O and gated MLP Jacobians; Q/K softmax replaced by
    a fixed causal mixer. GQA repeats V heads in native head order.
    All weights remain resident; only r x r matrices leave the device.
    """
    t=torch
    with t.inference_mode():
        V=t.as_tensor(U,dtype=t.float32,device=device)
        def rms(ref,norm):
            x=t.as_tensor(ref,dtype=t.float32,device=device);scale=norm.weight.float();eps=float(norm.variance_epsilon)
            s=(x.square().mean()+eps).sqrt();j=scale[:,None]*(V/s-x[:,None]*(x@V)[None,:]/(len(ref)*s**3))
            return scale*x/s,j
        _,j=rms(mu,layer.input_layernorm); att=layer.self_attn
        v=att.v_proj.weight.float()@j;hd=int(att.head_dim);kv=v.shape[0]//hd;qh=att.q_proj.weight.shape[0]//hd
        if qh%kv:raise ValueError('GQA_HEAD_LAYOUT')
        v=v.reshape(kv,hd,-1).repeat_interleave(qh//kv,dim=0).reshape(qh*hd,-1)
        a=(V.T@att.o_proj.weight.float()@v).T
        x,j=rms(post,layer.post_attention_layernorm); mlp=layer.mlp;gate=mlp.gate_proj.weight.float();up=mlp.up_proj.weight.float()
        g=gate@x;u=up@x;sig=t.sigmoid(g);s=g*sig;ds=sig+g*sig*(1-sig)
        d=ds[:,None]*u[:,None]*(gate@j)+s[:,None]*(up@j)
        m=(V.T@mlp.down_proj.weight.float()@d).T
        return a.cpu().numpy().astype(float),m.cpu().numpy().astype(float)

def apply(z,op):
    c,A,B,b=op
    return z@A+(c@z)@B+b

def direct_op(A,M,c,x,y):
    # (z + C z A)(I + M); fit only the intercept, no learned slopes.
    p=np.eye(len(A))+M;q=A@p
    b=(y-(x@p+(c@x)@q)).mean((0,1))
    return c,p,q,b

def corrected_op(x,y,c,lam,prior=None):
    # Fit local+causal residual maps; if given, keep direct weight prior.
    r=x.shape[-1]; features=np.concatenate([x,c@x],axis=-1).reshape(-1,2*r)
    residual=y if prior is None else y-apply(x,prior)
    scale=np.maximum(features.std(0),1e-7);w,b=ridge(features/scale,residual.reshape(-1,r),lam);w=w/scale[:,None]
    A,B=w[:r],w[r:]
    if prior is not None:A=A+prior[1];B=B+prior[2];b=b+prior[3]
    return c,A,B,b

def fuse(ops,tail,bias):
    """Exact affine composition using the adjoint, without a dense Kronecker matrix."""
    w=np.asarray(tail,float).copy();b=float(bias)
    for c,A,B,offset in reversed(ops):
        b+=float(np.sum(w*offset));w=w@A.T+c.T@w@B.T
    return w,b

def run(z,ops):
    for op in ops:z=apply(z,op)
    return z

def stages(depth,stride):
    return list(zip(range(0,depth,stride),[min(i+stride,depth) for i in range(0,depth,stride)]))

def fit_chain(states,depth,c,mode,stride,lam,weights=None):
    """Fit exclusively on calibration states. Corrected rollout sees its own
    accumulated errors, while local mode uses teacher forcing. Grouped maps
    reconstruct intermediate targets rather than directly fitting decisions.
    """
    ops=[];z=states[0].astype(float);errors=[]
    for i,j in stages(depth,stride):
        x=states[i].astype(float);target=states[j].astype(float)
        if mode in ('weight','hybrid','rollout'):
            if j!=i+1 or weights is None:raise ValueError('WEIGHT_STAGE_CONTRACT')
            prior=direct_op(*weights[i],c,x,target)
            op=prior if mode=='weight' else corrected_op(z if mode=='rollout' else x,target,c,lam,prior)
        elif mode in ('group','group-rollout'):
            op=corrected_op(z if mode=='group-rollout' else x,target,c,lam)
        else:raise ValueError(mode)
        z=apply(z,op)
        errors.append(float(np.sqrt(np.mean((z-target)**2))/max(np.sqrt(np.mean(target**2)),1e-12)))
        if not np.isfinite(z).all() or errors[-1]>1e8:raise ValueError('UNSTABLE_ROLLOUT')
        ops.append(op)
    return ops,errors

def artifact(w,b):
    w=np.asarray(w,float).reshape(-1)
    return dict(w=w,b=np.array(b),u=np.empty((0,len(w))),q=np.empty(0),powers=np.empty(0,dtype=int))

def evaluate(x,p):
    x=np.asarray(x,float).reshape(len(x),-1)
    return float(p['b'])+x@p['w']+((x@p['u'].T)**p['powers'])@p['q']

def packed(x,p,slots=8192):
    # Differential against the existing actual HE kernel's reduction schedule.
    x=np.asarray(x,float).reshape(len(x),-1);out=np.full(len(x),float(p['b']))
    for w,power,coef in [(p['w'],1,1.),*zip(p['u'],p['powers'],p['q'])]:
        if coef==0:continue
        v=np.zeros(len(x))
        for start in range(0,len(w),slots):
            a=w[start:start+slots];nz=np.flatnonzero(a)
            if not len(nz):continue
            z=np.zeros((len(x),slots));z[:,:len(a)]=x[:,start:start+len(a)]*a
            for j in range(int(nz[-1]).bit_length()):z+=np.roll(z,-(1<<j),axis=1)
            v+=z[:,0]
        out+=coef*v**power
    return out

def correction(x,y,p,terms,lam):
    """Small nonlinear alternative from calibration covariance directions.
    Each squared dot is an actual ciphertext product, accounted by schedule.
    """
    x=np.asarray(x,float).reshape(len(x),-1);res=y-evaluate(x,p);_,_,v=np.linalg.svd(x-x.mean(0),full_matrices=False)
    u=v[:min(16,len(v))];z=x@u.T;u=u/np.maximum(np.sqrt(np.mean(z*z,0)),1e-7)[:,None];z=x@u.T
    score=np.abs((z*z-(z*z).mean(0)).T@(res-res.mean()))/np.maximum(np.std(z*z,0),1e-8);ids=np.argsort(-score)[:terms];q,b=ridge(z[:,ids]**2,res,lam)
    return dict(p,u=u[ids],q=q,powers=np.full(len(ids),2,dtype=int),b=np.array(float(p['b'])+float(b)))

def encode_tokens(embeddings,basis,bins,fine=16):
    """Requester boundary: frozen embeddings only, public linear projection,
    then token-count-weighted contiguous binning matching the capture contract.
    No model layers, labels or contextual attention. Input [tokens,hidden].
    """
    x=np.asarray(embeddings,np.float32)@np.asarray(basis,np.float32)
    if not len(x) or fine%bins:raise ValueError('ENCODING_SHAPE')
    chunks=np.array_split(x,fine);counts=np.array([len(c) for c in chunks],np.float32)
    z=np.stack([c.mean(0) if len(c) else np.zeros(x.shape[1],np.float32) for c in chunks]);g=fine//bins;c=counts.reshape(bins,g)
    return (z.reshape(bins,g,-1)*c[...,None]).sum(1)/np.maximum(c.sum(1)[:,None],1)
