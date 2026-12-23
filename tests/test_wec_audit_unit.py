"""Unit tests for new audit features that cannot run live backend:
timing instrumentation and slug-protected report.html. Fake runtime
exercises audit_smoke end to end without a model."""
import tools.wec_guest as wec


class FakeRuntime:
    def generate(self, prompt, think=False):
        return {"text": "1 + 1 = 2", "prompt_ids": [1, 2],
                "completion_ids": [3, 4, 5]}

    def tokenize_text(self, text):
        return [3, 4, 9]

    def audit_completion(self, prompt_ids, completion_ids):
        tampered = completion_ids[-1] == 9
        return {"sidecar_all_match": not tampered,
                "window8_mean_nats": 2.0 if tampered else 0.01,
                "weakest": [{"index": 2}],
                "total_uncertainty": 0.3,
                "uncertainty_coverage": 0.99,
                "closed_out": True,
                "uncertainty_remainder": 0.01}

    def close(self):
        pass


def test_audit_smoke_timing_and_slug_report(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(wec, "default_runtime",
                        lambda model_tag=None: FakeRuntime())
    result = wec.audit_smoke("fake-model")
    assert result["verdict"] == "PASS"
    assert result["timing"]["scripts"] == 6
    assert result["timing"]["total_seconds"] >= 0
    assert all("generate_seconds" in r and "audit_seconds" in r
               for r in result["rows"])
    assert result["report"].endswith("report.html")
    assert result["slug"] in result["report"]
    from pathlib import Path
    assert Path(result["report"]).exists()
    html = Path(result["report"]).read_text(encoding="utf-8")
    assert "Model results: window8" in html
    assert "Model results: uncertainty coverage" in html
    assert "Model results: timing seconds" in html
    assert "1 + 1 = 2" in html
    combined = Path(result["combined_report"]).read_text(encoding="utf-8")
    assert "Actual model data" in combined
    assert "Model results: window8" in combined
    assert "Paranoia priority metric" in combined


def test_audit_simulation_slug_report(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    result = wec.audit_simulation()
    assert result["report"].endswith("report.html")
    assert result["slug"] in result["report"]
    assert result["paranoia"]["verdict"] == "PASS"
    from pathlib import Path
    html = Path(result["report"]).read_text(encoding="utf-8")
    assert "<svg" in html and "<rect" in html
    assert "Paranoia priority metric" in html


def test_render_gate_script_exists_and_checks():
    from tools.render_html_check import render_check
    import inspect
    assert callable(render_check)
    assert "playwright" in inspect.getsource(render_check)


def test_threshold_report_slug_and_svg(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    base = {"natural_mean_max_nats": 0.07, "tampered_mean_min_nats": 1.38,
            "window8_natural_max": 0.09, "window8_tampered_min": 1.55,
            "top3_natural_max": 0.23, "top3_tampered_min": 4.13,
            "redo_natural_match": 12, "redo_tampered_match": 0,
            "mean_separates": True, "window8_separates": True,
            "top3_separates": True}
    result = wec.threshold_report({"no_think": base, "think": base})
    assert result["report"].endswith("report.html")
    assert result["slug"] in result["report"]
    from pathlib import Path
    html = Path(result["report"]).read_text(encoding="utf-8")
    assert "<svg" in html and "<rect" in html
    assert "no_think model results" in html
    assert "think model results" in html


def test_bare_run_defaults_to_qwen_and_combined_html(monkeypatch):
    calls = {}
    def fake_audit(model, **kwargs):
        calls["model"] = model
        return {"verdict": "PASS",
                "combined_report": "runtime/reports/wec-audit/slug/report.html"}
    monkeypatch.setattr(wec, "combined_wec_report", fake_audit)
    assert wec.main([]) == 0
    assert calls["model"] == "qwen4:35b-a3b-q4_K_M"
    assert wec.REAL_MODEL_TAG == "qwen4:35b-a3b-q4_K_M"


def test_combined_wec_report_sections(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    combined = tmp_path / "report.html"
    combined.write_text("<h1>simulation</h1>", encoding="utf-8")
    monkeypatch.setattr(wec, "audit_smoke", lambda model: {
        "verdict": "PASS", "combined_report": str(combined),
        "rows": [{"natural_total_uncertainty": 0.3},
                 {"natural_total_uncertainty": 0.6}]})
    base = {"natural_mean_max_nats": 0.07, "tampered_mean_min_nats": 1.38,
            "window8_natural_max": 0.09, "window8_tampered_min": 1.55,
            "top3_natural_max": 0.23, "top3_tampered_min": 4.13,
            "redo_natural_match": 12, "redo_tampered_match": 0,
            "mean_separates": True, "window8_separates": True,
            "top3_separates": True}
    monkeypatch.setattr(wec, "threshold_probe",
                        lambda model, think=False: base)
    result = wec.combined_wec_report("fake-model")
    html = combined.read_text(encoding="utf-8")
    assert "Threshold probe" in html
    assert "WEC scheduler" in html
    assert "tampered flagged" in html
    assert "Audit duty ledger live" in html
    assert result["duty"]["final_remainder"] == 0.0
    assert result["scheduler_verdict"] in ("PASS", "FAIL")


def test_no_flags_skip_slow_sections(monkeypatch):
    calls = {}
    def fake_combined(model, include_threshold=True, include_scheduler=True, include_think=True):
        calls.update(model=model, threshold=include_threshold,
                     scheduler=include_scheduler)
        return {"verdict": "PASS", "combined_report": "x/report.html"}
    monkeypatch.setattr(wec, "combined_wec_report", fake_combined)
    assert wec.main(["--no-threshold", "--no-scheduler"]) == 0
    assert calls == {"model": "qwen4:35b-a3b-q4_K_M",
                     "threshold": False, "scheduler": False}


def test_no_think_flag(monkeypatch):
    calls = {}
    def fake_combined(model, **kwargs):
        calls.update(kwargs)
        return {"verdict": "PASS", "combined_report": "x/report.html"}
    monkeypatch.setattr(wec, "combined_wec_report", fake_combined)
    assert wec.main(["--no-think"]) == 0
    assert calls["include_think"] is False
    assert calls["include_threshold"] is True


def test_agent_stack_audit_slug_graphs(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    from tools.agent_stack_audit import agent_stack_audit
    result = agent_stack_audit()
    assert result["slug"] in result["report"]
    from pathlib import Path
    html = Path(result["report"]).read_text(encoding="utf-8")
    assert "<svg" in html and "<rect" in html
    assert "Blackball corrected scheme" in html
    assert "superseded" in html
    assert "Joins unproven" in html


def test_connection_plan_doc_exists():
    from pathlib import Path
    doc = Path("pretty_docs/agent-stack-connection-plan.md")
    if not doc.exists():
        doc = Path(__file__).resolve().parents[1] / doc
    text = doc.read_text(encoding="utf-8")
    for term in ("proof packet", "duty cycle", "whitelist",
                 "blackball", "paranoia", "render gate"):
        assert term in text.lower()


def test_audit_duty_ledger_paranoia_priority():
    from tools.audit_duty_ledger import AuditDutyLedger
    ledger = AuditDutyLedger(threshold=1.0)
    ledger.arrive("ordinary", 0.5)
    ledger.arrive("paranoid", 0.5, paranoia=True)
    ledger.arrive("current", 0.2, current=True)
    assert ledger.next_target()["id"] == "current"
    ledger.check("current", closes_fraction=1.0)
    assert ledger.next_target()["id"] == "paranoid"
    timeline = ledger.run_cycles()
    assert ledger.total_remainder() == 0.0
    assert timeline[-1]["closed"] == 3


def test_proof_packet_and_blackball_registry():
    from tools.proof_packet import (BlackballRegistry, proof_packet,
                                     verify_packet)
    packet = proof_packet("add 1", "var-7", "qwen4", 3, "w1", "s1",
                          "6 + 1 = 7", {"coverage": 0.98})
    assert verify_packet(packet, "add 1", "var-7")
    assert not verify_packet(packet, "add 1", "var-8")
    reg = BlackballRegistry()
    reg.whitelist_add("u", "good")
    result = reg.file_blackball("u", "good", proof="x")
    assert result["realized"] is False
    assert reg.confiscated == ["u"]
    assert reg.file_blackball("u", "bad", proof=None)["realized"] is False
    assert reg.file_blackball("u", "bad", proof="mismatch")["realized"]
    assert reg.allowed("u", "bad") is False
    assert reg.file_blackball("captain", "w2", proof=None, ring=0)["realized"]
    reg.set_drain("bad", until_cycle=10)
    assert reg.can_remove_credits("bad", cycle=9) is False
    assert reg.can_remove_credits("bad", cycle=10) is True


def test_blackball_compare_legacy_vs_new(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    from tools.blackball_scheme_compare import compare, report
    data = compare(seeds=4)
    assert data["new_p_good"] >= data["legacy_p_good"] - 0.05
    assert data["new_filing_cost"] == 0.0
    assert data["legacy_refunds_held"] > 0
    result = report()
    from pathlib import Path
    html = Path(result["report"]).read_text(encoding="utf-8")
    assert "legacy" in html.lower() and "<svg" in html


def test_ring0_wallet_auto_whitelisted():
    from tools.proof_packet import BlackballRegistry
    reg = BlackballRegistry()
    assert reg.register_wallet("u", "captain-wallet", ring=0, ring0_cert_verified=True, cert_digest="abc")
    result = reg.file_blackball("u", "captain-wallet", proof="mismatch")
    assert result["realized"] is False
    assert result["reason"] == "whitelist_absolute"
    assert reg.confiscated == ["u"]
    assert reg.register_wallet("u", "ordinary", ring=3) is False


def test_claimed_ring0_without_cert_not_whitelisted():
    from tools.proof_packet import BlackballRegistry
    reg = BlackballRegistry()
    assert reg.register_wallet("u", "faker", ring=0) is False
    assert reg.register_wallet("u", "faker2", ring=0,
                               ring0_cert_verified=True) is False


def test_whitelist_from_hub_entitlement():
    from tools.proof_packet import (BlackballRegistry,
                                     whitelist_from_hub_entitlement)
    reg = BlackballRegistry()
    assert whitelist_from_hub_entitlement(
        reg, "u", "w", {"entitled_ring": 3, "passes": []}) is False
    assert whitelist_from_hub_entitlement(
        reg, "u", "w", {"entitled_ring": 0, "passes": []}) is False
    assert whitelist_from_hub_entitlement(
        reg, "u", "w",
        {"entitled_ring": 0,
         "passes": [{"pass_id": "r0p-abc", "status": "registered"}]})


def test_ring0_cannot_blackball_ring0_harness_revokes():
    from tools.proof_packet import BlackballRegistry, harness_revoke_cert
    reg = BlackballRegistry()
    reg.register_wallet("u", "w0", ring=0, ring0_cert_verified=True,
                        cert_digest="r0p-abc")
    result = reg.file_blackball("captain", "w0", proof=None, ring=0,
                                target_ring=0)
    assert result["realized"] is False
    assert result["remedy"] == "harness_revoke_cert"
    assert reg.confiscated == []
    assert harness_revoke_cert(reg, "u", "w0")["revoked"]
    assert ("u", "w0") not in reg.whitelist


def test_chooser_weighted_by_riding():
    from tools.proof_packet import chooser_weights
    weights = chooser_weights([
        {"wallet": "a", "riding": 900},
        {"wallet": "b", "riding": 300},
        {"wallet": "c", "riding": 100},
    ])
    assert abs(sum(w["weight"] for w in weights) - 1.0) < 1e-9
    assert weights[0]["weight"] > weights[1]["weight"] > weights[2]["weight"]
    assert abs(weights[0]["weight"] - 900 / 1300) < 1e-9


def test_ring0_same_function_and_offered_workers():
    from tools.proof_packet import BlackballRegistry, offered_workers
    reg = BlackballRegistry()
    result = reg.file_blackball("ring0-user", "bad", proof=None, ring=0,
                                target_ring=3)
    assert result["realized"] and result["reason"] == "ring0_forced_close_out"
    assert offered_workers(reg, "ring0-user", ["bad", "good"]) == ["good"]


def test_blackball_endpoint_msk_and_ring0_list():
    from main_computer.stable_hub_blackball_endpoint import (
        handle_blackball, handle_blackball_list)
    from tools.proof_packet import BlackballRegistry

    class Registry:
        def entitlement(self, wallet):
            if wallet == "ring0":
                return {"entitled_ring": 0,
                        "passes": [{"pass_id": "r0p-abc"}]}
            return {"entitled_ring": 3, "passes": []}

    class Service:
        ring0_registry = Registry()
        def validate_key(self, body, allow_blackballed=False):
            if not body.get("multisession_authorization"):
                return {"valid": False}
            return {"valid": True,
                    "wallet_address": body["wallet"]}

    reg = BlackballRegistry()
    assert handle_blackball(Service(), reg, {})["error"] == "msk_required"
    result = handle_blackball(Service(), reg, {
        "multisession_authorization": {"key": "k"}, "wallet": "ring0",
        "target_wallet": "bad", "candidate_workers": ["bad", "good"]})
    assert result["result"]["realized"]
    assert result["offered_workers"] == ["good"]
    listed = handle_blackball_list(Service(), reg, {
        "multisession_authorization": {"key": "k"}, "wallet": "ring0"})
    assert listed["ok"] and listed["blackballs"][0]["worker"] == "bad"
    denied = handle_blackball_list(Service(), reg, {
        "multisession_authorization": {"key": "k"}, "wallet": "ordinary"})
    assert denied["error"] == "ring0_required_for_blackball_list"


def test_worth_blackballing_threshold():
    from tools.proof_packet import worth_blackballing
    assert worth_blackballing(earned=10, riding=1,
                              verify_cost_seconds=7) is False
    assert worth_blackballing(earned=1000, riding=100,
                              verify_cost_seconds=7) is True


def test_proof_value_simulation_threshold_wins(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    from tools.proof_value_simulation import compare, report
    data = compare(seeds=4)
    assert (data["threshold_dedupe_priority"]["agent_seconds_fake"]
            < data["no_threshold_no_dedupe"]["agent_seconds_fake"])
    assert (data["threshold_dedupe_priority"]["value_proofs"]
            >= data["no_threshold_no_dedupe"]["value_proofs"])
    result = report()
    from pathlib import Path
    html = Path(result["report"]).read_text(encoding="utf-8")
    assert "<svg" in html and "value-added" in html


def test_honesty_time_exchange_metric():
    from tools.proof_value_simulation import compare
    data = compare(seeds=4)
    good = data["threshold_dedupe_priority"]
    bad = data["no_threshold_no_dedupe"]
    assert good["honesty_value_per_agent_second"] > bad["honesty_value_per_agent_second"]
    assert good["time_wasting_winners"] < bad["time_wasting_winners"]
    assert "ring0_cleanup_cheap_seconds" in good


def test_blackball_rollup_ui_hook():
    from main_computer.stable_hub_blackball_endpoint import blackball_rollup
    from tools.proof_packet import BlackballRegistry
    reg = BlackballRegistry()
    reg.whitelist.add("ring0")
    for target in ("a", "b", "c"):
        reg.file_blackball("ring0", target, proof=None, ring=0)
    rollup = blackball_rollup(reg)
    assert rollup["total_blackballs"] == 3
    assert rollup["filers"][0]["behavioral_ring0_cleanup"] is True
    assert {row["worker"] for row in rollup["targets"]} == {"a", "b", "c"}


def test_force_next_check_reward_winner():
    from main_computer.stable_hub_blackball_endpoint import force_next_check
    from tools.proof_packet import BlackballRegistry
    reg = BlackballRegistry()
    reg.file_blackball("alice", "bad", proof={"hash": "x"}, ring=3)
    result = force_next_check(reg, "round-1", rewards={"round-1": 50})
    assert result["check_next"]["worker"] == "bad"
    assert result["winner"] == "alice"
    assert result["reward_pushed"] == 50


def test_persistent_blackball_registry_survives_restart(tmp_path):
    from main_computer.stable_hub_blackball_store import (
        PersistentBlackballRegistry)
    path = tmp_path / "blackball.sqlite3"
    reg = PersistentBlackballRegistry(path)
    reg.add_whitelist("ring0", "r0p-abc")
    assert reg.file_blackball("alice", "bad", proof={"h": 1})["realized"]
    assert reg.file_blackball("alice", "bad", proof={"h": 1})["duplicate"]
    assert not reg.file_blackball("mallory", "ring0",
                                  proof={"h": 2})["realized"]
    reopened = PersistentBlackballRegistry(path)
    assert ("alice", "bad") in reopened.blacklist
    assert "ring0" in reopened.whitelist


def test_promised_tokens_per_second_mapping():
    from tools.proof_packet import promised_tokens_per_second
    result = promised_tokens_per_second(100, decode_seconds=14,
                                        context_tokens=2000)
    assert result["promised_tps"] > 0
    assert result["advertised_bucket_tps"] <= result["promised_tps"]
    assert result["promise_kept"] is True


def test_reliability_price_simulation(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    from tools.reliability_price_simulation import compare, price_to_catch, report
    assert price_to_catch(0.5) == 50.0
    data = compare(seeds=4)
    assert data["cheap_trials_price_metric"]["completed"] >= data["no_cheap_trials"]["completed"]
    result = report()
    from pathlib import Path
    assert "<svg" in Path(result["report"]).read_text(encoding="utf-8")


def test_calibration_algorithm_values():
    from tools.reliability_price_simulation import (
        calibrate_worker, update_worker_values)
    cal = calibrate_worker()
    assert cal["reliability_start"] == 0.5
    assert cal["price_to_catch_start"] == 50.0
    worker = {"reliability": 0.5, "price": 45.0}
    update_worker_values(worker, "empty")
    assert worker["payout"] == 0 and worker["recalibration"] is True
    assert worker["price_to_catch"] == 25.0
    update_worker_values(worker, "complete")
    assert abs(worker["reliability"] - 0.3) < 1e-9


def test_worker_calibration_fake(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    from tools.worker_calibration import calibrate, report
    result = calibrate(fake=True)
    assert result["fake"] is True
    assert result["advertised_bucket_tps"] >= 0
    assert result["price_to_catch"] == 50.0
    out = report(result)
    from pathlib import Path
    html = Path(out["report"]).read_text(encoding="utf-8")
    assert "FAKE calibration" in html and "<svg" in html


def test_bucket_derives_from_measured_speed():
    from tools.proof_packet import promised_tokens_per_second
    fast = promised_tokens_per_second(100, decode_seconds=2)
    slow = promised_tokens_per_second(100, decode_seconds=100)
    assert fast["advertised_bucket_tps"] > slow["advertised_bucket_tps"]
    assert fast["promised_tps"] > slow["promised_tps"]


def test_calibration_curve_full_windows(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    from tools.calibration_curve import curve, report
    rows = curve()
    assert rows[0]["advertised_bucket_tps"] == 3
    assert rows[-1]["advertised_bucket_tps"] == 1
    assert all(r["advertised_bucket_tps"] > 0 for r in rows)
    result = report()
    from pathlib import Path
    assert "polyline" in Path(result["report"]).read_text(encoding="utf-8")


def test_worker_calibration_curve_windows(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    from tools.worker_calibration import calibrate, report
    result = calibrate(fake=True)
    assert [r["context_tokens"] for r in result["curve"]] == [0,1000,2000,4000,8000,16000]
    assert result["curve"][0]["advertised_bucket_tps"] == 3
    out = report(result)
    from pathlib import Path
    html = Path(out["report"]).read_text(encoding="utf-8")
    assert "Measured curve full windows" in html


def test_calibration_separates_prefill_decode(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    from tools.worker_calibration import calibrate
    result = calibrate(fake=True)
    assert result["curve"][0]["measured_tps"] > 4
    assert result["rows"][-1]["prefill_seconds"] > 40


def test_calibration_verdict_fails_absurd_curve(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    from tools.worker_calibration import calibrate, report
    result = calibrate(fake=True)
    result["curve"][0]["measured_tps"] = 40
    assert report(result)["verdict"] == "FAIL"


def test_worker_dial_glm_doc_preserved():
    from pathlib import Path
    text = Path("pretty_docs/worker-dial-calibration-glm.md").read_text(
        encoding="utf-8")
    for needle in ("Calibrate", "price under", "0.000002190",
                   "two-times", "No partial-payout"):
        assert needle in text


def test_integrated_economics_glm_and_lab(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    from tools.proof_packet import fit_glm, glm_bucket
    from tools.stable_hub_lab.integrated_economics import run, report
    result = run(fake=True)
    assert result["verdict"] == "PASS"
    assert result["checks"]["offered_filters_liar"]
    assert report(result)["verdict"] == "PASS"


def test_integrated_economics_hub_endpoint():
    from main_computer.stable_hub_integrated_economics import (
        handle_integrated_economics)
    from tools.proof_packet import BlackballRegistry
    from tools.worker_calibration import calibrate

    class Ent:
        def entitlement(self, wallet):
            return {"entitled_ring": 3, "passes": []}
    class Service:
        ring0_registry = Ent()
        def validate_key(self, body, allow_blackballed=False):
            return {"valid": True, "wallet_address": "user"}
    class Directory:
        def record_reliability_outcome(self, worker_id, context_tokens,
                                       outcome):
            return {"worker_id": worker_id, "outcome": outcome}
    body = {"calibration_rows": calibrate(fake=True)["rows"],
            "blackball_target": "liar", "proof_skeleton": "proof",
            "workers": [
                {"name": "honest", "actual_seconds": 20},
                {"name": "liar", "actual_seconds": 500},
                {"name": "empty", "actual_seconds": 1,
                 "script_present": False},
                {"name": "partial", "actual_seconds": 5,
                 "partial": True}]}
    result = handle_integrated_economics(
        Service(), BlackballRegistry(), Directory(), body)
    assert result["verdict"] == "PASS"
    assert "liar" not in result["dashboard"]["offered"]


def test_inverse_grace_simulation(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    from tools.inverse_grace_simulation import simulate, report
    result = simulate(seeds=8)
    assert result["summary"]["honest_grace_pass"] >= result["summary"]["honest_strict_pass"]
    assert report(result)["verdict"] == "PASS"
