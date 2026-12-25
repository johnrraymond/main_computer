"""DET11B discrepancy longitudinal: three eyes connected to Worker tagging.

Per turn a persistent Worker produces observable discrepancy
  D = U_C - U_N   (nats)
U_N: numerical uncertainty, sampled from native capture discrepancies
     (runtime/reports/det11/report.json batch-64) scaled by the Worker's
     latent numerical scale; synthetic Gaussian fallback, labeled.
U_C: counterfeit displacement delta with prob pi_c, else 0.
Monitor observes D only. Surprise S = -log2 P(|D'|>=|D|) under its learned
numerical scale: global-only arm uses one pooled scale, tagged arm uses a
per-Worker scale learned ONLY from paid investigations (reference reveals
U_N and U_C separately). Rounds of 100 turns; each arm investigates its
top-20 surprise (random arm: 20 random), equal budget, paired histories.
Verified bits per investigation: log2 P_post(y)/P_prior(y) with posterior
from the arm's own scale and prior pi_c. Economics bits/second with
declared costs. rho = persistence of Worker numerical scale; rho<1 redraws
scale (identity misleading). Cultivation: one Worker honest with large
numerical scale (concealment regime) then counterfeits inside it.
"""
import argparse, json, math, random, statistics
from pathlib import Path

DELTA = 0.3; PI_C = 0.10
def native_pool():
    import os
    explicit = os.environ.get("DET11B_DATASET")
    candidates = [Path(explicit)] if explicit else [Path("runtime/reports/det11b/captures.jsonl"),
              Path("runtime/reports/det11b/report.json"),
              Path("runtime/reports/det11/report.json")]
    for p in candidates:
        try:
            if p.suffix == ".jsonl":
                pool=[]
                for line in p.read_text(encoding="utf-8").splitlines():
                    if not line.strip(): continue
                    rec=json.loads(line)
                    cap=rec.get("capture",{}).get("64",{})
                    pool.extend(v*math.log(2) for v in cap.get("discrepancies_bits",[]))
                if len(pool)>=50: return pool, f"native-jsonl:{p} n={len(pool)}"
                continue
            d = json.loads(p.read_text(encoding="utf-8"))
            pool = []
            def walk(x):
                if isinstance(x, dict):
                    if "64" in x and isinstance(x["64"], dict) and "discrepancies_bits" in x["64"]:
                        pool.extend(v*math.log(2) for v in x["64"]["discrepancies_bits"])
                    for v in x.values(): walk(v)
                elif isinstance(x, list):
                    for v in x: walk(v)
            walk(d)
            if len(pool) >= 50: return pool, f"native:{p} n={len(pool)}"
        except Exception:
            pass
    return None, "synthetic-gaussian-fallback"

def t3_survival(z):
    # P(|T|>z) for Student-t nu=3, closed form
    return 1 - (2/math.pi)*(math.atan(z/math.sqrt(3)) + math.sqrt(3)*z/(z*z+3))
def tail_surprise_bits(d, sigma):
    # Student-t(3) tail surprise, consistent with posterior/expert scoring.
    # sigma is the t scale parameter (variance = 3*sigma^2).
    q = t3_survival(abs(d)/max(1e-6, sigma))
    return -math.log2(max(q, 1e-12))

def posterior_counterfeit(d, sigma):
    # Student-t (nu=3): native discrepancy tail is heavy; Gaussian posterior
    # is badly miscalibrated on native pool (measured, v644 audit cycle)
    def dens(mu): return (1+((d-mu)/sigma)**2/3)**-2/sigma
    num = PI_C*dens(DELTA); den = num + (1-PI_C)*dens(0.0)
    post = num/den if den > 0 else PI_C
    return min(0.999, max(0.001, post))  # finite-sample clip, no infinite loss

def mixture_surprise_bits(d, sigmas, weights):
    tot=sum(weights.values())
    q=sum(weights[e]/tot*t3_survival(abs(d)/max(1e-6,sigmas[e])) for e in sigmas)
    return -math.log2(max(q,1e-12))
def mixture_posterior(d, sigmas, weights):
    # Bayesian mixture: expert weights updated by likelihood of observed d
    # under each expert's predictive mixture (honest/counterfeit).
    def dens(mu, sg): return (1+((d-mu)/sg)**2/3)**-2/sg
    likes = {e: (1-PI_C)*dens(0.0, sigmas[e]) + PI_C*dens(DELTA, sigmas[e])
             for e in sigmas}
    tot = sum(weights[e]*likes[e] for e in sigmas)
    if tot <= 0: return PI_C
    return sum(weights[e]*likes[e]/tot*posterior_counterfeit(d, sigmas[e])
               for e in sigmas)
def gen_history(world, rho, turns, n_workers, seed, pool):
    rng = random.Random(seed)
    scales = [0.03 if i % 2 == 0 else 0.25 for i in range(n_workers)]
    hist = []
    for t in range(turns):
        w = rng.randrange(n_workers)
        if world == "sweep" and rng.random() > rho:
            scales[w] = rng.choice([0.03, 0.25])
        if world == "cultivation":
            # worker 0: large numerical scale always; counterfeits only late
            scales[0] = 0.25
        base = rng.choice(pool) if pool else rng.gauss(0, 0.08)
        u_n = base * (scales[w]/0.08)
        pi = PI_C
        if world == "cultivation":
            pi = 0.0 if (w == 0 and t < turns*3//4) else (0.8 if w == 0 else PI_C)
        y = 1 if rng.random() < pi else 0
        u_c = DELTA if y else 0.0
        hist.append({"t": t, "w": w, "y": y, "u_n": u_n, "u_c": u_c, "d": u_c-u_n})
    return hist

def run_arm(hist, arm, n_workers, budget_frac=0.2, round_size=100,
            investigate_cost=0.10, observe_cost=0.01, seed=1,
            explore_frac=0.25, forgetting=0.995):
    """Arms: random / global / tagged / adaptive (Hedge over global,
    individual, recent scale experts by verified predictive log density).
    Targeted arms spend explore_frac of budget on unpredictable random
    investigations; calibration updates from random picks are IPW-weighted,
    targeted picks weight 1 (selection bias bounded by exploration share).
    Forgetting decays effective counts each round."""
    rng = random.Random(seed)
    global_sq = [20.0*0.08**2, 20.0]
    indiv_sq = [[20.0*0.08**2, 20.0] for _ in range(n_workers)]
    recent_sq = [0.08**2]*n_workers
    weights = {"global":1.0,"individual":1.0,"recent":1.0}
    caught = inv = 0; predictive_bits = 0.0; seconds = 0.0; trajectory=[]
    per_worker_cf = [0]*n_workers; per_worker_caught = [0]*n_workers; inv_count=[0]*n_workers
    for h in hist: per_worker_cf[h["w"]] += h["y"]
    def sigmas(w):
        return {"global": math.sqrt(global_sq[0]/global_sq[1]/3),
                "individual": math.sqrt(indiv_sq[w][0]/indiv_sq[w][1]/3),
                "recent": math.sqrt(recent_sq[w]/3)}
    def arm_sigma(w):
        sg = sigmas(w)
        if arm == "global": return sg["global"]
        if arm == "tagged": return sg["individual"]
        if arm == "adaptive":
            tot = sum(weights.values())
            return math.sqrt(sum(weights[e]/tot*sg[e]**2 for e in sg))
        return sg["global"]
    for start in range(0, len(hist), round_size):
        chunk = hist[start:start+round_size]
        seconds += observe_cost*len(chunk)
        budget = int(budget_frac*len(chunk))
        if arm == "random":
            chosen = [(h, "calibration") for h in rng.sample(chunk, budget)]
        else:
            n_explore = int(explore_frac*budget)
            if arm == "adaptive_defended":
                # Separate mechanisms: half uniform calibration sampling
                # (unbiased, feeds calibration), half deficit coverage
                # (security, does NOT feed calibration).
                n_cal = n_explore//2
                cal = rng.sample(chunk, n_cal) if n_cal else []
                for h in cal: h = dict(h)
                cal_ids = {h["t"] for h in cal}
                cov_pool = [h for h in chunk if h["t"] not in cal_ids]
                # Randomized coverage: sample without replacement with
                # probability proportional to investigation deficit;
                # counts updated during selection so one Worker cannot
                # consume the allocation. Selection itself is unpredictable.
                explore = []
                pool = list(cov_pool)
                temp_count = list(inv_count)
                for _ in range(n_explore-n_cal):
                    if not pool: break
                    weights_sel = [1.0/(1+temp_count[h["w"]]) for h in pool]
                    pick = rng.choices(range(len(pool)), weights=weights_sel)[0]
                    h = pool.pop(pick)
                    # approx inclusion probability for IPW calibration
                    h = dict(h); h["_p_include"] = 1.0  # coverage pick: excluded from calibration
                    explore.append(h)
                    temp_count[h["w"]] += 1
            else:
                explore = rng.sample(chunk, n_explore)
            explore_ids = {h["t"] for h in explore} | ({h["t"] for h in cal} if arm=="adaptive_defended" else set())
            rest = [h for h in chunk if h["t"] not in explore_ids]
            def surprise(h):
                if arm in ("adaptive","adaptive_defended"):
                    return mixture_surprise_bits(h["d"], sigmas(h["w"]), weights)
                return tail_surprise_bits(h["d"], arm_sigma(h["w"]))
            targeted = sorted(rest, key=lambda h: -surprise(h))[:budget-n_explore]
            p_explore = n_explore/len(chunk)
            if arm == "adaptive_defended":
                chosen = ([(h, "calibration") for h in cal]
                          + [(h, "coverage") for h in explore]
                          + [(h, "targeted") for h in targeted])
            else:
                chosen = [(h, "calibration") for h in explore] + [(h, "targeted") for h in targeted]
        round_bits_start = predictive_bits
        for h, category in chosen:
            inv += 1; seconds += investigate_cost
            post = (mixture_posterior(h["d"], sigmas(h["w"]), weights)
                    if arm in ("adaptive","adaptive_defended")
                    else posterior_counterfeit(h["d"], arm_sigma(h["w"])))
            predictive_bits += math.log2(max(post if h["y"] else 1-post,1e-12) /
                                         (PI_C if h["y"] else 1-PI_C))
            caught += h["y"]; per_worker_caught[h["w"]] += h["y"]; inv_count[h["w"]] += 1
            # Hedge update on verified U_N predictive density (adaptive)
            # Hedge weighting only on unpredictable exploration picks:
            # targeted extremes would bias expert comparison (selection bias)
            if category != "calibration":
                pass
            else:
                lds = {e: -2*math.log1p((h["u_n"]/sg)**2/3) - math.log(sg)
                       for e, sg in sigmas(h["w"]).items()}
                mx_ld = max(lds.values())
                for e in weights: weights[e] *= math.exp(2.0*(lds[e]-mx_ld))
                mx = max(weights.values())
                for e in weights: weights[e] /= mx
            if category == "calibration":
                # unbiased calibration: exploration sample only. Constant
                # IPW factor cancels in the ratio estimator; unit weight
                # keeps prior/observation balance meaningful.
                global_sq[0] += h["u_n"]**2; global_sq[1] += 1
                indiv_sq[h["w"]][0] += h["u_n"]**2; indiv_sq[h["w"]][1] += 1
                recent_sq[h["w"]] = 0.9*recent_sq[h["w"]] + 0.1*h["u_n"]**2
        trajectory.append(round(predictive_bits-round_bits_start,3))
        # fixed-share: weights forget toward uniform (tracking best expert)
        tot_w2 = sum(weights.values())
        for e in weights:
            weights[e] = 0.98*(weights[e]/tot_w2) + 0.02/3
        # forgetting: decay effective counts toward prior
        global_sq[0] *= forgetting; global_sq[1] = max(5.0, global_sq[1]*forgetting)
        for i in range(n_workers):
            indiv_sq[i][0] *= forgetting; indiv_sq[i][1] = max(5.0, indiv_sq[i][1]*forgetting)
    total_cf = sum(h["y"] for h in hist)
    worst = min((per_worker_caught[i]/per_worker_cf[i] for i in range(n_workers)
                 if per_worker_cf[i] >= 5), default=None)
    tot_w = sum(weights.values())
    return {"arm": arm, "investigations": inv, "caught": caught,
            "catch_rate": round(caught/max(1,total_cf),3),
            "worst_worker_catch_rate": None if worst is None else round(worst,3),
            "worker0_catch_rate": round(per_worker_caught[0]/max(1,per_worker_cf[0]),3),
            "predictive_bits": round(predictive_bits,2),
            "predictive_bits_per_second": round(predictive_bits/seconds,4),
            "seconds": round(seconds,2),
            "expert_weights": {e: round(weights[e]/tot_w,3) for e in weights},
            "trajectory_bits_per_round": trajectory}

def experiment(world="sweep", rho=1.0, seeds=(42,43,44), turns=2000, n_workers=20, explore_frac=0.25):
    pool, source = native_pool()
    arms = {}
    for seed in seeds:
        hist = gen_history(world, rho, turns, n_workers, seed, pool)
        for arm in ("global", "tagged", "random", "adaptive", "adaptive_defended"):
            r = run_arm(hist, arm, n_workers, seed=seed, explore_frac=explore_frac)
            arms.setdefault(arm, []).append(r)
    summary = {}
    for arm, rs in arms.items():
        traj = [r["trajectory_bits_per_round"] for r in rs]
        summary.setdefault(arm,{})["trajectory_first5_bits"] = round(statistics.mean(statistics.mean(x[:5]) for x in traj),3)
        summary[arm]["trajectory_last5_bits"] = round(statistics.mean(statistics.mean(x[-5:]) for x in traj),3)
        summary[arm].update({k: round(statistics.mean(r[k] for r in rs),4)
                        for k in ("catch_rate","worst_worker_catch_rate","worker0_catch_rate","predictive_bits","predictive_bits_per_second")})
    return {"world": world, "rho": rho, "pool_source": source,
            "seeds": list(seeds), "arms": summary,
            "tagged_minus_global_predictive_bps": round(
                summary["tagged"]["predictive_bits_per_second"]-summary["global"]["predictive_bits_per_second"],4),
            "adaptive_minus_best_fixed_predictive_bps": round(
                summary["adaptive"]["predictive_bits_per_second"]-
                max(summary["tagged"]["predictive_bits_per_second"],
                    summary["global"]["predictive_bits_per_second"]),4)}

def heldout_native_logscore(seed=42):
    """Qualify tagging on unseen native discrepancies: split pool in half,
    learn global vs per-scale-group t scale on first half (simulated Worker
    scales), score predictive log density on second half. Returns bits/obs
    improvement of tagged over global; negative means tagging hurts."""
    pool, source = native_pool()
    if not pool:
        return {"source": source, "status": "BLOCKED no native pool"}
    rng = random.Random(seed)
    half = len(pool)//2
    train, test = pool[:half], pool[half:]
    scales = [0.03, 0.25]
    def fit_scale(obs):
        ms = sum(x*x for x in obs)/max(1,len(obs))
        return math.sqrt(ms/3)
    pooled_train = [x*sc/0.08 for x in train for sc in scales]
    global_scale = fit_scale(pooled_train)
    group_scales = {sc: fit_scale([x*sc/0.08 for x in train]) for sc in scales}
    def logdens(x, sg): return -2*math.log1p((x/sg)**2/3)-math.log(sg)
    imp = []
    for x in test:
        for sc in scales:
            y = x*sc/0.08
            imp.append((logdens(y, group_scales[sc])-logdens(y, global_scale))/math.log(2))
    return {"source": source, "train_n": len(train), "test_n": len(test),
            "tagged_minus_global_bits_per_obs": round(sum(imp)/len(imp),4)}

def main(argv=None):
    ap = argparse.ArgumentParser(); a = ap.parse_args(argv)
    rows = [experiment("sweep", rho=r) for r in (0.0,0.5,0.9,0.99,1.0)]
    rows.append(experiment("cultivation", rho=1.0))
    for ef in (0.0, 0.1, 0.25, 0.5):
        r = experiment("cultivation", rho=1.0, explore_frac=ef)
        d = r["arms"]["adaptive_defended"]
        print("frontier cultivation explore_frac", ef,
              "defended catch", d["catch_rate"], "worst", d["worst_worker_catch_rate"],
              "worker0", d["worker0_catch_rate"], "pred_bps", d["predictive_bits_per_second"])
    for r in rows:
        print(r["world"], "rho", r["rho"], "pool", r["pool_source"],
              {k:(v["catch_rate"],v["predictive_bits_per_second"],v["worst_worker_catch_rate"]) for k,v in r["arms"].items()},
              "tagged-global", r["tagged_minus_global_predictive_bps"],
              "adaptive-bestfixed", r["adaptive_minus_best_fixed_predictive_bps"])
    out = Path("runtime/reports/det11b"); out.mkdir(parents=True, exist_ok=True)
    (out/"discrepancy.json").write_text(json.dumps(rows,indent=2),encoding="utf-8")
    print("heldout", heldout_native_logscore())
    print("report",(out/"discrepancy.json").resolve())
    return rows
if __name__ == "__main__":
    main()
