"""WS09B: cooperating process exclusion and recoverable website source commits.

A prepared journal is a durable intent to roll forward, not an acknowledgement.
Never replace a target whose bytes are neither the observed nor proposed bytes.
Only fixed source artifacts and admitted add-only image paths participate; no database or Docker rollback.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import uuid
import threading
import time

LOCK = threading.RLock()
_LOCAL = threading.local()
ARTIFACTS = frozenset(('index.html', 'style.css', 'script.js', 'builder.json',
                       'runtime.js', '.main-computer/runtime/page-runtime.json', 'site.json'))
MAX_JOURNAL = 48 * 1024 * 1024
MAX_ARTIFACT = 4 * 1024 * 1024
SITE = re.compile(r'[a-z0-9][a-z0-9-]{1,62}[a-z0-9]\Z')


class MutationRecoveryError(ValueError):
    pass


def admitted_artifact(name):
    from main_computer.website_assets import imported_path
    return name in ARTIFACTS or imported_path(name)


def validate_asset_entry(name, old, data):
    from main_computer.website_assets import validate_import
    if name not in ARTIFACTS:
        validate_import(name, data)
        if old not in (None, digest(data)):
            raise MutationRecoveryError('Imported image is add-only; replacement refused')


def linked(path):
    return path.is_symlink() or bool(getattr(path, 'is_junction', lambda: False)())


def safe_path(root, name):
    path = root / name
    for part in (path, *path.parents):
        if part == root.parent:
            break
        if linked(part):
            raise MutationRecoveryError(f'Indirect website mutation path refused: {name}')
    if path.resolve() != path.absolute() or (path.exists() and not path.is_file()):
        raise MutationRecoveryError(f'Unsafe website mutation path: {name}')
    return path


def sync_dir(path):
    # Windows has no portable directory fsync. File contents are flushed there;
    # power-loss durability of directory entries is not claimed.
    if os.name != 'nt':
        fd = os.open(path, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def atomic_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.parent / ('.ws09b-' + uuid.uuid4().hex + '.tmp')
    private = path.parent.name == '.website-mutations'
    fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_BINARY', 0), 0o600 if private else 0o666)
    try:
        with os.fdopen(fd, 'wb') as stream:
            if path.exists() and os.name != 'nt':
                os.fchmod(stream.fileno(), stat.S_IMODE(path.stat().st_mode))
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        sync_dir(path.parent)
    finally:
        temp.unlink(missing_ok=True)


def digest(data):
    return None if data is None else hashlib.sha256(data).hexdigest()


def read_bytes(path):
    if not path.exists():
        return None
    with path.open('rb') as stream:
        data = stream.read(MAX_ARTIFACT + 1)
    if len(data) > MAX_ARTIFACT:
        raise MutationRecoveryError('Website source transaction exceeds artifact budget')
    return data


def state_dir(root):
    folder = root / 'runtime' / '.website-mutations'
    if folder.resolve() != folder.absolute() or linked(folder):
        raise MutationRecoveryError('Indirect website mutation state directory refused')
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def recover(root, journal):
    try:
        if linked(journal) or journal.stat().st_size > MAX_JOURNAL:
            raise ValueError('unsafe journal')
        record = json.loads(journal.read_bytes())
        site = record['site']
        if record['version'] != 1 or not SITE.fullmatch(site) or journal.name != site + '.json':
            raise ValueError('invalid journal identity')
        site_root = root / 'runtime' / 'websites' / site
        if not site_root.is_dir() or site_root.resolve() != site_root.absolute():
            raise ValueError('unsafe or missing site')
        entries = record['entries']
        if not isinstance(entries, dict) or not entries or not all(admitted_artifact(name) for name in entries):
            raise ValueError('invalid artifact set')
        work = []
        from main_computer.website_assets import MAX_COUNT, MAX_TOTAL
        asset_bytes = asset_count = 0
        # Validate the entire journal and every current target before writing.
        for name, entry in entries.items():
            target = safe_path(site_root, name)
            after = base64.b64decode(entry['data'], validate=True)
            old, new = entry['before'], entry['after']
            if (old is not None and not re.fullmatch(r'[a-f0-9]{64}', old)) or len(after) > MAX_ARTIFACT or digest(after) != new:
                raise ValueError('invalid artifact evidence')
            validate_asset_entry(name, old, after)
            if name not in ARTIFACTS:
                asset_count += 1; asset_bytes += len(after)
                if asset_count > MAX_COUNT or asset_bytes > MAX_TOTAL:
                    raise ValueError("Imported image transaction budget exceeded")
            observed = digest(read_bytes(target))
            if observed not in (old, new):
                raise MutationRecoveryError(f'Website recovery blocked: {site}/{name} has unexpected bytes; preserve journal and inspect.')
            work.append((target, old, new, after))
        for target, old, new, after in work:
            observed = digest(read_bytes(target))
            if observed == new:
                continue
            if observed != old:
                raise MutationRecoveryError(f'Website recovery blocked: {target.name} changed during recovery')
            atomic_bytes(target, after)
        if any(digest(read_bytes(target)) != new for target, _, new, _ in work):
            raise MutationRecoveryError('Website source transaction final verification failed; preserve journal.')
        journal.unlink()
        sync_dir(journal.parent)
    except MutationRecoveryError:
        raise
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise MutationRecoveryError(f'Website recovery incomplete: {journal.name}; preserve journal and inspect: {exc}') from exc


def commit(root, site, changes):
    root = Path(root).resolve()
    if root not in getattr(_LOCAL, 'held', {}):
        raise MutationRecoveryError('Website transaction requires mutation authority')
    if not SITE.fullmatch(site) or not changes or not all(admitted_artifact(name) for name in changes):
        raise MutationRecoveryError('Invalid website transaction artifact set')
    site_root = root / 'runtime' / 'websites' / site
    if not site_root.is_dir() or site_root.resolve() != site_root.absolute():
        raise MutationRecoveryError('Unsafe website transaction root')
    from main_computer.website_assets import MAX_COUNT, MAX_TOTAL
    imported = [v for k, v in changes.items() if k not in ARTIFACTS]
    if len(imported) > MAX_COUNT or any(not isinstance(v, bytes) for v in imported) or sum(map(len, imported)) > MAX_TOTAL:
        raise MutationRecoveryError("Imported image transaction budget exceeded")
    entries = {}
    for name, data in changes.items():
        if not isinstance(data, bytes) or len(data) > MAX_ARTIFACT:
            raise MutationRecoveryError('Website source transaction exceeds artifact budget')
        before = read_bytes(safe_path(site_root, name))
        validate_asset_entry(name, digest(before), data)
        if before != data:
            entries[name] = {'before': digest(before), 'after': digest(data), 'data': base64.b64encode(data).decode('ascii')}
    if not entries:
        return
    journal = state_dir(root) / (site + '.json')
    if journal.exists() or linked(journal):
        raise MutationRecoveryError('Outstanding website transaction must be recovered first')
    data = json.dumps({'version': 1, 'site': site, 'entries': entries}, separators=(',', ':')).encode('utf-8')
    if len(data) > MAX_JOURNAL:
        raise MutationRecoveryError('Website transaction exceeds journal budget')
    atomic_bytes(journal, data)
    recover(root, journal)


@contextmanager
def authority(repo_root):
    """One reentrant lock per process and one OS advisory lock per repository.

    All participating readers and writers acquire this before touching sites.
    OS releases the lock after process death. Lock file is never removed.
    """
    root = Path(repo_root).resolve()
    with LOCK:
        held = getattr(_LOCAL, 'held', None)
        if held is None:
            held = _LOCAL.held = {}
        if root in held:
            yield
            return
        folder = state_dir(root)
        lock = folder / 'authority.lock'
        if linked(lock):
            raise MutationRecoveryError('Indirect website lock refused')
        with lock.open('a+b') as stream:
            if os.name == 'nt':
                import msvcrt
                stream.seek(0, os.SEEK_END)
                if stream.tell() == 0:
                    stream.write(b'\0'); stream.flush()
                deadline = time.monotonic() + 300
                while True:
                    stream.seek(0)
                    try:
                        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise MutationRecoveryError('Website authority busy; retry later')
                        time.sleep(.05)
            else:
                import fcntl
                deadline = time.monotonic() + 300
                while True:
                    try:
                        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        if time.monotonic() >= deadline:
                            raise MutationRecoveryError('Website authority busy; retry later')
                        time.sleep(.05)
            held[root] = stream
            try:
                for journal in sorted(folder.glob('*.json')):
                    recover(root, journal)
                yield
            finally:
                del held[root]
                if os.name == 'nt':
                    stream.seek(0); msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
