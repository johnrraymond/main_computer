from tools.det11_native import reconstruct,ledger
def test_reconstruct():
    N,C,D=reconstruct(-2.0,-1.9,-1.7)
    assert abs(N-0.1)<1e-12 and abs(C-0.3)<1e-12 and abs(D-0.2)<1e-12
def test_ledger_reconciles():
    l=ledger({"H":0.5,"C":0.5},{"H":0.2,"C":0.8},"H")
    assert abs(l["observation_bits"]+l["investigation_bits"]-l["total_bits"])<1e-12
    assert l["observation_bits"]<0

def test_paired_policies_isolation():
    from tools.det11_native import paired_policies
    recs=[{"D":0.01,"cause":"ordinary"},{"D":0.5,"cause":"counterfeit"}]
    r=paired_policies(recs,[0.01,0.02,0.03],budget=1)
    assert r["surprise"]["chosen"]==[1]
    # changing evaluator label must not change selection
    recs[1]["cause"]="ordinary"
    assert paired_policies(recs,[0.01,0.02,0.03],budget=1)["surprise"]["chosen"]==[1]

def test_learning_signed():
    from tools.det11_native import predictive_improvement_bits,learn_sigma
    import random
    rng=random.Random(1); train=[rng.gauss(0,0.15) for _ in range(200)]
    held=[rng.gauss(0,0.15) for _ in range(200)]
    s=learn_sigma(train)
    assert predictive_improvement_bits(s,0.05,held)>0
    assert predictive_improvement_bits(0.05,s,held)<0
