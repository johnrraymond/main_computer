"""MCA12B: no desktop incumbent mount; canonical file access is unchanged."""
from pathlib import Path
import shutil
import subprocess
import pytest
from main_computer.mcel_application_authority import audit
from main_computer.mcel_semantic_other_apps_host import compile_semantic_app, render_semantic_page

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'main_computer/web/applications'

def test_legacy_file_explorer_assets_not_loaded_in_desktop():
    shell = (WEB.parent/'applications.html').read_text(encoding='utf-8')
    bindings = (WEB/'scripts/dom-bindings.js').read_text(encoding='utf-8')
    routing = (WEB/'scripts/app-routing.js').read_text(encoding='utf-8')
    for path in ('apps/file-explorer.html', 'styles/file-explorer.css', 'scripts/file-explorer.js',
                 'scripts/dom-bindings/file-explorer.js', 'scripts/dom-bindings/file-explorer-state.js',
                 'scripts/mcel-file-explorer-surface.js', 'scripts/mcel-file-explorer-candidate-ir.js',
                 'scripts/mcel-file-explorer-candidate-bridge.js'):
        assert '@include applications/'+path not in shell + bindings
        assert not (WEB / path).exists(), path
    assert 'systemFileExplorer' not in routing
    assert 'mcel_file_explorer_retired' not in shell + bindings + routing
    assert not (ROOT / 'tools/fixtures/mcel_semantic_other_apps/file-manager/application.js').exists()
    assert not (ROOT / 'tools/fixtures/mcel_semantic_other_apps/file-manager/application.html').exists()
    assert (ROOT / 'mcel_apps/file-explorer/application.js').is_file()
    # Domain adapter metadata is still consumed by the shared truth gate.
    assert '@include applications/scripts/file-explorer-semantic-adapter.js' in shell

def test_desktop_file_explorer_selection_navigates_to_canonical_route():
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
vm.runInContext(routes.slice(0,end)+'\nsetActiveApp("file-explorer");',context);
assert.deepEqual(targets,['/applications/file-explorer']);
"""
    result=subprocess.run([node,'-e',probe,str(WEB/'scripts')],capture_output=True,text=True,timeout=15)
    assert result.returncode==0,result.stderr

def test_canonical_file_explorer_keeps_read_only_authority_and_enrollment():
    ir = compile_semantic_app('file-manager',ROOT)
    assert ir['application']['appId'] == 'file-explorer'
    assert len(ir['intents']) == 8
    assert {c['risk'] for c in ir['capabilities']} == {'external-read'}
    assert not [f for f in audit(ROOT)['findings'] if f['appId']=='file-explorer']
    page = render_semantic_page('file-manager', ROOT, promoted=True)
    assert 'Semantic application ready' in page
    assert 'id="file-explorer-app"' not in page
