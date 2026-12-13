"""Static max-plus analysis of fixed HE lowerings. No ciphertexts or GPU.

Depth is expressed in consumed RNS limbs, not ordinary multiplication depth.
Keep the Cerium scale-56 adapter's actual three-limb ciphertext product,
one-limb public product and stage output floor separate from CKKS security.
"""
from dataclasses import dataclass
from functools import lru_cache
import math
from tools import nanojev_he_qwen_compiler as ir

FLOOR=3

@dataclass(frozen=True)
class Value:
    depth:int
    site:str='input'

class Audit:
    def __init__(self):
        self.required=FLOOR; self.witness='input'; self.stage='input'; self.stages=[]
    def ready(self,x,need):
        budget=x.depth+need
        if budget>self.required:self.required=budget;self.witness=f'{self.stage}:{x.site}:level>={need}'
        return x
    def consume(self,x,n,op,need=None):
        self.ready(x,FLOOR+n if need is None else need)
        return Value(x.depth+n,op)
    def scale(self,x,v):return self.consume(x,1,'public_product')
    lane_scale=scale
    def add(self,x,y):return max((x,y),key=lambda z:z.depth)
    def shift(self,x,v):return x
    def mul(self,x,y):return self.consume(self.add(x,y),3,'ciphertext_product')
    def stride_sum(self,x,*args):return self.consume(x,1,'lifted_reduction')
    scaled_stride_sum=stride_sum
    def broadcast_token(self,x,j):return self.consume(x,1,'token_broadcast')
    def pack_score(self,refs):return self.scale(self.sum_refs(refs),None)
    def key_probability(self,x,j):return self.stride_sum(self.scale(x,None))
    def sum_refs(self,refs):return max(refs,key=lambda x:x.depth)
    def record(self,name,values):
        self.stage=name
        for v in values:self.ready(v,FLOOR)
        self.stages.append({'node':name,'depths':[v.depth for v in values],'minimum_initial_level_so_far':self.required})
    def result(self,outputs):
        return dict(minimum_initial_level=self.required,critical_constraint=self.witness,
                    output_depths=[v.depth for v in outputs],output_levels_at_minimum=[self.required-v.depth for v in outputs],
                    bootstrap_calls=0,stages=self.stages)

@lru_cache(maxsize=65536)
def cheb_depth(name,lo,hi,degree,dense=False):
    """Exact level loss for Backend.poly's balanced Chebyshev recurrence.
    Dense mode deliberately executes all terms, including zero coefficients.
    """
    coeff=([1]*(degree+1) if dense else ir.coefficients(name,lo,hi,degree))
    memo={1:1} # affine normalization
    def T(n):
        if n not in memo:
            a=n//2;b=n-a
            p=max(T(a),T(b))+4 # mul then scale
            memo[n]=p if a==b else max(p,T(b-a)+1)
        return memo[n]
    terms=[T(n)+1 for n,c in enumerate(coeff[1:],1) if c!=0]
    if not terms:raise ValueError('EMPTY_POLYNOMIAL')
    return max(terms)

class Legacy(Audit):
    """NJHE05 original uncorrected full-backbone lowering, level-only.
    Raw rotations were not numerically qualified; do not promote this engine.
    """
    def __init__(self,plan):super().__init__();self.plan=plan
    def vector(self,x):return None
    def mul(self,x,y):return self.scale(x,y) if y is None else super().mul(x,y)
    def linear(self,x,w):return self.consume(x,1,'legacy_linear')
    def split(self,x,start,width):return self.scale(x,None)
    def join(self,xs,width):return self.scale(self.sum_refs(xs),None)
    def dot(self,x,y,width):return self.scale(self.mul(x,y),None)
    def rope(self,x,pos,theta,width):return self.scale(x,None)
    def poly(self,name,x,key):
        r=self.plan['polynomial_ranges'][key]
        if r['function']!=name:raise ValueError('POLYNOMIAL_FUNCTION:'+key)
        d=cheb_depth(name,r['lo'],r['hi'],r.get('degree',self.plan['degree']))
        return self.consume(x,d,'cheb:'+key)

class ShapeWeights:
    def __getitem__(self,k):return None

def legacy_backbone(plan):
    b=Legacy(plan)
    def progress(name):b.stage=name
    def observe(name,out):
        # Signed public donor delta is added at the last token after block 13.
        # It is a plaintext shift (no rescale), including the neutral arm.
        if name=='layers.13.residual2':out[-1]=b.shift(out[-1],None)
        b.record(name,out)
    out=ir.execute(plan,ShapeWeights(),[Value(0) for _ in range(plan['sequence_tokens'])],b,progress,observe)
    b.stage='selected_logits';head=b.scale(out[-1],None);b.record(b.stage,[head,head])
    return b.result([head,head])


def packed_attention(algebra,policy,choices):
    """Replay the exact stage sequence of run_reduction/run_joint without
    refresh. Explicit early refresh sites are deleted, and ready() records
    inequalities instead of inserting bootstraps. Retain context floor 10.
    """
    class Model(algebra,Audit):
        def at(self,site,x):return x
    b=Model(); b.choice={}; q=k=v=Value(0); s=[]
    def stage(name,fn):
        b.stage=b.active=name;b.choice=dict(choices.get(name,{}),sites=[])
        out=fn();out=out if isinstance(out,list) else [out];b.record(name,out);return out
    def score(j):return b.scale(b.stride_sum(b.mul(q,b.broadcast_token(k,j)),16,128),1/(math.sqrt(128)*64))
    x,v=stage('score0',lambda:[score(0),b.scale(v,1.)]);s.append(x)
    for j in range(1,4):s+=stage(f'score{j}',lambda j=j:score(j))
    z=stage('pack_scores',lambda:b.pack_score(s))[0]
    p=stage('exp_mask',lambda:b.lane_scale(b.estrin(z,policy['exp']),None))[0]
    p=stage('initial',lambda:b.fast_normalize(p,policy['initial'],False))[0]
    for i,spec in enumerate(policy['squares']):
        def step():
            x=b.fast_normalize(p,spec,True)
            return b.ready(x,policy['context_min_level']) if i==len(policy['squares'])-1 else x
        p=stage(f'square{i}',step)[0]
    ctx=[]
    for j in range(4):ctx+=stage(f'context{j}',lambda j=j:b.mul(b.key_probability(p,j),b.broadcast_token(v,j)))
    out=stage('context_sum',lambda:b.sum_refs(ctx))[0]
    return b.result([p,out,v])


def params(level,slots=32768,limb_bits=28):
    """Nominal representation sizes, NOT an admitted cryptosystem.
    Cerium's level indexes RNS primes (primes[level-1] is dropped).
    Exclude special/key-switch primes, scratch, alignment, eval keys and weights.
    """
    from parameters import parameter_check
    n=2*slots
    return dict(data_limbs=level,nominal_data_modulus_bits=level*limb_bits,
                ring_dimension_for_existing_layout=n,nominal_bitpacked_payload_bytes=(2*n*level*limb_bits+7)//8,
                uint32_rns_ciphertext_bytes=2*n*level*4,security_status='NOT_ESTABLISHED',
                pinned_parameter_check=parameter_check(level) if (slots,limb_bits)==(32768,28) else None,
                note='Nominal bit budget, not exact log2(Q); no prime selection, special primes, security estimate or hardware feasibility certificate.')


def retained_first_block(plan):
    """The actual corrected NJHE05E four-token, 353-stage first-block graph.
    All nonlinear coefficient selection comes from the retained public plan.
    No weight contents or native activations are needed for level accounting.
    """
    import numpy as np
    from block_algebra import BlockAlgebra,execute
    from block_math import TILE,TOKENS
    class Model(BlockAlgebra,Audit):
        def begin(self,name):self.stage=name
        def finish(self,name,out):self.record(name,out)
        def periodic_linear(self,x,w,offsets):return self.consume(x,2,'periodic_linear')
        def extract_head(self,x,h):return self.consume(x,1,'extract_head')
        def lane_scale(self,x,values):return self.scale(x,values)
        def broadcast_token(self,x,j):return self.consume(x,1,'token_broadcast')
        def reduce_lifted(self,x,count):return self.consume(x,1,'lifted_reduction')
        def rot(self,x,k):return x if k==0 else self.consume(x,1,'lifted_rotation')
    b=Model();b.plan=plan;record={'public_polynomials':{}}
    # Only shapes enter these public arithmetic operations. Do not load model.
    w={key.split('.')[-1]:np.zeros(meta['shape'],dtype=np.float32) for key,meta in plan['weights'].items() if key.startswith('layers.0.')}
    # Names in the retained plan are layers.0.<weight_name>.
    outputs=execute(b,'block',128,np.zeros((TOKENS,TILE)),w,plan,record,lambda level,initial:Value(0))
    r=b.result(outputs['residual2']);r['public_polynomials']=record['public_polynomials'];return r
