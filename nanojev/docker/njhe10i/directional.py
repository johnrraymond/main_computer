"""Translate the *responses* of the existing signed donor intervention.
The donor is exercised by native Qwen during calibration; these are empirical
response approximations, not a reconstruction of the internal intervention.
"""
from __future__ import annotations
import numpy as np
from rewrite import evaluate, ridge
ARMS=('neutral','plus','minus')

def need(ok,message):
    if not ok: raise ValueError(message)

def fit(x,y,p,lam=10.):
    x=np.asarray(x,float); y=np.asarray(y,float)
    need(x.ndim==2 and y.shape==(len(x),3) and len(x)>=8,'DIRECTIONAL_CALIBRATION_SHAPE')
    need(np.isfinite(x).all() and np.isfinite(y).all() and lam>0,'DIRECTIONAL_CALIBRATION_FINITE')
    need(all(np.max(np.abs(y[:,i]-y[:,0]))>1e-7 for i in (1,2)),'NO_REAL_DONOR_RESPONSE')
    base=evaluate(x,p); centered=base-base.mean()
    scale=float(centered@(y[:,0]-y[:,0].mean())/(centered@centered+1e-6))
    # Keep the candidate's frozen affine/quadratic function as the prior.
    # Fit a neutral residual and two independently observed signed contrasts.
    prior=scale*base; sigma=np.maximum(x.std(0),1e-5); z=x/sigma
    neutral,b0=ridge(z,y[:,0]-prior,lam)
    w0=scale*p['w']+neutral/sigma; b0=float(scale*p['b']+b0)
    weights=[w0]; biases=[b0]
    for i in (1,2):
        w,b=ridge(z,y[:,i]-y[:,0],lam);weights.append(w0+w/sigma);biases.append(b0+float(b))
    model=dict(weights=np.stack(weights),bias=np.array(biases),u=p['u'].copy(),q=scale*p['q'],powers=p['powers'].copy())
    validate(model); pred=np.column_stack([score(x,np.full(len(x),i),model) for i in range(3)])
    return model,dict(base_scale=scale,unique_prompt_count=len(x),neutral_mae=float(np.mean(abs(pred[:,0]-y[:,0]))),contrast_mae={a:float(np.mean(abs((pred[:,i]-pred[:,0])-(y[:,i]-y[:,0])))) for i,a in enumerate(ARMS) if i},observed_contrast_std={a:float(np.std(y[:,i]-y[:,0])) for i,a in enumerate(ARMS) if i})

def validate(p):
    w=p['weights']; b=p['bias'];u=p['u'];q=p['q'];powers=p['powers']
    need(w.ndim==2 and w.shape[0]==3 and 0<w.shape[1]<=8192 and b.shape==(3,) and u.shape==(len(q),w.shape[1]) and powers.shape==q.shape and np.all(powers==2),'DIRECTIONAL_MODEL_SHAPE')
    need(all(np.isfinite(v).all() for v in p.values()),'DIRECTIONAL_MODEL_FINITE')

def score(x,arms,p):
    x=np.asarray(x,float);arms=np.asarray(arms,int)
    need(x.ndim==2 and x.shape[1]==p['weights'].shape[1] and arms.shape==(len(x),) and np.all((arms>=0)&(arms<3)),'DIRECTIONAL_REQUEST_SHAPE')
    y=np.sum(x*p['weights'][arms],axis=1)+p['bias'][arms]+((x@p['u'].T)**p['powers'])@p['q']
    need(np.isfinite(y).all(),'DIRECTIONAL_SCORE_NONFINITE');return y

def block_size(d): return 1<<(d-1).bit_length()

def packing(x,arms,p,slots=8192):
    """Each block is one independent request. Only block-start slots are read.
    No cross-block contribution can reach a start in log2(block) rotations."""
    x=np.asarray(x,float);arms=np.asarray(arms,int);d=p['weights'].shape[1];block=block_size(d)
    need(slots%block==0 and 0<len(x)<=slots//block and x.shape==(len(arms),d),'PACKING_SHAPE')
    def pack(rows):
        out=np.zeros(slots);out.reshape(-1,block)[:len(x),:d]=rows;return out
    bias=np.zeros(slots);bias[::block][:len(x)]=p['bias'][arms]
    return pack(x),pack(p['weights'][arms]),[pack(np.broadcast_to(u,(len(x),d))) for u in p['u']],bias,block

def packed_clear(x,arms,p,slots=8192):
    result=[];block=block_size(p['weights'].shape[1]);width=slots//block
    for start in range(0,len(x),width):
        xx=x[start:start+width];aa=arms[start:start+width];v,w,us,b,block=packing(xx,aa,p,slots)
        def dot(w):
            z=v*w
            for k in range(block.bit_length()-1):z=z+np.roll(z,-(1<<k))
            return z
        y=dot(w)+b
        for u,q in zip(us,p['q']):y+=q*dot(u)**2
        result.extend(y[::block][:len(xx)])
    return np.array(result)
