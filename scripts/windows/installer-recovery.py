"""Setup front end for the existing recovery CLI; no independent data mutation."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
import traceback
from uuid import uuid4

# -I excludes the launch directory and inherited PYTHONPATH. Use the source
# shipped by this Setup, not an older editable installation being reverted.
PACKAGE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PACKAGE))
from main_computer.bootstrap import data_recovery as R  # noqa: E402
from tools import install_backup, install_restore, install_rollback  # noqa: E402


def command(action, phase, root, mode, path):
    args = ['--root', str(root), '--mode', mode]
    if action == 'backup':
        return install_backup.main, args + ['--destination', str(path)] + (['--check'] if phase == 'preview' else [])
    if action in ('restore', 'portable'):
        # A new slot explicitly requests portable recovery. Otherwise infer
        # from the verified backup identity, never from user terminology.
        source = R.verify_backup(path).get('identity', {})
        target = R.identity(root)
        portable = action == 'portable' or not (source.get('mode') == target['mode'] and
                    source.get('instance') == target['instance'] and
                    R.same_path(source.get('root', ''), root))
        return install_restore.main, args + ['--backup', str(path)] + (['--portable'] if portable else []) + (['--apply'] if phase == 'apply' else [])
    if action == 'revert':
        return install_rollback.main, args + (['--apply'] if phase == 'apply' else [])
    raise ValueError('Unknown recovery action')


def fingerprint(root, mode, action, path):
    record = root / 'runtime/main-computer-install.json'
    def digest(p):
        R.check_ancestry(p)
        return hashlib.sha256(p.read_bytes()).hexdigest()
    return {'root': str(root), 'mode': mode, 'action': action,
            'path': str(path) if action != 'revert' else '',
            'install_record': digest(record),
            'upgrade_journal': digest(Path(R.read_json(record)['upgrade_journal'])) if action == 'revert' else None,
            'backup_manifest': digest(path / 'manifest.json') if action in ('restore','portable') else None}


def visible(line):
    # Never echo arbitrary subprocess command lines, paths, tokens or JSON.
    match = re.match(r'^MC ROLLBACK (BEGIN|PASS|FAILED|RUNNING|PROGRESS) stage=([a-z][a-z-]*)(?: elapsed=(\d+(?:\.\d+)?)s)?(?: completed=(\d+(?:/\d+)?))?', line)
    if match:
        status, stage, elapsed, count = match.groups()
        return f'{stage}: {status}' + (f' ({elapsed}s)' if elapsed else '') + (f' {count}' if count else '')
    match = re.match(r'^MC BACKUP ([a-z-]+) PASS files=(\d+)$', line)
    if match:
        return f'Backed up {match[1]}: {match[2]} files'
    match = re.match(r'^MC UPGRADE (state copied|directory ACLs copied)=(\d+/\d+)', line)
    if match:
        return f'{match[1]}: {match[2]}'
    match = re.match(r'^MC RESTORE ([a-z-]+) PASS(?: files=(\d+))?$', line)
    if match:
        return f'Restored {match[1]}' + (f': {match[2]} files' if match[2] else '')
    match = re.match(r'^MC READINESS (BEGIN|ATTEMPT|WAIT|RETRY|PASS|FAIL)(?: (\d+/\d+|native-verifier elapsed=\d+s))?', line)
    if match:
        return 'Installed readiness: ' + match[1] + (' ' + match[2] if match[2] else '')
    if line.startswith('Running command:'):
        return 'Running managed lifecycle subprocess'
    return None


class Progress:
    def __init__(self, log, emit):
        self.log, self.emit, self.pending = log, emit, ''
        self.lock = threading.RLock()

    def write(self, value):
        with self.lock:
            self.log.write(value)
            self.log.flush()
            self.pending += value
            while '\n' in self.pending:
                line, self.pending = self.pending.split('\n', 1)
                message = visible(line.strip())
                if message:
                    self.emit(message)
        return len(value)

    def flush(self):
        with self.lock:
            self.log.flush()


def show_result(emit, action, phase, result):
    if phase == 'preview':
        if action == 'revert':
            emit('Current build: ' + result['current_build'])
            emit('Target build: ' + result['target_build'])
            emit('Compatible user files retained; incompatible newer work preserved separately.')
        elif action == 'backup':
            emit('Destination: ' + result['destination'])
            for owner in result['owners']:
                if owner['exists']:
                    emit('Registered owner: ' + owner['owner'])
        else:
            emit('Backup: ' + result['backup'])
            emit('Restore mode: ' + ('portable documents and workbooks only' if result['portable'] else 'same installation'))
            emit('Restoration replaces selected data; displaced data is retained.')
            for owner in result['will_replace']:
                emit(f"{owner['owner']}: {owner['backup_files']} backup files")
        for item in result.get('exclusions', []):
            emit('Excluded: ' + item)
    elif action == 'backup':
        emit('Verified backup: ' + result['backup'])
    elif action == 'revert':
        emit('Restored build: ' + result['target_build'])
        emit('Deferred newer files: ' + str(len(result.get('deferred_user_files', []))))
    else:
        emit('User data restored by the registered recovery authority.')


def run(a):
    root = R.resolve_target(a.mode, a.root)
    path = Path(a.path).absolute() if a.path else None
    if a.action != 'revert' and (path is None or not Path(a.path).is_absolute()):
        raise RuntimeError('An absolute backup folder is required')
    # Per-invocation diagnostics live outside the replaceable install tree.
    logs = Path.home() / '.main-computer-tools' / 'setup-recovery'
    R.check_ancestry(logs)
    logs.mkdir(exist_ok=True)
    folder = R.private_dir(logs / uuid4().hex)
    previous = Path.cwd()
    def emit(message):
        print('MC SETUP RECOVERY ' + message, file=display, flush=True)
    display = sys.stdout
    emit(f'{a.action} {a.phase} for {a.mode}')
    emit('Diagnostics: ' + str(folder))
    # Validate the approval path before reading or writing it.
    R.check_ancestry(a.ticket)
    stamp = fingerprint(root, a.mode, a.action, path)
    if a.phase == 'preview':
        a.ticket.unlink(missing_ok=True)
    else:
        if R.read_json(a.ticket) != stamp:
            raise RuntimeError('The installation or backup changed after preview; reopen Setup.')
        a.ticket.unlink()  # single-use approval; apply performs its own preflight
    done = threading.Event()
    started = time.monotonic()
    def heartbeat():
        while not done.wait(10):
            emit(f'RUNNING {a.action} {a.phase} elapsed={int(time.monotonic()-started)}s')
    worker = threading.Thread(target=heartbeat, daemon=True)
    try:
        os.chdir(folder)
        with (folder / 'command.log').open('x', encoding='utf-8') as log:
            stream = Progress(log, emit)
            worker.start()
            try:
                main, args = command(a.action, a.phase, root, a.mode, path)
                with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
                    code = main(args)
            finally:
                done.set()
                worker.join()
        reports = list((folder / 'runtime/reports/install-recovery').glob('*.json'))
        if len(reports) != 1:
            raise RuntimeError('Recovery command did not publish exactly one report')
        report = R.read_json(reports[0])
        if code != 0 or report.get('status') != 'PASS':
            emit('FAIL; inspect the retained report and command.log.')
            return code or 1
        show_result(emit, a.action, a.phase, report['result'])
        if a.phase == 'preview':
            if fingerprint(root, a.mode, a.action, path) != stamp:
                raise RuntimeError('Installation or backup changed during preview')
            R.atomic_json(a.ticket, stamp)
        emit(f'{a.action} {a.phase} PASS')
        return 0
    except Exception:
        with (folder / 'command.log').open('a', encoding='utf-8') as log:
            traceback.print_exc(file=log)
        emit('FAIL; inspect the retained command.log.')
        return 1
    finally:
        os.chdir(previous)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--mode', choices=('debug','safe','unleashed'), required=True)
    p.add_argument('--action', choices=('backup','restore','portable','revert'), required=True)
    p.add_argument('--phase', choices=('preview','apply'), required=True)
    p.add_argument('--path', default='')
    p.add_argument('--ticket', type=lambda p: Path(p).absolute(), required=True)
    try:
        return run(p.parse_args(argv))
    except Exception as exc:
        print(f'MC SETUP RECOVERY FAIL: {type(exc).__name__}: {exc}', flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
