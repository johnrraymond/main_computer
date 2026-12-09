import sys
from pathlib import Path
import numpy as np
import pytest
P=Path(__file__).resolve().parents[1]/'docker'/'njhe05c'
sys.path.insert(0,str(P))
from arithmetic_math import CASES, fixture, reference, compare, diagonals, WIDTH, LANES

@pytest.mark.parametrize('case',[c for c in CASES if c!='upstream_rotation'])
def test_reference_shape_and_acceptance(case):
    x,y=reference(case)
    assert x.shape==y.shape==(32768,)
    assert np.isfinite(x).all() and compare(y,y)['accepted']

def test_inverse_and_lane_rotations():
    x=fixture(); assert np.array_equal(np.roll(np.roll(x,-8),8),x)
    assert np.array_equal(reference('rotate_8')[1].reshape(WIDTH,LANES),np.roll(x.reshape(WIDTH,LANES),-1,axis=0))
    assert not np.array_equal(reference('rotate_8')[1],reference('rotate_1')[1])

def test_variance_scaled_identity():
    x,y=reference('variance'); a=(32*x).reshape(WIDTH,LANES)
    z=np.tile(np.sum(a*a,axis=0)/1024+1024e-6,WIDTH)/1024
    np.testing.assert_allclose(z,y,rtol=1e-14,atol=1e-14)

def test_bsgs_identity():
    x,y=reference('diagonal_direct'); groups={}
    for k,w in diagonals().items():
        g=k-k%16; b=k%16; z=np.roll(x,-8*b)*np.repeat(np.roll(w,g),8); groups[g]=groups.get(g,0)+z
    np.testing.assert_allclose(sum(np.roll(v,-8*g) for g,v in groups.items()),y,atol=1e-14,rtol=1e-14)

def test_compare_rejects_wrong_rotation_and_imaginary_error():
    _,y=reference('rotate_8'); assert not compare(np.roll(y,1),y)['accepted']
    z=y.astype(complex); z[0]+=.01j; assert not compare(z,y)['accepted']

def test_compare_rejects_small_variance_error():
    _,y=reference('variance'); assert not compare(y+.00002,y)['accepted']

def test_unique_cases(): assert len(CASES)==len(set(CASES))
