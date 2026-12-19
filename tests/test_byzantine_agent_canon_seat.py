import json

import pytest

from tools.byzantine_agent_smoke import build_parser, canon_seat_state, generate, main


RAG_ANSWER = json.dumps({
    "document_section": (
        "# Main Computer Utilization\n\nTokens are sold and compute is "
        "bought back. Machines stay hot as scripts convert measurably. "
        "Rings and entitlements govern privilege, audit sampling checks "
        "workers, and network temperature rises with verified units."),
    "structured_decision": {
        "decision": "allow", "ring": 3,
        "reason": "no Ring 0 entitlement, not blackballed",
        "confidence": 0.9},
    "audit_sentence": "Verified compute earns credits and keeps machines hot.",
})


class FakeRagAgent:
    def __init__(self):
        self.state = {"status": "idle", "run_id": None, "events": []}
        self.prompts = []

    def control(self, action, prompt=None):
        if action == "start":
            self.prompts.append(prompt)
            self.state = {
                "status": "review_pending", "run_id": "rag-test",
                "events": [{"kind": "assistant", "text": RAG_ANSWER,
                            "evidence_paths": ["pretty_docs/agent-rag-overview.md"]}]}
        return self.state


def test_canon_rag_default_and_assumed_opt_out():
    parser = build_parser()
    assert parser.parse_args(["--run"]).assumed_canon is False
    assert parser.parse_args(["--run", "--assumed-canon"]).assumed_canon is True
    with pytest.raises(SystemExit):
        main(["--assumed-canon"])


def test_canon_seat_rag_produces_results():
    agent = FakeRagAgent()
    state = canon_seat_state(mode="ollama", refresh=True, agent_live=agent)
    assert agent.prompts and "canon smoke" in agent.prompts[0]
    assert state["status"] == "consumable-fallback"
    assert state["source"] == "fallback"
    assert state["canon"] is False
    assert state["live_ai"] is True
    assert {task["name"] for task in state["tasks"]} == {
        "document_section", "structured_decision", "audit_deviation"}
    assert state["readiness"]["provider"] == "main-computer-rag"
    assert "present" in state["readiness"]["api_keys"]["muse_canon"]


def test_canon_seat_assumed_opt_out():
    state = canon_seat_state(live_ai=False, refresh=True)
    assert state["status"] == "consumable-assumed"
    assert state["source"] == "assumed"
    assert state["canon"] is False


def test_head_generation_includes_canon_seat():
    html, report = generate("test-only")
    assert report["status"] == "pass"
    assert b'id="ba-canon"' in html
    assert b'id="ba-canon-nav"' in html
    assert b'id="ba-canon-open"' in html
    assert b"Muse Canon" in html
    assert b"/api/canon" in html
    assert b"Clicking a mode nav button starts the test" in html
    assert b'id="ba-canon-api-key"' in html
    assert b"Save API key" in html
    assert html.count(b'data-canon-mode=') == 3
    assert b'type="radio" name="ba-canon-mode"' not in html
    assert b'id="ba-canon-chat"' in html
    assert b'Muse Canon conversation' in html
    assert b'Following live observations' in html
    assert b'Auto-shrink completed groups' in html
    assert b'Observation timeline' in html
    assert b'id="ba-canon-consequences"' in html
    assert b"data-canon-mode" in html and b"refreshCanon('refresh',{mode:r.dataset.canonMode})" in html
    assert b'rag-fold rag-widget-fold' in html
    assert b'i===messages.length-1' in html
    assert b'__canonGroupChoices' in html
    assert html.index(b'id="ba-canon-page"') < html.index(b'id="ba-legacy-page"')
    assert b'MCELDiagnosticPlugins' in html
    assert b'MCELAppParityTrace' in html
    assert b'mcel-app-parity' in html
    assert b'#ba-canon{display:grid' in html or b'#ba-canon{height:100%;display:grid' in html
    assert b'#ba-canon-timeline{padding:8px 16px' in html
    assert b'id="ba-canon-toolbar"' in html
    assert b'#ba-canon-center{min-width:0;min-height:0;overflow:auto;padding:16px;background:#101e2e}' in html
    assert b'#ba-canon-chat .rag-message{' in html
    assert html.index(b'id="ba-canon-open"') < html.index(b'data-canon-mode="deterministic"') < html.index(b'data-canon-mode="ollama"') < html.index(b'id="ba-chat-open"')
    assert b'id="ba-canon-center"' in html
    assert html.index(b'id="ba-canon-toolbar"') < html.index(b'id="ba-canon-body"') < html.index(b'id="ba-canon-timeline"')
    assert html.index(b'id="ba-canon-chat"') < html.index(b'id="ba-canon-composer"') < html.index(b'id="ba-canon-consequences"')


def test_saved_api_key_between_runs(tmp_path, monkeypatch):
    from main_computer.providers.muse_canon import (
        MuseCanonProvider, api_key_status, clear_saved_api_key, save_api_key)
    monkeypatch.delenv("MUSE_CANON_API_KEY", raising=False)
    monkeypatch.delenv("MUSE_CANON_SEED", raising=False)
    monkeypatch.setenv("MUSE_CANON_API_KEY_FILE", str(tmp_path / "key"))
    status = save_api_key("test-secret-1234")
    assert status["present"] is True
    assert status["source"] == "saved-file"
    assert status["masked"] == "...1234"
    assert "test-secret" not in json.dumps(status)
    assert MuseCanonProvider().api_key == "test-secret-1234"
    assert api_key_status()["saved_between_runs"] is True
    assert clear_saved_api_key()["present"] is False


def test_actual_meta_model_api_defaults_and_rag_config(tmp_path, monkeypatch):
    from main_computer.providers.muse_canon import (
        DEFAULT_BASE_URL, DEFAULT_MODEL, save_api_key)
    from tools.stable_hub_lab.agent_live import rag_config
    assert DEFAULT_BASE_URL == "https://api.meta.ai/v1"
    assert DEFAULT_MODEL == "muse-wonder-1.0"
    monkeypatch.delenv("MUSE_CANON_API_KEY", raising=False)
    monkeypatch.delenv("MUSE_CANON_SEED", raising=False)
    monkeypatch.setenv("MUSE_CANON_API_KEY_FILE", str(tmp_path / "key"))
    assert rag_config(tmp_path)["provider"] == "ollama"
    save_api_key("actual-key-9999")
    config = rag_config(tmp_path)
    assert config["provider"] == "muse-canon"
    assert config["model"] == "muse-wonder-1.0"


def test_three_canon_modes_and_chat(tmp_path, monkeypatch):
    monkeypatch.delenv("MUSE_CANON_API_KEY", raising=False)
    monkeypatch.delenv("MUSE_CANON_SEED", raising=False)
    monkeypatch.setenv("MUSE_CANON_API_KEY_FILE", str(tmp_path / "key"))
    deterministic = canon_seat_state(mode="deterministic", refresh=True)
    assert deterministic["status"] == "consumable-assumed"
    assert deterministic["chat"]
    missing = canon_seat_state(mode="api-key", refresh=True,
                               agent_live=FakeRagAgent())
    assert missing["failure_kind"] == "missing_api_key"
    agent = FakeRagAgent()
    ollama = canon_seat_state(mode="ollama", refresh=True, agent_live=agent)
    assert agent.mode == "ollama"
    assert ollama["status"] == "consumable-fallback"
    assert ollama["source"] == "fallback"
    assert ollama["chat"]


def test_status_poll_does_not_erase_completed_run(tmp_path):
    import json as _json
    import urllib.request
    from tools.byzantine_agent_smoke import Host
    host = Host(tmp_path)
    try:
        def post(body):
            req = urllib.request.Request(
                host.url + "/api/canon", data=_json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "Origin": host.url.rstrip("/"),
                         "X-BA-Token": host.token})
            with urllib.request.urlopen(req, timeout=10) as r:
                return _json.load(r)
        run = post({"action": "refresh", "mode": "deterministic"})
        assert run["status"] == "consumable-assumed"
        poll = post({"action": "status", "mode": "deterministic"})
        assert poll["status"] == "consumable-assumed"
        assert len(poll["tasks"]) == 3
    finally:
        host.close()
