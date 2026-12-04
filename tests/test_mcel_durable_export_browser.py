"""Generated native hosts + actual signed handler methods, isolated DOM transport."""
from test_mcel_resource_activation_pilot import browser
from test_mcel_durable_export_receipts import Handler, EXPORT_ROUTE, LOOKUP_ROUTE, books
from test_mcel_chat_console_p4_canonical_mount import page_with_storage
from test_mcel_onlyoffice_native import STUB
from main_computer.mcel_chat_console_host import render_chat_console_page
from main_computer.mcel_onlyoffice_application import render_onlyoffice_page
from main_computer.onlyoffice_programs import program_path
import json


def setup_chat(browser, h, *, embedded=False):
    if embedded:
        from test_mcel_nested_navigation_enrollment import open_host,open_workbook,open_chat
        p,f=open_host(browser);open_workbook(f,'Probe.xlsx');open_chat(f)
        target=f
    else:
        p=page_with_storage(browser,render_chat_console_page());target=p
    p.expose_function('e1cCall',lambda body:h.call(EXPORT_ROUTE,body))
    target.evaluate('''()=>{window.__exports=[];window.__opened=[];window.__lose=true;const previous=window.fetch;window.fetch=async(url,opts)=>{
      if(url!=="/api/applications/chat-console/shared-variables/export")return previous(url,opts);
      const body=JSON.parse(opts.body);__exports.push(body);const [status,data]=await (window.e1cCall||parent.e1cCall)(body);
      if(__lose){__lose=false;throw Error("fixture lost acknowledgement");}return {ok:status===200,status,json:async()=>data};
    };window.open=url=>{__opened.push(url);return null;};chatConsoleState.variables={total:42,literal:"=1+2"};renderChatConsoleNotebook();}''')
    return p,target


def test_actual_chat_retry_survives_lost_acknowledgement_and_distinct_intent(browser,tmp_path,monkeypatch):
    monkeypatch.setenv('MAIN_COMPUTER_HARDENED_CANDIDATE','1');h=Handler(tmp_path)
    p,f=setup_chat(browser,h)
    try:
        result=f.evaluate('''async()=>{try{await exportChatConsoleVariablesToSpreadsheet();}catch(e){return e.message;}}''');assert 'lost acknowledgement' in result
        assert len(books(h))==1
        f.evaluate('()=>{chatConsoleState.variables.total=999;}')
        r=f.evaluate('()=>exportChatConsoleVariablesToSpreadsheet()');assert r['status']=='completed' and len(books(h))==1
        assert f.evaluate('()=>__exports[0].operation_id===__exports[1].operation_id&&__exports[1].variables.total===42&&__opened[0].endsWith(__exports[0].operation_id)')
        assert f.get_by_role('link',name='Open workbook link').get_attribute('href')==r['spreadsheet_url']
        r2=f.evaluate('()=>exportChatConsoleVariablesToSpreadsheet({fresh:true})');assert r2['path']!=r['path'] and len(books(h))==2
    finally:p.close()


def test_actual_embedded_chat_exports_without_replacing_workbook(browser,tmp_path,monkeypatch):
    monkeypatch.setenv('MAIN_COMPUTER_HARDENED_CANDIDATE','1');h=Handler(tmp_path)
    p,f=setup_chat(browser,h,embedded=True)
    try:
        before=f.evaluate('()=>__mcelWorkbench.navigationReport()');thread=f.evaluate('chatConsoleState.id')
        f.evaluate('()=>__lose=false');r=f.evaluate('()=>exportChatConsoleVariablesToSpreadsheet()')
        assert len(books(h))==1 and r['status']=='completed'
        assert f.evaluate('()=>__mcelWorkbench.navigationReport()')==before
        assert p.evaluate('()=>__mcelApplicationsShell.getActive()')=='onlyoffice'
        assert json.loads(program_path(h._onlyoffice_root(),books(h)[0]).read_text())['thread']==thread
    finally:p.close()


def test_actual_onlyoffice_receipt_address_is_read_only(browser,tmp_path,monkeypatch):
    monkeypatch.setenv('MAIN_COMPUTER_HARDENED_CANDIDATE','1');h=Handler(tmp_path)
    from test_mcel_durable_export_receipts import op,submit
    id=op();_,r=submit(h,id)
    html=render_onlyoffice_page();needle="const params=new URL(location.href).searchParams";assert html.count(needle)==1
    html=html.replace(needle,'const params=new URLSearchParams("chat_vars='+id+'")')
    anchor="McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{onStatus:"
    assert html.count(anchor)==1
    html=html.replace(anchor,'''McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{mount:(host,data)=>{const f=document.createElement('iframe');f.srcdoc='<p>Fixture editor</p>';host.append(f);return {ready:Promise.resolve(),destroy:()=>f.remove()};},onStatus:''')
    stub=STUB.replace("if(url.endsWith('/files'))d.files=books;", "if(url.endsWith('/files'))d.files=[{path:"+json.dumps(r['path'])+",bytes:12}];else if(url.endsWith('/import-chat-variables')){const [status,result]=await e1cLookup(a);return {ok:status===200,status,json:async()=>result};}")
    html=html.replace('</head>',stub+'</head>');p=browser.new_page(viewport={'width':1280,'height':800});p.set_default_timeout(15000)
    p.expose_function('e1cLookup',lambda body:h.call(LOOKUP_ROUTE,body));p.route('**/*',lambda route:route.abort())
    try:
        for _ in range(2):
            p.set_content(html,wait_until='load');p.wait_for_function('name=>window.__mcelWorkbench?.app.readState("state:active-workbook")===name',arg=r['path'])
            assert p.evaluate('()=>calls.filter(([url])=>url.endsWith("/import-chat-variables")).length')==1
            assert not p.evaluate('()=>calls.some(([url])=>url.endsWith("/create")||url.endsWith("/upload"))')
            assert len(books(h))==1
            p.evaluate('()=>__mcelWorkbench.app.unmount()')
    finally:p.close()


def test_fresh_source_document_recovers_persisted_intent(browser,tmp_path,monkeypatch):
    monkeypatch.setenv('MAIN_COMPUTER_HARDENED_CANDIDATE','1');h=Handler(tmp_path)
    p,f=setup_chat(browser,h)
    try:
        f.evaluate('''async()=>{try{await exportChatConsoleVariablesToSpreadsheet();}catch(e){}}''')
        saved=f.evaluate('()=>({thread:chatConsoleState.id,record:localStorage.getItem(chatConsoleExportKey(chatConsoleState.id))})')
        assert len(books(h))==1 and json.loads(saved['record'])['state']=='pending'
    finally:p.close()
    p,f=setup_chat(browser,h)
    try:
        f.evaluate('''saved=>{chatConsoleState.id=saved.thread;localStorage.setItem(chatConsoleExportKey(saved.thread),saved.record);chatConsoleState.variables={total:999};__lose=false;}''',saved)
        receipt=f.evaluate('()=>exportChatConsoleVariablesToSpreadsheet()')
        assert receipt['operation_id']==json.loads(saved['record'])['id'] and len(books(h))==1
        assert f.evaluate('()=>__exports[0].variables.total')==42
    finally:p.close()
