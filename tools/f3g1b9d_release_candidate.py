"""Freeze committed source into an independent release checkout and run existing gates there.

This is a source-isolation authority, not release evidence or approval. It does
not narrow any producer's dependency scope, copy historical receipts or deploy.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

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
    before = source_state(root)
    # Run the *candidate's* existing portable manifest authority, not the
    # development checkout's current implementation. Standard library only.
    code = ('import sys,json; sys.path.insert(0,sys.argv[1]); '
            'from tools.release_diagnosis import build_source_manifest,source_manifest_digest; '
            'm=build_source_manifest(sys.argv[1]); '
            'print(json.dumps({"sha256":source_manifest_digest(m),"manifest":m}))')
    value = json.loads(subprocess.check_output([sys.executable, '-I', '-S', '-c', code, str(root)],
                                                cwd=root, env=environment(), timeout=180))
    require(source_state(root) == before, 'CANDIDATE_CHANGED_DURING_SNAPSHOT')
    require(value['manifest']['file_count'] > 0, 'EMPTY_PORTABLE_MANIFEST')
    return {**before, 'portable_manifest_sha256': value['sha256'], 'portable_manifest': value['manifest']}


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
    record = {'schema': SCHEMA, 'certification_evidence': False,
              'created_utc': datetime.now(timezone.utc).isoformat(),
              'root': str(destination), **pinned}
    path = destination/RECEIPT
    path.parent.mkdir(parents=True, exist_ok=True)
    # Creation is one-shot; no refresh/rebaseline action for an existing candidate.
    with path.open('x', encoding='utf-8') as stream:
        json.dump(record, stream, indent=2, sort_keys=True)
        stream.write('\n')
    require(not status(destination), 'CANDIDATE_RECEIPT_NOT_IGNORED')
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


def run(root, operation, args=()):
    root = git_root(root)
    require((root/RECEIPT).is_file(), 'CANDIDATE_IDENTITY_REQUIRED')
    with operation_lock(root):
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
        return execute(root, command, env)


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
