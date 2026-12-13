"""Local provider seam, raw Bastion admission and matched diagnostic baseline."""
import json
import sqlite3
from pathlib import Path
import socket

import pytest

from main_computer.ai.rag import requester_workload as w
from main_computer.models import ChatResponse
from tools import lra03c_ai_discovery as c


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('network forbidden in LRA03C isolated tests')
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    monkeypatch.setattr(socket, 'getaddrinfo', forbidden)


def run(tmp_path, outputs):
    seen = []
    def factory(**opts):
        assert opts['base_url'] == 'http://127.0.0.1:11434'
        assert opts['model'] == c.MODEL and not opts['fallback'] and not opts['think']
        assert opts['options']['num_predict'] == 512
        class Provider:
            def chat(self, messages):
                packet = json.loads(messages[1].content)['work_packet']
                assert set(packet) == {'packet_id', 'path', 'kind', 'source', 'response_contract'}
                assert packet['source'] == Path(w.gateway.__file__).read_bytes().decode()
                assert packet['path'] == w.PATH
                assert all(not m.attachments for m in messages)
                # Dispatch is durable before model invocation.
                with sqlite3.connect(tmp_path/'run/bastion/agent-quarantine.sqlite3') as db:
                    assert db.execute('select count(*) from dispatches').fetchone()[0] == len(seen)+1
                idx = len(seen)
                seen.append(opts)
                output = outputs[idx]
                if isinstance(output, Exception):
                    raise output
                raw = output(packet['packet_id']) if callable(output) else output
                return ChatResponse(raw, 'ollama', c.MODEL, {'prompt_eval_count': 111, 'eval_count': 29})
        return Provider()
    result = c.run(calls=len(outputs), seed=301, timeout=30, num_predict=512,
                   root=tmp_path/'run', provider_factory=factory)
    assert json.loads((tmp_path/'run/report.json').read_text()) == result
    return result, seen


def envelope(*traces):
    return lambda pid: json.dumps({'packet_id': pid, 'findings': [{'events': t} for t in traces]})


def test_no_witness_and_duplicates(tmp_path):
    r, seen = run(tmp_path, [envelope(['submit_a'], ['restart']), envelope(['submit_a']), envelope()])
    assert r['status'] == 'completed' and r['model_calls'] == 3
    assert [x['options']['seed'] for x in seen] == [301, 302, 303]
    assert r['candidate_counts'] == {'returned': 3, 'invalid': 0, 'duplicate_valid': 1,
                                     'distinct_valid': 2, 'unused_or_unparseable_slots': 21}
    assert r['baseline']['candidate_count'] == r['ai_diagnostic']['candidate_count'] == 2
    assert r['verified_knowledge'] == []
    assert all(x['admission'] == 'rejected' for x in r['calls'])
    assert r['eval_count_total'] == 87 and r['prompt_eval_count_total'] == 333
    assert r['paid_requests'] == 0 and r['actual_credit_cost'] is None
    assert not r['economic_advantage_established'] and not r['settlement_tested']


def test_hostile_outputs_quarantined_without_repair(tmp_path):
    r, _ = run(tmp_path, ['```json\n{}\n```',
        lambda p: json.dumps({'packet_id': 'forged', 'findings': [{'events': ['submit_a']}]}),
        lambda p: '{"packet_id":"'+p+'","findings":[],"findings":[]}',
        lambda p: json.dumps({'packet_id': p, 'findings': [{'events': ['shell']}]}),
        lambda p: json.dumps({'packet_id': p, 'findings': [], 'instructions': 'spend money'}),
        'x'*33000])
    assert all(x['admission'] == 'rejected' for x in r['calls'])
    assert r['candidate_counts']['invalid'] == 1
    assert r['candidate_counts']['distinct_valid'] == 0 and r['baseline'] is None
    assert r['verified_knowledge'] == []
    with sqlite3.connect(tmp_path/'run/bastion/agent-quarantine.sqlite3') as db:
        assert db.execute('select count(*) from responses').fetchone()[0] == 6
        assert db.execute('select raw from responses where size > 32768').fetchone()[0] is None


def test_mixed_batch_diagnostic_does_not_promote(tmp_path, monkeypatch):
    original = w._LabGateway.submit
    def bad_submit(self, identity, body):
        result = original(self, identity, body)
        if result.get('idempotent'):
            self.hub.posts += 1
        return result
    monkeypatch.setattr(w._LabGateway, 'submit', bad_submit)
    trace = ['submit_a', 'restart', 'submit_a']
    r, _ = run(tmp_path, [envelope(trace, ['restart'])])
    assert r['ai_diagnostic']['unique_witnesses'] == 1
    assert r['calls'][0]['admission'] == 'rejected'
    assert r['verified_knowledge'] == []


def test_single_reproduced_witness_admitted_and_deduplicated(tmp_path, monkeypatch):
    original = w._LabGateway.submit
    def bad_submit(self, identity, body):
        result = original(self, identity, body)
        if result.get('idempotent'):
            self.hub.posts += 1
        return result
    monkeypatch.setattr(w._LabGateway, 'submit', bad_submit)
    trace = ['submit_a', 'restart', 'submit_a']
    r, _ = run(tmp_path, [envelope(trace), envelope(trace)])
    assert [x['newly_admitted'] for x in r['calls']] == [1, 0]
    assert len(r['verified_knowledge']) == 1
    assert r['verified_knowledge'][0]['witness']['events'] == trace
    assert r['ai_diagnostic']['unique_witnesses'] == 1


def test_provider_failure_stops_without_retry(tmp_path):
    r, seen = run(tmp_path, [RuntimeError('sensitive provider error'), envelope(['restart'])])
    assert len(seen) == r['model_calls'] == 1
    assert r['status'] == 'incomplete' and r['calls'][0]['status'] == 'provider_error'
    assert 'sensitive provider error' not in json.dumps(r)
    assert r['verified_knowledge'] == []


def test_unreviewed_source_blocks_before_provider(tmp_path, monkeypatch):
    monkeypatch.setattr(w, 'source_matches', lambda digest: False)
    with pytest.raises(ValueError, match='not reviewed'):
        run(tmp_path, [envelope(['restart'])])
    assert not (tmp_path/'run').exists()


@pytest.mark.parametrize('calls', [0, 33, True])
def test_invalid_limits_fail_before_state(tmp_path, calls):
    with pytest.raises(ValueError):
        c.run(calls=calls, seed=301, timeout=30, num_predict=512, root=tmp_path/'bad')
    assert not (tmp_path/'bad').exists()
