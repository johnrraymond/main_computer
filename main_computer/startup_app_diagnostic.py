"""End-of-startup viewport diagnostic, without competing with its supervisor."""
from __future__ import annotations

import argparse
import codecs
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import psutil

from main_computer.service_control import enqueue_supervisor_action


def read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def live_process(pid: int):
    try:
        process = psutil.Process(int(pid))
        return process if process.is_running() and process.status() != psutil.STATUS_ZOMBIE else None
    except (psutil.NoSuchProcess, ValueError, TypeError):
        return None


def is_launch_process(process, root: Path, action: str) -> bool:
    args = process.cmdline()
    if "main_computer.app_control" not in args or action not in args:
        return False
    try:
        return Path(args[args.index("--root") + 1]).resolve() == root
    except (ValueError, IndexError, OSError):
        return False


def is_same_or_descendant(pid: int | None, ancestor_pid: int) -> bool:
    if not pid:
        return False
    if pid == ancestor_pid:
        return True
    try:
        process = live_process(pid)
        return process is not None and any(parent.pid == ancestor_pid for parent in process.parents())
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False


def require_matching_secure_supervisor(process, port: int) -> None:
    """A live pre-cutover supervisor must not recreate an unsecured viewport."""
    if os.environ.get("MAIN_COMPUTER_DEPLOYMENT_MANAGED") != "1" and os.environ.get("MAIN_COMPUTER_HARDENED_CANDIDATE") != "1":
        return
    if os.environ.get("MAIN_COMPUTER_HARDENED_CANDIDATE") != "1":
        raise OSError("managed deployment is not hardened")
    expected = {"MAIN_COMPUTER_HARDENED_CANDIDATE": "1", "MAIN_COMPUTER_CONTROL_PORT": str(port)}
    for name in ("MAIN_COMPUTER_DEPLOYMENT_MANAGED", "MAIN_COMPUTER_PRIMARY_OWNER",
                 "MAIN_COMPUTER_INSTALLATION_MODE", "MAIN_COMPUTER_AUTH_BOOTSTRAP_ENABLED",
                 "MAIN_COMPUTER_AUTH_BOOTSTRAP_PORT", "MAIN_COMPUTER_HEARTBEAT_PORT",
                 "MAIN_COMPUTER_ONLYOFFICE_JWT_ENABLED"):
        if name in os.environ:
            expected[name] = os.environ[name]
    running = process.environ()
    for name, value in expected.items():
        if running.get(name) != value:
            raise OSError(f"supervisor secure configuration differs: {name}; run normal start")


def viewport_pid(root: Path) -> int | None:
    control_root = Path(os.environ.get("MAIN_COMPUTER_CONTROL_ROOT") or root)
    try:
        return int((control_root / ".main_computer_viewport.pid").read_text().strip())
    except (OSError, ValueError):
        return None


def port_occupied(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def fallback(root: Path, port: int) -> int:
    if os.environ.get("MAIN_COMPUTER_DEPLOYMENT_MANAGED") == "1" and os.environ.get("MAIN_COMPUTER_HARDENED_CANDIDATE") != "1":
        raise OSError("managed deployment is not hardened")
    # A bootstrap import failure can prevent the supervisor itself from ever
    # being created. Do not depend on importing app_control to diagnose it.
    # Check the exact installation and listener before starting a second app.
    for process in psutil.process_iter():
        try:
            if is_launch_process(process, root, "run") or is_launch_process(process, root, "bootstrap"):
                print("MC_STARTUP_APP_DIAGNOSTIC: app or supervisor still alive; not duplicating it.", flush=True)
                return 0
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    if port_occupied(port):
        print("MC_STARTUP_APP_DIAGNOSTIC: viewport port occupied; refusing duplicate launch.", file=sys.stderr, flush=True)
        return 1
    command = [sys.executable, "-X", "faulthandler", "-u", "-m", "main_computer.app_control", "--root", str(root), "--port", str(port), "run"]
    # A standalone retry must also survive detachment. Never give it console
    # handles or pipes owned by this relay; use durable separate log files.
    log_root = root / "runtime" / "service_supervisor"
    log_root.mkdir(parents=True, exist_ok=True)
    attempt = Path(tempfile.mkdtemp(prefix="standalone-app-", dir=log_root))
    stdout, stderr = attempt / "stdout.log", attempt / "stderr.log"
    options = ({"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
               if sys.platform == "win32" else {"start_new_session": True})
    with stdout.open("wb") as out, stderr.open("wb") as err:
        process = subprocess.Popen(command, cwd=root, stdin=subprocess.DEVNULL,
                                   stdout=out, stderr=err,
                                   env={**os.environ, "PYTHONIOENCODING": "utf-8"}, **options)
    print(f"MC_STARTUP_APP_DIAGNOSTIC: standalone retry logs: {attempt}", flush=True)
    return relay_attempt(root, {"pid": process.pid, "stdout": str(stdout), "stderr": str(stderr)}, standalone=process)


@contextmanager
def detach_keyboard():
    """Poll the terminal for Ctrl+D without blocking output or reading a pipe."""
    if sys.stdin is None or not sys.stdin.isatty():
        yield lambda: False
        return
    if sys.platform == "win32":
        import msvcrt

        def pressed():
            # Ctrl+D is an ordinary console character on Windows, not EOF.
            while msvcrt.kbhit():
                key = msvcrt.getwch()
                if key in ("\x00", "\xe0"):
                    msvcrt.getwch()  # discard the extended key's scan code
                elif key == "\x04":
                    return True
            return False

        yield pressed
        return
    import select
    import termios
    import tty

    fd = sys.stdin.fileno()
    previous = termios.tcgetattr(fd)
    # In canonical mode Ctrl+D can be consumed as EOF instead of a key.
    # Cbreak preserves Ctrl+C signal handling and avoids echoing typed keys.
    tty.setcbreak(fd, termios.TCSANOW)
    try:
        def pressed():
            return bool(select.select([fd], [], [], 0)[0] and b"\x04" in os.read(fd, 1024))

        yield pressed
    finally:
        termios.tcsetattr(fd, termios.TCSANOW, previous)


def relay_attempt(root: Path, result: dict, *, standalone=None) -> int:
    with detach_keyboard() as detach_requested:
        return _relay_attempt(root, result, detach_requested, standalone=standalone)


def _relay_attempt(root: Path, result: dict, detach_requested, *, standalone=None) -> int:
    # Only the selected attempt is relayed. The supervisor keeps its normal
    # log capture, restart policy and ownership of all children.
    pid = int(result["pid"])
    process = None if standalone is not None else live_process(pid)
    try:
        if process is not None and not is_launch_process(process, root, "run"):
            process = None
    except psutil.NoSuchProcess:
        process = None
    paths = [Path(result["stdout"]), Path(result["stderr"])]
    streams = [sys.stdout, sys.stderr]
    offsets = [0, 0]
    decoders = [codecs.getincrementaldecoder("utf-8")(errors="replace") for _ in streams]
    print(f"MC_STARTUP_APP_DIAGNOSTIC: attaching to app retry PID {pid}; Ctrl+D detaches (CLI keeps running).", flush=True)
    dead_since = None
    while True:
        if detach_requested():
            print(f"MC_STARTUP_APP_DIAGNOSTIC: detached from PID {pid}; CLI left running if alive.", flush=True)
            return 0
        for index, (path, stream) in enumerate(zip(paths, streams)):
            try:
                with path.open("rb") as handle:
                    handle.seek(offsets[index])
                    data = handle.read()
                    offsets[index] = handle.tell()
                if data:
                    # The supervisor writes UTF-8. Preserve the two streams.
                    stream.write(decoders[index].decode(data))
                    stream.flush()
            except FileNotFoundError:
                pass
        alive = standalone.poll() is None if standalone is not None else process is not None and process.is_running()
        if alive and standalone is None:
            try:
                alive = process.status() != psutil.STATUS_ZOMBIE
            except psutil.NoSuchProcess:
                alive = False
        if not alive:
            if dead_since is None:
                dead_since = time.monotonic()
            # The supervisor drains both pipes after process exit. Allow the
            # final traceback to arrive before returning to the caller.
            if time.monotonic() - dead_since >= 2.5:
                for stream, decoder in zip(streams, decoders):
                    stream.write(decoder.decode(b"", final=True))
                    stream.flush()
                print(f"MC_STARTUP_APP_DIAGNOSTIC: app retry PID {pid} exited.", file=sys.stderr, flush=True)
                return 1
        time.sleep(0.1)


def diagnose(root: Path, port: int, launcher_pid: int) -> int:
    state_path = root / "runtime" / "service_supervisor" / "state.json"
    launcher = live_process(launcher_pid)
    if launcher is None or not is_launch_process(launcher, root, "bootstrap"):
        return fallback(root, port)
    # Windows venv Python may have a launcher PID and a different interpreter
    # PID. Wait for the state from this exact process tree, not stale state.
    deadline = time.monotonic() + 30
    while True:
        state = read_json(state_path)
        supervisor_pid = (state.get("service") or {}).get("pid")
        if supervisor_pid and is_same_or_descendant(supervisor_pid, launcher_pid):
            supervisor = live_process(supervisor_pid)
            if supervisor is not None and is_launch_process(supervisor, root, "bootstrap"):
                break
        if not launcher.is_running():
            return fallback(root, port)
        if time.monotonic() >= deadline:
            print("MC_STARTUP_APP_DIAGNOSTIC: supervisor startup unverified; refusing duplicate launch.", file=sys.stderr, flush=True)
            return 1
        time.sleep(0.2)
    require_matching_secure_supervisor(supervisor, port)
    app = (state.get("children") or {}).get("app") or {}
    ready_pid = viewport_pid(root)
    if app.get("pid") and is_same_or_descendant(ready_pid, app["pid"]):
        process = live_process(ready_pid)
        if process is not None and is_launch_process(process, root, "run"):
            return 0
    # Ask the owning supervisor to make the liveness decision. No independent
    # app is started while this supervisor is alive (including startup races).
    queued = enqueue_supervisor_action(root, action="startup-app-diagnostic", target="app", source="start_v2.bat", parameters={"supervisor_pid": supervisor_pid, "expires_at": time.time() + 60})
    pending = Path(queued["path"])
    processed = pending.parent.parent / "processed" / pending.name
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            response = read_json(processed).get("result")
            if response is not None:
                if not response.get("ok"):
                    print("MC_STARTUP_APP_DIAGNOSTIC: " + str(response.get("message")), file=sys.stderr, flush=True)
                    return 1
                if response.get("state") == "diagnostic-retry":
                    return relay_attempt(root, response)
                return 0
            if not supervisor.is_running():
                pending.unlink(missing_ok=True)
                return fallback(root, port)
            time.sleep(0.2)
        print("MC_STARTUP_APP_DIAGNOSTIC: supervisor did not answer; refusing duplicate launch.", file=sys.stderr, flush=True)
        return 1
    finally:
        pending.unlink(missing_ok=True)



def find_supervisor(root: Path, launcher_pid: int):
    """Use the current supervisor generation, including after self-restart."""
    state_path = root / "runtime" / "service_supervisor" / "state.json"
    deadline = time.monotonic() + 30
    while True:
        state = read_json(state_path)
        pid = (state.get("service") or {}).get("pid")
        if pid:
            process = live_process(pid)
            if process is not None and is_launch_process(process, root, "bootstrap"):
                return process
        # A live bootstrap without published state is still the owner. Never
        # race it by launching a standalone viewport.
        launcher = live_process(launcher_pid) if launcher_pid > 0 else None
        try:
            booting = launcher is not None and is_launch_process(launcher, root, "bootstrap")
        except psutil.NoSuchProcess:
            booting = False
        for process in psutil.process_iter():
            try:
                if is_launch_process(process, root, "bootstrap") and live_process(process.pid) is not None:
                    booting = True
                    break
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        if not booting:
            return None
        if time.monotonic() >= deadline:
            raise OSError("supervisor startup unverified; refusing CLI restart")
        time.sleep(0.2)


def is_standalone_app(process, root: Path) -> bool:
    if is_launch_process(process, root, "run"):
        return True
    args = process.cmdline()
    if "main_computer.cli" not in args or "viewport" not in args:
        return False
    # A manually started ``python -m main_computer.cli viewport`` can also
    # own this app. Verify its recorded PID and workspace before stopping it.
    if viewport_pid(root) != process.pid:
        return False
    if "--workspace" in args:
        try:
            return Path(args[args.index("--workspace") + 1]).resolve() == root
        except (IndexError, OSError):
            return False
    workspace = process.environ().get("MAIN_COMPUTER_WORKSPACE") or process.cwd()
    return Path(workspace).resolve() == root


def restart_standalone(root: Path, port: int) -> int:
    # No supervisor owns this installation. Stop only the verified app
    # processes; never invoke a full stop or kill an arbitrary port owner.
    matches = []
    for process in psutil.process_iter():
        try:
            if is_launch_process(process, root, "bootstrap"):
                raise OSError("supervisor appeared; rerun -cli")
            if live_process(process.pid) is not None and is_standalone_app(process, root):
                matches.append(process)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    for process in matches:
        try:
            if is_standalone_app(process, root):
                process.terminate()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(matches, timeout=10)
    if alive:
        raise OSError("previous CLI did not stop; refusing duplicate launch")
    return fallback(root, port)


def restart_cli(root: Path, port: int, launcher_pid: int = 0) -> int:
    supervisor = find_supervisor(root, launcher_pid)
    if supervisor is None:
        return restart_standalone(root, port)
    require_matching_secure_supervisor(supervisor, port)
    print("MC_STARTUP_APP_DIAGNOSTIC: restarting CLI only under the existing supervisor.", flush=True)
    # Use the existing restart protocol so a running supervisor loaded before
    # this patch can also restart the app. New supervisors return exact paths
    # atomically; older ones publish them in the next state snapshot.
    queued = enqueue_supervisor_action(root, action="restart", target="app", source="start_v2.bat -cli", parameters={"attach_cli": True, "supervisor_pid": supervisor.pid, "expires_at": time.time() + 60})
    pending = Path(queued["path"])
    processed = pending.parent.parent / "processed" / pending.name
    state_path = root / "runtime" / "service_supervisor" / "state.json"
    try:
        deadline = time.monotonic() + 60
        response = None
        while time.monotonic() < deadline:
            response = read_json(processed).get("result") or response
            if response is not None:
                if not response.get("ok"):
                    raise OSError(str(response.get("message") or "CLI restart failed"))
                if response.get("stdout") and response.get("stderr"):
                    return relay_attempt(root, response)
                state = read_json(state_path)
                app = (state.get("children") or {}).get("app") or {}
                if ((state.get("service") or {}).get("pid") == supervisor.pid
                        and app.get("pid") == response.get("pid")
                        and app.get("stdout") and app.get("stderr")):
                    return relay_attempt(root, app)
            if not supervisor.is_running():
                raise OSError("supervisor exited during CLI restart; rerun -cli")
            time.sleep(0.1)
        raise OSError("CLI restart or its output paths were not confirmed; refusing duplicate launch")
    finally:
        pending.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--launcher-pid", required=True, type=int)
    parser.add_argument("--restart-cli", action="store_true")
    args = parser.parse_args()
    try:
        if args.restart_cli:
            return restart_cli(args.root.resolve(), args.port, args.launcher_pid)
        return diagnose(args.root.resolve(), args.port, args.launcher_pid)
    except KeyboardInterrupt:
        return 130
    except (OSError, psutil.Error) as exc:
        print(f"MC_STARTUP_APP_DIAGNOSTIC: {exc}; refusing unverified retry.", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
