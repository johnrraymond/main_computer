"""Source-linked trim regression using real shared C runtime (not ELF acceptance)."""
import ast
from pathlib import Path
import itertools
from test_python3_to_bend2_service_objects import native_store

ROOT = Path(__file__).resolve().parents[1]


def text(c, value):
    return c('text_hex', value.encode().hex())


def binary(c, value):
    return c('bytes', value.hex())


def call(c, op, receiver, chars=None):
    return c(op, receiver if chars is None else receiver + ',' + chars)


def test_text_trim_python_differential(native_store):
    c = native_store
    values = ['', ' ', '///', '/a/b///', 'abcaba', '\x00a\x00', '\u3000é\u00a0', '😀é😀', 'éaê', '\x1c\x85\t X \n', 'a b']
    chars = [None, '', '/', 'ab', 'é😀', '\x00', '\u3000\u00a0', ' ']
    for value, ch, op in itertools.product(values, chars, ('strip', 'rstrip', 'lstrip')):
        x = text(c, value)
        y = c('none') if ch is None else text(c, ch)
        result = call(c, 'strip_chars' if op == 'strip' else op, x, y)
        expected = getattr(value, op)(ch)
        assert c('probe', result) == f'OK:S{len(expected)}:{expected}', (value, ch, op)
        if ch is None:
            assert c('probe', call(c, op, x)) == f'OK:S{len(expected)}:{expected}'


def test_binary_trim_python_differential(native_store):
    c = native_store
    for value, chars, op in itertools.product([b'', b'===', b'a=b==', b'\0\xffabc\xff\0', b'\x1c \tX\r\n', bytes(range(256))], [None, b'', b'=', b'\xff\0', b' \t'], ('strip','rstrip','lstrip')):
        for mutable in (False, True):
            x = binary(c,value)
            if mutable:
                x = c('bytearray_construct', x)
            y = c('none') if chars is None else binary(c,chars)
            result = call(c, 'strip_chars' if op == 'strip' else op, x, y)
            expected = getattr(value,op)(chars)
            assert c('flag', c('isinstance:bytearray' if mutable else 'isinstance:bytes', result)) == '1'
            assert c('probe', c('bytes_construct',result)) == f'OK:Y{len(expected)}:{expected.hex()}'
            if mutable:
                assert result != x
                assert c('probe', c('bytes_construct',x)) == f'OK:Y{len(value)}:{value.hex()}'


def test_trim_invalid_type_refusal(native_store):
    c = native_store
    for x,y in ((text(c,'foo'),binary(c,b'o')),(binary(c,b'foo'),text(c,'o')),(text(c,'foo'),c('integer','1')),(c('integer','1'),text(c,'o'))):
        for op in ('strip_chars','rstrip','lstrip'):
            assert c('probe',call(c,op,x,y)).startswith('ERR:TypeError:')


def test_actual_slh_rstrip_sites(native_store):
    c=native_store
    sites=[]
    for name in ('config','stable_hub','stable_hub_topology','stable_hub_msk','stable_hub_worker_sessions','pinky_reserve_identity','credit_units'):
        tree=ast.parse((ROOT/'main_computer'/f'{name}.py').read_text(encoding='utf-8-sig'))
        found=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='rstrip' and len(n.args)==1 and isinstance(n.args[0],ast.Constant) and isinstance(n.args[0].value,str)]
        assert found,name
        sites.extend((name,n.lineno,n.args[0].value) for n in found)
    assert {ch for _,_,ch in sites} == {'/','=','0'}
    for name,line,ch in sites:
        for value in ('',ch*3,'https://example.test'+ch*3,'a'+ch+'b'+ch):
            expected=value.rstrip(ch)
            assert c('probe',call(c,'rstrip',text(c,value),text(c,ch)))==f'OK:S{len(expected)}:{expected}',(name,line)
