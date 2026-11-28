"""Authenticated UI ConPTY and shared Code Editor session smoke; no mock transport."""
from __future__ import annotations
import json, time, uuid
from pathlib import Path


def main():
    from playwright.sync_api import sync_playwright
    from tools.mcel_functional_auth import ORIGIN,new_context
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from main_computer.terminal_server import rpc,state_path
    state=state_path(Path.cwd()); sid=None; cases={}; evidence={}; token=uuid.uuid4().hex
    def call(action,**kw):return rpc(state,{'action':action,**kw})
    def check(name,fn):
        try:fn();cases[name]={'status':'PASS'}
        except Exception as e:cases[name]={'status':'FAIL','reason':str(e)[:500]};raise
        finally:print('TERMINAL_INTERACTIVE',name,cases[name]['status'],flush=True)
    try:
        if call('health').get('protocol')!=2:raise RuntimeError('Restart Terminal Server once to load protocol 2')
        sid=call('create',mode='interactive',label='Interactive smoke '+token,cwd=str(Path.cwd()))['session']['id']
        with sync_playwright() as p:
            browser,_=launch_semantic_browser(p);ctx=new_context(browser,ORIGIN)
            try:
                page=ctx.new_page();page.goto(ORIGIN+'/applications/terminal?mcel-shell-child=1',wait_until='domcontentloaded')
                selector='[data-mcel-terminal-select='+json.dumps(sid)+']';host='[data-mcel-terminal-session='+json.dumps(sid)+']'
                def connect():
                    page.locator(selector).click(timeout=60000)
                    page.locator(host+' .mcel-terminal-status').get_by_text('Interactive terminal connected',exact=True).wait_for(timeout=60000)
                def type_command(command):
                    field=page.locator(host+' .xterm-helper-textarea');field.focus();field.press_sequentially(command);field.press('Enter')
                def output(marker):
                    try:
                        page.wait_for_function('''({host,marker})=>{const h=document.querySelector(host);return h && window.McelTerminalSurfaceElement?.getRenderedText(h).includes(marker)}''',arg={'host':host,'marker':marker},timeout=60000)
                    except Exception:
                        r=call('pty-read',session_id=sid,cursor=0);chunks=[r['data']]
                        while len(r['data']) and len(chunks)<20:
                            r=call('pty-read',session_id=sid,cursor=r['cursor']);chunks.append(r['data'])
                        evidence[marker.split(':')[0]]={'pid':r['pid'],'generation':r['generation'],'backend_tail':''.join(chunks)[-4000:],'rendered_tail':page.evaluate("h=>window.McelTerminalSurfaceElement?.getRenderedText(document.querySelector(h))?.slice(-4000)",host),'status':page.locator(host+' .mcel-terminal-status').inner_text(timeout=3000)}
                        raise
                check('frontend-connect',connect)
                initial=call('pty-read',session_id=sid,cursor=0);identity=initial['pid'];generation=initial['generation']
                def seed():
                    type_command("$global:MCInteractive='"+token+"'; Write-Output ('MCPTY:'+$global:MCInteractive)");output('MCPTY:'+token)
                check('interactive-input-output',seed)
                def refresh():
                    page.reload(wait_until='domcontentloaded');connect()
                    type_command("Write-Output ('MCRECONNECT:'+$global:MCInteractive)");output('MCRECONNECT:'+token)
                    now=call('pty-read',session_id=sid,cursor=0);assert (now['pid'],now['generation'])==(identity,generation)
                check('refresh-live-state',refresh)
                def resize():
                    result=call('pty-resize',session_id=sid,cursor=0,cols=97,rows=31);assert (result['cols'],result['rows'])==(97,31)
                check('native-resize-request',resize)
                def interrupt():
                    type_command('Start-Sleep -Seconds 40');page.wait_for_timeout(800);page.locator(host+' .xterm-helper-textarea').press('Control+c');type_command("Write-Output ('MCINTERRUPT:'+$global:MCInteractive)");output('MCINTERRUPT:'+token)
                check('interrupt',interrupt)
                def editor():
                    page.goto(ORIGIN+'/applications/code-editor?mcel-shell-child=1',wait_until='domcontentloaded');dock=page.locator('[data-mcel-terminal-dock]');dock.locator('summary').click(timeout=60000);connect();type_command("Write-Output ('MCEDITOR:'+$global:MCInteractive)");output('MCEDITOR:'+token)
                    assert call('pty-read',session_id=sid,cursor=0)['pid']==identity
                check('code-editor-shared-session',editor)
            finally:ctx.close();browser.close()
    except Exception as e:cases.setdefault('harness',{'status':'BLOCKED','reason':str(e)[:500]})
    finally:
        if sid:
            try:call('delete',session_id=sid);cases['cleanup']={'status':'PASS'}
            except Exception as e:cases['cleanup']={'status':'FAIL','reason':str(e)}
        status='PASS' if len(cases)==7 and all(r['status']=='PASS' for r in cases.values()) else 'INCOMPLETE_OR_FAIL'
        path=Path('runtime/reports/mcel_terminal_interactive_smoke')/f'{time.time_ns()}.json';path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps({'status':status,'cases':cases,'evidence':evidence},indent=2),encoding='utf-8');print('TERMINAL_INTERACTIVE',status,'report='+str(path))
    return 0 if status=='PASS' else 1

if __name__=='__main__':raise SystemExit(main())
