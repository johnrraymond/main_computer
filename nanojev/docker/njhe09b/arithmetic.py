"""Clear reference for HE-oriented SC27 candidates. No secret rounding in
polynomial candidates, no encrypted execution, no assumed native INT speedup."""
from collections import Counter
import math
import numpy as np
from numpy.polynomial.chebyshev import chebval, chebinterpolate

CANDIDATES=('M0','M1','M2','M3','M4','M5','M4w','M6','M6q','M7','M8')

def bits(kind,site):
    if kind in ('M1','M2','M3'):return {'M1':8,'M2':6,'M3':4}[kind]
    if kind=='M5':return 2
    if kind in ('M4','M4w','M6','M6q','M7','M8'):
        end=site.rsplit('.',1)[-1]
        return 8 if end in ('q','k','selected_logits') else 4 if end in ('v','up') else 6
    return None

def activation_bits(kind,site):
    return (8 if kind=='M5' else bits(kind,site)) if kind in ('M1','M2','M3','M4','M5') else None

def pow2(x):
    return 2.**math.ceil(math.log2(max(float(x),2.**-40)))

def integer_weight(w,b,torch):
    """Symmetric dyadic row scales; ternary uses the mean magnitude as a
    public scale rounded up to a power of two. Return dequantized weight for
    clear simulation, not an encrypted integer matrix multiplication."""
    limit=(1<<(b-1))-1
    if b==2:
        bound=w.abs().mean(-1,keepdim=True)
    else:bound=w.abs().amax(-1,keepdim=True)/limit
    s=torch.pow(2.,torch.ceil(torch.log2(bound.clamp_min(2.**-40))))
    q=(w/s).round().clamp(-limit,limit)
    return q.to(torch.int8),s

def quant_weight(w,b,torch):
    q,s=integer_weight(w,b,torch);return q.float()*s

def quant_activation(x,b,bound,torch):
    limit=(1<<(b-1))-1;s=pow2(bound/limit)
    return (x/s).round().clamp(-limit,limit)*s, s*limit

class Collector:
    def __init__(self,torch):self.torch=torch;self.data={};self.calls=Counter()
    def __call__(self,k,x):
        if not x.numel():return
        lo,hi=self.torch.aminmax(x.detach().float());p=self.data.get(k)
        self.data[k]=(lo,hi) if p is None else (self.torch.minimum(lo,p[0]),self.torch.maximum(hi,p[1]));self.calls[k]+=1
    def result(self):
        r={k:[float(a),float(b)] for k,(a,b) in self.data.items()}
        if not all(math.isfinite(a) and math.isfinite(b) and a<=b for a,b in r.values()):raise ValueError('NONFINITE_CALIBRATION')
        return r

def interval(a,b,positive=False):
    if positive:
        if a<=0 or b<a:raise ValueError('POSITIVE_CALIBRATION_DOMAIN')
        return a*.8,max(b*1.2,a*1.21)
    pad=max((b-a)*.1,1e-4);return a-pad,b+pad

def fit(fn,a,b,cap=15,tol=.03):
    """Chebyshev interpolation, NOT certified minimax. Map from the lower
    endpoint to avoid cancellation to zero on wide positive domains. Degree
    selection is calibration-only; an unmet local target is not a pass."""
    width=b-a
    if not (math.isfinite(a) and math.isfinite(b) and math.isfinite(width) and width>0):raise ValueError('POLY_DOMAIN')
    f={'rsqrt':lambda x:1/np.sqrt(x),'silu':lambda x:x/(1+np.exp(-np.clip(x,-700,700))),
       'exp_half':lambda x:np.exp(x/2),'reciprocal':lambda x:1/x}[fn]
    positive=fn in ('rsqrt','reciprocal')
    if positive and a<=0:raise ValueError('POLY_POSITIVE_DOMAIN')
    def from_unit(t):
        # (a+b)/2+(b-a)/2*t can round x(-1) to zero even if a>0.
        return np.clip(a+width*((np.asarray(t)+1)*.5),a,b)
    try:
        with np.errstate(divide='raise',invalid='raise',over='raise',under='ignore'):
            t=np.unique(np.r_[np.linspace(-1,1,2049),np.cos(np.linspace(0,np.pi,1025))]);x=from_unit(t)
            if positive:
                x=np.unique(np.r_[x,np.geomspace(a,b,2049),a,b]);t=2*((x-a)/width)-1
            y=f(x)
            for d in sorted(set([d for d in (1,3,7,15,31) if d<=cap]+[cap])):
                c=chebinterpolate(lambda z:f(from_unit(z)),d)
                den=np.maximum(abs(y),.1 if fn=='silu' else (1e-6 if fn=='exp_half' else 1e-30))
                err=float(np.max(abs(chebval(t,c)-y)/den))
                if err<=tol:break
    except FloatingPointError as e:raise ValueError('NONFINITE_POLYNOMIAL:'+fn) from e
    if not np.isfinite(c).all() or not math.isfinite(err):raise ValueError('NONFINITE_POLYNOMIAL')
    return dict(function=fn,lo=a,hi=b,degree=d,coefficients=c.tolist(),sampled_local_error=err,local_target_met=err<=tol)

def freeze(ranges,cap=15,tol=.03):
    polys={};attn={};quadratic={};errors={};constants={};bounds={}
    for k,(a,b) in sorted(ranges.items()):
        if k.endswith('.linear_input'):bounds[k]=max(abs(a),abs(b),1e-8)*1.25
        elif k.endswith('.scores'):
            s=k.removesuffix('.scores');lo,hi=interval(a,b);shift=hi
            lm=ranges[s+'.logmeanexp'];l,h=interval(*lm)
            # Fit exp(score-public upper) as square of a polynomial, then
            # normalize by a polynomial of the PUBLIC-row-length mean.
            # Denominator domain is empirical, not a worst-case proof.
            center=(lo+hi)/2;radius=(hi-lo)/2
            quadratic[s]=dict(shift=center,exp=dict(function='positive_affine',lo=-radius,hi=radius,degree=1,coefficients=[1.,.5],sampled_local_error=None,local_target_met=None),reciprocal=fit('reciprocal',.25,2.25,cap,tol))
            try:
                low,high=math.exp(l-shift),math.exp(h-shift)
                if low<1e-30 or high>1e30:raise ValueError('ATTENTION_RECIPROCAL_RANGE:'+s)
                rl,rh=interval(low,high,True)
                attn[s]=dict(shift=shift,exp=fit('exp_half',lo-shift,hi-shift,cap,tol),reciprocal=fit('reciprocal',rl,rh,cap,tol))
            except (ValueError,OverflowError) as e:errors[s]=str(e)
        elif k.endswith('.logmeanexp'):continue
        elif k.endswith(('.first','.rest')):
            is_silu=k.rsplit('.',1)[0].endswith('.gated')
            lo,hi=interval(a,b,not is_silu);fn='silu' if is_silu else 'rsqrt'
            polys[k]=fit(fn,lo,hi,cap,tol)
            if not is_silu:constants[k]=1/math.sqrt(math.sqrt(a*b))
        else:raise ValueError('UNKNOWN_CALIBRATION_SITE:'+k)
    return dict(polynomials=polys,attention=attn,quadratic_attention=quadratic,exp_policy_errors=errors,constants=constants,linear_bounds=bounds,degree_cap=cap,local_error_target=tol)

def poly(x,s):
    """Balanced Chebyshev recurrence; same graph counted by poly_cost."""
    t=(2*x-(s['lo']+s['hi']))/(s['hi']-s['lo']);memo={0:1.,1:t}
    def term(j):
        if j not in memo:
            a=j//2;b=j-a;memo[j]=2*term(a)*term(b)-term(b-a)
        return memo[j]
    y=0.
    for j,c in enumerate(s['coefficients']):
        if c:y=y+c*term(j)
    return y+0*x if not hasattr(y,'shape') else y

def poly_cost(s):
    memo={0:0,1:0};products=0;public=1
    def term(j):
        nonlocal products,public
        if j not in memo:
            a=j//2;b=j-a;memo[j]=max(max(term(a),term(b))+1,term(b-a));products+=1;public+=1
        return memo[j]
    d=0
    for j,c in enumerate(s['coefficients']):
        if j and c:d=max(d,term(j));public+=1
    return dict(ct_product_depth=d,ct_products=products,public_products=public)

class Policy:
    def __init__(self,kind,torch,fixed=None,observe=None):
        self.kind=kind;self.t=torch;self.fixed=fixed;self.observe=observe;self.outside={};self.samples=Counter();self.quantized={}
    def see(self,k,x):
        if self.observe:self.observe(k,x)
    def guard(self,k,x,lo,hi):
        # Diagnostics only. Does not alter the arithmetic or choose coefficients.
        bad=((x<lo)|(x>hi)|~self.t.isfinite(x)).sum();self.outside[k]=self.outside.get(k,0)+bad;self.samples[k]+=x.numel()
    def diagnostics(self):return {k:dict(outside=int(v),values=self.samples[k]) for k,v in self.outside.items()}
    def linear(self,site,x,w,key):
        self.see(site+'.linear_input',x);b=bits(self.kind,site);a=activation_bits(self.kind,site)
        if b:
            if key not in self.quantized:self.quantized[key]=integer_weight(w,b,self.t)
            q,s=self.quantized[key];w=q.float()*s
        if a:
            x0=x;x,limit=quant_activation(x,a,self.fixed['linear_bounds'][site+'.linear_input'],self.t);self.guard(site+'.round_clip',x0,-limit,limit)
        return self.t.nn.functional.linear(x,w)
    def nonlinear(self,site,x,fn,lo):
        def one(k,z):
            self.see(k,z)
            if fn=='rsqrt' and self.kind in ('M7','M8'):return self.t.full_like(z,self.fixed['constants'][k])
            if self.kind in ('M6','M6q','M8'):
                p=self.fixed['polynomials'][k];self.guard(k,z,p['lo'],p['hi']);return poly(z,p)
            return self.t.rsqrt(z) if fn=='rsqrt' else self.t.nn.functional.silu(z)
        if lo==0:
            first=one(site+'.first',x[:1]);return self.t.cat((first,one(site+'.rest',x[1:])),0) if len(x)>1 else first
        return one(site+'.rest',x)
    def attention(self,site,score,mask):
        t=self.t;masked=score.masked_fill(~mask,float('-inf'));length=mask.sum(-1).to(score.dtype)
        if self.observe:
            self.see(site+'.scores',score[:,mask]);self.see(site+'.logmeanexp',t.logsumexp(masked,-1)-length.log())
        if self.kind not in ('M6','M6q','M8'):return masked.softmax(-1)
        p=self.fixed['quadratic_attention' if self.kind in ('M6q','M8') else 'attention'][site];shifted=score-p['shift'];self.guard(site+'.exp',shifted[:,mask],p['exp']['lo'],p['exp']['hi'])
        # Invalid causal lanes are zeroed with a public mask, not secret clips.
        e=poly(shifted.masked_fill(~mask,p['exp']['hi']),p['exp']).square()*mask
        z=e.sum(-1)/length;r=p['reciprocal'];self.guard(site+'.reciprocal',z,r['lo'],r['hi'])
        return e*poly(z,r).unsqueeze(-1)/length.unsqueeze(-1)
