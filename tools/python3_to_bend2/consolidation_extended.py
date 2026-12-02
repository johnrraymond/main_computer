"""Additional native boundary differential cases. No service emulation."""
RUNTIME_SOURCE='''import queue
from contextlib import nullcontext

def wide(a,b):
    return (a+b,a-b,a*b,a//b,a%b,-a,min(a,b),max(a,b),a<b,a>=b,str(a),isinstance(a,int))

def divide_zero(a,b):
    try:
        return a//b
    except ZeroDivisionError:
        return 'zero'

def collection_probe(n):
    a=[i*i for i in range(n)]
    s={i%3 for i in range(n)}
    d={str(i):v for i,v in enumerate(a, start=2)}
    return (a[::-1],a[1:-1:2],len(s),d,'AbCd'[1::-1].lower())

def mutate_enumerate():
    a=[1,2];out=[]
    for i,v in enumerate(a):
        out.append((i,v))
        if i==0:a.append(3)
    return out

def queue_probe():
    q=queue.Queue(maxsize=1);q.put('first',timeout=0.01)
    full=False
    try:q.put('second',timeout=0.01)
    except queue.Full:full=True
    out=q.get(timeout=0.01);q.task_done();q.join()
    empty=False
    try:q.get(timeout=0.01)
    except queue.Empty:empty=True
    return (full,out,empty)

def normalized(x):
    with nullcontext(x) as y:
        match y:
            case 1: return 'value {}'.format(1)
            case _: return 'other'
'''
RUNTIME_CASES=[('wide',[10**40+17,3]),('wide',[-10**40-17,3]),('wide',[10**40+17,-3]),('wide',[-10**40-17,-3]),('wide',[2**63-1,2]),('wide',[-2**63,-1]),('wide',[True,2]),('divide_zero',[10**40,0]),('collection_probe',[0]),('collection_probe',[7]),('mutate_enumerate',[]),('queue_probe',[]),('normalized',[1]),('normalized',[2])]

# The fixture calls functions compiled from an exact copy of the actual
# credit_units.py module. Namespace staging is for isolated test execution;
# the full Stable Hub package initializer is not bypassed in the real linker.
CREDIT_SOURCE='''from credit_library import credit_decimal_text_to_wei, credit_wei_to_decimal_text, credit_count_to_wei, positive_credit_wei, require_credit_wei

def credit(value,minimum,maximum,round_up):
    a=credit_decimal_text_to_wei(value,minimum_wei=minimum,maximum_wei=maximum,round_up=round_up)
    return (a,a+1,credit_wei_to_decimal_text(a))

def count(value):
    a=credit_count_to_wei(value)
    return (a,credit_wei_to_decimal_text(a))

def positive(value,default):
    return positive_credit_wei(value,default=default)

def required(value):
    try:return require_credit_wei(value)
    except ValueError:return 'invalid'
'''
CREDIT_CASES=[('credit',['1.234',None,None,True]),('credit',['0.0000000000000000001',None,None,True]),('credit',['0.0000000000000000001',None,None,False]),('credit',['invalid',None,None,True]),('credit',['2',10**19,None,True]),('credit',['2',None,10**17,True]),('count',[10**26]),('count',['-4']),('positive',['100000000000000000000000000000000000001',0]),('positive',['bad',10**20]),('required',[0]),('required',['bad']),('required',[10**25])]

# Closed daemon task, real queue identity, and event publication. The native
# gate must exercise the Bend scheduler, not merely the C synchronization ABI.
TASK_SOURCE='''import queue
import threading

def worker(q,event,value):
    q.put_nowait(value)
    event.set()

def task_probe(value):
    q=queue.Queue(maxsize=1)
    event=threading.Event()
    t=threading.Thread(target=worker,args=(q,event,value),daemon=True)
    initial=t.is_alive()
    t.start()
    t.join()
    received=q.get_nowait()
    q.task_done()
    return (initial,t.is_alive(),event.is_set(),received is value,received)

async def immediate(x):
    return x+1

async def await_immediate(x):
    return await immediate(x)

def async_probe(x):
    return x+1
'''
TASK_CASES=[('task_probe',[{'a':[1,2]}]),('task_probe',['text']),('task_probe',[42])]

# Newly admitted source is exercised by the same independent CPython/Bend
# comparison as the original runtime cases, not by source emission alone.
LANGUAGE_SOURCE='''class Box:
    def __init__(self,value):self.value=value

def variadic(*values):
    return (len(values),values)

def star(values):
    a,*middle,z=values
    return (a,middle,z)

def star_alias():
    a=[1,2,3,4]
    a[1],*middle,z=a
    return (a,middle,z)

def attributes(value):
    obj=Box(0)
    setattr(obj,'value',value)
    return getattr(obj,'value')

def sum_values(values):
    return sum(x*x for x in values if x>0)

def sum_scoped(x):
    result=sum(x*x for x in range(4))
    return (result,x)

def scalar_identity(value):
    a=value
    return a is value

'''
LANGUAGE_CASES=[('variadic',[]),('variadic',[1,'x',False]),('star',[[1,2,3,4]]),('star',[[1,2]]),('star',[[1]]),('star_alias',[]),('attributes',[{'nested':7}]),('sum_values',[[1,-2,3]]),('sum_values',[[]]),('sum_scoped',[17]),('scalar_identity',['text']),('scalar_identity',[42])]

# Native differential coverage for the new shared lowering and file lifetime
# contract. Separate fixtures keep class/closure and dataclass scopes honest.
SHARED_CLASS_SOURCE='''class Root:
    def value(self):return 1
class Left(Root):
    def value(self):return 10+super().value()
class Right(Root):
    def value(self):return 100+super().value()
class Diamond(Left,Right):
    def value(self):return 1000+super().value()
class Holder:
    def __init__(self,n):self.n=n
    @property
    def doubled(self):return self.n*2

def hierarchy():
    return (Root().value(),Left().value(),Right().value(),Diamond().value())

def descriptor(n):
    h=Holder(n)
    alias=h
    before=h.doubled
    alias.n=n+1
    return (before,getattr(h,'doubled'))

def lexical(x:int):
    def inner(y:int)->int:return x+y
    f=lambda z:z*2
    x=x+1
    return (inner(3),f(x))

def group():
    result=0
    try:raise ExceptionGroup('group',[ValueError('leaf')])
    except* ValueError:result=3
    return result
'''
SHARED_CLASS_CASES=[('hierarchy',[]),('descriptor',[4]),('descriptor',[-7]),('lexical',[3]),('lexical',[-5]),('group',[])]

DATACLASS_SOURCE='''from dataclasses import dataclass
@dataclass
class Record:
    value:int
    other:int=9

def fields(n):return (Record(n).value,Record(n).other,Record(n,other=3).other)
'''
DATACLASS_CASES=[('fields',[0]),('fields',[19])]

MATH_REGEX_SOURCE='''import math
import re
import os

def factorial(n):return math.factorial(n)
def invalid_factorial():
    try:return math.factorial(-1)
    except ValueError:return 'negative'
def literal_import(n):
    mod=__import__('math')
    return mod.factorial(n)
def matches(value):return re.findall('a+',value)
def environment():return len(os.environ)>0
'''
MATH_REGEX_CASES=[('factorial',[0]),('factorial',[1]),('factorial',[20]),('invalid_factorial',[]),('literal_import',[6]),('matches',['aa b a aaa']),('matches',['']),('matches',['bbb']),('environment',[])]

FILE_SOURCE='''import os
import tempfile
from pathlib import Path

def text_context():
    path=Path('text-fixture.txt')
    with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.text-',delete=False) as stream:
        temporary=Path(stream.name)
        stream.write(b'ab\\r\\ncd\\r')
    try:
        os.replace(temporary,path)
    finally:temporary.unlink(missing_ok=True)
    try:
        with open(path) as f:
            value=f.read()
        return (value=='ab\\ncd\\n',f.closed)
    finally:path.unlink(missing_ok=True)

def atomic_replace(payload):
    path=Path('atomic-fixture.bin')
    with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.atomic-',delete=False) as stream:
        temporary=Path(stream.name)
        count=stream.write(payload.encode('ascii'))
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.replace(temporary,path)
        return (stream.closed,count,path.read_bytes(),temporary.is_file())
    finally:
        temporary.unlink(missing_ok=True)
        path.unlink(missing_ok=True)

def return_cleanup():
    path=Path('return-fixture.txt')
    path.write_text('abc',encoding='utf-8')
    try:
        with open(path) as stream:return len(stream.read())
    finally:path.unlink(missing_ok=True)

def error_cleanup():
    path=Path('exception-fixture.txt')
    path.write_text('abc',encoding='utf-8')
    try:
        try:
            with open(path) as stream:raise ValueError('stop')
        except ValueError:return stream.closed
    finally:path.unlink(missing_ok=True)
'''
FILE_CASES=[('text_context',[]),('atomic_replace',['hello']),('atomic_replace',['']),('return_cleanup',[]),('error_cleanup',[])]

NUMERIC_SOURCE='''def binary(a,b):
    return (a+b,a-b,a*b,-a,bool(a),isinstance(a,float),a==b)

def complex_values(a,b):
    z=a+3j
    w=b-2j
    return (z+w,z-w,z*w,z*b,-z,bool(z),isinstance(z,complex))

def mixed(n):
    return (n+0.5,n*0.5,2.0==n,9007199254740992.0==n)
'''
NUMERIC_CASES=[('binary',[1.25,2.0]),('binary',[0.1,0.2]),('binary',[-0.0,0.0]),('binary',[1e-250,1e-50]),('binary',[3.5,-8.0]),('complex_values',[2.0,4.0]),('complex_values',[-0.0,-2.0]),('mixed',[2]),('mixed',[9007199254740993]),('mixed',[10**40])]

SUSPENSION_SOURCE='''def gen(n:int):
    for x in range(n):yield x

def descending(start:int,stop:int):
    for x in range(start,stop,-2):yield x

def delegated():
    yield from [2,4,6]

def repeated(n):
    g=gen(n)
    h=g
    first=next(g)
    second=next(h)
    return (first,second,next(g))

def exhausted(n):
    g=gen(n)
    out=[]
    for value in g:out.append(value)
    try:next(g)
    except StopIteration:out.append(-1)
    try:next(g)
    except StopIteration:out.append(-2)
    return out

def reverse(start,stop):
    g=descending(start,stop)
    out=[]
    for v in g:out.append(v)
    return out

def delegate():
    return next(delegated())

def cells(step):
    x=3
    def update(delta):
        nonlocal x
        x+=delta
        return x
    a=update(step)
    b=update(step)
    return (a,b,x)
'''
SUSPENSION_CASES=[('repeated',[3]),('repeated',[5]),('exhausted',[0]),('exhausted',[3]),('reverse',[8,1]),('reverse',[1,8]),('delegate',[]),('cells',[2]),('cells',[-5])]

ADDITIONAL_FIXTURES={
    'binary64_complex':(NUMERIC_SOURCE,NUMERIC_CASES),
    'shared_cells_and_cursors':(SUSPENSION_SOURCE,SUSPENSION_CASES),
    'shared_classes_and_lexical':(SHARED_CLASS_SOURCE,SHARED_CLASS_CASES),
    'dataclass_fields':(DATACLASS_SOURCE,DATACLASS_CASES),
    'math_regex_environment':(MATH_REGEX_SOURCE,MATH_REGEX_CASES),
    'file_lifetime':(FILE_SOURCE,FILE_CASES),
}
