from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
from unittest import mock

from main_computer import mcel_dev_loop as dev_loop


ROOT = Path(__file__).resolve().parents[1]


def _claims_by_id(report):
    return {claim["id"]: claim for claim in report["claims"]}


def _fake_browser_result(*, fail_claim: str | None = None):
    claims = []
    for claim_id in dev_loop.BROWSER_CLAIM_IDS:
        claims.append(
            dev_loop.make_claim(
                claim_id,
                "FAIL" if claim_id == fail_claim else "PASS",
                {"fakeBrowser": True},
                where="tests/test_mcel_dev_loop.py",
            )
        )
    return {
        "browser": {"engine": "fake-chromium", "version": "test", "headless": True},
        "claims": claims,
        "trace": {"modeSequence": ["basic", "graphing", "symbolic", "basic"]},
    }


def test_missing_playwright_is_honest_smoke_not_pass() -> None:
    report = dev_loop.run_dev_loop(
        repo=ROOT,
        app_id="calculator",
        scenario="mode-switch",
        playwright_available=False,
    )
    claims = _claims_by_id(report)

    assert report["schema"] == "mcel.dev-loop-report.v1"
    assert report["status"] == "smoke"
    assert report["ok"] is False
    assert report["exitCode"] == 2
    assert claims["package.app-discovered"]["status"] == "PASS"
    assert claims["package.conformance-declared"]["evidence"]["missingBridges"] == [
        "host-route-adoption",
        "browser-runtime-acceptance",
    ]
    assert claims["scenario.declared-intent"]["status"] == "PASS"
    assert claims["plugins.assets-visible"]["status"] == "PASS"
    assert claims["environment.playwright-python"]["status"] == "SMOKE"
    for claim_id in dev_loop.BROWSER_CLAIM_IDS:
        assert claims[claim_id]["status"] == "SMOKE"
    assert report["claimCounts"]["FAIL"] == 0
    assert "not by itself certify semantic-runtime-proven" in report["proofBoundary"]


def test_fake_browser_pass_can_pass_overall() -> None:
    report = dev_loop.run_dev_loop(
        repo=ROOT,
        app_id="calculator",
        scenario="mode-switch",
        playwright_available=True,
        browser_runner=lambda _repo, *, headed: _fake_browser_result(),
    )

    assert report["status"] == "pass"
    assert report["ok"] is True
    assert report["exitCode"] == 0
    assert report["claimCounts"]["FAIL"] == 0
    assert report["claimCounts"]["SMOKE"] == 0
    assert report["trace"]["modeSequence"] == ["basic", "graphing", "symbolic", "basic"]


def test_fake_browser_named_failure_is_fail_not_smoke() -> None:
    report = dev_loop.run_dev_loop(
        repo=ROOT,
        app_id="calculator",
        scenario="mode-switch",
        playwright_available=True,
        browser_runner=lambda _repo, *, headed: _fake_browser_result(
            fail_claim="plugins.parity-identity"
        ),
    )
    claims = _claims_by_id(report)

    assert report["status"] == "fail"
    assert report["ok"] is False
    assert report["exitCode"] == 1
    assert claims["plugins.parity-identity"]["status"] == "FAIL"
    assert report["claimCounts"]["FAIL"] == 1


def test_unsupported_scenario_fails_with_claim_ledger() -> None:
    report = dev_loop.run_dev_loop(
        repo=ROOT,
        app_id="calculator",
        scenario="not-a-scenario",
        playwright_available=False,
    )
    claims = _claims_by_id(report)

    assert report["status"] == "fail"
    assert report["exitCode"] == 1
    assert claims["scenario.supported"]["status"] == "FAIL"
    assert claims["scenario.supported"]["evidence"]["supportedScenarios"] == [
        {"appId": "byzantine-scheduler", "scenario": "grant-consent"},
        {"appId": "byzantine-scheduler", "scenario": "list-chats"},
        {"appId": "byzantine-scheduler", "scenario": "list-findings"},
        {"appId": "byzantine-scheduler", "scenario": "list-obligations"},
        {"appId": "byzantine-scheduler", "scenario": "list-remedies"},
        {"appId": "byzantine-scheduler", "scenario": "mark-questionable"},
        {"appId": "byzantine-scheduler", "scenario": "regenerate-work"},
        {"appId": "byzantine-scheduler", "scenario": "update-policy"},
        {"appId": "byzantine-scheduler", "scenario": "validate-work"},
        {"appId": "calculator", "scenario": "mode-switch"},
        {"appId": "code-editor", "scenario": "aider-context"},
        {"appId": "code-editor", "scenario": "aider-jobs"},
        {"appId": "code-editor", "scenario": "apply-reviewed-change"},
        {"appId": "code-editor", "scenario": "archive-aider-context"},
        {"appId": "code-editor", "scenario": "browse-directory"},
        {"appId": "code-editor", "scenario": "check-studio-draft"},
        {"appId": "code-editor", "scenario": "inspect-scm-component-contract"},
        {"appId": "code-editor", "scenario": "inspect-scm-route-contract"},
        {"appId": "code-editor", "scenario": "list-component-docs"},
        {"appId": "code-editor", "scenario": "list-files"},
        {"appId": "code-editor", "scenario": "load-aider-archive"},
        {"appId": "code-editor", "scenario": "open-source"},
        {"appId": "code-editor", "scenario": "prepare-reviewed-change"},
        {"appId": "code-editor", "scenario": "preview-aider-plan"},
        {"appId": "code-editor", "scenario": "preview-studio-serialization"},
        {"appId": "code-editor", "scenario": "read-component-doc"},
        {"appId": "code-editor", "scenario": "read-component-doc-viewport-config"},
        {"appId": "code-editor", "scenario": "reset-aider-context"},
        {"appId": "code-editor", "scenario": "run-aider"},
        {"appId": "code-editor", "scenario": "run-component-doc-script"},
        {"appId": "code-editor", "scenario": "save-source"},
        {"appId": "code-editor", "scenario": "studio-proof-export"},
        {"appId": "code-editor", "scenario": "studio-proof-inspect"},
        {"appId": "code-editor", "scenario": "studio-proof-list"},
        {"appId": "code-editor", "scenario": "studio-regression-run"},
        {"appId": "code-editor", "scenario": "studio-repair-packet"},
        {"appId": "code-editor", "scenario": "studio-runtime-commit"},
        {"appId": "code-editor", "scenario": "studio-runtime-evidence"},
        {"appId": "code-editor", "scenario": "studio-runtime-mount"},
        {"appId": "code-editor", "scenario": "studio-runtime-repair"},
        {"appId": "code-editor", "scenario": "studio-runtime-replay"},
        {"appId": "code-editor", "scenario": "studio-runtime-route-enter"},
        {"appId": "code-editor", "scenario": "studio-runtime-route-leave"},
        {"appId": "code-editor", "scenario": "studio-runtime-serialize"},
        {"appId": "code-editor", "scenario": "studio-runtime-stage"},
        {"appId": "code-editor", "scenario": "studio-runtime-validate"},
        {"appId": "document", "scenario": "apply-ai-proposal"},
        {"appId": "document", "scenario": "editor-revision-checkpoint"},
        {"appId": "document", "scenario": "editor-revision-copy"},
        {"appId": "document", "scenario": "editor-revision-history"},
        {"appId": "document", "scenario": "export-epub"},
        {"appId": "document", "scenario": "export-pdf"},
        {"appId": "document", "scenario": "list-documents"},
        {"appId": "document", "scenario": "lock-document"},
        {"appId": "document", "scenario": "lock-selection"},
        {"appId": "document", "scenario": "new-document"},
        {"appId": "document", "scenario": "open-document"},
        {"appId": "document", "scenario": "open-scratchpad"},
        {"appId": "document", "scenario": "request-ai-proposal"},
        {"appId": "document", "scenario": "save-candidate-draft"},
        {"appId": "email", "scenario": "inventory"},
        {"appId": "email", "scenario": "load-mailbox"},
        {"appId": "file-explorer", "scenario": "browse"},
        {"appId": "file-explorer", "scenario": "enter-directory"},
        {"appId": "file-explorer", "scenario": "load-roots"},
        {"appId": "file-explorer", "scenario": "open-repository"},
        {"appId": "file-explorer", "scenario": "open-with"},
        {"appId": "file-explorer", "scenario": "preview-entry"},
        {"appId": "file-explorer", "scenario": "search"},
        {"appId": "onlyoffice", "scenario": "create-workbook"},
        {"appId": "onlyoffice", "scenario": "import-chat-variables"},
        {"appId": "onlyoffice", "scenario": "import-file"},
        {"appId": "onlyoffice", "scenario": "refresh-server-status"},
        {"appId": "onlyoffice", "scenario": "refresh-workbooks"},
        {"appId": "pantry", "scenario": "add-item"},
        {"appId": "pantry", "scenario": "adjust-quantity"},
        {"appId": "pantry", "scenario": "expiring-items"},
        {"appId": "pantry", "scenario": "list-items"},
        {"appId": "pantry", "scenario": "shopping-list"},
        {"appId": "pantry", "scenario": "update-settings"},
        {"appId": "revision-control", "scenario": "load-projects"},
        {"appId": "slh", "scenario": "refresh-identities"},
        {"appId": "task-manager", "scenario": "create-schedule"},
        {"appId": "task-manager", "scenario": "delete-schedule"},
        {"appId": "task-manager", "scenario": "kill-process"},
        {"appId": "task-manager", "scenario": "list-schedules"},
        {"appId": "task-manager", "scenario": "query-refresh"},
        {"appId": "task-manager", "scenario": "refresh"},
        {"appId": "task-manager", "scenario": "refresh-all"},
        {"appId": "task-manager", "scenario": "refresh-connections"},
        {"appId": "task-manager", "scenario": "refresh-hardware"},
        {"appId": "task-manager", "scenario": "restart-server"},
        {"appId": "task-manager", "scenario": "run-schedule"},
        {"appId": "task-manager", "scenario": "server-status"},
        {"appId": "task-manager", "scenario": "shutdown-server"},
        {"appId": "task-manager", "scenario": "start-server"},
        {"appId": "task-manager", "scenario": "task-ai"},
        {"appId": "task-manager", "scenario": "terminate-process"},
        {"appId": "wallet", "scenario": "background-network-health"},
        {"appId": "wallet", "scenario": "background-pending"},
        {"appId": "wallet", "scenario": "background-refresh"},
        {"appId": "wallet", "scenario": "background-summary"},
        {"appId": "wallet", "scenario": "organization-wallets"},
        {"appId": "wallet", "scenario": "portfolio-preview"},
        {"appId": "web-studio", "scenario": "archive-site"},
        {"appId": "web-studio", "scenario": "close-preview"},
        {"appId": "web-studio", "scenario": "create-site"},
        {"appId": "web-studio", "scenario": "discard-draft"},
        {"appId": "web-studio", "scenario": "inspect-publishing"},
        {"appId": "web-studio", "scenario": "inspect-runtime"},
        {"appId": "web-studio", "scenario": "list-sites"},
        {"appId": "web-studio", "scenario": "open-file"},
        {"appId": "web-studio", "scenario": "open-preview"},
        {"appId": "web-studio", "scenario": "open-site"},
        {"appId": "web-studio", "scenario": "plan-publishing"},
        {"appId": "web-studio", "scenario": "propose-ai"},
        {"appId": "web-studio", "scenario": "publish-site"},
        {"appId": "web-studio", "scenario": "save-file"},
        {"appId": "web-studio", "scenario": "stage-ai"},
    ]


def test_cli_json_stdout_is_pure_json_and_progress_is_stderr() -> None:
    fake_report = {
        "schema": dev_loop.REPORT_SCHEMA,
        "runner": dev_loop.RUNNER_VERSION,
        "status": "smoke",
        "ok": False,
        "exitCode": 2,
        "appId": "calculator",
        "scenario": "mode-switch",
        "claims": [],
        "claimCounts": {"PASS": 0, "FAIL": 0, "SMOKE": 1},
        "proofBoundary": "test",
    }
    stdout = io.StringIO()
    stderr = io.StringIO()
    with mock.patch.object(dev_loop, "run_dev_loop", return_value=fake_report):
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            exit_code = dev_loop.main(
                ["--app", "calculator", "--scenario", "mode-switch", "--json"]
            )

    assert exit_code == 2
    assert json.loads(stdout.getvalue())["status"] == "smoke"
    assert stdout.getvalue().lstrip().startswith("{")


def test_docs_name_backend_dev_loop_command_and_boundary() -> None:
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    doc = (ROOT / "pretty_docs/mcel-apps-how-they-work.md").read_text(encoding="utf-8")
    command = "python -m main_computer.mcel_dev_loop --app calculator --scenario mode-switch --json"

    assert command in agents
    assert command in doc
    assert "SMOKE" in agents and "SMOKE" in doc
    assert "parity app unknown" in agents
    assert "not semantic-runtime-proven certification" in doc
    assert "tests/test_mcel_dev_loop.py" in agents

def test_browser_harness_uses_localhost_goto_and_generic_parity_identity() -> None:
    runner = (ROOT / "main_computer/mcel_dev_loop.py").read_text(encoding="utf-8")
    parity = (
        ROOT / "main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js"
    ).read_text(encoding="utf-8")

    assert "browser.harness-init" in dev_loop.BROWSER_CLAIM_IDS
    assert "http://127.0.0.1:8765/applications/calculator?mcel_trace=1" in runner
    assert "page.goto(calculator_url" in runner
    assert "page.set_content(html" not in runner
    assert "observer.observe(document.documentElement" not in runner
    assert "#mcel-expanded-ir, #mcel-workbench-ir" in parity
    assert "application.appId" in parity



def test_semantic_activation_scenarios_are_supported_and_smoke_honestly() -> None:
    for app_id, scenario, intent_id, intent_class in [
        ("code-editor", "list-files", "intent:list-files", "activation"),
        ("file-explorer", "load-roots", "intent:load-roots", "activation"),
        ("task-manager", "refresh", "intent:refresh", "activation"),
        ("code-editor", "open-source", "intent:open-source", "manual"),
        ("file-explorer", "preview-entry", "intent:preview-entry", "manual"),
        ("task-manager", "query-refresh", "intent:refresh", "manual"),
    ]:
        report = dev_loop.run_dev_loop(
            repo=ROOT,
            app_id=app_id,
            scenario=scenario,
            playwright_available=False,
        )
        claims = _claims_by_id(report)
        assert report["status"] == "smoke"
        assert report["exitCode"] == 2
        assert claims["scenario.declared-intent"]["status"] == "PASS"
        assert claims["scenario.declared-intent"]["evidence"]["intentId"] == intent_id
        assert claims["scenario.declared-intent"]["evidence"]["intentClass"] == intent_class
        for claim_id in dev_loop.SEMANTIC_BROWSER_CLAIM_IDS:
            assert claims[claim_id]["status"] == "SMOKE"
