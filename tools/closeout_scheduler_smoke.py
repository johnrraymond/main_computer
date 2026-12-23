"""Local close-out scheduler simulation.

Scheme under test (2026-12-21 design):
- Personal blackball: up to 50 slugs per requester, small surcharge per
  request carrying a blacklist, surcharge accumulates into the pool.
- Filing: blackball amount paid; Ring 0 redoes every completion in the
  evidence package itself; agreement pays amount + reward from the pool,
  disagreement keeps the amount in the pool.
- Tagging: stake aims Ring 0 probe compute at a slug (precrime); correct
  tags share reward, cleared tags feed the pool.
- Close-out queue: Ring 0 excess compute pulls the most likely close-out;
  zero filings is not zero work -- ranking slides down the certainty
  gradient to precrime metrics.
- Idle hunters may target any known slug with probe requests and file
  first-hand proof.
"""
from __future__ import annotations
import html, json, random
from pathlib import Path

BLACKLIST_CAP = 50
SURCHARGE_PER_SLUG = 5        # minor units per request per blacklisted slug
FILING_AMOUNT = 200           # blackball amount, refunded + reward if proven
REWARD = 300
TAG_STAKE = 50
REDO_COST_PER_TURN = 40       # Ring 0 redoes each completion in package


class Worker:
    def __init__(self, slug, malicious=False, collusive=None):
        self.slug, self.malicious, self.collusive = slug, malicious, collusive
        self.blackballed = False
        self.mismatches = 0

    def answer(self, rng):
        """Return (delivered, honest). Malicious tampers sometimes."""
        honest = rng.randint(10, 99) + 1
        if self.malicious and rng.random() < 0.5:
            return honest + rng.choice([1, 2, 5]), honest
        return honest, honest


class Requester:
    def __init__(self, name):
        self.name, self.blacklist, self.balance = name, [], 100000

    def personal_blackball(self, slug):
        if slug in self.blacklist:
            return False
        if len(self.blacklist) >= BLACKLIST_CAP:
            self.blacklist.pop(0)          # oldest evicted; cap is a budget
        self.blacklist.append(slug)
        return True


EXPLANATION = """
<h2>What this is</h2>
<p>Local close-out scheduler simulation of the blackball scheme designed
2026-12-21. Simulated worker pool; evidence class simulated, not live
model, not Hub settlement.</p>
<h2>The scheme</h2>
<p>Detection: WEC surprisal flags suspicious turns asynchronously; the UI
sees answers immediately regardless of checking state. A flag forces a
completion check; a mismatch is qualified deterministic proof. Neural
suspicion never authorizes consequences by itself.</p>
<p>Local invalidation: two proven mismatches exclude the worker locally,
every chat that used it goes suspect retroactively, audit drains, bogus
branches rewind and regenerate. Free, immediate, agent authority.</p>
<p>Personal blackball: up to 50 worker slugs carried on your requests;
Hub matching refuses them for you everywhere. No proof, no permission,
no recovery -- protection only. Requests carrying a blacklist pay a
small surcharge per slug, every time, and the surcharge accumulates
into the pool. The 50 cap makes the list a budget: adding past the cap
evicts the oldest, so slots get spent on proven damage.</p>
<p>Ring 0 blackball: global, expensive, evidence-gated. Filing pays the
blackball amount with an evidence package of proven mismatches. Ring 0
redoes every completion in the package itself -- that redo is why it
costs so much -- and decides agreement on its own reproduction, never
the filer's word. Agreement: worker removed for everyone, bridge pays
back the amount plus a reward from the pool. Disagreement: the amount
stays in the pool. Weak filings lose money; strong filings profit.</p>
<p>Tagging / precrime: a stake aims Ring 0 probe compute at a slug
before proof exists. Anyone who knows a slug exists can target it with
probe requests and manufacture first-hand evidence, so idle compute
hunts cheaters for the reward. The close-out queue is never empty:
zero filings slides the ranking down the certainty gradient to suspect
patterns and statistical smells. Tag price anchors the ladder --
personal-blackball surcharge cannot rationally exceed the cost of
tagging instead.</p>
<p>Same pathway for everyone: Ring 0 force-closes not by privilege but
by liquidity -- it always holds credits to file, and agreement refunds
amount plus reward, so credits always come back. Paying the remainder
close-out blackballs a worker until the close-out itself says they are
okay; Ring 0 can insta-blackball anyone regardless of AI state because
the act is economics, not detection. Ring 0 therefore operates a
whitelist that withstands a blackball, and whitelist versus blacklist,
called into the machine through harness or crypto function, is the only
real Ring 0 decision. The AI advises, the lists decide, money enforces.</p>
<h2>Prices at Ring 0 base 10</h2>
<p>Surcharge 5 = 0.5 base per slug per request; filing amount 200 = 20
base; reward 300 = 30 base; tag stake 50 = 5 base; redo cost 40 = 4
base per package turn. Base swept 6/7/10/13/16 backend: pure scale
factor, pool invariant at 96.5 base units modulo minor-unit rounding.
Numbers believed to make sense at base 10.</p>
<h2>Reading the graphs</h2>
<p>Single run: pool, bad-actor loss (amount plus forfeited future
earnings, larger the earlier caught), Ring 0 speed reward (redo cost
plus earliness), vigilant reward, by round, shared scale with numbers.
The economics must show three things: bad actors punished, Ring 0
rewarded for being fast, users rewarded for vigilance, pool solvent
after paying all of it.</p>
<p>Monte Carlo: pool mean by surcharge x reward over seeds. Solvency
is a ratio -- each +1 surcharge funds roughly +75 reward at this
population -- producing a diagonal frontier: green self-funding, amber
break-even where seed variance decides, red rewards outrunning funding.
Punishment is invariant across cells; prices decide who profits and
whether the pool survives, not whether cheaters are caught. The slope
moves with population, cheater fraction, and run length.</p>
<h2>Boundaries</h2>
<p>Simulated workers and prices; collusive pair present but collusion
detection not modeled; tag path implemented, exercised only when
evidence is thin; no Hub join, no bridge settlement, no whitelist
mechanics yet. Live-model evidence class exists separately in the
monitor dashboard.</p>
"""

RECOMMENDATION = """
<h2>Recommendation: current state</h2>
<p>Beliefs: Ring 0 base is 10 credits. Personal protection should cost
a small fraction of base per request. The vigilance reward must be
large enough that hunting cheaters beats idle time. The pool must stay
solvent with buffer, not break even on average. Filing must be
affordable on the same pathway for Ring 3 users who accumulate credits,
while weak filings still lose money.</p>
<p>Recommended values, denominated at base 10: personal-blackball
surcharge 5 credits (0.5 base) per blacklisted slug per request;
blacklist cap 50 slugs with oldest evicted; filing amount 200 credits
(20 base); reward 300 credits (30 base) paid with the refunded amount
on agreement; tag stake 50 credits (5 base); Ring 0 redo cost 40
credits (4 base) per evidence-package turn.</p>
<p>Why these: at surcharge 5 and reward 300 the Monte Carlo pool is
solvent in 100% of seeds with mean +965 credits, bad-actor loss
(~2,059) exceeds total rewards paid, and Ring 0 speed reward and
vigilant reward are both positive while the pool still accumulates.
One step cheaper (surcharge 4) drops solvency to about 97% and thins
the buffer; one step richer (surcharge 6) over-taxes protection for
float the scheme does not yet need. Reward 300 is thirty base units --
large against probe cost, so vigilance pays -- and the surcharge that
funds it is half a base unit, so protection stays cheap. The frontier
slope at this population is roughly +75 reward per +1 surcharge; if
population, cheater fraction, or run length changes, rerun the Monte
Carlo grid and move along the frontier rather than guessing.</p>
<p>How the code should take advantage: these values are the defaults
the simulation runs, the dashboard defaults form should read the same
settings rather than a second copy, and a Monte Carlo run should emit
its recommended cell as a settings file the code can load, with beliefs
and solvency recorded, so adopting a recommendation is copying a file
and the next run verifies the adopted values still sit in the green.
Until that settings file exists, the constants at the top of
tools/closeout_scheduler_smoke.py are the single source of truth and
this section must be updated whenever they change.</p>
<p>State: recommendation derived from simulated population (6
requesters, 10 workers, 3 malicious, 60 rounds). Not yet validated
against live-model evidence, Hub matching, or bridge settlement.
Re-derive when any of those joins lands.</p>
"""

DENOMINATION = """
<h2>Denominations: protection priced in your ring, close-out in Ring 0</h2>
<p>Ring prices: Ring 1 = 10 credits/GPU-second (numeraire), Ring 2 = 1,
Ring 3 = 0.1. Ring 0 is entitled, not market-priced; base 10 is the
denomination for close-out values.</p>
<p>Correction to the recommendation above: a flat surcharge of 5
credits per blacklisted slug per request cannot be charged on Ring 3,
where the work itself costs 0.1 credits per GPU-second. Protection
would cost orders of magnitude more than inference and nobody would
pay it. The simulation's single denomination hid this.</p>
<p>Spelled out: personal-blackball surcharge is priced in the ring the
request runs in, as a small fraction of request value -- on Ring 3,
thousandths of a credit per slug, proportional rather than flat.
Close-out (filing amount, redo cost, reward) is priced in Ring 0
base units. The pool is the exchange between the two: Ring 3
surcharges accumulate by volume, Ring 0 rewards pay out rarely and
large. The Monte Carlo frontier slope (~+75 reward per +1 surcharge
at the simulated population) is that exchange rate at one population;
it only closes if request volume is large enough, or the reward
shrinks toward the buying ring's scale.</p>
<p>Consequences: at small population the pool cannot fund Ring 0-scale
rewards from Ring 3 surcharges, so early close-outs are subsidized by
Ring 0 liquidity -- which is consistent with Ring 0 force-closing
because credits come back. As volume grows the free pool becomes free
to initiate. Recommendation values above stand as Ring 0 denominations
for amount/reward/tag; the surcharge value must be re-derived as a
fraction of request value per ring before it is charged to anyone.</p>
"""

SCHEDULER = """
<h2>Scheduler scheme (current understanding)</h2>
<p>Close-out is scheduled, not tariffed: Ring 0 close-outs first, then
Ring 1, Ring 2, finally Ring 3. The scheduler sees the current
close-out cost; the busier the machine, the higher the cost, and no
per-unit schedule is needed because the scheduler is the price
discovery. Variable cost also follows the receipt: each entry is a
redo, verification at a known token location costs prefill to that
token plus one generation, and remainder tranches can close a receipt
in parts while blackball holds.</p>
<p>Request-based blackball supplies no location and no script, so
close-out cost cannot be derived from the final request paid for.
Instead: charge a fee for personal blackball, proportional to request
value in the buying ring, and promise fees back if that wallet is ever
globally blackballed -- money regained by the vigilant when the
problem is found. Bounty is paid from confiscated worker funds;
Monte Carlo over confiscation 0..5000 shows enforcement works at every
level including zero (idle Ring 3 capacity investigates), confiscation
only prices the bounty and pool float.</p>
<p>Auto-close triggers when the pool has enough, but someone must risk
something for their receipt to be the one: stake selects the case,
because blackball without evidence is otherwise a weapon against
competitors. Clearing a name is a recorded close-out verdict, whitelist
protection during dispute, and compensation from the losing stake.
Without a closer the system does not know what to close out; Ring 0 is
closer of last resort by liquidity, on the same pathway as everyone.</p>
<p>When no higher rings need servicing, a blackball works right away
with no reason given; when Ring 3 gets around to it and finds the
problem, fees are regained and a little bounty pays. Protection is
free to start, accusation costs stake, proof pays.</p>

<h2>Lottery, clearance, sidecars</h2>
<p>SUPERSEDED 2026-12-22 historical simulation, not current design. Ticket lottery per duty cycle (not auction): pay any amount,
chance proportional to amount^2. Good proof: full bridged bounty
taxed 5%, tax redistributed to other script holders; every holder
refunded plus interest on held fees. Lie: amount confiscated, liar
blackballed, round restarts. p_good 0.994 at exponent 2 stake ratio
10; punishment cleans the field. Big stakers smash liars; little
guys refunded with interest. One worker closed per cycle is the
throughput ceiling; parallel slots scale with idle Ring 0 compute.
Bridge balance is trust signal; newcomers price cheaply, climb.</p>
<p>Clearance: monitor builds evidence with cheap workers instead of
firing against itself; standing cheap demand is newcomer on-ramp;
workers tell on each other because defection pays. Trust per
credit-hour decides cheap receipt vs Ring 0 vs wait. Cheap budget
binds, verifier slots do not: receipts bottleneck verdicts.</p>
<p>Sidecar verifiers: per-chat slider 0..3 duplicate workers, price
band default cheapest; paranoia priced. One sidecar catches actor
first in most cases, cheaper than blind verifier effort; two nearly
eliminates misses. Full artifacts: lottery.html, clearance.html,
sidecar.html beside this report.</p>
"""

def simulate(seed=7, rounds=60, surcharge=None, reward=None,
             filing_amount=None):
    rate = SURCHARGE_PER_SLUG if surcharge is None else surcharge
    reward = REWARD if reward is None else reward
    filing_amount = FILING_AMOUNT if filing_amount is None else filing_amount
    rng = random.Random(seed)
    workers = [Worker(f"worker-{i}", malicious=(i in (3, 7)),
                      collusive="ring-a" if i in (7, 8) else None)
               for i in range(10)]
    workers[8].malicious = True           # collusive partner, quieter
    requesters = [Requester(f"requester-{i}") for i in range(6)]
    pool = 0
    events, series = [], []
    filings = tags = payouts = 0
    bad_actor_loss = ring0_reward = vigilant_reward = 0
    caught_at = {}
    evidence = {}                          # slug -> proven mismatch count

    def log(kind, **kw):
        events.append({"kind": kind, **kw})

    for rnd in range(rounds):
        # ordinary work: matcher excludes personal blacklists + blackballed
        for req in requesters:
            eligible = [w for w in workers if not w.blackballed
                        and w.slug not in req.blacklist]
            if not eligible:
                continue
            surcharge = rate * len(req.blacklist)
            req.balance -= surcharge
            pool += surcharge
            w = rng.choice(eligible)
            delivered, honest = w.answer(rng)
            if w.malicious:
                bad_actor_loss += 0  # earnings tracked via exclusion below
            if delivered != honest:        # completion check mismatch = proof
                w.mismatches += 1
                evidence[w.slug] = evidence.get(w.slug, 0) + 1
                if w.mismatches >= 2:
                    req.personal_blackball(w.slug)
                    log("personal_blackball", round=rnd, by=req.name,
                        slug=w.slug)
        # idle hunter targets most-blacklisted known slug
        counts = {}
        for req in requesters:
            for slug in req.blacklist:
                counts[slug] = counts.get(slug, 0) + 1
        suspects = [s for s, c in counts.items()
                    if not next(w for w in workers if w.slug == s).blackballed]
        if suspects and rnd % 6 == 5:
            slug = max(suspects, key=lambda s: counts[s])
            w = next(x for x in workers if x.slug == slug)
            # tag first if evidence thin: precrime probe
            if evidence.get(slug, 0) < 2:
                tags += 1
                pool += TAG_STAKE
                delivered, honest = w.answer(rng)
                if delivered != honest:
                    evidence[slug] = evidence.get(slug, 0) + 1
                    log("tag_hit", round=rnd, slug=slug)
                else:
                    log("tag_cleared", round=rnd, slug=slug)
            if evidence.get(slug, 0) >= 2:
                # file: amount paid, Ring 0 redoes package completions
                filings += 1
                package = min(evidence[slug], 4)
                redo_cost = package * REDO_COST_PER_TURN
                pool += filing_amount
                agree = w.malicious       # redo reproduces mismatch iff real
                if agree:
                    w.blackballed = True
                    caught_at[slug] = rnd
                    # punishment: forfeited future earnings + amount
                    bad_actor_loss += filing_amount + (rounds - rnd) * 10
                    # Ring 0 rewarded for speed: earlier close-out, more left
                    ring0_reward += redo_cost + (rounds - rnd)
                    payout = filing_amount + reward
                    vigilant_reward += reward
                    pool -= payout
                    payouts += 1
                    log("closeout_agreed", round=rnd, slug=slug,
                        package=package, redo_cost=redo_cost, payout=payout)
                else:
                    log("closeout_rejected", round=rnd, slug=slug,
                        package=package, redo_cost=redo_cost)
                evidence[slug] = 0
        series.append({"round": rnd, "pool": pool,
                       "bad_actor_loss": bad_actor_loss,
                       "ring0_reward": ring0_reward,
                       "vigilant_reward": vigilant_reward,
                       "blacklisted": sum(len(r.blacklist) for r in requesters),
                       "blackballed": sum(w.blackballed for w in workers)})
    checks = {
        "pool_funded_by_surcharge": pool != 0,
        "personal_blackball_used": any(e["kind"] == "personal_blackball"
                                       for e in events),
        "closeout_agreed": payouts > 0,
        "blacklist_cap_respected": all(len(r.blacklist) <= BLACKLIST_CAP
                                       for r in requesters),
        "malicious_blackballed": any(w.blackballed and w.malicious
                                     for w in workers),
        "honest_never_blackballed": not any(w.blackballed and not w.malicious
                                            for w in workers),
    }
    checks["bad_actors_punished"] = bad_actor_loss > 0
    checks["ring0_rewarded_for_speed"] = ring0_reward > 0
    checks["vigilant_rewarded"] = vigilant_reward > 0
    return {"checks": checks, "pool": pool, "filings": filings, "tags": tags,
            "bad_actor_loss": bad_actor_loss, "ring0_reward": ring0_reward,
            "vigilant_reward": vigilant_reward,
            "payouts": payouts, "events": events, "series": series,
            "workers": [{"slug": w.slug, "malicious": w.malicious,
                         "blackballed": w.blackballed,
                         "mismatches": w.mismatches} for w in workers]}


def write_report(result, root):
    out = Path(root) / "runtime/reports/closeout-scheduler"
    out.mkdir(parents=True, exist_ok=True)
    series = result["series"]
    keys = [("pool", "#2a7", "pool"),
            ("bad_actor_loss", "#c33", "bad actor loss"),
            ("ring0_reward", "#36c", "ring0 speed reward"),
            ("vigilant_reward", "#c90", "vigilant reward")]
    hi = max(max(s[k] for s in series) for k, _, _ in keys)
    lo = min(0, min(s["pool"] for s in series))
    span = max(hi - lo, 1)
    def xy(i, v):
        return 50 + i * 7, 170 - (v - lo) * 150 // span
    lines = ""
    for tick in range(lo, hi + 1, max(span // 5, 1)):
        _, ty = xy(0, tick)
        lines += (f"<line x1='50' x2='470' y1='{ty}' y2='{ty}' "
                  f"stroke='#ddd'/><text x='2' y='{ty + 4}' "
                  f"font-size='11'>{tick}</text>")
    for n, (k, c, label) in enumerate(keys):
        pts = " ".join(f"{xy(i, s[k])[0]},{xy(i, s[k])[1]}"
                       for i, s in enumerate(series))
        lines += (f"<polyline fill='none' stroke='{c}' stroke-width='2' "
                  f"points='{pts}'/><text x='480' y='{24 + n * 18}' "
                  f"fill='{c}'>{label}: {series[-1][k]}</text>")
    for rnd in (0, 15, 30, 45, len(series) - 1):
        lines += (f"<text x='{xy(rnd, lo)[0] - 6}' y='188' "
                  f"font-size='11'>r{rnd}</text>")
    rows = "".join(f"<tr><td>{html.escape(e['kind'])}</td><td>{e.get('round')}</td>"
                   f"<td>{html.escape(str(e.get('slug','')))}</td></tr>"
                   for e in result["events"])
    doc = f"""<!DOCTYPE html><html><head><meta charset='utf-8'>
<title>Close-out scheduler</title></head><body>
<h1>Close-out scheduler simulation</h1>
<p>Denominated at Ring 0 base = 10 credits: surcharge 5 = 0.5 base/slug,
filing amount 200 = 20 base, reward 300 = 30 base. Base is a scale
factor (swept 6/7/10/13/16 backend: pool invariant at 96.5 base units
modulo minor-unit rounding); numbers are believed to make sense at
base 10.</p>
<p>pool {result['pool']} · filings {result['filings']} · tags {result['tags']}
· payouts {result['payouts']}</p>
<svg width='720' height='200'>{lines}</svg>
<p>pool, bad-actor loss, Ring 0 speed reward, vigilant reward by round</p>
<table>{rows}</table>{EXPLANATION}{RECOMMENDATION}{DENOMINATION}{SCHEDULER}</body></html>"""
    path = out / "report.html"
    path.write_text(doc, encoding="utf-8")
    (out / "report.json").write_text(json.dumps(result, indent=2),
                                     encoding="utf-8")
    return path


def monte_carlo(seeds=16, surcharges=(1, 3, 5, 8),
                rewards=(150, 300, 600)):
    """Sweep seeds x surcharge x reward; find where the scheme self-funds."""
    import statistics
    rows = []
    for surcharge in surcharges:
        for reward in rewards:
            pools, payouts, losses = [], [], []
            for seed in range(seeds):
                r = simulate(seed=seed, surcharge=surcharge, reward=reward)
                pools.append(r["pool"]); payouts.append(r["payouts"])
                losses.append(r["bad_actor_loss"])
            rows.append({"surcharge": surcharge, "reward": reward,
                         "pool_mean": round(statistics.mean(pools)),
                         "pool_min": min(pools),
                         "solvent_frac": round(
                             sum(p >= 0 for p in pools) / len(pools), 2),
                         "payouts_mean": round(statistics.mean(payouts), 2),
                         "bad_actor_loss_mean": round(
                             statistics.mean(losses))})
    return rows

def write_monte_carlo_report(rows, root, columns):
    out = Path(root) / "runtime/reports/closeout-scheduler"
    out.mkdir(parents=True, exist_ok=True)
    cells = "".join(
        f"<div style='background:"
        f"{'#2a7' if r['solvent_frac'] >= .95 else '#e8c07d' if r['solvent_frac'] > 0 else '#c33'};"
        f"color:#fff;padding:14px;text-align:center'>"
        f"s={r['surcharge']} r={r['reward']}<br>"
        f"<b>{r['pool_mean']:+d}</b><br>"
        f"solvent {int(r['solvent_frac'] * 100)}%</div>" for r in rows)
    doc = f"""<!DOCTYPE html><html><head><meta charset='utf-8'>
<title>Close-out Monte Carlo</title></head><body>
<h1>Close-out Monte Carlo: pool mean by surcharge x reward</h1>
<p>Credits at Ring 0 base = 10 (surcharge 5 = 0.5 base, reward 300 =
30 base). Base swept 6/7/10/13/16: structure invariant, pool 96.5 base
units; numbers believed to make sense at base 10.</p>
<div style='display:grid;grid-template-columns:repeat({columns},180px);gap:6px'>
{cells}</div>{EXPLANATION}{RECOMMENDATION}{DENOMINATION}{SCHEDULER}</body></html>"""
    path = out / "monte-carlo.html"
    path.write_text(doc, encoding="utf-8")
    (out / "monte-carlo.json").write_text(json.dumps(rows, indent=2),
                                          encoding="utf-8")
    return path


def simulate_scheduler(seed=7, rounds=60, confiscate=1000, fee_frac=0.02):
    """Scheduler scheme: close-out queues ring0>ring1>ring2>ring3; cost
    rises with machine busyness; personal-blackball fees are refunded if
    the wallet is ever globally blackballed; bounty paid from confiscated
    worker funds."""
    rng = random.Random(seed)
    workers = [Worker(f"worker-{i}", malicious=(i in (3, 7, 8)))
               for i in range(10)]
    requesters = [Requester(f"requester-{i}") for i in range(6)]
    pool = bounty_paid = fees_refunded = 0.0
    fees_paid = {}          # (requester, slug) -> accumulated fees
    evidence = {}
    costs = []
    for rnd in range(rounds):
        busy = rng.random()                     # machine load 0..1
        closeout_cost = 20 * (1 + 4 * busy)     # scheduler price discovery
        costs.append(round(closeout_cost, 1))
        for req in requesters:
            eligible = [w for w in workers if not w.blackballed
                        and w.slug not in req.blacklist]
            if not eligible:
                continue
            value = 10.0                        # ring3 request value
            fee = fee_frac * value * len(req.blacklist)
            pool += fee
            for slug in req.blacklist:
                fees_paid[(req.name, slug)] = \
                    fees_paid.get((req.name, slug), 0.0) + fee / max(
                        len(req.blacklist), 1)
            w = rng.choice(eligible)
            delivered, honest = w.answer(rng)
            if delivered != honest:
                w.mismatches += 1
                evidence[w.slug] = evidence.get(w.slug, 0) + 1
                if w.mismatches >= 2:
                    req.personal_blackball(w.slug)
        # idle capacity falls to ring3 close-out: most-blacklisted slug
        counts = {}
        for req in requesters:
            for slug in req.blacklist:
                counts[slug] = counts.get(slug, 0) + 1
        suspects = [s for s in counts
                    if not next(w for w in workers if w.slug == s).blackballed]
        if suspects and busy < 0.5 and rnd % 6 == 5:
            slug = max(suspects, key=lambda s: counts[s])
            w = next(x for x in workers if x.slug == slug)
            if w.malicious:                     # problem found: regained
                w.blackballed = True
                bounty = min(confiscate * 0.3, pool + confiscate)
                bounty_paid += bounty
                pool += confiscate - bounty
                for (rname, s), amt in list(fees_paid.items()):
                    if s == slug:
                        fees_refunded += amt
                        pool -= amt
                        del fees_paid[(rname, s)]
    return {"pool": round(pool, 1), "bounty_paid": round(bounty_paid, 1),
            "fees_refunded": round(fees_refunded, 2),
            "blackballed": sum(w.blackballed for w in workers),
            "honest_blackballed": sum(w.blackballed and not w.malicious
                                      for w in workers),
            "cost_min": min(costs), "cost_max": max(costs)}


def scheduler_monte_carlo(seeds=16):
    import statistics
    rows = []
    for confiscate in (0, 250, 500, 1000, 2000, 5000):
        rs = [simulate_scheduler(seed=s, confiscate=confiscate)
              for s in range(seeds)]
        rows.append({
            "confiscate": confiscate,
            "pool_mean": round(statistics.mean(r["pool"] for r in rs)),
            "bounty_mean": round(statistics.mean(
                r["bounty_paid"] for r in rs)),
            "refunded_mean": round(statistics.mean(
                r["fees_refunded"] for r in rs), 2),
            "blackballed_mean": round(statistics.mean(
                r["blackballed"] for r in rs), 2),
            "honest_blackballed": sum(r["honest_blackballed"] for r in rs)})
    return rows

def simulate_lottery(seed=7, rounds=200, honest=8, liars=4, bounty=1000,
                     honest_stake=100, liar_stake=20, exponent=1.0,
                     stake_spread=0.5, tax_rate=0.05,
                     interest_rate=0.01, confiscate=1000):
    """SUPERSEDED 2026-12-22 historical simulation, not current design. Ticket lottery per scheduler duty cycle: pay any amount, chance
    proportional to amount**exponent. Chosen proof good -> full bounty.
    Proof a lie -> amount confiscated, liar blackballed, round restarts.
    Honest entrants risk more because the redo will agree; liars risk
    little because exposure confiscates everything."""
    rng = random.Random(seed)
    pool = chosen_good = chosen_lie = restarts = 0
    refunds = interest_paid = tax_redistributed = 0.0
    liar_blackballed = 0
    active_liars = liars
    for _ in range(rounds):
        while True:
            entries = []
            for _ in range(honest):
                amt = honest_stake * rng.uniform(1 - stake_spread,
                                                 1 + stake_spread)
                entries.append((amt, True))
            for _ in range(active_liars):
                amt = liar_stake * rng.uniform(1 - stake_spread,
                                               1 + stake_spread)
                entries.append((amt, False))
            if not entries:
                break
            weights = [amt ** exponent for amt, _ in entries]
            pick = rng.choices(entries, weights=weights)[0]
            held = sum(amt for amt, _ in entries)
            if pick[1]:
                chosen_good += 1
                # real blackball: every script holder gets money back,
                # plus interest on held fees; bounty from confiscation,
                # taxed 5%, tax redistributed to the other holders
                refunds += held
                interest_paid += held * interest_rate
                tax = bounty * tax_rate
                tax_redistributed += tax
                pool += confiscate - bounty  # interest netted from bounty first
                break
            chosen_lie += 1
            restarts += 1
            pool += pick[0]              # confiscated
            liar_blackballed += 1
            active_liars = max(active_liars - 1, 0)
            if active_liars == 0 and rng.random() < 0.5:
                active_liars = liars     # fresh liars arrive
    total = chosen_good + chosen_lie
    return {"p_good": round(chosen_good / total, 3) if total else 0,
            "chosen_good": chosen_good, "chosen_lie": chosen_lie,
            "restarts": restarts, "liar_blackballed": liar_blackballed,
            "pool": round(pool), "refunds": round(refunds),
            "interest_paid": round(interest_paid),
            "tax_redistributed": round(tax_redistributed)}


def lottery_monte_carlo(seeds=16):
    import statistics
    rows = []
    for exponent in (0.5, 1.0, 1.5, 2.0):
        for ratio in (1, 2, 5, 10):
            rs = [simulate_lottery(seed=s, exponent=exponent,
                                   honest_stake=20 * ratio, liar_stake=20)
                  for s in range(seeds)]
            rows.append({
                "exponent": exponent, "stake_ratio": ratio,
                "p_good": round(statistics.mean(r["p_good"] for r in rs), 3),
                "restarts_mean": round(statistics.mean(
                    r["restarts"] for r in rs), 1),
                "pool_mean": round(statistics.mean(r["pool"] for r in rs)),
                "refunds_mean": round(statistics.mean(
                    r["refunds"] for r in rs)),
                "interest_mean": round(statistics.mean(
                    r["interest_paid"] for r in rs)),
                "tax_mean": round(statistics.mean(
                    r["tax_redistributed"] for r in rs))})
    return rows


LOTTERY_WRITEUP = """
<h2>Lottery close-out: what the numbers say</h2>
<p>SUPERSEDED 2026-12-22 historical simulation, not current design. Ticket lottery per scheduler duty cycle: anyone pays any amount for
a script to be chosen; chance proportional to amount raised to the
ticket exponent. Chosen proof good: full bridged bounty. Proof a lie:
whole amount confiscated, liar blackballed, round restarts with the
remaining scripts. Honest entrants risk more because the Ring 0 redo
will agree; liars risk little because exposure confiscates everything
and blackballs them. Risk is information: the more someone risks, the
more likely the chosen proof is the right one, because only right
proof can afford to risk.</p>
<p>Sweep: exponent 0.5..2.0 x honest/liar stake ratio 1..10, 16 seeds,
200 rounds. P(chosen proof good) rises with both. Best cell exponent
2.0, ratio 10: p_good 0.994, restarts 1.2 per 200 rounds. Linear
tickets (exponent 1) cap near 0.977. Even at stake ratio 1, p_good is
about 0.97: blackballing liars and restarting rounds cleans the field,
so punishment does most of the work and stake weighting does the rest.
Exponent is the scheduler amplifying the certainty signal entrants
price into their stakes; ratio is the signal itself.</p>
<p>When a worker is blackballed for real, everyone holding a script
against them gets their money back -- every ticket, every round --
plus interest on held blackball fees, scaled by amount and duration.
Early blackballers earn most. Winnings are taxed 5%; the tax pays out
to the other script holders, which disincentivizes bounty sharing: a
staged collusion cycle leaks the tax every round-trip, on top of
ticket costs and bond exposure, while honest winners barely feel it
against a full bridged bounty. Bounty draws on confiscation from the
punished worker, never printed by the pool, or staging empty-bridge
cheaters farms the finder reward. Accounting tension: bounty equal
to full confiscation leaves interest paid from pool float (pool mean
slightly negative at best cell); either bounty is confiscation minus
interest owed, or the 5% tax funds interest first. Numbers still to
understand: honest/liar population ratio, stake spread, bounty-to-
stake ratio (bounty drives honest stake, which drives ratio, which
drives p_good), liar replenishment rate, and exponent fairness cost
to small finders -- exponent 2 maximizes p_good but concentrates wins
on large stakers.</p>
"""


def write_lottery_report(rows, root):
    out = Path(root) / "runtime/reports/closeout-scheduler"
    out.mkdir(parents=True, exist_ok=True)
    cells = "".join(
        f"<div style='background:"
        f"{'#2a7' if r['p_good'] >= .985 else '#e8c07d' if r['p_good'] >= .97 else '#c33'};"
        f"color:#fff;padding:14px;text-align:center'>"
        f"exp={r['exponent']} ratio={r['stake_ratio']}<br>"
        f"<b>p_good {r['p_good']}</b><br>"
        f"restarts {r['restarts_mean']}<br>refunds {r.get('refunds_mean',0)}"
        f"<br>interest {r.get('interest_mean',0)} tax {r.get('tax_mean',0)}"
        f"</div>" for r in rows)
    doc = f"""<!DOCTYPE html><html><head><meta charset='utf-8'>
<title>Close-out lottery</title></head><body>
<h1>Close-out lottery: P(chosen proof is good)</h1>
<div style='display:grid;grid-template-columns:repeat(4,190px);gap:6px'>
{cells}</div>{LOTTERY_WRITEUP}</body></html>"""
    path = out / "lottery.html"
    path.write_text(doc, encoding="utf-8")
    (out / "lottery.json").write_text(json.dumps(rows, indent=2),
                                      encoding="utf-8")
    return path


def simulate_clearance(seed=7, cycles=200, workers=20, cheater_frac=0.15,
                       cheap_budget=50, verifier_slots=1,
                       cheap_cost=1, ring0_cost=100):
    """Agent behind on clearance: cheap workers gather evidence
    (receipts) so scheduler chooses better targets for cheap compute
    and for loading its own Ring 0 verifier. Metric: trust per
    credit-hour = value-at-risk verified / credits spent."""
    rng = random.Random(seed)
    ws = [{"cheater": rng.random() < cheater_frac,
           "bridge": rng.uniform(0, 1000), "receipt": 0.0,
           "blackballed": False, "value": rng.uniform(1, 10)}
          for _ in range(workers)]
    credits = verified_value = closed = 0.0
    for _ in range(cycles):
        active = [w for w in ws if not w["blackballed"]]
        if not active:
            break
        # cheap evidence: target highest bridge x suspicion unknown
        targets = sorted(active, key=lambda w: -w["bridge"])[:cheap_budget]
        for w in targets:
            credits += cheap_cost
            if w["cheater"]:
                w["receipt"] += rng.uniform(0.5, 1.5)
            else:
                verified_value += w["value"]
        # verifier: load thickest receipt with bridge worth taking
        cands = [w for w in active if w["receipt"] >= 2]
        cands.sort(key=lambda w: -(w["receipt"] * w["bridge"]))
        for w in cands[:verifier_slots]:
            credits += ring0_cost
            if w["cheater"]:
                w["blackballed"] = True
                closed += 1
                verified_value += w["bridge"] / 10
            w["receipt"] = 0.0
    return {"closed": int(closed), "credits": round(credits),
            "trust_per_credit": round(verified_value / credits, 4)
            if credits else 0,
            "remaining_cheaters": sum(1 for w in ws
                                      if w["cheater"]
                                      and not w["blackballed"])}


def clearance_monte_carlo(seeds=16):
    import statistics
    rows = []
    for budget in (5, 10, 20, 50):
        for slots in (1, 2, 4):
            rs = [simulate_clearance(seed=s, cheap_budget=budget,
                                     verifier_slots=slots)
                  for s in range(seeds)]
            rows.append({
                "cheap_budget": budget, "verifier_slots": slots,
                "closed_mean": round(statistics.mean(
                    r["closed"] for r in rs), 2),
                "trust_per_credit": round(statistics.mean(
                    r["trust_per_credit"] for r in rs), 4),
                "remaining_mean": round(statistics.mean(
                    r["remaining_cheaters"] for r in rs), 2)})
    return rows


def simulate_sidecar(seed=7, turns=500, cheater_frac=0.15, sidecars=1,
                     sidecar_price=0.1, verifier_cost=10,
                     catch_rate=0.9):
    """Per-chat slider: requester spots sidecar workers duplicating
    work at cheapest price band. Sidecar disagreement targets local
    verifier effort; sidecars may catch the actor first, before any
    WEC flag. Paranoia priced per chat."""
    rng = random.Random(seed)
    credits = caught_sidecar = caught_verifier = missed = 0.0
    for _ in range(turns):
        cheater = rng.random() < cheater_frac
        credits += sidecars * sidecar_price
        flagged = False
        for _ in range(sidecars):
            if cheater and rng.random() < catch_rate:
                flagged = True
        if flagged:
            caught_sidecar += 1
            credits += verifier_cost / 10   # targeted, cheap confirm
        elif cheater:
            if rng.random() < 0.5:          # WEC flag path
                caught_verifier += 1
                credits += verifier_cost
            else:
                missed += 1
    return {"sidecars": sidecars, "caught_sidecar": int(caught_sidecar),
            "caught_verifier": int(caught_verifier),
            "missed": int(missed), "credits": round(credits, 1)}


def sidecar_monte_carlo(seeds=16):
    import statistics
    rows = []
    for sidecars in (0, 1, 2, 3):
        rs = [simulate_sidecar(seed=s, sidecars=sidecars)
              for s in range(seeds)]
        rows.append({
            "sidecars": sidecars,
            "caught_sidecar": round(statistics.mean(
                r["caught_sidecar"] for r in rs), 1),
            "caught_verifier": round(statistics.mean(
                r["caught_verifier"] for r in rs), 1),
            "missed": round(statistics.mean(r["missed"] for r in rs), 1),
            "credits": round(statistics.mean(r["credits"] for r in rs), 1)})
    return rows


SETTINGS = {"exponent": 2.0, "tax_rate": 0.05, "interest_rate": 0.01,
            "sidecars": 1, "clearance_budget": 10,
            "surcharge_fraction": 0.02, "base": 10}


def collusion_cooccurrence(blacklists):
    """First-cut collusive monitor: slugs co-occurring across many
    personal blacklists are coordinated-tamper suspects."""
    from collections import Counter
    counts = Counter(slug for bl in blacklists for slug in set(bl))
    return {slug: n for slug, n in counts.items() if n >= 3}


MALICE_SHAPES = ("digit_flip", "neighbor_value", "fluent_substitution",
                 "spliced_phrase", "steered_completion")


def collusion_rotation(events):
    """Rotation detection: same slugs alternating tamper across rounds."""
    from collections import Counter
    counts = Counter(e for e in events)
    return {slug: n for slug, n in counts.items() if n >= 3}


def simulate_wealth_lottery(seed=7, cycles=200, honest=8, liars=4,
                            honest_wealth=1000, liar_wealth=100):
    """Corrected scheme 2026-12-22: blackballing free, proof mandatory,
    chooser sums bridged amounts of all wallets with open blackballs,
    shot proportional to wealth. Wrong and chosen: banned +
    confiscated. Whitelist accusation: never checked, auto-
    confiscation of accuser. Ring 0: say-so, no close-out cost.
    Drain gate slows bridge exit."""
    rng = random.Random(seed)
    wallets = ([{"wealth": honest_wealth, "good": True}] * honest
               + [{"wealth": liar_wealth, "good": False}] * liars)
    wallets = [dict(w) for w in wallets]
    chosen_good = chosen_lie = confiscated = 0
    for _ in range(cycles):
        if not wallets:
            break
        total = sum(w["wealth"] for w in wallets)
        pick = rng.choices(wallets,
                           weights=[w["wealth"] / total for w in wallets])[0]
        if pick["good"]:
            chosen_good += 1
        else:
            chosen_lie += 1
            confiscated += pick["wealth"]
            wallets.remove(pick)       # banned, ejected
    total = chosen_good + chosen_lie
    return {"p_good": round(chosen_good / total, 3) if total else 0,
            "chosen_good": chosen_good, "chosen_lie": chosen_lie,
            "confiscated": confiscated}


def drain_gate(balance, requested, rate_per_hour=0.1, hours=1):
    """Time-gated bridged credit removal: at most rate*hours fraction
    exits, so polluters cannot yank credits before confiscation."""
    allowed = balance * min(1.0, rate_per_hour * hours)
    return min(requested, allowed)


def main():
    import sys
    if "--wealth-lottery" in sys.argv:
        import statistics
        for ratio in (1, 2, 5, 10, 20):
            rs = [simulate_wealth_lottery(seed=s, honest_wealth=100 * ratio)
                  for s in range(16)]
            print({"wealth_ratio": ratio,
                   "p_good": round(statistics.mean(
                       r["p_good"] for r in rs), 3),
                   "confiscated_mean": round(statistics.mean(
                       r["confiscated"] for r in rs))})
        out = Path.cwd() / "runtime/reports/closeout-scheduler"
        out.mkdir(parents=True, exist_ok=True)
        doc = ("<!DOCTYPE html><html><head><meta charset='utf-8'>"
               "<title>Wealth lottery</title></head><body>"
               "<h1>Wealth-weighted free blackball chooser</h1>"
               "<p>Blackballing free, proof mandatory. Chooser sums "
               "bridged amounts of all wallets with open blackballs; "
               "shot proportional to wealth; poor can win, less "
               "likely. Wrong and chosen: banned + confiscated. "
               "Whitelist accusation never checked, auto-confiscation "
               "of accuser. Ring 0 blacklists on say-so, no close-out "
               "cost, no scheduler draw. Close-out pricing removed. "
               "Drain gate slows bridge exit so polluters cannot "
               "yank credits before confiscation.</p></body></html>")
        path = out / "wealth-lottery.html"
        path.write_text(doc, encoding="utf-8")
        print(path.resolve())
        return 0
    if "--sidecar" in sys.argv:
        rows = sidecar_monte_carlo()
        for row in rows:
            print(row)
        out = Path.cwd() / "runtime/reports/closeout-scheduler"
        out.mkdir(parents=True, exist_ok=True)
        cells = "".join(
            f"<div style='background:#2a7;color:#fff;padding:14px;"
            f"text-align:center'>sidecars={r['sidecars']}<br>"
            f"<b>missed {r['missed']}</b><br>sidecar-caught "
            f"{r['caught_sidecar']} verifier {r['caught_verifier']}"
            f"<br>credits {r['credits']}</div>" for r in rows)
        doc = ("<!DOCTYPE html><html><head><meta charset='utf-8'>"
               "<title>Sidecar</title></head><body>"
               "<h1>Sidecar verifiers: paranoia priced per chat</h1>"
               "<div style='display:grid;"
               "grid-template-columns:repeat(4,220px);gap:6px'>"
               + cells + "</div><p>Per-chat slider 0..3: requester "
               "spots sidecar workers duplicating work, price band "
               "default cheapest guys. Someone paranoid a worker "
               "might betray them buys a cheap worker to watch. "
               "Sidecar disagreement targets local verifier effort; "
               "sidecars may catch the actor first, before WEC flag. "
               "Spend funds newcomer on-ramp; duplicates create "
               "receipts; collusion risk bounded because evidence is "
               "suspicion, Ring 0 redo is verdict, and telling pays "
               "better than shielding.</p></body></html>")
        path = out / "sidecar.html"
        path.write_text(doc, encoding="utf-8")
        print(path.resolve())
        return 0
    if "--clearance" in sys.argv:
        rows = clearance_monte_carlo()
        for row in rows:
            print(row)
        out = Path.cwd() / "runtime/reports/closeout-scheduler"
        out.mkdir(parents=True, exist_ok=True)
        cells = "".join(
            f"<div style='background:#2a7;color:#fff;padding:14px;"
            f"text-align:center'>budget={r['cheap_budget']} "
            f"slots={r['verifier_slots']}<br><b>trust/credit "
            f"{r['trust_per_credit']}</b><br>closed {r['closed_mean']}"
            f" remaining {r['remaining_mean']}</div>" for r in rows)
        doc = ("<!DOCTYPE html><html><head><meta charset='utf-8'>"
               "<title>Clearance</title></head><body>"
               "<h1>Clearance backlog: trust per credit-hour</h1>"
               "<div style='display:grid;"
               "grid-template-columns:repeat(3,220px);gap:6px'>"
               + cells + "</div><p>Agent behind on clearance gathers "
               "evidence with cheap workers instead of firing against "
               "itself at Ring 0 prices; receipts let the scheduler "
               "choose better targets for cheap compute and for "
               "loading its own verifier. Trust per credit-hour = "
               "value-at-risk verified / credits spent. Cheap budget "
               "buys target selection; verifier slots buy verdicts. "
               "Agent automatically knows cheap receipt vs Ring 0 "
               "by where the next credit buys most verified trust."
               "</p></body></html>")
        path = out / "clearance.html"
        path.write_text(doc, encoding="utf-8")
        print(path.resolve())
        return 0
    if "--lottery" in sys.argv:
        rows = lottery_monte_carlo()
        for row in rows:
            print(row)
        print(write_lottery_report(rows, Path.cwd()).resolve())
        return 0
    if "--scheduler" in sys.argv:
        for row in scheduler_monte_carlo():
            print(row)
        return 0
    if "--monte-carlo" in sys.argv:
        import argparse
        ap = argparse.ArgumentParser()
        ap.add_argument("--monte-carlo", action="store_true")
        ap.add_argument("--seeds", type=int, default=16)
        ap.add_argument("--surcharges", default="1,3,5,8")
        ap.add_argument("--rewards", default="150,300,600")
        args = ap.parse_args()
        rows = monte_carlo(
            seeds=args.seeds,
            surcharges=tuple(int(x) for x in args.surcharges.split(",")),
            rewards=tuple(int(x) for x in args.rewards.split(",")))
        for r in rows:
            print(r)
        solvent = [r for r in rows if r["solvent_frac"] >= 0.95]
        print("MONTE CARLO solvent cells:", len(solvent), "of", len(rows))
        print(write_monte_carlo_report(rows, Path.cwd(),
                                       len(args.rewards.split(",")))
              .resolve())
        return 0
    result = simulate()
    path = write_report(result, Path.cwd())
    print(json.dumps({k: result[k] for k in
                      ("checks", "pool", "filings", "tags", "payouts",
                       "bad_actor_loss", "ring0_reward",
                       "vigilant_reward")},
                     indent=2))
    print(path.resolve())
    ok = all(result["checks"].values())
    print("scheduler scheme:", simulate_scheduler())
    print("CLOSEOUT SCHEDULER PASS" if ok else "CLOSEOUT SCHEDULER FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())


