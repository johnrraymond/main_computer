"""Reference OpenFHE CKKS execution backend. No secret key on worker.
Designed for frontier discovery, not production performance or security review.
"""
from __future__ import annotations
import math
import numpy as np
from tools.nanojev_he_qwen_compiler import require, functions

BUDGET=[4,4]


def bootstrap_depth(f, budget, dist):
    # OpenFHE 1.5 Python bindings expose this on FHECKKSRNS. Newer
    # bindings can expose it on CryptoContext. Never guess the depth.
    for owner_name in ('FHECKKSRNS', 'CryptoContext'):
        owner=getattr(f,owner_name,None)
        method=getattr(owner,'GetBootstrapDepth',None)
        if callable(method):
            depth=int(method(budget,dist))
            require(depth>0,'INVALID_BOOTSTRAP_DEPTH')
            return depth
    raise RuntimeError('OPENFHE_BOOTSTRAP_DEPTH_API_UNAVAILABLE')


def application_rotation_keys(slots):
    require(slots>=2 and slots & (slots-1)==0,'ROTATION_SLOTS_POWER_OF_TWO')
    # Every cyclic offset is a sum of positive powers of two modulo slots.
    # Bootstrap keys are still generated in full by OpenFHE.
    return [1<<i for i in range(slots.bit_length()-1)]


# Precision profiles are experimental. OpenFHE selects the security-compliant
# ring dimension; a profile never overrides its security estimate.
PROFILE_BITS=(50,45,40,35)
BOOTSTRAP_BUDGETS=((4,4),(3,3),(2,2),(4,3),(3,4),(3,2),(2,3))

def checked_budget(budget):
    budget=tuple(budget)
    require(budget in BOOTSTRAP_BUDGETS,'CKKS_BOOTSTRAP_BUDGET')
    return list(budget)

def create_context(slots, levels=14, scaling_bits=50, stage=lambda op:None, budget=BUDGET):
    budget=checked_budget(budget)
    require(levels>=12,'CKKS_POST_BOOTSTRAP_LEVELS')
    import openfhe as f
    require(scaling_bits in PROFILE_BITS,'CKKS_PRECISION_PROFILE')
    p=f.CCParamsCKKSRNS()
    dist=f.SecretKeyDist.UNIFORM_TERNARY
    p.SetSecretKeyDist(dist)
    p.SetSecurityLevel(f.SecurityLevel.HEStd_128_classic)
    p.SetScalingModSize(scaling_bits); p.SetFirstModSize(scaling_bits+10)
    p.SetScalingTechnique(f.ScalingTechnique.FLEXIBLEAUTO)
    stage("key_generation.bootstrap_depth")
    depth=levels+bootstrap_depth(f,budget,dist)
    p.SetMultiplicativeDepth(depth); p.SetBatchSize(slots)
    stage("key_generation.context")
    cc=f.GenCryptoContext(p)
    for name in ('PKE','KEYSWITCH','LEVELEDSHE','ADVANCEDSHE','FHE'):
        cc.Enable(getattr(f.PKESchemeFeature,name))
    require(cc.GetRingDimension()//2>=slots,'INSUFFICIENT_RING_SLOTS')
    return cc,depth


def context_profile(slots,levels,scaling_bits,budget=BUDGET):
    budget=checked_budget(budget)
    cc,depth=create_context(slots,levels,scaling_bits,budget=budget)
    return dict(scaling_mod_bits=scaling_bits,first_mod_bits=scaling_bits+10,
                ring_dimension=int(cc.GetRingDimension()),depth=depth,slots=slots,
                security_level='HEStd_128_classic',bootstrap_budget=budget,levels_after_bootstrap=levels)


def setup_client(slots, levels=14, stage=lambda op:None, scaling_bits=50, expected_ring_dimension=None, budget=BUDGET):
    budget=checked_budget(budget)
    cc,depth=create_context(slots,levels,scaling_bits,stage,budget=budget)
    if expected_ring_dimension is not None:
        require(int(cc.GetRingDimension())==expected_ring_dimension,'CKKS_PROFILE_RING_DRIFT')
    stage("key_generation.bootstrap_setup")
    # Client generates the bootstrap rotation keys, but never evaluates a
    # bootstrap. Do not allocate the potentially multi-GiB transform tables.
    cc.EvalBootstrapSetup(budget,[0,0],slots,0,False)
    stage("key_generation.keypair")
    kp=cc.KeyGen(); require(kp.good(),'KEYGEN')
    stage("key_generation.multiplication_keys")
    cc.EvalMultKeyGen(kp.secretKey)
    stage("key_generation.bootstrap_keys")
    cc.EvalBootstrapKeyGen(kp.secretKey,slots)
    rotations=application_rotation_keys(slots)
    stage("key_generation.rotation_keys")
    cc.EvalRotateKeyGen(kp.secretKey,rotations)
    stage("key_generation.complete")
    return cc,kp,depth


def serialize_public(cc,path,stage=lambda op:None):
    import openfhe as f
    stage('public_key_serialization.context')
    require(f.SerializeToFile(str(path/'context.bin'),cc,f.BINARY),'SERIALIZE_CONTEXT')
    stage('public_key_serialization.multiplication_keys')
    require(cc.SerializeEvalMultKey(str(path/'mult.bin'),f.BINARY),'SERIALIZE_MULT')
    stage('public_key_serialization.rotation_keys')
    require(cc.SerializeEvalAutomorphismKey(str(path/'rotate.bin'),f.BINARY),'SERIALIZE_ROTATE')


def load_public(path,slots,stage=lambda op:None,budget=BUDGET):
    budget=checked_budget(budget)
    import openfhe as f
    stage('load_public_context.context')
    cc,ok=f.DeserializeCryptoContext(str(path/'context.bin'),f.BINARY); require(ok,'DESERIALIZE_CONTEXT')
    stage('load_public_context.multiplication_keys')
    require(cc.DeserializeEvalMultKey(str(path/'mult.bin'),f.BINARY),'DESERIALIZE_MULT')
    stage('load_public_context.rotation_keys')
    require(cc.DeserializeEvalAutomorphismKey(str(path/'rotate.bin'),f.BINARY),'DESERIALIZE_ROTATE')
    stage('load_public_context.bootstrap_precompute')
    cc.EvalBootstrapSetup(budget,[0,0],slots)
    stage('load_public_context.complete')
    return cc


def save_ct(path,x):
    import openfhe as f
    require(f.SerializeToFile(str(path),x,f.BINARY),'SERIALIZE_CIPHERTEXT')


def load_ct(path):
    import openfhe as f
    x,ok=f.DeserializeCiphertext(str(path),f.BINARY); require(ok,'DESERIALIZE_CIPHERTEXT')
    return x


class CKKSBackend:
    def __init__(self,cc,plan,depth,guard=lambda:None,bootstrap_scale=64.,linear_progress=lambda info:None):
        self.cc=cc; self.plan=plan; self.depth=depth; self.slots=plan['slots']; self.guard=guard
        self.bootstrap_scale=bootstrap_scale; self.bootstrap_count=0; self.linear_diagonals=0
        self.linear_progress=linear_progress; self.linear_rotations=0
    def vector(self,x):
        x=np.asarray(x,dtype=np.float64); require(x.ndim==1 and len(x)<=self.slots,'VECTOR_WIDTH')
        a=np.zeros(self.slots,dtype=np.float64); a[:len(x)]=x; return a
    def plain(self,x,c):
        return self.cc.MakeCKKSPackedPlaintext(np.asarray(x,dtype=np.float64).tolist(),1,c.GetLevel(),None,self.slots)
    def remaining(self,x): return self.depth-x.GetLevel()-max(0,x.GetNoiseScaleDeg()-1)
    def ready(self,x,need=2):
        self.guard()
        if self.remaining(x)>=need+2: return x
        require(self.remaining(x)>=1,'LEVEL_EXHAUSTED_BEFORE_BOOTSTRAP')
        # Public fixed scale, no inspection of private activations. If range/precision
        # is insufficient the final numerical differential fails, not silently passes.
        y=self.cc.EvalMult(x,1/self.bootstrap_scale)
        y=self.cc.EvalBootstrap(y)
        y=self.cc.EvalMult(y,self.bootstrap_scale)
        self.bootstrap_count+=1
        require(self.remaining(y)>=need,'BOOTSTRAP_LEVEL_BUDGET')
        return y
    def add(self,x,y): self.guard(); return self.cc.EvalAdd(x,y)
    def mul(self,x,y):
        x=self.ready(x)
        if isinstance(y,np.ndarray): return self.cc.EvalMult(x,self.plain(y,x))
        return self.cc.EvalMult(x,self.ready(y))
    def scale(self,x,s): return self.cc.EvalMult(self.ready(x),float(s))
    def shift(self,x,s): self.guard(); return self.cc.EvalAdd(x,float(s))
    def rotate(self,x,k):
        k=int(k)%self.slots
        step=1
        while k:
            if k&1: self.guard(); x=self.cc.EvalRotate(x,step)
            k>>=1; step<<=1
        return x
    def mask(self,x,start,width):
        a=np.zeros(self.slots); a[start:start+width]=1
        return self.mul(x,a)
    def split(self,x,start,width): return self.mask(self.rotate(x,start),0,width)
    def join(self,xs,width):
        out=None
        for j,x in enumerate(xs):
            y=self.rotate(self.mask(x,0,width),-j*width)
            out=y if out is None else self.add(out,y)
        return out
    def total(self,x,width):
        x=self.mask(x,0,width)
        for i in range(int(math.log2(self.slots))): x=self.add(x,self.rotate(x,1<<i))
        return x
    def dot(self,x,y,width): return self.total(self.mul(x,y),width)
    def rope(self,x,pos,theta,width):
        a=pos*theta**(-np.arange(0,width,2,dtype=np.float64)/width)
        cos=self.vector(np.tile(np.cos(a),2)); s=np.sin(a); half=width//2
        neg=np.zeros(self.slots); neg[:half]=-s
        plus=np.zeros(self.slots); plus[half:width]=s
        return self.add(self.mul(x,cos),self.add(self.mul(self.rotate(x,half),neg),self.mul(self.rotate(x,-half),plus)))
    def linear(self,x,w):
        """Dense diagonal BSGS with bounded ciphertext cache.

        R_g(sum_b R_-g(d_(g+b)) * R_b(x)) gives exactly the same
        diagonal terms as direct rotations. No additional evaluation keys,
        no weight truncation; at most 16 cached baby-step ciphertexts.
        """
        x=self.ready(x); outdim,indim=w.shape; require(max(outdim,indim)<=self.slots,'LINEAR_WIDTH')
        ids=np.arange(outdim); out=None
        block=min(16,self.slots)
        babies=[x]
        start_count=self.linear_diagonals; start_rotations=self.linear_rotations
        self.linear_progress(dict(phase='baby_steps',diagonals=0,rotations=0,slots=self.slots,block=block))
        for _ in range(1,block):
            self.guard(); babies.append(self.cc.EvalRotate(babies[-1],1)); self.linear_rotations+=1
        for g in range(0,self.slots,block):
            group=None
            for b,rotated in enumerate(babies):
                self.guard(); k=g+b
                j=(ids+k)%self.slots; valid=j<indim
                if not valid.any(): continue
                diag=np.zeros(self.slots); diag[ids[valid]]=w[ids[valid],j[valid]]
                if not np.any(diag): continue
                # Shift the public diagonal before encoding, not the ciphertext.
                term=self.cc.EvalMult(rotated,self.plain(np.roll(diag,g),rotated))
                group=term if group is None else self.cc.EvalAdd(group,term)
                self.linear_diagonals+=1
            if group is not None:
                if g:
                    group=self.rotate(group,g); self.linear_rotations+=g.bit_count()
                out=group if out is None else self.cc.EvalAdd(out,group)
            if g%(block*8)==0 or g+block==self.slots:
                self.linear_progress(dict(phase='giant_steps',offset=g+block,slots=self.slots,block=block,diagonals=self.linear_diagonals-start_count,rotations=self.linear_rotations-start_rotations))
        require(out is not None,'ZERO_LINEAR_NOT_SUPPORTED')
        return out
    def poly(self,name,x,key):
        self.guard(); r=self.plan['polynomial_ranges'][key]; require(r['function']==name,'POLY_FUNCTION')
        d=r.get('degree',self.plan['degree']); x=self.ready(x,need=math.ceil(math.log2(d+1))+3)
        return self.cc.EvalChebyshevFunction(functions(name),x,float(r['lo']),float(r['hi']),d)
