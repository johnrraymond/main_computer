import json
from types import SimpleNamespace

import pytest

from tools import lra04a_documentation_recovery as evidence
from tools import lra04c_review_lifecycle as reviews
from tools import lra04d_documentation_integration as integration


def fixture_report(root, **overrides):
    db, attempt = integration.locations(root)
    path = root / 'runtime/reports/agents/LRA03D/20261214T210504994455Z/report.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    report = dict(schema='lra03d-local-documentation-smoke-v1',
                  scope='fixed_local_documentation_fixture_only', status='PASS',
                  configured_model=evidence.MODEL, actual_model=evidence.MODEL,
                  actual_provider='ollama', fixture_expected=evidence.EXPECTED,
                  expected_content=evidence.EXPECTED, final_content=evidence.EXPECTED,
                  done_reason='stop', hub_tested=False,
                  checks={key: True for key in evidence.CHECKS},
                  prompt=integration.smoke.PROMPT, returncode=0)
    report.update(overrides)
    path.write_text(json.dumps(report), encoding='utf-8')
    return path


def test_run_records_verified_result_and_does_not_approve(tmp_path, monkeypatch):
    calls = []
    def fake_run(command, **kwargs):
        calls.append(command)
        path = fixture_report(tmp_path)
        kwargs['stdout'].write(f'REPORT {path}\n'.encode())
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(integration.subprocess, 'run', fake_run)
    first = integration.run(tmp_path)
    assert first['stage'] == 'REVIEW_PENDING'
    assert json.loads(first['result'])['correction'] == evidence.EXPECTED
    assert integration.run(tmp_path) == first
    assert integration.collect(tmp_path) == first
    assert len(calls) == 1
    db, _ = integration.locations(tmp_path)
    approved = reviews.decide(db, integration.TASK, 'COMPLETE', 'Checked arithmetic')
    assert integration.run(tmp_path) == approved
    assert len(calls) == 1


def prepare(root, **overrides):
    db, attempt = integration.locations(root)
    reviews.begin(db, integration.TASK, integration.BRIEF)
    attempt.mkdir(parents=True)
    path = fixture_report(root, **overrides)
    (attempt / 'stdout.log').write_text(f'REPORT {path}\n', encoding='utf-8')
    return db, attempt


def test_collect_existing_attempt(tmp_path):
    db, _ = prepare(tmp_path)
    assert integration.collect(tmp_path)['stage'] == 'REVIEW_PENDING'
    assert reviews.status(db, integration.TASK)['stage'] == 'REVIEW_PENDING'


@pytest.mark.parametrize('overrides', [{'status':'STARTED'}, {'final_content':'wrong'}, {'prompt':'different'}, {'returncode':1}])
def test_invalid_evidence_keeps_task_waiting(tmp_path, overrides):
    db, _ = prepare(tmp_path, **overrides)
    with pytest.raises(ValueError):
        integration.collect(tmp_path)
    assert reviews.status(db, integration.TASK)['stage'] == 'WAITING_RESULT'


def test_existing_attempt_refuses_duplicate_execution(tmp_path):
    prepare(tmp_path)
    with pytest.raises(ValueError, match='Attempt already exists'):
        integration.run(tmp_path)


def test_reject_unrelated_report_path(tmp_path):
    db, attempt = prepare(tmp_path)
    (attempt / 'stdout.log').write_text(f'REPORT {tmp_path / "other.json"}\n')
    with pytest.raises(ValueError, match='Unexpected fixed Worker report location'):
        integration.collect(tmp_path)
    assert reviews.status(db, integration.TASK)['stage'] == 'WAITING_RESULT'
