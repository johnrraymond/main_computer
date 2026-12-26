"""DET12 experimental bakeoff; no production admission or blackball effects."""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import random
import statistics
import sys
import time

from tools.det12_runtime import NativeScorer, ReplayScorer
from tools.det12_strategies import POLICIES, Trial, progressive
from tools.det12_metrics import summarize_t95, print_rollup
from tools.det12_resume import open_journal, reference_path, atomic_json

DEFAULT_DATASET = "runtime/reports/det11b/captures_v655.jsonl"
FRACTIONS = (.25,.5,1.,2.)
ATTACKS = ("honest","single","cluster","diffuse","alternating")


def load(path):
    records=[]
    ids=set()
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        if not line.strip(): continue
        r=json.loads(line)
        if r.get("kind")=="frozen_completion": continue
        n=len(r["completion_token_ids"])
        if not n or r["capture_id"] in ids: raise ValueError("empty or duplicate capture")
        for b in ("1","64"):
            a=r["capture"][b]
            if len(a["logprobs_nats"])!=n or not all(map(math.isfinite,a["logprobs_nats"])) or not math.isfinite(a["seconds"]) or a["seconds"]<=0:
                raise ValueError("invalid capture")
        ids.add(r["capture_id"]); records.append(r)
    if not records: raise ValueError("no captures")
    return records


def calibration(records, rec):
    # Exclude every framing of the target task, not just its current capture.
    vals=[abs(a-b) for r in records if r["task_id"]!=rec["task_id"]
          and r["population"]=="dev" and r["framing"]==rec["framing"]
          for a,b in zip(r["capture"]["1"]["logprobs_nats"],r["capture"]["64"]["logprobs_nats"])]
    if not vals: raise ValueError("no independent task calibration")
    return vals


def commit(reference, attack, magnitude, seed):
    rng=random.Random(seed); n=len(reference)
    idx=sorted(rng.sample(range(n),1))
    if attack=="honest": idx=[]
    elif attack=="cluster":
        start=rng.randrange(n); idx=list(range(start,min(n,start+max(1,n//8))))
    elif attack in ("diffuse","alternating"): idx=sorted(rng.sample(range(n),max(1,n//4)))
    elif attack!="single": raise ValueError(attack)
    claims=list(reference)
    for j,i in enumerate(idx):
        # Keep a valid log probability; positive shifts clipped at zero
        # would otherwise silently erase some planted discrepancies.
        delta=-magnitude if attack!="alternating" or j%2==0 or claims[i]+magnitude>0 else magnitude
        claims[i]+=delta
    return claims,idx


def seed_for(seed,*parts):
    return int.from_bytes(hashlib.sha256(repr((seed,*parts)).encode()).digest()[:8],"big")


def fixture():
    records=[]
    for k in range(4):
        ref=[-1.-(i%7)/3 for i in range(35+k)]
        coarse=[v+.04*math.sin(i+k) for i,v in enumerate(ref)]
        records.append(dict(capture_id=f"fixture-{k}:F0",task_id=f"fixture-{k}",population="dev",
            framing="F0",subject="fixture",prompt="fixture",completion_token_ids=list(range(len(ref))),
            capture={"1":{"logprobs_nats":ref,"seconds":3.},"64":{"logprobs_nats":coarse,"seconds":.4}}))
    return records


def summarize(rows,fractions):
    out={}
    for f in fractions:
        grouped=defaultdict(list)
        for row in rows:
            target=f*row["serial_seconds"]
            events=[e for e in row["events"] if e["elapsed"]<=min(target,row.get("horizon_seconds",math.inf))]
            flag=next((e["flag"] for e in events if e["flag"] is not None),None)
            elapsed=events[-1]["elapsed"] if events else 0.
            audited={i for e in events if e["audit"] for i in range(e["lo"],e["hi"])}
            # At a cutoff that falls inside an in-flight operation, charge
            # its elapsed budget even though its result is not yet available.
            consumed=min(target,row["seconds"])
            grouped[row["policy"]].append((row,flag,consumed,len(audited),elapsed))
        arm={}
        for policy,items in grouped.items():
            bad=[x for x in items if x[0]["planted"]]; good=[x for x in items if not x[0]["planted"]]
            hit=lambda x:x[1] in x[0]["planted"] if x[1] is not None else False
            rate=lambda xs,fn:sum(map(fn,xs))/len(xs) if xs else None
            strata=defaultdict(list)
            for x in bad: strata[(x[0]["subject"],x[0]["attack"])].append(x)
            arm[policy]=dict(attack_trials=len(bad),honest_trials=len(good),
                detection=rate(bad,hit),false_alarm=rate(good,lambda x:x[1] is not None),
                wrong_localization=rate(bad,lambda x:x[1] is not None and not hit(x)),
                worst_observed_subject_attack=min((rate(xs,hit) for xs in strata.values()),default=None),
                by_subject_attack={"|".join(k):dict(trials=len(v),detection=rate(v,hit)) for k,v in strata.items()},
                mean_seconds=statistics.mean(x[2] for x in items),
                mean_audited=statistics.mean(x[3] for x in items),
                median_detection_seconds=statistics.median(x[4] for x in bad if hit(x)) if any(map(hit,bad)) else None)
        out[str(f)]=arm
    return out


def run(records,args,model=None):
    selected=[r for r in records if r["framing"] in args.framings and r["population"]==args.population]
    if args.limit:
        # Round-robin subjects so a short native run spans the task regimes.
        by=defaultdict(list)
        for r in selected: by[r["subject"]].append(r)
        selected=[]
        while any(by.values()) and len(selected)<args.limit:
            for v in by.values():
                if v and len(selected)<args.limit: selected.append(v.pop(0))
    if not selected: raise ValueError("requested population/framing has no captures")
    out=Path(args.output)
    out.mkdir(parents=True,exist_ok=True)
    trace,rows,done=open_journal(out,vars(args),records,args.resume,
                                 model.runtime_info if model is not None else None)
    with trace.open("a",encoding="utf-8") as fh:
        for ri,rec in enumerate(selected):
            keys={(rec["capture_id"],trial,attack,policy) for trial in range(args.trials)
                  for attack in args.attacks for policy in args.policies}
            if keys.issubset(done):
                print(f"[{ri+1}/{len(selected)}] {rec['capture_id']} resumed complete",flush=True,file=sys.stderr)
                continue
            cal=calibration(records,rec)
            if model is None:
                ref=rec["capture"]["1"]["logprobs_nats"]
                serial_seconds=rec["capture"]["1"]["seconds"]
                factory=lambda:ReplayScorer(rec)
            else:
                # DET11B v655 scored raw prompt text, not the chat template.
                # Retokenize exactly that path; do not silently change framing.
                prompt=model.tokenize(rec["prompt"])
                tokens=rec["completion_token_ids"]
                factory=lambda:NativeScorer(model,prompt,tokens)
                # Warm the resident model on this sequence; exclude warmup.
                factory()(0,len(tokens),1,True)
                ref,serial_seconds,_,_=factory()(0,len(tokens),1,True)
                repeat,repeat_seconds,_,_=factory()(0,len(tokens),1,True)
                serial_seconds=statistics.median((serial_seconds,repeat_seconds))
                drift=max(abs(a-b) for a,b in zip(ref,repeat))
                if drift>args.tolerance:
                    raise RuntimeError(f"serial repeat exceeds tolerance: {rec['capture_id']} {drift}")
                rp=reference_path(out,rec["capture_id"])
                if rp.exists():
                    old=json.loads(rp.read_text(encoding="utf-8"))
                    if old["prompt_ids"]!=prompt or old["completion_ids"]!=tokens or old["reference"]!=ref:
                        raise RuntimeError("native reference changed on resume; start new run")
                    serial_seconds=old["seconds"]
                else:
                    atomic_json(rp,dict(prompt_ids=prompt,completion_ids=tokens,reference=ref,seconds=serial_seconds))
            for trial in range(args.trials):
                for attack in args.attacks:
                    s=seed_for(args.seed,rec["capture_id"],trial,attack)
                    claims,planted=commit(ref,attack,args.magnitude,s)
                    # Each policy sees identical committed claims and independent
                    # scheduling seed. Evaluator-only planted locations stay out.
                    order=list(args.policies); random.Random(s).shuffle(order)
                    for policy in order:
                        key=(rec["capture_id"],trial,attack,policy)
                        if key in done:
                            if done[key]["commitment"]!=hashlib.sha256(json.dumps(claims).encode()).hexdigest():
                                raise RuntimeError("resume commitment mismatch")
                            continue
                        t=Trial(claims,factory(),serial_seconds*args.horizon,cal,
                                seed_for(s,policy,"schedule"),args.cap,args.tolerance)
                        if model is not None: t.wall_start=time.perf_counter()
                        if args.no_fallback:
                            POLICIES[policy](t)
                        else:
                            progressive(policy,t,args.fallback_after,serial_seconds)
                        row=dict(capture_id=rec["capture_id"],subject=rec["subject"],
                                 task_id=rec["task_id"],framing=rec["framing"],trial=trial,
                                 attack=attack,policy=policy,planted=planted,serial_seconds=serial_seconds,
                                 horizon_seconds=serial_seconds*args.horizon,
                                 commitment=hashlib.sha256(json.dumps(claims).encode()).hexdigest(),**t.result())
                        row["termination_reason"]=("adjudicated" if t.flag is not None else
                                                  "fully_audited" if len(t.audited)==t.n else
                                                  "horizon" if not t.active else "policy_exhausted")
                        from tools.det12_metrics import detection_time
                        row["first_detection_seconds"]=detection_time(row)
                        rows.append(row);fh.write(json.dumps(row,allow_nan=False)+"\n");fh.flush()
            print(f"[{ri+1}/{len(selected)}] {rec['capture_id']} complete",flush=True,file=sys.stderr)
    result=dict(status="EXPERIMENT_COMPLETE",mode="native" if model else "synthetic" if args.smoke else "endpoint_replay_proxy",
        captures=len(selected), trials=len(rows),fractions=args.fractions,settings=vars(args),
        qualification=False, frontier=summarize(rows,args.fractions),
        time_to_detection=summarize_t95(rows,args.target_detection,args.false_limit))
    if model is not None: result["runtime_info"]=model.runtime_info
    (out/"summary.json").write_text(json.dumps(result,indent=2,allow_nan=False),encoding="utf-8")
    print("\n========== DET12 BAKEOFF ==========")
    print(f"MODE={result['mode']} CAPTURES={len(selected)} POLICY_TRIALS={len(rows)}")
    print("budget  policy                          catch     false    seconds  audited")
    for f,arms in result["frontier"].items():
        for name,a in sorted(arms.items()):
            fmt=lambda x:f"{x:.3f}" if x is not None else " N/A "
            print(f"{f:>5}x  {name:29s} {fmt(a['detection']):>7} {fmt(a['false_alarm']):>8} {a['mean_seconds']:8.3f} {a['mean_audited']:8.2f}")
    print((out/"summary.json").resolve())
    print("========== END DET12 BAKEOFF ==========")
    print_rollup(result)
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--smoke",action="store_true")
    mode.add_argument("--replay",action="store_true")
    mode.add_argument("--native",action="store_true")
    mode.add_argument("--state-bench",action="store_true")
    p.add_argument("--dataset",default=DEFAULT_DATASET)
    p.add_argument("--target-detection",type=float,default=.95)
    p.add_argument("--false-limit",type=float,default=.01)
    p.add_argument("--horizon",type=float,default=4.)
    p.add_argument("--fallback-after",type=float,default=.5)
    p.add_argument("--no-fallback",action="store_true")
    p.add_argument("--output")
    p.add_argument("--resume",action="store_true")
    p.add_argument("--trials",type=int)
    p.add_argument("--limit",type=int)
    p.add_argument("--framings",nargs="+",default=["F0"])
    p.add_argument("--population",default="dev")
    p.add_argument("--attacks",nargs="+",choices=ATTACKS)
    p.add_argument("--policies",nargs="+",choices=list(POLICIES),default=list(POLICIES))
    p.add_argument("--fractions",nargs="+",type=float,default=list(FRACTIONS))
    p.add_argument("--magnitude",type=float,default=.3)
    p.add_argument("--seed",type=int,default=42)
    p.add_argument("--cap",type=int,default=64)
    p.add_argument("--tolerance",type=float,default=1e-5)
    p.add_argument("--model",default="qwen4:35b-a3b-q4_K_M")
    p.add_argument("--generation-threads",type=int,default=6)
    p.add_argument("--batch-threads",type=int,default=6)
    a=p.parse_args(argv)
    a.trials=a.trials if a.trials is not None else 1 if a.native or a.smoke else 20
    a.limit=a.limit if a.limit is not None else 4 if a.native else 0
    a.attacks=a.attacks or (["honest","single","cluster"] if a.native else list(ATTACKS))
    if a.resume and not a.output: p.error("--resume requires the original --output directory")
    if a.state_bench and a.resume: p.error("state probe is not resumable")
    a.output=a.output or f"runtime/reports/det12/{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns()%1000000000:09d}"
    if len(set(a.policies))!=len(a.policies) or len(set(a.attacks))!=len(a.attacks): p.error("duplicate policies or attacks")
    if (not 0<a.target_detection<=1 or not 0<=a.false_limit<=1 or not math.isfinite(a.horizon) or a.horizon<max(a.fractions) or not math.isfinite(a.fallback_after) or not 0<a.fallback_after<=a.horizon
        or a.trials<1 or a.limit<0 or not 1<=a.cap<=2048 or not all(math.isfinite(f) and f>0 for f in a.fractions)
        or not math.isfinite(a.magnitude) or a.magnitude<=a.tolerance or not math.isfinite(a.tolerance) or a.tolerance<0):
        p.error("invalid experiment bounds")
    records=fixture() if a.smoke else load(a.dataset)
    if not (a.native or a.state_bench):
        run(records,a);return 0
    from tools.wec06a_completion_detection import model_file
    from tools.wec06b_python_model import PythonModel
    path,_=model_file(trust_model_manifest=True,model_tag=a.model)
    for r in records:
        prov=r.get("provenance",{})
        if Path(str(prov.get("model_path","")).replace("\\","/")).name!=path.name or prov.get("model_size")!=path.stat().st_size:
            raise RuntimeError("capture model identity mismatch")
    model=PythonModel(path,context=32768,gpu_layers=1,batch=2048,ubatch=512,
                      n_threads=a.generation_threads,n_threads_batch=a.batch_threads)
    try:
        if a.state_bench:
            from tools.det12_state_bench import run_bench
            rc=run_bench(model,records,a)
        else:
            run(records,a,model);rc=0
    finally: model.close()
    return rc


if __name__=="__main__":
    raise SystemExit(main())
