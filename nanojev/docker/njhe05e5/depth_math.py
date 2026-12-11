"""Fixed public-domain depth candidates; no private-dependent parameter choices."""
from functools import lru_cache
import math, json
from pathlib import Path
import numpy as np
from numpy.polynomial import Polynomial, Chebyshev
from block_math import coefficients, SCORE_LIMIT
from attention_math import exact_prob
from speed_math import policy as old_policy, reciprocal, evaluate

METHODS=('early6','factor6','factor5')

def rounds_for(method):
    if method not in METHODS: raise ValueError('DEPTH_METHOD')
    return 5 if method=='factor5' else 6

@lru_cache(maxsize=32)
def factors(lo,hi,cs):
    """Convert to real factors in raw x, normalized at interval midpoint.
    This removes the ciphertext affine coordinate transform. Check the
    reconstruction on a dense public grid before admitting a factorization.
    """
    p=Polynomial(cs); center=(lo+hi)/2; radius=(hi-lo)/2
    roots=list(p.roots()); fs=[]
    while roots:
        z=roots.pop(0)
        if abs(z.imag)<1e-7:
            f=Polynomial([-float(z.real),1.])
        else:
            j=min(range(len(roots)),key=lambda j:abs(roots[j]-z.conjugate()))
            w=roots.pop(j)
            if abs(w-z.conjugate())>1e-6: raise ValueError('FACTOR_CONJUGATE')
            f=Polynomial([float((z*w).real),float(-(z+w).real),1.])
        if abs(f(0))<1e-12: raise ValueError('FACTOR_ZERO_CENTER')
        f=f/f(0); fs.append(f(Polynomial([-center/radius,1/radius])))
    fs.sort(key=lambda f:f.degree()); fs[0]=fs[0]*p(0)
    grid=np.linspace(lo,hi,32769); want=p((grid-center)/radius); actual=np.prod([f(grid) for f in fs],axis=0)
    if not np.allclose(actual,want,rtol=2e-9,atol=2e-10): raise ValueError('FACTOR_RECONSTRUCTION')
    return tuple(tuple(float(x) for x in f.coef) for f in fs)

def decorate(spec):
    return dict(spec,factors=[list(x) for x in factors(spec['lo'],spec['hi'],tuple(spec['coefficients']))])

@lru_cache(maxsize=8)
def build_policy(method):
    rounds=rounds_for(method); sp=old_policy('coarse3')
    if rounds==6:
        exp,initial,squares=sp['exp'],sp['initial'],sp['squares']
    else:
        exp=dict(function='exp',lo=-2.,hi=2.,degree=11)
        # coefficients in normalized t=x/2, as required by the factor evaluator
        exp['coefficients']=Chebyshev(coefficients('exp',-2.,2.,11)).convert(kind=Polynomial).coef.tolist()
        grid=np.linspace(-2,2,32769); exp['sampled_error']=float(np.max(np.abs(evaluate(grid,exp)/np.exp(grid)-1)))
        initial=reciprocal(.99*math.exp(-2),1.01*math.exp(2),9)
        squares=[reciprocal(.16,1.44,3)]*3+[reciprocal(.16,1.44,5),reciprocal(.225,1.103,9)]
    e=initial['relative_residual_bound']+.002
    for spec in squares:
        if not (spec['lo']<=(1-e)**2/4 and spec['hi']>=(1+e)**2): raise ValueError('NORMALIZATION_INVARIANT')
        e=spec['relative_residual_bound']+.002
    return dict(exp=decorate(exp),initial=decorate(initial),squares=[decorate(x) for x in squares],rounds=rounds,public_score_bound=SCORE_LIMIT,context_min_level=10,intermediate_row_sum_disturbance_budget=.002,exp_refresh_level=12 if method!='factor6' else None,score_scale_fused=True)

@lru_cache(maxsize=8)
def policy(method):
    # Serialized once at patch build time: root solver/BLAS differences between
    # Windows and the Linux worker must not create mismatched circuits.
    rounds_for(method)
    return json.loads(Path(__file__).with_name('public_policies.json').read_text(encoding='utf-8'))[method]

def approximate_depth(scores,method):
    s=np.asarray(scores,dtype=np.float64); sp=policy(method)
    if s.shape!=(16,4,4) or not np.isfinite(s).all() or np.abs(s).max()>SCORE_LIMIT: raise ValueError('PUBLIC_SCORE_BOUND')
    def ev(x,spec): return np.prod([Polynomial(f)(x) for f in spec['factors']],axis=0)
    p=ev(s/2**sp['rounds'],sp['exp'])*np.tril(np.ones((4,4)))/np.arange(1,5).reshape(4,1); domains=[]
    for i,spec in enumerate([sp['initial']]+sp['squares']):
        if i: p=p*p
        den=p.sum(axis=-1,keepdims=True)
        if not np.all((den>=spec['lo'])&(den<=spec['hi'])): raise ValueError('PUBLIC_RECIPROCAL_BOUND:'+str(i))
        p=p*ev(den,spec); sums=p.sum(axis=-1)
        domains.append(dict(stage=i,minimum=float(den.min()),maximum=float(den.max()),row_sum_min=float(sums.min()),row_sum_max=float(sums.max())))
    return p,domains
