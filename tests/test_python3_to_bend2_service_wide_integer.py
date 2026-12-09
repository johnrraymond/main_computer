"""Service integer boundary, independent of the standalone scalar ABI."""
from pathlib import Path
import runpy
import pytest
from test_python3_to_bend2_service_objects import native_store
from tools.python3_to_bend2.service_objects import translate_module, SERVICE_MAX_INT_DIGITS
from tools.python3_to_bend2.production_integer import RUNTIME, MAX_INT
from tools.python3_to_bend2.syntax import TranslationError

ROOT = Path(__file__).resolve().parents[1]


def test_actual_signature_intermediate_storage(native_store):
    c = native_store
    ns = runpy.run_path(str(ROOT/'main_computer/multisession_key_signing.py'))
    n, p = ns['_SECP256K1_N'], ns['_SECP256K1_P']
    r = ns['_point_multiply'](2, ns['_SECP256K1_G'])[0] % n
    e = int.from_bytes(ns['personal_sign_message_hash']('computational GC differential'), 'big')
    product = -e * pow(r, -1, n)
    assert len(str(abs(product))) > 128
    x, y = ns['_SECP256K1_G']
    triple = 3*x*x*pow(2*y % p, -1, p)
    assert 128 < len(str(triple)) <= 232
    for value in (product, triple, 10**256-1, -(10**256-1)):
        text = str(value)
        obj = c('integer', text)
        assert c('inttext', obj) == text
        assert c('probe', obj) == f'OK:I{value};'
        assert c('probe', c('jsonloads', c('text', text))) == f'OK:I{value};'
        assert c('probe', c('int', c('text', text))) == f'OK:I{value};'
        h = format(value, 'x')
        assert c('probe', c('format_hex_width', obj+','+c('integer','0'))) == f'OK:S{len(h)}:{h}'
        base = c('int_base', c('text', h)+','+c('integer','16'))
        assert c('probe', base) == f'OK:I{value};'
    with pytest.raises(AssertionError): c('integer', str(10**256))
    with pytest.raises(AssertionError): c('integer', str(-10**256))


def test_wide_bit_and_byte_boundaries(native_store):
    c = native_store
    def num(n): return c('integer', str(n))
    def call(op,*args): return c(op,','.join(args))
    for a in (2**511-1, 2**768-1, 10**256-1, -(10**256-1)):
        for op,b,want in [('bit_right',129,a>>129),('bit_and',2**800-1,a&(2**800-1)),('bit_xor',7,a^7)]:
            assert c('probe',call(op,num(a),num(b))) == f'OK:I{want};'
        for order in ('big','little'):
            data=a.to_bytes(108,order,signed=True)
            order_ref=c('text',order);yes=c('true')
            value=call('int_from_bytes',c('bytes',data.hex()),order_ref,yes)
            assert c('probe',value) == f'OK:I{a};'
            result=call('int_to_bytes',num(a),num(108),order_ref,yes)
            assert c('probe',result)==c('probe',c('bytes',data.hex()))
    assert c('probe',call('bit_left',num(1),num(850)))==f'OK:I{1<<850};'
    assert c('probe',call('bit_left',num(1),num(851))).startswith('ERR:OverflowError:')
    assert c('probe',call('bit_invert',num(10**256-1))).startswith('ERR:OverflowError:')


def test_service_parser_and_literal_domain_without_scalar_widening():
    assert SERVICE_MAX_INT_DIGITS == 256
    assert MAX_INT == 10**128-1
    assert 'Nat.is_le(String.length(text),128n)' in RUNTIME
    value=10**255+1
    code=translate_module(f'def f(a={value}):\n    return (a * 3) % {value}\n','wide.py',cases=[('f',[])])
    assert 'Nat.is_le(String.length(text),256n)' in code
    assert 'Nat.is_le(String.length(text),128n)' not in code
    assert 'SOInt.binary(2,' in code and 'SOInt.binary(4,' in code
    with pytest.raises(TranslationError):
        translate_module(f'def f():\n    return {10**256}\n','wide.py',cases=[('f',[])])
