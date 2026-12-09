"""Offline, install-local data recovery. External authorities are never rewound.

The same core is called by the permanent CLI and by disposable acceptance tests.
A backup is a private directory, not a portable encrypted archive or a software
image. The shared installer lock protects the pre-start restore transaction.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import shutil
import sqlite3
from uuid import uuid4

from .installed_verification import verify_installed
from .install_root import install_archive_root, managed_installs_root, is_managed_install_root
from .upgrade import (atomic_json, check_ancestry, read_json, sha, plain,
                      old_inventory, installer_pid_alive, _replacement_activity, PENDING,
                      stop_selected_installation, require_replacement_stopped)
from main_computer.gateway_domains import installed_mode, same_path
from main_computer import navigation_receipt_migrations as navigation

LEGACY_SCHEMA = 'mc.install-data-backup.v1'
SCHEMA = 'mc.install-data-backup.v2'
JOURNAL = 'mc.install-data-recovery.v1'


@dataclass(frozen=True)
class Owner:
    name: str
    path: str
    policy: str  # portable, same-install, receipts, witness-only


OWNERS = (
    Owner('document-drafts', 'runtime/document_editor_drafts', 'portable'),
    Owner('candidate-documents', 'runtime/mcel_document_candidate_drafts', 'portable'),
    Owner('workbooks', 'runtime/onlyoffice/workbooks', 'portable'),
    Owner('documents', 'documents', 'portable'),
    Owner('spreadsheets', 'spreadsheets', 'portable'),
    Owner('runtime-config', 'runtime/main-computer-runtime.json', 'same-install'),
    Owner('legacy-revisions', 'revision_control', 'witness-only'),
    Owner('revision-service', 'runtime/revision-service', 'witness-only'),
    Owner('navigation-receipts', 'runtime/mcel_navigation_receipts', 'receipts'),
    Owner('requester-spend', 'runtime/requester_spend.sqlite3', 'witness-only'),
    Owner('installation-state', 'runtime/state', 'witness-only'),
    Owner('local-identity', '.main_computer', 'witness-only'),
    Owner('legacy-worker-keys', 'worker_multisession_keys.json', 'witness-only'),
    Owner('local-settings-and-repo-links', '.main-computer', 'witness-only'),
)
BY_NAME = {o.name: o for o in OWNERS}
# Witness-only owners were never restored. Do not copy them into new backups.
BACKUP_OWNERS = tuple(o for o in OWNERS if o.policy != 'witness-only')
BACKUP_NAMES = {o.name for o in BACKUP_OWNERS}
EXCLUSIONS = [
    'Shared Windows user-profile Identity, Worker, SLHApp and wallet/enrollment stores',
    'Gateway TLS, authentication authority and machine-bound credentials',
    'External instance state, executor/WSL storage and Python environments',
    'Docker volumes, Gitea repositories, external document libraries and websites',
    'Remote SLH/SEH, blockchain and other financial authorities',
    'Unregistered local paths; installed software, caches, logs and generated process state',
    'Local identity, revision service, legacy revision trees, repository links, requester spend and installation state (retained in place, not copied into new backups)',
]


def now():
    return datetime.now(timezone.utc).isoformat()


def private_file(path):
    check_ancestry(path)
    if os.name == 'nt':
        from main_computer.auth_bootstrap import _sid
        from main_computer.auth_windows_acl import protect_private_file
        protect_private_file(path, _sid())
    else:
        path.chmod(0o600)


def private_dir(path):
    check_ancestry(path)
    if os.name == 'nt':
        from main_computer.auth_bootstrap import _sid
        from main_computer.auth_windows_acl import create_private_directory
        create_private_directory(path, _sid())
    else:
        path.mkdir(mode=0o700, parents=False, exist_ok=False)
        path.chmod(0o700)
    return path


def require_private_dir(path):
    check_ancestry(path)
    if not path.is_dir():
        raise RuntimeError(f'RECOVERY_PRIVATE_DIRECTORY_REQUIRED: {path}')
    if os.name == 'nt':
        from main_computer.auth_bootstrap import _sid
        from main_computer.auth_windows_acl import already_private
        if not already_private(path, _sid(), directory=True):
            raise RuntimeError(f'RECOVERY_BACKUP_ACL_NOT_PRIVATE: {path}')
    elif path.stat().st_mode & 0o077:
        raise RuntimeError(f'RECOVERY_BACKUP_PERMISSIONS_NOT_PRIVATE: {path}')


def safe_relative(rel):
    if not isinstance(rel, str) or not rel or '\\' in rel or ':' in rel or rel.startswith('/'):
        raise RuntimeError('RECOVERY_INVALID_RELATIVE_PATH')
    for part in rel.split('/'):
        if (part in ('', '.', '..') or part.endswith((' ', '.')) or
                re.search(r'[<>"|?*\x00-\x1f]', part) or
                part.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1,10)), *(f'LPT{i}' for i in range(1,10))}):
            raise RuntimeError(f'RECOVERY_INVALID_PATH_COMPONENT: {part}')
    return rel


def identity(root):
    check_ancestry(root)
    for rel in ('runtime/main-computer-install.json', 'runtime/start_stop/main-computer-launcher.json'):
        check_ancestry(root / rel)
    mode = installed_mode(root)
    if not mode:
        raise RuntimeError('RECOVERY_INSTALLED_TARGET_REQUIRED')
    record = read_json(root / 'runtime/main-computer-install.json')
    instance = record.get('instance_name')
    if not isinstance(instance, str) or not instance:
        raise RuntimeError('RECOVERY_INSTANCE_IDENTITY_MISSING')
    return {'root': str(root.resolve()), 'mode': mode, 'instance': instance}


def resolve_target(mode=None, root=None):
    if root is not None:
        root = Path(root).absolute()
        check_ancestry(root)
        if not is_managed_install_root(root):
            raise RuntimeError('RECOVERY_MANAGED_TARGET_REQUIRED')
        result = identity(root)
        if mode and result['mode'] != mode:
            raise RuntimeError('RECOVERY_MODE_MISMATCH')
        return root.resolve()
    base = managed_installs_root()
    check_ancestry(base)
    matches = []
    if base.is_dir():
        for p in base.iterdir():
            if p.name.startswith('.') or not p.is_dir():
                continue
            if (p / 'runtime/main-computer-install.json').is_file():
                if identity(p)['mode'] == mode:
                    matches.append(p)
    if len(matches) != 1:
        raise RuntimeError(f'RECOVERY_SELECT_EXACT_ROOT: mode={mode} matches={matches}')
    return matches[0].resolve()


def verify_sqlite(path):
    # Cold SQLite snapshots only. Immutable read avoids creating sidecars or
    # silently discarding a WAL. Refuse even empty sidecars until owner closes.
    for suffix in ('-wal', '-shm', '-journal'):
        if path.with_name(path.name + suffix).exists():
            raise RuntimeError(f'RECOVERY_SQLITE_NOT_QUIESCENT: {path}')
    with path.open('rb') as f:
        magic = f.read(16)
    if magic != b'SQLite format 3\x00':
        if path.suffix.lower() in ('.sqlite', '.sqlite3', '.db'):
            raise RuntimeError(f'RECOVERY_INVALID_SQLITE: {path}')
        return
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        result = db.execute('PRAGMA integrity_check').fetchall()
        if result != [('ok',)]:
            raise RuntimeError(f'RECOVERY_SQLITE_INTEGRITY_FAILED: {path}')


def inventory(path, *, validate_db=False):
    check_ancestry(path)
    if not path.exists():
        return {'kind': 'absent', 'files': {}, 'dirs': []}
    plain(path)
    seen = set()
    files, dirs = {}, []
    def item(p, rel):
        plain(p)
        if rel != '.':
            safe_relative(rel)
        if rel.casefold() in seen:
            raise RuntimeError(f'RECOVERY_CASE_COLLISION: {p}')
        seen.add(rel.casefold())
        if p.is_dir():
            dirs.append(rel)
            for c in sorted(p.iterdir(), key=lambda x: x.name.casefold()):
                item(c, c.relative_to(path).as_posix())
        else:
            if p.stat().st_nlink != 1:
                raise RuntimeError(f'RECOVERY_HARDLINK_REFUSED: {p}')
            if p.name.endswith(('-wal', '-shm', '-journal')):
                raise RuntimeError(f'RECOVERY_SQLITE_SIDECAR_PRESENT: {p}')
            if validate_db:
                verify_sqlite(p)
            files[rel] = {'sha256': sha(p), 'bytes': p.stat().st_size}
    item(path, '.')
    return {'kind': 'directory' if path.is_dir() else 'file', 'files': files, 'dirs': sorted(dirs)}


def snapshot(source, dest, expected):
    if expected['kind'] == 'absent':
        return
    check_ancestry(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if expected['kind'] == 'file':
        if dest.exists():
            raise RuntimeError('RECOVERY_DESTINATION_EXISTS')
        shutil.copyfile(source, dest)
        private_file(dest)
    else:
        private_dir(dest)
        for rel in expected['dirs']:
            if rel != '.':
                (dest / safe_relative(rel)).mkdir(parents=True, exist_ok=True)
        for rel in expected['files']:
            shutil.copyfile(source / safe_relative(rel), dest / rel)
    if inventory(dest, validate_db=True) != expected:
        raise RuntimeError(f'RECOVERY_COPY_MISMATCH: {source}')


def read_owners(root, owners=OWNERS):
    # Refuse a configured nondefault workbook location rather than certify an
    # empty default directory as the user's backup. External library ownership
    # is deliberately a separate capability.
    configured = os.getenv('MAIN_COMPUTER_ONLYOFFICE_STORAGE_ROOT')
    if configured:
        p = Path(configured)
        p = p if p.is_absolute() else root / p
        if not same_path(p, root / BY_NAME['workbooks'].path):
            raise RuntimeError(f'RECOVERY_EXTERNAL_WORKBOOK_LIBRARY_UNSUPPORTED: {p}')
    return {o.name: inventory(root / o.path, validate_db=True) for o in owners}


def verify_backup(backup):
    backup = Path(backup).absolute()
    require_private_dir(backup)
    path = backup / 'manifest.json'
    check_ancestry(path)
    if not path.is_file() or path.stat().st_nlink != 1:
        raise RuntimeError('RECOVERY_BACKUP_MANIFEST_NOT_REGULAR')
    if set(p.name for p in backup.iterdir()) != {'data','manifest.json'}:
        raise RuntimeError('RECOVERY_UNKNOWN_BACKUP_CONTENT')
    report = read_json(path)
    expected_names = {LEGACY_SCHEMA: set(BY_NAME), SCHEMA: BACKUP_NAMES}.get(report.get('schema'))
    if (expected_names is None or report.get('status') != 'PASS' or
            report.get('financial_replay') is not False or
            not re.fullmatch('[0-9a-f]{32}', str(report.get('id'))) or
            backup.name != 'backup-' + report['id'] or
            set(report.get('owners', {})) != expected_names):
        raise RuntimeError('RECOVERY_INVALID_OR_INCOMPLETE_BACKUP')
    payload = backup / 'data'
    check_ancestry(payload)
    if not payload.is_dir() or {p.name for p in payload.iterdir()} - expected_names:
        raise RuntimeError('RECOVERY_UNKNOWN_BACKUP_PAYLOAD')
    for name, expected in report['owners'].items():
        if inventory(payload / name, validate_db=True) != expected:
            raise RuntimeError(f'RECOVERY_BACKUP_HASH_OR_INVENTORY_MISMATCH: {name}')
    return report


def receipt_rows(path, *, current=True):
    if not path.exists():
        return {}
    result = {}
    for scope in sorted(path.iterdir()):
        check_ancestry(scope)
        if not scope.is_dir() or not re.fullmatch('[0-9a-f]{64}', scope.name):
            raise RuntimeError(f'RECOVERY_UNKNOWN_RECEIPT_SCOPE: {scope}')
        db = scope / navigation.DB_NAME
        if not db.is_file() or set(p.name for p in scope.iterdir()) != {navigation.DB_NAME}:
            raise RuntimeError(f'RECOVERY_UNKNOWN_RECEIPT_FILES: {scope}')
        if current:
            navigation.validate(db, legacy=True)
        result[scope.name] = navigation.logical_digest(db)
    return result


def migration_prepare(root, stage, backup, *, portable):
    current = receipt_rows(root / BY_NAME['navigation-receipts'].path)
    historical = receipt_rows(backup / 'data/navigation-receipts', current=False)
    if portable and any(x['rows'] for x in (*current.values(), *historical.values())):
        raise RuntimeError('RECOVERY_PORTABLE_RECEIPT_RECONCILIATION_REQUIRED')
    # Never replace a receipt authority with a different set of obligations,
    # even when both databases individually pass their integrity checks.
    if not portable and current != historical:
        raise RuntimeError('RECOVERY_RECEIPT_HISTORY_CHANGED: restore would rewind or change durable operations')
    base = stage / 'navigation-receipts'
    results = []
    for scope, before in historical.items():
        db = base / scope / navigation.DB_NAME
        r = navigation.migrate_store(db)
        navigation.validate(db)
        if navigation.logical_digest(db) != before:
            raise RuntimeError('RECOVERY_RECEIPT_MIGRATION_CHANGED_ROWS')
        results.append({'scope': scope, 'migration': r, 'rows': before['rows']})
    return results


def workbook_journal_prepare(root, stage, *, portable):
    # Ordered save grants are authority, not ordinary workbook bytes. Never
    # rewind the journal to a state in which an accepted callback was pending.
    from main_computer.onlyoffice_durable_journal import DurableSaveJournal
    live = root / BY_NAME['workbooks'].path / '.shadow-document-locks'
    restored = stage / 'workbooks' / '.shadow-document-locks'
    before, after = inventory(live), inventory(restored)
    def durable(row):
        return {n: v for n, v in row['files'].items() if not n.endswith('.lock')}
    if portable:
        if durable(before):
            raise RuntimeError('RECOVERY_PORTABLE_TARGET_SAVE_AUTHORITY_EXISTS')
        # Only the staged copy is discarded. A different installation must
        # authorize fresh document registrations with its own signing key.
        if restored.exists():
            shutil.rmtree(restored)
        return
    if durable(before) != durable(after):
        raise RuntimeError('RECOVERY_ORDERED_SAVE_HISTORY_CHANGED')
    if not durable(after):
        return
    journal = DurableSaveJournal(stage / 'workbooks', b'\x00' * 32)
    states = set()
    for name in durable(after):
        if name.endswith('.sequence.json'):
            state = read_json(restored / name)
            rel = safe_relative(state['relative'])
            if journal._state_path(rel).name != name or journal._load(rel) != state:
                raise RuntimeError('RECOVERY_ORDERED_SAVE_JOURNAL_INVALID')
            if sha(stage / 'workbooks' / rel) != state['sha']:
                raise RuntimeError('RECOVERY_ORDERED_SAVE_WORKBOOK_MISMATCH')
            states.add(journal._initialization_marker(rel).name)
        elif not name.endswith('.sequence.initialized'):
            raise RuntimeError('RECOVERY_UNKNOWN_ORDERED_SAVE_FILE')
    if states != {n for n in durable(after) if n.endswith('.sequence.initialized')}:
        raise RuntimeError('RECOVERY_ORDERED_SAVE_MARKER_MISMATCH')


class WindowsLifecycle:
    def __init__(self, root, mode):
        self.root, self.mode = root, mode
        if os.name != 'nt':
            raise RuntimeError('RECOVERY_LIVE_WINDOWS_REQUIRED')
    def running(self):
        return bool(_replacement_activity(self.root, self.mode))
    def stop(self):
        stop_selected_installation(self.root, self.mode)
    def stopped(self):
        require_replacement_stopped(self.root, self.mode)
    def start(self):
        from .process import run_command
        for rel in ('start_v2.bat', 'scripts/windows/verify-main-computer-installation.ps1'):
            check_ancestry(self.root / rel)
        run_command(['cmd.exe','/d','/c','start_v2.bat'], cwd=self.root, timeout_seconds=None)
        # Preserve the existing streamed, filtered recovery diagnostic log.
        def native(command, *, cwd):
            return run_command(command, cwd=cwd, timeout_seconds=None, check=False).exit_code
        verify_installed(self.root, self.mode, runner=native)


class Operation:
    def __init__(self, root, action, lifecycle):
        self.root, self.lifecycle = root, lifecycle
        self.archive = install_archive_root(root)
        check_ancestry(self.archive)
        self.archive.mkdir(parents=True, exist_ok=True)
        self.id = uuid4().hex
        self.work = self.archive / ('data-recovery-' + self.id)
        self.lock = self.archive / 'upgrade.active'  # shared with installer
        self.journal = self.work / 'journal.json'
        self.marker = root / PENDING
        self.stopped_by_operation = False
        self.record = {'schema': JOURNAL, 'id': self.id, 'action': action, 'identity': identity(root),
                       'pid': os.getpid(), 'status': 'PREPARING', 'started_at': now(), 'financial_replay': False}
    def save(self, status, **kw):
        self.record.update(status=status, **kw)
        atomic_json(self.journal, self.record)
    def begin(self):
        for path in (self.lock, self.marker, self.root / 'runtime/install-lifecycle/migration-pending.json'):
            check_ancestry(path)
            if path.exists():
                raise RuntimeError(f'RECOVERY_OTHER_OPERATION_PENDING: {path}')
        private_dir(self.work)
        self.record['was_running'] = self.lifecycle.running()
        self.save('PREPARING')
        with self.lock.open('x', encoding='utf-8') as f:
            f.write(str(self.journal)); f.flush(); os.fsync(f.fileno())
        # Reuse the marker already enforced by installed RC04 launchers.
        atomic_json(self.marker, {'journal': str(self.journal), 'kind': 'data-recovery'})
        print(f'MC DATA RECOVERY journal={self.journal}', flush=True)
    def stop(self):
        self.lifecycle.stop()
        self.lifecycle.stopped()
        self.stopped_by_operation = True
    def finish(self, status, *, restart):
        self.save(status, finished_at=now(), startup_verified=None)
        if self.marker.exists():
            if read_json(self.marker).get('journal') != str(self.journal):
                raise RuntimeError('RECOVERY_STARTUP_MARKER_CHANGED')
            self.marker.unlink()
        self.lock.unlink()
        if restart:
            try:
                self.lifecycle.start()
            except Exception as exc:
                self.save(status, startup_verified=False, startup_error=str(exc))
                raise
            self.save(status, startup_verified=True)
    def undo(self):
        # Original presence + verified staged/previous directory locations are
        # sufficient even if a process died immediately after a rename.
        stage, prior, failed = (self.work / x for x in ('stage','previous','failed'))
        for name in reversed(self.record['selected']):
            o = BY_NAME[name]
            target, previous, replacement = self.root / o.path, prior / name, stage / name
            for p in (target, previous, replacement, failed / name):
                check_ancestry(p)
            before = self.record['before'][name]
            after = self.record['after'][name]
            if previous.exists():
                if inventory(previous) != before:
                    raise RuntimeError(f'RECOVERY_PREVIOUS_STATE_CHANGED: {name}')
                if target.exists():
                    if inventory(target) != after or (failed / name).exists():
                        raise RuntimeError(f'RECOVERY_UNEXPECTED_TARGET: {name}')
                    target.rename(failed / name)
                previous.rename(target)
            elif before['kind'] == 'absent' and target.exists():
                if inventory(target) != after or (failed / name).exists():
                    raise RuntimeError(f'RECOVERY_UNEXPECTED_NEW_TARGET: {name}')
                target.rename(failed / name)
            elif inventory(target) != before:
                raise RuntimeError(f'RECOVERY_ORIGINAL_NOT_FOUND: {name}')
            if inventory(target) != before:
                raise RuntimeError(f'RECOVERY_UNDO_VERIFICATION_FAILED: {name}')


def backup_create(root, destination, lifecycle):
    destination = Path(destination).absolute()
    check_ancestry(destination)
    dest = destination.resolve()
    managed = managed_installs_root().resolve()
    if (dest == managed or managed in dest.parents or dest in managed.parents or
            dest == root or root in dest.parents or dest in root.parents):
        raise RuntimeError('RECOVERY_BACKUP_DESTINATION_OVERLAPS_INSTALLATIONS')
    record = read_json(root / 'runtime/main-computer-install.json')
    from .python_runtime import tool_paths
    restricted = [tool_paths().root.resolve()]
    for key in ('instance_root','state_root','workspace'):
        if record.get(key):
            restricted.append(Path(record[key]).resolve())
    if any(dest == p or p in dest.parents or dest in p.parents for p in restricted):
        raise RuntimeError('RECOVERY_BACKUP_DESTINATION_OVERLAPS_STATE')
    require_no_package_collision(root, BACKUP_NAMES)
    dest.mkdir(parents=True, exist_ok=True)
    op = Operation(root, 'backup', lifecycle)
    op.begin()
    partial = dest / ('.incomplete-' + op.id)
    final = dest / ('backup-' + op.id)
    try:
        op.save('PREPARING', backup=str(final), partial=str(partial))
        op.stop()
        before = read_owners(root, BACKUP_OWNERS)
        receipt_rows(root / BY_NAME['navigation-receipts'].path, current=False)
        private_dir(partial)
        payload = private_dir(partial / 'data')
        required = sum(v['bytes'] for row in before.values() for v in row['files'].values())
        if shutil.disk_usage(dest).free < required:
            raise RuntimeError(f'RECOVERY_INSUFFICIENT_BACKUP_SPACE: required={required}')
        for name, expected in before.items():
            snapshot(root / BY_NAME[name].path, payload / name, expected)
            print(f'MC BACKUP {name} PASS files={len(expected["files"])}', flush=True)
        lifecycle.stopped()
        if read_owners(root, BACKUP_OWNERS) != before:
            raise RuntimeError('RECOVERY_SOURCE_CHANGED_DURING_BACKUP')
        record = {'schema': SCHEMA, 'status': 'PASS', 'id': op.id, 'identity': identity(root),
                  'created_at': now(), 'owners': before, 'policies': {o.name:o.policy for o in BACKUP_OWNERS},
                  'exclusions': EXCLUSIONS, 'bytes': required, 'financial_replay': False}
        atomic_json(partial / 'manifest.json', record)
        partial.rename(final)
        verify_backup(final)
    except Exception as exc:
        op.save('PREPARING', error=str(exc))
        op.finish('FAILED_BEFORE_REPLACEMENT', restart=op.record['was_running'] and op.stopped_by_operation)
        raise
    op.finish('BACKUP_COMMITTED', restart=op.record['was_running'])
    return {'backup':str(final), 'journal':str(op.journal), 'bytes':required, 'owners':list(before), 'exclusions':EXCLUSIONS}


def restore_plan(root, backup, *, portable=False):
    backup = Path(backup).absolute()
    check_ancestry(backup)
    if root == backup.resolve() or root in backup.resolve().parents or backup.resolve() in root.parents:
        raise RuntimeError('RECOVERY_BACKUP_OVERLAPS_TARGET')
    record = verify_backup(backup)
    target = identity(root)
    if not portable and (record.get('identity', {}).get('mode') != target['mode'] or
            record['identity'].get('instance') != target['instance'] or
            not same_path(record['identity'].get('root',''), root)):
        raise RuntimeError('RECOVERY_BACKUP_IDENTITY_MISMATCH: use --portable for portable documents only')
    selected = [o.name for o in OWNERS if o.policy in (('portable',) if portable else ('portable','same-install','receipts'))]
    require_no_package_collision(root, selected)
    if portable:
        for name in selected:
            existing = inventory(root / BY_NAME[name].path)
            if existing['files'] and existing != record['owners'][name]:
                raise RuntimeError('RECOVERY_PORTABLE_TARGET_NOT_CLEAN')
    return {'identity':target, 'backup':str(backup), 'portable':portable, 'selected':selected,
            'backup_bytes_selected':sum(v['bytes'] for n in selected for v in record['owners'][n]['files'].values()),
            'will_replace':[{'owner':n,'path':BY_NAME[n].path,'backup_kind':record['owners'][n]['kind'],
                             'backup_files':len(record['owners'][n]['files'])} for n in selected],
            'retained_authorities':[o.name for o in OWNERS if o.name not in selected], 'exclusions':EXCLUSIONS}


def require_no_package_collision(root, selected):
    # Never copy installed package files as user data or replace them from backup.
    package = old_inventory(root)
    if package is None:
        raise RuntimeError('RECOVERY_INSTALLED_PACKAGE_INVENTORY_REQUIRED')
    for name in selected:
        rel = BY_NAME[name].path.casefold()
        for p in package:
            if p.casefold() == rel or p.casefold().startswith(rel + '/'):
                raise RuntimeError(f'RECOVERY_PACKAGE_PATH_COLLISION: {p}')


class CommittedRestoreError(RuntimeError):
    """Data publication succeeded; startup verification did not."""
    def __init__(self, result, cause):
        super().__init__(str(cause))
        self.committed_result = result


def restore_apply(root, backup, lifecycle, *, portable=False, after_swap=None):
    plan = restore_plan(root, backup, portable=portable)
    op = Operation(root, 'restore', lifecycle)
    op.begin()
    try:
        op.stop()
        plan = restore_plan(root, backup, portable=portable)
        manifest = verify_backup(backup)
        selected = plan['selected']
        before = read_owners(root)
        if portable and any(before[n]['files'] and before[n] != manifest['owners'][n] for n in selected):
            raise RuntimeError('RECOVERY_PORTABLE_TARGET_NOT_CLEAN')
        stage, prior, failed = (private_dir(op.work / n) for n in ('stage','previous','failed'))
        required = sum(v['bytes'] for name in selected for v in manifest['owners'][name]['files'].values())
        if shutil.disk_usage(op.work).free < required:
            raise RuntimeError(f'RECOVERY_INSUFFICIENT_RESTORE_SPACE: required={required}')
        for name in selected:
            snapshot(backup / 'data' / name, stage / name, manifest['owners'][name])
        if portable:
            snapshot(backup / 'data/navigation-receipts', stage / 'navigation-receipts', manifest['owners']['navigation-receipts'])
        workbook_journal_prepare(root, stage, portable=portable)
        migration = migration_prepare(root, stage, backup, portable=portable)
        after = {name:inventory(stage / name, validate_db=True) for name in selected}
        if verify_backup(backup) != manifest:
            raise RuntimeError('RECOVERY_BACKUP_CHANGED_DURING_RESTORE')
        lifecycle.stopped()
        if read_owners(root) != before:
            raise RuntimeError('RECOVERY_SOURCE_CHANGED_BEFORE_RESTORE')
        op.save('COMMITTING', selected=selected, before={n:before[n] for n in selected}, after=after,
                backup=str(backup), portable=portable, migrations=migration)
        for name in selected:
            target = root / BY_NAME[name].path
            check_ancestry(target)
            if inventory(target) != before[name]:
                raise RuntimeError(f'RECOVERY_TARGET_CHANGED: {name}')
            if target.exists():
                target.rename(prior / name)
            if (stage / name).exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                (stage / name).rename(target)
            if after_swap:
                after_swap(name)
            if inventory(target, validate_db=True) != after[name]:
                raise RuntimeError(f'RECOVERY_PUBLISHED_STATE_MISMATCH: {name}')
            print(f'MC RESTORE {name} PASS files={len(after[name]["files"])}', flush=True)
        lifecycle.stopped()
        # Every protected local owner remains byte-for-byte unchanged, rather
        # than restoring an old snapshot of pending obligations or identities.
        for name in set(before) - set(selected):
            if inventory(root / BY_NAME[name].path) != before[name]:
                raise RuntimeError(f'RECOVERY_PROTECTED_OWNER_CHANGED: {name}')
    except Exception as exc:
        op.save(op.record['status'], error=str(exc))
        if op.record['status'] == 'COMMITTING':
            lifecycle.stopped()
            op.undo()
        op.finish('RESTORE_ABORTED', restart=op.record['was_running'] and op.stopped_by_operation)
        raise
    # Commit is irrevocable once startup is allowed. If the verifier fails
    # keep both trees and report failure; do not rewind newly written data.
    result = {**plan, 'journal':str(op.journal), 'prior':str(prior), 'migrations':migration,
              'writes':True, 'data_committed':True}
    try:
        op.finish('RESTORE_COMMITTED', restart=True)
    except Exception as exc:
        # A commit marker alone is insufficient: only classify a failure after
        # the journal has recorded failed startup and released the shared lock.
        if (op.record.get('status') == 'RESTORE_COMMITTED' and
                op.record.get('startup_verified') is False and
                not op.lock.exists() and not op.marker.exists()):
            raise CommittedRestoreError({**result, 'startup_verified':False}, exc) from exc
        raise
    return {**result, 'startup_verified':True}


def recover_interrupted(root, lifecycle, *, apply=False, pid_alive=installer_pid_alive):
    archive = install_archive_root(root)
    lock = archive / 'upgrade.active'
    check_ancestry(lock)
    journal = Path(lock.read_text(encoding='utf-8'))
    check_ancestry(journal)
    if (journal.name != 'journal.json' or journal.parent.parent.resolve() != archive.resolve() or
            not re.fullmatch('data-recovery-[0-9a-f]{32}', journal.parent.name)):
        raise RuntimeError('RECOVERY_NOT_A_DATA_RECOVERY_JOURNAL')
    require_private_dir(journal.parent)
    record = read_json(journal)
    if (record.get('schema') != JOURNAL or record.get('identity') != identity(root) or
            journal.parent.name != 'data-recovery-' + record.get('id','') or
            record.get('action') not in ('backup','restore')):
        raise RuntimeError('RECOVERY_JOURNAL_IDENTITY_MISMATCH')
    if pid_alive(record['pid']):
        raise RuntimeError('RECOVERY_ORIGINAL_PROCESS_STILL_RUNNING')
    status = record['status']
    if status not in ('PREPARING','COMMITTING','BACKUP_COMMITTED','RESTORE_COMMITTED','RESTORE_ABORTED','FAILED_BEFORE_REPLACEMENT'):
        raise RuntimeError('RECOVERY_UNKNOWN_JOURNAL_STATE')
    if status == 'COMMITTING':
        names = record['selected']
        if len(set(names)) != len(names) or any(n not in BY_NAME or BY_NAME[n].policy == 'witness-only' for n in names):
            raise RuntimeError('RECOVERY_INVALID_JOURNAL_OWNERS')
        if set(names) != set(record['before']) or set(names) != set(record['after']):
            raise RuntimeError('RECOVERY_INVALID_JOURNAL_INVENTORY')
    if not apply:
        return {'journal':str(journal), 'status':status, 'action':'undo pre-start restore' if status=='COMMITTING' else 'release interrupted operation', 'writes':False}
    with recovery_claim(journal.parent / 'recover.active'):
        if not lock.is_file() or lock.read_text(encoding='utf-8') != str(journal):
            raise RuntimeError('RECOVERY_JOURNAL_NO_LONGER_ACTIVE')
        # Re-read after acquiring the claim: the previous recovery process may
        # have committed a newer phase before it died.
        record = read_json(journal)
        return _recover_claimed(root, lifecycle, archive, lock, journal, record, record['status'])


@contextmanager
def recovery_claim(path):
    # OS locks, unlike a persistent PID marker, release on abrupt process exit.
    check_ancestry(path)
    with path.open('a+b') as stream:
        stream.seek(0, os.SEEK_END)
        if not stream.tell():
            stream.write(b'0'); stream.flush()
        stream.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError('RECOVERY_ANOTHER_RECOVERY_PROCESS_ACTIVE') from exc
        yield


def _recover_claimed(root, lifecycle, archive, lock, journal, record, status):
    marker = root / PENDING
    if not marker.exists() and status == 'COMMITTING':
        raise RuntimeError('RECOVERY_COMMITTING_WITHOUT_STARTUP_MARKER')
    # If commit/abort was recorded and the marker was already removed, no
    # file swap is permitted; the old process may have started the lane.
    if marker.exists() or status == 'PREPARING':
        lifecycle.stop(); lifecycle.stopped()
    op = Operation.__new__(Operation)
    op.root, op.lifecycle, op.archive, op.work, op.journal, op.lock, op.record = root, lifecycle, archive, journal.parent, journal, lock, record
    op.marker = root / PENDING
    if op.marker.exists() and read_json(op.marker).get('journal') != str(journal):
        raise RuntimeError('RECOVERY_STARTUP_MARKER_CHANGED')
    if status == 'COMMITTING':
        op.undo()
    op.save('RESTORE_ABORTED' if status == 'COMMITTING' else status, recovered_from=status)
    restart = (record['was_running'] or status == 'RESTORE_COMMITTED') and not lifecycle.running()
    op.finish(op.record['status'], restart=restart)
    return {'journal':str(journal), 'status':'RECOVERED', 'writes':True}
