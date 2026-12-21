from pathlib import Path

import pytest

from main_computer.models import ChatMessage
from main_computer.providers.muse_canon import CanonError, MuseCanonProvider, deterministic_api_key
from tools.stable_hub_lab.canon_smoke_alpha import phase0_inventory


def test_canon_without_key_fails_honestly():
    provider = MuseCanonProvider(api_key="")
    with pytest.raises(CanonError) as exc:
        provider.chat([ChatMessage(role="user", content="hot")])
    assert exc.value.kind == "missing_api_key"


def test_phase0_inventory_maps_bypass(tmp_path: Path):
    # Inventory scans known source roots only; unknown/root territory
    # is never walked by default on the 150 GB tree.
    source = tmp_path / "main_computer"
    source.mkdir()
    (source / "a.py").write_text("import openai\nx = openai.chat()\n")
    (source / "b.py").write_text("from main_computer.providers.base import LLMProvider\n")
    (tmp_path / "root.py").write_text("import openai\n")
    report = phase0_inventory(tmp_path)
    assert report["counts"]["ai_files"] == 2
    assert report["provider_bypass_candidates"] == [
        str(Path("main_computer") / "a.py")]


def test_api_key_is_deterministic():
    assert deterministic_api_key("seed") == deterministic_api_key("seed")
    assert deterministic_api_key("seed") != deterministic_api_key("seed", channel="other")
    assert MuseCanonProvider(seed="seed").api_key == deterministic_api_key("seed")


def test_phases_2_to_6():
    from tools.stable_hub_lab.canon_smoke_alpha import (
        audit_deviation, load_probe, script_form, shadow_meter, temperature)
    form = script_form("sys", "ctx", "keep the machines running hot")
    assert form["entropy_bits"] > 0 and form["prefill_tokens_est"] >= 1
    assert shadow_meter(form)["cost_credits"] > 0
    assert audit_deviation("hot machines", "hot machines")["within_tolerance"]
    assert not audit_deviation("hot machines", "cold soup")["within_tolerance"]
    assert load_probe(50)["scripts"] == 50
    assert temperature(120.0)["units_per_second"] == 2.0


def test_hub_flag_is_explicit_and_off_by_default():
    from tools.stable_hub_lab.canon_smoke_alpha import build_parser
    parser = build_parser()
    assert parser.parse_args(["--probe"]).hub is False
    args = parser.parse_args(["--probe", "--hub"])
    assert args.probe is True and args.hub is True
    assert args.live_ai is False


def test_hub_monitoring_failure_is_smoke_not_crash(monkeypatch):
    import tools.stable_hub_ring0_smoke as smoke
    from tools.stable_hub_lab.canon_smoke_alpha import hub_monitoring_probe

    def fake_run(*, timeout, interactive_session):
        return {"ok": False, "stage": "preflight",
                "error": "Docker CLI unavailable",
                "checks": {}, "cleanup": {"hubs": True,
                                          "foundationdb": True},
                "scope": "disposable", "run_id": "test"}

    monkeypatch.setattr(smoke, "run", fake_run)
    report = hub_monitoring_probe(timeout_s=1)
    assert report["status"] == "SMOKE"
    assert report["hub_smoke"]["stage"] == "preflight"
    assert "disposable local Hub/FDB" in report["scope"]


def test_agent_monitor_exercise_deterministic():
    from tools.stable_hub_lab.canon_smoke_alpha import agent_monitor_exercise
    report = agent_monitor_exercise()
    assert report["status"] == "exercised"
    assert report["failures"] == []
    assert report["dispatch_order"] == [1, 2, 3, 5, 4]
    assert report["checks"]["empty_bank_unavailable"]
    assert report["checks"]["paused_no_dispatch"]
    assert report["checks"]["no_duplicate_dispatch"]


def test_consumability_probe_deterministic_is_assumed_not_canon():
    from tools.stable_hub_lab.canon_smoke_alpha import consumability_probe
    report = consumability_probe(live_ai=False)
    assert report["status"] == "consumable-assumed"
    assert report["consumable"] is True
    assert report["sources"] == ["assumed"]
    tasks = {task["name"]: task for task in report["tasks"]}
    assert tasks["document_section"]["checks"]["title_present"]
    assert tasks["structured_decision"]["parsed"]["decision"] == "allow"
    assert tasks["structured_decision"]["parsed"]["ring"] == 3
    assert tasks["audit_deviation"]["checks"]["honest_within_tolerance"]
    assert tasks["audit_deviation"]["checks"]["cheater_outside_tolerance"]
    assert all(task["canon"] is False for task in report["tasks"])


def test_consumability_structured_validation_rejects_prose():
    from tools.stable_hub_lab.canon_smoke_alpha import (
        _validate_structured_decision)
    validation = _validate_structured_decision(
        "```json\n{\"decision\": \"allow\"}\n```")
    assert validation["checks"]["json_parse"] is False
    assert validation["parsed"] is None


def test_consumability_live_rag_failure_is_smoke_not_crash(monkeypatch):
    import tools.stable_hub_lab.canon_smoke_alpha as canon_smoke

    monkeypatch.setattr(
        canon_smoke, "run_rag_consumability",
        lambda timeout_s: {"status": "SMOKE", "consumable": False,
                           "failure_kind": "rag_blocked",
                           "detail": "test failure", "live_ai": True,
                           "sources": ["rag"], "tasks": []})
    report = canon_smoke.consumability_probe(live_ai=True)
    assert report["status"] == "SMOKE"
    assert report["consumable"] is False
    assert report["sources"] == ["rag"]


def test_audit_deviation_empty_never_passes():
    from tools.stable_hub_lab.canon_smoke_alpha import (
        audit_deviation, phase4_audit_deviation)
    for canon, worker in [("", ""), ("hot machines", ""), ("", "hot machines"),
                          ("   ", "\n\t"), ("!!!", "!!!"), ("hot machines", "?!...")]:
        result = audit_deviation(canon, worker)
        assert not result["within_tolerance"], (canon, worker, result)
        assert result["kind"] == "empty_answer"
        assert result["tolerance"] == 0.5
    phase4 = phase4_audit_deviation()
    assert phase4["honest"]["jaccard"] == 0.7
    assert phase4["honest"]["within_tolerance"]
    assert not phase4["defective"]["within_tolerance"]
    assert not phase4["empty"]["within_tolerance"]
    assert phase4["separates"]


def test_audit_deviation_numeric_and_negation_guards():
    from tools.stable_hub_lab.canon_smoke_alpha import audit_deviation
    assert audit_deviation("the total is 42 credits", "the total is 43 credits")["within_tolerance"] is False
    assert audit_deviation("the worker is honest", "the worker is not honest")["within_tolerance"] is False
    assert audit_deviation("the total is 42 credits", "total credits 42")["within_tolerance"] is True


def test_audit_deviation_guards_blind_spots():
    from tools.stable_hub_lab.canon_smoke_alpha import audit_deviation
    numeric = audit_deviation("the total is 42 credits today",
                              "the total is 43 credits today")
    assert numeric["kind"] == "numeric_mismatch"
    assert not numeric["within_tolerance"]
    negation = audit_deviation("the hub should settle this payment now",
                               "the hub should not settle this payment now")
    assert negation["kind"] == "negation_flip"
    polarity = audit_deviation("the routine sample passed audit review today",
                               "the routine sample failed audit review today")
    assert polarity["kind"] == "polarity_flip"
    assert not polarity["within_tolerance"]
    honest = audit_deviation("keep the machines running hot connect hotter",
                             "keep machines running hot connect hotter network")
    assert honest["within_tolerance"]
