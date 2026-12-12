"""Fixed public normalization policies, with analytic reciprocal residual bounds."""
from functools import lru_cache
import numpy as np
from numpy.polynomial import Polynomial, Chebyshev
from block_math import coefficients, SCORE_LIMIT
from attention_math import exact_prob, specs, schedule

METHODS=('coarse3','direct5','direct7')
# Row-sum invariant after a normalization with relative reciprocal error e:
# 1-e <= sum(p) <= 1+e. With n<=4, sum(p*p) is in [(1-e)^2/4,(1+e)^2].
# The bounds below include extra room for numerical error; no secret adaptation.
@lru_cache(maxsize=32)
def reciprocal(lo,hi,degree):
    center=(hi+lo)/2; radius=(hi-lo)/2; t0=-center/radius
    cheb=Chebyshev.basis(degree+1)
    residual=cheb.convert(kind=Polynomial)/cheb(t0)
    q,rem=divmod(Polynomial([1])-residual,Polynomial([center,radius]))
    if np.max(np.abs(rem.coef))>1e-10: raise ValueError('RECIPROCAL_DIVISION')
    return dict(lo=lo,hi=hi,degree=degree,coefficients=q.coef.tolist(),relative_residual_bound=float(abs(1/cheb(t0))))

@lru_cache(maxsize=8)
def policy(method):
    if method not in METHODS: raise ValueError('SPEED_METHOD')
    exp=dict(specs(6)['exp'],degree=7)
    exp['coefficients']=Chebyshev(coefficients('exp',-1.,1.,7)).convert(kind=Polynomial).coef.tolist()
    grid=np.linspace(-1,1,32769); exp['sampled_error']=float(np.max(np.abs(Polynomial(exp['coefficients'])(grid)/np.exp(grid)-1)))
    if method=='coarse3':
        initial=reciprocal(.35,2.8,3); squares=[reciprocal(.16,1.44,3)]*4+[reciprocal(.16,1.44,5),reciprocal(.225,1.103,9)]
    elif method=='direct5':
        initial=reciprocal(.35,2.8,5); squares=[reciprocal(.225,1.103,5)]*5+[reciprocal(.24,1.05,7)]
    else:
        initial=reciprocal(.35,2.8,7); squares=[reciprocal(.24,1.05,7)]*6
    # Prove containment under a conservative absolute row-sum disturbance.
    e=initial['relative_residual_bound']+.002
    for spec in squares:
        if not (spec['lo']<=(1-e)**2/4 and spec['hi']>=(1+e)**2): raise ValueError('NORMALIZATION_INVARIANT')
        e=spec['relative_residual_bound']+.002
    return dict(exp=exp,initial=initial,squares=squares,public_score_bound=SCORE_LIMIT,context_min_level=10,intermediate_row_sum_disturbance_budget=.002)

def evaluate(x,spec):
    lo,hi=spec['lo'],spec['hi']; return Polynomial(spec['coefficients'])((2*x-lo-hi)/(hi-lo))

def approximate_speed(scores,method):
    scores=np.asarray(scores,dtype=np.float64)
    if scores.shape!=(16,4,4) or not np.isfinite(scores).all() or np.max(np.abs(scores))>SCORE_LIMIT: raise ValueError('PUBLIC_SCORE_BOUND')
    sp=policy(method); p=evaluate(scores/64,sp['exp'])*np.tril(np.ones((4,4)))/np.arange(1,5).reshape(4,1)
    domains=[]
    for i,s in enumerate([sp['initial']]+sp['squares']):
        if i: p=p*p
        den=p.sum(axis=-1,keepdims=True)
        if not np.all((den>=s['lo'])&(den<=s['hi'])): raise ValueError('PUBLIC_RECIPROCAL_BOUND:'+str(i))
        p=p*evaluate(den,s)
        domains.append(dict(stage=i,minimum=float(den.min()),maximum=float(den.max()),row_sum_min=float(p.sum(axis=-1).min()),row_sum_max=float(p.sum(axis=-1).max())))
    return p,domains
