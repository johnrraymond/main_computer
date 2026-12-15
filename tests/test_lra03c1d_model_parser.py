import json

import pytest

from tools.lra03c1c_model_qualification import CASES, apply_score, evaluate, rescore


def test_observed_gemma_response():
    content = '```json\n{"a1": 36, "a2": 49, "a3": "yes", "a4": "no", "a5": 6, "a6": 153, "a7": 80, "a8": "dabc"}\n```'
    result = apply_score({'final_content': content, 'done': True, 'done_reason': 'stop'}, CASES[0][2])
    assert result['correct'] == 8
    assert result['pass'] is True
    assert result['strict_pass'] is False
    assert result['normalization'] == 'markdown_json_fence'


@pytest.mark.parametrize('content', ['{"x": 1}', '```\n{"x": 1}\n```', '```JSON\r\n{"x": 1}\r\n```'])
def test_accepted_objects(content):
    result = evaluate(content, {'x': 1})
    assert result['valid_json'] and result['exact_keys'] and result['correct'] == 1
    assert result['strict_json'] == content.startswith('{')


@pytest.mark.parametrize('content', [
    '```json\n{"x": 1, "x": 1}\n```',
    '```json\n{"x": 1}\n``` trailing prose',
    '```json\n{"x": 1}\n```\n```json\n{"x": 1}\n```',
    'prefix {"x": 1}', '```json\n{"x": 1}', '```json\n[1]\n```',
])
def test_malformed_or_ambiguous_rejected(content):
    assert not evaluate(content, {'x': 1})['valid_json']


def test_exact_types_keys_and_completion_preserved():
    assert evaluate('```json\n{"x": true}\n```', {'x': 1})['correct'] == 0
    assert not evaluate('```json\n{"x": 1, "y": 2}\n```', {'x': 1})['exact_keys']
    assert not apply_score({'final_content': '{"x":1}', 'done': True, 'done_reason': 'length'}, {'x': 1})['pass']


def test_rescore_retains_original(tmp_path):
    p = tmp_path / 'report.json'
    old = {'results': [{'model': 'example', 'case': 'reasoning', 'final_content': '```json\n' + json.dumps(CASES[0][2]) + '\n```', 'done': True, 'done_reason': 'stop', 'pass': False, 'correct': 0, 'error': 'old parser failure'}], 'summary': {'example': {'correct': 0, 'passed_cases': 0, 'wall_seconds': 230.406}}}
    p.write_text(json.dumps(old), encoding='utf-8')
    rescore(p)
    assert json.loads(p.read_text()) == old
    new = json.loads((tmp_path / 'report.rescored.json').read_text())
    assert new['summary']['example'] == {'correct': 8, 'passed_cases': 1, 'strict_passed_cases': 0, 'wall_seconds': 230.406}
    assert 'error' not in new['results'][0]
