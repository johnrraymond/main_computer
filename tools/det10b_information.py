"""Elementary information acquisition: authenticity telescoping, epistemic held-out."""
import math,random,statistics
from tools.det10b import predictive_improvement_bits

def authenticity_bits(prior_p,posterior_p,truth):
    # K = log2 P_post(c)/P_prior(c)
    def prob(p): return p if truth else 1-p
    return math.log2(prob(posterior_p)/prob(prior_p))

def epistemic_experiment(seed=42,true_sigma=0.15,initial_sigma=0.05,n_learn=200,n_qual=500):
    rng=random.Random(seed)
    learn=[rng.gauss(0,true_sigma) for _ in range(n_learn)]
    learned_sigma=statistics.pstdev(learn)
    qual=[rng.gauss(0,true_sigma) for _ in range(n_qual)]
    def dens(x,s): return math.exp(-x*x/(2*s*s))/(s*math.sqrt(2*math.pi))
    improvement=sum(predictive_improvement_bits(dens(y,learned_sigma),dens(y,initial_sigma)) for y in qual)/n_qual
    degraded=sum(predictive_improvement_bits(dens(y,initial_sigma),dens(y,learned_sigma)) for y in qual)/n_qual
    return {"learned_sigma":learned_sigma,"improvement_bits":improvement,"degraded_bits":degraded}
