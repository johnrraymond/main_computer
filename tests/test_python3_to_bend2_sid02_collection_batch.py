"""Native list/tuple iteration, deletion and bounded fixed formatting."""
import itertools, struct
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

@pytest.mark.parametrize('body,token', [
 ('return list(reversed(xs))','sequence_reversed'),
 ('return tuple(reversed(xs))','sequence_reversed'),
 ('return next(reversed(xs), None)','sequence_reversed'),
 ('return list(zip(xs, ys))','sequence_zip'),
 ('return list(zip(xs))','sequence_zip'),
 ('return list(zip())','sequence_zip'),
 ('return list(zip(xs, ys, xs))','sequence_zip'),
 ('for x,y in zip(xs, ys):\n  return x+y','sequence_zip'),
 ('for x in reversed(xs):\n  return x','sequence_reversed'),
 ('del xs[0]\n return xs','itemdel'),
 ('del xs[-1]\n return xs','itemdel'),
 ('del xs[:2]\n return xs','list_slice_delete'),
 ('del xs[2:]\n return xs','list_slice_delete'),
 ('del xs[::-1]\n return xs','list_slice_delete'),
 ('del xs[::2]\n return xs','list_slice_delete'),
 ('del xs[ys:]\n return xs','list_slice_delete'),
 ('return f"{xs:.0f}"','format_fixed'),
 ('return f"{xs:.1f}"','format_fixed'),
 ('return f"{xs:.6f}"','format_fixed'),
 ('return f"{xs:.20f}"','format_fixed'),
])
def test_lowering(body,token):
    assert token in Compiler('def f(xs,ys):\n '+body+'\n','fixture.py').compile(cases=[])

@pytest.mark.parametrize('body', ['return zip(xs, ys, strict=True)', 'return zip(*xs)', 'return reversed(xs,ys)', 'return f"{xs:.21f}"'])
def test_unsupported_forms(body):
    with pytest.raises(TranslationError): Compiler('def f(xs,ys):\n '+body+'\n','fixture.py').compile(cases=[])

def test_native_collections(native_store):
    c=native_store
    def op(cmd,*args):return c(cmd,','.join(args))
    def val(cmd,*args):return c('probe',op(cmd,*args))
    def integer(x):return c('integer',str(x))
    def listref(xs):return op('list',*[integer(x) for x in xs])
    def bound(x):return op('none') if x is None else integer(x)
    def collect(it):
        out=[]
        while True:
            r=op('next',it)
            if r=='n':return out
            out.append(c('probe',r))
    for xs in ([],[1],[1,2,3]):
        a=listref(xs)
        assert collect(op('sequence_reversed',a))==[c('probe',integer(x)) for x in reversed(xs)]
        for ys in ([],[4],[4,5],[4,5,6,7]):
            b=op('tuple',*[integer(x) for x in ys]);it=op('sequence_zip',a,b)
            assert op('iter',it)==it
            assert collect(it)==[c('probe',op('tuple',integer(x),integer(y))) for x,y in zip(xs,ys)]
            assert op('next',it)=='n'
    assert collect(op('sequence_zip'))==[]
    a=listref([1,2]);b=listref([3,4]);it=op('sequence_zip',a,b)
    op('itemset',a,integer(0),integer(9));assert c('probe',op('next',it))=='OK:T[I9;I3;]'
    op('append',a,integer(5));op('append',b,integer(6));assert collect(it)==['OK:T[I2;I4;]','OK:T[I5;I6;]']
    a=listref([1,2]);it=op('sequence_reversed',a);op('append',a,integer(3));assert collect(it)==['OK:I2;','OK:I1;']
    a=listref([1,2]);it=op('sequence_reversed',a);op('itemdel',a,integer(0));assert collect(it)==[]
    for i in (-5,-1,0,2,5,10**30):
        xs=[1,2,3];a=listref(xs)
        try: del xs[i]
        except IndexError:assert val('itemdel',a,integer(i)).startswith('ERR:IndexError:')
        else:
            assert val('itemdel',a,integer(i))=='OK:N;'
            assert c('probe',a)==c('probe',listref(xs))
    for lo,hi,step in itertools.product((None,-10,-2,0,2,10,10**30), (None,-10,-1,0,3,10), (None,-3,-1,0,1,2,10**30,-10**30)):
        xs=[1,2,3,4,5];a=listref(xs)
        try:del xs[slice(lo,hi,step)]
        except ValueError:assert val('list_slice_delete',a,*map(bound,(lo,hi,step))).startswith('ERR:ValueError:')
        else:
            assert val('list_slice_delete',a,*map(bound,(lo,hi,step)))=='OK:N;'
            assert c('probe',a)==c('probe',listref(xs)),(lo,hi,step)
    for x in (0.0,-0.0,1.25,-1.25,1.35,0.1,1e100,1e-100,1.7976931348623157e308):
        ref=c('float_bits',struct.pack('>d',x).hex())
        for precision in (0,1,2,6,20):
            assert val('format_fixed',ref,integer(precision))==c('probe',c('text',f'{x:.{precision}f}'))
    assert val('sequence_zip',integer(1)).startswith('ERR:TypeError:')
    assert val('sequence_reversed',integer(1)).startswith('ERR:TypeError:')
    assert val('list_slice_delete',op('tuple'),op('none'),op('none'),op('none')).startswith('ERR:TypeError:')
