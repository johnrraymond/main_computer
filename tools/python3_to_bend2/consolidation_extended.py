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
