"""D2 implementation smoke: actual semantic browser forms and route bridge.
Only external Coolify reads/placement validation are doubled; no publication.
"""
import json
from types import SimpleNamespace
import pytest
from main_computer import web_studio_publishing as pub, web_studio_coolify as api, website_project_manifest as w
from main_computer.mcel_web_studio_application import render_web_studio_page
from tools.seh_control import identity
from test_mcel_web_studio_ws02 import BASE, ROOT, call, seed
from test_mcel_web_studio_ws09d3 import CONFIG

DOC={'networks':{'testnet':{'coolify':{'controllers':{'coolify-b':{'url':'https://controller.example','token':'secret-token'},'coolify-off':{'enabled':False}}},'sehs':{'other':{'coolify':{'identities':{'coolify-private':{'controller':{'token':'private-token'}}}}}}},'dev':{'coolify':{'controllers':{'coolify-b':{'token':'secret-dev'}}}}}}

def registry(monkeypatch,doc=DOC):
    monkeypatch.setattr(identity,'read',lambda *a:(None,SimpleNamespace(binding=SimpleNamespace(generation=33)),doc))

def test_public_registry_projection(tmp_path,monkeypatch):
    registry(monkeypatch)
    r=pub.mother_controllers(tmp_path)
    assert r=={'status':'available','generation':33,'controllers':[{'controller_id':'coolify-b','network':'dev'},{'controller_id':'coolify-b','network':'testnet'}]}
    assert 'secret' not in json.dumps(r) and 'private' not in json.dumps(r)
    registry(monkeypatch,{})
    assert pub.mother_controllers(tmp_path)['controllers']==[]
    monkeypatch.setattr(identity,'read',lambda *a:(_ for _ in ()).throw(RuntimeError('private token')))
    seed(tmp_path)
    status,r=call(tmp_path,BASE+'/publishing?site=alpha-site')
    assert status==200 and r['mother_controllers']=={'status':'unavailable','generation':None,'controllers':[]}
    assert 'private token' not in json.dumps(r)


def test_browser_configuration_controls(tmp_path,monkeypatch):
    from playwright.sync_api import sync_playwright,expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    seed(tmp_path);registry(monkeypatch)
    site='alpha-site';beta=w.read_website_project_files(tmp_path,'beta-site');requests=[];validations=[]
    def discover(root,selector):
        return {**selector,'read_only':True,'servers':[{'uuid':'server123','name':'Selected server','is_usable':True},{'uuid':'server456','name':'Unusable','is_usable':False}],'projects':[{'uuid':'project123','name':'Project A'},{'uuid':'project456','name':'Project B'}],'environments_by_project':{'project123':[{'uuid':'environment123','name':'Production'}],'project456':[{'uuid':'environment456','name':'Other'}]}}
    monkeypatch.setattr(api,'discover',discover)
    monkeypatch.setattr(api,'context',lambda root,c:validations.append(c.copy()) or (None,{}))
    def bridge(path,body):
        requests.append((path,body))
        if body:assert body.get('operation') in ('configure-backend','discover-controller','configure-target'),body
        return call(tmp_path,path,body)
    def manifest():return w.load_website_project(tmp_path,site).manifest
    def runtime():return call(tmp_path,BASE+'/runtime?site='+site)[1]['runtime_composition']['runtimes']
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page(viewport={'width':1440,'height':1050});errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept());page.expose_function('wsTestRequest',bridge)
            script='''<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.wsTestRequest(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
            page.set_content(render_web_studio_page(ROOT).replace('</head>',script+'</head>',1),wait_until='load');assert page.evaluate('window.__mcelAppMountReady') is True
            run=lambda n,a={}:page.evaluate('([n,a])=>window.__mcelWorkbench.app.execute("intent:"+n,a)',[n,a])
            assert run('choose-site',{'key':site})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:runtime-report")?.site==="alpha-site"')
            page.get_by_role('tab',name='Backend and content runtime').click()
            form=page.locator('form[data-intent="intent:configure-runtimes"]');submit=form.get_by_role('button',name='Save runtime selection')
            expect(submit).to_be_enabled();fast=form.locator('[name="fastapi"]');fast.check()
            entry=form.get_by_label('FastAPI entry');base=form.get_by_label('FastAPI base path')
            expect(entry).to_have_value('');entry.fill('backend/custom/app.py');base.fill('/api/custom');form.get_by_label('FastAPI capability api',exact=True).check();form.get_by_role('button',name='Add FastAPI route').click()
            form.get_by_label('Route path').fill('/api/custom/health');form.get_by_label('Route name').fill('Health');form.get_by_label('Route source').fill('backend/custom/app.py')
            fast.uncheck();fast.check();expect(entry).to_have_value('backend/custom/app.py');assert not runtime()
            submit.click();expect(form.locator('[data-mcel-form-result]')).to_have_text('Operation completed');page.wait_for_function('window.__mcelWorkbench.app.readState("state:runtime-report")?.fastapi===true')
            assert runtime()==[{'runtime':'fastapi','base_path':'/api/custom','entry':'backend/custom/app.py','capabilities':['api'],'routes':[{'method':'GET','path':'/api/custom/health','name':'Health','source':'backend/custom/app.py'}]}]
            page.get_by_role('tab',name='Deployment and publishing').click()
            discover_form=page.locator('form[data-intent="intent:discover-controller"]');target=page.locator('form[data-intent="intent:configure-target"]')
            controller=discover_form.get_by_label('Mother-registered Coolify controller');testnet=json.dumps(['testnet','coolify-b'],separators=(',',':'));dev=json.dumps(['dev','coolify-b'],separators=(',',':'))
            expect(controller.locator('option')).to_have_count(3);controller.select_option(testnet);discover_form.locator('button[type=submit]').click()
            server=target.get_by_label('Destination server');project=target.get_by_label('Coolify project');env=target.get_by_label('Coolify environment');expect(server.locator('option')).to_have_count(2);server.select_option('server123');project.select_option('project123');env.select_option('environment123');project.select_option('project456');expect(env).to_have_value('');project.select_option('project123');env.select_option('environment123')
            controller.select_option(dev);expect(server).to_have_value('');expect(project).to_have_value('');expect(env).to_have_value('');controller.select_option(testnet);discover_form.locator('button[type=submit]').click();expect(server.locator('option')).to_have_count(2)
            server.select_option('server123');project.select_option('project123');env.select_option('environment123');target.get_by_label('Website domain').fill(CONFIG['domain']);target.get_by_label('CMS target mode').select_option('managed')
            target.locator('button[type=submit]').click();expect(target.locator('[data-mcel-form-result]')).to_have_text('Operation completed');assert manifest()[api.KEY]=={**CONFIG,'cms_mode':'managed'};assert len(validations)==1
            expect(controller).to_have_value(testnet);expect(server).to_have_value('server123');expect(env).to_have_value('environment123')
            assert run('choose-site',{'key':'beta-site'})['disposition']=='selected';page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="beta-site"');assert run('inspect-publishing')['disposition']=='completed';expect(controller).to_have_value('');expect(target.get_by_label('Website domain')).to_have_value('');assert w.read_website_project_files(tmp_path,'beta-site')==beta
            assert sum(1 for _,body in requests if body and body.get('operation')=='configure-target')==1
            assert not errors,errors
            page.evaluate('window.__mcelWorkbench.app.unmount()')
        finally:browser.close()
