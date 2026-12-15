import json
import subprocess
import sys
from pathlib import Path

import pytest

from tools import lra04b_documentation_interruption as job
from tools.lra04a_documentation_recovery import MODEL, CHECKS


@pytest.fixture
def report(tmp_path):
    p = tmp_path / 'report.json'
    p.write_text(json.dumps({'schema': 'lra03d-local-documentation-smoke-v1',
        'scope': 'fixed_local_documentation_fixture_only', 'status': 'PASS',
        'configured_model': MODEL, 'actual_model': MODEL, 'actual_provider': 'ollama',
        'fixture_expected': job.EXPECTED, 'expected_content': job.EXPECTED,
        'final_content': job.EXPECTED, 'done_reason': 'stop', 'hub_tested': False,
        'prompt': job.PROMPT, 'checks': dict.fromkeys(CHECKS, True)}), encoding='utf-8')
    return p


def child(code, *paths):
    return subprocess.run([sys.executable, '-c', code, *map(str, paths)],
                          cwd=Path(__file__).resolve().parents[1], timeout=15).returncode


def test_exit_before_result(tmp_path, report):
    db = tmp_path / 'fixture.sqlite3'
    assert child('from pathlib import Path; import sys,os; '
                 'from tools.lra04b_documentation_interruption import begin; '
                 'begin(Path(sys.argv[1])); os._exit(71)', db) == 71
    pending = job.status(db)
    assert pending['stage'] == 'WAITING_RESULT'
    assert pending['automatic_retry'] is False
    assert job.begin(db) == pending
    assert job.record(db, report)['stage'] == 'COMPLETE'


def test_exit_before_commit(tmp_path, report):
    db = tmp_path / 'fixture.sqlite3'
    job.begin(db)
    assert child('import sqlite3,sys,os; db=sqlite3.connect(sys.argv[1]); '
                 'db.execute("BEGIN IMMEDIATE"); '
                 'db.execute("UPDATE pagination_fixture SET evidence=?, digest=?", (b\'incomplete\', \'bad\')); '
                 'os._exit(72)', db) == 72
    assert job.status(db)['stage'] == 'WAITING_RESULT'
    assert job.record(db, report)['stage'] == 'COMPLETE'


def test_exit_after_commit(tmp_path, report):
    db = tmp_path / 'fixture.sqlite3'
    job.begin(db)
    assert child('from pathlib import Path; import sys,os; '
                 'from tools.lra04b_documentation_interruption import record; '
                 'record(Path(sys.argv[1]),Path(sys.argv[2])); os._exit(73)', db, report) == 73
    complete = job.status(db)
    assert complete['stage'] == 'COMPLETE'
    assert job.record(db, report) == complete
    assert job.begin(db) == complete
    report.unlink()
    assert job.status(db) == complete


def test_incomplete_report_cannot_complete(tmp_path, report):
    db = tmp_path / 'fixture.sqlite3'
    job.begin(db)
    data = json.loads(report.read_text())
    data['status'] = 'INTERRUPTED'
    report.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='status'):
        job.record(db, report)
    assert job.status(db)['stage'] == 'WAITING_RESULT'


def test_different_prompt_rejected(tmp_path, report):
    db = tmp_path / 'fixture.sqlite3'
    job.begin(db)
    data = json.loads(report.read_text())
    data['prompt'] = 'Different task'
    report.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='exact fixed pagination prompt'):
        job.record(db, report)
    assert job.status(db)['stage'] == 'WAITING_RESULT'


def test_completed_evidence_cannot_be_replaced(tmp_path, report):
    db = tmp_path / 'fixture.sqlite3'
    job.begin(db)
    complete = job.record(db, report)
    report.write_bytes(report.read_bytes() + b'\n')
    with pytest.raises(ValueError, match='different evidence'):
        job.record(db, report)
    assert job.status(db) == complete


def test_report_requires_begin(tmp_path, report):
    db = tmp_path / 'fixture.sqlite3'
    with pytest.raises(ValueError, match='begin'):
        job.record(db, report)
    assert job.status(db)['stage'] == 'NOT_STARTED'
