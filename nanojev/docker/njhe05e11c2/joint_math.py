"""Public final reciprocal degree-seven candidate, retaining all prior rounds."""
from functools import lru_cache
import copy
import numpy as np
from speed_math import policy, reciprocal, evaluate
from attention_math import exact_prob

@lru_cache(maxsize=2)
def joint_policy(reduced=True):
    p=copy.deepcopy(policy('coarse3'))
    if reduced: p['squares'][-1]=reciprocal(.225,1.103,7)
    e=p['initial']['relative_residual_bound']+p['intermediate_row_sum_disturbance_budget']
    for s in p['squares']:
        if not s['lo']<=(1-e)**2/4 or not s['hi']>=(1+e)**2: raise ValueError('NORMALIZATION_INVARIANT')
        e=s['relative_residual_bound']+p['intermediate_row_sum_disturbance_budget']
    return p

def approximate(scores,reduced=True):
    p=joint_policy(reduced); scores=np.asarray(scores,dtype=np.float64)
    if scores.shape!=(16,4,4) or not np.isfinite(scores).all() or np.max(np.abs(scores))>p['public_score_bound']: raise ValueError('PUBLIC_SCORE_BOUND')
    z=evaluate(scores/64,p['exp'])*np.tril(np.ones((4,4)))/np.arange(1,5).reshape(4,1); domains=[]
    for i,s in enumerate([p['initial']]+p['squares']):
        if i: z=z*z
        d=z.sum(axis=-1,keepdims=True)
        if not np.all((d>=s['lo'])&(d<=s['hi'])): raise ValueError('PUBLIC_RECIPROCAL_BOUND:'+str(i))
        z=z*evaluate(d,s)
        domains.append(dict(stage=i,minimum=float(d.min()),maximum=float(d.max()),row_sum_min=float(z.sum(axis=-1).min()),row_sum_max=float(z.sum(axis=-1).max())))
    return z,domains
