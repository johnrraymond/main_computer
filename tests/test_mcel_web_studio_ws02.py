"""WS02: real shared project authority, isolated browser transport, no production sites."""
import json
from pathlib import Path
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from main_computer.website_project_manifest import (
    create_website_project, read_website_project_files, save_website_project_files,
    WebsiteRevisionConflict,
)
from main_computer.web_studio_project_routes import handle_web_studio_projects, BASE
from main_computer.mcel_navigation_contract import validate_workspace_query
from main_computer.mcel_web_studio_application import render_web_studio_page

ROOT=Path(__file__).resolve().parents[1]


def call(root, path, body=None):
    out=[]
    handler=SimpleNamespace(path=path, server=SimpleNamespace(debug_root=root,signal=lambda *a,**k:None),
        _read_json=lambda:body, _send_json=lambda data,status=200:out.append((int(status),data)))
    handle_web_studio_projects(handler,'GET' if body is None else 'POST')
    assert len(out)==1
    return out[0]


def seed(root):
    for site in ('alpha-site','beta-site','hub-site'):
        create_website_project(root,site,site)


def test_discovery_is_read_only_and_exact(tmp_path):
    assert call(tmp_path,BASE)==(200,{'ok':True,'sites':[]})
    assert not (tmp_path/'runtime/websites').exists()
    seed(tmp_path)
    status,data=call(tmp_path,BASE)
    assert status==200 and {r['id'] for r in data['sites']}=={'alpha-site','beta-site','hub-site'}
    for value in ('../beta-site','Alpha-site','missing-site','alpha-site&site=beta-site'):
        assert call(tmp_path,BASE+'/open?site='+value)[0]==400
    assert validate_workspace_query('/applications/web-studio','site=alpha-site')
    assert not validate_workspace_query('/applications/web-studio','site=alpha-site&site=beta-site')
    assert not validate_workspace_query('/applications/web-studio','site=../beta-site')


def test_revision_cas_refuses_legacy_change_and_preserves_other_site(tmp_path):
    seed(tmp_path)
    alpha=read_website_project_files(tmp_path,'alpha-site');beta=read_website_project_files(tmp_path,'beta-site')
    save_website_project_files(tmp_path,'alpha-site',css='/* legacy */')
    body={'site_id':'alpha-site','revision':alpha['revision'],'file':'css','body':'/* stale */'}
    assert call(tmp_path,BASE+'/save',body)[0]==409
    assert read_website_project_files(tmp_path,'alpha-site')['css']=='/* legacy */'
    body['revision']=read_website_project_files(tmp_path,'alpha-site')['revision'];body['body']='/* admitted */'
    status,v=call(tmp_path,BASE+'/save',body)
    assert status==200 and v['site']['id']=='alpha-site' and v['css']=='/* admitted */' and v['revision']!=body['revision']
    assert read_website_project_files(tmp_path,'beta-site')==beta
    for bad in ({**body,'file':'runtime_js'},{**body,'revision':''},{**body,'file':'../index.html'}):
        assert call(tmp_path,BASE+'/save',bad)[0]==400


def test_concurrent_writes_have_one_winner(tmp_path):
    seed(tmp_path); revision=read_website_project_files(tmp_path,'alpha-site')['revision']
    def mutate(body):return call(tmp_path,BASE+'/save',{'site_id':'alpha-site','revision':revision,'file':'css','body':body})[0]
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(mutate,['/* first */','/* second */']))==[200,409]


def test_create_archive_and_protection(tmp_path):
    seed(tmp_path)
    status,created=call(tmp_path,BASE+'/create',{'site_id':'created-site','name':'Created'})
    assert status==200 and created['site']['id']=='created-site'
    archive={'site_id':'created-site','revision':created['revision'],'confirm':True}
    assert call(tmp_path,BASE+'/archive',{**archive,'confirm':False})[0]==400
    save_website_project_files(tmp_path,'created-site',css='/* changed */')
    assert call(tmp_path,BASE+'/archive',archive)[0]==409
    archive['revision']=read_website_project_files(tmp_path,'created-site')['revision']
    assert call(tmp_path,BASE+'/archive',archive)[0]==200
    assert call(tmp_path,BASE+'/open?site=created-site')[0]==400
    assert call(tmp_path,BASE+'/archive',{'site_id':'hub-site','revision':read_website_project_files(tmp_path,'hub-site')['revision'],'confirm':True})[0]==400


def test_browser_actual_project_handlers(tmp_path):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    seed(tmp_path)
    page_html=render_web_studio_page(ROOT)
    with sync_playwright() as p:
        browser,_=launch_semantic_browser(p)
        try:
            page=browser.new_page(viewport={'width':1360,'height':900}); errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('dialog',lambda d:d.accept())
            # Transport is intercepted at fetch; Python executes the real handlers
            # against disposable storage. No loopback/network navigation required.
            page.expose_function('wsTestRequest',lambda path,body:call(tmp_path,path,body))
            bridge="""<script>window.fetch=async (path,opts={})=>{
              const [status,value]=await window.wsTestRequest(String(path),opts.body?JSON.parse(opts.body):null);
              return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});
            };</script>"""
            page.set_content(page_html.replace('</head>',bridge+'</head>',1),wait_until='load')
            assert page.evaluate('window.__mcelAppMountReady') is True, page.locator('#mcel-workbench-status').inner_text()
            read=lambda:page.evaluate('window.__mcelWorkbench.app.readState("state:source")')
            from tools.mcel_test_intent_witness import install_intent_witness, execute_intent
            witness=install_intent_witness(page,"web-studio","WS02 isolated browser contract")
            execute=lambda n,a=None:execute_intent(page,witness,n,a)
            assert execute('choose-site',{'key':'alpha-site'})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
            assert read()['site']=='alpha-site'
            assert execute('open-file',{'file':'css'})['disposition']=='completed'
            textarea=page.locator('form[data-intent="intent:save-file"] textarea[name="body"]')
            textarea.fill('/* browser draft */')
            assert execute('choose-site',{'key':'beta-site'})['disposition']!='selected'
            assert execute('save-file',{'body':'/* browser draft */'})['disposition']=='completed'
            assert read_website_project_files(tmp_path,'alpha-site')['css']=='/* browser draft */'
            assert execute('choose-site',{'key':'beta-site'})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="beta-site"')
            assert page.evaluate('McelResourceNavigation.buildWorkspaceAddress("web-studio","/applications/web-studio",{site:"beta-site"})')=='/applications/web-studio?site=beta-site'
            assert execute('open-file',{'file':'css'})['disposition']=='completed'
            textarea.fill('/* unsaved beta */')
            save_website_project_files(tmp_path,'beta-site',css='/* external */')
            assert execute('save-file',{'body':'/* unsaved beta */'})['disposition']=='failed'
            assert textarea.input_value()=='/* unsaved beta */'
            assert execute('discard-draft')['disposition']=='completed'
            assert textarea.input_value()=='/* external */'
            assert execute('choose-site',{'key':'alpha-site'})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
            assert execute('create-site',{'id':'browser-site','name':'Browser test'})['disposition']=='completed'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="browser-site"')
            assert execute('archive-site')['disposition']=='completed'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:site")===""')
            assert call(tmp_path,BASE+'/open?site=browser-site')[0]==400
            page.evaluate('window.__mcelWorkbench.app.unmount()')
            assert page.evaluate('McelSemanticOperationalRuntime.inspectMount(document.getElementById("mcel-workbench"))') is None
            assert not errors,errors
        finally:browser.close()
