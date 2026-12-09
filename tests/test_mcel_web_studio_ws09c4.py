"""WS09C4: bounded diagnostic transport and opt-in refresh of isolated drafts."""
import os
import time
import json
from pathlib import Path
from datetime import datetime, timezone
import uuid
import pytest
from main_computer.web_studio_preview import SERVICE
from main_computer.website_project_manifest import read_website_project_files, save_website_project_files
from main_computer.mcel_web_studio_application import render_web_studio_page
from test_mcel_web_studio_ws04 import request, setup, make, real_loopback_host
from test_mcel_web_studio_ws02 import ROOT, BASE, call

SCRIPT=ROOT/'main_computer/web/applications/scripts/mcel-web-studio-preview.js'


def test_snapshot_diagnostics_expiry_and_no_mutation(tmp_path,monkeypatch):
    import main_computer.web_studio_preview as preview
    before=setup(tmp_path)
    monkeypatch.setattr(preview,'TTL_SECONDS',1)
    v=make(tmp_path,before,{'html':'<!doctype html><h1>Draft</h1>'})
    try:
        status,headers,body=request(v,'/')
        assert status==200 and body.startswith(b'<!doctype html>')
        for kind in (b'script-error',b'promise-rejection',b'resource-error',b'policy-violation'):
            assert kind in body
        assert b"},true)" in body and "sandbox allow-scripts" in headers['Content-Security-Policy']
        code,h,wrapper=request(v,'/__ws04/embedded')
        assert code==200 and b"e.origin!=='null'" in wrapper and b'count>=200' in wrapper
        assert b'session=location.hostname' in wrapper and b'controller?.abort()' in wrapper
        assert 'frame-src '+v['origin'] in h['Content-Security-Policy']
        assert request(v,'/__ws04/status')[0]==200
        deadline=time.monotonic()+3
        while request(v,'/__ws04/status')[0]!=410 and time.monotonic()<deadline:time.sleep(.05)
        assert request(v,'/')[0]==410
        assert read_website_project_files(tmp_path,'alpha-site')==before
    finally:SERVICE.release(tmp_path,v['token'])


def test_browser_diagnostic_admission_history_and_expiry():
    from playwright.sync_api import sync_playwright, expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page();page.route('**/*',lambda r:r.abort());page.set_content('<div id="host"></div>')
            page.add_script_tag(content=SCRIPT.read_text(encoding='utf-8'))
            page.evaluate('''()=>{window.released=[];window.notices=[];window.rev='a'.repeat(64);window.makeReceipt=(token,ttl=900)=>({site:'alpha-site',revision:rev,mode:'draft',token,digest:rev,origin:'http://'+token+'.localhost:18101',expires_in:ttl,resources:1});window.preview=McelWebStudioPreview.create({host:()=>document.querySelector('#host'),release:t=>released.push(t),notice:m=>notices.push(m)});window.v=makeReceipt('b'.repeat(48));preview.open(v,v.site,rev,'draft','mobile','one');window.frame=document.querySelector('iframe').contentWindow;window.emit=(data,source=frame,origin=v.origin)=>dispatchEvent(new MessageEvent('message',{source,origin,data:{kind:'ws04-diagnostic',session:v.token,category:'script-error',...data}}));}''')
            page.evaluate('''()=>{emit({message:'first'});emit({category:'promise-rejection',message:'second'});emit({category:'resource-error',message:'<img src=x onerror=alert(1)>'});emit({message:'wrong-origin'},frame,'https://other.invalid');emit({message:'wrong-source'},window);emit({message:'wrong-session',session:'c'.repeat(48)});emit({message:'wrong-category',category:'constructor'});}''')
            entries=page.locator('[data-preview-diagnostics] li');assert entries.count()==3
            assert entries.all_text_contents()==['JavaScript error: first','Promise rejection: second','Resource failure: <img src=x onerror=alert(1)>']
            assert page.locator('[data-preview-diagnostics] img').count()==0
            page.evaluate('''()=>{for(let i=0;i<220;i++)emit({message:'error '+i});}''')
            assert entries.count()==50;expect(page.locator('[data-preview-diagnostics] p')).to_contain_text('session limit reached')
            page.evaluate('''()=>{window.oldFrame=frame;window.oldReceipt=v;v=makeReceipt('c'.repeat(48),1);preview.open(v,v.site,rev,'draft','desktop','two');frame=document.querySelector('iframe').contentWindow;emit({message:'stale',session:oldReceipt.token},oldFrame,oldReceipt.origin);emit({message:'new'});}''')
            assert entries.all_text_contents()==['JavaScript error: new']
            expect(page.locator('[data-web-studio-preview]')).to_have_count(0,timeout=4000)
            assert page.evaluate('released')==['b'*48,'c'*48]
            assert 'expired' in page.evaluate('notices')[0]
            page.evaluate('preview.dispose()')
        finally:browser.close()


def test_browser_injected_diagnostic_categories(tmp_path):
    # Real browser execution of the server-injected script in an opaque
    # srcdoc. This does not substitute for the wrapper/HTTP transport gate.
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    before=setup(tmp_path);v=make(tmp_path,before,{'html':'''<!doctype html><h1>Diagnostic witness</h1><img src="data:image/png;base64,AAAA"><script>setTimeout(()=>{throw Error('script witness')},10);Promise.reject('promise witness');</script>'''})
    try:
        body=request(v,'/')[2].decode('utf-8')
        with sync_playwright() as pw:
            browser,_=launch_semantic_browser(pw)
            try:
                page=browser.new_page();page.set_content('<main>Host</main>')
                page.evaluate('''html=>{window.events=[];const f=document.createElement('iframe');f.sandbox='allow-scripts';addEventListener('message',e=>{if(e.source===f.contentWindow&&e.origin==='null'&&e.data?.kind==='ws04-diagnostic')events.push(e.data);});f.srcdoc=html;document.body.append(f);}''',body)
                page.wait_for_function("['script-error','promise-rejection','resource-error'].every(k=>events.some(e=>e.category===k))")
                result=page.evaluate('events');assert any('script witness' in e['message'] for e in result) and any('promise witness' in e['message'] for e in result)
            finally:browser.close()
    finally:SERVICE.release(tmp_path,v['token'])


def workflow(tmp_path,live):
    from playwright.sync_api import sync_playwright, expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    setup(tmp_path)
    initial='<!doctype html><h1>Saved</h1><img src="/assets/missing.png"><script>setTimeout(()=>{throw Error("script witness")},10);Promise.reject("promise witness");</script>'
    save_website_project_files(tmp_path,'alpha-site',html=initial)
    before=read_website_project_files(tmp_path,'alpha-site');beta=read_website_project_files(tmp_path,'beta-site');created=[];calls=[]
    def bridge(path,body):
        result=call(tmp_path,path,body);calls.append((path,body,result[0]))
        if path==BASE+'/preview' and result[0]==200:created.append(result[1])
        return result
    from contextlib import nullcontext
    with (real_loopback_host(tmp_path,bridge) if live else nullcontext(None)) as origin, sync_playwright() as pw:
        browser,label=launch_semantic_browser(pw)
        try:
            page=browser.new_page(viewport={'width':1440,'height':900});page.on('dialog',lambda d:d.accept());requests=[];page.on('request',lambda r:requests.append(r.url));page.route('https://privileged.invalid/**',lambda r:r.abort())
            if live:
                res=page.goto(origin+'/applications/web-studio',wait_until='load',timeout=20000);assert res.ok and res.server_addr()['ipAddress']=='127.0.0.1';print('WS09C4 HOST TRANSPORT',res.server_addr(),label,flush=True)
            else:
                page.route('**/*',lambda r:r.abort());page.expose_function('wsTestRequest',bridge)
                shim='''<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.wsTestRequest(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
                page.set_content(render_web_studio_page(ROOT).replace('</head>',shim+'</head>',1),wait_until='load')
            assert page.evaluate('window.__mcelAppMountReady') is True
            run=lambda n,a={}:page.evaluate('([n,a])=>window.__mcelWorkbench.app.execute("intent:"+n,a)',[n,a])
            assert run('choose-site',{'key':'alpha-site'})['disposition']=='selected';page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
            assert run('open-preview',{'mode':'draft','device':'mobile'})['disposition']=='completed'
            panel=page.locator('[data-web-studio-preview]');auto=panel.locator('[data-preview-auto-status]')
            expect(auto).to_contain_text('off');assert len(created)==1
            if live:
                expect(panel.locator('[data-preview-diagnostics] li').filter(has_text='script witness')).to_have_count(1)
                expect(panel.locator('[data-preview-diagnostics] li').filter(has_text='promise witness')).to_have_count(1)
                expect(panel.locator('[data-preview-diagnostics] li').filter(has_text='missing.png')).to_have_count(1)
                inner=panel.frame_locator('iframe').frame_locator('iframe')
                try:inner.locator('h1').evaluate('()=>{location.href="https://privileged.invalid/navigation"}')
                except Exception:pass
                page.wait_for_timeout(300);assert not any('privileged.invalid' in u for u in requests)
            textarea=page.locator('form[data-intent="intent:save-file"] textarea[name="body"]');textarea.fill('<h1>First unsaved</h1>');page.wait_for_timeout(1100);assert len(created)==1
            receipt=run('set-preview-refresh',{'enabled':'on'});assert receipt['disposition']=='completed',receipt
            textarea.fill('<h1>Second unsaved</h1>');page.wait_for_timeout(300);textarea.fill('<h1>Final unsaved</h1>')
            expect(panel.locator('iframe')).not_to_have_attribute('src',created[0]['origin']+'/__ws04/embedded',timeout=10000)
            assert len(created)==2 and b'Final unsaved' in request(created[-1],'/')[2]
            expect(auto).to_contain_text('on');assert panel.locator('iframe').get_attribute('width')=='390'
            deadline=time.monotonic()+5
            while request(created[0],'/')[0]!=410 and time.monotonic()<deadline:page.wait_for_timeout(50)
            assert request(created[0],'/')[0]==410
            page.wait_for_timeout(1300);assert len(created)==2 # no idle churn
            assert run('resize-preview',{'device':'desktop'})['disposition']=='completed'
            assert run('set-preview-refresh',{'enabled':'off'})['disposition']=='completed'
            textarea.fill('<h1>Refresh off</h1>');page.wait_for_timeout(1300);assert len(created)==2
            assert run('set-preview-refresh',{'enabled':'on'})['disposition']=='completed'
            # A competing write refuses automatic refresh but preserves the draft
            # and the previous immutable snapshot. No automatic retry storm.
            save_website_project_files(tmp_path,'alpha-site',css='/* competing write */')
            textarea.fill('<h1>Conflict draft</h1>');expect(auto).to_contain_text('paused after refusal',timeout=10000)
            assert textarea.input_value()=='<h1>Conflict draft</h1>' and request(created[-1],'/')[0]==200
            attempts=sum(p==BASE+'/preview' for p,_,_ in calls);page.wait_for_timeout(1300);assert sum(p==BASE+'/preview' for p,_,_ in calls)==attempts
            assert run('close-preview')['disposition']=='completed';expect(panel).to_have_count(0)
            assert run('discard-draft')['disposition']=='completed'
            assert run('open-preview',{'mode':'saved','device':'desktop'})['disposition']=='completed'
            assert run('set-preview-refresh',{'enabled':'on'})['disposition']!='completed'
            assert run('close-preview')['disposition']=='completed'
            assert run('open-preview',{'mode':'draft','device':'desktop'})['disposition']=='completed'
            assert run('set-preview-refresh',{'enabled':'on'})['disposition']=='completed'
            page.evaluate('window.__mcelWorkbench.app.unmount()');expect(panel).to_have_count(0)
            page.wait_for_timeout(1300);assert all(request(v,'/')[0]==410 for v in created)
            assert read_website_project_files(tmp_path,'alpha-site')['html']==before['html'] and read_website_project_files(tmp_path,'beta-site')==beta
        except Exception as error:
            if live:
                dest=ROOT/'runtime/reports/web-studio/WS09C4-diagnostics'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]);dest.mkdir(parents=True,exist_ok=False)
                def redact(value):
                    text=str(value)
                    for v in created:text=text.replace(v['token'],'<preview-token>')
                    return text
                (dest/'report.json').write_text(json.dumps({'status':'FAIL','browser':label,'error':redact(error),'frames':[redact(f.url) for f in page.frames],'requests':[redact(u) for u in requests]},indent=2),encoding='utf-8')
                print('WS09C4 DIAGNOSTICS',dest/'report.json',flush=True)
            raise
        finally:
            browser.close()
            for v in created:SERVICE.release(tmp_path,v['token'])


def test_browser_auto_refresh_contract(tmp_path):workflow(tmp_path,False)


@pytest.mark.skipif(os.environ.get('MCEL_WS09C4_LIVE_PREVIEW')!='1',reason='Opt-in real loopback HTTP and opaque nested preview')
def test_live_preview_lifecycle(tmp_path):workflow(tmp_path,True)


def test_browser_late_receipt_after_expiry_is_released(tmp_path):
    from playwright.sync_api import sync_playwright, expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    setup(tmp_path);created=[]
    def bridge(path,body):
        code,value=call(tmp_path,path,body)
        if path==BASE+'/preview' and code==200:
            created.append(value)
            if len(created)==1:return code,{**value,'expires_in':1}
            if len(created)==2:time.sleep(1.3)
        return code,value
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page(viewport={'width':1440,'height':900});page.route('**/*',lambda r:r.abort());page.expose_function('wsTestRequest',bridge)
            shim='''<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.wsTestRequest(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
            page.set_content(render_web_studio_page(ROOT).replace('</head>',shim+'</head>',1),wait_until='load')
            assert page.evaluate('window.__mcelAppMountReady') is True
            run=lambda n,a={}:page.evaluate('([n,a])=>window.__mcelWorkbench.app.execute("intent:"+n,a)',[n,a])
            assert run('choose-site',{'key':'alpha-site'})['disposition']=='selected';page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
            assert run('open-preview',{'mode':'draft','device':'desktop'})['disposition']=='completed'
            receipt=run('open-preview',{'mode':'draft','device':'desktop'});assert receipt['disposition']=='failed',receipt
            expect(page.locator('[data-web-studio-preview]')).to_have_count(0)
            assert len(created)==2
            deadline=time.monotonic()+5
            while any(request(v,'/')[0]!=410 for v in created) and time.monotonic()<deadline:page.wait_for_timeout(50)
            assert all(request(v,'/')[0]==410 for v in created)
        finally:
            browser.close()
            for v in created:SERVICE.release(tmp_path,v['token'])
