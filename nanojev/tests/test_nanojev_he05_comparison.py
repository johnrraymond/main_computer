"""Offline numerical/contract checks; no Cerium or GPU admission implied."""
from pathlib import Path
import sys
from types import SimpleNamespace
import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'docker/njhe05'))
import bench_common as c
import encrypted as enc
import host
from tools import nanojev_he_qwen_compiler as ir

@pytest.mark.parametrize('rows,cols',[(3,5),(5,3),(8,8),(1,6),(6,1)])
def test_rectangular_bsgs(rows,cols):
    rng=np.random.default_rng(41); w=rng.normal(size=(rows,cols)); x=rng.normal(size=(8,3)); x[cols:]=0
    z=np.zeros_like(x); stride=2
    for g in range(0,8,stride):
        group=np.zeros_like(x)
        for b in range(stride):
            k=g+b
            if k in c.diagonal_offsets(rows,cols,period=8):
                group+=np.roll(x,-b,axis=0)*c.diagonal(w,k,g,period=8)[:,None]
        z+=np.roll(group,-g,axis=0)
    np.testing.assert_allclose(z[:rows],w@x[:cols],rtol=1e-12,atol=1e-12)
    assert np.allclose(z[rows:],0)

def test_packing_no_lane_leak():
    a=np.arange(8*1024).reshape(8,1024); x=c.pack(a)
    np.testing.assert_array_equal(c.unpack(x,8,1024),a)
    np.testing.assert_array_equal(c.unpack(np.roll(x,-c.LANES),8,1023),a[:,1:])
    assert np.all(c.pack(a[:1]).reshape(c.WIDTH,c.LANES)[:,1:]==0)

class Value:
    def __init__(self,a,scale=56,level=12): self.a=np.asarray(a); self.s=scale; self.l=level
    def scale(self): return self.s
    def level(self): return self.l
    def __add__(self,o):
        assert self.s==o.s and self.l==o.l
        return Value(self.a+o.a,self.s,self.l)
    def __mul__(self,o):
        assert self.l==o.l
        return Value(self.a*o.a,self.s+o.s,self.l)
    def __lshift__(self,k): return Value(np.roll(self.a,-k),self.s,self.l)
    def modswitch(self): return Value(self.a,self.s,self.l-1)
    def rescale(self): return Value(self.a,self.s-28,self.l-1)
    def doubleRescale(self): return self.rescale().rescale()
    def relinearize(self): return self

def backend(monkeypatch,plan=None):
    monkeypatch.setattr(enc,'WIDTH',16); monkeypatch.setattr(enc,'LANES',2)
    b=enc.Backend.__new__(enc.Backend); b.plan=plan or {}; b.primes=[2**28-3]*64; b.S=2.**50; b.diagcache={}; b.ptcache={}; b.bootstrap_calls=0
    def pt(v,bits,level,numeric_scale,cache=None):
        if np.isscalar(v): a=float(v)
        else: a=np.repeat(np.pad(v,(0,16-len(v))),2)
        return Value(a,bits,level)
    b.pt=pt
    def refresh(x):
        b.bootstrap_calls+=1; return Value(x.a,56,18)
    b.refresh=refresh
    return b

def packed(a):
    a=np.asarray(a); out=np.zeros((16,2)); out[:a.shape[1],:]=a.T
    return Value(out.reshape(-1))

def unpack(v,width): return v.a.reshape(16,2)[:width].T

def test_real_backend_linear_and_reductions(monkeypatch):
    b=backend(monkeypatch); rng=np.random.default_rng(5); x=rng.normal(size=(2,8)); w=rng.normal(size=(12,8)); y=rng.normal(size=(2,8))
    v=packed(x); z=b.linear(v,w)
    np.testing.assert_allclose(unpack(z,12),x@w.T,atol=1e-12)
    np.testing.assert_allclose(unpack(b.dot(v,packed(y),8),16),np.repeat((x*y).sum(axis=1)[:,None],16,axis=1),atol=1e-12)
    heads=[b.split(v,j*4,4) for j in range(2)]
    np.testing.assert_allclose(unpack(b.join(heads,4),8),x,atol=1e-12)
    expected=np.stack([ir.PlainBackend({}).rope(a,2,10000.,8) for a in x])
    np.testing.assert_allclose(unpack(b.rope(v,2,10000.,8),8),expected,atol=1e-12)

def test_real_backend_chebyshev(monkeypatch):
    plan={'degree':31,'polynomial_ranges':{'exp':{'lo':-1.,'hi':1.,'degree':31}}}
    b=backend(monkeypatch,plan); x=np.linspace(-1,1,16).reshape(2,8)
    np.testing.assert_allclose(unpack(b.poly('exp',packed(x),'exp'),8),np.exp(x),rtol=1e-11,atol=1e-11)
    assert b.bootstrap_calls>0

def tiny_model():
    import torch
    from torch import nn
    torch.manual_seed(17); h,q,k,d,ff=8,4,2,4,12
    def linear(a,b): return nn.Linear(a,b,bias=False,dtype=torch.float64)
    def norm(n):
        m=nn.Module(); m.weight=nn.Parameter(torch.rand(n,dtype=torch.float64)+.5); return m
    def layer():
        a=SimpleNamespace(q_proj=linear(h,q*d),k_proj=linear(h,k*d),v_proj=linear(h,k*d),o_proj=linear(q*d,h),q_norm=norm(d),k_norm=norm(d))
        m=SimpleNamespace(gate_proj=linear(h,ff),up_proj=linear(h,ff),down_proj=linear(ff,h))
        return SimpleNamespace(input_layernorm=norm(h),post_attention_layernorm=norm(h),self_attn=a,mlp=m)
    config=SimpleNamespace(model_type='qwen3',hidden_act='silu',hidden_size=h,num_attention_heads=q,num_key_value_heads=k,head_dim=d,intermediate_size=ff,num_hidden_layers=2,rms_norm_eps=1e-6,rope_theta=10000.)
    return SimpleNamespace(config=config,model=SimpleNamespace(layers=[layer(),layer()],norm=norm(h)))

def test_entire_ir_mathematical_adapter_two_lanes(monkeypatch):
    model=tiny_model(); p,w=ir.compile_backbone(model,sequence_tokens=3,strict=False)
    xs=np.random.default_rng(17).normal(size=(2,3,8)); plain=ir.PlainBackend(p,collect=True)
    for x in xs: ir.execute(p,w,[plain.vector(v) for v in x],plain)
    ir.finalize_ranges(p,plain.observed)
    expected=[]
    for x in xs:
        b=ir.PlainBackend(p,approximate=True); expected.append(np.stack(ir.execute(p,w,[b.vector(v) for v in x],b)))
    b=backend(monkeypatch,p); observed=[]
    def boundary(name,out):
        observed.append(name)
        # Simulate the stage output boundary's opaque value transfer. Clear
        # arrays only exist in this mathematical test, not live backend.
        b.diagcache.clear(); b.ptcache.clear()
    actual=np.stack([unpack(v,8) for v in ir.execute(p,w,[packed(xs[:,i]) for i in range(3)],b,observe=boundary)],axis=1)
    assert len(observed)==len(p['nodes'])==27
    np.testing.assert_allclose(actual,np.stack(expected),rtol=2e-6,atol=2e-6)

def comparison_fixture():
    row=dict(batch=1,status='PASS',by_offset={'0':dict(median_worker_seconds=.1,requests_per_second=10)},sampled_gpu_device_used_bytes=2000)
    native=dict(batches=[row],decoder_fp32_bytes=1000,checkpoint_file_bytes=600,checkpoint_precision_benchmark={'batches':[row]})
    trial=dict(batch=1,status='PASS_FULL',completed_nodes=365,accuracy={'accepted':True},intermediate_decryptions=0,timing=dict(encrypt_seconds=.5,worker_seconds=2.,worker_load_seconds=1.,decrypt_seconds=.5),sum_generated_runtime_bytes=5000,peak_stage_runtime_bytes=2500,peak_gpu_device_used_bytes=3000,runtime_breakdown={'library_and_metadata_bytes':2000},trial_wall_seconds=10.)
    return native,trial

def test_percentages():
    n,t=comparison_fixture(); r=c.compare(n,t)
    assert r['worker_execution_latency_percent']==2000
    assert r['worker_throughput_percent']==5
    assert r['end_to_end_excluding_compilation_and_encoding_percent']==4000
    assert r['cumulative_generated_runtime_bytes_percent_of_raw_decoder_fp32']==500
    assert r['sampled_gpu_device_used_percent']==150

@pytest.mark.parametrize('changed',[{'completed_nodes':364},{'status':'LIMIT'},{'accuracy':{'accepted':False}},{'intermediate_decryptions':1},{'batch':2},{'offset':1}])
def test_no_misleading_full_model_percentages(changed):
    n,t=comparison_fixture(); t.update(changed); assert c.compare(n,t) is None

def test_worst_token_accuracy():
    a=np.array([[[1.,0.],[0.,1.]]]); assert c.accuracy(a,a)['accepted']
    assert not c.accuracy(a,a[...,::-1])['accepted']

def test_qualified_image_selection(tmp_path):
    p=tmp_path/'NJHE04'/'cerium-a'/'report.json'; p.parent.mkdir(parents=True)
    good=dict(status='PASS_GPU_QUALIFICATION_QWEN_IMPORTER_UNESTABLISHED',source_commit=c.CERIUM_COMMIT,gpu_bootstrap_pass=True,verified_gpu_examples=4,cuda_architecture=86,cuda_toolkit='13.0.3',image='nanojev-njhe04-cerium:6b487041f69b-cuda13.0.3',source_volume='nanojev-njhe04-cerium-0d6e4079e36703eb-cuda13-0-3')
    c.save(p,good); assert host.select_qualification(tmp_path)[1]==good
    good['gpu_bootstrap_pass']=False; c.save(p,good)
    with pytest.raises(RuntimeError,match='QUALIFIED_CERIUM_REPORT_NOT_FOUND'): host.select_qualification(tmp_path)
