"""Regression for native Keccak list initialization; not full ELF acceptance."""
import ast
from pathlib import Path

from test_python3_to_bend2_service_objects import native_store
from tools.python3_to_bend2.service_objects import translate_module

ROOT = Path(__file__).resolve().parents[1]


def integer(c, n):
    return c('integer', str(n))


def repeat(c, a, b):
    return c('mul', a + ',' + b)


def test_sequence_repeat_python_differential(native_store):
    c = native_store
    for kind, factory, tag in [('list', list, 'L'), ('tuple', tuple, 'T')]:
        for values in ([], [0], [1, -2, 3]):
            seq = c(kind, ','.join(integer(c, n) for n in values))
            for n in (-2**63, -3, 0, 1, 2, 25, False, True):
                count = c('true' if n else 'false') if type(n) is bool else integer(c, n)
                expected = factory(values) * n
                encoded = 'OK:' + tag + '[' + ''.join(f'I{v};' for v in expected) + ']'
                for a, b in ((seq, count), (count, seq)):
                    result = repeat(c, a, b)
                    assert c('probe', result) == encoded
                    if kind == 'list':
                        assert result != seq
                    elif n == 1:
                        assert result == seq
            assert c('probe', seq) == 'OK:' + tag + '[' + ''.join(f'I{v};' for v in values) + ']'


def test_sequence_repeat_shallow_alias_and_independent_outer_list(native_store):
    c = native_store
    zero, one, two = (integer(c, n) for n in range(3))
    child = c('list', zero)
    original = c('list', child)
    result = repeat(c, original, two)
    assert c('index', result + ',' + zero) == child
    assert c('index', result + ',' + one) == child
    c('itemset', ','.join((child, zero, one)))
    assert c('probe', result) == 'OK:L[L[I1;]L[I1;]]'
    c('itemset', ','.join((result, zero, two)))
    assert c('probe', original) == 'OK:L[L[I1;]]'
    assert c('probe', result) == 'OK:L[I2;L[I1;]]'


def test_sequence_repeat_native_bounds_and_invalid_types(native_store):
    c = native_store
    for kind in ('list', 'tuple'):
        seq = c(kind, integer(c, 0))
        empty = c(kind)
        for a in (seq, empty):
            for n in (2**63, -(2**63)-1, 10**100):
                for x, y in ((a, integer(c,n)), (integer(c,n),a)):
                    assert c('probe', repeat(c,x,y)).startswith('ERR:OverflowError:')
        for n in (4097, 2**63-1):
            assert c('probe', repeat(c,seq,integer(c,n))).startswith('ERR:OverflowError:')
        assert c('probe', c('len',repeat(c,seq,integer(c,4096)))) == 'OK:I4096;'
        assert c('probe', c('len',repeat(c,empty,integer(c,2**63-1)))) == 'OK:I0;'
        for invalid in (c('text','3'), c('none'), c('list'), c('float_bits','4008000000000000')):
            for x,y in ((seq,invalid),(invalid,seq)):
                assert c('probe',repeat(c,x,y)).startswith('ERR:TypeError:')


def test_actual_keccak_repeat_sites_and_lowering(native_store):
    c = native_store
    path = ROOT/'main_computer/multisession_key_signing.py'
    tree = ast.parse(path.read_text(encoding='utf-8-sig'))
    for name in ('keccak256', '_keccak_f1600'):
        fn = next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name == name)
        sites = [n for n in ast.walk(fn) if isinstance(n,ast.BinOp) and isinstance(n.op,ast.Mult) and isinstance(n.left,ast.List)]
        assert len(sites) == 1, name
        site = sites[0]
        expected = eval(compile(ast.Expression(site),str(path),'eval'),{'__builtins__':{}})
        assert expected == [0]*25
        seq = c('list', ','.join(integer(c,ast.literal_eval(x)) for x in site.left.elts))
        result = repeat(c,seq,integer(c,ast.literal_eval(site.right)))
        assert c('probe',result) == 'OK:L[' + 'I0;'*25 + ']'
        c('itemset',','.join((result,integer(c,0),integer(c,9))))
        assert c('probe',result) == 'OK:L[I9;'+'I0;'*24+']'
        assert c('probe',seq) == 'OK:L[I0;]'
        source = 'def witness():\n    return ' + ast.unparse(site) + '\n'
        bend = translate_module(source,'witness.py',cases=[('witness',[])])
        assert 'SOInt.binary(2,' in bend and '"mul"' in bend
