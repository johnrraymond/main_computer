"""MCA12H3D2 first production slice: acknowledged view navigation only.

Real shell DOM, synthetic receiver for refusal/reentrancy/failure, plus the
real Task Manager runtime. No resource handoff or security grant is implied.
"""
import json
import re

import pytest

from main_computer.mcel_navigation_contract import (
    NavigationContractError, task_manager_navigation_routes,
    validate_view_navigation_request, view_navigation_protocol,
)
from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
from main_computer.mcel_semantic_other_apps_host import render_semantic_page

ROUTES = {"task-manager": task_manager_navigation_routes()}
PATH = ROUTES["task-manager"]["operations"]
REQ = {"schema": view_navigation_protocol()["requestSchema"], "operation": "navigate-view",
       "appId": "task-manager", "path": PATH}


def test_declared_protocol_and_route_authority():
    assert validate_view_navigation_request(REQ, ROUTES) == REQ
    assert validate_view_navigation_request(REQ, ROUTES) is not REQ
    page = render_applications_shell_candidate()
    catalog = json.loads(re.search(r'id="mcel-applications-shell-registry" type="application/json">(.*?)</script>', page).group(1))
    assert catalog["viewRoutes"] == ROUTES
    assert catalog["viewNavigationProtocol"] == view_navigation_protocol()


@pytest.mark.parametrize("change", [
    {"schema":"mcel.navigation-view-request.v0"}, {"operation":"open-resource"},
    {"appId":"onlyoffice"}, {"path":"/applications/task-manager/unknown"},
    {"path":PATH+"?file_root=x"}, {"path":"//elsewhere.example"},
    {"path":None}, {"handoff":{"token":"not-a-view-request"}}, {"appId":[]},
])
def test_requests_are_narrow_and_fail_closed(change):
    with pytest.raises(NavigationContractError):
        validate_view_navigation_request({**REQ, **change}, ROUTES)


@pytest.fixture
def browser_page():
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    with sync_playwright() as pw:
        browser, _ = launch_semantic_browser(pw)
        try:
            page = browser.new_page(viewport={"width":1280,"height":800})
            page.set_content(render_applications_shell_candidate(), wait_until="load")
            page.evaluate('''() => {
              window.events=[];
              history.pushState=(_,unused,href)=>events.push(['history',href]);
              __mcelApplicationsShell.select('task-manager',true);
              document.querySelector('#mcel-shell-frame').srcdoc='<p>test receiver</p>';
            }''')
            page.frame_locator('#mcel-shell-frame').locator('p').wait_for()
            yield page
        finally:
            browser.close()


def test_shell_commits_after_ack_and_refuses_invalid_stale_or_competing_requests(browser_page):
    result = browser_page.evaluate('''req => {
      const shell=__mcelApplicationsShell, child=document.querySelector('#mcel-shell-frame').contentWindow;
      const invoke=(r=req)=>release.requestNavigation(r);
      const state={};
      events.length=0;
      let mode='accept';
      const release=shell.registerViewNavigation(child,path=>{
        events.push(['receive',path]);
        if(mode==='reject')return false;
        if(mode==='throw')throw Error('failed');
        if(mode==='missing')return undefined;
        if(mode==='reenter')state.nested=invoke();
        if(mode==='release')release();
        return true;
      });
      state.duplicateRegistration=shell.registerViewNavigation(child,()=>true);
      state.invalid=invoke({...req,path:'/applications/task-manager/not-admitted'});
      state.extra=invoke({...req,resource:'forbidden'});
      state.wrongSource=shell.registerViewNavigation(window,()=>true);
      state.beforeValid=events.length;
      state.success=invoke();state.order=events.slice();events.length=0;
      mode='reject';state.refused=invoke();state.refusedEvents=events.slice();events.length=0;
      mode='throw';state.exception=invoke();state.throwEvents=events.slice();events.length=0;
      mode='missing';state.missing=invoke();state.missingEvents=events.slice();events.length=0;
      mode='reenter';state.outer=invoke();state.reenterEvents=events.slice();events.length=0;
      history.pushState=()=>{throw Error('history blocked')};mode='accept';state.historyError=invoke();
      mode='release';state.changed=invoke();state.afterRelease=invoke();
      return state;
    }''', REQ)
    assert result['duplicateRegistration'] is None
    assert result['beforeValid'] == 0
    assert result['wrongSource'] is None
    for name in ('invalid','extra','refused','nested','afterRelease'):
        assert result[name]['status']=='refused', (name,result[name])
    assert result['success']['status']=='completed'
    assert [e[0] for e in result['order']]==['receive','history']
    for name in ('refusedEvents','throwEvents','missingEvents'):
        assert [e[0] for e in result[name]]==['receive']
    for name in ('exception','missing','historyError','changed'):
        assert result[name]['status']=='uncertain', (name,result[name])
    assert result['outer']['status']=='completed'
    assert [e[0] for e in result['reenterEvents']]==['receive','history']
    assert result['success']['schema']==view_navigation_protocol()['receiptSchema']


def test_document_replacement_invalidates_receiver(browser_page):
    browser_page.evaluate('''() => {
      const child=document.querySelector('#mcel-shell-frame').contentWindow;
      window.oldChild=child;
      window.oldRelease=__mcelApplicationsShell.registerViewNavigation(child,()=>true);
      document.querySelector('#mcel-shell-frame').srcdoc='<h1>replacement</h1>';
    }''')
    browser_page.frame_locator('#mcel-shell-frame').locator('h1').wait_for()
    result=browser_page.evaluate('''req=>{
      const shell=__mcelApplicationsShell, child=document.querySelector('#mcel-shell-frame').contentWindow;
      const sameProxy=oldChild===child;
      const before=oldRelease.requestNavigation(req);
      const newRelease=shell.registerViewNavigation(child,()=>true);
      oldRelease();
      return {sameProxy,before,staleAfterRegistration:oldRelease.requestNavigation(req),registered:typeof newRelease==='function',after:newRelease.requestNavigation(req)};
    }''',REQ)
    assert result['sameProxy'] and result['registered']
    assert result['before']['status']=='refused'
    assert result['staleAfterRegistration']['status']=='refused'
    assert result['after']['status']=='completed'


def test_existing_task_manager_confirms_state_before_shell_commit(browser_page):
    browser_page.evaluate('''html=>{document.querySelector('#mcel-shell-frame').srcdoc=html;}''',render_semantic_page('task-manager',promoted=True))
    child=browser_page.locator('#mcel-shell-frame').element_handle().content_frame()
    child.wait_for_function('!!window.__mcelWorkbench')
    result=browser_page.evaluate('''req=>{
      const shell=__mcelApplicationsShell, child=document.querySelector('#mcel-shell-frame').contentWindow;
      const app=child.__mcelWorkbench.app;
      let atCommit=null;
      history.pushState=()=>{atCommit=app.readState('state:view')};
      child.document.querySelector('[data-value="operations"][role="button"]').click();
      const receipt=shell.getLastViewNavigationReceipt();
      return {receipt,atCommit,sameMount:app===child.__mcelWorkbench.app,
        last:shell.getLastViewNavigationReceipt()};
    }''',REQ)
    assert result['receipt']['status']=='completed'
    assert result['atCommit']=='operations' and result['sameMount']
    assert result['receipt']==result['last']
