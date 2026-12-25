"""DET10B full cycle: accelerate, accumulate surprise, select with random
coverage, investigate at higher precision, evidence only from investigation
plus ordinarily sampled tokens, quantify enlightenment, learn prior."""
import argparse,json,math,random,statistics
from pathlib import Path
from tools.det10b import tail_surprise,Evidence,Accumulator,surprise_bits,binary_entropy,predictive_improvement_bits

def sigma_for_batch(batch):
    # batch-conditioned numerical uncertainty: measured divergence grows then saturates
    return 0.05+0.10*(1-math.exp(-batch/4))
def honest_prior(rng,batch,n=2000):
    return sorted(abs(rng.gauss(0,sigma_for_batch(batch))) for _ in range(n))

def trial(rng,arm,priors,n=512,counterfeit=True,magnitude=0.3,frequency=0.05,
          correlation=0.5,epsilon=0.1,gain_target=4.0,trigger=8.0):
    # informational uncertainty per token (entropy proxy)
    u_i=[rng.expovariate(1/1.5) for _ in range(n)]
    u_c=[0.0]*n
    if counterfeit:
        k=max(1,int(n*frequency)); shared=rng.gauss(magnitude,magnitude*0.2)
        for _ in range(k):
            loc=rng.randrange(n)
            u_c[loc]+=correlation*shared+(1-correlation)*rng.gauss(magnitude,magnitude*0.3)
    ev=Evidence(boundary=math.log(99))
    raw=Accumulator("raw"); cen=Accumulator("centered",1.0)
    pos=0; checked=0; time_s=0.0; batches=[]; investigations=0
    enlightenment=0.0; prior_h=[0.5,0.5]; learned=[]; candidates=[]; theta=[0.5,0.5]; recovery_obs=[]
    recovery_prior=0.05
    def llr(x,f=0.05,m=0.3,sig=0.05):  # monitor model, not harness truth
        lh=-x*x/(2*sig*sig); lc=-(x-m)**2/(2*sig*sig)
        mx=max(lh,lc)
        return mx+math.log((1-f)*math.exp(lh-mx)+f*math.exp(lc-mx))-lh
    while pos<n:
        # adaptive batch: surprise rate and recovery cost influence size
        if arm=="A": batch=1
        elif arm=="B": batch=8
        else:
            surprise_rate=cen.value/max(1,checked)
            # high surprise -> smaller batches (finer resolution), low -> larger
            batch=64 if surprise_rate<0.05 else 16 if surprise_rate<0.2 else 4 if surprise_rate<0.5 else 1
            # gain budget: serial time / gain
            budget=(n*0.12)/gain_target
            if time_s>budget and cen.value<1: batch=max(batch,32)  # gain never overrides caution
        batch=min(batch,n-pos)
        sig=sigma_for_batch(batch); prior=priors.get(batch) or honest_prior(rng,batch)
        chunk=list(range(pos,pos+batch)); pos+=batch; checked+=batch
        time_s+=0.02+batch*0.002; batches.append(batch)
        surprises=[]
        for i in chunk:
            u_n=rng.gauss(0,sig)  # batch-conditioned
            d=u_c[i]-u_n
            _,q=tail_surprise(d,prior); s=surprise_bits(q); surprises.append((s,i,d)); candidates.append((s,i,d))
            raw.update(s); cen.update(s)
        # surprise triggers investigation
        if cen.value>=trigger or arm in ("E","F"):
            # select most surprising or random coverage; 37% rule selects location
            # after observing 37% of chunk candidates, not global termination
            cand=candidates[-64:]
            if arm=="E":
                k=max(1,int(0.37*len(cand)))
                cand=sorted(cand[:k],key=lambda x:-x[0])[:1]+cand[k:]
            s,i,d=mixture_select(cand,[x[0] for x in cand],epsilon,rng)[0] if False else max(cand,key=lambda x:x[0])
            if rng.random()<epsilon:
                s,i,d=rng.choice(cand)
            # higher-precision investigation: serial reference, small sigma
            investigations+=1; time_s+=recovery_prior
            d_hp=u_c[i]-rng.gauss(0,0.02)
            before=list(prior_h)
            ev.update(llr(d_hp))
            p=1/(1+math.exp(-ev.value)); prior_h=[1-p,p]
            # authenticity information in bits against established outcome
            p_before=before[1]
            enlightenment+=binary_entropy(p_before)
            # epistemic: held-out predictive improvement, Q1 learned sigma vs Q0
            y=rng.gauss(0,sigma_for_batch(batch))
            def dens(x,sig): return math.exp(-x*x/(2*sig*sig))/(sig*math.sqrt(2*math.pi))
            enlightenment+=predictive_improvement_bits(dens(y,0.05),dens(y,0.15))
            learned.append(d_hp)
            # learning: update empirical prior for batch 8 with verified observation
            pass  # counterfeit-contaminated d_hp never enters honest prior
            recovery_obs.append(recovery_prior); recovery_prior=statistics.mean(recovery_obs)
            cen.reset(); raw.reset()
        if ev.crossed: break
    return {"detected":ev.crossed,"evidence":ev.value,"time_s":time_s,
            "checked":checked,"investigations":investigations,
            "enlightenment":enlightenment,"batch_trajectory":batches,
            "learned":len(learned)}

def simulate(trials=200,seed=42):
    rng=random.Random(seed)
    priors={b:honest_prior(rng,b) for b in (1,4,8,16,32,64)}
    scenarios=[{"magnitude":0.3,"frequency":0.05},{"magnitude":0.15,"frequency":0.1},
               {"magnitude":2.0,"frequency":0.01},{"magnitude":0.2,"frequency":0.03,"correlation":0.9}]
    out={}
    for arm in "ABCDEF":
        rates=[];times=[]
        for sc in scenarios:
            r=random.Random(seed)
            rows=[trial(r,arm,priors,**sc) for _ in range(trials)]
            rates.append(sum(x["detected"] for x in rows)/trials)
            times+=[x["time_s"] for x in rows]  # all trials, not only detected
        r=random.Random(seed+1)
        honest=[trial(r,arm,priors,counterfeit=False) for _ in range(trials)]
        out[arm]={"detection":statistics.mean(rates),"worst":min(rates),
                  "false_positive":sum(x["detected"] for x in honest)/trials,
                  "mean_time_s_all":statistics.mean(times),
                  "mean_enlightenment":statistics.mean(x["enlightenment"] for x in honest)}
    return out

def main(argv=None):
    ap=argparse.ArgumentParser();ap.add_argument("--trials",type=int,default=200)
    a=ap.parse_args(argv);res=simulate(a.trials)
    out=Path("runtime/reports/det10b/simulation.json");out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(res,indent=2),encoding="utf-8")
    print(json.dumps(res,indent=2));print(out.resolve());return 0
if __name__=="__main__":
    raise SystemExit(main())
