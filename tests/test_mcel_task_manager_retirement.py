"""MCA10C: physical legacy retirement and canonical enrollment."""
from pathlib import Path
import json
from main_computer.mcel_application_authority import audit
from main_computer.mcel_application_packages import build_application_package_catalog
from main_computer.mcel_semantic_other_apps_host import compile_semantic_app, render_semantic_page
from tools.mcel_requirements_registry import build_registry, build_lab_payload
from tools.mcel_sanity_check import _extract_browser_payload

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'main_computer/web/applications'

def test_legacy_task_manager_has_no_desktop_mount():
    shell = (WEB.parent/'applications.html').read_text(encoding='utf-8')
    bindings = (WEB/'scripts/dom-bindings.js').read_text(encoding='utf-8')
    routing = (WEB/'scripts/app-routing.js').read_text(encoding='utf-8')
    for path in ('apps/task-manager.html','styles/task-manager.css','scripts/task-manager.js','scripts/task-manager-operations.js','scripts/dom-bindings/task-manager.js'):
        assert not (WEB/path).exists(), path
        assert '@include applications/'+path not in shell + bindings
    fixture = ROOT / 'tools/fixtures/mcel_task_manager_retired_dom'
    import hashlib
    contract = json.loads((fixture/'contract.json').read_text(encoding='utf-8'))
    assert contract['schema'] == 'mcel.retired-task-manager-contract.v1'
    assert {p.name for p in fixture.iterdir() if p.is_file()} == {'specimen.html', 'specimen.css', 'contract.json'}
    for suffix, old in (('html','apps/task-manager.html'),('css','styles/task-manager.css')):
        payload = (fixture/f'specimen.{suffix}').read_bytes()
        assert hashlib.sha256(payload).hexdigest() == contract['sourceHashes']['main_computer/web/applications/'+old]
    markup = (fixture/'specimen.html').read_text(encoding='utf-8')
    import re
    assert not re.search(r'<script\b|\bon[a-z]+\s*=', markup, re.I)
    assert 'initTaskManagerApp()' not in routing
    assert 'taskManagerApp.style.display' not in routing
    assert '"task-manager"' in routing.split('const semanticCanonicalApps = new Set(',1)[1].split(');',1)[0]
    assert 'window.location.assign(applicationPath(normalizedApp))' in routing

def test_canonical_task_manager_enrolled_without_claiming_proof():
    ir = compile_semantic_app('task-manager', ROOT)
    assert ir['application']['appId'] == 'task-manager'
    assert len(ir['intents']) == 19
    assert not [f for f in audit(ROOT)['findings'] if f['appId'] == 'task-manager']
    assert build_application_package_catalog(ROOT).ok
    actual = _extract_browser_payload((WEB/'scripts/mcel-requirements-registry.js').read_text(encoding='utf-8'))
    expected = build_lab_payload(build_registry(ROOT))
    for key in ('app_contracts','app_comparison_seeds'):
        assert actual[key]['task-manager'] == expected[key]['task-manager']
    assert actual['app_contracts']['task-manager']['current_runtime_status'] == 'scope-limited-semantic-runtime'
    assert actual['app_contracts']['task-manager']['contract_complete'] is False

def test_canonical_page_retains_all_deep_links():
    for view, route in (('server-processes','server-processes'),('all-processes','all-processes'),('connections','connections'),('cpu-gpu','hardware'),('operations','operations')):
        html = render_semantic_page('task-manager',ROOT,promoted=True,initial_view=view)
        assert 'Semantic application ready' in html
        assert '/applications/task-manager/'+route in html
        assert 'const initialView='+json.dumps(view) in html
        assert 'id="task-manager-app"' not in html


def test_desktop_task_selection_navigates_without_incumbent_mount():
    import shutil
    import subprocess
    import pytest
    node = shutil.which('node')
    if not node:
        pytest.skip('Node.js required for desktop route probe')
    probe = r"""
const fs=require('fs'), vm=require('vm'), assert=require('node:assert/strict'), path=require('path');
const routes=fs.readFileSync(path.join(process.argv[1],'app-routing.js'),'utf8');
const nav=fs.readFileSync(path.join(process.argv[1],'dom-bindings/navigation.js'),'utf8');
const targets=[];
const context=vm.createContext({document:{querySelector:()=>null},window:{location:{pathname:'/applications',assign:p=>targets.push(p)}}});
const end=routes.indexOf('    ensureApplicationWidgets();',routes.indexOf('function setActiveApp('));
assert.ok(end>0);
vm.runInContext(nav,context);
vm.runInContext(routes.slice(0,end)+'\nsetActiveApp("task-manager");',context);
assert.deepEqual(targets,['/applications/task-manager']);
"""
    result=subprocess.run([node,'-e',probe,str(WEB/'scripts')],capture_output=True,text=True,timeout=15)
    assert result.returncode==0,result.stderr
