"""Fixed long-context polynomial candidate and no-refresh RNS level schedule.

The tile/row layout is a new static candidate using retained corrected primitive
level rules, not a live Cerium program. No automatic refresh or legacy ranges.
"""
from collections import Counter
from functools import lru_cache
import math
import numpy as np
from numpy.polynomial.chebyshev import chebval
from docker.njhe07b.depth import Audit, Value
from docker.njhe07b.parameters import parameter_check

FLOOR=3; SLOTS=32768; TILE=1024; MAX_KEYS=1024

def need(ok,msg):
    if not ok: raise ValueError(msg)

def spec(fn,lo,hi,degree,coeff,error,kind):
    need(math.isfinite(lo) and math.isfinite(hi) and lo<hi,'POLYNOMIAL_DOMAIN')
    return dict(function=fn,lo=float(lo),hi=float(hi),degree=degree,coefficients=list(map(float,coeff)),error=float(error),error_kind=kind)

@lru_cache(maxsize=512)
def approximate(fn,lo,hi,tol=5e-5):
    """Select degree using a fixed endpoint-dense local error test, not HE timing."""
    f={'rsqrt':lambda x:1/np.sqrt(x),'silu':lambda x:x/(1+np.exp(-np.clip(x,-700,700))),'exp':np.exp}[fn]
    t=np.unique(np.r_[np.linspace(-1,1,8193),np.cos(np.linspace(0,np.pi,4097))]);x=(hi+lo)/2+(hi-lo)/2*t
    if fn=='rsqrt':
        need(lo>0,'RSQRT_DOMAIN'); x=np.unique(np.r_[x,np.geomspace(lo,hi,4097)]);t=(2*x-lo-hi)/(hi-lo)
    truth=f(x); denom=np.maximum(np.abs(truth),.1) if fn=='silu' else np.abs(truth)
    for d in (7,15,31,63,127,255,511,1023,2047):
        # DCT-II via FFT, equivalent to Chebyshev interpolation at roots.
        m=d+1; theta=np.pi*(np.arange(m)+.5)/m; values=f((hi+lo)/2+(hi-lo)/2*np.cos(theta))
        c=(np.fft.fft(np.r_[values,values[::-1]])[:m]*np.exp(-1j*np.pi*np.arange(m)/(2*m))).real/m; c[0]*=.5
        err=float(np.max(np.abs(chebval(t,c)-truth)/denom))
        if err<=tol:return spec(fn,lo,hi,d,c,err,'sampled_local_relative')
    raise ValueError(f'POLYNOMIAL_DEGREE_LIMIT:{fn}:{lo}:{hi}:{err}')

@lru_cache(maxsize=4096)
def reciprocal(lo,hi,tol):
    """Analytic Chebyshev expansion of 1/x; relative truncation bound.
    1/(c+r*t) = 1/sqrt(lo*hi) * (1+2 sum (-rho)^j T_j(t)).
    The geometric tail times hi bounds the relative residual on the interval.
    No high-degree conversion to monomials.
    """
    need(0<lo<hi and 0<tol<1,'RECIPROCAL_DOMAIN')
    rho=(math.sqrt(hi)-math.sqrt(lo))/(math.sqrt(hi)+math.sqrt(lo))
    pref=2*hi/(math.sqrt(lo*hi)*(1-rho))
    d=max(1,math.ceil(math.log(tol/pref)/math.log(rho))-1)
    while pref*rho**(d+1)>tol:d+=1
    need(d<=2048,'RECIPROCAL_DEGREE_LIMIT')
    coeff=[1/math.sqrt(lo*hi)]+[2*(-rho)**j/math.sqrt(lo*hi) for j in range(1,d+1)]
    return spec('reciprocal',lo,hi,d,coeff,pref*rho**(d+1),'analytic_relative_truncation_bound_before_floating_point')

@lru_cache(maxsize=1)
def exp_spec():return approximate('exp',-1.,1.,1e-9)

@lru_cache(maxsize=512)
def attention_policy(n,steps):
    """Causal row bound, not four-token [1/4,1]. A common public policy
    handles all row lengths <= n. Initial exp arguments are in [-1,1]
    under the fixed score bound. No secret-dependent shift/clipping.
    """
    need(2<=n<=MAX_KEYS and 0<=steps<=30,'ATTENTION_POLICY_SHAPE')
    exp=exp_spec(); er=exp['error']; disturbance=.002
    # Normalize exp values by row length BEFORE the sum. Mask unused lanes.
    first=reciprocal((1-er)/math.e*(1-disturbance),math.e*(1+er)*(1+disturbance),1e-5 if not steps else .01)
    rounds=[];e=first['error']+disturbance
    for i in range(steps):
        # For nonnegative p with sum in [1-e,1+e], Cauchy-Schwarz
        # gives sum(p^2) >= (1-e)^2/n; <= (1+e)^2.
        lo=(1-e)**2/n*(1-disturbance);hi=(1+e)**2*(1+disturbance)
        p=reciprocal(lo,hi,1e-5 if i==steps-1 else .01);rounds.append(p);e=p['error']+disturbance
    return dict(max_causal_row=n,steps=steps,score_limit=2**steps,exp=exp,initial=first,squares=rounds,disturbance_allowance=disturbance,domain_scope='conditional on positive in-domain inputs and stated disturbance allowance; CKKS error not qualified')

def freeze(ranges,plan,lengths):
    """Freeze public position-class policies from source-bound reference ranges.
    First token is separated from other tokens to avoid the attention-sink
    outlier inflating every normalization's polynomial degree.
    """
    n=max(lengths);need(n<=MAX_KEYS,'PACKED_ROW_CAPACITY')
    out={};steps={};known={}
    for node in plan['nodes']:
        site=node['out'];op=node['op']
        if op=='rms':known[site]='rsqrt'
        elif op=='attention':known.update({site+'.qnorm':'rsqrt',site+'.knorm':'rsqrt',site+'.scores':'score'})
        elif op=='silu_mul':known[site]='silu'
    for key,(a,b) in sorted(ranges.items()):
        base=key if key.endswith('.scores') else key.rsplit('.',1)[0];fn=known.get(base);need(fn is not None,'UNKNOWN_RANGE:'+key)
        a,b=float(a),float(b);need(math.isfinite(a) and math.isfinite(b) and a<=b,'RANGE_INVALID:'+key)
        if fn=='score':
            site=base.rsplit('.',1)[0];node=next(v for v in plan['nodes'] if v['out']==site)
            upper=node['softmax_steps'];need(max(abs(a),abs(b))<=2**upper,'PUBLIC_SCORE_BOUND:'+key)
            # Fixed before compilation, not an input-dependent branch. The
            # stronger checkpoint bound is retained for future-domain review.
            chosen=min(upper,max(0,math.ceil(math.log2(max(1.,1.25*max(abs(a),abs(b)))))))
            steps[site]=dict(steps=chosen,checkpoint_bound=2**upper,observed_min=a,observed_max=b);continue
        need(key.endswith(('.first','.rest')),'POSITION_CLASS_REQUIRED:'+key)
        if fn=='rsqrt':
            need(a>0,'RMS_DOMAIN:'+key);lo=a*.65;hi=max(b*1.55,lo*1.5)
        else:
            margin=max(.5,(b-a)*.25,max(abs(a),abs(b))*.1);lo=min(0.,a-margin);hi=max(0.,b+margin)
        try:out[key]=dict(approximate(fn,float(lo),float(hi)),observed_min=a,observed_max=b)
        except ValueError as exc:raise ValueError(key+':'+str(exc)) from exc
    # Use a small fixed bank of public causal row-length classes. The final
    # class stops at the largest admitted prompt, rather than padding the
    # denominator bound to the next power of two.
    bounds=sorted({min(n,2**i) for i in range(1,(n-1).bit_length()+1)}) if n>1 else []
    ap={site:dict(v,rows={str(k):attention_policy(k,v['steps']) for k in bounds}) for site,v in steps.items()}
    return dict(schema='nanojev.he07b3.fixed_candidate.v1',nonlinear=out,attention=ap,packing=packing(),range_scope='historical observed RMS/SiLU/score ranges with public position classes and margins; no universal accuracy claim',max_sequence_tokens=n)

def packing():
    return dict(slots=SLOTS,ring_dimension=2*SLOTS,feature_tile=TILE,feature_period=TILE,token_tiles='one token per ciphertext per 1024-feature tile; period repeated in 32 slot groups',head_period=128,score_row='one packed ciphertext per nontrivial query/head, causal keys at offsets 0..t, period 1024, zero padding masked after exp',context='extract each valid key probability with lifted mask/rotate/sum; multiply by matching repeated V head; sum; masked head join',max_causal_keys=MAX_KEYS,scope='explicit static reference layout, no live backend or optimal packing claim')

def poly_loss(p):
    """Exact level loss for the fixed balanced Chebyshev recurrence.
    Unlike a degree-only estimate, use the actual stored coefficient support.
    Each nonzero term consumes a public product; T_a*T_b uses 3+1 limbs.
    Keep all nonzero coefficients (including small ones); no hidden truncation.
    """
    c=p['coefficients'];need(len(c)==p['degree']+1,'COEFFICIENT_COUNT')
    memo={1:1}
    def T(j):
        if j not in memo:
            a=j//2;b=j-a; z=max(T(a),T(b))+4
            memo[j]=z if a==b else max(z,T(b-a)+1)
        return memo[j]
    terms=[T(j)+1 for j,x in enumerate(c[1:],1) if x!=0]
    need(bool(terms),'EMPTY_POLYNOMIAL');return max(terms)

def depth_graph(graph,policy,plan):
    """Max-plus analysis of the explicit token/row packing candidate.
    Array entries represent per-token maximum depth across its feature tiles
    or heads. All heads within a position class share identical polynomial schedules and
    start levels, so the grouped depth is exact for this layout. Slices/joins
    alias token ciphertexts; residual adds align to the deeper input.
    """
    n=graph['sequence_tokens'];need(1<=n<=policy['max_sequence_tokens'],'SEQUENCE_POLICY_MISMATCH')
    b=Audit();nodes=graph['nodes'];env={};uses=Counter(i for v in nodes for i in v['inputs']);uses.update(graph['outputs'].values());stages=[]
    polys=policy['nonlinear']; attention=policy['attention'];h=plan['hidden'];d=plan['head_dim'];need(h==TILE and d==128,'PACKING_MODEL_SHAPE')
    def spend(x,k,name):
        # All primitives consume nonnegative levels, so checking the deepest
        # input covers every input. The retained adapter's floor is 3.
        mx=int(np.max(x));b.consume(Value(mx,name),k,name);return x+k
    def poly(x,p):return spend(x,poly_loss(p),'balanced_chebyshev:'+p['function'])
    def position_poly(x,key,lo):
        if lo==0:
            first=poly(x[:1],polys[key+'.first'])
            return np.concatenate([first,poly(x[1:],polys[key+'.rest'])]) if len(x)>1 else first
        return poly(x,polys[key+'.rest'])
    def norm(x,key,lo):
        v=spend(x,3,'square');v=spend(v,1,'lifted_mean');v=position_poly(v,key,lo);v=spend(v,1,'learned_norm_weight');return spend(np.maximum(x,v),3,'norm_product')
    for node in nodes:
        i=node['id'];op=node['op'];lo,hi=node['start'],node['stop'];site=node['site'];a=[env[j] for j in node['inputs']];b.stage=f'{i}:{site or op}'
        if op=='embedding':out=np.zeros(hi-lo,dtype=np.int64)
        elif op=='slice':start=nodes[node['inputs'][0]]['start'];out=a[0][lo-start:hi-start]
        elif op=='join':out=np.concatenate(a)
        elif op=='shift':out=a[0] # public donor shift at matching scale
        elif op=='rms':out=norm(a[0],site,lo)
        elif op=='linear':out=spend(a[0],2,'corrected_periodic_linear')
        elif op=='qk':
            out=norm(spend(a[0],1,'lifted_head_extract'),site+'.'+node['kind']+'norm',lo);out=spend(out,2,'lifted_rope')
        elif op=='v_heads':out=spend(a[0],1,'lifted_head_extract')
        elif op=='add':out=np.maximum(*a)
        elif op=='silu_mul':out=spend(np.maximum(position_poly(a[0],site,lo),a[1]),3,'gated_product')
        elif op=='attention':
            vals=env[node['v']];vprefix=np.maximum.accumulate(vals);out=np.empty(hi-lo,dtype=np.int64)
            if lo==0:out[0]=spend(vals[:1],1,'head_join')[0]
            start=max(lo,1)
            if start<hi:
                q=env[node['q']];qstart=nodes[node['q']]['start'];kprefix=np.maximum.accumulate(env[node['k']]);t=np.arange(start,hi)
                raw=spend(np.maximum(q[t-qstart],kprefix[t]),3,'score_product');raw=spend(raw,1,'lifted_head_sum');raw=spend(raw,1,'score_scale_and_pack')
                prev=1
                for bound,sp in sorted(attention[site]['rows'].items(),key=lambda v:int(v[0])):
                    bound=int(bound);mask=(t+1>prev)&(t+1<=bound);prev=bound
                    if not np.any(mask):continue
                    z=spend(poly(raw[mask],sp['exp']),1,'causal_mask_and_mean')
                    for j,s in enumerate([sp['initial']]+sp['squares']):
                        if j:z=spend(z,3,'probability_square')
                        inv=poly(spend(z,1,'lifted_row_sum'),s);z=spend(np.maximum(z,inv),3,'normalize_product')
                    z=spend(z,1,'lifted_key_probability_extract');z=spend(np.maximum(z,vprefix[t[mask]]),3,'context_product');out[t[mask]-lo]=spend(z,1,'head_join')
                need(prev>=hi,'ATTENTION_ROW_CLASS_COVERAGE')
        elif op=='selected_head':out=spend(a[0],1,'NJHE06A_selected_projection')
        else:raise ValueError('UNKNOWN_NODE:'+op)
        need(len(out)==hi-lo,'NODE_SHAPE');env[i]=out; b.ready(Value(int(out.max()),site or op),FLOOR)
        stages.append(dict(node=i,site=site,operation=op,token_start=lo,token_stop=hi,min_depth=int(out.min()),max_depth=int(out.max()),minimum_initial_level_so_far=b.required))
        for j in node['inputs']:
            uses[j]-=1
            if not uses[j]:del env[j]
    terminals={arm:int(env[i][0]) for arm,i in graph['outputs'].items()};minimum=b.required;params=parameter_check(minimum)
    return dict(minimum_initial_level=minimum,critical_constraint=b.witness,output_depths=terminals,output_levels_at_minimum={a:minimum-x for a,x in terminals.items()},bootstrap_calls=0,stages=stages,nominal_data_modulus_bits=minimum*28,uint32_rns_ciphertext_bytes=2*(2*SLOTS)*minimum*4,ingress_ciphertext_count=n,ingress_rns_bytes=n*2*(2*SLOTS)*minimum*4,pinned_parameter_check=params,security_status='NOT_ESTABLISHED',hardware_status='NO_BOOTSTRAP_PARAMETER_COUNT_REJECTED' if not params['fits_pinned_prime_count'] else 'NOT_QUALIFIED')
