"""Native integration regression: do not retain aliases to mutable game state."""
from tools import nanojev_sc15h_acceptance as H


def test_replay_batch_preserves_each_intermediate_state():
    state = H.A.game('current', 'start', seed=62027018)['state']
    current = state
    decisions, expected = [], []
    for actor in range(2):
        v = H.A.game('current', 'legal', state=current, actor=actor)
        key = v['keys'][0]
        scores = [float(k == key) for k in v['keys']]
        z = H.bridge('apply', current, actor=actor, key=key, keys=v['keys'], scores=scores, stateHash=v['stateHash'])
        decisions.append(dict(actor=actor, legalKeys=v['keys'], selected=key, scores=scores, receipt=z['receipt']))
        current = z['state']
        expected.append(current)
    replay = H.bridge('replay-actions', state, decisions=decisions)['steps']
    assert [v['state'] for v in replay] == expected
    assert [len(v['state']['acted']) for v in replay] == [1, 2]


def test_tick_evidence_preserves_true_before_state():
    state = H.A.game('current', 'start', seed=62027018)['state']
    before = H.bridge('wait-block', state, count=18)['state']
    objective = dict(polity=0, target=0)
    result = H.bridge('tick-evidence', before, objectives=[objective])
    after = result['state']
    native = H.A.game('current', 'tick', state=before)
    assert after == native['state']
    e = result['evidence'][0]['evidence']
    assert (e['before']['turn'], e['after']['turn']) == (before['t'], after['t'])
    assert e['before']['stock'] == before['systems'][0]['stock']
    assert e['after']['stock'] == after['systems'][0]['stock']
    assert e['stockDelta'] == {k: after['systems'][0]['stock'][k] - v for k, v in before['systems'][0]['stock'].items()}
    assert e['metricsDelta']['production'] == after['metrics']['production'] - before['metrics']['production'] > 0
