"""UI05: opt-in semantic density, exact evidence and unchanged operations."""
from pathlib import Path
from main_computer.mcel_revision_control_application import compile_revision_control, render_revision_control_page
from main_computer.mcel_knowledge.semantic_template_pipeline import plan_semantic_workspace,verify_semantic_workspace_plan
from test_revision_control_ui01a import FIXTURE
ROOT=Path(__file__).resolve().parents[1]

def test_presentation_does_not_change_authority():
    ir=compile_revision_control(ROOT);plan=plan_semantic_workspace(ir,ROOT);verify_semantic_workspace_plan(ir,plan,ROOT)
    assert len(ir['effects'])==112 and len(ir['intents'])==126 and not ir['layouts']
    assert {z['id'] for z in plan['zones']}=={'navigator','workspace','status'}
    assert {s['id'] for s in ir['states']} >= {'state:review','state:operation-progress','state:result','state:context'}
    assert '...McelRevisionControlPorts.presentationOptions(ir)' in (ROOT/'main_computer/web/applications/scripts/mcel-revision-control-bootstrap.js').read_text(encoding='utf-8')

def test_rendered_density_and_exact_evidence():
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    html=render_revision_control_page(ROOT,initial_view='remote').replace('window.__mcelAppMountReady=McelRevisionControlBootstrap.start();','')
    fixture=FIXTURE.replace("expectedAppId:'revision-control'", "...McelRevisionControlPorts.presentationOptions(ir),expectedAppId:'revision-control'")
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw);page=browser.new_page(viewport={'width':1560,'height':1000});page.set_default_timeout(5000)
        try:
            page.set_content(html,wait_until='load');page.evaluate('window.confirm=()=>true');page.evaluate(fixture)
            def execute(n,args=None):
                r=page.evaluate('([n,a])=>fixture.app.execute("intent:"+n,a)',[n,args or {}]);assert r['disposition'] in ('completed','selected','transitioned'),r
            def read(n):return page.evaluate('n=>fixture.app.readState("state:"+n)',n)
            def node(n):return page.locator(f'[data-mcel-node="surface-node:revision-control.{n}"]')
            def labels(n):return node(n).locator('output > dl > dt').all_text_contents()
            execute('load-projects');execute('choose-project',{'key':'1'*32});execute('read-context');execute('observe-review');execute('refresh-operation-result');execute('switch-view',{'choice':'remote'});page.get_by_text('Publish',exact=True).first.click()
            assert node('remote-publish-unlock').is_visible() and not node('publish-all').is_visible()
            row=node('repository-list').locator('[data-record-key]').first
            assert row.locator('[data-record-field="title"]').evaluate("e=>getComputedStyle(e,'::before').display")=='none'
            assert row.locator('[data-record-field="title"]').get_attribute('data-field-label')=='Title'
            assert not node('repository-context').locator('h3').count()
            assert read('context')['revision']=='4'*40
            assert '4'*12+'…' in node('repository-context').locator('output > dl').inner_text()
            exact=node('repository-context').locator('[data-mcel-measurement-detail="exact-fields"]');exact.locator('summary').click();assert '4'*40 in exact.inner_text()
            page.evaluate('fixture.unlock()');execute('read-context');assert not node('remote-publish-unlock').is_visible()
            group=node('publish-all').locator('..');assert group.get_attribute('data-mcel-action-flow') is not None
            assert group.locator('[data-mcel-node]:not([hidden])').count()==3
            assert group.evaluate("e=>getComputedStyle(e).display")=='flex'
            assert node('publish-origin').bounding_box()['y']==node('publish-local-gitea').bounding_box()['y']==node('publish-all').bounding_box()['y']
            node('publish-all').locator('button').click();page.wait_for_function('()=>fixture.app.readState("state:review")?.status==="REVIEWED"')
            assert 'Scope' not in labels('remote-publish-review') and 'Effect' not in labels('remote-publish-review')
            assert 'GitHub' in labels('remote-publish-review') and 'Gitea' in labels('remote-publish-review')
            assert 'Message' not in labels('remote-publish-review')
            exact=node('remote-publish-review').locator('[data-mcel-measurement-detail="exact-fields"]');exact.locator('summary').click();assert '5'*64 in exact.inner_text()
            assert node('remote-publish-approve').locator('..').get_attribute('data-mcel-action-flow') is not None
            node('remote-publish-approve').locator('button').click();page.wait_for_function('()=>fixture.app.readState("state:review")?.status==="SUBMITTED"')
            execute('refresh-operation-result');execute('observe-review');page.evaluate('fixture.finish()');execute('refresh-operation-result');execute('observe-review')
            assert read('operation-progress')['phase']=='succeeded' and read('operation-progress')['operation']=='3'*32
            assert 'Scope' not in labels('remote-publish-run') and 'Phase' not in labels('remote-publish-run')
            assert 'Result' in labels('remote-publish-run') and 'GitHub' in labels('remote-publish-run') and 'Gitea' in labels('remote-publish-run')
            exact=node('remote-publish-run').locator('[data-mcel-measurement-detail="exact-fields"]');exact.locator('summary').click();assert '3'*32 in exact.inner_text() and '4'*40 in exact.inner_text()
            assert page.evaluate('fixture.posts.length')==2
            # Disclosure survives a fresh observation; full typed IDs are unchanged.
            execute('refresh-operation-result');assert exact.evaluate('e=>e.open')
            page.set_viewport_size({'width':390,'height':844});node('publish-all').wait_for(state='visible')
            assert group.evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        finally:browser.close()
