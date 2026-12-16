"""CPython oracle, emitted source, and actual shared native object store."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler, TranslationError
from test_python3_to_bend2_service_objects import native_store


@pytest.fixture(scope="module")
def context_store(tmp_path_factory):
    return native_store.__wrapped__(tmp_path_factory.mktemp("sid02m2-native"))

SOURCE = '''from contextvars import ContextVar, Context, copy_context
x = ContextVar('same', default=None)
y = ContextVar('same')
class Source:
    def get(self, key=7): return key
    def set(self, value): return value+1
    def reset(self, value): return value-1

def change(value):
    x.set(value)
    return x.get()

def fail(value):
    x.set(value)
    raise ValueError('expected')

def main():
    a = x.set(1)
    b = x.set(2)
    x.reset(b)
    copied = copy_context()
    first = copied.run(change, 3)
    second = Context().run(change, 4)
    try:
        copied.run(fail, 5)
    except ValueError:
        pass
    original = x.get()
    x.reset(a)
    try:
        y.get()
    except LookupError:
        missing = y.get(10)
    d = {'a': 9}
    s = Source()
    return (first, second, original, x.get(), missing, d.get('a'), s.get(), s.set(4), s.reset(3))
'''


def test_context_oracle_and_emission():
    ns={};exec(SOURCE,ns);assert ns['main']()==(3,4,1,None,10,9,7,5,2)
    code=Compiler(SOURCE,'entry.py').compile(entry=True)
    for marker in ('ctxvar_new','ctxvar_is','ctxvar_get','ctxvar_set','ctxvar_reset','context_copy','context_new','context_enter','context_exit','erris:LookupError','isclass:entry.Source','"get"'):
        assert marker in code, marker


def test_context_aliases_and_local_import():
    src='''import contextvars as cv
from contextvars import ContextVar as Var
x=Var('x')
def f():
    from contextvars import ContextVar as Local
    v=Local('v',default=2)
    return (v.get(),x.get(3),cv.copy_context())
'''
    code=Compiler(src,'entry.py').compile(cases=[])
    for marker in ('ctxvar_new','ctxvar_get','context_copy'):assert marker in code


@pytest.mark.parametrize('source',[
    'from contextvars import Token\ndef f(): return 1\n',
    "from contextvars import ContextVar\ndef f(): return ContextVar('x',1)\n",
    'from contextvars import Context\ndef f(*args): return 1\ndef g(): return Context().run(f,1)\n',
])
def test_unreviewed_forms_rejected(source):
    with pytest.raises(TranslationError):Compiler(source,'entry.py').compile(cases=[])


def ops(c):
    def op(name,*args):return c(name,','.join(args))
    def error(kind,result):assert c('probe',result).startswith('ERR:'+kind+':')
    return op,error


def test_native_context_values_and_tokens(context_store):
    c=context_store;op,error=ops(c)
    frame=op('frame');child=op('frame',frame);name=c('text','same');nil=op('none')
    v=op('ctxvar_new',name,nil);w=op('ctxvar_new',name);one=c('integer','1');two=c('integer','2')
    assert v!=w and op('ctxvar_get',frame,v)==nil
    error('LookupError',op('ctxvar_get',frame,w));assert op('ctxvar_get',frame,w,one)==one
    t=op('ctxvar_set',frame,v,one);u=op('ctxvar_set',child,v,two)
    assert op('ctxvar_get',frame,v)==two
    error('ValueError',op('ctxvar_reset',frame,w,u))
    error('TypeError',op('ctxvar_reset',frame,v,two))
    op('ctxvar_reset',frame,v,u);assert op('ctxvar_get',child,v)==one
    error('RuntimeError',op('ctxvar_reset',frame,v,u))
    op('ctxvar_reset',child,v,t);assert op('ctxvar_get',frame,v)==nil
    token=op('ctxvar_set',frame,w,nil);assert op('ctxvar_get',frame,w)==nil
    op('ctxvar_reset',frame,w,token);error('LookupError',op('ctxvar_get',frame,w))


def test_native_context_copy_activation_and_gc(context_store):
    c=context_store;op,error=ops(c)
    root=op('frame');name=c('text','v');v=op('ctxvar_new',name)
    one=op('list');two=op('list');three=op('list')
    old=op('ctxvar_set',root,v,one);t=op('ctxvar_set',root,v,two)
    snap=op('context_copy',root);empty=op('context_new')
    for key,ref in [('v',v),('t',t),('old',old),('snap',snap),('empty',empty),('three',three)]:op('put:'+key,root,ref)
    assert op('flag',op('collect_quiescent',root))=='1'
    assert op('ctxvar_get',root,v)==two
    a=op('context_enter',root,snap);op('put:a',root,a)
    error('RuntimeError',op('context_enter',root,snap));error('ValueError',op('ctxvar_reset',root,v,t))
    op('ctxvar_set',root,v,three)
    b=op('context_enter',root,empty);op('put:b',root,b)
    error('LookupError',op('ctxvar_get',root,v));error('RuntimeError',op('context_exit',root,a))
    assert op('flag',op('collect_quiescent',root))=='1'
    op('context_exit',root,b);assert op('ctxvar_get',root,v)==three
    op('context_exit',root,a);assert op('ctxvar_get',root,v)==two
    op('ctxvar_reset',root,v,t);assert op('ctxvar_get',root,v)==one
    op('ctxvar_reset',root,v,old);error('LookupError',op('ctxvar_get',root,v))
    a=op('context_enter',root,snap);assert op('ctxvar_get',root,v)==three;op('context_exit',root,a)


def test_native_logical_task_isolation(context_store):
    c=context_store;op,error=ops(c)
    root=op('frame');name=c('text','v');default=c('integer','0');v=op('ctxvar_new',name,default)
    one=c('integer','1');two=c('integer','2');op('ctxvar_set',root,v,one)
    a=op('thread:worker',root);b=op('thread:worker',root)
    op('thread_begin',a);op('thread_begin',b)
    fa=op('frame',op('thread_arg',a,default));fb=op('frame',op('thread_arg',b,default))
    try:
        assert op('ctxvar_get',fa,v)==default and op('ctxvar_get',fb,v)==default
        t=op('ctxvar_set',fa,v,two)
        assert op('ctxvar_get',fa,v)==two and op('ctxvar_get',fb,v)==default and op('ctxvar_get',root,v)==one
        error('ValueError',op('ctxvar_reset',fb,v,t))
        copy=op('context_copy',fa);entry=op('context_enter',fb,copy)
        assert op('ctxvar_get',fb,v)==two;op('context_exit',fb,entry)
        assert op('ctxvar_get',fb,v)==default
        op('ctxvar_reset',fa,v,t);assert op('ctxvar_get',fa,v)==default
    finally:
        for thread in (a,b):op('thread_done',thread,op('none'))
