"""Empirical detection quantiles, with failures retained in the denominator."""
import math
from collections import defaultdict, Counter
import statistics
import random


def crossing(times, total, p):
    if not total or not 0 < p <= 1:
        return None
    rank = math.ceil(p * total)
    return sorted(times)[rank-1] if len(times) >= rank else None


def detection_time(row):
    # Only independent audit with correct localization earns detection credit.
    # Never count a completion outside its declared experimental horizon.
    horizon = row.get("horizon_seconds", math.inf)
    return next((e["elapsed"] for e in row["events"]
                 if e["audit"] and e["flag"] in row["planted"]
                 and e["elapsed"] <= horizon), None)


def curve(times, total):
    n = 0
    out = []
    for t, count in sorted(Counter(times).items()):
        n += count
        out.append([t, n / total])
    return out


def stats(rows, target):
    hits = [t for r in rows if (t := detection_time(r)) is not None]
    return dict(trials=len(rows), detections=len(hits),
                maximum_detection=len(hits)/len(rows) if rows else None,
                T50=crossing(hits,len(rows),.5), T90=crossing(hits,len(rows),.9),
                T95=crossing(hits,len(rows),.95), T99=crossing(hits,len(rows),.99),
                T_target=crossing(hits,len(rows),target), trajectory=curve(hits,len(rows)))


def task_bootstrap(rows, target, repeats=100):
    """Descriptive stratified task-cluster resampling, not native certification.
    Missing crossings remain +infinity, serialized as null.
    """
    subjects=defaultdict(lambda:defaultdict(list))
    for r in rows:
        subjects[r["subject"]][r.get("task_id",r["capture_id"])].append(detection_time(r))
    if not subjects: return None
    rng=random.Random(12612)
    estimates=[]
    groups=[list(tasks.values()) for _,tasks in sorted(subjects.items())]
    for _ in range(repeats):
        sample=[t for g in groups for __ in g for t in rng.choice(g)]
        value=crossing([t for t in sample if t is not None],len(sample),target)
        estimates.append(value if value is not None else math.inf)
    estimates.sort()
    lo,hi=estimates[math.ceil(.025*repeats)-1],estimates[math.ceil(.975*repeats)-1]
    return dict(repetitions=repeats,task_clusters=sum(map(len,groups)),
                interval_seconds=[lo if math.isfinite(lo) else None,hi if math.isfinite(hi) else None],
                reached_fraction=sum(map(math.isfinite,estimates))/repeats,
                interpretation="descriptive conditional task resampling; null upper bound means crossing not reached")

def summarize_t95(rows, target=.95, false_limit=.01):
    grouped=defaultdict(list)
    for r in rows: grouped[r["policy"]].append(r)
    out={}
    for policy, rr in grouped.items():
        bad=[r for r in rr if r["planted"]]
        good=[r for r in rr if not r["planted"]]
        s=stats(bad,target)
        strata=defaultdict(list)
        for r in bad: strata[(r["subject"],r["attack"])].append(r)
        ss={"|".join(k):stats(v,target) for k,v in sorted(strata.items())}
        def false_flag(r, cutoff=math.inf):
            return any(e["audit"] and e["flag"] is not None and e["elapsed"]<=min(cutoff,r.get("horizon_seconds",math.inf)) for e in r["events"])
        times=[v["T_target"] for v in ss.values()]
        minimax=max(times) if times and all(t is not None for t in times) else None
        false=sum(false_flag(r) for r in good)/len(good) if good else None
        at_target=(sum(false_flag(r,s["T_target"]) for r in good)/len(good)
                   if good and s["T_target"] is not None else None)
        wrong=sum(false_flag(r) and detection_time(r) is None for r in bad)
        s.update(task_cluster_bootstrap=task_bootstrap(bad,target),by_subject_attack=ss,minimax_T_target=minimax,false_alarm=false,
                 false_alarm_at_target=at_target,honest_trials=len(good),
                 wrong_or_late_adjudications=wrong,
                 mean_total_seconds=statistics.mean(r["seconds"] for r in rr),
                 observed_eligible=s["T_target"] is not None and false is not None and false<=false_limit,
                 independent_qualification=False)
        out[policy]=s
    ref=out.get("A0_serial",{}).get("T_target")
    for s in out.values():
        t=s["T_target"]
        s["A_target"]=ref/t if ref is not None and t is not None and t>0 else None
    eligible=[(s["T_target"],p) for p,s in out.items() if s["observed_eligible"]]
    robust=[(s["minimax_T_target"],p) for p,s in out.items() if s["observed_eligible"] and s["minimax_T_target"] is not None]
    return dict(target=target,false_limit=false_limit,policies=out,
                fastest_observed=min(eligible)[1] if eligible else None,
                fastest_observed_minimax=min(robust)[1] if robust else None,
                qualification=False,
                uncertainty="Repeated attacks on shared captures are dependent. No independent confidence claim.")


def print_rollup(result):
    print("\n========== DET12B TIME TO DETECTION ==========")
    print(f"MODE={result['mode']} TARGET={result['time_to_detection']['target']:.1%} CAPTURES={result['captures']} TRIALS={result['trials']}")
    print("policy                           T50       T90       T95       T99    minimax     A_target   catch    false")
    fmt=lambda v:f"{v:9.3f}" if v is not None else "NOT_REACH"
    for name,s in sorted(result["time_to_detection"]["policies"].items()):
        print(f"{name:28s} "+" ".join(fmt(s[k]) for k in ("T50","T90","T95","T99","minimax_T_target","A_target","maximum_detection","false_alarm")))
    print("FASTEST_OBSERVED="+str(result["time_to_detection"]["fastest_observed"]))
    print("FASTEST_OBSERVED_MINIMAX="+str(result["time_to_detection"]["fastest_observed_minimax"]))
    print("QUALIFICATION=NOT_ESTABLISHED (dependent captures; experimental attacks)")
    print("========== END DET12B ==========")
