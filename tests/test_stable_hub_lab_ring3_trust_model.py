from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.stable_hub_lab.ring3_trust_model import TrustModel, run_model, write_report


def test_deterministic_scenarios_and_all_checks(tmp_path):
    first, second = run_model(), run_model()
    assert first == second
    assert first['ok']
    assert len(first['scenarios']) == 6
    assert sum(len(s['checks']) for s in first['scenarios']) == 32
    assert all(all(s['checks'].values()) for s in first['scenarios'])
    path = write_report(first, tmp_path)
    assert path == write_report(second, tmp_path)
    assert json.loads(path.read_text()) == first


@pytest.mark.parametrize('votes', [[], [('r1', 'valid')], [('r1', 'invalid'), ('r2', 'invalid')], [('r1', 'valid'), ('r2', 'valid')]])
@pytest.mark.parametrize('observed,expected,value,verdict,seized', [
    (False, 42, 42, 'fraud', 100),
    (True, 42, 42, 'cleared', 0),
    (True, 42, 41, 'invalid_work', 0),
    (None, 42, 42, 'unresolved', 0),
    (True, None, 42, 'unresolved', 0),
])
def test_independent_evidence_not_review_majority(votes, observed, expected, value, verdict, seized):
    m = TrustModel({'p': 100, 'a': 0, 'b': 0}, {'p1': 'p', 'p2': 'p', 'r1': 'a', 'r2': 'b'})
    m.assign('j', 'p1', 10, expected)
    m.submit('j', 'p1', value)
    assert m.report_distrust('j', agent='ring3-agent', hub='hub-a', reason='review')
    assert not m.withdraw('p2', 1, hub='hub-b')
    assert m.adjudicate('j', authority='ring0', reviews=votes, execution_observed=observed) == verdict
    assert m.confiscated == seized
    m.invariant()
    if verdict != 'unresolved':
        before = m.snapshot()
        assert m.adjudicate('j', authority='ring0', reviews=[], execution_observed=not observed) == verdict
        assert m.snapshot() == before
    else:
        assert not m.withdraw('p2', 1, hub='hub-c')
        assert m.accounts['p'].pending == 10


def test_assignment_and_submission_are_bound_to_account_and_key():
    m = TrustModel({'p': 100}, {'p1': 'p', 'p2': 'p'}, budget=20)
    m.assign('j', 'p1', 10, 42)
    with pytest.raises(ValueError):
        m.assign('j', 'p1', 10, 42)
    with pytest.raises(ValueError):
        m.submit('j', 'p2', 42)
    m.submit('j', 'p1', 42)
    m.report_distrust('j', agent='ring3-agent', hub='hub-a', reason='review')
    with pytest.raises(ValueError):
        m.assign('j2', 'p2', 10, 42)
    m.invariant()
