"""Canonical shell and workbook/chat hosts; mock only external editor/API.
No durable save or live document-server claim."""
from test_mcel_resource_activation_pilot import browser, start, request, DEST_STUB
from main_computer.mcel_onlyoffice_application import render_onlyoffice_page


def mock_office(office):
    anchor="McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{onStatus:"
    assert office.count(anchor)==1
    office=office.replace(anchor,'''McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{mount:(host,data)=>{const f=document.createElement('iframe');f.srcdoc='<p>Fixture editor</p>';host.append(f);return {ready:Promise.resolve(),destroy:()=>f.remove(),workbook:async(op,a)=>{if(op==='getSelection')return {sheet:'Sheet1',range:'A1'};if(op==='getCell'||op==='getRange')return {sheet:a.sheet,range:a.range,cells:[{cell:'A1',value:5,formula:''}]};throw Error('Unexpected fixture operation');}};},onStatus:''')
    anchor="chatHost.addEventListener('focusin',focusChat);"
    assert office.count(anchor)==1
    office=office.replace(anchor,anchor+"(window.witnessChildren??=[]).push(chatLease);")
    return office


def open_host(browser):
    p,f=start(browser)
    office=mock_office(render_onlyoffice_page().replace('</head>',DEST_STUB+'</head>'))
    p.evaluate('html=>window.__pilotDestination=html',office)
    request(f);p.wait_for_function('typeof releaseDestination==="function"');p.evaluate('()=>releaseDestination()')
    p.wait_for_function('__mcelApplicationsShell.getLastResourceActivationReceipt()?.status==="presented"')
    p.frame_locator('#mcel-shell-frame').get_by_role('button',name='Cancel',exact=True).click()
    dest=p.locator('#mcel-shell-frame').element_handle().content_frame()
    dest.wait_for_function('__mcelWorkbench.navigationReport().root?.live===true')
    return p,dest


def open_workbook(f,name):
    r=f.evaluate('name=>__mcelWorkbench.app.execute("intent:select-workbook",{key:name})',name)
    assert r['disposition']=='selected',r
    f.wait_for_function('name=>__mcelWorkbench.app.readState("state:active-workbook")===name',arg=name)


def open_chat(f):
    f.get_by_role('button',name='Advanced',exact=True).click()
    f.wait_for_function('()=>__mcelWorkbench.navigationReport().child?.live===true && document.querySelector(".mcel-oo-programs").dataset.ooBusy==="false" && Object.values(programs).some(p=>p.thread)')


def test_actual_nested_enrollment_rebinding_and_disposal(browser):
    p,f=open_host(browser)
    try:
        open_workbook(f,'Probe.xlsx');open_chat(f)
        first=f.evaluate('()=>__mcelWorkbench.navigationReport()')
        assert first['root']['appId']=='onlyoffice' and first['child']['appId']=='chat-console'
        assert first['root']['instanceId']!=first['child']['instanceId']
        assert p.evaluate('()=>__mcelApplicationsShell.select("calculator",true)') is False
        f.evaluate('''()=>{window.confirm=()=>false;window.oldEditor=document.querySelector("#onlyoffice-editor-host iframe");window.oldSnippet=renderChatConsoleSnippet({id:'out'},{id:'part'},{id:'stale',language:'javascript',content:'return 100;'}).querySelector('button:last-child');}''')
        r=f.evaluate('()=>__mcelWorkbench.app.execute("intent:select-workbook",{key:"Book.xlsx"})')
        assert r['disposition']!='selected',r
        assert f.evaluate('()=>__mcelWorkbench.navigationReport()')==first
        assert f.evaluate('()=>oldEditor.isConnected&&witnessChildren[0].isLive()')
        f.evaluate('()=>window.confirm=()=>true')
        open_workbook(f,'Book.xlsx')
        f.wait_for_function('()=>witnessChildren.length===2&&__mcelWorkbench.navigationReport().child?.live===true&&document.querySelector(".mcel-oo-programs").dataset.ooBusy==="false"')
        second=f.evaluate('()=>__mcelWorkbench.navigationReport()')
        assert second['root']==first['root'] and second['child']['instanceId']!=first['child']['instanceId']
        assert f.evaluate('()=>!oldEditor.isConnected&&!witnessChildren[0].isLive()&&!witnessChildren[0].release()&&witnessChildren[1].isLive()')
        assert f.locator('#onlyoffice-advanced-chat-panel [data-chat-console-embedded-notebook]').count()==1
        assert f.evaluate('()=>MainComputerChatConsole.getActiveEmbeddedContext().target_path')=='Book.xlsx'
        assert f.evaluate('()=>{const before=calls.length;oldSnippet.click();return calls.length===before;}')
        assert f.evaluate('()=>!Object.values(programs["Book.xlsx"].cells).some(c=>c.source==="return 100;")')
        f.evaluate('()=>__mcelWorkbench.app.unmount()')
        assert f.evaluate('()=>!witnessChildren[1].isLive()&&__mcelWorkbench.navigationReport().root===null&&document.querySelector("#onlyoffice-advanced-chat-panel")===null')
        assert p.evaluate('()=>__mcelApplicationsShell.select("calculator",true)') is True
    finally:p.close()


def test_unknown_workbook_save_state_blocks_programmatic_departure(browser):
    p,f=open_host(browser)
    try:
        open_workbook(f,'Probe.xlsx');open_chat(f)
        f.evaluate('()=>window.oldEditor=document.querySelector("#onlyoffice-editor-host iframe")')
        r=f.evaluate('()=>__mcelWorkbench.app.execute("intent:save-now")')
        assert r['disposition']=='completed'
        assert p.evaluate('()=>__mcelApplicationsShell.select("calculator",true)') is False
        assert f.evaluate('()=>oldEditor.isConnected&&__mcelWorkbench.navigationReport().child.live')
        f.evaluate('()=>window.confirm=()=>false')
        p.evaluate('()=>document.getElementById("mcel-shell-launcher-panel").dataset.open="true"')
        p.locator('#mcel-shell-launcher-items a[href="/applications/calculator"]').click(force=True)
        assert p.evaluate('()=>__mcelApplicationsShell.getActive()')=='onlyoffice'
        f.evaluate('()=>window.confirm=()=>true')
        p.locator('#mcel-shell-launcher-items a[href="/applications/calculator"]').click(force=True)
        assert p.evaluate('()=>__mcelApplicationsShell.getActive()')=='calculator'
    finally:p.close()


def test_busy_child_refuses_switch_even_with_consent(browser):
    p,f=open_host(browser)
    try:
        open_workbook(f,'Probe.xlsx');open_chat(f)
        f.evaluate('''()=>{window.confirmCalls=0;window.confirm=()=>{confirmCalls++;return true};
          const cell=addChatConsoleCell('javascript','return 3;');const original=evaluateChatConsoleCodeCell;
          evaluateChatConsoleCodeCell=async c=>{await new Promise(r=>window.resumeEvaluation=r);return original(c);};
          window.evaluation=evaluateChatConsoleCell(cell.id);}''')
        f.wait_for_function('typeof resumeEvaluation==="function"&&chatConsoleNavigationRuns.size===1')
        r=f.evaluate('()=>__mcelWorkbench.app.execute("intent:select-workbook",{key:"Book.xlsx"})')
        assert r['disposition']!='selected'
        p.evaluate('()=>document.getElementById("mcel-shell-launcher-panel").dataset.open="true"')
        p.locator('#mcel-shell-launcher-items a[href="/applications/calculator"]').click(force=True)
        assert p.evaluate('()=>__mcelApplicationsShell.getActive()')=='onlyoffice'
        assert f.evaluate('()=>confirmCalls===0&&__mcelWorkbench.navigationReport().child.live')
        f.evaluate('async()=>{resumeEvaluation();await evaluation;}')
        f.wait_for_function('chatConsoleNavigationRuns.size===0')
        p.locator('#mcel-shell-launcher-items a[href="/applications/calculator"]').click(force=True)
        assert p.evaluate('()=>__mcelApplicationsShell.getActive()')=='calculator'
    finally:p.close()


def test_refused_history_requests_recovery_without_writing_history(browser):
    p,f=open_host(browser)
    try:
        # Install the entry-key adapter before the actual workbook address
        # commit. Reselecting the active app intentionally writes no history.
        p.evaluate('''()=>{let key='before-workbook';const traversals=[];
          const push=history.pushState.bind(history);
          history.pushState=(s,t,url)=>{push(s,t,url);key='retained-entry';};
          Object.defineProperty(window,'navigation',{configurable:true,value:{get currentEntry(){return {key}},traverseTo(k){traversals.push(k);key=k;window.dispatchEvent(new PopStateEvent('popstate'));return {finished:Promise.resolve()};}}});
          window.historyWitness={traversals,attempt(){key='attempted-entry';window.dispatchEvent(new PopStateEvent('popstate'));}};}''')
        open_workbook(f,'Probe.xlsx');open_chat(f)
        assert p.evaluate("commits.at(-1)")=='/applications/onlyoffice?workbook=Probe.xlsx'
        # About:srcdoc transport has no portable entry keys. Exercise the
        # actual refusal handler; real traversal has its own HTTP witness.
        result=p.evaluate('''async()=>{const shell=__mcelApplicationsShell;
          const before=commits.length,frame=document.querySelector('#mcel-shell-frame');
          if(!shell.select('onlyoffice',true)||commits.length!==before||frame!==document.querySelector('#mcel-shell-frame'))throw Error('active launcher must conserve workspace');
          historyWitness.attempt();await Promise.resolve();
          return {traversals:historyWitness.traversals,active:shell.getActive(),historyUnchanged:commits.length===before,key:navigation.currentEntry.key};}''')
        assert result=={'traversals':['retained-entry'],'active':'onlyoffice','historyUnchanged':True,'key':'retained-entry'}
        assert f.evaluate('()=>__mcelWorkbench.navigationReport().child.live')
    finally:p.close()
