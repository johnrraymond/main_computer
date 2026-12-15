"""Closed-world callable defaults and SLH's existing TLS socket API."""
import time
from tools.python3_to_bend2.service_objects import Compiler

CALLABLES = '''import time
class Reader:
    def __init__(self, value, *, pin=None):
        self.value=value
        self.pin=pin

def substitute(value, *, pin=None):
    return Reader('override', pin=pin)

def fixed():
    return 42

class Wallet:
    def __init__(self, *, factory=Reader, clock=time.time):
        self.factory=factory
        self.clock=clock
    def observe(self):
        return self.factory('abc',pin='x')
    def now(self):
        return self.clock()

def main():
    a=Wallet()
    b=Wallet(factory=substitute,clock=fixed)
    print((a.observe().value,b.observe().value,b.now(),a.factory is Reader,a.clock is time.time))
'''

def test_callable_defaults_oracle():
    ns={}
    exec(CALLABLES,ns)
    a=ns['Wallet']();b=ns['Wallet'](factory=ns['substitute'],clock=ns['fixed'])
    assert a.observe().value=='abc' and a.observe().pin=='x'
    assert b.observe().value=='override' and b.now()==42
    assert a.factory is ns['Reader'] and a.clock is time.time


def test_callable_defaults_emission():
    code=Compiler(CALLABLES,'callables.py').compile(service_entry=True)
    for op in ('module_callback:', 'wall_seconds', 'call_bind', 'object:'):
        assert op in code,op


def test_tls_socket_response_emission():
    source='''import socket
import ssl
import http.client

def main():
    ctx=ssl.create_default_context()
    ctx.check_hostname=False
    ctx.verify_mode=ssl.CERT_NONE
    s=socket.create_connection(('localhost',443),timeout=2)
    with ctx.wrap_socket(s,server_hostname='localhost') as tls:
        cert=tls.getpeercert(binary_form=True)
        tls.sendall(b'GET / HTTP/1.1\\r\\nHost: localhost\\r\\n\\r\\n')
        r=http.client.HTTPResponse(tls)
        r.begin()
        print((r.status,r.read(10)))
'''
    code=Compiler(source,'tls_response.py').compile(service_entry=True)
    for op in ('tls_wrap_socket','tls_wrap_poll','http_client_peer','http_response_new','http_response_begin','http_response_poll','tcp_sendall_poll','tcp_close','url_read'):
        assert op in code,op
