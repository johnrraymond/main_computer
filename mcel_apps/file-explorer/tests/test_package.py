from pathlib import Path
from main_computer.mcel_application_packages import build_application_package_catalog
from main_computer.mcel_semantic_other_apps_host import compile_semantic_app
ROOT = Path(__file__).resolve().parents[3]
def test_canonical_package():
    catalog = build_application_package_catalog(ROOT)
    assert catalog.ok, [p.errors for p in catalog.packages if not p.valid]
    assert 'file-explorer' in {p.directory_name for p in catalog.packages}
    ir = compile_semantic_app('file-manager', ROOT)
    assert ir['application']['appId'] == 'file-explorer'
    assert len(ir['intents']) == 8
    assert {c['risk'] for c in ir['capabilities']} == {'external-read'}
