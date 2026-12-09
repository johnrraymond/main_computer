"""Managed software upgrade: preserve the prior tree, carry user state forward.

External instance stores, authentication authorities, WSL and Docker data are
not copied or reset. A new venv is used so a failed dependency install cannot
modify the old environment. This is not a database downgrade or a full backup.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
from uuid import uuid4

from .install_root import (copy_clean_tree, install_archive_root,
                           protect_existing_install_root, windows_long_path)

INVENTORY = 'runtime/install-lifecycle/package-files.json'
PENDING = 'runtime/install-lifecycle/upgrade-pending.json'
# The old bootstrap generated these; they must be regenerated, not carried.
GENERATED = {'main-computer-env.ps1', 'run-main-computer.ps1',
             'main-computer-install.json', 'runtime/main-computer-install.json',
             'runtime/service_supervisor/state.json', 'runtime/main_log/state.json',
             'runtime/executor_service/state.json', 'runtime/applications_service/state.json',
             'runtime/blockchain_service/state.json'}
# Pre-inventory installations cannot distinguish removed package files from
# user additions within these legacy software trees. Keep them in the full
# recovery point; never silently reintroduce retired executable code.
LEGACY_CODE = {'.githooks', 'contracts', 'deploy', 'docker', 'main_computer',
               'mcel_apps', 'pretty_docs', 'scripts', 'tests', 'tools',
               'game_projects', 'nanojev', 'py2bend'}
VOLATILE = {'__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache'}
MUTABLE_DEFAULTS = {'runtime/main-computer-runtime.json'}
USER_ROOTS = {'runtime', 'documents', 'spreadsheets', 'revision_control', 'data', 'storage',
              'workspace', 'workspaces', '.main-computer', '.main_computer', 'energy_credits'}


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.' + uuid4().hex + '.tmp')
    with temp.open('x', encoding='utf-8') as f:
        json.dump(value, f, indent=2, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def sha(path):
    with open(windows_long_path(path), 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def plain(path):
    s = path.lstat()
    if (stat.S_ISLNK(s.st_mode) or getattr(s, 'st_file_attributes', 0) & 0x400
            or not (stat.S_ISREG(s.st_mode) or stat.S_ISDIR(s.st_mode))):
        raise RuntimeError(f'UPGRADE_UNSAFE_PATH: {path}')


def check_ancestry(path):
    for p in (path, *path.parents):
        if p.exists() or p.is_symlink():
            plain(p)


def regenerated(rel):
    return (rel in GENERATED or rel.startswith(('runtime/start_stop/', 'runtime/install-lifecycle/'))
            or any(part in VOLATILE or part.endswith('.egg-info') for part in rel.split('/')))


def files(root):
    for directory, dirs, names in os.walk(root, followlinks=False):
        current = Path(directory)
        for name in sorted(dirs):
            plain(current / name)
        dirs[:] = sorted(name for name in dirs if name not in VOLATILE and not name.endswith('.egg-info') and
                         (current / name).relative_to(root).as_posix() not in
                         ('runtime/start_stop', 'runtime/install-lifecycle'))
        for name in sorted(names):
            p = current / name
            plain(p)
            rel = p.relative_to(root).as_posix()
            if not regenerated(rel):
                yield rel, p


def package_inventory(root):
    return {rel: sha(p) for rel, p in files(root) if rel not in MUTABLE_DEFAULTS}


def write_inventory(root, inventory):
    atomic_json(root / INVENTORY, {'schema': 'mc.installed-package-files.v1', 'files': inventory})


def old_inventory(root):
    path = root / INVENTORY
    if not path.exists():
        return None
    plain(path)
    obj = read_json(path)
    values = obj.get('files')
    if obj.get('schema') != 'mc.installed-package-files.v1' or not isinstance(values, dict) or not values:
        raise RuntimeError('UPGRADE_INVALID_PRIOR_PACKAGE_INVENTORY')
    for rel, digest in values.items():
        if (not isinstance(rel, str) or Path(rel).is_absolute() or '\\' in rel
                or any(x in ('', '.', '..') for x in rel.split('/'))
                or not isinstance(digest, str) or len(digest) != 64
                or any(c not in '0123456789abcdef' for c in digest)):
            raise RuntimeError('UPGRADE_INVALID_PRIOR_PACKAGE_INVENTORY')
    return values


def copy_directory_acls(old, stage, relatives):
    if os.name != 'nt':
        return
    dirs = {''}
    for rel in relatives:
        parent = Path(rel).parent
        while parent != Path('.'):
            dirs.add(parent.as_posix())
            parent = parent.parent
    from main_computer.auth_windows_acl import copy_directory_security
    ordered = sorted(dirs, key=lambda x: (len(Path(x).parts), x))
    for i, rel in enumerate(ordered, 1):
        source, destination = old / rel, stage / rel
        try:
            check_ancestry(source)
            check_ancestry(destination)
            os.makedirs(windows_long_path(destination), exist_ok=True)
            copy_directory_security(source, destination)
        except OSError as exc:
            raise RuntimeError(f'UPGRADE_DIRECTORY_ACL_COPY_FAILED: source={source} '
                               f'destination={destination}; {exc}') from exc
        if i == 1 or i % 100 == 0 or i == len(ordered):
            print(f'MC UPGRADE directory ACLs copied={i}/{len(ordered)} current={rel or "."}', flush=True)


def copy_user_files(old, stage, selected):
    from collections import defaultdict
    groups = defaultdict(list)
    for rel, source in selected:
        dest = stage / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if rel in MUTABLE_DEFAULTS and dest.exists():
            dest.unlink()
        groups[source.parent].append((rel, source, dest))
    carried = {}
    for parent, group in groups.items():
        for offset in range(0, len(group), 40):
            batch = group[offset:offset+40]
            if os.name == 'nt':
                # Batch by parent to avoid spawning one process per user file.
                result = subprocess.run(['robocopy.exe', str(parent), str(batch[0][2].parent),
                                         *[src.name for _, src, _ in batch], '/COPY:DATS', '/DCOPY:DAT',
                                         '/R:0', '/W:0', '/XJ', '/NFL', '/NDL', '/NJH', '/NJS', '/NP'],
                                        capture_output=True, text=True)
                if result.returncode >= 8:
                    raise RuntimeError(f'UPGRADE_STATE_COPY_FAILED: source={parent} destination={batch[0][2].parent} exit={result.returncode} stdout={result.stdout!r} stderr={result.stderr!r}')
            else:
                for _, source, dest in batch:
                    shutil.copy2(source, dest)
            for rel, source, dest in batch:
                digest = sha(source)
                if digest != sha(dest):
                    raise RuntimeError(f'UPGRADE_STATE_COPY_MISMATCH: {source}')
                carried[rel] = digest
            if len(carried) % 250 < len(batch) or len(carried) == len(selected):
                print(f'MC UPGRADE state copied={len(carried)}/{len(selected)}', flush=True)
    return carried


def carry_state(old, stage, incoming):
    prior = old_inventory(old)
    carried = {}
    legacy_archived = []
    old_paths = set()
    selected = []
    # Windows treats path case aliases as the same destination. Refuse those
    # on every platform so tests exercise the production policy.
    current = {rel.casefold(): rel for rel in incoming}
    for rel, source in files(old):
        key = rel.casefold()
        if key in old_paths:
            raise RuntimeError(f'UPGRADE_CASE_ALIAS: {rel}')
        old_paths.add(key)
        if prior is not None and rel in prior and rel not in MUTABLE_DEFAULTS:
            if sha(source) != prior[rel]:
                raise RuntimeError(f'UPGRADE_MODIFIED_PACKAGE_FILE: {rel}; preserve edits before retrying')
            continue
        if prior is None and rel not in MUTABLE_DEFAULTS and rel.split('/')[0].casefold() not in USER_ROOTS and (key in current or rel.split('/')[0].casefold() in LEGACY_CODE):
            # Runtime, state and workspace paths outside legacy software trees
            # are copied; old software and ambiguous legacy edits are retained
            # in the full moved tree and listed in the receipt.
            if key not in current or sha(source) != incoming[current[key]]:
                legacy_archived.append(rel)
            continue
        if (key in current or (stage / rel).exists()) and rel not in MUTABLE_DEFAULTS:
            raise RuntimeError(f'UPGRADE_USER_DATA_COLLISION: {rel}')
        selected.append((rel, source))
    copy_directory_acls(old, stage, [rel for rel, _ in selected])
    carried = copy_user_files(old, stage, selected)
    return {'legacy_inventory': prior is None, 'carried_files': carried,
            'legacy_software_or_ambiguous_paths_archived': legacy_archived,
            'old_file_paths': old_paths}


def validate_action(action, exists):
    if action == 'new' and exists:
        raise RuntimeError('INSTALL_TARGET_APPEARED_REOPEN_SETUP')
    if action in ('fresh', 'upgrade') and not exists:
        raise RuntimeError('INSTALL_TARGET_DISAPPEARED_REOPEN_SETUP')



# The installer may stop only the selected installed lane. Port occupancy alone
# is never permission to stop a process (notably Dev and Unleashed share ports).
_STOP_MODULES = frozenset((
    'main_computer.app_control', 'main_computer.service_supervisor',
    'main_computer.main_log_service', 'main_computer.auth_bootstrap_service',
    'main_computer.auth_bootstrap_service_deployment', 'main_computer.executor_service',
    'main_computer.applications_service', 'main_computer.blockchain_service',
    'main_computer.cli',
))


def _owned_install_process(row, root):
    from main_computer.gateway_domains import same_path
    argv = row.get('argv', [])
    if '-m' not in argv:
        return False
    index = argv.index('-m') + 1
    if index >= len(argv) or argv[index] not in _STOP_MODULES:
        return False
    module = argv[index]
    if module == 'main_computer.cli':
        if index + 1 >= len(argv) or argv[index + 1] not in ('viewport', 'heartbeat'):
            return False
        marker = '--workspace'
    else:
        marker = '--root'
    if argv.count(marker) != 1:
        return False
    index = argv.index(marker) + 1
    return index < len(argv) and Path(argv[index]).is_absolute() and same_path(argv[index], root)


def _replacement_activity(root, mode):
    from main_computer.gateway_domains import domain
    from tools import mcel_onlyoffice_deployment as tool
    ports = set(domain(mode).ports)
    listeners = tool.process_listeners(ports)
    processes = tool.process_inventory()
    owned = {pid for pid, row in processes.items() if _owned_install_process(row, root)}
    for port, pid in listeners.items():
        if pid not in owned:
            raise RuntimeError(f'INSTALL_REPLACEMENT_FOREIGN_LISTENER: port={port} pid={pid}')
    for port in ports - listeners.keys():
        if tool.listening(port):
            raise RuntimeError(f'INSTALL_REPLACEMENT_UNVERIFIED_LISTENER: port={port}')
    return owned


def require_replacement_stopped(root, mode):
    from tools.mcel_gateway_domains import owner_stopped
    owner_stopped(root, mode)
    if _replacement_activity(root, mode):
        raise RuntimeError('INSTALL_REPLACEMENT_PROCESSES_STILL_RUNNING')


def stop_selected_installation(root, mode):
    """Called only after explicit Upgrade/Fresh selection, before replacement."""
    from main_computer.gateway_domains import domain, installed_mode, same_path
    from main_computer import onlyoffice_deployment as deployment
    from .process import run_command
    check_ancestry(root)
    if installed_mode(root) != mode:
        raise RuntimeError('INSTALL_TARGET_MODE_MISMATCH')
    if not _replacement_activity(root, mode):
        require_replacement_stopped(root, mode)
        print(f'MC INSTALL STOP {mode} ALREADY_STOPPED', flush=True)
        return
    # The installed stop helper needs its own hardened policy to resolve the
    # correct ports and shared-infrastructure exclusions. No legacy fallback.
    policy = deployment.read_policy(deployment.state_path(root))
    if (not policy or policy.get('mode') != 'hardened'
            or policy.get('gateway_domain') != domain(mode).name
            or policy.get('primary') != mode
            or not same_path(policy.get('roots', {}).get(mode, ''), root)):
        raise RuntimeError('INSTALL_REPLACEMENT_GATEWAY_OWNER_UNVERIFIED')
    for rel in ('stop_v2.bat', 'scripts/main-computer-start-stop.ps1'):
        path = root / rel
        check_ancestry(path)
        if not path.is_file():
            raise RuntimeError('INSTALL_REPLACEMENT_STOP_HELPER_MISSING: ' + rel)
    # Reuse the installed launcher, not the source checkout or a port killer.
    # Its lane-aware shutdown leaves shared Docker infrastructure alone.
    print(f'MC INSTALL STOP {mode} BEGIN root={root}', flush=True)
    run_command(['cmd.exe', '/d', '/c', 'stop_v2.bat', '--no-docker'],
                cwd=root, timeout_seconds=None)
    require_replacement_stopped(root, mode)
    print(f'MC INSTALL STOP {mode} PASS', flush=True)

class Upgrade:
    def __init__(self, source, root, *, quiescent=None):
        self.source, self.root = source.resolve(), root.resolve()
        if self.source == self.root or self.source in self.root.parents or self.root in self.source.parents:
            raise RuntimeError('UPGRADE_SOURCE_TARGET_OVERLAP')
        self.quiescent = quiescent or (lambda: None)
        check_ancestry(root)
        root = self.root
        self.id = uuid4().hex
        self.archive = install_archive_root(root)
        check_ancestry(self.archive)
        self.archive.mkdir(parents=True, exist_ok=True)
        self.journal = self.archive / ('upgrade-' + self.id + '.json')
        self.lock = self.archive / 'upgrade.active'
        self.stage = root.with_name('.mc-upgrade-' + self.id[:12])
        self.record = {'schema': 'mc.install-upgrade.v1', 'id': self.id,
                       'root': str(root), 'stage': str(self.stage), 'pid': os.getpid(),
                       'status': 'PREPARING', 'financial_replay': False}

    def save(self, status, **extra):
        self.record.update(status=status, **extra)
        atomic_json(self.journal, self.record)

    def prepare(self):
        # Exclusive marker persists after process death. Never guess that an
        # interrupted install is safe to replace. The report names both trees.
        with self.lock.open('x', encoding='utf-8') as f:
            f.write(str(self.journal))
            f.flush()
            os.fsync(f.fileno())
        self.save('PREPARING')
        print(f'MC UPGRADE journal={self.journal}', flush=True)
        try:
            self.quiescent()
            copy_clean_tree(self.source, self.stage, require_absent=True)
            incoming = package_inventory(self.stage)
            write_inventory(self.stage, incoming)
            carried = carry_state(self.root, self.stage, incoming)
            prior_paths = carried.pop('old_file_paths')
            # Migrate only the verified copy. A failure here leaves the original
            # tree and its schema untouched; no live database rollback needed.
            from .install_state_migrations import run as migrate_state
            migration_receipt = migrate_state(self.stage, self.root, carried=carried['carried_files'])
            from . import user_file_lifecycle as F
            file_receipt = F.upgrade(self.root, self.stage, carried['carried_files'], incoming)
            # Complete copy verified before old root is moved. Keep the old
            # tree intact even if the new tree later fails to bootstrap.
            self.save('STAGED', **carried, package_files=len(incoming), migration_receipt=migration_receipt, user_file_receipt=file_receipt)
            print(f'MC UPGRADE preserved user files={len(carried["carried_files"])} legacy archived paths={len(carried["legacy_software_or_ambiguous_paths_archived"])}', flush=True)
            atomic_json(self.stage / PENDING, {'journal': str(self.journal)})
            def before_move(zip_path, moved_path):
                self.quiescent()
                if {rel.casefold() for rel, _ in files(self.root)} != prior_paths:
                    raise RuntimeError('UPGRADE_SOURCE_STATE_CHANGED: file inventory')
                for rel, digest in carried['carried_files'].items():
                    if sha(self.root / rel) != digest:
                        raise RuntimeError('UPGRADE_SOURCE_STATE_CHANGED: ' + rel)
                if F.marker_hash(self.root) != file_receipt['source_pending_sha256']:
                    raise RuntimeError('UPGRADE_DEFERRED_INDEX_CHANGED')
                self.save('MOVE_PENDING', archive=str(zip_path), previous=str(moved_path))
            protect_existing_install_root(self.root, before_move=before_move)
            self.save('OLD_PRESERVED')
            self.stage.rename(self.root)
            self.save('BOOTSTRAPPING')
        except BaseException:
            self.fail()
            raise

    def fail(self):
        # Never destroy either tree. If failure occurred before new tree was
        # published, return the old tree to the original location. Once the
        # bootstrap has begun, leave the recovery point and block startup.
        previous = self.record.get('previous')
        if previous and Path(previous).is_dir() and not self.root.exists():
            Path(previous).rename(self.root)
        self.save('RECOVERY_REQUIRED' if previous and Path(previous).exists() else 'FAILED_BEFORE_REPLACEMENT')
        if self.record['status'] == 'FAILED_BEFORE_REPLACEMENT':
            self.lock.unlink(missing_ok=True)
        print(f'MC UPGRADE {self.record["status"]} journal={self.journal}', flush=True)

    def complete(self):
        self.save('INSTALLED_AWAITING_VERIFICATION')
        verify_carried_state(self.root, self.journal)
        (self.root / PENDING).unlink()
        self.lock.unlink()
        print(f'MC UPGRADE INSTALLED_AWAITING_VERIFICATION journal={self.journal}', flush=True)


def journal_for_root(root, journal=None):
    archive = install_archive_root(root)
    check_ancestry(archive)
    if journal is None:
        journal = Path((archive / 'upgrade.active').read_text(encoding='utf-8'))
    check_ancestry(journal)
    if journal.parent.resolve() != archive.resolve() or not journal.name.startswith('upgrade-') or journal.suffix != '.json':
        raise RuntimeError('UPGRADE_INVALID_JOURNAL_PATH')
    record = read_json(journal)
    if (record.get('schema') != 'mc.install-upgrade.v1' or Path(record.get('root', '')).resolve() != root.resolve()
            or journal.name != 'upgrade-' + str(record.get('id')) + '.json'):
        raise RuntimeError('UPGRADE_JOURNAL_IDENTITY_MISMATCH')
    return journal, record


def previous_tree(root, record):
    previous = Path(record['previous'])
    archive = install_archive_root(root)
    check_ancestry(previous)
    if (previous.parent.resolve() != archive.resolve() or previous.suffix != '.moved'
            or not previous.is_dir()):
        raise RuntimeError('UPGRADE_PREVIOUS_TREE_MISSING_OR_INVALID')
    return previous


def verify_carried_state(root, journal):
    _, record = journal_for_root(root, journal)
    if record['status'] != 'INSTALLED_AWAITING_VERIFICATION':
        raise RuntimeError('UPGRADE_NOT_READY_FOR_VERIFICATION')
    previous = previous_tree(root, record)
    migrated = {}
    if 'migration_receipt' in record:
        from .install_state_migrations import validate_receipt
        receipt = validate_receipt(root, record['migration_receipt'], prestart=True, carried=record['carried_files'])
        migrated = {row['path']: row['after_sha256'] for row in receipt['stores']}
    if 'user_file_receipt' in record:
        from . import user_file_lifecycle as F
        F.verify_upgrade(root, previous, record['user_file_receipt'])
        for rel, row in record['user_file_receipt']['changes'].items():
            if rel in migrated:
                raise RuntimeError('UPGRADE_FILE_OWNER_COLLISION: ' + rel)
            migrated[rel] = row['after_sha256']
    for rel, digest in record['carried_files'].items():
        if (Path(rel).is_absolute() or '\\' in rel or ':' in rel or any(x in ('', '.', '..') for x in rel.split('/'))):
            raise RuntimeError('UPGRADE_INVALID_CARRIED_PATH')
        for base in (root, previous):
            p = base / rel
            check_ancestry(p)
            expected = migrated.get(rel, digest) if base == root else digest
            if sha(p) != expected:
                raise RuntimeError('UPGRADE_CARRIED_STATE_MISMATCH: ' + rel)
    return record


def installer_pid_alive(pid):
    if os.name == 'nt':
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
            f"$ErrorActionPreference='Stop'; if(Get-Process -Id {int(pid)} -ErrorAction SilentlyContinue){{'alive'}}else{{'absent'}}"],
            capture_output=True, text=True, check=True)
        return result.stdout.strip() != 'absent'
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def restore_before_start(root, *, apply=False, quiescent=None, restore_policy=None, pid_alive=installer_pid_alive):
    """Restore only an interrupted *pre-start* upgrade. Never downgrade live data."""
    journal, record = journal_for_root(root)
    lock = install_archive_root(root) / 'upgrade.active'
    if pid_alive(record['pid']):
        raise RuntimeError('UPGRADE_INSTALLER_STILL_RUNNING')
    if record['status'] not in {'MOVE_PENDING', 'OLD_PRESERVED', 'BOOTSTRAPPING', 'RECOVERY_REQUIRED', 'INSTALLED_AWAITING_VERIFICATION', 'RESTORING'}:
        raise RuntimeError('UPGRADE_NOT_IN_RECOVERABLE_PRESTART_STAGE')
    previous = previous_tree(root, record)
    for rel, digest in record.get('carried_files', {}).items():
        if Path(rel).is_absolute() or '\\' in rel or ':' in rel or any(x in ('', '.', '..') for x in rel.split('/')):
            raise RuntimeError('UPGRADE_INVALID_CARRIED_PATH')
        check_ancestry(previous / rel)
        if sha(previous / rel) != digest:
            raise RuntimeError('UPGRADE_RECOVERY_POINT_CHANGED: ' + rel)
    failed = install_archive_root(root) / ('upgrade-' + record['id'] + '.failed')
    if root.exists():
        pending = root / PENDING
        if not pending.is_file() or read_json(pending).get('journal') != str(journal):
            raise RuntimeError('UPGRADE_PRESTART_MARKER_REQUIRED_NO_LIVE_DOWNGRADE')
    if failed.exists() and root.exists():
        raise RuntimeError('UPGRADE_RECOVERY_TARGET_EXISTS')
    if not apply:
        return {'status':'RECOVERY_AVAILABLE', 'root':str(root), 'previous':str(previous), 'quarantine':str(failed), 'journal':str(journal), 'writes':False}
    if quiescent:
        quiescent()
    record['status'] = 'RESTORING'
    atomic_json(journal, record)
    if root.exists():
        root.rename(failed)
    try:
        previous.rename(root)
        if restore_policy:
            restore_policy(record)
    except BaseException:
        # Return to the pending layout if restoration fails; no tree is deleted.
        if root.exists() and not previous.exists():
            root.rename(previous)
        if failed.exists() and not root.exists():
            failed.rename(root)
        record['status'] = 'RECOVERY_REQUIRED'
        atomic_json(journal, record)
        raise
    record['status'] = 'RESTORED_PRESTART'
    atomic_json(journal, record)
    lock.unlink()
    return {'status':'RESTORED_PRESTART', 'root':str(root), 'journal':str(journal), 'writes':True}
