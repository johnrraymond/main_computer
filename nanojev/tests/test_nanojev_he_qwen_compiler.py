"""Compiler/packing differential tests. Not live Qwen or encrypted acceptance."""
import numpy as np
import pytest
import torch
from torch import nn
from types import SimpleNamespace
from tools import nanojev_he_qwen_compiler as ir
from tools import nanojev_he_qwen_ckks as ckks
from tools import nanojev_he_qwen_smoke as smoke


def fixture():
    torch.manual_seed(17)
    h,q,k,d,ff=8,4,2,4,12
    def lin(a,b): return nn.Linear(a,b,bias=False,dtype=torch.float64)
    def norm(n):
        m=nn.Module(); m.weight=nn.Parameter(torch.rand(n,dtype=torch.float64)+.5); return m
    def layer():
        a=SimpleNamespace(q_proj=lin(h,q*d),k_proj=lin(h,k*d),v_proj=lin(h,k*d),o_proj=lin(q*d,h),q_norm=norm(d),k_norm=norm(d))
        m=SimpleNamespace(gate_proj=lin(h,ff),up_proj=lin(h,ff),down_proj=lin(ff,h))
        return SimpleNamespace(input_layernorm=norm(h),post_attention_layernorm=norm(h),self_attn=a,mlp=m)
    config=SimpleNamespace(model_type='qwen3',hidden_act='silu',hidden_size=h,num_attention_heads=q,num_key_value_heads=k,head_dim=d,intermediate_size=ff,num_hidden_layers=2,rms_norm_eps=1e-6,rope_theta=10000.)
    return SimpleNamespace(config=config,model=SimpleNamespace(layers=[layer(),layer()],norm=norm(h)))


def independent_reference(model,x):
    c=model.config; n=len(x); h,q,k,d=c.hidden_size,c.num_attention_heads,c.num_key_value_heads,c.head_dim
    def norm(v,w): return v*torch.rsqrt(v.square().mean(dim=-1,keepdim=True)+c.rms_norm_eps)*w.weight
    def rope(v):
        a=torch.arange(n,dtype=torch.float64)[:,None]*c.rope_theta**(-torch.arange(0,d,2,dtype=torch.float64)/d)
        a=torch.cat([a,a],dim=-1)[:,None,:]; f,s=v.chunk(2,dim=-1)
        return v*a.cos()+torch.cat([-s,f],dim=-1)*a.sin()
    for l in model.model.layers:
        a=l.self_attn; y=norm(x,l.input_layernorm)
        Q=rope(norm(a.q_proj(y).reshape(n,q,d),a.q_norm)).transpose(0,1)
        K=rope(norm(a.k_proj(y).reshape(n,k,d),a.k_norm)).transpose(0,1).repeat_interleave(q//k,dim=0)
        V=a.v_proj(y).reshape(n,k,d).transpose(0,1).repeat_interleave(q//k,dim=0)
        scores=(Q@K.transpose(-1,-2))/d**.5
        scores=scores.masked_fill(torch.ones(n,n,dtype=torch.bool).triu(1),float('-inf'))
        y=(scores.softmax(-1)@V).transpose(0,1).reshape(n,q*d)
        x=x+a.o_proj(y); y=norm(x,l.post_attention_layernorm)
        x=x+l.mlp.down_proj(torch.nn.functional.silu(l.mlp.gate_proj(y))*l.mlp.up_proj(y))
    return norm(x,model.model.norm)


def test_full_graph_native_differential():
    m=fixture(); p,w=ir.compile_backbone(m,sequence_tokens=3,strict=False)
    assert p['layers']==2 and len(p['nodes'])==27
    x=torch.randn(3,8,dtype=torch.float64)
    B=ir.PlainBackend(p,collect=True)
    out=np.stack(ir.execute(p,w,[B.vector(v) for v in x.numpy()],B))
    expected=independent_reference(m,x).detach().numpy()
    assert np.allclose(out,expected,atol=1e-6,rtol=1e-6)
    ir.finalize_ranges(p,B.observed)
    assert len(p['polynomial_ranges'])>15
    assert ir.digest(p)==ir.digest(p)
    poly=ir.PlainBackend(p,approximate=True)
    y=np.stack(ir.execute(p,w,[poly.vector(v) for v in x.numpy()],poly))
    assert np.isfinite(y).all()
    assert smoke.metric(y,expected)['min_token_cosine']>.99
    with pytest.raises(RuntimeError,match='NOT_FULL_QWEN3'): ir.compile_backbone(m,sequence_tokens=3)


class ClearCipher:
    def __init__(self,a): self.a=np.array(a,dtype=float)
    def GetLevel(self): return 0
    def GetNoiseScaleDeg(self): return 1


class ClearContext:
    def MakeCKKSPackedPlaintext(self,a,*args): return np.array(a)
    def EvalMult(self,x,y): return ClearCipher(x.a*(y.a if isinstance(y,ClearCipher) else y))
    def EvalAdd(self,x,y): return ClearCipher(x.a+(y.a if isinstance(y,ClearCipher) else y))
    def EvalRotate(self,x,k): return ClearCipher(np.roll(x.a,-k))
    def EvalChebyshevFunction(self,f,x,lo,hi,d):
        from numpy.polynomial.chebyshev import chebinterpolate,chebval
        c=chebinterpolate(lambda t: np.array([f(float(v)) for v in (lo+hi)/2+(hi-lo)/2*t]),d)
        return ClearCipher(chebval((2*x.a-lo-hi)/(hi-lo),c))


def test_packed_reference_layout():
    m=fixture(); p,w=ir.compile_backbone(m,sequence_tokens=3,strict=False)
    rng=np.random.default_rng(18); x=rng.normal(size=(3,8))
    exact=ir.PlainBackend(p,collect=True); ir.execute(p,w,[exact.vector(v) for v in x],exact); ir.finalize_ranges(p,exact.observed)
    B=ckks.CKKSBackend(ClearContext(),p,depth=50)
    y=np.stack([v.a[:8] for v in ir.execute(p,w,[ClearCipher(B.vector(v)) for v in x],B)])
    ref=ir.PlainBackend(p,approximate=True); z=np.stack(ir.execute(p,w,[ref.vector(v) for v in x],ref))
    assert np.allclose(y,z,rtol=1e-6,atol=1e-6)
    assert B.linear_diagonals>0


def test_worst_token_acceptance():
    ref=np.array([[1.,0.],[1.,0.]])
    y=np.array([[1.,0.],[0.,1.]])
    assert not smoke.accept(smoke.metric(y,ref),.05,.995)


def test_polynomial_range_exit_reports_site():
    p={'degree':31,'polynomial_ranges':{}}
    ir.finalize_ranges(p,{'layer.test':('rsqrt',1.,2.)})
    b=ir.PlainBackend(p,approximate=True)
    assert np.isfinite(b.poly('rsqrt',1.5,'layer.test'))
    with pytest.raises(RuntimeError,match='POLYNOMIAL_RANGE_EXIT'):
        b.poly('rsqrt',100.,'layer.test')
    assert b.first_range_exit['site']=='layer.test'
    assert b.last_site=='layer.test'

@pytest.mark.parametrize('scores', [[10.,-10.],[10.,10.],[-25.,20.,0.,7.],[100.,99.,-100.,0.]])
def test_softmax_bounded_normalization(scores):
    scores=np.array(scores); steps=8
    p={'degree':31,'polynomial_ranges':{}}
    key=f'layers.0.attn.token{len(scores)-1}.head8'
    b=ir.PlainBackend(p,collect=True)
    exact=np.array(ir.stable_softmax(list(scores),b,key,steps))
    ref=np.exp(scores-scores.max()); ref/=ref.sum()
    assert np.allclose(exact,ref,atol=1e-13,rtol=1e-10)
    ir.finalize_ranges(p,b.observed)
    # Deliberately evaluate scores not used for calibration, including the
    # denominator magnitudes that broke the prior unshifted exp path.
    for shifted in [scores+100.,scores-100.,-scores]:
        b=ir.PlainBackend(p,approximate=True)
        y=np.array(ir.stable_softmax(list(shifted),b,key,steps))
        ref=np.exp(shifted-shifted.max()); ref/=ref.sum()
        assert np.allclose(y,ref,atol=1e-8,rtol=1e-6)
        assert abs(y.sum()-1)<1e-8
        assert b.first_range_exit is None


def test_refined_rsqrt_realistic_wide_interval():
    # From the live NJHE03B plan: layers.13.attn.knorm.head2.
    p={'degree':31,'polynomial_ranges':{}}
    ir.finalize_ranges(p,{'site':('rsqrt',0.16063717155427512,213.52828241949908)})
    r=p['polynomial_ranges']['site']
    assert r['sampled_normalized_error']>.001 and r['newton_steps']>=2
    x=np.geomspace(r['lo'],r['hi'],4097)
    b=ir.PlainBackend(p,approximate=True)
    y=ir.refined_rsqrt(x,b,'site')
    assert np.max(np.abs(y*np.sqrt(x)-1))<1e-10
    # The encrypted interpreter executes precisely the same fixed graph.
    p['slots']=8192
    c=ckks.CKKSBackend(ClearContext(),p,depth=50)
    z=ir.refined_rsqrt(ClearCipher(x),c,'site').a
    assert np.allclose(z,y,atol=1e-12,rtol=1e-12)


def test_bounded_silu_realistic_wide_interval():
    # From the live NJHE03B plan: layers.27.gated.
    p={'degree':31,'polynomial_ranges':{},'slots':8192}
    ir.finalize_ranges(p,{'site':('silu',-114.71857900305096,282.34708357368845)})
    r=p['polynomial_ranges']['site']
    assert r['tanh_doublings']>=1
    x=np.unique(np.r_[np.linspace(r['lo'],r['hi'],4097),np.linspace(-10,10,4097),0.])
    ref=x/(1+np.exp(-x))
    b=ir.PlainBackend(p,approximate=True)
    y=ir.lowered_silu(x,b,'site')
    assert np.max(np.abs(y-ref))<1e-8
    c=ckks.CKKSBackend(ClearContext(),p,depth=50)
    z=ir.lowered_silu(ClearCipher(x),c,'site').a
    assert np.allclose(z,y,atol=1e-10,rtol=1e-10)


@pytest.mark.parametrize('owner', ['FHECKKSRNS','CryptoContext'])
def test_bootstrap_depth_api_namespace(owner):
    calls=[]
    def get_depth(budget, dist):
        calls.append((budget,dist))
        return 19
    binding=SimpleNamespace(FHECKKSRNS=SimpleNamespace(),CryptoContext=SimpleNamespace())
    setattr(binding,owner,SimpleNamespace(GetBootstrapDepth=get_depth))
    dist=object()
    assert ckks.bootstrap_depth(binding,[4,4],dist)==19
    assert calls==[([4,4],dist)]


def test_bootstrap_depth_no_guessed_fallback():
    with pytest.raises(RuntimeError,match='OPENFHE_BOOTSTRAP_DEPTH_API_UNAVAILABLE'):
        ckks.bootstrap_depth(SimpleNamespace(CryptoContext=object()),[4,4],None)
    with pytest.raises(RuntimeError,match='INVALID_BOOTSTRAP_DEPTH'):
        ckks.bootstrap_depth(SimpleNamespace(FHECKKSRNS=SimpleNamespace(GetBootstrapDepth=lambda *args:0)),[4,4],None)


def test_mapped_public_weights_full_graph(tmp_path):
    m=fixture(); plan,weights=ir.compile_backbone(m,sequence_tokens=3,strict=False)
    smoke.export_public_weights(plan,weights,tmp_path)
    mapped=smoke.MappedWeights(plan,tmp_path)
    x=np.random.default_rng(3).normal(size=(3,8))
    b=ir.PlainBackend(plan)
    expected=np.stack(ir.execute(plan,weights,list(x),b))
    actual=np.stack(ir.execute(plan,mapped,list(x),b))
    assert np.array_equal(actual,expected)
    assert mapped.verified==set(weights)
    assert isinstance(mapped['final_norm'],np.memmap)
    assert not mapped['final_norm'].flags.writeable


def test_mapped_public_weights_reject_tamper(tmp_path):
    m=fixture(); plan,weights=ir.compile_backbone(m,sequence_tokens=3,strict=False)
    smoke.export_public_weights(plan,weights,tmp_path)
    a=weights['final_norm'].copy(); a[0]+=1
    np.save(smoke.weight_file(tmp_path,'final_norm'),a)
    with pytest.raises(RuntimeError,match='MAPPED_WEIGHT_DIGEST'):
        smoke.MappedWeights(plan,tmp_path)['final_norm']
    with pytest.raises(RuntimeError,match='WEIGHT_FILE_NAME'):
        smoke.weight_file(tmp_path,'../escape')
    smoke.weight_file(tmp_path,'final_norm').unlink()
    with pytest.raises(RuntimeError,match='MISSING_COMPILED_WEIGHT'):
        smoke.MappedWeights(plan,tmp_path)


def test_client_release_does_not_discard_secret(monkeypatch):
    import sys
    calls=[]
    f=SimpleNamespace(ClearEvalMultKeys=lambda: calls.append('mult'))
    cc=SimpleNamespace(ClearEvalAutomorphismKeys=lambda: calls.append('rotate'))
    monkeypatch.setitem(sys.modules,'openfhe',f)
    assert smoke.release_client_evaluation_keys(cc)==['ClearEvalMultKeys','ClearEvalAutomorphismKeys']
    assert calls==['mult','rotate']


def test_positive_rotation_basis_all_offsets():
    class PositiveOnly(ClearContext):
        def EvalRotate(self,x,k):
            assert k in ckks.application_rotation_keys(len(x.a))
            return super().EvalRotate(x,k)
    for slots in (16,128,4096):
        B=ckks.CKKSBackend(PositiveOnly(),{'slots':slots},depth=50)
        x=ClearCipher(np.arange(slots))
        offsets=range(-slots,slots+1) if slots<4096 else [-4095,-3072,-2049,-1024,-128,-1,0,1,128,1024,2048,3072,4095]
        for offset in offsets:
            assert np.array_equal(B.rotate(x,offset).a,np.roll(x.a,-offset))
    assert len(ckks.application_rotation_keys(4096))==12
    with pytest.raises(RuntimeError,match='ROTATION_SLOTS_POWER_OF_TWO'):
        ckks.application_rotation_keys(3)


def test_client_bootstrap_setup_defers_tables_but_generates_full_keys(monkeypatch):
    import sys
    calls=[]
    class Params:
        def __getattr__(self,name): return lambda *args: calls.append((name,args))
    class Context:
        def GetRingDimension(self): return 8192
        def KeyGen(self): return SimpleNamespace(good=lambda:True,secretKey='secret')
        def __getattr__(self,name): return lambda *args: calls.append((name,args))
    cc=Context()
    f=SimpleNamespace(CCParamsCKKSRNS=Params,SecretKeyDist=SimpleNamespace(UNIFORM_TERNARY='ternary'),SecurityLevel=SimpleNamespace(HEStd_128_classic='128'),ScalingTechnique=SimpleNamespace(FLEXIBLEAUTO='auto'),FHECKKSRNS=SimpleNamespace(GetBootstrapDepth=lambda *args:19),GenCryptoContext=lambda p:cc,PKESchemeFeature=SimpleNamespace(**{k:k for k in ('PKE','KEYSWITCH','LEVELEDSHE','ADVANCEDSHE','FHE')}))
    monkeypatch.setitem(sys.modules,'openfhe',f)
    stages=[]
    _,_,depth=ckks.setup_client(4096,14,stage=stages.append)
    assert depth==33
    assert ('SetSecurityLevel',('128',)) in calls
    assert ('EvalBootstrapSetup',([4,4],[0,0],4096,0,False)) in calls
    assert ('EvalBootstrapKeyGen',('secret',4096)) in calls
    assert ('EvalRotateKeyGen',('secret',ckks.application_rotation_keys(4096))) in calls
    assert stages[-1]=='key_generation.complete'


def test_public_loader_precomputes_only_on_worker(monkeypatch,tmp_path):
    import sys
    calls=[]
    class Context:
        def DeserializeEvalMultKey(self,*args): calls.append('mult'); return True
        def DeserializeEvalAutomorphismKey(self,*args): calls.append('rotate'); return True
        def EvalBootstrapSetup(self,*args): calls.append(args)
    cc=Context()
    monkeypatch.setitem(sys.modules,'openfhe',SimpleNamespace(BINARY='binary',DeserializeCryptoContext=lambda *args:(cc,True)))
    stages=[]
    assert ckks.load_public(tmp_path,4096,stage=stages.append) is cc
    assert calls==['mult','rotate',([4,4],[0,0],4096)]
    assert stages[-1]=='load_public_context.complete'


def test_compact_context_selection_prioritizes_bootstrap_memory():
    def profile(bits,ring,budget,depth,levels=12):
        return dict(status='PASS',scaling_mod_bits=bits,ring_dimension=ring,
                    bootstrap_budget=list(budget),depth=depth,levels_after_bootstrap=levels)
    h=profile(40,65536,(2,2),30)
    lower=profile(35,65536,(2,2),30)
    balanced=profile(35,65536,(3,3),32)
    bigger=profile(50,131072,(4,4),36,14)
    asymmetric=profile(40,65536,(3,2),31)
    probes=[bigger,h,lower,asymmetric,balanced]
    assert smoke.select_context_profile(probes) is balanced
    assert smoke.select_context_profile(probes,'50') is bigger
    assert smoke.select_context_profile([bigger,h,lower]) is None
    assert smoke.memory_profile_exclusion(h)=='KNOWN_H_BOOTSTRAP_MEMORY_FAMILY'
    balanced['status']='FAIL'
    assert smoke.select_context_profile(probes) is asymmetric
    assert smoke.select_context_profile(probes,'35') is lower


def test_compact_profile_retains_security_and_depth(monkeypatch):
    import sys
    calls=[]
    class Params:
        def __getattr__(self,name): return lambda *args: calls.append((name,args))
    class Context:
        def GetRingDimension(self): return 65536
        def Enable(self,*args): pass
    f=SimpleNamespace(CCParamsCKKSRNS=Params,
        SecretKeyDist=SimpleNamespace(UNIFORM_TERNARY='ternary'),
        SecurityLevel=SimpleNamespace(HEStd_128_classic='128'),
        ScalingTechnique=SimpleNamespace(FLEXIBLEAUTO='auto'),
        FHECKKSRNS=SimpleNamespace(GetBootstrapDepth=lambda *args:22),
        GenCryptoContext=lambda p:Context(),
        PKESchemeFeature=SimpleNamespace(**{k:k for k in ('PKE','KEYSWITCH','LEVELEDSHE','ADVANCEDSHE','FHE')}))
    monkeypatch.setitem(sys.modules,'openfhe',f)
    for bits in ckks.PROFILE_BITS:
        calls.clear()
        p=ckks.context_profile(4096,14,bits)
        assert p['depth']==36 and p['ring_dimension']==65536
        assert ('SetSecurityLevel',('128',)) in calls
        assert ('SetScalingModSize',(bits,)) in calls
        assert ('SetFirstModSize',(bits+10,)) in calls
        assert ('SetBatchSize',(4096,)) in calls
        assert not any(name=='SetRingDim' for name,args in calls)
    with pytest.raises(RuntimeError,match='CKKS_PROFILE_RING_DRIFT'):
        ckks.setup_client(4096,14,scaling_bits=40,expected_ring_dimension=131072)
    with pytest.raises(RuntimeError,match='CKKS_PRECISION_PROFILE'):
        ckks.context_profile(4096,14,20)


def test_depth_profile_candidates():
    candidates=smoke.profile_candidates('auto',14)
    assert len(candidates)==56
    assert candidates[:3]==[(50,14,(4,4)),(50,14,(3,3)),(50,14,(2,2))]
    assert (35,12,(2,2)) in candidates
    assert len(smoke.profile_candidates('auto',12))==28
    assert (35,12,(3,4)) in candidates
    assert (35,12,(4,4)) in candidates
    assert smoke.profile_candidates('40',14)==[(40,14,(4,4))]


def test_depth_profile_budget_round_trip(monkeypatch,tmp_path):
    import sys
    calls=[]
    class Params:
        def __getattr__(self,name): return lambda *args: calls.append((name,args))
    class Context:
        def GetRingDimension(self): return 65536
        def KeyGen(self): return SimpleNamespace(good=lambda:True,secretKey='secret')
        def DeserializeEvalMultKey(self,*args): return True
        def DeserializeEvalAutomorphismKey(self,*args): return True
        def __getattr__(self,name): return lambda *args: calls.append((name,args))
    cc=Context()
    f=SimpleNamespace(CCParamsCKKSRNS=Params,SecretKeyDist=SimpleNamespace(UNIFORM_TERNARY='ternary'),SecurityLevel=SimpleNamespace(HEStd_128_classic='128'),ScalingTechnique=SimpleNamespace(FLEXIBLEAUTO='auto'),FHECKKSRNS=SimpleNamespace(GetBootstrapDepth=lambda budget,dist:14+sum(budget)),GenCryptoContext=lambda p:cc,PKESchemeFeature=SimpleNamespace(**{k:k for k in ('PKE','KEYSWITCH','LEVELEDSHE','ADVANCEDSHE','FHE')}),BINARY='binary',DeserializeCryptoContext=lambda *args:(cc,True))
    monkeypatch.setitem(sys.modules,'openfhe',f)
    p=ckks.context_profile(4096,12,35,budget=(2,2))
    assert p['depth']==30 and p['levels_after_bootstrap']==12 and p['bootstrap_budget']==[2,2]
    _,_,depth=ckks.setup_client(4096,12,scaling_bits=35,expected_ring_dimension=65536,budget=p['bootstrap_budget'])
    ckks.load_public(tmp_path,4096,budget=p['bootstrap_budget'])
    assert depth==p['depth']
    assert ('SetMultiplicativeDepth',(30,)) in calls
    assert ('SetSecurityLevel',('128',)) in calls
    assert ('EvalBootstrapSetup',([2,2],[0,0],4096,0,False)) in calls
    assert ('EvalBootstrapSetup',([2,2],[0,0],4096)) in calls
    with pytest.raises(RuntimeError,match='CKKS_BOOTSTRAP_BUDGET'):
        ckks.context_profile(4096,12,35,budget=(1,1))
    with pytest.raises(RuntimeError,match='CKKS_POST_BOOTSTRAP_LEVELS'):
        ckks.context_profile(4096,11,35,budget=(2,2))


def test_probe_does_not_stop_at_first_small_ring(monkeypatch,tmp_path):
    import json
    from pathlib import Path
    candidates=[(40,12,(2,2)),(35,12,(3,3))]
    monkeypatch.setattr(smoke,'profile_candidates',lambda *a:candidates)
    seen=[]
    def run(argv,**kwargs):
        levels,bits,b0,b1=map(int,argv[-5:-1]); seen.append(bits)
        Path(argv[-1]).write_text(json.dumps(dict(scaling_mod_bits=bits,levels_after_bootstrap=levels,
            bootstrap_budget=[b0,b1],ring_dimension=65536,depth=30 if b0==2 else 32)))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(smoke.subprocess,'run',run)
    probes,selected=smoke.probe_context_profiles(SimpleNamespace(full_ckks_profile='auto',full_levels=14),{'slots':4096},tmp_path,tmp_path)
    assert seen==[40,35] and len(probes)==2
    assert selected['bootstrap_budget']==[3,3]


@pytest.mark.parametrize('outdim,indim', [(64,64),(32,17),(17,32),(64,7),(7,64),(3,2)])
def test_bsgs_dense_projection(outdim,indim):
    class CountContext(ClearContext):
        def __init__(self): self.rotations=0
        def EvalRotate(self,x,k):
            assert k in ckks.application_rotation_keys(len(x.a))
            self.rotations+=1
            return super().EvalRotate(x,k)
    ctx=CountContext(); progress=[]; slots=64
    rng=np.random.default_rng(14)
    w=rng.normal(size=(outdim,indim)); x=rng.normal(size=slots)
    B=ckks.CKKSBackend(ctx,{'slots':slots},depth=50,linear_progress=progress.append)
    result=B.linear(ClearCipher(x),w).a
    expected=np.zeros(slots); expected[:outdim]=w@x[:indim]
    assert np.allclose(result,expected,atol=1e-12,rtol=1e-12)
    assert ctx.rotations==B.linear_rotations<slots-1
    assert progress[-1]['offset']==slots
    assert progress[-1]['diagonals']==B.linear_diagonals
    assert progress[-1]['rotations']==ctx.rotations
