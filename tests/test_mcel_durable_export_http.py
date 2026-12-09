"""Full browser/TLS navigation witness with disposable storage and mock external Docs.
Run separately from isolated gate; requires permitted browser loopback navigation.
"""
import os
from pathlib import Path
import subprocess
import sys
ROOT=Path(__file__).resolve().parents[1]


def test_export_opens_independent_tab_and_refresh_is_read_only():
    script=r'''
from pathlib import Path
from tempfile import TemporaryDirectory
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs,urlencode
import json,sys
from types import SimpleNamespace
sys.path.insert(0,str(Path.cwd()/'tests'))
from test_mcel_durable_export_receipts import Chat,Office,EXPORT_ROUTE,LOOKUP_ROUTE
from main_computer.auth_bootstrap import BootstrapAuthority,BootstrapServer,generate_tls_certificate,provision
from main_computer.auth_bootstrap_service_deployment import RegisteredHandler
from main_computer.hardened_ingress import AssertionVerifier,admit
from tools.mcel_onlyoffice_cutover import ProbeHandler,running,auth_cookie,DEV
from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
from main_computer.mcel_chat_console_host import render_chat_console_page
from main_computer.mcel_onlyoffice_application import render_onlyoffice_page
from tools.mcel_phase2b_browser import launch_semantic_browser
from playwright.sync_api import sync_playwright
shell=render_applications_shell_candidate(canonical_promoted=True)
chat=render_chat_console_page(promoted=True)
# Mock only the unavailable external DocsAPI editor, not the export or receipt.
office=render_onlyoffice_page();anchor="McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{onStatus:"
assert office.count(anchor)==1
office=office.replace(anchor,"McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{mount:(host,data)=>{const f=document.createElement('iframe');f.srcdoc='<p>Fixture editor</p>';host.append(f);return {ready:Promise.resolve(),destroy:()=>f.remove()};},onStatus:")
class App(Chat,Office,ProbeHandler):
    def _read_json(self):return json.loads(self.rfile.read(int(self.headers['Content-Length'])))
    def do_GET(self):
        if not admit(self,'GET'):return
        u=urlsplit(self.path);child=parse_qs(u.query).get('mcel-shell-child')==['1']
        if u.path not in ('/applications','/applications/chat-console','/applications/onlyoffice'):
            self._send_json({'ok':False},404);return
        text=(chat if u.path.endswith('/chat-console') else office) if child else shell
        raw=text.encode();self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_POST(self):
        if not admit(self,'POST'):return
        self.server.calls.append(self.path)
        if self.path==EXPORT_ROUTE:self._handle_chat_console_shared_variables_export()
        elif self.path==LOOKUP_ROUTE:self._handle_onlyoffice_import_chat_variables()
        elif self.path=='/api/applications/onlyoffice/files':self._send_json({'ok':True,'files':[{'path':p.name,'bytes':p.stat().st_size} for p in self._onlyoffice_root().glob('*.xlsx')]})
        elif self.path=='/api/applications/onlyoffice/status':self._send_json({'ok':True,'server_probe':{'ok':True},'public_url':'https://onlyoffice.main-computer.localhost:18086'})
        elif self.path=='/api/applications/onlyoffice/config':self._send_json({'ok':True,'hardened_editor_origin':True,'public_url':'https://onlyoffice.main-computer.localhost:18086','config':{'document':{'key':'fixture'}}})
        else:self._send_json({'ok':False,'error':'FIXTURE_UNADMITTED'},404)
with TemporaryDirectory(prefix='mcel-export-browser-') as tmp:
    root=Path(tmp);state=root/'auth';proof=provision(state);cert,key,_=generate_tls_certificate(state);authority=BootstrapAuthority(state)
    with running(ThreadingHTTPServer(('127.0.0.1',0),App)) as app:
        app.debug_root=root;app.config=SimpleNamespace(onlyoffice_storage_root=Path('workbooks'));app.signal=lambda *a,**kw:None;app.mc_gateway_verifier=AssertionVerifier(authority);app.calls=[]
        with running(BootstrapServer(('127.0.0.1',0),authority,cert=cert,key=key,isolated_backend_ports={'dev':app.server_port})) as gateway:
            gateway.RequestHandlerClass=RegisteredHandler
            cookie=auth_cookie(gateway,proof,cert);name,value=cookie.split('=',1);origin=f'https://{DEV}:{gateway.server_port}'
            with sync_playwright() as pw:
                browser,_=launch_semantic_browser(pw);context=browser.new_context(ignore_https_errors=True,viewport={'width':1280,'height':900})
                try:
                    context.add_cookies([{'name':name,'value':value,'url':origin,'secure':True,'httpOnly':True}])
                    p=context.new_page();p.set_default_timeout(30000);p.goto(origin+'/applications/chat-console',wait_until='domcontentloaded')
                    p.frame_locator('#mcel-shell-frame').locator('#chat-console-app').wait_for()
                    f=p.locator('#mcel-shell-frame').element_handle().content_frame();f.wait_for_function('window.chatConsoleState?.id||typeof chatConsoleState!=="undefined"&&chatConsoleState?.id')
                    f.evaluate('()=>{chatConsoleState.variables={total:42};saveChatConsoleState("fixture export");renderChatConsoleNotebook();}')
                    with p.expect_popup() as pending:
                        f.get_by_role('button',name='Export variables to spreadsheet').click()
                    dest=pending.value;dest.set_default_timeout(30000)
                    f.get_by_role('link',name='Open workbook link').wait_for()
                    receipt_address=f.get_by_role('link',name='Open workbook link').get_attribute('href')
                    assert receipt_address.startswith('/applications/onlyoffice?chat_vars=')
                    book=next((root/'workbooks').glob('*.xlsx')).name
                    address=origin+'/applications/onlyoffice?'+urlencode({'workbook':book})
                    dest.wait_for_url(address,wait_until='domcontentloaded')
                    def verify_destination():
                        dest.frame_locator('#mcel-shell-frame').locator('#mcel-onlyoffice-root').wait_for()
                        child=dest.locator('#mcel-shell-frame').element_handle().content_frame();child.wait_for_function('name=>window.__mcelWorkbench?.app.readState("state:active-workbook")===name',arg=book)
                    verify_destination();assert dest.url==address and urlsplit(p.url).path=='/applications/chat-console' and parse_qs(urlsplit(p.url).query)=={'thread':[f.evaluate('chatConsoleState.id')]}
                    dest.reload(wait_until='domcontentloaded');verify_destination()
                    assert app.calls.count(EXPORT_ROUTE)==1 and app.calls.count(LOOKUP_ROUTE)==1
                    dest.goto(origin+receipt_address,wait_until='domcontentloaded');dest.wait_for_url(address);verify_destination()
                    assert app.calls.count(EXPORT_ROUTE)==1 and app.calls.count(LOOKUP_ROUTE)==2
                    assert len(list((root/'workbooks').glob('*.xlsx')))==1
                    dest.close();p.reload(wait_until='domcontentloaded');p.frame_locator('#mcel-shell-frame').get_by_role('link',name='Open workbook link').wait_for()
                    assert p.frame_locator('#mcel-shell-frame').get_by_role('link',name='Open workbook link').get_attribute('href')==receipt_address
                    assert app.calls.count(EXPORT_ROUTE)==1
                    print('E1C_REAL_HTTPS_BROWSER_PASS',flush=True)
                finally:context.close();browser.close()
'''
    result=subprocess.run([sys.executable,'-c',script],cwd=ROOT,env={**os.environ,'MAIN_COMPUTER_HARDENED_CANDIDATE':'1','MAIN_COMPUTER_PRIMARY_OWNER':'dev','MAIN_COMPUTER_INSTALLATION_MODE':'dev'},capture_output=True,text=True,timeout=900 if os.name=='nt' else 180)
    assert result.returncode==0,result.stdout+result.stderr
    assert 'E1C_REAL_HTTPS_BROWSER_PASS' in result.stdout
