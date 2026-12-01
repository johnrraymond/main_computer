"""MCA06A: the canonical document application no longer has a legacy mount."""
from pathlib import Path
import shutil
import subprocess
import json
from main_computer.mcel_document_candidate_host import render_document_candidate
from main_computer.mcel_application_authority import audit

ROOT=Path(__file__).resolve().parents[1]
WEB=ROOT/'main_computer/web/applications'
LEGACY_SCRIPTS=('document-store.js','document-layout.js','document-pagination.js','document-objects.js','document-scenes.js','document-epub.js','document-pdf.js','document-ai.js','document-app.js')
RETIRED=('document-scenes.js','document-pdf.js','document-epub.js','document-layout.js','document-store.js','document-pagination.js','document-objects.js','document-ai.js','document-app.js','dom-bindings/document.js','dom-bindings/document-spreadsheet-state.js')


def test_retired_controllers_and_mount_absent():
    shell=(WEB.parent/'applications.html').read_text(encoding='utf-8')
    bindings=(WEB/'scripts/dom-bindings.js').read_text(encoding='utf-8')
    assert 'applications/apps/document.html' not in shell
    assert not (WEB/'apps/document.html').exists()
    for name in LEGACY_SCRIPTS:
        assert f'applications/scripts/{name}' not in shell
    for name in RETIRED:
        assert not (WEB/'scripts'/name).exists(),name
        assert f'applications/scripts/{name}' not in bindings
    page=render_document_candidate(ROOT)
    assert 'McelDocumentWorkspace.mount(root,app,port)' in page
    assert 'meta name="color-scheme" content="dark"' in page
    assert 'initDocumentApp' not in page


def test_desktop_routing_uses_canonical_document():
    # Execute the actual shell function. No legacy DOM is supplied: even one
    # reference to it before returning will fail the test.
    src=(WEB/'scripts/app-routing.js').read_text(encoding='utf-8')
    start=src.index('const semanticCanonicalApps =')
    end=src.index('      const syncRoute',start)
    prefix=src[start:end]
    script="""const routeableApps=new Set(['document']);
const destinations=[];const window={location:{assign:p=>destinations.push(p)}};
const applicationPath=app=>'/applications/'+app;
"""+prefix+"throw Error('canonical navigation not selected');}\nsetActiveApp('document'); console.log(JSON.stringify(destinations));"
    node=shutil.which('node')
    assert node,'Node required for route witness'
    result=subprocess.run([node,'-e',script],capture_output=True,text=True,check=True)
    assert json.loads(result.stdout)==['/applications/document']
    assert 'initDocumentApp' not in src and 'documentApp.style' not in src


def test_document_enrollment():
    report=audit(ROOT)
    assert not [row for row in report['findings'] if row.get('appId')=='document'],report
