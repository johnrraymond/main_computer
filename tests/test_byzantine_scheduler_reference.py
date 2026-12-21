"""Reference functional tests: scheduler smoke defaults, selftest, UI pane."""
from tools.byzantine_scheduler_smoke import scheduler_status_rows, selftest


def test_selftest_passes():
    assert selftest() == 0


def test_status_rows_shape():
    data = scheduler_status_rows()
    assert data["verdict"] == "PASS"
    assert data["rows"]
    for row in data["rows"]:
        assert {"id", "title", "detail", "value", "status", "source"} <= set(row)


def test_agent_smoke_has_scheduler_pane():
    from tools.byzantine_agent_smoke import generate
    html = generate('test-token')[0].decode('utf-8', 'ignore')
    assert "ba-scheduler-nav" in html
    assert "Byzantine Scheduler" in html


def test_canon_modes_are_workspace_subchoices_not_nav_destinations():
    from tools.byzantine_agent_smoke import generate
    html = generate('test-token', default_scheduler=True)[0].decode('utf-8', 'ignore')
    nav = html.split('<nav id="ba-lab-nav"', 1)[1].split('</nav>', 1)[0]
    assert 'id="ba-canon-open"' in nav
    assert 'id="ba-canon-mode-subtitle"' in nav
    assert 'data-canon-mode' not in nav
    assert 'id="ba-canon-mode-choice"' in html
    for mode in ('deterministic', 'api-key', 'ollama'):
        assert f'type="radio" name="ba-canon-mode" value="{mode}"' in html


def test_scheduler_chat_is_bs01_lab_ledger_projection():
    from tools.byzantine_scheduler_smoke import scheduler_chat, scheduler_ledger
    refused = scheduler_chat("regenerate")
    assert refused["evidence_class"] == "bs01-lab-ledger"
    assert any(e["kind"] == "refused" for e in refused["events"])
    for action, stage in [("mark", "marked-questionable"),
                          ("validate", "validated"),
                          ("consent", "consented"),
                          ("regenerate", "regenerated")]:
        data = scheduler_chat(action)
        assert data["stage"] == stage, (action, data["stage"])
    statuses = {m["id"]: m["status"] for m in data["messages"]}
    assert statuses["t1"] == "validated-clean"
    assert statuses["t2"] == "damaged"  # abandoned branch preserved
    assert statuses["t2r"] == "settled-provisional"
    remedies = scheduler_ledger("intent:list-remedies")
    assert remedies["rows"] and remedies["rows"][0]["id"] == "remedy-lab"
    obligations = scheduler_ledger("intent:list-obligations")
    assert obligations["rows"][0]["status"] == "resolved"


def test_live_hub_result_joins_bs01_ledger(tmp_path):
    from tools.byzantine_scheduler_smoke import ingest_live_hub_result
    items = []
    for response in range(1, 6):
        items.append({
            "response": response, "query": {"step": response, "key": "title"},
            "transaction": f"tx{response}" + "0" * 60,
            "original_session_id": f"s{response}",
            "original_charged_credits": "0.25",
            "monitor": {"verification_outcome":
                        "blackballed" if response == 3 else "match"}})
    result = {"items": items, "dispatch_order": [1, 2, 3, 5, 4],
              "blackball": {"blackballed_wallets": 1},
              "charged_credits": {"original_total": "1.25", "review_total": "50"}}
    ledger = ingest_live_hub_result(result, tmp_path / "ledger.db")
    assert ledger["evidence_class"] == "bs01-live-hub-lab"
    statuses = {r["id"].rsplit("-r", 1)[1]: r["status"] for r in ledger["rows"]}
    assert statuses["3"] == "damaged"
    assert statuses["1"] == "validated-clean"
    assert ledger["blackballed_workers"] == ["defective-worker"]
    # Idempotent re-ingest: same events, same digest.
    again = ingest_live_hub_result(result, tmp_path / "ledger.db")
    assert again["projection_digest"] == ledger["projection_digest"]


def test_module_guard_after_all_definitions():
    # Regression: --live-hub crashed NameError because ingest was defined
    # after the __main__ guard; import-based tests cannot see that.
    from pathlib import Path
    text = Path("tools/byzantine_scheduler_smoke.py").read_text()
    assert text.index("def ingest_live_hub_result") < text.index('if __name__')
    assert text.index("def scheduler_chat") < text.index('if __name__')


def test_pane_includes_live_hub_ledger_rows(tmp_path, monkeypatch):
    from tools.byzantine_scheduler_smoke import ingest_live_hub_result, scheduler_chat
    monkeypatch.chdir(tmp_path)
    items = [{"response": r, "query": {"step": r, "key": "title"},
              "transaction": f"ab{r}" + "0" * 60,
              "original_session_id": f"s{r}",
              "original_charged_credits": "0.25",
              "monitor": {"verification_outcome":
                          "blackballed" if r == 3 else "match"}}
             for r in range(1, 6)]
    db = tmp_path / "runtime/reports/byzantine-scheduler/live-hub/ledger.db"
    db.parent.mkdir(parents=True)
    ingest_live_hub_result({"items": items, "dispatch_order": [1, 2, 3, 5, 4],
                            "blackball": {"blackballed_wallets": 1}}, db)
    data = scheduler_chat("status")
    live = [m for m in data["messages"] if m["source"] == "bs01 live-hub lab"]
    assert len(live) == 5
    assert [m["status"] for m in live].count("damaged") == 1
    assert data["live_hub_projection_digest"]


def test_wec_report_joins_bs01_ledger_as_heuristic(tmp_path, monkeypatch):
    from tools.byzantine_scheduler_smoke import ingest_wec_report, scheduler_chat
    monkeypatch.chdir(tmp_path)
    report = {"scheduler": {"rows": [
        {"replay": 0, "natural_flagged_count": 0, "mutation_flagged": True,
         "surprisal_increase_nats": 15.25},
        {"replay": 1, "natural_flagged_count": 0, "mutation_flagged": True,
         "surprisal_increase_nats": 14.5}]}}
    db = tmp_path / "runtime/reports/byzantine-scheduler/wec/ledger.db"
    db.parent.mkdir(parents=True)
    ledger = ingest_wec_report(report, db)
    assert ledger["evidence_class"] == "bs01-wec-lab"
    statuses = {r["id"]: r["status"] for r in ledger["rows"]}
    assert statuses["wec-r0-mutant"] == "damaged"
    assert statuses["wec-r0-natural"] == "validated-clean"
    # Heuristic suspicion never blackballs (BS01N).
    assert ledger["blackballed_workers"] == []
    again = ingest_wec_report(report, db)
    assert again["projection_digest"] == ledger["projection_digest"]
    data = scheduler_chat("status")
    wec = [m for m in data["messages"] if m["source"] == "bs01 wec lab"]
    assert len(wec) == 4


def test_find_wec_report_newest_with_scheduler_rows(tmp_path):
    import json, os, time
    from tools.byzantine_scheduler_smoke import find_wec_report
    root = tmp_path / "WEC06C"
    older = root / "run-a" / "report.json"
    newer_empty = root / "run-b" / "report.json"
    newest = root / "run-c" / "run-d" / "report.json"
    for path, payload in [(older, {"scheduler": {"rows": [{"replay": 0}]}}),
                          (newer_empty, {"status": "RUNNING"}),
                          (newest, {"guest_report": {"scheduler":
                                    {"rows": [{"replay": 1}]}}})]:
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(payload))
    now = time.time()
    os.utime(older, (now - 300, now - 300))
    os.utime(newer_empty, (now - 200, now - 200))
    os.utime(newest, (now - 100, now - 100))
    assert find_wec_report(root) == newest
    # A newer cheap probe with fewer rows must not shadow the sweep.
    sweep = root / "run-sweep" / "report.json"
    sweep.parent.mkdir(parents=True)
    sweep.write_text(json.dumps({"scheduler": {"rows": [{"replay": i} for i in range(6)]}}))
    os.utime(sweep, (now - 400, now - 400))
    assert find_wec_report(root) == sweep
    assert find_wec_report(tmp_path / "missing") is None


def test_bastion_report_joins_bs01_ledger(tmp_path, monkeypatch):
    from tools.byzantine_scheduler_smoke import (
        find_bastion_report, ingest_bastion_report, scheduler_chat)
    report = {"checkpoint_ids": ["cp0", "cp1", "cp2", "cp3"],
              "final_checkpoint_ids": ["cp0", "cp1", "cp3"],
              "workspace_accepted": True,
              "recoveries": [{"position": 1}], "invalidated_step": 3,
              "restored_position": 1}
    db = tmp_path / "bastion" / "ledger.db"; db.parent.mkdir(parents=True)
    ledger = ingest_bastion_report(report, db_path=db)
    statuses = {r["id"]: r["status"] for r in ledger["rows"]}
    assert statuses["bastion-cp0"] == "validated-clean"
    assert statuses["bastion-cp2"] == "quarantined"  # adverse + admission hold
    assert ledger["abandoned_turns"] == ["bastion-cp2"]
    assert ledger["blackballed_workers"] == []
    again = ingest_bastion_report(report, db_path=db)
    assert again["projection_digest"] == ledger["projection_digest"]
    assert find_bastion_report(tmp_path / "missing") is None


def test_bastion_docker_report_schema(tmp_path):
    from tools.byzantine_scheduler_smoke import ingest_bastion_report
    # ba06d3 shape from the real qualify run: 10 original, 16 recovered,
    # preserved prefix 6, rolled-back suffix 4.
    original = [f"rag-{i}" for i in range(10)]
    recovered = original[:6] + [f"rag-r{i}" for i in range(10)]
    report = {"schema": "ba06d3.rag-monitor.v1", "ok": True,
              "original_checkpoint_ids": original,
              "recovered_checkpoint_ids": recovered,
              "preserved_prefix": 5, "invalidated_step": 6,
              "restored_position": 5}
    db = tmp_path / "b.db"
    ledger = ingest_bastion_report(report, db_path=db)
    assert len(ledger["rows"]) == 20
    assert ledger["abandoned_turns"] == [f"bastion-cp{i}" for i in range(6, 10)]
    statuses = {r["id"]: r["status"] for r in ledger["rows"]}
    assert statuses["bastion-cp5"] == "validated-clean"
    assert statuses["bastion-cp6"] == "quarantined"


def test_head_mount_oracle_negative_control():
    from tools.mcel_byzantine_scheduler_layout_oracle import (
        HEAD_MOUNT, check_head_mount)
    good = dict(HEAD_MOUNT, min_conversation_rows=20,
                embedded_app_src_suffix="/scheduler-app")
    assert check_head_mount(good) == []
    bad = dict(good, pressed_destinations=["ba-scheduler-open", "ba-canon-open"],
               scheduler_visible=False, open_rows=3)
    failures = check_head_mount(bad)
    assert len(failures) == 3


def test_all_seams_names_missing_evidence(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    from tools.byzantine_scheduler_smoke import all_seams
    assert all_seams() == 2  # SMOKE: live seams NOT_TESTED, not faked
    out = capsys.readouterr().out
    assert '"live-hub"' in out and "NOT_TESTED" in out
    assert "BS01 ALL-SEAMS SMOKE" in out


def test_pricing_audit_reconciles_and_smokes(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    from tools.byzantine_scheduler_smoke import pricing_audit
    assert pricing_audit() == 2
    capsys.readouterr()


def test_hce01_report_joins_bs01_ledger(tmp_path):
    from tools.byzantine_scheduler_smoke import ingest_hce01_report
    report = {"schema": "hce01-chat-lab-v1", "run_id": "abc123def456789",
              "stage": "A", "ok": True, "stages": {"A": "PASS"},
              "qualification": "offline contract fixture only",
              "production_chat_enabled": False,
              "events": [
                  {"sequence": 1, "check": "CHAT-01 legacy", "status": "PASS",
                   "evidence": "offline-contract-fixture"},
                  {"sequence": 2, "check": "CHAT-02 broken", "status": "FAIL",
                   "evidence": "offline-contract-fixture"}]}
    ledger = ingest_hce01_report(report, tmp_path / "ledger.db")
    statuses = {r["id"].rsplit("-c", 1)[1]: r["status"] for r in ledger["rows"]}
    assert statuses == {"1": "validated-clean", "2": "damaged"}
    assert ledger["blackballed_workers"] == []
    again = ingest_hce01_report(report, tmp_path / "ledger.db")
    assert again["projection_digest"] == ledger["projection_digest"]


def test_nanojev_shadow_confusion_matrix(tmp_path):
    from tools.byzantine_scheduler_smoke import nanojev_shadow_exercise
    result = nanojev_shadow_exercise(tmp_path / "ledger.db")
    assert result["ok"]
    assert result["confusion"] == {"tp": "damaged", "fp": "validated-clean",
                                   "tn": "validated-clean", "fn": "damaged"}
    assert result["blackballed_workers"] == []
    again = nanojev_shadow_exercise(tmp_path / "ledger.db")
    assert again["projection_digest"] == result["projection_digest"]


def test_scheduler_ledger_policy_and_regenerate_intents():
    from tools.byzantine_scheduler_smoke import scheduler_ledger
    out = scheduler_ledger("intent:update-policy",
                           {"preset": "standard", "windowDays": "3",
                            "coveragePct": "50", "autoValidation": "false"})
    assert out["policy_revision"] == "standard-w3-c50"
    bad = scheduler_ledger("intent:update-policy", {"preset": "yolo"})
    assert bad["policy_revision"] == "standard-w3-c50"  # refused, unchanged
    regen = scheduler_ledger("intent:regenerate-work", {})
    assert regen["ok"] and regen["rows"]


def test_metric_calibration_smokes_without_pairs(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    from tools.byzantine_scheduler_smoke import metric_calibration
    assert metric_calibration() == 2
    assert "METRIC-CALIBRATION SMOKE" in capsys.readouterr().out


def test_dispatch_simulate_priority_and_routine_reserve():
    from main_computer.byzantine_scheduler.dispatch import simulate
    items = [{"id": f"r{i}", "cls": "routine", "owner": "a",
              "arrival": 0.0, "service": 10.0} for i in range(4)]
    items.append({"id": "hot", "cls": "reported_response", "owner": "b",
                  "arrival": 1.0, "service": 10.0})
    rows = simulate(items, workers=1)
    assert [r["id"] for r in rows] == ["r0", "hot", "r1", "r2", "r3"]
    assert rows[1]["wait"] == 9.0  # reported jumps queued routine
    fifo = simulate([{**i, "cls": "routine", "owner": "a"} for i in items], workers=1)
    assert [r["id"] for r in fifo] == ["r0", "r1", "r2", "r3", "hot"]



def test_pricing_coefficients_measured_ratios(tmp_path, capsys):
    import json as _json
    from tools.byzantine_scheduler_smoke import pricing_coefficients
    report = {"scheduler": {"rows": [
        {"generation_seconds": 150.0, "natural_check_seconds": 30.0},
        {"generation_seconds": 170.0, "natural_check_seconds": 34.0}]}}
    path = tmp_path / "report.json"
    path.write_text(_json.dumps(report))
    assert pricing_coefficients(path) == 0
    out = capsys.readouterr().out
    assert '"check_over_generation": 0.2' in out
    assert "PRICING-COEFFICIENTS PASS" in out

def test_worker_calibration_fake_fit():
    from tools.worker_calibration_smoke import calibrate, fake_measure
    r=calibrate(fake_measure,reps=1)
    assert abs(r["fit"]["t0_s"]-0.008)<1e-9
    assert abs(r["fit"]["alpha_s_per_context_token"]-1.5e-7)<1e-12
    assert r["qos"]["lease_seconds"]==900
    assert r["qos"]["max_context_tokens"]==26214

def test_pricing_simulation_html():
    from tools.pricing_simulation import render, speed, prefill_s
    h=render()
    assert h.count("<svg")==5 and "2165.3" in h
    assert speed(36448)<7 and prefill_s(36448)>13

def test_market_no_preservation():
    from tools.pricing_simulation import market_sim, render_market
    st=market_sim()
    assert st["requests"]>0 and 0<=st["hit_rate"]<=1
    assert st["prefill_s"]<=st["prefill_s_no_affinity"]
    assert "Hit rate" in render_market(st)

def test_worker_market_slots_suffix_and_hub_offer():
    from main_computer.worker_market import (
        match_cost_s, normalize_advertisement, price_credits, suffix_tokens)
    adv = normalize_advertisement({
        "slots": [{"session_id": f"s{i}", "cached_tokens": 1000 * i,
                   "tier": "ram", "switch_time_s": 0.5} for i in range(60)],
        "calibration": {"prefill_a_s_per_token": 8.5e-5,
                        "prefill_b_s_per_token_sq": 8e-9,
                        "beta_credits_per_context_token": 4.246e-4,
                        "k0_credits_per_token": 0.001}})
    assert len(adv["slots"]) == 49 and adv["open_slots"] == 1
    assert suffix_tokens(adv, "s59", 60000) == 1000
    assert suffix_tokens(adv, "brand-new", 60000) == 60000
    assert match_cost_s(adv, "s59", 60000) < match_cost_s(adv, "brand-new", 60000)
    assert abs(price_credits(adv, 18248, 400) - 3099.6) < 1.0
    from main_computer.hub_plex_service import market_worker_offer_from_payload
    offer = market_worker_offer_from_payload({
        "node_id": "w1", "models": ["m"], "credits_per_request": 5,
        "capabilities": {"market_advertisement": {
            "slots": [{"session_id": "s1", "cached_tokens": 9000}]}}})
    assert offer["market_advertisement"]["open_slots"] == 49
    assert offer["market_advertisement"]["slots"][0]["cached_tokens"] == 9000
