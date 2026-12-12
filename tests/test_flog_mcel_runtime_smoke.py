from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = REPO_ROOT / "main_computer" / "flog_mcel_runtime_smoke.py"


def load_module():
    spec = importlib.util.spec_from_file_location(
        "flog_mcel_runtime_smoke",
        MODULE_PATH,
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    import sys

    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def flog():
    return load_module()


def passing_diagnosis(app_id: str = "calculator") -> dict:
    return {
        "schema": "mcel-self-diagnosis-report-v2",
        "appId": app_id,
        "contractId": f"{app_id}.contract.default.app-health",
        "mode": "default",
        "verdict": "pass",
        "summary": {"critical": 0, "warning": 0, "info": 18},
        "primarySurface": {
            "expected": f"{app_id}.surface.workspace",
            "usable": True,
            "exactlyOneAuthoritativeSurface": True,
            "host": {"exists": True, "visible": True},
        },
        "findings": [],
        "measurements": {
            "visualIntegrityViolations": [],
            "layoutCollisions": [],
            "contentFitViolations": [],
        },
    }


def passing_app_surface_conformance(app_id: str = "calculator", layer_ids: tuple[str, ...] | None = None) -> dict:
    layers = layer_ids or (
        "runtime-ownership",
        "runtime-visual-fit",
        "diagnostic-no-throw",
    )
    return {
        "contractVersion": "mcel.app-surface-conformance.v1",
        "appId": app_id,
        "status": "pass",
        "valid": True,
        "conformanceRequired": True,
        "requiredLayerIds": list(layers),
        "layers": [
            {
                "id": layer_id,
                "status": "pass",
                "valid": True,
                "finding": f"{layer_id} passed.",
                "detail": {},
            }
            for layer_id in layers
        ],
        "failedLayerIds": [],
        "unavailableLayerIds": [],
        "policyFailedLayerIds": [],
        "policyUnavailableLayerIds": [],
        "diagnosticCodes": [],
        "counts": {"errors": 0, "warnings": 0, "info": 0},
        "diagnostics": [],
    }


def passing_widget_payload(app_id: str = "calculator") -> dict:
    diagnosis = passing_diagnosis(app_id)
    primary = diagnosis["primarySurface"]
    return {
        "schema": "mcel-diagnostics-counter-copy-v4",
        "widgetVersion": "mcel-diagnostics-counter-widget-v4",
        "appId": app_id,
        "contractId": diagnosis["contractId"],
        "route": f"http://127.0.0.1:8765/applications/{app_id}",
        "timestamp": "2026-07-20T00:00:00+00:00",
        "verdict": "pass",
        "rawVerdict": "pass",
        "counts": {"errors": 0, "warnings": 0, "ok": 18},
        "current": {"counts": {"errors": 0, "warnings": 0, "ok": 18}, "issues": []},
        "primarySurface": primary,
        "appSurfaceConformance": passing_app_surface_conformance(app_id),
        "measurements": {
            "visualIntegrityViolations": [],
            "layoutCollisions": [],
            "contentFitViolations": [],
            "appSurfaceConformance": {
                "status": "pass",
                "valid": True,
                "failedLayerIds": [],
                "unavailableLayerIds": [],
            },
        },
        "issues": [],
    }



def passing_app_truth(app_id: str = "calculator") -> dict:
    return {
        "schema": "mcel-app-truth-snapshot-v1",
        "contractVersion": "mcel.app-truth-gate.v1",
        "appId": app_id,
        "generatedAt": "2026-07-27T11:00:00.000Z",
        "overallStatus": "runtime-proven",
        "requirements": {
            "present": True,
            "schemaValid": True,
            "contractComplete": True,
            "acceptanceContractCount": 1,
        },
        "adapter": {
            "registered": True,
            "runtimeCoreReady": True,
            "fullApplicationSemanticReady": False,
        },
        "surface": {
            "registered": True,
            "conformanceRequired": True,
        },
        "evidence": {
            "runtime": {
                "present": True,
                "fresh": True,
                "diagnosisCompleted": True,
                "policyPassed": True,
            },
            "acceptance": {
                "present": False,
                "passed": False,
            },
        },
        "claims": {
            "specified": True,
            "implementationPresent": True,
            "partiallyImplemented": True,
            "runtimeSurfaceProven": True,
            "acceptanceProven": False,
            "semanticRuntimeProven": False,
            "verificationComplete": False,
        },
        "findings": [
            {
                "code": "acceptance-test-missing",
                "severity": "warning",
                "blocking": False,
                "message": "Acceptance evidence is missing.",
                "detail": {"appId": app_id},
            }
        ],
        "findingCodes": ["acceptance-test-missing"],
    }


def passing_app_truth_snapshot(app_id: str = "calculator") -> dict:
    app_truth = passing_app_truth(app_id)
    return {
        "schema": "mcel-app-truth-snapshot-v1",
        "contractVersion": "mcel.app-truth-gate.v1",
        "generatedAt": "2026-07-27T11:00:00.000Z",
        "appCount": 1,
        "appIds": [app_id],
        "statusCounts": {"runtime-proven": 1},
        "findingCounts": {"acceptance-test-missing": 1},
        "apps": [app_truth],
    }


def test_parse_viewport_defaults_to_desktop_baseline(flog):
    assert flog.parse_viewport("") == {"width": 1920, "height": 1200}
    assert flog.parse_viewport("desktop") == {"width": 1920, "height": 1200}
    assert flog.parse_viewport("1600x900") == {"width": 1600, "height": 900}


def test_parse_viewport_rejects_invalid_values(flog):
    with pytest.raises(ValueError):
        flog.parse_viewport("wide")
    with pytest.raises(ValueError):
        flog.parse_viewport("200x100")


def test_build_scenarios_uses_app_surface_registry_required_policies(flog):
    scenarios = flog.build_scenarios(REPO_ROOT)
    by_id = {scenario.id: scenario for scenario in scenarios}

    assert set(by_id) == {f"{app}.default-load" for app in (
        "calculator", "chat-console", "code-editor", "document", "email",
        "file-explorer", "mcel-lab", "onlyoffice", "revision-control", "slh",
        "task-manager", "terminal", "wallet", "web-studio", "worker",
    )}
    assert by_id["document.default-load"].route == "/applications/document"
    assert by_id["code-editor.default-load"].maturity == "semantic-runtime"
    assert by_id["code-editor.default-load"].required_layer_ids == (
        "semantic-surface",
        "layout-grammar",
        "runtime-ownership",
        "runtime-visual-fit",
        "diagnostic-no-throw",
    )
    assert by_id["mcel-lab.default-load"].maturity == "semantic-runtime"
    assert by_id["mcel-lab.default-load"].required_layer_ids == (
        "runtime-ownership",
        "runtime-visual-fit",
        "diagnostic-no-throw",
    )
    assert by_id["document.default-load"].maturity == "runtime-baseline"
    assert by_id["document.default-load"].required_layer_ids == (
        "runtime-ownership",
        "runtime-visual-fit",
        "diagnostic-no-throw",
    )
    assert all(scenario.conformance_required for scenario in scenarios)


def test_build_scenarios_can_filter_by_app_and_scenario(flog):
    scenarios = flog.build_scenarios(
        REPO_ROOT,
        apps=["code-editor", "calculator"],
        scenario_ids=["code-editor.default-load"],
    )

    assert [scenario.id for scenario in scenarios] == ["code-editor.default-load"]


@pytest.mark.parametrize("app", ["git-tools", "website-builder", "layout-builder", "not-an-app"])
def test_build_scenarios_refuses_retired_or_noncanonical_app(flog, app):
    with pytest.raises(ValueError, match="Noncanonical or retired"):
        flog.build_scenarios(REPO_ROOT, apps=[app])
    with pytest.raises(ValueError, match="Unknown scenario"):
        flog.build_scenarios(REPO_ROOT, scenario_ids=[app + ".default-load"])


def test_build_scenarios_rejects_unknown_scenario(flog):
    with pytest.raises(ValueError):
        flog.build_scenarios(REPO_ROOT, scenario_ids=["missing.default-load"])


def test_classify_diagnosis_passes_clean_report(flog):
    result = flog.classify_diagnosis(passing_diagnosis())

    assert result["status"] == "pass"
    assert result["counts"] == {"errors": 0, "warnings": 0, "infos": 18}
    assert result["primarySurface"]["usable"] is True
    assert result["failures"] == []


def test_classify_diagnosis_uses_summary_primary_surface_like_raw_mcel_report(flog):
    diagnosis = passing_diagnosis()
    diagnosis["summary"]["primarySurface"] = diagnosis.pop("primarySurface")

    result = flog.classify_diagnosis(diagnosis)

    assert result["status"] == "pass"
    assert result["primarySurface"]["usable"] is True
    assert result["primarySurface"]["exactlyOneAuthoritativeSurface"] is True


def test_classify_diagnosis_uses_widget_payload_counts_and_primary_surface(flog):
    payload = passing_widget_payload("website-builder")

    result = flog.classify_diagnosis(payload)

    assert result["status"] == "pass"
    assert result["verdict"] == "pass"
    assert result["counts"] == {"errors": 0, "warnings": 0, "infos": 18}
    assert result["primarySurface"]["expected"] == "website-builder.surface.workspace"


def test_compact_widget_payload_keeps_user_visible_diagnostic_shape(flog):
    payload = passing_widget_payload("code-editor")
    payload["measurements"]["hugeDomDump"] = ["not wanted"]

    compact = flog.compact_widget_payload(payload)

    assert compact["schema"] == "mcel-diagnostics-counter-copy-v4"
    assert compact["appId"] == "code-editor"
    assert compact["counts"] == {"errors": 0, "warnings": 0, "ok": 18}
    assert compact["appSurfaceConformance"]["status"] == "pass"
    assert compact["measurements"]["appSurfaceConformance"]["status"] == "pass"
    assert "hugeDomDump" not in compact["measurements"]


def test_classify_diagnosis_fails_on_warning_by_default(flog):
    diagnosis = passing_diagnosis()
    diagnosis["summary"]["warning"] = 1
    diagnosis["findings"] = [
        {
            "severity": "warning",
            "code": "visible-overlay-detected",
            "finding": "Overlay or diagnostic surfaces are visible.",
        }
    ]

    result = flog.classify_diagnosis(diagnosis)

    assert result["status"] == "fail"
    assert any("warning MCEL finding" in item for item in result["failures"])


def test_classify_diagnosis_can_allow_warnings(flog):
    diagnosis = passing_diagnosis()
    diagnosis["summary"]["warning"] = 1

    result = flog.classify_diagnosis(diagnosis, require_zero_warnings=False)

    assert result["status"] == "pass"
    assert result["warnings"]


def test_classify_diagnosis_fails_on_unusable_primary_surface(flog):
    diagnosis = passing_diagnosis()
    diagnosis["primarySurface"]["usable"] = False

    result = flog.classify_diagnosis(diagnosis)

    assert result["status"] == "fail"
    assert any("primary surface" in item for item in result["failures"])


def test_classify_diagnosis_fails_on_visual_integrity_violations(flog):
    diagnosis = passing_diagnosis()
    diagnosis["measurements"]["visualIntegrityViolations"] = [{"code": "overlap"}]

    result = flog.classify_diagnosis(diagnosis)

    assert result["status"] == "fail"
    assert result["visualIntegrityViolationCount"] == 1


def test_classify_diagnosis_fails_missing_required_app_surface_conformance(flog):
    diagnosis = passing_diagnosis("document")

    result = flog.classify_diagnosis(
        diagnosis,
        conformance_required=True,
        required_layer_ids=(
            "semantic-surface",
            "layout-grammar",
            "runtime-ownership",
            "runtime-visual-fit",
            "diagnostic-no-throw",
        ),
    )

    assert result["status"] == "fail"
    assert any("app-surface conformance summary is missing" in item for item in result["failures"])


def test_classify_diagnosis_fails_policy_failed_app_surface_layers(flog):
    diagnosis = passing_diagnosis("document")
    conformance = passing_app_surface_conformance(
        "document",
        (
            "semantic-surface",
            "layout-grammar",
            "runtime-ownership",
            "runtime-visual-fit",
            "diagnostic-no-throw",
        ),
    )
    conformance["status"] = "fail"
    conformance["valid"] = False
    conformance["layers"][1]["status"] = "fail"
    conformance["layers"][1]["valid"] = False
    conformance["failedLayerIds"] = ["layout-grammar"]
    conformance["policyFailedLayerIds"] = ["layout-grammar"]
    diagnosis["appSurfaceConformance"] = conformance
    diagnosis["measurements"]["appSurfaceConformance"] = {
        "status": "fail",
        "valid": False,
        "failedLayerIds": ["layout-grammar"],
        "unavailableLayerIds": [],
    }

    result = flog.classify_diagnosis(
        diagnosis,
        conformance_required=True,
        required_layer_ids=tuple(conformance["requiredLayerIds"]),
    )

    assert result["status"] == "fail"
    assert "app-surface layer failed: layout-grammar" in result["failures"]
    assert result["appSurfaceConformance"]["status"] == "fail"


def test_classify_diagnosis_respects_runtime_baseline_policy_scope(flog):
    diagnosis = passing_diagnosis("code-editor")
    conformance = passing_app_surface_conformance("code-editor")
    conformance["layers"] = [
        {
            "id": "semantic-surface",
            "status": "unavailable",
            "valid": False,
            "finding": "Static semantic extraction is not required for this runtime-policy smoke.",
            "detail": {},
        },
        {
            "id": "layout-grammar",
            "status": "unavailable",
            "valid": False,
            "finding": "Static layout extraction is not required for this runtime-policy smoke.",
            "detail": {},
        },
        *conformance["layers"],
    ]
    conformance["unavailableLayerIds"] = ["semantic-surface", "layout-grammar"]
    conformance["policyUnavailableLayerIds"] = []
    diagnosis["appSurfaceConformance"] = conformance

    result = flog.classify_diagnosis(
        diagnosis,
        conformance_required=True,
        required_layer_ids=(
            "runtime-ownership",
            "runtime-visual-fit",
            "diagnostic-no-throw",
        ),
    )

    assert result["status"] == "pass"
    assert result["failures"] == []
    assert result["appSurfacePolicyScope"]["status"] == "pass"
    assert result["appSurfacePolicyScope"]["nonRequiredUnavailableLayerIds"] == [
        "semantic-surface",
        "layout-grammar",
    ]


def test_classify_diagnosis_does_not_promote_non_policy_static_failures(flog):
    diagnosis = passing_diagnosis("website-builder")
    conformance = passing_app_surface_conformance("website-builder")
    conformance["layers"] = [
        {
            "id": "semantic-surface",
            "status": "fail",
            "valid": False,
            "finding": "Static semantic extraction is not required for this runtime-baseline smoke.",
            "detail": {},
        },
        {
            "id": "layout-grammar",
            "status": "fail",
            "valid": False,
            "finding": "Static layout extraction is not required for this runtime-baseline smoke.",
            "detail": {},
        },
        *conformance["layers"],
    ]
    conformance["failedLayerIds"] = ["semantic-surface", "layout-grammar"]
    conformance["policyFailedLayerIds"] = []
    diagnosis["appSurfaceConformance"] = conformance

    result = flog.classify_diagnosis(
        diagnosis,
        conformance_required=True,
        required_layer_ids=(
            "runtime-ownership",
            "runtime-visual-fit",
            "diagnostic-no-throw",
        ),
    )

    assert result["status"] == "pass"
    assert result["failures"] == []
    assert result["appSurfacePolicyScope"]["status"] == "pass"
    assert result["appSurfacePolicyScope"]["failedLayerIds"] == []
    assert result["appSurfacePolicyScope"]["nonRequiredFailedLayerIds"] == [
        "semantic-surface",
        "layout-grammar",
    ]


def test_classify_diagnosis_fails_on_content_fit_violations(flog):
    diagnosis = passing_diagnosis("document")
    diagnosis["measurements"]["contentFitViolations"] = [{"code": "header-clipped"}]

    result = flog.classify_diagnosis(diagnosis)

    assert result["status"] == "fail"
    assert result["contentFitViolationCount"] == 1


def test_compact_diagnosis_keeps_contract_evidence_without_huge_dump(flog):
    diagnosis = passing_diagnosis("website-builder")
    diagnosis["appSurfaceConformance"] = passing_app_surface_conformance("website-builder")
    diagnosis["measurements"]["hugeDomDump"] = ["not wanted"]

    compact = flog.compact_diagnosis(diagnosis)

    assert compact["appId"] == "website-builder"
    assert compact["contractId"] == "website-builder.contract.default.app-health"
    assert compact["appSurfaceConformance"]["status"] == "pass"
    assert compact["measurements"]["appSurfaceConformance"]["status"] == "pass"
    assert "hugeDomDump" not in compact["measurements"]


def test_diagnostic_event_from_trial_uses_shared_event_schema(flog):
    trial = {
        "scenarioId": "calculator.default-load",
        "app": "calculator",
        "route": "/applications/calculator",
        "finishedAt": "2026-07-20T00:00:00+00:00",
        "diagnosis": {
            "contractId": "calculator.contract.default.app-health",
            "verdict": "pass",
            "findings": [],
            "measurements": {"visualIntegrityViolations": []},
        },
        "widgetPayload": passing_widget_payload("calculator"),
        "classification": {
            "status": "pass",
            "counts": {"errors": 0, "warnings": 0, "infos": 18},
            "primarySurface": {"usable": True},
            "appSurfaceConformance": passing_app_surface_conformance("calculator"),
        },
        "appTruth": passing_app_truth("calculator"),
    }

    event = flog.diagnostic_event_from_trial(trial)

    assert event["schema"] == "mcel-diagnostic-event-v1"
    assert event["source"] == "mcel-runtime-flog"
    assert event["appId"] == "calculator"
    assert event["counts"]["errors"] == 0
    assert event["counts"]["ok"] == 18
    assert event["rawVerdict"] == "pass"
    assert event["primarySurface"]["usable"] is True
    assert event["appSurfaceConformance"]["status"] == "pass"
    assert event["appSurfacePolicyScope"]["status"] == "pass"
    assert event["appTruth"]["overallStatus"] == "runtime-proven"
    assert event["appTruth"]["claims"]["semanticRuntimeProven"] is False


def test_report_summary_and_markdown(flog):
    scenario = flog.scenario_for_app("calculator")
    diagnosis = passing_diagnosis("calculator")
    diagnosis["appSurfaceConformance"] = passing_app_surface_conformance("calculator")
    trial = {
        "scenarioId": scenario.id,
        "app": scenario.app,
        "route": scenario.route,
        "appSurfacePolicy": scenario.to_dict()["appSurfacePolicy"],
        "classification": flog.classify_diagnosis(
            diagnosis,
            conformance_required=scenario.conformance_required,
            required_layer_ids=scenario.required_layer_ids,
        ),
    }
    report = flog.build_report(
        repo=REPO_ROOT,
        base_url="http://127.0.0.1:8765",
        scenarios=[scenario],
        trials=[trial],
        viewport={"width": 1920, "height": 1200},
    )

    assert report["kind"] == "mcel.flog.runtime-contracts.report"
    assert report["viewport"] == {"width": 1920, "height": 1200}
    assert report["summary"]["status"] == "pass"
    assert report["source"]["scenarioSource"] == "mcel-app-surface-registry-conformance-required-active-canonical-routes-with-route-overrides"
    assert report["results"][0]["scenarioId"] == "calculator.default-load"
    assert report["results"][0]["status"] == "pass"
    assert report["results"][0]["appSurfaceConformance"]["status"] == "pass"
    assert report["results"][0]["appSurfacePolicyScope"]["status"] == "pass"

    markdown = flog.render_markdown(report)

    assert "# MCEL Runtime FLOG Report" in markdown
    assert "calculator.default-load" in markdown
    assert "1920x1200" in markdown
    assert "window.MCEL.diagnose" in markdown


def test_report_marks_non_required_layer_noise_without_failing_policy(flog):
    scenario = flog.scenario_for_app("website-builder")
    diagnosis = passing_diagnosis("website-builder")
    conformance = passing_app_surface_conformance("website-builder")
    conformance["layers"] = [
        {
            "id": "semantic-surface",
            "status": "fail",
            "valid": False,
            "finding": "Website Builder static extraction is not required for runtime-baseline.",
            "detail": {},
        },
        {
            "id": "layout-grammar",
            "status": "fail",
            "valid": False,
            "finding": "Website Builder static layout is not required for runtime-baseline.",
            "detail": {},
        },
        *conformance["layers"],
    ]
    conformance["failedLayerIds"] = ["semantic-surface", "layout-grammar"]
    conformance["policyFailedLayerIds"] = []
    diagnosis["appSurfaceConformance"] = conformance
    classification = flog.classify_diagnosis(
        diagnosis,
        conformance_required=scenario.conformance_required,
        required_layer_ids=scenario.required_layer_ids,
    )
    trial = {
        "scenarioId": scenario.id,
        "app": scenario.app,
        "route": scenario.route,
        "appSurfacePolicy": scenario.to_dict()["appSurfacePolicy"],
        "diagnosis": flog.compact_diagnosis(diagnosis),
        "classification": classification,
    }
    report = flog.build_report(
        repo=REPO_ROOT,
        base_url="http://127.0.0.1:8765",
        scenarios=[scenario],
        trials=[trial],
        viewport={"width": 1920, "height": 1200},
    )

    result = report["results"][0]
    assert result["status"] == "pass"
    assert result["appSurfacePolicyScope"]["status"] == "pass"
    assert result["appSurfacePolicyScope"]["nonRequiredFailedLayerIds"] == [
        "semantic-surface",
        "layout-grammar",
    ]

    markdown = flog.render_markdown(report)
    assert "| website-builder.default-load | website-builder | pass" in markdown
    assert "non-required failed layers: semantic-surface, layout-grammar" in markdown


def test_report_results_surface_failed_visual_evidence(flog):
    scenario = flog.scenario_for_app("mcel-lab")
    diagnosis = passing_diagnosis("mcel-lab")
    diagnosis["verdict"] = "fail"
    diagnosis["summary"]["critical"] = 1
    diagnosis["findings"] = [
        {
            "severity": "critical",
            "code": "visual-integrity-violation",
            "finding": "Rendered semantic surfaces collide.",
        }
    ]
    diagnosis["measurements"]["visualIntegrityViolations"] = [
        {
            "type": "readable-text-outside-owner",
            "owner": {"selector": "details.mcel-lab-work-context"},
        }
    ]

    trial = {
        "scenarioId": scenario.id,
        "app": scenario.app,
        "route": scenario.route,
        "diagnosis": flog.compact_diagnosis(diagnosis),
        "classification": flog.classify_diagnosis(diagnosis),
    }
    report = flog.build_report(
        repo=REPO_ROOT,
        base_url="http://127.0.0.1:8765",
        scenarios=[scenario],
        trials=[trial],
        viewport={"width": 1920, "height": 1200},
    )

    assert report["summary"]["status"] == "fail"
    assert report["results"][0]["status"] == "fail"
    assert report["results"][0]["issueEvidence"][0]["code"] == "visual-integrity-violation"
    assert report["results"][0]["visualIntegrityViolations"][0]["type"] == "readable-text-outside-owner"

    markdown = flog.render_markdown(report)
    assert "Failed scenario evidence" in markdown
    assert "visual-integrity-violation" in markdown
    assert "details.mcel-lab-work-context" in markdown


def test_app_truth_runtime_evidence_from_trial_preserves_timestamp_and_policy(flog):
    scenario = flog.scenario_for_app("calculator")
    trial = {
        "scenarioId": scenario.id,
        "app": scenario.app,
        "route": scenario.route,
        "finishedAt": "2026-07-27T11:00:00+00:00",
        "classification": {
            "status": "pass",
            "counts": {"errors": 0, "warnings": 0, "infos": 18},
            "primarySurface": {"usable": True},
            "appSurfaceConformance": passing_app_surface_conformance("calculator"),
            "appSurfacePolicyScope": {
                "status": "pass",
                "failedLayerIds": [],
                "unavailableLayerIds": [],
            },
            "requiredLayerIds": [
                "runtime-ownership",
                "runtime-visual-fit",
                "diagnostic-no-throw",
            ],
            "failures": [],
            "warnings": [],
        },
    }

    evidence = flog.app_truth_runtime_evidence_from_trial(trial)

    assert evidence["appId"] == "calculator"
    assert evidence["app"] == "calculator"
    assert evidence["finishedAt"] == "2026-07-27T11:00:00+00:00"
    assert evidence["generatedAt"] == "2026-07-27T11:00:00+00:00"
    assert evidence["appSurfacePolicyScope"]["status"] == "pass"


def test_report_attaches_gate_truth_without_changing_surface_verdict(flog):
    scenario = flog.scenario_for_app("calculator")
    app_truth = passing_app_truth("calculator")
    truth_snapshot = passing_app_truth_snapshot("calculator")
    trial = {
        "scenarioId": scenario.id,
        "app": scenario.app,
        "route": scenario.route,
        "finishedAt": "2026-07-27T11:00:00+00:00",
        "appSurfacePolicy": scenario.to_dict()["appSurfacePolicy"],
        "classification": {
            "status": "pass",
            "counts": {"errors": 0, "warnings": 0, "infos": 18},
            "primarySurface": {"usable": True},
            "appSurfaceConformance": passing_app_surface_conformance("calculator"),
            "appSurfacePolicyScope": {"status": "pass"},
            "requiredLayerIds": list(scenario.required_layer_ids),
            "failures": [],
            "warnings": [],
        },
        "appTruthAvailable": True,
        "appTruth": app_truth,
        "appTruthSnapshot": truth_snapshot,
    }

    report = flog.build_report(
        repo=REPO_ROOT,
        base_url="http://127.0.0.1:8765",
        scenarios=[scenario],
        trials=[trial],
        viewport={"width": 1920, "height": 1200},
    )

    assert report["summary"]["status"] == "pass"
    assert report["summary"]["truthStatusCounts"] == {"runtime-proven": 1}
    assert report["repositoryProvenance"]["schema"] == "mcel-repository-provenance-v3"
    assert report["repositoryProvenance"]["algorithm"] == "sha256-source-path-content-v2"
    assert report["repositoryProvenance"]["fingerprint"]
    assert report["repositoryProvenance"]["selectionMethod"] in {
        "git-tracked-and-unignored",
        "snapshot-source-roots",
    }
    assert report["summary"]["runtimeSurfaceProvenCount"] == 1
    assert report["summary"]["semanticRuntimeProvenCount"] == 0
    assert report["summary"]["truthFindingCounts"] == {"acceptance-test-missing": 1}
    assert report["results"][0]["appTruth"]["overallStatus"] == "runtime-proven"
    assert report["appTruthSnapshot"] == truth_snapshot
    assert report["source"]["truthSource"] == (
        "window.McelAppTruthGate evaluateAppTruth/buildTruthSnapshot"
    )

    markdown = flog.render_markdown(report)
    assert "Repository fingerprint scope:" in markdown
    assert "Repository selection method:" in markdown
    assert "## App truth" in markdown
    assert "| calculator | runtime-proven | yes | no | no | acceptance-test-missing |" in markdown
    assert "Truth findings do not rewrite the FLOG surface verdict" in markdown
    assert "truth gate keeps requirements, adapter, acceptance, and semantic readiness" in markdown


def test_latest_app_truth_snapshot_uses_last_gate_built_snapshot(flog):
    first = passing_app_truth_snapshot("calculator")
    second = passing_app_truth_snapshot("code-editor")
    trials = [
        {"appTruthSnapshot": first},
        {"appTruthSnapshot": {}},
        {"appTruthSnapshot": second},
    ]

    assert flog.latest_app_truth_snapshot(trials) == second
    assert flog.latest_app_truth_snapshot([{"appTruthSnapshot": {}}]) == {}




def test_filtered_runtime_output_defaults_to_scoped_directory(flog):
    scenarios = flog.build_scenarios(REPO_ROOT, apps=["mcel-lab"])
    scope = flog.build_evidence_scope(
        scenarios=scenarios,
        selected_apps=["mcel-lab"],
    )

    assert scope["kind"] == "app-scoped"
    assert scope["canonical"] is False
    assert flog.resolve_output_dir(
        requested_output_dir=None,
        evidence_scope=scope,
        overwrite_canonical=False,
    ) == flog.DEFAULT_OUTPUT_DIR / "apps" / "mcel-lab"


def test_filtered_runtime_output_requires_explicit_canonical_overwrite(flog):
    scenarios = flog.build_scenarios(REPO_ROOT, apps=["mcel-lab"])
    scope = flog.build_evidence_scope(
        scenarios=scenarios,
        selected_apps=["mcel-lab"],
    )

    with pytest.raises(ValueError, match="--overwrite-canonical"):
        flog.resolve_output_dir(
            requested_output_dir=flog.DEFAULT_OUTPUT_DIR,
            evidence_scope=scope,
            overwrite_canonical=False,
        )
    with pytest.raises(ValueError, match="--overwrite-canonical"):
        flog.resolve_output_dir(
            requested_output_dir=(REPO_ROOT / flog.DEFAULT_OUTPUT_DIR).resolve(),
            evidence_scope=scope,
            overwrite_canonical=False,
            repo=REPO_ROOT,
        )

    assert flog.resolve_output_dir(
        requested_output_dir=None,
        evidence_scope=scope,
        overwrite_canonical=True,
    ) == flog.DEFAULT_OUTPUT_DIR


def test_unfiltered_runtime_scope_remains_canonical(flog):
    scenarios = flog.build_scenarios(REPO_ROOT)
    scope = flog.build_evidence_scope(scenarios=scenarios)

    assert scope["kind"] == "canonical"
    assert scope["canonical"] is True
    assert flog.resolve_output_dir(
        requested_output_dir=None,
        evidence_scope=scope,
        overwrite_canonical=False,
    ) == flog.DEFAULT_OUTPUT_DIR


def test_binding_source_attestation_refuses_missing_and_mismatched_browser_source(flog, tmp_path):
    scripts = tmp_path / 'main_computer/web/applications/scripts'
    scripts.mkdir(parents=True)
    (scripts / flog.BINDING_REGISTRY_SOURCE).write_text('const registry = 1;', encoding='utf8')
    (scripts / flog.BINDING_ADAPTER_SOURCES['file-explorer']).write_text('const adapter = 2;', encoding='utf8')

    class Page:
        def __init__(self, matched): self.matched = matched
        def evaluate(self, script, sources):
            return {name: self.matched for name in sources}

    assert flog.attest_browser_adapter_source(Page(True), 'file-explorer', tmp_path)['status'] == 'exact'
    result = flog.attest_browser_adapter_source(Page(False), 'file-explorer', tmp_path)
    assert result['status'] == 'blocked'
    assert result['reason'] == 'served-binding-source-mismatch'
    assert len(result['missingSources']) == 2
    (scripts / flog.BINDING_REGISTRY_SOURCE).unlink()
    assert flog.attest_browser_adapter_source(Page(True), 'file-explorer', tmp_path)['status'] == 'blocked'


def test_runtime_progress_reports_failed_readiness_and_continues(flog, monkeypatch, capsys):
    import sys
    import time
    from contextlib import nullcontext
    from types import ModuleType, SimpleNamespace

    calls = []

    class Page:
        url = "http://127.0.0.1:8765/applications/calculator"

        def goto(self, url, *, wait_until, timeout):
            calls.append(("navigate", url, wait_until, timeout))
            self.url = url
            return SimpleNamespace(status=200)

        def wait_for_function(self, expression, *, arg, timeout):
            calls.append(("readiness", expression, timeout))
            time.sleep(0.03)
            raise TimeoutError("fixture readiness timeout")

        def close(self):
            calls.append(("close-page",))

    context = SimpleNamespace(new_page=Page, close=lambda: calls.append(("close-context",)))
    browser = SimpleNamespace(new_context=lambda **kwargs: context, close=lambda: calls.append(("close-browser",)))
    api = ModuleType("playwright.sync_api")
    api.sync_playwright = lambda: nullcontext(SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kwargs: browser)))
    monkeypatch.setitem(sys.modules, "playwright", ModuleType("playwright"))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", api)
    monkeypatch.setattr(flog, "PROGRESS_INTERVAL_SECONDS", 0.005)
    scenarios = [flog.scenario_for_app(app) for app in ("calculator", "document")]
    trials = flog.run_browser_scenarios(scenarios, base_url="http://127.0.0.1:9876", timeout_ms=15000, progress_stream=sys.stdout)
    output = capsys.readouterr().out
    assert "SCENARIO 1/2 calculator.default-load PHASE wait-diagnostics-widget" in output
    assert "RUNNING phase=wait-diagnostics-widget" in output
    assert "NAVIGATION http=200" in output
    assert "ERROR TimeoutError: fixture readiness timeout" in output
    assert "SCENARIO 2/2 document.default-load RESULT status=fail" in output
    assert "BROWSER CLEANUP END" in output
    assert [trial["classification"]["status"] for trial in trials] == ["fail", "fail"]
    assert [trial["classification"]["failures"] for trial in trials] == [["TimeoutError: fixture readiness timeout"]] * 2
    assert sum(call[0] == "readiness" for call in calls) == 2
    assert all(call[-1] == 15000 for call in calls if call[0] in ("readiness", "navigate"))
    assert calls[-2:] == [("close-context",), ("close-browser",)]


@pytest.mark.parametrize("json_mode", [False, True])
def test_cli_progress_preserves_json_stdout(flog, monkeypatch, capsys, tmp_path, json_mode):
    import json
    import sys

    def fake_run(scenarios, **kwargs):
        assert kwargs["progress_stream"] is (sys.stderr if json_mode else sys.stdout)
        assert kwargs["base_url"] == flog.mcel_functional_auth.ORIGIN
        flog._progress(kwargs["progress_stream"], "FIXTURE")
        return []

    monkeypatch.setattr(flog, "run_browser_scenarios", fake_run)
    monkeypatch.setattr(flog, "build_report", lambda **kwargs: {
        "baseUrl": "http://127.0.0.1:8765", "summary": {"status": "pass", "scenarioCount": 0, "statusCounts": {}},
        "evidenceScope": {"kind": "app-scoped"},
    })
    monkeypatch.setattr(flog, "write_report_files", lambda *args: {"json": "fixture.json", "markdown": "fixture.md"})
    args = ["--app", "calculator", "--output-dir", str(tmp_path)] + (["--json"] if json_mode else [])
    assert flog.main(args) == 0
    captured = capsys.readouterr()
    progress = captured.err if json_mode else captured.out
    assert "MCEL FLOG PLAN scenarios=1" in progress
    assert "MCEL FLOG FIXTURE" in progress
    assert "MCEL FLOG REPORT BUILD / SOURCE PROVENANCE END" in progress
    assert "MCEL FLOG REPORT WRITE END" in progress
    if json_mode:
        assert json.loads(captured.out)["summary"]["status"] == "pass"
    else:
        assert "status: pass" in captured.out


@pytest.mark.parametrize("requested_base", ["http://127.0.0.1:8765", "https://dev.main-computer.localhost:8875"])
@pytest.mark.parametrize("http_status, final_path, failure", [
    (401, None, "NAVIGATION_HTTP_401"),
    (410, None, "NAVIGATION_HTTP_410"),
    (None, None, "NAVIGATION_HTTP_NO_RESPONSE"),
    (200, "/login", "NAVIGATION_TARGET_MISMATCH"),
])
def test_authenticated_runtime_navigation_refuses_before_readiness(flog, monkeypatch, requested_base, http_status, final_path, failure):
    import sys
    from contextlib import nullcontext
    from types import ModuleType, SimpleNamespace

    calls = []
    origin = flog.mcel_functional_auth.ORIGIN
    class Page:
        def on(self, event, handler):
            assert event == "response"
        def goto(self, url, **kwargs):
            calls.append(("goto", url))
            self.url = origin + final_path if final_path else url
            return None if http_status is None else SimpleNamespace(status=http_status)
        def wait_for_function(self, *args, **kwargs):
            pytest.fail("Unsuccessful navigation must not wait for readiness")
        def close(self):
            calls.append(("page-close",))

    ctx = SimpleNamespace(new_page=Page, close=lambda: calls.append(("session-close",)))
    browser = SimpleNamespace(close=lambda: calls.append(("browser-close",)))
    def admit(b, base, **options):
        assert b is browser
        assert base.rstrip("/") == origin
        assert options == {"viewport": flog.DEFAULT_VIEWPORT}
        calls.append(("authenticated-admission",))
        return ctx
    monkeypatch.setattr(flog.mcel_functional_auth, "new_context", admit)
    api = ModuleType("playwright.sync_api")
    api.sync_playwright = lambda: nullcontext(SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kwargs: browser)))
    monkeypatch.setitem(sys.modules, "playwright", ModuleType("playwright"))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", api)
    trials = flog.run_browser_scenarios([flog.scenario_for_app("calculator")], base_url=requested_base)
    assert calls == [("authenticated-admission",), ("goto", origin + "/applications/calculator"),
                     ("page-close",), ("session-close",), ("browser-close",)]
    assert trials[0]["classification"]["status"] == "fail"
    assert trials[0]["navigation"]["httpStatus"] == http_status
    assert trials[0]["classification"]["failures"] == ["RuntimeError: " + failure]


@pytest.mark.parametrize("failure_phase", ["admission", "revocation"])
def test_runtime_auth_failure_closes_browser_and_aborts(flog, monkeypatch, failure_phase):
    import sys
    from contextlib import nullcontext
    from types import ModuleType, SimpleNamespace
    calls = []
    browser = SimpleNamespace(close=lambda: calls.append("browser-close"))
    def failure():
        raise flog.mcel_functional_auth.SmokeFailure(failure_phase + "-failed")
    def admit(*args, **kwargs):
        if failure_phase == "admission":
            failure()
        return SimpleNamespace(close=failure)
    monkeypatch.setattr(flog.mcel_functional_auth, "new_context", admit)
    api = ModuleType("playwright.sync_api")
    api.sync_playwright = lambda: nullcontext(SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kwargs: browser)))
    monkeypatch.setitem(sys.modules, "playwright", ModuleType("playwright"))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", api)
    with pytest.raises(flog.mcel_functional_auth.SmokeFailure, match=failure_phase + "-failed"):
        flog.run_browser_scenarios([], base_url=flog.mcel_functional_auth.ORIGIN)
    assert calls == ["browser-close"]


def test_cli_admission_failure_cannot_write_success_report(flog, monkeypatch, capsys, tmp_path):
    def fail(*args, **kwargs):
        raise flog.mcel_functional_auth.SmokeFailure("authenticate-failed")
    monkeypatch.setattr(flog, "run_browser_scenarios", fail)
    monkeypatch.setattr(flog, "write_report_files", lambda *args: pytest.fail("Report must not be written"))
    assert flog.main(["--app", "calculator", "--allow-fail", "--output-dir", str(tmp_path)]) == 2
    assert "RUN ABORTED SmokeFailure: authenticate-failed; no new report written" in capsys.readouterr().out


@pytest.mark.parametrize("mount_only", [False, True])
@pytest.mark.parametrize("child_status,child_suffix,foreign_frame,expected_failure", [
    (200, "?mcel-shell-child=1", False, None),
    (401, "?mcel-shell-child=1", False, "NATIVE_CHILD_NAVIGATION_NOT_VERIFIED"),
    (200, "?mcel-shell-child=0", False, "NATIVE_CHILD_NAVIGATION_NOT_VERIFIED"),
    (200, "?mcel-shell-child=1", True, "NATIVE_CHILD_NAVIGATION_NOT_VERIFIED"),
])
def test_canonical_runtime_uses_only_active_native_child(flog, monkeypatch, child_status, child_suffix, foreign_frame, expected_failure, mount_only):
    import sys
    from contextlib import nullcontext
    from types import ModuleType, SimpleNamespace

    origin = flog.mcel_functional_auth.ORIGIN
    url = origin + '/applications/calculator'
    calls = []
    diagnosis = passing_diagnosis()
    scenario = flog.scenario_for_app('calculator', startup_wait_ms=0)
    diagnosis['appSurfaceConformance'] = passing_app_surface_conformance(layer_ids=scenario.required_layer_ids)

    class Frame:
        def wait_for_function(self, script, *, arg, timeout):
            calls.append(('child-wait', arg))
            if isinstance(arg, str):
                assert script == flog.DIAGNOSTICS_WIDGET_READY
        def evaluate(self, script, arg=None):
            if arg is None:
                return {'width': 1840, 'height': 1150, 'timeOrigin': 42}
            assert arg['appId'] == 'calculator'
            assert 'if (legacy && !nativeMounted) legacyRaw = window.MCEL.diagnose' in script
            calls.append(('child-diagnose', arg['appId']))
            return {'diagnosis': diagnosis, 'widgetPayload': diagnosis,
                    'widgetPayloadAvailable': True, 'widgetStatusAvailable': True,
                    'diagnosisInterface': 'mounted-widget', 'mountSelfTestsOnly': mount_only}
    frame = Frame()
    frame.url = url
    class Page:
        def on(self, event, handler):
            assert event == 'response'
            self.handler = handler
        def goto(self, address, **kwargs):
            self.url = address
            self.handler(SimpleNamespace(url=url + child_suffix, status=child_status, body=lambda: b"native-child-response",
                request=SimpleNamespace(frame=object() if foreign_frame else frame, is_navigation_request=lambda: True)))
            return SimpleNamespace(status=200)
        def wait_for_function(self, script, *, arg, timeout):
            assert 'canonicalPromoted === true' in script
            calls.append(('shell-wait', arg))
        def locator(self, selector):
            assert selector == '#mcel-shell-frame'
            return SimpleNamespace(element_handle=lambda **kwargs: SimpleNamespace(content_frame=lambda: frame))
        def evaluate(self, *args):
            pytest.fail('Application evidence must never be collected from the shell')
        def close(self): calls.append(('page-close',))
    ctx = SimpleNamespace(new_page=Page, close=lambda: calls.append(('context-close',)))
    browser = SimpleNamespace(close=lambda: calls.append(('browser-close',)))
    monkeypatch.setattr(flog.mcel_functional_auth, 'new_context', lambda *args, **kwargs: ctx)
    monkeypatch.setattr(flog, 'attest_browser_adapter_source', lambda surface, app: {'status': 'exact'} if surface is frame else pytest.fail('Wrong source document'))
    api = ModuleType('playwright.sync_api')
    api.sync_playwright = lambda: nullcontext(SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kwargs: browser)))
    monkeypatch.setitem(sys.modules, 'playwright', ModuleType('playwright'))
    monkeypatch.setitem(sys.modules, 'playwright.sync_api', api)
    trials = flog.run_browser_scenarios([scenario], base_url=origin,
        trial_probe=lambda surface, scenario: {'child': surface is frame})
    trial = trials[0]
    assert trial['classification']['status'] == ('fail' if expected_failure or mount_only else 'pass')
    assert calls[-3:] == [('page-close',), ('context-close',), ('browser-close',)]
    if expected_failure:
        assert trial['classification']['failures'] == ['RuntimeError: ' + expected_failure]
        assert ('child-diagnose', 'calculator') not in calls
    else:
        assert trial['childNavigation']['viewport'] == {'width': 1840, 'height': 1150}
        assert trial['childNavigation']['httpStatus'] == 200
        import hashlib
        assert trial['childNavigation']['documentSource'] == {'status': 'observed', 'sha256': hashlib.sha256(b'native-child-response').hexdigest(), 'bytes': 21}
        assert trial['childNavigation']['documentTimeOrigin'] == 42
        assert trial['diagnosisInterface'] == 'mounted-widget'
        assert trial['supplementalEvidence'] == {'child': True}
        assert ('mount self-tests alone do not prove the full runtime contract' in trial['classification']['failures']) is mount_only


@pytest.mark.parametrize('interface,report_app,mount_only,expected', [
    ('mounted-widget', 'calculator', False, 'pass'),
    ('mounted-widget', 'calculator', True, 'fail'),
    ('legacy-api-and-widget', 'calculator', False, 'pass'),
    ('mounted-widget', 'document', False, 'refused'),
    ('mounted-widget', None, False, 'refused'),
])
def test_browser_diagnosis_expression_supports_native_widget_without_legacy_facade(flog, interface, report_app, mount_only, expected):
    import ast
    import json
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('Node.js is required for evaluating the exact browser evidence expression')
    expressions = [n.value for n in ast.walk(ast.parse(MODULE_PATH.read_text(encoding='utf8')))
                   if isinstance(n, ast.Constant) and isinstance(n.value, str)
                   and n.value.startswith('({appId, priorEvidence}) =>')]
    assert len(expressions) == 1
    report = {**passing_diagnosis(report_app or 'calculator'), 'mountSelfTestsOnly': mount_only} if report_app else None
    fixture = {'report': report, 'legacy': interface == 'legacy-api-and-widget'}
    script = '''const input = JSON.parse(process.argv[1]);
const report = input.report;
let truthStatus = null;
global.window = {
  MCELDiagnosticsCounterWidget: {refresh: () => ({report,counts:{},history:{}}),
    _private:{compactPayload:r=>r}},
  McelAppTruthGate: {evaluateAppTruth:(id,{runtimeEvidence})=>({status:runtimeEvidence.at(-1).status}),
    buildTruthSnapshot:({runtimeEvidence})=>({schema:'fixture',status:runtimeEvidence.at(-1).status})}
};
if (input.legacy) window.MCEL = {diagnose:()=>report};
try {const result = ('''+expressions[0]+''')({appId:'calculator',priorEvidence:[]});
console.log(JSON.stringify({status:result.appTruth.status,interface:result.diagnosisInterface,raw:result.diagnosis.appId}));}
catch(e) { console.log(JSON.stringify({status:'refused',error:String(e.message)})); }'''
    completed = subprocess.run([node, '-e', script, json.dumps(fixture)], capture_output=True, text=True, check=True, timeout=10)
    result = json.loads(completed.stdout)
    assert result['status'] == expected
    if expected == 'refused':
        assert result['error'] == 'NATIVE_APP_DIAGNOSTIC_REPORT_MISSING_OR_MISMATCHED'
    else:
        assert result['interface'] == interface
        assert result['raw'] == 'calculator'


@pytest.mark.parametrize('app_id', ['calculator', 'wallet'])
def test_native_surface_full_evidence_on_explicit_refresh(flog, app_id):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from main_computer.mcel_calculator_expanded_host import render_expanded_page
    from main_computer.mcel_wallet_application import render_wallet_page
    html = render_expanded_page(promoted=True) if app_id == 'calculator' else render_wallet_page()
    shim = """<script>for(const k of ['localStorage','sessionStorage']){
      const m=new Map();Object.defineProperty(window,k,{value:{getItem:k=>m.get(k)??null,
      setItem:(k,v)=>m.set(k,String(v)),removeItem:k=>m.delete(k),clear:()=>m.clear()}})}</script>"""
    layers = ['semantic-surface', 'layout-grammar', 'runtime-ownership',
              'runtime-visual-fit', 'diagnostic-no-throw']
    with sync_playwright() as pw:
        browser, _ = launch_semantic_browser(pw)
        try:
            page = browser.new_page(viewport={'width': 1920, 'height': 1200})
            page.route('**/*', lambda route: route.abort())
            page.set_content(html.replace('<head>', '<head>'+shim, 1), wait_until='load')
            widget = page.locator(f'[data-mcel-diagnostics-counter="{app_id}"]')
            widget.wait_for(state='attached')
            if app_id == 'wallet':
                assert page.evaluate('id=>MCELDiagnosticsCounterWidget.getStatus(id).report.mountSelfTestsOnly', app_id)
                assert widget.evaluate('el=>!el.__mcelDiagnosticsInterval')
            def collect():
                return page.evaluate('''id=>{const s=MCELDiagnosticsCounterWidget.refresh(id);
                  return {report:s.report,payload:MCELDiagnosticsCounterWidget._private.compactPayload(s.report,s.counts,s.history)};}''', app_id)
            def classify(result):
                return flog.classify_diagnosis(result['payload'], conformance_required=True, required_layer_ids=layers)
            # Exercise the actual FLOG browser expression against the same
            # native document, not a stub truth evaluator or invented evidence.
            import ast
            expressions = [n.value for n in ast.walk(ast.parse(MODULE_PATH.read_text(encoding='utf8')))
                           if isinstance(n, ast.Constant) and isinstance(n.value, str)
                           and n.value.startswith('({appId, priorEvidence}) =>')]
            assert len(expressions) == 1
            truth = page.evaluate(expressions[0], {'appId': app_id, 'priorEvidence': []})
            assert truth['nativeMount']['schema'] == 'mcel.operational-mount.v1'
            assert truth['nativeMount']['appId'] == app_id
            assert truth['nativeMount']['rootCount'] == 1
            assert truth['nativeMount']['status'] == 'mounted'
            assert truth['nativeMount']['documentTimeOrigin'] > 0
            assert flog.classify_diagnosis(flog.compact_diagnosis(truth['diagnosis']), conformance_required=True, required_layer_ids=layers)['status'] == 'pass'
            assert truth['appTruthAvailable'], truth['appTruthError']
            assert truth['appTruthError'] == ''
            assert truth['appTruth']['appId'] == app_id
            assert truth['appTruth']['requirements']['present'] is True
            assert truth['appTruth']['requirements']['schemaValid'] is True
            assert truth['appTruth']['surface']['registered'] is True
            assert truth['appTruth']['claims']['runtimeSurfaceProven'] is True
            assert truth['appTruth']['evidence']['acceptance']['present'] is False
            assert truth['appTruth']['claims']['semanticRuntimeProven'] is False
            assert truth['appTruthSnapshot']['schema'] == 'mcel-app-truth-snapshot-v1'
            assert next(a for a in truth['appTruthSnapshot']['apps'] if a['appId'] == app_id)['claims'] == truth['appTruth']['claims']
            result = collect()
            report = result['report']
            native = report['measurements']['nativeSurface']
            assert report['nativeSurfaceEvidence'] is True
            assert native['declaredRegionCount'] == native['observedRegionCount'] > 0
            assert native['declaredNodeCount'] == native['observedNodeCount'] > 0
            assert report['summary']['primarySurface']['exactlyOneAuthoritativeSurface'] is True
            assert classify(result)['status'] == 'pass', classify(result)
            if app_id == 'wallet':
                assert widget.evaluate('el=>!el.__mcelDiagnosticsInterval')
            else:
                page.evaluate('''()=>{const root=document.querySelector('[data-mcel-semantic-operational]');
                  const duplicate=root.querySelector('[data-mcel-region]').cloneNode(false);
                  duplicate.id='test-duplicate-region';root.append(duplicate)}''')
                result = collect()
                assert result['report']['measurements']['nativeSurface']['semanticErrors']
                assert classify(result)['status'] == 'fail'
                failed_truth = page.evaluate(expressions[0], {'appId': app_id, 'priorEvidence': []})
                assert failed_truth['appTruthAvailable']
                assert failed_truth['appTruth']['claims']['runtimeSurfaceProven'] is False
                assert failed_truth['appTruth']['claims']['semanticRuntimeProven'] is False
                page.evaluate('''()=>{document.querySelector('#test-duplicate-region').remove();
                  document.querySelector('[data-mcel-node]').remove()}''')
                result = collect()
                assert result['report']['measurements']['nativeSurface']['observedNodeCount'] < native['declaredNodeCount']
                assert classify(result)['status'] == 'fail'
        finally:
            browser.close()


@pytest.fixture(scope="module")
def native_admission_inputs():
    """Synthetic reports exercise admission, not certify the live installation."""
    import hashlib
    from main_computer import mcel_acceptance_runner as runner
    from main_computer import flog_mcel_runtime_smoke as flog
    from main_computer.mcel_calculator_expanded_host import compile_expanded, render_expanded_page
    from tools.mcel_functional_auth import ORIGIN
    ir = compile_expanded(REPO_ROOT)
    html = render_expanded_page(REPO_ROOT, promoted=True)
    data = html.encode('utf8')
    registry = runner.load_requirements_registry(REPO_ROOT)
    bindings, _ = runner.load_bindings(runner.DEFAULT_BINDINGS, REPO_ROOT)
    records = []
    for block in runner.acceptance_contracts(registry):
        if block.app != 'calculator':
            continue
        binding = bindings[block.block_id]
        selectors = list(binding.selectors)
        records.append(dict(appId='calculator', contractId=block.block_id,
            bindingId=binding.binding_id, bindingSourcePath=binding.source_path,
            bindingSource=binding.source_kind, declaredSelectors=list(binding.declared_selectors),
            declarationStatus=block.status, enforceable=True, executed=True, status='pass', passed=True,
            returnCode=0, selectors=selectors, command=['python', '-m', 'pytest', *selectors, '-q', '--color=no'],
            testCount=2, stdout='2 passed in 1.00s', summary={'passed': 2}))
    acceptance = {'results': [runner.app_result('calculator', records)]}
    diagnosis = passing_diagnosis()
    diagnosis['appSurfaceConformance'] = passing_app_surface_conformance(layer_ids=flog.BASELINE_LAYER_IDS)
    nodes = len(ir['surfaces'][0]['nodes'])
    diagnosis['measurements']['nativeSurface'] = dict(schema='mcel.native-surface-evidence.v1', appId='calculator',
        sourceIrHash=ir['fingerprints']['semantic'], surfaceId=ir['surfaces'][0]['id'], composition='ordinary',
        semanticErrors=[], layoutErrors=[], primaryCount=1, declaredNodeCount=nodes, observedNodeCount=nodes,
        declaredRegionCount=13, observedRegionCount=13)
    runtime = {'trials': [dict(app='calculator', scenarioId='calculator.default-load', route='/applications/calculator',
        childNavigation=dict(scope='canonical-shell-child', httpStatus=200,
            url=ORIGIN+'/applications/calculator?mcel-shell-child=1', documentTimeOrigin=42,
            documentSource=dict(status='observed', sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))),
        nativeMount=dict(schema='mcel.operational-mount.v1', appId='calculator', status='mounted', rootCount=1,
                         generation=1, composition='ordinary', documentTimeOrigin=42),
        diagnosis=diagnosis, mountSelfTestsOnly=False, classification={'status':'pass'})]}
    meta = dict(repositoryBinding={'status':'exact'}, freshness={'status':'fresh'}, evidenceScope={'status':'canonical'})
    return ir, html, registry, runtime, acceptance, meta


@pytest.mark.parametrize('defect', [None, 'stale', 'partial', 'source', 'owner', 'missing-node',
                                   'wrong-origin', 'missing-oracle', 'skipped', 'duplicate', 'missing-trial', 'obsolete-intent', 'obsolete-target'])
def test_native_operational_admission_refuses_unproven_claims(native_admission_inputs, monkeypatch, defect):
    from copy import deepcopy
    from main_computer import mcel_truth_audit as audit, mcel_calculator_expanded_host as host
    from main_computer import mcel_acceptance_runner as runner
    ir, html, registry, runtime, acceptance, meta = native_admission_inputs
    runtime, acceptance, meta = deepcopy((runtime, acceptance, meta))
    monkeypatch.setattr(host, 'compile_expanded', lambda repo: ir)
    monkeypatch.setattr(host, 'render_expanded_page', lambda repo, promoted: html)
    monkeypatch.setattr(runner, 'load_requirements_registry', lambda repo: registry)
    trial = runtime['trials'][0]
    records = acceptance['results'][0]['contracts']
    if defect == 'stale': meta['freshness']['status'] = 'stale'
    elif defect == 'partial': meta['evidenceScope']['status'] = 'partial'
    elif defect == 'source': trial['childNavigation']['documentSource']['sha256'] = '0'*64
    elif defect == 'owner': trial['nativeMount']['documentTimeOrigin'] = 43
    elif defect == 'missing-node': trial['diagnosis']['measurements']['nativeSurface']['observedNodeCount'] -= 1
    elif defect == 'wrong-origin': trial['childNavigation']['url'] = 'https://foreign.invalid/applications/calculator?mcel-shell-child=1'
    elif defect == 'missing-oracle':
        for record in records:
            record['selectors'] = [s for s in record['selectors'] if 'functional_parity_frob' not in s]
    elif defect == 'skipped': records[0]['stdout'] = '1 passed, 1 skipped in 1.00s'
    elif defect == 'duplicate': records.append(records[0].copy())
    elif defect == 'missing-trial': runtime['trials'] = []
    if defect in ('obsolete-intent', 'obsolete-target'):
        from dataclasses import replace
        registry = deepcopy(registry)
        for i, block in enumerate(registry.blocks):
            if defect == 'obsolete-intent' and block.block_id == 'calculator.intent.evaluate':
                registry.blocks[i] = replace(block, block_id='calculator.intent.evaluate-expression')
            elif defect == 'obsolete-target' and block.block_id == 'calculator.acceptance.full-semantic-runtime':
                registry.blocks[i] = replace(block, fields={**block.fields, 'target': 'host-bound-full-application-semantic-readiness'})
        monkeypatch.setattr(runner, 'load_requirements_registry', lambda repo: registry)
    proof = audit._native_operational_proofs(REPO_ROOT, runtime, acceptance,
        runtime_metadata=meta, acceptance_metadata=meta)['calculator']
    if defect is None:
        assert proof['nativeEffectsVerified'], proof
        assert proof['status'] == 'admitted'
        assert len(proof['intentIds']) == 7
        assert proof['requiredIntentIds'] == proof['intentIds']
        assert proof['readiness']['runtimeBindingReady'] is True
        assert proof['readiness']['operationalSemanticRuntimeReady'] is True
        bridge = audit.run_truth_gate(repo=REPO_ROOT, runtime_evidence=runtime,
            acceptance_evidence=acceptance, native_operational_proofs={'calculator': proof},
            now='2026-12-11T00:00:00Z', max_evidence_age_ms=3600000)
        truth = next(a for a in bridge['truthSnapshot']['apps'] if a['appId'] == 'calculator')
        assert truth['adapter']['runtimeBindingReady'] is True
        assert truth['adapter']['operationalSemanticRuntimeReady'] is True
    elif defect in ('obsolete-intent', 'obsolete-target'):
        assert proof['status'] == 'requirements-reconciliation-required', proof
        assert proof['readiness']['operationalSemanticRuntimeReady'] is False
    else:
        assert proof['status'] == 'blocked', proof
        assert proof['nativeEffectsVerified'] is False
        assert 'readiness' not in proof
