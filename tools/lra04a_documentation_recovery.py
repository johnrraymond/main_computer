"""Durable local closeout for the fixed LRA03D pagination documentation fixture.

Consumes an existing report; no model calls, source edits, remote work or tools.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
from contextlib import contextmanager

EXPECTED = 'page_count(21, 10) == 3'
MODEL = 'qwen4:35b-a3b-q4_K_M'
CHECKS = ('worker_exit', 'terminal_result', 'model_selected', 'output_budget',
          'context_window', 'provider_timeout_configured', 'normal_completion', 'answer_correct')
STAGES = ('CAPTURED', 'VERIFIED', 'COMPLETE')


@contextmanager
def transaction(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    try:
        db.execute('PRAGMA synchronous=FULL')
        db.execute('BEGIN IMMEDIATE')
        db.execute('''CREATE TABLE IF NOT EXISTS documentation_job (
            singleton INTEGER PRIMARY KEY CHECK (singleton=1),
            evidence_sha256 TEXT NOT NULL, evidence BLOB NOT NULL,
            stage INTEGER NOT NULL CHECK (stage BETWEEN 0 AND 2),
            correction TEXT, receipt TEXT)''')
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def validate(raw: bytes) -> None:
    # Only the already-qualified, fixed documentation fixture is accepted.
    evidence = json.loads(raw)
    if not isinstance(evidence, dict):
        raise ValueError('Expected a documentation report object')
    required = {'schema': 'lra03d-local-documentation-smoke-v1',
                'scope': 'fixed_local_documentation_fixture_only', 'status': 'PASS',
                'configured_model': MODEL, 'actual_model': MODEL, 'actual_provider': 'ollama',
                'fixture_expected': EXPECTED, 'expected_content': EXPECTED,
                'final_content': EXPECTED, 'done_reason': 'stop', 'hub_tested': False}
    for key, value in required.items():
        if type(evidence.get(key)) is not type(value) or evidence.get(key) != value:
            raise ValueError(f'Fixed documentation report failed validation: {key}')
    checks = evidence.get('checks')
    if not isinstance(checks, dict) or not all(checks.get(key) is True for key in CHECKS):
        raise ValueError('Required local qualification checks are missing or false')
    # This is a deterministic check of the known arithmetic, not evaluation of model code.
    if EXPECTED != f'page_count(21, 10) == {(21 + 10 - 1) // 10}':
        raise ValueError('Fixed arithmetic verification failed')


def snapshot(db: sqlite3.Connection) -> dict:
    row = db.execute('SELECT evidence_sha256, stage, correction, receipt FROM documentation_job WHERE singleton=1').fetchone()
    if row is None:
        raise ValueError('No documentation job initialized')
    digest, stage, correction, receipt = row
    return {'schema': 'lra04a-fixed-documentation-recovery-v1', 'evidence_sha256': digest,
            'stage': STAGES[stage], 'correction': correction,
            'receipt': json.loads(receipt) if receipt else None}


def capture(path: Path, report: Path) -> dict:
    raw = report.read_bytes()
    if len(raw) > 256 * 1024:
        raise ValueError('Documentation report exceeds 256 KiB')
    validate(raw)
    digest = hashlib.sha256(raw).hexdigest()
    with transaction(path) as db:
        row = db.execute('SELECT evidence_sha256, evidence FROM documentation_job WHERE singleton=1').fetchone()
        if row is None:
            db.execute('INSERT INTO documentation_job VALUES (1, ?, ?, 0, NULL, NULL)', (digest, raw))
        elif row != (digest, raw):
            raise ValueError('Existing job uses different evidence; choose another database')
        return snapshot(db)


def advance(path: Path) -> dict:
    with transaction(path) as db:
        row = db.execute('SELECT evidence_sha256, evidence, stage, correction FROM documentation_job WHERE singleton=1').fetchone()
        if row is None:
            raise ValueError('No documentation job initialized')
        digest, raw, stage, correction = row
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError('Stored evidence digest mismatch')
        validate(raw)
        if stage == 0:
            db.execute('UPDATE documentation_job SET stage=1, correction=? WHERE singleton=1', (EXPECTED,))
        elif stage == 1:
            if correction != EXPECTED:
                raise ValueError('Stored correction mismatch')
            receipt = json.dumps({'evidence_sha256': digest, 'correction': EXPECTED,
                                  'verification': 'fixed_pagination_arithmetic',
                                  'source_modified': False}, sort_keys=True)
            db.execute('UPDATE documentation_job SET stage=2, receipt=? WHERE singleton=1', (receipt,))
        return snapshot(db)


def status(path: Path) -> dict:
    with transaction(path) as db:
        return snapshot(db)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=root / 'runtime/reports/agents/LRA04A/documentation.sqlite3')
    actions = parser.add_subparsers(dest='action', required=True)
    start = actions.add_parser('capture')
    start.add_argument('report', type=Path)
    resume = actions.add_parser('resume')
    resume.add_argument('--steps', type=int, choices=(1, 2), default=2)
    actions.add_parser('status')
    args = parser.parse_args()
    try:
        if args.action == 'capture':
            result = capture(args.db, args.report)
        elif args.action == 'status':
            result = status(args.db)
        else:
            result = status(args.db)
            for _ in range(args.steps):
                if result['stage'] == 'COMPLETE':
                    break
                result = advance(args.db)
                print('CHECKPOINT', result['stage'], flush=True)
        print(json.dumps(result, indent=2), flush=True)
        print('DATABASE', args.db, flush=True)
        return 0
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f'FAIL: {exc}', flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
