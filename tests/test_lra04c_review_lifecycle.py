import os
from pathlib import Path
import subprocess
import sys

import pytest

from tools import lra04c_review_lifecycle as review


def test_multi_review_lifecycle(tmp_path):
    db = tmp_path / 'review.db'
    review.begin(db, 'a', 'Review pagination example')
    review.begin(db, 'b', 'Review glossary')
    assert review.record(db, 'a', 'Correct expected page count to 3')['stage'] == 'REVIEW_PENDING'
    assert review.decide(db, 'a', 'COMPLETE', 'Checked arithmetic by hand')['stage'] == 'COMPLETE'
    assert [s['stage'] for s in review.list_reviews(db)] == ['COMPLETE','WAITING_RESULT']


def test_immutable_and_replay(tmp_path):
    db = tmp_path / 'review.db'
    initial = review.begin(db, 'a', 'brief')
    assert review.begin(db, 'a', 'brief') == initial
    with pytest.raises(ValueError):
        review.begin(db, 'a', 'different')
    review.record(db, 'a', 'result')
    final = review.decide(db, 'a', 'COMPLETE', 'checked')
    assert review.record(db, 'a', 'result') == final
    assert review.decide(db, 'a', 'COMPLETE', 'checked') == final
    with pytest.raises(ValueError):
        review.record(db, 'a', 'changed')
    with pytest.raises(ValueError):
        review.decide(db, 'a', 'REJECTED', 'changed')


def test_manual_review_required(tmp_path):
    db = tmp_path / 'review.db'
    review.begin(db, 'a', 'brief')
    with pytest.raises(ValueError):
        review.decide(db, 'a', 'COMPLETE', 'checked')
    assert review.record(db, 'a', 'unverified text')['stage'] == 'REVIEW_PENDING'
    assert review.decide(db, 'a', 'REJECTED', 'incorrect')['stage'] == 'REJECTED'


def test_cancel_and_bounds(tmp_path):
    db = tmp_path / 'review.db'
    with pytest.raises(ValueError):
        review.begin(db, 'a', 'x' * (review.MAX_TEXT + 1))
    review.begin(db, 'a', 'brief')
    assert review.decide(db, 'a', 'CANCELLED', 'no longer needed')['stage'] == 'CANCELLED'
    with pytest.raises(ValueError):
        review.record(db, 'a', 'late result')


@pytest.mark.parametrize('committed', [False, True])
def test_process_exit(tmp_path, committed):
    db = tmp_path / 'review.db'
    review.begin(db, 'a', 'brief')
    if committed:
        action = "r.record(p, 'a', 'result'); os._exit(23)"
    else:
        action = "with r.transaction(p) as conn:\n conn.execute(\"UPDATE reviews SET stage='CANCELLED' WHERE id='a'\")\n os._exit(23)"
    script = 'import os\nfrom pathlib import Path\nfrom tools import lra04c_review_lifecycle as r\nimport sys\np=Path(sys.argv[1])\n' + action
    proc = subprocess.run([sys.executable, '-c', script, str(db)], cwd=Path(review.__file__).resolve().parents[1], timeout=15)
    assert proc.returncode == 23
    assert review.status(db, 'a')['stage'] == ('REVIEW_PENDING' if committed else 'WAITING_RESULT')


def test_digest_mismatch(tmp_path):
    db = tmp_path / 'review.db'
    review.begin(db, 'a', 'brief')
    review.record(db, 'a', 'result')
    with review.transaction(db) as conn:
        conn.execute("UPDATE reviews SET result='changed' WHERE id='a'")
    with pytest.raises(ValueError, match='digest mismatch'):
        review.status(db, 'a')
