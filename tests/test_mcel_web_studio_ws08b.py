"""WS08B: shared Chat Console, bounded evaluation and ordinary review/save."""
import json
from main_computer import web_studio_ai as ai
from main_computer.mcel_web_studio_application import compile_web_studio, render_web_studio_page
from main_computer.website_project_manifest import read_website_project_files
from test_mcel_web_studio_ws08a import repo, stub, request, URL, SITE, ROOT, call


def test_chat_uses_existing_ai_intent():
    ir=compile_web_studio(ROOT)
    def walk(v):
        if isinstance(v,dict):
            yield v
            for x in v.values(): yield from walk(x)
        elif isinstance(v,list):
            for x in v: yield from walk(x)
    nodes=[x for x in walk(ir['surfaces']) if x.get('nodeKind')=='embedded-chat']
    assert len(nodes)==1 and nodes[0]['intent']=={'ref':'intent:propose-ai'}
    assert nodes[0]['targetKind']=='website-project'
    assert len(ir['intents']) == 37 and len(ir['effects']) == 36
    page=render_web_studio_page(ROOT)
    assert 'McelWebStudioChat.create' in page and 'MainComputerChatConsole.mountEmbedded' in page
    assert 'website-builder.js' not in page


def test_browser_shared_chat_review_and_site_isolation(repo, monkeypatch):
    """Actual shared notebook, controller, layout, MCEL intent, and project handlers.

    The browser storage seam is explicit because isolated set_content documents
    do not have an ordinary localStorage origin. No model or backend claims
    beyond the WS08A controlled proposal seam are made here.
    """
    from playwright.sync_api import sync_playwright, expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    monkeypatch.setattr(ai,'run_generated_editor_pipeline',stub)
    before=read_website_project_files(repo,SITE)
    beta=read_website_project_files(repo,'beta-site')
    calls=[]
    def bridge(path,body):
        calls.append((path,body))
        if path==URL:return request(repo,body)
        assert path.startswith('/api/applications/web-studio/projects'),path
        return call(repo,path,body)
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page(viewport={'width':1400,'height':900});page.on('dialog',lambda d:d.accept())
            page.on('pageerror',lambda e:print('WS08B PAGE ERROR',e,flush=True))
            page.expose_function('ws08bRequest',bridge)
            shim='''<script>const ws08bStorage=new Map();Object.defineProperty(window,'localStorage',{value:{getItem:k=>ws08bStorage.get(k)??null,setItem:(k,v)=>ws08bStorage.set(k,String(v)),removeItem:k=>ws08bStorage.delete(k)}});window.fetch=async(path,opts={})=>{if(window.ws08bHold&&String(path).endsWith("/ai/propose"))await new Promise(resolve=>window.ws08bRelease=resolve);const [status,value]=await window.ws08bRequest(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
            page.set_content(render_web_studio_page(ROOT).replace('</head>',shim+'</head>',1),wait_until='load')
            assert page.evaluate('window.__mcelAppMountReady') is True
            run=lambda n,args={}:page.evaluate('([n,a])=>window.__mcelWorkbench.app.execute("intent:"+n,a)',[n,args])
            # A preexisting unrelated conversation must never be adopted or relabelled.
            unrelated=page.evaluate('''()=>{const s=MainComputerChatThreads;s.load();return s.create({title:"Unrelated",metadata:{origin_app:"chat-console"},cells:[{type:"ai",source:"private unrelated text"}]}).id}''')
            assert run('choose-site',{'key':SITE})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
            tab=page.get_by_role('tab',name='AI authoring',exact=True);tab.click();expect(tab).to_have_attribute('aria-selected','true')
            host=page.locator('[data-mcel-embedded-chat]');expect(host).to_have_attribute('data-web-studio-chat-site',SITE,timeout=15000)
            expect(host).to_have_attribute('data-mcel-chat-layout-status','pass')
            alpha_thread=host.get_attribute('data-web-studio-chat-thread');assert alpha_thread!=unrelated
            assert 'private unrelated text' not in host.inner_text()
            assert host.locator('[data-chat-cell-tab="terminal"], [data-chat-export-controls], [data-chat-conversation-switch], [data-chat-remote-worker-when-busy-for-chat]').count()==0
            editor=host.locator('textarea').last
            # A dirty draft must refuse the proposal before network admission.
            source=page.locator('form[data-intent="intent:save-file"] textarea[name="body"]');old=source.input_value();source.fill('dirty')
            editor.fill('Change heading');host.get_by_role('button',name='Run',exact=True).last.click()
            expect(host.locator('.chat-output-part.error')).to_be_visible(timeout=15000)
            assert not any(p==URL for p,_ in calls)
            source.fill(old)
            page.evaluate('window.ws08bHold=true')
            host.locator('textarea').last.fill('Change heading');host.get_by_role('button',name='Run',exact=True).last.click()
            page.wait_for_function('typeof window.ws08bRelease==="function"')
            assert run('choose-site',{'key':'beta-site'})['disposition']!='selected'
            assert page.evaluate('window.__mcelWorkbench.app.readState("state:site")')==SITE
            page.evaluate('window.ws08bHold=false;window.ws08bRelease()')
            expect(host.get_by_text('AI proposed',exact=False).first).to_be_visible(timeout=15000)
            assert read_website_project_files(repo,SITE)==before and read_website_project_files(repo,'beta-site')==beta
            proposal_calls=[b for p,b in calls if p==URL];assert len(proposal_calls)==1 and proposal_calls[0]['site_id']==SITE
            page.get_by_role('button',name='Stage reviewed AI proposal into source draft',exact=True).click()
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.status.includes("AI proposal staged")')
            assert read_website_project_files(repo,SITE)==before and 'AI proposed' in source.input_value()
            page.locator('form[data-intent="intent:save-file"]').get_by_role('button',name='Save project draft').click()
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.status.startsWith("Saved alpha-site")')
            assert 'AI proposed' in read_website_project_files(repo,SITE)['html']
            assert run('choose-site',{'key':'beta-site'})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="beta-site"')
            expect(host).to_have_attribute('data-web-studio-chat-site','beta-site');assert host.get_attribute('data-web-studio-chat-thread')!=alpha_thread
            assert 'AI proposed' not in host.inner_text()
            assert run('choose-site',{'key':SITE})['disposition']=='selected'
            expect(host).to_have_attribute('data-web-studio-chat-thread',alpha_thread)
            expect(host.get_by_text('AI proposed',exact=False).first).to_be_visible()
            assert page.evaluate('id=>MainComputerChatThreads.get(id).metadata.origin_app',unrelated)=='chat-console'
            page.evaluate('window.__mcelWorkbench.app.unmount()')
            assert page.locator('[data-chat-console-embedded-notebook]').count()==0
        finally:browser.close()


# Keep genuine HTTP/native storage separate from the intercepted browser suite.
import os
import pytest

@pytest.mark.skipif(os.environ.get('MCEL_WS08B_LIVE_CHAT')!='1',reason='Opt-in real loopback browser and native thread storage')
def test_live_shared_chat_persistence(repo,monkeypatch):
    from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
    from threading import Thread
    from urllib.parse import urlsplit
    from playwright.sync_api import sync_playwright,expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from test_mcel_web_studio_ws02 import BASE
    monkeypatch.setattr(ai,'run_generated_editor_pipeline',stub)
    before=read_website_project_files(repo,SITE);calls=[]
    html=render_web_studio_page(ROOT).encode()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def send(self,status,body,mime):
            self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.end_headers()
            try:self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
        def do_GET(self):
            path=urlsplit(self.path).path
            if path=='/applications/web-studio':self.send(200,html,'text/html; charset=utf-8');return
            if path not in (BASE,BASE+'/open'):self.send(404,b'Not found','text/plain');return
            status,value=call(repo,self.path,None);self.send(status,json.dumps(value).encode(),'application/json')
        def do_POST(self):
            calls.append(self.path)
            if self.path!=URL:self.send(405,b'Not admitted','text/plain');return
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=20000:self.send(400,b'Invalid request','text/plain');return
            status,value=request(repo,json.loads(self.rfile.read(size)));self.send(status,json.dumps(value).encode(),'application/json')
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        with sync_playwright() as pw:
            browser,name=launch_semantic_browser(pw)
            try:
                page=browser.new_page(viewport={'width':1400,'height':900});page.on('dialog',lambda d:d.accept())
                url=f'http://127.0.0.1:{server.server_port}/applications/web-studio?site={SITE}'
                response=page.goto(url,wait_until='load');assert response and response.server_addr()['ipAddress']=='127.0.0.1'
                print('WS08B HOST TRANSPORT',response.server_addr(),name,flush=True)
                def open_chat():
                    assert page.evaluate('window.__mcelAppMountReady') is True
                    page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
                    tab=page.get_by_role('tab',name='AI authoring',exact=True);tab.click();expect(tab).to_have_attribute('aria-selected','true')
                    host=page.locator('[data-mcel-embedded-chat]');expect(host).to_have_attribute('data-web-studio-chat-site',SITE,timeout=15000);return host
                host=open_chat();tid=host.get_attribute('data-web-studio-chat-thread')
                host.locator('textarea').last.fill('Change heading');host.get_by_role('button',name='Run',exact=True).last.click()
                expect(host.get_by_text('AI proposed',exact=False).first).to_be_visible(timeout=15000)
                assert calls==[URL] and read_website_project_files(repo,SITE)==before
                host.locator('[data-chat-thread-new]').click();expect(host).not_to_have_attribute('data-web-studio-chat-thread',tid)
                second=host.get_attribute('data-web-studio-chat-thread')
                host.locator('textarea').last.fill('Change heading again');host.get_by_role('button',name='Run',exact=True).last.click()
                expect(host.get_by_text('AI proposed again',exact=False).first).to_be_visible(timeout=15000)
                page.reload(wait_until='load');host=open_chat();expect(host).to_have_attribute('data-web-studio-chat-thread',second)
                expect(host.get_by_text('AI proposed again',exact=False).first).to_be_visible()
                # The conversations persist, but old proposal admission does not.
                receipt=page.evaluate('window.__mcelWorkbench.app.execute("intent:stage-ai",{})');assert receipt['disposition']=='failed'
                host.locator('[data-chat-thread-id="'+tid+'"]').click();expect(host).to_have_attribute('data-web-studio-chat-thread',tid)
                expect(host.get_by_text('AI proposed',exact=False).first).to_be_visible()
                assert 'AI proposed again' not in host.locator('[data-chat-console-embedded-notebook]').inner_text()
                assert calls==[URL,URL] and read_website_project_files(repo,SITE)==before
                page.evaluate('window.__mcelWorkbench.app.unmount()')
            finally:browser.close()
    finally:server.shutdown();server.server_close();worker.join(timeout=5)
