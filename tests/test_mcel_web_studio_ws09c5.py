"""WS09C5: final combined authoring gate; no publishing or production writes.

The default browser case uses the real canonical host and route handlers with
an explicit fetch bridge. The live case requires real HTTP and GrapesJS.
"""
from contextlib import contextmanager, nullcontext
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import base64
import json
import os
import re
import time
from datetime import datetime, timezone
from uuid import uuid4
from threading import Thread, Lock
from urllib.parse import quote, urlsplit

import pytest
from main_computer.mcel_web_studio_application import render_web_studio_page
from main_computer.website_project_manifest import read_website_project_files as read_project
from main_computer.website_assets import validate_import
from main_computer.web_studio_preview import SERVICE
from test_mcel_web_studio_ws02 import ROOT, BASE, call, seed
from test_mcel_web_studio_ws03 import ICON_CSS, is_editor_resource
from test_mcel_web_studio_ws04 import request
from test_mcel_web_studio_ws09c1 import copy_site, inventory
from test_mcel_web_studio_ws09c2 import png

SITE = 'johnrraymond'
FORM = 'form[data-intent="intent:save-file"] textarea[name="body"]'
HOST = '/applications/web-studio'
GET_PATHS = {BASE, BASE+'/open', BASE+'/assets'}
POST_PATHS = {BASE+'/save', BASE+'/preview', BASE+'/preview/release'}


@contextmanager
def authoring_host(repo, bridge):
    """Real loopback transport; canonical renderer, restricted real handlers.

    No generic API proxy, deploy, AI, Git, DB mutation or production shell.
    """
    html = render_web_studio_page(ROOT).encode('utf-8')
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def respond(self, code, body, mime):
            self.send_response(code)
            self.send_header('Content-Type', mime)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            try: self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError): pass
        def reply(self, code, value):
            self.respond(code, json.dumps(value).encode('utf-8'), 'application/json')
        def do_GET(self):
            if urlsplit(self.path).path == HOST:
                self.respond(200, html, 'text/html; charset=utf-8')
            elif urlsplit(self.path).path in GET_PATHS:
                self.reply(*bridge(self.path, None))
            else: self.reply(404, {'ok':False, 'error':'Not admitted'})
        def do_POST(self):
            if self.path not in POST_PATHS:
                self.reply(405, {'ok':False, 'error':'Not admitted'}); return
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 64*1024*1024: raise ValueError('size')
                value = json.loads(self.rfile.read(size))
                if not isinstance(value, dict): raise ValueError('body')
            except (ValueError, TypeError):
                self.reply(400, {'ok':False, 'error':'Invalid request'}); return
            self.reply(*bridge(self.path, value))
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    worker = Thread(target=server.serve_forever, daemon=True); worker.start()
    try: yield f'http://127.0.0.1:{server.server_port}'
    finally:
        server.shutdown(); server.server_close(); worker.join(timeout=5)


def test_authoring_http_gate(tmp_path):
    seed(tmp_path)
    before = read_project(tmp_path, 'alpha-site')
    with authoring_host(tmp_path, lambda p,b:call(tmp_path,p,b)) as origin:
        def send(path, body=None):
            conn = HTTPConnection('127.0.0.1',urlsplit(origin).port,timeout=10)
            try:
                conn.request('GET' if body is None else 'POST',path,body=None if body is None else json.dumps(body),headers={'Content-Type':'application/json'})
                r=conn.getresponse(); return r.status,r.read()
            finally: conn.close()
        status,html=send(HOST+'?site=alpha-site'); assert status==200 and b'McelWebStudioBootstrap.start()' in html
        assert send(BASE+'/assets?site=alpha-site')[0]==200
        first={'site_id':'alpha-site','revision':before['revision'],'files':{'css':'h1{color:red}'}}
        assert send(BASE+'/save',first)[0]==200
        assert send(BASE+'/save',{**first,'files':{'css':'h1{color:blue}'}})[0]==409
        assert send(BASE+'/publishing',{})[0]==405 and send(BASE+'/runtime',{})[0]==405
        assert read_project(tmp_path,'alpha-site')['css']==first['files']['css']


# Capture only the actual editor object for inspection; never substitute its
# init, parser, canvas, asset selection or serializer implementation.
EDITOR_OBSERVATION = '''()=>{const append=document.head.append.bind(document.head);document.head.append=(...nodes)=>{for(const n of nodes)if(n.tagName==='SCRIPT'&&n.src.includes('/grapesjs/')){const loaded=n.onload;n.onload=e=>{const init=window.grapesjs.init.bind(window.grapesjs);window.grapesjs.init=opts=>{const editor=init(opts);window.wsC5Editor=editor;return editor;};loaded(e);};}return append(...nodes);};}'''


def run(page, name, args=None, expected='completed'):
    result = page.evaluate('([n,a])=>window.__mcelWorkbench.app.execute("intent:"+n,a)', [name,args or {}])
    if expected: assert result['disposition']==expected, (name,result,page.locator('#mcel-workbench-status').inner_text())
    return result


def ui_intent(page, name, fields=None, expected='completed'):
    # Drive the actual canonical controls, not an evaluate() promise/receipt
    # round-trip. Never retry a click or a consequential operation.
    from playwright.sync_api import expect
    intent='intent:'+name
    receipts=page.locator('li[data-operation-intent="'+intent+'"]')
    before=receipts.count()
    if fields is not None:
        form=page.locator('form[data-intent="'+intent+'"]')
        expect(form).to_be_visible()
        for key,value in fields.items():
            field=form.locator('[name="'+key+'"]')
            if key=='file': field.select_option(value=value)
            else: field.fill(value)
        submit=form.locator('button[type="submit"]')
    else:
        submit=page.locator('button[data-intent="'+intent+'"]')
    expect(submit).to_be_enabled()
    submit.click()
    expect(receipts).to_have_count(before+1,timeout=15000)
    expect(receipts.first).to_have_attribute('data-disposition',expected)


def observe(page): return page.evaluate('window.__mcelWorkbench.app.readState("state:source")')


def edit_headline(page, identity, text):
    # GrapesJS components(value) returns an internal engine object. Never send
    # that object across the Playwright serialization boundary. WS09C1 uses
    # the same block-bodied mutation with no internal object return.
    assert page.evaluate('''([identity,text])=>{
        if(window.__wsC5DocumentIdentity!==identity)throw Error("Unexpected document replacement before headline edit");
        const h=window.wsC5Editor.getWrapper().find("h1")[0];
        if(!h)throw Error("No headline component");
        h.components(text);
        return window.__wsC5DocumentIdentity===identity;
    }''',[identity,text]) is True



def design_canvas(page):
    # The real editor can contain more than one iframe. Bind to the iframe
    # whose document the actual GrapesJS Canvas API identifies, not its order
    # or CSS class. Require exactly one matching frame in the canonical host.
    handle = page.evaluate_handle("""()=>{
        const doc=window.wsC5Editor?.Canvas?.getDocument?.();
        if(!doc?.body)throw Error('GrapesJS canvas document unavailable');
        const frames=[...document.querySelectorAll('[data-web-studio-canvas] iframe')]
            .filter(frame=>frame.contentDocument===doc);
        if(frames.length!==1)throw Error('Expected one active GrapesJS canvas frame; found '+frames.length);
        return frames[0];
    }""")
    try:
        element=handle.as_element()
        assert element is not None, 'GrapesJS canvas is not a DOM element'
        frame=element.content_frame()
        assert frame is not None, 'GrapesJS canvas frame unavailable'
        return frame
    finally:
        handle.dispose()


def select_region(page, region):
    # Canonical layout tab controls refer to their actual region panels.
    panel = page.locator('[data-mcel-region="interface-region:web-studio.'+region+'"]')
    if panel.is_visible(): return
    label = {'source':'Website authoring','preview':'Website preview'}[region]
    page.get_by_role('tab',name=label,exact=True).click()
    assert panel.is_visible(), region


# This existing-site fixture deliberately uses responsive typography. Chrome
# changes may resize the canvas, but must not change the website's styling law.
HEADLINE_RULE = re.compile(r'\.mc-hero\s+h1\s*\{[^{}]*?font-size\s*:\s*clamp\(\s*2\.8rem\s*,\s*8vw\s*,\s*6\.8rem\s*\)', re.I)


def paint(locator):
    return locator.evaluate('''e=>{const d=e.ownerDocument,w=d.defaultView,s=w.getComputedStyle(e);return {text:e.textContent,color:s.color,background:s.backgroundColor,font:s.fontFamily,size:s.fontSize,weight:s.fontWeight,rootSize:w.getComputedStyle(d.documentElement).fontSize,viewportWidth:w.innerWidth,viewportHeight:w.innerHeight,hero:e.matches(".mc-hero h1")}}''')


def assert_responsive_paint(before, after):
    # Check every non-geometric property exactly, including the root rem basis.
    geometry = {'size','viewportWidth','viewportHeight'}
    assert {k:v for k,v in before.items() if k not in geometry} == {k:v for k,v in after.items() if k not in geometry}, (before,after)
    for sample in (before,after):
        assert sample['hero'] and sample['viewportWidth']>0 and sample['viewportHeight']>0, sample
        assert sample['size'].endswith('px') and sample['rootSize'].endswith('px'), sample
        rem=float(sample['rootSize'][:-2]); width=sample['viewportWidth']
        predicted=max(2.8*rem,min(.08*width,6.8*rem))
        # CSSOM serializes computed lengths with finite decimal precision.
        # This is not an allowance for viewport-independent style drift.
        assert abs(float(sample['size'][:-2])-predicted)<=.001, {'sample':sample,'expected_px':predicted}
    if before['viewportWidth']==after['viewportWidth']:
        assert before['size']==after['size'], (before,after)


def test_responsive_paint_contract():
    # Real Chromium, the actual witness stylesheet, and controlled geometry.
    # Both the 710->711px change and the min/max clamps must obey the rule.
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    css=(ROOT/'runtime/websites'/SITE/'style.css').read_text(encoding='utf-8')
    assert HEADLINE_RULE.search(css), 'Witness responsive rule changed; reconcile acceptance'
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page(viewport={'width':1600,'height':900})
            page.set_content('<iframe title="responsive-witness" style="border:0;width:710px;height:600px"></iframe>')
            frame=page.frame_locator('iframe[title="responsive-witness"]')
            page.locator('iframe').evaluate('(f,css)=>{const d=f.contentDocument;const s=d.createElement("style");s.textContent=css;d.head.append(s);d.body.innerHTML="<section class=mc-hero><h1>Witness</h1></section>";}',css)
            heading=frame.locator('h1'); first=paint(heading)
            for width in (711,320,1500,710):
                page.locator('iframe').evaluate('(f,w)=>{f.style.width=w+"px";}',width)
                sample=paint(heading)
                assert sample['viewportWidth']==width, sample
                assert_responsive_paint(first,sample)
            assert paint(heading)==first
            with pytest.raises(AssertionError):assert_responsive_paint(first,{**first,'color':'rgb(1, 2, 3)'})
            with pytest.raises(AssertionError):assert_responsive_paint(first,{**first,'size':'56.88px'})
            with pytest.raises(AssertionError):assert_responsive_paint(first,{**first,'rootSize':'17px'})
            with pytest.raises(AssertionError):assert_responsive_paint(first,{**first,'viewportWidth':711,'size':'56.8px'})
        finally:browser.close()


def transition(page, theme, chrome):
    result=page.evaluate('''([theme,chrome])=>{const a=window.__mcelWorkbench.app,r=document.getElementById('mcel-workbench'),c=McelUnifiedPresentationController;const t=a.setColorTheme(theme);const v=c.setPreferredChrome(chrome);return {theme:t.status,reportedTheme:a.colorPresentation().theme,chrome:v.status,marker:r.getAttribute('data-mcel-semantic-chrome'),owner:c.inspect(r)?.appId,report:c.operationalReport(r)?.profiles?.chrome}}''',[theme,chrome])
    assert result=={'theme':'applied','reportedTheme':theme,'chrome':'applied','marker':chrome,'owner':'web-studio','report':chrome},result


def cleanup(page):
    page.evaluate('window.__mcelWorkbench.app.unmount()')
    assert page.locator('[data-web-studio-canvas], [data-web-studio-preview], [data-web-studio-asset-policy]').count()==0
    assert page.locator('link[href*="/grapesjs/0.22.14/"], link[href="'+ICON_CSS+'"]').count()==0
    assert page.evaluate('''()=>{const r=document.getElementById('mcel-workbench');return !McelSemanticOperationalRuntime.inspectMount(r)&&!McelUnifiedPresentationController.inspect(r)&&!McelUnifiedPresentationController.operationalReport(r)&&!r.hasAttribute('data-mcel-semantic-chrome')&&!r.hasAttribute('data-mcel-form-profile')}''')


def workflow(tmp_path, live):
    from playwright.sync_api import sync_playwright, expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    witness=ROOT/'runtime/websites'/SITE
    # Refuse linked source trees rather than risk a copied symlink referring
    # back to live storage. is_junction exists on the Windows Python 3.12 path.
    for path in (witness,*witness.rglob('*')):
        assert not path.is_symlink() and not getattr(path,'is_junction',lambda:False)(),path
    source,dest=copy_site(tmp_path,SITE)
    original_bytes=inventory(source)
    initial=read_project(tmp_path,SITE)
    if live: assert HEADLINE_RULE.search(initial['css']), 'Witness responsive rule changed; reconcile acceptance'
    # Both clients must observe the same actual persistent revision before edits.
    calls=[]; snapshots=[]; save_attempts=[]; released_tokens=[]; lock=Lock()
    def bridge(path,body):
        assert (body is None and urlsplit(path).path in GET_PATHS) or (body is not None and path in POST_PATHS),path
        result=call(tmp_path,path,body)
        with lock:
            calls.append((path,result[0]))
            if path==BASE+'/save':save_attempts.append((body,result[0]))
            if path==BASE+'/preview' and result[0]==200:snapshots.append(result[1])
            if path==BASE+'/preview/release' and result[0]==200:released_tokens.append(body['token'])
        return result
    with (authoring_host(tmp_path,bridge) if live else nullcontext(None)) as origin, sync_playwright() as pw:
        browser,label=launch_semantic_browser(pw)
        contexts=[]; errors=[]; navigation=[]; context_events=[]; cdp_sessions=[]; identities={}; phase="mount"
        # Only report safe URL classifications, never preview tokens or authored URLs.
        def location_kind(url):
            if url == "about:blank": return "about:blank"
            if url.startswith("chrome-error:"): return "chrome-error"
            parsed=urlsplit(url)
            if origin and f"{parsed.scheme}://{parsed.netloc}"==origin:
                return "authoring-host" if parsed.path==HOST else "other-host-path"
            return "other-"+(parsed.scheme or "unknown")
        def trace(page, client, event, url):
            if len(navigation)<200:
                navigation.append({"client":client,"phase":phase,"event":event,"location":location_kind(url)})
        try:
            def mount():
                context=browser.new_context(viewport={'width':1500,'height':1000});contexts.append(context)
                page=context.new_page();page.on('dialog',lambda d:d.dismiss() if d.type=='beforeunload' else d.accept());page.on('pageerror',lambda e:errors.append(str(e)))
                client=len(contexts)
                def navigated(frame):
                    if frame==page.main_frame:
                        trace(page,client,'main-frame-navigated',frame.url)
                def navigation_request(req):
                    if req.is_navigation_request():
                        try: main=req.frame==page.main_frame
                        except Exception: main=False
                        if main: trace(page,client,'main-navigation-request',req.url)
                page.on('framenavigated',navigated);page.on('request',navigation_request)
                page.on('crash',lambda:trace(page,client,'page-crash',page.url))
                if live:
                    # CDP observes context disposal even when no Playwright
                    # main-frame navigation event is emitted. Diagnostic only.
                    cdp=context.new_cdp_session(page);cdp_sessions.append(cdp)
                    root_frame=cdp.send('Page.getFrameTree')['frameTree']['frame']['id']
                    worlds={}
                    def world_event(event, **extra):
                        if len(context_events)<400:
                            context_events.append({'client':client,'phase':phase,'event':event,**extra})
                    def created(payload):
                        ctx=payload['context'];aux=ctx.get('auxData',{})
                        kind=('main' if aux.get('frameId')==root_frame else 'child' if aux.get('frameId') else 'unknown')+('-default' if aux.get('isDefault') else '-isolated')
                        worlds[ctx['id']]=kind
                        world_event('created',context_id=ctx['id'],world=kind)
                    def destroyed(payload):
                        ident=payload.get('executionContextId');kind=worlds.pop(ident,'unknown')
                        world_event('destroyed',context_id=ident,world=kind)
                    def cleared(_):
                        world_event('cleared',worlds=list(worlds.values()));worlds.clear()
                    cdp.on('Runtime.executionContextCreated',created)
                    cdp.on('Runtime.executionContextDestroyed',destroyed)
                    cdp.on('Runtime.executionContextsCleared',cleared)
                    cdp.send('Runtime.enable')
                    def route(r):
                        url=r.request.url; parsed=urlsplit(url)
                        with lock: preview_origins={v['origin'] for v in snapshots}
                        base=f'{parsed.scheme}://{parsed.netloc}'
                        if base==origin or base in preview_origins or is_editor_resource(r.request,page.main_frame):r.continue_()
                        else:r.abort()
                    page.route('**/*',route)
                    response=page.goto(origin+HOST+'?site='+SITE,wait_until='load',timeout=20000)
                    assert response.ok and response.server_addr()['ipAddress']=='127.0.0.1'
                    page.evaluate(EDITOR_OBSERVATION)
                else:
                    page.route('**/*',lambda r:r.abort())
                    page.expose_function('wsC5Request',bridge)
                    shim='''<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.wsC5Request(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
                    page.set_content(render_web_studio_page(ROOT).replace('</head>',shim+'</head>',1),wait_until='load')
                # start() returns a promise; awaiting it is mandatory before
                # collection selection. The load event alone is not readiness.
                assert page.evaluate('window.__mcelAppMountReady') is True
                if not live:
                    assert page.evaluate('s=>window.__mcelWorkbench.app.readState("state:sites").some(v=>v.id===s)',SITE)
                    run(page,'choose-site',{'key':SITE},'selected')
                page.wait_for_function('s=>window.__mcelWorkbench.app.readState("state:source")?.site===s&&!document.getElementById("mcel-workbench").inert',arg=SITE)
                select_region(page,'source')
                # Keep document identity evidence separate from same-document
                # history events (which legitimately change the URL).
                identity=uuid4().hex
                page.evaluate('id=>window.__wsC5DocumentIdentity=id',identity)
                identities[client]=identity
                return page,identity
            a,a_identity=mount(); b,b_identity=mount()
            assert a.context!=b.context and observe(a)['revision']==observe(b)['revision']==initial['revision']
            if live: print('WS09C5 HOST TRANSPORT',label,origin,flush=True)
            draft=a.locator(FORM); replacement='WS09C5 disposable headline'; phase='edit-and-stage'
            image_name=None; image_bytes=None
            if live:
                phase='open-actual-design'
                run(a,'open-design')
                a.wait_for_function('window.wsC5Editor?.Canvas?.getDocument()?.body')
                assert a.evaluate('window.__wsC5DocumentIdentity')==a_identity,'Unexpected document replacement after open-design'
                assert a.evaluate('window.grapesjs.version')=='0.22.14'
                phase='edit-and-stage'
                status, library=call(tmp_path,BASE+'/assets?site='+SITE); assert status==200
                existing={row['path'] for row in library['assets']}
                edit_headline(a,a_identity,replacement)
                expect(design_canvas(a).locator('h1').first).to_have_text(replacement)
                a.locator('[aria-label="Import project image"]').set_input_files({'name':'witness.png','mimeType':'image/png','buffer':png((99,45,20))})
                expect(a.locator('#mcel-workbench-status')).to_contain_text('Image staged in project library')
                a.get_by_role('button',name='Insert or replace project image').click()
                # Find the newly imported content-addressed image, not a saved
                # asset from a previously used website.
                rows=a.locator('.gjs-am-asset'); expect(rows.first).to_be_visible()
                names={n for text in rows.all_text_contents() for n in re.findall(r'assets/ws-[0-9a-f]{64}\.png',text)}-existing
                assert len(names)==1,names
                image_name=names.pop(); asset=rows.filter(has_text=image_name);expect(asset).to_have_count(1);asset.dblclick()
                canvas=design_canvas(a)
                heading=canvas.locator('h1').first;expect(heading).to_have_text(replacement)
                img=canvas.locator('img[src*="#wsasset='+quote(image_name,safe='')+'"]')
                expect(img).to_have_count(1);img.evaluate('async e=>{await e.decode();if(e.naturalWidth!==2)throw Error("bad image") }')
                # Exercise actual reversible shared chrome/color transitions with
                # an open editor, not a custom CSS override or remount.
                engine_before=a.evaluate('[wsC5Editor.getHtml(),wsC5Editor.getCss()]')
                before_paint=paint(heading)
                for theme,chrome in [('theme-civic','chrome-vulcan'),('theme-machine','chrome-tng-side-rails'),('theme-civic','chrome-vulcan')]:
                    transition(a,theme,chrome)
                    assert_responsive_paint(before_paint,paint(heading))
                    assert a.evaluate('[wsC5Editor.getHtml(),wsC5Editor.getCss()]')==engine_before
                run(a,'stage-design')
                assert image_name in draft.input_value() and '#wsasset=' not in draft.input_value()
            else:
                # The independent engine gate is never silently replaced by a double.
                changed,count=re.subn(r'(<h1\b[^>]*>).*?(</h1\s*>)',lambda m:m[1]+replacement+m[2],initial['html'],count=1,flags=re.I|re.S)
                assert count==1,'Existing site must contain a headline witness'
                draft.fill(changed)
            edited=draft.input_value(); assert replacement in edited
            assert read_project(tmp_path,SITE)==initial
            phase='draft-preview-and-presentation'
            run(a,'open-preview',{'mode':'draft','device':'desktop'})
            snap=snapshots[-1];assert replacement.encode() in request(snap,'/')[2]
            if image_name:
                code,_,image_bytes=request(snap,'/'+image_name);assert code==200;validate_import(image_name,image_bytes)
                assert not (dest/image_name).exists()
            if live:
                select_region(a,'preview')
                view=a.locator('[data-web-studio-preview]').frame_locator('iframe').frame_locator('iframe')
                heading=view.locator('h1').first;expect(heading).to_have_text(replacement)
                view.locator('img[src="'+image_name+'"]').evaluate('async e=>{await e.decode();if(e.naturalWidth!==2)throw Error("bad image") }')
                before_paint=paint(heading)
            for theme,chrome in [('theme-machine','chrome-tng-side-rails'),('theme-civic','chrome-vulcan'),('theme-machine','chrome-tng-side-rails')]:
                transition(a,theme,chrome)
                assert observe(a)['revision']==initial['revision'] and draft.input_value()==edited
                if live: assert_responsive_paint(before_paint,paint(heading))
                assert request(snap,'/')[0]==200
            # Independent client writes through its own UI/HTTP session.
            phase='independent-writer-and-conflict'
            b.bring_to_front()
            select_region(b,'source')
            ui_intent(b,'open-file',{'file':'css'})
            competing=initial['css']+'\n/* WS09C5 independent client */\n'
            assert b.locator(FORM).input_value()==initial['css']
            ui_intent(b,'save-file',{'body':competing})
            winner=read_project(tmp_path,SITE); assert 'WS09C5 independent client' in winner['css'] and winner['html']==initial['html']
            assert observe(b)['revision']==winner['revision']
            a.bring_to_front()
            select_region(a,'source')
            run(a,'save-file',{'body':draft.input_value()},'failed')
            assert draft.input_value()==edited and read_project(tmp_path,SITE)==winner
            assert (BASE+'/save',409) in calls
            # The shared capability handler closes the preview BEFORE attempting
            # a save, even when CAS refuses that save. The old snapshot must be
            # revoked; its lifetime is independent of the retained draft bytes.
            deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                with lock: released=snap['token'] in released_tokens
                if released and request(snap,'/')[0]==410:break
                time.sleep(.05)
            with lock: assert snap['token'] in released_tokens, 'Save did not release the original preview token'
            assert request(snap,'/')[0]==410, 'Old snapshot remains accessible after save attempt'
            if image_name:
                assert not (dest/image_name).exists(), 'Refused save persisted the staged image'
                assert request(snap,'/'+image_name)[0]==410, 'Released snapshot still serves the staged image'
                failed,status=save_attempts[-1];assert status==409
                assert base64.b64decode(failed['assets'][image_name])==image_bytes
                # An explicit retry must submit the identical retained draft,
                # proving the in-memory image survived the refusal as well.
                run(a,'save-file',{'body':draft.input_value()},'failed')
                assert save_attempts[-1]==(failed,409) and read_project(tmp_path,SITE)==winner
            # Explicitly reconcile: reload the winner and re-stage the preserved
            # HTML and image; never replay against a stale revision.
            phase='explicit-reconciliation'
            run(a,'close-preview')
            deadline=time.monotonic()+5
            while request(snap,'/')[0]!=410 and time.monotonic()<deadline:time.sleep(.05)
            assert request(snap,'/')[0]==410
            run(a,'discard-draft');assert observe(a)['revision']==winner['revision']
            if live:
                run(a,'open-design')
                a.wait_for_function('window.wsC5Editor?.Canvas?.getDocument()?.body')
                assert a.evaluate('window.__wsC5DocumentIdentity')==a_identity,'Unexpected document replacement during reconciliation'
                edit_headline(a,a_identity,replacement)
                expect(design_canvas(a).locator('h1').first).to_have_text(replacement)
                a.locator('[aria-label="Import project image"]').set_input_files({'name':'witness.png','mimeType':'image/png','buffer':png((99,45,20))})
                expect(a.locator('#mcel-workbench-status')).to_contain_text('Image staged in project library')
                a.get_by_role('button',name='Insert or replace project image').click();a.locator('.gjs-am-asset').filter(has_text=image_name).dblclick()
                run(a,'stage-design')
            else:draft.fill(edited)
            run(a,'save-file',{'body':draft.input_value()})
            final=read_project(tmp_path,SITE)
            assert replacement in final['html'] and final['css']==winner['css'] and final['js']==initial['js'] and final['builder']==initial['builder']
            if image_name:assert image_name in final['html'] and (dest/image_name).read_bytes()==image_bytes
            phase='saved-preview-and-teardown'
            b.bring_to_front();select_region(b,'source')
            ui_intent(b,'open-site');assert observe(b)['revision']==final['revision']
            a.bring_to_front()
            run(a,'open-preview',{'mode':'saved','device':'desktop'});saved=snapshots[-1]
            assert replacement.encode() in request(saved,'/')[2]
            if image_name:assert request(saved,'/'+image_name)[2]==image_bytes
            # Dispose with a live preview and, for live acceptance, an open editor.
            if live:
                select_region(a,'preview')
                saved_view=a.locator('[data-web-studio-preview]').frame_locator('iframe').frame_locator('iframe')
                expect(saved_view.locator('h1').first).to_have_text(replacement)
                saved_view.locator('img[src="'+image_name+'"]').evaluate('async e=>{await e.decode();if(e.naturalWidth!==2)throw Error("bad saved image") }')
                select_region(a,'source');run(a,'open-design')
            assert a.evaluate('window.__wsC5DocumentIdentity')==a_identity
            assert b.evaluate('window.__wsC5DocumentIdentity')==b_identity
            cleanup(a);cleanup(b)
            deadline=time.monotonic()+5
            while request(saved,'/')[0]!=410 and time.monotonic()<deadline:time.sleep(.05)
            assert all(request(v,'/')[0]==410 for v in snapshots)
            assert inventory(source)==original_bytes and read_project(tmp_path,SITE)==final
            assert not errors,errors
        except Exception as error:
            if contexts:
                report_dir=ROOT/'runtime/reports/web-studio/WS09C5-diagnostics'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid4().hex[:8]);report_dir.mkdir(parents=True,exist_ok=False)
                # Never dump project source, asset bytes, browser storage or preview tokens.
                main_probes=[]
                # Observe the actual main world after a failure. Do not retry an
                # intent or reload; report only booleans, never document data.
                for client,cdp in enumerate(cdp_sessions,1):
                    try:
                        expression='JSON.stringify({sameDocument:window.__wsC5DocumentIdentity==='+json.dumps(identities.get(client))+',hasWorkbench:!!window.__mcelWorkbench?.app,ready:document.readyState})'
                        result=cdp.send('Runtime.evaluate',{'expression':expression,'returnByValue':True})
                        value=result.get('result',{}).get('value')
                        main_probes.append({'client':client,'observation':json.loads(value) if isinstance(value,str) else None,'exception':bool(result.get('exceptionDetails'))})
                    except Exception as exc:
                        main_probes.append({'client':client,'probe_error_type':type(exc).__name__})
                report={'status':'FAIL','phase':phase,'browser':label,'exception_type':type(error).__name__,'calls':calls,'snapshots_created':len(snapshots),'actual_engine':live,'navigation':navigation,'execution_contexts':context_events,'main_world_probes':main_probes}
                (report_dir/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
                print('WS09C5 DIAGNOSTICS',report_dir/'report.json',flush=True)
            raise
        finally:
            for context in contexts:context.close()
            browser.close()
            for v in snapshots:SERVICE.release(tmp_path,v['token'])


def test_browser_independent_drafts_and_presentation(tmp_path):workflow(tmp_path,False)


@pytest.mark.skipif(os.environ.get('MCEL_WS09C5_LIVE_AUTHORING')!='1',reason='Opt-in actual GrapesJS and two HTTP browser contexts')
def test_live_authoring_convergence(tmp_path):workflow(tmp_path,True)
