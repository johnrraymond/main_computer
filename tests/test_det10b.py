import math,random
from tools.det10b import *
def test_algebra_cancellation():
    e=three_eyes(-2.0,-1.5,-1.5)
    assert e["D"]==0 and e["U_C"]==e["U_N"]==0.5
def test_tail_ties_and_zero():
    s,q=tail_surprise(10,[0.1,0.2])
    assert q==1/3 and s>0
    s2,q2=tail_surprise(0.2,[0.2,0.2])
    assert q2==1.0 and s2==0
def test_evidence_decreases():
    ev=Evidence(); ev.update(2); ev.update(-3)
    assert ev.value==-1 and not ev.crossed
def test_raw_vs_centered():
    raw=Accumulator("raw"); cen=Accumulator("centered",1.0)
    for s in [0.5,0.5,0.5]: raw.update(s); cen.update(s)
    assert raw.value==1.5 and cen.value==0
def test_kl_chain_redundant_zero():
    a,u,t=dual_enlightenment([.5,.5],[.5,.5],[[.5,.5]]*2,[[.5,.5]]*2)
    assert a==u==t==0
def test_mixture_random_coverage():
    rng=random.Random(0); kinds=set()
    for _ in range(100):
        kinds.add(mixture_select([0,1,2],[0,9,0],0.2,rng)[1])
    assert kinds=={"random","surprise"}
from tools.det10b import surprise_bits,binary_entropy,predictive_improvement_bits
def test_bits():
    assert surprise_bits(0.5)==1
    assert abs(binary_entropy(0.1)-0.469)<0.001
    assert predictive_improvement_bits(0.5,0.25)==1
    assert predictive_improvement_bits(0.25,0.5)==-1
