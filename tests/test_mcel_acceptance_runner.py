from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from main_computer import mcel_acceptance_runner as runner
from main_computer import mcel_truth_audit as audit
from mcel_dsl_authoring_harness import require_package_acceptance_case


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "main_computer" / "mcel_acceptance_runner.py"
CATALOG = ROOT / "main_computer" / "mcel_acceptance_bindings.json"
DOC = ROOT / "pretty_docs" / "mcel-acceptance-evidence.md"
AUDIT_DOC = ROOT / "pretty_docs" / "mcel-repository-truth-audit.md"


@dataclass
class FakeBlock:
    block_id: str
    app: str
    status: str
    fields: dict[str, Any]
    source_file: str = "pretty_docs/demo.md"
    start_line: int = 1
    end_line: int = 10
    block_type: str = "mcel-acceptance"


def binding(contract_id: str = "demo.acceptance.one") -> runner.Binding:
    return runner.Binding(
        binding_id="demo.binding.one",
        app_id="demo",
        contract_id=contract_id,
        runner="pytest",
        selectors=("tests/test_demo.py",),
        notes="",
    )


def test_current_catalog_references_real_requirements_contracts() -> None:
    registry = runner.load_requirements_registry(ROOT)
    contracts = runner.acceptance_contracts(registry)
    bindings, metadata = runner.load_bindings(runner.DEFAULT_BINDINGS, ROOT)

    runner.validate_bindings(contracts, bindings)

    by_id = {block.block_id: block for block in contracts}
    assert metadata["schema"] == runner.BINDING_SCHEMA
    assert metadata["bindingCount"] == len(bindings)
    assert "calculator.acceptance.full-semantic-runtime" in bindings
    assert "calculator.acceptance.layout-inference" in bindings
    assert set(bindings) <= set(by_id)
    assert all(
        str(by_id[contract_id].status).lower() in runner.ENFORCEABLE_STATUSES
        for contract_id in bindings
    )
    assert "calculator.acceptance.no-hidden-mutation" in bindings
    assert bindings["calculator.acceptance.no-hidden-mutation"].selectors == (
        "tests/test_mcel_calculator_acceptance.py",
        "tests/test_mcel_calculator_expanded.py::test_forged_capabilities_and_html_metadata_denied",
        "tests/test_mcel_calculator_semantic_parity_migration.py::test_retired_result_question_port_refuses_legacy_and_forged_requests",
    )
    assert bindings["code-editor.acceptance.canonical-isolated"].selectors == (
        "tests/test_mcel_code_editor_4b12_unification.py",
        "tests/test_mcel_code_editor_functional_parity_frob.py",
        "tests/test_mcel_code_editor_4b3_semantic_workspace.py",
        "tests/test_mcel_code_editor_authorized_write_proof.py",
        "tests/test_mcel_code_editor_write_receipt_validation.py",
        "tests/test_mcel_project_edit_transaction.py",
        "tests/test_mcel_semantic_editor_scm_definition_parity.py::test_studio_source_checks_and_clean_serialization_are_readonly_and_authorized",
    )
    assert bindings["code-editor.acceptance.hosted-core"].selectors == (
        "tests/test_mcel_hosted_signal_cutover_acceptance.py::test_current_code_editor_hosted_core_evidence",
    )
    # Full runtime is conjunctive; neither isolated nor hosted evidence suffices alone.
    full_runtime = "code-editor.acceptance.full-semantic-runtime"
    assert by_id[full_runtime].status == "specified"
    assert bindings[full_runtime].selectors == tuple(dict.fromkeys(
        bindings["code-editor.acceptance.canonical-isolated"].selectors
        + bindings["code-editor.acceptance.hosted-core"].selectors
    ))
    required = by_id[full_runtime].fields["requires"]
    assert any("canonical-isolated and hosted-core" in item for item in required)
    assert any("optional provider execution is separately qualified" in item for item in required)
    assert any("safeguards mandatory" in item for item in required)
    assert not any("MCEL Lab" in item or "Mathics" in item for item in required)
    editor_doc = (ROOT / "pretty_docs/mcel-code-editor-requirements.md").read_text(encoding="utf-8")
    lab_doc = (ROOT / "pretty_docs/mcel-lab-blueprint-studio.md").read_text(encoding="utf-8")
    assert "Live Aider provider execution is optional for both hosted-core and full-runtime" in editor_doc
    assert "Annotation-to-finding validation belongs to this Lab intent" in lab_doc
    assert "structured findings derived from relevant selected-app annotations" in lab_doc
    assert "remains independently unverified" in lab_doc
    assert not ({"git-tools", "website-builder"} & {block.app for block in contracts})
    assert not ({"git-tools", "website-builder"} & {binding.app_id for binding in bindings.values()})
    successor_contracts = {
        "revision-control": {"canonical-isolated", "file-triage", "governed-publication", "recovery-and-retirement"},
        "web-studio": {"canonical-isolated", "website-project-model", "save-preview-revision-boundaries", "publishing-lanes", "blog-runtime-evidence", "packaged-runtime-admission"},
    }
    for app_id, suffixes in successor_contracts.items():
        expected = {f"{app_id}.acceptance.{suffix}" for suffix in suffixes}
        assert {block.block_id for block in contracts if block.app == app_id} == expected
        assert expected <= set(bindings)
    for retired in ("git-tools", "website-builder"):
        historical = (ROOT / f"pretty_docs/mcel-{retired}-requirements.md").read_text(encoding="utf-8")
        assert historical.count("```historical-mcel-acceptance\n") == 5
    assert "mcel-lab.acceptance.semantic-runtime" in bindings
    assert bindings["mcel-lab.acceptance.semantic-runtime"].selectors == (
        "tests/test_mcel_lab_semantic_adapter.py",
    )


def test_planned_contract_is_visible_but_not_due() -> None:
    block = FakeBlock(
        block_id="demo.acceptance.future",
        app="demo",
        status="planned",
        fields={"requires": ["future behavior"]},
    )
    result = runner.contract_result(
        block=block,
        binding=None,
        repo=ROOT,
        extra_pytest_args=(),
        timeout_seconds=10,
        execution_cache={},
    )
    app = runner.app_result("demo", [result])

    assert result["status"] == "not-due"
    assert result["executed"] is False
    assert app["status"] == "pass"
    assert app["enforceableContractCount"] == 0
    assert app["notDueContractCount"] == 1


def test_enforceable_contract_without_binding_is_not_proven() -> None:
    block = FakeBlock(
        block_id="demo.acceptance.required",
        app="demo",
        status="specified",
        fields={"requires": ["current behavior"]},
    )
    result = runner.contract_result(
        block=block,
        binding=None,
        repo=ROOT,
        extra_pytest_args=(),
        timeout_seconds=10,
        execution_cache={},
    )
    app = runner.app_result("demo", [result])

    assert result["status"] == "missing-binding"
    assert result["passed"] is False
    assert app["status"] == "fail"
    assert app["missingBindingContractIds"] == ["demo.acceptance.required"]


def test_pytest_binding_passes_only_after_collecting_a_passing_test(tmp_path: Path) -> None:
    test_file = tmp_path / "tests" / "test_demo.py"
    test_file.parent.mkdir()
    test_file.write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    bound = runner.Binding(
        binding_id="demo.binding",
        app_id="demo",
        contract_id="demo.acceptance",
        runner="pytest",
        selectors=("tests/test_demo.py",),
        notes="",
    )

    result = runner.run_pytest_binding(
        binding=bound,
        repo=tmp_path,
        timeout_seconds=30,
    )

    assert result["status"] == "pass"
    assert result["passed"] is True
    assert result["testCount"] == 1
    assert result["summary"]["passed"] == 1


@pytest.mark.parametrize(
    ("source", "args", "expected_status", "outcome"),
    [
        ("@pytest.mark.skip\ndef test_other(): pass", (), "fail", "skipped"),
        ("@pytest.mark.xfail\ndef test_other(): assert False", (), "fail", "xfailed"),
        ("@pytest.mark.xfail\ndef test_other(): pass", (), "fail", "xpassed"),
        ("def test_other(): assert False", ("-k", "test_ok"), "fail", "deselected"),
        ("def test_other(): assert False", ("-k", "nonexistent"), "fail", "deselected"),
        ("def test_other(): assert False", (), "fail", "failed"),
        ("def test_other(missing_fixture): pass", (), "fail", "errors"),
        ("def test_other(): pass", ("--collect-only", "-s"), "execution-error", None),
        ("def test_other(): pass", ("--invalid-mcel-test-option",), "execution-error", None),
        ("def test_other(): pass", ("-qq",), "execution-error", None),
    ],
)
def test_pytest_binding_refuses_incomplete_evidence(
    tmp_path: Path, source: str, args: tuple[str, ...], expected_status: str, outcome: str | None
) -> None:
    (tmp_path / "test_demo.py").write_text(
        "import pytest\nprint('1 passed')\ndef test_ok(): pass\n" + source + "\n",
        encoding="utf-8",
    )
    bound = runner.Binding("demo.binding", "demo", "demo.acceptance", "pytest", ("test_demo.py",), "")
    result = runner.run_pytest_binding(binding=bound, repo=tmp_path, extra_pytest_args=args, timeout_seconds=30)
    assert result["status"] == expected_status, result
    assert result["passed"] is False
    if outcome:
        assert result["summary"][outcome] > 0


def test_pytest_summary_uses_only_terminal_outcomes() -> None:
    assert runner.parse_pytest_summary("diagnostic: 999 passed\n1 passed, 1 warning in 0.01s\n") == {
        "passed": 1, "warnings": 1,
    }
    assert runner.parse_pytest_summary("1 passed\n2 tests collected in 0.01s\n") == {}
    assert runner.parse_pytest_summary("1 passed in 0.01s\ntrailing non-summary output\n") == {}
    assert runner.parse_pytest_summary("=== 2 passed, 3 deselected in 65.12s (0:01:05) ===\n") == {
        "passed": 2, "deselected": 3,
    }



def test_pytest_summary_preserves_subtest_outcomes() -> None:
    assert runner.parse_pytest_summary(
        "36 failed, 10 passed, 1 skipped, 17 subtests passed in 28.67s"
    ) == {"failed": 36, "passed": 10, "skipped": 1, "subtests_passed": 17}
    assert runner.parse_pytest_summary("1 passed, 1 subtests passed in 0.01s") == {
        "passed": 1, "subtests_passed": 1,
    }
    assert runner.parse_pytest_summary("1 passed, 1 subtests passed, 2 subtests passed in 0.01s") == {}
    assert runner.parse_pytest_summary("1 passed, 2 unknown outcomes in 0.01s") == {}


@pytest.mark.parametrize(
    ("body", "status", "outcome"),
    [
        ("pass", "pass", None),
        ("assert False", "fail", "failed"),
        ("pytest.skip('unexecuted')", "fail", "skipped"),
        ("pytest.xfail('expected failure')", "fail", "xfailed"),
    ],
)
def test_pytest_binding_subtest_evidence(tmp_path: Path, body: str, status: str, outcome: str | None) -> None:
    (tmp_path / "test_demo.py").write_text(
        "import pytest\ndef test_nested(subtests):\n"
        "    with subtests.test(case=1): pass\n"
        f"    with subtests.test(case=2): {body}\n",
        encoding="utf-8",
    )
    bound = runner.Binding("demo.binding", "demo", "demo.acceptance", "pytest", ("test_demo.py",), "")
    result = runner.run_pytest_binding(binding=bound, repo=tmp_path, timeout_seconds=30)
    assert result["status"] == status, result
    assert result["passed"] is (status == "pass")
    assert result["summary"]["subtests_passed"] == (2 if outcome is None else 1)
    if outcome is None:
        assert result["testCount"] == 1
    else:
        assert result["summary"][outcome] > 0
        assert result["testCount"] > 0


def test_subtests_alone_cannot_certify_a_binding(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Even an exit-zero report of nested successes must have a passing test.
    monkeypatch.setattr(runner.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(
        a[0], 0, "2 subtests passed in 0.01s\n", ""
    ))
    bound = runner.Binding("demo.binding", "demo", "demo.acceptance", "pytest", ("test_demo.py",), "")
    result = runner.run_pytest_binding(binding=bound, repo=tmp_path, timeout_seconds=30)
    assert result["status"] == "execution-error"
    assert result["testCount"] == 0


def test_pytest_environment_prepends_resolved_node(tmp_path: Path) -> None:
    bin_dir = tmp_path / "node-bin"
    bin_dir.mkdir()
    node_name = "node.exe" if os.name == "nt" else "node"
    fake_node = bin_dir / node_name
    fake_node.write_text("", encoding="utf-8")
    if os.name != "nt":
        fake_node.chmod(0o755)

    env, resolved = runner.build_pytest_environment(
        base_env={"PATH": ""},
        node_executable=str(fake_node),
    )

    assert resolved == str(fake_node.resolve())
    assert env["MCEL_NODE_EXECUTABLE"] == str(fake_node.resolve())
    assert env["PATH"].split(os.pathsep)[0] == str(bin_dir.resolve())


def test_pytest_binding_does_not_treat_zero_tests_as_pass(tmp_path: Path) -> None:
    test_file = tmp_path / "tests" / "test_empty.py"
    test_file.parent.mkdir()
    test_file.write_text("VALUE = 1\n", encoding="utf-8")
    bound = runner.Binding(
        binding_id="demo.binding",
        app_id="demo",
        contract_id="demo.acceptance",
        runner="pytest",
        selectors=("tests/test_empty.py",),
        notes="",
    )

    result = runner.run_pytest_binding(
        binding=bound,
        repo=tmp_path,
        timeout_seconds=30,
    )

    assert result["status"] == "no-tests"
    assert result["passed"] is False
    assert result["testCount"] == 0


def test_binding_catalog_rejects_path_traversal(tmp_path: Path) -> None:
    catalog = tmp_path / "bindings.json"
    catalog.write_text(
        json.dumps(
            {
                "schema": runner.BINDING_SCHEMA,
                "bindings": [
                    {
                        "id": "bad",
                        "appId": "demo",
                        "acceptanceContractId": "demo.acceptance",
                        "runner": "pytest",
                        "selectors": ["../outside.py"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(runner.McelAcceptanceError, match="Unsafe"):
        runner.load_bindings(catalog, tmp_path)


def test_report_schema_is_accepted_by_truth_audit_discovery(tmp_path: Path) -> None:
    report_dir = tmp_path / "runtime" / "reports" / "mcel-acceptance"
    report_dir.mkdir(parents=True)
    valid = report_dir / "mcel-acceptance-report.json"
    valid.write_text(
        json.dumps(
            {
                "schema": runner.REPORT_SCHEMA,
                "generatedAt": "2026-07-27T12:00:00Z",
                "results": [],
            }
        ),
        encoding="utf-8",
    )
    misleading = report_dir / "other-acceptance-ish.json"
    misleading.write_text(
        json.dumps(
            {
                "schema": "not-an-mcel-acceptance-report",
                "generatedAt": "2027-07-27T12:00:00Z",
            }
        ),
        encoding="utf-8",
    )

    discovered = audit.discover_latest_evidence_path(
        repo=tmp_path,
        search_root=Path("runtime/reports/mcel-acceptance"),
        label="acceptance",
    )

    assert discovered == valid


def test_cli_lists_contracts_without_running_pytest() -> None:
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "--list-contracts"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert "file-explorer.acceptance.read-only-browse-preview" in completed.stdout
    assert "calculator.acceptance.no-hidden-mutation" in completed.stdout
    assert "calculator.acceptance.full-semantic-runtime" in completed.stdout
    assert "calculator.acceptance.layout-inference" in completed.stdout
    assert "calculator.binding.acceptance.full-semantic-runtime" in completed.stdout
    assert "revision-control.acceptance.canonical-isolated" in completed.stdout
    assert "revision-control.binding.acceptance.canonical-isolated" in completed.stdout
    package_contracts, _package_bindings, _metadata = runner.load_package_acceptance(ROOT)
    assert any(block.block_id in completed.stdout for block in package_contracts)


def test_documentation_defines_release_sequence_and_no_overclaim_rules() -> None:
    source = DOC.read_text(encoding="utf-8")
    audit_source = AUDIT_DOC.read_text(encoding="utf-8")

    assert "mcel-acceptance-evidence-report-v1" in source
    assert "mcel-acceptance-bindings-v1" in source
    assert "A passing test file cannot prove an acceptance contract" in source
    assert "missing-binding" in source
    assert "not-due" in source
    assert "python main_computer/mcel_acceptance_runner.py" in audit_source
    assert "python main_computer/mcel_truth_audit.py --release-gate" in audit_source



def test_app_scoped_output_defaults_away_from_canonical_report(tmp_path: Path) -> None:
    scope = runner.build_evidence_scope(
        selected_apps=["mcel-lab"],
        covered_apps=["mcel-lab"],
        all_apps=["calculator", "mcel-lab"],
    )

    output_dir = runner.resolve_output_dir(
        requested_output_dir=None,
        evidence_scope=scope,
        overwrite_canonical=False,
    )
    assert output_dir == runner.DEFAULT_OUTPUT_DIR / "apps" / "mcel-lab"

    canonical = tmp_path / runner.DEFAULT_OUTPUT_DIR / "mcel-acceptance-report.json"
    canonical.parent.mkdir(parents=True)
    canonical.write_text('{"sentinel": "canonical"}\n', encoding="utf-8")
    runner.write_report(
        {
            "schema": runner.REPORT_SCHEMA,
            "evidenceScope": scope,
            "repositoryProvenance": {},
            "summary": {},
            "results": [],
        },
        output_dir,
        tmp_path,
    )

    assert json.loads(canonical.read_text(encoding="utf-8")) == {
        "sentinel": "canonical"
    }
    assert (
        tmp_path
        / runner.DEFAULT_OUTPUT_DIR
        / "apps"
        / "mcel-lab"
        / "mcel-acceptance-report.json"
    ).exists()


def test_app_scoped_output_requires_explicit_canonical_overwrite() -> None:
    scope = runner.build_evidence_scope(
        selected_apps=["mcel-lab"],
        covered_apps=["mcel-lab"],
        all_apps=["calculator", "mcel-lab"],
    )

    with pytest.raises(runner.McelAcceptanceError, match="--overwrite-canonical"):
        runner.resolve_output_dir(
            requested_output_dir=runner.DEFAULT_OUTPUT_DIR,
            evidence_scope=scope,
            overwrite_canonical=False,
        )
    with pytest.raises(runner.McelAcceptanceError, match="--overwrite-canonical"):
        runner.resolve_output_dir(
            requested_output_dir=(ROOT / runner.DEFAULT_OUTPUT_DIR).resolve(),
            evidence_scope=scope,
            overwrite_canonical=False,
            repo=ROOT,
        )

    assert runner.resolve_output_dir(
        requested_output_dir=None,
        evidence_scope=scope,
        overwrite_canonical=True,
    ) == runner.DEFAULT_OUTPUT_DIR


def test_package_local_acceptance_is_discovered_with_package_provenance() -> None:
    contracts, bindings, metadata = runner.load_package_acceptance(ROOT)
    case = require_package_acceptance_case(ROOT)

    assert contracts
    assert bindings
    assert metadata["schema"] == runner.PACKAGE_BINDING_SCHEMA
    assert metadata["packageCount"] == len(metadata["packages"])
    assert metadata["bindingCount"] == len(bindings)
    assert metadata["acceptanceContractCount"] == len(contracts)

    packages_by_app = {item["appId"]: item for item in metadata["packages"]}
    assert case.app_id in packages_by_app

    catalog = runner.build_application_package_catalog(ROOT)
    assert catalog.ok and not catalog.invalid_count
    declared_apps = {record.app_id for record in catalog.packages if record.acceptance_bindings}
    assert set(packages_by_app) == declared_apps
    assert {bound.app_id for bound in bindings.values()} == declared_apps

    # Packages without local bindings can retain centrally bound contracts.
    registry_contracts = runner.acceptance_contracts(runner.load_requirements_registry(ROOT))
    registry_ids = [block.block_id for block in registry_contracts]
    assert len(registry_ids) == len(set(registry_ids))
    assert {block.block_id for block in contracts} <= set(registry_ids)
    assert registry_ids.count("email.acceptance.package") == 1
    assert registry_ids.count("slh.acceptance.canonical-operations") == 1
    central_bindings, _ = runner.load_bindings(runner.DEFAULT_BINDINGS, ROOT)
    calculator_contracts = {block.block_id for block in registry_contracts if block.app == "calculator"}
    assert "calculator" not in packages_by_app
    assert calculator_contracts
    assert calculator_contracts <= set(central_bindings)

    selected_bindings = [
        bound for bound in bindings.values()
        if bound.app_id == case.app_id and bound.source_kind == "package"
    ]
    assert selected_bindings, f"{case.app_id} should expose package-local acceptance bindings"

    for bound in selected_bindings:
        assert bound.source_path == case.record.acceptance_bindings
        assert bound.package_root == case.record.package_root
        assert bound.package_fingerprint == case.record.fingerprint
        assert bound.package_fingerprint.startswith("sha256:")
        assert bound.declared_selectors
        assert bound.selectors
        assert all(selector.startswith(f"{case.record.tests_root}/") for selector in bound.selectors)

    package_metadata = packages_by_app[case.app_id]
    assert package_metadata["packageFingerprint"] == case.record.fingerprint
    assert package_metadata["acceptanceBindings"] == case.record.acceptance_bindings

def test_central_and_package_binding_identity_collision_is_refused() -> None:
    block = FakeBlock(
        block_id="demo.acceptance.one",
        app="demo",
        status="specified",
        fields={"requires": ["demo"]},
    )
    central = binding()
    package = runner.Binding(
        binding_id=central.binding_id,
        app_id="package-demo",
        contract_id="package-demo.acceptance.one",
        runner="pytest",
        selectors=("mcel_apps/package-demo/tests/test_acceptance.py",),
        notes="",
        source_kind="package",
    )
    package_block = FakeBlock(
        block_id="package-demo.acceptance.one",
        app="package-demo",
        status="specified",
        fields={"requires": ["demo"]},
        source_file="mcel_apps/package-demo/requirements.md",
    )

    with pytest.raises(runner.McelAcceptanceError, match="Duplicate acceptance binding ids"):
        runner.combine_acceptance_sources(
            contracts=[block, package_block],
            central_bindings={central.contract_id: central},
            central_metadata={},
            package_bindings={package.contract_id: package},
            package_metadata={},
        )

    from dataclasses import replace

    overlapping = replace(package, binding_id="demo.binding.package", contract_id=central.contract_id)
    with pytest.raises(runner.McelAcceptanceError, match="bound by both central and package sources"):
        runner.combine_acceptance_sources(
            contracts=[block],
            central_bindings={central.contract_id: central},
            central_metadata={},
            package_bindings={overlapping.contract_id: overlapping},
            package_metadata={},
        )
    with pytest.raises(runner.McelAcceptanceError, match="Duplicate acceptance contract ids in registry inventory"):
        runner.combine_acceptance_sources(
            contracts=[block, block],
            central_bindings={},
            central_metadata={},
            package_bindings={},
            package_metadata={},
        )


def test_app_scoped_acceptance_report_carries_package_fingerprint(tmp_path: Path) -> None:
    case = require_package_acceptance_case(ROOT)
    contract_id = f"{case.app_id}.acceptance.generic-package-proof"
    package_fingerprint = case.record.fingerprint
    scope = runner.build_evidence_scope(
        selected_apps=[case.app_id],
        covered_apps=[case.app_id],
        all_apps=[case.app_id],
    )
    report = {
        "schema": runner.REPORT_SCHEMA,
        "evidenceScope": scope,
        "repositoryProvenance": {},
        "summary": {"status": "pass"},
        "applicationPackages": [
            {"appId": case.app_id, "packageFingerprint": package_fingerprint}
        ],
        "results": [
            {
                "appId": case.app_id,
                "status": "pass",
                "passed": True,
                "contracts": [
                    {
                        "contractId": contract_id,
                        "status": "pass",
                        "bindingSource": "package",
                        "packageFingerprint": package_fingerprint,
                    }
                ],
            }
        ],
    }

    runner.write_report(report, tmp_path, ROOT)

    persisted = json.loads((tmp_path / "mcel-acceptance-report.json").read_text(encoding="utf-8"))
    assert persisted["evidenceScope"]["kind"] == "app-scoped"
    assert persisted["applicationPackages"][0]["appId"] == case.app_id
    assert persisted["applicationPackages"][0]["packageFingerprint"] == package_fingerprint
    assert persisted["results"][0]["contracts"][0]["packageFingerprint"] == package_fingerprint



def test_acceptance_progress_preserves_results_and_reuses_binding(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace

    blocks = [
        FakeBlock("demo.acceptance.one", "demo", "specified", {}),
        FakeBlock("demo.acceptance.two", "demo", "specified", {}),
        FakeBlock("demo.acceptance.missing", "demo", "specified", {}),
        FakeBlock("demo.acceptance.future", "demo", "planned", {}),
    ]
    bindings = {block.block_id: binding(block.block_id) for block in blocks[:2]}
    calls = []

    def execute(**kwargs):
        calls.append(kwargs["binding"].contract_id)
        return {"status": "pass", "passed": True, "testCount": 2, "stdout": "2 passed in 0.01s\n"}

    monkeypatch.setattr(runner, "run_pytest_binding", execute)
    monkeypatch.setattr(runner, "build_repository_provenance", lambda repo: {"fingerprint": "fixture"})
    monkeypatch.setattr(runner, "utc_now_iso", lambda: "fixture-time")
    kwargs = dict(repo=tmp_path, registry=SimpleNamespace(summary=lambda: {}, valid=True, strict_schema_ready=True),
                  contracts=blocks, bindings=bindings, binding_metadata={}, selected_apps=set(),
                  extra_pytest_args=(), timeout_seconds=30)
    quiet = runner.build_report(**kwargs)
    assert capsys.readouterr() == ("", "")
    visible = runner.build_report(**kwargs, progress=True)
    out, err = capsys.readouterr()
    assert out == ""
    assert visible == quiet
    assert calls == [blocks[0].block_id, blocks[0].block_id]
    assert visible["summary"]["pytestExecutionCount"] == 1
    assert "PLAN apps=1 contracts=4" in err
    assert "APP 1/1 demo BEGIN" in err
    assert "CONTRACT 1/4 demo.acceptance.one PYTEST selectors=1 timeout=30s" in err
    assert "CONTRACT 2/4 demo.acceptance.two REUSE" in err
    assert "CONTRACT 3/4 demo.acceptance.missing END status=missing-binding" in err
    assert "CONTRACT 4/4 demo.acceptance.future END status=not-due" in err
    assert "APP 1/1 demo END status=fail passed=2/3" in err
    assert "SOURCE PROVENANCE END" in err


def test_progress_heartbeat_stops_on_interrupt(monkeypatch, capsys):
    import threading

    heartbeat = threading.Event()
    original = runner._progress

    def observe(message):
        original(message)
        if "RUNNING" in message:
            heartbeat.set()

    monkeypatch.setattr(runner, "_progress", observe)
    monkeypatch.setattr(runner, "PROGRESS_INTERVAL_SECONDS", 0.01)
    threads_before = set(threading.enumerate())
    with pytest.raises(KeyboardInterrupt):
        with runner._progress_stage("fixture", enabled=True):
            assert heartbeat.wait(3)
            raise KeyboardInterrupt
    out, err = capsys.readouterr()
    assert out == ""
    assert "fixture BEGIN" in err
    assert "fixture RUNNING elapsed=" in err
    assert "fixture INTERRUPTED" in err
    assert not (set(threading.enumerate()) - threads_before)


def test_progress_does_not_change_real_pytest_timeout(tmp_path, monkeypatch, capsys):
    (tmp_path / "test_slow.py").write_text("import time\ndef test_slow(): time.sleep(10)\n", encoding="utf-8")
    bound = runner.Binding("demo.binding", "demo", "demo.acceptance", "pytest", ("test_slow.py",), "")
    monkeypatch.setattr(runner, "PROGRESS_INTERVAL_SECONDS", 0.1)
    with runner._progress_stage("timeout-fixture", enabled=True):
        result = runner.run_pytest_binding(binding=bound, repo=tmp_path, timeout_seconds=1)
    out, err = capsys.readouterr()
    assert out == ""
    assert "timeout-fixture RUNNING" in err
    assert result["status"] == "execution-error"
    assert result["returnCode"] == 124
    assert result["reason"] == "pytest timed out"


@pytest.fixture
def canonical_refresh_fixture(tmp_path, monkeypatch):
    from dataclasses import replace
    from types import SimpleNamespace
    from main_computer.mcel_evidence_provenance import build_repository_provenance

    source = tmp_path / 'main_computer' / 'example.py'
    source.parent.mkdir()
    source.write_text('value = 1\n', encoding='utf-8')
    blocks = [FakeBlock('demo.acceptance.one', 'demo', 'specified', {}),
              FakeBlock('other.acceptance.two', 'other', 'specified', {})]
    bindings = {b.block_id: replace(binding(b.block_id), app_id=b.app,
                                    binding_id=b.block_id + '.binding',
                                    selectors=(f'tests/test_{b.app}.py',)) for b in blocks}
    calls = []
    failing = set()

    def execute(*, binding, **kwargs):
        calls.append(binding.contract_id)
        status = 'fail' if binding.contract_id in failing else 'pass'
        timestamp = runner.utc_now_iso()
        return {'status': status, 'passed': status == 'pass', 'testCount': 1,
                'stdout': ('1 passed' if status == 'pass' else '1 failed') + ' in 0.01s\n',
                'summary': {'passed' if status == 'pass' else 'failed': 1},
                'command': [sys.executable, '-m', 'pytest', *binding.selectors, '-q', '--color=no'],
                'returnCode': 0 if status == 'pass' else 1,
                'startedAt': timestamp, 'finishedAt': timestamp, 'durationMs': 10}

    monkeypatch.setattr(runner, 'run_pytest_binding', execute)
    kwargs = dict(repo=tmp_path, registry=SimpleNamespace(summary=lambda: {}, valid=True, strict_schema_ready=True),
                  contracts=blocks, bindings=bindings, binding_metadata={'schema': 'fixture'}, selected_apps=set(),
                  extra_pytest_args=(), timeout_seconds=1)
    provenance = build_repository_provenance(tmp_path)
    return kwargs, provenance, calls, failing, source


def test_canonical_refresh_reuses_passing_contract_and_reruns_failure(canonical_refresh_fixture):
    kwargs, provenance, calls, failing, _ = canonical_refresh_fixture
    failing.add('other.acceptance.two')
    prior = runner.build_report(**kwargs, refresh_provenance=provenance)
    assert prior['status'] == 'fail' and prior['summary']['pytestExecutionCount'] == 2
    assert prior['summary']['reusedContractCount'] == 0
    failing.clear(); calls.clear()
    refreshed = runner.build_report(**kwargs, refresh_provenance=provenance, prior_report=prior)
    assert refreshed['status'] == 'pass'
    assert calls == ['other.acceptance.two']
    assert refreshed['summary']['reusedContractCount'] == 1
    assert refreshed['generatedAt'] == prior['generatedAt']
    reused = refreshed['results'][0]['contracts'][0]
    assert reused['executionOrigin'] == 'reused-prior'
    assert {**reused, 'executionOrigin': 'executed'} == prior['results'][0]['contracts'][0]
    calls.clear()
    again = runner.build_report(**kwargs, refresh_provenance=provenance, prior_report=refreshed)
    assert not calls and again['summary']['pytestExecutionCount'] == 0
    assert again['summary']['reusedContractCount'] == 2
    assert again['generatedAt'] == prior['generatedAt']


@pytest.mark.parametrize('defect', ['source', 'stale', 'partial', 'catalog', 'filtered', 'duplicate', 'skip', 'old_execution'])
def test_canonical_refresh_never_reuses_invalid_evidence(canonical_refresh_fixture, defect):
    kwargs, provenance, calls, _, source = canonical_refresh_fixture
    prior = runner.build_report(**kwargs, refresh_provenance=provenance)
    record = prior['results'][0]['contracts'][0]
    all_invalid = defect in {'source', 'stale', 'partial', 'catalog', 'duplicate'}
    if defect == 'source':
        source.write_text('value = 2\n', encoding='utf-8')
        provenance = runner.build_repository_provenance(kwargs['repo'])
    elif defect == 'stale':
        prior['generatedAt'] = '2000-01-01T00:00:00Z'
    elif defect == 'partial':
        prior['evidenceScope']['canonical'] = False
    elif defect == 'catalog':
        prior['bindingCatalog'] = {'schema': 'different'}
    elif defect == 'duplicate':
        prior['results'][0]['contracts'].append(dict(record))
    elif defect == 'filtered':
        record['command'].insert(-1, '-k=one')
    elif defect == 'old_execution':
        record['startedAt'] = '2000-01-01T00:00:00Z'
    elif defect == 'skip':
        record['stdout'] = '1 passed, 1 skipped in 0.01s\n'
        record['summary'] = {'passed': 1, 'skipped': 1}
    calls.clear()
    result = runner.build_report(**kwargs, refresh_provenance=provenance, prior_report=prior)
    assert result['status'] == 'pass'
    assert calls == (['demo.acceptance.one', 'other.acceptance.two'] if all_invalid else ['demo.acceptance.one'])


def test_canonical_refresh_preserves_independent_isolated_results_when_hosted_absent(canonical_refresh_fixture, monkeypatch):
    from dataclasses import replace
    from types import SimpleNamespace
    kwargs, provenance, calls, _, _ = canonical_refresh_fixture
    hosted = FakeBlock('demo.acceptance.hosted', 'demo', 'specified', {})
    kwargs['contracts'].insert(0, hosted)
    kwargs['bindings'][hosted.block_id] = replace(binding(hosted.block_id), selectors=(runner.HOSTED_CORE_SELECTOR,))
    # The hosted receipt path is a mutable input, not a live producer.
    import tools
    fake = SimpleNamespace(DEFAULT=Path('runtime/reports/hosted.json'))
    monkeypatch.setattr(tools, 'mcel_hosted_signal_cutover_acceptance', fake, raising=False)
    result = runner.build_report(**kwargs, refresh_provenance=provenance)
    assert calls == ['demo.acceptance.one', 'other.acceptance.two']
    assert result['status'] == 'fail' and result['evidenceScope']['canonical'] is True
    row = next(r for r in result['results'][0]['contracts'] if r['contractId'] == hosted.block_id)
    assert row['status'] == 'prerequisite-unavailable' and row['executed'] is False
    assert result['results'][1]['status'] == 'pass'


def test_canonical_refresh_refuses_source_drift(canonical_refresh_fixture, monkeypatch):
    kwargs, provenance, _, _, source = canonical_refresh_fixture
    original = runner.run_pytest_binding
    def changed(**kw):
        result = original(**kw)
        source.write_text('value = 2\n', encoding='utf-8')
        return result
    monkeypatch.setattr(runner, 'run_pytest_binding', changed)
    with pytest.raises(runner.McelAcceptanceSourceChanged, match='SOURCE_CHANGED_DURING_ACCEPTANCE'):
        runner.build_report(**kwargs, refresh_provenance=provenance)


@pytest.mark.parametrize('args', [['--app', 'calculator'], ['--pytest-arg=-k=test'], ['--overwrite-canonical'], ['--list-contracts']])
def test_refresh_cli_rejects_partial_or_filtered_execution(args):
    assert runner.main(['--refresh', *args]) == 2


@pytest.mark.parametrize('admitted', [True, False])
def test_hosted_receipt_is_revalidated_and_never_reused(canonical_refresh_fixture, monkeypatch, admitted):
    from dataclasses import replace
    from types import SimpleNamespace
    import tools
    kwargs, provenance, calls, _, _ = canonical_refresh_fixture
    hosted = FakeBlock('demo.acceptance.hosted', 'demo', 'specified', {})
    kwargs['contracts'].insert(0, hosted)
    kwargs['bindings'][hosted.block_id] = replace(binding(hosted.block_id), selectors=(runner.HOSTED_CORE_SELECTOR,))
    path = Path('runtime/reports/hosted.json')
    (kwargs['repo'] / path).parent.mkdir(parents=True)
    (kwargs['repo'] / path).write_text('{}', encoding='utf-8')
    validations = []
    def verify(receipt, repo):
        validations.append(receipt)
        if not admitted:
            raise ValueError('HOSTED_EDITOR_CORE_SOURCE_DRIFT')
    fake = SimpleNamespace(DEFAULT=path, verify_code_editor_hosted_core_report=verify)
    monkeypatch.setattr(tools, 'mcel_hosted_signal_cutover_acceptance', fake, raising=False)
    report = runner.build_report(**kwargs, refresh_provenance=provenance)
    assert calls == ['demo.acceptance.one', 'other.acceptance.two'] + ([hosted.block_id] if admitted else [])
    assert report['status'] == ('pass' if admitted else 'fail')
    calls.clear()
    second = runner.build_report(**kwargs, refresh_provenance=provenance, prior_report=report)
    assert calls == ([hosted.block_id] if admitted else [])
    assert second['summary']['reusedContractCount'] == 2
    assert validations == [{}, {}]


def test_refresh_cli_keeps_prior_report_on_source_drift(canonical_refresh_fixture, monkeypatch):
    kwargs, _, calls, failing, source = canonical_refresh_fixture
    root = kwargs['repo']
    blocks, bindings = kwargs['contracts'], kwargs['bindings']
    monkeypatch.setattr(runner, 'load_requirements_registry', lambda repo: kwargs['registry'])
    monkeypatch.setattr(runner, 'acceptance_contracts', lambda registry: blocks)
    monkeypatch.setattr(runner, 'load_bindings', lambda path, repo: (bindings, {}))
    monkeypatch.setattr(runner, 'load_package_acceptance', lambda repo: ([], {}, {}))
    args = ['--repo-root', str(root), '--refresh', '--check']
    assert runner.main(args) == 0
    path = root / runner.DEFAULT_OUTPUT_DIR / 'mcel-acceptance-report.json'
    first = json.loads(path.read_text(encoding='utf-8'))
    assert first['evidenceScope']['canonical'] is True
    calls.clear()
    assert runner.main(args) == 0 and not calls
    before = path.read_bytes()
    source.write_text('value = 2\n', encoding='utf-8')
    failing.add('demo.acceptance.one')
    original = runner.run_pytest_binding
    def changed(**kw):
        result = original(**kw)
        source.write_text('value = 3\n', encoding='utf-8')
        if result['status'] == 'fail':
            result['stdout'] = 'FAILED test_demo.py::test_preview - AssertionError: missing preview\n1 failed in 0.01s\n'
            result['stderr'] = 'fixture diagnostic'
        return result
    monkeypatch.setattr(runner, 'run_pytest_binding', changed)
    diagnostic_path = root / runner.DEFAULT_OUTPUT_DIR / 'diagnostics' / 'test-run' / 'observations.json'
    assert runner.main(args, diagnostic_path=diagnostic_path) == 3
    assert path.read_bytes() == before
    diagnostic = json.loads(diagnostic_path.read_text(encoding='utf-8'))
    assert diagnostic['schema'] == runner.DIAGNOSTIC_SCHEMA
    assert diagnostic['certificationEvidence'] is False
    assert diagnostic['evidenceScope']['canonical'] is False
    assert diagnostic['sourceAdmission'] == 'SOURCE_CHANGED_DURING_ACCEPTANCE'
    assert diagnostic['summary']['passedContractCount'] == 1
    assert diagnostic['results'][0]['contracts'][0]['status'] == 'fail'
    assert 'AssertionError: missing preview' in diagnostic['results'][0]['contracts'][0]['stdout']
    assert diagnostic['results'][0]['contracts'][0]['stderr'] == 'fixture diagnostic'
    assert diagnostic['results'][1]['contracts'][0]['status'] == 'pass'
    assert runner.reusable_contracts(diagnostic, contracts=blocks, bindings=bindings,
        binding_metadata=diagnostic['bindingCatalog'], provenance=diagnostic['repositoryProvenance'],
        now=runner.utc_now_iso()) == {}


def test_hosted_prerequisite_reports_reviewed_reason_code(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import tools
    path = Path("runtime/reports/hosted.json")
    (tmp_path / path).parent.mkdir(parents=True)
    (tmp_path / path).write_text("{}", encoding="utf-8")
    def verify(receipt, repo):
        raise ValueError("HOSTED_EDITOR_CORE_INCOMPLETE:untrusted-detail")
    monkeypatch.setattr(tools, "mcel_hosted_signal_cutover_acceptance", SimpleNamespace(
        DEFAULT=path, verify_code_editor_hosted_core_report=verify), raising=False)
    reason = runner.hosted_prerequisite_reason(tmp_path)
    assert "HOSTED_EDITOR_CORE_INCOMPLETE" in reason
    assert "untrusted-detail" not in reason
    assert "--preflight-only" in runner.HOSTED_EDITOR_PREFLIGHT_COMMAND
    assert "--authorize-disposable-writes" in runner.HOSTED_EDITOR_ACCEPTANCE_COMMAND


def test_pytest_failure_retains_early_traceback_beyond_tail(tmp_path, monkeypatch):
    stdout = 'FAILED test_demo.py::test_preview - AssertionError: early failure\n' + 'x' * 16000 + '\n1 failed in 0.01s\n'
    stderr = 'early stderr\n' + 'y' * 16000
    monkeypatch.setattr(runner.subprocess, 'run', lambda *a, **kw: subprocess.CompletedProcess(a[0], 1, stdout, stderr))
    result = runner.run_pytest_binding(binding=binding(), repo=tmp_path)
    assert result['status'] == 'fail'
    assert result['stdout'] == stdout and result['stderr'] == stderr
    assert result['workingDirectory'] == str(tmp_path.resolve())
    assert result['pythonVersion'] and result['platform']


def test_interrupted_refresh_retains_completed_contract(canonical_refresh_fixture, monkeypatch):
    kwargs, _, calls, failing, _ = canonical_refresh_fixture
    root = kwargs['repo']
    blocks, bindings = kwargs['contracts'], kwargs['bindings']
    monkeypatch.setattr(runner, 'load_requirements_registry', lambda repo: kwargs['registry'])
    monkeypatch.setattr(runner, 'acceptance_contracts', lambda registry: blocks)
    monkeypatch.setattr(runner, 'load_bindings', lambda path, repo: (bindings, {}))
    monkeypatch.setattr(runner, 'load_package_acceptance', lambda repo: ([], {}, {}))
    original = runner.run_pytest_binding
    def execute(**kw):
        if kw['binding'].contract_id == 'other.acceptance.two':
            raise RuntimeError('fixture failure after first contract')
        return original(**kw)
    monkeypatch.setattr(runner,'run_pytest_binding',execute)
    diagnostic=root/runner.DEFAULT_OUTPUT_DIR/'diagnostics'/'interrupted'/'observations.json'
    assert runner.main(['--repo-root',str(root),'--refresh','--check'],diagnostic_path=diagnostic)==2
    partial=json.loads(diagnostic.with_name('partial.json').read_text())
    assert partial['certificationEvidence'] is False
    assert partial['results'][0]['contracts'][0]['status']=='pass'
    assert 'fixture failure after first contract' in partial['traceback']
    assert not (root/runner.DEFAULT_OUTPUT_DIR/'mcel-acceptance-report.json').exists()
