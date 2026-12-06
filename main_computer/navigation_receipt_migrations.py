"""Schema owner for the durable Chat Console -> spreadsheet export ledger.

The legacy table is admitted only with its exact shipped DDL. Revision one
records the existing schema without rewriting any reservation or receipt.
Future schema revisions are appended here, not in request handlers.
"""
from __future__ import annotations
import hashlib
import os
from pathlib import Path
import sqlite3
from contextlib import closing
from main_computer.bootstrap.install_migrations import Migration, MigrationError, migrate, verify

BASE = Path('runtime/mcel_navigation_receipts')
DB_NAME = 'exports.sqlite3'
# SQLite stores the original CREATE statement with IF NOT EXISTS removed.
V1_DDL = '''CREATE TABLE exports_v1(
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, request_hash TEXT NOT NULL,
                path TEXT NOT NULL UNIQUE, workbook BLOB, metadata BLOB,
                count INTEGER NOT NULL, state TEXT NOT NULL CHECK(state IN ('reserved','completed')))'''
V1_CHECKS = (("SELECT count(*) FROM sqlite_master WHERE type='table' AND name='exports_v1' AND sql='" + V1_DDL.replace("'", "''") + "'", 1),)
LEGACY_V1 = (*V1_CHECKS, ("SELECT count(*) FROM sqlite_master WHERE name NOT GLOB 'sqlite_*'", 1))
REGISTRY = (Migration(1, 'navigation-export-receipts-v1', (V1_DDL,), V1_CHECKS),)
# No production revision has a reverse transition yet. Append explicit,
# lossless owner registrations here when a new schema revision is introduced.
REVERSE_REGISTRY = ()


def database_path(root, library):
    scope = hashlib.sha256(os.path.normcase(str(Path(library).resolve())).encode('utf-8')).hexdigest()
    return Path(root) / BASE / scope / DB_NAME


def migrate_store(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return migrate(path, REGISTRY, legacy_v1=LEGACY_V1)


def ensure(path):
    # Most requests need only a read-only schema/history check. Full integrity
    # scans and writes belong to installation or first use, not every request.
    path = Path(path)
    if path.is_file() and path.stat().st_size:
        try:
            if validate(path, legacy=True)['tracked']:
                return
        except MigrationError:
            # The transactional authority independently checks history and
            # legacy adoption; it never treats an unknown schema as empty.
            pass
    migrate_store(path)


def validate(path, *, legacy=False):
    return verify(path, REGISTRY, legacy_v1=LEGACY_V1 if legacy else None)


def logical_digest(path):
    """Witness all existing receipt rows including pending workbook bytes.

    No row contents are written to the installation journal.
    """
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)) as conn:
        return logical_digest_connection(conn)


def logical_digest_connection(conn):
    import json
    h = hashlib.sha256()
    count = 0
    for row in conn.execute('SELECT id,owner,request_hash,path,workbook,metadata,count,state FROM exports_v1 ORDER BY id'):
        for value in row:
            raw = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=True).encode('utf-8')
            h.update(b'B' if isinstance(value, bytes) else b'J')
            h.update(len(raw).to_bytes(8, 'big')); h.update(raw)
        count += 1
    return {'rows': count, 'sha256': h.hexdigest()}
