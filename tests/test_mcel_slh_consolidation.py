"""MCA11B: prove source-only package and canonical target rendering without service effects."""
from pathlib import Path
import json
import re
import pytest
from main_computer.mcel_scaffolding.package_validator import validate_package_files
from main_computer.mcel_slh_application import ROUTES, render_slh_page

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "mcel_apps/slh"

def source_only_files():
    return {p.relative_to(PACKAGE).as_posix(): p.read_text(encoding="utf-8")
            for p in PACKAGE.rglob("*") if p.is_file()
            and "__pycache__" not in p.parts and p.suffix not in {".pyc", ".pyo"}
            and not p.relative_to(PACKAGE).as_posix().startswith(("contracts/", "src/", "network/"))}

def test_package_valid_without_any_retired_scaffold():
    files = source_only_files()
    result = validate_package_files(files, expected_app_id="slh")
    assert result.ok, result.errors
    assert json.loads(files["mcel.app.json"])["contracts"] == {}

@pytest.mark.parametrize("missing", ["application.js", "tests/test_operations.py", "requirements.md"])
def test_required_source_and_tests_are_not_optional(missing):
    files = source_only_files(); del files[missing]
    assert not validate_package_files(files, expected_app_id="slh").ok

@pytest.mark.parametrize("field,value", [("status", "dsl-shadow"), ("source", "network/application.js")])
def test_source_only_version_refuses_incorrect_authoring(field,value):
    files = source_only_files(); manifest = json.loads(files["mcel.app.json"])
    manifest["authoring"][field] = value; files["mcel.app.json"] = json.dumps(manifest)
    assert not validate_package_files(files, expected_app_id="slh").ok

def test_older_host_bound_version_still_requires_contract_scaffolds():
    files = source_only_files(); manifest = json.loads(files["mcel.app.json"])
    manifest["template"]["version"] = "0.1.0"; files["mcel.app.json"] = json.dumps(manifest)
    result = validate_package_files(files, expected_app_id="slh")
    assert any(e.path == "contracts/domain.js" for e in result.errors)

@pytest.mark.parametrize("view,target", [("overview","local"),("worker-bank","local"),("network","network"),("network-worker-bank","network"),("remote-seh","remote-seh")])
def test_all_targets_share_canonical_ir_and_keep_target_context(view,target):
    assert view in ROUTES.values()
    html = render_slh_page(view)
    match = re.search(r'<script type="application/json" id="mcel-generated-data">(.*?)</script>',html,re.S)
    assert match
    data = json.loads(match.group(1))
    assert data["ir"]["application"]["appId"] == "slh"
    assert f'data-mcel-slh-target="{target}"' in html
    assert data["ir"] == json.loads(re.search(r'<script type="application/json" id="mcel-generated-data">(.*?)</script>',render_slh_page(),re.S).group(1))["ir"]


def test_source_only_projection_uses_canonical_host_not_generated_stub_modules():
    from main_computer.mcel_application_runtime_projection import build_runtime_projection_set
    projections = build_runtime_projection_set(ROOT)
    projection = next(p for p in projections.projections if p.app_id == "slh")
    assert projection.mount_mode == "host-bound"
    assert projection.host_route == "/applications/slh"
    assert projection.runtime_facade == "McelSemanticOperationalRuntime"
    assert projection.manifest["modules"] == {}
    assert len(projection.files) == 1
    assert projection.document_url is None and projection.script_url is None


def test_source_only_package_refuses_noncanonical_route():
    files = source_only_files(); blueprint = json.loads(files["blueprint.json"])
    blueprint["route"] = "/applications/other"
    files["blueprint.json"] = json.dumps(blueprint)
    assert not validate_package_files(files, expected_app_id="slh").ok
