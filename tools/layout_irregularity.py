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

NAV_JS = """()=>{const nav=document.querySelector('#ba-lab-nav');
 const pressed=[...nav.querySelectorAll('button[aria-pressed=true]')]
  .filter(e=>!!e.offsetParent).map(e=>e.id||e.textContent.trim());
 return{pressed,canonModeControlsInNav:nav.querySelectorAll('[data-canon-mode]').length,
  canonModeRadiosInWorkspace:document.querySelectorAll('#ba-canon-mode-choice input[type=radio][data-canon-mode]').length,
  canonSubtitle:document.querySelector('#ba-canon-mode-subtitle')?.textContent||null};}"""

def classify_nav(nav):
    findings=[]
    if len(nav.get("pressed",[]))>1:
        findings.append({"kind":"multiple-nav-destinations-pressed",
            "pressed":nav["pressed"],"explainable_by_app":False,
            "root_cause":"subchoice state leaked into destination navigation; "
                         "only the active experiment may be full pressed"})
    if nav.get("canonModeControlsInNav"):
        findings.append({"kind":"canon-subchoice-in-nav",
            "count":nav["canonModeControlsInNav"],"explainable_by_app":False,
            "root_cause":"Canon modes are workspace subchoices like Worker hub "
                         "choice, not navigation destinations"})
    if nav.get("canonModeRadiosInWorkspace")!=3:
        findings.append({"kind":"canon-mode-radio-group-missing",
            "count":nav.get("canonModeRadiosInWorkspace"),"explainable_by_app":False,
            "root_cause":"Muse Canon workspace must own Deterministic/API key/"
                         "Fallback Ollama as one radio choice"})
    return findings

HEAD_JS = """()=>{
 const vis=e=>!!e&&!!e.offsetParent;
 const rows=[...document.querySelectorAll('#ba-scheduler-chat .rag-turn-group')];
 const frame=document.querySelector('#ba-scheduler-app');
 const surfaces=['#ba-scheduler','#ba-scheduler-chat','#ba-chat-page','#ba-scheduler-app']
   .filter(sel=>document.querySelector(sel)?.getAttribute('style'));
 return {
  pressed_destinations:[...document.querySelectorAll('#ba-lab-nav button[aria-pressed=true]')]
    .filter(vis).map(e=>e.id),
  canon_mode_controls_in_nav:document.querySelectorAll('#ba-lab-nav [data-canon-mode]').length,
  canon_mode_radios_in_workspace:document.querySelectorAll('#ba-canon-mode-choice input[type=radio][data-canon-mode]').length,
  scheduler_visible:vis(document.querySelector('#ba-scheduler')),
  rag_visible:vis(document.querySelector('#ba-rag-page')),
  toolbar_actions:[...document.querySelectorAll('[data-scheduler-action]')].map(e=>e.dataset.schedulerAction),
  min_conversation_rows:rows.length,
  open_rows:rows.filter(e=>e.open).length,
  embedded_app_src_suffix:frame?frame.getAttribute('src'):null,
  composer_visible:vis(document.querySelector('#ba-scheduler-composer')),
  workspace_fold_present:!!document.querySelector('.ba-scheduler-workspace'),
  inline_style_surfaces:surfaces};}"""

def classify_head_mount(head):
    from tools.mcel_byzantine_scheduler_layout_oracle import check_head_mount
    return [{"kind": "head-mount-oracle", "failure": failure,
             "explainable_by_app": False,
             "root_cause": "head mounting diverges from authored shell "
                           "grammar (nav/default/toolbar/composer/embed)"}
            for failure in check_head_mount(head)]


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
            nav = page.evaluate(NAV_JS)
            head = page.evaluate(HEAD_JS)
            browser.close()
    finally:
        host.close()
    findings = classify(rows) + classify_nav(nav) + classify_head_mount(head)
    print(json.dumps({"probes": rows, "nav_selection": nav, "head_mount": head,
                      "findings": findings,
                      "verdict": "PASS" if not findings else "FAIL"}, indent=2),
          file=sys.stdout)
    return 0 if not findings else 1

if __name__ == "__main__":
    raise SystemExit(main())
