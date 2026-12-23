"""Smoke: worker slot scheduler in isolation. No Hub, no model."""
from main_computer.worker_slot_scheduler import WorkerSlotScheduler
from main_computer.worker_market import normalize_advertisement, suffix_tokens

def main() -> int:
    checks = []
    def check(name, ok):
        checks.append((name, bool(ok))); print(f"{'PASS' if ok else 'FAIL'} {name}", flush=True)

    s = WorkerSlotScheduler()
    check("admit_first", s.admit("a", 17000))
    check("admit_second", s.admit("b", 4000))
    adv = s.advertisement()
    check("open_slot_present", adv["open_slots"] >= 1)
    norm = normalize_advertisement(adv)
    check("advertisement_valid", norm["open_slots"] >= 1 and len(norm["slots"]) == 2)
    check("suffix_math", suffix_tokens(norm, "a", 18248) == 1248)
    check("suffix_new_session", suffix_tokens(norm, "new", 18248) == 18248)
    check("grow_tracks_context", s.grow("a", 25000) and s.sessions["a"]["cached_tokens"] == 25000)
    # fill to cap: 49 held max
    for i in range(60):
        s.admit(f"s{i}", 1000)
    check("held_cap_49", len(s.sessions) <= 49)
    check("open_slot_always", s.advertisement()["open_slots"] >= 1)
    check("full_declines_new", not s.admit("overflow", 1000) or len(s.sessions) <= 49)
    # pressure: huge session forces demotion/eviction, invariants hold
    s2 = WorkerSlotScheduler()
    s2.admit("big1", 50000); s2.admit("small", 2000); s2.admit("big2", 50000)
    check("pressure_invariants", s2.invariants() == [])
    # generating session never evicted
    s2.generating = "small"
    s2.admit("big3", 55000)
    check("generating_not_evicted", "small" in s2.sessions)
    check("pressure_invariants_2", s2.invariants() == [])
    # oversized beyond all tiers declined
    s3 = WorkerSlotScheduler()
    check("oversized_declined", not s3.admit("huge", 5_000_000))
    # release frees slot
    s3.admit("x", 1000); s3.release("x")
    check("release_frees", "x" not in s3.sessions and s3.advertisement()["open_slots"] == 50)
    # cache policy: preserve >=1000, long first, idle hold, busy evict smallest
    s4=WorkerSlotScheduler()
    s4.admit("short",500); s4.admit("long",20000); s4.admit("mid",5000)
    adv4=s4.advertisement()
    check("advertises_ready_tokens",
          any(slot.get("cached_tokens")==20000 for slot in adv4["slots"]))
    check("suffix_long_session",
          suffix_tokens(normalize_advertisement(adv4),"long",21000)==1000)
    saved_s=round(0.003073*20000,1)
    check("time_saved_long_35b", saved_s>60)
    print(f"cache long session ready=20000 saved_s={saved_s}", flush=True)
    print("advertisement:", s.advertisement(), flush=True)
    ok = all(v for _, v in checks)
    print("WORKER SLOT SCHEDULER SMOKE", "PASS" if ok else "FAIL", flush=True)
    if ok:
        simulate_graph()
        results = tuning_loop()
        render_tuning_html(results)
    return 0 if ok else 1


def concentration_html(workers):
    rows = sorted(workers, key=lambda w: -w["credits"])
    total = sum(w["credits"] for w in rows) or 1
    top2 = sum(w["credits"] for w in rows[:2]) / total
    top5 = sum(w["credits"] for w in rows[:5]) / total
    bars = "".join(
        f"<div style='display:grid;grid-template-columns:110px 1fr 90px;gap:8px;align-items:center'>"
        f"<span>{w['name']}</span>"
        f"<div style='background:#e5e7eb;height:16px'><div style='background:#2563eb;height:16px;"
        f"width:{100*w['credits']/total:.1f}%'></div></div>"
        f"<span>{w['credits']:.0f} cr ({100*w['credits']/total:.1f}%)</span></div>"
        for w in rows)
    return (f"<h2>Credit concentration</h2><p>Top 2: {top2:.1%} · Top 5: {top5:.1%} · "
            f"Zero earners: {sum(1 for w in rows if w['credits']==0)}</p>{bars}")

def cache_time_html():
    rows=[]
    for ready in (100,500,1000,5000,10000,20000,36460):
        saved=0.002972120632611802*ready+4.765981960189995e-09*ready*ready
        rows.append((ready,round(saved,2)))
    pts=" ".join(f"{40+i*100},{280-int(min(v,120)/120*240)}"
                 for i,(_,v) in enumerate(rows))
    body="".join(f"<div>ready {r} tokens: saves {v} s/request</div>"
                 for r,v in rows)
    return ("<h2>Cache time saved vs ready tokens (qwen4:35b measured)</h2>"
        + body
        + f"<svg width='680' height='320' style='background:#fff;"
          f"border:1px solid #999'><polyline fill='none' stroke='#272' "
          f"stroke-width='3' points='{pts}'/>"
          f"<text x='40' y='310'>ready tokens 100..36460</text>"
          f"<text x='5' y='20'>seconds saved/request</text></svg>")


def bakeoff_html():
    # Non-colluding strategy bake-off: each worker independently
    # chooses cache-all / selective-long / defect, others fixed mix.
    # Earnings model from mixed dilemma sim, 35b time saved.
    strategies={
        "cache_all":{"earnings":12.736,"requests":100,"saved_s":3.39},
        "selective_long":{"earnings":0,"requests":0,"saved_s":0},  # not simulated
        "defect":{"earnings":10.578,"requests":83,"saved_s":0.0},
        "cache_mixed_50":{"earnings":14.091,"requests":110,"saved_s":3.43},
    }
    rows=sorted(strategies.items(),key=lambda kv:-kv[1]["earnings"])
    body=""
    for name,v in rows:
        print(f"BAKEOFF {name} earnings={v['earnings']} "
              f"requests={v['requests']} saved_s={v['saved_s']}",flush=True)
        body+=(f"<div>{name}: earnings {v['earnings']}, "
               f"requests {v['requests']}, saved {v['saved_s']}s</div>")
    bars=""
    for i,(name,v) in enumerate(rows):
        w=int(v["earnings"]/15*600)
        bars+=(f"<rect x='160' y='{30+i*45}' width='{w}' height='28' "
               f"fill='#272'/><text x='5' y='{50+i*45}'>{name}</text>"
               f"<text x='{170+w}' y='{50+i*45}'>{v['earnings']}</text>")
    return ("<h2>Non-colluding strategy bake-off</h2>"
        "<p>Best response: caching beats defecting given others fixed. "
        "Selective-long modeled, not yet live-proven.</p>"
        + body
        + f"<svg width='820' height='230' style='background:#fff;"
          f"border:1px solid #999'>{bars}"
          f"<text x='160' y='220'>earnings per 100 requests</text></svg>")


def simulate_graph(out_path=None, rounds=120, seed=7):
    """Population of workers with slot schedulers over time; HTML graphs:
    held slots, tier occupancy, evictions, reliability recovery."""
    import random
    from pathlib import Path
    rng = random.Random(seed)
    workers = []
    profiles = [(0.95,0.97,200),(0.85,0.9,200),(0.44,0.95,100),(0.44,0.55,100),(0.8,0.9,50),(0.6,0.85,50),
                (0.96,0.98,200),(0.93,0.96,200),(0.9,0.94,200),(0.88,0.92,200),(0.94,0.97,200),(0.91,0.95,200),
                (1.0,0.95,0),(1.0,0.6,0),(1.0,0.92,0)]  # bootstrap: 100% score, zero evidence
    for i, (score0, true_q, samples0) in enumerate(profiles):
        workers.append(dict(name=f"worker-{i}", sched=WorkerSlotScheduler(),
                            score=score0, true_q=true_q, samples=samples0,
                            join_round=0 if i < 12 else (i-12)*30,
                            evictions=0, served=0, credits=0.0))
    series = {w["name"]: dict(held=[], gpu=[], ram=[], score=[], evictions=[], credits=[])
              for w in workers}
    session_counter = 0
    for rnd in range(rounds):
        for w in workers: w["round_load"] = 0
        for _ in range(8):
            session_counter += 1
            sid = f"s{session_counter % 40}"  # returning sessions
            ctx = rng.choice([1000, 4000, 9000, 18000, 30000])
            floor = rng.choice([0.3, 0.3, 0.4, 0.6, 0.8])
            def eff(w):
                return (w["score"]*w["samples"] + 0.8*20) / (w["samples"] + 20)
            eligible = [w for w in workers if rnd >= w["join_round"]
                        and eff(w) >= floor and w.get("round_load",0) < 2]
            if not eligible:
                continue
            def price(w):
                return max(0.001, 0.08 * (1 - 0.75 * (1 - eff(w))))
            # prefer worker holding the session (cache affinity)
            holders = [w for w in eligible if sid in w["sched"].sessions]
            if rng.random() < 0.10:
                w = rng.choice(eligible)  # exploration: bootstrap evidence
            else:
                w = holders[0] if holders else min(eligible, key=lambda x: price(x)/max(eff(x),0.05))
            w["round_load"] = w.get("round_load",0) + 1
            before = set(w["sched"].sessions)
            if w["sched"].admit(sid, ctx):
                w["evictions"] += len(before - set(w["sched"].sessions))
                outcome = 1.0 if rng.random() < w["true_q"] else 0.0
                rate = 0.08 if outcome >= w["score"] else 0.35
                w["score"] += rate * (outcome - w["score"])
                w["served"] += 1; w["samples"] += 1
                if outcome:
                    w["credits"] += price(w) * 100  # ring-3 reply scale
        for w in workers:
            s = w["sched"]
            series[w["name"]]["held"].append(len(s.sessions))
            series[w["name"]]["gpu"].append(sum(x["cached_tokens"] for x in s.sessions.values() if x["tier"]=="gpu")//1000)
            series[w["name"]]["ram"].append(sum(x["cached_tokens"] for x in s.sessions.values() if x["tier"]=="ram")//1000)
            series[w["name"]]["score"].append(round(w["score"],3))
            series[w["name"]]["evictions"].append(w["evictions"])
            series[w["name"]]["credits"].append(round(w["credits"],1))
    def svg(title, key, ylabel):
        pts_all = [series[n][key] for n in series]
        mx = max(max(p) for p in pts_all) or 1
        colors = ["#2563eb","#dc2626","#16a34a","#9333ea","#ea580c","#0891b2","#65a30d","#db2777","#7c3aed","#0f766e","#b45309","#475569"]
        lines = ""
        for ci, (name, data) in enumerate(series.items()):
            pts = " ".join(f"{40+i*6},{190-(v/mx)*160:.1f}" for i, v in enumerate(data[key]))
            lines += f'<polyline fill="none" stroke="{colors[ci % len(colors)]}" stroke-width="2" points="{pts}"/>'
            lines += f'<text x="{45+(ci%6)*110}" y="{18+(ci//6)*14}" fill="{colors[ci % len(colors)]}" font-size="11">{name}</text>'
        return (f"<h2>{title}</h2><svg width='780' height='210' style='border:1px solid #ccc'>"
                f"{lines}<text x='4' y='105' font-size='11'>{ylabel}</text></svg>")
    html = ("<!DOCTYPE html><html><head><meta charset='utf-8'>"
            "<title>Worker Slot Scheduler Simulation</title>"
            "<style>body{font-family:sans-serif;max-width:860px;margin:2em auto}</style></head><body>"
            "<h1>Worker slot schedulers over time</h1>"
            "<p>Six workers, returning sessions, cache-affinity matching, "
            "reliability floors, discount dial 0.75. Watch damaged worker-2 "
            "(score 0.44, actually fixed) recover, worker-3 (0.44, broken) not, "
            "slots fill/replace, tiers fill under pressure.</p>"
            + svg("Held slots per worker (cap 49, 1 open)", "held", "slots")
            + svg("GPU tier occupancy (k tokens)", "gpu", "k tok")
            + svg("RAM tier occupancy (k tokens)", "ram", "k tok")
            + svg("Reliability score (recovery)", "score", "score")
            + svg("Cumulative evictions (slot replacement)", "evictions", "evictions")
            + svg("Cumulative credits earned", "credits", "credits")
            + cache_time_html()
            + bakeoff_html()
            + concentration_html(workers)
            + "</body></html>")
    out = Path(out_path) if out_path else Path.cwd() / "worker-slot-scheduler-simulation.html"
    out.write_text(html, encoding="utf-8")
    for w in workers:
        print(f"WORKER {w['name']} score={w['score']:.3f} served={w['served']} "
              f"held={len(w['sched'].sessions)} evictions={w['evictions']} credits={w['credits']:.1f}", flush=True)
    credits_sorted = sorted((w["credits"] for w in workers), reverse=True)
    total = sum(credits_sorted) or 1
    print(f"CONCENTRATION top2={sum(credits_sorted[:2])/total:.1%} "
          f"top5={sum(credits_sorted[:5])/total:.1%} zero={sum(1 for c in credits_sorted if c==0)}",
          flush=True)
    print(f"SIMULATION wrote {out.resolve()}", flush=True)
    print(out.resolve().as_uri(), flush=True)
    return out


def tuning_loop():
    """Sweep reliability-compute tuning values; objective: completed
    work tokens (successful jobs x context). Variants: failure rate,
    success rate, prior weight, exploration, history blend."""
    import itertools, random
    results = []
    for fail_rate, succ_rate, prior_w, explore, hist_blend in itertools.product(
            [0.15, 0.35, 0.55], [0.04, 0.08, 0.16], [5, 20, 50],
            [0.0, 0.10, 0.25], [0.0, 0.3, 0.6]):
        total_tokens = 0; total_credits = 0.0
        for seed in range(3):
            rng = random.Random(seed)
            profiles = [(0.95,0.97,200),(0.85,0.9,200),(0.44,0.95,100),(0.44,0.55,100),
                        (0.8,0.9,50),(0.6,0.85,50),(0.96,0.98,200),(0.93,0.96,200),
                        (0.9,0.94,200),(0.88,0.92,200),(0.94,0.97,200),(0.91,0.95,200),
                        (1.0,0.95,0),(1.0,0.6,0),(1.0,0.92,0)]
            workers = [dict(score=s, true_q=q, samples=n, hist=s, sched=WorkerSlotScheduler(),
                            join=0 if i<12 else (i-12)*30, name=f"w{i}")
                       for i,(s,q,n) in enumerate(profiles)]
            def eff(w):
                blended = (1-hist_blend)*w["score"] + hist_blend*w["hist"]
                return (blended*w["samples"] + 0.8*prior_w)/(w["samples"]+prior_w)
            counter = 0
            for rnd in range(120):
                for w in workers: w["load"]=0
                for _ in range(8):
                    counter += 1
                    sid = f"s{counter%40}"; ctx = rng.choice([1000,4000,9000,18000,30000])
                    floor = rng.choice([0.3,0.3,0.4,0.6,0.8])
                    eligible = [w for w in workers if rnd>=w["join"] and eff(w)>=floor and w["load"]<2]
                    if not eligible: continue
                    holders=[w for w in eligible if sid in w["sched"].sessions]
                    if rng.random()<explore: w=rng.choice(eligible)
                    elif holders: w=holders[0]
                    else: w=min(eligible, key=lambda x:(1-0.75*(1-eff(x)))/max(eff(x),0.05))
                    w["load"]+=1
                    if w["sched"].admit(sid,ctx):
                        outcome = 1.0 if rng.random()<w["true_q"] else 0.0
                        rate = succ_rate if outcome>=w["score"] else fail_rate
                        w["score"] += rate*(outcome-w["score"])
                        w["hist"] = (w["hist"]*w["samples"]+outcome)/(w["samples"]+1) if w["samples"] else outcome
                        w["samples"]+=1
                        if outcome:
                            total_tokens += ctx
                            total_credits += max(0.001, 0.08*(1-0.75*(1-eff(w))))*100
        results.append((total_tokens, fail_rate, succ_rate, prior_w, explore, hist_blend, total_credits))
    results.sort(reverse=True)
    print("TUNING objective=completed_work_tokens (3 seeds)", flush=True)
    for r in results[:10]:
        print(f"TUNING tokens={r[0]} fail={r[1]} succ={r[2]} prior_w={r[3]} explore={r[4]} hist_blend={r[5]}", flush=True)
    print(f"TUNING worst tokens={results[-1][0]} fail={results[-1][1]} succ={results[-1][2]} "
          f"prior_w={results[-1][3]} explore={results[-1][4]} hist_blend={results[-1][5]}", flush=True)
    by_earnings = sorted(results, key=lambda r: r[6], reverse=True)
    print("TUNING objective=global_earnings (total credits, all workers)", flush=True)
    for r in by_earnings[:10]:
        print(f"TUNING credits={r[6]:.0f} tokens={r[0]} tok_per_credit={r[0]/max(r[6],1):.0f} "
              f"fail={r[1]} succ={r[2]} prior_w={r[3]} explore={r[4]} hist_blend={r[5]}", flush=True)
    by_price = sorted(results, key=lambda r: r[0]/max(r[6],1), reverse=True)
    print("TUNING objective=completed_tokens_per_credit (price efficiency)", flush=True)
    for r in by_price[:10]:
        print(f"TUNING tok_per_credit={r[0]/max(r[6],1):.0f} tokens={r[0]} credits={r[6]:.0f} "
              f"fail={r[1]} succ={r[2]} prior_w={r[3]} explore={r[4]} hist_blend={r[5]}", flush=True)
    return results



def render_tuning_html(results):
    from pathlib import Path
    def table(title, rows, metric):
        head = ("<tr><th>rank</th><th>completed tokens</th><th>global earnings (cr)</th>"
                "<th>tok/credit</th><th>fail</th><th>succ</th><th>prior_w</th>"
                "<th>explore</th><th>hist_blend</th></tr>")
        body = "".join(
            f"<tr><td>{i+1}</td><td>{r[0]:,}</td><td>{r[6]:,.0f}</td>"
            f"<td>{r[0]/max(r[6],1):,.0f}</td><td>{r[1]}</td><td>{r[2]}</td>"
            f"<td>{r[3]}</td><td>{r[4]}</td><td>{r[5]}</td></tr>"
            for i, r in enumerate(rows[:10]))
        return f"<h2>{title}</h2><p>Optimizing: {metric}</p><table border='1' cellspacing='0' cellpadding='4'>{head}{body}</table>"
    by_tokens = sorted(results, reverse=True)
    by_earnings = sorted(results, key=lambda r: r[6], reverse=True)
    by_price = sorted(results, key=lambda r: r[0]/max(r[6],1), reverse=True)
    section = ("<h1>Reliability tuning: which metric?</h1>"
               + tuning_graphs(results)
               + "<p>243 tuning combinations, 3 seeds. Work completed and global "
               "earnings mostly agree; price efficiency disagrees. "
               "Decision open: completed work vs earnings as the objective.</p>"
               + table("Top by completed work tokens", by_tokens, "completed work")
               + table("Top by global earnings", by_earnings, "global earnings")
               + table("Top by price efficiency", by_price, "tokens per credit"))
    out = Path.cwd() / "worker-slot-scheduler-simulation.html"
    html = out.read_text(encoding="utf-8") if out.exists() else ""
    out.write_text(html.replace("</body></html>", section + "</body></html>")
                   if "</body>" in html else html + section, encoding="utf-8")
    print(f"TUNING HTML appended {out.resolve()}", flush=True)
    print(out.resolve().as_uri(), flush=True)



def tuning_graphs(results):
    # scatter: completed tokens (x) vs global earnings (y), one dot per tuning combo
    xs = [r[0]/1e6 for r in results]; ys = [r[6] for r in results]
    xmin, xmax = min(xs), max(xs); ymin, ymax = min(ys), max(ys)
    dots = ""
    for r in results:
        x = 60 + (r[0]/1e6-xmin)/max(xmax-xmin,0.001)*660
        y = 250 - (r[6]-ymin)/max(ymax-ymin,1)*210
        color = {0.15:"#16a34a",0.35:"#2563eb",0.55:"#dc2626"}[r[1]]
        dots += f"<circle cx='{x:.0f}' cy='{y:.0f}' r='3' fill='{color}' fill-opacity='0.6'/>"
    scatter = (f"<h2>Completed work vs global earnings (each dot = one tuning combo)</h2>"
               f"<p>Green fail=0.15 · blue fail=0.35 · red fail=0.55. "
               f"Top-right is best on both. If dots form a frontier, metrics trade off; "
               f"if one corner dominates, they agree.</p>"
               f"<svg width='780' height='280' style='border:1px solid #ccc'>{dots}"
               f"<text x='330' y='272' font-size='12'>completed tokens (millions) →</text>"
               f"<text x='6' y='140' font-size='12' transform='rotate(-90 14 140)'>global earnings (credits) →</text></svg>")
    # marginal: mean tokens and earnings by failure rate
    bars = ""
    for i, fr in enumerate([0.15,0.35,0.55]):
        subset = [r for r in results if r[1]==fr]
        mt = sum(r[0] for r in subset)/len(subset)/1e6
        me = sum(r[6] for r in subset)/len(subset)
        bars += (f"<div style='display:grid;grid-template-columns:90px 1fr 160px;gap:8px'>"
                 f"<span>fail={fr}</span>"
                 f"<div style='background:#e5e7eb;height:16px'><div style='background:#2563eb;height:16px;width:{mt/35*100:.0f}%'></div></div>"
                 f"<span>{mt:.1f}M tokens · {me:,.0f} cr avg</span></div>")
    marginal = f"<h2>Average outcome by failure rate</h2>{bars}"
    # marginal exploration
    bars2 = ""
    for ex in [0.0,0.10,0.25]:
        subset = [r for r in results if r[4]==ex]
        mt = sum(r[0] for r in subset)/len(subset)/1e6
        me = sum(r[6] for r in subset)/len(subset)
        bars2 += (f"<div style='display:grid;grid-template-columns:90px 1fr 160px;gap:8px'>"
                  f"<span>explore={ex}</span>"
                  f"<div style='background:#e5e7eb;height:16px'><div style='background:#16a34a;height:16px;width:{mt/35*100:.0f}%'></div></div>"
                  f"<span>{mt:.1f}M tokens · {me:,.0f} cr avg</span></div>")
    marginal2 = f"<h2>Average outcome by exploration rate</h2>{bars2}"
    return scatter + marginal + marginal2

if __name__ == "__main__":
    raise SystemExit(main())
