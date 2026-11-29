"""OO02/03 offline contract and real Chromium execution sandbox; no live Docs server."""
import io
import json
from pathlib import Path
import shutil
import subprocess
import pytest
from main_computer.onlyoffice_programs import validate_program, variables_xlsx
from main_computer.mcel_onlyoffice_application import compile_onlyoffice, render_onlyoffice_page

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT/'main_computer/web/applications/scripts'


def test_native_definition_and_literal_export():
    doc = {'thread': 'thread-one', 'cells': {'["Sheet1","A1"]': {'sheet': 'Sheet1', 'cell': 'A1', 'language': 'javascript', 'source': 'return 4', 'history': []}}}
    assert validate_program(doc) == doc
    with pytest.raises(ValueError):
        validate_program({'thread': 'x', 'cells': {'wrong': next(iter(doc['cells'].values()))}})
    from openpyxl import load_workbook
    book = load_workbook(io.BytesIO(variables_xlsx({'unsafe': '=1+2', 'numeric': 42, 'nested': {'ok': True}})))
    assert book.active['C2'].value == '=1+2' and book.active['C2'].data_type == 's'
    assert book.active['C3'].value == 42
    assert json.loads(book.active['C4'].value) == {'ok': True}


def test_compiled_program_contract():
    ir = compile_onlyoffice(ROOT)
    assert {'intent:read-program','intent:save-program','intent:import-chat-variables'} <= {x['id'] for x in ir['intents']}
    page = render_onlyoffice_page(ROOT)
    for lang in ('js','python','basic'):
        assert f'id="onlyoffice-{lang}-worker-source"' in page
    assert 'mcel-oo-programs' in page


def test_proposals_and_atomic_guards():
    node = shutil.which('node')
    if not node: pytest.skip('Node.js required')
    code = r'''
const fs=require('fs'),vm=require('vm'),assert=require('assert/strict');const ctx={};ctx.window=ctx;vm.createContext(ctx);vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),ctx);const p=ctx.McelOnlyOfficePrograms;
assert.equal(p.proposals([{kind:'writeRange',target:'A1:B2',value:[[1,2],[3,4]]}]).length,4);
assert.throws(()=>p.proposals([{kind:'writeRange',target:'A1:XFD1048576',value:[]}]),/LIMIT/);
assert.throws(()=>p.proposals([{kind:'write',target:'A1',value:{a:1}}]),/INVALID_WRITE/);
const cells={A1:3,B1:0};const sheet={GetName:()=> 'Sheet1',GetRange:r=>({GetValue:()=>cells[r],GetFormula:()=>'',SetValue:v=>{cells[r]=v;return true;}})};ctx.Asc={scope:{}};ctx.Api={GetSheet:()=>sheet};vm.runInContext(fs.readFileSync(process.argv[2],'utf8'),ctx);const h=ctx.McelOnlyOfficeWorkbookHost;
const writes=[{sheet:'Sheet1',cell:'B1',kind:'value',value:7,expected:{value:0,formula:''}}], guards=[{sheet:'Sheet1',cell:'A1',expected:{value:2,formula:''}}];
const run=()=>{ctx.Asc.scope.mcOoWorkbookRequest={op:'applyWrites',args:h.validate('applyWrites',{writes,guards})};return JSON.parse(h.workbookCommand());};assert.equal(run().error,'STALE_DEPENDENCY');assert.equal(cells.B1,0);guards[0].expected.value=3;assert.equal(run().result.applied,1);assert.equal(cells.B1,7);
'''
    r = subprocess.run([node,'-e',code,str(SCRIPTS/'mcel-onlyoffice-programs.js'),str(ROOT/'deploy/onlyoffice-workbook-capabilities.js')],capture_output=True,text=True,timeout=20)
    assert r.returncode == 0, r.stdout+r.stderr


def test_browser_opaque_worker_timeout_and_cancellation():
    pw = pytest.importorskip('playwright.sync_api')
    from tools.mcel_phase2b_browser import launch_semantic_browser, BrowserUnavailable
    with pw.sync_playwright() as p:
        try: browser,_ = launch_semantic_browser(p)
        except BrowserUnavailable as e: pytest.skip(str(e))
        try:
            page=browser.new_page();page.set_content('<body></body>')
            page.add_script_tag(content=(SCRIPTS/'mcel-onlyoffice-programs.js').read_text())
            page.evaluate('s=>{const t=document.createElement("script");t.type="text/plain";t.id="onlyoffice-js-worker-source";t.textContent=s;document.body.append(t)}',(SCRIPTS/'onlyoffice-js-worker.js').read_text())
            result=page.evaluate('''async()=>{const r=McelOnlyOfficePrograms.runWorker('javascript',{id:'test',source:'sheet.write("A2",sheet.getNumber("A1")*2); return typeof globalThis.document',active_sheet:'Sheet1',workbook_snapshot:{sheets:{Sheet1:{cells:{A1:{value:5}}}}}});return await r.promise}''')
            assert result['ok'] and result['value']=='undefined' and result['writes'][0]['value']==10 and result['dependencies']==['A1']
            for mode in ('timeout','cancel'):
                result=page.evaluate('''async mode=>{const r=McelOnlyOfficePrograms.runWorker('javascript',{id:'test',source:'while(true){}',active_sheet:'Sheet1',workbook_snapshot:{}},100);if(mode==='cancel')r.cancel();try{await r.promise}catch(e){return e.message}}''',mode)
                assert result == ('EXECUTION_TIMEOUT' if mode=='timeout' else 'EXECUTION_CANCELLED')
            assert page.locator('iframe').count()==0
        finally: browser.close()


def test_actual_program_storage_revision_and_isolation(tmp_path):
    from main_computer.onlyoffice_programs import program_path, read_program, update_program
    def write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        temp=path.with_suffix('.tmp');temp.write_bytes(data);temp.replace(path)
    one=tmp_path/'One.xlsx';two=tmp_path/'Two.xlsx'
    one.write_bytes(b'workbook-one');two.write_bytes(b'workbook-two')
    a=program_path(tmp_path,one);b=program_path(tmp_path,two)
    assert read_program(a)['revision']==''
    doc={'thread':'thread-1','cells':{'["Sheet1","A1"]':{'sheet':'Sheet1','cell':'A1','language':'python','source':'2+2','history':[]}}}
    saved=update_program(a,'',doc,write);assert saved['revision']
    with pytest.raises(ValueError,match='PROGRAM_REVISION_CONFLICT'):
        update_program(a,'',{'thread':'wrong','cells':{}},write)
    assert read_program(a)['cells']==doc['cells']
    assert read_program(b)['cells']=={}
    with pytest.raises(ValueError):program_path(tmp_path,tmp_path.parent/'outside.xlsx')
    assert one.read_bytes()==b'workbook-one'
