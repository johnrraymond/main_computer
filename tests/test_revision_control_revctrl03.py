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
    assert len(routes)==16 and len(ir['effects'])==112
    assert len(ir['intents'])==126
    app=next(x for x in read_registry(ROOT)['runtimeApps'] if x['id']=='revision-control')
    assert app['launcher'] and app['mount']=='semantic' and app['route']==routes['overview']
    assert get_icon('application.revision-control')['family']=='application'
    shell=render_applications_shell_candidate(ROOT,canonical_promoted=True)
    from html.parser import HTMLParser
    class Launcher(HTMLParser):
        def __init__(self): super().__init__(); self.ids = set()
        def handle_starttag(self, tag, attrs):
            fields = dict(attrs)
            if tag == 'a' and 'data-shell-launch' in fields:
                self.ids.add(fields['data-shell-launch'])
    launcher = Launcher(); launcher.feed(shell)
    assert 'revision-control' in launcher.ids and 'git-tools' not in launcher.ids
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
    def bridge(method,path,body):
        url=urlsplit(path)
        assert url.path.startswith(API+'/'),path
        requests.append((method,url.path,body))
        try:status,value=dispatch(s,method,url.path,url.query,body)
        except RevisionError as exc:status=exc.status;value={'ok':False,'code':exc.code,'message':str(exc)}
        except Exception as exc:errors.append(repr(exc));status=500;value={'ok':False,'code':'FIXTURE_ERROR','message':repr(exc)}
        return {'status':status,'value':value}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def serve(self,method):
            url=urlsplit(self.path)
            if url.path.startswith(API+'/'):
                body=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0')))) if method=='POST' else None
                result=bridge(method,self.path,body);status=result['status'];content=json.dumps(result['value']).encode();ctype='application/json'
            elif method=='GET' and url.path in revision_control_navigation_routes().values():
                view=next(k for k,v in revision_control_navigation_routes().items() if v==url.path)
                if view not in html:html[view]=render_revision_control_page(ROOT,initial_view=view)
                status=200;content=html[view].encode();ctype='text/html; charset=utf-8'
            else:status=404;content=b'not found';ctype='text/plain'
            self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(content)));self.end_headers();self.wfile.write(content)
        def do_GET(self):self.serve('GET')
        def do_POST(self):self.serve('POST')
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:yield f'http://127.0.0.1:{server.server_port}',s,a,b,p,q,requests,errors
    finally:server.shutdown();server.server_close();thread.join()


def execute(page,name,args=None):
    from tools.mcel_test_intent_witness import execute_intent
    result=execute_intent(page,page._revision_intent_witness,name,args);assert result['disposition'] in ('completed','selected','transitioned'),(name,result);return result

def observe(page,state):return page.evaluate('name=>window.__mcelWorkbench.app.readState("state:"+name)',state)

def until(page,expr,arg=None,timeout=60000):page.wait_for_function(expr,arg=arg,timeout=timeout)

def test_browser_preserves_only_selected_work(browser,host):
    url,s,a,b,p,q,requests,errors=host; (a/'both.txt').write_bytes(b'selected\n');(a/'old.txt').write_bytes(b'unrelated\n');git(a,'add','old.txt');head=git(a,'rev-parse','HEAD')
    page=browser.new_page(viewport={'width':1560,'height':1000});page_errors=[];page.on('pageerror',lambda e:page_errors.append(str(e)))
    try:
        # Use a real loopback origin; do not emulate history on about:blank.
        page.add_init_script('window.__fixtureConfirm=false;window.confirm=()=>window.__fixtureConfirm;')
        page.goto(url+'/applications/revision-control/changes',wait_until='load')
        assert page.evaluate('window.__mcelAppMountReady'),page.locator('#mcel-workbench-status').inner_text()
        from tools.mcel_test_intent_witness import install_intent_witness
        page._revision_intent_witness=install_intent_witness(page,"revision-control","REVCTRL03 selected work")
        links=page.locator('[data-intent="intent:switch-view"][href]')
        assert links.count()==16, {'expected':16,'observed':links.count(),'status':page.locator('#mcel-workbench-status').inner_text()}
        assert {links.nth(i).get_attribute('href') for i in range(16)}==set(revision_control_navigation_routes().values())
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
        until(page,'()=>window.__mcelWorkbench.app.readState("state:operation-progress")?.phase==="succeeded"')
        op_id=observe(page,'operation-progress')['operation'];r=wait(s,op_id,timeout=90);assert r['state']=='succeeded',r
        assert git(a,'show','HEAD:both.txt')==b'selected\n' and git(a,'show','HEAD:old.txt')==b'original\n' and git(a,'show',':old.txt')==b'unrelated\n'
        execute(page,'switch-view',{'choice':'operations'});until(page,'()=>window.__mcelWorkbench.app.readState("state:operations")?.length===1')
        assert page.url==url+'/applications/revision-control/operations?project='+p
        assert observe(page,'operations')[0]['status']=='succeeded';assert page.locator('[href="/applications/revision-control/operations?project='+p+'"][aria-pressed="true"]').count()==1
        page.go_back();until(page,'()=>window.__mcelWorkbench.app.readState("state:view")=="changes"')
        page.go_forward();until(page,'()=>window.__mcelWorkbench.app.readState("state:view")=="operations"')
        execute(page,'choose-project',{'key':q});until(page,'()=>window.__mcelWorkbench.app.readState("state:operations")?.length===0');assert observe(page,'project')==q
        assert not errors and not page_errors,(errors,page_errors)
    finally:page.close()


def test_browser_binaries_receiver_policy(browser,host):
    url,s,a,b,p,q,requests,errors=host
    page=browser.new_page(viewport={'width':1560,'height':1000})
    try:
        page.add_init_script('window.confirm=()=>true;')
        page.goto(url+'/applications/revision-control/binaries',wait_until='load')
        assert page.evaluate('window.__mcelAppMountReady'),page.locator('#mcel-workbench-status').inner_text()
        until(page,'()=>window.__mcelWorkbench.app.readState("state:binary-state")?.autoUpdate===true')
        check=page.locator('input[name="autoUpdate"]');assert check.count()==1;assert check.is_checked()
        publish=page.locator('[data-intent="intent:binary-publish"]');assert publish.count()==1;assert publish.is_disabled()
        select=page.locator('form[data-intent="intent:binary-select"] button[type=submit]');assert select.count()==1;assert select.is_disabled()
        check.uncheck();page.get_by_role('button',name='Apply Auto Update').click()
        until(page,'()=>window.__mcelWorkbench.app.readState("state:binary-state")?.autoUpdate===false')
        assert not check.is_checked();assert publish.is_disabled();assert not select.is_disabled()
        page.reload(wait_until='load');until(page,'()=>window.__mcelWorkbench.app.readState("state:binary-state")?.autoUpdate===false')
        assert not check.is_checked();assert not errors,errors
    finally:page.close()
