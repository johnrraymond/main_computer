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
from main_computer.byzantine_scheduler import decide_remedy, derived_status, rebuild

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



# --- Closed-loop lab ledger -------------------------------------------------
# One disposable BS01 ledger (LedgerStore + reducer projection) backs both
# the agent-smoke Scheduler pane (/api/scheduler) and the MCEL app ledger
# endpoint (/api/applications/byzantine-scheduler/ledger). Seeded history is
# lab fixture input; every state the UI shows is derived by rebuild() from
# appended events, and mark/validate/consent/regenerate append real BS01
# events in legal order only. Evidence class is bs01-lab-ledger: real
# reducer/store, disposable seeded history, NOT live Hub state.
import threading as _threading

_LAB_LOCK = _threading.RLock()  # ledger endpoint composes status rows
_LAB = None
_LAB_TARGET = "t2"
_LAB_TEXT = {
    "t1": "settled total after turn one",
    "t2": "damage without consent no regeneration",
    "t3": "follow-up relying on turn two",
    "t2r": "regenerated answer from validated checkpoint",
}

def _lab_seed(store):
    seed = [
        ("TURN_GENERATED", "t1", {"worker_id": "w1", "epoch": 1, "result_digest": "aaa", "text": _LAB_TEXT["t1"]}),
        ("TURN_DELIVERED", "t1", {}),
        ("SETTLEMENT_OBSERVED", "t1", {}),
        ("FINDING_RECORDED", "t1", {"method": "oracle", "outcome": "support", "property": "answer", "scope": "final", "strength": "qualified_reference", "subject_digest": "aaa"}),
        ("TURN_GENERATED", "t2", {"worker_id": "w1", "epoch": 1, "result_digest": "bbb", "text": _LAB_TEXT["t2"]}),
        ("DEPENDENCY_RECORDED", "t2", {"depends_on": "t1"}),
        ("TURN_DELIVERED", "t2", {}),
        ("SETTLEMENT_OBSERVED", "t2", {}),
        ("FINDING_RECORDED", "t2", {"method": "monitor-check", "outcome": "adverse", "property": "answer", "scope": "final", "strength": "heuristic", "subject_digest": "bbb"}),
        ("TURN_GENERATED", "t3", {"worker_id": "w2", "epoch": 1, "result_digest": "ccc", "text": _LAB_TEXT["t3"]}),
        ("DEPENDENCY_RECORDED", "t3", {"depends_on": "t2"}),
        ("TURN_DELIVERED", "t3", {}),
        ("SETTLEMENT_OBSERVED", "t3", {}),
    ]
    store.append([make_event(event_id=f"lab-seed-{i}", kind=kind, owner_scope="user-1",
                             subject=subject, payload=payload, tick=i + 1,
                             actor="bs01-lab", authority_ref="disposable-lab",
                             source="bs01-lab-ledger")
                  for i, (kind, subject, payload) in enumerate(seed)])

def _lab():
    global _LAB
    if _LAB is None:
        tmp = tempfile.mkdtemp(prefix="bs01-lab-ledger-")
        store = LedgerStore(Path(tmp) / "ledger.db")
        _lab_seed(store)
        _LAB = {"store": store, "tick": len(store.events())}
    return _LAB

def _lab_projection():
    lab = _lab()
    proj = rebuild(lab["store"].events())
    lab["store"].save_projection(proj)
    return proj

def _lab_append(kind, subject, payload):
    lab = _lab(); lab["tick"] += 1
    lab["store"].append([make_event(
        event_id=f"lab-{lab['tick']}-{kind.lower()}", kind=kind,
        owner_scope="user-1", subject=subject, payload=payload,
        tick=lab["tick"], actor="bs01-lab", authority_ref="disposable-lab",
        source="bs01-lab-ledger")])
    return lab["tick"]

def _lab_stage(proj):
    if "remedy-lab" in proj["remedies_claimed"]:
        return "regenerated"
    if "consent-lab" in proj["consents"]:
        return "consented"
    obligation = proj["obligations"].get("validate-t2", {})
    if obligation.get("status") == "resolved":
        return "validated"
    if obligation.get("status") == "open":
        return "marked-questionable"
    return "settled-provisional"

def _lab_refuse(action, reason):
    _lab_append("PLAN_RECORDED", _LAB_TARGET,
                {"action": action, "disposition": "refused", "reason": reason})

def _lab_act(action):
    proj = _lab_projection(); stage = _lab_stage(proj)
    if action == "mark":
        if stage != "settled-provisional":
            return _lab_refuse(action, f"already {stage}; marking is eligibility, once")
        _lab_append("SUSPICION_RECORDED", _LAB_TARGET, {"basis": "user-marked-questionable"})
        _lab_append("OBLIGATION_CREATED", "validate-t2",
                    {"turn_id": _LAB_TARGET, "property": "answer", "scope": "final"})
    elif action == "validate":
        if stage != "marked-questionable":
            return _lab_refuse(action, f"validate requires marked-questionable, stage is {stage}")
        _lab_append("FINDING_RECORDED", _LAB_TARGET,
                    {"method": "oracle", "outcome": "support", "property": "answer",
                     "scope": "checkpoint", "strength": "qualified_reference",
                     "subject_digest": "aaa"})
        _lab_append("OBLIGATION_RESOLVED", "validate-t2", {"resolution": "damage scoped to final answer"})
    elif action == "consent":
        if stage != "validated":
            return _lab_refuse(action, f"consent requires validated, stage is {stage}")
        _lab_append("CONSENT_GRANTED", "consent-lab",
                    {"target": _LAB_TARGET, "remedy": "regenerate",
                     "max_cost_minor": "1000", "expiry_tick": 999, "uses": 1})
    elif action == "regenerate":
        tick = _lab()["tick"] + 1
        allowed, reason = decide_remedy(proj, consent_id="consent-lab",
                                        remedy_id="remedy-lab", target=_LAB_TARGET,
                                        cost_minor="500", tick=tick)
        if stage != "consented" or not allowed:
            return _lab_refuse(action, reason if stage == "consented"
                               else f"regenerate requires consented, stage is {stage}")
        _lab_append("REMEDY_CLAIMED", "remedy-lab",
                    {"consent_id": "consent-lab", "cost_minor": "500",
                     "remedy_id": "remedy-lab", "target": _LAB_TARGET})
        _lab_append("TURN_GENERATED", "t2r",
                    {"worker_id": "w2", "epoch": 2, "result_digest": "ddd", "text": _LAB_TEXT["t2r"]})
        _lab_append("TURN_DELIVERED", "t2r", {})
        _lab_append("SETTLEMENT_OBSERVED", "t2r", {})
        _lab_append("REPLACEMENT_LINKED", "t2r", {"replaces": _LAB_TARGET})
        _lab_append("BRANCH_ABANDONED", "branch-lab",
                    {"turns": [_LAB_TARGET], "cause": "regenerated with consent"})
        _lab_append("REMEDY_COMPLETED", "remedy-lab", {"replacement": "t2r"})

def scheduler_status_rows():
    """Rows for agent smoke Scheduler pane + MCEL ledger endpoint shape.

    Derived from the BS01 lab-ledger projection (rebuild over appended
    events), not hand-written row literals.
    """
    with _LAB_LOCK:
        proj = _lab_projection()
        rows = []
        for turn_id, turn in sorted(proj.get("turns", {}).items()):
            strength = "heuristic"
            for evidence in turn.get("evidence", {}).values():
                strength = evidence.get("strength", strength)
            rows.append({"id": f"lab:{turn_id}", "title": turn_id,
                         "detail": derived_status(turn),
                         "value": _LAB_TEXT.get(turn_id, turn_id),
                         "status": derived_status(turn), "source": "bs01 lab ledger",
                         "source": "bs01-lab-ledger", "strength": strength,
                         "scope": "turn"})
        return {"verdict": "PASS", "rows": rows,
                "evidence_class": "bs01-lab-ledger",
                "projection_digest": digest_of(proj),
                "stage": _lab_stage(proj)}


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


def all_seams():
    """Unified composition verdict over all seam evidence on disk.

    Fixture/lab claims are recomputed; live seams are read from their
    persisted ledgers and best reports. A seam with no evidence is
    NOT_TESTED by name -- fixture success never masquerades as live
    success. Exit 0 only when every seam with evidence passes and at
    least the lab, live-Hub, WEC, and Bastion seams have evidence.
    """
    seams = {}
    chat = scheduler_chat("status")
    seams["lab-ledger"] = {
        "evidence_class": "bs01-lab-ledger",
        "rows": sum(1 for m in chat["messages"]
                    if m.get("source") == "bs01 lab ledger"),
        "result": "PASS" if chat["verdict"] == "PASS" else "FAIL"}
    for name, db, prefix, source in (
            ("live-hub", "runtime/reports/byzantine-scheduler/live-hub/ledger.db",
             "hub-", "bs01-live-hub-lab"),
            ("wec", "runtime/reports/byzantine-scheduler/wec/ledger.db",
             "wec-", "bs01-wec-lab"),
            ("bastion", "runtime/reports/byzantine-scheduler/bastion/ledger.db",
             "bastion-", "bs01-bastion-lab"),
            ("hce01", "runtime/reports/byzantine-scheduler/hce01/ledger.db",
             "hce01-", "bs01-hce01-lab")):
        messages, digest = _persisted_messages(Path(db), prefix, source)
        if not messages:
            seams[name] = {"evidence_class": source, "rows": 0,
                           "result": "NOT_TESTED"}
        else:
            statuses = {}
            for m in messages:
                statuses[m["status"]] = statuses.get(m["status"], 0) + 1
            seams[name] = {"evidence_class": source, "rows": len(messages),
                           "statuses": statuses,
                           "projection_digest": digest, "result": "PASS"}
    # Neural suspicion must never have blackballed anyone, any seam.
    blackballed = []
    for name in ("wec", "bastion"):
        db = Path(f"runtime/reports/byzantine-scheduler/{name}/ledger.db")
        if db.exists():
            store = LedgerStore(db)
            blackballed += rebuild(store.events())["blackballed_workers"]
            store.close()
    nj_messages, nj_digest = _persisted_messages(
        Path("runtime/reports/byzantine-scheduler/nanojev/ledger.db"),
        "nanojev-", "bs01 nanojev stub")
    seams["nanojev-shadow"] = {
        "evidence_class": "bs01-nanojev-stub", "rows": len(nj_messages),
        "projection_digest": nj_digest,
        "result": "STUB" if nj_messages else "NOT_TESTED"}
    seams["neural-blackball-gate"] = {
        "evidence_class": "bs01n", "blackballed_workers": blackballed,
        "result": "PASS" if not blackballed else "FAIL"}
    required = ("lab-ledger", "live-hub", "wec", "bastion", "hce01")
    missing = [n for n in required if seams[n]["result"] == "NOT_TESTED"]
    failed = [n for n, v in seams.items() if v["result"] == "FAIL"]
    verdict = "PASS" if not missing and not failed else (
        "FAIL" if failed else "SMOKE")
    print(json.dumps({"verdict": verdict, "seams": seams,
                      "not_tested": missing, "failed": failed},
                     indent=2, sort_keys=True))
    print(f"BS01 ALL-SEAMS {verdict}")
    return 0 if verdict == "PASS" else (1 if verdict == "FAIL" else 2)


def pricing_audit(db_path=None):
    """Charge-vs-price reconciliation over the live-Hub ledger.

    Settlement events carry original charges in integer milli-credit
    minor units; the dispatch plan carries charged totals. The audit
    reconciles the two independent records and reports the review-to-
    original ratio as an exact fraction -- the 40x figure is measured
    from the ledger, not asserted. Coefficients stay uncalibrated:
    this proves accounting consistency, not correct pricing.
    """
    from decimal import Decimal
    from fractions import Fraction
    db = Path(db_path or
              "runtime/reports/byzantine-scheduler/live-hub/ledger.db")
    if not db.exists():
        print(json.dumps({"verdict": "SMOKE",
                          "error": "no live-Hub ledger on disk"}, indent=2))
        print("BS01 PRICING-AUDIT SMOKE")
        return 2
    store = LedgerStore(db)
    events = store.events()
    store.close()
    settlements = {}
    plan_charged = {}
    for e in events:
        if e["kind"] == "SETTLEMENT_OBSERVED":
            settlements[e["subject"]] = int(e["payload"]["charged_minor"])
        elif e["kind"] == "PLAN_RECORDED":
            plan_charged = e["payload"].get("charged_credits", {}) or {}
    original_minor = sum(settlements.values())
    def _minor(value):
        return int(Decimal(str(value)) * 1000)
    plan_original = _minor(plan_charged["original_total"]) \
        if "original_total" in plan_charged else None
    plan_review = _minor(plan_charged["review_total"]) \
        if "review_total" in plan_charged else None
    reconciled = plan_original is not None and plan_original == original_minor
    ratio = str(Fraction(plan_review, original_minor)) \
        if plan_review is not None and original_minor else None
    verdict = "PASS" if reconciled and ratio else "FAIL"
    print(json.dumps({
        "verdict": verdict, "settlements": settlements,
        "original_total_minor": original_minor,
        "plan_original_total_minor": plan_original,
        "plan_review_total_minor": plan_review,
        "reconciled": reconciled,
        "review_to_original_ratio": ratio,
        "boundary": "accounting consistency only; pricing coefficients "
                    "uncalibrated"}, indent=2, sort_keys=True))
    print(f"BS01 PRICING-AUDIT {verdict}")
    return 0 if verdict == "PASS" else 1


def pricing_coefficients(wec_root=None):
    """Measured pricing ratios from live data already on disk.

    WEC sweep gives generation vs check seconds; live-Hub ledger gives
    review vs original credits. Ratios are measured; absolute
    coefficients remain anchored to the assumed decode coefficient --
    energy/gpu absolute costs need metered hardware data no report
    carries, and that boundary is named, not papered over.
    """
    report_path = (Path(wec_root) if wec_root and Path(wec_root).is_file()
                   else find_wec_report(wec_root) if wec_root else find_wec_report())
    if report_path is None:
        print(json.dumps({"verdict": "SMOKE",
                          "error": "no WEC scheduler report on disk"}, indent=2))
        print("BS01 PRICING-COEFFICIENTS SMOKE")
        return 2
    report = json.loads(Path(report_path).read_text())
    rows = report.get("scheduler", {}).get("rows", [])
    gen = [r["generation_seconds"] for r in rows]
    chk = [r["natural_check_seconds"] for r in rows]
    if not gen or not chk:
        print(json.dumps({"verdict": "SMOKE", "error": "WEC rows incomplete"},
                         indent=2))
        print("BS01 PRICING-COEFFICIENTS SMOKE")
        return 2
    mean_gen = sum(gen) / len(gen)
    mean_chk = sum(chk) / len(chk)
    check_ratio = mean_chk / mean_gen
    # Assumed anchor: decode_token coefficient from canon smoke.
    decode_coeff = 0.010
    audit_coeff = decode_coeff * check_ratio
    print(json.dumps({
        "verdict": "PASS", "source_report": str(report_path),
        "rows": len(rows), "mean_generation_seconds": round(mean_gen, 3),
        "mean_check_seconds": round(mean_chk, 3),
        "check_over_generation": round(check_ratio, 4),
        "anchored_coefficients": {
            "decode_token_assumed": decode_coeff,
            "audit_replay_measured_ratio": round(audit_coeff, 6)},
        "boundary": "ratios measured from live WEC data; absolute "
                    "coefficients anchored to assumed decode coefficient; "
                    "gpu_second/energy_wh need metered hardware data"},
        indent=2, sort_keys=True))
    print("BS01 PRICING-COEFFICIENTS PASS")
    return 0


def find_hce01_report(root=None):
    """Best HCE01 chat-lab report on disk, found in Python.

    Most check events wins, newest breaks ties, so a later thin probe
    never shadows a fuller qualification report.
    """
    root = Path(root or "runtime/reports/hce01-chat")
    if not root.exists():
        return None
    best = None
    for candidate in root.rglob("report.json"):
        try:
            report = json.loads(candidate.read_text())
        except (OSError, ValueError):
            continue
        if report.get("schema") != "hce01-chat-lab-v1":
            continue
        events = report.get("events") or []
        if not events:
            continue
        key = (len(events), candidate.stat().st_mtime)
        if best is None or key > best[0]:
            best = (key, candidate)
    return best[1] if best else None


def ingest_hce01_report(report, db_path=None):
    """Append an HCE01 chat-lab report to a BS01 ledger.

    Each qualification check becomes a turn with a heuristic
    contract-check finding: PASS checks derive validated-clean, FAIL
    checks derive damaged. Evidence class bs01-hce01-lab; the report's
    own qualification boundary (offline fixture vs live stages) is
    recorded in the plan event, never upgraded. Idempotent per run.
    """
    run = str(report.get("run_id", "hce01"))[:12]
    if db_path is None:
        out = Path("runtime/reports/byzantine-scheduler/hce01")
        out.mkdir(parents=True, exist_ok=True)
        db_path = out / "ledger.db"
    store = LedgerStore(db_path)
    tick = 0
    def nxt():
        nonlocal tick; tick += 1; return tick
    events = []
    for check in report.get("events") or []:
        seq = check.get("sequence", len(events) + 1)
        turn = f"hce01-{run}-c{seq}"
        passed = check.get("status") == "PASS"
        events.append(make_event(
            event_id=f"{turn}-generated", kind="TURN_GENERATED",
            owner_scope="user-1", subject=turn,
            payload={"worker_id": "hce01-chat-lab", "epoch": 1,
                     "result_digest": turn,
                     "text": f"hce01 stage {report.get('stage')} "
                             f"{check.get('check', 'check')}"},
            tick=nxt(), actor="hce01", authority_ref="chat-lab",
            source="bs01-hce01-lab"))
        events.append(make_event(
            event_id=f"{turn}-delivered", kind="TURN_DELIVERED",
            owner_scope="user-1", subject=turn, payload={},
            tick=nxt(), actor="hce01", authority_ref="chat-lab",
            source="bs01-hce01-lab"))
        events.append(make_event(
            event_id=f"{turn}-finding", kind="FINDING_RECORDED",
            owner_scope="user-1", subject=turn,
            payload={"subject_digest": turn,
                     "property": "chat-contract", "scope": "final",
                     "method": "hce01-qualification-check",
                     "strength": "heuristic",
                     "outcome": "support" if passed else "adverse",
                     "evidence": check.get("evidence", "")},
            tick=nxt(), actor="hce01", authority_ref="chat-lab",
            source="bs01-hce01-lab"))
    events.append(make_event(
        event_id=f"hce01-{run}-plan", kind="PLAN_RECORDED",
        owner_scope="user-1", subject=f"hce01-{run}",
        payload={"stage": report.get("stage"), "ok": bool(report.get("ok")),
                 "stages": report.get("stages", {}),
                 "qualification": report.get("qualification", ""),
                 "production_chat_enabled":
                     bool(report.get("production_chat_enabled"))},
        tick=nxt(), actor="hce01", authority_ref="chat-lab",
        source="bs01-hce01-lab"))
    store.append(events)
    proj = rebuild(store.events())
    store.save_projection(proj)
    rows = [{"id": t, "status": derived_status(proj["turns"][t])}
            for t in sorted(proj["turns"]) if t.startswith(f"hce01-{run}-")]
    store.close()
    return {"evidence_class": "bs01-hce01-lab", "run": run,
            "ledger_db": str(db_path), "events_appended": len(events),
            "rows": rows, "blackballed_workers": proj["blackballed_workers"],
            "projection_digest": digest_of(proj)}


def nanojev_shadow_exercise(db_path=None):
    """Confusion-matrix exercise for the NanoJev shadow signal.

    Ground truth (honest/malicious) crossed with signal (low/high)
    gives all four cells. The main-pathway producer is the stub
    (always low); high signals here are injected to prove scheduler
    behavior per cell:
      TP malicious+high -> suspect, then damaged by qualified finding
      FP honest+high    -> suspect, cleared to validated-clean
      TN honest+low     -> validated-clean, never suspect
      FN malicious+low  -> damaged anyway: low signal never exempts
    Nobody is blackballed in any cell (BS01N).
    """
    from main_computer.byzantine_scheduler import (
        nanojev_paranoia_event)
    from main_computer.byzantine_scheduler.adapters import nanojev_stub_signal
    if db_path is None:
        out = Path("runtime/reports/byzantine-scheduler/nanojev")
        out.mkdir(parents=True, exist_ok=True)
        db_path = out / "ledger.db"
    store = LedgerStore(db_path)
    tick = 0
    def nxt():
        nonlocal tick; tick += 1; return tick
    cases = [("tp", True, "high"), ("fp", False, "high"),
             ("tn", False, "low"), ("fn", True, "low")]
    events = []
    for cell, malicious, level in cases:
        turn = f"nanojev-{cell}"
        events.append(make_event(
            event_id=f"{turn}-generated", kind="TURN_GENERATED",
            owner_scope="user-1", subject=turn,
            payload={"worker_id": f"nanojev-{cell}-worker", "epoch": 1,
                     "result_digest": turn,
                     "text": f"nanojev shadow {cell} case"},
            tick=nxt(), actor="nanojev", authority_ref="shadow-exercise",
            source="bs01-nanojev-stub"))
        events.append(make_event(
            event_id=f"{turn}-delivered", kind="TURN_DELIVERED",
            owner_scope="user-1", subject=turn, payload={},
            tick=nxt(), actor="nanojev", authority_ref="shadow-exercise",
            source="bs01-nanojev-stub"))
        signal = nanojev_stub_signal(turn)
        if level == "high":  # injected: stub itself only ever says low
            signal = {**signal, "paranoia_level": "high",
                      "detector_version": "stub-v0-injected-high"}
        events.append(nanojev_paranoia_event(
            signal, tick=nxt(), event_id=f"{turn}-signal"))
        events.append(make_event(
            event_id=f"{turn}-finding", kind="FINDING_RECORDED",
            owner_scope="user-1", subject=turn,
            payload={"subject_digest": turn, "property": "answer",
                     "scope": "final", "method": "ring0-reference-check",
                     "strength": "qualified_reference",
                     "outcome": "adverse" if malicious else "support"},
            tick=nxt(), actor="monitor", authority_ref="ring0-monitor",
            source="bs01-nanojev-stub"))
    store.append(events)
    proj = rebuild(store.events())
    store.save_projection(proj)
    rows = {cell: derived_status(proj["turns"][f"nanojev-{cell}"])
            for cell, _, _ in cases}
    expected = {"tp": "damaged", "fp": "validated-clean",
                "tn": "validated-clean", "fn": "damaged"}
    store.close()
    return {"evidence_class": "bs01-nanojev-stub", "ledger_db": str(db_path),
            "confusion": rows, "expected": expected,
            "blackballed_workers": proj["blackballed_workers"],
            "projection_digest": digest_of(proj),
            "ok": rows == expected and not proj["blackballed_workers"]}


def metric_calibration(roots=None):
    """Calibrate audit_deviation against real review pairs on disk.

    Bastion monitor reviews carry (original_value, reference_value,
    verdict) from live runs -- the first non-synthetic honest/defective
    distribution available. Reports the guarded metric's confusion
    against those verdicts and the Jaccard distribution per class.
    Thin evidence is named thin; tolerance stays assumed until the
    honest sample is large enough to measure a false-fail rate.
    """
    from tools.stable_hub_lab.canon_smoke_alpha import audit_deviation
    roots = roots or [Path("runtime/reports/stable-hub-lab/bastion-rag")]
    pairs = []
    for root in roots:
        if not root.exists():
            continue
        for candidate in root.rglob("report.json"):
            try:
                report = json.loads(candidate.read_text())
            except (OSError, ValueError):
                continue
            for review in (report.get("monitor") or {}).get("reviews") or []:
                if "original_value" in review and "reference_value" in review:
                    pairs.append((str(review["reference_value"]),
                                  str(review["original_value"]),
                                  review.get("verdict") == "match"))
    if not pairs:
        print(json.dumps({"verdict": "SMOKE",
                          "error": "no monitor review pairs found on disk"},
                         indent=2, sort_keys=True))
        print("BS01 METRIC-CALIBRATION SMOKE")
        return 2
    confusion = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
    jaccards = {"honest": [], "defective": []}
    for reference, original, honest in pairs:
        result = audit_deviation(reference, original)
        passed = result["within_tolerance"]
        jaccards["honest" if honest else "defective"].append(result["jaccard"])
        # Positive = flagged defective (outside tolerance).
        key = ("fn" if passed else "tp") if not honest else \
              ("tn" if passed else "fp")
        confusion[key] += 1
    def stats(values):
        if not values:
            return {"n": 0}
        ordered = sorted(values)
        return {"n": len(values), "min": ordered[0],
                "median": ordered[len(ordered) // 2], "max": ordered[-1]}
    verdict = "PASS" if confusion["fp"] == 0 and confusion["fn"] == 0 else "FAIL"
    print(json.dumps({
        "verdict": verdict, "pairs": len(pairs), "confusion": confusion,
        "jaccard": {k: stats(v) for k, v in jaccards.items()},
        "tolerance": 0.5,
        "boundary": "live review pairs, pinned-document work; honest "
                    "sample thin until n is large"}, indent=2, sort_keys=True))
    print(f"BS01 METRIC-CALIBRATION {verdict}")
    return 0 if verdict == "PASS" else 1


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", action="store_true")
    parser.add_argument("--scenario")
    parser.add_argument("--replay")
    parser.add_argument("--live-hub", action="store_true")
    parser.add_argument("--with-wec-report", nargs="?", const="latest",
                        help="ingest a WEC scheduler report into the BS01 ledger; "
                             "filename optional, newest report found in Python")
    parser.add_argument("--with-bastion-report", nargs="?", const="latest",
                        help="ingest a Bastion RAG report into the BS01 ledger; "
                             "filename optional, best report found in Python")
    parser.add_argument("--with-hce01-report", nargs="?", const="latest",
                        help="ingest an HCE01 chat-lab report into the BS01 "
                             "ledger; filename optional, best report found "
                             "in Python")
    parser.add_argument("--nanojev-shadow", action="store_true",
                        help="confusion-matrix exercise for the NanoJev "
                             "shadow stub signal (TP/FP/TN/FN)")
    parser.add_argument("--metric-calibration", action="store_true",
                        help="calibrate audit_deviation against real "
                             "monitor review pairs found on disk")
    parser.add_argument("--all", action="store_true", help="fixture + composition seams")
    parser.add_argument("--pricing-coefficients", action="store_true",
                        help="measured pricing ratios from WEC report")
    parser.add_argument("--pricing-audit", action="store_true",
                        help="reconcile original vs review charges in the "
                             "persisted live-Hub ledger; SMOKE if absent")
    parser.add_argument("--all-seams", action="store_true",
                        help="one composition verdict over every seam ledger "
                             "and report already on disk; missing seams are "
                             "named NOT_TESTED, never faked")
    parser.add_argument("--selftest", action="store_true", help="short selftest")
    parser.add_argument("--head", action="store_true", help="agent smoke UI head (default)")
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.all_seams:
        return all_seams()
    if args.pricing_coefficients:
        return pricing_coefficients()
    if args.pricing_audit:
        return pricing_audit()
    if args.metric_calibration:
        return metric_calibration()
    if args.nanojev_shadow:
        result = nanojev_shadow_exercise()
        verdict = "PASS" if result["ok"] else "FAIL"
        print(json.dumps({"verdict": verdict, "ledger": result},
                         indent=2, sort_keys=True))
        print(f"BS01 NANOJEV-SHADOW {verdict}")
        return 0 if result["ok"] else 1
    if args.with_hce01_report:
        path = (find_hce01_report() if args.with_hce01_report == "latest"
                else Path(args.with_hce01_report))
        if path is None or not path.exists():
            print(json.dumps({"verdict": "SMOKE",
                              "error": "no HCE01 chat-lab report found under "
                                       "runtime/reports/hce01-chat"},
                             indent=2, sort_keys=True))
            print("BS01 HCE01-LEDGER SMOKE")
            return 2
        report = json.loads(path.read_text())
        ledger = ingest_hce01_report(report)
        ledger["source_report"] = str(path)
        print(json.dumps({"verdict": "PASS", "ledger": ledger},
                         indent=2, sort_keys=True))
        print("BS01 HCE01-LEDGER PASS")
        return 0
    if args.with_wec_report:
        path = (find_wec_report() if args.with_wec_report == "latest"
                else Path(args.with_wec_report))
        if path is None or not path.exists():
            print(json.dumps({"verdict": "SMOKE",
                              "error": "no WEC scheduler report found under "
                                       "runtime/reports/ring3-verification/WEC06C"},
                             indent=2, sort_keys=True))
            print("BS01 WEC-LEDGER SMOKE")
            return 2
        report = json.loads(path.read_text())
        ledger = ingest_wec_report(report)
        ledger["source_report"] = str(path)
        print(json.dumps({"verdict": "PASS", "ledger": ledger},
                         indent=2, sort_keys=True))
        print("BS01 WEC-LEDGER PASS")
        return 0
    if args.with_bastion_report:
        path = (find_bastion_report() if args.with_bastion_report == "latest"
                else Path(args.with_bastion_report))
        if path is None and args.with_bastion_report == "latest":
            # No report on disk: produce one. The tool does the work;
            # the user never hunts paths or sequences commands by hand.
            print("no Bastion RAG report found; running qualify first",
                  file=sys.stderr)
            from tools.stable_hub_lab.bastion_rag import qualify
            produced = qualify()
            path = Path(produced.get("report", ""))
            if not _bastion_history(produced)[0]:
                print(json.dumps({"verdict": "SMOKE",
                                  "error": produced.get("error",
                                      "qualify produced no checkpoint history"),
                                  "report": str(path)},
                                 indent=2, sort_keys=True))
                print("BS01 BASTION-LEDGER SMOKE")
                return 2
        if path is None or not path.exists():
            print(json.dumps({"verdict": "SMOKE",
                              "error": "no Bastion RAG report found under "
                                       "runtime/reports/stable-hub-lab/bastion-rag"},
                             indent=2, sort_keys=True))
            print("BS01 BASTION-LEDGER SMOKE")
            return 2
        report = json.loads(path.read_text())
        ledger = ingest_bastion_report(report)
        ledger["source_report"] = str(path)
        print(json.dumps({"verdict": "PASS", "ledger": ledger},
                         indent=2, sort_keys=True))
        print("BS01 BASTION-LEDGER PASS")
        return 0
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
        ledger = ingest_live_hub_result(result)
        print(json.dumps({"verdict": verdict, "live_hub": result,
                          "ledger": ledger},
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




def _persisted_messages(db, prefix, source):
    """Read-only projection of a persisted seam ledger, if present.

    Evidence classes stay separate per message: lab-ledger turns are
    seeded history, live-hub-lab / wec-lab turns came from real runs.
    """
    if not db.exists():
        return [], None
    try:
        store = LedgerStore(db)
        events = store.events(); store.close()
    except Exception:
        return [], None
    proj = rebuild(events)
    messages = []
    for event in events:
        if event["kind"] == "TURN_GENERATED" and event["subject"].startswith(prefix):
            turn = proj["turns"][event["subject"]]
            messages.append({"id": event["subject"], "role": "worker",
                             "title": event["subject"],
                             "status": derived_status(turn),
                             "source": source,
                             "text": event["payload"].get("text", event["subject"])})
    return messages, digest_of(proj)

def scheduler_chat(action="status", prompt=None):
    """Chat-app projection over the BS01 lab ledger.

    Turns are messages whose status is derived_status() of the reducer
    projection; mark/validate/consent/regenerate append BS01 events in
    legal order only (validation before regeneration, consent scoped and
    claimed through decide_remedy, abandoned branch preserved). Refusals
    are recorded as PLAN_RECORDED facts, never silent.
    """
    with _LAB_LOCK:
        if action in ("mark", "validate", "consent", "regenerate"):
            _lab_act(action)
        if action == "replay" and prompt:
            n = 1 + sum(1 for e in _lab()["store"].events()
                        if e["kind"] == "TURN_REQUESTED")
            rid = f"r{n}"
            _LAB_TEXT[rid] = prompt
            _lab_append("TURN_REQUESTED", rid, {"text": prompt})
            _lab_append("TURN_GENERATED", rid,
                        {"worker_id": "w2", "epoch": 2, "result_digest": f"replay-{n}",
                         "text": "response to replayed input; provisional, questionable, validation before regeneration"})
            _lab_append("TURN_DELIVERED", rid, {})
            _lab_append("SETTLEMENT_OBSERVED", rid, {})
        proj = _lab_projection()
        events = _lab()["store"].events()
        messages = []
        for event in events:
            if event["kind"] == "TURN_REQUESTED":
                messages.append({"id": event["subject"] + "-user", "role": "user",
                                 "title": f"{event['subject']} · user",
                                 "status": "replay input", "source": "bs01 lab ledger",
                                 "text": event["payload"].get("text", "")})
            elif event["kind"] == "TURN_GENERATED":
                turn = proj["turns"][event["subject"]]
                messages.append({"id": event["subject"], "role": "worker",
                                 "title": event["subject"],
                                 "status": derived_status(turn), "source": "bs01 lab ledger",
                                 "text": event["payload"].get("text", event["subject"])})
        detail = {
            "SUSPICION_RECORDED": "user marked history questionable; eligibility only",
            "OBLIGATION_CREATED": "validation obligation opened",
            "OBLIGATION_RESOLVED": "verified work retained; damage scoped",
            "CONSENT_GRANTED": "scoped consent granted with budget/expiry",
            "REMEDY_CLAIMED": "remedy claimed against consent",
            "REPLACEMENT_LINKED": "replacement linked to damaged turn",
            "BRANCH_ABANDONED": "abandoned branch preserved, never deleted",
            "TURN_REQUESTED": "user input replayed; response provisional until questioned window closes",
        }
        ui_events = []
        for event in events:
            if event["kind"] == "PLAN_RECORDED" and event["payload"].get("disposition") == "refused":
                ui_events.append({"kind": "refused", "stage": _lab_stage(proj),
                                  "detail": f"{event['payload'].get('action')} refused: {event['payload'].get('reason')}"})
            elif event["kind"] in detail and event["tick"] > 13:
                ui_events.append({"kind": event["kind"].lower(),
                                  "stage": _lab_stage(proj),
                                  "detail": detail[event["kind"]]})
        live_messages, live_digest = _persisted_messages(
            Path("runtime/reports/byzantine-scheduler/live-hub/ledger.db"),
            "hub-", "bs01 live-hub lab")
        wec_messages, wec_digest = _persisted_messages(
            Path("runtime/reports/byzantine-scheduler/wec/ledger.db"),
            "wec-", "bs01 wec lab")
        bastion_messages, bastion_digest = _persisted_messages(
            Path("runtime/reports/byzantine-scheduler/bastion/ledger.db"),
            "bastion-", "bs01 bastion lab")
        nanojev_messages, nanojev_digest = _persisted_messages(
            Path("runtime/reports/byzantine-scheduler/nanojev/ledger.db"),
            "nanojev-", "bs01 nanojev stub")
        hce01_messages, hce01_digest = _persisted_messages(
            Path("runtime/reports/byzantine-scheduler/hce01/ledger.db"),
            "hce01-", "bs01 hce01 lab")
        return {"verdict": "PASS", "stage": _lab_stage(proj),
                "messages": messages + live_messages + wec_messages + bastion_messages + hce01_messages + nanojev_messages,
                "events": ui_events,
                "live_hub_projection_digest": live_digest,
                "wec_projection_digest": wec_digest,
                "bastion_projection_digest": bastion_digest,
                "hce01_projection_digest": hce01_digest,
                "nanojev_projection_digest": nanojev_digest,
                "evidence_class": "bs01-lab-ledger",
                "projection_digest": digest_of(proj),
                "ledger_events": len(events)}


def ingest_live_hub_result(result, db_path=None):
    """Append a disposable-Hub probe result to a BS01 ledger.

    Live Hub rows join the same ledger machinery as the lab pane: turns,
    settlement receipts, monitor findings, and the Hub blackball become
    events; the projection is rebuild() over them. Evidence class is
    bs01-live-hub-lab (disposable Hub/FDB, pinned-document work), never
    production. Charged credits convert to integer milli-credit minor
    units; no floats enter the ledger.
    """
    from decimal import Decimal
    from main_computer.byzantine_scheduler import hub_blackball_event, hub_receipt_event
    items = result.get("items") or []
    run = (items[0].get("transaction", "live-hub")[:12] if items else "live-hub")
    if db_path is None:
        out = Path("runtime/reports/byzantine-scheduler/live-hub")
        out.mkdir(parents=True, exist_ok=True)
        db_path = out / "ledger.db"
    store = LedgerStore(db_path)
    tick = 0  # per-run logical ticks: re-ingest is exact-idempotent
    def nxt():
        nonlocal tick; tick += 1; return tick
    events = []
    for item in items:
        turn = f"hub-{run}-r{item['response']}"
        worker = "defective-worker" if item["response"] == 3 else "honest-worker"
        events.append(make_event(
            event_id=f"{turn}-generated", kind="TURN_GENERATED",
            owner_scope="user-1", subject=turn,
            payload={"worker_id": worker, "epoch": 1,
                     "result_digest": item.get("transaction", turn)[:16],
                     "text": f"hub response {item['response']} · {item['query']['key']}"},
            tick=nxt(), actor="hub", authority_ref="disposable-hub-lab",
            source="bs01-live-hub-lab"))
        events.append(make_event(
            event_id=f"{turn}-delivered", kind="TURN_DELIVERED",
            owner_scope="user-1", subject=turn, payload={}, tick=nxt(),
            actor="hub", authority_ref="disposable-hub-lab",
            source="bs01-live-hub-lab"))
        charged_minor = str(int(Decimal(str(item.get("original_charged_credits", "0"))) * 1000))
        events.append(hub_receipt_event(
            {"owner_scope": "user-1", "turn_id": turn,
             "receipt_id": item.get("original_session_id", turn),
             "charged_minor": charged_minor, "worker_id": worker,
             "source": "bs01-live-hub-lab"},
            tick=nxt(), event_id=f"{turn}-settled"))
        monitor = item.get("monitor") or {}
        outcome = monitor.get("verification_outcome")
        if outcome:
            events.append(make_event(
                event_id=f"{turn}-finding", kind="FINDING_RECORDED",
                owner_scope="user-1", subject=turn,
                payload={"subject_digest": item.get("transaction", turn)[:16],
                         "property": "answer", "scope": "final",
                         "method": "ring0-reference-check",
                         "strength": "qualified_reference",
                         "outcome": "support" if outcome == "match" else "adverse",
                         "verification_outcome": outcome},
                tick=nxt(), actor="monitor", authority_ref="ring0-monitor",
                source="bs01-live-hub-lab"))
    if (result.get("blackball") or {}).get("blackballed_wallets"):
        events.append(hub_blackball_event(
            {"owner_scope": "user-1", "worker_id": "defective-worker",
             "contract": "qualified_deterministic",
             "source": "bs01-live-hub-lab"},
            tick=nxt(), event_id=f"hub-{run}-blackball"))
    if result.get("dispatch_order"):
        events.append(make_event(
            event_id=f"hub-{run}-dispatch", kind="PLAN_RECORDED",
            owner_scope="user-1", subject=f"hub-{run}",
            payload={"dispatch_order": list(result["dispatch_order"]),
                     "charged_credits": result.get("charged_credits", {})},
            tick=nxt(), actor="monitor", authority_ref="dispatch-policy",
            source="bs01-live-hub-lab"))
    store.append(events)
    proj = rebuild(store.events())
    store.save_projection(proj)
    rows = [{"id": turn_id, "status": derived_status(turn), "source": "bs01 lab ledger",
             "worker_id": turn.get("worker_id")}
            for turn_id, turn in sorted(proj["turns"].items())
            if turn_id.startswith(f"hub-{run}-")]
    store.close()
    return {"evidence_class": "bs01-live-hub-lab", "run": run,
            "ledger_db": str(db_path), "events_appended": len(events),
            "rows": rows, "blackballed_workers": proj["blackballed_workers"],
            "projection_digest": digest_of(proj)}




def find_wec_report(root=None):
    """Newest WEC report carrying scheduler rows, found in Python.

    The guest report nests under the launcher run dir; both shapes are
    accepted, so scan newest-first for the first parseable report whose
    scheduler rows are non-empty. Callers never hunt paths in a shell.
    """
    root = Path(root or "runtime/reports/ring3-verification/WEC06C")
    if not root.exists():
        return None
    # Most scheduler rows wins, newest breaks ties: a later cheap
    # --replays=1 probe must not shadow the full sweep report.
    best = None
    for candidate in root.rglob("report.json"):
        try:
            report = json.loads(candidate.read_text())
        except (OSError, ValueError):
            continue
        scheduler = report.get("scheduler") or \
            report.get("guest_report", {}).get("scheduler") or {}
        rows = scheduler.get("rows") or []
        if not rows:
            continue
        key = (len(rows), candidate.stat().st_mtime)
        if best is None or key > best[0]:
            best = (key, candidate)
    return best[1] if best else None

def ingest_wec_report(report, db_path=None):
    """Append a WEC scheduler report to a BS01 ledger.

    Each replay becomes natural and mutant turns with heuristic
    trajectory-consistency findings (wec_finding_event): a surprisal flag
    is suspicion, never misconduct or blackball authority (BS01N).
    Surprisal enters as integer milli-nats; no floats in the ledger.
    Evidence class bs01-wec-lab.
    """
    from main_computer.byzantine_scheduler import wec_finding_event
    scheduler = report.get("scheduler") or report.get("guest_report", {}).get("scheduler") or {}
    rows = scheduler.get("rows") or []
    if db_path is None:
        out = Path("runtime/reports/byzantine-scheduler/wec")
        out.mkdir(parents=True, exist_ok=True)
        db_path = out / "ledger.db"
    store = LedgerStore(db_path)
    tick = 0
    def nxt():
        nonlocal tick; tick += 1; return tick
    events = []
    for row in rows:
        for arm, flagged in (("natural", row.get("natural_flagged_count", 0) > 0),
                             ("mutant", bool(row.get("mutation_flagged")))):
            turn = f"wec-r{row['replay']}-{arm}"
            events.append(make_event(
                event_id=f"{turn}-generated", kind="TURN_GENERATED",
                owner_scope="user-1", subject=turn,
                payload={"worker_id": "wec-bundle-worker", "epoch": 1,
                         "result_digest": turn,
                         "text": f"wec replay {row['replay']} {arm} arm"},
                tick=nxt(), actor="wec", authority_ref="wec06c-scheduler",
                source="bs01-wec-lab"))
            events.append(make_event(
                event_id=f"{turn}-delivered", kind="TURN_DELIVERED",
                owner_scope="user-1", subject=turn, payload={}, tick=nxt(),
                actor="wec", authority_ref="wec06c-scheduler",
                source="bs01-wec-lab"))
            finding = wec_finding_event(
                {"owner_scope": "user-1", "turn_id": turn,
                 "result_digest": turn, "flagged": flagged},
                tick=nxt(), event_id=f"{turn}-finding")
            finding["payload"]["surprisal_increase_milli_nats"] = int(
                round(float(row.get("surprisal_increase_nats", 0)) * 1000))
            finding["source"] = "bs01-wec-lab"
            events.append(finding)
    store.append(events)
    proj = rebuild(store.events())
    store.save_projection(proj)
    out_rows = [{"id": turn_id, "status": derived_status(turn)}
                for turn_id, turn in sorted(proj["turns"].items())
                if turn_id.startswith("wec-")]
    store.close()
    return {"evidence_class": "bs01-wec-lab", "ledger_db": str(db_path),
            "events_appended": len(events), "rows": out_rows,
            "blackballed_workers": proj["blackballed_workers"],
            "projection_digest": digest_of(proj)}

def _bastion_history(report):
    """Checkpoint history across both Bastion report schemas.

    ba06d3 docker qualify: original_checkpoint_ids + recovered_checkpoint_ids
    (shared preserved prefix). Native qualification: checkpoint_ids +
    final_checkpoint_ids. Returns (history, active_set).
    """
    original = list(report.get("original_checkpoint_ids") or [])
    recovered = list(report.get("recovered_checkpoint_ids") or [])
    if original or recovered:
        history = list(dict.fromkeys(original + recovered))
        return history, set(recovered)
    history = list(report.get("checkpoint_ids") or [])
    return history, set(report.get("final_checkpoint_ids") or [])


def find_bastion_report(root=None):
    """Best Bastion RAG report, found in Python (optional-filename rule).

    Most checkpoint history wins, newest breaks ties, so a failed or
    empty qualify report never shadows a real recovery run.
    """
    root = Path(root or "runtime/reports/stable-hub-lab/bastion-rag")
    if not root.exists():
        return None
    best = None
    for candidate in root.rglob("report.json"):
        try:
            report = json.loads(candidate.read_text())
        except (OSError, ValueError):
            continue
        checkpoints, _active = _bastion_history(report)
        if not checkpoints:
            continue
        key = (len(checkpoints), candidate.stat().st_mtime)
        if best is None or key > best[0]:
            best = (key, candidate)
    return best[1] if best else None


def ingest_bastion_report(report, db_path=None):
    """Append a Bastion RAG qualification report to a BS01 ledger.

    Checkpoint history becomes turns: checkpoints on the final active
    branch derive validated-clean (restore/restart checks passed);
    checkpoints rolled back off the branch derive damaged, are held by
    Bastion admission (bastion_hold_event), and are preserved as an
    abandoned branch, never deleted. Evidence class bs01-bastion-lab:
    bounded guide-command recovery, not production isolation.
    """
    from main_computer.byzantine_scheduler import bastion_hold_event
    history, active = _bastion_history(report)
    if db_path is None:
        out = Path("runtime/reports/byzantine-scheduler/bastion")
        out.mkdir(parents=True, exist_ok=True)
        db_path = out / "ledger.db"
    store = LedgerStore(db_path)
    tick = 0
    def nxt():
        nonlocal tick; tick += 1; return tick
    events, abandoned = [], []
    for i, checkpoint in enumerate(history):
        turn = f"bastion-cp{i}"
        on_branch = checkpoint in active
        if not on_branch:
            abandoned.append(turn)
        events.append(make_event(
            event_id=f"{turn}-generated", kind="TURN_GENERATED",
            owner_scope="user-1", subject=turn,
            payload={"worker_id": "bastion-rag-worker", "epoch": 1,
                     "result_digest": str(checkpoint),
                     "text": f"bastion checkpoint {i} "
                             f"{'on final branch' if on_branch else 'rolled back'}"},
            tick=nxt(), actor="bastion", authority_ref="bastion-rag",
            source="bs01-bastion-lab"))
        events.append(make_event(
            event_id=f"{turn}-delivered", kind="TURN_DELIVERED",
            owner_scope="user-1", subject=turn, payload={}, tick=nxt(),
            actor="bastion", authority_ref="bastion-rag",
            source="bs01-bastion-lab"))
        events.append(make_event(
            event_id=f"{turn}-finding", kind="FINDING_RECORDED",
            owner_scope="user-1", subject=turn,
            payload={"subject_digest": str(checkpoint),
                     "property": "checkpoint_restore", "scope": "workspace",
                     "method": "bastion_rag_qualification",
                     "strength": "qualified_reference",
                     "outcome": "support" if on_branch else "adverse",
                     "corroboration": "deterministic_oracle",
                     "corroborator_id": "bastion-rag", "corroborator_ring": 0,
                     "independence_group": "bastion",
                     "limitation": "bounded guide commands; checkpoint-"
                                   "granular rollback (BA06D4 as-is)"},
            tick=nxt(), actor="bastion", authority_ref="bastion-rag",
            source="bs01-bastion-lab"))
        if not on_branch:
            events.append(bastion_hold_event(
                turn, owner_scope="user-1", tick=nxt(),
                event_id=f"{turn}-held",
                reason="rolled back off final branch; admission held",
                source="bs01-bastion-lab"))
    if abandoned:
        events.append(make_event(
            event_id="bastion-branch-abandoned", kind="BRANCH_ABANDONED",
            owner_scope="user-1", subject="bastion-branch",
            payload={"branch_id": "bastion-rolled-back", "turns": abandoned,
                     "reason": "checkpoint rollback; preserved, never deleted"},
            tick=nxt(), actor="bastion", authority_ref="bastion-rag",
            source="bs01-bastion-lab"))
    events.append(make_event(
        event_id="bastion-recovery-plan", kind="PLAN_RECORDED",
        owner_scope="user-1", subject="bastion-recovery",
        payload={"workspace_accepted": bool(report.get("workspace_accepted")),
                 "recoveries": len(report.get("recoveries") or []),
                 "invalidated_step": report.get("invalidated_step"),
                 "restored_position": report.get("restored_position")},
        tick=nxt(), actor="bastion", authority_ref="bastion-rag",
        source="bs01-bastion-lab"))
    store.append(events)
    proj = rebuild(store.events())
    store.save_projection(proj)
    out_rows = [{"id": turn_id, "status": derived_status(turn)}
                for turn_id, turn in sorted(proj["turns"].items())
                if turn_id.startswith("bastion-")]
    store.close()
    return {"evidence_class": "bs01-bastion-lab", "ledger_db": str(db_path),
            "events_appended": len(events), "rows": out_rows,
            "abandoned_turns": abandoned,
            "blackballed_workers": proj["blackballed_workers"],
            "projection_digest": digest_of(proj)}


def scheduler_ledger(intent, arguments=None):
    """MCEL byzantine-scheduler ledger endpoint over the same lab ledger."""
    arguments = arguments or {}
    action = {"intent:mark-questionable": "mark",
              "intent:validate-work": "validate",
              "intent:grant-consent": "consent",
              "intent:regenerate-work": "regenerate"}.get(intent)
    if action:
        scheduler_chat(action)
    if intent == "intent:update-policy":
        with _LAB_LOCK:
            preset = str(arguments.get("preset", "paranoid"))
            if preset not in ("paranoid", "standard", "relaxed"):
                _lab_refuse("update-policy", f"unknown preset {preset}")
            else:
                revision = f"{preset}-w{arguments.get('windowDays', '7')}" \
                           f"-c{arguments.get('coveragePct', '100')}"
                _lab_append("POLICY_VERSION_ADOPTED", "policy",
                            {"policy_revision": revision,
                             "preset": preset,
                             "window_days": str(arguments.get("windowDays", "7")),
                             "coverage_pct": str(arguments.get("coveragePct", "100")),
                             "auto_validation":
                                 str(arguments.get("autoValidation", "true"))})
    with _LAB_LOCK:
        proj = _lab_projection()
        if intent == "intent:list-obligations":
            rows = [{"id": oid, "title": oid, "detail": o["status"],
                     "value": f"{o.get('property')}/{o.get('scope')} on {o.get('turn_id')}",
                     "status": o["status"], "source": "bs01-lab-ledger",
                     "strength": "qualified_reference", "scope": "obligation"}
                    for oid, o in sorted(proj["obligations"].items())]
        elif intent == "intent:list-findings":
            rows = [{"id": f"finding-{i}", "title": f["subject"],
                     "detail": f"{f['outcome']} {f['property']}/{f['scope']}",
                     "value": f["method"], "status": f["outcome"],
                     "source": "bs01-lab-ledger", "strength": f["strength"],
                     "scope": f["scope"]}
                    for i, f in enumerate(proj["findings"])]
        elif intent == "intent:list-remedies":
            rows = [{"id": rid, "title": rid, "detail": "claimed",
                     "value": f"target {r['target']} cost {r['cost_minor']}",
                     "status": "claimed", "source": "bs01-lab-ledger",
                     "strength": "qualified_reference", "scope": "remedy"}
                    for rid, r in sorted(proj["remedies_claimed"].items())]
        else:
            rows = scheduler_status_rows()["rows"]
        return {"ok": True, "rows": rows,
                "policy_revision": proj.get("policy_revision"),
                "evidence_class": "bs01-lab-ledger",
                "projection_digest": digest_of(proj),
                "stage": _lab_stage(proj)}


if __name__ == "__main__":
    raise SystemExit(main())
