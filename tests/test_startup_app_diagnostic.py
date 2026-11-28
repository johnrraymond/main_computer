from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import time

from main_computer import startup_app_diagnostic as diagnostic
from main_computer.service_supervisor import ServiceSupervisor, CHILD_SPECS

ROOT = Path(__file__).resolve().parents[1]


class FakeProcess:
    def __init__(self, pid, code=None):
        self.pid = pid
        self.code = code

    def poll(self):
        return self.code


def make_supervisor(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIN_COMPUTER_CONTROL_ROOT", str(tmp_path))
    launches = []

    def factory(command, cwd, stdout, stderr):
        process = FakeProcess(1000 + len(launches))
        launches.append(process)
        return process

    supervisor = ServiceSupervisor(root=tmp_path, process_factory=factory, output_func=None)
    monkeypatch.setattr(supervisor, "_emit", lambda *args, **kwargs: None)
    spec = next(spec for spec in CHILD_SPECS if spec.name == "app")
    child = supervisor._start_child(spec)
    request = {"action": "startup-app-diagnostic", "target": "app", "parameters": {"supervisor_pid": os.getpid(), "expires_at": time.time() + 60}}
    return supervisor, child, launches, request


def test_healthy_app_is_not_restarted(tmp_path, monkeypatch):
    supervisor, child, launches, request = make_supervisor(tmp_path, monkeypatch)
    (tmp_path / ".main_computer_viewport.pid").write_text(str(child.process.pid))
    assert supervisor._handle_control_request(request)["state"] == "app-alive"
    assert len(launches) == 1


def test_dead_app_restarted_once_with_own_streams(tmp_path, monkeypatch):
    supervisor, child, launches, request = make_supervisor(tmp_path, monkeypatch)
    child.process.code = 1
    result = supervisor._handle_control_request(request)
    assert result["state"] == "diagnostic-retry"
    assert result["pid"] == launches[1].pid
    assert len(launches) == 2
    assert result["stdout"] != str(child.stdout_path)
    assert result["stderr"] != str(child.stderr_path)
    assert supervisor._children["app"].last_exit_code == 1
    assert supervisor._child_env(child.spec)["PYTHONFAULTHANDLER"] == "1"
    # The old child is dead, but the supervisor already started a retry. No
    # duplicate launch is made while this retry is alive and initializing.
    assert supervisor._handle_control_request(request)["pid"] == launches[1].pid
    assert len(launches) == 2


def test_stale_diagnostic_request_does_not_launch(tmp_path, monkeypatch):
    supervisor, child, launches, request = make_supervisor(tmp_path, monkeypatch)
    child.process.code = 1
    request["parameters"]["supervisor_pid"] = os.getpid() + 1
    assert supervisor._handle_control_request(request)["state"] == "stale"
    assert len(launches) == 1


def test_dead_bootstrap_fallback_uses_detachable_streams(tmp_path, monkeypatch):
    monkeypatch.setattr(diagnostic, "live_process", lambda pid: None)
    monkeypatch.setattr(diagnostic.psutil, "process_iter", lambda: [])
    monkeypatch.setattr(diagnostic, "port_occupied", lambda port: False)
    calls = []

    def launch(command, **kwargs):
        calls.append((command, kwargs))
        kwargs["stdout"].write(b"output")
        kwargs["stderr"].write(b"error")
        return FakeProcess(456)

    def relay(root, result, *, standalone):
        assert standalone.pid == result["pid"] == 456
        assert Path(result["stdout"]).read_bytes() == b"output"
        assert Path(result["stderr"]).read_bytes() == b"error"
        return 7

    monkeypatch.setattr(diagnostic.subprocess, "Popen", launch)
    monkeypatch.setattr(diagnostic, "relay_attempt", relay)
    assert diagnostic.diagnose(tmp_path, 28865, 12345) == 7
    command, kwargs = calls[0]
    assert command == [sys.executable, "-X", "faulthandler", "-u", "-m", "main_computer.app_control", "--root", str(tmp_path), "--port", "28865", "run"]
    assert kwargs["cwd"] == tmp_path and kwargs["stdin"] == subprocess.DEVNULL
    if sys.platform == "win32":
        assert kwargs["creationflags"] & subprocess.DETACHED_PROCESS
    else:
        assert kwargs["start_new_session"] is True


def test_occupied_port_prevents_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(diagnostic.psutil, "process_iter", lambda: [])
    monkeypatch.setattr(diagnostic, "port_occupied", lambda port: True)
    monkeypatch.setattr(diagnostic.subprocess, "Popen", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("duplicate launch")))
    assert diagnostic.fallback(tmp_path, 8765) == 1


def test_relay_preserves_stdout_stderr(tmp_path, monkeypatch, capsys):
    stdout = tmp_path / "out.log"
    stderr = tmp_path / "err.log"
    stdout.write_text("ordinary output\n")
    stderr.write_text("Traceback: startup failure\n")
    monkeypatch.setattr(diagnostic, "live_process", lambda pid: None)
    ticks = iter([0.0, 3.0])
    monkeypatch.setattr(diagnostic.time, "monotonic", lambda: next(ticks))
    assert diagnostic.relay_attempt(tmp_path, {"pid": 12345, "stdout": str(stdout), "stderr": str(stderr)}) == 1
    captured = capsys.readouterr()
    assert "ordinary output" in captured.out
    assert "Traceback: startup failure" in captured.err


def test_launcher_checks_app_on_both_status_and_browser_failure():
    bat = (ROOT / "start_v2.bat").read_text()
    helper = (ROOT / "scripts" / "main-computer-start-stop.ps1").read_text()
    assert bat.index(":mc_skip_open_browser\n") < bat.index("-Action diagnose-app")
    assert bat.count("goto mc_skip_open_browser") == 4
    assert "-NoNewWindow -PassThru" in helper[helper.index("function Invoke-MainComputerStartupAppDiagnostic"):helper.index("function Get-PidFromPayload")]


def test_cli_only_restart_replaces_healthy_app_and_no_other_children(tmp_path, monkeypatch):
    supervisor, child, launches, _ = make_supervisor(tmp_path, monkeypatch)
    for spec in CHILD_SPECS:
        if spec.name != 'app':
            supervisor._start_child(spec)
    before = dict(supervisor._children)
    stopped = []
    supervisor.process_terminator = stopped.append
    monkeypatch.setattr(supervisor, '_safe_restart_emit', lambda *a, **kw: None)
    request = {'action': 'restart', 'target': 'app', 'parameters': {'attach_cli': True, 'supervisor_pid': os.getpid(), 'expires_at': time.time() + 60}}
    result = supervisor._handle_control_request(request)
    assert result['ok'] and result['state'] == 'restarted'
    assert stopped == [child.process.pid]
    assert result['pid'] != child.process.pid
    assert result['stdout'] == str(supervisor._children['app'].stdout_path)
    assert result['stderr'] == str(supervisor._children['app'].stderr_path)
    assert all(supervisor._children[name] is runtime for name, runtime in before.items() if name != 'app')
    assert len(launches) == len(before) + 1
    request['parameters']['expires_at'] = 0
    assert supervisor._handle_control_request(request)['state'] == 'stale'
    assert len(launches) == len(before) + 1


def test_cli_restart_relays_exact_attempt_from_current_or_older_supervisor(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace
    supervisor = SimpleNamespace(pid=999, is_running=lambda: True)
    monkeypatch.setattr(diagnostic, 'find_supervisor', lambda *a: supervisor)
    received = []
    monkeypatch.setattr(diagnostic, 'relay_attempt', lambda root, result: received.append(result) or 7)
    paths = {'pid': 456, 'stdout': 'exact.stdout.log', 'stderr': 'exact.stderr.log'}
    state_path = tmp_path / 'runtime/service_supervisor/state.json'
    state_path.parent.mkdir(parents=True)
    state_path.write_text(json.dumps({'service': {'pid': 999}, 'children': {'app': paths}}))
    for old_supervisor in (False, True):
        def queue(root, **kwargs):
            assert kwargs['action'] == 'restart' and kwargs['target'] == 'app'
            assert kwargs['parameters']['supervisor_pid'] == 999
            pending = root / 'queue' / 'request.json'
            processed = root / 'processed' / pending.name
            processed.parent.mkdir(exist_ok=True)
            response = {'ok': True, 'pid': 456} if old_supervisor else {'ok': True, **paths}
            processed.write_text(json.dumps({'result': response}))
            return {'path': str(pending)}
        monkeypatch.setattr(diagnostic, 'enqueue_supervisor_action', queue)
        assert diagnostic.restart_cli(tmp_path, 8765, 123) == 7
        assert all(received[-1][key] == value for key, value in paths.items())


def test_cli_restart_without_supervisor_uses_standalone_path(tmp_path, monkeypatch):
    monkeypatch.setattr(diagnostic, 'find_supervisor', lambda *a: None)
    calls = []
    monkeypatch.setattr(diagnostic, 'restart_standalone', lambda *a: calls.append(a) or 6)
    assert diagnostic.restart_cli(tmp_path, 28865) == 6
    assert calls == [(tmp_path, 28865)]


def test_cli_restart_standalone_terminates_only_matching_app(tmp_path, monkeypatch):
    from types import SimpleNamespace
    stopped = []
    processes = [SimpleNamespace(pid=1, terminate=lambda: stopped.append(1)), SimpleNamespace(pid=2, terminate=lambda: stopped.append(2))]
    monkeypatch.setattr(diagnostic.psutil, 'process_iter', lambda: processes)
    monkeypatch.setattr(diagnostic, 'live_process', lambda pid: processes[pid - 1])
    monkeypatch.setattr(diagnostic, 'is_launch_process', lambda process, root, action: process.pid == 1 and action == 'run')
    monkeypatch.setattr(diagnostic, 'is_standalone_app', lambda process, root: process.pid == 1)
    monkeypatch.setattr(diagnostic.psutil, 'wait_procs', lambda matches, timeout: (matches, []))
    monkeypatch.setattr(diagnostic, 'fallback', lambda root, port: 8)
    assert diagnostic.restart_standalone(tmp_path, 8765) == 8
    assert stopped == [1]


def test_cli_flag_bypasses_full_start_status_and_browser():
    bat = (ROOT / 'start_v2.bat').read_text()
    helper = (ROOT / 'scripts/main-computer-start-stop.ps1').read_text()
    assert 'if /I "%~1"=="-cli" goto mc_enable_cli_only' in bat
    assert bat.index('goto mc_restart_cli') < bat.index('-Action start -Root')
    cli = bat.split(':mc_restart_cli\n', 1)[1]
    assert '-Action restart-cli' in cli
    assert '-Action start' not in cli and '-Action status' not in cli
    assert '"restart-cli" {' in helper
    assert 'Invoke-MainComputerStartupAppDiagnostic $resolvedRoot -RestartCli' in helper
    assert '$diagnosticArgs += "--restart-cli"' in helper


def test_cli_restart_recognizes_only_owned_manual_viewport(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setenv("MAIN_COMPUTER_CONTROL_ROOT", str(tmp_path))
    (tmp_path / ".main_computer_viewport.pid").write_text("42")
    app = SimpleNamespace(pid=42, cmdline=lambda: ["python", "-m", "main_computer.cli", "viewport"], environ=lambda: {}, cwd=lambda: str(tmp_path))
    assert diagnostic.is_standalone_app(app, tmp_path)
    app.pid = 43
    assert not diagnostic.is_standalone_app(app, tmp_path)
    app.pid = 42
    app.cwd = lambda: str(tmp_path / "foreign")
    assert not diagnostic.is_standalone_app(app, tmp_path)


def test_ctrl_d_detaches_without_stopping_live_app(tmp_path, monkeypatch, capsys):
    from contextlib import contextmanager
    from types import SimpleNamespace
    stdout = tmp_path / "out.log"
    stderr = tmp_path / "err.log"
    stdout.write_text("ordinary output\n")
    stderr.write_text("diagnostic output\n")
    process = SimpleNamespace(is_running=lambda: True, status=lambda: "running")
    monkeypatch.setattr(diagnostic, "live_process", lambda pid: process)
    monkeypatch.setattr(diagnostic, "is_launch_process", lambda *a: True)
    monkeypatch.setattr(diagnostic.time, "sleep", lambda _: None)
    keys = iter([False, True])
    @contextmanager
    def keyboard():
        yield lambda: next(keys)
    monkeypatch.setattr(diagnostic, "detach_keyboard", keyboard)
    assert diagnostic.relay_attempt(tmp_path, {"pid": 42, "stdout": str(stdout), "stderr": str(stderr)}) == 0
    captured = capsys.readouterr()
    assert "ordinary output" in captured.out and "diagnostic output" in captured.err
    assert "detached from PID 42" in captured.out
    assert process.is_running()


def test_windows_ctrl_d_keyboard(tmp_path, monkeypatch):
    from collections import deque
    from types import SimpleNamespace
    keys = deque(["x", "\xe0", "K", "\x04"])
    with monkeypatch.context() as patch:
        patch.setattr(diagnostic.sys, "platform", "win32")
        patch.setattr(diagnostic.sys, "stdin", SimpleNamespace(isatty=lambda: True))
        patch.setitem(sys.modules, "msvcrt", SimpleNamespace(kbhit=lambda: bool(keys), getwch=keys.popleft))
        with diagnostic.detach_keyboard() as pressed:
            assert pressed()
            assert not pressed()


def test_redirected_stdin_does_not_detach(monkeypatch):
    import io
    monkeypatch.setattr(diagnostic.sys, "stdin", io.StringIO("\x04"))
    with diagnostic.detach_keyboard() as pressed:
        assert not pressed()


def test_real_terminal_ctrl_d_restores_mode_and_leaves_child_running(tmp_path, monkeypatch):
    import pytest
    if sys.platform == "win32":
        pytest.skip("POSIX PTY integration; Windows keyboard is covered separately")
    import pty
    import termios
    master, slave = pty.openpty()
    previous = termios.tcgetattr(slave)
    process = subprocess.Popen([sys.executable, "-u", "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        with os.fdopen(os.dup(slave), "r") as terminal:
            monkeypatch.setattr(diagnostic.sys, "stdin", terminal)
            with diagnostic.detach_keyboard() as pressed:
                assert not pressed()
                os.write(master, b"\x04")
                deadline = time.monotonic() + 2
                while not pressed():
                    assert time.monotonic() < deadline
                    time.sleep(.01)
            assert termios.tcgetattr(slave) == previous
        assert process.poll() is None
    finally:
        process.terminate()
        process.wait(timeout=5)
        os.close(master)
        os.close(slave)


def test_standalone_retry_continues_writing_after_detach(tmp_path, monkeypatch):
    from contextlib import contextmanager
    monkeypatch.setattr(diagnostic.psutil, "process_iter", lambda: [])
    monkeypatch.setattr(diagnostic, "port_occupied", lambda _: False)
    actual_popen = subprocess.Popen
    children = []
    def launch(command, **kwargs):
        child = actual_popen([sys.executable, "-u", "-c", "import sys,time; print('ready'); print('err-ready', file=sys.stderr); time.sleep(1); print('after-detach'); print('err-after-detach', file=sys.stderr); time.sleep(60)"], **kwargs)
        children.append(child)
        return child
    @contextmanager
    def keyboard():
        yield lambda: True
    monkeypatch.setattr(diagnostic.subprocess, "Popen", launch)
    monkeypatch.setattr(diagnostic, "detach_keyboard", keyboard)
    try:
        assert diagnostic.fallback(tmp_path, 8765) == 0
        child = children[0]
        attempt = next((tmp_path / "runtime/service_supervisor").glob("standalone-app-*"))
        deadline = time.monotonic() + 10
        while True:
            assert child.poll() is None
            if "after-detach" in (attempt / "stdout.log").read_text() and "err-after-detach" in (attempt / "stderr.log").read_text():
                break
            assert time.monotonic() < deadline
            time.sleep(.05)
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
            child.wait(timeout=5)
