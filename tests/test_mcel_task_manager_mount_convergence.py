"""MCA12F: actual shared-host mount, view continuity and monitoring lifetime.

All network requests are inert. No privileged Task Manager action is invoked.
"""
import pytest
from playwright.sync_api import sync_playwright
from main_computer.mcel_semantic_other_apps_host import render_semantic_page
from tools.mcel_phase2b_browser import launch_semantic_browser


@pytest.fixture(scope='module')
def browser():
    with sync_playwright() as pw:
        browser, _ = launch_semantic_browser(pw)
        try:
            yield browser
        finally:
            browser.close()


def test_monitoring_view_and_presentation_continuity(browser):
    page = browser.new_page(viewport={'width':1280,'height':800})
    try:
        page.evaluate('''()=>{
          const interval=window.setInterval.bind(window), clear=window.clearInterval.bind(window);
          const timeout=window.setTimeout.bind(window);
          window.__monitor={calls:0,clears:0,resolve:null,callback:null,handle:null};
          setInterval=(fn,ms,...args)=>{
            if(ms===5000 && !__monitor.callback){__monitor.callback=fn;return __monitor.handle=999999;}
            return interval(fn,ms,...args);
          };
          clearInterval=id=>{if(id===__monitor.handle){__monitor.clears++;return;}clear(id);};
          setTimeout=(fn,ms,...args)=>ms===75?999998:timeout(fn,ms,...args);
          fetch=async(url)=>{
            if(String(url).includes('/api/applications/task/overview')){
              __monitor.calls++;return new Promise(resolve=>__monitor.resolve=(success=false)=>resolve(success?{ok:true,status:200,json:async()=>({ok:true,processes:[{pid:123,name:'inert-pilot-process',created_at:'2026-12-02T00:00:00Z'}]})}:{ok:false,status:503,json:async()=>({error:{code:'INERT'}})}));
            }
            return {ok:false,status:503,json:async()=>({error:{code:'INERT'}})};
          };
        }''')
        page.set_content(render_semantic_page('task-manager',promoted=True),wait_until='domcontentloaded')
        page.evaluate('''()=>{
          const root=document.querySelector('#mcel-workbench');
          window.__pilot={root,app:__mcelWorkbench.app,nav:root.querySelector('[data-mcel-zone="navigator"]'),button:root.querySelector('[data-mcel-purpose="navigation"] [data-value="operations"]'),status:root.querySelector('[data-mcel-refresh-status]'),owner:McelUnifiedPresentationController.inspect(root),generation:McelSemanticOperationalRuntime.inspectMount(root).generation};
          if(!__pilot.status||!__monitor.callback||!__pilot.owner)throw Error('mount not complete');
          window.__pendingPoll=__monitor.callback();
        }''')
        page.wait_for_function('__monitor.calls===1 && !!__monitor.resolve')
        page.evaluate('''async()=>{__monitor.resolve(true);await __pendingPoll;}''')
        assert page.locator('[data-record-field="name"]').filter(has_text='inert-pilot-process').count()>=1
        assert page.evaluate('__pilot.status.textContent')=='Last refresh: completed'
        page.evaluate('()=>{window.__pendingPoll=__monitor.callback();}')
        page.wait_for_function('__monitor.calls===2')
        # A view transition must preserve the root, navigation nodes and owner.
        page.locator('[data-mcel-purpose="navigation"] [data-value="operations"]').click()
        page.wait_for_function('__mcelWorkbench.app.readState("state:view")==="operations"')
        before=page.evaluate('__pilot.status.textContent')
        page.evaluate('''async()=>{__monitor.resolve();await __pendingPoll;}''')
        assert page.evaluate('__pilot.status.textContent')==before
        assert page.evaluate('''()=>{const p=__pilot;return p.root.isConnected&&p.app===__mcelWorkbench.app&&p.nav===p.root.querySelector('[data-mcel-zone="navigator"]')&&p.button===p.root.querySelector('[data-mcel-purpose="navigation"] [data-value="operations"]')&&p.owner===McelUnifiedPresentationController.inspect(p.root)&&p.generation===McelSemanticOperationalRuntime.inspectMount(p.root).generation;}''')
        # No polling in the operations view, which has no unique read target.
        page.evaluate('async()=>{await __monitor.callback();}')
        assert page.evaluate('__monitor.calls')==2
        page.locator('[data-mcel-purpose="navigation"] [data-value="server-processes"]').click()
        page.evaluate('()=>{window.__pendingPoll=__monitor.callback();}')
        page.wait_for_function('__monitor.calls===3')
        before=page.evaluate('__pilot.status.textContent')
        page.evaluate('''()=>window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true}))''')
        assert page.evaluate('McelSemanticOperationalRuntime.inspectMount(__pilot.root).generation===__pilot.generation')
        page.evaluate('''()=>window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:false}))''')
        assert page.evaluate('''()=>({mount:McelSemanticOperationalRuntime.inspectMount(__pilot.root),presentation:McelUnifiedPresentationController.inspect(__pilot.root),mouse:!!McelMouseBuffer.get(),children:__pilot.root.childNodes.length,clears:__monitor.clears})''')==dict(mount=None,presentation=None,mouse=False,children=0,clears=1)
        page.evaluate('''async()=>{__monitor.resolve();await __pendingPoll;await __monitor.callback();__pilot.app.unmount();}''')
        assert page.evaluate('__pilot.status.textContent')==before
        assert page.evaluate('[__monitor.calls,__monitor.clears]')==[3,1]
    finally:
        page.close()


@pytest.mark.parametrize('name',['file-manager','code-editor'])
def test_shared_host_delegates_nonpersisted_exit(browser,name):
    page=browser.new_page()
    try:
        page.evaluate('''()=>{window.fetch=async()=>({ok:false,status:503,json:async()=>({error:{code:'INERT'}})});}''')
        page.set_content(render_semantic_page(name,promoted=True),wait_until='domcontentloaded')
        assert page.evaluate('''()=>{const root=document.querySelector('#mcel-workbench');const owner=McelSemanticOperationalRuntime.inspectMount(root);if(owner?.status!=='mounted')return false;dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true}));if(McelSemanticOperationalRuntime.inspectMount(root)?.generation!==owner.generation)return false;dispatchEvent(new PageTransitionEvent('pagehide',{persisted:false}));return McelSemanticOperationalRuntime.inspectMount(root)===null&&McelUnifiedPresentationController.inspect(root)===null&&root.childNodes.length===0;}''')
    finally:
        page.close()
