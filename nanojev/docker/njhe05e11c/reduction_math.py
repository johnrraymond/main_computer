"""Fixed public Coarse3 polynomial basis rewrites; no secret-domain tuning."""
import json
from pathlib import Path
from functools import lru_cache
import numpy as np
from numpy.polynomial import Polynomial
from speed_math import policy, evaluate

METHODS=('control','fused_affine','fused_pack','fused_pack_early','raw_cubic','raw')
RAW_METHODS=('raw_cubic','raw')
FUSED_METHODS=('fused_affine','fused_pack','fused_pack_early')

def build_raw():
    sp=policy('coarse3')
    def raw(s):
        lo,hi=s['lo'],s['hi']; c=Polynomial(s['coefficients'])(Polynomial([-(lo+hi)/(hi-lo),2/(hi-lo)])).coef.tolist()
        grid=np.linspace(lo,hi,32769)
        if not np.allclose(Polynomial(c)(grid),evaluate(grid,s),atol=2e-9,rtol=2e-9): raise ValueError('RAW_BASIS_DIFFERENTIAL')
        return dict(lo=-1.,hi=1.,degree=s['degree'],coefficients=c)
    return dict(exp=raw(sp['exp']),initial=raw(sp['initial']),squares=[raw(s) for s in sp['squares']])

@lru_cache(maxsize=1)
def raw_policy():
    return json.loads(Path(__file__).with_name('raw_policy.json').read_text(encoding='utf-8'))

def raw_spec(spec):
    sp=policy('coarse3'); rp=raw_policy()
    for original,new in [(sp['exp'],rp['exp']),(sp['initial'],rp['initial'])]+list(zip(sp['squares'],rp['squares'])):
        if spec==original: return new
    raise ValueError('UNRECOGNIZED_PUBLIC_POLYNOMIAL')
