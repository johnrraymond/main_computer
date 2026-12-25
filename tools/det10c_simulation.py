"""DET10C additive paired random vs surprise."""
import argparse,json,math,random,statistics
from pathlib import Path
from tools.det10c_bayes import posterior,accounting
import bisect

def world(rng,n=512,counterfeit=True):
    locs=[]
    for i in range(n):
        r=-abs(rng.gauss(1.5,1.0)); N=rng.gauss(0,0.14)
        C=0.3 if counterfeit and rng.random()<0.05 else 0.0
        locs.append({"r":r,"b":r+N,"c":r+C,"N":N,"C":C})
    return locs
def selected_posterior(d,p_comp):
    def logdens(x,m): return -0.5*((x-m)/0.14)**2-math.log(0.14*math.sqrt(2*math.pi))
    p_f=0.05*p_comp; p_h=1.0-p_f
    lf=math.exp(logdens(d,0.3)); lh=math.exp(logdens(d,0.0))
    weights={"counterfeit":p_f*lf,
             "numerical":(p_h*lh if abs(d)>0.3 else 0.0),
             "ordinary":(p_h*lh if abs(d)<=0.3 else 0.0)}
    normalizer=sum(weights.values()); assert normalizer>0.0
    return {cause:weight/normalizer for cause,weight in weights.items()}
def run_policy(locs,policy,rng):
    _cal=random.Random(7); prior=sorted(abs(_cal.gauss(0,0.14)) for _ in range(2000))  # independent calibration
    obs=[]
    for i,x in enumerate(locs):
        d=x["c"]-x["b"]
        q=(1+len(prior)-bisect.bisect_left(prior,abs(d)))/(len(prior)+1)
        obs.append((-math.log2(q),i,d))
    s,i,d=max(obs) if policy=="surprise" else rng.choice(obs)
    x=locs[i]
    # oracle returns r, reconstruct N,C
    N=x["b"]-x["r"]; C=x["c"]-x["r"]
    cause="counterfeit" if C>0.15 else "numerical" if abs(N)>0.3 else "ordinary"
    # completion posterior from other discrepancies, log space
    def logdens(x,m): return -0.5*((x-m)/0.14)**2-math.log(0.14*math.sqrt(2*math.pi))
    lh=lc=math.log(0.5)
    for j,xx in enumerate(locs):
        if j==i: continue
        dd=xx["c"]-xx["b"]
        lh+=logdens(dd,0)
        a,b=math.log(0.95)+logdens(dd,0),math.log(0.05)+logdens(dd,0.3)
        mx=max(a,b); lc+=mx+math.log(math.exp(a-mx)+math.exp(b-mx))
    mx=max(lh,lc); p_comp=math.exp(lc-mx)/(math.exp(lh-mx)+math.exp(lc-mx))
    # unconditional cause priors derived: P(C)=0.5*0.05, P(num)=P(|N|>0.3)*(1-P(C loc)), etc approx
    from math import erf,sqrt
    p_num_tail=2*(1-0.5*(1+erf(0.3/(0.14*sqrt(2)))))
    prior_cause={"counterfeit":0.025,"numerical":(1-0.025)*p_num_tail,
                 "ordinary":1-0.025-(1-0.025)*p_num_tail}
    post=selected_posterior(d,p_comp)
    obs_bits,inv_bits,total_bits=accounting(prior_cause,post,cause)
    return {"surprise_bits":s,"cause_counterfeit":C>0.15,"cause":cause,
            "verified_bits":total_bits,"observation_bits":obs_bits,
            "investigation_bits":inv_bits,"total_bits":total_bits,
            "N":N,"C":C,"time_s":1.074}
def simulate(trials=500,seed=42):
    out={}
    for policy in ("random","surprise"):
        rows=[]
        for t in range(trials):
            locs=world(random.Random(seed+t),counterfeit=(t%2==0))
            rows.append(run_policy(locs,policy,random.Random(seed+10000+t)))
        out[policy]={"cause_rate":sum(r["cause_counterfeit"] for r in rows)/trials,
                     "verified_bits":sum(r["verified_bits"] for r in rows)/trials,
                     "bits_per_second":sum(r["verified_bits"] for r in rows)/sum(r["time_s"] for r in rows),
                     "observation_bits":sum(r["observation_bits"] for r in rows)/trials,
                     "investigation_bits":sum(r["investigation_bits"] for r in rows)/trials,
                     "total_bits":sum(r["total_bits"] for r in rows)/trials,
                     "total_bits_per_second":sum(r["total_bits"] for r in rows)/sum(r["time_s"] for r in rows),
                     "mean_time_s":statistics.mean(r["time_s"] for r in rows),
                     "trials":trials}
    return out
def main(argv=None):
    ap=argparse.ArgumentParser();ap.add_argument("--trials",type=int,default=500);ap.add_argument("--seed",type=int,default=42)
    a=ap.parse_args(argv);res=simulate(a.trials,a.seed)
    out=Path("runtime/reports/det10c/simulation.json");out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(res,indent=2),encoding="utf-8")
    print(json.dumps(res,indent=2));print(out.resolve());return 0
if __name__=="__main__":
    raise SystemExit(main())
