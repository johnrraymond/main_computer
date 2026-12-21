"""Freeze committed or working source into an independent release checkout and run existing gates there.

This is a source-isolation authority, not release evidence or approval. It does
not narrow any producer's dependency scope, copy historical receipts or deploy.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

SCHEMA = 'main-computer.frozen-release-source.v1'
RECEIPT = Path('runtime/reports/release-candidate/identity.json')
LOCK = RECEIPT.with_name('operation.lock')
INSTALLER = Path('scripts/windows/build-main-computer-nsis-installer.experimental-v7.ps1')
VERSION = '0.1.0'


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def environment():
    # Do not let the calling checkout's Git index or Python search path leak in.
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith('GIT_') and k.upper() not in
           {'PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP', 'VIRTUAL_ENV', '__PYVENV_LAUNCHER__'}}
    env['PYTHONNOUSERSITE'] = '1'
    env['GIT_TERMINAL_PROMPT'] = '0'
    return env


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), '-c', 'core.fsmonitor=false', *args],
                                   env=environment(), timeout=600).decode('utf-8', errors='replace').strip()


def git_root(root):
    root = Path(root).resolve(strict=True)
    require(Path(git(root, 'rev-parse', '--show-toplevel')).resolve() == root, 'NOT_GIT_ROOT')
    return root


def status(root):
    return git(root, 'status', '--porcelain=v1', '-z', '--untracked-files=all', '--ignore-submodules=none')


def source_state(root):
    # Require a normal complete checkout with its own Git directory, not a
    # linked worktree, shared object store, sparse checkout or hidden edits.
    require((root/'.git').is_dir() and not (root/'.git').is_symlink(), 'INDEPENDENT_GIT_DIRECTORY_REQUIRED')
    require(not (root/'.git/objects/info/alternates').exists(), 'SHARED_GIT_OBJECTS_NOT_ALLOWED')
    require(not status(root), 'CANDIDATE_GIT_DIRTY')
    require(git(root, 'rev-parse', '--abbrev-ref', 'HEAD') == 'HEAD', 'CANDIDATE_NOT_DETACHED')
    entries = git(root, 'ls-files', '-v', '-z').split('\0')
    require(all(not e or e.startswith('H ') for e in entries), 'CANDIDATE_INDEX_NOT_FULLY_TRACKED')
    staged = git(root, 'ls-files', '--stage', '-z').split('\0')
    require(not any(e.startswith('160000 ') for e in staged), 'SUBMODULE_INPUTS_REQUIRE_EXPLICIT_QUALIFICATION')
    return {'commit': git(root, 'rev-parse', 'HEAD'), 'tree': git(root, 'rev-parse', 'HEAD^{tree}')}


def snapshot(root):
    from tools.release_harness_source import PROCESS_TIMEOUT
    before = source_state(root)
    # Run the *candidate's* existing portable manifest authority, not the
    # development checkout's current implementation. Standard library only.
    code = ('import sys,json; sys.path.insert(0,sys.argv[1]); '
            'from tools.release_diagnosis import build_source_manifest,source_manifest_digest; '
            'm=build_source_manifest(sys.argv[1], progress=lambda msg: print("RELEASE_CANDIDATE MANIFEST "+msg, file=sys.stderr, flush=True)); '
            'print(json.dumps({"sha256":source_manifest_digest(m),"manifest":m}))')
    print(f'RELEASE_CANDIDATE MANIFEST root={root} process_timeout={PROCESS_TIMEOUT}s', flush=True)
    try:
        value = json.loads(subprocess.check_output([sys.executable, '-I', '-S', '-c', code, str(root)],
                                                    cwd=root, env=environment(), timeout=PROCESS_TIMEOUT))
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f'CANDIDATE_MANIFEST_PROCESS_TIMEOUT limit={PROCESS_TIMEOUT}s root={root}') from exc
    require(source_state(root) == before, 'CANDIDATE_CHANGED_DURING_SNAPSHOT')
    require(value['manifest']['file_count'] > 0, 'EMPTY_PORTABLE_MANIFEST')
    return {**before, 'portable_manifest_sha256': value['sha256'], 'portable_manifest': value['manifest']}


WORKING_SCHEMA = 'main-computer.working-release-capture.v1'
# Copying and verifying an entire working checkout is a different workload
# from the instrumentation witness. Keep its own bounded per-pass budget.
WORKING_SCAN_TIME_LIMIT = 900


def _git_bytes(root, *args, input=None):
    return subprocess.run(['git', '-C', str(root), '-c', 'core.fsmonitor=false', *args],
                          input=input, stdout=subprocess.PIPE, env=environment(),
                          timeout=600, check=True).stdout


def _working_paths(root):
    """Git-visible source, not staged blob contents or the whole local disk."""
    from tools.release_diagnosis import (is_manifest_excluded_directory,
        is_manifest_excluded_path, MANIFEST_EXCLUDED_FILE_NAMES, MANIFEST_EXCLUDED_FILE_SUFFIXES)
    flags = _git_bytes(root, 'ls-files', '-v', '-z').decode('utf-8').split('\0')
    require(all(not e or e.startswith('H ') for e in flags), 'WORKING_SOURCE_INDEX_NOT_FULLY_TRACKED')
    tracked = {}
    for entry in _git_bytes(root, 'ls-files', '--stage', '-z').decode('utf-8').split('\0'):
        if not entry:
            continue
        meta, name = entry.split('\t', 1)
        mode, _, stage = meta.split()
        require(stage == '0', 'WORKING_SOURCE_UNMERGED_INDEX')
        require(mode in ('100644', '100755'), 'WORKING_SOURCE_LINK_OR_SUBMODULE: '+name)
        tracked[name] = mode
    paths = dict(tracked)
    for name in _git_bytes(root, 'ls-files', '--others', '--exclude-standard', '-z').decode('utf-8').split('\0'):
        if not name or name in tracked:
            continue
        path = Path(name)
        website = path.parts[:2] == ('runtime', 'websites')
        if (is_manifest_excluded_path(path) or path.name in MANIFEST_EXCLUDED_FILE_NAMES
                or path.suffix.lower() in MANIFEST_EXCLUDED_FILE_SUFFIXES
                or any(is_manifest_excluded_directory(p, root)
                       for p in path.parents if p != Path('.') and not (website and p == Path('runtime')))):
            continue
        paths[name] = None
    folded = set()
    for name in paths:
        p = Path(name)
        require(not p.is_absolute() and not p.drive and all(part not in ('', '.', '..') for part in name.split('/'))
                and '\\' not in name and all(not any(c in '<>:"|?*' or ord(c) < 32 for c in part)
                                             and not part.endswith(('.', ' ')) for part in p.parts)
                and all(part.casefold() != '.git' for part in p.parts), 'INVALID_WORKING_SOURCE_PATH: '+name)
        require(name.casefold() not in folded, 'WORKING_SOURCE_CASE_COLLISION: '+name)
        folded.add(name.casefold())
        leaf = p.name.casefold()
        require(not (leaf in {'.env', 'local.secrets', 'worker_multisession_keys.json', 'ssh_password.local'}
                     or (leaf.startswith('.env.') and leaf != '.env.example')),
                'WORKING_SOURCE_LOCAL_CREDENTIAL_PATH: '+name)
    return paths


def working_inventory(root, destination=None):
    """Hash exact working bytes, optionally copying them into an empty checkout."""
    from tools.release_harness_source import (_safe_stat, _check_identity,
        MAX_BYTES, MAX_FILES)
    from contextlib import nullcontext
    start = last = time.monotonic()
    phase = 'COPY' if destination is not None else 'VERIFY'
    rows, total, parents, target_parents = [], 0, set(), set()

    def tick(name, *, force=False):
        nonlocal last
        now = time.monotonic()
        elapsed = now-start
        require(elapsed <= WORKING_SCAN_TIME_LIMIT,
                f'WORKING_SOURCE_SCAN_TIME_LIMIT phase={phase} '
                f'elapsed={elapsed:.1f}s limit={WORKING_SCAN_TIME_LIMIT}s '
                f'files={len(rows)} bytes={total} current={name}')
        if force or now-last >= 2:
            print(f'RELEASE_CANDIDATE CAPTURE phase={phase} files={len(rows)} '
                  f'bytes={total} elapsed={elapsed:.1f}s '
                  f'limit={WORKING_SCAN_TIME_LIMIT}s current={name}', flush=True)
            last = now

    tick('select-source', force=True)
    head = git(root, 'rev-parse', 'HEAD')
    paths = _working_paths(root)
    filemode = git(root, 'config', '--get', 'core.filemode') == 'true'
    require(len(paths) <= MAX_FILES, 'WORKING_SOURCE_FILE_LIMIT')
    tick('selected-source', force=True)
    for name, index_mode in sorted(paths.items()):
        relative = Path(name)
        path = root/relative
        tick(name)
        try:
            for parent in reversed(relative.parents):
                if parent not in parents:
                    _safe_stat(root/parent, directory=True)
                    parents.add(parent)
            st = _safe_stat(path)
        except FileNotFoundError:
            require(index_mode is not None, 'WORKING_SOURCE_CHANGED_DURING_CAPTURE: '+name)
            continue
        mode = ('100755' if st.st_mode & 0o100 else '100644') if filemode else (index_mode or '100644')
        require(total+st.st_size <= MAX_BYTES, 'WORKING_SOURCE_BYTE_LIMIT: '+name)
        digest, count = hashlib.sha256(), 0
        target = destination/relative if destination is not None else None
        if target is not None and target.parent not in target_parents:
            target.parent.mkdir(parents=True, exist_ok=True)
            target_parents.add(target.parent)
        with path.open('rb') as stream, (target.open('xb') if target is not None else nullcontext()) as out:
            opened = os.fstat(stream.fileno())
            _check_identity(st, opened, relative, 'capture-open', cross_api=True)
            for chunk in iter(lambda: stream.read(1024*1024), b''):
                count += len(chunk)
                require(count <= st.st_size and total+count <= MAX_BYTES,
                        'WORKING_SOURCE_CHANGED_DURING_CAPTURE: '+name)
                tick(name)
                digest.update(chunk)
                if out is not None:
                    out.write(chunk)
            _check_identity(opened, os.fstat(stream.fileno()), relative, 'capture-read')
        _check_identity(st, _safe_stat(path), relative, 'capture-path')
        require(count == st.st_size, 'WORKING_SOURCE_CHANGED_DURING_CAPTURE: '+name)
        if target is not None and os.name != 'nt':
            target.chmod(0o755 if mode == '100755' else 0o644)
        total += count
        rows.append({'path':name, 'bytes':count, 'sha256':digest.hexdigest(), 'mode':mode})
    require(rows, 'EMPTY_WORKING_SOURCE')
    tick('recheck-selection', force=True)
    require(git(root, 'rev-parse', 'HEAD') == head and _working_paths(root) == paths,
            'WORKING_SOURCE_SELECTION_CHANGED_DURING_CAPTURE')
    tick('complete', force=True)
    return {'base_commit':head, 'files':rows, 'file_count':len(rows), 'total_bytes':total}


def _verify_captured_files(root, capture, commit=None):
    require(capture.get('schema') == WORKING_SCHEMA, 'INVALID_WORKING_CAPTURE_IDENTITY')
    current = working_inventory(root)
    if commit is not None:
        require(current['base_commit'] == commit, 'CANDIDATE_COMMIT_CHANGED')
    require(all(current[k] == capture[k] for k in ('files', 'file_count', 'total_bytes')),
            'CANDIDATE_CAPTURED_SOURCE_CHANGED')


def create_working(source, destination):
    source = git_root(source)
    destination = Path(destination).expanduser().resolve()
    require(not destination.exists(), 'DESTINATION_ALREADY_EXISTS')
    require(source not in destination.parents and destination not in source.parents,
            'CANDIDATE_MUST_BE_OUTSIDE_DEVELOPMENT_TREE')
    destination.parent.mkdir(parents=True, exist_ok=True)
    lock = destination.with_name(destination.name + '.capture.lock')
    try:
        stream = lock.open('x', encoding='utf-8')
    except FileExistsError as exc:
        raise ValueError('CANDIDATE_CAPTURE_ALREADY_ACTIVE_OR_INTERRUPTED') from exc
    try:
        with stream:
            stream.write(str(os.getpid())+'\n')
        require(not destination.exists(), 'DESTINATION_ALREADY_EXISTS')
        # Failed capture must not poison the default candidate path. Only
        # the temporary directory owned by this operation is cleaned up.
        with tempfile.TemporaryDirectory(prefix='.mcrc-', dir=destination.parent) as temp:
            stage = Path(temp)/'source'
            stage.mkdir()
            print(f'RELEASE_CANDIDATE capturing working source into {destination}', flush=True)
            _build_working(source, stage, destination)
            require(not destination.exists(), 'DESTINATION_ALREADY_EXISTS')
            stage.rename(destination)
        return verify(destination)
    finally:
        lock.unlink()


def _build_working(source, destination, final_root):
    capture = working_inventory(source, destination)
    require(working_inventory(source) == capture, 'WORKING_SOURCE_CHANGED_DURING_CAPTURE')
    git(destination, 'init', '--quiet')
    git(destination, 'config', 'core.hooksPath', '.git/no-candidate-hooks')
    git(destination, 'add', '--force', '--all', '--', '.')
    for mode, flag in [('100755', '+x'), ('100644', '-x')]:
        names = [row['path'] for row in capture['files'] if row['mode'] == mode]
        if names:
            _git_bytes(destination, 'update-index', '--chmod='+flag, '-z', '--stdin',
                       input=('\0'.join(names)+'\0').encode('utf-8'))
    git(destination, '-c', 'user.name=Main Computer Release Harness',
        '-c', 'user.email=release-harness@example.invalid', '-c', 'commit.gpgSign=false',
        'commit', '--quiet', '-m', 'Frozen working source from '+capture['base_commit'])
    git(destination, 'checkout', '--quiet', '--detach', 'HEAD')
    capture = {'schema':WORKING_SCHEMA, **capture}
    _verify_captured_files(destination, capture)
    pinned = snapshot(destination)
    return _record_identity(destination, pinned, identity_root=final_root, working_capture=capture)


def create(source, destination, revision='HEAD'):
    source = git_root(source)
    destination = Path(destination).expanduser().resolve()
    require(not destination.exists(), 'DESTINATION_ALREADY_EXISTS')
    require(source not in destination.parents and destination not in source.parents,
            'CANDIDATE_MUST_BE_OUTSIDE_DEVELOPMENT_TREE')
    commit = git(source, 'rev-parse', '--verify', '--end-of-options', revision+'^{commit}')
    dirty = bool(status(source))
    destination.mkdir(parents=True, exist_ok=False)
    print(f'RELEASE_CANDIDATE creating {destination} commit={commit}', flush=True)
    if dirty:
        print('RELEASE_CANDIDATE development has uncommitted changes; only the selected commit will be copied', flush=True)
    # A fresh local shallow fetch copies objects, not working files, ignored
    # artifacts, repository configuration, hooks, remotes, or local secrets.
    # No shared object database/alternates; source history can advance or be GC'd.
    git(destination, 'init', '--quiet')
    git(destination, 'fetch', '--no-tags', '--depth=1', '--no-recurse-submodules', str(source), commit)
    git(destination, 'checkout', '--quiet', '--detach', commit)
    require(git_root(destination) == destination, 'WRONG_CANDIDATE_ROOT')
    pinned = snapshot(destination)
    require(pinned['commit'] == commit, 'CANDIDATE_COMMIT_MISMATCH')
    return _record_identity(destination, pinned)


def _record_identity(destination, pinned, *, identity_root=None, **extra):
    record = {'schema': SCHEMA, 'certification_evidence': False,
              'created_utc': datetime.now(timezone.utc).isoformat(),
              'root': str(identity_root or destination), **pinned, **extra}
    path = destination/RECEIPT
    path.parent.mkdir(parents=True, exist_ok=True)
    # Creation is one-shot; no refresh/rebaseline action for an existing candidate.
    with path.open('x', encoding='utf-8') as stream:
        json.dump(record, stream, indent=2, sort_keys=True)
        stream.write('\n')
    require(not status(destination), 'CANDIDATE_RECEIPT_NOT_IGNORED')
    if identity_root is None:
        verify(destination)
    return record


def verify(root):
    root = git_root(root)
    record = json.loads((root/RECEIPT).read_text(encoding='utf-8'))
    require(record.get('schema') == SCHEMA and record.get('certification_evidence') is False,
            'INVALID_CANDIDATE_IDENTITY')
    require(record.get('root') == str(root), 'CANDIDATE_ROOT_CHANGED')
    current = snapshot(root)
    require(current['commit'] == record['commit'] and current['tree'] == record['tree'], 'CANDIDATE_COMMIT_CHANGED')
    if (current['portable_manifest_sha256'] != record['portable_manifest_sha256'] or
            current['portable_manifest'] != record['portable_manifest']):
        old = {r['path']: r for r in record['portable_manifest']['files']}
        new = {r['path']: r for r in current['portable_manifest']['files']}
        changed = sorted(p for p in old.keys() | new.keys() if old.get(p) != new.get(p))
        raise ValueError(f'CANDIDATE_PORTABLE_SOURCE_CHANGED: {len(changed)} paths; {changed[:20]}')
    if 'working_capture' in record:
        _verify_captured_files(root, record['working_capture'], record['commit'])
    return record


@contextmanager
def operation_lock(root):
    path = root/LOCK
    try:
        stream = path.open('x', encoding='utf-8')
    except FileExistsError as exc:
        raise ValueError('CANDIDATE_OPERATION_ALREADY_ACTIVE_OR_INTERRUPTED') from exc
    try:
        with stream:
            stream.write(str(os.getpid())+'\n')
        yield
    finally:
        path.unlink()


def candidate_python(root):
    # A separate venv prevents an editable install or later pip upgrade in
    # the development venv from silently changing candidate execution.
    venv = root/'.venv'
    python = venv/('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    require(python.is_file() and (venv/'pyvenv.cfg').is_file(), 'CANDIDATE_VENV_REQUIRED')
    require(not venv.is_symlink() and not getattr(venv.lstat(), 'st_file_attributes', 0) & 0x400,
            'CANDIDATE_VENV_MUST_BE_LOCAL')
    env = environment()
    env['VIRTUAL_ENV'] = str(venv)
    env['PATH'] = str(python.parent) + os.pathsep + env.get('PATH', '')
    actual = subprocess.check_output([str(python), '-I', '-c', 'import sys; print(sys.prefix)'],
                                     cwd=root, env=env, timeout=30).decode().strip()
    require(Path(actual).resolve() == venv.resolve(), 'CANDIDATE_VENV_PREFIX_MISMATCH')
    cfg = (venv/'pyvenv.cfg').read_text(encoding='utf-8').lower()
    require('include-system-site-packages = true' not in cfg, 'CANDIDATE_VENV_SHARED_SITE_PACKAGES')
    return str(python), env


def _report_paths(root, operation):
    """Observe report outputs, not source inputs or certification evidence."""
    if operation == 'preflight':
        return [*(root/'release_reports').glob('rc-*.json'),
                *(root/'runtime/reports/release-preflight-diagnostics').glob('*/observations.json')]
    if operation == 'certify':
        base = root/'runtime/reports/release_acceptance'/VERSION
        return [base/'report.json', base/'review.template.json',
                *(base/'diagnostics').glob('*/campaign.json')]
    return []


def _report_state(root, operation):
    state = {}
    for path in _report_paths(root, operation):
        try:
            stat = path.stat()
            if path.is_file():
                state[path] = (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino)
        except FileNotFoundError:
            pass
    return state


def _print_operation_report(root, operation, before, code, error):
    """Print after verification. Never admit or alter the producer's receipts."""
    disposition = ('INTERRUPTED' if isinstance(error, KeyboardInterrupt) else
                   'BLOCKED' if error is not None else
                   'COMPLETED' if code == 0 else 'FAILED')
    print(f'RELEASE_HARNESS FINAL operation={operation} status={disposition} '
          f'exit={130 if isinstance(error, KeyboardInterrupt) else 2 if error is not None else code} root={root}', flush=True)
    if error is not None:
        print(f'RELEASE_HARNESS FINAL BLOCKER {error or type(error).__name__}', flush=True)
    after = _report_state(root, operation)
    changed = sorted(path for path, identity in after.items() if before.get(path) != identity)
    reports = [path for path in changed if path.parent == root/'release_reports' or path.name == 'report.json']
    diagnostics = [path for path in changed if path.name in ('observations.json', 'campaign.json')]
    for path in reports:
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            status = data.get('release_status', data.get('status', 'UNKNOWN'))
            print(f'RELEASE_HARNESS REPORT_STATUS {status}', flush=True)
            if operation == 'preflight':
                for step in data.get('preflight', {}).get('steps', []):
                    if step.get('ok') is not True:
                        print(f'RELEASE_HARNESS FAILED_STEP {step.get("name")} '
                              f'exit={step.get("returncode")} elapsed={step.get("elapsed_s")}s', flush=True)
            elif data.get('next_action'):
                print('RELEASE_HARNESS NEXT_ACTION ' + json.dumps(data['next_action']), flush=True)
        except (OSError, ValueError, TypeError, AttributeError):
            print(f'RELEASE_HARNESS REPORT_STATUS UNREADABLE {path}', flush=True)
    if error is not None:
        print('RELEASE_HARNESS FINAL reports are producer outputs; outer operation did not complete', flush=True)
    for path in diagnostics:
        # Prefer the actual completed detail over its initial checkpoint pointer.
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            if operation == 'preflight' and 'final_diagnostic' in data:
                target = Path(data['final_diagnostic'])
                if target in diagnostics:
                    continue
        except (OSError, ValueError, TypeError):
            pass
        print(f'RELEASE_HARNESS DIAGNOSTICS {path}', flush=True)
    for path in changed:
        if path.name == 'review.template.json':
            print(f'RELEASE_HARNESS REVIEW_TEMPLATE {path}', flush=True)
    if reports:
        for path in reports:
            print(f'Release report: {path}', flush=True)
    else:
        print('RELEASE_HARNESS NO_NEW_RELEASE_REPORT (existing reports not attributed to this operation)', flush=True)


@contextmanager
def operation_reporting(root, operation):
    """Observe only this locked invocation, including failed final verification."""
    try:
        before = _report_state(root, operation)
    except OSError as exc:
        before = None
        print(f'RELEASE_HARNESS REPORT_BASELINE_UNAVAILABLE {exc}', file=sys.stderr, flush=True)
    result = {'code': None}
    error = None
    try:
        yield result
    except BaseException as exc:
        error = exc
        raise
    finally:
        if operation in ('preflight', 'certify'):
            try:
                if before is None:
                    print('RELEASE_HARNESS REPORT_SUMMARY_UNAVAILABLE (report baseline unavailable)', flush=True)
                else:
                    _print_operation_report(root, operation, before, result['code'], error)
                    if error is not None:
                        # The public dispatcher need not repeat the blocker after the footer.
                        error.release_harness_footer_printed = True
            except (OSError, ValueError, TypeError) as exc:
                # Reporting must not change the original operation disposition.
                print(f'RELEASE_HARNESS REPORT_SUMMARY_UNAVAILABLE {exc}', file=sys.stderr, flush=True)


def run(root, operation, args=()):
    root = git_root(root)
    require((root/RECEIPT).is_file(), 'CANDIDATE_IDENTITY_REQUIRED')
    with operation_lock(root), operation_reporting(root, operation) as outcome:
        verify(root)
        python, env = candidate_python(root)
        if operation == 'preflight':
            command = [python, '-u', '-m', 'tools.release_diagnosis', '--write-report', *args]
        elif operation == 'certify':
            command = [python, '-u', '-c',
                       'from tools.release_acceptance import main; raise SystemExit(main())',
                       '--version', VERSION, '--certify', *args]
        elif operation == 'installer':
            require(os.name == 'nt', 'WINDOWS_INSTALLER_REQUIRES_WINDOWS')
            shell = shutil.which('powershell.exe', path=env['PATH'])
            require(shell and (root/INSTALLER).is_file(), 'WINDOWS_INSTALLER_TOOL_MISSING')
            # The existing builder defaults to a shared destructive stage
            # directory. Allocate a separate short stage for this invocation.
            with tempfile.TemporaryDirectory(prefix='mcrc-') as stage:
                command = [shell, '-NoProfile', '-File', str(root/INSTALLER), '-ReleaseCandidate',
                           '-StageRoot', str(Path(stage)/'stage'), *args]
                return execute(root, command, env)
        else:
            raise ValueError('UNKNOWN_CANDIDATE_OPERATION')
        outcome['code'] = execute(root, command, env)
        return outcome['code']


def execute(root, command, env):
    print(f'RELEASE_CANDIDATE executing from {root}: {command[3:] if len(command)>3 else command}', flush=True)
    try:
        result = subprocess.run(command, cwd=root, env=env, check=False)
    finally:
        # A failed command does not excuse source drift. The existing producer
        # retains its own in-run source checks and evidence admission rules.
        verify(root)
    print(f'RELEASE_CANDIDATE source unchanged; operation exit={result.returncode}', flush=True)
    return result.returncode


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    freeze = actions.add_parser('create')
    freeze.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[1])
    freeze.add_argument('--destination', type=Path, required=True)
    freeze.add_argument('--commit', default='HEAD')
    for name in ('verify', 'preflight', 'certify', 'installer'):
        sub = actions.add_parser(name)
        sub.add_argument('--root', type=Path, required=True)
        if name == 'preflight':
            sub.add_argument('--timeout', type=int, default=900)
        if name == 'certify':
            sub.add_argument('--report-only', action='store_true')
            sub.add_argument('--write-review-template', action='store_true')
            sub.add_argument('--dry-run', action='store_true')
            sub.add_argument('--authorize-testnet-org-signing', action='store_true')
            sub.add_argument('--approve-release')
            sub.add_argument('--reviewer')
    a = parser.parse_args(argv)
    try:
        if a.action == 'create':
            row = create(a.source, a.destination, a.commit)
        elif a.action == 'verify':
            row = verify(a.root)
        else:
            extra = []
            if a.action == 'preflight':
                require(a.timeout > 0, 'INVALID_TIMEOUT')
                extra = ['--timeout', str(a.timeout)]
            elif a.action == 'certify':
                for key in ('report_only', 'write_review_template', 'dry_run', 'authorize_testnet_org_signing',
                            'approve_release', 'reviewer'):
                    value = getattr(a, key)
                    if value:
                        extra.append('--'+key.replace('_', '-'))
                        if isinstance(value, str):
                            extra.append(value)
            return run(a.root, a.action, extra)
        print(f'RELEASE_CANDIDATE PINNED commit={row["commit"]} manifest={row["portable_manifest_sha256"]}')
        return 0
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f'RELEASE_CANDIDATE BLOCKED {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
