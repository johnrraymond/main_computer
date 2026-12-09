import sys
from pathlib import Path
import numpy as np
import pytest
P=Path(__file__).resolve().parents[1]/'docker'
sys.path[:0]=[str(P/'njhe05b'),str(P/'njhe05a'),str(P/'njhe05')]
from diagnostic_math import CASES,filled_tokens,periodic_slots,query_partial,compare_slots
from math_ops import periodic_diagonal,periodic_input
from bench_common import pack

def test_filled_all_lanes():
    x=np.random.default_rng(3).normal(size=(4,1024)); v=filled_tokens(x)
    assert np.array_equal(v[:4],v[4:]); assert np.array_equal(pack(v).reshape(4096,8)[:1024],v.T)
    assert np.all(np.mean(v*v,axis=1)>0)

@pytest.mark.parametrize('start,n',[(0,1),(0,16),(0,128),(128,128),(0,256),(0,1024)])
def test_real_shape_partial_reference_and_bsgs(start,n):
    rng=np.random.default_rng(9); x=rng.normal(size=(4,1024)); w=rng.normal(size=(1024,1024)); offsets=range(start,start+n)
    ref=query_partial(x,w,offsets); actual=np.zeros((1024,4)); groups={}
    for k in offsets:
        b=k%16; g=k-b
        p=np.roll(x.T,-b,axis=0)*periodic_diagonal(w,k,g)[:1024,None]
        groups[g]=groups.get(g,0)+p
    for g,v in groups.items(): actual+=np.roll(v,-g,axis=0)
    np.testing.assert_allclose(actual.T,ref,atol=1e-9,rtol=1e-9)
    if n==1024: np.testing.assert_allclose(ref,x@w.T,atol=1e-9,rtol=1e-9)

def test_periodic_full_slot_reference():
    a=np.random.default_rng(5).normal(size=(4,1024)); assert np.array_equal(periodic_slots(a),periodic_input(a))

def test_full_slot_accuracy_catches_inactive_lane_corruption():
    r=periodic_slots(np.ones((4,1024))); a=r.astype(complex); a[4]=.01j
    m=compare_slots(a,r); assert not m['accepted']; assert not m['lanes'][4]['accepted']; assert m['lanes'][0]['accepted']

def test_full_slot_accuracy_catches_wrong_repeated_period():
    r=periodic_slots(np.ones((4,1024))); a=r.copy(); a[8192]+=1
    assert not compare_slots(a,r)['accepted']

def test_small_variance_relative_error():
    r=np.full(32768,.0005); assert compare_slots(r,r)['accepted']; assert not compare_slots(r+.0001,r)['accepted']

def test_unique_cases():
    assert len(CASES)==len(set(CASES))==12
