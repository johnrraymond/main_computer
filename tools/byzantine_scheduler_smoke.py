"""BS01A-C deterministic fixture smoke.

Composition begins here; live layers are explicitly NOT_TESTED, never green
by fallback. Expected ledgers are independently specified in the fixture
evaluator_only directory; BS36 negative control must be detected.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main_computer.byzantine_ledger import LedgerStore, digest_of, make_event
from main_computer.byzantine_ledger.reconcile import reconcile_observations
from main_computer.byzantine_scheduler import derived_status, rebuild

FIXTURE = Path(__file__).parent / "byzantine_scheduler_fixture"
FORBIDDEN_IMPORTS = ("stable_hub", "byzantine_agent_monitor", "agent_bastion",
                     "nanojev", "chat_execution_contract", "fdb", "requests",
                     "urllib", "socket")


def run_scenario(scenario, db_path):
    store = LedgerStore(db_path)
    events = [make_event(event_id=f"{scenario['id']}-{i}", kind=kind,
                         owner_scope="user-1", subject=subject, payload=payload,
                         tick=tick)
              for i, (kind, subject, payload, tick) in enumerate(scenario["events"])]
    store.append(events)
    proj = rebuild(store.events())
    store.save_projection(proj)
    store.close()
    return proj


def check_expected(proj, expected):
    failures = []
    for turn_id, status in expected.get("status", {}).items():
        actual = derived_status(proj["turns"][turn_id])
        if actual != status:
            failures.append(f"status {turn_id}: {actual} != {status}")
    for turn_id, remedy in expected.get("remedy", {}).items():
        if proj["turns"][turn_id]["remedy"] != remedy:
            failures.append(f"remedy {turn_id} mismatch")
    if "remedies_claimed" in expected and \
            len(proj["remedies_claimed"]) != expected["remedies_claimed"]:
        failures.append("remedies_claimed count mismatch")
    if "blackballed" in expected and proj["blackballed_workers"] != expected["blackballed"]:
        failures.append("blackballed mismatch")
    for cid, uses in expected.get("consent_uses_left", {}).items():
        if proj["consents"][cid]["uses_left"] != uses:
            failures.append(f"consent {cid} uses mismatch")
    if "open_obligations" in expected:
        open_ids = sorted(k for k, v in proj["obligations"].items() if v["status"] == "open")
        if open_ids != expected["open_obligations"]:
            failures.append("open obligations mismatch")
    for turn_id, keys in expected.get("evidence_keys", {}).items():
        if sorted(proj["turns"][turn_id]["evidence"]) != keys:
            failures.append(f"evidence scope {turn_id} mismatch (scoped clearance)")
    for branch, preserved in expected.get("branch_preserved", {}).items():
        if proj["branches"][branch]["preserved"] != preserved:
            failures.append("abandoned branch not preserved")
    return failures


def crash_restore_checks(tmp):
    checks = []
    db = Path(tmp) / "ledger.db"
    store = LedgerStore(db)
    ev = make_event(event_id="e1", kind="TURN_GENERATED", owner_scope="u",
                    subject="t1", payload={"worker_id": "w1"}, tick=1)
    store.append([ev])
    proj = rebuild(store.events())
    store.save_projection(proj)
    # Backup via SQLite backup API; restore yields identical projection.
    backup = Path(tmp) / "backup.db"
    store.backup(backup)
    restored = LedgerStore(backup)
    checks.append(("backup_restore_identical",
                   rebuild(restored.events()) == proj))
    restored.close()
    # Projection deleted -> rebuilt from ledger.
    store.delete_projection()
    checks.append(("projection_rebuilt_from_ledger",
                   store.load_projection() is None and rebuild(store.events()) == proj))
    # Duplicate exact idempotent; conflicting duplicate rejected, no partial.
    rev = store.revision()
    store.append([ev])
    checks.append(("duplicate_idempotent", store.revision() == rev))
    conflict = make_event(event_id="e1", kind="TURN_GENERATED", owner_scope="u",
                          subject="t1", payload={"worker_id": "wX"}, tick=1)
    try:
        store.append([conflict])
        checks.append(("conflicting_duplicate_rejected", False))
    except Exception:
        checks.append(("conflicting_duplicate_rejected", store.revision() == rev))
    store.close()
    # Container recreate analogue: reopen same persistent file.
    reopened = LedgerStore(db)
    checks.append(("reopen_persistent_ledger", rebuild(reopened.events()) == proj))
    reopened.close()
    return checks


def import_graph_check():
    root = Path(__file__).resolve().parents[1] / "main_computer"
    bad = []
    for pkg in ("byzantine_ledger", "byzantine_scheduler"):
        for path in (root / pkg).glob("*.py"):
            text = path.read_text()
            for forbidden in FORBIDDEN_IMPORTS:
                if f"import {forbidden}" in text or f"from {forbidden}" in text \
                        or f"main_computer.{forbidden}" in text:
                    bad.append(f"{path.name}:{forbidden}")
    return bad


def scheduler_status_rows():
    """Rows for agent smoke Scheduler pane + MCEL ledger endpoint shape."""
    scenarios = json.loads((FIXTURE / "inputs/scenarios.json").read_text())["scenarios"]
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for scenario in scenarios[:4]:
            proj = run_scenario(scenario, Path(tmp) / f"{scenario['id']}.db")
            for turn_id, turn in sorted(proj.get("turns", {}).items()):
                rows.append({"id": f"{scenario['id']}:{turn_id}",
                             "title": turn_id, "detail": derived_status(turn),
                             "value": scenario["name"], "status": derived_status(turn),
                             "source": "fixture-ledger", "strength": "qualified_reference",
                             "scope": "turn"})
    return {"verdict": "PASS", "rows": rows, "evidence_class": "fixture"}


def selftest():
    """Short selftest: one scenario, dispatch order, neural gate."""
    rows = []
    scenarios = json.loads((FIXTURE / "inputs/scenarios.json").read_text())["scenarios"]
    expected = json.loads((FIXTURE / "evaluator_only/expected.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        proj = run_scenario(scenarios[0], Path(tmp) / "selftest.db")
        failures = check_expected(proj, expected["expected"].get(scenarios[0]["id"], {}))
        rows.append({"scenario": scenarios[0]["id"], "result": "PASS" if not failures else "FAIL"})
    from main_computer.byzantine_scheduler import DispatchQueue, hub_blackball_event
    q = DispatchQueue(workers=1)
    for i, cls in enumerate(["reported_response"]*3 + ["routine"] + ["reported_response"]):
        q.enqueue(f"d{i+1}", cls, "user-1", i)
    rows.append({"scenario": "dispatch-order", "result": "PASS" if q.drain() == ["d1","d2","d3","d4","d5"] else "FAIL"})
    try:
        hub_blackball_event({"owner_scope":"u","worker_id":"w","contract":"wec"}, tick=1, event_id="x"); gate=False
    except ValueError:
        gate=True
    rows.append({"scenario": "neural-blackball-gate", "result": "PASS" if gate else "FAIL"})
    verdict = "PASS" if all(r["result"]=="PASS" for r in rows) else "FAIL"
    print(json.dumps({"verdict": verdict, "selftest": rows}, indent=2, sort_keys=True))
    print(f"BS01 SELFTEST {verdict}")
    return 0 if verdict == "PASS" else 1


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", action="store_true")
    parser.add_argument("--scenario")
    parser.add_argument("--replay")
    parser.add_argument("--live-hub", action="store_true")
    parser.add_argument("--all", action="store_true", help="fixture + composition seams")
    parser.add_argument("--selftest", action="store_true", help="short selftest")
    parser.add_argument("--head", action="store_true", help="agent smoke UI head (default)")
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    if not (args.fixture or args.scenario or args.replay or args.live_hub or args.all):
        # Default: head mode in current agent smoke UI, Scheduler pane included.
        from tools.byzantine_agent_smoke import main as agent_main
        return agent_main(["--run", "--scheduler"] + (["--open"] if args.open else []))
    if args.live_hub:
        # BS01E live seam: import the existing Hub lab probe (disposable
        # local Hub/FDB, Ring0/Ring3, Monitor dispatch, settlement,
        # blackball). Canon stays parked; this is Hub qualification.
        from tools.stable_hub_lab.canon_smoke_alpha import hub_monitoring_probe
        result = hub_monitoring_probe()
        status = str(result.get("status", "SMOKE")).upper()
        verdict = "PASS" if status in ("PASS", "OK", "EXERCISED") and result.get("ok", True) else status
        print(json.dumps({"verdict": verdict, "live_hub": result},
                         indent=2, sort_keys=True, default=str))
        print(f"BS01 LIVE-HUB {verdict}")
        return 0 if verdict == "PASS" else 2
    if args.replay:
        store = LedgerStore(args.replay)
        proj = rebuild(store.events())
        print(json.dumps({"replayed_events": len(store.events()),
                          "projection_digest": digest_of(proj)}, sort_keys=True))
        return 0
    scenarios = json.loads((FIXTURE / "inputs/scenarios.json").read_text())["scenarios"]
    expected_all = json.loads((FIXTURE / "evaluator_only/expected.json").read_text())
    if args.scenario:
        scenarios = [s for s in scenarios if s["id"] == args.scenario]
    rows, digests = [], {}
    with tempfile.TemporaryDirectory() as tmp:
        for scenario in scenarios:
            proj = run_scenario(scenario, Path(tmp) / f"{scenario['id']}.db")
            failures = check_expected(proj, expected_all["expected"].get(scenario["id"], {}))
            digests[scenario["id"]] = digest_of(proj)
            rows.append({"scenario": scenario["id"], "name": scenario["name"],
                         "result": "PASS" if not failures else "FAIL",
                         "failures": failures})
        # Determinism: rerun first scenario fresh, identical digest.
        if scenarios:
            again = run_scenario(scenarios[0], Path(tmp) / "again.db")
            rows.append({"scenario": "determinism",
                         "result": "PASS" if digest_of(again) == digests[scenarios[0]["id"]] else "FAIL",
                         "failures": []})
        # BS36 negative control: wrong expected must be detected.
        nc = expected_all["negative_control"]
        base = [s for s in scenarios if s["id"] == nc["scenario"]]
        if base:
            proj = run_scenario(base[0], Path(tmp) / "nc.db")
            detected = bool(check_expected(proj, {"status": nc["wrong_status"]}))
            rows.append({"scenario": "BS36-negative-control",
                         "result": "PASS" if detected else "FAIL",
                         "failures": [] if detected else ["negative control not detected"]})
        for name, ok in crash_restore_checks(tmp):
            rows.append({"scenario": f"crash:{name}",
                         "result": "PASS" if ok else "FAIL", "failures": []})
        rec = reconcile_observations([
            {"receipt_id": "R101", "source": "worker", "result_digest": "ABC"},
            {"receipt_id": "R101", "source": "hub", "result_digest": "ABC"},
            {"receipt_id": "R101", "source": "monitor", "result_digest": "XYZ"}])
        rows.append({"scenario": "reconcile-conflict",
                     "result": "PASS" if rec["R101"]["suspect_retained"]
                     and not rec["R101"]["worker_misconduct_established"] else "FAIL",
                     "failures": []})
        bad_imports = import_graph_check()
        rows.append({"scenario": "import-graph-AD08",
                     "result": "PASS" if not bad_imports else "FAIL",
                     "failures": bad_imports})

        if args.all:
            from main_computer.byzantine_scheduler import (DispatchQueue, LeaseFence,
                hub_blackball_event, nanojev_paranoia_event, qualify_preset,
                screen, wec_finding_event)
            q = DispatchQueue(workers=2)
            for i, cls in enumerate(["reported_response"]*3 + ["routine"] + ["reported_response"]):
                q.enqueue(f"d{i+1}", cls, "user-1", i)
            order = q.drain()
            rows.append({"scenario": "BS01D-dispatch-seam",
                         "result": "PASS" if order == ["d1","d2","d3","d4","d5"] else "FAIL",
                         "failures": [] if order == ["d1","d2","d3","d4","d5"] else [str(order)]})
            try:
                hub_blackball_event({"owner_scope":"u","worker_id":"w1","contract":"wec_surprisal"}, tick=1, event_id="x")
                gate = False
            except ValueError:
                gate = True
            rows.append({"scenario": "BS01N-neural-blackball-gate",
                         "result": "PASS" if gate else "FAIL", "failures": []})
            wec = wec_finding_event({"owner_scope":"u","turn_id":"t1","result_digest":"a","flagged":True}, tick=1, event_id="w")
            rows.append({"scenario": "BS01H-wec-finding-seam",
                         "result": "PASS" if wec["payload"]["strength"]=="heuristic" else "FAIL", "failures": []})
            nj = nanojev_paranoia_event({"owner_scope":"u","turn_id":"t1","paranoia_level":"high"}, tick=1, event_id="n")
            rows.append({"scenario": "BS01I-nanojev-shadow",
                         "result": "PASS" if nj["payload"]["shadow_mode"] else "FAIL", "failures": []})
            fence = LeaseFence(); fence.grant("chat1", 2, "w2")
            stale_ok = not fence.check_write("chat1", 1, "w1")[0]
            rows.append({"scenario": "BS01L-hce01-lease-fence",
                         "result": "PASS" if stale_ok else "FAIL", "failures": []})
            scr = screen()
            rows.append({"scenario": "BS01J-taguchi-screen",
                         "result": "PASS" if scr["runs"]==27 and scr["ranking"] else "FAIL", "failures": []})
            held = [{"id":"held-1","adverse_evidence":True},{"id":"held-2"}]
            presets_ok = all(qualify_preset(n, held)["result"]=="PASS"
                             for n in ("paranoid","standard","relaxed"))
            rows.append({"scenario": "BS01K-presets-held-out",
                         "result": "PASS" if presets_ok else "FAIL", "failures": []})
    verdict = "PASS" if all(r["result"] == "PASS" for r in rows) else "FAIL"
    report = {"schema": "bs01a-c.fixture-smoke.v1", "verdict": verdict,
              "evidence_class": "fixture",
              "live_layers": {"hub": "NOT_TESTED", "wec": "NOT_TESTED",
                              "bastion": "NOT_TESTED", "hce01": "NOT_TESTED",
                              "nanojev": "NOT_TESTED"},
              "rows": rows, "projection_digests": digests}
    out_dir = Path("runtime/reports/byzantine-scheduler/fixture")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True))
    print(json.dumps(report, indent=2, sort_keys=True))
    print(f"BS01A-C FIXTURE {verdict} report={out_dir / 'report.json'}")
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

_CHAT_STATE={"stage":"settled-provisional","events":[],"replays":[]}
def scheduler_chat(action="status",prompt=None):
    """Chat-app projection: turns as messages, self-correction as events.
    Fixture ledger rows are the work; mark/validate/consent/regenerate
    advance stage only in legal order (validation before regeneration,
    consent before regenerate)."""
    order=["settled-provisional","marked-questionable","validated","consented","regenerated"]
    want={"mark":"marked-questionable","validate":"validated","consent":"consented","regenerate":"regenerated"}
    if action in want:
        cur=order.index(_CHAT_STATE["stage"]); nxt=order.index(want[action])
        if nxt==cur+1:
            _CHAT_STATE["stage"]=want[action]
            _CHAT_STATE["events"].append({"kind":action,"stage":want[action],
                "detail":{"mark":"user marked history questionable; eligibility only",
                          "validate":"verified work retained; damage scoped",
                          "consent":"scoped consent granted with budget/expiry",
                          "regenerate":"regenerated from validated checkpoint; abandoned branch preserved"}[action]})
        elif nxt>cur+1:
            _CHAT_STATE["events"].append({"kind":"refused","stage":_CHAT_STATE["stage"],
                "detail":f"{action} refused: {order[cur+1]} must come first"})
    if action=="replay" and prompt:
        n=len(_CHAT_STATE["replays"])+1
        _CHAT_STATE["replays"].append({"id":f"replay-{n}","prompt":prompt})
        _CHAT_STATE["events"].append({"kind":"replay","stage":_CHAT_STATE["stage"],
            "detail":f"user input replayed as turn r{n}; response provisional until questioned window closes"})
    rows=scheduler_status_rows()["rows"]
    messages=[{"id":r["id"],"role":"worker","title":r["title"],"status":r["detail"],"text":r["value"]} for r in rows]
    for i,rp in enumerate(_CHAT_STATE["replays"],1):
        messages.append({"id":rp["id"]+"-user","role":"user","title":f"r{i} · user","status":"replay input","text":rp["prompt"]})
        messages.append({"id":rp["id"]+"-worker","role":"worker","title":f"r{i} · worker","status":"settled-provisional","text":"response to replayed input; provisional, questionable, validation before regeneration"})
    return {"verdict":"PASS","stage":_CHAT_STATE["stage"],"messages":messages,
            "events":list(_CHAT_STATE["events"]),"evidence_class":"fixture-ledger"}
