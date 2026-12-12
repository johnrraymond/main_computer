"""Native route, MCEL capability dispatch and isolated-editor bridge acceptance."""
from pathlib import Path
import ast
from urllib.parse import urlsplit
import pytest
from main_computer.mcel_onlyoffice_application import render_onlyoffice_page
from main_computer.mcel_applications_registry import read_registry
from main_computer.mcel_scaffolding.package_validator import validate_package_path
from tools.mcel_phase2b_browser import launch_semantic_browser, BrowserUnavailable

ROOT=Path(__file__).resolve().parents[1]


def test_native_route_and_package():
    assert validate_package_path(ROOT/'mcel_apps/onlyoffice').ok
    assert next(x for x in read_registry(ROOT)['apps'] if x['id']=='onlyoffice')['mount']=='semantic'
    tree=ast.parse((ROOT/'main_computer/viewport_route_dispatch.py').read_text(encoding='utf-8'))
    nodes=[n for n in tree.body if (isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in {'_SEMANTIC_CANONICAL_APPLICATIONS','_SEMANTIC_TASK_TABS'} for t in n.targets)) or (isinstance(n,ast.FunctionDef) and n.name=='_semantic_canonical_route')]
    from main_computer.mcel_navigation_contract import TASK_MANAGER_VIEW_TABS
    ns={'urlsplit':urlsplit,'TASK_MANAGER_VIEW_TABS':TASK_MANAGER_VIEW_TABS};exec(compile(ast.Module(body=nodes,type_ignores=[]),'route-selection','exec'),ns)
    for prefix in ('applications','app','apps'):
        assert ns['_semantic_canonical_route']('/'+prefix+'/onlyoffice')==('onlyoffice',None)
    page=render_onlyoffice_page(ROOT)
    assert 'mcel-onlyoffice-root' in page and 'mountHardenedOnlyOffice' not in page and 'onlyofficeLoadApiScript' not in page
    assert '"appId":"onlyoffice"' in page and '"eligible":true' in page
    spa=(ROOT/'main_computer/web/applications.html').read_text(encoding='utf-8')
    assert 'applications/scripts/onlyoffice-app.js' not in spa and 'applications/apps/onlyoffice.html' not in spa


@pytest.fixture(scope='module')
def browser():
    pw=pytest.importorskip('playwright.sync_api')
    with pw.sync_playwright() as p:
        try:b,_=launch_semantic_browser(p)
        except BrowserUnavailable as exc:pytest.skip(str(exc))
        try:yield b
        finally:b.close()


STUB='''<script>
for(const name of ['localStorage','sessionStorage']){const values=new Map();Object.defineProperty(window,name,{value:{getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,String(v)),removeItem:k=>values.delete(k),clear:()=>values.clear(),key:i=>[...values.keys()][i]??null,get length(){return values.size;}}});}
window.programs={};window.calls=[];window.books=[{path:'Probe.xlsx',bytes:12},{path:'Book.xlsx',bytes:12},{path:'Book2.xlsx',bytes:12}];window.badConfig=false;window.saveError=0;
window.fetch=async(url,opts)=>{const a=JSON.parse(opts.body||'{}');calls.push([url,a]);let d={ok:true};
if(url.endsWith('/files'))d.files=books;
else if(url.endsWith('/status'))Object.assign(d,{server_probe:{ok:true},public_url:'https://onlyoffice.main-computer.localhost:18086'});
else if(url.endsWith('/config'))Object.assign(d,{hardened_editor_origin:!badConfig,public_url:'https://onlyoffice.main-computer.localhost:18086',config:{document:{key:'shared'}}});
else if(url.endsWith('/create')||url.endsWith('/upload')){if(books.some(b=>b.path.toLowerCase()===a.path.toLowerCase()))return {ok:false,status:400,json:async()=>({ok:false,error:'OVERWRITE_REQUIRES_EXPLICIT_SESSION_RECOVERY'})};books.push({path:a.path,bytes:15});d.path=a.path;}
else if(url.endsWith('/program')){let current=programs[a.path]||{revision:'',thread:'',cells:{}};if(a.document){if(a.revision!==current.revision)return {ok:false,status:400,json:async()=>({ok:false,error:'PROGRAM_REVISION_CONFLICT'})};current=programs[a.path]={...a.document,revision:String(Date.now())};}d.document=current;}
else if(url.endsWith('/force-save'))d.command_response={error:saveError};
else throw Error('Unexpected endpoint '+url);
return {ok:true,json:async()=>d};};
</script>'''


def assert_workspace_geometry(page, advanced=False):
    def region(name):
        box=page.locator(f'[data-mcel-region="interface-region:onlyoffice.{name}"]').bounding_box()
        assert box and box['width']>0 and box['height']>0, (name,box)
        return box
    editor=region('editor')
    root=page.locator('#mcel-onlyoffice-root').bounding_box()
    host=page.locator('#onlyoffice-editor-host').bounding_box()
    assert abs(root['y']) <= 1 and abs(root['height']-page.viewport_size['height']) <= 1, root
    assert page.locator('[data-mcel-viewport-height]').count()==1
    assert abs(editor['y']-root['y']) <= 1, (editor,root)
    assert abs(editor['height']-root['height']) <= 1
    assert abs(host['y']-root['y']) <= 1, (host,root)
    assert abs(host['height']-root['height']) <= 1, (host,root)
    iframe=page.locator('#onlyoffice-editor-host > iframe')
    if iframe.count():
        box=iframe.bounding_box()
        assert abs(box['y']-root['y']) <= 1 and abs(box['height']-root['height']) <= 1, (box,root)
    for name in ('header','library','activity'):
        panel=region(name)
        assert panel['x']+panel['width'] <= editor['x']+1, (name,panel,editor)
    # Saved Revisions remains visible when Advanced is closed, so the
    # inspection lane must remain allocated in both disclosure states.
    lane=page.locator('#mcel-onlyoffice-root [data-mcel-natural-scroller="inspection"]')
    assert lane.count()==1 and lane.is_visible()
    inspection=lane.bounding_box()
    assert inspection and inspection['width']>0 and inspection['height']>0
    assert abs(editor['x']+editor['width']-inspection['x']) <= 1, (editor,inspection)
    assert abs(inspection['x']+inspection['width']-root['x']-root['width']) <= 1, (inspection,root)
    assert abs(inspection['y']-root['y']) <= 1
    assert abs(inspection['height']-root['height']) <= 1
    assert page.locator('[data-mcel-region="interface-region:onlyoffice.revision-history"]').is_visible()
    panels=[region('revision-history')]
    if advanced:
        panels.append(region('advanced'))
    else:
        assert not page.locator('[data-mcel-region="interface-region:onlyoffice.advanced"]').is_visible()
    for panel in panels:
        assert inspection['x'] <= panel['x']+1, (panel,inspection)
        assert panel['x']+panel['width'] <= inspection['x']+inspection['width']+1, (panel,inspection)
    if advanced:
        revisions,tools=panels
        assert tools['y']+tools['height'] <= revisions['y']+1 or revisions['y']+revisions['height'] <= tools['y']+1, panels


def test_native_browser_controls_and_port(browser):
    page=browser.new_page(viewport={'width':1400,'height':900})
    try:
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        html=render_onlyoffice_page(ROOT).replace('</head>',STUB+'</head>')
        # Mock only the external spreadsheet editor transport; real MCEL runtime,
        # real capability port, real UI controls and API dispatch remain active.
        html=html.replace('McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{onStatus:', '''McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{mount:(host,data)=>{const f=document.createElement('iframe');f.title='Mock isolated editor';f.srcdoc='<p>Mock isolated editor</p>';host.append(f);return {ready:Promise.resolve(),destroy:()=>f.remove(),attachComment:async text=>{window.comment=text;return 'Attached';}};},onStatus:''')
        page.set_content(html,wait_until='domcontentloaded')
        page.wait_for_function("window.__mcelWorkbench?.app.readState('state:server-status')?.startsWith('Document Server reachable')")
        assert_workspace_geometry(page)
        page.set_viewport_size({'width':980,'height':560})
        assert_workspace_geometry(page)
        page.set_viewport_size({'width':1400,'height':900})
        assert page.locator('#onlyoffice-editor-host').bounding_box()['height']>300
        page.get_by_role('button',name='Probe.xlsx',exact=True).click()
        page.wait_for_function("window.__mcelWorkbench.app.readState('state:active-workbook')==='Probe.xlsx'")
        assert page.locator('#onlyoffice-editor-host > iframe').is_visible()
        assert_workspace_geometry(page)
        for node in ('server-status','refresh-server-status','save-now','reload-editor','open-workbook','upload-workbook'):
            assert page.locator(f'[data-mcel-node="surface-node:onlyoffice.{node}"]').count()==0
        for label in ('Refresh Server Status','Save Now','Reload Editor','Open Workbook','Upload Workbook'):
            assert page.get_by_role('button',name=label,exact=True).count()==0
        from tools.mcel_test_intent_witness import install_intent_witness, execute_intent
        witness=install_intent_witness(page,"onlyoffice","ONLYOFFICE native controls")
        result=execute_intent(page,witness,"save-now")
        assert result['disposition']=='completed'
        page.wait_for_function("window.__mcelWorkbench.app.readState('state:operation-result').startsWith('Force-save requested')")
        page.evaluate("()=>{window.saveError=3}")
        result=execute_intent(page,witness,"save-now")
        assert result['disposition']!='completed'
        page.evaluate("()=>{window.badConfig=true}")
        result=execute_intent(page,witness,"reload-editor")
        assert result['disposition']!='completed'
        assert page.locator('#onlyoffice-editor-host > iframe').is_visible()
        page.evaluate('window.badConfig=false')
        page.get_by_role('button',name='Advanced',exact=True).click()
        page.wait_for_function("document.querySelector('#onlyoffice-advanced-chat-panel')?.textContent?.length>0")
        assert page.locator('#onlyoffice-advanced-chat-panel').is_visible()
        assert_workspace_geometry(page, advanced=True)
        page.evaluate("window.originalEditor=document.querySelector('#onlyoffice-editor-host').firstElementChild")
        page.set_viewport_size({'width':980,'height':560})
        assert_workspace_geometry(page, advanced=True)
        page.set_viewport_size({'width':640,'height':480})
        assert_workspace_geometry(page, advanced=True)
        page.set_viewport_size({'width':980,'height':560})
        page.get_by_role('button',name='Advanced',exact=True).click()
        assert_workspace_geometry(page)
        page.get_by_role('button',name='Advanced',exact=True).click()
        assert_workspace_geometry(page, advanced=True)
        assert page.evaluate("originalEditor===document.querySelector('#onlyoffice-editor-host').firstElementChild")
        page.set_viewport_size({'width':1400,'height':900})
        assert page.locator('#onlyoffice-advanced-chat-notebook').count()==1, page.locator('#onlyoffice-advanced-chat-panel').inner_text()
        result=execute_intent(page,witness,"attach-code",{"language":"python","code":"x=1"})
        assert result['disposition']=='completed'
        assert 'Workbook: Probe.xlsx' in page.evaluate('window.comment')
        assert 'x=1' in page.evaluate('window.comment')
        name=page.locator('[data-mcel-node="surface-node:onlyoffice.new-workbook"] input')
        assert name.input_value()==''
        name.fill('Book.xlsx')
        page.get_by_role('button',name='New XLSX',exact=True).click()
        page.wait_for_function("document.querySelector('#onlyoffice-status').textContent.includes('Workbook already exists')")
        assert not any(url.endswith('/create') for url,a in page.evaluate('window.calls'))
        name.fill('')
        page.get_by_role('button',name='New XLSX',exact=True).click()
        page.wait_for_function("__mcelWorkbench.app.readState('state:active-workbook')==='Book3.xlsx'")
        assert page.evaluate("calls.filter(x=>x[0].endsWith('/create')).map(x=>x[1])")==[{'path':'Book3.xlsx'}]
        assert name.input_value()==''
        page.get_by_role('button',name='Book2.xlsx',exact=True).click()
        page.wait_for_function("__mcelWorkbench.app.readState('state:active-workbook')==='Book2.xlsx'")
        assert page.evaluate("calls.filter(x=>x[0].endsWith('/config')).at(-1)[1].path")=='Book2.xlsx'
        picker=page.locator('#onlyoffice-upload-file')
        assert picker.count()==1 and not picker.is_visible()
        import_button=page.get_by_role('button',name='Import',exact=True)
        assert import_button.bounding_box()['y'] < page.get_by_role('button',name='Advanced',exact=True).bounding_box()['y']
        with page.expect_file_chooser() as cancelled:
            import_button.click()
        cancelled.value.set_files([])
        assert not any(url.endswith('/upload') for url,a in page.evaluate('window.calls'))
        with page.expect_file_chooser() as chooser:
            import_button.click()
        chooser.value.set_files({'name':'Uploaded.xlsx','mimeType':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','buffer':b'example'})
        page.wait_for_function("__mcelWorkbench.app.readState('state:active-workbook')==='Uploaded.xlsx'")
        assert page.evaluate("calls.filter(x=>x[0].endsWith('/upload')).map(x=>x[1])")==[{'path':'Uploaded.xlsx','content_base64':'ZXhhbXBsZQ=='}]
        assert picker.input_value()==''
        assert import_button.is_enabled()
        assert any(x['path']=='Uploaded.xlsx' for x in page.evaluate("__mcelWorkbench.app.readState('state:workbooks')"))
        assert page.evaluate("typeof window.DocsAPI")=='undefined'
        assert not errors,errors
    finally:page.close()


def test_bridge_rejects_nonisolated_origins(browser):
    page=browser.new_page()
    try:
        page.set_content('<div id="host"></div>')
        page.add_script_tag(content=(ROOT/'main_computer/web/applications/scripts/mcel-onlyoffice-port.js').read_text(encoding='utf-8'))
        assert page.evaluate("""()=>{const host=document.querySelector('#host');return [
          {hardened_editor_origin:false,public_url:'https://onlyoffice.main-computer.localhost:18086'},
          {hardened_editor_origin:true,public_url:'http://onlyoffice.main-computer.localhost:18086'},
          {hardened_editor_origin:true,public_url:'https://onlyoffice.main-computer.localhost.evil:18086'},
          {hardened_editor_origin:true,public_url:'https://onlyoffice.main-computer.localhost:18086/path'},
          {hardened_editor_origin:true,public_url:'https://user@onlyoffice.main-computer.localhost:18086'}
        ].every(data=>{try{McelOnlyOfficePort.mountEditor(host,data);return false;}catch(e){return host.children.length===0;}})}""")
    finally:page.close()


def test_native_program_workflow_with_fixture_editor(browser):
    """Real MCEL UI, actual isolated JS worker; only DocsAPI and storage mocked."""
    page=browser.new_page(viewport={'width':1400,'height':900})
    try:
        html=render_onlyoffice_page(ROOT).replace('</head>',STUB+'</head>')
        html=html.replace('McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{onStatus:', '''McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{mount:(host,data)=>{const f=document.createElement('iframe');f.srcdoc='<p>Fixture editor</p>';host.append(f);const cells={A1:{cell:'A1',value:5,formula:''},B1:{cell:'B1',value:'',formula:''},B2:{cell:'B2',value:'',formula:''}};window.fixtureCells=cells;const value=(ref)=>cells[ref]||{cell:ref,value:'',formula:''};return {ready:Promise.resolve(),destroy:()=>f.remove(),workbook:async(op,a)=>{if(op==='getSelection')return {sheet:'Sheet1',range:'B1'};if(op==='getWorkbookSnapshot')return {sheets:[{sheet:'Sheet1',range:'A1:B2',cells:Object.values(cells)}]};if(op==='getCell'||op==='getRange')return {sheet:a.sheet,range:a.range,cells:[value(a.range)]};if(op==='applyWrites'){for(const w of [...(a.guards||[]),...a.writes]){const old=value(w.cell);if(old.value!==w.expected.value||old.formula!==w.expected.formula)throw Error('STALE_CELL');}for(const w of a.writes)cells[w.cell]={cell:w.cell,value:w.value,formula:''};return {applied:a.writes.length};}throw Error('Unexpected workbook command '+op);}};},onStatus:''')
        page.set_content(html,wait_until='domcontentloaded')
        page.wait_for_function("window.__mcelWorkbench?.app.readState('state:server-status')?.startsWith('Document Server reachable')")
        page.get_by_role('button',name='Probe.xlsx',exact=True).click()
        page.wait_for_function("window.__mcelWorkbench.app.readState('state:active-workbook')==='Probe.xlsx'")
        page.get_by_role('button',name='Advanced',exact=True).click()
        page.wait_for_function("programs['Probe.xlsx']?.thread && document.querySelector('.mcel-oo-programs').dataset.ooBusy==='false'")
        def click(action):
            page.locator(f'[data-oo-action="{action}"]').click();page.wait_for_function("document.querySelector('.mcel-oo-programs').dataset.ooBusy==='false'")
        click('load');assert 'Sheet1!B1' in page.locator('[data-oo-target]').inner_text()
        page.locator('[data-oo-source]').fill('sheet.write("B2",sheet.getNumber("A1")*2); return 12;')
        click('save');assert page.evaluate("programs['Probe.xlsx'].cells['[\"Sheet1\",\"B1\"]'].source").endswith('return 12;')
        click('run');assert page.evaluate('fixtureCells.B2.value')==''
        assert '"value": 10' in page.locator('[data-oo-preview]').inner_text(), page.locator('[data-oo-output]').inner_text()
        click('approve');assert page.evaluate('fixtureCells.B2.value')==10 and page.evaluate('fixtureCells.B1.value')==12
        click('ai');assert page.evaluate("chatConsoleState.cells.some(c=>c.type==='ai'&&c.source.includes('Selection:')&&c.source.includes('B1'))")
        page.evaluate('''()=>{const el=renderChatConsoleSnippet({id:'out'},{id:'part'},{id:'snippet',language:'javascript',content:'return 9;',suggested_target_cell_types:['javascript']});el.id='fixture-snippet';document.querySelector('#onlyoffice-advanced-chat-panel').append(el);}''')
        page.locator('#fixture-snippet').get_by_role('button',name='Import to selected cell').click()
        page.wait_for_function("programs['Probe.xlsx'].cells['[\"Sheet1\",\"B1\"]'].source==='return 9;' && document.querySelector('.mcel-oo-programs').dataset.ooBusy==='false'")
        assert page.evaluate("programs['Probe.xlsx'].cells['[\"Sheet1\",\"B1\"]'].history[0].snippet")=='snippet'
    finally:page.close()
