"""Exact service arithmetic differential; actual C runtime, not ELF certification."""
import operator
import random
from pathlib import Path
from test_python3_to_bend2_service_objects import native_store
from tools.python3_to_bend2.service_objects import translate_module


def test_signed_arithmetic_differential(native_store):
    c=native_store
    rng=random.Random(20261208)
    values=[0,1,-1,2,-2,2**63-1,-2**63,2**63,-2**63-1,2**255-19,-(2**256-1),10**256-1,-(10**256-1)]
    pairs=[(a,b) for a in values for b in values]+[(rng.randrange(-2**384,2**384),rng.randrange(-2**384,2**384)) for _ in range(100)]
    ops={'add':operator.add,'sub':operator.sub,'mul':operator.mul,'floordiv':operator.floordiv,'mod':operator.mod,'lt':operator.lt,'le':operator.le,'gt':operator.gt,'ge':operator.ge}
    def ref(v): return c('integer',str(v))
    for a,b in pairs:
        ar,br=ref(a),ref(b)
        for name,fn in ops.items():
            got=c('probe',c('native_int:'+name,ar+','+br))
            try: expected=fn(a,b)
            except ZeroDivisionError:
                assert got.startswith('ERR:ZeroDivisionError:');continue
            if type(expected) is bool:
                assert got==c('probe',c('true' if expected else 'false'))
            elif len(str(abs(expected)))>256:
                assert got.startswith('ERR:OverflowError:')
            else: assert got==f'OK:I{expected};',(name,a,b,got)
        for name,choose in [('max',a>=b),('min',a<=b)]:
            assert c('native_int:'+name,ar+','+br)==(ar if choose else br)
        assert c('probe',c('native_int:neg',ar))==f'OK:I{-a};'


def test_noninteger_delegation_and_boolean(native_store):
    c=native_store
    one=c('true');zero=c('false');two=c('integer','2');text=c('text','ab');lst=c('list',one)
    assert c('probe',c('native_int:add',one+','+two))=='OK:I3;'
    assert c('probe',c('native_int:neg',one))=='OK:I-1;'
    assert c('native_int:min',zero+','+c('integer','0'))==zero
    for name,args in [('add',text+','+text),('mul',lst+','+two),('mul',two+','+lst),('mul',text+','+two),('lt',text+','+text),('add',text+','+two),('neg',c('float_bits','4000000000000000'))]:
        assert c('probe',c('native_int:'+name,args))==c('probe',c(name,args))


def test_native_bridge_emission():
    code=translate_module('def f(a,b):\n    return (-a*b)//b, a%b, min(a,b)\n','native-int.py',cases=[('f',[8,3])])
    assert 'Service.raw("native_int:" ++ cmd,a ++ "," ++ b)' in code
    assert 'Service.raw("native_int:neg",ref)' in code
    assert 'SOInt.binary(2,' in code and 'SOInt.binary(3,' in code and 'SOInt.binary(4,' in code
