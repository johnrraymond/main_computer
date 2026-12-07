"""WS04: actual static HTTP transport, snapshot and browser boundary evidence."""
import os
import json
import uuid
from datetime import datetime, timezone
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlsplit
import pytest
from main_computer.website_project_manifest import read_website_project_files,save_website_project_files
from main_computer.web_studio_preview import SERVICE, public_path
from main_computer.mcel_web_studio_application import render_web_studio_page
from test_mcel_web_studio_ws02 import call,seed,BASE

ROOT=Path(__file__).resolve().parents[1]

def request(v,path,method='GET',host=None):
    u=urlsplit(v['origin']);conn=HTTPConnection('127.0.0.1',u.port,timeout=5)
    try:
        conn.request(method,path,headers={'Host':host or u.netloc});r=conn.getresponse();return r.status,dict(r.getheaders()),r.read()
    finally:conn.close()

def setup(root):
    seed(root);site=root/'runtime/websites/alpha-site';(site/'assets').mkdir();(site/'assets/test.json').write_text('{"test":1}');(site/'assets/private.json').write_text('secret');(site/'assets/test.css').write_text('h1 {color: rgb(12,34,56)}');(site/'blog').mkdir(exist_ok=True);(site/'blog/index.html').write_text('<h1>Blog page</h1>');(site/'data').mkdir(exist_ok=True);(site/'data/secret.sqlite').write_bytes(b'SECRET')
    return read_website_project_files(root,'alpha-site')

def make(root,before,overlay=None,mode='draft'):
    status,v=call(root,BASE+'/preview',{'site_id':'alpha-site','revision':before['revision'],'overlay':overlay or {},'mode':mode});assert status==200,v;return v

def test_snapshot_static_http_and_revocation(tmp_path):
    before=setup(tmp_path);beta=read_website_project_files(tmp_path,'beta-site');site=tmp_path/'runtime/websites/alpha-site'
    v=make(tmp_path,before,{'html':'<!doctype html><h1>Unsaved</h1>','css':'/* draft */','js':'window.executed=true;'});saved=make(tmp_path,before,mode='saved')
    try:
        status,headers,body=request(v,'/');assert status==200 and b'Unsaved' in body;assert 'sandbox allow-scripts' in headers['Content-Security-Policy'];assert "form-action 'none'" in headers['Content-Security-Policy'];assert v['origin'] in headers['Content-Security-Policy'];assert headers['Cache-Control']=='no-store'
        assert request(v,'/style.css')[2]==b'/* draft */';assert request(v,'/script.js')[2]==b'window.executed=true;';assert request(v,'/runtime.js')[0]==200
        assert request(saved,'/style.css')[2]==before['css'].encode();assert b'Unsaved' not in request(saved,'/')[2]
        assert request(v,'/blog')[2].endswith(b'<h1>Blog page</h1>')
        assert request(v,'/assets/test.json')[2]==b'{"test":1}'
        (site/'assets/test.json').write_text('{"test":2}');assert request(v,'/assets/test.json')[2]==b'{"test":1}'
        for path in ['/site.json','/builder.json','/.main-computer/runtime/runtime.json','/data/secret.sqlite','/assets/private.json','/../beta-site/index.html','/%2e%2e/beta-site/index.html','/assets/%5c..%5csite.json','/api/applications/websites/site','/runtime/websites/beta-site/index.html']:
            assert request(v,path)[0]==404,path
        assert request(v,'/','POST')[0]==405;assert request(v,'/',host='localhost:'+str(urlsplit(v['origin']).port))[0]==404
        assert request(v,'/__ws04/embedded')[0]==200;assert b'sandbox="allow-scripts"' in request(v,'/__ws04/viewer')[2]
        assert read_website_project_files(tmp_path,'alpha-site')==before and read_website_project_files(tmp_path,'beta-site')==beta
        assert call(tmp_path,BASE+'/preview/release',{'token':v['token']})[0]==200;assert request(v,'/')[0]==410;assert request(saved,'/')[0]==200
    finally:
        for x in [v,saved]:SERVICE.release(tmp_path,x['token'])

def test_snapshot_refuses_invalid_overlay_and_stale_revision(tmp_path):
    before=setup(tmp_path);body={'site_id':'alpha-site','revision':before['revision'],'overlay':{},'mode':'draft'}
    for bad in ({'overlay':{'../site.json':'bad'}},{'overlay':{'runtime_js':'bad'}},{'mode':'saved','overlay':{'html':'bad'}},{'mode':'published'},{'site_id':'../beta-site'},{'revision':''}):
        assert call(tmp_path,BASE+'/preview',{**body,**bad})[0]==400
    save_website_project_files(tmp_path,'alpha-site',css='/* competing write */');assert call(tmp_path,BASE+'/preview',body)[0]==409
    assert not public_path('assets/.env') and not public_path('data/file.sqlite')


def browser_workflow(tmp_path,live):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    setup(tmp_path)
    html='''<!doctype html><html><head><link rel="stylesheet" href="/style.css"><link rel="stylesheet" href="/assets/test.css"><script src="/script.js" defer></script></head><body><h1>Saved</h1><a id="blog" href="/blog/">Blog</a><form action="https://privileged.invalid/mutate" method="post"><button>Submit</button></form></body></html>'''
    save_website_project_files(tmp_path,'alpha-site',html=html,css='@media(max-width: 500px){h1{font-size:13px}}',js='document.body.dataset.ran="saved";')
    before=read_website_project_files(tmp_path,'alpha-site');beta=read_website_project_files(tmp_path,'beta-site');created=[];requests=[]
    def bridge(path,body):
        result=call(tmp_path,path,body)
        if path==BASE+'/preview' and result[0]==200:created.append(result[1])
        return result
    with sync_playwright() as p:
        browser,_=launch_semantic_browser(p)
        try:
            page=browser.new_page(viewport={'width':1600,'height':1000});page.context.route('https://privileged.invalid/**',lambda r:r.abort());page.on('request',lambda r:requests.append(r.url));page.on('console',lambda m:print('CONSOLE',m.type,m.text[:500],flush=True) if m.type in ('error','warning') else None);page.on('requestfailed',lambda r:print('REQUEST FAILED',r.url,r.failure,flush=True));page.on('dialog',lambda d:d.accept());page.expose_function('wsTestRequest',bridge)
            injection='''<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.wsTestRequest(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
            host=render_web_studio_page(ROOT).replace('</head>',injection+'</head>',1)
            # The interception mode still renders real documents with real response headers;
            # the live gate leaves preview network transport entirely to the browser.
            if not live:
                def preview_route(route):
                    u=urlsplit(route.request.url);status,headers,body=SERVICE.response(u.netloc,u.path+('?' + u.query if u.query else ''));route.fulfill(status=status,headers=headers,body=body)
                page.context.route('http://*.localhost:*/**',preview_route)
                page.set_content(host,wait_until='load')
            else:
                page.route('http://localhost:8765/**',lambda r:r.fulfill(status=200,content_type='text/html',body=host) if r.request.url=='http://localhost:8765/applications/web-studio' else r.abort())
                page.goto('http://localhost:8765/applications/web-studio',wait_until='load',timeout=20000)
            assert page.evaluate('window.__mcelAppMountReady') is True
            run=lambda n,a={}:page.evaluate('([n,a])=>window.__mcelWorkbench.app.execute("intent:"+n,a)',[n,a])
            assert run('choose-site',{'key':'alpha-site'})['disposition']=='selected';page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
            textarea=page.locator('form[data-intent="intent:save-file"] textarea[name="body"]');textarea.fill(html.replace('Saved','Unsaved'))
            assert run('open-file',{'file':'js'})['disposition']=='completed'
            textarea.fill('''document.body.dataset.ran="draft";try{parent.document.body;document.body.dataset.parent="accessible"}catch(e){document.body.dataset.parent="blocked"}fetch("https://privileged.invalid/api").then(()=>document.body.dataset.network="accessible").catch(()=>document.body.dataset.network="blocked");fetch("/assets/test.json").then(r=>r.json()).then(v=>document.body.dataset.asset=v.test);''')
            receipt=run('open-preview',{'mode':'draft','device':'mobile'});assert receipt['disposition']=='completed',receipt
            outer=page.frame_locator('[data-web-studio-preview] iframe');inner=outer.frame_locator('iframe');body=inner.locator('body');
            try:inner.locator('h1').wait_for(timeout=10000)
            except Exception:
                print('Preview frame navigation failed; see WS04 diagnostic report.',flush=True);raise
            from playwright.sync_api import expect
            expect(body).to_have_attribute('data-ran','draft');expect(body).to_have_attribute('data-parent','blocked');expect(body).to_have_attribute('data-network','blocked');expect(body).to_have_attribute('data-asset','1');assert inner.locator('h1').inner_text()=='Unsaved';assert inner.locator('h1').evaluate('el=>getComputedStyle(el).fontSize')=='13px';assert inner.locator('h1').evaluate('el=>getComputedStyle(el).color')=='rgb(12, 34, 56)'
            inner.locator('form').evaluate('f=>f.requestSubmit()');page.wait_for_timeout(300)
            assert not any('privileged.invalid' in u for u in requests),requests
            assert run('resize-preview',{'device':'desktop'})['disposition']=='completed';assert inner.locator('h1').evaluate('el=>getComputedStyle(el).fontSize')!='13px'
            inner.locator('#blog').click();expect(inner.locator('h1')).to_have_text('Blog page')
            assert run('open-preview',{'mode':'saved','device':'desktop'})['disposition']=='completed';expect(inner.locator('h1')).to_have_text('Saved');expect(body).to_have_attribute('data-ran','saved')
            # Separate-window wrapper is not an unrestricted top-level authored document.
            with page.context.expect_page() as info:page.locator('[data-web-studio-preview] a').click()
            popup=info.value;popup.wait_for_load_state('load');assert popup.evaluate('window.opener===null')
            expect(popup.frame_locator('iframe').locator('h1')).to_have_text('Saved')
            # Attempt an authored document self-navigation. The outer wrapper's
            # frame-src should prevent an external navigation request. If the
            # browser allows it, this is an OPEN security gate, not a pass.
            try:inner.locator('body').evaluate('()=>{location.href="https://privileged.invalid/navigation"}')
            except Exception:pass  # context loss is evidence only; assert actual request absence below
            page.wait_for_timeout(500)
            assert not any('privileged.invalid' in u for u in requests),requests
            assert run('close-preview')['disposition']=='completed';assert page.locator('[data-web-studio-preview]').count()==0
            expect(popup.locator('iframe')).to_have_count(0,timeout=8000);popup.close()
            assert read_website_project_files(tmp_path,'alpha-site')==before and read_website_project_files(tmp_path,'beta-site')==beta
            assert run('choose-site',{'key':'beta-site'})['disposition']!='selected' # draft protected
            assert run('discard-draft')['disposition']=='completed'
            assert run('open-preview',{'mode':'saved','device':'desktop'})['disposition']=='completed'
            page.evaluate('window.__mcelWorkbench.app.unmount()');assert page.locator('[data-web-studio-preview]').count()==0
            page.wait_for_timeout(500)
            for v in created:assert request(v,'/')[0]==410
        except Exception as error:
            dest=ROOT/'runtime/reports/web-studio/WS04-diagnostics'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]);dest.mkdir(parents=True,exist_ok=False)
            # Redact unexpired bearer host tokens from diagnostic output.
            def redact(value):
                text=str(value)
                for v in created:text=text.replace(v['token'],'<preview-token>')
                return text
            (dest/'report.json').write_text(json.dumps({'status':'FAIL','live_transport':live,'error':redact(error),'frames':[redact(f.url) for f in page.frames],'requests':[redact(u) for u in requests]},indent=2),encoding='utf-8')
            try:page.screenshot(path=str(dest/'failure.png'),timeout=3000)
            except Exception:pass
            print('WS04 DIAGNOSTICS',dest/'report.json',flush=True);raise
        finally:
            browser.close()
            for v in created:SERVICE.release(tmp_path,v['token'])


def test_browser_opaque_script_boundary():
    # Deliberately narrow browser witness; not an origin/transport substitute.
    from playwright.sync_api import sync_playwright, expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    with sync_playwright() as p:
        browser,_=launch_semantic_browser(p)
        try:
            page=browser.new_page();page.set_content('<main id="privileged">Main Computer</main>')
            page.evaluate("""() => {const f=document.createElement('iframe'); f.sandbox='allow-scripts'; f.srcdoc=`<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'none'; form-action 'none'"><style>h1{color:rgb(12,34,56)}</style><h1>Draft</h1><script>document.body.dataset.ran='yes';try{parent.document.getElementById('privileged');document.body.dataset.parent='accessible'}catch(_){document.body.dataset.parent='blocked'};fetch('https://privileged.invalid/api').catch(()=>document.body.dataset.network='blocked')</script>`;document.body.append(f)}""")
            inner=page.frame_locator('iframe');body=inner.locator('body');expect(body).to_have_attribute('data-ran','yes');expect(body).to_have_attribute('data-parent','blocked');expect(body).to_have_attribute('data-network','blocked');assert inner.locator('h1').evaluate('e=>getComputedStyle(e).color')=='rgb(12, 34, 56)'
        finally:browser.close()

@pytest.mark.skipif(os.environ.get('MCEL_WS04_LIVE_PREVIEW')!='1',reason='Actual loopback browser transport is an explicit gate')
def test_browser_live_preview(tmp_path):browser_workflow(tmp_path,True)
