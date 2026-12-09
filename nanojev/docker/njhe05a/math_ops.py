"""Public, data-independent choices for the two-operation optimization bakeoff."""
import numpy as np
from numpy.polynomial.chebyshev import chebinterpolate, chebval

CASES = ('norm_control','norm_cache','norm_degree','norm_common','norm_packed','q_control','q_packed','q_periodic','q_chunked')

def normalization_ranges(plan, packed=False, reduce_degree=False):
    ranges=[dict(plan['polynomial_ranges'][f'layers.0.pre_attn.token{i}']) for i in range(4)]
    if packed:
        ranges=[dict(ranges[0],lo=min(r['lo'] for r in ranges),hi=max(r['hi'] for r in ranges),degree=max(r['degree'] for r in ranges),newton_steps=max(r.get('newton_steps',0) for r in ranges))]
    for r in ranges:
        if reduce_degree:
            lo,hi=r['lo'],r['hi']; t=np.linspace(-1,1,16385); x=(hi+lo)/2+(hi-lo)/2*t
            for d in range(3,r['degree']+1,2):
                c=chebinterpolate(lambda z: 1/np.sqrt((hi+lo)/2+(hi-lo)/2*z),d)
                error=float(np.max(np.abs(chebval(t,c)*np.sqrt(x)-1)))
                if error <= 0.001:
                    r.update(degree=d,newton_steps=0,sampled_relative_rsqrt_error=error); break
    return ranges

def periodic_input(tokens):
    """4 tokens in lanes 0..3; repeat the 1024 features four times."""
    a=np.asarray(tokens); assert a.shape==(4,1024)
    out=np.zeros((1024,8),dtype=np.float64); out[:,:4]=a.T
    return np.tile(out,(4,1)).reshape(-1)

def periodic_diagonal(w,k,g):
    assert w.shape==(1024,1024)
    i=np.arange(1024); return np.tile(np.roll(w[i,(i+k)%1024],g),4)

def groups_for(chunk):
    assert chunk in (1024,256,128,64)
    return [range(i,i+chunk) for i in range(0,1024,chunk)]
