"""Inverse-speed grace simulation.

Hub enforces seconds/token, not TPS. Short scripts carry fixed
noise bias; grace = fixed noise seconds + proportional slack.
Baseline for hub lab plug-in.
"""
import argparse, datetime, html, json, random, secrets, statistics
from pathlib import Path


def simulate(seeds=32, grace_fixed=2.0, grace_prop=0.25, immediate_bias=3.0, bias_decay=32):
    rows = []
    for seed in range(seeds):
        rng = random.Random(seed)
        for completion in (8, 16, 32, 64, 128, 256):
            for honest in (True, False):
                # GLM example: decode 0.11 sec/token at context.
                predicted = 2.333 + 0.001173 * 2000 + completion * 0.106
                noise = rng.gauss(0, 1.2) + rng.expovariate(1 / 0.8)
                actual = predicted + noise
                if not honest:
                    actual = predicted * 1.8 + noise
                strict = actual <= predicted
                bias = immediate_bias * bias_decay / (bias_decay + completion)
                grace = actual <= predicted + bias + grace_fixed + grace_prop * predicted
                two = actual <= 2 * predicted
                rows.append({"seed": seed, "completion": completion,
                             "honest": honest, "predicted": predicted,
                             "actual": actual, "strict": strict,
                             "grace": grace, "two_times": two})
    def rate(honest, key, completion=None):
        sel = [r for r in rows if r["honest"] == honest
               and (completion is None or r["completion"] == completion)]
        return sum(r[key] for r in sel) / len(sel)
    summary = {
        "grace_fixed_seconds": grace_fixed,
        "grace_proportional": grace_prop,
        "immediate_bias_seconds": immediate_bias,
        "bias_decay_tokens": bias_decay,
        "honest_strict_pass": rate(True, "strict"),
        "honest_grace_pass": rate(True, "grace"),
        "liar_grace_pass": rate(False, "grace"),
        "liar_two_times_pass": rate(False, "two_times"),
        "by_completion": [
            {"completion": c,
             "honest_strict": rate(True, "strict", c),
             "honest_grace": rate(True, "grace", c),
             "liar_grace": rate(False, "grace", c)}
            for c in (8, 16, 32, 64, 128, 256)]}
    # Sweep grace to recommend baseline.
    sweep = []
    for fixed in (0, 1, 2, 3, 4):
        for prop in (0, .1, .15, .25):
            def ok(r):
                return r["actual"] <= r["predicted"] + fixed + prop * r["predicted"]
            honest = [r for r in rows if r["honest"]]
            liar = [r for r in rows if not r["honest"]]
            sweep.append({"fixed": fixed, "prop": prop,
                          "honest_pass": sum(ok(r) for r in honest) / len(honest),
                          "liar_pass": sum(ok(r) for r in liar) / len(liar)})
    summary["sweep"] = sweep
    summary["recommended"] = min(
        sweep, key=lambda s: abs(s["honest_pass"] - .98) + s["liar_pass"])
    return {"rows": rows, "summary": summary}


def _bars(pairs):
    peak = max((v for _, v in pairs), default=1) or 1
    parts = [f"<svg width='950' height='{22*len(pairs)+34}' "
             "style='background:#fff;border:1px solid #888'>"]
    for frac in (0, .5, 1):
        x = 420 + int(420 * frac)
        parts.append(f"<text x='{x}' y='12' font-size='11' "
                     f"text-anchor='middle'>{peak*frac:.1f}</text>")
    for i, (label, value) in enumerate(pairs):
        w = max(2, int(420 * value / peak)); y = 22 + i * 22
        parts.append(f"<text x='4' y='{y+13}' font-size='12'>"
                     f"{html.escape(label)}</text>")
        parts.append(f"<rect x='420' y='{y}' width='{w}' height='15' "
                     "fill='#2e7d32'/>")
        parts.append(f"<text x='{426+w}' y='{y+13}' font-size='12'>"
                     f"{value:.2f}</text>")
    parts.append("</svg>")
    return "\n".join(parts)


def report(result):
    slug = (datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            + "-inverse-grace-" + secrets.token_hex(4))
    out = Path("runtime/reports/inverse-grace") / slug / "report.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    s = result["summary"]
    body = f"""<!doctype html><meta charset='utf-8'>
<title>Inverse grace {slug}</title><h1>Inverse grace {slug}</h1>
<p>Hub enforces inverse advertised speed, seconds per completion
token. Short-script fixed noise biases measured inverse speed high.
Grace baseline fixed {s['grace_fixed_seconds']} seconds plus
proportional {s['grace_proportional']}. Recommended sweep point
{html.escape(json.dumps(s['recommended']))}. Two-times remains
outer termination bound.</p>
<h2>Pass rates percent</h2>
{_bars([('honest strict', s['honest_strict_pass']*100),
        ('honest grace', s['honest_grace_pass']*100),
        ('liar grace', s['liar_grace_pass']*100),
        ('liar two-times', s['liar_two_times_pass']*100)])}
<h2>Honest grace by completion tokens</h2>
{_bars([(str(r['completion']), r['honest_grace']*100)
        for r in s['by_completion']])}
<h2>Summary</h2><pre>{html.escape(json.dumps(s, indent=2))}</pre>
"""
    out.write_text(body, encoding="utf-8")
    return {"report": str(out.resolve()), "slug": slug,
            "summary": s, "verdict": "PASS"}


def main():
    ap = argparse.ArgumentParser(); ap.parse_args()
    rep = report(simulate())
    print(rep["report"])
    print(json.dumps(rep["summary"], indent=2))
    print("INVERSE GRACE SIMULATION PASS")
    print(rep["report"])


if __name__ == "__main__":
    main()
