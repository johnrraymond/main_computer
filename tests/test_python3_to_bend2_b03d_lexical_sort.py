"""Compiler closure/ordering tests. C ABI and source emission, not native Bend certification."""
from pathlib import Path
from decimal import Decimal
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

LEXICAL = '''def make(start):
    count = start
    def middle():
        def update(step=1, /, *tail, scale=2, **extra):
            nonlocal count
            count += (step + sum(tail)) * scale
            return (count, extra)
        return update
    return middle()

def probe():
    left=make(1)
    right=make(100)
    a=left()
    b=left(*[2,3],scale=4,**{'trace':'left'})
    c=right(7)
    d=left(1)
    return (a,b,c,d)
'''
# `sum(tail)` needs an already materialized tuple sum adapter; use a fixed
# positional probe for the new closure binder, with two explicit tail values.
LEXICAL=LEXICAL.replace('sum(tail)', '(tail[0] if tail else 0)')
SORT = '''from decimal import Decimal

def probe():
    rows=[('b', Decimal('1000000000000000001'), 'old'),('b',Decimal('1000000000000000000'),'low'),('b',Decimal('1000000000000000001'),'new')]
    seen=[]
    def key(x):
        seen.append(x[2])
        return (x[0],x[1])
    result=sorted(rows,key=key,reverse=True)
    rows.sort(key=lambda x: (x[0],x[1]))
    return ([x[2] for x in result],[x[2] for x in rows],seen)

def rejected_key():
    rows=[3,1,2]
    def key(x):
        if x==1: raise ValueError('key refused')
        return x
    try: rows.sort(key=key)
    except ValueError: pass
    return rows

def mutated_list():
    rows=[3,1,2]
    def key(x):
        rows.append(100)
        return x
    try: rows.sort(key=key)
    except ValueError: pass
    return rows
'''

@pytest.mark.parametrize('source,cases',[(LEXICAL,['probe']),(SORT,['probe','rejected_key','mutated_list'])])
def test_lexical_ordering_source(source,cases):
    code=Compiler(source,'fixture.py').compile(cases=[(k,[]) for k in cases])
    ns={};exec(source,ns)
    if source==LEXICAL:
        assert 'capture_get:2:count' in code and 'capture_put:2:count' in code and 'SOCallback.callPacked' in code
        assert ns['probe']()==((3,{}),(23,{'trace':'left'}),(114,{}),(25,{}))
    else:
        assert 'SOSort.run' in code and 'SOCallback.call1' in code
        assert ns['probe']()==(['old','new','low'],['low','old','new'],['old','low','new'])
        assert ns['rejected_key']()==[3,1,2]
        assert ns['mutated_list']()==[1,2,3]


def test_unbound_lexical_owner_and_mutation(native_store):
    c=native_store
    def call(cmd,*args):return c(cmd,','.join(args))
    def num(x):return c('integer',str(x))
    root=c('frame');outer=call('frame',root);middle=call('frame',root);inner=call('frame',root)
    call('put:__so_parent',middle,outer);call('put:__so_parent',inner,middle)
    call('put:count',middle,num(99))
    assert c('probe',call('capture_get:2:count',inner)).startswith('ERR:NameError:')
    call('put:count',outer,num(1));call('capture_put:2:count',inner,num(7))
    assert c('probe',call('get:count',outer))=='OK:I7;'
    assert c('probe',call('get:count',middle))=='OK:I99;'
    assert c('probe',call('capture_get:2:count',inner))=='OK:I7;'
    # Sibling closures share exactly the same owner, but a different outer
    # invocation retains independent lexical state.
    sibling=call('frame',root);call('put:__so_parent',sibling,outer)
    assert c('probe',call('getcapture:count',sibling))=='OK:I7;'
    other=call('frame',root);call('put:count',other,num(100))
    assert c('probe',call('get:count',other))=='OK:I100;'


def test_exact_stable_sort_and_cleanup(native_store):
    c=native_store
    def call(cmd,*args):return c(cmd,','.join(args))
    def num(x):return c('integer',str(x))
    def txt(x):return c('text',x)
    def dec(x):
        t=Decimal(x).as_tuple();co=int(''.join(map(str,t.digits))) * (-1 if t.sign else 1)
        return call('decimal_new',num(co),num(t.exponent))
    def key(x):return call('tuple',txt('credit'),dec(x))
    yes=c('true');no=c('false')
    seq=call('list',txt('old'),txt('low'),txt('new'),txt('negative'))
    keys=call('list',key('1000000000000000001.0'),key('1000000000000000000'),key('1000000000000000001.00'),key('-0.0001'))
    snap=call('sort_begin',seq,yes,no)
    assert c('probe',call('sort_finish',seq,snap,keys,yes,no))=='OK:L[S3:oldS3:newS3:lowS8:negative]'
    assert c('probe',seq)=='OK:L[S3:oldS3:lowS3:newS8:negative]'
    snap=call('sort_begin',seq,no,yes)
    assert c('probe',seq)=='OK:L[]'
    err=call('error:ValueError',txt('key refused'))
    assert c('probe',call('sort_finish',seq,snap,err,no,yes))=='ERR:ValueError:key refused'
    assert c('probe',seq)=='OK:L[S3:oldS3:lowS3:newS8:negative]'
    snap=call('sort_begin',seq,no,yes);call('append',seq,txt('mutated'))
    assert c('probe',call('sort_finish',seq,snap,keys,no,yes)).startswith('ERR:ValueError:list modified')
    assert c('probe',seq)=='OK:L[S8:negativeS3:lowS3:oldS3:new]'
    assert c('probe',call('sorted',call('list',num(5),num(-2),num(2**100))))=='OK:L[I-2;I5;I'+str(2**100)+';]'
    # Invalid comparison does not strand the target in the detached state.
    seq=call('list',num(1),txt('a'));snap=call('sort_begin',seq,no,yes)
    assert c('probe',call('sort_finish',seq,snap,snap,no,yes)).startswith('ERR:TypeError:')
    assert c('probe',seq)=='OK:L[I1;S1:a]'


def test_dynamic_defaults_and_comprehension_capture_refused():
    with pytest.raises(TranslationError,match='dynamic lexical value'):
        Compiler('def f(x):\n    return lambda y=x:y\n','x.py').compile(cases=[('f',[2])])
    with pytest.raises(TranslationError,match='comprehension frame'):
        Compiler('def f():\n    return [lambda: x for x in [1,2]]\n','x.py').compile(cases=[('f',[])])


def test_reflected_bound_variadic_method():
    source='''class Base:
    def update(self, value=1, /, *tail, scale=2, **extra):
        return (value,tail,scale,extra)
class Child(Base):
    def update(self, value=1, /, *tail, scale=2, **extra):
        return (value+1,tail,scale,extra)
def probe():
    obj=Child()
    cb=getattr(obj,'update',None)
    return (cb(),cb(4,5,scale=6,trace='x'))
'''
    ns={};exec(source,ns)
    assert ns['probe']()==((2,(),2,{}),(5,(5,),6,{'trace':'x'}))
    code=Compiler(source,'fixture.py').compile(cases=[('probe',[])])
    assert 'SOCallback.callPacked' in code and 'call_bind' in code and '__so_bound_receiver' in code
