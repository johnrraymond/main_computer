from pathlib import Path
import sys
import importlib.util
import pytest
ROOT=Path(__file__).resolve().parents[1]
for n in ('njhe05','njhe05e','njhe05e2','njhe05e4','njhe05e11c1','njhe05e11c2','njhe07b'):
    sys.path.insert(0,str(ROOT/'docker'/n))
sys.path.insert(0,str(ROOT))
from depth import Audit,Value,cheb_depth,packed_attention,params,legacy_backbone
from parameters import inventory,parameter_check,prime_inventory,is_prime
from global_algebra import GlobalAlgebra
from joint_algebra import JointAlgebra
from joint_math import joint_policy
from speed_math import policy
from tools import nanojev_he_qwen_compiler as ir

@pytest.mark.parametrize('degree,loss',[(1,2),(3,10),(7,14),(15,18),(31,22),(63,26),(127,30)])
def test_dense_chebyshev_loss(degree,loss):
    # T_3 requires two products on its critical path; coefficient scaling
    # and input affine normalization each consume one additional limb.
    assert cheb_depth('exp',-1.,1.,degree,True)==loss

def test_critical_path_not_sum():
    b=Audit();x=Value(0);y=b.mul(x,x);z=b.scale(x,2.);out=b.add(y,z)
    b.record('join',[out]);r=b.result([out])
    assert r['minimum_initial_level']==6 and r['output_levels_at_minimum']==[3]

def test_serial_depth():
    b=Audit();x=Value(0)
    for _ in range(7):x=b.mul(x,x)
    b.record('out',[x]);assert b.result([x])['minimum_initial_level']==24

def test_future_guard_can_dominate_terminal_floor():
    b=Audit();x=b.scale(Value(0),1.);b.ready(x,10);y=b.mul(x,x);b.record('out',[y])
    assert b.required==11 and b.result([y])['output_levels_at_minimum']==[7]

def test_raw_prime_inventory():
    i=inventory();assert (i['prime_count'],i['all_ntt_primes_at_most_28_bits'],i['all_ntt_primes_exactly_28_bits'])==(64,244,124)
    assert all(q%16==1 and is_prime(q) for q in prime_inventory(8,8))

@pytest.mark.parametrize('level,bank,all_pool',[(4,True,True),(64,True,True),(65,False,True),(129,False,True),(318,False,False),(16018,False,False)])
def test_parameter_capacity(level,bank,all_pool):
    p=parameter_check(level);assert p['fits_pinned_prime_count']==bank and p['possible_prime_count_at_same_ring_and_limb_width']==all_pool
    assert (p['exact_pinned_data_modulus_bit_length'] is not None)==bank
    assert params(level)['security_status']=='NOT_ESTABLISHED'

def test_existing_ring_payload():
    p=params(16018);assert p['uint32_rns_ciphertext_bytes']==8398045184
    assert p['nominal_data_modulus_bits']==448504
    assert parameter_check(4)['exact_pinned_data_modulus_bit_length']==111

def test_packed_attention_replay():
    a=packed_attention(GlobalAlgebra,policy('coarse3'),{})
    assert len(a['stages'])==18 and a['bootstrap_calls']==0
    assert a['output_levels_at_minimum'][0]>=10
    assert a['minimum_initial_level']>64
    b=packed_attention(GlobalAlgebra,policy('coarse3'),{'exp_mask':{'sites':['entry','power2']}})
    assert a==b # explicit refresh directives disappear, not their arithmetic

def test_joint_attention_replay():
    a=packed_attention(JointAlgebra,joint_policy(),{})
    assert len(a['stages'])==18 and a['bootstrap_calls']==0
    assert a['output_levels_at_minimum'][0]>=10

def test_small_ir_exact_depth():
    # One real IR RMS node; degree-one seed, no refinement. The legacy
    # lowering consumes 4 (dot), 1 (variance scale), 2 (poly), 3 (mul),
    # 1 (public weights), 1 (selected head), plus output floor 3.
    p={'schema':ir.SCHEMA,'sequence_tokens':1,'hidden':2,'head_dim':2,'q_heads':1,'kv_heads':1,'eps':1e-6,'theta':10000,'degree':1,'output':'output','nodes':[{'op':'rms','out':'output','inputs':['embedding'],'width':2,'weight':'norm'}],'polynomial_ranges':{'output.token0':{'function':'rsqrt','lo':.5,'hi':2.,'degree':1}}}
    r=legacy_backbone(p);assert r['minimum_initial_level']==15 and r['output_depths']==[12,12]

def test_cached_refresh_is_not_zero_refresh():
    spec=importlib.util.spec_from_file_location('njhe07b_host_for_test',ROOT/'docker/njhe07b/host.py');h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
    rows=[]
    def e(op,ins,out,parent=None):
        rows.append(dict(seq=len(rows),parent_seq=parent,op=op,inputs=[dict(level=x) for x in ins],output=dict(level=out),bootstrap_delta=0))
    e('ready',[4],17);e('refresh',[4],17,0)
    e('mul',[8,7],4);e('scale',[8],7);e('stride_sum',[8],7);e('raw_rotate',[8],8);e('add',[8,7],7)
    counts=h.check_ledger([{'level_ledger':rows}]);assert 'ready' not in counts and counts['mul']==1
    rows[2]['output']['level']=5
    with pytest.raises(RuntimeError,match='LIVE_LEVEL_RULE_DRIFT'):h.check_ledger([{'level_ledger':rows}])
