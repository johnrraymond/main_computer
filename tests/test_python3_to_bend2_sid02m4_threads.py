"""Logical-thread identity, metadata, join admission and lifetime contracts."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler, TranslationError
from test_python3_to_bend2_service_objects import native_store

@pytest.fixture(scope='module')
def thread_store(tmp_path_factory):
    return native_store.__wrapped__(tmp_path_factory.mktemp('sid02m4-native'))

SOURCE = '''import threading
from threading import current_thread as current, main_thread as main_task
observations=[]
def worker():
    t=current()
    observations.append((t,t.ident,threading.get_ident(),t.name,t.daemon,t is main_task()))
    try:
        t.join()
    except RuntimeError:
        observations.append('self join refused')
def main():
    t=threading.Thread(target=worker,name='worker',daemon=True)
    assert t.ident is None and not t.is_alive()
    t.start()
    t.join(timeout=None)
    t.join(timeout=-1)
    t.name='finished'
    return (current() is main_task(), current().ident==threading.get_ident(), observations[0][0] is t, observations[0][1]==observations[0][2], observations[0][3:], observations[1], t.name, t.is_alive())
'''

def test_identity_oracle_and_emission():
    ns={};exec(SOURCE,ns)
    assert ns['main']()==(True,True,True,True,('worker',True,False),'self join refused','finished',False)
    code=Compiler(SOURCE,'entry.py').compile(entry=True)
    for marker in ('thread_current','thread_main','task_identity','thread_set_name','attr:ident','attr:daemon','attrset:name','thread_join_check','thread_join_deadline','thread_join_until','SOJoin.wait'):
        assert marker in code,marker

def test_source_method_and_callback_names():
    source='''import threading
class Owner:
    def __init__(self): self.x=1
    def work(self): return threading.current_thread().name
    def create(self): return threading.Thread(target=self.work,name='bound',daemon=True)
def create(f): return threading.Thread(target=f,name='callback',daemon=True)
'''
    code=Compiler(source,'entry.py').compile(cases=[])
    assert 'thread_set_name' in code and 'SOCallback.thread0' in code

@pytest.mark.parametrize('src',[
    'import threading\ndef f(): pass\ndef main():return threading.Thread(target=f,daemon=False)\n',
    'import threading\ndef main():return threading.current_thread(1)\n',
    'import threading\ndef main():return threading.main_thread(extra=True)\n',
])
def test_unqualified_thread_forms_refused(src):
    with pytest.raises(TranslationError):Compiler(src,'entry.py').compile(cases=[])

def ops(c):
    def op(cmd,*args):return c(cmd,','.join(args))
    def val(cmd,*args):return c('probe',op(cmd,*args))
    def err(kind,cmd,*args):assert val(cmd,*args).startswith('ERR:'+kind+':')
    return op,val,err

def test_native_identity_metadata_and_lifecycle(thread_store):
    c=thread_store;op,val,err=ops(c)
    root=op('frame');child=op('frame',root);main=op('thread_current',child)
    assert main==op('thread_main',root)==op('thread_current',root)
    assert val('attr:ident',main)==val('task_identity',child)
    assert val('attr:name',main)=='OK:S10:MainThread' and val('attr:daemon',main)=='OK:B0;'
    assert val('is_alive',main)=='OK:B1;'
    err('RuntimeError','thread_join_check',child,main);err('RuntimeError','thread_begin',main)
    t=op('thread:worker',root);name=c('text','worker');assert op('thread_set_name',t,name)==t
    assert op('attr:name',t)==name and val('attr:ident',t)=='OK:N;' and val('is_alive',t)=='OK:B0;'
    assert val('attr:daemon',t)=='OK:B1;';err('RuntimeError','thread_join_check',root,t)
    op('thread_begin',t);zero=c('integer','0');context=op('thread_arg',t,zero);frame=op('frame',context)
    assert op('thread_current',frame)==t and op('thread_main',frame)==main
    assert val('attr:ident',t)==val('task_identity',frame)!=val('task_identity',root)
    assert val('is_alive',t)=='OK:B1;';err('RuntimeError','thread_begin',t);err('RuntimeError','thread_join_check',frame,t)
    assert val('thread_join_check',root,t)=='OK:N;'
    infinite=op('thread_join_deadline',op('none'));assert op('thread_join_until',t,infinite)=='n'
    expired=op('thread_join_deadline',c('integer','-1'));assert val('thread_join_until',t,expired)=='OK:N;'
    assert val('is_alive',t)=='OK:B1;'
    op('attrset:name',t,c('text','renamed'));assert val('attr:name',t)=='OK:S7:renamed'
    ident=val('attr:ident',t);op('thread_done',t,op('none'))
    assert val('is_alive',t)=='OK:B0;' and val('attr:ident',t)==ident
    assert val('join_poll',t)==val('thread_join_until',t,infinite)=='OK:N;';err('RuntimeError','thread_begin',t)

def test_native_gc_context_and_weak_ownership(thread_store):
    c=thread_store;op,val,err=ops(c)
    root=op('frame');main=op('thread_main',root);t=op('thread:worker',root);op('put:thread',root,t)
    op('thread_begin',t);context=op('thread_arg',t,c('integer','0'));frame=op('frame',context)
    target=op('lock');ref=op('weakref_new',target);op('put:weak',root,ref)
    local=op('task_local');op('ctx_attrset:lock',frame,local,target)
    assert op('ctx_attr:lock',frame,local)==target
    var=op('ctxvar_new',c('text','v'),op('none'));op('ctxvar_set',frame,var,target)
    assert op('ctxvar_get',frame,var)==target and val('ctxvar_get',root,var)=='OK:N;'
    op('thread_done',t,op('none'))
    assert val('collect_quiescent',root)=='OK:B1;'
    assert op('thread_current',root)==main and val('is_alive',t)=='OK:B0;'
    assert val('weakref_deref',ref)=='OK:N;'
    assert val('attr:name',t).startswith('OK:S') and val('attr:ident',t).startswith('OK:I')

def test_native_transport_owned_thread_lifecycle(thread_store):
    import socket,time
    c=thread_store;op,val,err=ops(c)
    root=op('frame');main=op('thread_main',root);cb=op('callback:worker',root)
    server=op('ws_listen',c('text','127.0.0.1'),c('integer','0'),c('integer','8192'),cb,op('none'))
    port=int(val('index',op('ws_sockname',server),c('integer','1'))[4:-1])
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=2):
            deadline=time.monotonic()+2
            conn=op('ws_accept_poll',server)
            while conn=='n' and time.monotonic()<deadline:
                time.sleep(.002);conn=op('ws_accept_poll',server)
            assert conn!='n'
            op('ws_task_begin',conn);context=op('ws_context',conn)
            t=op('thread_current',context)
            assert t!=main and op('thread_main',context)==main
            assert op('thread_current',op('frame',context))==t
            assert val('attr:ident',t)==val('task_identity',context)
            assert val('attr:daemon',t)=='OK:B1;' and val('is_alive',t)=='OK:B1;'
            err('RuntimeError','thread_join_check',root,t)
            op('ws_task_done',conn);assert val('is_alive',t)=='OK:B0;'
    finally:op('ws_shutdown',server)


def test_native_active_gc_main_descriptor_not_extra_participant(thread_store):
    c=thread_store;op,val,err=ops(c)
    root=op('frame');main=op('thread_main',root);t=op('thread:worker',root)
    assert op('gc_enable',root)=='1'
    op('thread_begin',t)
    for _ in range(8500):op('none')
    a=op('gc_park',root);assert op('gc_resume',a)=='n'
    b=op('gc_park',t);assert op('gc_resume',b)=='1';assert op('gc_resume',a)=='1'
    context=op('thread_arg',t,c('integer','0'))
    assert op('thread_current',context)==t and op('thread_main',context)==main
    op('thread_done',t,op('none'))
