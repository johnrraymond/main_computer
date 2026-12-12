from pathlib import Path
import sys,json,hashlib
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
for p in ('njhe05e','njhe05e1','njhe05e2','njhe05e3'): sys.path.insert(0,str(ROOT/'docker'/p))
from attention_math import pack_probs,pack_heads,reference,schedule
from attention_algebra import run_packed as old_run
from ingress_algebra import PackedAttention,run_packed
from test_nanojev_he05e_continuous_block import Mock,Sym
from recovery import accepted,validate_prior,PROFILES

class Fresh(Sym):
    def __init__(self,initial,level): super().__init__(initial,level); self.ciphertext=False

def ref(level,initial): return Fresh(initial,level)
def is_ct(x): return getattr(x,'ciphertext',False) is True

class BoundaryMock(PackedAttention,Mock):
    """Unlike the old symbolic test, enforces first-stage-only initial inputs."""
    def __init__(self): super().__init__(); self.pending=[]; self.ingress_count=0; self.output_counts=[]
    def lift(self,x): self.touch(x); return Sym(x.v,x.l,84)
    def touch(self,x):
        if isinstance(x,Fresh) and not is_ct(x):
            if len(self.names)!=1: raise RuntimeError('UNEXPECTED_PLAINTEXT_AT_STAGE_BOUNDARY')
            if not any(y is x for y in self.pending): self.pending.append(x)
    def ready(self,x,need): self.touch(x); return super().ready(x,need)
    def scale(self,x,y): self.touch(x); return super().scale(x,y)
    def mul(self,x,y): self.touch(x); self.touch(y); return super().mul(x,y)
    def finish(self,name,out):
        super().finish(name,out)
        self.ingress_count+=len(self.pending)
        for x in self.pending: x.ciphertext=True
        self.pending=[]
        for x in out: x.ciphertext=True
        self.output_counts.append(len(out))

def inputs(seed): return [np.random.default_rng(seed+i).normal(size=(4,16,128)) for i in range(3)]

def test_original_reproduces_late_v_defect():
    b=BoundaryMock()
    with pytest.raises(RuntimeError,match='UNEXPECTED_PLAINTEXT_AT_STAGE_BOUNDARY'): old_run(b,*inputs(15),6,ref,'newton')
    assert b.names[-1]=='context0' and b.ingress_count==2

@pytest.mark.parametrize('method',['newton','chebyshev'])
@pytest.mark.parametrize('seed',[13,17])
def test_corrected_continuous_kernel_and_ingress(method,seed):
    q,k,v=inputs(seed); _,p,c=reference(q,k,v); b=BoundaryMock(); r={}
    y,z,carried=run_packed(b,q,k,v,6,ref,method,is_ciphertext=is_ct,record=r)
    assert b.names==schedule('packed',6) and b.ingress_count==3 and b.output_counts==[2]+[1]*17
    assert r['ingress']['v_ciphertext'] and not r['ingress']['later_requester_plaintext_allowed']
    np.testing.assert_allclose(carried.v,pack_heads(v),atol=1e-14)
    np.testing.assert_allclose(y.v,pack_probs(p),atol=.001,rtol=0)
    np.testing.assert_allclose(z.v,pack_heads(c),atol=.003,rtol=.001)

def test_reject_unmaterialized_output():
    class Bad(BoundaryMock):
        def finish(self,name,out):
            super().finish(name,out); out[-1].ciphertext=False
    with pytest.raises(RuntimeError,match='STAGE_OUTPUT_NOT_CIPHERTEXT:score0'): run_packed(Bad(),*inputs(13),6,ref,is_ciphertext=is_ct,record={})

def good():
    return dict(nodes=[dict(node=n,output_levels=[6,11] if i==0 else [6]) for i,n in enumerate(schedule('packed',6))],bootstrap_calls=30,compiled_register_profiles=[dict(program='main_1gpus',vregs=2048),dict(program='bootstrap_32Kslots_33levels_1gpus',vregs=2048)],kind='packed',rounds=6,method='newton',main_vregs=2048,bootstrap_vregs=2048,status='PASS_NODE',container_exit=0,completed_nodes=18,total_nodes=18,intermediate_decryptions=0,terminal_checks_only=True,peak_gpu_device_used_bytes=1,ingress=dict(stage='score0',q_ciphertext=True,k_ciphertext=True,v_ciphertext=True,v_identity_output=True,later_requester_plaintext_allowed=False),accuracy=dict(accepted=True,worst_token_relative_l2=.001,min_token_cosine=.9999,**{k:dict(accepted=True) for k in ('v_identity_slot_checks','probability_slot_checks','context_slot_checks')}))

def test_accept(): assert accepted(good())
@pytest.mark.parametrize('key,val',[('intermediate_decryptions',1),('completed_nodes',17),('ingress',{}),('container_exit',1),('terminal_checks_only',False),('peak_gpu_device_used_bytes',None)])
def test_reject_false_pass(key,val):
    row=good(); row[key]=val; assert not accepted(row)
@pytest.mark.parametrize('key',['v_identity_slot_checks','probability_slot_checks','context_slot_checks'])
def test_reject_terminal_failure(key):
    row=good(); row['accuracy'][key]['accepted']=False; assert not accepted(row)

def test_prior_profile_validation(tmp_path,monkeypatch):
    # E1 chain validation is independently covered by the E2 evidence tests.
    import recovery
    current=dict(accepted_plan_sha256='p',cerium_commit='c',image='i',chunk=128,prefix_repeats=2)
    native=dict(status='PASS_NATIVE',plan_sha256='p',gpu='g',checkpoint_file_bytes=2,precision='FP32')
    parent=tmp_path/'e1.json'; parent.write_text('{}'); prefix=dict(report=str(parent),report_sha256=hashlib.sha256(parent.read_bytes()).hexdigest(),rows=[])
    monkeypatch.setattr(recovery,'recover',lambda *args:prefix)
    rows=[]
    for main,boot in PROFILES:
        case=f'profile_{main}_{boot}_6_chebyshev_0_r1'; row=dict(case=case,kind='profile',status='PASS_NODE',container_exit=0,completed_nodes=3,total_nodes=3,intermediate_decryptions=0,bootstrap_calls=24,plan_sha256='p',peak_gpu_device_used_bytes=3,accuracy=dict(accepted=True,bootstrap_exercised=True),compiled_register_profiles=[dict(program='main_1gpus',vregs=main),dict(program='bootstrap_32Kslots_33levels_1gpus',vregs=boot)],timing=dict(worker_seconds=60.))
        trial=tmp_path/case/'trial.json'; trial.parent.mkdir(); trial.write_text(json.dumps(row)); rows.append(row)
    report=tmp_path/'report.json'; report.write_text(json.dumps(dict(current,schema='nanojev.he05e2.attention_bakeoff.v1',status='FRONTIER_PACKED_ATTENTION',production_modified=False,native=native,prior_qkv_evidence=prefix,trials=rows)))
    assert len(validate_prior(report,current,native)['profiles'])==2
    (tmp_path/rows[0]['case']/'trial.json').write_text('{}')
    with pytest.raises(ValueError,match='PRIOR_PROFILE_RECORD'): validate_prior(report,current,native)

@pytest.mark.parametrize('key,val',[('nodes',[]),('bootstrap_calls',0),('compiled_register_profiles',[]),('bootstrap_vregs',4096)])
def test_reject_incomplete_execution_profile(key,val):
    row=good(); row[key]=val; assert not accepted(row)
