"""Explicitly installed CBMC release, run offline by immutable local image ID.

The upstream version tag is resolved on first install. Its registry digest and
local image ID are retained together; subsequent installs never refresh the tag.
Verification never pulls images or mounts the host repository.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import uuid

REPOSITORY = 'ghcr.io/diffblue/cbmc'
VERSION = '6.11.0'
RELEASE = REPOSITORY + ':' + VERSION
ROOT = Path(__file__).resolve().parents[2]
ID = re.compile(r'sha256:[0-9a-f]{64}')


class ContainerError(RuntimeError):
    pass


def pin_path(root=ROOT):
    return Path(root) / 'runtime' / 'state' / 'python3_to_bend2' / 'cbmc-image.json'


def call(docker, *args, timeout, source=None):
    result = subprocess.run([docker, *args], input=source, capture_output=True,
                            timeout=timeout, check=False)
    return subprocess.CompletedProcess(result.args, result.returncode,
                                       result.stdout.decode('utf-8', errors='replace'),
                                       result.stderr.decode('utf-8', errors='replace'))


def require_ok(result, action):
    if result.returncode:
        raise ContainerError(f'{action}: exit={result.returncode}: {result.stderr[-4000:]} {result.stdout[-1000:]}')
    return result.stdout


def validate(pin):
    if (not isinstance(pin, dict) or pin.get('release') != RELEASE or
            not isinstance(pin.get('image_id'), str) or not ID.fullmatch(pin['image_id']) or
            not isinstance(pin.get('registry_digest'), str) or
            not pin['registry_digest'].startswith(REPOSITORY + '@') or
            not ID.fullmatch(pin['registry_digest'].split('@', 1)[1])):
        raise ContainerError('Invalid CBMC image pin; explicit repair required')
    return pin


def inspect(docker, reference, timeout):
    raw = call(docker, 'image', 'inspect', reference, timeout=timeout)
    if raw.returncode:
        if re.search(r"No such (?:image|object)", raw.stderr, re.I):
            return None
        raise ContainerError(f"Docker image inspection failed: exit={raw.returncode}: {raw.stderr[-2000:]} {raw.stdout[-1000:]}")
    try:
        rows = json.loads(raw.stdout)
        if len(rows) != 1 or not isinstance(rows[0], dict):
            raise ValueError('unexpected inspect shape')
        row = rows[0]
        digests = [d for d in row.get('RepoDigests', []) if d.startswith(REPOSITORY + '@')]
        if len(digests) != 1 or row.get('Os') != 'linux':
            raise ValueError('expected one official Linux repository digest')
        return validate({'release': RELEASE, 'image_id': row['Id'], 'registry_digest': digests[0]})
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ContainerError('Invalid CBMC image inspection: ' + str(exc)) from exc


def load_pin(root=ROOT):
    path = pin_path(root)
    if not path.is_file():
        raise ContainerError('CBMC image not installed; run python -m tools.python3_to_bend2 install --cbmc-only')
    try:
        return validate(json.loads(path.read_text(encoding='utf-8')))
    except (ValueError, OSError) as exc:
        raise ContainerError('Cannot read CBMC image pin: ' + str(exc)) from exc


def prepare(docker, timeout, root=ROOT):
    """Only explicit install can pull. Do not persist before checker probes."""
    if pin_path(root).exists():
        pin = load_pin(root)
        if inspect(docker, pin['image_id'], timeout) is None:
            require_ok(call(docker, 'pull', pin['registry_digest'], timeout=timeout), 'restore pinned CBMC')
        require_local(docker, pin, timeout)
        return pin
    print('BEND_INSTALL pulling CBMC release', RELEASE, flush=True)
    require_ok(call(docker, 'pull', RELEASE, timeout=timeout), 'pull CBMC release')
    pin = inspect(docker, RELEASE, timeout)
    if pin is None:
        raise ContainerError('Pulled CBMC release not found')
    require_local(docker, pin, timeout)
    return pin


def require_local(docker, pin, timeout):
    if inspect(docker, validate(pin)['image_id'], timeout) != pin:
        raise ContainerError('Pinned CBMC image missing or identity changed; rerun explicit install')


def save_pin(pin, root=ROOT):
    path = pin_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if load_pin(root) != pin:
            raise ContainerError('Existing CBMC image pin differs; refusing replacement')
        return
    # Exclusive creation avoids replacing another concurrent install's pin.
    with path.open('x', encoding='utf-8') as stream:
        json.dump(validate(pin), stream, sort_keys=True, indent=2)
        stream.write('\n')


def run(docker, pin, script, timeout, source=None, *, memory_mb=4096, cpus=2.0):
    """Bound the solver in a disposable container; preserve the original error."""
    if type(memory_mb) is not int or memory_mb < 256 or not 0.1 <= cpus <= 64:
        raise ContainerError('Invalid CBMC resource limits')
    require_local(docker, pin, min(timeout, 30))
    name = 'py3-bend2-cbmc-' + uuid.uuid4().hex
    try:
        # No automatic removal until we can inspect the actual OOM flag.
        result = call(docker, 'run', '--name', name, '--pull=never',
                    '--label=py3-bend2.verification=cbmc',
                    '--network=none', '--read-only', '--cap-drop=ALL',
                    '--security-opt=no-new-privileges', '--user=65532:65532',
                    '--memory', f'{memory_mb}m', '--memory-swap', f'{memory_mb}m',
                    '--cpus', str(cpus), '--pids-limit=256',
                    '--tmpfs=/tmp:rw,exec,nosuid,nodev,size=512m,mode=1777',
                    '--workdir=/tmp', '--env=HOME=/tmp', '-i', '--entrypoint=/bin/sh',
                    pin['image_id'], '-c', script, 'cbmc-container', 'cbmc',
                    timeout=timeout, source=source)
        if result.returncode in (137, 143):
            try:
                state = call(docker, 'inspect', '--format', '{{.State.OOMKilled}}', name, timeout=10)
                oom = state.returncode == 0 and state.stdout.strip() == 'true'
            except (OSError, subprocess.SubprocessError):
                oom = False
            result.stderr += '\nCBMC_CONTAINER_OOM_KILLED' if oom else '\nCBMC_CONTAINER_TERMINATED'
        return result
    finally:
        active_error = sys.exc_info()[1]
        try:
            cleanup = call(docker, 'rm', '-f', name, timeout=15)
            if cleanup.returncode and 'No such container' not in cleanup.stderr:
                raise ContainerError('CBMC container cleanup failed: ' + cleanup.stderr[-2000:])
        except (OSError, subprocess.SubprocessError, ContainerError) as exc:
            detail = f'Cleanup of {name} failed: {exc}'
            if active_error is not None:
                active_error.add_note(detail)
            else:
                raise ContainerError(detail) from exc
