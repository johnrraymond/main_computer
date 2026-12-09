"""Installer-wide migration dispatch over explicitly owned install-local stores.

Run on a disposable staged tree before upgrade publication, or on a newly
installed tree before the first launcher is created. Never scan external
instance storage, WSL, Docker, wallets, or remote ledgers.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import sqlite3
from contextlib import closing
from main_computer import navigation_receipt_migrations as navigation
from .upgrade import atomic_json, check_ancestry, read_json, sha

RECEIPT = 'runtime/install-lifecycle/migration-receipt.json'
PENDING = 'runtime/install-lifecycle/migration-pending.json'
SCHEMA = 'mc.install-state-migrations.v1'
SIDECARS = ('-wal', '-shm', '-journal')


def _plain_file(path):
    check_ancestry(path)
    if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise RuntimeError(f'MIGRATION_UNSAFE_FILE: {path}')


def _quiescent_file(path):
    _plain_file(path)
    for suffix in SIDECARS:
        side = path.with_name(path.name + suffix)
        check_ancestry(side)
        if side.exists():
            raise RuntimeError(f'MIGRATION_SQLITE_SIDECAR_PRESENT: {side}; recover the stopped database before upgrading')
    if path.is_file() and path.stat().st_size:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as c:
            mode = c.execute('PRAGMA journal_mode').fetchone()[0]
            if mode.lower() != 'delete':
                raise RuntimeError(f'MIGRATION_UNSUPPORTED_JOURNAL_MODE: {path}: {mode}')


def navigation_paths(root, logical_root):
    from main_computer.config import DEFAULT_ONLYOFFICE_STORAGE_ROOT
    library = Path(os.environ.get('MAIN_COMPUTER_ONLYOFFICE_STORAGE_ROOT', str(DEFAULT_ONLYOFFICE_STORAGE_ROOT)))
    if not library.is_absolute():
        library = logical_root / library
    # Scope is keyed by the eventual installed library path, never the staging
    # directory. No workbook directory or external library is opened/written.
    default = navigation.database_path(root, library)
    base = root / navigation.BASE
    check_ancestry(base)
    result = {default}
    if base.exists():
        if not base.is_dir():
            raise RuntimeError(f'MIGRATION_OWNER_ROOT_NOT_DIRECTORY: {base}')
        for scope in base.iterdir():
            check_ancestry(scope)
            if not scope.is_dir() or not re.fullmatch(r'[0-9a-f]{64}', scope.name):
                raise RuntimeError(f'MIGRATION_UNKNOWN_NAVIGATION_SCOPE: {scope}')
            db = scope / navigation.DB_NAME
            if any((scope / (navigation.DB_NAME + suffix)).exists() for suffix in SIDECARS) or db.exists():
                result.add(db)
    return sorted(result, key=lambda p: p.as_posix())


def navigation_owns(rel):
    p = Path(rel)
    return (len(p.parts) == len(navigation.BASE.parts) + 2
            and p.parts[:-2] == navigation.BASE.parts
            and re.fullmatch(r'[0-9a-f]{64}', p.parts[-2]) is not None
            and p.name == navigation.DB_NAME)


@dataclass(frozen=True)
class Owner:
    name: str
    paths: object
    owns: object
    migrate: object
    validate: object
    witness: object
    revision: object


OWNERS = (Owner('navigation-export-receipts', navigation_paths, navigation_owns,
                navigation.migrate_store, navigation.validate, navigation.logical_digest,
                lambda: len(navigation.REGISTRY)),)


def _witness_before(owner, path):
    if not path.is_file() or not path.stat().st_size:
        return None
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as c:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE name NOT GLOB 'sqlite_*' LIMIT 1").fetchone():
            return None
    return owner.witness(path)


def run(root, logical_root, *, carried=None):
    root, logical_root = Path(root).absolute(), Path(logical_root).absolute()
    check_ancestry(root)
    from .install_data_contract import validate_shipped
    validate_shipped(root)
    check_ancestry(root / RECEIPT)
    check_ancestry(root / PENDING)
    if (root / PENDING).exists() or (root / RECEIPT).exists():
        raise RuntimeError('INSTALL_MIGRATION_PRIOR_ATTEMPT_PRESENT')
    # No concurrent process may launch a partially initialized new tree.
    atomic_json(root / PENDING, {'schema': SCHEMA, 'status': 'PENDING', 'install_root': str(logical_root)})
    report = {'schema': SCHEMA, 'install_root': str(logical_root), 'status': 'RUNNING',
              'financial_replay': False, 'stores': [], 'started_at': datetime.now(timezone.utc).isoformat()}
    atomic_json(root / RECEIPT, report)
    print(f'MC INSTALL MIGRATIONS BEGIN report={root / RECEIPT}', flush=True)
    seen = set()
    try:
        for owner in OWNERS:
            for path in owner.paths(root, logical_root):
                rel = path.relative_to(root).as_posix()
                if not owner.owns(rel) or rel in seen:
                    raise RuntimeError(f'MIGRATION_OWNER_COLLISION: {rel}')
                seen.add(rel)
                _quiescent_file(path)
                before = sha(path) if path.exists() else None
                if carried is not None and before != carried.get(rel):
                    raise RuntimeError(f'MIGRATION_STAGED_SOURCE_MISMATCH: {rel}')
                print(f'MC INSTALL MIGRATION {owner.name} {rel} BEGIN', flush=True)
                witness = _witness_before(owner, path)
                result = owner.migrate(path)
                _quiescent_file(path)
                after_witness = owner.witness(path)
                if witness is not None and witness != after_witness:
                    raise RuntimeError(f'MIGRATION_ROW_PRESERVATION_FAILED: {rel} expected={witness} observed={after_witness}')
                owner.validate(path)
                row = {'owner': owner.name, 'path': rel, 'before_sha256': before,
                       'after_sha256': sha(path), 'migration': result, 'before_rows': witness, 'after_rows': after_witness}
                report['stores'].append(row)
                print(f'MC INSTALL MIGRATION {owner.name} PASS from={result["from_revision"]} to={result["to_revision"]} applied={result["applied"]} adopted={result.get("adopted_revision")} rows={after_witness["rows"]}', flush=True)
                atomic_json(root / RECEIPT, report)
        report.update(status='PASS', finished_at=datetime.now(timezone.utc).isoformat())
        atomic_json(root / RECEIPT, report)
        validate_receipt(root, report, logical_root=logical_root, prestart=True, carried=carried)
        (root / PENDING).unlink()
        print(f'MC INSTALL MIGRATIONS PASS stores={len(report["stores"])} report={root / RECEIPT}', flush=True)
        return report
    except BaseException as exc:
        report.update(status='FAIL', reason=str(exc), finished_at=datetime.now(timezone.utc).isoformat())
        atomic_json(root / RECEIPT, report)
        print(f'MC INSTALL MIGRATIONS FAIL {type(exc).__name__}: {exc} report={root / RECEIPT}', flush=True)
        raise


def validate_receipt(root, report=None, *, logical_root=None, prestart=False, carried=None):
    root = Path(root).absolute()
    logical_root = Path(logical_root or root).absolute()
    _plain_file(root / RECEIPT)
    observed = read_json(root / RECEIPT)
    if report is not None and observed != report:
        raise RuntimeError('INSTALL_MIGRATION_RECEIPT_CHANGED')
    report = observed
    if (report.get('schema') != SCHEMA or report.get('status') != 'PASS'
            or Path(report.get('install_root', '')).resolve() != logical_root.resolve()
            or report.get('financial_replay') is not False or not isinstance(report.get('stores'), list)):
        raise RuntimeError('INSTALL_MIGRATION_RECEIPT_INVALID')
    owners = {owner.name: owner for owner in OWNERS}
    seen = set()
    for row in report['stores']:
        rel = row['path']
        owner = owners.get(row['owner'])
        if not owner or not owner.owns(rel) or rel in seen:
            raise RuntimeError('INSTALL_MIGRATION_RECEIPT_UNKNOWN_STORE: ' + rel)
        seen.add(rel)
        path = root / rel
        _plain_file(path)
        if not path.is_file():
            raise RuntimeError('INSTALL_MIGRATION_STORE_MISSING: ' + rel)
        if (row['migration']['status'] != 'PASS' or row['migration']['to_revision'] != owner.revision()):
            raise RuntimeError('INSTALL_MIGRATION_REVISION_MISMATCH: ' + rel)
        if carried is not None and row['before_sha256'] != carried.get(rel):
            raise RuntimeError('INSTALL_MIGRATION_ORIGINAL_HASH_MISMATCH: ' + rel)
        if prestart:
            _quiescent_file(path)
            if sha(path) != row['after_sha256'] or owner.witness(path) != row['after_rows']:
                raise RuntimeError('INSTALL_MIGRATION_RESULT_CHANGED: ' + rel)
            if row['before_rows'] is not None and row['before_rows'] != row['after_rows']:
                raise RuntimeError('INSTALL_MIGRATION_ROWS_CHANGED: ' + rel)
        owner.validate(path)
    # Require every real owner and every pre-existing scope to be represented.
    # The default scope may change after installation if user configuration
    # changes; a new runtime-created scope still uses the same owner registry.
    if {row['owner'] for row in report['stores']} != set(owners):
        raise RuntimeError('INSTALL_MIGRATION_OWNER_MISSING')
    if prestart:
        for owner in OWNERS:
            expected = {p.relative_to(root).as_posix() for p in owner.paths(root, logical_root)}
            if not expected <= seen:
                raise RuntimeError('INSTALL_MIGRATION_STORE_NOT_REPORTED: ' + str(sorted(expected - seen)))
    return report


def validate_installed(root, *, prestart=False):
    root = Path(root).absolute()
    from .install_data_contract import validate_shipped
    validate_shipped(root)
    path = root / 'runtime/main-computer-install.json'
    _plain_file(path)
    record = read_json(path)
    if (record.get('install_action') not in ('new', 'fresh', 'upgrade')
            or Path(record.get('install_root', '')).resolve() != root.resolve()
            or record.get('install_migration_receipt') != RECEIPT
            or (root / PENDING).exists()):
        raise RuntimeError('INSTALL_MIGRATION_INSTALL_RECORD_INVALID')
    _plain_file(root / RECEIPT)
    if sha(root / RECEIPT) != record.get('install_migration_receipt_sha256'):
        raise RuntimeError('INSTALL_MIGRATION_RECEIPT_HASH_MISMATCH')
    return validate_receipt(root, prestart=prestart)


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description='Read-only verification of installed migration receipt')
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--prestart', action='store_true')
    args = parser.parse_args(argv)
    try:
        report = validate_installed(args.root, prestart=args.prestart)
        print(f'MC INSTALL MIGRATION VERIFY PASS stores={len(report["stores"])} report={args.root / RECEIPT}', flush=True)
        return 0
    except (RuntimeError, OSError, ValueError, KeyError, sqlite3.Error) as exc:
        print(f'MC INSTALL MIGRATION VERIFY FAIL {type(exc).__name__}: {exc}', flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
