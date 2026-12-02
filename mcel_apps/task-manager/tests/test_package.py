from pathlib import Path
import json
from main_computer.mcel_application_packages import build_application_package_catalog
ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / 'mcel_apps/task-manager'
def test_package_authority():
    manifest = json.loads((PACKAGE/'mcel.app.json').read_text())
    assert manifest['appId'] == 'task-manager'
    assert manifest['nativeRoute'] == '/applications/task-manager'
    assert manifest['authoring']['format'] == 'mcel.paired-html-js.v1'
    assert all((PACKAGE/manifest['authoring'][k]).is_file() for k in ('html','script'))
    assert not (PACKAGE/'blueprint.json').exists()
    assert not list((PACKAGE/'contracts').glob('*.js'))
    catalog = build_application_package_catalog(ROOT)
    assert catalog.ok, [p.errors for p in catalog.packages if not p.valid]
