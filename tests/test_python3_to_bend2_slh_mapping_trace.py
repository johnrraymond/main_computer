"""Native mapping and failure metadata regression (no full ELF claim)."""
import ast
from pathlib import Path
import pytest
from test_python3_to_bend2_service_objects import native_store

ROOT = Path(__file__).resolve().parents[1]


def test_mapping_views_and_failure_context(native_store, monkeypatch, capfd):
    c = native_store
    monkeypatch.setenv('PY3_SERVICE_FAILURE_TRACE', '1')
    tree = ast.parse((ROOT/'main_computer/hub_resource_limits.py').read_text(encoding='utf8'))
    node = next(n for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'ENV_POLICY_FIELDS' for t in n.targets))
    policy = ast.literal_eval(node.value)
    refs = [c('text', value) for pair in policy.items() for value in pair]
    mapping = c('dict', ','.join(refs))
    for op, expected in [('keys', list(policy)), ('values', list(policy.values()))]:
        it = c('iter', c(op, mapping))
        assert [c('probe', c('next', it)) for _ in expected] == [f'OK:S{len(x)}:{x}' for x in expected]
        assert c('next', it) == 'n'
    items = c('items', mapping)
    it = c('iter', items)
    for key, value in policy.items():
        assert c('probe', c('next', it)) == f'OK:T[S{len(key)}:{key}S{len(value)}:{value}]'
    assert c('next', it) == 'n'
    monkeypatch.setenv('BIN05I_TEST_SECRET', 'never-print-this-value')
    assert c('items', c('environment')).startswith('v')
    k, v = c('text', 'new-key'), c('text', 'new-value')
    c('itemset', ','.join((mapping, k, v)))
    assert c('probe', c('len', items)) == f'OK:I{len(policy)+1};'
    assert not capfd.readouterr().err
    frame = c('frame')
    invalid = c('list')
    c('putg:fixture.mapping', frame+','+invalid)
    for _ in range(40):
        c('text', 'never-print-this-value')
    retrieved = c('getg:fixture.mapping', frame)
    assert retrieved == invalid
    with pytest.raises(AssertionError):
        c('items', retrieved)
    err = capfd.readouterr().err
    assert 'command=items ' in err and 'stage=dispatch argc=1' in err
    assert f'arg0={invalid[1:]}:LIST:0' in err
    assert 'command=getg:fixture.mapping argc=1' in err and f'result={invalid[1:]}:LIST:0' in err
    assert err.count('PY3_SERVICE_PRIMITIVE_CONTEXT ') == 32
    assert 'never-print-this-value' not in err
    with pytest.raises(AssertionError):
        c('items', 'v4294967295')
    assert 'stage=parse_refs argc=0' in capfd.readouterr().err
    monkeypatch.delenv('PY3_SERVICE_FAILURE_TRACE')
    with pytest.raises(AssertionError):
        c('items', invalid)
    assert not capfd.readouterr().err
