"""Automated, fail-closed CLI lifecycle certification using the existing terminal smoke.
Only a verified, supervisor-owned viewport listener is eligible for restart/kill.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from types import SimpleNamespace

import psutil


def identity(p):
    return {'pid': p.pid, 'created': p.create_time()}


def alive(p):
    try:
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


class Lifecycle:
    def __init__(self, root, timeout, evidence):
        self.root = root.resolve()
        self.timeout = timeout
        self.evidence = evidence
        self.state = root / 'runtime/service_supervisor/state.json'
        self.supervisor = None
        self.terminal = None

    def owned_viewport(self):
        from main_computer.startup_app_diagnostic import is_launch_process
        state = read(self.state)
        supervisor = psutil.Process(int(state['service']['pid']))
        if not alive(supervisor) or not is_launch_process(supervisor, self.root, 'bootstrap'):
            raise RuntimeError('supervisor identity not verified')
        if self.supervisor is not None and identity(supervisor) != self.supervisor:
            raise RuntimeError('supervisor replaced during CLI lifecycle test')
        env = supervisor.environ()
        if env.get('MAIN_COMPUTER_DEPLOYMENT_MANAGED') == '1' and env.get('MAIN_COMPUTER_HARDENED_CANDIDATE') != '1':
            raise RuntimeError('managed supervisor is not hardened')
        control = Path(env.get('MAIN_COMPUTER_CONTROL_ROOT') or self.root)
        port = int(env.get('MAIN_COMPUTER_CONTROL_PORT') or '8765')
        child = psutil.Process(int(state['children']['app']['pid']))
        if not alive(child) or not is_launch_process(child, self.root, 'run') or supervisor.pid not in {p.pid for p in child.parents()}:
            raise RuntimeError('app is not the verified supervisor child')
        viewport = psutil.Process(int((control / '.main_computer_viewport.pid').read_text().strip()))
        if not alive(viewport) or not is_launch_process(viewport, self.root, 'run'):
            raise RuntimeError('viewport PID is not the workspace app')
        if viewport.pid != child.pid and child.pid not in {p.pid for p in viewport.parents()}:
            raise RuntimeError('viewport not owned by current app child')
        listeners = viewport.net_connections(kind='tcp')
        if not any(c.status == psutil.CONN_LISTEN and c.laddr.port == port for c in listeners):
            raise RuntimeError('recorded viewport does not own the control listener')
        return supervisor, child, viewport

    def terminal_identity(self):
        from main_computer.terminal_server import rpc, state_path
        reply = rpc(state_path(self.root), {'action': 'health'})
        proc = psutil.Process(int(reply['pid']))
        if not alive(proc):
            raise RuntimeError('terminal service process is not alive')
        return {**identity(proc), 'generation': reply['generation']}

    def begin(self):
        supervisor, _, _ = self.owned_viewport()
        self.supervisor = identity(supervisor)
        self.terminal = self.terminal_identity()

    def check_terminal(self):
        if self.terminal_identity() != self.terminal:
            raise AssertionError('Terminal Server process identity or generation changed')

    def transition(self, prompt):
        from main_computer.service_control import enqueue_supervisor_action
        if prompt.startswith('Restart only the CLI;'):
            lane = 'cli-restart'
        elif prompt.startswith('Terminate only the CLI process abruptly'):
            lane = 'cli-crash'
        else:
            raise RuntimeError('unexpected confirmation prompt; refusing to acknowledge it')
        if lane in self.evidence:
            raise RuntimeError('duplicate lifecycle operation refused')
        proof = self.evidence[lane] = {'status': 'FAIL'}
        try:
            supervisor, child, viewport = self.owned_viewport()
            self.check_terminal()
            old_child, old_viewport = identity(child), identity(viewport)
            proof.update(before=old_viewport, old_supervised_child=old_child, terminal_before=self.terminal)
            pending = None
            try:
                if lane == 'cli-restart':
                    queued = enqueue_supervisor_action(self.root, action='restart', target='app', source='mcel-terminal-lifecycle-smoke', parameters={'attach_cli': True, 'supervisor_pid': supervisor.pid, 'expires_at': time.time()+self.timeout})
                    pending = Path(queued['path'])
                    processed = pending.parent.parent / 'processed' / pending.name
                else:
                    # Kill only the verified listener, not its process tree or supervisor.
                    # The existing supervisor must recover it without our relaunching it.
                    viewport.kill()
                deadline = time.monotonic() + self.timeout
                ack = None
                last = 'waiting for old CLI exit'
                while time.monotonic() < deadline:
                    self.check_terminal()
                    if pending and processed.exists():
                        ack = read(processed).get('result')
                        if ack and not ack.get('ok'):
                            raise RuntimeError('supervisor refused restart: '+str(ack.get('message')))
                    if not alive(viewport) and not alive(child):
                        try:
                            _, replacement_child, replacement = self.owned_viewport()
                            new = identity(replacement)
                            if new != old_viewport and identity(replacement_child) != old_child and (not pending or (ack and int(ack['pid']) == replacement_child.pid)):
                                proof.update(status='PROCESS_TRANSITION_VERIFIED', after=new, new_supervised_child=identity(replacement_child), old_cli_terminated=True, terminal_after=self.terminal_identity())
                                print('TERMINAL_LIFECYCLE',lane,'PROCESS_TRANSITION_VERIFIED',old_viewport['pid'],'->',new['pid'],flush=True)
                                return ''
                            last = 'replacement or supervisor acknowledgement not verified'
                        except (OSError, ValueError, KeyError, RuntimeError, psutil.Error) as exc:
                            last = str(exc)
                    time.sleep(.25)
                raise RuntimeError('CLI transition not verified: '+last)
            finally:
                if pending is not None:
                    pending.unlink(missing_ok=True)
        except Exception as exc:
            proof['reason'] = str(exc)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--authorize-cli-restart-and-crash', action='store_true', required=True, help='Authorize disruption of the current workspace CLI only')
    parser.add_argument('--timeout', type=int, default=120)
    args = parser.parse_args()
    if args.timeout < 10 or args.timeout > 600:
        parser.error('timeout must be 10–600 seconds')
    from tools import mcel_terminal_persistence_smoke as smoke
    evidence = {}
    report = {'schema':'mcel.terminal-lifecycle-smoke.v2','status':'FAIL','process_evidence':evidence}
    root = Path.cwd()
    lifecycle = Lifecycle(root,args.timeout,evidence)
    had_input = 'input' in vars(smoke)
    prior_input = vars(smoke).get('input')
    try:
        lifecycle.begin()
        # Override only the existing smoke module's two operator confirmation
        # calls. Its subsequent browser reconnect and two live shell witnesses
        # remain unchanged and must pass. No global builtins are modified.
        smoke.input = lifecycle.transition
        code = smoke.run(SimpleNamespace(frontend_only=False,cli_restart=True,cli_crash=True,restart_terminal_server=False,mixed=True,automated_lifecycle=True))
        report['core_exit_code'] = code
        lifecycle.check_terminal()
        if code == 0 and all(evidence.get(lane,{}).get('status') == 'PROCESS_TRANSITION_VERIFIED' for lane in ('cli-restart','cli-crash')):
            report['status'] = 'PASS_CLI_LIFECYCLE'
        else:
            report['reason'] = 'process transitions or existing frontend/shell continuity checks failed'
    except Exception as exc:
        report['reason'] = str(exc)
    finally:
        if had_input:
            smoke.input = prior_input
        else:
            vars(smoke).pop('input',None)
        path = root/'runtime/reports/mcel_terminal_lifecycle_smoke'/f'{time.time_ns()}.json'
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print('TERMINAL_LIFECYCLE',report['status'],'report='+str(path),flush=True)
    return 0 if report['status']=='PASS_CLI_LIFECYCLE' else 1


if __name__ == '__main__':
    raise SystemExit(main())
