"""Real authenticated MCEL terminal continuity gate; no mocked shell or transport.
Restart lanes are operator-driven to avoid killing unrelated services or sessions.
"""
from __future__ import annotations
import argparse
import json
import time
import uuid
from pathlib import Path

ROUTE = '/applications/terminal?mcel-shell-child=1'


def witness(stdout, nonce):
    # Marker is emitted by PowerShell, never inferred from command history.
    prefix = 'MCSTATE:' + nonce + ':'
    lines = [line.strip() for line in stdout.splitlines() if line.strip().startswith(prefix)]
    if len(lines) != 1:
        raise AssertionError('volatile shell state missing or ambiguous')
    pid, started = lines[0][len(prefix):].split(':')
    if int(pid) <= 0 or int(started) <= 0:
        raise AssertionError('invalid process identity')
    return int(pid), int(started)


def is_command_response(response, sid, command):
    """Correlate the response with the exact command, not shared-endpoint polling."""
    request = response.request
    if request.method != 'POST' or response.url.split('?')[0].rstrip('/').split('/')[-4:] != ['api','applications','terminal','run']:
        return False
    try:
        body = request.post_data_json
    except (ValueError, TypeError):
        return False
    return isinstance(body, dict) and body.get('action', 'run') == 'run' and body.get('session_id') == sid and body.get('command') == command


def run(args):
    from tools.mcel_functional_auth import ORIGIN, new_context
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from playwright.sync_api import sync_playwright
    report = {'schema': 'mcel.terminal-persistence-smoke.v1', 'cases': {}, 'status': 'INCOMPLETE'}
    cases = report['cases']
    nonce = uuid.uuid4().hex
    ids = []
    first_id = None
    service_generation = None
    ctx = page = None
    def case(name, fn):
        try:
            fn()
            cases[name] = {'status': 'PASS'}
        except Exception as exc:
            cases[name] = {'status': 'FAIL', 'reason': str(exc)[:500]}
        print('TERMINAL_PERSISTENCE', name, cases[name]['status'], flush=True)
        return cases[name]['status'] == 'PASS'
    def roster():
        return page.evaluate('''()=>{const a=__mcelWorkbench.app;const n=document.querySelector('[data-mcel-terminal-host]').dataset.mcelTerminalHost;return a.getTerminalSessions(n)}''')
    def open_page():
        nonlocal page
        page = ctx.new_page()
        response = page.goto(ORIGIN + ROUTE, wait_until='domcontentloaded', timeout=30000)
        if response is None or response.status != 200:
            raise RuntimeError('canonical terminal unavailable')
        page.wait_for_function('window.__mcelWorkbench?.appId === "terminal" && !!document.querySelector("[data-mcel-terminal-select]")', timeout=30000)
    def select(sid):
        page.locator('[data-mcel-terminal-select]').evaluate_all('(els,id)=>{if(!els.some(e=>e.dataset.mcelTerminalSelect===id))throw Error("session missing")}', sid)
        page.locator('[data-mcel-terminal-select='+json.dumps(sid)+']').click()
        page.wait_for_function('''()=>{const n=document.querySelector('[data-mcel-terminal-host]').dataset.mcelTerminalHost;return __mcelWorkbench.app.getTerminalSurface(n)?.getState().ready}''', timeout=30000)
    def command(sid, text):
        select(sid)
        page.evaluate('''cmd=>{const n=document.querySelector('[data-mcel-terminal-host]').dataset.mcelTerminalHost;if(!__mcelWorkbench.app.getTerminalSurface(n).stageCommand(cmd))throw Error('stage refused')}''', text)
        with page.expect_response(lambda r: is_command_response(r, sid, text), timeout=90000) as pending:
            page.locator('[data-mcel-terminal-session='+json.dumps(sid)+'] .xterm-helper-textarea').press('Enter')
        response = pending.value
        value = response.json()
        if not response.ok or value.get('exit_code') != 0 or value.get('timed_out'):
            raise AssertionError(f'command session {sid}: HTTP {response.status}, exit={value.get("exit_code")}, timeout={value.get("timed_out")}, error={str(value.get("error") or value.get("stderr") or "")[:200]}')
        page.wait_for_function('''()=>{const n=document.querySelector('[data-mcel-terminal-host]').dataset.mcelTerminalHost;return !__mcelWorkbench.app.getTerminalSurface(n).getState().busy}''', timeout=30000)
        return value['stdout']
    def frontend_roundtrip(sid):
        # Real keyboard input, real authenticated transport, and frontend result.
        # Split the random marker so merely echoing the typed command cannot pass.
        select(sid)
        token = uuid.uuid4().hex
        marker = 'MCFRONT:' + token
        text = "Write-Output ('MCFRONT:' + '" + token[:16] + "' + '" + token[16:] + "')"
        host = page.locator('[data-mcel-terminal-session='+json.dumps(sid)+']')
        if not host.is_visible(): raise AssertionError('selected terminal not visible')
        field = host.locator('.xterm-helper-textarea')
        field.focus()
        field.press('Control+c')
        field.press_sequentially(text)
        page.wait_for_function('''cmd=>{const n=document.querySelector('[data-mcel-terminal-host]').dataset.mcelTerminalHost;return __mcelWorkbench.app.getTerminalSurface(n).getState().inputBuffer===cmd}''', arg=text, timeout=10000)
        with page.expect_response(lambda r: is_command_response(r, sid, text), timeout=90000) as pending:
            field.press('Enter')
        response = pending.value
        result = response.json()
        if not response.ok or result.get('exit_code') != 0 or result.get('timed_out') or marker not in result.get('stdout','').splitlines():
            raise AssertionError('authenticated frontend command did not return fresh marker')
        page.wait_for_function('''({cmd,marker})=>{const n=document.querySelector('[data-mcel-terminal-host]').dataset.mcelTerminalHost;const s=__mcelWorkbench.app.getTerminalSurface(n).getState();return !s.busy && s.lastResult?.ok===true && s.lastResult.command===cmd && s.lastResult.stdout.split(/\\r?\\n/).includes(marker)}''', arg={'cmd':text,'marker':marker}, timeout=30000)
        if host.locator('.mcel-terminal-status').inner_text() != 'Terminal complete':
            raise AssertionError('frontend did not display successful completion')

    def api(action, **payload):
        value=page.evaluate("async b=>{const r=await fetch('/api/applications/terminal/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});return await r.json()}", {'action':action,**payload})
        if not value.get('ok'): raise RuntimeError(value.get('error','service refused'))
        return value
    def service_health():
        value=api('health')
        if not value.get('generation') or not value.get('pid'): raise AssertionError('missing service identity')
        return value['generation']
    def frontend_selected():
        if first_id is not None:return first_id
        selected = [r['id'] for r in roster() if r['selected']]
        if len(selected)!=1: raise AssertionError('no uniquely selected terminal')
        return selected[0]

    def frontend_refresh():
        page.reload(wait_until='domcontentloaded', timeout=30000)
        page.wait_for_function('window.__mcelWorkbench?.appId === "terminal" && !!document.querySelector("[data-mcel-terminal-select]")', timeout=30000)
        frontend_roundtrip(frontend_selected())

    def frontend_reopen():
        page.close(); open_page()
        frontend_roundtrip(frontend_selected())

    def add():
        before = {r['id'] for r in roster()}
        page.locator('[data-mcel-terminal-add]').click()
        page.wait_for_function('before=>Array.from(document.querySelectorAll("[data-mcel-terminal-select]")).some(e=>!before.includes(e.dataset.mcelTerminalSelect))',arg=list(before),timeout=30000)
        after = {r['id'] for r in roster()}
        new = after-before
        if len(new)!=1: raise AssertionError('new session not uniquely identified')
        sid = new.pop(); ids.append(sid); return sid
    def probe(sid, token):
        return witness(command(sid, 'Write-Output ("MCSTATE:" + $global:MCELSmokeState + ":" + $PID + ":" + (Get-Process -Id $PID).StartTime.ToUniversalTime().Ticks)'), token)
    baseline = {}
    mixed = None
    if getattr(args,'mixed',False):
        from tools.mcel_terminal_mixed_witness import InteractiveWitnesses
        report['interactive_evidence'] = {}
        mixed = InteractiveWitnesses(api,ids,report['interactive_evidence'])
    def reload_terminal():
        page.reload(wait_until='domcontentloaded')
        page.wait_for_function('window.__mcelWorkbench?.appId === "terminal" && !!document.querySelector("[data-mcel-terminal-select]")',timeout=30000)

    def seed():
        for suffix in ('a','b'):
            sid = add(); token = nonce+suffix
            command(sid, "$global:MCELSmokeState = '"+token+"'")
            baseline[sid] = (token, probe(sid,token))
        if len({v[1] for v in baseline.values()})!=2:
            raise AssertionError('sessions share a shell process')
    def verify(lane="unspecified"):
        if service_generation is not None and service_health()!=service_generation:raise AssertionError('terminal service replaced')
        if len(baseline)!=2: raise AssertionError('two shell witnesses required')
        if not set(baseline).issubset({r['id'] for r in roster()}):
            raise AssertionError('session roster lost')
        failures=[]
        evidence=report.setdefault('command_evidence',{}).setdefault(lane,{})
        for sid,(token,identity) in baseline.items():
            try:
                actual=probe(sid,token)
                evidence[sid]={'pid':actual[0],'start_ticks':actual[1],'status':'PASS' if actual==identity else 'FAIL'}
                if actual!=identity: raise AssertionError('shell process replaced')
            except Exception as exc:
                evidence.setdefault(sid,{}).update(status='FAIL',reason=str(exc)[:500])
                failures.append('command '+sid+': '+str(exc)[:250])
        if mixed:
            try: mixed.verify(page,lane,{v[1][0] for v in baseline.values()})
            except Exception as exc: failures.append('interactive: '+str(exc)[:500])
        if failures: raise AssertionError('; '.join(failures))
    def reopen():
        nonlocal page
        page.close(); open_page(); verify("page-close-reopen")
    def restart(instruction):
        if not getattr(args,'automated_lifecycle',False):
            raise RuntimeError('Use mcel_terminal_lifecycle_smoke for verified CLI transitions')
        input(instruction+' In a separate terminal, perform the operation, wait for gateway readiness, then press Enter here: ')
        page.close(); open_page(); verify("cli-restart" if instruction.startswith("Restart only") else "cli-crash")
    try:
        with sync_playwright() as p:
            browser,_ = launch_semantic_browser(p)
            try:
                ctx = new_context(browser, ORIGIN)
                page=ctx.new_page();page.goto(ORIGIN+'/api/auth/bootstrap/session')
                def initial_health():
                    nonlocal service_generation
                    from main_computer.terminal_server import ensure, rpc
                    local = rpc(ensure(Path.cwd()), {'action':'health'})
                    try:
                        service_generation=service_health()
                    except Exception as exc:
                        raise RuntimeError('Local service healthy but authenticated CLI terminal health failed; restart CLI with patched routes: '+str(exc)) from exc
                    if service_generation != local['generation']:
                        raise AssertionError('CLI and local service refer to different server generations')
                if not case('service-health',initial_health):
                    raise RuntimeError('Terminal service/gateway preflight failed; see service-health')
                first_id=api('create',label='Smoke '+nonce)['session']['id'];ids.append(first_id)
                page.close();open_page()
                # Run these independently of the persistence gate: a stateless
                # implementation may reconnect successfully but still lose shell state.
                case('frontend-connect',lambda: frontend_roundtrip(frontend_selected()))
                case('frontend-reconnect-refresh',frontend_refresh)
                case('frontend-reconnect-reopen',frontend_reopen)
                if not args.frontend_only:
                    seeded=case('independent-live-shells',seed)
                    if mixed: case('interactive-live-shells',lambda: mixed.seed(page,reload_terminal))
                    case('page-refresh',lambda: (page.reload(wait_until='domcontentloaded'), page.wait_for_function('window.__mcelWorkbench?.appId === "terminal" && !!document.querySelector("[data-mcel-terminal-select]")'), verify("page-refresh")))
                    case('page-close-reopen',reopen)
                    if args.cli_restart:
                        case('cli-restart',lambda: restart('Restart only the CLI; do not restart Terminal Server.'))
                    if args.cli_crash:
                        case('cli-crash',lambda: restart('Terminate only the CLI process abruptly and start it again.'))
                if not args.frontend_only:
                    def browser_restart():
                        nonlocal browser,ctx
                        ctx.close(); browser.close();browser,_=launch_semantic_browser(p);ctx=new_context(browser,ORIGIN);open_page();verify("browser-restart")
                    case('browser-restart',browser_restart)
                    def in_flight():
                        if not baseline: raise AssertionError('no disposable shell')
                        sid=next(iter(baseline));token=uuid.uuid4().hex
                        select(sid)
                        page.evaluate("cmd=>{const n=document.querySelector('[data-mcel-terminal-host]').dataset.mcelTerminalHost;__mcelWorkbench.app.getTerminalSurface(n).stageCommand(cmd)}", "Start-Sleep -Seconds 5; Write-Output '"+token+"'")
                        page.locator('[data-mcel-terminal-session='+json.dumps(sid)+'] .xterm-helper-textarea').press('Enter')
                        deadline=time.monotonic()+10
                        while time.monotonic()<deadline:
                            if any(r['id']==sid and r['busy'] for r in api('list')['sessions']): break
                            time.sleep(.1)
                        else: raise AssertionError('command not observed running')
                        page.close();open_page()
                        deadline=time.monotonic()+20
                        while time.monotonic()<deadline:
                            r=next(r for r in api('list')['sessions'] if r['id']==sid)
                            if not r['busy'] and token in r.get('last_result',{}).get('stdout','').splitlines():
                                select(sid)
                                page.wait_for_function('''({sid,token})=>{const host=document.querySelector('[data-mcel-terminal-session="'+sid+'"]');return !!host && window.McelTerminalSurfaceElement?.getRenderedText(host).includes(token)}''',arg={'sid':sid,'token':token},timeout=15000)
                                verify("in-flight-command");return
                            time.sleep(.2)
                        raise AssertionError('in-flight command result lost')
                    case('in-flight-command',in_flight)
                    if args.restart_terminal_server:
                        def explicit_restart():
                            import subprocess,sys
                            old=service_health(); prior={r['id']:r for r in api('list')['sessions'] if r['id'] in ids}
                            if not ids: raise AssertionError('no disposable sessions')
                            if set(r['id'] for r in api('list')['sessions'])-set(ids):
                                raise RuntimeError('refusing destructive restart with non-test sessions present')
                            subprocess.run([sys.executable,'-m','main_computer.terminal_server','restart'],check=True,timeout=60)
                            if service_health()==old: raise AssertionError('server not replaced')
                            page.reload(wait_until='domcontentloaded');page.wait_for_function('!!document.querySelector("[data-mcel-terminal-select]")')
                            after={r['id']:r for r in api('list')['sessions']}
                            for sid,r in prior.items():
                                if after[sid]['cwd']!=r['cwd'] or after[sid]['history']!=r['history']:raise AssertionError('checkpoint lost')
                                frontend_roundtrip(sid)
                        case('explicit-terminal-server-restart',explicit_restart)
            finally:
                if ids:
                    def cleanup():
                        nonlocal page
                        from main_computer.terminal_server import rpc,state_path
                        state=state_path(Path.cwd())
                        # Local authenticated control is independent of a broken browser/CLI.
                        deadline=time.monotonic()+75
                        pending=set(ids)
                        while pending and time.monotonic()<deadline:
                            live={r['id']:r for r in rpc(state,{'action':'list'})['sessions']}
                            for sid in list(pending):
                                if sid not in live:pending.remove(sid)
                                elif not live[sid]['busy']:
                                    rpc(state,{'action':'delete','session_id':sid});pending.remove(sid)
                            if pending:time.sleep(.2)
                        if pending:raise AssertionError('disposable sessions remain: '+str(pending))
                    case('cleanup-ownership',lambda: None if all(len(s)==32 for s in ids) else (_ for _ in ()).throw(AssertionError('not server UUIDs')))
                    if cases['cleanup-ownership']['status']=='PASS':case('delete-test-sessions',cleanup)
                try:
                    if ctx is not None: ctx.close()
                finally: browser.close()
    except Exception as exc:
        cases['harness'] = {'status':'BLOCKED','reason':str(exc)[:500]}
    finally:
        required = ['service-health','frontend-connect','frontend-reconnect-refresh','frontend-reconnect-reopen','independent-live-shells','page-refresh','page-close-reopen','cli-restart','cli-crash','cleanup-ownership','delete-test-sessions','explicit-terminal-server-restart','browser-restart','in-flight-command']
        if mixed: required.append('interactive-live-shells')
        for name in required: cases.setdefault(name,{'status':'NOT_RUN'})
        report['status'] = 'FAIL' if any(v['status']=='FAIL' for v in cases.values()) else 'INCOMPLETE'
        if 'harness' not in cases and all(cases[n]['status']=='PASS' for n in required if n not in ('cli-restart','cli-crash','explicit-terminal-server-restart')) and all(cases[n]['status']=='PASS' for n,requested in [('cli-restart',args.cli_restart),('cli-crash',args.cli_crash),('explicit-terminal-server-restart',args.restart_terminal_server)] if requested): report['status']='PASS_CORE'
        if args.frontend_only and all(cases[n]['status']=='PASS' for n in required[1:4]) and 'harness' not in cases and cases['delete-test-sessions']['status']=='PASS': report['status']='PASS_FRONTEND'
        report['test_session_ids'] = ids
        path=Path('runtime/reports/mcel_terminal_persistence_smoke')/f'{time.time_ns()}.json'
        path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print('TERMINAL_PERSISTENCE',report['status'],'report='+str(path),flush=True)
    return 0 if report['status'] in ('PASS_CORE','PASS_FRONTEND') else 1


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frontend-only',action='store_true',help='Run real browser connect/reconnect without requiring live shell continuity')
    parser.add_argument('--cli-restart',action='store_true')
    parser.add_argument('--cli-crash',action='store_true')
    parser.add_argument('--restart-terminal-server',action='store_true')
    args=parser.parse_args()
    if args.frontend_only and (args.cli_restart or args.cli_crash or args.restart_terminal_server): parser.error('--frontend-only cannot be combined with CLI lifecycle tests')
    return run(args)

if __name__=='__main__': raise SystemExit(main())
