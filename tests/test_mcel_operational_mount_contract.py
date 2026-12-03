"""MCA12C: common operational mount ownership, with inert browser ports."""
from pathlib import Path
import json
import re

import pytest
from playwright.sync_api import sync_playwright
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_semantic_other_apps_host import compile_semantic_app, render_semantic_page
from main_computer.mcel_knowledge.semantic_template_pipeline import plan_semantic_workspace
from main_computer.mcel_semantic_generated_host import compile_generated_candidate
from tools.mcel_phase2b_browser import launch_semantic_browser

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'main_computer/web/applications/scripts'


@pytest.fixture(scope='module')
def browser():
    with sync_playwright() as pw:
        browser, _ = launch_semantic_browser(pw)
        try:
            yield browser
        finally:
            browser.close()


def test_shared_host_always_emits_verified_plan():
    for name in ('task-manager', 'file-manager', 'code-editor'):
        ir = compile_semantic_app(name)
        page = render_semantic_page(name, promoted=True)
        embedded = re.search(r'id="mcel-workbench-plan">(.*?)</script>', page).group(1)
        assert json.loads(embedded) == plan_semantic_workspace(ir)
        assert 'expectedAppId:' + json.dumps(ir['application']['appId']) in page


def test_mount_ownership_and_stale_disposal(browser):
    ir = compile_dsl_application(ROOT / 'tools/fixtures/mcel_phase2_reference_apps/calculator/application.js').normalized_ir
    page = browser.new_page()
    try:
        page.set_content('<div id="a"></div><div id="b"></div>')
        page.add_script_tag(path=str(SCRIPTS / 'mcel-semantic-operational-runtime.js'))
        result = page.evaluate('''ir=>{
          const rt=McelSemanticOperationalRuntime,a=document.querySelector('#a'),b=document.querySelector('#b');
          const rejects=(fn,text)=>{try{fn();return false;}catch(e){return String(e).includes(text);}};
          const wrong=rejects(()=>rt.mount(a,ir,{expectedAppId:'wrong'}),'mount-application-identity');
          const invalid=rejects(()=>rt.mount(a,{}),'ir-schema');
          const clean=rt.inspectMount(a)===null && a.childNodes.length===0;
          const first=rt.mount(a,ir), stamp=rt.inspectMount(a);
          const duplicate=rejects(()=>rt.mount(a,ir),'already-mounted');
          a.removeAttribute('data-mcel-semantic-operational');
          const markerTamper=rejects(()=>rt.mount(a,ir),'already-mounted');
          const secondRoot=rt.mount(b,ir), independent=rt.inspectMount(b).generation!==stamp.generation;
          first.unmount(); const released=rt.inspectMount(a)===null;
          const replacement=rt.mount(a,ir), newStamp=rt.inspectMount(a);
          first.unmount();
          const staleSafe=rt.inspectMount(a).generation===newStamp.generation && a.childNodes.length>0;
          replacement.unmount(); replacement.unmount(); secondRoot.unmount();
          return {wrong,invalid,clean,duplicate,markerTamper,independent,released,staleSafe,
            mode:stamp.composition,status:stamp.status,identity:stamp.appId===ir.application.appId,
            allReleased:rt.inspectMount(a)===null&&rt.inspectMount(b)===null};
        }''', ir)
        assert result == dict(wrong=True, invalid=True, clean=True, duplicate=True,
                              markerTamper=True, independent=True, released=True, staleSafe=True,
                              mode='authored', status='mounted', identity=True, allReleased=True)
    finally:
        page.close()


def test_generated_and_verified_composition_share_mount_boundary(browser):
    generated_ir, composition = compile_generated_candidate()
    task_ir = compile_semantic_app('task-manager')
    plan = plan_semantic_workspace(task_ir)
    page = browser.new_page()
    try:
        page.set_content('<div id="a"></div><div id="b"></div>')
        for name in ('mcel-semantic-layout-inference.js','mcel-semantic-operational-runtime.js'):
            page.add_script_tag(path=str(SCRIPTS / name))
        result = page.evaluate('''({generated_ir,composition,task_ir,plan})=>{
          const rt=McelSemanticOperationalRuntime,a=document.querySelector('#a'),b=document.querySelector('#b');
          let bad=false;try{rt.mount(a,task_ir,{workspacePlan:{...plan,sourceIrHash:'stale'}});}catch(e){bad=String(e).includes('workspace-plan-version-or-source');}
          const clean=rt.inspectMount(a)===null && a.childNodes.length===0;
          const task=rt.mount(a,task_ir,{workspacePlan:plan,presentation:'expert'});
          const gen=rt.mount(b,generated_ir,{composition,presentation:'expert'});
          const modes=[rt.inspectMount(a).composition,rt.inspectMount(b).composition];
          task.unmount();gen.unmount();
          return {bad,clean,modes,released:rt.inspectMount(a)===null&&rt.inspectMount(b)===null};
        }''', dict(generated_ir=generated_ir,composition=composition,task_ir=task_ir,plan=plan))
        assert result == {'bad':True,'clean':True,'modes':['verified-workspace','generated'],'released':True}
    finally:
        page.close()
