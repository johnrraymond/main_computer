"""Reviewed linked-listener signal lifecycle: source and native primitives.

Native signal tests are isolated in a child process. They do not execute
emitted Bend or claim CPython signal timing outside listener polling.
"""
import ctypes
import inspect
import os
import signal
import subprocess
import sys

import pytest
from tools.python3_to_bend2.service_objects import Compiler, TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE = '''import signal
import socketserver as ss
import threading
class Handler(ss.BaseRequestHandler):
    def handle(self): pass
class Server(ss.ThreadingTCPServer):
    daemon_threads=True
def main():
    server=Server(('127.0.0.1',0),Handler)
    def stop(signum, frame):
        threading.Thread(target=server.shutdown,daemon=True).start()
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM,stop)
        signal.signal(signal.SIGINT,stop)
    try:
        server.serve_forever(poll_interval=0.2)
    finally:
        server.server_close()
'''


def test_signal_source_and_collector(tmp_path):
    code=Compiler(SOURCE,'entry.py',project_root=tmp_path).compile(service_entry=True)
    for marker in ('signal_register','signal_take','SOCallback.call2','SOSignal.dispatch',
                   'SOSignal.accept_poll(server,context)',
                   'thread:SOCallback.callPacked','os_const:SIGINT','os_const:SIGTERM'):
        assert marker in code,marker
    assert 'Service.raw("gc_park",server ++ "," ++ context)' in code


@pytest.mark.parametrize('registration',[
    'previous = signal.signal(signal.SIGTERM,stop)',
    'signal.signal(signal.SIGTERM,None)',
    'signal.signal(9,stop)',
])
def test_unsupported_registration(tmp_path,registration):
    source=SOURCE.replace('signal.signal(signal.SIGTERM,stop)',registration)
    with pytest.raises(TranslationError):
        Compiler(source,'entry.py',project_root=tmp_path).compile(service_entry=True)


def test_registration_without_linked_listener_refused():
    source='''import signal
def main():
    def stop(signum,frame): pass
    signal.signal(signal.SIGTERM,stop)
'''
    with pytest.raises(TranslationError,match='requires linked listener polling'):
        Compiler(source,'entry.py').compile(service_entry=True)


def _native_child(path):
    # Use a fresh interpreter; never replace pytest's own signal handlers.
    lib=ctypes.CDLL(path)
    lib.probe.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.POINTER(ctypes.c_void_p),ctypes.POINTER(ctypes.c_size_t)]
    lib.release_result.argtypes=[ctypes.c_void_p]
    def c(cmd,payload=''):
        out=ctypes.c_void_p();n=ctypes.c_size_t()
        assert lib.probe(cmd.encode(),payload.encode(),ctypes.byref(out),ctypes.byref(n)),(cmd,payload)
        try:return ctypes.string_at(out,n.value).decode()
        finally:lib.release_result(out)
    def op(cmd,*args):return c(cmd,','.join(args))
    def probe(cmd,*args):return c('probe',op(cmd,*args))
    root=op('frame');frame=op('frame',root)
    cb1=op('callback:one',frame);cb2=op('callback:two',frame)
    i=op('os_const:SIGINT');t=op('os_const:SIGTERM')
    assert probe('signal_register',frame,i,cb1)=='OK:N;'
    assert probe('signal_register',frame,t,cb2)=='OK:N;'
    assert probe('signal_take',root,i)=='OK:N;'
    assert probe('signal_take',root,t)=='OK:N;'
    assert probe('collect_quiescent',root)=='OK:B1;'
    # The signal registration retains its callback and lexical frame.
    i=op('os_const:SIGINT');t=op('os_const:SIGTERM')
    worker=op('thread:unused',root);op('thread_begin',worker)
    ctx=op('thread_arg',worker,c('integer','0'))
    worker_frame=op('frame',ctx)
    assert probe('signal_register',worker_frame,i,cb2).startswith('ERR:ValueError:')
    os.kill(os.getpid(),signal.SIGINT)
    os.kill(os.getpid(),signal.SIGTERM)
    os.kill(os.getpid(),signal.SIGTERM)
    assert probe('signal_take',worker_frame,i)=='OK:N;'
    assert op('signal_take',root,i)==cb1
    assert op('signal_take',root,t)==cb2
    assert probe('signal_take',root,i)=='OK:N;'
    assert probe('signal_take',root,t)=='OK:N;'
    # Subsequent signals remain deliverable; replacement is effective.
    assert probe('signal_register',frame,t,cb1)=='OK:N;'
    os.kill(os.getpid(),signal.SIGTERM)
    assert op('signal_take',root,t)==cb1
    op('thread_done',worker,op('none'))


def test_native_signal_delivery_and_ownership(native_store,tmp_path):
    # native_store builds the shared object; the subprocess owns its arena
    # and signal dispositions independently of the pytest process.
    code='import ctypes, os, signal, sys\n'+inspect.getsource(_native_child)+'\n_native_child(sys.argv[1])'
    proc=subprocess.run([sys.executable,'-c',code,str(tmp_path/'probe.so')],capture_output=True,text=True,timeout=15)
    assert proc.returncode==0,proc.stdout+proc.stderr
