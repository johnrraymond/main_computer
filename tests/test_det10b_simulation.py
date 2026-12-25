from tools.det10b_simulation import simulate
def test_sim():
    r=simulate(trials=30)
    assert set("ABCDEF")<=set(r)
    for a in "ABCDEF": assert 0<=r[a]["detection"]<=1
