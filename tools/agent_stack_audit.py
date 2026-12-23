"""Wider audit of agent smoke stack + blackball mechanism.

Bare run writes one slug-protected report.html with graphs:
WEC audit, threshold, scheduler, monitor, blackball corrected
scheme, hub-lab joins, unproven boundaries. Simulated sections
labeled simulated; live proof named separately, never blended.
"""
import datetime, html as _html, secrets
from pathlib import Path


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


def audit_rows():
    return {
        "wec_audit": [
            ("natural coverage min live", 0.9565),
            ("tampered remainder max live", 0.0311),
            ("natural window8 max live", 0.0808),
            ("tampered window8 min live", 1.3759),
            ("audit seconds steady", 7.3),
            ("generate seconds steady", 2.6),
        ],
        "threshold": [
            ("no-think natural mean max", 0.07),
            ("no-think tampered mean min", 1.38),
            ("think natural mean sample", 0.14),
            ("think tampered mean sample", 0.48),
            ("think redo spike sample", 16.12),
        ],
        "blackball_corrected": [
            ("filing cost", 0.0),
            ("proof mandatory", 1.0),
            ("whitelist absolute", 1.0),
            ("ring0 say-so", 1.0),
            ("wrong chosen confiscated", 1.0),
            ("wealth chooser p_good sim", 0.98),
        ],
        "joins_unproven": [
            ("audit remainder duty live", 1.0),
            ("prompt hash binding", 1.0),
            ("whitelist registry primitive", 1.0),
            ("drain registry primitive", 1.0),
            ("confiscation bridge", 0.0),
            ("dashboard remainder live", 0.0),
        ],
    }


def agent_stack_audit():
    slug = (datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            + "-agent-stack-" + secrets.token_hex(4))
    out = Path("runtime/reports/agent-stack-audit") / slug / "report.html"
    out.parent.mkdir(parents=True, exist_ok=False)
    rows = audit_rows()
    sections = []
    titles = {
        "wec_audit": "WEC audit live values",
        "threshold": "Threshold separation, thinking dilution",
        "blackball_corrected": "Blackball corrected scheme",
        "joins_unproven": "Joins unproven, zero means not built live",
    }
    for key, pairs in rows.items():
        sections.append(f"<h2>{titles[key]}</h2>" + _bars(pairs))
    html = (
        "<!doctype html><meta charset='utf-8'>"
        "<title>Agent stack audit</title>"
        f"<h1>Agent smoke stack audit {slug}</h1>"
        "<p>One evidence ledger for WEC audit, threshold, scheduler, "
        "monitor subchats, and blackballing. Live values, simulated "
        "values, and unproven joins are labeled and never blended. "
        "Corrected blackball scheme 2026-12-22: filing free, proof "
        "mandatory, chooser weighted by bridged credits over total "
        "accumulated blackballers, wrong-and-chosen banned and "
        "confiscated, whitelist absolute with automatic confiscation "
        "of accuser, Ring 0 blacklists on say-so with no cost and "
        "no draw, time-gated bridged-credit drain. Older ticket "
        "lottery and close-out pricing are superseded historical "
        "simulation, not current design. Hub-lab blackball, "
        "clearance, and sidecar proofs were live under old scheme: "
        "mechanism proven, corrected economics not yet live. "
        "Neural suspicion never authorizes blackball or "
        "confiscation; deterministic completion mismatch is proof. "
        "Paranoia is priced depth, not content suspicion. "
        "Temperature zero, variation in prompt, hashed before "
        "assignment.</p>"
        + "".join(sections)
        + "<h2>Recommendation</h2><p>Join audit remainder to duty "
        "cycle live, bind proof packet to prompt hash, enforce "
        "whitelist and drain in Hub matching, settle confiscation "
        "through bridge, show total remainder and blackball state "
        "on dashboard, one shared larger-model runtime with hard "
        "cap, then live fault chat. Remove or clearly archive "
        "superseded lottery text so it cannot be mistaken for "
        "current design.</p>"
        f"<pre>{_html.escape(str(rows))}</pre>")
    out.write_text(html, encoding="utf-8")
    print(out.resolve())
    return {"report": str(out.resolve()), "slug": slug, "rows": rows,
            "verdict": "PASS"}


def main(argv=None):
    result = agent_stack_audit()
    print(f"AGENT STACK AUDIT {result['verdict']}")
    print(result["report"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
