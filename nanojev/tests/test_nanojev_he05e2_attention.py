from pathlib import Path
import sys
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
for p in ('njhe05e','njhe05e1','njhe05e2'): sys.path.insert(0,str(ROOT/'docker'/p))
from attention_math import *
from attention_algebra import PackedAttention,run_packed
from test_nanojev_he05e_continuous_block import Mock,Sym,ref_factory
from evidence import recover

class PackedMock(PackedAttention,Mock):
    def lift(self,x): return Sym(x.v,x.l,84)

@pytest.mark.parametrize('span',[1,8,40,64])
@pytest.mark.parametrize('rounds,method',[(6,'chebyshev'),(5,'chebyshev'),(6,'newton'),(6,'early')])
def test_public_probability(span,rounds,method):
    s=np.random.default_rng(42).uniform(-span,span,(16,4,4)); a=approximate(s,rounds,method); b=exact_prob(s); np.testing.assert_allclose(a,b,atol=.001,rtol=0); assert np.all(a[:,np.triu_indices(4,1)[0],np.triu_indices(4,1)[1]]==0)

def test_all_heads_layout():
    x=np.arange(4*16*128).reshape(4,16,128); z=pack_heads(x); np.testing.assert_array_equal(unpack_heads(z),x); np.testing.assert_array_equal(z[:16384],z[16384:]);
    p=np.arange(256).reshape(16,4,4); np.testing.assert_array_equal(unpack_probs(pack_probs(p)),p)

def test_key_mask_and_periodic_reduce():
    b=PackedMock(); p=np.random.default_rng(52).random((16,4,4)); x=Sym(pack_probs(p))
    for j in range(4):
        y=b.key_probability(x,j); np.testing.assert_allclose(unpack_probs(y.v),np.repeat(p[:,:,j:j+1],4,axis=2))

@pytest.mark.parametrize('rounds,method',[(6,'chebyshev'),(5,'chebyshev'),(6,'newton'),(6,'early')])
def test_full_packed_kernel(rounds,method):
    rng=np.random.default_rng(18); q,k,v=[rng.normal(size=(4,16,128)) for i in range(3)]; s,p,c=reference(q,k,v); b=PackedMock(); y,z=run_packed(b,q,k,v,rounds,ref_factory,method)
    assert b.names==schedule('packed',rounds)
    np.testing.assert_allclose(y.v,pack_probs(p),atol=.001,rtol=0)
    np.testing.assert_allclose(z.v,pack_heads(c),atol=.003,rtol=.001)

def test_profile_replay_distribution():
    s=np.random.default_rng(18).uniform(-40,40,(16,4,4)); a,b=profile_inputs(s); assert np.allclose(a.sum(axis=1),1,atol=1e-5); assert np.allclose(b.sum(axis=1),1,atol=1e-5); assert len(schedule('profile',cycles=3))==3

def test_selection_rejects_failed_and_unmeasured():
    def row(m,status='PASS_NODE',peak=1): return dict(kind='profile',main_vregs=m,bootstrap_vregs=m,status=status,container_exit=0,accuracy={'accepted':True},completed_nodes=3,total_nodes=3,intermediate_decryptions=0,peak_gpu_device_used_bytes=peak,timing={'worker_seconds':1})
    assert select_profile([row(1024,'LIMIT_GPU'),row(2048,peak=2),row(4096,peak=3),row(1024,peak=None)])['main_vregs']==2048
    assert select_profile([row(1024,'LIMIT_GPU')]) is None

def test_public_bound_rejects():
    with pytest.raises(ValueError,match='PUBLIC_SCORE_BOUND'): approximate(np.full((16,4,4),65),5)


def test_prior_evidence_recovery_rejects_failed_or_altered_trial(tmp_path):
    import json,hashlib
    native=dict(status='PASS_NATIVE',plan_sha256='p',gpu='g',checkpoint_file_bytes=12,precision='FP32',public_fixture_domains=[{'prefix_accepted':True}])
    current=dict(accepted_plan_sha256='p',cerium_commit='c',image='i',chunk=128,prefix_repeats=2)
    names=['pre_attn','q','k','v']; rows=[]; old=tmp_path/'old'; prior=tmp_path/'repair'; old.mkdir(); prior.mkdir()
    for o in (0,1):
        for rep in (1,2):
            case=f'qkv_{o}_r{rep}'; row=dict(case=case,scope_kind='qkv',offset=o,repeat=rep,status='PASS_NODE',container_exit=0,total_nodes=33,completed_nodes=33,intermediate_decryptions=0,terminal_checks_only=True,plan_sha256='p',requested_ir_nodes=names,packing=dict(replicated_tokens=True,distinct_tokens=4,independent_requests=1),accuracy=dict(accepted=True,worst_token_relative_l2=.001,nodes={k:dict(accepted=True,worst_token_relative_l2=.001,min_token_cosine=1.,slot_checks=[{'accepted':True}]) for k in names}))
            reused=(o,rep)!=(0,2); p=(old if reused else prior)/case/'trial.json'; p.parent.mkdir(); p.write_text(json.dumps(row))
            if reused: row=dict(row,reused_evidence=True,prior_report=str(old/'report.json'),prior_trial_sha256=hashlib.sha256(p.read_bytes()).hexdigest())
            rows.append(row)
    p=prior/'report.json'; r=dict(current,schema='nanojev.he05e1.report_transport_recovery.v1',prefix_gate=True,production_modified=False,resource_guard_stopped=False,native=native,trials=rows+[{'scope_kind':'block','status':'FRONTIER_TELEMETRY'}]); p.write_text(json.dumps(r)); assert len(recover(p,current,native)['rows'])==4
    rows[0]['status']='FAIL_NODE_ACCURACY'; p.write_text(json.dumps(r));
    with pytest.raises(ValueError,match='PRIOR_QKV_NOT_ACCEPTED'): recover(p,current,native)
    rows[0]['status']='PASS_NODE'; p.write_text(json.dumps(r)); (old/'qkv_0_r1'/'trial.json').write_text('{}');
    with pytest.raises(ValueError,match='PRIOR_TRIAL_HASH'): recover(p,current,native)
