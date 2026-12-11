"""SC20A exact individual preference adapter; no production policy change."""
from fractions import Fraction as Q
import math
import numpy as np
from tools import nanojev_sc19e_bias_math as M
from tools import nanojev_sc19e_bias_smoke as A
from tools import nanojev_sc08b_gs04b3d as D

MAX_OFFSET = Q(1,160)  # historical absolute bound at influence 5
NEUTRAL = M.shard([1]*7)

def individual(seed, actor, words=None):
    words = A.dictionary() if words is None else words
    affix = A.generated_affix(A.rng_for(seed, f'actor-{actor}-affix'), words)
    r = A.rng_for(seed, f'actor-{actor}-weights')
    body = dict(actor=actor, affixId=A.digest(affix), words=affix,
                biasShard=M.shard([r.randrange(7) for _ in M.FACULTIES]), generationSeed=A.digest([seed,actor]))
    body['biasId'] = A.digest(body['biasShard'])
    return dict(body, generationId=A.digest(body))

def quantized(paths, caps):
    if tuple(D.FACULTIES) != M.FACULTIES: raise ValueError('FACULTY_ORDER_DRIFT')
    x = np.asarray([D.faculties(h,caps) for h in paths],dtype=float)
    if x.shape != M.SHAPE or not np.isfinite(x).all() or np.min(x)<0 or np.max(x)>1:
        raise ValueError('PREFERENCE_FORECAST_DOMAIN')
    result = np.rint(x*1000).astype(int).tolist()
    M.tensor(result)
    return result

def weights(bias):
    w = M.weights(bias)
    if any(x>6 for x in w): raise ValueError('BIAS_OUTSIDE_QUALIFIED_DOMAIN')
    return w

def preference(a,b,bias):
    """Fixed-scale centered individual preference; preserves absolute strength.
    The common weight component is removed, so uniform weights give zero.
    A fixed denominator of 7*6*1000 bounds the result without normalizing away
    a change of individual strength. This insertion is experimental.
    """
    w=weights(bias)
    result=(M.difference(a,b,bias)-Q(sum(w),7)*M.difference(a,b,NEUTRAL))/42000
    if abs(result)>1: raise ValueError('PREFERENCE_BOUND_DRIFT')
    return result

def score(d,caps,bias):
    base=list(d['scores']); eligible=list(d.get('eligibleFinalists',[0]))
    if not base or not all(math.isfinite(x) for x in base) or not eligible or len(set(eligible))!=len(eligible): raise ValueError('INVALID_MATH_SCORES')
    if any(type(i) is not int or not 0<=i<len(base) for i in eligible): raise ValueError('INVALID_ELIGIBILITY')
    if d.get('securityEligible') is not None and not set(eligible)<=set(d['securityEligible']): raise ValueError('PREFERENCE_SECURITY_DRIFT')
    if max(range(len(base)),key=base.__getitem__) not in eligible: raise ValueError('INCUMBENT_NOT_ELIGIBLE')
    weights(bias)
    if len(base)==1: return base, {'referenceIndex':0,'rows':[], 'bias':bias}
    deep={c['index']:c for c in d['finalists']}
    if len(deep)!=len(d['finalists']) or not ({0}|set(eligible))<=set(deep): raise ValueError('PREFERENCE_FRONTIER_DRIFT')
    ref=quantized(deep[0]['paths'],caps);rows=[];scores=base.copy()
    for i in eligible:
        x=quantized(deep[i]['paths'],caps)
        delta=M.difference(x,ref,bias); offset=MAX_OFFSET*preference(x,ref,bias)
        scores[i]+=float(offset)
        rows.append(dict(index=i,forecast=x,rawDifference=str(delta),offset=str(offset)))
    if max(range(len(scores)),key=scores.__getitem__) not in eligible: raise ValueError('PREFERENCE_SELECTION_OUTSIDE_ELIGIBILITY')
    return scores,dict(referenceIndex=0,referenceForecast=ref,rows=rows,bias=bias,maxOffset=str(MAX_OFFSET),units='weighted faculty score; fixed-scale centered residual')
