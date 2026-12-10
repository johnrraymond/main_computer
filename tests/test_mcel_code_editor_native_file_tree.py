"""Promoted Code Editor explorer: actual runtime and presentation, mocked IO."""
from playwright.sync_api import sync_playwright
from tools.mcel_phase2b_browser import launch_semantic_browser
from tools.mcel_code_editor_functional_parity_frob import ROOT, candidate_html, calls

TREE='[data-mcel-native-file-tree] [data-mcel-folder-tree]'


def test_promoted_explorer_large_root_is_compact_single_scroll_and_retains_state():
    html=candidate_html(ROOT,promoted=True)
    old="const dirs=prefix===''?['src','docs']:[];"
    assert old in html
    html=html.replace(old,"const dirs=prefix===''?['src','docs',...Array.from({length:168},(_,i)=>'project-directory-with-a-long-name-'+String(i).padStart(3,'0'))]:[];")
    with sync_playwright() as p:
        browser,_=launch_semantic_browser(p)
        try:
            page=browser.new_page(viewport={'width':1272,'height':900})
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.set_content(html)
            tree=page.locator(TREE);tree.locator('[data-record-key="src"]').wait_for()
            assert page.locator('#mcel-workbench-status').inner_text()=='Semantic application ready'
            assert page.evaluate('window.__mcelPresentationReport?.status')=='applied'
            assert len(calls(page,'/editor/files'))==1
            assert tree.locator('[role="treeitem"]').count()==170
            assert not page.locator('[data-mcel-inspect-folder]').count()
            assert not page.locator('form[data-intent="intent:browse-directory"]').is_visible()
            geometry=tree.evaluate('''t=>{
              const outer=t.closest('[data-mcel-document-explorer]');
              const ancestors=[];
              for(let e=t.parentElement;e;e=e.parentElement){ancestors.push(e);if(e===outer)break;}
              const rows=[...t.querySelectorAll('[role=treeitem]')];
              return {height:t.clientHeight,scroll:t.scrollHeight,width:t.clientWidth,scrollWidth:t.scrollWidth,
                rowHeight:Math.max(...rows.map(x=>x.getBoundingClientRect().height)),
                rowWrap:rows.every(x=>getComputedStyle(x).flexWrap==='nowrap'),
                nameEllipsis:rows.every(x=>getComputedStyle(x.querySelector('[data-select-key]')).textOverflow==='ellipsis'),
                onlyTreeScrolls:getComputedStyle(t).overflowY==='auto' && ancestors.every(x=>!['auto','scroll'].includes(getComputedStyle(x).overflowY))};
            }''')
            assert geometry['height']>500 and geometry['scroll']>geometry['height'],geometry
            assert geometry['scrollWidth']<=geometry['width']+1 and geometry['rowHeight']<=30,geometry
            assert geometry['rowWrap'] and geometry['nameEllipsis'] and geometry['onlyTreeScrolls'],geometry
            tree.evaluate('t=>t.scrollTop=900')
            before=tree.evaluate('t=>t.scrollTop')
            assert before>=850
            page.get_by_role('button',name='Refresh project files',exact=True).click()
            page.wait_for_function('window.__mcelWorkbench.app.receipts().filter(r=>r.intentId==="intent:list-files"&&r.disposition==="completed").length===2')
            assert tree.evaluate('t=>t.scrollTop')==before
            src=tree.locator('[data-mcel-tree-toggle="src"]');src.click()
            tree.locator('[data-record-key="src/a.js"]').wait_for()
            src.click();assert tree.locator('[data-record-key="src/a.js"]').count()==0
            src.click();assert tree.locator('[data-record-key="src/a.js"]').count()==1
            tree.locator('[data-select-key="src/a.js"]').click()
            page.locator('[data-fake-monaco-path="src/a.js"]').wait_for()
            assert tree.locator('[role="treeitem"][aria-selected="true"] [data-select-key="src/a.js"]').count()==1
            assert not page.evaluate('window.__editorEffects.length')
            assert not errors,errors
        finally:browser.close()


def test_failed_initial_listing_can_be_retried_without_fallback_or_write():
    html=candidate_html(ROOT,promoted=True)
    old="if(path.endsWith('/editor/files')){"
    assert old in html
    html=html.replace(old,old+"if(!window.__firstTreeFailure){window.__firstTreeFailure=true;return reply({error:'temporary directory failure'},503);}",1)
    with sync_playwright() as p:
        browser,_=launch_semantic_browser(p)
        try:
            page=browser.new_page();page.set_default_timeout(7000)
            page.set_content(html)
            page.wait_for_function("document.querySelector('[data-mcel-file-tree-status]')?.textContent.includes('Directory unavailable')")
            assert page.locator(TREE).count()==0
            assert len(calls(page,'/editor/files'))==1
            page.get_by_role('button',name='Refresh project files',exact=True).click()
            page.locator(TREE+' [data-record-key="src"]').wait_for()
            assert page.locator('[data-mcel-file-tree-status]').inner_text()==''
            assert len(calls(page,'/editor/files'))==2
            assert not page.evaluate('window.__editorEffects.length')
        finally:browser.close()


def test_original_toolbar_icons_refresh_expanded_branches_and_collapse_all():
    html=candidate_html(ROOT,promoted=True)
    old="const dirs=prefix===''?['src','docs']:[];"
    assert old in html
    html=html.replace(old,"const dirs=prefix===''?['src','docs']:prefix==='src'?['src/nested']:[];")
    with sync_playwright() as p:
        browser,_=launch_semantic_browser(p)
        try:
            page=browser.new_page();page.set_default_timeout(7000)
            page.set_content(html)
            tree=page.locator(TREE)
            refresh=page.get_by_role('button',name='Refresh project files',exact=True)
            collapse=page.get_by_role('button',name='Collapse all',exact=True)
            tree.locator('[data-select-key="src"]').wait_for()
            assert refresh.inner_text()=='↻' and collapse.inner_text()=='−'
            tree.locator('[data-mcel-tree-toggle="src"]').click()
            tree.locator('[data-select-key="src/a.js"]').wait_for()
            assert tree.locator('[role="treeitem"]').filter(has=page.locator('[data-select-key="src/a.js"]')).locator('[data-mcel-tree-icon]').inner_text()=='JS'
            assert tree.locator('[role="treeitem"]').filter(has=page.locator('[data-select-key="src/studio.html"]')).locator('[data-mcel-tree-icon]').inner_text()=='<>'
            tree.locator('[data-mcel-tree-toggle="src/nested"]').click()
            page.wait_for_function("document.querySelector('[data-mcel-tree-toggle=\"src/nested\"]').getAttribute('aria-expanded')==='true'")
            page.evaluate("window.__editorFiles['src/new.py']='x=1'")
            before=len(calls(page,'/editor/files'))
            refresh.click()
            tree.locator('[data-select-key="src/new.py"]').wait_for()
            page.wait_for_function("!document.querySelector('[aria-label=\"Refresh project files\"]').disabled")
            assert [x['body']['path'] for x in calls(page,'/editor/files')[before:]]==['','src','src/nested']
            collapse.click()
            assert tree.locator('[data-select-key="src/a.js"]').count()==0
            before=len(calls(page,'/editor/files'))
            refresh.click()
            page.wait_for_function("!document.querySelector('[aria-label=\"Refresh project files\"]').disabled")
            assert [x['body']['path'] for x in calls(page,'/editor/files')[before:]]==['']
            assert tree.locator('[data-select-key="src/a.js"]').count()==0
            assert not page.evaluate('window.__editorEffects.length')
        finally:browser.close()


def test_native_tree_fills_explorer_at_resizable_widths():
    """Only the folder tree may consume horizontal space for its scrollbar."""
    html=candidate_html(ROOT,promoted=True)
    old="const dirs=prefix===''?['src','docs']:[];"
    assert old in html
    html=html.replace(old,"const dirs=prefix===''?['src','docs',...Array.from({length:168},(_,i)=>'project-directory-with-a-long-name-'+String(i).padStart(3,'0'))]:[];")
    with sync_playwright() as p:
        browser,_=launch_semantic_browser(p)
        try:
            page=browser.new_page(viewport={'width':1600,'height':900})
            page.set_content(html)
            tree=page.locator(TREE)
            tree.locator('[data-record-key="src"]').wait_for()
            splitter=page.locator('[data-mcel-document-splitter="explorer"]')
            widths=[]
            for key in (None,'Home','End'):
                if key: splitter.press(key)
                geometry=tree.evaluate('''t=>{
                  const pane=t.closest('[data-mcel-document-explorer]');
                  const nav=t.closest('[data-mcel-native-file-tree]');
                  const header=nav.querySelector('[data-mcel-file-tree-header]');
                  const box=e=>e.getBoundingClientRect();
                  const n=(c,k)=>parseFloat(c[k])||0;
                  const ancestors=[];
                  for(let e=t;e!==pane;e=e.parentElement){
                    const parent=e.parentElement,c=getComputedStyle(parent),r=box(parent),child=box(e);
                    ancestors.push({tag:parent.tagName,gutter:c.scrollbarGutter,overflow:c.overflowY,
                      leftGap:child.left-r.left-n(c,'borderLeftWidth')-n(c,'paddingLeft'),
                      rightGap:r.right-child.right-n(c,'borderRightWidth')-n(c,'paddingRight')});
                  }
                  return {paneWidth:box(pane).width,ancestors,
                    headerLeft:box(header).left-box(t).left,headerRight:box(t).right-box(header).right,
                    scrolls:getComputedStyle(t).overflowY==='auto'&&t.scrollHeight>t.clientHeight,
                    horizontalOverflow:t.scrollWidth-t.clientWidth};
                }''')
                widths.append(geometry['paneWidth'])
                assert geometry['scrolls'] and geometry['horizontalOverflow']<=1,geometry
                assert abs(geometry['headerLeft'])<=1 and abs(geometry['headerRight'])<=1,geometry
                for ancestor in geometry['ancestors']:
                    assert ancestor['gutter']=='auto',geometry
                    assert ancestor['overflow'] not in ('auto','scroll'),geometry
                    assert abs(ancestor['leftGap'])<=1 and abs(ancestor['rightGap'])<=1,geometry
            assert len(set(widths))==3,widths
        finally:browser.close()


def test_native_toolbar_reconciles_availability_after_refresh_in_both_scheduler_modes():
    from tools.mcel_code_editor_signal_acceptance import TRANSPORT_CONTROL
    from tools.mcel_code_editor_functional_parity_frob import FIXTURE_JS
    html=candidate_html(ROOT,promoted=True)
    assert html.count(FIXTURE_JS)==1
    html=html.replace(FIXTURE_JS,FIXTURE_JS+TRANSPORT_CONTROL,1)
    assert html.count("signalSchedulerIntegration:true")==1
    assert html.count("signalSchedulerStartEnabled:true")==1
    with sync_playwright() as p:
        browser,_=launch_semantic_browser(p)
        try:
            for enabled in (False,True):
                page=browser.new_page(viewport={'width':1272,'height':900})
                try:
                    page.set_content(html if enabled else html.replace("signalSchedulerIntegration:true","signalSchedulerIntegration:false",1).replace("signalSchedulerStartEnabled:true","signalSchedulerStartEnabled:false",1))
                    page.locator(TREE+' [data-record-key="src"]').wait_for()
                    mode=page.evaluate('window.__mcelWorkbench.app.signalCandidateReport()')
                    assert mode['integrationEnabled']==enabled,mode
                    refresh=page.get_by_role('button',name='Refresh project files',exact=True)
                    collapse=page.get_by_role('button',name='Collapse all',exact=True)
                    page.mouse.move(0,0)
                    def treatments():
                        return [button.evaluate('''e=>{const c=getComputedStyle(e);return {
                          disabled:e.disabled,role:e.getAttribute('data-mcel-color-role'),
                          state:e.getAttribute('data-mcel-color-state'),foreground:c.color,
                          background:c.backgroundColor,border:c.borderTopColor};}''') for button in (refresh,collapse)]
                    before=treatments()
                    assert all(not item['disabled'] and item['role']=='action.generic' and item['state'] for item in before),before
                    for failure in (False,True):
                        page.evaluate("window.__editorHoldNext='/editor/files'")
                        if failure:page.evaluate("window.__editorFailNext='/editor/files'")
                        count=len(calls(page,'/editor/files'))
                        refresh.evaluate('e=>e.click()')
                        page.wait_for_function('()=>window.__editorHeld.length===1')
                        during=treatments()
                        assert all(item['disabled'] for item in during),during
                        assert all(item['state']!=prior['state'] for item,prior in zip(during,before)),(during,before)
                        assert page.evaluate('window.__editorRelease()')==1
                        page.wait_for_function('''()=>!document.querySelector('[aria-label="Refresh project files"]').disabled &&
                          !document.querySelector('[aria-label="Collapse all"]').disabled''')
                        assert treatments()==before,(enabled,failure,before,treatments())
                        if not failure:assert len(calls(page,'/editor/files'))==count+1
                        else:assert page.locator('[data-mcel-file-tree-status]').inner_text()
                finally:page.close()
        finally:browser.close()
