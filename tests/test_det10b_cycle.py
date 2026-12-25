from tools.det10b_cycle import run_cycle
def test_cycle():
    r=run_cycle()
    assert r["time_s"]>0 and r["surprise_bits"]>=0
    assert -1<=r["authenticity_bits"]<=1
