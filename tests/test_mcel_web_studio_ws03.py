"""WS03: shared drafts, exact revision admission, bounded design integration.

The default browser suite uses an explicitly labeled GrapesJS protocol double.
MCEL_WS03_LIVE_GRAPES=1 requires the actual pinned GrapesJS CDN bundle.
WS03A records browser navigation evidence. Both browser workflows now use a
routed HTTPS origin rather than about:blank document injection (WS09C1A).
"""
import os
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
import pytest
from main_computer.website_project_manifest import read_website_project_files, save_website_project_files
from main_computer.mcel_web_studio_application import render_web_studio_page
from test_mcel_web_studio_ws02 import call, seed, BASE

ROOT=Path(__file__).resolve().parents[1]
CDN='https://cdnjs.cloudflare.com/ajax/libs/grapesjs/0.22.14/'
ICON_CSS='https://cdnjs.cloudflare.com/ajax/libs/font-awesome/4.7.0/css/font-awesome.min.css'
ICON_FONT='https://cdnjs.cloudflare.com/ajax/libs/font-awesome/4.7.0/fonts/fontawesome-webfont.woff2?v=4.7.0'
# Exact pinned editor resources; no host-wide CDN permission.
EDITOR_RESOURCES={CDN+'css/grapes.min.css':'stylesheet',CDN+'grapes.min.js':'script',ICON_CSS:'stylesheet',ICON_FONT:'font'}

def is_editor_resource(request, main_frame):
    if (request.method!='GET' or EDITOR_RESOURCES.get(request.url)!=request.resource_type
            or request.is_navigation_request()):
        return False
    try:
        return request.frame==main_frame
    except Exception:
        return False

TEST_URL='https://web-studio-acceptance.invalid/applications/web-studio'


def _navigation_evidence(page, actual, browser_source, browser_version):
    """Record document navigation, without accepting or retrying a lost context."""
    events=[]; start=time.monotonic()
    evidence={'actual_engine':actual,'browser_source':browser_source,'browser_version':browser_version,'events':events}
    def add(kind, **fields):
        events.append({'seconds':round(time.monotonic()-start,3),'kind':kind,**fields})
    page.on('framenavigated',lambda f:add('frame-navigated',main=f==page.main_frame,url=f.url))
    page.on('frameattached',lambda f:add('frame-attached',main=f==page.main_frame,url=f.url))
    page.on('framedetached',lambda f:add('frame-detached',main=f==page.main_frame,url=f.url))
    def request(r):
        if r.is_navigation_request():
            try: main=r.frame==page.main_frame
            except Exception: main=None  # Frame may not exist at request start.
            add('navigation-request',url=r.url,main=main)
        elif r.url in EDITOR_RESOURCES: add('engine-request',url=r.url,resource_type=r.resource_type,main=is_editor_resource(r,page.main_frame))
    page.on('request',request)
    page.on('response',lambda r:add('engine-response',url=r.url,status=r.status) if r.url in EDITOR_RESOURCES else None)
    page.on('requestfailed',lambda r:add('request-failed',url=r.url,failure=r.failure))
    page.on('pageerror',lambda e:add('page-error',error=str(e)))
    page.on('console',lambda m:add('console',level=m.type,text=m.text[:2000]) if m.type in ('error','warning') else None)
    page.on('crash',lambda:add('page-crash'))
    return evidence,add


def _write_navigation_evidence(page, evidence, error):
    dest=ROOT/'runtime/reports/web-studio/WS03A-diagnostics'/ (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])
    dest.mkdir(parents=True,exist_ok=False)
    evidence.update(status='FAIL' if error else 'PASS',error=str(error) if error else None,final_url=page.url)
    if error:
        try: page.screenshot(path=str(dest/'failure.png'),timeout=3000)
        except Exception as e: evidence['screenshot_error']=str(e)
    (dest/'report.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
    print('WS03A DIAGNOSTICS',dest/'report.json',flush=True)



def test_batch_save_admission(tmp_path):
    seed(tmp_path)
    before=read_website_project_files(tmp_path,'alpha-site')
    beta=read_website_project_files(tmp_path,'beta-site')
    request={'site_id':'alpha-site','revision':before['revision'],'files':{'html':'<main><h1>Changed</h1></main>','css':'/* changed CSS */'}}
    for files in ({},{'runtime_js':'bad'},{'../script.js':'bad'},{'html':123},{'html':'<p>must not write</p>','builder':'{invalid'}):
        assert call(tmp_path,BASE+'/save',{**request,'files':files})[0]==400
        assert read_website_project_files(tmp_path,'alpha-site')==before
    assert call(tmp_path,BASE+'/save',request)[0]==200
    after=read_website_project_files(tmp_path,'alpha-site')
    assert 'Changed' in after['html'] and 'changed CSS' in after['css']
    assert after['revision']!=before['revision']
    assert after['builder']==before['builder'] and after['js']==before['js']
    assert read_website_project_files(tmp_path,'beta-site')==beta
    assert call(tmp_path,BASE+'/save',request)[0]==409
    assert read_website_project_files(tmp_path,'alpha-site')==after


# Explicit protocol double: no claim that this exercises actual GrapesJS.
ENGINE_DOUBLE=r'''window.grapesjs={version:'0.22.14',init(opts){
 const events={},blocks=new Map(),canvasDoc=document.implementation.createHTMLDocument('TEST DOUBLE');let html='',css='';
 const editor={Canvas:{getDocument:()=>canvasDoc},onReady(f){f();},on(n,f){(events[n]??=[]).push(f);},setComponents(v){html=v;(events.update||[]).forEach(f=>f());},setStyle(v){css=v;(events.update||[]).forEach(f=>f());},getHtml(){return html;},getCss(){return css;},BlockManager:{add(id,v){blocks.set(id,v);}},destroy(){window.wsTestDestroyed=(window.wsTestDestroyed||0)+1;opts.container.replaceChildren();},testBlocks:blocks};
 window.wsTestEditor=editor;window.wsTestOptions=opts;opts.container.textContent='TEST ENGINE DOUBLE';return editor;
}};'''


def browser_workflow(tmp_path, actual):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    seed(tmp_path)
    html='<!doctype html><html><head><title>Unchanged head</title><script>window.AUTHORED_SCRIPT_EXECUTED=true;</script></head><body><main><h1>Initial</h1></main></body></html>'
    save_website_project_files(tmp_path,'alpha-site',html=html,css='h1 { color: blue; }\n')
    initial=read_website_project_files(tmp_path,'alpha-site')
    beta=read_website_project_files(tmp_path,'beta-site')
    with sync_playwright() as p:
        browser,browser_source=launch_semantic_browser(p)
        page=browser.new_page(viewport={'width':1500,'height':1000});errors=[]
        evidence,mark=_navigation_evidence(page,actual,browser_source,browser.version)
        failure=None
        try:
            page.on('pageerror',lambda e:errors.append(str(e)))
            def dialog(d):
                mark('dialog',type=d.type,message=d.message)
                if d.type=='beforeunload': d.dismiss()
                else: d.accept()
            page.on('dialog',dialog)
            page.expose_function('wsTestRequest',lambda path,body:call(tmp_path,path,body))
            bridge="""<script>window.fetch=async (path,opts={})=>{
              const [status,value]=await window.wsTestRequest(String(path),opts.body?JSON.parse(opts.body):null);
              return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});
            };</script>"""
            if not actual:
                def assets(route):
                    css=route.request.url.endswith('.css')
                    route.fulfill(status=200,content_type='text/css' if css else 'text/javascript',headers={'Access-Control-Allow-Origin':'*'},body='' if css else ENGINE_DOUBLE)
                page.route(CDN+'**',assets)
                page.route(ICON_CSS,assets)
            else:
                # Observe the real initialized engine without replacing it. Wrap
                # init only after the CDN script has loaded, via DOM insertion.
                bridge+="""<script>const originalAppend=document.head.append.bind(document.head);document.head.append=(...nodes)=>{for(const n of nodes)if(n.tagName==='SCRIPT'&&n.src.includes('/grapesjs/')){const loaded=n.onload;n.onload=(e)=>{const init=window.grapesjs.init.bind(window.grapesjs);window.grapesjs.init=(opts)=>{const editor=init(opts);window.wsTestEditor=editor;return editor;};loaded(e);};}return originalAppend(...nodes);};</script>"""
            host_html=render_web_studio_page(ROOT).replace('</head>',bridge+'</head>',1)
            # Both workflows need a real document origin for the mounted app's
            # navigation contract. Do not fulfill an unexpected reload or
            # navigation as success. Only the initial document is synthetic.
            served=False
            def host_route(route):
                nonlocal served
                if not served and route.request.url==TEST_URL and route.request.is_navigation_request():
                    served=True;route.fulfill(status=200,content_type='text/html',body=host_html)
                else:
                    mark('unexpected-host-request',url=route.request.url)
                    route.abort()
            page.route('https://web-studio-acceptance.invalid/**',host_route)
            page.goto(TEST_URL,wait_until='load',timeout=20000)
            assert served
            assert page.evaluate('window.__mcelAppMountReady') is True
            page.evaluate('window.__ws03DocumentIdentity = Math.random().toString(36)')
            identity=page.evaluate('window.__ws03DocumentIdentity')
            from tools.mcel_test_intent_witness import install_intent_witness, execute_intent
            witness=install_intent_witness(page,"web-studio","WS03 visual workflow")
            def run(name,args=None):
                mark('intent-start',intent=name,url=page.url)
                receipt=execute_intent(page,witness,name,args)
                assert page.evaluate('window.__ws03DocumentIdentity')==identity,'Unexpected document replacement during '+name
                mark('intent-end',intent=name,disposition=receipt.get('disposition'),url=page.url)
                return receipt
            assert run('choose-site',{'key':'alpha-site'})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
            textarea=page.locator('form[data-intent="intent:save-file"] textarea[name="body"]')
            initial_body=textarea.input_value()
            assert run('open-design')['disposition']=='completed',page.locator('#mcel-workbench-status').inner_text()
            assert page.locator('[data-web-studio-canvas]').count()==1
            assert page.locator(f'link[href="{ICON_CSS}"]').count()==1
            assert page.evaluate('window.AUTHORED_SCRIPT_EXECUTED') is None
            if actual:
                page.wait_for_function('window.wsTestEditor?.Canvas?.getDocument()?.body')
                assert page.evaluate('window.grapesjs.version')=='0.22.14'
                assert page.evaluate('!!window.wsTestEditor.Canvas.getDocument().head.querySelector("[data-web-studio-design-policy]")')
                assert page.evaluate('!!window.wsTestEditor.BlockManager.get("ws-blog")')
            else:
                assert page.evaluate('window.wsTestOptions.storageManager===false&&window.wsTestOptions.allowScripts===0&&window.wsTestOptions.cssIcons===""')
                assert page.evaluate('window.wsTestEditor.testBlocks.has("ws-blog")')
            assert run('stage-design')['disposition']=='completed'
            assert textarea.input_value()==initial_body
            assert read_website_project_files(tmp_path,'alpha-site')==initial
            # Source -> visual uses unsaved source, without a server write.
            textarea.fill(initial_body.replace('Initial','Source draft'))
            assert run('open-design')['disposition']=='completed',page.locator('#mcel-workbench-status').inner_text()
            assert 'Source draft' in page.evaluate('window.wsTestEditor.getHtml()')
            page.evaluate('window.wsTestEditor.setComponents("<main><h1>Canvas change</h1></main>");window.wsTestEditor.setStyle("h1 { color: red; }")')
            assert run('choose-site',{'key':'beta-site'})['disposition']!='selected'
            assert run('stage-design')['disposition']=='completed'
            assert 'Canvas change' in textarea.input_value() and '<title>Unchanged head</title>' in textarea.input_value()
            assert run('open-file',{'file':'css'})['disposition']=='completed'
            assert 'red' in textarea.input_value()
            assert run('open-file',{'file':'js'})['disposition']=='completed'
            textarea.fill('/* source JavaScript edit */')
            assert run('open-file',{'file':'css'})['disposition']=='completed'
            assert 'red' in textarea.input_value()
            assert read_website_project_files(tmp_path,'alpha-site')==initial
            # A competing write refuses the entire batch and leaves staged files.
            save_website_project_files(tmp_path,'alpha-site',css='/* competing edit */')
            assert run('save-file',{'body':textarea.input_value()})['disposition']=='failed'
            assert 'red' in textarea.input_value()
            assert run('open-file',{'file':'html'})['disposition']=='completed'
            assert 'Canvas change' in textarea.input_value()
            assert run('discard-draft')['disposition']=='completed'
            assert 'Initial' in textarea.input_value()
            # Repeat a successful visual edit and explicit batch save.
            assert run('open-design')['disposition']=='completed'
            page.evaluate('window.wsTestEditor.setComponents("<main><h1>Committed canvas</h1></main>");window.wsTestEditor.setStyle("h1 { color: green; }")')
            assert run('stage-design')['disposition']=='completed'
            assert run('save-file',{'body':textarea.input_value()})['disposition']=='completed'
            final=read_website_project_files(tmp_path,'alpha-site')
            assert 'Committed canvas' in final['html'] and 'green' in final['css'] and '<title>Unchanged head</title>' in final['html']
            assert final['js']==initial['js'] and final['builder']==initial['builder']
            assert read_website_project_files(tmp_path,'beta-site')==beta
            # Reject active content before the canvas is initialized.
            textarea.fill(final['html'].replace('<main>','<main><img src="https://example.invalid/a" onerror="alert(1)">'))
            assert run('open-design')['disposition']=='failed'
            assert page.locator('[data-web-studio-canvas]').count()==0
            assert 'onerror' in textarea.input_value()
            assert run('discard-draft')['disposition']=='completed'
            assert run('open-design')['disposition']=='completed'
            page.evaluate('window.__mcelWorkbench.app.unmount()')
            assert page.locator('[data-web-studio-canvas]').count()==0
            assert page.locator('link[href*="/grapesjs/0.22.14/"]').count()==0
            assert page.locator(f'link[href="{ICON_CSS}"]').count()==0
            assert not errors,errors
            if not actual:assert page.evaluate('window.wsTestDestroyed')>=4
            assert not any(e['kind']=='unexpected-host-request' or (e['kind']=='dialog' and e.get('type')=='beforeunload') for e in evidence['events']),evidence
        except BaseException as exc:
            failure=exc
            raise
        finally:
            try:
                if actual or failure: _write_navigation_evidence(page,evidence,failure)
            finally: browser.close()


def test_browser_visual_contract_double(tmp_path):
    browser_workflow(tmp_path,False)


@pytest.mark.skipif(os.environ.get('MCEL_WS03_LIVE_GRAPES')!='1',reason='Actual GrapesJS acceptance requires explicitly enabled CDN access')
def test_browser_actual_grapes(tmp_path):
    browser_workflow(tmp_path,True)


def test_static_document_boundaries_and_engine_failure():
    """Use stable representative markup, not mutable production projects."""
    from playwright.sync_api import sync_playwright, Error
    from tools.mcel_phase2b_browser import launch_semantic_browser
    with sync_playwright() as p:
        browser,_=launch_semantic_browser(p)
        try:
            page=browser.new_page()
            page.set_content('<div id="editor"></div>')
            page.add_script_tag(content=(ROOT/'main_computer/web/applications/scripts/mcel-web-studio-design.js').read_text(encoding='utf-8'))
            for html in (
                '<!doctype html><html><head><script src="/runtime.js"></script></head><body><main data-mc-kind="article"><a href="#features">Link</a></main></body></html>',
                '<!doctype html><html><head><title>Retain</title></head><body>\n<body><section id="hero" data-mc="panel"><h1>Headline</h1></section></body>\n</body></html>',
            ):
                css=':root { color: blue; }'
                result=page.evaluate('([html,css])=>{const d=McelWebStudioDesign.splitDocument(html);McelWebStudioDesign.safeCss(css);return {body:d.body,assembled:d.assemble("<main>Replacement</main>")}}',[html,css])
                assert '<script' not in result['body'].lower()
                assert result['assembled'].split('<body',1)[0]==html.split('<body',1)[0]
                assert '<main>Replacement</main>' in result['assembled']
                assert result['assembled'].count('<body>')==html.count('<body>')
            for html in ('<script>alert(1)</script>','<div data-gjs-type="script">Bad</div>','<a href="javascript:alert(1)">Bad</a>','<iframe src="https://example.invalid"></iframe>','<svg onload="alert(1)"></svg>'):
                with pytest.raises(Error,match='Visual mode'):
                    page.evaluate('html=>McelWebStudioDesign.splitDocument(html)',html)
            for css in ('@import "https://example.invalid/style.css";','p{background:url(/api/example)}','p{background:image-set("https://example.invalid/a" 1x)}'):
                with pytest.raises(Error,match='Visual mode'):
                    page.evaluate('css=>McelWebStudioDesign.safeCss(css)',css)
            result=page.evaluate('''async()=>{const engine=McelWebStudioDesign.create({host:()=>document.getElementById('editor'),loader:async()=>{throw Error('Unavailable test dependency')}});let error='';try{await engine.open({site:'test-site',html:'<p>Draft</p>',css:''})}catch(e){error=e.message}return {error,active:engine.active(),canvas:!!document.querySelector('[data-web-studio-canvas]')}}''')
            assert result=={'error':'Unavailable test dependency','active':False,'canvas':False}
        finally:browser.close()
