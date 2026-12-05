"""Native MCEL UI acceptance against real isolated revision-service repositories."""
from __future__ import annotations
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import json
import shutil
import threading
import time
import pytest
from main_computer.mcel_revision_control_application import compile_revision_control,render_revision_control_page
from main_computer.mcel_navigation_contract import revision_control_navigation_routes
from main_computer.mcel_applications_registry import read_registry
from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
from main_computer.mcel_icon import get_icon
from main_computer.viewport_routes_revision_service import dispatch,ROOT as API
from main_computer.revision_service import RevisionError
from test_revision_service_revctrl02b1 import setup,git,commit_fixture,enroll
from test_revision_service_revctrl02b2 import plan,start,wait

ROOT=Path(__file__).resolve().parents[1]

def test_native_package_and_route_contract():
    ir=compile_revision_control(ROOT); routes=revision_control_navigation_routes()
    assert len(routes)==15 and len(ir['effects'])==99
    assert len(ir['intents'])==113
    app=next(x for x in read_registry(ROOT)['runtimeApps'] if x['id']=='revision-control')
    assert app['launcher'] and app['mount']=='semantic' and app['route']==routes['overview']
    assert get_icon('application.revision-control')['family']=='application'
    shell=render_applications_shell_candidate(ROOT,canonical_promoted=True)
    assert 'data-app="revision-control"' in shell and 'data-app="git-tools"' in shell
    assert 'revision-control' in shell and routes['changes'] in shell
    html=render_revision_control_page(ROOT,initial_view='changes')
    assert 'McelSemanticOperationalRuntime.mount' in html and 'McelRevisionControlBootstrap.start' in html
    assert 'mcel-revision-navigation' in html
    with pytest.raises(Exception,match='Invalid revision workspace'):render_revision_control_page(ROOT,initial_view='unregistered')


def test_workspace_and_operation_list_real_isolated_service(setup):
    s,a,b=setup;commit_fixture(a);commit_fixture(b);pid=enroll(s,a)['id'];other=enroll(s,b,'Other')['id']
    x=dispatch(s,'GET',f'{API}/repositories/{pid}/workspace','')[1]
    assert x['project']['id']==pid and x['head']['branch']=='main' and x['production_cutover'] is False
    (a/'both.txt').write_bytes(b'one\n');op,_=start(s,plan(s,pid,['both.txt']));assert wait(s,op)['state']=='succeeded'
    (a/'both.txt').write_bytes(b'two\n');second,_=start(s,plan(s,pid,['both.txt']));assert wait(s,second)['state']=='succeeded'
    x=dispatch(s,'GET',f'{API}/repositories/{pid}/operation-list','limit=1')[1]
    assert x['operations'][0]['id']==second and x['next_before']
    y=dispatch(s,'GET',f'{API}/repositories/{pid}/operation-list',f'before={x["next_before"]}&limit=1')[1]
    assert y['operations'][0]['id']==op and y['next_before'] is None
    assert dispatch(s,'GET',f'{API}/repositories/{other}/operation-list','')[1]['operations']==[]

@pytest.fixture
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        from tools.mcel_phase2b_browser import launch_semantic_browser
        b,_=launch_semantic_browser(p)
        try:yield b
        finally:b.close()

@pytest.fixture
def host(setup):
    s,a,b=setup;commit_fixture(a);commit_fixture(b);p=enroll(s,a,'Alpha')['id'];q=enroll(s,b,'Beta')['id']
    requests=[]; errors=[]
    html={v:render_revision_control_page(ROOT,initial_view=v) for v in ('overview','changes','operations','groups')}
    shell=render_applications_shell_candidate(ROOT,canonical_promoted=True)
    def bridge(method,path,body):
        url=urlsplit(path)
        assert url.path.startswith(API+'/'),path
        requests.append((method,url.path,body))
        try:status,value=dispatch(s,method,url.path,url.query,body)
        except RevisionError as exc:status=exc.status;value={'ok':False,'code':exc.code,'message':str(exc)}
        except Exception as exc:errors.append(repr(exc));status=500;value={'ok':False,'code':'FIXTURE_ERROR','message':repr(exc)}
        return {'status':status,'value':value}
    yield html,s,a,b,p,q,requests,errors,bridge


def execute(page,name,args=None):
    result=page.evaluate('([name,args])=>window.__mcelWorkbench.app.execute("intent:"+name,args)',[name,args or {}]);assert result['disposition'] in ('completed','selected','transitioned'),(name,result);return result

def observe(page,state):return page.evaluate('name=>window.__mcelWorkbench.app.readState("state:"+name)',state)

def until(page,expr,arg=None,timeout=60000):page.wait_for_function(expr,arg=arg,timeout=timeout)

def test_browser_preserves_only_selected_work(browser,host):
    html,s,a,b,p,q,requests,errors,bridge=host; (a/'both.txt').write_bytes(b'selected\n');(a/'old.txt').write_bytes(b'unrelated\n');git(a,'add','old.txt');head=git(a,'rev-parse','HEAD')
    page=browser.new_page(viewport={'width':1560,'height':1000});page_errors=[];page.on('pageerror',lambda e:page_errors.append(str(e)))
    try:
        page.expose_function('__revisionFixtureRequest',bridge)
        # Browser fixture runs in an inert document: no installed endpoint or ingress
        # is contacted. Capture the proposed address instead of changing about:blank.
        page.evaluate("""()=>{window.fetch=async(path,opts={})=>{const r=await window.__revisionFixtureRequest(path.startsWith('/api/revision/')?opts.method||'GET':'GET',path,opts.body?JSON.parse(opts.body):null);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>r.value}};window.__fixtureNavigation=[];window.__fixtureConfirm=false;window.confirm=()=>window.__fixtureConfirm;history.pushState=(...args)=>window.__fixtureNavigation.push(args[2]);history.replaceState=(...args)=>window.__fixtureNavigation.push(args[2]);}""")
        page.set_content(html['changes'],wait_until='domcontentloaded');assert page.evaluate('window.__mcelAppMountReady'),page.locator('#mcel-workbench-status').inner_text()
        assert observe(page,'view')=='changes';assert all(r[1]==API+'/projects' for r in requests),requests
        execute(page,'choose-project',{'key':p});until(page,'()=>window.__mcelWorkbench.app.readState("state:changes")?.length===2')
        rows=observe(page,'changes');file=next(x['id'] for x in rows if x['title']=='both.txt')
        execute(page,'choose-file',{'key':file});execute(page,'toggle-file');assert len(observe(page,'basket'))==1
        execute(page,'preserve-selected',{'message':'Browser acceptance selected only','source':'worktree'});review=observe(page,'review');assert review['status']=='REVIEWED',review
        assert git(a,'rev-parse','HEAD')==head
        assert not any('/execute' in r[1] for r in requests)
        page.evaluate('window.__fixtureConfirm=true');
        try:execute(page,'approve-plan')
        except Exception as e:raise AssertionError({'error':str(e),'url':page.url,'requests':requests,'backend_errors':errors,'page_errors':page_errors}) from e
        op=json.loads(observe(page,'result'));r=wait(s,op['id'],timeout=90);assert r['state']=='succeeded',r
        assert git(a,'show','HEAD:both.txt')==b'selected\n' and git(a,'show','HEAD:old.txt')==b'original\n' and git(a,'show',':old.txt')==b'unrelated\n'
        execute(page,'switch-view',{'choice':'operations'});until(page,'()=>window.__mcelWorkbench.app.readState("state:operations")?.length===1')
        assert observe(page,'operations')[0]['status']=='succeeded';assert page.locator('[href="/applications/revision-control/operations"][aria-pressed="true"]').count()==1
        execute(page,'choose-project',{'key':q});until(page,'()=>window.__mcelWorkbench.app.readState("state:operations")?.length===0');assert observe(page,'project')==q
        assert not errors and not page_errors,(errors,page_errors)
    finally:page.close()
