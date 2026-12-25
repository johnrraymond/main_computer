"""Elementary: select surprising vs random, recompute, establish cause."""
import math,random
from tools.det10b import tail_surprise,surprise_bits
from tools.det10b_information import authenticity_bits

def trial(rng,policy,n=512,counterfeit=True):
    sigma=0.14
    prior=sorted(abs(rng.gauss(0,sigma)) for _ in range(2000))
    u_c=[0.3 if counterfeit and rng.random()<0.05 else 0.0 for _ in range(n)]
    obs=[]
    for i in range(n):
        d=u_c[i]-rng.gauss(0,sigma)
        _,q=tail_surprise(d,prior); obs.append((surprise_bits(q),i,d))
    s,i,d=max(obs) if policy=="surprise" else rng.choice(obs)
    # reference recompute establishes U_C at location
    cause_counterfeit=u_c[i]>0.15
    # posterior from likelihood ratio of observed d, monitor model
    def dens(x,m): return math.exp(-(x-m)**2/(2*sigma**2))
    lr=dens(d,0.3)/dens(d,0.0)
    posterior=lr/(1+lr)
    k=authenticity_bits(0.5,posterior,counterfeit)
    return {"surprise_bits":s,"cause_counterfeit":cause_counterfeit,
            "authenticity_bits":k,"time_s":n*0.002+0.05}
def compare(trials=500):
    out={}
    for policy in ("random","surprise"):
        rng=random.Random(42)
        rows=[trial(rng,policy,counterfeit=(t%2==0)) for t in range(trials)]
        out[policy]={"auth_bits":sum(r["authenticity_bits"] for r in rows)/trials,
                     "cause_rate":sum(r["cause_counterfeit"] for r in rows)/trials,
                     "time_s":sum(r["time_s"] for r in rows)/trials}
    return out
if __name__=="__main__":
    print(compare())
