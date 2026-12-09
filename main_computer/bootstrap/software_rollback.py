"""Revert software, preserving current compatible data and deferred user work.

Compatible retained RC04 packages only. Explicit owner-registered reverse
migrations run on staged data; unknown data contracts fail closed.
The retained package and both Python environments are never deleted.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from contextvars import ContextVar
from functools import wraps
import threading
import hashlib
import time
import os
from pathlib import Path
import re
import shutil
import sqlite3
from uuid import uuid4

from . import data_recovery as R, upgrade as U, install_state_migrations as M, install_data_contract as C
from . import user_file_lifecycle as F
from .install_root import install_archive_root, managed_installs_root, safe_name
from .python_runtime import tool_paths
from main_computer.gateway_domains import domain, same_path

SCHEMA = 'mc.install-software-rollback.v1'
MANIFEST = 'runtime/main-computer-install.json'
LAUNCHER = 'runtime/start_stop/main-computer-launcher.json'
BUILD = 'scripts/windows/post-install-manifest.json'
CONTRACT = ('main_computer/bootstrap/install_migrations.py',
            'main_computer/bootstrap/install_state_migrations.py',
            'main_computer/navigation_receipt_migrations.py',
            'main_computer/mcel_navigation_receipts.py')
LAUNCH_FILES = ('main-computer-env.ps1', 'run-main-computer.ps1', LAUNCHER)
IDENTITY_PATHS = ('install_root', 'instance_root', 'state_root', 'control_root', 'workspace')
IDENTITY_VALUES = ('mode', 'instance_name', 'runtime_profile', 'container_runtime',
                   'onlyoffice_mode', 'effective_onlyoffice_mode', 'wsl_command')


# Console-only observability. No deadlines and no changes to transaction,
# ownership, hashing or compatibility policy. Nested stages restore the
# parent stage so a heartbeat always describes the work actually in progress.
_PROGRESS = ContextVar('rollback_progress', default=None)


class _Progress:
    def __init__(self):
        self.lock = threading.Lock()
        self.stack = []
        self.started = time.monotonic()

    def emit(self, event, frame):
        elapsed = time.monotonic() - frame['started']
        count = frame['completed']
        total = frame['total']
        count_text = f'{count}/{total}' if total is not None else str(count)
        detail = f' root={frame["root"]}' if frame['root'] else ''
        current = f' current={frame["current"]}' if frame['current'] else ''
        print(f'MC ROLLBACK {event} stage={frame["name"]} elapsed={elapsed:.1f}s '
              f'completed={count_text}{detail}{current}', flush=True)

    def heartbeat(self):
        with self.lock:
            if self.stack:
                frame = self.stack[-1].copy()
            else:
                frame = dict(name='command', started=self.started, completed=0,
                             total=None, root=None, current=None)
        self.emit('RUNNING', frame)


@contextmanager
def progress_session(*, interval=10.0):
    progress = _Progress()
    token = _PROGRESS.set(progress)
    done = threading.Event()
    def beat():
        while not done.wait(interval):
            progress.heartbeat()
    thread = threading.Thread(target=beat, name='rollback-progress', daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()
        _PROGRESS.reset(token)


@contextmanager
def step(name, *, root=None, total=None):
    progress = _PROGRESS.get()
    if progress is None:
        yield
        return
    frame = dict(name=name, started=time.monotonic(), completed=0, total=total,
                 root=str(root) if root is not None else None, current=None,
                 last_output=time.monotonic())
    with progress.lock:
        progress.stack.append(frame)
    progress.emit('BEGIN', frame)
    try:
        yield
    except BaseException as exc:
        progress.emit('INTERRUPTED' if isinstance(exc, KeyboardInterrupt) else 'FAILED', frame)
        raise
    else:
        progress.emit('PASS', frame)
    finally:
        with progress.lock:
            progress.stack.pop()


def stage(name, *, root_arg=0):
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            root = args[root_arg] if root_arg < len(args) else None
            # Methods are passed self; report their installation root.
            if not isinstance(root, (str, os.PathLike)):
                root = getattr(root, 'root', root)
            with step(name, root=root):
                return fn(*args, **kwargs)
        return wrapped
    return decorate


def item_begin(current):
    progress = _PROGRESS.get()
    if progress is not None:
        with progress.lock:
            if progress.stack:
                progress.stack[-1]['current'] = str(current)


def item_done():
    progress = _PROGRESS.get()
    if progress is None:
        return
    with progress.lock:
        if not progress.stack:
            return
        frame = progress.stack[-1]
        frame['completed'] += 1
        now = time.monotonic()
        due = (frame['completed'] % 250 == 0 or now - frame['last_output'] >= 3
               or frame['completed'] == frame['total'])
        if due:
            frame['last_output'] = now
            snapshot = frame.copy()
    if due:
        progress.emit('PROGRESS', snapshot)


def read_file(root, rel):
    R.safe_relative(rel)
    p = root / rel
    U.check_ancestry(p)
    if not p.is_file() or p.stat().st_nlink != 1:
        raise RuntimeError(f'ROLLBACK_REQUIRED_FILE_MISSING_OR_UNSAFE: {p}')
    return p


def inventory_at(root):
    U.check_ancestry(root / U.INVENTORY)
    inventory = U.old_inventory(root)
    if inventory is None:
        raise RuntimeError(f'ROLLBACK_PACKAGE_INVENTORY_REQUIRED: {root}')
    return inventory


normalized_source = C.normalized


def compare_contracts(root, previous, current_inventory, target_inventory):
    with step('compare-migration-contracts', total=2):
        # Test the predecessor first: legacy absence is cheap to establish.
        item_begin('predecessor')
        target = C.read(previous,target_inventory,label='predecessor'); item_done()
        item_begin('current')
        current = C.read(root,current_inventory,label='current'); item_done()
        a,b = C.transitions(current,target)
        print(f'MC ROLLBACK DATA CONTRACT owner={C.OWNER} current={a} target={b} '
              f'reverse={list(range(a,b,-1))}',flush=True)
        return current,target


@stage('package-inventory')
def package(root):
    inventory = inventory_at(root)
    with step('verify-package-hashes', root=root, total=len(inventory)):
        seen = set()
        for rel, digest in inventory.items():
            item_begin(rel)
            p = read_file(root, rel)
            if rel.casefold() in seen or U.regenerated(rel) or rel in U.MUTABLE_DEFAULTS:
                raise RuntimeError(f'ROLLBACK_INVALID_PACKAGE_PATH: {rel}')
            seen.add(rel.casefold())
            if U.sha(p) != digest:
                raise RuntimeError(f'ROLLBACK_PACKAGE_HASH_MISMATCH: {p}')
            item_done()
    # Verify the exact historical build manifest, not the current checkout's
    # list of critical files (which may legitimately have been expanded).
    build = U.read_json(read_file(root, BUILD))
    if (BUILD not in inventory or build.get('schema') != 'mc.post-install-manifest.v1'
            or not re.fullmatch(r'[0-9a-f]{32}', str(build.get('build_id','')))
            or not isinstance(build.get('files'), dict) or not build['files']):
        raise RuntimeError('ROLLBACK_BUILD_MANIFEST_INVALID')
    if C.PATH in inventory and build['files'].get(C.PATH)!=inventory[C.PATH]:
        raise RuntimeError('ROLLBACK_DATA_CONTRACT_NOT_BOUND_TO_BUILD')
    for rel, digest in build['files'].items():
        if inventory.get(rel) != digest:
            raise RuntimeError(f'ROLLBACK_BUILD_MANIFEST_HASH_MISMATCH: {rel}')
    return inventory, build['build_id']


@stage('installation-identity')
def record_at(tree, root):
    record = U.read_json(read_file(tree, MANIFEST))
    launcher = U.read_json(read_file(tree, LAUNCHER))
    if (not same_path(record.get('install_root',''), root)
            or record.get('mode') not in ('debug','safe','unleashed')
            or launcher.get('tree_kind') != 'installed' or launcher.get('schema_version') != 1
            or not same_path(launcher.get('install_root',''), root)
            or any(record.get(k) != launcher.get(k) for k in ('mode','instance_name','container_runtime','runtime_profile'))
            or not same_path(record.get('launcher_context',''), root / LAUNCHER)
            or not record.get('venv_python') or not same_path(record['venv_python'], launcher.get('venv_python',''))
            or U.read_json(read_file(tree, 'main-computer-install.json')) != record):
        raise RuntimeError(f'ROLLBACK_INSTALL_IDENTITY_MISMATCH: {tree}')
    for key in IDENTITY_PATHS + ('venv_root','venv_python'):
        if not record.get(key) or not Path(record[key]).is_absolute():
            raise RuntimeError(f'ROLLBACK_INSTALL_PATH_REQUIRED: {key}')
    venv = Path(record['venv_root'])
    python = Path(record['venv_python'])
    U.check_ancestry(venv); U.check_ancestry(python)
    if (not venv.is_dir() or not python.is_file() or not python.is_relative_to(venv)
            or not venv.is_relative_to(Path(record['state_root'])) or venv.is_relative_to(root)):
        raise RuntimeError(f'ROLLBACK_RETAINED_ENVIRONMENT_UNAVAILABLE: {venv}')
    return record


@stage('migration-receipt')
def receipt_at(tree, record, contract=None):
    contract = contract or C.read(tree,inventory_at(tree),label='installed')
    revision = C.verify_declaration(contract)
    path = read_file(tree, M.RECEIPT)
    receipt = U.read_json(path)
    if (record.get('install_migration_receipt') != M.RECEIPT
            or U.sha(path) != record.get('install_migration_receipt_sha256')
            or receipt.get('schema') != M.SCHEMA or receipt.get('status') != 'PASS'
            or not same_path(receipt.get('install_root',''), record['install_root'])
            or receipt.get('financial_replay') is not False):
        raise RuntimeError(f'ROLLBACK_MIGRATION_RECEIPT_REQUIRED: {tree}')
    owners = {o.name: o for o in M.OWNERS}
    seen = set()
    for row in receipt['stores']:
        owner = owners.get(row['owner'])
        if (not owner or not owner.owns(row['path']) or row['path'] in seen
                or row['migration']['status'] != 'PASS'
                or row['migration']['to_revision'] != revision):
            raise RuntimeError('ROLLBACK_MIGRATION_REVISION_INCOMPATIBLE: ' + row['path'])
        seen.add(row['path'])
    if {r['owner'] for r in receipt['stores']} != set(owners):
        raise RuntimeError('ROLLBACK_MIGRATION_OWNER_INCOMPATIBLE')
    return receipt


def profile(record):
    value = dict(record.get('modes',{}).get(record['mode'],{}))
    if not value or not same_path(value.pop('python',''), record['venv_python']):
        raise RuntimeError('ROLLBACK_PROFILE_PYTHON_MISMATCH')
    return value


@stage('rollback-preflight')
def plan(root, journal=None, *, active=False):
    root = Path(root).absolute()
    U.check_ancestry(root)
    archive = install_archive_root(root)
    if not active:
        for marker in (archive/'upgrade.active', root/U.PENDING, root/M.PENDING):
            U.check_ancestry(marker)
            if marker.exists():
                raise RuntimeError(f'ROLLBACK_OTHER_OPERATION_PENDING: {marker}')
    current = record_at(root, root)
    if current.get('install_action') != 'upgrade' or not current.get('upgrade_journal'):
        raise RuntimeError('ROLLBACK_IMMEDIATE_UPGRADE_PREDECESSOR_REQUIRED')
    journal = Path(journal or current['upgrade_journal']).absolute()
    if not same_path(journal, current['upgrade_journal']):
        raise RuntimeError('ROLLBACK_JOURNAL_NOT_IMMEDIATE_PREDECESSOR')
    _, upgrade = U.journal_for_root(root, journal)
    if upgrade.get('status') != 'INSTALLED_AWAITING_VERIFICATION' or upgrade.get('financial_replay') is not False:
        raise RuntimeError('ROLLBACK_UPGRADE_NOT_COMPLETED')
    previous = U.previous_tree(root, upgrade)
    target = record_at(previous, root)
    if (upgrade.get('mode') != current['mode']
            or not same_path(upgrade.get('previous_venv',''), target['venv_root'])
            or not same_path(upgrade.get('new_venv',''), current['venv_root'])
            or any(current[k] != target[k] for k in IDENTITY_VALUES)
            or any(not same_path(current[k], target[k]) for k in IDENTITY_PATHS)
            or profile(current) != profile(target)):
        raise RuntimeError('ROLLBACK_INSTALL_RUNTIME_OR_IDENTITY_CHANGED')
    # Reject unsupported targets before a full package scan. This is only
    # early admission, not permission to replace any files. Full raw package
    # hashes, receipts, registration and cold state checks still gate apply.
    current_inventory = inventory_at(root)
    target_inventory = inventory_at(previous)
    current_contract,target_contract = compare_contracts(root, previous, current_inventory, target_inventory)
    receipt_at(root, current,current_contract); receipt_at(previous, target,target_contract)
    with step('verify-current-package', root=root):
        current_package, current_build = package(root)
    with step('verify-predecessor-package', root=previous):
        target_package, target_build = package(previous)
    if current_package != current_inventory or target_package != target_inventory:
        raise RuntimeError('ROLLBACK_PACKAGE_INVENTORY_CHANGED_DURING_PREFLIGHT')
    # Recheck the specific executable contract against the verified packages.
    if compare_contracts(root, previous, current_package, target_package)!=(current_contract,target_contract):
        raise RuntimeError('ROLLBACK_DATA_CONTRACT_CHANGED_DURING_PREFLIGHT')
    if not any(value == target for value in upgrade.get('previous_external_manifests',{}).values()):
        raise RuntimeError('ROLLBACK_PREVIOUS_INSTALL_RECORD_NOT_BOUND_TO_UPGRADE')
    for tree in (root,previous):
        launcher_source = read_file(tree,'scripts/main-computer-start-stop.ps1').read_text(encoding='utf-8-sig')
        if U.PENDING not in launcher_source:
            raise RuntimeError('ROLLBACK_STARTUP_GUARD_UNAVAILABLE')
    for rel in LAUNCH_FILES:
        read_file(previous, rel)
    # Stage creates a new receipt for the target data revision before commit.
    # The historical record remains untouched until staged data is verified.
    return {'root':root, 'previous':previous, 'upgrade':upgrade, 'source_journal':journal,
            'current':current,'target':target, 'current_package':current_package,'target_package':target_package,
            'current_build':current_build,'target_build':target_build,
            'current_contract':current_contract,'target_contract':target_contract,
            'current_user_contract':F.read_contract(root,current_package),
            'target_user_contract':F.read_contract(previous,target_package)}


def summary(p):
    return {'root':str(p['root']), 'previous':str(p['previous']), 'source_journal':str(p['source_journal']),
            'current_build':p['current_build'], 'target_build':p['target_build'],
            'current_venv':p['current']['venv_root'], 'target_venv':p['target']['venv_root'],
            'migration_compatibility':{'owner':C.OWNER, 'current_revision':C.verify_declaration(p['current_contract']),
                'target_revision':C.verify_declaration(p['target_contract']), 'cold_store_validation_required':True},
            'user_file_policy':'retain compatible; preserve incompatible in displaced tree; restore verified original if available',
            'external_state':'retained; never rewound', 'financial_replay':False, 'writes':False}


@stage('inventory-current-data')
def user_files(root, inventory):
    result = {}
    aliases = {x.casefold(): x for x in inventory}
    seen = set()
    for rel, path in U.files(root):
        item_begin(rel)
        R.safe_relative(rel)
        key = rel.casefold()
        if key in seen or path.stat().st_nlink != 1:
            raise RuntimeError(f'ROLLBACK_UNSAFE_OR_ALIASED_PATH: {rel}')
        seen.add(key)
        if key in aliases:
            if aliases[key] != rel or U.sha(path) != inventory[rel]:
                raise RuntimeError(f'ROLLBACK_PACKAGE_CHANGED: {rel}')
        else:
            result[rel] = U.sha(path)
        item_done()
    if not set(aliases) <= seen:
        raise RuntimeError('ROLLBACK_PACKAGE_FILE_MISSING')
    return result


def sqlite_schema(path):
    R.verify_sqlite(path)
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1', uri=True)) as c:
        return (c.execute('PRAGMA user_version').fetchone()[0],
                c.execute('PRAGMA application_id').fetchone()[0],
                c.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT GLOB 'sqlite_*' ORDER BY type,name").fetchall())


@stage('validate-data-compatibility')
def validate_data(root, logical_root, previous, state, contract=None):
    revision = C.verify_declaration(contract or C.declaration())
    # All known migration scopes, including runtime-created scopes. No write
    # and no adoption of a legacy/unknown database during software rollback.
    registered = set()
    for owner in M.OWNERS:
        for path in owner.paths(root, logical_root):
            rel = path.relative_to(root).as_posix()
            item_begin(rel)
            if not owner.owns(rel) or rel not in state:
                raise RuntimeError(f'ROLLBACK_MIGRATION_STORE_MISSING: {rel}')
            M._quiescent_file(path)
            R.verify_sqlite(path)
            C.validate(path,revision)
            registered.add(rel)
    for rel in state:
        item_begin(rel)
        path = read_file(root, rel)
        if path.name.endswith(('-wal','-shm','-journal')):
            raise RuntimeError(f'ROLLBACK_SQLITE_SIDECAR_PRESENT: {rel}')
        with path.open('rb') as f:
            sqlite = f.read(16) == b'SQLite format 3\x00'
        if rel not in registered and (sqlite or path.suffix.lower() in ('.sqlite','.sqlite3','.db')):
            if not sqlite or not (previous / rel).is_file():
                raise RuntimeError(f'ROLLBACK_UNREGISTERED_DATABASE_COMPATIBILITY_UNKNOWN: {rel}')
            old = read_file(previous, rel)
            if sqlite_schema(path) != sqlite_schema(old):
                raise RuntimeError(f'ROLLBACK_UNREGISTERED_DATABASE_SCHEMA_CHANGED: {rel}')
        item_done()
    return sorted(registered)


@stage('transform-staged-data')
def stage_data(stage_root, logical_root, scopes, state, current_contract,target_contract):
    """Transform only registered databases and bind the new receipt to stage."""
    target_state = dict(state)
    rows=[]
    for rel in scopes:
        item_begin(rel)
        path=read_file(stage_root,rel)
        M._quiescent_file(path)
        before=U.sha(path)
        if before!=state[rel]: raise RuntimeError(f'ROLLBACK_STAGED_SOURCE_CHANGED: {rel}')
        witness=M.OWNERS[0].witness(path)
        result=C.transform(path,current_contract,target_contract)
        M._quiescent_file(path)
        C.validate(path,C.verify_declaration(target_contract))
        R.verify_sqlite(path)
        after=M.OWNERS[0].witness(path)
        if after!=witness: raise RuntimeError(f'ROLLBACK_ROW_PRESERVATION_FAILED: {rel}')
        target_state[rel]=U.sha(path)
        rows.append({'owner':C.OWNER,'path':rel,'before_sha256':before,'after_sha256':target_state[rel],
                     'migration':result,'before_rows':witness,'after_rows':after})
        print(f'MC ROLLBACK STORE {rel} from={result["from_revision"]} to={result["to_revision"]} '
              f'reverted={result["reverted"]} rows={after["rows"]}',flush=True)
        item_done()
    receipt={'schema':M.SCHEMA,'install_root':str(logical_root),'status':'PASS','financial_replay':False,
             'stores':rows,'started_at':R.now(),'finished_at':R.now()}
    U.atomic_json(stage_root/M.RECEIPT,receipt)
    return target_state


@stage('verify-tree')
def check_payload(tree, root, package_files, state, manifest):
    if U.old_inventory(tree) != package_files:
        raise RuntimeError('ROLLBACK_PACKAGE_INVENTORY_CHANGED')
    if user_files(tree, package_files) != state:
        raise RuntimeError('ROLLBACK_STATE_HASH_MISMATCH')
    if record_at(tree, root) != manifest:
        raise RuntimeError('ROLLBACK_MANIFEST_CHANGED')
    receipt_at(tree, manifest)


class WindowsMetadata:
    """Only installation registration changes. Gateway secrets remain live."""
    def __init__(self, root): self.root = root
    def paths(self, record):
        return (Path(record['instance_root'])/'manifests/main-computer-install.json',
                tool_paths().manifests/f"{safe_name(record['instance_name'])}-{record['mode']}.json")
    @stage('validate-gateway-registration')
    def capture(self, p):
        from main_computer import onlyoffice_deployment as D
        root, mode = self.root, p['current']['mode']
        current = D.read_policy(domain(mode).state(D.state_path()))
        prior = p['upgrade'].get('previous_gateway_policy')
        for policy, hashes in ((current,p['current_package']), (prior,p['target_package'])):
            if (not policy or policy.get('mode') != 'hardened' or policy.get('primary') != mode
                    or policy.get('gateway_domain') != domain(mode).name or set(policy.get('roots',{})) != {mode}
                    or not same_path(policy['roots'][mode], root) or not policy.get('fingerprint')
                    or any(hashes.get(rel) != digest for rel,digest in policy['fingerprint'].items())):
                raise RuntimeError('ROLLBACK_GATEWAY_POLICY_NOT_BOUND_TO_PACKAGE')
        before, after = {}, {}
        for path in self.paths(p['current']):
            U.check_ancestry(path)
            value = U.read_json(path) if path.is_file() else None
            # Shared manifest owned by another lane is not ours to modify.
            if value is not None and (value.get('mode') != mode or not same_path(value.get('install_root',''),root)):
                continue
            if value != p['current']:
                raise RuntimeError(f'ROLLBACK_EXTERNAL_MANIFEST_MISMATCH: {path}')
            before[str(path)] = value; after[str(path)] = p['target']
        if str(self.paths(p['current'])[1]) not in before:
            raise RuntimeError('ROLLBACK_MODE_MANIFEST_REQUIRED')
        return {'before_policy':current,'after_policy':prior,'before':before,'after':after}
    @stage('publish-gateway-registration')
    def publish(self, record, *, undo=False):
        from main_computer import onlyoffice_deployment as D
        from tools import mcel_onlyoffice_deployment as T
        meta = record['metadata']; mode = record['current']['mode']
        state = domain(mode).state(D.state_path())
        expected, desired = ('after','before') if undo else ('before','after')
        allowed = {str(p) for p in self.paths(record['current'])}
        if set(meta[expected]) != set(meta[desired]) or not set(meta[desired]) <= allowed:
            raise RuntimeError('ROLLBACK_METADATA_PATH_MISMATCH')
        with T.transition_lock(state):
            policy = D.read_policy(state)
            if policy not in (meta[expected+'_policy'],meta[desired+'_policy']):
                raise RuntimeError('ROLLBACK_GATEWAY_POLICY_CHANGED')
            D.verify_source(meta[desired+'_policy'],self.root)
            for name, value in meta[desired].items():
                path = Path(name); U.check_ancestry(path)
                current = U.read_json(path) if path.is_file() else None
                if current not in (meta[expected][name],value):
                    raise RuntimeError(f'ROLLBACK_EXTERNAL_MANIFEST_CHANGED: {path}')
            if policy != meta[desired+'_policy']:
                T.private_write(state,D.POLICY_NAME,meta[desired+'_policy'])
            for name,value in meta[desired].items():
                U.atomic_json(Path(name),value)


def save(journal, record, status, **extra):
    record.update(status=status, **extra)
    U.atomic_json(journal,record)
    print(f'MC ROLLBACK {status} journal={journal}',flush=True)


def marker(root,journal):
    U.atomic_json(root/U.PENDING, {'journal':str(journal),'kind':'software-rollback'})


def release(root,journal,lock):
    if lock.read_text(encoding='utf-8') != str(journal):
        raise RuntimeError('ROLLBACK_LOCK_CHANGED')
    path = root/U.PENDING
    if path.exists():
        if U.read_json(path).get('journal') != str(journal):
            raise RuntimeError('ROLLBACK_STARTUP_MARKER_CHANGED')
        path.unlink()
    lock.unlink()


@stage('undo-precommit-swap')
def undo(root,work,journal,record,metadata):
    prior, failed = work/'displaced',work/'failed'
    if prior.exists():
        check_payload(prior,root,record['current_package'],record['state'],record['current'])
        if root.exists():
            if U.read_json(read_file(root,U.PENDING)).get('journal') != str(journal):
                raise RuntimeError('ROLLBACK_STARTUP_MARKER_REQUIRED')
            check_payload(root,root,record['target_package'],record.get('target_state',record['state']),record['target'])
            if 'target_deferred_sha256' in record and F.marker_hash(root)!=record['target_deferred_sha256']:
                raise RuntimeError('ROLLBACK_DEFERRED_INDEX_CHANGED')
            if failed.exists(): raise RuntimeError('ROLLBACK_FAILED_TREE_EXISTS')
            root.rename(failed)
        prior.rename(root)
    check_payload(root,root,record['current_package'],record['state'],record['current'])
    if 'source_deferred_sha256' in record and F.marker_hash(root)!=record['source_deferred_sha256']:
        raise RuntimeError('ROLLBACK_ORIGINAL_DEFERRED_INDEX_CHANGED')
    metadata.publish(record,undo=True)
    save(journal,record,'ABORTED')


@stage('execute-rollback')
def apply(root, lifecycle, metadata, journal=None, *, checkpoint=lambda phase: None):
    p = plan(root,journal)
    root = p['root']; archive = install_archive_root(root)
    work = archive/('software-rollback-'+uuid4().hex)
    with step('create-private-recovery-point', root=work):
        R.private_dir(work)
    with step('detect-running-installation', root=root):
        was_running = lifecycle.running()
    j, lock, stage = work/'journal.json',archive/'upgrade.active',work/'stage'
    record = {'schema':SCHEMA,'id':work.name.removeprefix('software-rollback-'),'pid':os.getpid(),
              'root':str(root),'source_journal':str(p['source_journal']),'financial_replay':False,
              'was_running':was_running,'current':p['current'],'target':p['target'],
              'current_package':p['current_package'],'target_package':p['target_package'],
              'current_build':p['current_build'],'target_build':p['target_build'],
              'metadata':metadata.capture(p)}
    save(j,record,'PREPARING')
    with lock.open('x',encoding='utf-8') as f:
        f.write(str(j));f.flush();os.fsync(f.fileno())
    stopped = False
    try:
        if (root/U.PENDING).exists() or (root/M.PENDING).exists():
            raise RuntimeError('ROLLBACK_OTHER_OPERATION_PENDING')
        marker(root,j)
        with step('stop-selected-installation', root=root):
            lifecycle.stop(); lifecycle.stopped(); stopped=True
        checkpoint('after-stop')
        # Re-evaluate after acquiring the shared installer lock and stopping.
        fresh = plan(root,p['source_journal'],active=True)
        if fresh != p or metadata.capture(fresh) != record['metadata']:
            raise RuntimeError('ROLLBACK_PREFLIGHT_CHANGED')
        state = user_files(root,p['current_package'])
        scopes = validate_data(root,root,p['previous'],state,p['current_contract'])
        source_deferred_hash = F.marker_hash(root)
        F.pending(root,root)
        with step('check-staging-disk-space', root=work):
            needed = sum((p['previous']/rel).stat().st_size for rel in p['target_package']) + sum((root/rel).stat().st_size for rel in state)
            if shutil.disk_usage(work).free < needed:
                raise RuntimeError(f'ROLLBACK_INSUFFICIENT_SPACE: required={needed}')
        R.private_dir(stage)
        with step('copy-predecessor-software', root=stage, total=len(p['target_package'])):
            for rel,digest in p['target_package'].items():
                item_begin(rel)
                src = read_file(p['previous'],rel); dst=stage/rel
                dst.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src,dst)
                if U.sha(dst)!=digest: raise RuntimeError(f'ROLLBACK_PACKAGE_COPY_MISMATCH: {rel}')
                item_done()
        U.write_inventory(stage,p['target_package'])
        with step('carry-current-data-and-acls', root=stage):
            carried=U.carry_state(root,stage,p['target_package'])
        if carried['carried_files']!=state: raise RuntimeError('ROLLBACK_STATE_COPY_MISMATCH')
        for rel in LAUNCH_FILES:
            dst=stage/rel; dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(read_file(p['previous'],rel),dst)
        target_state=stage_data(stage,root,scopes,state,p['current_contract'],p['target_contract'])
        with step('select-compatible-user-files', root=stage):
            target_state,deferred,target_deferred_hash=F.revert(root,p['previous'],stage,target_state,p['upgrade'],
                p['current_user_contract'],p['target_user_contract'],record['id'])
        target_record=dict(p['target'],install_migration_receipt_sha256=U.sha(stage/M.RECEIPT))
        record['target']=target_record
        # Only the receipt binding changes from the verified historical record.
        record['metadata']['after']={key:target_record for key in record['metadata']['after']}
        U.atomic_json(stage/MANIFEST,target_record); U.atomic_json(stage/'main-computer-install.json',target_record)
        marker(stage,j)
        check_payload(stage,root,p['target_package'],target_state,target_record)
        validate_data(stage,root,p['previous'],target_state,p['target_contract'])
        lifecycle.stopped()
        check_payload(root,root,p['current_package'],state,p['current'])
        if F.marker_hash(root)!=source_deferred_hash or F.marker_hash(stage)!=target_deferred_hash:
            raise RuntimeError('ROLLBACK_DEFERRED_INDEX_CHANGED')
        save(j,record,'COMMITTING',state=state,target_state=target_state,migration_scopes=scopes,
             deferred_user_files=deferred,source_deferred_sha256=source_deferred_hash,target_deferred_sha256=target_deferred_hash)
        with step('retain-displaced-software', root=root):
            root.rename(work/'displaced'); checkpoint('after-displace')
        with step('publish-rollback-tree', root=root):
            stage.rename(root); checkpoint('after-publish')
        metadata.publish(record); checkpoint('after-metadata')
        check_payload(root,root,p['target_package'],target_state,target_record)
        if F.marker_hash(root)!=target_deferred_hash:
            raise RuntimeError('ROLLBACK_DEFERRED_INDEX_CHANGED')
        save(j,record,'COMMITTED',startup_verified=None)
    except Exception as exc:
        if record['status']=='COMMITTING': undo(root,work,j,record,metadata)
        else: save(j,record,'ABORTED',error=str(exc))
        # Never remove an unexpected marker from another operation.
        release(root,j,lock)
        if stopped and record['was_running']:
            try:
                with step('restart-original-installation', root=root):
                    lifecycle.start()
            except Exception as restart_error:
                save(j, record, 'ABORTED', error=str(exc), restart_error=str(restart_error))
                raise RuntimeError(f'ROLLBACK_ABORT_RESTART_FAILED: original_error={exc}; restart_error={restart_error}; journal={j}') from exc
        raise
    # Once startup is possible, never automatically undo the selected tree.
    checkpoint('after-commit')
    release(root,j,lock)
    try:
        with step('start-and-verify-rolled-back-installation', root=root):
            lifecycle.start()
    except Exception as exc:
        save(j,record,'COMMITTED',startup_verified=False,startup_error=str(exc)); raise
    save(j,record,'COMMITTED',startup_verified=True,finished_at=R.now())
    return {**summary(p),'writes':True,'journal':str(j),'displaced':str(work/'displaced'),
            'state_files_preserved':len(state),'deferred_user_files':deferred,'startup_verified':True}


@stage('read-active-journal')
def active_record(root):
    archive=install_archive_root(root); lock=archive/'upgrade.active'; U.check_ancestry(lock)
    j=Path(lock.read_text(encoding='utf-8')); U.check_ancestry(j)
    work=j.parent
    if (j.name!='journal.json' or work.parent!=archive or not re.fullmatch('software-rollback-[0-9a-f]{32}',work.name)):
        raise RuntimeError('ROLLBACK_ACTIVE_JOURNAL_REQUIRED')
    R.require_private_dir(work); record=U.read_json(j)
    if (record.get('schema')!=SCHEMA or not same_path(record.get('root',''),root)
            or work.name!='software-rollback-'+record.get('id','') or record.get('financial_replay') is not False):
        raise RuntimeError('ROLLBACK_JOURNAL_IDENTITY_MISMATCH')
    return archive,lock,j,work,record


@stage('recover-interrupted-rollback')
def recover(root,lifecycle,metadata,*,execute=False,pid_alive=U.installer_pid_alive):
    archive,lock,j,work,record=active_record(root)
    if pid_alive(record['pid']): raise RuntimeError('ROLLBACK_ORIGINAL_PROCESS_STILL_RUNNING')
    if record['status'] not in ('PREPARING','COMMITTING','COMMITTED','ABORTED'):
        raise RuntimeError('ROLLBACK_UNKNOWN_JOURNAL_STATE')
    if not execute: return {'journal':str(j),'status':record['status'],'writes':False}
    with R.recovery_claim(work/'recover.active'):
        if lock.read_text(encoding='utf-8')!=str(j): raise RuntimeError('ROLLBACK_LOCK_CHANGED')
        record=U.read_json(j)
        status=record['status']
        if status=='COMMITTING':
            # If root is absent, the old tree has already been stopped and
            # moved. Never invoke a missing installed launcher.
            lifecycle.stopped()
            undo(root,work,j,record,metadata)
        elif status=='PREPARING':
            if record_at(root,root)!=record['current']:
                raise RuntimeError('ROLLBACK_RECOVERY_INSTALL_CHANGED')
            with step('stop-selected-installation', root=root):
                lifecycle.stop(); lifecycle.stopped()
            save(j,record,'ABORTED')
        elif status=='COMMITTED' and (root/U.PENDING).exists():
            lifecycle.stopped()
            check_payload(root,root,record['target_package'],record.get('target_state',record['state']),record['target'])
            if 'target_deferred_sha256' in record and F.marker_hash(root)!=record['target_deferred_sha256']:
                raise RuntimeError('ROLLBACK_DEFERRED_INDEX_CHANGED')
            metadata.publish(record)
        elif status not in ('COMMITTED','ABORTED'):
            raise RuntimeError('ROLLBACK_UNKNOWN_JOURNAL_STATE')
        release(root,j,lock)
        if (record['was_running'] or status=='COMMITTED') and not lifecycle.running():
            with step('start-and-verify-recovered-installation', root=root):
                lifecycle.start()
        return {'journal':str(j),'status':'RECOVERED','writes':True}
