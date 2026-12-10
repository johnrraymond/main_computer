"""CMS UI completion: real saved project mutations, real browser controls.
No remote deployment or Docker execution in this gate.
"""
from pathlib import Path

import pytest

from main_computer import web_studio_runtime as runtime, website_project_manifest as w
from main_computer.mcel_web_studio_application import render_web_studio_page
from test_mcel_web_studio_ws05 import SITE, repo, ok, mutate, files, project
from test_mcel_web_studio_ws02 import BASE, call

ROOT = Path(__file__).resolve().parents[1]


def test_explicit_storage_binding_preserves_scope_and_refuses_unsafe_names(repo, monkeypatch):
    monkeypatch.setattr(w, '_main_computer_directus_owner_for_port', lambda *a: None)
    monkeypatch.setattr(w, 'configure_website_directus_runtime', lambda *a, **k: pytest.fail('Unreviewed storage reached execution'))
    ok(repo, 'select-blog'); ok(repo, 'prepare-sqlite')
    before=files(repo)
    for db, uploads in [('same','same'),('../foreign','uploads'),('db','/absolute'),('db','bad name'),('db',None)]:
        assert mutate(repo,'bind-directus',mode='use_existing',port='28200',database_volume=db,uploads_volume=uploads)[0]==400
        assert files(repo)==before
    assert mutate(repo,'bind-directus',mode='create_new',port='28200',database_volume='named-db')[0]==400
    result=ok(repo,'bind-directus',mode='use_existing',port='28200',database_volume='existing-data',uploads_volume='existing-uploads')
    c=result['runtime']['connection']; assert c['database_volume']=='existing-data' and c['uploads_volume']=='existing-uploads'
    assert result['runtime']['dedicated_start_scope'] is False and result['receipt']['verified'] is False
    assert mutate(repo,'start-directus')[0]==400
    assert mutate(repo,'bind-directus',mode='create_new',port='28201',database_volume='',uploads_volume='')[0]==400
    assert mutate(repo,'bind-directus',mode='overwrite_existing',port='28200',database_volume='',uploads_volume='')[0]==400


def test_studio_navigation_refuses_inactive_or_unsafe_addresses(repo):
    p=w.load_website_project(repo,SITE)
    w._set_publish_directus_url(p.manifest,'https://cms.example.test')
    assert runtime.studio_address(p,{'selected':False,'enabled':False},{})==''
    assert runtime.studio_address(p,{'selected':True,'enabled':False},{})=='https://cms.example.test/admin/'
    w._set_publish_directus_url(p.manifest,'')
    plan={'selected':True,'enabled':False}
    for url in ['javascript:alert(1)','http://foreign.test','https://user:secret@cms.test','https://cms.test/path','https://cms.test/?token=x','https://cms.test:bad','https://cms.test\\evil']:
        assert runtime.studio_address(p,plan,{'public_url':url})==''
    assert runtime.studio_address(p,plan,{'public_url':'http://127.0.0.1:28200'})=='http://127.0.0.1:28200/admin/'


def test_browser_actual_cms_controls(repo, monkeypatch):
    from playwright.sync_api import sync_playwright, expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    monkeypatch.setattr(w,'_main_computer_directus_owner_for_port',lambda *a:None)
    monkeypatch.setattr(w,'configure_website_directus_runtime',lambda *a,**k:pytest.fail('No live Docker in UI fixture'))
    beta=project(repo,'beta-site'); requests=[]
    def bridge(path,body):
        requests.append((path,body));return call(repo,path,body)
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page(viewport={'width':1440,'height':1050});errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
            page.expose_function('wsTestRequest',bridge)
            script='''<script>window.__studioOpens=[];window.open=(...args)=>window.__studioOpens.push(args);window.fetch=async(path,opts={})=>{const [status,value]=await window.wsTestRequest(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
            page.set_content(render_web_studio_page(ROOT).replace('</head>',script+'</head>',1),wait_until='load')
            assert page.evaluate('window.__mcelAppMountReady') is True
            run=lambda n,a={}:page.evaluate('([n,a])=>window.__mcelWorkbench.app.execute("intent:"+n,a)',[n,a])
            assert run('choose-site',{'key':SITE})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:runtime-report")?.site==="alpha-site"')
            page.get_by_role('tab',name='Backend and content runtime').click()
            workspace=page.locator('[data-mcel-region="interface-region:web-studio.backend"]')
            report=workspace.locator('[data-mcel-structured-record]')
            action=lambda name:workspace.locator('button[data-intent="intent:'+name+'"]')
            binding=workspace.locator('form[data-intent="intent:bind-directus"]')
            submit=binding.locator('button[type="submit"]')
            advanced=workspace.locator('details[data-mcel-region="interface-region:web-studio.backend-advanced"]')
            expect(advanced).not_to_have_attribute('open','')
            advanced.locator('summary').click()
            expect(advanced.locator('form[data-intent="intent:configure-backend"] input[name="config"]')).to_be_visible()
            advanced.locator('summary').click()
            expect(report.get_by_text('Standard',exact=True)).to_be_visible()
            expect(action('select-blog')).to_be_enabled();expect(action('prepare-sqlite')).to_be_disabled();expect(submit).to_be_disabled()
            action('select-blog').click();expect(action('prepare-sqlite')).to_be_enabled(timeout=20000)
            action('prepare-sqlite').click();expect(submit).to_be_enabled(timeout=20000)
            expect(report.get_by_text('Prepared',exact=True)).to_be_visible()
            binding.locator('[name="mode"]').select_option('create_new')
            binding.locator('[name="port"]').fill('28231')
            binding.locator('[name="database_volume"]').fill('alpha-site_directus_database')
            binding.locator('[name="uploads_volume"]').fill('alpha-site_directus_uploads')
            submit.click();expect(action('prepare-blog')).to_be_enabled(timeout=20000)
            expect(submit).to_be_disabled();expect(report.get_by_text('alpha-site_directus_database',exact=True)).to_be_visible()
            action('prepare-blog').click();expect(action('prepare-blog')).to_be_disabled(timeout=20000)
            expect(action('start-directus')).to_be_enabled()
            expect(action('open-directus')).to_be_enabled();action('open-directus').click()
            page.wait_for_function('window.__studioOpens.length===1')
            assert page.evaluate('window.__studioOpens[0]')==['http://127.0.0.1:28231/admin/','_blank','noopener,noreferrer']
            assert project(repo,'beta-site')==beta
            assert [body['operation'] for _,body in requests if body and 'operation' in body]==['select-blog','prepare-sqlite','bind-directus','prepare-blog']
            # Switching sites clears a staged form draft and all observed readiness.
            binding.locator('[name="database_volume"]').fill('must-not-follow-site')
            assert run('choose-site',{'key':'beta-site'})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:runtime-report")?.site==="beta-site"')
            expect(binding.locator('[name="database_volume"]')).to_have_value('')
            expect(binding.locator('[name="port"]')).to_have_value('28200')
            expect(action('open-directus')).to_be_disabled();expect(action('select-blog')).to_be_enabled()
            assert page.evaluate('window.__studioOpens.length')==1
            assert not errors, errors
            page.evaluate('window.__mcelWorkbench.app.unmount()')
        finally:browser.close()
