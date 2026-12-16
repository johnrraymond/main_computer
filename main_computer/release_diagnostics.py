"""Local diagnostic artifacts only: never an evidence admission authority."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import traceback

_SECRET_NAME = re.compile(r'password|passwd|secret|token|api[_-]?key|private[_-]?key|credential', re.I)
_SECRET_ASSIGNMENT = re.compile(r'''(?i)(["']?\b(?:password|passwd|secret|[\w-]*token|[\w-]*api[_-]?key|private[_-]?key|credential)["']?\s*[:=]\s*)(?:"[^"\r\n]*"|'[^'\r\n]*'|[^\s,;\]}]+)''')
_AUTH = re.compile(r'(?i)(\b(?:Bearer|Basic)\s+)[A-Za-z0-9._~+/=-]+')
_URI_AUTH = re.compile(r'(://)[^/\s:@]+:[^/\s@]+@')
_PEM = re.compile(r'-----BEGIN [^-\r\n]*PRIVATE KEY-----.*?(?:-----END [^-\r\n]*PRIVATE KEY-----|\Z)', re.S)


def redact(text):
    """Best-effort masking; no environment dump or traceback locals."""
    value = str(text)
    for secret in sorted({v for k,v in os.environ.items() if _SECRET_NAME.search(k) and len(v)>=4}, key=len, reverse=True):
        value = value.replace(secret, '[REDACTED]')
    value = _PEM.sub('[REDACTED PRIVATE KEY]', value)
    value = _AUTH.sub(r'\1[REDACTED]', value)
    value = _URI_AUTH.sub(r'\1[REDACTED]@', value)
    return _SECRET_ASSIGNMENT.sub(r'\1[REDACTED]', value)


def sanitized(value):
    if isinstance(value, dict):
        return {k: ('[REDACTED]' if re.fullmatch(r'password|passwd|secret|token|access[_-]?token|refresh[_-]?token|api[_-]?key|private[_-]?key|credential|authorization', str(k), re.I) else sanitized(v)) for k,v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitized(v) for v in value]
    return redact(value) if isinstance(value, str) else value


def exception_detail(exc):
    return {'error_class': type(exc).__name__, 'error_message': redact(str(exc)),
            'traceback': redact(''.join(traceback.format_exception(type(exc), exc, exc.__traceback__)))}


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        try:
            json.dump(value, handle, indent=2, sort_keys=True)
            handle.write('\n'); handle.flush(); os.fsync(handle.fileno())
        except BaseException:
            handle.close(); tmp.unlink(missing_ok=True); raise
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def run_observed(argv, *, cwd, check, timeout, log_dir):
    """Stream and retain both streams; terminate the direct child on timeout/interruption.

    Logs are run-owned and flushed per line. A descendant retaining a pipe
    cannot hold the controller indefinitely. No shell or environment dump.
    """
    log_dir = Path(log_dir); log_dir.mkdir(parents=True, exist_ok=True)
    paths = [log_dir / name for name in ('stdout.log', 'stderr.log')]
    for path in paths:
        path.touch(exist_ok=False)
    proc = subprocess.Popen(argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding='utf-8', errors='replace', bufsize=1)
    errors = []
    stop = threading.Event()
    def pump(stream, path, console):
        private = False
        try:
            with path.open('a', encoding='utf-8') as log:
                for line in iter(stream.readline, ''):
                    if stop.is_set(): break
                    if '-----BEGIN ' in line and 'PRIVATE KEY-----' in line:
                        private = True
                    clean = '[REDACTED PRIVATE KEY]\n' if private else redact(line)
                    if private and '-----END ' in line and 'PRIVATE KEY-----' in line:
                        private = False
                    log.write(clean); log.flush()
                    try: print(clean, end='', file=console, flush=True)
                    except (OSError, UnicodeError, ValueError): pass
        except Exception as exc:
            errors.append(exception_detail(exc))
        finally:
            stream.close()
    threads = [threading.Thread(target=pump, args=(stream,path,console), daemon=True)
               for stream,path,console in zip((proc.stdout,proc.stderr),paths,(sys.stdout,sys.stderr))]
    for thread in threads: thread.start()
    try:
        code = proc.wait(timeout=timeout)
    except BaseException:
        if proc.poll() is None: proc.kill()
        proc.wait()
        raise
    finally:
        for thread in threads: thread.join(timeout=2)
        stop.set()
        if errors or any(thread.is_alive() for thread in threads):
            atomic_json(log_dir/'capture-warning.json', {'errors': errors, 'stream_incomplete': any(thread.is_alive() for thread in threads)})
    result = subprocess.CompletedProcess(argv, code)
    if check: result.check_returncode()
    return result
