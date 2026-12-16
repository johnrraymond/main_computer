"""Regression contracts for large field tables and flat continuation chains."""
import sys
from tools.python3_to_bend2.service_objects import Compiler


def test_large_dataclass_metadata_without_recursion_override():
    source = ('from __future__ import annotations\nfrom dataclasses import dataclass, fields\n'
              '@dataclass(frozen=True)\nclass Record:\n' +
              ''.join(f'    field_{i}: int = {i}\n' for i in range(110)) +
              'def run():\n    return len(fields(Record))\n')
    limit = sys.getrecursionlimit()
    result = Compiler(source, 'large_record.py').compile(cases=[('run', [])])
    assert sys.getrecursionlimit() == limit
    assert 'record_fields_declare:large_record.Record' in result
    assert 'field_109' in result


def test_long_flat_block_and_module_initializer():
    source = ''.join(f'g_{i} = {i}\n' for i in range(1100))
    source += 'def run():\n' + ''.join(f'    x = {i}\n' for i in range(1100)) + '    return x\n'
    limit = sys.getrecursionlimit()
    result = Compiler(source, 'long_block.py').compile(cases=[('run', [])])
    assert sys.getrecursionlimit() == limit
    assert 'putg:long_block.g_1099' in result


def test_evaluation_chain_preserves_order_and_error_continuations():
    compiler = Compiler('', 'chain.py')
    initial = ['prior']
    caps = ['frame']
    values = []
    body = compiler.evals(['action_one()', 'action_two()', 'action_three()'], 'String', caps,
                         lambda refs: values.extend(refs) or ['result(' + ','.join(refs) + ')'], initial)
    assert caps == ['frame'] and initial == ['prior']
    assert len(values) == 4 and values[0] == 'prior'
    assert 'action_one()' in '\n'.join(body)
    # Inner continuation emitted first. Each subsequent action belongs only
    # to the preceding successful continuation, not its error branch.
    assert len(compiler.defs) == 3
    assert 'result(' + ','.join(values) + ')' in compiler.defs[0]
    for index, action in ((1, 'action_three()'), (2, 'action_two()')):
        definition = compiler.defs[index]
        assert action in definition.split('case False{}:')[1]
        assert action not in definition.split('case False{}:')[0]
    assert all('case True{}:' in d for d in compiler.defs)
