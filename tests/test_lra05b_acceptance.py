import pytest
from tools import lra05b_acceptance as harness
from tools import lra04d_documentation_integration as local
from tools import lra04c_review_lifecycle as reviews
from test_lra04d_documentation_integration import prepare


def test_pending_no_launch(tmp_path, monkeypatch):
    monkeypatch.setattr(local, 'run', lambda *_: pytest.fail('Unexpected Worker launch'))
    assert harness.local_step(tmp_path, execute=False)['status'] == 'PENDING'


def test_recover_and_reuse(tmp_path, monkeypatch):
    db, _ = prepare(tmp_path)
    monkeypatch.setattr(local, 'run', lambda *_: pytest.fail('Unexpected Worker launch'))
    first = harness.local_step(tmp_path, execute=True)
    assert first['mode'] == 'recovered_existing_report'
    assert first['stage'] == 'REVIEW_PENDING'
    reviews.decide(db, local.TASK, 'COMPLETE', 'Human reviewed')
    second = harness.local_step(tmp_path, execute=True)
    assert second['mode'] == 'reused_committed_result'
    assert second['stage'] == 'COMPLETE'
    assert second['evidence_sha256'] == first['evidence_sha256']


def test_reject_changed_evidence(tmp_path):
    prepare(tmp_path)
    first = harness.local_step(tmp_path, execute=False)
    path = tmp_path / first['report']
    path.write_bytes(path.read_bytes() + b' ')
    with pytest.raises(ValueError, match='digest mismatch'):
        harness.local_step(tmp_path, execute=True)


def test_incomplete_attempt_not_restarted(tmp_path, monkeypatch):
    db, attempt = local.locations(tmp_path)
    reviews.begin(db, local.TASK, local.BRIEF)
    attempt.mkdir(parents=True)
    monkeypatch.setattr(local, 'run', lambda *_: pytest.fail('Unexpected Worker launch'))
    with pytest.raises(OSError):
        harness.local_step(tmp_path, execute=True)
