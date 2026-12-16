"""SID02M3: tracing weak edges, native mappings and callback-free dereference.

Native expiration is at a successful GC safe point, not CPython refcount timing.
The Bend execution gate is separate from native C and emission qualification.
"""
import gc
import pytest
from tools.python3_to_bend2.service_objects import Compiler, TranslationError
from test_python3_to_bend2_service_objects import native_store


@pytest.fixture(scope='module')
def weak_store(tmp_path_factory):
    return native_store.__wrapped__(tmp_path_factory.mktemp('sid02m3-native'))


SOURCE = '''import weakref
import threading
from weakref import ref as reference
from weakref import WeakValueDictionary as WeakValues
cache=WeakValues()
guard=threading.Lock()

def get_lock(key):
    with guard:
        lock=cache.get(key)
        if lock is None:
            lock=threading.Lock()
            cache[key]=lock
        return lock

def invoke(f):
    return f()

def main():
    def callback(): return 42
    x=get_lock('a')
    r=reference(x)
    y=get_lock('a')
    present='a' in cache
    default=cache.get('missing',42)
    same=invoke(r) is x and x is y and cache['a'] is x
    popped=cache.pop('a')
    cache['a']=x
    del cache['a']
    return (same,present,default,popped is x,len(cache),bool(cache),invoke(callback))
'''


def test_oracle_and_emission():
    ns={};exec(SOURCE,ns);assert ns['main']()==(True,True,42,True,0,False,42)
    code=Compiler(SOURCE,'entry.py').compile(entry=True)
    for marker in ('weakvalue_new','weakref_new','weakref_is','weakref_deref','itemset','itemdel','dict_pop','SOCallback.call0'):
        assert marker in code,marker


def test_local_import_and_inline_dereference():
    source='''import threading
class Item:
    def __init__(self): self.x=1

def f():
    import weakref as w
    item=Item()
    refs=w.WeakValueDictionary()
    refs['item']=item
    return (w.ref(item)() is item,refs.get('item') is item)
'''
    ns={};exec(source,ns);assert ns['f']()==(True,True)
    code=Compiler(source,'entry.py').compile(cases=[])
    assert 'weakref_deref' in code and 'weakvalue_new' in code


def test_cpython_expiration_oracle():
    import weakref
    class Item: pass
    a=Item();a.self=a
    m=weakref.WeakValueDictionary();m['x']=a;r=weakref.ref(a)
    owner={'keep':a};del a;gc.collect();assert r() is owner['keep'] and len(m)==1
    owner.clear();gc.collect();assert r() is None and len(m)==0


@pytest.mark.parametrize('source',[
    'from weakref import proxy\ndef f(x):return proxy(x)\n',
    'from weakref import ref\ndef f(x,cb):return ref(x,cb)\n',
    'from weakref import WeakValueDictionary\ndef f(x):return WeakValueDictionary(x)\n',
])
def test_unreviewed_forms_rejected(source):
    with pytest.raises(TranslationError):Compiler(source,'entry.py').compile(cases=[])


def ops(c):
    def op(name,*args):return c(name,','.join(args))
    def err(kind,result):assert c('probe',result).startswith('ERR:'+kind+':')
    def flag(name,*args):return c('flag',op(name,*args))
    def value(name,*args):return c('probe',op(name,*args))
    return op,err,flag,value


def test_native_weak_values_and_references(weak_store):
    c=weak_store;op,err,flag,value=ops(c)
    root=op('frame');m=op('weakvalue_new');strong=op('dict');key=c('text','k');lock=op('lock');ref=op('weakref_new',lock)
    for name,obj in [('weak',m),('strong',strong),('ref',ref),('key',key)]:op('put:'+name,root,obj)
    op('itemset',m,key,lock);op('itemset',strong,key,lock)
    assert op('get',m,key)==lock and op('weakref_deref',ref)==lock
    assert value('len',m)=='OK:I1;' and flag('in',key,m)=='1'
    assert flag('collect_quiescent',root)=='1'
    assert op('index',m,key)==lock and op('weakref_deref',ref)==lock
    op('itemdel',strong,key)
    assert flag('collect_quiescent',root)=='1'
    assert value('len',m)=='OK:I0;' and flag('in',key,m)=='0' and flag('truth',m)=='0'
    assert flag('isnone',op('get',m,key))=='1' and flag('isnone',op('weakref_deref',ref))=='1'
    err('KeyError',op('index',m,key));err('KeyError',op('itemdel',m,key))
    # Neither old identity nor a subsequently allocated lock can revive ref.
    replacement=op('lock');assert replacement!=lock
    op('itemset',m,key,replacement);assert op('index',m,key)==replacement
    assert flag('isnone',op('weakref_deref',ref))=='1'
    # Bad insertion must not destroy the previous association.
    err('TypeError',op('itemset',m,key,c('integer','1')));assert op('index',m,key)==replacement
    err('TypeError',op('weakref_new',op('list')))
    err('TypeError',op('weakref_new',op('object:builtins.object')))
    err('TypeError',op('iter',m))
    assert op('dict_pop',m,key)==replacement and value('len',m)=='OK:I0;'
    assert op('dict_setdefault',m,key,replacement)==replacement
    assert op('dict_setdefault',m,key,op('none'))==replacement
    op('itemdel',m,key);assert value('len',m)=='OK:I0;'


def test_native_cycles_replacement_and_gc_roots(weak_store):
    c=weak_store;op,err,flag,value=ops(c)
    root=op('frame');m=op('weakvalue_new');key=c('text','x');a=op('object:fixture.Item');b=op('object:fixture.Item')
    op('attrset:link',a,a);op('attrset:link',b,b)
    old=op('weakref_new',a);new=op('weakref_new',b)
    op('itemset',m,key,a);op('itemset',m,key,b)
    for name,obj in [('map',m),('old',old),('new',new),('keeper',b),('key',key)]:op('put:'+name,root,obj)
    assert flag('collect_quiescent',root)=='1'
    assert flag('isnone',op('weakref_deref',old))=='1'
    assert op('weakref_deref',new)==b and op('index',m,key)==b and value('len',m)=='OK:I1;'
    op('del:keeper',root);assert flag('collect_quiescent',root)=='1'
    assert flag('isnone',op('weakref_deref',new))=='1' and value('len',m)=='OK:I0;'
    # Repeated collections do not traverse stale weak handles.
    assert flag('collect_quiescent',root)=='1'


def test_wallet_lock_cache_source_slice(tmp_path):
    # Source slice from SLH organization_wallet.py; no app dependencies.
    source='''import os
import threading
import weakref
_DB_ADMISSION_GUARD = threading.Lock()
_DB_ADMISSIONS = weakref.WeakValueDictionary()

def _db_admission(path):
    key = os.path.normcase(str(path.resolve()))
    with _DB_ADMISSION_GUARD:
        lock = _DB_ADMISSIONS.get(key)
        if lock is None:
            lock = threading.Lock()
            _DB_ADMISSIONS[key] = lock
        return lock
'''
    ns={};exec(source,ns);path=tmp_path/'db.sqlite3'
    held=ns['_db_admission'](path)
    assert ns['_db_admission'](path) is held
    del held;gc.collect();assert not ns['_DB_ADMISSIONS']
    code=Compiler(source,'organization_wallet_fixture.py').compile(cases=[])
    assert all(marker in code for marker in ('weakvalue_new','itemset','path_resolve'))


def test_native_active_rendezvous_preserves_pinned_dereference(weak_store):
    c=weak_store;op,err,flag,value=ops(c)
    root=op('frame');m=op('weakvalue_new');key=c('text','live');target=op('lock');r=op('weakref_new',target)
    for name,obj in [('map',m),('key',key),('ref',r)]:op('put:'+name,root,obj)
    op('itemset',m,key,target)
    assert op('gc_enable',root)=='1'
    scope=op('gc_pin',op('weakref_deref',r))
    task=op('thread:worker',root);op('thread_begin',task)
    for _ in range(8500):op('none')
    main=op('gc_park',root);assert op('gc_resume',main)=='n'
    worker=op('gc_park',task);assert op('gc_resume',worker)=='1';assert op('gc_resume',main)=='1'
    assert op('weakref_deref',r)==target and op('index',m,key)==target
    assert op('gc_unpin',scope)=='1'
    for _ in range(8500):op('none')
    main=op('gc_park',root);assert op('gc_resume',main)=='n'
    worker=op('gc_park',task);assert op('gc_resume',worker)=='1';assert op('gc_resume',main)=='1'
    assert flag('isnone',op('weakref_deref',r))=='1' and value('len',m)=='OK:I0;'
    op('thread_done',task,op('none'))
