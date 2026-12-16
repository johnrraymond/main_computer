"""State-aware local checkpoint CLI, sharing Revision Control's observation core.

Checkpoints are raw, external directory copies (including ignored files).
No Git mutation or remote publication is inferred from checkpoint state.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import sqlite3
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile


REHEARSALS = {'pull','push','merge','rebase','cherry-pick','reset','revert','inspect'}
COMMANDS = {'auto', 'snapshot', 'signal', 'status', 'guess-stop-words', 'pocket'} | REHEARSALS
WORDS = ('sopwith', 'stop', 'word', 'def', 'class', 'return', 'import', 'pull', 'push',
         'restore', 'snapshot', 'checkpoint', 'integer', 'float', 'number', 'change')


def default_source():
    cwd = Path.cwd().resolve()
    for candidate in (cwd, *cwd.parents):
        if (candidate / '.git').exists():
            return candidate
    if cwd == Path(__file__).resolve().parents[1]:
        return cwd
    raise ValueError('No repository found in current directory; specify the source explicitly.')


def emit(payload, as_json):
    if as_json:
        print(json.dumps(payload, ensure_ascii=True), flush=True)
    else:
        print(payload['event'] + ' ' + json.dumps({k:v for k,v in payload.items() if k != 'event'}, ensure_ascii=True), flush=True)


def progress(text, as_json):
    if not as_json:
        print(text, file=sys.stderr, flush=True)


def reparse(p):
    return bool(getattr(p.lstat(), 'st_file_attributes', 0) & 0x400)


def hash_file(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def inventory(root):
    """Byte-level inventory; directories and links are first-class entries."""
    result = {}
    def walk(directory):
        for path in sorted(directory.iterdir(), key=lambda p:p.name):
            rel = path.relative_to(root).as_posix()
            mode = path.lstat().st_mode
            if path.is_symlink():
                result[rel] = ('link', os.readlink(path))
            elif reparse(path):
                raise OSError(f'Unsupported reparse point: {rel}')
            elif stat.S_ISDIR(mode):
                result[rel] = ('directory', '')
                walk(path)
            elif stat.S_ISREG(mode):
                result[rel] = ('file', hash_file(path))
            else:
                raise OSError(f'Unsupported filesystem entry: {rel}')
    walk(root)
    return result


def literals(root, name, entry):
    if not entry or entry[0] != 'file':
        return [], []
    try:
        with (root / name).open('rb') as f:
            raw = f.read(256 * 1024 + 1)
        if len(raw) > 256 * 1024 or b'\0' in raw:
            return [], []
        text = raw.decode('utf-8')
    except (OSError, UnicodeError):
        return [], []
    numbers = list(dict.fromkeys(re.findall(r'(?<![\w.])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?![\w.])', text)))
    tokens = set(re.findall(r'\b\w+\b', text.lower()))
    return numbers, [w for w in WORDS if w in tokens]


def signals(source, checkpoint, before, after, as_json):
    count = 0
    for name in sorted(set(before) | set(after)):
        old, new = before.get(name), after.get(name)
        if old == new:
            continue
        if all(entry is None or entry[0] == 'directory' for entry in (old, new)):
            continue
        count += 1
        bnums, bw = literals(checkpoint, name, old)
        anums, aw = literals(source, name, new)
        emit({'event':'antigit.signal', 'path':name, 'action':'added' if old is None else 'deleted' if new is None else 'modified',
              'before_numeric_literals':bnums, 'after_numeric_literals':anums,
              'numeric_literals':anums if new else bnums, 'sopwith_stop_words':list(dict.fromkeys(bw+aw))}, as_json)
    emit({'event':'antigit.signal.summary','changed_files':count}, as_json)


def snapshot(source, checkpoint, as_json, *, emit_signal=False, auto=False):
    root = checkpoint.parent
    root.mkdir(parents=True, exist_ok=True)
    lock = root / (checkpoint.name + '.lock')
    backup = root / (checkpoint.name + '.previous')
    if checkpoint.is_symlink() or (checkpoint.exists() and reparse(checkpoint)) or backup.exists() or backup.is_symlink():
        raise OSError('Checkpoint requires manual recovery or is an indirect path; refusing replacement.')
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    stage = None
    issues = []
    try:
        if checkpoint.exists() and not checkpoint.is_dir():
            raise OSError('Checkpoint path is not a directory.')
        before = inventory(checkpoint) if checkpoint.exists() and (auto or emit_signal) else None
        if auto and before is not None:
            progress('Comparing raw repository state with checkpoint...', as_json)
            after = inventory(source)
            if before == after:
                emit({'event':'antigit.snapshot.unchanged','checkpoint_name':checkpoint.name,'changed_files':0}, as_json)
                return 0
        stage = Path(tempfile.mkdtemp(prefix=checkpoint.name + '.stage-', dir=root))
        progress(f'Capturing {source} -> {checkpoint}', as_json)
        def walk(src, dst):
            for item in sorted(src.iterdir(), key=lambda p:p.name):
                rel = item.relative_to(source).as_posix()
                target = dst / item.name
                operation = 'copy-file'
                try:
                    if item.is_symlink():
                        operation = 'copy-link'
                        target.symlink_to(os.readlink(item), target_is_directory=item.is_dir())
                    elif reparse(item):
                        raise OSError('Unsupported reparse point')
                    elif item.is_dir():
                        operation = 'copy-directory'
                        target.mkdir()
                        walk(item, target)
                    elif item.is_file():
                        if os.environ.get('ANTIGIT_TEST_FAIL_COPY_BASENAME') == item.name:
                            raise PermissionError('Injected copy failure')
                        shutil.copy2(item, target)
                    else:
                        raise OSError('Unsupported filesystem entry')
                    progress('Captured ' + rel, as_json)
                except OSError as exc:
                    if target.is_file() or target.is_symlink():
                        target.unlink()
                    issues.append({'path':rel,'operation':operation,'error_type':type(exc).__name__,'error':str(exc)})
                    progress('Skipped ' + rel + ': ' + str(exc), as_json)
        walk(source, stage)
        issues_path = root / (checkpoint.name + '.copy-issues.json')
        issues_path.write_text(json.dumps({'issues':issues}, indent=2), encoding='utf-8')
        # An incomplete new copy must never displace a previous checkpoint.
        if issues and checkpoint.exists():
            emit({'event':'antigit.snapshot.refused','skipped_entries':len(issues),'copy_issues_path':str(issues_path),'previous_preserved':True}, as_json)
            return 2
        if before is not None:
            signals(stage, checkpoint, before, inventory(stage), as_json)
        if checkpoint.exists():
            checkpoint.rename(backup)
        try:
            stage.rename(checkpoint)
            stage = None
        except BaseException:
            if backup.exists() and not checkpoint.exists():
                backup.rename(checkpoint)
            raise
        if backup.exists():
            shutil.rmtree(backup)
        emit({'event':'antigit.snapshot.created','checkpoint_name':checkpoint.name,'checkpoint_path':str(checkpoint),
              'writes_to_source':False,'uses_gitignore':False,'skipped_entries':len(issues),
              'copy_issues_path':str(issues_path),'complete':not issues,'atomic_source_snapshot':False}, as_json)
        return 0
    finally:
        if stage is not None and stage.exists():
            shutil.rmtree(stage)
        lock.unlink(missing_ok=True)


def observe(source, as_json, state_root=None):
    from main_computer.mcel_revision_ai_tool import observe_checkout, observe_registered
    from main_computer.revision_service import RevisionError, RevisionService
    try:
        if state_root is not None:
            # Explicit local selection of the app's existing registry, not enrollment.
            if not (state_root / 'registry.sqlite3').is_file():
                raise ValueError('Revision Control registry not found.')
            class ReadOnlyRegistry(RevisionService):
                @contextmanager
                def db(self, *, write=False):
                    if write:
                        raise ValueError('AntiGit cannot write the application registry.')
                    path = self.state_root / 'registry.sqlite3'
                    if any(Path(str(path)+suffix).exists() for suffix in ('-wal','-shm','-journal')):
                        raise ValueError('Active registry sidecars; read-only registry observation refused.')
                    # immutable prevents SQLite from creating journal/shared-memory files.
                    conn = sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1', uri=True)
                    conn.row_factory = sqlite3.Row
                    try:
                        yield conn
                    finally:
                        conn.close()
            service = ReadOnlyRegistry(state_root, [source], checkout_root=source)
            project = service.list().get('main_project')
            if not project:
                raise ValueError('Source is not enrolled in this Revision Control registry.')
            receipt = observe_registered(service, project['id'])
            # Local CLI does not inherit the server's configured write admission.
            receipt['project'].pop('write_scope_admitted', None)
        else:
            receipt = observe_checkout(source)
        emit({'event':'antigit.revision.observed', **receipt}, as_json)
    except (RevisionError, OSError, ValueError, sqlite3.Error) as exc:
        emit({'event':'antigit.revision.unavailable','reason':str(exc),'execution_authorized':False}, as_json)
        return False
    return True


def rehearsal_cli(argv, command):
    # REVCTRL-INT01: advisory calls do not create production replicas.
    if command in ('inspect', 'pull'):
        from main_computer.revision_service.advisory_cli import main as advise_cli
        return advise_cli(argv, command)
    parser = argparse.ArgumentParser(prog='antigit '+command, description='Rehearse only; never execute in production.', allow_abbrev=False)
    parser.add_argument('--source', type=Path, help='Repository checkout (default: current repository).')
    parser.add_argument('--pocket-root', type=Path)
    parser.add_argument('--json', action='store_true')
    args, native = parser.parse_known_args(argv)
    try:
        from main_computer.antigit_pull import rehearse
        from main_computer.revision_service import RevisionError
        if command == 'inspect' and native:
            raise ValueError('Unexpected inspection arguments.')
        # Compatibility with the original pull [source-directory] command.
        if command == 'pull' and args.source is None and len(native)==1 and native[0]!='origin' and Path(native[0]).is_dir():
            args.source, native = Path(native[0]), []
        source = (args.source or default_source()).resolve()
        try:
            receipt = rehearse(source, args.pocket_root or source.parent/'antigit-pockets', command, native)
        except RevisionError as exc:
            raise ValueError(str(exc)) from exc
        if args.json:
            emit(receipt, True)
        elif command == 'inspect':
            print('AntiGit: untracked file preservation inspection')
            print('Untracked files: '+str(len(receipt['untracked_files'])))
            for item in receipt['untracked_files']:
                print('  '+repr(item['path'])+' | add: '+('verified' if item['stage_verified'] else 'unverified')+' | stash and restore: '+('verified' if item['stash_roundtrip_verified'] else 'unverified'))
            print('Ignored files (not staged or stashed): '+str(len(receipt['ignored_files'])))
            for name in receipt['ignored_files']: print('  '+repr(name))
            print('Recommendation: '+receipt['recommendation'].replace('_',' '))
            if receipt['untracked_files']:
                print('To preserve selected files in Git, review them and run git add -- <path>.')
                print('To temporarily preserve all tracked changes and untracked files, review and run git stash push --include-untracked; restore with git stash apply --index.')
            print('Staging eligibility is not a decision to commit. Review files for secrets and generated content.')
            print('Revision state: '+receipt['revision_observation']['recommendation'].replace('_',' '))
            print('Production bytes unchanged. Pocket: '+receipt['pocket_path'])
        else:
            print('AntiGit '+command+' rehearsal: '+receipt['outcome'].replace('_',' '))
            if receipt['remote_oid']: print('Remote HEAD: '+receipt['remote_oid'])
            print('Local HEAD: '+receipt['before_head']+' -> '+receipt['after_head'])
            if receipt['history_rewritten']: print('WARNING: branch history rewritten')
            for ref in receipt['remote_history_rewritten']: print('WARNING: REMOTE HISTORY REPLACED: '+ref)
            for name in receipt['dirty_tracked_files_changed']: print('WARNING: EXISTING UNCOMMITTED FILE CHANGED: '+repr(name))
            if receipt['committed_changes']: print('Committed file changes:\n'+receipt['committed_changes'])
            for path in receipt['changed_worktree_files']: print('WORKTREE CHANGE: '+repr(path))
            for path in receipt['conflicts']: print('CONFLICT: '+repr(path))
            for path in receipt['untracked_or_ignored_overwrites']: print('LOCAL FILE OVERWRITTEN OR REMOVED: '+repr(path))
            if receipt['stash_changed']: print('WARNING: stash changed')
            for ref in sorted(receipt['remote_refs_before'].keys() | receipt['remote_refs_after'].keys()):
                before,after=receipt['remote_refs_before'].get(ref),receipt['remote_refs_after'].get(ref)
                if before!=after: print('POCKET REMOTE REF: '+ref+' '+str(before)+' -> '+str(after))
            if receipt['git_output']: print(receipt['git_output'].rstrip())
            print('Recommendation: '+receipt['recommendation'].replace('_',' '))
            print('Production bytes unchanged. No real '+command+' performed.')
            print('Pocket and full receipt: '+receipt['pocket_path'])
            print('Limitations: '+', '.join(receipt['limitations']))
        if command == 'inspect': return 1 if receipt['untracked_files'] else 0
        return 0 if receipt['recommendation'] in ('ordinary_pull_candidate','no_change_observed') else 1
    except (OSError,ValueError,subprocess.TimeoutExpired) as exc:
        print('AntiGit: '+str(exc),file=sys.stderr)
        return 2


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ('--json','--source','--pocket-root'):
        return rehearsal_cli(argv, 'inspect')
    if argv[0] in REHEARSALS:
        return rehearsal_cli(argv[1:],argv[0])
    parser = argparse.ArgumentParser(description='AntiGit: no arguments inspect untracked files; Git commands rehearse in external pockets; auto retains the checkpoint workflow.')
    parser.add_argument('command', choices=sorted(COMMANDS))
    parser.add_argument('arguments', nargs='*')
    parser.add_argument('--checkpoint-root', type=Path)
    parser.add_argument('--pocket-root', type=Path, help='External directory for disposable Git scenarios.')
    parser.add_argument('--revision-state-root', type=Path, help='Use the existing app registry for the exact source checkout.')
    parser.add_argument('--emit-signal', action='store_true')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    if args.command == 'guess-stop-words':
        words = list(dict.fromkeys((*WORDS[:3], *(w.lower() for w in args.arguments), *WORDS[3:])))
        emit({'event':'antigit.stop-words','sopwith_stop_words':words}, args.json)
        return 0
    try:
        if len(args.arguments) > 1:
            raise ValueError('Expected one source directory.')
        source = Path(args.arguments[0]).resolve() if args.arguments else default_source()
        if not source.is_dir() or source == source.parent:
            raise ValueError('Source must be an existing non-root directory.')
        root = (args.checkpoint_root or source.parent / 'checkpoint').resolve()
        if root == source or source in root.parents:
            raise ValueError('Checkpoint root must not be inside the source project.')
        checkpoint = root / ('antigit_' + source.name + '_checkpoint')
        if checkpoint.resolve() == source or checkpoint.resolve() in source.parents or source in checkpoint.resolve().parents:
            raise ValueError('Source and checkpoint must be disjoint.')
        if args.command == 'pocket':
            from main_computer.antigit_pocket import build_pocket
            from main_computer.revision_service import RevisionError
            from main_computer.revision_remote import RemoteError
            try:
                receipt = build_pocket(source, args.pocket_root or source.parent / 'antigit-pockets')
            except (RevisionError, RemoteError) as exc:
                raise ValueError(str(exc)) from exc
            emit(receipt, args.json)
            return 0
        if args.command in ('auto','status'):
            state_root = args.revision_state_root
            if state_root is None:
                candidate = Path(__file__).resolve().parents[1] / 'runtime' / 'revision-service'
                if (candidate / 'registry.sqlite3').is_file():
                    state_root = candidate
            observed = observe(source, args.json, state_root)
            if args.command == 'status':
                return 0 if observed else 2
        if args.command == 'signal':
            if not checkpoint.is_dir() or checkpoint.is_symlink() or reparse(checkpoint):
                raise ValueError('No direct external checkpoint exists; run snapshot first.')
            signals(source, checkpoint, inventory(checkpoint), inventory(source), args.json)
            return 0
        return snapshot(source, checkpoint, args.json, emit_signal=args.emit_signal, auto=args.command=='auto')
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f'AntiGit: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
