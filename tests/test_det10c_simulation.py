from tools.det10c_simulation import simulate,world,run_policy
import random
def test_paired():
    r=simulate(100)
    assert "total_bits" in r["surprise"] and "observation_bits" in r["random"]
def test_reconstruction():
    locs=world(random.Random(1))
    x=run_policy(locs,"surprise",random.Random(1))
    assert abs((x["C"]-x["N"]))<10

def test_selected_posterior_oracle():
    from tools.det10c_simulation import selected_posterior
    assert selected_posterior(0.1,0.5)["numerical"]==0
    assert selected_posterior(0.4,0.5)["ordinary"]==0
    assert selected_posterior(0.1,0)["ordinary"]==1
    assert selected_posterior(0.4,0)["numerical"]==1
    assert abs(selected_posterior(0.15,1)["counterfeit"]-0.05)<1e-12
