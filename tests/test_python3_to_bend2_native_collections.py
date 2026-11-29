"""Native C FIFO/deque tests and ordinary compiler lowering, not Bend proof."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import ctypes as C
from pathlib import Path
import queue
import random
import shutil
import subprocess
import time

import pytest
from tools.python3_to_bend2 import translate, translate_project, TranslationError
from tools.python3_to_bend2.native_scalar import assets

ROOT=Path(__file__).resolve().parents[1]/'tools'/'python3_to_bend2'
SOURCE='''from collections import deque as D
import queue as Q
def main()->str:
    q=Q.Queue(maxsize=1)
    alias=q
    d=D(maxlen=2)
    alias.put_nowait("first")
    try:
        q.put_nowait("overflow")
    except Q.Full:
        d.append("full")
    else:
        d.append("bad")
    try:
        data=q.get_nowait()
    except Q.Empty:
        return "bad"
    else:
        q.task_done()
        d.append(data)
    try:
        data=q.get_nowait()
    except Q.Empty:
        return d.popleft()+d.pop()
    else:
        return "bad"
'''

@pytest.fixture(scope='module')
def core(tmp_path_factory):
    if not shutil.which('cc'):pytest.skip('POSIX C compiler required')
    p=tmp_path_factory.mktemp('queue-native');src=p/'queue.c';lib=p/'queue.so'
    src.write_text('''#include "bakeoff_primitives.h"
#include "native_scalar_runtime.h"
void *make(size_t n,int d){return pq_new(n,d);}
void destroy(void *q){pq_destroy(q);}
int put(void*q,const char*p,size_t n,int l){return pq_put(q,p,n,l);}
int get(void*q,int r,int64_t ms,char**p,size_t*n){return pq_get(q,r,ms,p,n);}
int done(void*q){return pq_task_done(q);}
int join(void*q){return pq_join(q);}
size_t count(void*q){return pq_count(q);}
int scalar(unsigned op,const char*a,size_t n,const char*b,size_t m,char**o,size_t*l){return py3_scalar(op,a,n,b,m,o,l);}
void release(void *p){free(p);}
''')
    r=subprocess.run(['cc','-std=gnu11','-O2','-Wall','-Wextra','-Werror','-shared','-fPIC','-pthread','-I',str(ROOT),str(src),'-ldl','-o',str(lib)],capture_output=True,text=True)
    assert r.returncode==0,r.stderr
    l=C.CDLL(str(lib));p=C.c_void_p;n=C.c_size_t
    for name,args,result in [('make',[n,C.c_int],p),('destroy',[p],None),('put',[p,C.c_char_p,n,C.c_int],C.c_int),('get',[p,C.c_int,C.c_int64,C.POINTER(p),C.POINTER(n)],C.c_int),('done',[p],C.c_int),('join',[p],C.c_int),('count',[p],n),('scalar',[C.c_uint,C.c_char_p,n,C.c_char_p,n,C.POINTER(p),C.POINTER(n)],C.c_int),('release',[p],None)]:
        f=getattr(l,name);f.argtypes=args;f.restype=result
    return l


def get(core,q,right=0,timeout=0):
    p=C.c_void_p();n=C.c_size_t();status=core.get(q,right,timeout,C.byref(p),C.byref(n))
    if status:
        assert not p.value and not n.value
        return status,None
    try:return status,C.string_at(p,n.value)
    finally:core.release(p)


def scalar(core,op,a=b'',b=b''):
    p=C.c_void_p();n=C.c_size_t();ok=core.scalar(op,a,len(a),b,len(b),C.byref(p),C.byref(n))
    if not ok:
        assert not p.value and not n.value
        return None
    try:return C.string_at(p,n.value)
    finally:core.release(p)


@pytest.mark.parametrize('capacity',[0,1,2,17,64])
def test_native_deque_matches_python(core,capacity):
    q=core.make(capacity,1);assert q
    oracle=deque(maxlen=capacity);rng=random.Random(1937)
    try:
        for i in range(1500):
            op=rng.randrange(4);v=rng.randbytes(rng.randrange(30))
            if op<2:
                assert core.put(q,v,len(v),op)==0
                (oracle.appendleft if op else oracle.append)(v)
            else:
                if oracle:assert get(core,q,op==3)==(0,(oracle.pop if op==3 else oracle.popleft)())
                else:assert get(core,q,op==3)==(1,None)
            assert core.count(q)==len(oracle)
    finally:core.destroy(q)


@pytest.mark.parametrize('capacity',[1,2,32])
def test_native_fifo_matches_python(core,capacity):
    q=core.make(capacity,0);assert q
    oracle=queue.Queue(capacity);rng=random.Random(1742)
    try:
        for i in range(1600):
            if rng.randrange(2):
                v=rng.randbytes(rng.randrange(64));status=core.put(q,v,len(v),0)
                try:oracle.put_nowait(v)
                except queue.Full:assert status==2
                else:assert status==0
            else:
                try:v=oracle.get_nowait()
                except queue.Empty:assert get(core,q)==(1,None)
                else:
                    assert get(core,q)==(0,v);assert core.done(q)==0;oracle.task_done()
            assert core.count(q)==oracle.qsize()
        while not oracle.empty():
            assert get(core,q)==(0,oracle.get_nowait());oracle.task_done();assert core.done(q)==0
        assert core.join(q)==0;assert core.done(q)==4
    finally:core.destroy(q)


def test_native_timed_get_and_join(core):
    q=core.make(2,0);assert q
    try:
        before=time.monotonic();assert get(core,q,timeout=30)==(1,None);assert time.monotonic()-before>=.02
        with ThreadPoolExecutor(2) as pool:
            received=pool.submit(get,core,q,0,1000)
            assert core.put(q,b'\0\xff',2,0)==0
            assert received.result(timeout=2)==(0,b'\0\xff')
            joined=pool.submit(core.join,q)
            assert not joined.done()
            assert core.done(q)==0
            assert joined.result(timeout=2)==0
    finally:core.destroy(q)


def test_native_contended_producers_and_consumers(core):
    q=core.make(11,0);assert q
    def producer(pid):
        for i in range(250):
            value=f'{pid}:{i}'.encode()
            while True:
                status=core.put(q,value,len(value),0)
                if status==0:break
                assert status==2;time.sleep(.0001)
    def consumer():
        out=[]
        for _ in range(500):
            status,value=get(core,q,timeout=3000);assert status==0
            out.append(value);assert core.done(q)==0
        return out
    try:
        with ThreadPoolExecutor(6) as pool:
            consumers=[pool.submit(consumer) for _ in range(2)]
            producers=[pool.submit(producer,p) for p in range(4)]
            for p in producers:p.result(timeout=10)
            received=sum((c.result(timeout=10) for c in consumers),[])
        assert len(received)==1000 and set(received)=={f'{p}:{i}'.encode() for p in range(4) for i in range(250)}
        assert core.count(q)==0 and core.join(q)==0
    finally:core.destroy(q)


def test_bridge_explicit_queue_outcomes_and_identity(core):
    a=scalar(core,11,b'1');b=scalar(core,11,b'1');assert a!=b
    assert scalar(core,21,a,b'')==b'1'
    assert scalar(core,21,a,b'overflow')==b'0'
    assert scalar(core,22,b)==b'0'
    assert scalar(core,22,a)==b'1'
    assert scalar(core,22,a)==b'0'
    assert scalar(core,20,a)==b'' and scalar(core,20,a) is None
    assert scalar(core,15,b) is None
    d=scalar(core,12,b'2');assert scalar(core,13,d,b'a')==b''
    assert scalar(core,14,d,b'b')==b'' and scalar(core,14,d,b'c')==b''
    assert scalar(core,16,d)==b'b' and scalar(core,15,d)==b'c'
    assert scalar(core,17,d)==b'0'


def test_compiler_routes_collection_calls_and_caught_errors():
    namespace={};exec(SOURCE,namespace);assert namespace['main']()=='fullfirst'
    code=translate(SOURCE,show_return=True)
    assert 'PyHost.collection_try_put(' in code and 'PyNative.scalar(21,' in code
    assert 'PyNative.collection_outcome_ok(' in code and 'PyNative.collection_outcome_payload(' in code
    assert 'PyHost.collection_mutate(' in code and 'PyHost.scalar_text(' in code
    assert 'def py3_main(+heap: PyHeap) -> IO(PyHeap & PyValue)' in code
    c=assets(code)['native_scalar_effects.c'].decode()
    assert 'pthread_cond_timedwait' in c and 'pq_task_done' in c
    assert '#include "native_queue.h"' not in c and '#include "native_queue_bridge.h"' not in c


def test_project_direct_import(tmp_path):
    p=tmp_path/'main.py';p.write_text(SOURCE)
    assert 'PyHost.collection_try_put(' in translate_project(p,tmp_path,show_return=True)


@pytest.mark.parametrize('body',[
    'q=queue.Queue(0)\n    return "x"',
    'q=queue.Queue(1)\n    return q',
    'q=queue.Queue(1)\n    q.put_nowait(q)\n    return "x"',
    'q=queue.Queue(1)\n    q=queue.Queue(2)\n    return "x"',
    'q=queue.Queue(1)\n    q.put_nowait(7)\n    return "x"',
    'q=queue.Queue(1)\n    return q.get()',
    'q=queue.Queue(1)\n    return q.get(timeout=0.0001)',
    'q=queue.Queue(1)\n    try:\n        q.put_nowait("x")\n    except queue.Empty:\n        pass\n    return "x"',
    'q=queue.Queue(1)\n    try:\n        q.put_nowait("x")\n    except queue.Full:\n        pass\n    finally:\n        pass\n    return "x"',
    'q=queue.Queue(1)\n    __pyhost_queue_result_1="x"\n    return "x"',
])
def test_compiler_refuses_unimplemented_semantics(body):
    with pytest.raises(TranslationError):translate('import queue\ndef main()->str:\n    '+body+'\n')


def test_timed_adapter(core):
    q=scalar(core,11,b'1')
    before=time.monotonic();assert scalar(core,24,q,b'30')==b'0';assert time.monotonic()-before>=.02
    assert scalar(core,13,q,b'x')==b'' and scalar(core,24,q,b'100')==b'1x'
    assert scalar(core,20,q)==b''
    assert scalar(core,13,q,b'y')==b'' and scalar(core,23,q,b'100')==b'y'
    assert scalar(core,20,q)==b''
    assert scalar(core,23,q,b'0') is None


def test_compiler_timed_queue_read():
    code=translate('''import queue
def main()->str:
    q=queue.Queue(1)
    try:
        data=q.get(timeout=0.1)
    except queue.Empty:
        return "empty"
    else:
        return data
''',show_return=True)
    assert 'PyHost.scalar_text(' in code and ', 24,' in code


def test_native_resource_refusal_does_not_mutate(core):
    q=core.make(2,0);assert q
    large=b'x'*(8*1024*1024)
    try:
        assert core.put(q,large,len(large),0)==0
        assert core.put(q,b'x',1,0)==3
        assert core.count(q)==1 and get(core,q)==(0,large)
        assert core.done(q)==0 and core.join(q)==0
    finally:core.destroy(q)
