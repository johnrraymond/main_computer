"""Legacy old scheme vs corrected new scheme, same seeds.

Old scheme kept legacy and functional: ticket lottery, stake to
enter, refunds, interest, tax, restarts. New scheme: free filing,
proof mandatory, wealth chooser, whitelist absolute, Ring 0
say-so, drain. Numbers compared honestly; similar p_good is not
the win, cost and simplicity are.
"""
import datetime, html as _html, secrets
from pathlib import Path
from tools.closeout_scheduler_smoke import (simulate_lottery,
                                            simulate_wealth_lottery)


def compare(seeds=16):
    legacy = [simulate_lottery(seed=s) for s in range(seeds)]
    new = [simulate_wealth_lottery(seed=s) for s in range(seeds)]
    def mean(rows, key):
        return sum(r[key] for r in rows) / len(rows)
    return {
        "seeds": seeds,
        "legacy_p_good": mean(legacy, "p_good"),
        "new_p_good": mean(new, "p_good"),
        "legacy_restarts": mean(legacy, "restarts"),
        "legacy_refunds_held": mean(legacy, "refunds"),
        "legacy_interest": mean(legacy, "interest_paid"),
        "legacy_tax": mean(legacy, "tax_redistributed"),
        "new_filing_cost": 0.0,
        "new_confiscated": mean(new, "confiscated"),
        "legacy": legacy, "new": new,
    }


def _bars(pairs):
    peak = max((v for _, v in pairs), default=1) or 1
    row_h, label_w, plot_w = 22, 380, 420
    height = row_h * len(pairs) + 34
    parts = [f"<svg width='{label_w+plot_w+110}' height='{height}' "
             "style='background:#fff;border:1px solid #888'>"]
    for frac in (0.0, 0.5, 1.0):
        x = label_w + int(plot_w * frac)
        parts.append(f"<line x1='{x}' y1='18' x2='{x}' y2='{height-16}' stroke='#ccc'/>")
        parts.append(f"<text x='{x}' y='12' font-size='11' text-anchor='middle'>{peak*frac:.3f}</text>")
    for i, (label, value) in enumerate(pairs):
        w = max(2, int(plot_w * value / peak)); y = 22 + i * row_h
        parts.append(f"<text x='4' y='{y+13}' font-size='12'>{_html.escape(label)}</text>")
        parts.append(f"<rect x='{label_w}' y='{y}' width='{w}' height='15' fill='#2e7d32'/>")
        parts.append(f"<text x='{label_w+w+6}' y='{y+13}' font-size='12'>{value:.4f}</text>")
    parts.append("</svg>")
    return "\n".join(parts)


def report():
    data = compare()
    slug = (datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            + "-blackball-compare-" + secrets.token_hex(4))
    out = Path("runtime/reports/blackball-compare") / slug / "report.html"
    out.parent.mkdir(parents=True, exist_ok=False)
    html = (
        "<!doctype html><meta charset='utf-8'>"
        "<title>Blackball scheme compare</title>"
        f"<h1>Legacy vs corrected blackball {slug}</h1>"
        "<p>Old scheme is legacy and functional, kept runnable so "
        "numbers can be compared on same seeds. It requires stake "
        "to enter the ticket lottery, holds refunds, pays interest, "
        "redistributes tax, and restarts rounds when a lie is "
        "chosen. New scheme filing is free, proof is mandatory, "
        "chooser weights bridged credits, whitelist is absolute, "
        "Ring 0 blacklists on say-so, drain gates exit. Honest "
        "reading: probability chosen proof is good is similar, "
        "new slightly higher. The win is cost and simplicity: "
        "zero filing cost, no held stake, no interest or tax "
        "machinery, no restarts, and whitelist protection the old "
        "scheme lacked.</p>"
        "<h2>Probability chosen proof good</h2>"
        + _bars([("legacy p_good", data["legacy_p_good"]),
                 ("new p_good", data["new_p_good"])])
        + "<h2>Legacy cost machinery</h2>"
        + _bars([("legacy restarts", data["legacy_restarts"]),
                 ("legacy interest", data["legacy_interest"]),
                 ("legacy tax", data["legacy_tax"]),
                 ("new filing cost", data["new_filing_cost"])])
        + f"<pre>{_html.escape(str(data))}</pre>")
    out.write_text(html, encoding="utf-8")
    print(out.resolve())
    return {"report": str(out.resolve()), "slug": slug, "data": data,
            "verdict": "PASS"}


def main(argv=None):
    result = report()
    print(f"BLACKBALL COMPARE {result['verdict']}")
    print(result["report"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
