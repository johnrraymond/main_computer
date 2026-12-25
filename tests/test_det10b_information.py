from tools.det10b_information import authenticity_bits,epistemic_experiment
def test_authenticity_one_bit_then_zero():
    assert authenticity_bits(0.5,1.0,True)==1.0
    assert authenticity_bits(1.0,1.0,True)==0.0
def test_epistemic_positive_and_degraded_negative():
    r=epistemic_experiment()
    assert r["improvement_bits"]>0
    assert r["degraded_bits"]<0
