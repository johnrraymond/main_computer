"""Unquantized whole-function surrogate survey; no production admission."""
from __future__ import annotations
import itertools, math
import numpy as np

SCALES=(1048576,262144,65536,16384,4096)
FAMILIES={'affine':6,'rank':8,'rotation':8,'sparsity':6,'fusion':6,'polynomial':6,'context':8}
HYBRIDS=('rotation+rank','rotation+sparsity','rank+fusion','affine+context','affine+quadratic','fusion+polynomial','rotation+rank+sparsity','tensor+context')

def configs():
    out=[]
    def add(f,i,kind):
        d=dict(id=f'{f}-{i:02}',family=f,kind=kind,budget=SCALES[i%5],rank=(4,8,16,32,64,128,256,512)[i%8],basis='spectral',pool=2,degree=1,terms=0,sparse=0,lam=(.01,.1,1.)[i%3],seed=9181+i)
        if 'rotation' in f: d['basis']=('hadamard','orthogonal','pca','spectral')[i%4]
        if 'sparsity' in f: d['sparse']=(.25,.5,.75)[i%3]; d['block']= (1,8,32)[(i//2)%3]
        if 'fusion' in f: d['fusion']=(1,2,4)[i%3]
        if 'polynomial' in f or 'quadratic' in f: d['degree']=2 if 'quadratic' in f else (2,3)[i%2]; d['terms']=(2,4,8,16)[i%4]
        if 'context' in f: d['pool']=(1,2,4,8)[i%4]
        if 'tensor' in f: d['tensor']=True
        if f=='affine': d['basis']='dense'; d['pool']=(1,2,4)[i%3]
        out.append(d)
    for f,n in FAMILIES.items():
        for i in range(n):add(f,i,'individual')
    for f in HYBRIDS:
        for i in range(4):add(f,i,'interaction')
    for i in range(16):
        add('control',i,'control');d=out[-1];d.update(basis=('dense','spectral','random','pca')[i%4],pool=(1,2,4,8)[i//4],target='shuffled' if i in (10,11) else ('gold' if i in (14,15) else 'teacher'),degree=1)
    assert len(out)==96 and len({c['id'] for c in out})==96
    return out

def pool(x,n):
    # x is eight contiguous means, weighted by true token counts.
    a,c=x; b,h=a.shape[1:]; assert b==8 and 8%n==0
    a=a.reshape(len(a),n,8//n,h);c=c.reshape(len(a),n,8//n)
    return ((a*c[...,None]).sum(2)/np.maximum(c.sum(2)[...,None],1)).reshape(len(a),n*h)

def ridge(x,y,lam):
    m=x.mean(0); v=x-m; t=y-y.mean()
    w=(v.T@np.linalg.solve(v@v.T+lam*np.eye(len(v)),t) if len(v)<v.shape[1] else np.linalg.solve(v.T@v+lam*np.eye(v.shape[1]),v.T@t))
    return w,float(y.mean()-m@w)

def fit(raw,y,bases,c,hidden=None,gold=None):
    x=pool(raw,c['pool']);n,d=x.shape;h=d//c['pool'];rng=np.random.default_rng(c['seed']);k=min(c['rank'],h);mode=c['basis'];v=bases['spectral'][:,:k]
    if mode=='random':v=np.linalg.qr(rng.standard_normal((h,k)))[0]
    elif mode=='pca':v=np.linalg.svd(x.reshape(-1,h)-x.reshape(-1,h).mean(0),full_matrices=False)[2][:k].T
    elif mode=='orthogonal':
        # Rotate full sampled basis BEFORE truncation, not only the retained subspace.
        full=bases['spectral'];v=(full@np.linalg.qr(rng.standard_normal((full.shape[1],full.shape[1])))[0])[:,:k]
    elif mode=='hadamard':
        H=np.ones((1,1));
        while H.shape[0]<h:H=np.block([[H,H],[H,-H]])
        v=H[:,:k]/math.sqrt(h)
    if c.get('tensor'):
        # Separable context x feature basis: first temporal mode and spectral channels.
        u=np.tile(v.T,(1,c['pool']))/math.sqrt(c['pool'])
    elif mode=='dense':u=None
    else:u=np.kron(np.eye(c['pool']),v.T)
    if c.get('target')=='shuffled':y=rng.permutation(y)
    elif c.get('target')=='gold':y=np.asarray(gold,float)
    if c.get('fusion'):
        # Fit consecutive affine maps through selected offline teacher layer means,
        # then algebraically fuse the maps. No teacher layer at runtime.
        if hidden is None:raise ValueError('NO_LAYER_CAPTURE')
        z=x if u is None else x@u.T
        M=np.eye(z.shape[1]);b=np.zeros(z.shape[1]);
        for layer in np.linspace(0,len(hidden)-1,c['fusion'],dtype=int):
            target=hidden[layer]@bases['spectral'][:,:k]; mu=z.mean(0); mt=target.mean(0); q=z-mu
            mat=q.T@np.linalg.solve(q@q.T+c['lam']*np.eye(n),target-mt) if n<q.shape[1] else np.linalg.solve(q.T@q+c['lam']*np.eye(q.shape[1]),q.T@(target-mt))
            bias=mt-mu@mat; M=M@mat;b=b@mat+bias;z=z@mat+bias
        tail,offset=ridge(z,y,c['lam']);base=M@tail;w=base if u is None else base@u; bias=float(offset+b@tail)
        # Use fused bias directly. For nonlinear variants, the correction is fit below.
        basew=w.copy();baseb=bias
    else:
        z=x if u is None else x@u.T;w,bias=ridge(z,y,c['lam']);basew=w if u is None else w@u;baseb=bias
    # Sparse pruning is refitted in original input coordinates; zeros only save
    # encrypted work when an entire packed chunk is zero.
    if c['sparse']:
        block=c.get('block',1); groups=np.array_split(np.arange(d),math.ceil(d/block)); keep=max(1,math.ceil(len(groups)*(1-c['sparse']))); ids=np.concatenate([groups[i] for i in np.argsort([np.linalg.norm(basew[g]) for g in groups])[-keep:]]); w,bias=ridge(x[:,ids],y,c['lam']);basew=np.zeros(d);basew[ids]=w;baseb=bias
    U=np.empty((0,d));Q=np.empty(0);powers=np.empty(0,dtype=int)
    if c['terms']:
        uu=u if u is not None else np.eye(d)[:min(d,64)];z=x@uu.T; scale=np.maximum(np.sqrt(np.mean(z*z,axis=0)),1e-7);uu=uu/scale[:,None];z=z/scale; residual=y-(x@basew+baseb);f=z**c['degree']; corr=np.abs((f-f.mean(0)).T@(residual-residual.mean()))/np.maximum(np.linalg.norm(f-f.mean(0),axis=0),1e-9); count=min(c['terms'],len(uu),max(0,(c['budget']-d-1)//(d+1)));ids=np.argsort(-corr)[:count];U=uu[ids];Q,extra=ridge(f[:,ids],residual,c['lam']);baseb+=extra;powers=np.full(count,c['degree'],int)
    return dict(w=basew,b=np.array(baseb),u=U,q=Q,powers=powers,pool=np.array(c['pool']))

def predict(raw,p):
    x=pool(raw,int(p['pool']));return p['b']+x@p['w']+((x@p['u'].T)**p['powers'])@p['q']

def schedule(p,slots=8192):
    d=len(p['w']); groups=[]
    for w,power,coef in [(p['w'],1,1.),*zip(p['u'],p['powers'],p['q'])]:
        if coef==0:continue
        chunks=[]
        for start in range(0,d,slots):
            a=w[start:start+slots]
            if np.any(a):chunks.append((start,len(a),int(np.flatnonzero(a)[-1]).bit_length()))
        if chunks:groups.append(dict(power=int(power),chunks=chunks))
    # Every nonempty chunk uses one ct-pt multiplication and rotations up to the last active slot;
    # no savings credited for zeros within a nonempty chunk.
    chunks=sum(len(g['chunks']) for g in groups);rot=sum(c[2] for g in groups for c in g['chunks']);ctct=sum(g['power']-1 for g in groups);pt=chunks+sum(g['power']>1 for g in groups);add=rot+sum(len(g['chunks'])-1 for g in groups)+max(0,len(groups)-1)+1
    return dict(coefficients=int(p['w'].size+p['u'].size+p['q'].size+1),nonzero=int(np.count_nonzero(p['w'])+np.count_nonzero(p['u'])+np.count_nonzero(p['q'])+bool(p['b'])),ct_pt=pt,ct_ct=ctct,rotations=rot,additions=add,secret_depth=max([g['power']-1 for g in groups]+[0]),slots=slots,groups=groups,proxy_cost=pt+rot+3*ctct+add*.1)

def emulated(raw,p,slots=8192):
    x=pool(raw,int(p['pool']));out=np.full(len(x),float(p['b']));
    for w,power,coef in [(p['w'],1,1.),*zip(p['u'],p['powers'],p['q'])]:
        v=np.zeros(len(x))
        for start in range(0,x.shape[1],slots):
            a=w[start:start+slots]
            if not np.any(a):continue
            z=np.zeros((len(x),slots));z[:,:len(a)]=x[:,start:start+len(a)]*a
            for j in range(int(np.flatnonzero(a)[-1]).bit_length()):z+=np.roll(z,-(1<<j),axis=1)
            v+=z[:,0]
        out+=coef*v**power
    return out
