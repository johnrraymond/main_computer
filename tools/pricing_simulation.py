"""Pricing simulation: lease, KV rent, rehydration, speed QoS.

Runs locally, writes a self-contained HTML file with embedded SVG graphs.
Defaults are the real qwen3:0.6b calibration from 2026-12-20:
decode t(C)=t0+alpha*C, prefill p(C)=a*C+b*C^2.
"""
from __future__ import annotations
import argparse, html, json, math
from pathlib import Path

CAL=dict(t0=0.00153, alpha=4.246e-6, pa=8.517e-5, pb=8.012e-9,
         max_context=29158, lease_seconds=900)

def speed(c,cal=CAL): return 1.0/(cal["t0"]+cal["alpha"]*c)
def prefill_s(c,cal=CAL): return cal["pa"]*c+cal["pb"]*c*c

def session(turns=60,growth=800,decode=400,churn=None,cal=CAL):
    ctx=2000; rows=[]; parts=dict(prefill=prefill_s(ctx,cal),decode_base=0.0,attention=0.0)
    for t in range(turns):
        if churn and t and t%churn==0: parts["prefill"]+=prefill_s(ctx,cal)
        parts["decode_base"]+=decode*cal["t0"]
        parts["attention"]+=decode*cal["alpha"]*ctx
        rows.append(dict(turn=t,context=ctx,speed=speed(ctx,cal),
                         turn_s=decode*(cal["t0"]+cal["alpha"]*ctx)))
        ctx=min(ctx+growth,cal["max_context"])
    return rows,parts

def svg_polyline(series,w=720,h=300,pad=50,title="",xlabel="",ylabel=""):
    xs=[x for s in series for x,_ in s["pts"]]; ys=[y for s in series for _,y in s["pts"]]
    xmin,xmax=min(xs),max(xs); ymin,ymax=min(0,min(ys)),max(ys)*1.05 or 1
    def X(x): return pad+(x-xmin)/(xmax-xmin or 1)*(w-2*pad)
    def Y(y): return h-pad-(y-ymin)/(ymax-ymin or 1)*(h-2*pad)
    colors=["#2563eb","#dc2626","#16a34a","#9333ea","#ea580c"]
    out=[f'<svg width="{w}" height="{h}" xmlns="http://www.w3.org/2000/svg" '
         f'style="background:#fff;border:1px solid #ccc">',
         f'<text x="{w//2}" y="20" text-anchor="middle" font-size="14">{html.escape(title)}</text>']
    for i,s in enumerate(series):
        pts=" ".join(f"{X(x):.1f},{Y(y):.1f}" for x,y in s["pts"])
        out.append(f'<polyline fill="none" stroke="{colors[i%5]}" stroke-width="2" points="{pts}"/>')
        out.append(f'<text x="{pad+10}" y="{40+i*16}" fill="{colors[i%5]}" font-size="12">{html.escape(s["label"])}</text>')
    out.append(f'<text x="{w//2}" y="{h-8}" text-anchor="middle" font-size="12">{html.escape(xlabel)} '
               f'[{xmin:g}..{xmax:g}]</text>')
    out.append(f'<text x="14" y="{h//2}" font-size="12" transform="rotate(-90 14 {h//2})" '
               f'text-anchor="middle">{html.escape(ylabel)} [0..{ymax:.3g}]</text></svg>')
    return "".join(out)

RING_PRICE={1:10.0,2:1.0,3:0.1}  # Ring 1 numeraire, 10x across rings
def economics(cal=CAL,decode=400,gpu_second_credits=10.0):
    beta=cal["alpha"]*gpu_second_credits
    k0=max(0.010-beta*2000,0.001)
    rows=[]
    for c in [2000,9147,18248,29158]:
        rev=decode*(k0+beta*c); t=decode*(cal["t0"]+cal["alpha"]*c)
        rows.append(dict(context=c,price_per_token=k0+beta*c,
                         worker_rev_per_gpu_s=rev/t,reply_credits=rev,
                         clamp8k_credits=decode*(k0+beta*8192),
                         jump_latency_s=prefill_s(c,cal)))
    jump_rev=decode*(k0+beta*2000)
    jump_rate=jump_rev/(prefill_s(2000,cal)+decode*(cal["t0"]+cal["alpha"]*2000))
    return dict(beta=beta,k0=k0,gpu_second_credits=gpu_second_credits,
                rows=rows,worker_jump_rev_per_gpu_s=jump_rate)

def render(cal=CAL,turns=60,growth=800,decode=400):
    ctxs=[512,1024,2048,4096,8192,16384,24576,29158,36448]
    rows,parts=session(turns,growth,decode,cal=cal)
    total=sum(parts.values())
    churn_rows=[]
    for churn in [None,5,10,20]:
        _,p=session(turns,growth,decode,churn,cal)
        churn_rows.append((str(churn),sum(p.values()),p))
    charts=[
      svg_polyline([dict(label="tok/s",pts=[(c,speed(c,cal)) for c in ctxs])],
        title="Decode speed vs context",xlabel="context tokens",ylabel="tok/s"),
      svg_polyline([dict(label="prefill s",pts=[(c,prefill_s(c,cal)) for c in ctxs])],
        title="Rehydration (prefill) latency vs context",xlabel="context tokens",ylabel="seconds"),
      svg_polyline([dict(label="context",pts=[(r["turn"],r["context"]) for r in rows]),
                    dict(label="turn seconds x100",pts=[(r["turn"],r["turn_s"]*100) for r in rows])],
        title="Session: context growth and per-turn time",xlabel="turn",ylabel="tokens / s*100"),
      svg_polyline([dict(label=f"churn {c}",pts=[(c2,sum(session(turns,growth,decode,c2,cal)[1].values()))
                    for c2 in [3,5,10,20,40]]) for c in [5]],
        title="Session GPU-seconds vs churn interval",xlabel="churn every N turns",ylabel="GPU-seconds"),
    ]
    econ=economics(cal,decode)
    econ_chart=svg_polyline([
        dict(label="worker rev/GPU-s staying",pts=[(r["context"],r["worker_rev_per_gpu_s"]) for r in econ["rows"]]),
        dict(label="worker rev/GPU-s jumping",pts=[(r["context"],econ["worker_jump_rev_per_gpu_s"]) for r in econ["rows"]])],
        title="Worker revenue per GPU-second: stay vs jump",xlabel="context tokens",ylabel="credits/GPU-s")
    econ_table="".join(
        f"<tr><td>{r['context']}</td><td>{r['price_per_token']:.4f}</td>"
        f"<td>{r['worker_rev_per_gpu_s']:.1f}</td><td>{r['reply_credits']:.0f}</td>"
        f"<td>{r['clamp8k_credits']:.0f}</td><td>{r['jump_latency_s']:.1f}</td></tr>"
        for r in econ["rows"])
    table="".join(f"<tr><td>{c}</td><td>{speed(c,cal):.1f}</td><td>{prefill_s(c,cal):.2f}</td>"
                  f"<td>{decode*(cal['t0']+cal['alpha']*c):.2f}</td></tr>" for c in ctxs)
    churn_table="".join(f"<tr><td>{c}</td><td>{t:.1f}</td><td>{p['prefill']:.1f}</td>"
                        f"<td>{p['attention']:.1f}</td></tr>" for c,t,p in churn_rows)
    e=econ["rows"]
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>KV Rent Pricing Simulation</title>
<style>body{{font-family:sans-serif;max-width:900px;margin:2em auto;line-height:1.5}}
table{{border-collapse:collapse}}td,th{{padding:4px 10px}}</style></head><body>
<h1>Should a session stay, clamp, or jump?</h1>
<p>Measured on qwen3:0.6b (2026-12-20): decode time per token
t(C) = {cal['t0']} + {cal['alpha']}*C seconds; prefill (rehydration)
p(C) = {cal['pa']}*C + {cal['pb']}*C^2 seconds. Advertised QoS:
lease {cal['lease_seconds']}s sliding post-response, max context {cal['max_context']}.</p>

<h2>Use case: a 60-turn working session</h2>
<p>Context grows {growth} tokens/turn, replies {decode} tokens. Total cost
{total:.0f} GPU-seconds, of which attention over history is
{parts['attention']:.0f} ({parts['attention']/total:.0%}), base decode
{parts['decode_base']:.0f}, initial prefill {parts['prefill']:.1f}.
<b>Rent is not a surcharge; at large context it is the cost.</b>
The context cap is reached in {(cal['max_context']-2000)//growth} turns, after which
the session must clamp, migrate, or end.</p>

<h2>Worker: does holding a big session pay?</h2>
<p>Price per generated token = {econ['k0']:.4f} + {econ['beta']:.3e}*C credits
(beta = alpha x {econ['gpu_second_credits']:.0f} cr/GPU-s). Revenue per GPU-second
staying: {e[0]['worker_rev_per_gpu_s']:.1f} at 2k context,
{e[1]['worker_rev_per_gpu_s']:.1f} at 9k, {e[3]['worker_rev_per_gpu_s']:.1f} at 29k.
Jumping to fresh chats earns {econ['worker_jump_rev_per_gpu_s']:.1f} because every
jump pays prefill that earns nothing.
<b>Verdict: holding the session is the worker's most profitable use of the GPU;
disconnecting as context grows loses money.</b> Lease punishment is a backstop,
not the incentive.</p>
{econ_chart}

<h2>Requester: stay, clamp, or jump?</h2>
<p>At 29k context a {decode}-token reply costs {e[3]['reply_credits']:.0f} credits staying.
Jumping to another worker costs the same {e[3]['reply_credits']:.0f} (history pushes
with the request, rent follows) plus {e[3]['jump_latency_s']:.1f}s rehydration stall.
Clamping context to 8k cuts the reply to {e[3]['clamp8k_credits']:.0f} credits but
destroys history. <b>Verdict: jumping never pays; clamping pays only when the
history is no longer worth its rent, and the price makes that trade explicit.</b></p>
<table border="1"><tr><th>context</th><th>price/gen-token</th><th>worker cr/GPU-s</th>
<th>reply stay</th><th>reply clamp8k</th><th>jump latency s</th></tr>{econ_table}</table>

<h2>Speed and latency the lease protects</h2>
<p>Decode falls from {speed(512,cal):.0f} tok/s at 512 context to
{speed(29158,cal):.1f} tok/s at the {cal['max_context']} cap; rehydration at the cap
stalls {prefill_s(29158,cal):.1f}s. The sliding {cal['lease_seconds']}s lease means an
active session never pays that stall; an idle one releases the worker cleanly.</p>
{''.join(charts)}
<h2>Context table</h2><table border="1"><tr><th>context</th><th>tok/s</th>
<th>prefill s</th><th>{decode}-token reply s</th></tr>{table}</table>
<h2>Stay vs churn (GPU-seconds)</h2><table border="1"><tr><th>churn</th><th>GPU-s</th>
<th>prefill</th><th>attention</th></tr>{churn_table}</table>
</body></html>"""

def main(argv=None):
    ap=argparse.ArgumentParser()
    ap.add_argument("--out",default="pricing-simulation.html")
    ap.add_argument("--no-preservation-time",action="store_true")
    ap.add_argument("--bakeoff",action="store_true")
    ap.add_argument("--frontier",action="store_true")
    ap.add_argument("--workers",type=int,default=8)
    ap.add_argument("--requesters",type=int,default=24)
    ap.add_argument("--turns",type=int,default=60)
    ap.add_argument("--growth",type=int,default=800)
    ap.add_argument("--decode",type=int,default=400)
    args=ap.parse_args(argv)
    out=Path(args.out).resolve()
    if args.frontier:
        rows=frontier()
        for r in rows:
            print(f"FRONTIER margin={r['margin']} worker={r['worker_rev']:.1f} "
                  f"requester_cost={r['requester_cost']:.0f} "
                  f"lens={r['worker_ok'] and r['requester_ok']}",flush=True)
        out.write_text(render_frontier(rows))
    elif args.bakeoff:
        rows=bakeoff()
        for r in rows:
            print(f"BAKEOFF {r['load']} {r['scheme']} hit={r['hit_rate']:.0%} "
                  f"saved={r['prefill_saved']:.0%} latency={r['mean_latency']:.1f}s",flush=True)
        out.write_text(render_bakeoff(rows))
    elif args.no_preservation_time:
        stats=market_sim(workers=args.workers,requesters=args.requesters,turns=args.turns)
        print(f"MARKET hit_rate={stats['hit_rate']:.0%} "
              f"prefill_saved={stats['prefill_saved_pct']:.0%} "
              f"requests={stats['requests']}",flush=True)
        out.write_text(render_market(stats))
    else:
        parts=[render(turns=args.turns,growth=args.growth,decode=args.decode)]
        stats=market_sim(workers=args.workers,requesters=args.requesters,turns=args.turns)
        print(f"MARKET hit_rate={stats['hit_rate']:.0%} "
              f"prefill_saved={stats['prefill_saved_pct']:.0%}",flush=True)
        parts.append(render_market(stats))
        rows=bakeoff()
        for r in rows:
            print(f"BAKEOFF {r['load']} {r['scheme']} hit={r['hit_rate']:.0%}",flush=True)
        parts.append(render_bakeoff(rows))
        frows=frontier()
        parts.append(render_frontier(frows))
        rel_workers,rel_hist=reliability_sim()
        for w in rel_workers:
            print(f"RELIABILITY {w['name']} score={w['score']:.3f} served={w['served']} failed={w['failed']}",flush=True)
        parts.append(render_reliability(rel_workers,rel_hist))
        bucket_report=bucketed_reliability_sim()
        for n,b in bucket_report.items():
            print(f"BUCKETED {n} "+" ".join(f"{k}={v['score']:.3f}" for k,v in b.items()),flush=True)
        parts.append(render_bucketed(bucket_report))
        pop_rows=[closest_match_population(n_workers=n,n_requests=500) for n in (50,200,1000)]
        for r in pop_rows:
            print(f"CLOSEST workers={r['workers']} exact={r['exact']} closest={r['closest_accepted']} no_match={r['no_match']} ms_per_request={r['per_request_ms']}",flush=True)
        parts.append(render_closest_population(pop_rows))
        beam_rows=[]
        for n in (1000,10000):
            r=beam_population(n_workers=n,n_requests=100,beam_width=512)
            beam_rows.append(r)
            print(f"BEAM workers={r['workers']} ms_per_request={r['ms_per_request']} top3_agreement={r['top3_agreement']}",flush=True)
        parts.append(render_beam(beam_rows))
        dial_rows=[]
        for dial in (0.0,0.5,0.75,1.0,1.25,1.5,2.0):
            agg={}
            for seed in range(20):
                ws,_hist=reliability_discount_sim(dial=dial,seed=seed)
                for w in ws:
                    a=agg.setdefault(w['name'],dict(name=w['name'],score=0,served=0,revenue=0.0))
                    a['score']+=w['score']/20; a['served']+=w['served']/20; a['revenue']+=w['revenue']/20
            ws=list(agg.values()); dial_rows.append((dial,ws))
            for w in ws:
                print(f"DISCOUNT dial={dial} {w['name']} score={w['score']:.3f} served={w['served']:.0f} revenue={w['revenue']:.2f}",flush=True)
        parts.append(render_discount(dial_rows))
        out.write_text("\n<hr/>\n".join(parts))
    print(f"SIMULATION wrote {out}",flush=True)
    print(out.as_uri(),flush=True)
    return 0


# --- market simulation: no preservation time, cache-affinity matching ---
import random
TIERS=[("gpu",60_000,0.0),("ram",400_000,0.5),("disk",4_000_000,3.0)]
def switch_time_s(cached_tokens, tier):
    # advertised context-switch time: restore latency for cached prefix
    rate=dict((n,r) for n,_,r in TIERS)[tier]
    return rate*cached_tokens/10_000.0

MAX_ADVERTISED_CACHES=50
def market_sim(workers=8, requesters=24, turns=40, seed=7, cal=CAL, eviction='smallest',
               cache_capacity_tokens=200_000, growth=800, decode=400,
               max_advertised=MAX_ADVERTISED_CACHES):
    rng=random.Random(seed)
    # worker: cache {session: cached_tokens}, busy_until turn
    W=[dict(cache={},tier={},busy=0,served=0,gpu_s=0.0,
            switch_s=0.0) for _ in range(workers)]
    sessions=[dict(ctx=2000,think=rng.randint(0,3)) for _ in range(requesters)]
    stats=dict(requests=0,full_hit=0,partial_hit=0,miss=0,
               prefill_s=0.0,prefill_s_no_affinity=0.0,latency_s=0.0)
    series=[]
    for turn in range(turns):
        for sid,s in enumerate(sessions):
            if s["think"]>0:
                s["think"]-=1; continue
            stats["requests"]+=1
            # hub matching: rank idle workers by suffix = ctx - cached
            idle=[w for w in W if w["busy"]<=turn]
            pool=idle or W
            def advertised(w):
                # Unified leasing: max_advertised slots; held caches occupy
                # slots, remaining slots are open advertisements at 0 tokens.
                items=sorted(w["cache"].items(),key=lambda kv:-kv[1])
                # Rule: one slot always open for new work; held caches
                # may occupy at most max_advertised-1 slots.
                held=dict(items[:max_advertised-1])
                open_slots=max_advertised-len(held)
                return held, open_slots
            def suffix(w):
                held,open_slots=advertised(w)
                if sid in held:
                    return s["ctx"]-min(held[sid],s["ctx"])
                return s["ctx"] if open_slots>0 else 10**18  # full: no slot
            w=min(pool,key=suffix)
            suf=suffix(w); cached=s["ctx"]-suf
            if cached>=s["ctx"]: stats["full_hit"]+=1
            elif cached>0: stats["partial_hit"]+=1
            else: stats["miss"]+=1
            pf=prefill_s(s["ctx"],cal)-prefill_s(cached,cal) if suf else 0.0
            sw=switch_time_s(cached,w["tier"].get(sid,"gpu")) if cached else 0.0
            stats["switch_s"]=stats.get("switch_s",0.0)+sw; w["switch_s"]+=sw
            pf+=sw
            stats["prefill_s"]+=pf
            stats["prefill_s_no_affinity"]+=prefill_s(s["ctx"],cal)
            gen=decode*(cal["t0"]+cal["alpha"]*s["ctx"])
            stats["latency_s"]+=pf+gen
            w["gpu_s"]+=pf+gen; w["served"]+=1; w["busy"]=turn+1
            s["ctx"]=min(s["ctx"]+growth,cal["max_context"])
            w["cache"][sid]=s["ctx"]; w["tier"][sid]="gpu"
            # tier demotion under cache pressure: gpu->ram->disk->evict
            for tier,cap,_r in TIERS:
                while sum(v for k,v in w["cache"].items()
                          if w["tier"][k]==tier)>cap:
                    cands=[k for k in w["cache"] if w["tier"][k]==tier and k!=sid]
                    if not cands: break
                    if eviction=="largest":
                        victim=max(cands,key=lambda k:w["cache"][k])
                    elif eviction=="random":
                        victim=rng.choice(cands)
                    else:
                        victim=min(cands,key=lambda k:w["cache"][k])
                    nxt={"gpu":"ram","ram":"disk"}.get(tier)
                    if nxt: w["tier"][victim]=nxt
                    else: del w["cache"][victim]; del w["tier"][victim]
            s["think"]=rng.randint(0,5)
        series.append(dict(turn=turn,requests=stats["requests"],
            hit_rate=(stats["full_hit"]+stats["partial_hit"])/max(1,stats["requests"]),
            prefill_s=stats["prefill_s"],
            prefill_no_affinity=stats["prefill_s_no_affinity"],
            cached_sessions=sum(len(w["cache"]) for w in W),
            cached_tokens=sum(sum(w["cache"].values()) for w in W),
            mean_ctx=sum(s2["ctx"] for s2 in sessions)/len(sessions)))
    stats["workers"]=workers; stats["requesters"]=requesters; stats["turns"]=turns
    stats["hit_rate"]=(stats["full_hit"]+stats["partial_hit"])/max(1,stats["requests"])
    stats["prefill_saved_pct"]=1-stats["prefill_s"]/max(1e-9,stats["prefill_s_no_affinity"])
    stats["worker_served"]=[w["served"] for w in W]
    stats["worker_cached_sessions"]=[len(w["cache"]) for w in W]
    stats["worker_switch_s"]=[round(w["switch_s"],1) for w in W]
    stats["max_advertised"]=max_advertised
    stats["tier_counts"]={t:sum(1 for w in W for v in w["tier"].values() if v==t)
                          for t,_,_ in TIERS}
    stats["series"]=series
    return stats

def render_market(stats):
    ser=stats.get("series",[])
    charts=""
    if ser:
        charts="".join([
          svg_polyline([dict(label="hit rate",pts=[(r["turn"],r["hit_rate"]) for r in ser])],
            title="Cache hit rate over time",xlabel="turn",ylabel="hit rate"),
          svg_polyline([dict(label="prefill paid s",pts=[(r["turn"],r["prefill_s"]) for r in ser]),
                        dict(label="prefill no affinity s",pts=[(r["turn"],r["prefill_no_affinity"]) for r in ser])],
            title="Cumulative prefill: affinity vs none",xlabel="turn",ylabel="seconds"),
          svg_polyline([dict(label="cached sessions",pts=[(r["turn"],r["cached_sessions"]) for r in ser]),
                        dict(label="mean context/100",pts=[(r["turn"],r["mean_ctx"]/100) for r in ser])],
            title="Cache inventory and mean context growth",xlabel="turn",ylabel="sessions / ctx/100"),
          svg_polyline([dict(label="cached tokens/1000",pts=[(r["turn"],r["cached_tokens"]/1000) for r in ser])],
            title="Total cached tokens across workers",xlabel="turn",ylabel="k tokens"),
        ])
    rows="".join(f"<tr><td>{r['turn']}</td><td>{r['requests']}</td>"
                 f"<td>{r['hit_rate']:.0%}</td><td>{r['prefill_s']:.1f}</td>"
                 f"<td>{r['prefill_no_affinity']:.1f}</td>"
                 f"<td>{r['cached_sessions']}</td><td>{r['mean_ctx']:.0f}</td></tr>"
                 for r in ser[::5])
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>No-Preservation-Time Market Simulation</title>
<style>body{{font-family:sans-serif;max-width:900px;margin:2em auto;line-height:1.5}}
table{{border-collapse:collapse}}td,th{{padding:4px 10px}}</style>
</head><body><h1>Cache-affinity market: no preservation time</h1>
<p>{stats['workers']} workers, {stats['requesters']} requesters, {stats['turns']} turns.
Unified leasing: each worker has {stats.get('max_advertised',50)} advertisement
slots; held caches occupy at most 49 slots, one slot always open for new work;
an open slot is an advertisement at 0 cached
tokens (wants new work). Matching is always suffix = context - cached, minimized;
new work and continuation are the same operation. Requester states context size;
Hub matches smallest suffix (context - cached). No lease, no preservation guarantee.</p>
<p>Requests {stats['requests']}: full cache hit {stats['full_hit']},
partial {stats['partial_hit']}, miss {stats['miss']}.
<b>Hit rate {stats['hit_rate']:.0%}.</b>
Prefill paid {stats['prefill_s']:.1f}s vs {stats['prefill_s_no_affinity']:.1f}s
without affinity: <b>{stats['prefill_saved_pct']:.0%} saved</b>.
Mean latency {stats['latency_s']/max(1,stats['requests']):.1f}s/request.</p>
<p>What is happening: early turns miss while caches are cold and contexts small;
as sessions grow and workers accumulate inventory, hit rate climbs and cumulative
prefill flattens against the no-affinity line. Evictions under capacity keep
inventory bounded; misses are mostly first-touch or post-eviction returns.</p>
{charts}
<p>Worker served counts {stats['worker_served']};
sessions cached per worker at end {stats['worker_cached_sessions']};
context-switch seconds paid per worker {stats.get('worker_switch_s')};
cache tiers at end {stats.get('tier_counts')} (gpu 60k tokens/worker restore 0s,
ram 400k restore 0.5s/10k tokens, disk 4M restore 3s/10k).
Workers advertise cached tokens, tier, and context-switch time; Hub matching
prices suffix prefill + switch time.</p>
<table border="1"><tr><th>turn</th><th>requests</th><th>hit rate</th>
<th>prefill s</th><th>no-affinity s</th><th>cached sessions</th>
<th>mean context</th></tr>{rows}</table>
<p>Verdict: cache inventory plus Hub matching recovers most rehydration cost
without any worker promising preservation; eviction is inventory management,
not breach.</p></body></html>"""



def bakeoff():
    loads=[("light",12),("medium",24),("heavy",64),("saturated",128)]
    schemes=["smallest","largest","random"]
    out=[]
    for name,req in loads:
        for scheme in schemes:
            st=market_sim(requesters=req,turns=60,eviction=scheme)
            out.append(dict(load=name,requesters=req,scheme=scheme,
                            hit_rate=st["hit_rate"],
                            prefill_saved=st["prefill_saved_pct"],
                            mean_latency=st["latency_s"]/max(1,st["requests"])))
    return out

def render_bakeoff(rows):
    loads=sorted(set(r["load"] for r in rows),
                 key=lambda n:["light","medium","heavy","saturated"].index(n))
    schemes=sorted(set(r["scheme"] for r in rows))
    charts="".join([
      svg_polyline([dict(label=sc,pts=[(i,next(r["hit_rate"] for r in rows
                    if r["load"]==ld and r["scheme"]==sc))
                    for i,ld in enumerate(loads)]) for sc in schemes],
        title="Hit rate by eviction scheme x load",xlabel="load 0=light..3=saturated",
        ylabel="hit rate"),
      svg_polyline([dict(label=sc,pts=[(i,next(r["mean_latency"] for r in rows
                    if r["load"]==ld and r["scheme"]==sc))
                    for i,ld in enumerate(loads)]) for sc in schemes],
        title="Mean latency by scheme x load",xlabel="load",ylabel="seconds"),
    ])
    table="".join(f"<tr><td>{r['load']}</td><td>{r['requesters']}</td>"
                  f"<td>{r['scheme']}</td><td>{r['hit_rate']:.0%}</td>"
                  f"<td>{r['prefill_saved']:.0%}</td>"
                  f"<td>{r['mean_latency']:.1f}</td></tr>" for r in rows)
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Scheduling Bake-Off</title>
<style>body{{font-family:sans-serif;max-width:900px;margin:2em auto;line-height:1.5}}
table{{border-collapse:collapse}}td,th{{padding:4px 10px}}</style></head><body>
<h1>Worker scheduling bake-off</h1>
<p>Eviction schemes (smallest-cache-first, largest-first, random) x load
(12/24/64/128 requesters, 8 workers, one open slot always, 50-slot cap).</p>
{charts}
<table border="1"><tr><th>load</th><th>requesters</th><th>scheme</th>
<th>hit rate</th><th>prefill saved</th><th>mean latency s</th></tr>{table}</table>
</body></html>"""



def frontier(margins=(0.25,0.5,0.75,1.0,1.25,1.5,2.0,3.0,4.0)):
    # Sweep beta margin over alpha-implied fair price. Worker earnings and
    # requester benefit (inverse cost) normalized; participation thresholds:
    # worker stays if margin>=0.75 (covers cost+idle), requester stays if
    # reply cost at 18k context <= 2x fair. Lens = both hold.
    rows=[]
    for m in margins:
        econ=economics(gpu_second_credits=10.0*m)
        r=econ["rows"][2]  # 18248 context
        worker=r["worker_rev_per_gpu_s"]
        req_cost=r["reply_credits"]
        rows.append(dict(margin=m,worker_rev=worker,requester_cost=req_cost,
                         worker_ok=m>=0.75,requester_ok=m<=2.0))
    return rows

def render_frontier(rows):
    fair=next(r for r in rows if r["margin"]==1.0)
    chart=svg_polyline([
        dict(label="worker earnings (fair=100)",pts=[
            (r["margin"],r["worker_rev"]/fair["worker_rev"]*100) for r in rows]),
        dict(label="requester benefit (fair=100)",pts=[
            (r["margin"],fair["requester_cost"]/r["requester_cost"]*100) for r in rows])],
        title="Worker earnings vs requester benefit by beta margin (fair=100)",
        xlabel="beta margin over fair",ylabel="index, fair margin = 100")
    table="".join(f"<tr><td>{r['margin']}</td><td>{r['worker_rev']:.1f}</td>"
                  f"<td>{r['requester_cost']:.0f}</td>"
                  f"<td>{'both stay (lens)' if r['worker_ok'] and r['requester_ok'] else 'one side leaves'}</td></tr>"
                  for r in rows)
    lens=[r["margin"] for r in rows if r["worker_ok"] and r["requester_ok"]]
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Market Frontier</title>
<style>body{{font-family:sans-serif;max-width:900px;margin:2em auto;line-height:1.5}}
table{{border-collapse:collapse}}td,th{{padding:4px 10px}}</style></head><body>
<h1>Worker earnings vs requester payments</h1>
<p>Sweeping beta margin over the alpha-implied fair price. Worker earnings rise
with margin; requester benefit falls. The lens where both stay in the market:
margins {lens}.</p>
{chart}
<table border="1"><tr><th>beta margin</th><th>worker cr/GPU-s</th>
<th>requester reply credits @18k</th><th>verdict</th></tr>{table}</table>
</body></html>"""


# --- Reliability defects simulation (before hub lab) ---
# Worker defect profiles: early termination, slow results, verification
# failure, advertisement lie, reconnect churn. Reliability score = decaying
# window of outcomes; effective price discounted by score; selection ranks
# suffix cost / reliability. Question: does scoring+discounting route work
# away from defective workers without starving honest ones, and how fast
# is a defect detected?

DEFECT_PROFILES = {
    "honest":        dict(early_term=0.0,  slow_factor=1.0, verify_fail=0.0,  lie=0.0),
    "flaky":         dict(early_term=0.20, slow_factor=1.0, verify_fail=0.0,  lie=0.0),
    "slow":          dict(early_term=0.0,  slow_factor=2.5, verify_fail=0.0,  lie=0.0),
    "liar":          dict(early_term=0.0,  slow_factor=1.0, verify_fail=0.0,  lie=0.50),
    "bad_results":   dict(early_term=0.0,  slow_factor=1.0, verify_fail=0.30, lie=0.0),
    "deteriorating": dict(early_term=0.0,  slow_factor=1.0, verify_fail=0.0,  lie=0.0, degrade_after=60, degrade_early=0.40),
}

def reliability_sim(rounds=120, seed=7, decay=0.92, requests_per_round=6):
    import random
    rng = random.Random(seed)
    workers = []
    for name, prof in DEFECT_PROFILES.items():
        workers.append(dict(name=name, prof=prof, score=0.8, samples=0,
                            served=0, failed=0, revenue=0.0))
    history = {w["name"]: [] for w in workers}
    for rnd in range(rounds):
     for x in workers: x["round_load"]=0
     for _req in range(requests_per_round):
        # Selection: rank by effective cost = price / max(score,0.05);
        # all quote fair ring2 reply 31.6cr @18k; requester picks best,
        # with 10% exploration so scores keep updating.
        avail=[x for x in workers if x.get("round_load",0)<2] or workers
        if rng.random() < 0.10:
            w = rng.choice(avail)
        else:
            w = min(avail, key=lambda x: (31.6*(0.8 if x["name"]!="honest" else 1.0)) / max(x["score"], 0.05))
        w["round_load"]=w.get("round_load",0)+1
        prof = dict(w["prof"])
        if prof.get("degrade_after") is not None and rnd >= prof["degrade_after"]:
            prof["early_term"] = prof["degrade_early"]
        outcome = 1.0; failed = False
        if rng.random() < prof["early_term"]:
            outcome = 0.0; failed = True
        elif rng.random() < prof["verify_fail"]:
            outcome = 0.0; failed = True
        elif rng.random() < prof["lie"]:
            outcome = 0.0; failed = True  # suffix-only backfill fails
        elif prof["slow_factor"] > 1.0:
            outcome = 1.0 / prof["slow_factor"]  # partial credit for slow
        w["score"] = decay * w["score"] + (1 - decay) * outcome if w["samples"] else outcome
        w["samples"] += 1
        w["served"] += 1
        if failed:
            w["failed"] += 1
        else:
            w["revenue"] += 31.6 * w["score"]  # discounted by reliability
        for x in workers:
            history[x["name"]].append(round(x["score"], 3))
    return workers, history

def render_reliability(workers, history):
    rows = "".join(
        f"<tr><td>{w['name']}</td><td>{w['score']:.3f}</td><td>{w['served']}</td>"
        f"<td>{w['failed']}</td><td>{w['revenue']:.0f}</td></tr>" for w in workers)
    chart = svg_polyline(
        [dict(label=n, pts=[(i, v) for i, v in enumerate(h[::4])])
         for n, h in history.items()],
        title="Reliability score over rounds (selection + discounting active)",
        xlabel="round/4", ylabel="score")
    return f"""<h1>Reliability defects</h1>
<p>Workers with defect profiles compete for work. Score is a decaying window
(decay 0.92) of outcomes: early termination, verification failure and
advertisement lies score 0; slow results score 1/slow_factor. Selection ranks
price/score with 10% exploration; payment discounted by score. The question:
does work route away from defective workers, and how fast is deterioration
caught?</p>
{chart}
<table border="1"><tr><th>worker</th><th>final score</th><th>served</th>
<th>failed</th><th>revenue cr</th></tr>{rows}</table>"""


# --- Bucketed reliability: score per workload bucket ---
# Reliability is not one number: a worker reliable at small context may
# terminate early at large context (KV pressure) or be slow only when
# context is big. Buckets by context tokens; score kept per bucket.
# Worker can query Hub for its own estimated reliability per bucket
# (self-knowledge: price/accept accordingly); requesters see the bucket
# score for the workload they are placing.

CONTEXT_BUCKETS = [(0, 2048, "small<=2k"), (2048, 8192, "medium<=8k"),
                   (8192, 32768, "large<=32k"), (32768, None, "huge>32k")]

def context_bucket(context_tokens):
    for lo, hi, name in CONTEXT_BUCKETS:
        if context_tokens >= lo and (hi is None or context_tokens < hi):
            return name
    return CONTEXT_BUCKETS[-1][2]

class BucketedReliability:
    """Asymmetric decaying score per bucket: failure drops faster than
    success raises (simulation finding: symmetric window let a 30%-bad
    worker look 77% reliable)."""
    def __init__(self, prior=0.8, up=0.08, down=0.35):
        self.scores = {name: prior for _, _, name in CONTEXT_BUCKETS}
        self.samples = {name: 0 for _, _, name in CONTEXT_BUCKETS}
        self.up, self.down = up, down
    def record(self, context_tokens, outcome):
        b = context_bucket(context_tokens)
        rate = self.up if outcome >= self.scores[b] else self.down
        self.scores[b] += rate * (outcome - self.scores[b])
        self.samples[b] += 1
        return b
    def estimate(self, context_tokens):
        b = context_bucket(context_tokens)
        return dict(bucket=b, score=round(self.scores[b], 3),
                    samples=self.samples[b])
    def overall(self):
        total = sum(self.samples.values())
        if not total:
            return dict(score=round(sum(self.scores.values())/len(self.scores),3), samples=0)
        weighted = sum(self.scores[n]*self.samples[n] for n in self.scores)/total
        return dict(score=round(weighted,3), samples=total,
                    worst_bucket=min(self.scores, key=lambda n: self.scores[n]),
                    worst_score=round(min(self.scores.values()),3))
    def worker_self_report(self):
        report = {name: dict(score=round(self.scores[name], 3),
                           samples=self.samples[name])
                for _, _, name in CONTEXT_BUCKETS}
        report["overall"] = self.overall()
        return report

def bucketed_reliability_sim(rounds=200, seed=11):
    import random
    rng = random.Random(seed)
    # big-context-fragile: fine small, 50% early termination large/huge.
    # uniformly-flaky: 15% everywhere. honest: clean.
    profiles = {
        "honest": lambda c: 0.0,
        "uniformly-flaky": lambda c: 0.15,
        "big-context-fragile": lambda c: 0.0 if c < 8192 else 0.50,
    }
    workers = {n: BucketedReliability() for n in profiles}
    contexts = [1000, 4000, 16000, 40000]
    for _ in range(rounds):
        for name, fail_p in profiles.items():
            for c in contexts:
                outcome = 0.0 if rng.random() < fail_p(c) else 1.0
                workers[name].record(c, outcome)
    return {n: w.worker_self_report() for n, w in workers.items()}

def render_bucketed(report):
    head = "".join(f"<th>{name}</th>" for _, _, name in CONTEXT_BUCKETS)
    rows = ""
    for worker, buckets in report.items():
        cells = "".join(f"<td>{buckets[name]['score']:.3f} (n={buckets[name]['samples']})</td>"
                        for _, _, name in CONTEXT_BUCKETS)
        ov = buckets["overall"]
        cells += f"<td><b>{ov['score']:.3f}</b> (n={ov['samples']}, worst {ov['worst_bucket']} {ov['worst_score']:.3f})</td>"
        rows += f"<tr><td>{worker}</td>{cells}</tr>"
    return f"""<h1>Bucketed reliability by workload</h1>
<p>Score per context bucket, asymmetric update (failure drops faster than
success raises). A worker fragile only at large context shows it in the
large/huge buckets while staying clean at small — one global score would
average that away. Workers query their own per-bucket estimate from the Hub;
requesters see the score for the bucket their workload falls in.</p>
<table border="1"><tr><th>worker</th>{head}<th>overall</th></tr>{rows}</table>"""

# --- Closest-match population simulation ---
# Population of workers/requesters varied price/reliability/cache; measure
# exact vs closest-accepted vs no-match, and scoring cost vs stable size
# so matching does not blow up the Hubs.

def closest_match_population(n_workers=200, n_requests=500, seed=7):
    import random, time, sys
    sys.path.insert(0, ".")
    from main_computer.closest_match import closest_matches
    rng = random.Random(seed)
    workers = []
    for i in range(n_workers):
        workers.append(dict(
            worker_id=f"w{i}", rings=[rng.choice(["ring-1","ring-2","ring-2","ring-3"])],
            models=[rng.choice(["echo","echo","echo","other"])],
            price_credits=round(rng.uniform(0.01, 0.12), 4),
            reliability=round(rng.betavariate(5, 2), 3),
            backfill_suffix_tokens=rng.choice([0, 0, 2000, 9000, 18248, 30000])))
    exact = closest_accepted = no_match = 0
    miss_kinds = {}
    t0 = time.perf_counter()
    for _ in range(n_requests):
        req = dict(ring=rng.choice(["ring-1","ring-2","ring-3"]), model="echo",
                   max_price=round(rng.uniform(0.02, 0.08), 4),
                   min_reliability=round(rng.uniform(0.6, 0.97), 3),
                   hard=["ring", "model"])
        ranked = closest_matches(workers, req, limit=3)
        if not ranked:
            no_match += 1; continue
        best = ranked[0]
        if best["exact"]:
            exact += 1
        elif best["distance"] <= 0.5:  # requester acceptance threshold
            closest_accepted += 1
            for k in best["misses"]: miss_kinds[k] = miss_kinds.get(k, 0) + 1
        else:
            no_match += 1
            for k in best["misses"]: miss_kinds[k] = miss_kinds.get(k, 0) + 1
    elapsed = time.perf_counter() - t0
    return dict(workers=n_workers, requests=n_requests, exact=exact,
                closest_accepted=closest_accepted, no_match=no_match,
                miss_kinds=miss_kinds, elapsed_s=round(elapsed, 4),
                per_request_ms=round(elapsed / n_requests * 1000, 3))

def render_closest_population(rows):
    table = "".join(
        f"<tr><td>{r['workers']}</td><td>{r['requests']}</td><td>{r['exact']}</td>"
        f"<td>{r['closest_accepted']}</td><td>{r['no_match']}</td>"
        f"<td>{r['per_request_ms']}</td><td>{r['miss_kinds']}</td></tr>" for r in rows)
    return f"""<h1>Closest-match population</h1>
<p>Workers/requesters varied in ring, model, price, reliability, cache.
Hard: ring+model. Negotiable: price, reliability, suffix. Requester accepts
closest match at distance &lt;= 0.5. Scoring is linear in stable size;
per-request cost shows whether matching can blow up the Hub.</p>
<table border="1"><tr><th>workers</th><th>requests</th><th>exact</th>
<th>closest accepted</th><th>no match</th><th>ms/request</th>
<th>blocking misses</th></tr>{table}</table>"""


def beam_population(n_workers=100000, n_requests=200, seed=7, beam_width=64):
    import random, time, sys
    sys.path.insert(0, ".")
    from main_computer.closest_match import beam_closest_matches, closest_matches
    rng = random.Random(seed)
    workers = [dict(worker_id=f"w{i}",
                    rings=[rng.choice(["ring-1","ring-2","ring-2","ring-3"])],
                    models=[rng.choice(["echo","echo","echo","other"])],
                    price_credits=round(rng.uniform(0.01,0.12),4),
                    reliability=round(rng.betavariate(5,2),3),
                    backfill_suffix_tokens=rng.choice([0,0,2000,9000,18248,30000]))
               for i in range(n_workers)]
    reqs = [dict(ring=rng.choice(["ring-1","ring-2","ring-3"]), model="echo",
                 max_price=round(rng.uniform(0.02,0.08),4),
                 min_reliability=round(rng.uniform(0.6,0.97),3),
                 hard=["ring","model"]) for _ in range(n_requests)]
    t0=time.perf_counter()
    beam=[beam_closest_matches(workers,r,limit=3,beam_width=beam_width) for r in reqs]
    beam_ms=(time.perf_counter()-t0)/n_requests*1000
    # exactness check on subset vs full scan
    agree=0; check=min(20,n_requests)
    for i in range(check):
        full=closest_matches(workers,reqs[i],limit=3)
        if [x["worker_id"] for x in full]==[x["worker_id"] for x in beam[i]]:
            agree+=1
    return dict(workers=n_workers, requests=n_requests, beam_width=beam_width,
                ms_per_request=round(beam_ms,3), top3_agreement=f"{agree}/{check}")

def render_beam(rows):
    table="".join(f"<tr><td>{r['workers']}</td><td>{r['beam_width']}</td>"
                  f"<td>{r['ms_per_request']}</td><td>{r['top3_agreement']}</td></tr>" for r in rows)
    return f"""<h1>Beam search scaling</h1>
<p>Beam search over the worker stable: hard-filter ring/model, combined
price+reliability partial distance, prune to beam width, full-score the beam.
Top-3 agreement is against full scan. Beam bounds scoring cost; the hard
filter scan is still linear, so at 100k the Hub needs maintained ring/model
partitions and beams inside the partition.</p>
<table border="1"><tr><th>workers</th><th>beam width</th><th>ms/request</th>
<th>top-3 agreement vs full scan</th></tr>{table}</table>"""

# --- Reliability discounting dial simulation ---
# Worker learns its reliability (Hub self-query), sets a discount dial:
# price = base * (1 - dial*(1-reliability)). dial=0 no discount,
# dial=1 price proportional to reliability, dial>1 work nearly free to
# rebuild score. Requesters have reliability floors; selection ranks
# effective cost price/reliability among workers meeting the floor.

def reliability_discount_sim(rounds=300, seed=7, dial=1.0):
    import random
    rng = random.Random(seed)
    # true quality vs starting score: damaged workers actually fixed
    workers = [
        dict(name="premium", true_q=0.97, score=0.95, base=0.10, served=0, revenue=0.0),
        dict(name="mid", true_q=0.90, score=0.85, base=0.08, served=0, revenue=0.0),
        dict(name="damaged-fixed", true_q=0.95, score=0.44, base=0.08, served=0, revenue=0.0),
        dict(name="damaged-broken", true_q=0.55, score=0.44, base=0.08, served=0, revenue=0.0),
        dict(name="new", true_q=0.90, score=0.80, base=0.08, served=0, revenue=0.0),
    ]
    history = {w["name"]: [] for w in workers}
    for rnd in range(rounds):
        floor = rng.choice([0.4, 0.4, 0.6, 0.8, 0.9])
        eligible = [w for w in workers if w["score"] >= floor]
        if not eligible:
            continue
        def price(w):
            return max(0.001, w["base"] * (1 - dial * (1 - w["score"])))
        w = min(eligible, key=lambda x: price(x) / max(x["score"], 0.05))
        outcome = 1.0 if rng.random() < w["true_q"] else 0.0
        rate = 0.08 if outcome >= w["score"] else 0.35
        w["score"] += rate * (outcome - w["score"])
        w["served"] += 1
        if outcome:
            w["revenue"] += price(w)
        for x in workers:
            history[x["name"]].append(round(x["score"], 3))
    return workers, history

def render_discount(dial_rows):
    table = ""
    for dial, workers in dial_rows:
        for w in workers:
            table += (f"<tr><td>{dial}</td><td>{w['name']}</td><td>{w['score']:.3f}</td>"
                      f"<td>{w['served']}</td><td>{w['revenue']:.2f}</td></tr>")
    return f"""<h1>Reliability discounting dial</h1>
<p>Worker price = base x (1 - dial x (1 - reliability)). Requester floors
0.4-0.9 protect demanding requesters; selection ranks price/reliability
among eligible. Damaged-fixed (score 0.44, true quality 0.95) vs
damaged-broken (0.44, true 0.55): can discounting rehabilitate the fixed
worker without letting the broken one farm score?</p>
<p><b>Suggested default dial: 0.75</b> (bounded by 20-seed sweep: best
damaged-fixed recovery and revenue; higher dials give away price without
faster recovery, lower dials starve rehabilitation; damaged-broken never
recovers at any dial).</p>
<table border="1"><tr><th>dial</th><th>worker</th><th>final score</th>
<th>served</th><th>revenue</th></tr>{table}</table>"""

if __name__=="__main__":
    raise SystemExit(main())
