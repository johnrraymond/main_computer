"""E1a history correction: actual Chromium traversal, in-memory frame transport.

Only URL encoding and document transport are substituted. The real shell,
activation protocol, File Explorer, OnlyOffice and native history stack run.
The separate HTTP witness remains mandatory for release certification.
"""
from test_mcel_resource_activation_pilot import browser, FILE_STUB, DEST_STUB, STORAGE
from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
from main_computer.mcel_semantic_other_apps_host import render_semantic_page
from main_computer.mcel_onlyoffice_application import render_onlyoffice_page


def history_entries(p, cdp):
    state=cdp.send('Page.getNavigationHistory')
    return state['currentIndex'], [(e['id'],e['url']) for e in state['entries']]


def test_history_traversal_replaces_document_without_new_history_step(browser):
    p=browser.new_page(viewport={'width':1280,'height':800});p.set_default_timeout(15000)
    try:
        p.route('**/*', lambda route:route.abort())
        html=render_applications_shell_candidate(canonical_promoted=True)
        replacements=[
            ('child.location.pathname===t.plan.route &&\n      child.location.search===(\'?\'+childOnlyKey+\'=1\')', 'child.location.href==="about:srcdoc"'),
            ('candidate.src=plan.route+"?"+childOnlyKey+"=1";frame.after(candidate);', 'candidate.srcdoc=root.__historyFixtures.staged;frame.after(candidate);'),
            ('if (href !== null) next.src = href;', 'if (href !== null) { next.src=href; next.srcdoc=root.__historyFixtures[app.id]; }'),
            ('return target.pathname + target.search;\n    }\n    const target = new URL(location.href);', 'return "#"+target.pathname + target.search;\n    }\n    const target = new URL(location.href);'),
            ('? [...allowed.values()].find(app => app.route === location.pathname ||\n          (app.id !== "desktop" && location.pathname.startsWith(app.route + "/")))?.id', '? [...allowed.values()].find(app => app.route === location.hash.slice(1) ||\n          (app.id !== "desktop" && location.hash.slice(1).startsWith(app.route + "/")))?.id'),
        ]
        for a,b in replacements:
            assert html.count(a)==1, a
            html=html.replace(a,b,1)
        p.set_content(html,wait_until='load')
        # Session storage is inaccessible to about:blank in some Chromium
        # installations; emulate only storage, leaving native history intact.
        p.evaluate(STORAGE.replace('history.pushState=(s,t,url)=>{commits.push(url);};',''))
        source=render_semantic_page('file-manager',promoted=True).replace('</head>',FILE_STUB+'</head>')
        fixture=DEST_STUB.replace('if(!window.released){','if(!window.released&&window.frameElement?.dataset.mcelStagedResource==="true"){')
        office=render_onlyoffice_page().replace('</head>',fixture+'</head>')
        p.evaluate('''([source,office])=>{window.__historyFixtures={'file-explorer':source,onlyoffice:office,staged:office};history.replaceState({},'', '#/applications');window.__shellWitness=document.querySelector('#mcel-applications-shell');__mcelApplicationsShell.select('file-explorer',true);}''',[source,office])
        f=p.locator('#mcel-shell-frame').element_handle().content_frame()
        f.wait_for_function("window.__mcelWorkbench?.appId==='file-explorer'")
        for intent,args,expected in [('load-roots',{},'completed'),('choose-root',{'key':'workspace'},'selected'),('browse',{},'completed'),('choose-entry',{'key':'Book.xlsx'},'selected')]:
            r=f.evaluate('([intent,args])=>__mcelWorkbench.app.execute("intent:"+intent,args)',[intent,args]);assert r['disposition']==expected,r
        f.evaluate('()=>{window.openReceipt=__mcelWorkbench.app.execute("intent:open-with");}')
        p.wait_for_function('typeof releaseDestination==="function"')
        assert p.url.endswith('#/applications/file-explorer')
        p.evaluate('()=>releaseDestination()');p.wait_for_function('__mcelApplicationsShell.getLastResourceActivationReceipt()?.status==="presented"')
        assert p.url.endswith('#/applications/onlyoffice')
        p.frame_locator('#mcel-shell-frame').get_by_role('button',name='Cancel',exact=True).click()
        p.evaluate('window.__previousFrame=document.querySelector("#mcel-shell-frame")')
        cdp=p.context.new_cdp_session(p)
        index,entries=history_entries(p,cdp)
        assert entries[index][1].endswith('#/applications/onlyoffice')
        p.go_back(wait_until='domcontentloaded')
        p.wait_for_url('**#/applications/file-explorer')
        p.frame_locator('#mcel-shell-frame').locator('#mcel-workbench').wait_for()
        p.locator('#mcel-shell-frame').element_handle().content_frame().wait_for_function("window.__mcelWorkbench?.appId==='file-explorer'")
        assert p.evaluate('!__previousFrame.isConnected && document.querySelector("#mcel-shell-frame")!==__previousFrame && document.querySelector("#mcel-applications-shell")===__shellWitness')
        assert history_entries(p,cdp)==(index-1,entries)
        p.evaluate('window.__previousFrame=document.querySelector("#mcel-shell-frame")')
        p.go_forward(wait_until='domcontentloaded')
        p.wait_for_url('**#/applications/onlyoffice')
        p.locator('#mcel-shell-frame').element_handle().content_frame().wait_for_function("window.__mcelWorkbench?.app.readState('state:server-status')?.startsWith('Document Server reachable')")
        assert p.evaluate('!__previousFrame.isConnected && document.querySelector("#mcel-shell-frame")!==__previousFrame && document.querySelectorAll("#mcel-shell-frame").length===1')
        assert history_entries(p,cdp)==(index,entries)
        assert p.frame_locator('#mcel-shell-frame').locator('[data-oo-file-handoff],[data-oo-navigation-handoff]').count()==0
        assert p.evaluate('importCalls.length')==0
    finally:p.close()


def test_shell_switch_never_navigates_existing_frame(browser):
    p=browser.new_page(viewport={'width':1280,'height':800})
    try:
        p.route('**/*',lambda route:route.abort())
        p.set_content(render_applications_shell_candidate(),wait_until='load')
        result=p.evaluate('''()=>{
          history.pushState=()=>{};const shell=__mcelApplicationsShell,launcher=document.querySelector('#mcel-shell-launcher-panel');
          const frame=()=>document.querySelector('#mcel-shell-frame');let previous=frame();const observed=[];
          for(const id of ['file-explorer','onlyoffice','desktop','task-manager']) {
            const oldSrc=previous.getAttribute('src');const accepted=shell.select(id,true);const current=frame();
            observed.push({accepted,newFrame:current!==previous,oldGone:!previous.isConnected,oldSrcPreserved:previous.getAttribute('src')===oldSrc,src:current.getAttribute('src'),one:document.querySelectorAll('#mcel-shell-frame').length===1});previous=current;
          }return {observed,launcherPreserved:launcher===document.querySelector('#mcel-shell-launcher-panel')};
        }''')
        assert result['launcherPreserved']
        for row,src in zip(result['observed'],['/applications/file-explorer?mcel-shell-child=1','/applications/onlyoffice?mcel-shell-child=1',None,'/applications/task-manager?mcel-shell-child=1']):
            assert row==dict(accepted=True,newFrame=True,oldGone=True,oldSrcPreserved=True,src=src,one=True)
    finally:p.close()
