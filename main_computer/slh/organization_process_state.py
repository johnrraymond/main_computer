"""ORG-SLH process identity and registry shared by resident and controller."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import json
import math
import os
from pathlib import Path
import time
import tempfile

import psutil

PID_FILENAME = 'organization-service.pid'
SCHEMA = 'main-computer.slh-organization-process.v1'

# Scoped to the explicit command-line stop invocation: the in-process local
# controller and status probes do not emit diagnostics or change their behavior.
_STOP_IDENTITY_TRACE: ContextVar[list | None] = ContextVar('org_slh_identity_trace', default=None)


def _trace_identity(event: str, **fields) -> None:
    trace = _STOP_IDENTITY_TRACE.get()
    if trace is not None:
        trace.append({'event': event, 'at_unix': time.time(), **fields})


def _redact_argv(argv: list[str]) -> list[str]:
    # The known ORG-SLH arguments are paths and PIDs. Defend against future
    # additions containing credentials; logs should never contain secrets.
    result = []
    mask_next = False
    for item in argv:
        if mask_next:
            result.append('<redacted>')
            mask_next = False
        elif any(x in item.lower() for x in ('password', 'secret', 'token', 'api-key', 'authorization')):
            if '=' in item:
                result.append(item.split('=', 1)[0] + '=<redacted>')
            else:
                result.append(item)
                mask_next = True
        else:
            result.append(item)
    return result


def _write_identity_trace(state_dir: Path, error: str, trace: list[dict]) -> Path:
    # Stored alongside stop reports, never under the canonical identity file.
    # Use a collision-safe name and atomic write; do not mutate any PID record.
    state_dir = Path(state_dir).resolve()
    if (state_dir.name.lower() == 'slh' and state_dir.parent.name.lower() == 'state'
            and state_dir.parent.parent.name.lower() == 'runtime'):
        destination = state_dir.parent.parent / 'start_stop'
    else:
        # Disposable test directories must never write to a global location.
        destination = state_dir / 'identity_diagnostics'
    destination.mkdir(parents=True, exist_ok=True)
    output = destination / f'org-slh-identity-failure-{os.getpid()}-{time.time_ns()}.json'
    data = {
        'schema': 'main-computer.org-slh-identity-failure.v1',
        'failure_at_unix': time.time(),
        'state_dir': str(state_dir),
        'error': error,
        'trace': trace,
        'processes_terminated_by_diagnostic': 0,
    }
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', dir=destination, prefix='.org-slh-identity-',
                                         suffix='.tmp', encoding='utf-8', delete=False) as stream:
            tmp = Path(stream.name)
            json.dump(data, stream, indent=2, sort_keys=True)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, output)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return output


def _path(state_dir: Path) -> Path:
    return Path(state_dir).resolve() / PID_FILENAME


def _normal_path(value: str | Path) -> str:
    return os.path.normcase(str(Path(value).resolve()))


def read_record(state_dir: Path) -> dict | None:
    path = _path(state_dir)
    if path.is_symlink():
        raise RuntimeError('ORG-SLH PID record must not be a symlink')
    try:
        raw = path.read_text(encoding='utf-8')
    except FileNotFoundError:
        return None
    try:
        record = json.loads(raw)
        if (not isinstance(record, dict) or record.get('schema') != SCHEMA
                or type(record.get('pid')) is not int or record['pid'] <= 0
                or type(record.get('created')) not in (int, float)
                or not math.isfinite(record['created']) or record['created'] <= 0
                or type(record.get('parent_pid')) is not int or record['parent_pid'] <= 0
                or type(record.get('parent_created')) not in (int, float)
                or not math.isfinite(record['parent_created']) or record['parent_created'] <= 0
                or type(record.get('state_dir')) is not str
                or _normal_path(record['state_dir']) != _normal_path(state_dir)):
            raise ValueError('invalid PID record fields')
    except (ValueError, TypeError, KeyError) as exc:
        raise RuntimeError('ORG-SLH PID record is invalid; refusing unverified shutdown') from exc
    return record


def _belongs_to_org(proc: psutil.Process, state_dir: Path) -> bool:
    try:
        argv = proc.cmdline()
    except (psutil.NoSuchProcess, psutil.ZombieProcess) as exc:
        _trace_identity('cmdline-unavailable', exception=type(exc).__name__)
        return False
    except psutil.AccessDenied as exc:
        _trace_identity('cmdline-unavailable', exception=type(exc).__name__)
        raise RuntimeError('Cannot verify ORG-SLH command line') from exc
    _trace_identity('cmdline-observed', argv=_redact_argv(argv))
    # Windows can briefly expose an empty or partial argv for a live Python
    # interpreter. Such an observation is not evidence of a foreign process.
    # Raise the same retryable verification error as AccessDenied: the stop
    # helper rechecks PID, creation time and liveness before every retry.
    # A complete but foreign module/--state-dir remains a hard refusal.
    if not argv or len(argv) == 1:
        raise RuntimeError('Cannot verify ORG-SLH command line')
    for i, arg in enumerate(argv):
        if arg != '-m':
            continue
        if i + 1 == len(argv):
            raise RuntimeError('Cannot verify ORG-SLH command line')
        if argv[i + 1] != 'main_computer.slh.organization_service':
            return False
        for j in range(i + 2, len(argv)):
            if argv[j] == '--state-dir':
                if j + 1 == len(argv):
                    raise RuntimeError('Cannot verify ORG-SLH command line')
                return _normal_path(argv[j + 1]) == _normal_path(state_dir)
        # The correct module was observed but its state-dir argument was not.
        # Treat this as incomplete, never as a verified identity.
        raise RuntimeError('Cannot verify ORG-SLH command line')
    # A Python interpreter with only interpreter switches may not yet have an
    # observable '-m' argument. Other complete CLI shapes are foreign.
    if all(arg in ('-u', '-B', '-E', '-I', '-s', '-S', '-O', '-OO')
           for arg in argv[1:]):
        raise RuntimeError('Cannot verify ORG-SLH command line')
    return False


def _matching_process_with_verifier(record: dict, state_dir: Path, verifier) -> psutil.Process | None:
    try:
        proc = psutil.Process(record['pid'])
        # A recycled PID is not the recorded process, even if the new program
        # happens to have the same command line.
        observed_created = proc.create_time()
        _trace_identity('pid-created', pid=record['pid'],
                        record_created=record['created'], observed_created=observed_created,
                        state_dir=str(state_dir), record=record)
        if abs(observed_created - record['created']) > 0.05:
            return None
        if not proc.is_running() or proc.status() == psutil.STATUS_ZOMBIE:
            return None
        if not verifier(proc, state_dir):
            _trace_identity('identity-refused', pid=record['pid'])
            raise RuntimeError('ORG-SLH PID belongs to an unverified process; refusing termination')
        return proc
    except (psutil.NoSuchProcess, psutil.ZombieProcess):
        return None
    except psutil.AccessDenied as exc:
        raise RuntimeError('Cannot verify ORG-SLH process identity') from exc


def _matching_process(record: dict, state_dir: Path) -> psutil.Process | None:
    return _matching_process_with_verifier(record, state_dir, _belongs_to_org)


def _clear_if_unchanged(state_dir: Path, record: dict) -> None:
    # The old child must not erase the replacement child's PID record.
    if read_record(state_dir) == record:
        _path(state_dir).unlink(missing_ok=True)


def _write_record(state_dir: Path, record: dict) -> None:
    directory = _path(state_dir).parent
    directory.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', dir=directory, prefix='.organization-pid-',
                                         suffix='.tmp', encoding='utf-8', delete=False) as stream:
            tmp = Path(stream.name)
            if os.name == 'posix':
                os.fchmod(stream.fileno(), 0o600)
            json.dump(record, stream, sort_keys=True)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, _path(state_dir))
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


@contextmanager
def registered_process(state_dir: Path, *, parent_pid: int, parent_created: float):
    """Called by ORG-SLH itself after its parent and enabled policy are checked."""
    state_dir = Path(state_dir).resolve()
    previous = read_record(state_dir)
    if previous is not None:
        if _matching_process(previous, state_dir) is not None:
            raise RuntimeError('ORG-SLH already running according to PID record')
        _clear_if_unchanged(state_dir, previous)
    current = psutil.Process(os.getpid())
    record = {'schema': SCHEMA, 'pid': os.getpid(), 'created': current.create_time(),
              'parent_pid': parent_pid, 'parent_created': parent_created,
              'state_dir': str(state_dir)}
    _write_record(state_dir, record)
    try:
        yield record
    finally:
        _clear_if_unchanged(state_dir, record)


