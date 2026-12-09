"""Plaintext symbolic differential and admission tests. Not a GPU qualification."""
from pathlib import Path
import sys
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
for p in (ROOT,*(ROOT/'docker'/n for n in ('njhe05','njhe05a','njhe05b','njhe05c','njhe05d'))): sys.path.insert(0,str(p))
from scale_math import *
from arithmetic_math import reference
from math_ops import periodic_input, normalization_ranges
from probe_scale import Lifted

class Sym:
    def __init__(self,v,level=12,bits=56): self.v=np.asarray(v); self.l=level; self.b=bits
    def level(self): return self.l
    def scale(self): return self.b
    def __mul__(self,o):
        assert self.l==o.l
        return Sym(self.v*o.v,self.l,self.b+o.b)
    def __add__(self,o):
        assert (self.l,self.b)==(o.l,o.b)
        return Sym(self.v+o.v,self.l,self.b)
    def __lshift__(self,k): return Sym(np.roll(self.v,-k),self.l,self.b)
    def rescale(self): return Sym(self.v,self.l-1,self.b-28)
    def modswitch(self): return Sym(self.v,self.l-1,self.b)
    def doubleRescale(self): return self.rescale().rescale()
    def relinearize(self): return self

class MockDSL:
    def __init__(self,b): self.b=b
    def PeriodicPlaintextInput(self,name,scale,level,period):
        v,_=self.b.constants[name]; assert v.size==period
        return Sym(np.tile(v,32768//period),level,scale)

def backend():
    b=Lifted.__new__(Lifted); b.primes=[204865537,205651969]+[216137729]*20; b.S=float(b.primes[0]*b.primes[1])/32; b.constants={}; b.d=MockDSL(b)
    def pt(v,bits,level,numeric_scale,cache=None):
        a=np.asarray(v); return Sym(a if a.ndim==0 else np.repeat(np.pad(a,(0,4096-len(a))),8),level,bits)
    b.pt=pt
    return b

@pytest.mark.parametrize('level',[5,8,12,18])
def test_scale_identity(level):
    b=backend(); p=b.primes[level-1]; assert lowered_scale(lifted_scale(b.S,p),p)==pytest.approx(b.S)

@pytest.mark.parametrize('k',[1,8,-8,128,32760,0])
def test_lift_rotation_value_and_levels(k):
    b=backend(); x,_=reference('rotate_8'); y=b.rotate_slots(Sym(x),k)
    np.testing.assert_array_equal(y.v,np.roll(x,-k)); assert y.b==56 and y.l==(11 if k else 12)

def test_lifted_raw_product_rotates_without_extra_rescale():
    b=backend(); x,_=reference('rotate_8'); z=b.lift(Sym(x)); y=b.rotate_slots(z,8)
    assert y.b==84 and y.l==12; np.testing.assert_array_equal(b.unlift(y).v,np.roll(x,-8))

def test_inverse():
    b=backend(); x,_=reference('inverse'); y=b.rot(b.rot(Sym(x),1),-1)
    np.testing.assert_array_equal(y.v,x); assert y.l==10

def test_reduce():
    b=backend(); x,w=reference('reduce_16'); y=b.reduce_lifted(Sym(x),16); np.testing.assert_allclose(y.v,w,atol=1e-14); assert y.l==11

def test_diagonal():
    b=backend(); x,w=reference('diagonal_direct'); y=b.diagnostic_diagonal(Sym(x)); np.testing.assert_allclose(y.v,w,atol=1e-14); assert y.l==10

def test_variance():
    b=backend(); x,w=reference('variance'); s=Sym(x); y=b.shift(b.dot(s,s,1024),1024*1e-6)
    np.testing.assert_allclose(y.v/1024,w,rtol=1e-13,atol=1e-14)

def test_full_query_two_tiles_with_chunks():
    rng=np.random.default_rng(13); x=rng.normal(size=(4,1024)); w=rng.normal(size=(2048,1024)); b=backend(); s=Sym(periodic_input(x)); outs=[]
    for j in (0,1024):
        acc=None
        for start in range(0,1024,128):
            partial=b.periodic_linear(s,w[j:j+1024],range(start,start+128)); acc=partial if acc is None else b.add(acc,partial); b.constants.clear()
        assert acc.b==56 and acc.l==10; outs.append(acc.v)
    for j,z in zip((0,1024),outs): np.testing.assert_allclose(z,periodic_input(x@w[j:j+1024].T),atol=1e-10,rtol=1e-10)

def test_normalized_rsqrt_identity():
    r=normalized_range(dict(lo=.0003,hi=.0016,degree=7,public_min=.0005,public_max=.001)); assert r['lo']==pytest.approx(.3072); assert r['degree']==7
    x=np.linspace(.0003,.0016,100); np.testing.assert_allclose(32/np.sqrt(1024*x),1/np.sqrt(x))

def accepted(c): return dict(case=c,status='PASS_NODE',container_exit=0,accuracy={'accepted':True},total_nodes=1,completed_nodes=1,intermediate_decryptions=0,plan_sha256='p')

def test_gate_requires_all_relevant_passes():
    rows=[accepted(c) for c in REQUIRED]; assert gate(rows)
    rows[-1]['accuracy']['accepted']=False; assert not gate(rows) and gate(rows,Q_REQUIRED) and not gate(rows,NORM_REQUIRED)
    assert not gate([])

@pytest.mark.parametrize('key,value',[('container_exit',1),('completed_nodes',0),('intermediate_decryptions',1),('status','FRONTIER_NODE')])
def test_admission_rejects_false_pass(key,value):
    row=accepted('x'); row[key]=value; assert not admitted(row)

def test_model_requires_two_offsets_both_families_and_digest():
    rows=[accepted(c) for c in REQUIRED+MODEL]; assert model_admitted(rows,'p'); assert not model_admitted(rows,'other'); assert not model_admitted(rows[:-1],'p')

def test_case_uniqueness(): assert len(CASES)==len(set(CASES))
