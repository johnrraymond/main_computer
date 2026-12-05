"""Local real HTTP/browser witness, isolated API fixtures, no live writes.
Run separately: the reconstructed development container blocks HTTP navigation.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit, parse_qs
from test_mcel_resource_activation_pilot import browser, FILE_STUB, DEST_STUB
from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
from main_computer.mcel_semantic_other_apps_host import render_semantic_page
from main_computer.mcel_onlyoffice_application import render_onlyoffice_page

@contextmanager
def host():
    shell=render_applications_shell_candidate(canonical_promoted=True).replace('</head>','<script>window.importCalls=[];</script></head>')
    source=render_semantic_page('file-manager',promoted=True).replace('</head>',FILE_STUB+'</head>')
    fixture=DEST_STUB.replace('if(!window.released){','if(!window.released&&window.frameElement?.dataset.mcelStagedResource==="true"){')
    office=render_onlyoffice_page().replace('</head>',fixture+'</head>')
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            u=urlsplit(self.path);child=parse_qs(u.query).get('mcel-shell-child')==['1']
            if u.path not in ('/applications','/applications/file-explorer','/applications/onlyoffice'):
                self.send_error(404);return
            text=(source if u.path.endswith('/file-explorer') else office) if child else shell
            body=text.encode('utf-8');self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    try:yield f'http://127.0.0.1:{server.server_port}'
    finally:server.shutdown();server.server_close();thread.join(timeout=5)

def test_real_http_activation_back_forward_refresh(browser):
    with host() as origin:
        p=browser.new_page(viewport={'width':1280,'height':800});p.set_default_timeout(20000)
        cdp=p.context.new_cdp_session(p)
        trace=[];passed=False
        def witness(label):
            entry={'phase':label,'url':p.url}
            try:
                raw=cdp.send('Page.getNavigationHistory')
                entry['currentIndex']=raw['currentIndex']
                entry['entries']=[{'id':e['id'],'url':e['url'],'transitionType':e.get('transitionType')} for e in raw['entries']]
                entry['shell']=p.evaluate("""()=>{const f=document.querySelector('#mcel-shell-frame');return {active:window.__mcelApplicationsShell?.getActive()??null,src:f?.getAttribute('src')??null,child:f?.contentWindow?.__mcelWorkbench?.appId??null,childURL:f?.contentWindow?.location.href??null,importCalls:window.importCalls?.length??null}}""")
            except Exception as e:entry['observationError']=str(e)[:500]
            trace.append(entry)
            return entry
        def identity(entry):
            return [(e['id'],e['url']) for e in entry['entries']]
        def ready(app):
            p.wait_for_function('app=>window.__mcelApplicationsShell?.getActive()===app&&document.querySelector("#mcel-shell-frame")?.contentWindow?.__mcelWorkbench?.appId===app',arg=app)
            f=p.locator('#mcel-shell-frame').element_handle().content_frame()
            if app=='file-explorer':
                f.wait_for_function("!document.querySelector('#mcel-workbench').inert")
            if app=='onlyoffice':
                f.wait_for_function("__mcelWorkbench.app.readState('state:server-status')?.startsWith('Document Server reachable')")
            return f
        def assert_no_handoff():
            assert p.frame_locator('#mcel-shell-frame').locator('[data-oo-file-handoff],[data-oo-navigation-handoff]').count()==0
            assert p.evaluate('importCalls.length')==0
        try:
            p.goto(origin+'/applications',wait_until='domcontentloaded')
            p.wait_for_function('!!window.__mcelApplicationsShell')
            p.evaluate('()=>__mcelApplicationsShell.select("file-explorer",true)')
            f=ready('file-explorer');witness('source-ready')
            for intent,args,expected in [('load-roots',{},'completed'),('choose-root',{'key':'workspace'},'selected'),('browse',{},'completed'),('choose-entry',{'key':'Book.xlsx'},'selected')]:
                r=f.evaluate('([intent,args])=>__mcelWorkbench.app.execute("intent:"+intent,args)',[intent,args]);assert r['disposition']==expected,r
            f.evaluate('()=>{window.openReceipt=__mcelWorkbench.app.execute("intent:open-with");}')
            p.wait_for_function('typeof releaseDestination==="function"');assert p.url==origin+'/applications/file-explorer?root=workspace'
            p.evaluate('()=>releaseDestination()');p.wait_for_function('__mcelApplicationsShell.getLastResourceActivationReceipt()?.status==="presented"')
            assert p.url==origin+'/applications/onlyoffice';p.frame_locator('#mcel-shell-frame').locator('[data-oo-navigation-handoff]').wait_for();assert p.evaluate('importCalls.length')==0
            p.frame_locator('#mcel-shell-frame').get_by_role('button',name='Cancel',exact=True).click()
            assert_no_handoff();before=witness('cancelled-before-back')
            p.go_back(wait_until='domcontentloaded');p.wait_for_url(origin+'/applications/file-explorer?root=workspace',wait_until='domcontentloaded');ready('file-explorer')
            after=witness('back-restored')
            assert identity(after)==identity(before) and after['currentIndex']==before['currentIndex']-1, 'Back altered browser history: '+repr(trace)
            p.go_forward(wait_until='domcontentloaded');p.wait_for_url(origin+'/applications/onlyoffice',wait_until='domcontentloaded');ready('onlyoffice')
            forward=witness('forward-restored');assert identity(forward)==identity(before) and forward['currentIndex']==before['currentIndex'], 'Forward altered browser history: '+repr(trace)
            assert_no_handoff()
            p.reload(wait_until='domcontentloaded');ready('onlyoffice');assert p.url==origin+'/applications/onlyoffice';assert_no_handoff();witness('refresh-restored');passed=True
        finally:
            if not passed:witness('failure')
            root=Path(__file__).resolve().parents[1]/'runtime/reports/mcel_navigation_http'
            path=root/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])/'report.json'
            path.parent.mkdir(parents=True,exist_ok=False)
            path.write_text(json.dumps({'schema':'mcel.navigation-http.v1','status':'PASS' if passed else 'FAIL','trace':trace},indent=2)+'\n',encoding='utf-8')
            print('MCEL NAVIGATION HTTP', 'PASS' if passed else 'FAIL', 'report='+str(path),flush=True)
            p.close()
