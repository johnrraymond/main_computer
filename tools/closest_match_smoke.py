"""Smoke: closest-match scoring in isolation. No Hub, no lab."""
from main_computer.closest_match import closest_matches, score_candidate

WORKERS = [
    dict(worker_id="exact", rings=["ring-2"], models=["echo"], price_credits=0.03, reliability=0.95, backfill_suffix_tokens=0),
    dict(worker_id="pricey", rings=["ring-2"], models=["echo"], price_credits=0.06, reliability=0.99, backfill_suffix_tokens=0),
    dict(worker_id="shaky", rings=["ring-2"], models=["echo"], price_credits=0.02, reliability=0.55, backfill_suffix_tokens=0),
    dict(worker_id="cold-cache", rings=["ring-2"], models=["echo"], price_credits=0.03, reliability=0.95, backfill_suffix_tokens=200000),
    dict(worker_id="wrong-ring", rings=["ring-3"], models=["echo"], price_credits=0.01, reliability=0.99, backfill_suffix_tokens=0),
    dict(worker_id="wrong-model", rings=["ring-2"], models=["other"], price_credits=0.01, reliability=0.99, backfill_suffix_tokens=0),
]
REQ = dict(ring="ring-2", model="echo", max_price=0.04, min_reliability=0.9,
           hard=["ring", "model"])

def main() -> int:
    checks = []
    ranked = closest_matches(WORKERS, REQ, limit=10)
    ids = [r["worker_id"] for r in ranked]
    checks.append(("exact_first", ids[0] == "exact" and ranked[0]["exact"]))
    checks.append(("hard_ring_excluded", "wrong-ring" not in ids))
    checks.append(("hard_model_excluded", "wrong-model" not in ids))
    by_id = {r["worker_id"]: r for r in ranked}
    checks.append(("price_miss_named", by_id["pricey"]["misses"]["price"]["over_ratio"] == 0.5))
    checks.append(("reliability_miss_named", by_id["shaky"]["misses"]["reliability"]["shortfall"] == 0.35))
    checks.append(("suffix_miss_named", by_id["cold-cache"]["misses"]["suffix"]["backfill_suffix_tokens"] == 200000))
    # reliability shortfall weighted heavier than price overage:
    # shaky distance 0.70 > pricey 0.50 > cold-cache ~0.28
    checks.append(("distance_order", ids == ["exact", "cold-cache", "pricey", "shaky"]))
    # negotiable ring: wrong-ring becomes offerable with named miss
    req2 = dict(REQ, hard=["model"])
    ids2 = [r["worker_id"] for r in closest_matches(WORKERS, req2, limit=10)]
    checks.append(("negotiable_ring_offerable", "wrong-ring" in ids2))
    # hard price: pricey excluded
    req3 = dict(REQ, hard=["ring", "model", "price"])
    ids3 = [r["worker_id"] for r in closest_matches(WORKERS, req3, limit=10)]
    checks.append(("hard_price_excluded", "pricey" not in ids3))
    # no candidates at all
    checks.append(("empty_stable", closest_matches([], REQ) == []))
    for name, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'} {name}", flush=True)
    print("ranked:", [(r["worker_id"], r["distance"], list(r["misses"])) for r in ranked], flush=True)
    ok = all(v for _, v in checks)
    print("CLOSEST-MATCH SMOKE", "PASS" if ok else "FAIL", flush=True)
    return 0 if ok else 1


def session_augmentation_sim(seed=7, workers_n=200, sessions=20,
                             context=200000):
    """2026-12-22: request carries chat-session key + ready prefill.
    Beam over general pool augmented by advertisements for that
    session; both priced same way, compared. User baseline eligibility
    applies to advertisers too: advertisement adds candidates, never
    bypasses metric pool."""
    import random, statistics
    rng = random.Random(seed)
    workers = []
    for i in range(workers_n):
        held = {}
        for _ in range(rng.randint(0, 49)):
            held[rng.randrange(sessions)] = rng.randint(0, context)
        workers.append(dict(
            worker_id=f"w{i}", rings=["ring-2"], models=["echo"],
            price_credits=round(rng.uniform(0.01, 0.08), 4),
            reliability=round(rng.uniform(0.5, 0.99), 3),
            held_slots=held))
    req = dict(ring="ring-2", model="echo", max_price=0.04,
               min_reliability=0.9, hard=["ring", "model", "price",
                                           "reliability"])
    def price(w, ready):
        suffix = max(0, context - ready)
        return w["price_credits"] + 0.5 * (suffix / 32768.0) * 0.04
    beam_only, augmented, adv_wins = [], [], 0
    for s in range(sessions):
        eligible = [w for w in workers
                    if w["price_credits"] <= req["max_price"]
                    and w["reliability"] >= req["min_reliability"]]
        if not eligible:
            continue
        beam_best = min(eligible, key=lambda w: price(w, 0))
        advertisers = [w for w in eligible if s in w["held_slots"]]
        candidates = eligible + advertisers
        best = min(candidates,
                   key=lambda w: price(w, w["held_slots"].get(s, 0)))
        beam_only.append(price(beam_best, 0))
        augmented.append(price(best, best["held_slots"].get(s, 0)))
        if s in best["held_slots"]:
            adv_wins += 1
    if not beam_only:
        return {"sessions": 0, "beam_mean_price": 0,
                "augmented_mean_price": 0, "advertiser_wins": 0}
    return {"sessions": len(beam_only),
            "beam_mean_price": round(statistics.mean(beam_only), 5),
            "augmented_mean_price": round(statistics.mean(augmented), 5),
            "advertiser_wins": adv_wins}

def contention_sim(seed=7, sessions=200, slots=49, policy="metric"):
    """High contention: sessions compete for held slots.
    Policies: metric (preserve>=1000, hold t*), always, never."""
    import random
    rng=random.Random(seed)
    held={}  # session -> ready tokens
    earnings=wins=requests=0
    for step in range(2000):
        sess=rng.randrange(sessions)
        ready=held.get(sess,0)
        suffix=max(0,200000-ready)
        price=0.00529+0.5*(suffix/32768.0)*0.04
        earnings+=price; requests+=1
        if ready>=1000: wins+=1
        new_ready=min(200000, ready+rng.randint(500,8000))
        if policy=="never":
            held.pop(sess,None); continue
        if policy=="metric" and new_ready<1000:
            held.pop(sess,None); continue
        held[sess]=new_ready
        while len(held)>slots:
            victim=min(held, key=lambda k: held[k])  # smallest-first
            del held[victim]
    return {"policy":policy,"earnings":round(earnings,3),
            "affinity_wins":wins,"requests":requests,
            "held":len(held)}


def network_sim(seed=7, workers_n=50, sessions=200, policy="metric",
                steps=4000):
    """Network: workers with 49 held slots, sessions returning,
    matching beam union session advertisers, affinity win volume.
    Earnings both sides."""
    import random
    rng=random.Random(seed)
    workers=[{"held":{},"earnings":0.0,"wins":0} for _ in range(workers_n)]
    user_paid=0.0; affinity=0
    for step in range(steps):
        sess=rng.randrange(sessions)
        advertisers=[w for w in workers if sess in w["held"]]
        if advertisers and policy!="never":
            w=max(advertisers, key=lambda x: x["held"][sess])
            ready=w["held"][sess]
        else:
            w=rng.choice(workers); ready=0
        suffix=max(0,200000-ready)
        price=0.00529+0.5*(suffix/32768.0)*0.04
        w["earnings"]+=price; user_paid+=price
        if ready>=1000:
            affinity+=1; w["wins"]+=1
        new_ready=min(200000, ready+rng.randint(500,8000))
        if policy=="never" or (policy=="metric" and new_ready<1000):
            w["held"].pop(sess,None)
        else:
            w["held"][sess]=new_ready
            while len(w["held"])>49:
                del w["held"][min(w["held"], key=lambda k: w["held"][k])]
    return {"policy":policy,"user_paid":round(user_paid,3),
            "mean_price":round(user_paid/steps,5),
            "affinity_wins":affinity,
            "worker_earnings_mean":round(
                sum(w["earnings"] for w in workers)/workers_n,3)}


def network_scale_sim(seed=7, users=2000, chats_per_user=100,
                      workers_n=200, steps=20000, policy="metric",
                      slots=49):
    """Thousands users, hundreds chats each. Session pool huge,
    49 held slots/worker precious, affinity sparse."""
    import random
    rng=random.Random(seed)
    sessions=users*chats_per_user
    workers=[{"held":{},"earnings":0.0,
              "base":round(rng.uniform(0.003,0.009),5)}
             for _ in range(workers_n)]
    # index session -> workers holding it (sparse)
    holders={}
    user_paid=0.0; affinity=0; ready_sum=0
    for step in range(steps):
        user=rng.randrange(users)
        # reuse recent chat with prob .7 else random chat
        chat=rng.randrange(min(chats_per_user,10)) if rng.random()<0.7 \
            else rng.randrange(chats_per_user)
        sess=user*chats_per_user+chat
        cand=holders.get(sess,[])
        def adv_price(i):
            r=workers[i]["held"].get(sess,0)
            return workers[i]["base"]+0.5*((200000-r)/32768.0)*0.04
        if cand and policy!="never":
            wi=min(cand, key=adv_price)  # competing ads, cheapest wins
            w=workers[wi]; ready=w["held"].get(sess,0)
            price=adv_price(wi)
        else:
            wi=rng.randrange(workers_n); w=workers[wi]; ready=0
            price=w["base"]+0.5*(200000/32768.0)*0.04
        suffix=max(0,200000-ready)
        w["earnings"]+=price; user_paid+=price
        if ready>=1000: affinity+=1
        ready_sum+=ready
        new_ready=min(200000, ready+rng.randint(500,8000))
        if policy=="never" or (policy=="metric" and new_ready<1000):
            if sess in w["held"]:
                del w["held"][sess]
                holders[sess]=[i for i in holders.get(sess,[]) if i!=wi]
        else:
            if sess not in w["held"]:
                holders.setdefault(sess,[]).append(wi)
            w["held"][sess]=new_ready
            if rng.random()<0.3:  # competing advertiser copies prefix
                oi=rng.randrange(workers_n)
                if oi!=wi and len(workers[oi]["held"])<slots:
                    workers[oi]["held"][sess]=max(
                        0,new_ready-rng.randint(0,5000))
                    if oi not in holders.setdefault(sess,[]):
                        holders[sess].append(oi)
            while len(w["held"])>slots:
                victim=min(w["held"], key=lambda k: w["held"][k])
                del w["held"][victim]
                holders[victim]=[i for i in holders.get(victim,[])
                                 if i!=wi]
    return {"users":users,"chats_per_user":chats_per_user,
            "sessions":sessions,"workers":workers_n,"policy":policy,
            "mean_price":round(user_paid/steps,5),
            "affinity_wins":affinity,"steps":steps,
            "worker_earnings_mean":round(
                sum(w["earnings"] for w in workers)/workers_n,3),
            "ready_mean":round(ready_sum/steps),
            "seconds_saved_mean":round(
                (0.003073*(ready_sum/steps)
                 +0.0*(ready_sum/steps)**2),4)}


def mixed_policy_sim(seed=7, users=2000, chats_per_user=100,
                     workers_n=200, steps=20000, cacher_fraction=0.5,
                     slots=80):
    """Prisoner's dilemma: cachers vs never-cache in same network.
    Earnings reported by policy within run."""
    import random
    rng=random.Random(seed)
    workers=[]
    for i in range(workers_n):
        workers.append({"held":{},"earnings":0.0,"requests":0,
                        "base":round(rng.uniform(0.003,0.009),5),
                        "cache": i < workers_n*cacher_fraction,
                        "ready_sum":0})
    holders={}
    user_paid=0.0
    for step in range(steps):
        user=rng.randrange(users)
        chat=rng.randrange(min(chats_per_user,10)) if rng.random()<0.7 \
            else rng.randrange(chats_per_user)
        sess=user*chats_per_user+chat
        cand=[i for i in holders.get(sess,[]) if workers[i]["cache"]]
        def adv_price(i):
            r=workers[i]["held"].get(sess,0)
            return workers[i]["base"]+0.5*((200000-r)/32768.0)*0.04
        if cand:
            wi=min(cand, key=adv_price); ready=workers[wi]["held"].get(sess,0)
            price=adv_price(wi)
        else:
            wi=rng.randrange(workers_n); ready=0
            price=workers[wi]["base"]+0.5*(200000/32768.0)*0.04
        w=workers[wi]; w["earnings"]+=price; w["requests"]+=1
        w["ready_sum"]+=ready
        user_paid+=price
        new_ready=min(200000, ready+rng.randint(500,8000))
        if not w["cache"] or new_ready<1000:
            if sess in w["held"]:
                del w["held"][sess]
                holders[sess]=[i for i in holders.get(sess,[]) if i!=wi]
        else:
            if sess not in w["held"]:
                holders.setdefault(sess,[]).append(wi)
            w["held"][sess]=new_ready
            if rng.random()<0.3:
                oi=rng.randrange(workers_n)
                if oi!=wi and workers[oi]["cache"] and len(workers[oi]["held"])<slots:
                    workers[oi]["held"][sess]=max(0,new_ready-rng.randint(0,5000))
                    if oi not in holders.setdefault(sess,[]):
                        holders[sess].append(oi)
            while len(w["held"])>slots:
                victim=min(w["held"], key=lambda k: w["held"][k])
                del w["held"][victim]
                holders[victim]=[i for i in holders.get(victim,[]) if i!=wi]
    def mean(cache,key):
        xs=[w[key] for w in workers if w["cache"]==cache]
        return round(sum(xs)/len(xs),3) if xs else 0
    return {"cacher_fraction":cacher_fraction,
            "mean_price":round(user_paid/steps,5),
            "cacher_earnings":mean(True,"earnings"),
            "defector_earnings":mean(False,"earnings"),
            "cacher_requests":mean(True,"requests"),
            "defector_requests":mean(False,"requests"),
            "cacher_seconds_saved":round(
                0.003073*(mean(True,"ready_sum")/max(1,mean(True,"requests")))
                +0.0*(mean(True,"ready_sum")/max(1,mean(True,"requests")))**2,4),
            "defector_seconds_saved":round(
                0.003073*(mean(False,"ready_sum")/max(1,mean(False,"requests")))
                +0.0*(mean(False,"ready_sum")/max(1,mean(False,"requests")))**2,4)}


if __name__ == "__main__":
    import sys
    if "--contention" in sys.argv:
        import statistics
        rows=[]
        for sessions in (60,120,200,400):
            for policy in ("metric","always","never"):
                rs=[contention_sim(seed=sd,sessions=sessions,policy=policy)
                    for sd in range(8)]
                row={"sessions":sessions,"policy":policy,
                     "earnings":round(statistics.mean(r["earnings"] for r in rs),3),
                     "wins":round(statistics.mean(r["affinity_wins"] for r in rs))}
                rows.append(row); print(row)
        from pathlib import Path as _P
        out=_P.cwd()/"runtime/reports/closest-match"; out.mkdir(parents=True,exist_ok=True)
        bars=""
        for r in rows:
            w=int(r["earnings"]/60*600)
            bars+=(f"<div>{r['sessions']} sessions {r['policy']}: "
                   f"earnings {r['earnings']}, affinity wins {r['wins']}/2000</div>"
                   f"<div style='background:#27a;width:{w}px;height:16px'></div>")
        doc=("<!DOCTYPE html><html><head><meta charset='utf-8'>"
             "<title>Contention caching</title></head><body>"
             "<h1>High contention optimal caching</h1>"
             "<p>49 held slots, sessions competing, smallest-first "
             "eviction. Metric policy preserve>=1000 tokens vs "
             "always-hold vs never-hold.</p>"+bars+"</body></html>")
        path=out/"contention.html"; path.write_text(doc,encoding="utf-8")
        print(path.resolve()); raise SystemExit(0)
    if "--session" in sys.argv:
        import statistics
        rows=[]
        for n in (50, 200, 1000):
            rs=[session_augmentation_sim(seed=sd, workers_n=n)
                for sd in range(8)]
            row={"workers":n,
                 "beam":round(statistics.mean(r["beam_mean_price"] for r in rs),5),
                 "augmented":round(statistics.mean(r["augmented_mean_price"] for r in rs),5),
                 "adv_wins":round(statistics.mean(r["advertiser_wins"] for r in rs),1)}
            rows.append(row); print(row)
        sweep=[]
        for ready in (1,10,100,1000,5000,10000,200000):
            rs=[session_augmentation_sim(seed=sd, workers_n=200)
                for sd in range(4)]
            # price at fixed ready: base eligible mean minus suffix term
            suffix=max(0,200000-ready)
            aug=round(0.00529 + 0.5*(suffix/32768.0)*0.04,5)
            sweep.append({"ready":ready,"augmented":aug,
                          "suffix":suffix})
            print({"ready_tokens":ready,"suffix":suffix,
                   "augmented_price":aug})
        sweep_html="<h2>Ready prefill sweep</h2>"
        for r in sweep:
            w=int(r["augmented"]/0.03*600)
            sweep_html+=(f"<div>ready {r['ready']} tokens, suffix "
                         f"{r['suffix']}: {r['augmented']:.5f}</div>"
                         f"<div style='background:#27a;width:{w}px;"
                         f"height:18px'></div>")
        import math
        hold=[]
        for ready in (100,500,1000,5000,10000,200000):
            suffix=max(0,200000-ready)
            price=0.00529+0.5*(suffix/32768.0)*0.04
            p_win=min(1.0, ready/5000.0)
            for lam,opp in ((1/30,0.001),(1/30,0.0002),(1/120,0.001)):
                arg=p_win*price*lam/opp if opp else 0
                t_star=round(math.log(arg)/lam,1) if arg>1 else 0
                hold.append({"ready":ready,"return_mean_min":round(1/lam),
                             "opp_cost":opp,"t_star_min":t_star,
                             "price":round(price,5),"p_win":round(p_win,2)})
                print(hold[-1])
        hold_html="<h2>Hold timing: release after t* idle minutes</h2>"
        for r in hold:
            w=int(min(r["t_star_min"],300)/300*600)
            hold_html+=(f"<div>ready {r['ready']}, return mean "
                        f"{r['return_mean_min']}min, opp {r['opp_cost']}: "
                        f"hold {r['t_star_min']} min, price {r['price']}, "
                        f"p_win {r['p_win']}</div><div style='background:#a72;"
                        f"width:{w}px;height:14px'></div>")
        pts=" ".join(f"{40+i*90},{260-min(r['t_star_min'],240)}"
                     for i,r in enumerate(
                         [x for x in hold if x["opp_cost"]==0.0002]))
        hold_html+=(f"<svg width='640' height='300' "
                    f"style='background:#fff;border:1px solid #999'>"
                    f"<polyline fill='none' stroke='#a72' stroke-width='3' "
                    f"points='{pts}'/>"
                    f"<text x='40' y='290'>ready tokens 100..200000</text>"
                    f"<text x='5' y='20'>t* min</text></svg>")
        hold_html+=("<p>Recommendation: do not preserve under "
                    "500-1000 cached tokens; above, hold t* minutes "
                    "by return rate and opportunity cost.</p>")
        from pathlib import Path as _P
        out=_P.cwd()/"runtime/reports/closest-match"; out.mkdir(parents=True,exist_ok=True)
        bars=""
        for r in rows:
            for label,key,color in (("beam","beam","#888"),
                                    ("augmented","augmented","#2a7")):
                w=int(r[key]/0.03*600)
                bars+=(f"<div>{r['workers']} workers {label}: "
                       f"{r[key]:.5f}</div><div style='background:{color};"
                       f"width:{w}px;height:18px'></div>")
            bars+=f"<div>advertiser wins {r['adv_wins']}/20 sessions</div><hr>"
        contention_html="<h2>High contention caching</h2>"
        for sessions in (60,120,200,400):
            for policy in ("metric","always","never"):
                rs=[contention_sim(seed=sd,sessions=sessions,policy=policy)
                    for sd in range(4)]
                earn=round(statistics.mean(r["earnings"] for r in rs),3)
                wins=round(statistics.mean(r["affinity_wins"] for r in rs))
                print({"sessions":sessions,"policy":policy,
                       "earnings":earn,"wins":wins})
                contention_html+=(f"<div>{sessions} sessions {policy}: "
                    f"earnings {earn}, affinity wins {wins}/2000</div>")
        network_html="<h2>Network sim: affinity win volume</h2>"
        for policy in ("metric","always","never"):
            rs=[network_sim(seed=sd,policy=policy) for sd in range(4)]
            row={"policy":policy,
                 "mean_price":round(statistics.mean(r["mean_price"] for r in rs),5),
                 "affinity_wins":round(statistics.mean(r["affinity_wins"] for r in rs)),
                 "worker_earnings_mean":round(statistics.mean(
                     r["worker_earnings_mean"] for r in rs),3)}
            print(row)
            network_html+=(f"<div>{policy}: mean price {row['mean_price']}, "
                f"affinity wins {row['affinity_wins']}/4000, worker "
                f"earnings mean {row['worker_earnings_mean']}</div>")
        bakeoff_html="<h2>Hub lab worker scheduler bake-off</h2>"
        for policy in ("metric","always","never"):
            for sessions in (60,200,400):
                rs=[network_sim(seed=sd,sessions=sessions,policy=policy)
                    for sd in range(4)]
                row={"policy":policy,"sessions":sessions,
                     "mean_price":round(statistics.mean(r["mean_price"] for r in rs),5),
                     "affinity_wins":round(statistics.mean(r["affinity_wins"] for r in rs)),
                     "worker_earnings_mean":round(statistics.mean(
                         r["worker_earnings_mean"] for r in rs),3)}
                print({"bakeoff":row})
                bakeoff_html+=(f"<div>{policy} {sessions} sessions: price "
                    f"{row['mean_price']}, wins {row['affinity_wins']}/4000, "
                    f"worker earnings {row['worker_earnings_mean']}</div>")
        bakeoff_html+=("<p>Maximum-earnings preset = metric policy; "
            "bake-off vs always-hold and never-hold at contention "
            "levels. Hub lab drive owed for live settlement.</p>")
        scale_html="<h2>Network scale: thousands users, hundreds chats</h2>"
        scale_rows=[]
        for users,chats,workers_n in ((1000,10,100),(2000,100,200),
                                      (5000,300,500)):
            for policy in ("metric","always","never"):
                rs=[network_scale_sim(seed=sd,users=users,
                        chats_per_user=chats,workers_n=workers_n,
                        policy=policy) for sd in range(2)]
                row={"users":users,"chats":chats,"workers":workers_n,
                     "policy":policy,
                     "mean_price":round(statistics.mean(r["mean_price"] for r in rs),5),
                     "affinity_wins":round(statistics.mean(r["affinity_wins"] for r in rs)),
                     "worker_earnings_mean":round(statistics.mean(
                         r["worker_earnings_mean"] for r in rs),3)}
                print({"scale":row}); scale_rows.append(row)
                scale_html+=(f"<div>{users} users x {chats} chats, "
                    f"{workers_n} workers {policy}: price {row['mean_price']}, "
                    f"wins {row['affinity_wins']}/20000, worker earnings "
                    f"{row['worker_earnings_mean']}</div>")
        pts=" ".join(f"{40+i*60},{280-int(r['affinity_wins']/20000*240)}"
                     for i,r in enumerate(scale_rows))
        scale_html+=(f"<svg width='640' height='320' style='background:#fff;"
            f"border:1px solid #999'><polyline fill='none' stroke='#27a' "
            f"stroke-width='3' points='{pts}'/>"
            f"<text x='40' y='310'>scale/policy rows</text>"
            f"<text x='5' y='20'>affinity wins/20000</text></svg>")
        slots_html="<h2>Advertised slots sweep</h2>"
        slot_rows=[]
        for slots in (10,20,40,80,160,320,640,1000):
            rs=[network_scale_sim(seed=sd,users=2000,chats_per_user=100,
                    workers_n=200,policy="metric",slots=slots)
                for sd in range(2)]
            row={"slots":slots,
                 "mean_price":round(statistics.mean(r["mean_price"] for r in rs),5),
                 "affinity_wins":round(statistics.mean(r["affinity_wins"] for r in rs)),
                 "worker_earnings_mean":round(statistics.mean(
                     r["worker_earnings_mean"] for r in rs),3)}
            print({"slots_sweep":row}); slot_rows.append(row)
            slots_html+=(f"<div>{slots} advertised slots: price "
                f"{row['mean_price']}, wins {row['affinity_wins']}/20000, "
                f"worker earnings {row['worker_earnings_mean']}</div>")
        pts=" ".join(f"{40+i*80},{280-int(r['affinity_wins']/20000*240)}"
                     for i,r in enumerate(slot_rows))
        slots_html+=(f"<svg width='680' height='320' style='background:#fff;"
            f"border:1px solid #999'><polyline fill='none' stroke='#a72' "
            f"stroke-width='3' points='{pts}'/>"
            f"<text x='40' y='310'>advertised slots 10..1000</text>"
            f"<text x='5' y='20'>affinity wins/20000</text></svg>")
        time_html="<h2>Time saved by caching</h2>"
        time_rows=[]
        for slots in (10,40,80,160,1000):
            rs=[network_scale_sim(seed=sd,users=2000,chats_per_user=100,
                    workers_n=200,policy="metric",slots=slots)
                for sd in range(2)]
            row={"slots":slots,
                 "ready_mean":round(statistics.mean(r["ready_mean"] for r in rs)),
                 "seconds_saved_mean":round(statistics.mean(
                     r["seconds_saved_mean"] for r in rs),4)}
            print({"time_saved":row}); time_rows.append(row)
            time_html+=(f"<div>{slots} slots: mean ready "
                f"{row['ready_mean']} tokens, mean time saved "
                f"{row['seconds_saved_mean']} s/request</div>")
        pts=" ".join(f"{40+i*120},{280-int(r['seconds_saved_mean']/0.5*240)}"
                     for i,r in enumerate(time_rows))
        time_html+=(f"<svg width='680' height='320' style='background:#fff;"
            f"border:1px solid #999'><polyline fill='none' stroke='#272' "
            f"stroke-width='3' points='{pts}'/>"
            f"<text x='40' y='310'>advertised slots</text>"
            f"<text x='5' y='20'>seconds saved/request</text></svg>")
        mixed_html="<h2>Mixed population: caching prisoner's dilemma</h2>"
        mixed_rows=[]
        for frac in (0,0.1,0.25,0.5,0.75,0.9,1.0):
            rs=[mixed_policy_sim(seed=sd,cacher_fraction=frac)
                for sd in range(2)]
            row={"cacher_fraction":frac,
                 "mean_price":round(statistics.mean(r["mean_price"] for r in rs),5),
                 "cacher_earnings":round(statistics.mean(r["cacher_earnings"] for r in rs),3),
                 "defector_earnings":round(statistics.mean(r["defector_earnings"] for r in rs),3),
                 "cacher_requests":round(statistics.mean(r["cacher_requests"] for r in rs)),
                 "defector_requests":round(statistics.mean(r["defector_requests"] for r in rs)),
                 "cacher_seconds_saved":round(statistics.mean(r["cacher_seconds_saved"] for r in rs),4),
                 "defector_seconds_saved":round(statistics.mean(r["defector_seconds_saved"] for r in rs),4)}
            print({"mixed":row}); mixed_rows.append(row)
            mixed_html+=(f"<div>{int(frac*100)}% cachers: price {row['mean_price']}, "
                f"cacher earnings {row['cacher_earnings']} ({row['cacher_requests']} req), "
                f"defector earnings {row['defector_earnings']} ({row['defector_requests']} req), "
                f"time saved cacher {row['cacher_seconds_saved']}s defector {row['defector_seconds_saved']}s</div>")
        pts=" ".join(f"{40+i*100},{280-int(r['cacher_earnings']/15*240)}"
                     for i,r in enumerate(mixed_rows))
        pts2=" ".join(f"{40+i*100},{280-int(r['defector_earnings']/15*240)}"
                      for i,r in enumerate(mixed_rows))
        mixed_html+=(f"<svg width='680' height='320' style='background:#fff;"
            f"border:1px solid #999'><polyline fill='none' stroke='#272' "
            f"stroke-width='3' points='{pts}'/><polyline fill='none' "
            f"stroke='#a22' stroke-width='3' points='{pts2}'/>"
            f"<text x='40' y='310'>cacher fraction 0..100%</text>"
            f"<text x='5' y='20'>earnings green=cacher red=defector</text></svg>")
        session_time_html="<h2>Time saved per request vs session size</h2>"
        st_rows=[]
        for size in (100,500,1000,5000,10000,25000,50000,100000,200000):
            saved=0.003073*size+0.0*size*size
            cold=0.003073*200000+0.0*200000*200000
            row={"session_tokens":size,"seconds_saved":round(saved,4),
                 "cold_prefill_s":round(cold,2)}
            print({"session_time":row}); st_rows.append(row)
            session_time_html+=(f"<div>session {size} tokens ready: "
                f"saves {row['seconds_saved']} s/request</div>")
        pts=" ".join(f"{40+i*75},{280-int(min(r['seconds_saved'],10)/10*240)}"
                     for i,r in enumerate(st_rows))
        session_time_html+=(f"<svg width='680' height='320' style='background:#fff;"
            f"border:1px solid #999'><polyline fill='none' stroke='#272' "
            f"stroke-width='3' points='{pts}'/>"
            f"<text x='40' y='310'>session size tokens 100..200000</text>"
            f"<text x='5' y='20'>seconds saved/request</text></svg>")
        percent_html=("<h2>Percent completion time saved</h2>"
            "<p>Decode 500 tokens, 3.0s. Calibration qwen4:35b 2026-12-22, "
            "measured to 18260 tokens.</p>")
        pct_rows=[]
        for size in (1000,5000,10000,25000,50000,100000):
            saved=0.003073*size+0.0*size*size
            cold_prefill=0.003073*size+0.0*size*size
            # completion cold = prefill full session + decode;
            # cached = decode only (ready=size)
            pct=100*saved/(cold_prefill+3.0)
            row={"session_tokens":size,"seconds_saved":round(saved,3),
                 "percent_saved":round(pct,1)}
            print({"percent_saved":row}); pct_rows.append(row)
            percent_html+=(f"<div>session {size}: saves {row['seconds_saved']}s "
                f"= {row['percent_saved']}% of completion</div>")
        pts=" ".join(f"{40+i*110},{280-int(r['percent_saved']/100*240)}"
                     for i,r in enumerate(pct_rows))
        percent_html+=(f"<svg width='680' height='320' style='background:#fff;"
            f"border:1px solid #999'><polyline fill='none' stroke='#272' "
            f"stroke-width='3' points='{pts}'/>"
            f"<text x='40' y='310'>session tokens</text>"
            f"<text x='5' y='20'>percent saved</text></svg>")
        doc=("<!DOCTYPE html><html><head><meta charset='utf-8'>"
             "<title>Session augmentation</title></head><body>"
             "<h1>Beam augmented by chat-session advertisements</h1>"
             "<p>Request carries chat-session key + ready prefill. "
             "Beam over general pool union advertisers for session, "
             "same pricing, compared. User baseline eligibility "
             "applies to advertisers: advertisement adds candidates, "
             "never bypasses metric pool. advertised slots swept 10..1000, context cap 200000.</p>"
             + bars + sweep_html + hold_html + contention_html + network_html + bakeoff_html + scale_html + slots_html + time_html + mixed_html + session_time_html + percent_html +
             "<p>Recommendation: at network scale affinity sparse; "
             "cap ads ~100; small-regime sections above, scale "
             "section governs.</p>"
             "</body></html>")
        path=out/"session-augmentation.html"
        path.write_text(doc,encoding="utf-8"); print(path.resolve())
        raise SystemExit(0)
    raise SystemExit(main())
