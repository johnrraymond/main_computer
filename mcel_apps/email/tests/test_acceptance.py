from pathlib import Path
from main_computer.mcel_application_packages import build_application_package_catalog
from main_computer.mcel_application_virtual_assets import build_virtual_mcel_browser_assets
from main_computer.mcel_application_runtime_projection import build_runtime_projection_set

ROOT = Path(__file__).resolve().parents[3]


def test_email_package_acceptance_candidate():
    catalog = build_application_package_catalog(ROOT)
    assert catalog.ok, [(p.directory_name, p.errors) for p in catalog.packages if not p.valid]
    record = next(p for p in catalog.packages if p.app_id == "email")
    assert record.valid and record.conformance["currentMode"] == "structural-only"
    assets = build_virtual_mcel_browser_assets(ROOT)
    assert assets.catalog_fingerprint == catalog.fingerprint
    assert assets.read("applications/scripts/mcel-application-package-catalog.js")
    projection = next(p for p in build_runtime_projection_set(ROOT).projections if p.app_id == "email")
    assert projection.mount_mode == "host-bound"
    assert projection.host_route == "/applications/email"
    assert projection.root_selector == "#mcel-workbench"
    assert projection.document_url is None
    assert projection.script_url is None
    assert projection.manifest["modules"] == {}
    assert len(projection.files) == 1
    assert assets.read(projection.manifest_url)


def test_email_native_source_acceptance():
    from main_computer.mcel_email_application import compile_email_application
    ir, plan = compile_email_application(ROOT)
    assert ir["application"]["appId"] == "email"
    assert not ir.get("layouts")
    assert any(r["recipe"] == "navigation" for r in plan["regions"])
