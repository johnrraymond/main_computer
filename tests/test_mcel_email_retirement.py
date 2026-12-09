"""MCA15 source-only Email cutover, no live mail mutations."""
import json
from pathlib import Path
import subprocess
import shutil
import pytest
from main_computer.mcel_scaffolding.package_validator import validate_package_files
from main_computer.mcel_application_runtime_projection import build_runtime_projection_set
from main_computer.mcel_application_authority import audit
from main_computer.mcel_email_application import render_email_page
from tools.mcel_application_reconciliation import LEDGER, validate_ledger
from tools.mcel_requirements_registry import build_registry, build_lab_payload
from tools.mcel_sanity_check import _extract_browser_payload
ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'main_computer/web/applications'
PACKAGE = ROOT / 'mcel_apps/email'

def package_files():
    return {p.relative_to(PACKAGE).as_posix(): p.read_text(encoding='utf-8') for p in PACKAGE.rglob('*') if p.is_file() and p.suffix in ('.js','.json','.md','.py') and '__pycache__' not in p.parts}

def test_physical_retirement_and_package():
    ledger=json.loads(LEDGER.read_text(encoding='utf-8')); validate_ledger(ledger)
    assert 'email' in ledger['completed'] and 'email' not in ledger['deferred']
    rows=[r for r in ledger['retired'] if r['appId']=='email']
    assert len(rows)==11
    assert all(not (ROOT/r['path']).exists() for r in rows)
    files=package_files(); result=validate_package_files(files,expected_app_id='email')
    assert result.ok,result.errors
    m=json.loads(files['mcel.app.json'])
    assert m['contracts']==m['runtime']=={}
    assert m['nativeRoute']=='/applications/email'
    assert m['conformance']['currentMode']=='structural-only'

@pytest.mark.parametrize('field', ['application.js','requirements.md','tests/test_operations.py'])
def test_required_source_remains_required(field):
    files=package_files(); del files[field]
    assert not validate_package_files(files,expected_app_id='email').ok

def test_projection_is_source_only():
    p=next(p for p in build_runtime_projection_set(ROOT).projections if p.app_id=='email')
    assert p.host_route=='/applications/email' and p.mount_mode=='host-bound'
    assert p.runtime_facade=='McelSemanticOperationalRuntime'
    assert p.root_selector=='#mcel-workbench'
    assert p.manifest['modules']=={} and len(p.files)==1
    assert p.document_url is None and p.script_url is None

def test_desktop_routes_to_native_email_and_never_mounts_legacy():
    shell=(WEB.parent/'applications.html').read_text(); routing=(WEB/'scripts/app-routing.js').read_text()
    bindings=(WEB/'scripts/dom-bindings.js').read_text()
    for token in ('@include applications/apps/email.html','@include applications/scripts/email.js','@include applications/styles/email.css'):
        assert token not in shell
    assert '@include applications/scripts/dom-bindings/email.js' not in bindings
    assert 'emailApp' not in routing and 'initEmailApp' not in routing
    node=shutil.which('node')
    if not node: pytest.skip('Node unavailable')
    # Execute real routing function with no legacy DOM globals: Email must return before using them.
    script=routing.split('    ensureApplicationWidgets();',1)[0]
    prefix='let destination=null;const routeableApps=new Set(["email"]);const applicationPath=a=>"/applications/"+a;const window={location:{assign:p=>destination=p}};'
    subprocess.run([node,'-e',prefix+script+'\nsetActiveApp("email");if(destination!=="/applications/email")process.exit(1);'],check=True)

def test_canonical_truth_and_requirements():
    report=audit(ROOT)
    assert not [f for f in report['findings'] if f['appId']=='email'],report['findings']
    registry=build_registry(ROOT); assert registry.valid,registry.errors
    actual=_extract_browser_payload((WEB/'scripts/mcel-requirements-registry.js').read_text())
    assert actual['app_contracts']['email']==build_lab_payload(registry)['app_contracts']['email']

def test_active_native_assets_preserved():
    html=render_email_page(ROOT)
    assert html.count('id="mcel-workbench"')==1
    assert 'McelSemanticEmailPorts.create' in html
    assert 'McelSemanticEmailCredentialModal.mount' in html
    assert 'McelEmailManagedServers.mount' in html
    assert '.mcel-email-page' in html
