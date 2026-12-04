"""Authenticated durable Chat Console -> OnlyOffice handoff authority.

A reservation precedes publication. The existing XLSX and program metadata
encoders supply the exact bytes, and recovery never overwrites a destination.
SQLite serializes independent processes; the native program lock serializes
in-process metadata operations. A completed receipt is permanently read-only.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import uuid

from main_computer.onlyoffice_programs import LOCK, program_path, validate_program, variables_xlsx

SCHEMA = 'mcel.navigation-export-receipt.v1'
EXPORT_ROUTE = '/api/applications/chat-console/shared-variables/export'
LOOKUP_ROUTE = '/api/applications/onlyoffice/import-chat-variables'
ROUTES = frozenset({EXPORT_ROUTE, LOOKUP_ROUTE})
MAX_REQUEST = 1_000_000


class ReceiptError(ValueError):
    def __init__(self, reason, status=409):
        super().__init__(reason)
        self.status = status


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')


def operation_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-f0-9]{32}', value):
        raise ReceiptError('INVALID_OPERATION_ID', 400)
    return value


def publish_once(path, data):
    """Publish complete bytes atomically without ever replacing an existing file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.mcel-export-', suffix='.tmp', delete=False) as f:
            temp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(temp, path)
        except FileExistsError:
            if path.is_symlink() or not path.is_file() or path.read_bytes() != data:
                raise ReceiptError('TARGET_CONFLICT')
        if os.name != 'nt':
            fd = os.open(path.parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


class ExportLedger:
    def __init__(self, database, root, *, initialize=True):
        self.database = Path(database)
        self.root = Path(root).resolve()
        if not initialize:
            if not self.database.is_file():
                raise ReceiptError('HANDOFF_NOT_FOUND', 404)
            return
        self.database.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connection()) as c:
            c.execute('''CREATE TABLE IF NOT EXISTS exports_v1(
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, request_hash TEXT NOT NULL,
                path TEXT NOT NULL UNIQUE, workbook BLOB, metadata BLOB,
                count INTEGER NOT NULL, state TEXT NOT NULL CHECK(state IN ('reserved','completed')))''')

    def connection(self):
        c = sqlite3.connect(self.database, timeout=30, isolation_level=None)
        try:
            c.execute('PRAGMA synchronous=FULL')
            return c
        except BaseException:
            c.close()
            raise

    def _row(self, c, owner, op):
        row = c.execute('SELECT owner,request_hash,path,workbook,metadata,count,state FROM exports_v1 WHERE id=?', (op,)).fetchone()
        if row is None or row[0] != owner:
            # Never reveal whether an operation belongs to another authority.
            raise ReceiptError('HANDOFF_NOT_FOUND', 404)
        return row

    def _paths(self, name):
        if not re.fullmatch(r'Chat variables-[a-f0-9]{32}\.xlsx', name):
            raise ReceiptError('INVALID_RESERVED_DESTINATION')
        path = self.root / name
        if path.is_symlink() or path.resolve().parent != self.root:
            raise ReceiptError('TARGET_CONFLICT')
        meta = program_path(self.root, path)
        expected = self.root / '.programs' / (hashlib.sha256(name.encode('utf-8')).hexdigest() + '.json')
        if (self.root / '.programs').is_symlink() or meta != expected or expected.is_symlink():
            raise ReceiptError('TARGET_CONFLICT')
        return path, meta

    def _receipt(self, op, row):
        _, _, name, _, _, count, state = row
        return {'schema': SCHEMA, 'id': op, 'operation_id': op, 'status': state,
                'path': name, 'count': count, 'effect': 'workbook-created' if state == 'completed' else 'reserved',
                'spreadsheet_url': f'/applications/onlyoffice?chat_vars={op}' if state == 'completed' else None}

    def reserve(self, owner, op, variables, source):
        op = operation_id(op)
        if not variables:
            raise ReceiptError('NO_SHARED_VARIABLES', 400)
        try:
            encoded = canonical({'variables': variables, 'source': source})
            if len(encoded) > MAX_REQUEST:
                raise ReceiptError('EXPORT_SIZE_LIMIT', 400)
            fingerprint = hashlib.sha256(encoded).hexdigest()
        except (ValueError, TypeError, UnicodeError) as exc:
            if isinstance(exc, ReceiptError):
                raise
            raise ReceiptError('INVALID_EXPORT_PAYLOAD', 400) from exc
        with closing(self.connection()) as c:
            c.execute('BEGIN IMMEDIATE')
            existing = c.execute('SELECT owner,request_hash FROM exports_v1 WHERE id=?', (op,)).fetchone()
            if existing:
                if existing[0] != owner:
                    raise ReceiptError('HANDOFF_NOT_FOUND', 404)
                if existing[1] != fingerprint:
                    raise ReceiptError('PAYLOAD_CONFLICT')
            else:
                thread = str(source.get('thread_id') or source.get('active_thread_id') or '')
                try:
                    data = variables_xlsx(dict(sorted(variables.items())))
                    metadata = canonical(validate_program({'thread': thread, 'cells': {}}))
                except (ValueError, TypeError, UnicodeError) as exc:
                    raise ReceiptError('INVALID_EXPORT_PAYLOAD', 400) from exc
                name = 'Chat variables-' + uuid.uuid4().hex + '.xlsx'
                c.execute('INSERT INTO exports_v1 VALUES (?,?,?,?,?,?,?,?)', (op, owner, fingerprint, name, data, metadata, len(variables), 'reserved'))
            row = self._row(c, owner, op)
            c.commit()
            return self._receipt(op, row)

    def complete(self, owner, op):
        """Explicit source-side completion/recovery; never invoked by navigation."""
        op = operation_id(op)
        with LOCK, closing(self.connection()) as c:
            c.execute('BEGIN IMMEDIATE')
            row = self._row(c, owner, op)
            path, meta = self._paths(row[2])
            if row[6] == 'completed':
                return self._completed(op, row, path, meta)
            # Verify both targets before creating either. On crash after one
            # publication the durable bytes prove which reservation it matches.
            for p, data in ((meta, row[4]), (path, row[3])):
                if p.exists() and (not p.is_file() or p.read_bytes() != data):
                    raise ReceiptError('TARGET_CONFLICT')
            publish_once(meta, row[4])
            publish_once(path, row[3])
            # Once completed, keep identity/hash but not a duplicate payload.
            c.execute("UPDATE exports_v1 SET state='completed',workbook=NULL,metadata=NULL WHERE id=?", (op,))
            row = self._row(c, owner, op)
            c.commit()
            return self._receipt(op, row)

    def _completed(self, op, row, path, meta):
        if not path.is_file() or not meta.is_file():
            raise ReceiptError('COMPLETED_RESOURCE_MISSING', 410)
        return self._receipt(op, row)

    def lookup(self, owner, op):
        """No publication or repair. Reserved operations need explicit source recovery."""
        op = operation_id(op)
        with closing(sqlite3.connect(self.database.resolve().as_uri()+"?mode=ro", uri=True, timeout=30)) as c:
            row = self._row(c, owner, op)
            if row[6] != 'completed':
                raise ReceiptError('HANDOFF_RESERVED')
            return self._completed(op, row, *self._paths(row[2]))


def for_handler(handler, *, create=True):
    owner = getattr(handler, 'mc_navigation_owner', None)
    if not isinstance(owner, str) or not re.fullmatch(r'[a-f0-9]{64}', owner):
        raise ReceiptError('GATEWAY_AUTH_REQUIRED', 401)
    root = handler._onlyoffice_root()
    # Storage scope is the configured workbook library, not a browser session.
    # Keep receipts outside the public workbook directory and separate by root.
    scope = hashlib.sha256(os.path.normcase(str(root.resolve())).encode('utf-8')).hexdigest()
    db = handler.server.debug_root / 'runtime' / 'mcel_navigation_receipts' / scope / 'exports.sqlite3'
    return ExportLedger(db, root, initialize=create), owner
