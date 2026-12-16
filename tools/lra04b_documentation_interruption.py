"""Manual interruption qualification for the fixed local pagination documentation fixture only."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
from contextlib import contextmanager

from tools.lra04a_documentation_recovery import EXPECTED, validate
from tools.lra03d_engineering_closeout import PROMPT

SCHEMA = 'lra04b-fixed-pagination-interruption-v1'
FIXTURE = 'fixed_pagination_documentation'


@contextmanager
def _transaction(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    try:
        db.execute('PRAGMA synchronous=FULL')
        db.execute('BEGIN IMMEDIATE')
        db.execute('''CREATE TABLE IF NOT EXISTS pagination_fixture (
            singleton INTEGER PRIMARY KEY CHECK (singleton=1),
            evidence BLOB, digest TEXT,
            CHECK ((evidence IS NULL AND digest IS NULL) OR
                   (evidence IS NOT NULL AND digest IS NOT NULL)))''')
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def _snapshot(db):
    row = db.execute('SELECT evidence, digest FROM pagination_fixture WHERE singleton=1').fetchone()
    state = {'schema': SCHEMA, 'fixture': FIXTURE, 'stage': 'NOT_STARTED',
             'evidence_sha256': None, 'correction': None, 'source_modified': False,
             'automatic_retry': False}
    if row is None:
        return state
    raw, digest = row
    state['stage'] = 'WAITING_RESULT'
    if raw is not None:
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError('Stored evidence digest mismatch')
        _validate_fixed(raw)
        state.update(stage='COMPLETE', evidence_sha256=digest, correction=EXPECTED)
    return state


def _validate_fixed(raw):
    validate(raw)
    if json.loads(raw).get('prompt') != PROMPT:
        raise ValueError('Expected the exact fixed pagination prompt')


def begin(path: Path):
    with _transaction(path) as db:
        db.execute('INSERT OR IGNORE INTO pagination_fixture VALUES (1, NULL, NULL)')
        return _snapshot(db)


def status(path: Path):
    with _transaction(path) as db:
        return _snapshot(db)


def record(path: Path, report: Path):
    with report.open('rb') as f:
        raw = f.read(256 * 1024 + 1)
    if len(raw) > 256 * 1024:
        raise ValueError('Report exceeds 256 KiB')
    _validate_fixed(raw)
    digest = hashlib.sha256(raw).hexdigest()
    with _transaction(path) as db:
        state = _snapshot(db)
        if state['stage'] == 'NOT_STARTED':
            raise ValueError('Run begin before recording the fixed report')
        if state['stage'] == 'COMPLETE':
            if state['evidence_sha256'] != digest:
                raise ValueError('Completed fixture already contains different evidence')
            return state
        db.execute('UPDATE pagination_fixture SET evidence=?, digest=? WHERE singleton=1', (raw, digest))
        return _snapshot(db)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    root = Path(__file__).resolve().parents[1]
    parser.add_argument('--db', type=Path, default=root / 'runtime/reports/agents/LRA04B/pagination.sqlite3')
    actions = parser.add_subparsers(dest='action', required=True)
    actions.add_parser('begin')
    actions.add_parser('status')
    ingest = actions.add_parser('record')
    ingest.add_argument('report', type=Path)
    args = parser.parse_args()
    try:
        result = (begin(args.db) if args.action == 'begin' else
                  status(args.db) if args.action == 'status' else record(args.db, args.report))
        print(json.dumps(result, indent=2), flush=True)
        print('DATABASE', args.db, flush=True)
        return 0
    except (ValueError, OSError, sqlite3.Error) as exc:
        print('FAIL:', exc, flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
