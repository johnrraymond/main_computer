import json
import pytest
from tools import lra04c_review_lifecycle as reviews
from tools import lra05a_requester_documentation as adapter


@pytest.fixture
def case(tmp_path):
    accepted = {'status': 'accepted', 'request_id': 'fixture-request', 'session_id': 'fixture-session'}
    result = {'status': 'succeeded', 'request_id': 'fixture-request', 'session_id': 'fixture-session',
              'result': {'response': {'model': adapter.MODEL, 'content': adapter.EXPECTED}}}
    a, r = tmp_path / 'accepted.json', tmp_path / 'result.json'
    a.write_text(json.dumps(accepted), encoding='utf-8')
    r.write_text(json.dumps(result), encoding='utf-8')
    adapter.begin(tmp_path)
    return tmp_path, a, r


def test_record_and_replay(case):
    root, a, r = case
    state = adapter.record(root, a, r, confirmed=True)
    assert state['stage'] == 'REVIEW_PENDING'
    data = json.loads(state['result'])
    assert data['correction'] == adapter.EXPECTED
    assert data['settlement_verified'] is False
    assert data['hub_authenticated_by_tool'] is False
    assert adapter.record(root, a, r, confirmed=True) == state
    completed = reviews.decide(adapter.db_path(root), adapter.TASK, 'COMPLETE', 'Reviewed fixture')
    assert adapter.record(root, a, r, confirmed=True) == completed


@pytest.mark.parametrize('field,value', [('status','failed'), ('session_id','different'), ('request_id','different')])
def test_mismatched_or_unsuccessful_receipt(case, field, value):
    root, a, r = case
    data = json.loads(r.read_text()); data[field] = value
    r.write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises(ValueError):
        adapter.record(root, a, r, confirmed=True)
    assert reviews.status(adapter.db_path(root), adapter.TASK)['stage'] == 'WAITING_RESULT'


@pytest.mark.parametrize('field,value', [('content','page_count(21, 10) == 2'), ('model','different-model')])
def test_wrong_response(case, field, value):
    root, a, r = case
    data = json.loads(r.read_text()); data['result']['response'][field] = value
    r.write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises(ValueError):
        adapter.record(root, a, r, confirmed=True)


def test_operator_confirmation(case):
    root, a, r = case
    with pytest.raises(ValueError):
        adapter.record(root, a, r, confirmed=False)


def test_conflicting_evidence_cannot_replace_record(case):
    root, a, r = case
    state = adapter.record(root, a, r, confirmed=True)
    r.write_text(r.read_text() + '\n', encoding='utf-8')
    with pytest.raises(ValueError):
        adapter.record(root, a, r, confirmed=True)
    assert reviews.status(adapter.db_path(root), adapter.TASK) == state


def test_duplicate_key_refused(case):
    root, a, r = case
    a.write_text('{"status":"accepted","status":"accepted"}', encoding='utf-8')
    with pytest.raises(ValueError, match='Duplicate'):
        adapter.record(root, a, r, confirmed=True)
