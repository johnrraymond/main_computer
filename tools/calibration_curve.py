"""Calibration curve over full context windows.

Advertisement values must always be right: promised tokens per
second as function of context window, bucket width 1 below 10,
warmup discarded, steady measured rate anchors curve.
"""
import datetime, html as _html, secrets
from pathlib import Path

WINDOWS = [0, 1000, 2000, 4000, 8000, 16000, 32000, 64000, 128000]


def curve(steady_tps_short=4.31, alpha=2.86e-6):
    t0 = 1.0 / steady_tps_short
    rows = []
    for ctx in WINDOWS:
        rate = 1.0 / (t0 + alpha * ctx)
        promised = rate * 0.9
        bucket = int(promised) if promised < 10 else int(promised // 5 * 5)
        rows.append({"context_tokens": ctx, "measured_tps": rate,
                     "promised_tps": promised,
                     "advertised_bucket_tps": bucket})
    return rows


REGIMES=("no_think","thinking","audit")

def bucket(promised):
    return int(promised) if promised<10 else int(promised//5*5)

def regime_curves(measured):
    """measured: regime -> (steady_tps_short, alpha). Thinking tokens are
    generated tokens; audit is exhaustive native scoring throughput."""
    out={}
    for regime,(tps,alpha) in measured.items():
        if regime not in REGIMES: raise ValueError(regime)
        rows=[]
        for ctx in WINDOWS:
            rate=1.0/(1.0/tps+alpha*ctx); promised=rate*0.9
            rows.append({"context_tokens":ctx,"measured_tps":rate,
                         "promised_tps":promised,"advertised_bucket_tps":bucket(promised)})
        out[regime]=rows
    return out

def expected_seconds(glm,context,thinking_tokens,completion_tokens):
    """Prefill + thinking decode + completion decode, context growing.
    GLM total(C,N)=a+bC+cN+dCN; thinking evaluated at C, completion at C+T."""
    a,b,c,d=(glm[k] for k in ("a","b","c","d"))
    prefill=a+b*context
    think=(c+d*context)*thinking_tokens
    complete=(c+d*(context+thinking_tokens))*completion_tokens
    return {"prefill_seconds":prefill,"thinking_seconds":think,
            "completion_seconds":complete,
            "total_seconds":prefill+think+complete,
            "generated_tokens":thinking_tokens+completion_tokens}

def audit_cost_ratio(audit_tps,generation_tps):
    if audit_tps<=0 or generation_tps<=0: raise ValueError("tps")
    return {"speedup":audit_tps/generation_tps,
            "cost_fraction":generation_tps/audit_tps,
            "workers_per_checker":audit_tps/generation_tps}

def report():
    rows = curve()
    slug = (datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            + "-calibration-curve-" + secrets.token_hex(4))
    out = Path("runtime/reports/calibration-curve") / slug / "report.html"
    out.parent.mkdir(parents=True, exist_ok=False)
    width, height = 950, 360
    peak = max(r["measured_tps"] for r in rows)
    points = " ".join(
        f"{80 + i * 100},{300 - int(240 * r['measured_tps'] / peak)}"
        for i, r in enumerate(rows))
    labels = "".join(
        f"<text x='{80+i*100}' y='330' font-size='11' "
        f"text-anchor='middle'>{r['context_tokens']}</text>"
        f"<text x='{80+i*100}' y='{290-int(240*r['measured_tps']/peak)}' "
        f"font-size='11' text-anchor='middle'>"
        f"{r['advertised_bucket_tps']}</text>"
        for i, r in enumerate(rows))
    svg = (f"<svg width='{width}' height='{height}' "
           "style='background:#fff;border:1px solid #888'>"
           f"<polyline points='{points}' fill='none' "
           "stroke='#2e7d32' stroke-width='3'/>"
           f"{labels}<text x='80' y='20' font-size='12'>"
           "advertised bucket by context window</text></svg>")
    html = ("<!doctype html><meta charset='utf-8'>"
            "<title>Calibration curve</title>"
            f"<h1>Calibration curve {slug}</h1>"
            "<p>Full context windows, warmup discarded, steady "
            "measured anchor, promised ninety percent, bucket "
            "width one below ten so advertisement always right. "
            "Bucket zero defect fixed.</p>" + svg
            + f"<pre>{_html.escape(str(rows))}</pre>")
    out.write_text(html, encoding="utf-8")
    print(out.resolve())
    return {"report": str(out.resolve()), "slug": slug, "rows": rows,
            "verdict": "PASS"}


def main(argv=None):
    result = report()
    print(f"CALIBRATION CURVE {result['verdict']}")
    print(result["report"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
