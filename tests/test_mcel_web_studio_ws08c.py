"""WS08C: real shared browser components and guarded proposal transport.
Model outputs are controlled at the existing pipeline seam, never live qualification.
"""
import json
from threading import Event, Thread
from main_computer import web_studio_ai as ai
from main_computer.website_project_manifest import read_website_project_files, save_website_project_files
from main_computer.mcel_web_studio_application import render_web_studio_page
from test_mcel_web_studio_ws08a import repo, stub, request, payload, SITE, URL, ROOT, BASE, call


def task(field, prompt='Make the requested change'):
    return {'field': field, 'prompt': prompt}


def batch(repo, tasks):
    return {'site_id':SITE,'revision':read_website_project_files(repo,SITE)['revision'],'tasks':tasks}


def batch_model(**kw):
    name=kw['user_prompt'].split('Explicit batch target: ',1)[1].split('. Edit only',1)[0]
    old=(kw['site_root']/name).read_bytes()
    if name=='builder.json':
        obj=json.loads(old);obj['blocks']=[{'type':'heading','text':'Batch heading'}];new=json.dumps(obj).encode()
    elif name=='style.css':new=b'/* batch css */\nbody { color: red; }\n'
    elif name=='script.js':new=b'// batch script\n'
    else:new=b'<!doctype html><html><body><h1>Batch heading</h1></body></html>'
    out=kw['output_dir']/name;out.parent.mkdir(parents=True);out.write_bytes(new)
    return {'ok':True,'terminal_state':'promotable_edit_artifact','live_write':False,'changed_files':[name],
            'dry_run':{'ok':True},'promotion':{'target_file':name,'replacement_file':str(out),'before_sha256':ai.digest(old),'after_sha256':ai.digest(new)}}


def test_batch_review_and_single_revision_save(repo,monkeypatch):
    before=read_website_project_files(repo,SITE);beta=read_website_project_files(repo,'beta-site');seen=[]
    def model(**kw):
        seen.append({p.name:p.read_bytes() for p in kw['site_root'].iterdir()});return batch_model(**kw)
    monkeypatch.setattr(ai,'run_generated_editor_pipeline',model)
    status,v=request(repo,batch(repo,[task('html'),task('css'),task('builder')]))
    assert status==200,v
    assert v['terminal_state']=='promotable_edit_artifact' and v['live_write'] is False and v['dry_run'] is True
    assert [c['field'] for c in v['changes']]==['html','css','builder']
    assert seen[0]==seen[1]==seen[2] and set(seen[0])=={'index.html','style.css','script.js','builder.json'}
    assert read_website_project_files(repo,SITE)==before
    changes={c['field']:c['after'] for c in v['changes']}
    assert call(repo,BASE+'/save',{'site_id':SITE,'revision':v['revision'],'files':changes})[0]==200
    actual=read_website_project_files(repo,SITE)
    assert 'Batch heading' in actual['html'] and 'batch css' in actual['css'] and json.loads(actual['builder'])['blocks'][0]['text']=='Batch heading'
    assert read_website_project_files(repo,'beta-site')==beta


def test_batch_rejects_partial_and_out_of_scope(repo,monkeypatch):
    before=read_website_project_files(repo,SITE)
    def wrong(**kw):
        v=batch_model(**kw)
        if 'style.css' in kw['user_prompt']:v['promotion']['target_file']='script.js'
        return v
    monkeypatch.setattr(ai,'run_generated_editor_pipeline',wrong)
    assert request(repo,batch(repo,[task('html'),task('css')]))[0]==400
    assert read_website_project_files(repo,SITE)==before
    for invalid in ([task('html'),task('html')],[task('runtime_js')],[task('../beta-site/index.html')],[],[task('html','x'*8001)]):
        assert request(repo,batch(repo,invalid))[0]==400
    def corrupt(**kw):
        v=batch_model(**kw);p=kw['output_dir']/'builder.json';data=json.loads(p.read_bytes());data['page_runtime']={'id':'evil'};p.write_text(json.dumps(data));v['promotion']['after_sha256']=ai.digest(p.read_bytes());return v
    monkeypatch.setattr(ai,'run_generated_editor_pipeline',corrupt)
    assert request(repo,batch(repo,[task('builder')]))[0]==400
    assert read_website_project_files(repo,SITE)==before


def test_cancel_scope_and_late_result_refusal(repo,monkeypatch):
    before=read_website_project_files(repo,SITE);started=Event();resume=Event();results=[];rid='a'*32
    def held(**kw):
        started.set();assert resume.wait(5);kw['cancellation_check']();return stub(**kw)
    monkeypatch.setattr(ai,'run_generated_editor_pipeline',held)
    worker=Thread(target=lambda:results.append(request(repo,payload(repo,request_id=rid))))
    worker.start()
    try:
        assert started.wait(5)
        assert request(repo,{'site_id':'beta-site','cancel_request_id':rid})[1]['cancel_requested'] is False
        assert request(repo,{'site_id':SITE,'cancel_request_id':rid})[1]=={'ok':True,'cancel_requested':True,'provider_interrupted':False}
    finally:
        resume.set();worker.join(10)
    assert not worker.is_alive() and results[0][0]==400 and 'cancelled' in results[0][1]['error']
    assert read_website_project_files(repo,SITE)==before
    assert request(repo,{'site_id':SITE,'cancel_request_id':rid})[1]['cancel_requested'] is False


def test_browser_multi_turn_threads_batch_and_cancel(repo,monkeypatch):
    from playwright.sync_api import sync_playwright,expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    before=read_website_project_files(repo,SITE);calls=[]
    def model(**kw):
        return batch_model(**kw) if kw['user_prompt'].startswith('Explicit batch target: ') else stub(**kw)
    monkeypatch.setattr(ai,'run_generated_editor_pipeline',model)
    def bridge(path,body):
        calls.append((path,body))
        return request(repo,body) if path==URL else call(repo,path,body)
    shim='''<script>const ws08cStorage=new Map();Object.defineProperty(window,'localStorage',{value:{getItem:k=>ws08cStorage.get(k)??null,setItem:(k,v)=>ws08cStorage.set(k,String(v)),removeItem:k=>ws08cStorage.delete(k)}});window.fetch=async(path,opts={})=>{const body=opts.body?JSON.parse(opts.body):null;if(window.ws08cHold&&String(path).endsWith('/ai/propose')&&!body.cancel_request_id)await new Promise(resolve=>window.ws08cRelease=resolve);const [status,value]=await window.ws08cRequest(String(path),body);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page(viewport={'width':1500,'height':1000});page.on('dialog',lambda d:d.accept());page.expose_function('ws08cRequest',bridge)
            page.set_content(render_web_studio_page(ROOT).replace('</head>',shim+'</head>',1),wait_until='load');assert page.evaluate('window.__mcelAppMountReady') is True
            run=lambda n,args={}:page.evaluate('([n,a])=>window.__mcelWorkbench.app.execute("intent:"+n,a)',[n,args])
            unrelated=page.evaluate('''()=>MainComputerChatThreads.create({title:'Foreign',metadata:{origin_app:'chat-console'},makeActive:false}).id''')
            assert run('choose-site',{'key':SITE})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
            page.get_by_role('tab',name='AI authoring',exact=True).click();host=page.locator('[data-mcel-embedded-chat]');expect(host).to_have_attribute('data-web-studio-chat-site',SITE)
            thread=host.get_attribute('data-web-studio-chat-thread')
            def chat(prompt):
                host.locator('textarea').last.fill(prompt);host.get_by_role('button',name='Run',exact=True).last.click()
            chat('First unique conversation request');expect(host.get_by_text('AI proposed',exact=False).first).to_be_visible(timeout=15000)
            chat('Follow up again');expect(host.get_by_text('AI proposed again',exact=False).first).to_be_visible(timeout=15000)
            sent=[b for p,b in calls if p==URL and 'prompt' in b];assert len(sent)==2 and 'First unique conversation request' in sent[1]['prompt'] and 'Current user request:\nFollow up again' in sent[1]['prompt']
            new=host.locator('[data-chat-thread-new]');expect(new).to_be_visible();new.click();expect(host).not_to_have_attribute('data-web-studio-chat-thread',thread)
            second=host.get_attribute('data-web-studio-chat-thread');assert second!=unrelated
            assert host.locator('[data-chat-thread-id="'+unrelated+'"]').count()==0
            assert run('stage-ai')['disposition']=='failed'
            page.evaluate('window.ws08cHold=true');chat('Second thread isolated');page.wait_for_function('typeof window.ws08cRelease==="function"')
            host.locator('[data-chat-thread-id="'+thread+'"]').click();expect(host).to_have_attribute('data-web-studio-chat-thread',second)
            host.get_by_role('button',name='Cancel proposal',exact=True).click();page.evaluate('window.ws08cHold=false;window.ws08cRelease()')
            expect(host.locator('.chat-output-part.error')).to_be_visible(timeout=15000)
            assert any(p==URL and 'cancel_request_id' in b for p,b in calls)
            assert 'First unique conversation request' not in [b['prompt'] for p,b in calls if p==URL and 'prompt' in b][-1]
            assert run('stage-ai')['disposition']=='failed' and read_website_project_files(repo,SITE)==before
            host.locator('[data-chat-thread-id="'+thread+'"]').click();expect(host).to_have_attribute('data-web-studio-chat-thread',thread)
            form=page.locator('form[data-intent="intent:propose-ai-batch"]');form.locator('[name="tasks"]').fill(json.dumps([task('html'),task('css')]))
            page.evaluate('window.ws08cHold=true;window.ws08cRelease=null')
            form.get_by_role('button',name='Generate multi-file proposal').click()
            page.wait_for_function('typeof window.ws08cRelease==="function"')
            page.get_by_role('button',name='Cancel active proposal',exact=True).click()
            page.evaluate('window.ws08cHold=false;window.ws08cRelease()')
            page.wait_for_function('window.__mcelWorkbench.app.receipts().some(r=>r.intentId==="intent:propose-ai-batch"&&r.disposition==="failed") || document.querySelector("#mcel-workbench-status").textContent.includes("superseded")')
            assert run('stage-ai')['disposition']=='failed'
            form.get_by_role('button',name='Generate multi-file proposal').click()
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:ai-report")?.includes("batch css")')
            assert read_website_project_files(repo,SITE)==before
            page.get_by_role('button',name='Stage reviewed AI proposal into source draft').click()
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.status.includes("AI proposal staged")')
            assert read_website_project_files(repo,SITE)==before
            page.locator('form[data-intent="intent:save-file"]').get_by_role('button',name='Save project draft').click()
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.status.startsWith("Saved alpha-site")')
            after=read_website_project_files(repo,SITE);assert 'Batch heading' in after['html'] and 'batch css' in after['css']
            page.evaluate('window.__mcelWorkbench.app.unmount()')
        finally:browser.close()


def test_real_pipeline_cancellation_stops_after_terminal_call(repo,monkeypatch):
    from main_computer import website_builder_generated_editor_pipeline as pipeline
    rid='b'*32;stages=[];before=read_website_project_files(repo,SITE)
    def model(**kw):
        stages.append(kw['stage_name'])
        assert request(repo,{'site_id':SITE,'cancel_request_id':rid})[1]['cancel_requested'] is True
        # Deliberately invalid response: cancellation must be observed before
        # even terminal validation, not disguised as a model validation error.
        return {},{'ok':True},''
    monkeypatch.setattr(pipeline,'call_model_json',model)
    status,v=request(repo,payload(repo,request_id=rid))
    assert status==400 and 'cancelled' in v['error'] and stages==['terminal_decision']
    assert read_website_project_files(repo,SITE)==before
