"""Persistent records for human-reviewed, read-only documentation tasks.

No execution, model invocation, automatic retry, or source modification.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import sqlite3

SCHEMA = 'lra04c-review-lifecycle-v1'
MAX_TEXT = 65536


def _text(value: str, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.encode('utf-8')) > MAX_TEXT:
        raise ValueError(f'{label} must be nonempty and at most {MAX_TEXT} bytes')
    return value


def _id(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', value):
        raise ValueError('Invalid review ID')
    return value


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


@contextmanager
def transaction(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA synchronous=FULL')
        db.execute('BEGIN IMMEDIATE')
        db.execute('''CREATE TABLE IF NOT EXISTS reviews (
            id TEXT PRIMARY KEY, brief TEXT NOT NULL, brief_sha256 TEXT NOT NULL,
            stage TEXT NOT NULL CHECK(stage IN ('WAITING_RESULT','REVIEW_PENDING','COMPLETE','REJECTED','CANCELLED')),
            result TEXT, result_sha256 TEXT, decision_note TEXT,
            CHECK ((result IS NULL AND result_sha256 IS NULL) OR
                   (result IS NOT NULL AND result_sha256 IS NOT NULL)))''')
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def _snapshot(db, task_id):
    row = db.execute('SELECT * FROM reviews WHERE id=?', (_id(task_id),)).fetchone()
    if row is None:
        raise ValueError('Unknown review ID')
    result = dict(row)
    if _digest(result['brief']) != result['brief_sha256']:
        raise ValueError('Brief digest mismatch')
    if result['result'] is not None and _digest(result['result']) != result['result_sha256']:
        raise ValueError('Result digest mismatch')
    return {'schema': SCHEMA, **result, 'review_method': 'manual', 'source_modified': False}


def begin(path: Path, task_id: str, brief: str):
    _id(task_id)
    _text(brief, 'Brief')
    with transaction(path) as db:
        db.execute('INSERT OR IGNORE INTO reviews VALUES (?, ?, ?, ?, NULL, NULL, NULL)',
                   (task_id, brief, _digest(brief), 'WAITING_RESULT'))
        state = _snapshot(db, task_id)
        if state['brief'] != brief:
            raise ValueError('Review ID already bound to a different brief')
        return state


def status(path: Path, task_id: str):
    with transaction(path) as db:
        return _snapshot(db, task_id)


def record(path: Path, task_id: str, result: str):
    _text(result, 'Result')
    with transaction(path) as db:
        state = _snapshot(db, task_id)
        if state['stage'] in ('REVIEW_PENDING', 'COMPLETE', 'REJECTED') and state['result'] == result:
            return state
        if state['stage'] != 'WAITING_RESULT':
            raise ValueError('Review is not waiting for a new result')
        db.execute('UPDATE reviews SET stage=?, result=?, result_sha256=? WHERE id=?',
                   ('REVIEW_PENDING', result, _digest(result), task_id))
        return _snapshot(db, task_id)


def decide(path: Path, task_id: str, decision: str, note: str):
    _text(note, 'Decision note')
    if decision not in ('COMPLETE', 'REJECTED', 'CANCELLED'):
        raise ValueError('Invalid decision')
    with transaction(path) as db:
        state = _snapshot(db, task_id)
        if state['stage'] == decision and state['decision_note'] == note:
            return state
        allowed = ('WAITING_RESULT', 'REVIEW_PENDING') if decision == 'CANCELLED' else ('REVIEW_PENDING',)
        if state['stage'] not in allowed:
            raise ValueError('Decision is not permitted in current state')
        db.execute('UPDATE reviews SET stage=?, decision_note=? WHERE id=?', (decision, note, task_id))
        return _snapshot(db, task_id)


def list_reviews(path: Path):
    with transaction(path) as db:
        return [_snapshot(db, row[0]) for row in db.execute('SELECT id FROM reviews ORDER BY id')]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db', type=Path, default=Path(__file__).resolve().parents[1] / 'runtime/reports/agents/LRA04C/reviews.sqlite3')
    sub = p.add_subparsers(dest='action', required=True)
    for name, argument in [('begin','brief'), ('record','result'), ('approve','note'), ('reject','note'), ('cancel','note'), ('status',None)]:
        cmd = sub.add_parser(name)
        cmd.add_argument('id')
        if argument:
            cmd.add_argument(argument)
    sub.add_parser('list')
    args = p.parse_args()
    try:
        if args.action == 'list':
            result = list_reviews(args.db)
        elif args.action == 'begin':
            result = begin(args.db, args.id, args.brief)
        elif args.action == 'record':
            result = record(args.db, args.id, args.result)
        elif args.action == 'status':
            result = status(args.db, args.id)
        else:
            result = decide(args.db, args.id, {'approve':'COMPLETE','reject':'REJECTED','cancel':'CANCELLED'}[args.action], args.note)
        print(json.dumps(result, indent=2))
        return 0
    except (ValueError, OSError, sqlite3.Error) as exc:
        print('FAIL:', exc)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
