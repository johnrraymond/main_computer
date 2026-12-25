"""Single complete discovery cycle using qualified v617 primitives."""
import math,random,statistics
from tools.det10b import tail_surprise,surprise_bits
from tools.det10b_information import authenticity_bits

def run_cycle(seed=42,n=512,batch=8,counterfeit=True,epsilon=0.1):
    rng=random.Random(seed)
    sigma=0.05+0.10*(1-math.exp(-batch/4))
    prior=sorted(abs(rng.gauss(0,sigma)) for _ in range(2000))
    u_c=[0.0]*n
    if counterfeit:
        for _ in range(max(1,int(n*0.05))): u_c[rng.randrange(n)]+=0.3
    candidates=[]; time_s=0.0; pos=0; accumulator=0.0
    expected=1/math.log(2)  # bits
    while pos<n and accumulator<8:
        chunk=list(range(pos,min(n,pos+batch))); pos+=len(chunk)
        time_s+=0.02+len(chunk)*0.002
        for i in chunk:
            d=u_c[i]-rng.gauss(0,sigma)
            _,q=tail_surprise(d,prior); s=surprise_bits(q)
            accumulator=max(0,accumulator+s-expected); candidates.append((s,i))
    # select surprising or random
    if rng.random()<epsilon: s,i=rng.choice(candidates)
    else: s,i=max(candidates)
    # investigate: trusted reference separates U_N and U_C
    time_s+=0.05
    u_n=rng.gauss(0,0.02); truth=u_c[i]>0.15
    posterior=0.99 if truth else 0.4
    k_auth=authenticity_bits(0.5,posterior,counterfeit)
    # epistemic: learn sigma from verified numerical observations, held-out score
    learn=[rng.gauss(0,sigma) for _ in range(200)]
    learned=statistics.pstdev(learn)
    qual=[rng.gauss(0,sigma) for _ in range(500)]
    def dens(x,sg): return math.exp(-x*x/(2*sg*sg))/(sg*math.sqrt(2*math.pi))
    k_epi=sum(math.log2(dens(y,learned)/dens(y,0.05)) for y in qual)/len(qual)
    return {"surprise_bits":s,"investigated":i,"truth":truth,
            "authenticity_bits":k_auth,"epistemic_bits_per_obs":k_epi,
            "time_s":time_s,"auth_bits_per_second":k_auth/time_s,"epi_bits_per_obs_per_second":k_epi/time_s}
if __name__=="__main__":
    print(run_cycle())

def compare_policies(trials=200):
    out={}
    for name,eps in (("random",1.0),("surprise",0.0)):
        rows=[run_cycle(seed=1000+t,epsilon=eps,counterfeit=(t%2==0)) for t in range(trials)]
        out[name]={"auth_bits":sum(r["authenticity_bits"] for r in rows)/trials,
                   "epi_bits":sum(r["epistemic_bits_per_obs"] for r in rows)/trials,
                   "time_s":sum(r["time_s"] for r in rows)/trials}
    return out
