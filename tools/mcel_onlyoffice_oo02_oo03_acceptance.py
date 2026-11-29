"""OO02/03: authenticated real editor, actual workers, deterministic Chat integration.

Live AI inference is optional and separately identified. No legacy workbooks.
"""
from __future__ import annotations

import argparse
import io
import zipfile
from xml.etree import ElementTree as ET
from urllib.parse import urlsplit
import json
from pathlib import Path
import tempfile
import time
import uuid

from tools.mcel_functional_auth import ORIGIN, new_context
from tools.mcel_phase2b_browser import launch_semantic_browser
from tools.mcel_onlyoffice_full_functional_acceptance import (
    API, ask_ai, download_path, editor_frame, failure_details, import_book,
    open_advanced, open_app, reported_cleanup, require, select_book, write_fixture,
    xlsx_values,
)
from tools.mcel_onlyoffice_oo01_acceptance import diagnostic_create, read

REPORT = Path('runtime/reports/mcel_onlyoffice_oo02_oo03_acceptance/report.json')
PANEL = '.mcel-oo-programs'


def idle(app, timeout=150000):
    app.wait_for_function("document.querySelector('.mcel-oo-programs')?.dataset.ooBusy==='false'", timeout=timeout)


def click(app, action, timeout=150000):
    app.locator(f'[data-oo-action="{action}"]').click(timeout=timeout)
    idle(app, timeout)


def definition(app):
    result=app.evaluate('''async()=>{const a=__mcelWorkbench.app,r=await a.execute('intent:read-program');return {receipt:r,value:r.disposition==='completed'?JSON.parse(a.readState('state:program-result')):null};}''')
    require(result['receipt']['disposition']=='completed', 'Program metadata read refused')
    return result['value']['document']


def select_b1(page, canvas):
    box=canvas.bounding_box()
    canvas.click(position={'x':min(140,box['width']//3),'y':min(120,box['height']//3)})
    page.keyboard.press('Control+Home')
    page.keyboard.press('ArrowRight')


def number(app, ref):
    return float(read(app,'getCell',{'sheet':'Sheet1','range':ref})['result']['cells'][0]['value'])


def proposal(app, language, source, result):
    app.locator('[data-oo-language]').select_option(language)
    app.locator('[data-oo-source]').fill(source)
    click(app,'run')
    text=app.locator('[data-oo-preview]').inner_text()
    # Record only deterministic fixture status, not generated code, prompts or grants.
    if not text:
        output=app.locator('[data-oo-output]').inner_text()
        categories=('EXECUTION_TIMEOUT','EXECUTION_CANCELLED','WORKER_FAILED','Could not load Pyodide','Could not initialize Pyodide','BASIC_RUNTIME_NOT_INSTALLED','BASIC_COMPILER_ERROR','Could not initialize wwwBASIC','STALE_OR_OUTSIDE_SNAPSHOT')
        result.setdefault('worker_diagnostics',{})[language]=next((c for c in categories if c in output),'worker-error-or-no-proposal')
        raise AssertionError(language+' produced no write preview: '+result['worker_diagnostics'][language])
    values=json.loads(text)
    require(bool(values['writes']), language+' did not propose a value write')
    return values['writes']



def verify_durable_save(page, app, ctx, config, path, result, *, seconds=120):
    """Verify the actual authenticated XLSX download, not the live editor cache."""
    diag = result.setdefault('durable_save', {})
    diag['checkpoint'] = 'settle-editor'
    page.wait_for_timeout(3000)
    diag['checkpoint'] = 'force-save'
    receipt = app.evaluate("async()=>await __mcelWorkbench.app.execute('intent:save-now')")
    require(receipt['disposition'] == 'completed', 'Force-save refused')
    diag['checkpoint'] = 'download-grant'
    url = ORIGIN + download_path(config, path)
    expected = {'B1': 34, 'B2': 11, 'B3': 23, 'B4': 44}
    deadline = time.monotonic() + seconds
    diag['attempts'] = 0
    while time.monotonic() < deadline:
        diag['checkpoint'] = 'authenticated-download'
        diag['attempts'] += 1
        response = ctx.request.get(url, timeout=15000)
        # BrowserRequest returns BrowserResponse, not Playwright APIResponse.
        diag['http'] = response.status
        if response.status == 200:
            diag['checkpoint'] = 'verify-xlsx-values'
            values = xlsx_values(response.body())
            diag['matching_cells'] = {ref: values.get(ref) == value for ref, value in expected.items()}
            if all(diag['matching_cells'].values()):
                diag['checkpoint'] = 'complete'
                return
        page.wait_for_timeout(1000)
    raise AssertionError('Native XLSX results not durably saved')


def verify_literal_export_bytes(raw, diagnostics):
    """Independently verify native XLSX types and absence of executable formulas."""
    ns = {'x': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    with zipfile.ZipFile(io.BytesIO(raw)) as book:
        workbook = ET.fromstring(book.read('xl/workbook.xml'))
        require([s.get('name') for s in workbook.findall('x:sheets/x:sheet', ns)] == ['Variables'], 'Wrong export worksheet')
        sheet = ET.fromstring(book.read('xl/worksheets/sheet1.xml'))
        cells = {c.get('r'): c for c in sheet.findall('.//x:sheetData/x:row/x:c', ns)}
        strings = []
        if 'xl/sharedStrings.xml' in book.namelist():
            strings = [''.join(t.text or '' for t in si.findall('.//x:t', ns)) for si in ET.fromstring(book.read('xl/sharedStrings.xml')).findall('x:si', ns)]
        def text(cell):
            if cell.get('t') == 'inlineStr':
                return ''.join(t.text or '' for t in cell.findall('.//x:t', ns))
            if cell.get('t') == 's':
                return strings[int(cell.findtext('x:v', namespaces=ns))]
            return None
        numeric, literal = cells['C2'], cells['C3']
        diagnostics.update({'native_no_formulas': not any(c.find('x:f', ns) is not None for c in cells.values()),
                            'native_numeric_type': numeric.get('t', 'n') == 'n',
                            'native_literal_type': literal.get('t') in ('inlineStr', 's'),
                            'native_literal_exact': text(literal) == '=1+2'})
        require(diagnostics['native_no_formulas'], 'Exported XLSX contains executable formulas')
        require(diagnostics['native_numeric_type'] and float(numeric.findtext('x:v', namespaces=ns)) == 42, 'Exported XLSX lost numeric value')
        require(diagnostics['native_literal_type'] and diagnostics['native_literal_exact'], 'Exported XLSX lost literal text')
        require(text(cells['A2']) == 'total' and text(cells['A3']) == 'literal', 'Exported XLSX variable mapping incorrect')


def run(report=REPORT, *, authorize_disposable_writes=False, live_ai=False):
    if not authorize_disposable_writes:
        raise ValueError('Explicit --authorize-disposable-writes required')
    from playwright.sync_api import sync_playwright
    suffix=uuid.uuid4().hex[:12]; first=f'OO02-03-{suffix}.xlsx'; second=f'OO02-03-other-{suffix}.xlsx'
    result={'schema':'mcel.onlyoffice.oo02-oo03.v1','status':'FAIL','checks':[],'failed_stage':'setup','workbooks':[first,second], 'live_ai':'NOT_RUN'}
    def stage(name, fn):
        result['failed_stage']=name; print('OO02_03',name,'BEGIN',flush=True)
        value=fn();result['checks'].append(name);result['failed_stage']=None;print('OO02_03',name,'PASS',flush=True);return value
    try:
        with tempfile.TemporaryDirectory(prefix='mcel-oo02-03-') as tmp, sync_playwright() as pw:
            fixture=Path(tmp)/first;write_fixture(fixture,list(range(1,11)))
            browser,_=launch_semantic_browser(pw)
            with reported_cleanup(result,'browser-close',browser.close):
                ctx=new_context(browser,ORIGIN,viewport={'width':1440,'height':900})
                with reported_cleanup(result,'session-revocation',ctx.close):
                    page=ctx.new_page();app=stage('authenticated-native-app',lambda:open_app(page,ORIGIN))
                    stage('independent-workbook',lambda:diagnostic_create(page,app,second,result))
                    config=stage('import-disposable-xlsx',lambda:import_book(page,app,fixture))
                    canvas,_=stage('real-editor-ready',lambda:editor_frame(page,app,config))
                    select_b1(page,canvas)
                    def advanced():
                        open_advanced(app);idle(app)
                        click(app,'load');require('Sheet1!B1' in app.locator('[data-oo-target]').inner_text(),'Selected code cell is wrong')
                    stage('advanced-live-selection',advanced)
                    thread=stage('linked-chat',lambda:definition(app)['thread']);require(bool(thread),'Workbook has no linked chat')
                    def save_code():
                        app.locator('[data-oo-language]').select_option('javascript');app.locator('[data-oo-source]').fill('return 123;');click(app,'save')
                        require(definition(app)['cells']['["Sheet1","B1"]']['source']=='return 123;','Code definition not persisted')
                    stage('save-code-definition',save_code)
                    def js():
                        writes=proposal(app,'javascript','sheet.write("B2", sheet.getNumber("A1") + 10); return sheet.getNumber("A2") + 100;',result)
                        require({w['cell']:w['value'] for w in writes}=={'B1':102,'B2':11},'Incorrect JS preview')
                        require(read(app,'getCell',{'sheet':'Sheet1','range':'B2'})['result']['cells'][0]['value'] in ('',None),'Write applied before approval')
                        click(app,'approve');require(number(app,'B1')==102 and number(app,'B2')==11,'Approved JS result not in live editor')
                    stage('javascript-preview-and-approved-write',js)
                    def discard():
                        proposal(app,'javascript','sheet.write("B2",999);',result);click(app,'discard')
                        require(number(app,'B2')==11 and app.locator('[data-oo-preview]').inner_text()=='','Discard changed the workbook')
                    stage('discard-preview',discard)
                    def py():
                        writes=proposal(app,'python','sheet.write("B3", sheet.get_number("A3") + 20)\nNone',result)
                        require(any(w['cell']=='B3' and float(w['value'])==23 for w in writes),'Incorrect Python preview')
                        click(app,'approve');require(number(app,'B3')==23,'Python write not observed')
                    stage('python-live-read-write',py)
                    def basic():
                        writes=proposal(app,'basic','PRINT GETNUMBER("A4") + 30',result)
                        require(any(w['cell']=='B1' and float(w['value'])==34 for w in writes),'Incorrect BASIC result')
                        click(app,'approve');require(number(app,'B1')==34,'BASIC result not observed')
                    stage('basic-live-read-result',basic)
                    def basic_write():
                        writes=proposal(app,'basic','CALL SETCELL("B4", GETNUMBER("A4") + 40)',result)
                        require(any(w['cell']=='B4' and float(w['value'])==44 for w in writes),'Incorrect BASIC explicit write preview')
                        click(app,'approve');require(number(app,'B4')==44,'BASIC explicit write not observed')
                    stage('basic-explicit-approved-write',basic_write)
                    def stale():
                        proposal(app,'javascript','sheet.write("B2",sheet.getNumber("A1")+999);',result)
                        # Change a dependency using the already-certified native OO01 interface.
                        from tools.mcel_onlyoffice_oo01_acceptance import write
                        a=read(app,'getCell',{'sheet':'Sheet1','range':'A1'});old=a['result']['cells'][0]
                        write(app,a,[{'sheet':'Sheet1','cell':'A1','kind':'value','value':500,'expected':{'value':old['value'],'formula':old['formula']}}])
                        click(app,'approve');require('STALE_DEPENDENCY' in app.locator('[data-oo-output]').inner_text() and number(app,'B2')==11,'Stale dependency not refused')
                    stage('stale-dependency-refused',stale)
                    def context():
                        click(app,'ai')
                        require(app.evaluate('''()=>chatConsoleState.cells.some(c=>c.type==='ai'&&c.source.includes('Selection:')&&c.source.includes('B1')&&c.source.includes('34'))'''),'Live range missing from AI prompt')
                    stage('ai-selection-context',context)
                    def snippet():
                        # Deterministic output fixture; use the actual shared snippet renderer/button.
                        app.evaluate('''()=>{const fixture=renderChatConsoleSnippet({id:'oo-fixture'},{id:'oo-part'},{id:'oo-snippet',language:'javascript',content:'return 77;',suggested_target_cell_types:['javascript']});fixture.id='oo-snippet-fixture';document.querySelector('#onlyoffice-advanced-chat-panel').append(fixture);}''')
                        app.locator('#oo-snippet-fixture').get_by_role('button',name='Import to selected cell').click();idle(app)
                        doc=definition(app);entry=doc['cells']['["Sheet1","B1"]'];require(entry['source']=='return 77;' and entry['history'][-1]['snippet']=='oo-snippet','Snippet import/provenance not persisted')
                        app.locator('[data-oo-source]').fill('return 88;');click(app,'save')
                        app.locator('[data-oo-history]').select_option('0');click(app,'restore');require(definition(app)['cells']['["Sheet1","B1"]']['source']=='return 77;','Imported version not restored')
                    stage('chat-snippet-import-and-restore',snippet)
                    if live_ai:
                        stage('live-ai-inference',lambda:ask_ai(app,'Reply with OO0203_AI_OK and nothing else.',output_pattern='OO0203_AI_OK',timeout=180000));result['live_ai']='PASS'
                    stage('durable-save',lambda:verify_durable_save(page,app,ctx,config,first,result))
                    def other():
                        select_book(page,app,second);idle(app);doc=definition(app)
                        require(not doc['cells'] and doc['thread']!=thread,'Code or linked thread leaked into another workbook')
                    stage('workbook-metadata-isolation',other)
                    def reopen():
                        select_book(page,app,first);idle(app);doc=definition(app)
                        require(doc['thread']==thread and doc['cells']['["Sheet1","B1"]']['source']=='return 77;' and doc['cells']['["Sheet1","B1"]']['history'],'Code/thread association did not survive reopen')
                        require(number(app,'B1')==34 and number(app,'B2')==11 and number(app,'B3')==23 and number(app,'B4')==44,'Reopened values changed')
                    stage('reopen-code-thread-and-values',reopen)
                    def exported():
                        # Use the real export endpoint, then navigate to the returned native link.
                        data=app.evaluate('''async thread=>{const r=await fetch('/api/applications/chat-console/shared-variables/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({variables:{total:42,literal:'=1+2'},source:{thread_id:thread}})});return r.json();}''',thread)
                        require(data.get('ok') and data.get('spreadsheet_url','').startswith('/applications/onlyoffice?chat_vars='),'Native variable link missing')
                        next_page=ctx.new_page()
                        configs=[]
                        def record_config(response):
                            if urlsplit(response.url).path == API+'config' and response.request.method == 'POST':
                                configs.append(response)
                        next_page.on('response', record_config)
                        try:
                            next_page.goto(ORIGIN+data['spreadsheet_url'],wait_until='domcontentloaded',timeout=120000)
                            deadline=time.monotonic()+120;target=None
                            while time.monotonic()<deadline:
                                for frame in next_page.frames:
                                    if '/applications/onlyoffice' in frame.url and frame.locator('#mcel-onlyoffice-root').count():
                                        if frame.evaluate("window.__mcelWorkbench?.app.readState('state:active-workbook')?.startsWith('Chat variables-')"):
                                            target=frame;break
                                if target:break
                                next_page.wait_for_timeout(200)
                            require(target is not None,'Native variable workbook did not open')
                            path=target.evaluate("__mcelWorkbench.app.readState('state:active-workbook')")
                            result['workbooks'].append(path)
                            diag=result.setdefault('variable_export',{})
                            matching=[r for r in configs if r.request.post_data_json.get('path')==path]
                            require(bool(matching),'Native export configuration not observed')
                            config_response=matching[-1]
                            require(config_response.status==200,'Native export configuration refused')
                            response=ctx.request.get(ORIGIN+download_path(config_response.json(),path),timeout=15000)
                            diag['download_http']=response.status
                            require(response.status==200,'Native export download refused')
                            verify_literal_export_bytes(response.body(),diag)
                            numeric=read(target,'getCell',{'sheet':'Variables','range':'C2'})['result']['cells'][0]
                            require(float(numeric['value'])==42 and numeric['formula']=='','Numeric variable missing or misclassified')
                            literal=read(target,'getCell',{'sheet':'Variables','range':'C3'})['result']['cells'][0]
                            diag['live_literal_exact']=literal['value']=='=1+2'
                            diag['live_formula_empty']=literal['formula']==''
                            require(diag['live_literal_exact'],'Live editor changed exported literal text')
                            require(diag['live_formula_empty'],'Live editor classified literal text as a formula')
                            require(definition(target)['thread']==thread,'Exported workbook lost originating thread')
                        finally:next_page.close()
                    stage('chat-variable-native-xlsx-export',exported)
        result['status']='PASS_LIVE_OO02_OO03' if live_ai else 'PASS_LIVE_OO02_OO03_INTEGRATION'
    except Exception as exc:
        result['failed_stage']=result['failed_stage'] or 'test-infrastructure';result.update(failure_details(exc));print('OO02_03',result['failed_stage'],'FAIL',result['failure_reason'],flush=True)
    finally:
        report=Path(report);report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--authorize-disposable-writes',action='store_true')
    parser.add_argument('--live-ai',action='store_true',help='Additionally run actual configured model inference')
    args=parser.parse_args()
    data=run(authorize_disposable_writes=args.authorize_disposable_writes,live_ai=args.live_ai)
    print('OO02_03_OVERALL',data['status'],'report=',REPORT,flush=True)
    raise SystemExit(0 if data['status'].startswith('PASS_') else 1)
