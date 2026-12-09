"""MCA12D: root-local presentation lifetime browser acceptance."""
from pathlib import Path
import pytest
from playwright.sync_api import sync_playwright
from tools.mcel_phase2b_browser import launch_semantic_browser
from main_computer.mcel_semantic_other_apps_host import render_semantic_page
from main_computer.mcel_chat_console_host import render_chat_console_page
SCRIPTS=Path(__file__).resolve().parents[1]/'main_computer/web/applications/scripts'

@pytest.fixture(scope='module')
def browser():
    with sync_playwright() as pw:
        b,_=launch_semantic_browser(pw)
        try:yield b
        finally:b.close()

def test_form_scope_and_listener_release(browser):
    p=browser.new_page()
    try:
        p.set_content('<main id="a"><section><button>A</button></section></main><main id="b"><section><button>B</button></section></main>')
        for n in ('mcel-semantic-layout-inference.js','mcel-semantic-form-presentation-law.js'):
            p.add_script_tag(path=str(SCRIPTS/n))
        assert p.evaluate('''()=>{
          const law=McelSemanticFormPresentationLaw,a=document.querySelector('#a'),b=document.querySelector('#b');let calls=0;
          const bridge={observeRuntimePresentationTargets:({root})=>{calls++;return {status:'source-bound',targets:[{kind:'region',element:root.firstElementChild},{kind:'control',element:root.querySelector('button')}],diagnostics:[]}}};
          const apply=(root,profile)=>law.apply({root,profile,bridge,ir:{}});
          const first=apply(a,'form-soft'),second=apply(b,'form-angular');
          const radius=root=>getComputedStyle(root.querySelector('button')).borderTopLeftRadius;
          const distinct=radius(a)!==radius(b),bRadius=radius(b);apply(a,'form-pill');const independent=radius(b)===bRadius;
          const before=calls;law.clear(a);a.dispatchEvent(new Event('mcel:view-transition'));
          const released=calls===before&&!a.hasAttribute('data-mcel-form-profile')&&!a.querySelector('[data-mcel-form-presentation-kind]');
          apply(a,'form-soft');const n=calls;a.dispatchEvent(new Event('mcel:view-transition'));const one=calls===n+1;
          law.clear(a);law.clear(b);return {first:first.status,second:second.status,distinct,independent,released,one,styles:document.querySelectorAll('style[id^="mcel-lab-semantic-form-presentation"]').length};
        }''')==dict(first='applied-in-isolated-lab-frame',second='applied-in-isolated-lab-frame',distinct=True,independent=True,released=True,one=True,styles=0)
    finally:p.close()

def test_controller_idempotence_and_release_isolation(browser):
    p=browser.new_page()
    try:
        p.set_content('<main id="a"></main><main id="b"></main>');p.add_script_tag(path=str(SCRIPTS/'mcel-unified-presentation-controller.js'))
        assert p.evaluate('''()=>{
          const ctl=McelUnifiedPresentationController,a=document.querySelector('#a'),b=document.querySelector('#b');const calls=[];
          window.McelSemanticPresentationBridge={observeRuntimePresentationTargets:()=>({targets:[]})};window.McelLabStyleLaw={};
          window.McelSemanticColorPresentation={mount:()=>({status:'applied',report:()=>({status:'applied'}),unmount:()=>calls.push('theme')})};
          window.McelSemanticFormPresentationLaw={apply:()=>{calls.push('form-mount');return {status:'applied-in-isolated-lab-frame'}},clear:()=>calls.push('form-release')};
          window.McelSemanticChromePresentationLaw={apply:()=>({status:'applied'}),clear:()=>{calls.push('chrome-release');throw Error('fixture')}};
          window.McelSemanticIconCore={mount:()=>({status:'applied'}),release:()=>calls.push('icons')};
          const profiles={theme:'theme-machine',form:'form-current',chrome:'chrome-tng-side-rails'};const req=root=>({root,appId:'task-manager',profiles,ir:{}});
          ctl.mountOperationalColor({root:a});ctl.mountOperationalColor({root:b});const first=ctl.applyOperationalPresentation(req(a)),repeat=ctl.applyOperationalPresentation(req(a)),second=ctl.applyOperationalPresentation(req(b));
          const conflict=ctl.applyOperationalPresentation({...req(a),appId:'calculator'}).reason;
          window.__mcelPresentationReport=second;const release=ctl.release(a);return {same:first===repeat,forms:calls.filter(x=>x==='form-mount').length,conflict,release,independent:ctl.operationalReport(b)===second&&window.__mcelPresentationReport===second,gone:ctl.inspect(a)===null&&ctl.operationalReport(a)===null,clean:['form-release','chrome-release','icons','theme'].every(k=>calls.filter(x=>x===k).length===1)};
        }''')==dict(same=True,forms=2,conflict='root-already-owned-by-other-application',release=True,independent=True,gone=True,clean=True)
    finally:p.close()

def test_operational_task_manager_unmount(browser):
    p=browser.new_page()
    try:
        p.set_content(render_semantic_page('task-manager',promoted=True),wait_until='domcontentloaded')
        assert p.evaluate('''()=>{
          const root=document.getElementById('mcel-workbench'),ctl=McelUnifiedPresentationController,app=window.__mcelWorkbench.app;
          const before={applied:ctl.operationalReport(root)?.status,mouse:!!McelMouseBuffer.get(),form:root.hasAttribute('data-mcel-form-profile')};app.unmount();app.unmount();
          return {before,report:ctl.operationalReport(root),owner:ctl.inspect(root),mount:McelSemanticOperationalRuntime.inspectMount(root),mouse:!!McelMouseBuffer.get(),form:root.hasAttribute('data-mcel-form-profile'),chrome:root.hasAttribute('data-mcel-semantic-chrome'),diagnostics:McelMountSelfTests.snapshot(root),remaining:root.childNodes.length};
        }''')==dict(before=dict(applied='applied',mouse=True,form=True),report=None,owner=None,mount=None,mouse=False,form=False,chrome=False,diagnostics=None,remaining=0)
    finally:p.close()

def test_native_chat_root_report_and_exit(browser):
    p=browser.new_page()
    try:
        p.set_content(render_chat_console_page(promoted=True),wait_until='domcontentloaded')
        assert p.evaluate('''()=>{
          const root=document.getElementById('chat-console-app'),ctl=McelUnifiedPresentationController,report=ctl.operationalReport(root);
          window.__mcelPresentationReport={status:'unrelated'};const repeat=McelApplicationPresentationRegistry.connect({appId:'chat-console',rootId:root.id});
          window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true}));const kept=ctl.operationalReport(root)===report;
          window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:false}));return {applied:report?.status,repeat:repeat.status,kept,report:ctl.operationalReport(root),owner:ctl.inspect(root),form:root.hasAttribute('data-mcel-form-profile'),mouse:!!McelMouseBuffer.get(),diagnostics:McelMountSelfTests.snapshot(root)};
        }''')==dict(applied='applied',repeat='applied',kept=True,report=None,owner=None,form=False,mouse=False,diagnostics=None)
    finally:p.close()

def test_form_asset_reload_keeps_existing_law(browser):
    p=browser.new_page()
    try:
        p.set_content('<main id="a"></main>')
        path=str(SCRIPTS/'mcel-semantic-form-presentation-law.js')
        p.add_script_tag(path=path)
        p.evaluate('window.firstFormLaw=McelSemanticFormPresentationLaw')
        p.add_script_tag(path=path)
        assert p.evaluate('firstFormLaw===McelSemanticFormPresentationLaw')
    finally:p.close()
