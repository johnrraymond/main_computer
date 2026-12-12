"""Terminal composition and isolated browser witnesses; never run a real command."""
from pathlib import Path
import os
import shutil
import pytest

from main_computer.mcel_terminal_application import compile_terminal_application, render_terminal_page, TERMINAL_SCRIPTS
from main_computer.mcel_semantic_other_apps_host import compile_semantic_app, render_semantic_page
from main_computer.mcel_applications_registry import read_registry

ROOT = Path(__file__).resolve().parents[1]
# An instrumented xterm-compatible adapter. The browser supplies genuine key
# events; this fixture does not claim acceptance of the actual CDN library.
STUB = r'''window.terminals=[];window.Terminal=class {
 constructor(){this.output='';terminals.push(this)} loadAddon(){} open(el){this.el=el;this.input=document.createElement('textarea');this.input.setAttribute('aria-label','Terminal input');el.append(this.input);this.input.addEventListener('keydown',e=>{if(this.handler(e)!==false&&e.key.length===1)this.data(e.key)})}
 attachCustomKeyEventHandler(fn){this.handler=fn} onData(fn){this.data=fn;return {dispose:()=>{this.data=()=>{}}}} write(v){this.output+=v} writeln(v){this.write(v+'\n')} focus(){this.input.focus()} clear(){this.output=''} dispose(){this.disposed=true;this.input.remove()}
};window.FitAddon={FitAddon:class{fit(){}}};'''

# Isolated in-memory service with the current Terminal Server lifecycle protocol.
# Only the test page can access it; no real requests are forwarded.
SERVICE = r'''window.runRequests=[];window.finishRun=null;window.roster=[];window.nextSession=0;
window.deferRun=false;
window.fetch=async(url,opts={})=>{
 if(!String(url).includes('/terminal/run'))return new Response('{}',{status:404});
 const req=JSON.parse(opts.body||'{}');const reply=value=>new Response(JSON.stringify(value));
 if(req.action==='list')return reply({ok:true,sessions:roster});
 if(req.action==='create'){const n=++nextSession,session={id:'session-'+n,label:'Terminal '+n,cwd:'.',history:[],busy:false,mode:'command'};roster.push(session);return reply({ok:true,session});}
 if(req.action==='delete'){roster=roster.filter(x=>x.id!==req.session_id);return reply({ok:true});}
 if(req.action)return new Response('{}',{status:400});
 runRequests.push(req);
 const result={ok:true,exit_code:0,stdout:deferRun?'session one output':'ok',cwd:deferRun?'new-directory':'.',duration_ms:3};
 if(deferRun)return await new Promise(resolve=>{finishRun=()=>resolve(reply(result));});
 return reply(result);
};'''

@pytest.fixture
def page():
    pw=pytest.importorskip('playwright.sync_api')
    with pw.sync_playwright() as p:
        executable=next((x for x in (shutil.which('chromium'),shutil.which('msedge'),shutil.which('google-chrome'),os.path.join(os.environ.get('PROGRAMFILES(X86)',''),'Microsoft/Edge/Application/msedge.exe'),p.chromium.executable_path) if x and Path(x).is_file()),None)
        if not executable: pytest.skip('Chromium unavailable')
        browser=p.chromium.launch(executable_path=executable,args=['--no-sandbox'])
        page=browser.new_page();page.set_default_timeout(8000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        yield page
        browser.close()
        assert not errors,errors


def test_paired_application_and_editor_consume_same_element():
    a=compile_terminal_application();b=compile_semantic_app('code-editor')
    for ir in (a,b):
        nodes=[n for s in ir['surfaces'] for n in s['nodes'] if n['nodeKind']=='terminal-surface']
        assert len(nodes)==1 and nodes[0]['elementId']=='element.compute.terminal'
    assert next(n for n in b['surfaces'][0]['nodes'] if n['nodeKind']=='terminal-surface')['collapsed'] is True
    assert next(n for n in read_registry(ROOT)['apps'] if n['id']=='terminal')['mount']=='semantic'


def test_two_instances_stage_only_and_dispose(page):
    page.set_content('<div id="a"></div><div id="b"></div>');page.add_script_tag(content=STUB)
    for path in TERMINAL_SCRIPTS: page.add_script_tag(path=str(ROOT/path))
    page.evaluate('''async()=>{window.calls=[];const mount=(id,port)=>McelElementRegistry.mountElement('element.compute.terminal',document.querySelector(id),{port});window.a=mount('#a',{run:async r=>{calls.push(r);return {exit_code:1,stderr:'failure',cwd:'sub',duration_ms:2}},analyze:async()=>'<script>bad</script> **Fix**'});window.b=mount('#b',{});await Promise.all([a.ready,b.ready]);}''')
    page.evaluate("a.stageCommand('first');b.stageCommand('second');terminals[0].data('\\r');terminals[0].input.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter'}));")
    assert page.evaluate('calls.length')==0
    page.locator('#a textarea').press('Enter')
    page.wait_for_function('a.getState().lastResult?.exitCode===1')
    page.wait_for_function("document.querySelector('#a .mcel-terminal-analysis-output').textContent.includes('Fix')")
    assert page.evaluate('calls')==[{'command':'first','cwd':'.','timeout_s':15}]
    assert page.evaluate('b.getState().inputBuffer')=='second'
    assert page.evaluate('b.getState().cwd')=='.'
    assert page.locator('#a .mcel-terminal-analysis-output script').count()==0
    page.locator('#b textarea').press('Enter')
    assert page.evaluate('calls.length')==1
    page.evaluate('a.destroy()')
    assert page.evaluate('terminals[0].disposed')
    assert page.locator('#a .mcel-terminal-surface-element').count()==0
    assert page.locator('#b .mcel-terminal-surface-element').count()==1


@pytest.mark.parametrize('app', ['terminal','code-editor'])
def test_canonical_rendered_host_with_injected_transport(page,app):
    html=render_terminal_page() if app=='terminal' else render_semantic_page('code-editor',promoted=True)
    fetch=SERVICE
    page.set_content(html.replace('<head>','<head><script>'+STUB+fetch+'</script>',1))
    assert page.locator('#mcel-workbench-status').get_attribute('data-error') is None
    if app=='code-editor':
        assert page.locator('.mcel-terminal-surface-element').count()==0
        page.locator('[data-mcel-terminal-dock] > summary').click()
    page.wait_for_selector('.mcel-terminal-viewport textarea')
    node=page.locator('[data-mcel-terminal-host]').get_attribute('data-mcel-terminal-host')
    page.evaluate('(id)=>__mcelWorkbench.app.getTerminalSurface(id).stageCommand("echo hello")',node)
    assert page.evaluate('runRequests')==[]
    page.locator('.mcel-terminal-viewport textarea').press('Enter')
    page.wait_for_function('(id)=>__mcelWorkbench.app.getTerminalSurface(id).getState().lastResult?.ok',arg=node)
    assert page.evaluate('runRequests')==[{'command':'echo hello','cwd':'.','timeout_s':15,'session_id':'session-1'}]
    if app=='code-editor':
        page.locator('[data-mcel-terminal-dock] > summary').click();page.locator('[data-mcel-terminal-dock] > summary').click()
        assert page.evaluate('terminals.length')==1
    page.evaluate('__mcelWorkbench.app.unmount()')
    assert page.evaluate('terminals[0].disposed')


def test_session_navigation_add_switch_delete_and_busy_isolation(page):
    html=render_terminal_page()
    # Exercise the asynchronous creation boundary while Terminal 1 is ready
    # and busy, rather than relying on an immediately resolved mock response.
    transport=SERVICE.replace(
        "if(req.action==='create'){const n=",
        "if(req.action==='create'){if(nextSession===1)await new Promise(r=>setTimeout(r,600));const n=",
    )+'window.deferRun=true;'
    page.set_content(html.replace('<head>','<head><script>'+STUB+transport+'</script>',1))
    nav=page.locator('[data-mcel-purpose="navigation"] [data-mcel-terminal-navigation]')
    assert nav.count()==1
    node=page.locator('[data-mcel-terminal-host]').get_attribute('data-mcel-terminal-host')
    page.evaluate('(id)=>window.terminalNode=id',node)
    page.wait_for_function('__mcelWorkbench.app.getTerminalSurface(terminalNode)?.getState().ready')
    assert page.evaluate('__mcelWorkbench.app.getTerminalSessions(terminalNode)')==[{'id':'session-1','label':'Terminal 1','selected':True,'busy':False}]
    first=page.locator('[data-mcel-terminal-session="session-1"]')
    page.evaluate('__mcelWorkbench.app.getTerminalSurface(terminalNode).stageCommand("first command",{cwd:"first-directory"})')
    first.locator('textarea').press('Enter')
    page.wait_for_function('runRequests.length===1')
    assert nav.get_by_role('button',name='Delete Terminal 1').is_disabled()
    nav.get_by_role('button',name='New terminal').click()
    second=page.locator('[data-mcel-terminal-session="session-2"]')
    page.wait_for_function('''()=>{
        const app=__mcelWorkbench.app;
        return app.getTerminalSessions(terminalNode).some(s=>s.id==='session-2'&&s.selected)
            && app.getTerminalSurface(terminalNode)?.getState().ready;
    }''')
    assert first.is_hidden() and second.is_visible()
    assert page.evaluate('__mcelWorkbench.app.getTerminalSurface(terminalNode).getState().cwd')=='.'
    page.evaluate('__mcelWorkbench.app.getTerminalSurface(terminalNode).stageCommand("second draft")')
    page.evaluate('finishRun()')
    page.wait_for_function('!__mcelWorkbench.app.getTerminalSessions(terminalNode)[0].busy')
    assert page.evaluate('__mcelWorkbench.app.getTerminalSurface(terminalNode).getState().inputBuffer')=='second draft'
    assert page.evaluate('runRequests')==[{'command':'first command','cwd':'first-directory','timeout_s':15,'session_id':'session-1'}]
    nav.get_by_role('button',name='Terminal 1',exact=True).click()
    assert first.is_visible() and second.is_hidden()
    assert page.evaluate('__mcelWorkbench.app.getTerminalSurface(terminalNode).getState().cwd')=='new-directory'
    assert page.evaluate('__mcelWorkbench.app.getTerminalSurface(terminalNode).getState().history')==['first command']
    assert 'session one output' in page.evaluate('terminals[0].output')
    assert 'session one output' not in page.evaluate('terminals[1].output')
    nav.get_by_role('button',name='Delete Terminal 1').click()
    page.wait_for_function('terminals[0].disposed')
    assert second.is_visible()
    assert page.evaluate('__mcelWorkbench.app.getTerminalSurface(terminalNode).getState().inputBuffer')=='second draft'
    nav.get_by_role('button',name='Delete Terminal 2').click()
    page.locator('[data-mcel-terminal-empty]').wait_for(state='visible')
    assert page.evaluate('__mcelWorkbench.app.getTerminalSurface(terminalNode)') is None
    assert page.evaluate('__mcelWorkbench.app.getTerminalSessions(terminalNode)')==[]
    nav.get_by_role('button',name='New terminal').click()
    page.wait_for_function('''()=>{
        const app=__mcelWorkbench.app;
        return app.getTerminalSessions(terminalNode).some(s=>s.id==='session-3'&&s.selected)
            && app.getTerminalSurface(terminalNode)?.getState().ready;
    }''')
    assert nav.get_by_role('button',name='Terminal 3',exact=True).is_visible()
    assert page.evaluate('__mcelWorkbench.app.getTerminalSurface(terminalNode).getState().history')==[]
    assert page.evaluate('runRequests.length')==1
    page.evaluate('__mcelWorkbench.app.unmount()')
    assert page.evaluate('terminals.every(t=>t.disposed)')


def test_terminal_navigation_contract_rejects_invalid_target(page):
    html=render_terminal_page()
    page.set_content(html.replace('<head>','<head><script>'+STUB+SERVICE+'</script>',1))
    result=page.evaluate('''()=>{const ir=JSON.parse(document.getElementById('mcel-workbench-ir').textContent);const nav=ir.surfaces[0].nodes.find(n=>n.nodeKind==='terminal-navigation');nav.terminal.ref='missing';try{McelSemanticOperationalRuntime.contract(ir);return 'accepted';}catch(error){return String(error);}}''')
    assert 'terminal-navigation-target-invalid' in result


@pytest.mark.parametrize('chrome', ['chrome-tng-side-rails','chrome-vulcan'])
def test_three_session_selection_moves_actual_presentation(page,chrome):
    html=render_terminal_page().replace('"chrome":"chrome-tng-side-rails"',f'"chrome":"{chrome}"')
    page.set_content(html.replace('<head>','<head><script>'+STUB+SERVICE+'</script>',1))
    assert page.evaluate('window.__mcelPresentationReport.steps') == {'theme':'applied','form':'applied','chrome':'applied'}
    page.wait_for_function('document.querySelectorAll("[data-mcel-terminal-select]").length===1')
    for _ in range(2):
        page.locator('[data-mcel-terminal-add]').click()
    def check(active, ids):
        page.mouse.move(0,0)
        page.wait_for_function('''({active,ids,chrome})=>{
          const buttons=[...document.querySelectorAll('[data-mcel-terminal-select]')];
          if(buttons.length!==ids.length)return false;
          if(buttons.some(b=>!b.hasAttribute('data-mcel-color-state')))return false;
          if(chrome==='chrome-tng-side-rails'&&buttons.some(b=>b.getAttribute('data-mcel-chrome-material')!=='raised-control'))return false;
          const selected=buttons.find(b=>b.dataset.mcelTerminalSelect===active);
          if(!selected||selected.getAttribute('aria-pressed')!=='true')return false;
          const paint=b=>{const s=getComputedStyle(b);return JSON.stringify([s.backgroundColor,s.boxShadow,s.borderColor]);};
          return buttons.every(b=>b===selected || (b.getAttribute('aria-pressed')==='false'&&b.getAttribute('data-mcel-color-state')!==selected.getAttribute('data-mcel-color-state')&&paint(b)!==paint(selected)));
        }''',arg={'active':active,'ids':ids,'chrome':chrome})
        assert page.locator('[data-mcel-terminal-session]:visible').get_attribute('data-mcel-terminal-session')==active
        assert page.locator('[data-mcel-terminal-select][aria-pressed=true]').count()==1
    for n in (3,1,2,3,2,1):
        sid=f'session-{n}'
        page.locator(f'[data-mcel-terminal-select="{sid}"]').click()
        check(sid,['session-1','session-2','session-3'])
    page.locator('[data-mcel-terminal-delete="session-1"]').click()
    check('session-2',['session-2','session-3'])
    page.locator('[data-mcel-terminal-add]').click()
    check('session-4',['session-2','session-3','session-4'])
