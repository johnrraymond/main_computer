"""Source-linked C primitive regression; not full ELF acceptance."""
import ast
import datetime
import itertools
from pathlib import Path
import random
import struct
import pytest
from test_python3_to_bend2_service_objects import native_store

ROOT = Path(__file__).resolve().parents[1]


def ref(c, x):
    if type(x) is bool:
        return c('true' if x else 'false')
    if type(x) is float:
        return c('float_bits', struct.pack('>d', x).hex())
    return c('integer', str(x))


def check(c, a, b):
    x, y = ref(c, a), ref(c, b)
    for fn in (min, max):
        # Python chooses first on a tie; preserve the original arena handle.
        assert c(fn.__name__, x + ',' + y) == (x if fn(a,b) is a else y), (fn, a, b)


def test_native_extrema_python_differential(native_store):
    c = native_store
    values = [False, True, -2, 0, 1, -0.0, 0.0, -0.001, 0.001, 1.0, 90.0,
              -2**63, 2**63-1, float(2**63), 2**53+1, float(2**53),
              -(2**53+1), -float(2**53), 10**127, -10**127, 1e300, -1e300,
              5e-324, -5e-324, 1.25, -1.25]
    for a,b in itertools.product(values,repeat=2):
        check(c,a,b)
    rng = random.Random(9473)
    for _ in range(200):
        n = rng.randrange(-2**127, 2**127)
        check(c,n,float(n)); check(c,float(n),n)
    for op in ('min','max'):
        assert c('probe',c(op,c('text','bad')+','+ref(c,1))).startswith('ERR:TypeError:')
        complex_ref=c('complex_bits',struct.pack('>dd',1.0,0.0).hex())
        assert c('probe',c(op,complex_ref+','+ref(c,1))).startswith('ERR:TypeError:')


def test_actual_slh_startup_clamps(native_store):
    """Evaluate the real clamp expressions with isolated configuration inputs."""
    c=native_store
    for rel in ('main_computer/config.py','main_computer/stable_hub.py'):
        tree=ast.parse((ROOT/rel).read_text(encoding='utf-8-sig'))
        sites=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='max' and len(n.args)==2 and isinstance(n.args[0],ast.Constant) and type(n.args[0].value) is float]
        assert sites, rel
        for site in sites:
            lower=site.args[0].value
            for value in (-1.,0.,lower,lower*2,600.):
                check(c,lower,value)


def test_msk_datetime_extrema(native_store):
    c=native_store
    vals=['2026-12-01T12:15:30.123456-08:00','2026-12-01T20:15:30.123456+00:00','2026-12-02T20:15:30+00:00','2026-12-01T20:15:29+00:00']
    refs=[c('datetime_parse',c('text',s)) for s in vals]
    dates=[datetime.datetime.fromisoformat(s) for s in vals]
    for i,j in itertools.product(range(len(vals)),repeat=2):
        for fn in (min,max):
            assert c(fn.__name__,refs[i]+','+refs[j])==refs[i if fn(dates[i],dates[j]) is dates[i] else j]
    naive=c('datetime_parse',c('text','2026-12-01T20:15:30'))
    for op in ('min','max'):
        assert c('probe',c(op,refs[0]+','+naive)).startswith('ERR:TypeError:')
        assert c('probe',c(op,naive+','+refs[0])).startswith('ERR:TypeError:')
