"""Final live terminal acceptance; existing certified regression gates are unchanged.
Runs two real full start.bat invocations and one supervisor-owned CLI crash.
Use only on an idle workspace with no existing terminal sessions or concurrent users.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
import uuid
from pathlib import Path

import psutil
from tools.mcel_terminal_lifecycle_smoke import Lifecycle, alive, identity

CASES = ('ordinary-start-preserves-terminal', 'interactive-inflight-cli-crash',
         'explicit-start-terminal-restart', 'interactive-scrollback-checkpoint',
         'interactive-dimensions-checkpoint')
ROUTE = '/applications/terminal?mcel-shell-child=1'


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def wait_until(fn, timeout, description):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = fn()
        if result:
            return result
        time.sleep(.2)
    raise TimeoutError(description)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--authorize-startup-and-terminal-restart', action='store_true', required=True,
                        help='Authorize two full workspace launches, deliberate CLI crash and destructive Terminal Server restart')
    parser.add_argument('--startup-timeout', type=int, default=900)
    parser.add_argument('--cli-timeout', type=int, default=120)
    args = parser.parse_args()
    if os.name != 'nt': parser.error('Windows is required')
    if not 60 <= args.startup_timeout <= 3600 or not 10 <= args.cli_timeout <= 600:
        parser.error('startup timeout must be 60–3600s; CLI timeout 10–600s')
    from main_computer.terminal_server import rpc, state_path
    from tools.mcel_functional_auth import ORIGIN, new_context
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from playwright.sync_api import sync_playwright
    root = Path.cwd().resolve(); state = state_path(root)
    stamp = str(time.time_ns()); run_dir = root/'runtime/reports/mcel_terminal_final_acceptance'/stamp
    run_dir.mkdir(parents=True, exist_ok=False)
    report = {'schema':'mcel.terminal-final-acceptance.v1','status':'FAIL','cases':{},'evidence':{}}
    cases = report['cases']; evidence = report['evidence']; owned = {}; gate = None
    nonce = uuid.uuid4().hex[:12]
    browser = ctx = page = None
    pw = None

    def call(action, **kw): return rpc(state, {'action':action, **kw})
    def roster(): return {r['id']:r for r in call('list')['sessions']}
    def exclusive():
        current = roster()
        require(set(current)==set(owned), 'destructive lane refused: session inventory not exclusively test-owned')
        require(all(current[sid]['label']==label for sid,label in owned.items()), 'test ownership mismatch')
    def case(name, fn):
        try:
            fn(); cases[name]={'status':'PASS'}
        except Exception as exc:
            cases[name]={'status':'FAIL','reason':str(exc)[:1200]}
        print('TERMINAL_FINAL',name,cases[name]['status'],flush=True)
        return cases[name]['status']=='PASS'
    def blocked(name, reason):
        cases[name]={'status':'BLOCKED','reason':reason}; print('TERMINAL_FINAL',name,'BLOCKED',flush=True)
    def close_browser():
        nonlocal browser,ctx,page
        try:
            if ctx is not None: ctx.close()
        finally:
            try:
                if browser is not None: browser.close()
            finally: browser=ctx=page=None
    def open_browser():
        nonlocal browser,ctx,page
        close_browser(); browser,_=launch_semantic_browser(pw);ctx=new_context(browser,ORIGIN)
        page=ctx.new_page(); r=page.goto(ORIGIN+ROUTE,wait_until='domcontentloaded',timeout=60000)
        require(r is not None and r.status==200,'authenticated terminal page unavailable')
    def connect(sid):
        page.locator('[data-mcel-terminal-select='+json.dumps(sid)+']').click(timeout=60000)
        host='[data-mcel-terminal-session='+json.dumps(sid)+']'
        page.locator(host+' .mcel-terminal-status').get_by_text('Interactive terminal connected',exact=True).wait_for(timeout=60000)
        return host
    def ui_command(sid, command):
        host=connect(sid); field=page.locator(host+' .xterm-helper-textarea');field.focus();field.press_sequentially(command);field.press('Enter');return host
    def rendered(host, marker):
        try:
            page.wait_for_function('''({host,marker})=>{const h=document.querySelector(host);return h && window.McelTerminalSurfaceElement?.getRenderedText(h).includes(marker)}''',arg={'host':host,'marker':marker},timeout=60000)
        except Exception as exc:
            diagnostic={'marker':marker,'error':str(exc)}
            try: diagnostic['rendered_tail']=page.evaluate("h=>window.McelTerminalSurfaceElement?.getRenderedText(document.querySelector(h))?.slice(-4000)",host)
            except Exception as err: diagnostic['rendered_error']=str(err)
            try: diagnostic['status']=page.locator(host+' .mcel-terminal-status').inner_text(timeout=3000)
            except Exception as err: diagnostic['status_error']=str(err)
            for session_id in owned:
                if json.dumps(session_id) in host:
                    try: diagnostic['backend_tail']=output(session_id)[-4000:];diagnostic['shell']=shell_identity(session_id)
                    except Exception as err: diagnostic['backend_error']=str(err)
            evidence.setdefault('render-timeouts',[]).append(diagnostic)
            raise RuntimeError('frontend marker not observed: '+marker) from exc
    def shell_identity(sid):
        r=call('pty-read',session_id=sid,cursor=0); p=psutil.Process(int(r['pid']))
        require(alive(p),'PTY shell is dead');return {**identity(p),'generation':r['generation']}
    def output(sid):
        cursor=0; chunks=[]
        for _ in range(40):
            r=call('pty-read',session_id=sid,cursor=cursor);chunks.append(r['data'])
            if not r['data']:return ''.join(chunks)
            require(r['cursor']>cursor,'PTY cursor failed to advance');cursor=r['cursor']
        raise RuntimeError('PTY replay did not reach end of bounded buffer')
    def marker_expr(marker):
        # Split marker so echo of the input cannot satisfy output checks.
        cut=len(marker)//2;return "('"+marker[:cut]+"'+'"+marker[cut:]+"')"
    def shell_probe(sid, seed=False):
        fresh=uuid.uuid4().hex[:8]; marker='MCF:'+nonce+':'+fresh
        cmd=("$global:MCFinal='"+nonce+"'; " if seed else '')+"Write-Output ('MCF:'+$global:MCFinal+':'+ '"+fresh+"')"
        rendered(ui_command(sid,cmd),marker);return shell_identity(sid)
    def cli_snapshot():
        l=Lifecycle(root,args.cli_timeout,{})
        sup,child,cli=l.owned_viewport()
        return l,sup,child,cli
    def startup(flag, lane):
        # Use the actual user entry point, not direct terminal_server restart or a simulated parser.
        l,old_sup,old_child,old_cli=cli_snapshot(); old_terminal=l.terminal_identity()
        proof=evidence.setdefault(lane,{})
        proof.update(before_cli=identity(old_cli),before_supervisor=identity(old_sup),before_terminal=old_terminal)
        exclusive()
        argv=[os.environ.get('COMSPEC','cmd.exe'),'/d','/c','start.bat']+(['-restart-terminal-server'] if flag else [])
        proof['argv']=argv
        with (run_dir/(lane+'.log')).open('wb') as log:
            result=subprocess.run(argv,cwd=root,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,timeout=args.startup_timeout)
        proof['launcher_exit_code']=result.returncode
        require(result.returncode==0,'start.bat failed; see '+lane+'.log')
        def replacement():
            try:
                new_l,new_sup,new_child,new_cli=cli_snapshot()
                if alive(old_cli) or alive(old_child):return None
                if identity(new_cli)==proof['before_cli']:return None
                return new_l,new_sup,new_cli
            except (OSError,ValueError,KeyError,RuntimeError,psutil.Error):return None
        new_l,new_sup,new_cli=wait_until(replacement,args.cli_timeout,'launcher did not replace verified CLI')
        new_terminal=new_l.terminal_identity()
        proof.update(after_cli=identity(new_cli),after_supervisor=identity(new_sup),after_terminal=new_terminal,old_cli_terminated=True)
        if flag:
            require(new_terminal['generation']!=old_terminal['generation'],'restart flag did not replace Terminal Server generation')
            require((new_terminal['pid'],new_terminal['created'])!=(old_terminal['pid'],old_terminal['created']),'restart flag did not replace Terminal Server process')
            try:
                old=psutil.Process(old_terminal['pid'])
                require(not alive(old) or old.create_time()!=old_terminal['created'],'original Terminal Server still alive')
            except psutil.NoSuchProcess:pass
        else:require(new_terminal==old_terminal,'ordinary start replaced Terminal Server')
        exclusive()
        return proof

    try:
        require((root/'start.bat').is_file(),'run from repository root')
        require(call('health').get('protocol')==2,'Terminal Server protocol 2 required')
        require(not roster(),'refusing full startup/restart while existing terminal sessions are present; close them explicitly first')
        cli_snapshot()
        with sync_playwright() as pw:
            try:
                label='Final terminal acceptance '+nonce
                sid=call('create',mode='interactive',label=label,cwd=str(root))['session']['id'];owned[sid]=label
                open_browser();original=shell_probe(sid,True);evidence['seed']=original
                def ordinary():
                    close_browser();startup(False,'ordinary-start-preserves-terminal');open_browser()
                    require(shell_probe(sid)==original,'interactive shell replaced during ordinary start')
                case(CASES[0],ordinary)
                def inflight():
                    nonlocal gate
                    proof=evidence.setdefault('interactive-inflight-cli-crash',{})
                    proof['stage']='pre-crash-shell-probe'
                    open_browser();require(shell_probe(sid)==original,'original shell unavailable before crash')
                    gate=run_dir/'release-interactive-command';require(not gate.exists(),'release gate already exists')
                    start='MCBEGIN:'+nonce; end='MCEND:'+nonce
                    quoted=str(gate).replace("'","''")
                    # Submit the long compound command atomically through the authenticated
                    # local service IPC rather than hundreds of asynchronous key events.
                    cmd="Write-Output "+marker_expr(start)+"; $mcDeadline=(Get-Date).AddSeconds("+str(args.cli_timeout+240)+"); while (!(Test-Path -LiteralPath '"+quoted+"') -and (Get-Date) -lt $mcDeadline) { Start-Sleep -Milliseconds 200 }; if (Test-Path -LiteralPath '"+quoted+"') { Write-Output "+marker_expr(end)+" }"
                    try:
                        proof['stage']='submit-gated-command';host=connect(sid)
                        # Atomic submission to the same real shell, with browser rendering
                        # verified independently. Keyboard entry has its own existing gate.
                        call('pty-input',session_id=sid,cursor=0,data=cmd+'\r')
                        proof['stage']='backend-start-marker'
                        wait_until(lambda:start in output(sid),60,'backend did not emit in-flight start marker')
                        proof['stage']='frontend-start-marker';rendered(host,start)
                        require(end not in output(sid),'command finished before crash');proof['started_before_crash']=True
                        proof['stage']='verified-cli-crash';close_browser();l=Lifecycle(root,args.cli_timeout,evidence.setdefault('inflight-process-transitions',{}));l.begin();exclusive()
                        l.transition('Terminate only the CLI process abruptly')
                        require(shell_identity(sid)==original,'interactive process replaced during crash')
                        require(not gate.exists() and end not in output(sid),'command finished before release')
                        proof['release_after_verified_crash']=True;gate.touch(exist_ok=False)
                        proof['stage']='backend-end-marker';wait_until(lambda:end in output(sid),60,'in-flight interactive output lost after CLI crash')
                        proof['stage']='frontend-end-marker';open_browser();rendered(connect(sid),end)
                        proof['stage']='post-crash-shell-probe';require(shell_probe(sid)==original,'volatile state lost after in-flight crash')
                        proof.update(identity=original,output_recovered=True,stage='complete')
                    except Exception:
                        try: proof['backend_tail']=output(sid)[-4000:]
                        except Exception as err: proof['backend_error']=str(err)
                        raise
                    finally:
                        if not gate.exists():gate.touch()
                case(CASES[1],inflight)
                checkpoint_ready=False; restart_ok=False
                marker='MCCHECK:'+uuid.uuid4().hex[:12]; dims=(97,31)
                try:
                    # Isolate checkpoint preparation from the preceding in-flight lane.
                    close_browser();exclusive()
                    call('delete',session_id=sid);require(sid not in roster(),'old test session not deleted');del owned[sid]
                    label='Final checkpoint acceptance '+nonce
                    sid=call('create',mode='interactive',label=label,cwd=str(root))['session']['id'];owned[sid]=label
                    open_browser();host=connect(sid)
                    call('pty-input',session_id=sid,cursor=0,data='Write-Output '+marker_expr(marker)+'\r')
                    wait_until(lambda:marker in output(sid),60,'checkpoint marker missing in backend');rendered(host,marker)
                    close_browser();exclusive()
                    r=call('pty-resize',session_id=sid,cursor=0,cols=dims[0],rows=dims[1]);require((r['cols'],r['rows'])==dims,'pre-restart resize refused')
                    before=shell_identity(sid);checkpoint_ready=True
                    evidence['checkpoint-before']={'shell':before,'marker':marker,'cols':dims[0],'rows':dims[1]}
                except Exception as exc:
                    evidence['checkpoint-preparation-error']=str(exc)[:1200]
                    try: evidence['checkpoint-backend-tail']=output(sid)[-4000:]
                    except Exception as err: evidence['checkpoint-backend-error']=str(err)
                if checkpoint_ready:
                    restart_ok=case(CASES[2],lambda:startup(True,CASES[2]))
                else:blocked(CASES[2],'checkpoint preparation failed')
                if restart_ok:
                    def dimensions():
                        # Verify persisted dimensions before any browser fit() can overwrite them.
                        r=roster()[sid];require((r.get('cols'),r.get('rows'))==dims,'checkpoint dimensions lost in roster')
                        r=call('pty-read',session_id=sid,cursor=0);require((r['cols'],r['rows'])==dims,'restored PTY dimensions differ')
                        after=shell_identity(sid);require((after['pid'],after['created'])!=(before['pid'],before['created']),'checkpoint incorrectly reused original process')
                        fresh='MCSIZE:'+uuid.uuid4().hex[:8]
                        cmd="Write-Output ("+marker_expr(fresh)+"+':'+$Host.UI.RawUI.WindowSize.Width+':'+$Host.UI.RawUI.WindowSize.Height)\r"
                        call('pty-input',session_id=sid,cursor=0,data=cmd)
                        expected=fresh+':'+str(dims[0])+':'+str(dims[1])
                        wait_until(lambda:expected in output(sid),60,'native PowerShell window size not restored')
                        evidence[CASES[4]]={'before':list(dims),'after':list(dims),'shell':after,'native_marker':expected}
                    case(CASES[4],dimensions)
                    def scrollback():
                        require(marker in output(sid),'server lost checkpointed interactive scrollback')
                        open_browser();rendered(connect(sid),marker)
                        fresh='MCNEW:'+uuid.uuid4().hex[:8];rendered(ui_command(sid,'Write-Output '+marker_expr(fresh)),fresh)
                        rendered(connect(sid),marker)
                        evidence[CASES[3]]={'checkpoint_marker':marker,'server_replay':True,'frontend_replay':True,'fresh_output':True}
                    case(CASES[3],scrollback)
                else:
                    for name in CASES[3:]:blocked(name,'verified explicit Terminal Server restart required')
            finally:close_browser()
    except Exception as exc:report['harness_error']=str(exc)[:1200]
    finally:
        if gate is not None:
            try:gate.touch(exist_ok=True)
            except OSError:pass
        def cleanup():
            for sid,label in owned.items():
                r=roster().get(sid)
                if r is None:continue
                require(r['label']==label,'cleanup refused: ownership mismatch')
                call('delete',session_id=sid)
            require(not set(roster())&set(owned),'test sessions remain')
        if owned:case('cleanup',cleanup)
        else:blocked('cleanup','no test session created')
        for name in CASES:cases.setdefault(name,{'status':'NOT_RUN'})
        if 'harness_error' not in report and all(cases[name]['status']=='PASS' for name in (*CASES,'cleanup')):report['status']='PASS_FINAL_ACCEPTANCE'
        report['test_session_ids']=list(owned)
        path=run_dir/'report.json';path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print('TERMINAL_FINAL',report['status'],'report='+str(path),flush=True)
    return 0 if report['status']=='PASS_FINAL_ACCEPTANCE' else 1

if __name__=='__main__':raise SystemExit(main())
