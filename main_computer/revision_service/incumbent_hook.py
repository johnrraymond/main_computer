"""Admission and execution of the existing Main Computer pre-commit hook.

This module is not a scanner. Only the audited, byte-identical incumbent hook
is executable; the repository cannot supply arbitrary shell commands. Its
existing local.secrets semantics remain unchanged.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat
import subprocess

from .service import fail

# Existing .githooks/pre-commit, normalized only for Git for Windows CRLF.
INCUMBENT_SHA256 = '55609d83f21aceb1998b2a42167a83928a579d8ee3e28299c8934c4fdf7373fe'
HOOK_TIMEOUT = 120


def refuse():
    fail('HOOK_POLICY_UNSUPPORTED', 'Only the incumbent Main Computer pre-commit hook is supported; inspect the configured Git hooks.', 422)


def direct(path, directory=False):
    try:
        st = path.lstat()
    except OSError:
        refuse()
    if (not (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode))
            or getattr(st, 'st_file_attributes', 0) & 0x400 or path.resolve() != path):
        refuse()


def hook_bytes(path):
    direct(path)
    try:
        with path.open('rb') as f:
            raw = f.read(16385).replace(b'\r\n', b'\n')
    except OSError:
        refuse()
    if hashlib.sha256(raw).hexdigest() != INCUMBENT_SHA256:
        refuse()
    return raw


def discover(service, root, *, admit=False):
    """Inspect the effective hooksPath, never execute during observation.

    The main source checkout also uses its shipped hook if ordinary Git has
    not yet been configured to point at it. No Git config is changed. Other
    repositories must explicitly configure/install the same incumbent hook.
    """
    default = root / '.git' / 'hooks'
    tracked = root / '.githooks'
    rc, raw = service.git.run(root, 'config', '-z', '--path', '--get', 'core.hooksPath',
                              global_config=True, allow=(0, 1))
    if rc == 0:
        if not admit or not raw.endswith(b'\0') or raw.count(b'\0') != 1:
            refuse()
        try:
            path = Path(os.fsdecode(raw[:-1]))
            if not path.is_absolute():
                path = root / path
            # Do not resolve an arbitrary configured directory into an allowed one.
            path = Path(os.path.abspath(path))
        except (ValueError, OSError):
            refuse()
        if path not in (default, tracked):
            refuse()
    else:
        path = default
    active = []
    if path.exists() or path.is_symlink():
        direct(path, directory=True)
        active = [p for p in path.iterdir() if not p.name.endswith('.sample')]
    if not active and rc == 1 and admit and root == service.checkout_root and root in service.production_paths:
        if tracked.exists() or tracked.is_symlink():
            direct(tracked, directory=True)
            path = tracked
            active = [p for p in path.iterdir() if not p.name.endswith('.sample')]
    if not active:
        if rc == 0:  # An explicit configuration must actually provide a hook.
            refuse()
        return None
    if not admit or len(active) != 1 or active[0].name != 'pre-commit':
        refuse()
    hook_bytes(active[0])
    return {'path': active[0].relative_to(root).as_posix(), 'sha256': INCUMBENT_SHA256}


def run(service, root, evidence, index, scratch_hooks):
    """Invoke Git's hook runner with the exact candidate index, no raw output.

    The checked copy avoids a script replacement race and CRLF shebang errors.
    HEAD, the real index and working files remain untouched by this hook.
    """
    if discover(service, root, admit=True) != evidence:
        fail('STALE_PLAN', 'Pre-commit hook configuration changed after review.', 412)
    if evidence is None:
        return {'state': 'not_configured'}
    path = root / evidence['path']
    script = hook_bytes(path)
    hook = scratch_hooks / 'pre-commit'
    hook.write_bytes(script)
    hook.chmod(0o700)
    secrets_present = (root / 'local.secrets').is_file()
    # The existing hook reads names line-by-line. Selected paths already reject
    # control characters, quotes and backslashes. Disable non-ASCII quoting so
    # git show :path sees the same literal UTF-8 filename as the candidate index.
    argv, env = service.git.command(root, ('-c', 'core.quotePath=false', 'hook', 'run', 'pre-commit'),
                                    index_path=index, hooks_path=scratch_hooks)
    try:
        result = subprocess.run(argv, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                shell=False, timeout=HOOK_TIMEOUT)
    except subprocess.TimeoutExpired:
        fail('PRE_COMMIT_TIMEOUT', 'The incumbent pre-commit hook did not complete; no revision was created.', 503)
    except OSError:
        fail('PRE_COMMIT_UNAVAILABLE', 'The incumbent pre-commit hook could not start.', 503)
    finally:
        # The ref writer must retain its original isolated empty hooks directory.
        hook.unlink(missing_ok=True)
    if result.returncode != 0:
        fail('PRE_COMMIT_REFUSED', 'The incumbent pre-commit hook refused the selected revision or could not execute.', 422)
    return {'state': 'passed', **evidence, 'secret_source_present': secrets_present}
