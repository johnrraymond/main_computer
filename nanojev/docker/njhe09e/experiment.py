"""NJHE09E: calibration-only whole-function surrogate and independent task deck."""
from __future__ import annotations
import hashlib, json, itertools, random
import numpy as np

MODEL='Qwen/Qwen3-0.6B'
REVISION='c1899de289a04d12100db370d81485cdf75e47ca'
SEEDS=(62028430,62028431,62028432,62028433,62028434)
FAMILIES=('reserve','throughput','net_yield','expected_value')

def digest(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def save(p,x):
    t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(x,indent=2,allow_nan=False),encoding='utf-8');t.replace(p)

def deck(seeds,n):
    if len(set(seeds))!=len(seeds) or n<1:raise ValueError('SEEDS_OR_COUNT')
    seen=set();out={}
    for seed in seeds:
        rng=random.Random(seed);rows=[]
        for family in FAMILIES:
            for i in range(n):
                while True:
                    a,b=[tuple(rng.randint(2,97) for _ in range(3)) for j in range(2)]
                    key=(family,*sorted((a,b)))
                    if family=='reserve':
                        values=[x-y-z for x,y,z in (a,b)];fmt=lambda x:f'stock {x[0]}, demand {x[1]}, mandatory reserve {x[2]}'
                        question='Which option has more resources left after demand and mandatory reserve?'
                    elif family=='throughput':
                        values=[min(x,y,z) for x,y,z in (a,b)];fmt=lambda x:f'input {x[0]}, factory {x[1]}, transport {x[2]} units per day'
                        question='Which supply chain delivers more units per day through its bottleneck?'
                    elif family=='net_yield':
                        values=[x*y-z for x,y,z in (a,b)];fmt=lambda x:f'{x[0]} batches, {x[1]} credits per batch, fixed cost {x[2]}'
                        question='Which production plan has greater net credits?'
                    else:
                        values=[x*y-z*100 for x,y,z in (a,b)];fmt=lambda x:f'{x[0]} percent chance of earning {x[1]} credits, guaranteed cost {x[2]}'
                        question='Which proposal has greater expected net credits?'
                    if key not in seen and values[0]!=values[1]:break
                seen.add(key)
                for rev in (False,True):
                    order=(1,0) if rev else (0,1);opts=(a,b);gold=1 if values[order[0]]>values[order[1]] else -1
                    prompt=f'{question}\nA: {fmt(opts[order[0]])}.\nB: {fmt(opts[order[1]])}.\nAnswer only A or B.'
                    rows.append(dict(seed=seed,family=family,pair=f'{seed}:{family}:{i}',reverse=rev,prompt=prompt,gold=gold))
        out[seed]=rows
    return out

def metrics(y,rows):
    y=np.asarray(y);assert y.shape==(len(rows),) and np.isfinite(y).all()
    ok=np.sign(y)==np.array([r['gold'] for r in rows]);groups={}
    for good,r in zip(ok,rows):groups.setdefault(r['pair'],[]).append(bool(good))
    assert all(len(v)==2 for v in groups.values())
    return dict(accuracy=float(ok.mean()),pair_accuracy=sum(all(v) for v in groups.values())/len(groups),pairs=len(groups),readouts=len(rows),families={f:float(ok[[r['family']==f for r in rows]].mean()) for f in FAMILIES})

def basis_from_rows(weights,rank):
    # The columns are right singular vectors of a stack of actual frozen weights.
    a=np.asarray(weights,dtype=np.float64);assert a.ndim==2 and np.isfinite(a).all()
    _,_,v=np.linalg.svd(a,full_matrices=False);return v[:rank].T.copy()

def ridge(z,y,lam=.01):
    design=np.column_stack((np.ones(len(z)),z));p=np.eye(design.shape[1])*lam;p[0,0]=0
    return np.linalg.solve(design.T@design+p,design.T@y)

def quant(a,bits):
    a=np.asarray(a,dtype=np.float64)
    if not bits:return a.copy()
    m=np.max(np.abs(a));return a.copy() if m==0 else np.round(a/m*(2**(bits-1)-1))*m/(2**(bits-1)-1)

def candidates(maxrank):
    small=min(8,maxrank);large=min(32,maxrank)
    out=[]
    for i,(a,b,c) in enumerate(itertools.product((0,1),repeat=3)):
        # L8 main-effect screen: fourth factor aliases with 3-way interaction.
        out.append(dict(id=f'L8-{i}',basis='rotated' if a else 'spectral',rank=large if b else small,degree=2 if c else 1,bits=8 if a^b^c else 0))
    out += [dict(id='random-control',basis='random',rank=large,degree=1,bits=0),dict(id='dense-control',basis='dense',rank=0,degree=1,bits=0),dict(id='spectral-extreme',basis='spectral',rank=min(4,maxrank),degree=1,bits=4),dict(id='global-linear',basis='spectral',rank=large,degree=1,bits=8,pool=1),dict(id='global-quadratic',basis='rotated',rank=large,degree=2,bits=8,pool=1),dict(id='global-extreme',basis='spectral',rank=min(4,maxrank),degree=1,bits=4,pool=1)]
    return out

def encode_for(x,p):
    x=np.asarray(x);return (x[..., :x.shape[-1]//2]+x[..., x.shape[-1]//2:])/2 if int(p.get('pool',2))==1 else x

def fit(x,y,basis,cfg):
    # x is a deterministic embedding encoding, not hidden states from a clear backbone.
    pool=cfg.get('pool',2);x=encode_for(x,dict(pool=pool));n,d=x.shape;h=basis.shape[0];assert d==pool*h
    if cfg['basis']=='dense':
        mean=x.mean(0);a=x-mean;target=y-y.mean();w=a.T@np.linalg.solve(a@a.T+np.eye(n)*.01,target)
        return dict(w=w,q=np.empty(0),u=np.empty((0,d)),b=float(y.mean()-mean@w),pool=pool)
    k=cfg['rank'];v=basis[:,:k].copy();rng=np.random.default_rng(9181)
    if cfg['basis']=='rotated':v=v@np.linalg.qr(rng.standard_normal((k,k)))[0]
    if cfg['basis']=='random':v=np.linalg.qr(rng.standard_normal((h,k)))[0]
    u=np.zeros((pool*k,d))
    for j in range(pool):u[j*k:(j+1)*k,j*h:(j+1)*h]=v.T
    z=x@u.T;scale=np.maximum(np.sqrt(np.mean(z*z,axis=0)),1e-7);u=u/scale[:,None];z=x@u.T
    # Screen all quadratic components on calibration only, then refit at most 4.
    if cfg['degree']==2:
        c=ridge(np.column_stack((z,z*z)),y);idx=np.argsort(-np.abs(c[1+len(u):]),kind='stable')[:min(4,len(u))]
        c=ridge(np.column_stack((z,z[:,idx]**2)),y);q=c[1+len(u):];uu=u[idx]
    else:c=ridge(z,y);q=np.empty(0);uu=np.empty((0,d))
    w=c[1:1+len(u)]@u
    return dict(w=quant(w,cfg['bits']),q=quant(q,cfg['bits']) if len(q) else q,u=np.stack([quant(v,cfg['bits']) for v in uu]) if len(uu) else uu,b=float(c[0]),pool=pool)

def predict(x,p):
    x=encode_for(x,p);return p['b']+x@p['w']+(x@p['u'].T)**2@p['q']

def operations(p,lanes=1):
    d=len(p['w']);assert d&(d-1)==0 and lanes in (1,4)
    # Dense coefficient zeros do not save SIMD operations. Exact zero terms do.
    k=int(np.count_nonzero(p['q']));groups=(1+k+lanes-1)//lanes
    return dict(input_dimensions=d,quadratic_terms=k,zero_linear_coefficients=int(np.count_nonzero(p['w']==0)),dot_groups=groups,slots=d*lanes,dot_rotations=groups*(d.bit_length()-1),lane_reduce_rotations=0 if lanes==1 else groups*2)

def pareto(rows,cost,quality):
    return [a for a in rows if not any(cost(b)<=cost(a) and quality(b)>=quality(a) and (cost(b)<cost(a) or quality(b)>quality(a)) for b in rows)]

def shortlist(rows,limit):
    # One representative per modeled frontier tier, then quality and cost controls.
    cost=lambda r:r['operations']['dot_groups']*r['operations']['input_dimensions'];quality=lambda r:r['screen']['pair_accuracy']
    best=sorted(rows,key=lambda r:(-quality(r),-r['screen']['accuracy'],cost(r),r['id']))
    front=sorted(pareto(rows,cost,quality),key=lambda r:(cost(r),-quality(r),r['id']))
    # Reserve actual HE comparisons for linear, nonlinear and reduced-width families.
    family_best=[]
    for pool,quadratic in itertools.product((2,1),(False,True)):
        family_best.extend([r for r in best if r.get('pool',2)==pool and (r['operations']['quadratic_terms']>0)==quadratic][:1])
    ordered=[best[0],*family_best,*front,*best];return list(dict.fromkeys(r['id'] for r in ordered))[:limit]

def packed_clear(x,p,lanes):
    """Executable SIMD schedule emulation, including rotations, for unit tests."""
    x=encode_for(x,p);d=len(x);terms=[(p['w'],1.,False)]+[(u,q,True) for u,q in zip(p['u'],p['q']) if q!=0];out=np.zeros(d*lanes)
    for off in range(0,len(terms),lanes):
        g=terms[off:off+lanes];w=np.zeros((d,lanes));l=np.zeros(lanes);q=np.zeros(lanes)
        for j,(row,c,square) in enumerate(g):w[:,j]=row;(q if square else l)[j]=c
        v=(x[:,None]*w).reshape(-1)
        for s in range(d.bit_length()-1):v=v+np.roll(v,-lanes*(1<<s))
        v=v*np.tile(l,d)+v*v*np.tile(q,d)
        for s in range(lanes.bit_length()-1):v=v+np.roll(v,-(1<<s))
        out+=v
    return out+p['b']
