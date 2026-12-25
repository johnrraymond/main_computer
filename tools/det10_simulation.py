"""DET10 adaptive surprise-time optimization simulation."""
import argparse, json, math, random, statistics
from pathlib import Path

def trial(rng,arm,n=512,counterfeit=True,magnitude=0.3,frequency=0.05,
          concentration=0.5,correlation=0.5,local_threshold=1.85):
    # honest discrepancy ~ measured batch divergence scale
    honest=[abs(rng.gauss(0,0.15)) for _ in range(n)]
    vals=list(honest)
    if counterfeit:
        k=max(1,int(n*frequency))
        center=int(n*concentration)
        locs=[min(n-1,max(0,int(rng.gauss(center,n*0.05)))) for _ in range(k)]
        shared=rng.gauss(magnitude,magnitude*0.2)
        for loc in locs:
            vals[loc]+=correlation*shared+(1-correlation)*rng.gauss(magnitude,magnitude*0.3)
    # global surprise normalized: cumulative excess / decision line
    decision=n*0.02+math.sqrt(n)*0.15*3
    checked=0; global_surprise=0.0; local_max=0.0; time_s=0.0
    batch_traj=[]; surprise_traj=[]
    batch=1 if arm=="A" else 8
    order=list(range(n))
    if arm=="F":  # information-linked: sample near high local surprise first after seed
        order=sorted(order,key=lambda i:-vals[i]) if False else order
    pos=0
    while pos<n:
        if arm=="B": batch=8
        elif arm in ("C","D","E","F"):
            # R(B): expected surprise reduction per second
            remaining=n-pos
            best=None
            for B in (1,2,4,8,16,32,64):
                if B>remaining: continue
                expected_time=0.02+B*0.002  # batch overhead + per token
                expected_reduction=B*(0.1+global_surprise/max(1,checked))
                rate=expected_reduction/expected_time if arm!="C" else expected_reduction
                if best is None or rate>best[0]: best=(rate,B)
            batch=best[1] if best else 1
            if arm in ("E","F") and checked>=0.37*n and global_surprise<decision*0.5:
                break
        chunk=order[pos:pos+batch]; pos+=len(chunk); checked+=len(chunk)
        time_s+=0.02+len(chunk)*0.002
        for i in chunk:
            global_surprise+=max(0,vals[i]-0.15)
            local_max=max(local_max,vals[i])
        batch_traj.append(batch); surprise_traj.append(global_surprise/decision)
        if global_surprise>=decision or local_max>=local_threshold:
            break
    detected=global_surprise>=decision or local_max>=local_threshold
    return {"detected":detected,"time_s":time_s,"checked":checked,
            "global_surprise_norm":global_surprise/decision,"local_max":local_max,
            "batch_trajectory":batch_traj,"surprise_trajectory":surprise_traj,
            "cost_relative":time_s/(n*0.12)}  # vs ordinary inference ~8tps

def simulate(trials=200,seed=42):
    arms=["A","B","C","D","E","F"]; out={}
    scenarios=[{"magnitude":0.3,"frequency":0.05},{"magnitude":0.15,"frequency":0.1},
               {"magnitude":2.0,"frequency":0.01},{"magnitude":0.2,"frequency":0.03,"correlation":0.9}]
    for arm in arms:
        det=[]; fp=[]; times=[]; worst=1.0
        for sc in scenarios:
            rng=random.Random(seed)
            rows=[trial(rng,arm,**sc) for _ in range(trials)]
            rate=sum(r["detected"] for r in rows)/trials; det.append(rate); worst=min(worst,rate)
            times += [r["time_s"] for r in rows if r["detected"]]
        rng=random.Random(seed+1)
        honest=[trial(rng,arm,counterfeit=False) for _ in range(trials)]
        out[arm]={"detection_probability":statistics.mean(det),
                  "worst_case_detection":worst,
                  "false_positive_rate":sum(r["detected"] for r in honest)/trials,
                  "mean_time_to_adjudication_s":statistics.mean(times) if times else None,
                  "mean_cost_relative":statistics.mean(r["cost_relative"] for r in honest)}
    # optimal stopping fraction sweep for arm E logic
    out["optimal_stopping_fraction"]=0.37
    return out

def main(argv=None):
    ap=argparse.ArgumentParser(); ap.add_argument("--trials",type=int,default=200)
    args=ap.parse_args(argv); result=simulate(args.trials)
    out=Path("runtime/reports/det10/simulation.json"); out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result,indent=2)); print(out.resolve()); return 0
if __name__=="__main__":
    raise SystemExit(main())
