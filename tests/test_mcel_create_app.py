from __future__ import annotations

import json
import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

from main_computer.mcel_scaffolding import (
    DEFAULT_TEMPLATE_VERSION,
    LEGACY_TEMPLATE_VERSION,
    InvalidScaffoldInput,
    ScaffoldWriteError,
    UnsafeScaffoldDestination,
    generate_application,
    render_package_files,
    validate_app_id,
    validate_package_files,
    validate_package_path,
)
from main_computer.mcel_scaffolding import generator as generator_module
from tools.mcel_requirements_registry import (
    RequirementsRegistry,
    derive_required_fields_from_grammar,
    extract_blocks_from_file,
    validate_registry,
)


ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "mcel_create_app.py"
SAMPLE_APP_ID = "sample-app"
SAMPLE_TITLE = "Sample Application"


def _tree_bytes(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _rendered_tree_bytes(app_id: str = SAMPLE_APP_ID, title: str = SAMPLE_TITLE) -> dict[str, bytes]:
    _template, _title, files = render_package_files(app_id, title)
    return {relative_path: text.encode("utf-8") for relative_path, text in sorted(files.items())}


def _strict_requirements_registry(package_root: Path) -> RequirementsRegistry:
    requirements = package_root / "requirements.md"
    blocks, errors = extract_blocks_from_file(requirements, package_root)
    registry = RequirementsRegistry(
        repo_root=package_root,
        pretty_docs_root=package_root,
        blocks=blocks,
        errors=errors,
    )
    registry.grammar_required_fields = derive_required_fields_from_grammar(registry.blocks)
    validate_registry(registry, strict_schema=True)
    return registry


@pytest.mark.parametrize(
    "app_id",
    ["counter", SAMPLE_APP_ID, "mcel-app-1", "a1-b2-c3"],
)
def test_mcel_create_app_accepts_canonical_identifiers(app_id: str) -> None:
    assert validate_app_id(app_id) == app_id


@pytest.mark.parametrize(
    "app_id",
    ["", "Counter", "sample_app", "sample app", "-sample", "sample-", "a--b", "../sample", "a/b", r"a\\b"],
)
def test_mcel_create_app_refuses_unsafe_or_noncanonical_identifiers(app_id: str) -> None:
    with pytest.raises(InvalidScaffoldInput):
        validate_app_id(app_id)


def test_mcel_create_app_dry_run_is_write_free(tmp_path: Path) -> None:
    output_root = tmp_path / "not-created"

    result = generate_application(
        SAMPLE_APP_ID,
        title=SAMPLE_TITLE,
        output_root=output_root,
        dry_run=True,
    )

    assert result.ok is True
    assert result.result_code == "dry_run_valid"
    assert result.validation.ok is True
    assert result.created_files
    assert not output_root.exists()


def test_mcel_create_app_generates_structurally_valid_package(tmp_path: Path) -> None:
    result = generate_application(
        SAMPLE_APP_ID,
        title=SAMPLE_TITLE,
        output_root=tmp_path,
    )
    package_root = tmp_path / SAMPLE_APP_ID

    assert result.result_code == "generated"
    assert package_root.is_dir()
    assert validate_package_path(
        package_root,
        expected_app_id=SAMPLE_APP_ID,
        expected_title=SAMPLE_TITLE,
        expected_template_id="mcel.canonical-application-template",
        expected_template_version=DEFAULT_TEMPLATE_VERSION,
    ).ok

    manifest = json.loads((package_root / "mcel.app.json").read_text(encoding="utf-8"))
    assert manifest["conformance"]["currentMode"] == "paired-source-compiled"
    assert manifest["conformance"]["targetMode"] == "semantic-runtime-proven"
    assert set(manifest["conformance"]["missingBridges"]) == set(result.target_gaps)
    assert manifest["authoring"] == {
        "format": "mcel.paired-html-js.v1",
        "html": "application.html",
        "script": "application.js",
    }
    assert not (package_root / "contracts").exists()
    assert not (package_root / "src").exists()


def test_mcel_create_app_is_byte_deterministic_and_path_independent(tmp_path: Path) -> None:
    first_root = tmp_path / "first"
    second_root = tmp_path / "nested" / "second"

    generate_application(SAMPLE_APP_ID, title=SAMPLE_TITLE, output_root=first_root)
    generate_application(SAMPLE_APP_ID, title=SAMPLE_TITLE, output_root=second_root)

    assert _tree_bytes(first_root / SAMPLE_APP_ID) == _tree_bytes(second_root / SAMPLE_APP_ID)


def test_mcel_create_app_writes_the_rendered_template_without_fixture_golden(tmp_path: Path) -> None:
    generate_application(SAMPLE_APP_ID, title=SAMPLE_TITLE, output_root=tmp_path)

    assert _tree_bytes(tmp_path / SAMPLE_APP_ID) == _rendered_tree_bytes()


def test_mcel_create_app_refuses_destination_collision_without_mutation(tmp_path: Path) -> None:
    destination = tmp_path / SAMPLE_APP_ID
    destination.mkdir()
    sentinel = destination / "keep.txt"
    sentinel.write_text("do not overwrite\n", encoding="utf-8")

    with pytest.raises(UnsafeScaffoldDestination):
        generate_application(SAMPLE_APP_ID, title=SAMPLE_TITLE, output_root=tmp_path)

    assert sentinel.read_text(encoding="utf-8") == "do not overwrite\n"
    assert list(destination.iterdir()) == [sentinel]


def test_mcel_create_app_cleans_partial_output_after_write_failure(tmp_path: Path) -> None:
    writes = 0

    def failing_writer(path: Path, text: str) -> None:
        nonlocal writes
        writes += 1
        if writes == 4:
            raise OSError("injected write failure")
        generator_module._write_text_file(path, text)

    with pytest.raises(ScaffoldWriteError):
        generate_application(
            SAMPLE_APP_ID,
            title=SAMPLE_TITLE,
            output_root=tmp_path / "apps",
            writer=failing_writer,
        )

    output_root = tmp_path / "apps"
    assert not (output_root / SAMPLE_APP_ID).exists()
    assert not list(output_root.glob(f".{SAMPLE_APP_ID}.mcel-create-*")) if output_root.exists() else True


def test_mcel_create_app_generated_requirements_pass_current_strict_parser(tmp_path: Path) -> None:
    generate_application(SAMPLE_APP_ID, title=SAMPLE_TITLE, output_root=tmp_path,
                         template_version=LEGACY_TEMPLATE_VERSION)
    registry = _strict_requirements_registry(tmp_path / SAMPLE_APP_ID)

    assert registry.valid is True
    assert registry.strict_schema_ready is True
    assert registry.errors == []
    assert registry.warnings == []


def test_mcel_create_app_generated_tests_collect_and_pass(tmp_path: Path) -> None:
    generate_application(SAMPLE_APP_ID, title=SAMPLE_TITLE, output_root=tmp_path)
    package_root = tmp_path / SAMPLE_APP_ID

    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(package_root / "tests")],
        cwd=package_root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        timeout=45,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "passed" in completed.stdout


def test_mcel_create_app_cli_json_result_is_machine_readable_and_write_free(tmp_path: Path) -> None:
    output_root = tmp_path / "apps"
    completed = subprocess.run(
        [
            sys.executable,
            str(TOOL),
            SAMPLE_APP_ID,
            "--title",
            SAMPLE_TITLE,
            "--output-root",
            str(output_root),
            "--dry-run",
            "--json",
        ],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        timeout=45,
    )

    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["schema"] == "mcel.create-app-result.v1"
    assert payload["result_code"] == "dry_run_valid"
    assert payload["validation"]["ok"] is True
    assert payload["template"]["version"] == DEFAULT_TEMPLATE_VERSION
    assert set(payload["target_gaps"]) == {"host-route-adoption", "browser-runtime-acceptance"}
    assert "Target integrations still missing" in completed.stderr
    assert not output_root.exists()


def test_mcel_create_app_cli_uses_stable_invalid_input_exit_class(tmp_path: Path) -> None:
    completed = subprocess.run(
        [
            sys.executable,
            str(TOOL),
            "Not-Valid",
            "--output-root",
            str(tmp_path),
            "--json",
        ],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        timeout=45,
    )

    assert completed.returncode == 2
    payload = json.loads(completed.stdout)
    assert payload["ok"] is False
    assert payload["result_code"] == "invalid_input"


def test_template_rendering_substitutes_identity_without_unresolved_placeholders() -> None:
    _template, title, files = render_package_files(SAMPLE_APP_ID, SAMPLE_TITLE,
                                                   template_version=LEGACY_TEMPLATE_VERSION)
    joined = "\n".join(files.values())

    assert title == SAMPLE_TITLE
    assert f'"appId": "{SAMPLE_APP_ID}"' in files["mcel.app.json"]
    assert f'id="{SAMPLE_APP_ID}-app"' in files["src/index.html"]
    assert SAMPLE_TITLE in joined
    assert generator_module.PLACEHOLDER_PATTERN.search(joined) is None


def test_package_validator_requires_current_mode_and_gap_consistency() -> None:
    _template, _title, files = render_package_files(SAMPLE_APP_ID, SAMPLE_TITLE,
                                                    template_version=LEGACY_TEMPLATE_VERSION)
    manifest = json.loads(files["mcel.app.json"])

    manifest["conformance"]["currentMode"] = "semantic-runtime-proven"
    manifest["conformance"]["missingBridges"] = ["still-open"]
    files_with_open_gap = dict(files)
    files_with_open_gap["mcel.app.json"] = json.dumps(manifest, indent=2) + "\n"
    result = validate_package_files(
        files_with_open_gap,
        expected_app_id=SAMPLE_APP_ID,
        expected_title=SAMPLE_TITLE,
        expected_template_id="mcel.canonical-application-template",
        expected_template_version="1.0.0",
    )
    assert not result.ok
    assert "proven-package-with-open-gap" in {issue.code for issue in result.errors}

    manifest["conformance"]["currentMode"] = "structural-only"
    manifest["conformance"]["missingBridges"] = []
    files_without_gap = dict(files)
    files_without_gap["mcel.app.json"] = json.dumps(manifest, indent=2) + "\n"
    result = validate_package_files(
        files_without_gap,
        expected_app_id=SAMPLE_APP_ID,
        expected_title=SAMPLE_TITLE,
        expected_template_id="mcel.canonical-application-template",
        expected_template_version="1.0.0",
    )
    assert not result.ok
    assert "missing-target-gaps" in {issue.code for issue in result.errors}


def test_mcel_create_app_legacy_template_explicitly_preserved(tmp_path: Path) -> None:
    legacy = generate_application(
        SAMPLE_APP_ID, title=SAMPLE_TITLE, output_root=tmp_path,
        template_version=LEGACY_TEMPLATE_VERSION,
    )
    root = tmp_path / SAMPLE_APP_ID
    assert legacy.template_version == LEGACY_TEMPLATE_VERSION
    assert legacy.target_gaps == ()
    assert validate_package_path(
        root, expected_app_id=SAMPLE_APP_ID, expected_title=SAMPLE_TITLE,
        expected_template_id="mcel.canonical-application-template",
        expected_template_version=LEGACY_TEMPLATE_VERSION,
    ).ok
    assert (root / "contracts" / "layout.js").is_file()
    assert (root / "src" / "index.html").is_file()
    assert not (root / "application.html").exists()


def test_mcel_paired_template_compiles_and_has_one_authored_ui(tmp_path: Path) -> None:
    from main_computer.mcel_dsl_compiler import compile_dsl_application

    root = tmp_path / "hello-world"
    result = generate_application(
        "hello-world", title="Hello World", output_root=tmp_path,
    )
    assert result.template_version == DEFAULT_TEMPLATE_VERSION
    assert set(result.created_files) == {
        "application.html", "application.js", "requirements.md", "mcel.app.json",
        "tests/test_source_contract.py",
    }
    report = compile_dsl_application(root / "application.js")
    assert report.valid, report.diagnostics
    sources = report.normalized_ir["provenance"]["frontend"]["sourceFiles"]
    assert {Path(item["path"]).name for item in sources} == {"application.html", "application.js"}
    assert report.normalized_ir["surfaces"][0]["interfaceIntent"]["hierarchy"]["rootId"]


@pytest.mark.parametrize("mutation, expected_code", [
    ("missing-html", "missing-paired-file"),
    ("missing-js", "missing-paired-file"),
    ("duplicate-region", "MCEL_HTML_REGION_ID_INVALID"),
    ("unbound-state", "MCEL_HTML_BINDING_INVALID"),
    ("source-identity-mismatch", "paired-app-id-mismatch"),
    ("source-title-mismatch", "paired-app-title-mismatch"),
    ("host-layout", "second-presentation-authority"),
    ("second-ui-file", "second-presentation-authority"),
    ("forged-conformance", "invalid-paired-conformance"),
    ("legacy-template-spoof", "invalid-paired-template"),
])
def test_mcel_paired_template_fails_closed(mutation: str, expected_code: str) -> None:
    _, _, files = render_package_files(SAMPLE_APP_ID, SAMPLE_TITLE)
    files = dict(files)
    if mutation == "missing-html":
        files.pop("application.html")
    elif mutation == "missing-js":
        files.pop("application.js")
    elif mutation == "duplicate-region":
        files["application.html"] = files["application.html"].replace(
            'data-mcel-id="status"', 'data-mcel-id="workspace"'
        )
    elif mutation == "unbound-state":
        files["application.html"] = files["application.html"].replace(
            "state:message", "state:missing"
        )
    elif mutation == "source-identity-mismatch":
        files["application.js"] = files["application.js"].replace(
            'id: "sample-app"', 'id: "different-app"'
        )
    elif mutation == "source-title-mismatch":
        files["application.js"] = files["application.js"].replace(
            'title: "Sample Application"', 'title: "Different Title"'
        )
    elif mutation == "second-ui-file":
        files["src/index.html"] = "<!doctype html><html><body>Uncontrolled UI</body></html>\n"
    else:
        manifest = json.loads(files["mcel.app.json"])
        if mutation == "host-layout":
            manifest["runtime"] = {"document": "src/index.html"}
        elif mutation == "forged-conformance":
            manifest["conformance"]["currentMode"] = "semantic-runtime-proven"
        elif mutation == "legacy-template-spoof":
            manifest["template"]["version"] = LEGACY_TEMPLATE_VERSION
        files["mcel.app.json"] = json.dumps(manifest, indent=2) + "\n"
    result = validate_package_files(files)
    assert not result.ok
    assert expected_code in {issue.code for issue in result.errors}, result.errors


def test_mcel_paired_template_escapes_title_and_keeps_valid_bindings() -> None:
    title = 'Example "quoted" & <tag>'
    _, _, files = render_package_files(SAMPLE_APP_ID, title)
    assert '&amp;' in files["application.html"]
    assert '&lt;tag&gt;' in files["application.html"]
    assert json.dumps(title, ensure_ascii=False) in files["application.js"]
    assert validate_package_files(files).ok


def test_mcel_legacy_template_bytes_are_frozen() -> None:
    _, _, files = render_package_files(
        SAMPLE_APP_ID, SAMPLE_TITLE, template_version=LEGACY_TEMPLATE_VERSION,
    )
    fingerprint = hashlib.sha256(b"".join(
        path.encode("utf-8") + b"\0" + text.encode("utf-8") + b"\0"
        for path, text in sorted(files.items())
    )).hexdigest()
    assert fingerprint == "595231806abf609771f67e689cafee73c222de0c9d4092def81e120ab1e77b9e"


def test_mcel_cli_invalid_template_keeps_machine_readable_failure(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(TOOL), SAMPLE_APP_ID, "--output-root", str(tmp_path),
         "--template-version", "999.0.0", "--json"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 2
    assert json.loads(result.stdout)["result_code"] == "invalid_input"


@pytest.mark.parametrize("promotion, projection, accepted", [
    ({"promotionExecuted": False}, {"hostBoundRuntimeActive": False, "liveRuntimeChanged": False}, True),
    ({"promotionExecuted": True}, {"hostBoundRuntimeActive": False, "liveRuntimeChanged": False}, False),
    ({"promotionExecuted": False}, {"hostBoundRuntimeActive": True, "liveRuntimeChanged": False}, False),
    ({"promotionExecuted": False}, {"hostBoundRuntimeActive": False, "liveRuntimeChanged": True}, False),
    ({"promotionExecuted": False}, {"hostBoundRuntimeActive": False, "liveRuntimeChanged": False, "mountMode": "host-bound"}, False),
    ({"promotionExecuted": False}, {"hostBoundRuntimeActive": 0, "liveRuntimeChanged": False}, False),
    (None, {"hostBoundRuntimeActive": False, "liveRuntimeChanged": False}, False),
    ({"promotionExecuted": False}, {"hostBoundRuntimeActive": False}, False),
    ({"promotionExecuted": False, "runtime": "other.js"}, {"hostBoundRuntimeActive": False, "liveRuntimeChanged": False}, False),
])
def test_paired_package_inactive_candidate_is_not_a_second_authority(promotion, projection, accepted):
    from main_computer.mcel_application_authority import explicit_candidate

    _, _, files = render_package_files(SAMPLE_APP_ID, SAMPLE_TITLE)
    files = dict(files)
    manifest = json.loads(files["mcel.app.json"])
    if promotion is not None:
        manifest["promotion"] = promotion
    manifest["projection"] = projection
    files["mcel.app.json"] = json.dumps(manifest, indent=2) + "\n"
    result = validate_package_files(files)
    assert result.ok is accepted, result.errors
    if accepted:
        assert explicit_candidate(manifest)
    else:
        assert "second-presentation-authority" in {issue.code for issue in result.errors}
