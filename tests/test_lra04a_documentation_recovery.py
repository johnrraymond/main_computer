import json
import subprocess
import sys

import pytest

from tools import lra04a_documentation_recovery as job


@pytest.fixture
def report(tmp_path):
    path = tmp_path / 'report.json'
    path.write_text(json.dumps({'schema': 'lra03d-local-documentation-smoke-v1',
        'scope': 'fixed_local_documentation_fixture_only', 'status': 'PASS',
        'configured_model': job.MODEL, 'actual_model': job.MODEL, 'actual_provider': 'ollama',
        'fixture_expected': job.EXPECTED, 'expected_content': job.EXPECTED,
        'final_content': job.EXPECTED, 'done_reason': 'stop', 'hub_tested': False,
        'checks': dict.fromkeys(job.CHECKS, True)}), encoding='utf-8')
    return path


def test_checkpoint_restart_and_replay(tmp_path, report):
    db = tmp_path / 'job.sqlite3'
    captured = job.capture(db, report)
    assert captured['stage'] == 'CAPTURED'
    assert job.capture(db, report) == captured
    assert job.advance(db)['stage'] == 'VERIFIED'
    report.unlink()  # recovery uses the saved evidence, not the original file
    assert job.status(db)['stage'] == 'VERIFIED'
    finished = job.advance(db)
    assert finished['stage'] == 'COMPLETE'
    assert finished['receipt']['correction'] == job.EXPECTED
    assert job.advance(db) == finished


def test_failed_report_not_admitted(tmp_path, report):
    data = json.loads(report.read_text())
    data['final_content'] = 'page_count(21, 10) == 2'
    report.write_text(json.dumps(data))
    db = tmp_path / 'job.sqlite3'
    with pytest.raises(ValueError, match='final_content'):
        job.capture(db, report)
    assert not db.exists()


def test_different_evidence_cannot_overwrite(tmp_path, report):
    db = tmp_path / 'job.sqlite3'
    original = job.capture(db, report)
    report.write_bytes(report.read_bytes() + b'\n')
    with pytest.raises(ValueError, match='different evidence'):
        job.capture(db, report)
    assert job.status(db) == original


def test_real_process_exit_rolls_back_uncommitted_checkpoint(tmp_path, report):
    db = tmp_path / 'job.sqlite3'
    job.capture(db, report)
    child = subprocess.run([sys.executable, '-c',
        'import sqlite3,sys,os; db=sqlite3.connect(sys.argv[1]); '
        'db.execute("BEGIN IMMEDIATE"); '
        'db.execute("UPDATE documentation_job SET stage=2 WHERE singleton=1"); '
        'os._exit(71)', str(db)], timeout=15)
    assert child.returncode == 71
    assert job.status(db)['stage'] == 'CAPTURED'
    assert job.advance(db)['stage'] == 'VERIFIED'
    assert job.advance(db)['stage'] == 'COMPLETE'


def test_real_process_exit_after_checkpoint(tmp_path, report):
    db = tmp_path / 'job.sqlite3'
    job.capture(db, report)
    child = subprocess.run([sys.executable, '-c',
        'from pathlib import Path; import sys,os; '
        'from tools.lra04a_documentation_recovery import advance; '
        'advance(Path(sys.argv[1])); os._exit(72)', str(db)], timeout=15)
    assert child.returncode == 72
    assert job.status(db)['stage'] == 'VERIFIED'
    assert job.advance(db)['stage'] == 'COMPLETE'
