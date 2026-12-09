"""UI06: source-bound visual certification using isolated transport."""
import json
import os
from pathlib import Path
from main_computer.mcel_revision_control_application import compile_revision_control, render_revision_control_page
from test_revision_control_ui01a import FIXTURE

ROOT = Path(__file__).resolve().parents[1]
WIDTHS = (390, 768, 1560)


def test_workspace_gallery_and_presentation_lifecycle(tmp_path):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    output = Path(os.environ.get('REVCTRL_UI06_GALLERY', str(tmp_path/'gallery')))
    output.mkdir(parents=True, exist_ok=True)
    records, errors, issues = [], [], []
    ir = compile_revision_control(ROOT)
    views = next(s['schema']['enum'] for s in ir['states'] if s['id']=='state:view')
    regions = ir['surfaces'][0]['interfaceIntent']['regions']
    fixture = FIXTURE.replace("expectedAppId:'revision-control'", "...McelRevisionControlPorts.presentationOptions(ir),expectedAppId:'revision-control'")
    html = render_revision_control_page(ROOT,initial_view='overview').replace('window.__mcelAppMountReady=McelRevisionControlBootstrap.start();','')
    with sync_playwright() as pw:
        browser, source = launch_semantic_browser(pw)
        page = browser.new_page(viewport={'width':1560,'height':1000})
        page.set_default_timeout(10000)
        page.on('pageerror', lambda e: errors.append(str(e)))
        def execute(n,args=None):
            r=page.evaluate('([n,a])=>fixture.app.execute("intent:"+n,a)',[n,args or {}]); assert r['disposition'] in ('completed','selected','transitioned'),r
        def read(n): return page.evaluate('n=>fixture.app.readState("state:"+n)',n)
        def node(n): return page.locator(f'[data-mcel-node="surface-node:revision-control.{n}"]')
        def capture(name,width,expected):
            page.set_viewport_size({'width':width,'height':1000 if width>1000 else 844})
            page.evaluate('()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
            for rid in expected:
                if not page.locator(f'[data-mcel-region="{rid}"]').is_visible(): issues.append({'name':name,'width':width,'hidden_region':rid})
            geometry=page.evaluate('''()=>({documentWidth:document.documentElement.scrollWidth,viewport:innerWidth,groups:[...document.querySelectorAll('[data-mcel-action-flow]')].filter(e=>e.getClientRects().length).map(e=>({width:e.clientWidth,scroll:e.scrollWidth}))})''')
            file=f'{name}-{width}.png'
            page.screenshot(path=str(output/file),animations='disabled',timeout=30000)
            records.append({'name':name,'width':width,'image':file,'expected_regions':expected,'geometry':geometry})
            if geometry['documentWidth']>geometry['viewport']+1 or any(g['scroll']>g['width']+1 for g in geometry['groups']): issues.append({'name':name,'width':width,'overflow':geometry})
        try:
            page.set_content(html,wait_until='load');page.evaluate('window.confirm=()=>true');page.evaluate(fixture)
            execute('load-projects');execute('choose-project',{'key':'1'*32});page.evaluate('fixture.unlock()');execute('load-projects');execute('read-context');execute('observe-review');execute('refresh-operation-result')
            for view in views:
                execute('switch-view',{'choice':view});assert read('view')==view
                execute('read-context');execute('observe-review')
                rs=[r for r in regions if r.get('visibleWhen',{}).get('equals')==view];assert rs,view
                if any(r.get('subviewGroup') for r in rs):
                    for r in rs:
                        page.set_viewport_size({'width':1560,'height':1000})
                        page.get_by_role('tab',name=r['staticContent'][0]['text'],exact=True).filter(visible=True).first.click()
                        for w in WIDTHS: capture(r['id'].rsplit('.',1)[-1]+'-idle',w,[r['id']])
                else:
                    for w in WIDTHS: capture(view+'-idle',w,[r['id'] for r in rs])
            execute('switch-view',{'choice':'remote'});page.get_by_text('Publish',exact=True).first.click()
            execute('read-context');execute('observe-review');execute('refresh-operation-result')
            node('publish-all').locator('button').click();page.wait_for_function('()=>fixture.app.readState("state:review")?.status==="REVIEWED"')
            assert node('remote-publish-approve').is_visible()
            page.evaluate('''()=>{window.ui06root=document.getElementById('mcel-workbench');window.ui06ir=JSON.parse(document.getElementById('mcel-workbench-ir').textContent);window.ui06approve=document.querySelector('[data-mcel-node="surface-node:revision-control.remote-publish-approve"] button');}''')
            def lifecycle(stage):
                before=read('review' if stage=='review' else 'operation-progress')
                for theme in ('theme-machine','theme-civic'):
                    result=page.evaluate('''theme=>McelUnifiedPresentationController.setOperationalColorTheme(ui06root,theme,McelLabStyleLaw.themePaletteFor(theme))''',theme)
                    assert result['status']=='applied',result
                    for chrome in ('chrome-tng-side-rails','chrome-vulcan'):
                        result=page.evaluate('''([theme,profile])=>McelSemanticChromePresentationLaw.apply({root:ui06root,ir:ui06ir,bridge:McelSemanticPresentationBridge,styleLaw:McelLabStyleLaw,theme,profile})''',[theme,chrome])
                        assert result['status']=='applied',result
                        assert page.evaluate('''()=>ui06approve===document.querySelector('[data-mcel-node="surface-node:revision-control.remote-publish-approve"] button')''')
                        assert before==read('review' if stage=='review' else 'operation-progress')
                        assert node('remote-publish-approve').is_visible()==(stage=='review')
                        for w in (390,1560): capture(f'publish-{stage}-{theme}-{chrome}',w,['interface-region:revision-control.remote-publish'])
                    result=page.evaluate('()=>McelSemanticChromePresentationLaw.unapply(ui06root)')
                    assert result['status']=='unapplied',result
                    assert page.evaluate('''()=>!ui06root.hasAttribute('data-mcel-semantic-chrome')&&!document.querySelector('[data-mcel-chrome-generated="true"],[data-mcel-chrome-material-owner],[data-mcel-tng-stationary-glass]')''')
            lifecycle('review')
            execute('read-context');execute('observe-review')
            node('remote-publish-approve').locator('button').click();page.wait_for_function('()=>fixture.app.readState("state:review")?.status==="SUBMITTED"')
            execute('refresh-operation-result');execute('observe-review');assert read('operation-progress')['phase']=='queued'
            lifecycle('queued')
            page.evaluate('fixture.finish()');execute('refresh-operation-result');execute('observe-review');assert read('operation-progress')['phase']=='succeeded'
            for w in WIDTHS: capture('publish-succeeded',w,['interface-region:revision-control.remote-publish'])
            assert page.evaluate('fixture.posts.length')==2
            assert not errors,errors
            assert not issues,issues
        finally:
            (output/'manifest.json').write_text(json.dumps({'transport':'isolated fixture','browser':source,'screenshots':records,'page_errors':errors,'issues':issues,'visual_review':'REQUIRED'},indent=2),encoding='utf-8')
            browser.close()
