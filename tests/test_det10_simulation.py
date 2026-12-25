from tools.det10_simulation import simulate,trial
import random
def test_arms_present():
    r=simulate(trials=20)
    assert set("ABCDEF")<=set(r)
    for a in "ABCDEF":
        assert 0<=r[a]["detection_probability"]<=1
def test_global_accumulation_detects_subthreshold():
    rng=random.Random(1)
    rows=[trial(rng,"D",magnitude=0.3,frequency=0.1) for _ in range(50)]
    assert sum(r["detected"] for r in rows)>25
