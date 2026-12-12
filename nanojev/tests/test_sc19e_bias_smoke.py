import copy
import json
from tools import nanojev_sc19e_bias_smoke as S
from tools import nanojev_sc08_set1_affix_smoke as A
from tools import nanojev_sc19e_campaign as C


def test_individual_affixes_and_shards():
    words = S.dictionary()
    rows = S.generate(62027901, words)
    assert rows == S.generate(62027901, words)
    base, replacement, donor = rows
    assert len({x['affixId'] for x in rows}) == len({x['biasShard']['id'] for x in rows}) == 3
    assert all(A.decode(x['words'], words).hex() == x['seedHex'] for x in rows)
    assert sum(a != b for a,b in zip(base['words'], replacement['words'])) == 1
    pos = replacement['replacement']['position'] - 1
    assert replacement['words'][pos] == donor['words'][pos]
    assert replacement['parentAffix'] == base['affixId'] and replacement['donorAffix'] == donor['affixId']
    assert base['biasShard']['favored'] == 'population'
    assert replacement['biasShard']['favored'] == 'fleet'
    assert rows != S.generate(62027902, words)


def test_math_tie_and_crossed_bias_oracle():
    rows, cases, probes = S.deck(62027901, S.dictionary())
    assert len(probes) == 36
    assert len({(p['case'],p['individual'],p['biasOwner'],p['reverse']) for p in probes}) == 36
    assert all(abs(v[0]-v[1]) < 1e-12 for c in cases for v in c['mathFeatures'].values())
    for c in cases:
        assert S.expected(c, rows[0]['biasShard']) == -S.expected(c, rows[1]['biasShard'])
        for i in rows:
            shard = i['biasShard']
            assert S.expected(c, shard) == -S.expected(c, shard, True)
            # The model prompt cannot carry the answer or affix provenance.
            assert i['generationId'] not in S.question(c, shard)
            assert 'expected' not in S.question(c, shard)
    p = {(x['case'],x['individual'],x['biasOwner'],x['reverse']):x for x in probes}
    for c in cases:
        for i in rows:
            a = p[c['id'], 'original', i['individual'], False]
            b = p[c['id'], 'replacement', i['individual'], False]
            assert a['prompt'] == b['prompt'] and a['words'] != b['words']


def test_scoring_cannot_confuse_constant_output_with_generalization():
    _, _, probes = S.deck(62027901, S.dictionary())
    result = S.evaluate(probes, [{'wide':p['expected']} for p in probes])
    assert result['result'] == 'CONTROLLED_DIRECTION_PASS'
    assert result['bothOrdersCorrect'] == result['orderPairs'] == 18
    assert result['biasExchangeCorrect'] == result['biasExchangeGroups'] == 12
    assert result['fixedBiasAcrossAffixesCorrect'] == result['fixedBiasGroups'] == 12
    bad = S.evaluate(probes, [{'wide':1} for _ in probes])
    assert bad['correct'] == 18 and bad['bothOrdersCorrect'] == bad['biasExchangeCorrect'] == 0
    assert bad['result'] == 'CONTROLLED_DIRECTION_NOT_QUALIFIED'
    flipped = copy.deepcopy(probes)
    assert S.evaluate(flipped, [{'wide':0} for _ in probes])['correct'] == 0


def test_plan_only_through_existing_entrypoint(tmp_path):
    out = tmp_path/'smoke'
    assert C.main(['--bias-smoke','--root',str(out),'--plan-only']) == 0
    report = json.loads((out/'report.json').read_text())
    assert report['status'] == 'PLAN_ONLY' and report['probeCalls'] == 0
    assert report['plannedProbeCalls'] == 36
    assert not (out/'observations.jsonl').exists()
    assert len(json.loads((out/'bias-shards.json').read_text())['individuals']) == 3


def test_probe_passes_only_prompt_and_affix_to_existing_readout(tmp_path, monkeypatch):
    import types
    import sys
    import tools
    _, _, probes = S.deck(62027901, S.dictionary())
    class FakeHead:
        tok = object()
        max_length = 4096
        calls = []
        def predict(self, case, body, side):
            assert set(case) == {'id','population','prompt'}
            assert side == 0 and body
            assert case['population'] == 'game'
            assert 'expected' not in case['prompt']
            self.calls.append((case,body,side))
            self.last_activation = [1., -2.]
            return {'wide': 1.}
    # Only tokenization/readout interface is doubled; no live model result.
    native = types.SimpleNamespace(tok_ids=lambda tok, text: [ord(c) for c in text],
        native_ids=lambda tok, q, body, side, **kw: body + [ord(c) for c in q])
    monkeypatch.setitem(sys.modules, 'tools.nanojev_ai15_native', native)
    monkeypatch.setattr(tools, 'nanojev_ai15_native', native, raising=False)
    head = FakeHead()
    result = S.run_probes(head, probes, tmp_path)
    assert len(head.calls) == 36 and result['correct'] == 18
    rows = [json.loads(line) for line in (tmp_path/'observations.jsonl').read_text().splitlines()]
    assert len(rows) == 36 and all(r['activationHash'] == S.digest(r['activation']) for r in rows)
    assert all(r['inputHash'] == S.digest(head.calls[i][1] + [ord(c) for c in r['prompt']]) for i,r in enumerate(rows))
