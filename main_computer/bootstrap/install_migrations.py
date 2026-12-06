"""Canonical ordered transactional migrations of one owned SQLite store.

Independent data revisions, not MC release numbers. Store owners supply an
immutable registry and, optionally, explicit revision-one legacy checks.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sqlite3

LEDGER = 'mc_schema_migrations'


class MigrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Migration:
    revision: int
    name: str
    statements: tuple[str, ...]
    checks: tuple[tuple[str, int], ...]

    @property
    def checksum(self):
        payload = (self.revision, self.name, self.statements, self.checks)
        return hashlib.sha256(json.dumps(payload, separators=(',', ':'), ensure_ascii=True).encode()).hexdigest()


def _registry(migrations):
    entries = tuple(migrations)
    if not entries or any(type(m.revision) is not int or m.revision != i or not m.name
                          or not m.statements or not m.checks for i, m in enumerate(entries, 1)):
        raise MigrationError('REGISTRY_NOT_CONTIGUOUS: expected revisions 1..N with statements and checks')
    if len({m.name for m in entries}) != len(entries):
        raise MigrationError('DUPLICATE_MIGRATION_NAME')
    return entries


def _authorizer(action, arg1, arg2, database, trigger):
    # Trusted source SQL, not a sandbox. Prevent accidental transaction escape,
    # extra database attachments and changes to the authority's own ledger.
    denied = {sqlite3.SQLITE_TRANSACTION, sqlite3.SQLITE_SAVEPOINT,
              sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_PRAGMA}
    if action in denied or LEDGER in (arg1, arg2):
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def _read_only(action, arg1, arg2, database, trigger):
    if LEDGER in (arg1, arg2) or action not in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ,
                                               sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE):
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def _validate_checks(conn, revision, checks):
    conn.set_authorizer(_read_only)
    try:
        for index, (sql, expected) in enumerate(checks, 1):
            try:
                rows = conn.execute(sql).fetchall()
            except sqlite3.Error as exc:
                raise MigrationError(f'VALIDATION_SQL_FAILED revision={revision} check={index}: {exc}') from exc
            if rows != [(expected,)]:
                raise MigrationError(f'VALIDATION_FAILED revision={revision} check={index} expected={[(expected,)]!r} observed={rows!r}')
    finally:
        conn.set_authorizer(None)


def _validate(conn, migration):
    _validate_checks(conn, migration.revision, migration.checks)

def _apply_one(conn, migration):
    conn.set_authorizer(_authorizer)
    try:
        for index, sql in enumerate(migration.statements, 1):
            try:
                conn.execute(sql)
            except sqlite3.Error as exc:
                raise MigrationError(f'MIGRATION_SQL_FAILED revision={migration.revision} statement={index}: {exc}') from exc
        _validate(conn, migration)
    finally:
        conn.set_authorizer(None)
    conn.execute(f'INSERT INTO {LEDGER} VALUES (?, ?, ?)',
                 (migration.revision, migration.name, migration.checksum))


def _history(conn, entries):
    history = conn.execute(f'SELECT revision, name, checksum FROM {LEDGER} ORDER BY revision').fetchall()
    current = len(history)
    if current > len(entries) or any(row[0] > len(entries) for row in history):
        raise MigrationError(f'FUTURE_STORE_REVISION: observed={history[-1][0]} supported={len(entries)}')
    for i, row in enumerate(history):
        m = entries[i]
        expected = (m.revision, m.name, m.checksum)
        if row != expected:
            raise MigrationError(f'MIGRATION_HISTORY_MISMATCH expected={expected!r} observed={row!r}')
    return current


def _names(conn):
    return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE name NOT GLOB 'sqlite_*'")}


def _integrity(conn):
    if conn.execute('PRAGMA foreign_key_check').fetchone() is not None:
        raise MigrationError('FOREIGN_KEY_VALIDATION_FAILED')
    if conn.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
        raise MigrationError('SQLITE_INTEGRITY_VALIDATION_FAILED')


def verify(path, migrations, *, legacy_v1=None):
    """Read-only validation, never initialize or repair the store."""
    entries = _registry(migrations)
    conn = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=10, isolation_level=None)
    try:
        conn.execute('BEGIN')
        if LEDGER not in _names(conn):
            if not legacy_v1 or len(entries) != 1:
                raise MigrationError('UNTRACKED_NONEMPTY_STORE: explicit owner adoption required')
            _validate_checks(conn, 1, legacy_v1)
            _validate(conn, entries[0])
            return {'revision': 1, 'tracked': False}
        current = _history(conn, entries)
        if current != len(entries):
            raise MigrationError(f'MIGRATION_REQUIRED: current={current} target={len(entries)}')
        _validate(conn, entries[-1])
        return {'revision': current, 'tracked': True}
    finally:
        conn.close()


def migrate(path: Path, migrations, *, target=None, legacy_v1=None):
    """Upgrade one owned store, atomically including the migration ledger.

    Missing/empty stores start at zero. Legacy adoption is opt-in, requires
    owner-supplied exact baseline checks and records revision one in the same
    transaction. All pending steps commit together or none do.
    """
    entries = _registry(migrations)
    target = len(entries) if target is None else target
    if type(target) is not int or not 1 <= target <= len(entries):
        raise MigrationError(f'UNKNOWN_TARGET_REVISION: {target!r}')
    path = Path(path)
    conn = sqlite3.connect(path, timeout=10, isolation_level=None)
    try:
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('PRAGMA synchronous=FULL')
        conn.execute('BEGIN IMMEDIATE')
        names = _names(conn)
        adopted = False
        if LEDGER not in names:
            if names:
                if not legacy_v1:
                    raise MigrationError('UNTRACKED_NONEMPTY_STORE: explicit owner adoption required')
                _validate_checks(conn, 1, legacy_v1)
                _validate(conn, entries[0])
                adopted = True
            conn.execute(f'CREATE TABLE {LEDGER} (revision INTEGER PRIMARY KEY, name TEXT NOT NULL, checksum TEXT NOT NULL)')
            if adopted:
                m = entries[0]
                conn.execute(f'INSERT INTO {LEDGER} VALUES (?, ?, ?)', (m.revision, m.name, m.checksum))
        current = _history(conn, entries)
        if current > target:
            raise MigrationError(f'DOWNGRADE_REFUSED: current={current} target={target}')
        applied = []
        for m in entries[current:target]:
            _apply_one(conn, m)
            applied.append(m.revision)
        _validate(conn, entries[target-1])
        _integrity(conn)
        conn.commit()
        result = {'from_revision': current, 'to_revision': target, 'applied': applied,
                  'status': 'PASS', 'store': path.name}
        if adopted:
            result['adopted_revision'] = 1
        return result
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.close()


@dataclass(frozen=True)
class ReverseMigration:
    """Explicit, owner-certified transition from revision N to N-1.

    Preconditions must rule out data that cannot be represented at N-1.
    The owner's witness must cover all non-regenerable semantic information.
    """
    revision: int
    forward_checksum: str
    statements: tuple[str, ...]
    prechecks: tuple[tuple[str, int], ...]
    checks: tuple[tuple[str, int], ...]

    @property
    def checksum(self):
        payload = (self.revision, self.forward_checksum, self.statements, self.prechecks, self.checks)
        return hashlib.sha256(json.dumps(payload, separators=(',', ':'), ensure_ascii=True).encode()).hexdigest()


def reverse_registry(migrations, reverses):
    entries = _registry(migrations)
    result = {}
    for r in reverses:
        if (type(r.revision) is not int or not 2 <= r.revision <= len(entries)
                or r.revision in result or r.forward_checksum != entries[r.revision-1].checksum
                or not r.statements or not r.prechecks or not r.checks):
            raise MigrationError(f'INVALID_REVERSE_REGISTRATION: {r.revision}')
        result[r.revision] = r
    return result


def downgrade(path, migrations, reverses, *, target, witness):
    """Cold staged copy only. No implicit downgrade or legacy de-adoption.

    All reverse transitions, checks, row witness and ledger changes commit
    together. Forward history checksums retain their original definitions.
    """
    entries = _registry(migrations)
    reverse = reverse_registry(entries, reverses)
    if type(target) is not int or not 1 <= target <= len(entries):
        raise MigrationError(f'UNKNOWN_TARGET_REVISION: {target!r}')
    path = Path(path)
    conn = sqlite3.connect(path.resolve().as_uri()+'?mode=rw', uri=True, timeout=10, isolation_level=None)
    try:
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('PRAGMA synchronous=FULL')
        conn.execute('BEGIN IMMEDIATE')
        current = _history(conn, entries)
        if current != len(entries) or current < target:
            raise MigrationError(f'REVERSE_SOURCE_REVISION_MISMATCH: current={current} expected={len(entries)} target={target}')
        missing = [n for n in range(current, target, -1) if n not in reverse]
        if missing:
            raise MigrationError(f'REVERSE_MIGRATION_NOT_REGISTERED: revisions={missing}')
        _validate(conn, entries[current-1])
        before = witness(conn)
        reverted = []
        for n in range(current, target, -1):
            r = reverse[n]
            _validate_checks(conn, n, r.prechecks)
            conn.set_authorizer(_authorizer)
            try:
                for i, sql in enumerate(r.statements, 1):
                    try:
                        conn.execute(sql)
                    except sqlite3.Error as exc:
                        raise MigrationError(f'REVERSE_SQL_FAILED revision={n} statement={i}: {exc}') from exc
            finally:
                conn.set_authorizer(None)
            _validate_checks(conn, n, r.checks)
            _validate(conn, entries[n-2])
            conn.execute(f'DELETE FROM {LEDGER} WHERE revision=?', (n,))
            if _history(conn, entries) != n-1 or witness(conn) != before:
                raise MigrationError(f'REVERSE_DATA_PRESERVATION_FAILED: revision={n}')
            reverted.append(n)
        _integrity(conn)
        conn.commit()
        return {'from_revision':current, 'to_revision':target, 'applied':[], 'reverted':reverted,
                'status':'PASS', 'store':path.name}
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.close()
