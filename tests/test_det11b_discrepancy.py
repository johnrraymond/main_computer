from tools.det11b_discrepancy import gen_history, run_arm, experiment, tail_surprise_bits
def test_three_eyes_identity():
    h = gen_history("sweep", 1.0, 200, 20, 42, None)
    assert all(abs(x["d"]-(x["u_c"]-x["u_n"])) < 1e-12 for x in h)
def test_surprise_depends_on_learned_scale():
    assert tail_surprise_bits(0.3, 0.03) > tail_surprise_bits(0.3, 0.25)
def test_paired_equal_budget():
    h = gen_history("sweep", 1.0, 2000, 20, 42, None)
    inv = {a: run_arm(h, a, 20)["investigations"] for a in ("global","tagged","random")}
    assert len(set(inv.values())) == 1
def test_all_four_arms_reported_no_hypothesis_assertion():
    r = experiment("sweep", rho=1.0, seeds=(42,))
    assert set(r["arms"]) == {"global","tagged","random","adaptive","adaptive_defended"}
    assert all("worst_worker_catch_rate" in v for v in r["arms"].values())
