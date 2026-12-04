"""Production closure primitives; C ABI and emitted-source tests, not ELF certification."""
import ast
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.service_http_linked import error_reply_method
from test_python3_to_bend2_service_objects import native_store


def test_condition_recursion_notify_timeout_and_event(native_store):
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    def p(cmd,*args):return v('probe',v(cmd,*args))
    root=v('frame');a=v('thread:one',root);b=v('thread:two',root)
    v('thread_begin',a);v('thread_begin',b)
    zero=c('integer','0');fa=v('frame',v('thread_arg',a,zero));fb=v('frame',v('thread_arg',b,zero));lock=v('rlock');cond=v('condition',lock);nil=v('none')
    assert p('condition_notify_all',cond,fa).startswith('ERR:RuntimeError:')
    assert p('sync_wait_begin',cond,fa,nil).startswith('ERR:RuntimeError:')
    for _ in range(2):assert p('lock_poll',cond,fa)=='OK:N;'
    ticket=v('sync_wait_begin',cond,fa,nil)
    assert v('sync_wait_poll',ticket)=='n'
    assert p('lock_poll',lock,fb)=='OK:N;'
    assert p('condition_notify_all',cond,fb)=='OK:N;'
    assert v('sync_wait_poll',ticket)=='n'
    assert p('task_lock_release',lock,fb)=='OK:N;'
    assert p('sync_wait_poll',ticket)=='OK:B1;'
    assert v('lock_poll',lock,fb)=='n'
    v('task_lock_release',cond,fa);assert v('lock_poll',lock,fb)=='n'
    v('task_lock_release',cond,fa);assert p('lock_poll',lock,fb)=='OK:N;'
    t=v('sync_wait_begin',cond,fb,zero);assert p('sync_wait_poll',t)=='OK:B0;'
    assert p('task_lock_release',lock,fb)=='OK:N;'
    event=v('event');t=v('sync_wait_begin',event,fa,nil);assert v('sync_wait_poll',t)=='n'
    v('set',event);v('clear',event);assert p('sync_wait_poll',t)=='OK:B1;'
    assert p('sync_wait_poll',v('sync_wait_begin',event,fa,zero))=='OK:B0;'
    v('set',event);assert p('sync_wait_poll',v('sync_wait_begin',event,fa,zero))=='OK:B1;'
    for t in (a,b):v('thread_done',t,nil)
    assert p('collect_quiescent',root)=='OK:B1;'


def test_delete_and_log_format(native_store):
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    def p(cmd,*args):return v('probe',v(cmd,*args))
    f=v('frame');v('put:x',f,c('integer','2'));assert p('delete_local:x',f)=='OK:N;'
    err=v('delete_local:x',f);assert v('probe',err).startswith('ERR:UnboundLocalError:')
    assert p('erris:NameError',err)=='OK:B1;'
    assert p('mod',c('text','code %d, message %s'),v('tuple',c('integer','400'),c('text','Bad Request'))) == 'OK:S29:code 400, message Bad Request'


from tools.python3_to_bend2.b03f_closure import PROBE, CASES


def test_closure_source():
    code=Compiler(PROBE,'probe.py').compile(cases=CASES)
    for marker in ('source_error:StatusError','delete_local:x','sync_wait_begin','sync_wait_poll','condition_notify_all'):
        assert marker in code,marker


def test_http_error_reply_matches_stdlib_body():
    from http.server import BaseHTTPRequestHandler
    from io import BytesIO
    ns={};exec(compile(ast.fix_missing_locations(ast.Module(body=[error_reply_method()],type_ignores=[])),'<test>','exec'),ns)
    class Fixture:
        responses=BaseHTTPRequestHandler.responses
        error_message_format=BaseHTTPRequestHandler.error_message_format
        error_content_type=BaseHTTPRequestHandler.error_content_type
        def __init__(self,command):self.command=command;self.wfile=BytesIO();self.headers=[];self.close_connection=False
        def send_response(self,code,message):self.status=(code,message)
        def send_header(self,k,v):
            self.headers.append((k,v))
            if k.lower()=="connection" and v.lower()=="close":self.close_connection=True
        def end_headers(self):pass
        def log_error(self,*args):pass
    for command in ('GET','HEAD'):
        for args in ((400,), (413,'<bad>&','<why>&'),(431,), (599,)):
            a,b=Fixture(command),Fixture(command)
            BaseHTTPRequestHandler.send_error(a,*args);ns['send_error'](b,*args)
            assert (a.status,a.headers,a.close_connection,a.wfile.getvalue())==(b.status,b.headers,b.close_connection,b.wfile.getvalue())


def test_binary_primitives(native_store):
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    def p(cmd,*args):return v('probe',v(cmd,*args))
    def i(n):return c('integer',str(n))
    def b(x):return c('bytes',x.hex())
    def expected(x):return f'OK:Y{len(x)}:{x.hex()}'
    assert p('bytes_construct')==expected(b'')
    assert p('bytes_construct',i(5))==expected(bytes(5))
    assert p('bytes_construct',v('list',i(0),i(255),i(128)))==expected(bytes([0,255,128]))
    assert p('bytes_construct',v('list',i(256))).startswith('ERR:ValueError:')
    for n in (-129,-128,-1,0,1,127,128,255,256,2**64-1,2**80,-2**80):
        for length in (0,1,2,8,16,65):
            for order in ('big','little'):
                for signed in (True,False):
                    result=p('int_to_bytes',i(n),i(length),c('text',order),v('true' if signed else 'false'))
                    try:ref=n.to_bytes(length,order,signed=signed)
                    except OverflowError:assert result.startswith('ERR:OverflowError:'),(n,length,order,signed,result)
                    else:assert result==expected(ref),(n,length,order,signed,result)
    data=b'\x00\xff\x80\x01';nil=v('none')
    assert p('add',b(data),b(data))==expected(data*2)
    assert p('index',b(data),i(-2))=='OK:I128;'
    assert p('slice',b(data),nil,nil,i(-1))==expected(data[::-1])
    assert p('slice',b(data),i(1),i(3),nil)==expected(data[1:3])
