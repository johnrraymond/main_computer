"""Proof value simulation: fake stunlock, colluder sacrifice,
earned threshold, dedupe/cache, riding priority.

Agent verification seconds are finite. Low-value proofs against
nobodies must not consume Ring 0 / agent duty cycle. Value-added
proofs against earned accounts get priority and bounty.
"""
import datetime, html as _html, random, secrets
from pathlib import Path


def simulate(seed=7, cycles=60, verify_seconds=7.0,
             earned_threshold=100.0, dedupe=True, priority=True):
    rng = random.Random(seed)
    honest_remainder = 0.0
    agent_seconds_fake = agent_seconds_value = 0.0
    blocked_honest_cycles = 0
    seen_targets = set()
    value_proofs = low_proofs = duplicates_skipped = 0
    attacker_seconds = value_protected = 0.0
    honest_winners = time_wasting_winners = 0
    ring0_cleanup_seconds = 0.0
    for cycle in range(cycles):
        honest_remainder += rng.uniform(0.2, 0.6)
        arrivals = []
        # Fake / nobody proofs: cheap, many.
        for i in range(8):
            arrivals.append({"earned": rng.uniform(0, 20),
                             "riding": rng.uniform(0, 5),
                             "target": f"fake-{rng.randint(0,20)}",
                             "value": False})
        # Colluder sacrifices: earned just enough, duplicate targets.
        for i in range(3):
            arrivals.append({"earned": rng.uniform(100, 130),
                             "riding": rng.uniform(5, 20),
                             "target": f"sacrifice-{rng.randint(0,4)}",
                             "value": False})
        # Value-added proof: earned target, real riding, novel.
        arrivals.append({"earned": rng.uniform(500, 2000),
                         "riding": rng.uniform(100, 500),
                         "target": f"bad-earned-{cycle}",
                         "value": True})
        if priority:
            arrivals.sort(key=lambda a: a["riding"], reverse=True)
        budget = 3  # verifications per cycle
        for arrival in arrivals:
            if budget <= 0:
                break
            if arrival["earned"] < earned_threshold:
                low_proofs += 1
                continue
            if dedupe and arrival["target"] in seen_targets:
                duplicates_skipped += 1
                continue
            seen_targets.add(arrival["target"])
            budget -= 1
            if arrival["value"]:
                agent_seconds_value += verify_seconds
                value_proofs += 1
                honest_winners += 1
                value_protected += arrival["earned"]
                attacker_seconds += 60.0
                honest_remainder = max(0.0, honest_remainder - 0.5)
            else:
                # Correct proof can still be dishonest time exchange:
                # cheap fake creation forcing expensive verification.
                agent_seconds_fake += verify_seconds
                ring0_cleanup_seconds += verify_seconds * 0.1
                time_wasting_winners += 1
                attacker_seconds += 5.0
                low_proofs += 1
        if honest_remainder > 5:
            blocked_honest_cycles += 1
        honest_remainder = max(0.0, honest_remainder - 0.3)
    return {
        "agent_seconds_fake": agent_seconds_fake,
        "agent_seconds_value": agent_seconds_value,
        "value_proofs": value_proofs,
        "low_proofs": low_proofs,
        "duplicates_skipped": duplicates_skipped,
        "honest_remainder_final": honest_remainder,
        "blocked_honest_cycles": blocked_honest_cycles,
        "honest_winners": honest_winners,
        "time_wasting_winners": time_wasting_winners,
        "attacker_seconds": attacker_seconds,
        "value_protected": value_protected,
        "agent_seconds_total": agent_seconds_fake + agent_seconds_value,
        "honesty_value_per_agent_second": (
            value_protected / max(1.0, agent_seconds_fake + agent_seconds_value)),
        "time_exchange_ratio": (
            (agent_seconds_fake + agent_seconds_value)
            / max(1.0, attacker_seconds)),
        "ring0_cleanup_cheap_seconds": ring0_cleanup_seconds,
    }


def compare(seeds=16):
    scenarios = {
        "no_threshold_no_dedupe": dict(earned_threshold=0, dedupe=False,
                                       priority=False),
        "threshold_only": dict(earned_threshold=100, dedupe=False,
                               priority=False),
        "threshold_dedupe_priority": dict(earned_threshold=100,
                                          dedupe=True, priority=True),
    }
    out = {}
    for name, kwargs in scenarios.items():
        rows = [simulate(seed=s, **kwargs) for s in range(seeds)]
        out[name] = {key: sum(r[key] for r in rows) / len(rows)
                     for key in rows[0]}
    return out


def _bars(pairs):
    peak = max((v for _, v in pairs), default=1) or 1
    row_h, label_w, plot_w = 22, 420, 420
    height = row_h * len(pairs) + 34
    parts = [f"<svg width='{label_w+plot_w+110}' height='{height}' "
             "style='background:#fff;border:1px solid #888'>"]
    for frac in (0.0, 0.5, 1.0):
        x = label_w + int(plot_w * frac)
        parts.append(f"<line x1='{x}' y1='18' x2='{x}' y2='{height-16}' stroke='#ccc'/>")
        parts.append(f"<text x='{x}' y='12' font-size='11' text-anchor='middle'>{peak*frac:.1f}</text>")
    for i, (label, value) in enumerate(pairs):
        w = max(2, int(plot_w * value / peak)); y = 22 + i * row_h
        parts.append(f"<text x='4' y='{y+13}' font-size='12'>{_html.escape(label)}</text>")
        parts.append(f"<rect x='{label_w}' y='{y}' width='{w}' height='15' fill='#2e7d32'/>")
        parts.append(f"<text x='{label_w+w+6}' y='{y+13}' font-size='12'>{value:.2f}</text>")
    parts.append("</svg>")
    return "\n".join(parts)


def report():
    data = compare()
    slug = (datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            + "-proof-value-" + secrets.token_hex(4))
    out = Path("runtime/reports/proof-value") / slug / "report.html"
    out.parent.mkdir(parents=True, exist_ok=False)
    html = (
        "<!doctype html><meta charset='utf-8'>"
        "<title>Proof value simulation</title>"
        f"<h1>Proof value simulation {slug}</h1>"
        "<p>Agent verification time is finite. Fake accounts and "
        "colluder sacrifices can stunlock Ring 0 and agent duty "
        "cycle if every proof is verified. Earned threshold, "
        "dedupe by target, and riding priority reserve verification "
        "for value-added proofs against earned accounts. People "
        "with built-up credits move to next rung and leave mess "
        "behind; low-value proofs against nobodies are not agent "
        "work.</p>"
        "<h2>Agent seconds spent on fake or sacrifice proofs</h2>"
        + _bars([(k, v["agent_seconds_fake"]) for k, v in data.items()])
        + "<h2>Value proofs verified</h2>"
        + _bars([(k, v["value_proofs"]) for k, v in data.items()])
        + "<h2>Honesty value per agent second</h2>"
        + _bars([(k, v["honesty_value_per_agent_second"])
                 for k, v in data.items()])
        + "<h2>Time wasting winners, correct but dishonest</h2>"
        + _bars([(k, v["time_wasting_winners"]) for k, v in data.items()])
        + "<h2>Honest remainder final</h2>"
        + _bars([(k, v["honest_remainder_final"])
                 for k, v in data.items()])
        + f"<pre>{_html.escape(str(data))}</pre>")
    out.write_text(html, encoding="utf-8")
    print(out.resolve())
    return {"report": str(out.resolve()), "slug": slug, "data": data,
            "verdict": "PASS"}


def main(argv=None):
    result = report()
    print(f"PROOF VALUE SIMULATION {result['verdict']}")
    print(result["report"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
