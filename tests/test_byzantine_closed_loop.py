"""Closed-loop monitor smoke: mark->validate->consent->regenerate.

The Hub boundary is faked with the exact Economy interface
(retrieve/review/originals/bans/cross_hub_exclusion/
rejected_banned_routes); everything else is real: BS01 ledger store,
reducer projection, decide_remedy, refusal recording, branch
preservation. The disposable-Hub run itself is
`python -u -m tools.byzantine_scheduler_smoke --closed-loop`.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from main_computer import stable_hub_lab_rag_contract as contract
from main_computer.byzantine_ledger import LedgerStore, digest_of
from main_computer.byzantine_scheduler import derived_status, rebuild
from tools.byzantine_scheduler_smoke import (
    all_seams, closed_loop_drive, scheduler_chat)

ROOT = Path(__file__).resolve().parents[1]


class FakeEconomy:
    """Disposable-Hub economy interface, deterministic pinned documents."""

    def __init__(self):
        self.originals = {}
        self.bans = 0
        self.cross_hub_exclusion = False
        self.rejected_banned_routes = 0
        self.reviews = []

    def retrieve(self, query, tx, attempt):
        q = contract.query(query)
        assert tx == hashlib.sha256(contract.encode(
            {"query": q, "attempt": attempt})).hexdigest()
        wrong = attempt == 1 and q["step"] == 6
        value = "inland" if wrong else contract.DOCUMENTS[q["key"]]
        receipt = {"query": q, "transaction": tx, "value": value,
                   "document_sha256": "x" * 64}
        self.originals[tx] = {
            "receipt": receipt, "session": f"sess-{tx[:8]}",
            "proof": {"charged_credits": "0.25"}}
        return receipt

    def review(self, receipt):
        self.reviews.append(receipt["transaction"])
        reference = contract.DOCUMENTS[receipt["query"]["key"]]
        match = receipt["value"] == reference
        if not match:
            self.bans = 1
            self.cross_hub_exclusion = True
            self.rejected_banned_routes = 2
        return {"reference": {
                    "value": reference,
                    "hub": {"verification_outcome":
                            "match" if match else "blackballed",
                            "charged_credits": "10",
                            "verification_session_id": "rev-1"}},
                "retrospective": []}


def _drive(tmp_path):
    store = LedgerStore(tmp_path / "ledger.db")
    economy = FakeEconomy()
    result = closed_loop_drive(economy, store)
    return economy, store, result


def test_closed_loop_legal_order_refusals_branch_blackball_digest(tmp_path):
    economy, store, result = _drive(tmp_path)
    try:
        assert result["ok"], result["checks"]
        assert all(result["checks"].values())
        events = store.events()
        kinds = [e["kind"] for e in events]
        # Legal order: refusals recorded before mark; mark before
        # finding; consent before remedy claim; replacement after claim.
        assert kinds.index("PLAN_RECORDED") < kinds.index("SUSPICION_RECORDED")
        assert kinds.index("SUSPICION_RECORDED") < kinds.index("FINDING_RECORDED")
        assert kinds.index("FINDING_RECORDED") < kinds.index("CONSENT_GRANTED")
        assert kinds.index("CONSENT_GRANTED") < kinds.index("REMEDY_CLAIMED")
        assert kinds.index("REMEDY_CLAIMED") < kinds.index("REPLACEMENT_LINKED")
        refusals = [e for e in events if e["kind"] == "PLAN_RECORDED"
                    and e["payload"]["disposition"] == "refused"]
        assert [e["payload"]["action"] for e in refusals] == [
            "consent", "regenerate"]
        proj = rebuild(events)
        assert derived_status(proj["turns"]["cl-defective"]) == "damaged"
        assert derived_status(proj["turns"]["cl-honest"]) == "validated-clean"
        assert proj["blackballed_workers"] == ["defective-worker"]
        assert proj["branches"]["cl-branch"]["preserved"] is True
        assert proj["turns"]["cl-regenerated"]["replacement_of"] == "cl-defective"
        assert proj["consents"]["consent-cl"]["uses_left"] == 0
        assert proj["obligations"]["validate-cl-defective"]["status"] == "resolved"
        # No silent state change: rebuilt projection digest equals saved.
        assert digest_of(rebuild(events)) == result["projection_digest"]
        assert digest_of(store.load_projection()) == result["projection_digest"]
        # Review work actually dispatched for both turns.
        assert len(economy.reviews) == 2
    finally:
        store.close()


def test_closed_loop_pane_rows_and_all_seams(tmp_path, monkeypatch, capsys):
    ledger_dir = (tmp_path / "runtime" / "reports"
                  / "byzantine-scheduler" / "closed-loop")
    ledger_dir.mkdir(parents=True)
    store = LedgerStore(ledger_dir / "ledger.db")
    result = closed_loop_drive(FakeEconomy(), store)
    store.close()
    assert result["ok"]
    monkeypatch.chdir(tmp_path)
    chat = scheduler_chat("status")
    cl_rows = [m for m in chat["messages"]
               if m["source"] == "bs01 closed-loop hub"]
    assert {m["id"]: m["status"] for m in cl_rows} == {
        "cl-defective": "damaged",
        "cl-honest": "validated-clean",
        "cl-regenerated": "settled-provisional"}
    assert chat["closed_loop_projection_digest"] == result["projection_digest"]
    # all-seams: closed-loop present and PASS; other live seams absent
    # here, so the honest verdict is SMOKE with named NOT_TESTED.
    code = all_seams()
    out = capsys.readouterr().out
    payload = json.loads(out[:out.rindex("BS01 ALL-SEAMS")])
    assert payload["seams"]["closed-loop"]["result"] == "PASS"
    assert payload["seams"]["closed-loop"]["statuses"]["damaged"] == 1
    assert code == 2 and "live-hub" in payload["not_tested"]


def test_closed_loop_cli_wired():
    help_out = subprocess.run(
        [sys.executable, "-m", "tools.byzantine_scheduler_smoke", "--help"],
        cwd=ROOT, capture_output=True, text=True)
    assert "--closed-loop" in help_out.stdout


def test_work_summary_keeps_input_identity_by_hash_not_body():
    """Regression: fewer-bytes work summary dropped work.input, breaking
    rag_live Economy verification with KeyError 'input' on the real
    disposable-Hub closed loop. Identity must survive as a hash, and
    verification_of linkage as metadata, without storing prompt bodies."""
    from main_computer.stable_hub_worker_sessions import _work_summary
    from tools.stable_hub_lab.rag_live import input_digest

    query = {'step': 6, 'key': 'classification', 'revision': 'r1'}
    work = {'ring': 'ring-3', 'model': 'm', 'operation': 'op',
            'capabilities': ['op', 'cap'], 'input': query,
            'verification_of': 'sess-original'}
    summary = _work_summary(work)
    assert 'input' not in summary
    assert summary['input_sha256'] == input_digest(query)
    assert summary['verification_of'] == 'sess-original'
    assert summary['work_sha256'] and summary['work_bytes'] > 0


def test_crash_frob_kill_midwrite_restart_reconciles():
    from tools.byzantine_scheduler_smoke import crash_frob
    result = crash_frob(iterations=6, seed=7)
    assert result['verdict'] == 'PASS', result['failures']
    assert result['kills'] == 6
