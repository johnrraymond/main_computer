from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from main_computer import mcel_truth_audit as audit


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "main_computer" / "mcel_truth_audit.py"
DOC = ROOT / "pretty_docs" / "mcel-repository-truth-audit.md"
TRUTH_GATE_DOC = ROOT / "pretty_docs" / "mcel-app-truth-gate.md"


def fake_truth(
    app_id: str = "demo",
    *,
    maturity: str = "runtime-baseline",
    conformance_required: bool = True,
    blocking_code: str = "",
    specified: bool = True,
    runtime_core_ready: bool = True,
    full_semantic_ready: bool = False,
    runtime_present: bool = True,
    runtime_fresh: bool = True,
    runtime_status: str = "pass",
    diagnosis_completed: bool = True,
    policy_passed: bool = True,
    runtime_proven: bool = True,
    acceptance_count: int = 1,
    acceptance_present: bool = True,
    acceptance_passed: bool = True,
    semantic_proven: bool = False,
) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    if blocking_code:
        findings.append(
            {
                "code": blocking_code,
                "severity": "error",
                "blocking": True,
                "message": f"{blocking_code} happened",
                "detail": {"appId": app_id},
            }
        )
    return {
        "schema": "mcel-app-truth-snapshot-v1",
        "contractVersion": "mcel.app-truth-gate.v1",
        "appId": app_id,
        "generatedAt": "2026-07-27T12:00:00.000Z",
        "overallStatus": "blocked" if blocking_code else "runtime-proven",
        "requirements": {
            "present": specified,
            "schemaValid": specified,
            "contractComplete": specified,
            "acceptanceContractCount": acceptance_count,
        },
        "adapter": {
            "registered": runtime_core_ready,
            "runtimeCoreReady": runtime_core_ready,
            "fullApplicationSemanticReady": full_semantic_ready,
        },
        "surface": {
            "registered": True,
            "conformanceRequired": conformance_required,
            "maturity": maturity,
            "registryState": "surface-aware" if conformance_required else "legacy",
        },
        "evidence": {
            "runtime": {
                "present": runtime_present,
                "fresh": runtime_fresh,
                "freshness": "fresh" if runtime_fresh else "stale",
                "status": runtime_status,
                "diagnosisCompleted": diagnosis_completed,
                "policyPassed": policy_passed,
            },
            "acceptance": {
                "present": acceptance_present,
                "passed": acceptance_passed,
                "status": "pass" if acceptance_passed else "missing",
            },
        },
        "claims": {
            "specified": specified,
            "implementationPresent": True,
            "partiallyImplemented": not full_semantic_ready,
            "runtimeSurfaceProven": runtime_proven,
            "acceptanceProven": acceptance_passed,
            "semanticRuntimeProven": semantic_proven,
            "verificationComplete": runtime_proven and acceptance_passed,
        },
        "findings": findings,
        "findingCodes": [item["code"] for item in findings],
    }


def fake_snapshot(*apps: dict[str, Any]) -> dict[str, Any]:
    ordered = sorted(apps, key=lambda item: item["appId"])
    return {
        "schema": "mcel-app-truth-snapshot-v1",
        "contractVersion": "mcel.app-truth-gate.v1",
        "generatedAt": "2026-07-27T12:00:00.000Z",
        "appCount": len(ordered),
        "appIds": [item["appId"] for item in ordered],
        "statusCounts": {},
        "findingCounts": {},
        "apps": ordered,
    }


def build_report(
    *apps: dict[str, Any],
    check: bool = True,
    require_fresh_runtime: bool = False,
    require_acceptance: bool = False,
    loader_diagnostics: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return audit.build_audit_report(
        truth_snapshot=fake_snapshot(*apps),
        loader_diagnostics=loader_diagnostics or [],
        authorities={
            "requirementsRegistry": True,
            "domainAdapterRegistry": True,
            "appSurfaceRegistry": True,
            "appTruthGate": True,
        },
        source_inventory_data={"coreAuthorities": [], "domainAdapters": []},
        runtime_metadata={
            "present": False,
            "path": "runtime.json",
            "repositoryBinding": {"status": "absent", "exact": False},
        },
        acceptance_metadata={
            "present": False,
            "path": "acceptance.json",
            "repositoryBinding": {"status": "absent", "exact": False},
        },
        repository_provenance={
            "schema": "mcel-repository-provenance-v3",
            "algorithm": "sha256-source-path-content-v2",
            "fingerprint": "current",
            "fileCount": 1,
            "totalBytes": 1,
            "scope": "snapshot-mcel-authority-v3",
            "selectionMethod": "snapshot-source-roots",
            "sourceRoots": ["main_computer", "tests"],
        },
        check=check,
        require_fresh_runtime=require_fresh_runtime,
        require_acceptance=require_acceptance,
        require_repo_match=False,
        max_evidence_age_hours=168,
    )


def test_truth_audit_cli_and_contract_are_documented() -> None:
    assert SCRIPT.exists()
    assert DOC.exists()

    source = SCRIPT.read_text(encoding="utf-8")
    documentation = DOC.read_text(encoding="utf-8")

    assert "mcel-repository-truth-audit-v1" in source
    assert "McelAppTruthGate" in source
    assert "--check" in source
    assert "--require-fresh-runtime" in source
    assert "--require-acceptance" in source
    assert "--release-gate" in source
    assert "--latest-runtime-evidence" in source
    assert "--require-repo-match" in source
    assert "playwright_bundled_node_candidates" in source
    assert "resolve_node_executable" in source

    assert "python main_computer/mcel_truth_audit.py --check" in documentation
    assert "Playwright-bundled Node" in documentation
    assert "Legacy → runtime baseline" in documentation
    assert "Runtime baseline → semantic runtime" in documentation
    assert "blocking: true" in documentation
    assert "--release-gate" in documentation
    assert "repository fingerprint" in documentation.lower()
    assert "snapshot-source-roots" in documentation
    assert "git-tracked-and-unignored" in documentation

    truth_gate_doc = TRUTH_GATE_DOC.read_text(encoding="utf-8")
    assert "## Patch 26 repository audit consumer" in truth_gate_doc
    assert "mcel_truth_audit.py --check" in truth_gate_doc


def _make_executable(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | 0o111)
    return path


def test_node_resolution_prefers_explicit_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    explicit = _make_executable(tmp_path / "custom-node")
    monkeypatch.setattr(audit.shutil, "which", lambda value: str(explicit) if value == str(explicit) else None)
    monkeypatch.setattr(
        audit,
        "playwright_bundled_node_candidates",
        lambda: (_make_executable(tmp_path / "playwright" / "driver" / "node"),),
    )

    assert audit.resolve_node_executable(str(explicit)) == str(explicit.resolve())


def test_invalid_explicit_node_does_not_silently_fall_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    system_node = _make_executable(tmp_path / "system-node")
    monkeypatch.setattr(audit.shutil, "which", lambda value: str(system_node) if value == "node" else None)

    with pytest.raises(audit.McelTruthAuditError, match="Explicit Node.js executable"):
        audit.resolve_node_executable(str(tmp_path / "missing-node"))


def test_node_resolution_uses_system_path_before_playwright(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    system_node = _make_executable(tmp_path / "system-node")
    monkeypatch.setattr(audit.shutil, "which", lambda value: str(system_node) if value == "node" else None)

    def unexpected_playwright_lookup() -> tuple[Path, ...]:
        raise AssertionError("Playwright lookup should not run when system Node exists.")

    monkeypatch.setattr(audit, "playwright_bundled_node_candidates", unexpected_playwright_lookup)

    assert audit.resolve_node_executable() == str(system_node.resolve())


def test_node_resolution_falls_back_to_playwright_bundled_runtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundled_node = _make_executable(tmp_path / "playwright" / "driver" / "node.exe")
    monkeypatch.setattr(audit.shutil, "which", lambda _value: None)
    monkeypatch.setattr(
        audit,
        "playwright_bundled_node_candidates",
        lambda: (tmp_path / "missing-node", bundled_node),
    )

    assert audit.resolve_node_executable() == str(bundled_node.resolve())


def test_default_check_uses_truth_gate_blocking_findings_only() -> None:
    legacy = fake_truth(
        "legacy-app",
        maturity="legacy",
        conformance_required=False,
        specified=False,
        runtime_core_ready=False,
        runtime_present=False,
        runtime_fresh=False,
        runtime_status="missing",
        diagnosis_completed=False,
        policy_passed=False,
        runtime_proven=False,
        acceptance_count=0,
        acceptance_present=False,
        acceptance_passed=True,
    )
    report = build_report(legacy)

    assert report["summary"]["status"] == "pass"
    assert report["summary"]["blockingAppCount"] == 0
    assert report["apps"][0]["declaredLevel"] == "legacy"
    assert report["apps"][0]["enforcement"]["reasonCodes"] == []


def test_truth_gate_blocking_finding_fails_check_without_reclassification() -> None:
    truth = fake_truth(
        blocking_code="semantic-readiness-overclaimed",
        full_semantic_ready=False,
        semantic_proven=False,
    )
    report = build_report(truth)

    app = report["apps"][0]
    assert report["summary"]["status"] == "fail"
    assert app["blockingFindingCodes"] == ["semantic-readiness-overclaimed"]
    assert app["enforcement"]["reasonCodes"] == ["semantic-readiness-overclaimed"]
    assert app["enforcement"]["reasons"][0]["source"] == "mcel-app-truth-gate"


def test_opt_in_runtime_and_acceptance_policies_have_separate_codes() -> None:
    truth = fake_truth(
        runtime_present=False,
        runtime_fresh=False,
        runtime_status="missing",
        diagnosis_completed=False,
        policy_passed=False,
        runtime_proven=False,
        acceptance_present=False,
        acceptance_passed=False,
    )
    report = build_report(
        truth,
        require_fresh_runtime=True,
        require_acceptance=True,
    )

    codes = report["apps"][0]["enforcement"]["reasonCodes"]
    assert codes == [
        "audit-required-acceptance-proof-missing",
        "audit-required-runtime-proof-missing",
    ]
    assert report["apps"][0]["blockingFindingCodes"] == []
    assert report["summary"]["status"] == "fail"


def test_failed_acceptance_evidence_is_not_duplicated_as_missing() -> None:
    truth = fake_truth(
        blocking_code="acceptance-test-failed",
        acceptance_present=True,
        acceptance_passed=False,
    )
    truth["evidence"]["acceptance"]["status"] = "fail"

    report = build_report(
        truth,
        require_acceptance=True,
    )

    app = report["apps"][0]
    assert app["blockingFindingCodes"] == ["acceptance-test-failed"]
    assert app["enforcement"]["reasonCodes"] == ["acceptance-test-failed"]
    assert "audit-required-acceptance-proof-missing" not in app["enforcement"]["reasonCodes"]


def test_promotion_rules_are_explicit_and_advisory() -> None:
    legacy_ready = fake_truth(
        "legacy-ready",
        maturity="legacy",
        conformance_required=False,
        full_semantic_ready=False,
        runtime_proven=False,
        acceptance_count=0,
    )
    baseline_ready = fake_truth(
        "baseline-ready",
        maturity="runtime-baseline",
        full_semantic_ready=True,
        semantic_proven=True,
    )
    semantic = fake_truth(
        "semantic",
        maturity="semantic-runtime",
        full_semantic_ready=True,
        semantic_proven=True,
    )
    report = build_report(semantic, legacy_ready, baseline_ready)

    apps = {item["appId"]: item for item in report["apps"]}
    assert apps["legacy-ready"]["promotion"]["nextLevel"] == "runtime-baseline"
    assert apps["legacy-ready"]["promotion"]["eligible"] is True
    assert apps["baseline-ready"]["promotion"]["nextLevel"] == "semantic-runtime"
    assert apps["baseline-ready"]["promotion"]["eligible"] is True
    assert apps["semantic"]["promotion"]["nextLevel"] is None
    assert apps["semantic"]["promotion"]["currentLevelHealthy"] is True
    assert report["summary"]["promotionReadyAppIds"] == [
        "baseline-ready",
        "legacy-ready",
    ]


def test_loader_failure_is_an_audit_integrity_failure() -> None:
    report = build_report(
        fake_truth(),
        loader_diagnostics=[
            {
                "kind": "domain-adapter",
                "path": "broken-adapter.js",
                "status": "failed",
                "error": {"name": "Error", "message": "boom"},
            }
        ],
    )

    assert report["summary"]["status"] == "fail"
    assert report["summary"]["blockingReasonCount"] == 1
    assert report["auditLevelReasons"][0]["code"] == "audit-authority-load-failed"


def test_markdown_separates_truth_enforcement_and_promotion() -> None:
    report = build_report(fake_truth())
    markdown = audit.render_markdown(report)

    assert "# MCEL repository truth audit" in markdown
    assert "## App truth" in markdown
    assert "## Blocking reasons" in markdown
    assert "## Promotion readiness" in markdown
    assert "McelAppTruthGate" in markdown
    assert "Legacy and unenrolled apps are non-blocking" in markdown


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
def test_real_repository_audit_loads_canonical_registries(tmp_path: Path) -> None:
    runtime_evidence = tmp_path / "empty-runtime-evidence.json"
    runtime_evidence.write_text(
        json.dumps(
            {
                "schema": "mcel-runtime-flog-report-v2",
                "version": "mcel-runtime-flog-v2",
                "generatedAt": "2026-07-27T10:00:00Z",
                "results": [],
            }
        ),
        encoding="utf-8",
    )
    acceptance_evidence = tmp_path / "empty-acceptance-evidence.json"
    acceptance_evidence.write_text(
        json.dumps(
            {
                "schema": "mcel-acceptance-evidence-report-v1",
                "version": "mcel-acceptance-evidence-v1",
                "generatedAt": "2026-07-27T10:00:00Z",
                "results": [],
            }
        ),
        encoding="utf-8",
    )
    completed = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--now",
            "2026-07-27T12:00:00Z",
            "--runtime-evidence",
            str(runtime_evidence),
            "--acceptance-evidence",
            str(acceptance_evidence),
            "--output-dir",
            str(tmp_path),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=45,
    )

    assert completed.returncode == 0, completed.stderr
    assert "apps: 22" in completed.stdout
    assert "blocking_apps: 0" in completed.stdout

    report_path = tmp_path / "mcel-repository-truth-audit.json"
    markdown_path = tmp_path / "mcel-repository-truth-audit.md"
    assert report_path.exists()
    assert markdown_path.exists()

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["schema"] == "mcel-repository-truth-audit-v1"
    assert report["summary"]["appCount"] == 22
    assert report["summary"]["declaredLevelCounts"] == {
        "legacy": 5,
        "runtime-baseline": 11,
        "semantic-runtime": 6,
    }
    assert report["summary"]["promotionReadyAppIds"] == []
    assert report["authorities"] == {
        "requirementsRegistry": True,
        "domainAdapterRegistry": True,
        "appSurfaceRegistry": True,
        "appTruthGate": True,
    }
    core_paths = [
        item["path"] for item in report["sourceInventory"]["coreAuthorities"]
    ]
    assert "main_computer/web/applications/scripts/mcel-epistemic-status.js" in core_paths
    assert "main_computer/web/applications/scripts/mcel-observation-bundle.js" in core_paths
    assert "main_computer/web/applications/scripts/mcel-semantic-adapter-toolkit.js" in core_paths

    adapter_paths = [
        item["path"] for item in report["sourceInventory"]["domainAdapters"]
    ]
    assert "main_computer/web/applications/scripts/code-editor-semantic-adapter.js" not in adapter_paths
    assert "main_computer/web/applications/scripts/git-tools-semantic-adapter.js" in adapter_paths


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
def test_check_can_require_fresh_runtime_without_calling_missing_evidence_broken() -> None:
    completed = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--now",
            "2026-07-27T12:00:00Z",
            "--no-write",
            "--check",
            "--require-fresh-runtime",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=45,
    )

    assert completed.returncode == 1
    assert "status: fail" in completed.stdout
    assert "blocking_apps: 17" in completed.stdout


def test_explicit_missing_evidence_is_an_operator_error(tmp_path: Path) -> None:
    missing = tmp_path / "missing.json"
    completed = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--runtime-evidence",
            str(missing),
            "--no-write",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=45,
    )

    assert completed.returncode == 2
    assert "runtime evidence file does not exist" in completed.stderr


def test_latest_runtime_evidence_selects_newest_schema_matching_report(tmp_path: Path) -> None:
    root = tmp_path / "runtime" / "reports" / "flog"
    root.mkdir(parents=True)
    older = root / "older.json"
    newer = root / "nested" / "newer.json"
    newer.parent.mkdir()
    newest_partial = root / "apps" / "mcel-lab" / "partial.json"
    newest_partial.parent.mkdir(parents=True)
    ignored = root / "not-flog.json"

    older.write_text(
        json.dumps(
            {
                "schema": "mcel-runtime-flog-report-v2",
                "generatedAt": "2026-07-27T10:00:00Z",
            }
        ),
        encoding="utf-8",
    )
    newer.write_text(
        json.dumps(
            {
                "schema": "mcel-runtime-flog-report-v2",
                "generatedAt": "2026-07-27T11:00:00Z",
            }
        ),
        encoding="utf-8",
    )
    newest_partial.write_text(
        json.dumps(
            {
                "schema": "mcel-runtime-flog-report-v2",
                "generatedAt": "2026-07-27T13:00:00Z",
                "evidenceScope": {
                    "schema": "mcel-evidence-scope-v1",
                    "kind": "app-scoped",
                    "canonical": False,
                    "selectedApps": ["mcel-lab"],
                },
            }
        ),
        encoding="utf-8",
    )
    ignored.write_text(
        json.dumps(
            {
                "schema": "mcel-repository-truth-audit-v1",
                "generatedAt": "2026-07-27T12:00:00Z",
            }
        ),
        encoding="utf-8",
    )

    selected = audit.discover_latest_evidence_path(
        repo=tmp_path,
        search_root=Path("runtime/reports/flog"),
        label="runtime",
    )

    assert selected == newer


def test_mismatched_repository_evidence_is_an_integrity_failure() -> None:
    truth = fake_truth()
    report = audit.build_audit_report(
        truth_snapshot=fake_snapshot(truth),
        loader_diagnostics=[],
        authorities={},
        source_inventory_data={},
        runtime_metadata={
            "present": True,
            "path": "runtime.json",
            "repositoryBinding": {
                "status": "mismatch",
                "exact": False,
                "currentFingerprint": "current",
                "evidenceFingerprint": "old",
            },
        },
        acceptance_metadata={
            "present": False,
            "path": "acceptance.json",
            "repositoryBinding": {"status": "absent", "exact": False},
        },
        repository_provenance={"fingerprint": "current"},
        check=True,
        require_fresh_runtime=False,
        require_acceptance=False,
        require_repo_match=False,
        max_evidence_age_hours=168,
    )

    assert report["summary"]["status"] == "fail"
    assert report["auditLevelReasons"][0]["code"] == "audit-evidence-repository-mismatch"


def test_required_repository_match_rejects_unbound_evidence() -> None:
    truth = fake_truth()
    report = audit.build_audit_report(
        truth_snapshot=fake_snapshot(truth),
        loader_diagnostics=[],
        authorities={},
        source_inventory_data={},
        runtime_metadata={
            "present": True,
            "path": "runtime.json",
            "repositoryBinding": {"status": "unbound", "exact": False},
        },
        acceptance_metadata={
            "present": False,
            "path": "acceptance.json",
            "repositoryBinding": {"status": "absent", "exact": False},
        },
        repository_provenance={"fingerprint": "current"},
        check=True,
        require_fresh_runtime=False,
        require_acceptance=False,
        require_repo_match=True,
        max_evidence_age_hours=168,
    )

    assert report["summary"]["status"] == "fail"
    assert report["auditLevelReasons"][0]["code"] == "audit-evidence-repository-unbound"


def test_mismatched_evidence_is_not_forwarded_to_truth_gate() -> None:
    evidence = audit.EvidenceInput(
        value={"schema": "mcel-runtime-flog-report-v2"},
        metadata={"present": True},
    )

    assert audit.truth_eligible_evidence(evidence, {"status": "mismatch"}) is None
    assert audit.truth_eligible_evidence(evidence, {"status": "exact"}) == evidence.value


def test_release_gate_enables_complete_evidence_policy() -> None:
    args = audit.parse_args(["--release-gate", "--no-write"])
    assert args.release_gate is True
    assert args.latest_runtime_evidence is False
    assert args.latest_acceptance_evidence is False

    source = SCRIPT.read_text(encoding="utf-8")
    assert "release_gate = bool" in source
    assert "require_repo_match = bool" in source



def test_partial_evidence_has_distinct_release_gate_reason() -> None:
    truth = fake_truth(runtime_present=False, runtime_proven=False)
    report = audit.build_audit_report(
        truth_snapshot=fake_snapshot(truth),
        loader_diagnostics=[],
        authorities={},
        source_inventory_data={},
        runtime_metadata={
            "present": True,
            "path": "runtime/reports/flog/mcel-runtime/apps/mcel-lab/report.json",
            "selection": "explicit",
            "repositoryBinding": {"status": "exact", "exact": True},
            "evidenceScope": {
                "status": "partial",
                "kind": "app-scoped",
                "canonical": False,
                "selectedApps": ["mcel-lab"],
            },
            "freshness": {"status": "fresh", "fresh": True, "ageHours": 1},
        },
        acceptance_metadata={
            "present": False,
            "path": "acceptance.json",
            "repositoryBinding": {"status": "absent", "exact": False},
            "evidenceScope": {"status": "missing", "canonical": False},
        },
        repository_provenance={"fingerprint": "current"},
        check=True,
        require_fresh_runtime=True,
        require_acceptance=False,
        require_repo_match=True,
        max_evidence_age_hours=168,
    )

    assert report["summary"]["evidenceInputStatuses"]["runtime"] == "partial"
    assert report["auditLevelReasons"][0]["code"] == (
        "audit-runtime-evidence-partial-scope"
    )


def test_missing_canonical_evidence_has_distinct_reason() -> None:
    report = build_report(
        fake_truth(runtime_present=False, runtime_proven=False),
        require_fresh_runtime=True,
    )

    codes = [item["code"] for item in report["auditLevelReasons"]]
    assert "audit-canonical-runtime-evidence-missing" in codes
    assert report["summary"]["evidenceInputStatuses"]["runtime"] == (
        "missing-canonical"
    )


def test_stale_runtime_evidence_has_distinct_reason() -> None:
    truth = fake_truth(
        runtime_present=True,
        runtime_fresh=False,
        runtime_proven=False,
    )
    report = audit.build_audit_report(
        truth_snapshot=fake_snapshot(truth),
        loader_diagnostics=[],
        authorities={},
        source_inventory_data={},
        runtime_metadata={
            "present": True,
            "path": "runtime.json",
            "selection": "default",
            "repositoryBinding": {"status": "exact", "exact": True},
            "evidenceScope": {
                "status": "canonical",
                "kind": "canonical",
                "canonical": True,
            },
            "freshness": {"status": "stale", "fresh": False, "ageHours": 200},
        },
        acceptance_metadata={
            "present": False,
            "path": "acceptance.json",
            "repositoryBinding": {"status": "absent", "exact": False},
            "evidenceScope": {"status": "missing", "canonical": False},
        },
        repository_provenance={"fingerprint": "current"},
        check=True,
        require_fresh_runtime=True,
        require_acceptance=False,
        require_repo_match=True,
        max_evidence_age_hours=168,
    )

    assert report["summary"]["evidenceInputStatuses"]["runtime"] == "stale"
    assert report["auditLevelReasons"][0]["code"] == "audit-runtime-evidence-stale"


def test_partial_evidence_is_not_forwarded_to_truth_gate() -> None:
    evidence = audit.EvidenceInput(
        value={"schema": "mcel-runtime-flog-report-v2"},
        metadata={
            "present": True,
            "evidenceScope": {"status": "partial", "canonical": False},
        },
    )

    assert audit.truth_eligible_evidence(
        evidence,
        {"status": "exact"},
    ) is None


# RC05B10D7: reuse the existing native admission fixture and real truth bridge.
# These are synthetic source-bound witnesses, not live acceptance certificates.
from test_flog_mcel_runtime_smoke import native_admission_inputs  # noqa: F401,E402


@pytest.fixture
def scoped_reports(native_admission_inputs, tmp_path):
    from copy import deepcopy
    from main_computer import flog_mcel_runtime_smoke as flog, mcel_acceptance_runner as runner
    _, _, _, runtime, acceptance, _ = deepcopy(native_admission_inputs)
    trial = runtime['trials'][0]
    trial['classification'] = flog.classify_diagnosis(
        trial['diagnosis'], conformance_required=True, required_layer_ids=flog.BASELINE_LAYER_IDS)
    scenarios = flog.build_scenarios(ROOT, apps=['calculator'])
    runtime['results'] = [flog.trial_result_summary(trial)]
    runtime['evidenceScope'] = flog.build_evidence_scope(scenarios=scenarios, selected_apps=['calculator'])
    acceptance['evidenceScope'] = runner.build_evidence_scope(
        selected_apps=['calculator'], covered_apps=['calculator'], all_apps=['calculator', 'worker'])
    provenance = audit.build_repository_provenance(ROOT)
    for report, schema in ((runtime, 'mcel-runtime-flog-report-v2'),
                           (acceptance, 'mcel-acceptance-evidence-report-v1')):
        report.update(schema=schema, repositoryProvenance=provenance, generatedAt='2026-12-11T00:00:00Z')
    def write():
        paths = [tmp_path / 'runtime.json', tmp_path / 'acceptance.json']
        for path, report in zip(paths, (runtime, acceptance)):
            path.write_text(json.dumps(report), encoding='utf-8')
        return paths
    return runtime, acceptance, write


def scoped_args(paths, *extra):
    return audit.parse_args(['--app', 'calculator', '--now', '2026-12-11T01:00:00Z',
                             '--runtime-evidence', str(paths[0]), '--acceptance-evidence', str(paths[1]),
                             *extra])


@pytest.mark.skipif(shutil.which('node') is None, reason='Node.js unavailable')
def test_application_qualification_uses_real_native_oracle_and_truth_gate(scoped_reports, tmp_path):
    runtime, acceptance, write = scoped_reports
    # A canonical aggregate can have unrelated failures without blocking this app.
    runtime['results'].append({'app': 'worker', 'status': 'fail'})
    acceptance['results'].append({'appId': 'worker', 'status': 'fail', 'passed': False})
    paths = write()
    report = audit.run_audit(scoped_args(paths), repo=ROOT)
    assert report['summary']['status'] == 'pass', (report['auditLevelReasons'], report['apps'], report['nativeOperationalProofs'])
    assert report['schema'] == audit.APPLICATION_REPORT_SCHEMA
    assert report['configuration']['check'] is True
    assert report['configuration']['releaseCertificationEligible'] is False
    assert report['truthSnapshot']['appIds'] == ['calculator']
    assert report['summary']['semanticRuntimeProvenCount'] == 1
    assert report['nativeOperationalProofs']['calculator']['status'] == 'admitted'
    assert report['evidenceInputs']['runtime']['evidenceScope']['canonical'] is False
    assert 'portableCertification' not in report
    canonical = tmp_path / 'mcel-repository-truth-audit.json'
    canonical.write_text('untouched', encoding='utf-8')
    outputs = audit.write_report_files(report, tmp_path)
    assert Path(outputs['json']) == tmp_path / 'apps/calculator/mcel-application-truth-audit.json'
    assert canonical.read_text() == 'untouched'
    # Same evidence is inadmissible to the existing release path.
    release = audit.run_audit(audit.parse_args(['--release-gate', '--now', '2026-12-11T01:00:00Z',
        '--runtime-evidence', str(paths[0]), '--acceptance-evidence', str(paths[1])]), repo=ROOT)
    assert release['summary']['status'] == 'fail'
    assert release['summary']['appCount'] == 20
    assert release['retiredApplications'] == ['git-tools', 'website-builder']
    assert not set(release['truthSnapshot']['appIds']) & set(release['retiredApplications'])
    assert release['nativeOperationalProofs'] == {}
    codes = {reason['code'] for reason in release['auditLevelReasons']}
    assert 'audit-acceptance-evidence-partial-scope' in codes
    assert 'audit-runtime-evidence-partial-scope' not in codes
    assert release['evidenceInputs']['runtime']['selection'] == 'release-excluded'


@pytest.mark.parametrize('defect,label,reason', [
    ('wrong-app', 'runtime', 'application-not-covered'),
    ('scenario', 'runtime', 'incomplete-scenario-scope'),
    ('missing-trial', 'runtime', 'incomplete-or-failed-runtime-scenarios'),
    ('duplicate-result', 'runtime', 'incomplete-or-failed-runtime-scenarios'),
    ('failed-runtime', 'runtime', 'incomplete-or-failed-runtime-scenarios'),
    ('mount-only', 'runtime', 'incomplete-or-failed-runtime-scenarios'),
    ('stale', 'runtime', 'freshness-required'),
    ('undated', 'runtime', 'freshness-required'),
    ('stale', 'acceptance', 'freshness-required'),
    ('undated', 'acceptance', 'freshness-required'),
    ('mismatch', 'acceptance', 'repository-not-exact'),
    ('missing-contract', 'acceptance', 'incomplete-or-failed-acceptance-contracts'),
    ('skipped', 'acceptance', 'incomplete-or-failed-acceptance-contracts'),
    ('failed-contract', 'acceptance', 'incomplete-or-failed-acceptance-contracts'),
])
def test_application_evidence_fails_closed(scoped_reports, defect, label, reason):
    from main_computer import flog_mcel_runtime_smoke as flog
    runtime, acceptance, write = scoped_reports
    report = runtime if label == 'runtime' else acceptance
    if defect == 'wrong-app': report['evidenceScope']['coveredApps'] = ['worker']
    elif defect == 'scenario': report['evidenceScope']['coveredScenarioIds'] = []
    elif defect == 'missing-trial': report['trials'] = []
    elif defect == 'duplicate-result': report['results'].append(report['results'][0])
    elif defect == 'failed-runtime': report['results'][0]['status'] = 'fail'
    elif defect == 'mount-only': report['trials'][0]['mountSelfTestsOnly'] = True
    elif defect == 'stale': report['generatedAt'] = '2026-11-01T00:00:00Z'
    elif defect == 'undated': report.pop('generatedAt')
    elif defect == 'mismatch': report['repositoryProvenance'] = {**report['repositoryProvenance'], 'fingerprint': '0'*64}
    elif defect == 'missing-contract': report['results'][0]['contracts'].pop()
    elif defect == 'skipped': report['results'][0]['contracts'][0]['stdout'] = '1 passed, 1 skipped in 1s'
    elif defect == 'failed-contract': report['results'][0]['contracts'][0]['status'] = 'fail'
    paths = write()
    path = paths[0] if label == 'runtime' else paths[1]
    evidence = audit.load_evidence(selected_path=path, selection='explicit', explicit=True,
                                   fallback_display_path=path, repo=ROOT, label=label)
    metadata = dict(evidence.metadata)
    # Use actual source comparison; retain the original fixture provenance for the current source.
    metadata['repositoryBinding'] = audit.evidence_binding(evidence, audit.build_repository_provenance(ROOT))
    metadata['freshness'] = audit.evidence_freshness(metadata, now='2026-12-11T01:00:00Z', max_age_hours=168)
    metadata['applicationAdmission'] = audit._application_evidence_admission(
        ROOT, evidence, metadata, 'calculator', flog.build_scenarios(ROOT, apps=['calculator']))
    assert metadata['applicationAdmission']['reason'] == reason
    assert audit.truth_eligible_evidence(audit.EvidenceInput(evidence.value, metadata),
                                       metadata['repositoryBinding'], app_id='calculator') is None


def test_application_discovery_does_not_fall_back_to_older_pass(tmp_path):
    def write(name, timestamp, *, covered, selected, canonical=False):
        path = tmp_path / name
        path.write_text(json.dumps({'schema': 'mcel-runtime-flog-report-v2', 'generatedAt': timestamp,
            'evidenceScope': {'schema': 'mcel-evidence-scope-v1', 'kind': 'canonical' if canonical else 'app-scoped',
                              'canonical': canonical, 'coveredApps': covered, 'selectedApps': selected}}))
        return path
    old = write('old.json', '2026-12-10T00:00:00Z', covered=['calculator'], selected=[], canonical=True)
    newer = write('new.json', '2026-12-11T00:00:00Z', covered=[], selected=['calculator'])
    write('unrelated.json', '2026-12-12T00:00:00Z', covered=['worker'], selected=['worker'])
    assert audit.discover_latest_evidence_path(repo=tmp_path, search_root=tmp_path, label='runtime', app_id='calculator') == newer
    assert audit.discover_latest_evidence_path(repo=tmp_path, search_root=tmp_path, label='runtime') == old


@pytest.mark.parametrize('extra', ['--release-gate', '--require-portable-certification', '--require-portable-promotion'])
def test_application_qualification_rejects_release_flags(extra):
    with pytest.raises(audit.McelTruthAuditError, match='cannot be combined'):
        audit.run_audit(audit.parse_args(['--app', 'calculator', extra]), repo=ROOT)


@pytest.mark.parametrize('app_id', ['not-a-real-app', '../calculator'])
def test_application_qualification_rejects_unknown_app(app_id):
    with pytest.raises(audit.McelTruthAuditError, match='Noncanonical or retired'):
        audit.run_audit(audit.parse_args(['--app', app_id]), repo=ROOT)


def test_application_qualification_requires_semantic_proof():
    result = audit.app_enforcement(fake_truth(), require_fresh_runtime=True, require_acceptance=True, qualification=True)
    assert result['blocking'] is True
    assert 'audit-application-semantic-runtime-not-proven' in result['reasonCodes']


def test_release_retirement_projection_preserves_active_truth_and_counts():
    from main_computer.mcel_application_authority import retired_application_ids
    rows = [fake_truth('calculator'), fake_truth('git-tools', blocking_code='retired'),
            fake_truth('website-builder', blocking_code='retired'),
            fake_truth('worker', blocking_code='active-failure')]
    original = {'apps': rows, 'appIds': [row['appId'] for row in rows], 'appCount': 4,
                'statusCounts': {'blocked': 3, 'runtime-proven': 1},
                'findingCounts': {'retired': 2, 'active-failure': 1}}
    scoped = audit.release_truth_snapshot(original, retired_application_ids())
    assert scoped['apps'] == [rows[0], rows[3]]
    assert scoped['appIds'] == ['calculator', 'worker']
    assert scoped['appCount'] == 2
    assert scoped['statusCounts'] == {'blocked': 1, 'runtime-proven': 1}
    assert scoped['findingCounts'] == {'active-failure': 1}
    assert original['appCount'] == 4
    assert len(original['apps']) == 4


def test_retirement_scope_follows_production_boundaries(monkeypatch):
    from main_computer.mcel_application_authority import retired_application_ids
    from main_computer.revision_service import cutover
    from main_computer import web_studio_retirement
    assert retired_application_ids() == {'git-tools', 'website-builder'}
    monkeypatch.setattr(cutover, 'retired', lambda: False)
    assert retired_application_ids() == {'website-builder'}
    monkeypatch.setattr(web_studio_retirement, 'retired_api', lambda path: False)
    assert not retired_application_ids()


@pytest.mark.parametrize('flog_state', ['missing', 'malformed', 'failed', 'stale', 'partial'])
def test_release_flog_independent_functional_acceptance(tmp_path, monkeypatch, flog_state):
    """Exercise real evidence selection and contract admission, with unrelated
    Node/portable authorities isolated. Never issue a real release certificate."""
    from types import SimpleNamespace
    from main_computer import mcel_acceptance_runner as runner
    from tools import release_application_gate as gate
    block = SimpleNamespace(block_id='demo.acceptance.one', app='demo', status='specified',
                            block_type='mcel-acceptance', fields={}, source_file='demo.md',
                            start_line=1, end_line=2)
    binding = runner.Binding('demo.binding', 'demo', block.block_id, 'pytest', ('tests/test_demo.py',), '')
    monkeypatch.setattr(runner, 'load_requirements_registry', lambda repo: SimpleNamespace(blocks=[block]))
    monkeypatch.setattr(runner, 'load_bindings', lambda *args: ({block.block_id: binding}, {}))
    monkeypatch.setattr(runner, 'load_package_acceptance', lambda *args: ([], {}, {}))
    provenance = {'schema': 'mcel-repository-provenance-v3', 'algorithm': 'sha256-source-path-content-v2',
                  'fingerprint': 'a'*64, 'scope': 'snapshot-mcel-authority-v3', 'selectionMethod': 'snapshot-source-roots'}
    monkeypatch.setattr(audit, 'build_repository_provenance', lambda repo: provenance)
    def bridge(**kwargs):
        assert kwargs['runtime_evidence'] is None
        assert kwargs['browser_bindings'] == {}
        return {'truthSnapshot': fake_snapshot(fake_truth('demo', maturity='semantic-runtime',
                runtime_present=False, runtime_proven=False, semantic_proven=False,
                acceptance_present=kwargs['acceptance_evidence'] is not None)),
                'loaderDiagnostics': [], 'authorities': {}, 'sourceInventory': {}}
    monkeypatch.setattr(audit, 'run_truth_gate', bridge)
    def forbidden_portable(*args, **kwargs):
        pytest.fail('Host release must not invoke standalone portable certification or promotion')
    monkeypatch.setattr(audit, 'apply_portable_certification', forbidden_portable)
    monkeypatch.setattr(audit, 'apply_active_portable_promotion', forbidden_portable)
    receipt = {**runner.contract_identity(block, binding), 'executed': True, 'passed': True,
               'status': 'pass', 'returnCode': 0, 'command': ['python', '-m', 'pytest', *binding.selectors, '-q', '--color=no'],
               'stdout': '1 passed in 0.10s', 'summary': {'passed': 1}, 'testCount': 1}
    acceptance = {'schema': runner.REPORT_SCHEMA, 'generatedAt': '2026-12-11T00:00:00Z',
                  'repositoryProvenance': provenance, 'evidenceScope': runner.build_evidence_scope(
                      selected_apps=[], covered_apps=['demo'], all_apps=['demo']),
                  'results': [{'appId':'demo', 'status':'pass', 'passed':True, 'contracts':[receipt]}]}
    path = tmp_path / audit.DEFAULT_ACCEPTANCE_EVIDENCE
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(acceptance), encoding='utf-8')
    runtime = tmp_path / audit.DEFAULT_RUNTIME_EVIDENCE
    runtime.parent.mkdir(parents=True)
    if flog_state != 'missing':
        runtime.write_text('not json' if flog_state == 'malformed' else json.dumps({
            'schema':'mcel-runtime-flog-report-v2', 'generatedAt':'2020-01-01T00:00:00Z' if flog_state == 'stale' else '2026-12-11T00:00:00Z',
            'repositoryProvenance': provenance, 'summary': {'status':'fail'},
            'evidenceScope': {'canonical': flog_state != 'partial'}}), encoding='utf-8')
    args = audit.parse_args(['--release-gate', '--latest-runtime-evidence', '--now', '2026-12-11T01:00:00Z', '--no-write'])
    report = audit.run_audit(args, repo=tmp_path)
    assert report['summary']['status'] == 'pass', report['auditLevelReasons']
    assert report['summary']['evidenceInputStatuses']['runtime'] == 'not-required-for-release'
    assert report['summary']['portableCertificationStatus'] == 'not-required-for-release'
    assert report['configuration']['requirePortableCertification'] is False
    assert report['summary']['runtimeSurfaceProvenCount'] == 0
    assert report['summary']['semanticRuntimeProvenCount'] == 0
    authority = {'status':'PASS','canonicalCount':1,'retiredApplications':report['retiredApplications'],
                 'applications':[{'appId':'demo','declaredMount':'semantic','routeEvidence':{'active':True},'acceptanceBindings':['demo.binding']}]}
    requirements = {'valid':True,'strict_schema_ready':True,'app_contracts':{'demo':{'contract_complete':True}}}
    assert gate.assess(authority, report, requirements)['status'] == 'PASS'
    # A passing aggregate cannot hide an absent, failed, or filtered execution.
    from copy import deepcopy
    for defect in ('missing-contract', 'failed-contract', 'filtered', 'partial', 'stale', 'mismatch'):
        bad = deepcopy(acceptance)
        record = bad['results'][0]['contracts'][0]
        if defect == 'missing-contract':
            bad['results'][0]['contracts'] = []
        elif defect == 'failed-contract':
            record.update(status='fail', passed=False, returnCode=1)
        elif defect == 'filtered':
            record['command'].extend(['-k', 'some_test'])
        elif defect == 'partial':
            bad['evidenceScope'] = runner.build_evidence_scope(
                selected_apps=['demo'], covered_apps=['demo'], all_apps=['demo'])
        elif defect == 'stale':
            bad['generatedAt'] = '2020-01-01T00:00:00Z'
        elif defect == 'mismatch':
            bad['repositoryProvenance']['fingerprint'] = 'b'*64
        path.write_text(json.dumps(bad), encoding='utf-8')
        report = audit.run_audit(args, repo=tmp_path)
        assert report['summary']['status'] == 'fail', defect
        expected = ('audit-release-acceptance-contracts-not-proven'
                    if defect in ('missing-contract', 'failed-contract', 'filtered')
                    else 'audit-release-acceptance-not-admitted')
        assert expected in {r['code'] for r in report['auditLevelReasons']}, defect
        assert gate.assess(authority, report, requirements)['status'] == 'BLOCKED'


@pytest.mark.parametrize('extra', ['--require-fresh-runtime', '--require-portable-promotion', '--require-portable-certification'])
def test_release_and_explicit_runtime_qualification_are_separate(extra):
    with pytest.raises(audit.McelTruthAuditError, match='separately from --release-gate'):
        audit.run_audit(audit.parse_args(['--release-gate', extra]), repo=ROOT)


@pytest.mark.parametrize("app_id", ["email", "slh", "wallet", "worker", "revision-control", "web-studio"])
def test_release_admits_both_package_and_central_contract_records(app_id):
    # Synthetic execution records test the verifier only, never become receipts.
    from main_computer import mcel_acceptance_runner as runner
    registry = runner.load_requirements_registry(ROOT)
    blocks, bindings, _ = runner.discover_acceptance_sources(ROOT, registry)
    records = []
    for block in blocks:
        if block.app != app_id:
            continue
        binding = bindings[block.block_id]
        records.append({**runner.contract_identity(block, binding),
                        "executed": True, "passed": True, "status": "pass",
                        "returnCode": 0, "command": ["python", "-m", "pytest", *binding.selectors, "-q", "--color=no"],
                        "stdout": "1 passed in 0.10s", "summary": {"passed": 1}, "testCount": 1})
    assert records
    if app_id in {"email", "slh", "wallet", "worker"}:
        assert any(record["bindingSource"] == "package" for record in records)
    report = {"results": [{"appId": app_id, "status": "pass", "passed": True, "contracts": records}]}
    assert audit._native_effect_contracts_pass(ROOT, registry, app_id, report)
    records[0]["bindingSourcePath"] = "incorrect-source"
    assert not audit._native_effect_contracts_pass(ROOT, registry, app_id, report)


def test_successors_have_truth_acceptance_counts():
    result = audit.run_truth_gate(repo=ROOT, runtime_evidence=None, acceptance_evidence=None,
                                  now="2026-12-13T00:00:00Z", max_evidence_age_ms=0)
    by_app = {row["appId"]: row for row in result["truthSnapshot"]["apps"]}
    for app_id, expected in (("revision-control", 4), ("web-studio", 5)):
        assert by_app[app_id]["requirements"]["acceptanceContractCount"] == expected
        assert by_app[app_id]["requirements"]["contractComplete"] is True
        assert by_app[app_id]["claims"]["acceptanceProven"] is False
