"""Bound thread targets: source lowering, CPython oracle and native ownership.

The native ownership test exercises the existing C descriptor ABI; it is not
execution of the emitted Bend program.
"""
import pytest
from tools.python3_to_bend2.service_objects import Compiler, TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE = '''import threading
log=[]
class Base:
    def __init__(self, name): self.name=name
    def work(self, value=1): log.append((self.name, value))
class Child(Base):
    def work(self, value=2, *, extra=3): log.append((self.name, value+extra))
def select(obj):
    log.append('receiver')
    return obj
def number():
    log.append('argument')
    return 7
def main():
    original=Child('original')
    t=threading.Thread(name='bound', target=select(original).work, args=(number(),), kwargs={'extra': 10}, daemon=True)
    original=Base('replacement')
    t.start()
    t.join()
    return log
'''


def test_receiver_and_arguments_oracle_and_source():
    ns={};exec(SOURCE,ns)
    assert ns['main']()==['receiver','argument',('original',17)]
    code=Compiler(SOURCE,'fixture.py').compile(entry=True)
    for marker in ('thread:SOCallback.callPacked','SOCallback.callPacked','put:__so_bound_receiver','get:__so_bound_receiver','isclass:fixture.Base','isclass:fixture.Child','call_bind','thread_arg','thread_done','thread_set_name'):
        assert marker in code,marker


def test_inherited_defaults_and_zero_arguments():
    source='''import threading
log=[]
class Base:
    def shutdown(self, value=4): log.append(value)
class Server(Base): pass
def main():
    server=Server()
    t=threading.Thread(target=server.shutdown,daemon=True)
    t.start()
    t.join()
    return log
'''
    ns={};exec(source,ns);assert ns['main']()==[4]
    compiler=Compiler(source,'fixture.py');code=compiler.compile(entry=True)
    assert 'isclass:fixture.Server' in code and 'thread:SOCallback.callPacked' in code
    label=compiler.label(compiler.modules['fixture'],'Base.@bound:shutdown')
    assert label in compiler.callback_signatures
    assert [a.arg for a in compiler.callback_signatures[label][0].args.args]==['value']


def test_keyword_listener_target_source():
    source='''import threading
class Server:
    def serve_forever(self,poll_interval=0.5): return poll_interval
    def launch(self): return threading.Thread(target=self.serve_forever,kwargs={'poll_interval':0.2},daemon=True)
def main():
    server=Server()
    return threading.Thread(target=server.serve_forever,kwargs={'poll_interval':0.2},daemon=True)
'''
    code=Compiler(source,'fixture.py').compile(cases=[])
    assert 'thread:SOCallback.callPacked' in code and 'call_bind' in code


@pytest.mark.parametrize('target,kwargs', [('server.missing',''),('server.work',', kwargs=options'),('server.work',', kwargs={**options}'),('server.work',', args=[1]')])
def test_unreviewed_target_forms_refused(target,kwargs):
    source='''import threading
class Server:
    def work(self): pass
def main():
    server=Server()
    options={}
    return threading.Thread(target='''+target+kwargs+''',daemon=True)
'''
    with pytest.raises(TranslationError):Compiler(source,'fixture.py').compile(cases=[])


def test_native_bound_receiver_thread_ownership(native_store):
    c=native_store
    def op(cmd,*args):return c(cmd,','.join(args))
    root=op('frame');receiver=op('object:fixture.Server');ref=op('weakref_new',receiver)
    env=op('frame',root);op('put:__so_bound_receiver',env,receiver)
    cb=op('callback:bound',env);pos=op('list');kw=op('dict')
    t=op('thread:SOCallback.callPacked',root,cb,pos,kw)
    op('put:thread',root,t);op('put:weak',root,ref)
    assert c('probe',op('collect_quiescent',root))=='OK:B1;'
    assert op('weakref_deref',ref)==receiver
    op('thread_begin',t)
    zero,one,two,three=[c('integer',str(i)) for i in range(4)]
    assert op('thread_arg',t,one)==cb and op('thread_arg',t,two)==pos and op('thread_arg',t,three)==kw
    assert op('get:__so_bound_receiver',op('callback_frame',cb))==receiver
    assert op('thread_current',op('frame',op('thread_arg',t,zero)))==t
    op('thread_done',t,op('none'))
    assert c('probe',op('collect_quiescent',root))=='OK:B1;'
    assert c('probe',op('weakref_deref',ref))=='OK:N;'
