"""Disposable first-install/future-upgrade migration smoke. No live stores touched."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import traceback
from uuid import uuid4

from main_computer.bootstrap import install_migrations as M

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = (
    M.Migration(1, 'initial-store', (
        'CREATE TABLE documents (id INTEGER PRIMARY KEY, content TEXT NOT NULL)',
        'CREATE TABLE preferences (name TEXT PRIMARY KEY, value TEXT NOT NULL)',
    ), (("SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN ('documents','preferences')", 2),)),
    M.Migration(2, 'document-classification', (
        "ALTER TABLE documents ADD COLUMN category TEXT NOT NULL DEFAULT 'general'",
    ), (('SELECT count(*) FROM documents WHERE category IS NULL', 0),)),
    M.Migration(3, 'document-metadata', (
        'CREATE TABLE document_metadata (document_id INTEGER PRIMARY KEY REFERENCES documents(id), category TEXT NOT NULL)',
        'INSERT INTO document_metadata SELECT id, category FROM documents',
    ), (('SELECT count(*) FROM documents d LEFT JOIN document_metadata m ON m.document_id=d.id WHERE m.document_id IS NULL OR m.category != d.category', 0),)),
)


def equal(observed, expected):
    if observed != expected:
        raise AssertionError(f'expected={expected!r} observed={observed!r}')
    return observed


def sql(db, command, args=()):
    conn = sqlite3.connect(db)
    try:
        with conn:
            return conn.execute(command, args).fetchall()
    finally:
        conn.close()


def seed(db):
    sql(db, 'INSERT INTO documents VALUES (?, ?)', (17, 'user-authored document'))
    sql(db, 'INSERT INTO preferences VALUES (?, ?)', ('theme', 'vulcan'))


def snapshot(db):
    conn = sqlite3.connect(db)
    try:
        return tuple(conn.iterdump())
    finally:
        conn.close()


def refuses(fn, reason):
    try:
        fn()
    except M.MigrationError as exc:
        if reason not in str(exc):
            raise AssertionError(f'expected={reason!r} observed={str(exc)!r}') from exc
        return str(exc)
    raise AssertionError(f'expected rejection={reason!r} observed=success')


def initial(db):
    return M.migrate(db, REGISTRY[:1])


def retained(db):
    equal(sql(db, 'SELECT id, content, category FROM documents'), [(17, 'user-authored document', 'general')])
    equal(sql(db, 'SELECT name, value FROM preferences'), [('theme', 'vulcan')])
    equal(sql(db, 'SELECT document_id, category FROM document_metadata'), [(17, 'general')])
    return {'document_id': 17, 'preference': 'vulcan', 'metadata_rows': 1}


def scenarios(work):
    def fresh_v1():
        r = initial(work / 'fresh-v1.db')
        equal(r['applied'], [1]); equal(r['from_revision'], 0)
        return r

    def fresh_latest():
        db = work / 'fresh-latest.db'
        r = M.migrate(db, REGISTRY)
        equal(r['applied'], [1, 2, 3]); equal(r['from_revision'], 0)
        equal(sql(db, 'SELECT count(*) FROM documents'), [(0,)])
        return r

    def sequential():
        db = work / 'sequential.db'
        initial(db); seed(db)
        two = M.migrate(db, REGISTRY[:2]); equal(two['applied'], [2])
        three = M.migrate(db, REGISTRY); equal(three['applied'], [3])
        return {'v2': two, 'v3': three, 'preserved': retained(db)}

    def skipped():
        db = work / 'skipped.db'
        initial(db); seed(db)
        r = M.migrate(db, REGISTRY); equal(r['applied'], [2, 3])
        return {'migration': r, 'preserved': retained(db)}

    def appended_revision():
        db = work / 'appended.db'; fresh = work / 'appended-fresh.db'
        initial(db); seed(db); M.migrate(db, REGISTRY)
        history = sql(db, f'SELECT * FROM {M.LEDGER} ORDER BY revision')
        # A future release appends a new data revision, never edits v1..v3.
        later = (*REGISTRY, M.Migration(4, 'preference-revision', (
            'ALTER TABLE preferences ADD COLUMN revision INTEGER NOT NULL DEFAULT 1',
        ), (('SELECT count(*) FROM preferences WHERE revision < 1', 0),)))
        upgraded = M.migrate(db, later); equal(upgraded['applied'], [4])
        installed = M.migrate(fresh, later); equal(installed['applied'], [1, 2, 3, 4])
        equal(sql(db, f'SELECT * FROM {M.LEDGER} WHERE revision <= 3 ORDER BY revision'), history)
        equal(sql(db, 'SELECT name, value, revision FROM preferences'), [('theme', 'vulcan', 1)])
        equal(sql(db, 'SELECT id, content, category FROM documents'), [(17, 'user-authored document', 'general')])
        schema = "SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
        equal(sql(db, schema), sql(fresh, schema))
        return {'upgrade': upgraded, 'first_install': installed, 'prior_history_unchanged': True,
                'fresh_and_upgraded_schema_equal': True}

    def failed_first_install():
        db = work / 'failed-first.db'
        bad = (replace(REGISTRY[0], checks=(('SELECT 0', 1),)), *REGISTRY[1:])
        error = refuses(lambda: M.migrate(db, bad), 'VALIDATION_FAILED revision=1')
        equal(sql(db, "SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"), [])
        retry = M.migrate(db, REGISTRY); equal(retry['applied'], [1, 2, 3])
        return {'rejected': error, 'partial_schema_absent': True, 'retry': retry}

    def rerun():
        db = work / 'rerun.db'
        initial(db); seed(db); M.migrate(db, REGISTRY)
        before = snapshot(db)
        r = M.migrate(db, REGISTRY); equal(r['applied'], [])
        equal(snapshot(db), before)
        return r

    def failed_chain():
        db = work / 'failed.db'
        initial(db); seed(db); before = snapshot(db)
        bad = (*REGISTRY[:2], replace(REGISTRY[2], checks=(('SELECT 0', 1),)))
        error = refuses(lambda: M.migrate(db, bad), 'VALIDATION_FAILED revision=3')
        equal(snapshot(db), before)
        r = M.migrate(db, REGISTRY); equal(r['applied'], [2, 3]); retained(db)
        return {'rejected': error, 'original_state_preserved': True, 'retry': r}

    def crash_retry():
        db = work / 'crash.db'
        initial(db); seed(db); before = snapshot(db)
        # Inject abrupt process death after a real pending migration and its
        # ledger row, before the production runner's commit. Child owns only
        # this disposable fixture and does not expose a public crash CLI.
        code = '''import os, sys
from pathlib import Path
from tools.install_migration_smoke import REGISTRY
from main_computer.bootstrap import install_migrations as M
original = M._apply_one
def crash(conn, migration):
    original(conn, migration)
    if migration.revision == 2:
        os._exit(73)
M._apply_one = crash
M.migrate(Path(sys.argv[1]), REGISTRY)
'''
        child = subprocess.run([sys.executable, '-c', code, str(db)], cwd=ROOT,
                               capture_output=True, text=True, timeout=30)
        if child.returncode != 73:
            raise AssertionError(f'expected exit=73 observed={child.returncode} stdout={child.stdout!r} stderr={child.stderr!r}')
        equal(snapshot(db), before)
        r = M.migrate(db, REGISTRY); equal(r['applied'], [2, 3]); retained(db)
        return {'child_exit': child.returncode, 'original_state_preserved': True, 'retry': r}

    def changed_history():
        db = work / 'changed.db'; initial(db); seed(db); before = snapshot(db)
        altered = (replace(REGISTRY[0], name='rewritten-history'), *REGISTRY[1:])
        error = refuses(lambda: M.migrate(db, altered), 'MIGRATION_HISTORY_MISMATCH')
        equal(snapshot(db), before); return {'rejected': error}

    def missing_revision():
        db = work / 'gap.db'; initial(db); seed(db); before = snapshot(db)
        error = refuses(lambda: M.migrate(db, (REGISTRY[0], REGISTRY[2])), 'REGISTRY_NOT_CONTIGUOUS')
        equal(snapshot(db), before); return {'rejected': error}

    def downgrade():
        db = work / 'downgrade.db'; M.migrate(db, REGISTRY); before = snapshot(db)
        old = refuses(lambda: M.migrate(db, REGISTRY[:2]), 'FUTURE_STORE_REVISION')
        reverse = refuses(lambda: M.migrate(db, REGISTRY, target=1), 'DOWNGRADE_REFUSED')
        equal(snapshot(db), before); return {'old_software': old, 'explicit_downgrade': reverse}

    def untracked():
        db = work / 'untracked.db'; sql(db, 'CREATE TABLE legacy (x TEXT)'); sql(db, "INSERT INTO legacy VALUES ('retain')")
        before = snapshot(db)
        error = refuses(lambda: M.migrate(db, REGISTRY), 'UNTRACKED_NONEMPTY_STORE')
        equal(snapshot(db), before); return {'rejected': error}

    def premature_commit():
        db = work / 'commit.db'; initial(db); seed(db); before = snapshot(db)
        bad = (REGISTRY[0], replace(REGISTRY[1], statements=(*REGISTRY[1].statements, 'COMMIT')), REGISTRY[2])
        error = refuses(lambda: M.migrate(db, bad), 'MIGRATION_SQL_FAILED revision=2 statement=2')
        equal(snapshot(db), before); return {'rejected': error}

    def corrupted_current():
        db = work / 'corrupt.db'; initial(db); seed(db); M.migrate(db, REGISTRY)
        sql(db, 'DELETE FROM document_metadata'); before = snapshot(db)
        error = refuses(lambda: M.migrate(db, REGISTRY), 'VALIDATION_FAILED revision=3')
        equal(snapshot(db), before); return {'rejected': error}

    return {
        'first-install-baseline': fresh_v1, 'first-install-latest': fresh_latest,
        'successive-upgrades': sequential, 'skipped-revisions': skipped,
        'future-registry-extension': appended_revision, 'failed-first-install-retry': failed_first_install,
        'idempotent-retry': rerun, 'failed-migration-atomic-recovery': failed_chain,
        'abrupt-process-exit-recovery': crash_retry, 'changed-history-refused': changed_history,
        'missing-revision-refused': missing_revision, 'unsupported-downgrade-refused': downgrade,
        'unknown-legacy-state-refused': untracked, 'premature-commit-refused': premature_commit,
        'current-state-validation': corrupted_current,
    }


def main():
    path = ROOT / 'runtime/reports/install-migration-smoke' / (uuid4().hex + '.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    result = {'schema': 'mc.install-migration-smoke.v1', 'scope': 'disposable-sqlite-migration-contract',
              'installer_integration': False, 'live_state_mutated': False, 'financial_replay': False,
              'started_at': datetime.now(timezone.utc).isoformat(), 'checks': {}}
    print(f'RC04M report={path}', flush=True)
    with tempfile.TemporaryDirectory(prefix='mc-install-migration-') as folder:
        for name, fn in scenarios(Path(folder)).items():
            print(f'RC04M {name} BEGIN', flush=True)
            try:
                details = fn()
                result['checks'][name] = {'status': 'PASS', 'evidence': details}
                print(f'RC04M {name} PASS {json.dumps(details)}', flush=True)
            except Exception as exc:
                result['checks'][name] = {'status': 'FAIL', 'reason': str(exc), 'traceback': traceback.format_exc()}
                print(f'RC04M {name} FAIL {type(exc).__name__}: {exc}\n{traceback.format_exc()}', flush=True)
            path.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    passed = sum(x['status'] == 'PASS' for x in result['checks'].values())
    total = len(result['checks'])
    result.update(status='PASS' if passed == total else 'FAIL', passed=passed, total=total,
                  finished_at=datetime.now(timezone.utc).isoformat())
    path.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(f'RC04M {result["status"]} checks={passed}/{total} report={path}', flush=True)
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
