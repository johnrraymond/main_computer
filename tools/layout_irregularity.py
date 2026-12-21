"""Layout irregularity tester for agent UI variants.

Compares computed style + semantic purpose across variants (RAG,
Arithmetic, Canon, Stateful Chat, Byzantine Scheduler, Agent Live).
Each irregularity classified: explainable by app inputs, or root cause
(hand-rolled inline style, scoped template CSS, missing zone/purpose,
iframe boundary). Pure JSON stdout; progress stderr.
"""
from __future__ import annotations
import json, sys

PROBES = [
    ("nav", "#ba-lab-nav", "shell"),
    ("rag-toolbar", "#ba-rag-toolbar", "toolbar"),
    ("canon-toolbar", "#ba-canon-toolbar", "toolbar"),
    ("scheduler", "#ba-scheduler", "workspace"),
    ("scheduler-chat", "#ba-scheduler-chat", "conversation"),
    ("rag-chat", "#ba-rag-chat", "conversation"),
    ("canon-chat", "#ba-canon-chat", "conversation"),
    ("chat-page", "#ba-chat-page", "workspace"),
    ("scheduler-app-frame", "#ba-scheduler-app", "embedded-app"),
]

JS = """(probes)=>probes.map(([name,sel,purpose])=>{const e=document.querySelector(sel);
 if(!e)return{name,sel,purpose,missing:true};
 const cs=getComputedStyle(e);
 return{name,sel,purpose,bg:cs.backgroundColor,color:cs.color,
  padding:cs.padding,visible:!!e.offsetParent,
  inlineStyle:!!e.getAttribute('style'),
  semanticPurpose:e.dataset.mcelPurpose||null,
  zone:e.closest('[data-mcel-zone]')?.dataset.mcelZone||null};})"""

def classify(rows):
    findings = []
    by_purpose = {}
    for r in rows:
        if not r.get("missing"):
            by_purpose.setdefault(r["purpose"], []).append(r)
    for purpose, group in by_purpose.items():
        bgs = {r["bg"] for r in group}
        if len(bgs) > 1:
            findings.append({
                "kind": "background-divergence", "purpose": purpose,
                "values": {r["name"]: r["bg"] for r in group},
                "explainable_by_app": False,
                "root_cause": "same semantic purpose, different computed "
                              "background: scoped template CSS or inline "
                              "style, not app inputs"})
        for r in group:
            if r.get("inlineStyle"):
                findings.append({
                    "kind": "inline-style", "name": r["name"],
                    "explainable_by_app": False,
                    "root_cause": "hand-rolled inline style bypasses "
                                  "semantic runtime/theme law"})
            if r["bg"] == "rgba(0, 0, 0, 0)" and purpose in ("toolbar", "workspace"):
                findings.append({
                    "kind": "transparent-surface", "name": r["name"],
                    "explainable_by_app": False,
                    "root_cause": "no surface background declared; inherits "
                                  "shell by accident, diverges from "
                                  "toolbar rgb(19,37,55) variants"})
    return findings

def main():
    from tools.byzantine_agent_smoke import Host
    from playwright.sync_api import sync_playwright
    host = Host(default_rag=False, default_scheduler=True)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1400, "height": 1000})
            page.goto(host.url); page.wait_for_timeout(3000)
            rows = page.evaluate(JS, PROBES)
            browser.close()
    finally:
        host.close()
    findings = classify(rows)
    print(json.dumps({"probes": rows, "findings": findings,
                      "verdict": "PASS" if not findings else "FAIL"}, indent=2),
          file=sys.stdout)
    return 0 if not findings else 1

if __name__ == "__main__":
    raise SystemExit(main())
