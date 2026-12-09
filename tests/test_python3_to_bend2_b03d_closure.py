import random
from pathlib import Path
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from test_python3_to_bend2_service_objects import native_store


def test_source_bits_and_random(tmp_path):
    code=Compiler('''import random
def demo(a,b):
    r = random.Random("hub seed")
    return (r.choice((1,2,3)), (a << b) | (a >> b), (a & b) ^ ~a)
''','entry.py',project_root=tmp_path).compile(cases=[('demo',[3,2])])
    for name in ('random_seed','random_choice','bit_left','bit_right','bit_or','bit_and','bit_xor','bit_invert'):
        assert '"'+name+'"' in code
    from tools.python3_to_bend2.native_scalar import assets
    c=assets(code)['native_scalar_effects.c']
    assert b'#include "service_integer_bits_random.h"' not in c
    assert b'so_mt_word' in c


def test_native_exact_bits_and_random(native_store):
    c=native_store
    def call(op,*args):return c(op,','.join(args))
    num=lambda n:c('integer',str(n))
    rng=random.Random(97)
    for i in range(80):
        a=rng.randrange(-(1<<256),1<<256);b=rng.randrange(-(1<<256),1<<256);k=rng.randrange(130)
        for cmd,y,want in [('bit_and',b,a&b),('bit_or',b,a|b),('bit_xor',b,a^b),('bit_left',k,a<<k),('bit_right',k,a>>k)]:
            assert c('probe',call(cmd,num(a),num(y)))==f'OK:I{want};'
        assert c('probe',call('bit_invert',num(a)))==f'OK:I{~a};'
    assert c('probe',call('bit_left',num(1),num(-1))).startswith('ERR:ValueError:')
    assert c('probe',call('bit_left',num(1),num(512)))==f'OK:I{1<<512};'
    assert c('probe',call('bit_left',num(1),num(851))).startswith('ERR:OverflowError:')
    assert c('probe',call('bit_right',num(-123),num(10**50)))=='OK:I-1;'
    seq=tuple(range(17));v=call('tuple',*[num(x) for x in seq])
    for seed in ('', 'a', 'stable-hub-test', b'\0a', -17, 0, 2**255+123):
        ref=c('text',seed) if isinstance(seed,str) else c('bytes',seed.hex()) if isinstance(seed,bytes) else num(seed)
        state=call('random_seed',ref);p=random.Random(seed)
        assert [int(c('probe',call('random_choice',state,v))[4:-1]) for _ in range(1300)]==[p.choice(seq) for _ in range(1300)]
    state=call('random_system');assert c('probe',call('random_choice',state,call('tuple'))).startswith('ERR:IndexError:')
    for _ in range(64):assert int(c('probe',call('random_choice',state,v))[4:-1]) in seq


def test_decimal_storage_and_task_identity(native_store):
    from decimal import Decimal
    c=native_store
    for coeff,exp in [(0,0),(0,4),(0,-10),(12345,-3),(12345,3),(-5432,-12),(10**80+1,-100)]:
        a=c('integer',str(coeff));b=c('integer',str(exp));v=c('decimal_new',a+','+b)
        d=Decimal(f'{coeff}e{exp}')
        for command,want in [('str',str(d)),('repr',repr(d)),('decimal_fixed',format(d,'f'))]:
            assert c('probe',c(command,v))==c('probe',c('text',want))
        assert c('scalar_kind',v)=='d'
        assert c('decimal_coefficient',v)==a
        assert c('decimal_exponent',v)==b
    root=c('frame');child=c('frame',root);other=c('frame')
    assert c('probe',c('task_identity',root))==c('probe',c('task_identity',child))
    assert c('probe',c('task_identity',root))!=c('probe',c('task_identity',other))
    assert c('probe',c('decimal_input',c('text','-0.000'))).startswith('ERR:NativeDomainError:')


def test_decimal_source_and_postponed_callback(tmp_path):
    code=Compiler('''from __future__ import annotations
from decimal import Decimal, ROUND_CEILING
import threading
def demo(value):
    def inner() -> int:
        return threading.get_ident()
    d = Decimal(value)
    return (d.quantize(Decimal("0.01")), d.normalize(), int(d.to_integral_value(rounding=ROUND_CEILING)), inner())
''','entry.py',project_root=tmp_path).compile(cases=[('demo',['12.125'])])
    for needle in ('SODec.quantize','SODec.normalize','SODec.integral','task_identity'):
        assert needle in code


def test_atomic_wrapper_preserves_retry():
    import ast
    from tools.python3_to_bend2.service_atomic_wrapper import lower
    source='''from functools import wraps
def decorate(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        atomic = getattr(self.store, "atomic", None)
        if callable(atomic):
            return atomic(lambda: method(self, *args, **kwargs))
        return method(self, *args, **kwargs)
    return wrapped
class Store:
    def __init__(self):
        self.count = 0
    def atomic(self, callback):
        callback()
        return callback()
class Ledger:
    def __init__(self,store):
        self.store = store
        self.count = 0
    @decorate
    def update(self, amount, *, delta=1):
        self.count += amount + delta
        return self.count
'''
    expected={};transformed={}
    exec(source,expected);exec(compile(lower(ast.parse(source),'entry.py'),'entry.py','exec'),transformed)
    for ns in (expected,transformed):
        ledger=ns['Ledger'](ns['Store']());assert ledger.update(5,delta=2)==14
        ledger=ns['Ledger'](object());assert ledger.update(5,delta=2)==7
