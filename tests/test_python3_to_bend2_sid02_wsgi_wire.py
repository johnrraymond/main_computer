"""Wire-level prerequisites for a linked WSGI adapter, not a WSGI server."""
import socket
import time
from test_python3_to_bend2_service_objects import native_store


def test_wsgi_wire_environ_and_response(native_store):
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def probe(name,*args):return c('probe',op(name,*args))
    def integer(n):return c('integer',str(n))
    def text(s):return c('text',s)
    def poll(name,*args):
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            result=op(name,*args)
            if result!='n':return result
            time.sleep(.002)
        raise AssertionError(name+' timed out')
    root=op('frame');cb=op('callback:fixture',root)
    def listen(port):
        return op('http_linked_listen_exclusive',text('127.0.0.1'),integer(port),cb,cb,*map(integer,[16,16,16,65536,2097152,8000,15000,20000]))
    server=listen(0)
    assert c.listener_reuse(server)==0
    for reuse in (op('true'),op('false')):
        policy_server=op('http_linked_listen_policy',text('127.0.0.1'),integer(0),cb,cb,*map(integer,[16,16,16,65536,2097152,8000,15000,20000]),reuse)
        assert c.listener_reuse(policy_server)==int(c('probe',reuse)=='OK:B1;')
        op('http_shutdown',policy_server)
    port=int(probe('index',op('ws_sockname',server),integer(1))[4:-1])
    assert c('probe',listen(port)).startswith('ERR:OSError:')
    def request(target,headers=''):
        client=socket.create_connection(('127.0.0.1',port),timeout=2)
        wire=poll('ws_accept_poll',server)
        client.sendall(('POST '+target+' HTTP/1.1\r\nHost: attacker.invalid:9999\r\nContent-Length: 3\r\nContent-Type: application/json\r\n'+headers+'\r\nabc').encode('ascii'))
        return client,wire,poll('http_request_poll',wire)
    reader=op('object:fixture.Reader');errors=op('object:fixture.Errors');multi=op('true')
    def environ(wire,req):return op('http_wsgi_environ',wire,req,reader,errors,multi)
    def get(env,k):return op('index',env,text(k))
    def check(env,k,want):assert probe('eq',get(env,k),want)=='OK:B1;',k
    client,wire,req=request('/caf%C3%A9%2Fitem?x=a+b%20c','X-Test: one\r\nX-Test: two\r\nX-Forwarded-For: 192.0.2.1\r\n')
    try:
        env=environ(wire,req)
        for k,v in {'REQUEST_METHOD':'POST','SERVER_PROTOCOL':'HTTP/1.1','REMOTE_ADDR':'127.0.0.1','SERVER_NAME':'127.0.0.1','SERVER_PORT':str(port),'HTTP_HOST':'attacker.invalid:9999','QUERY_STRING':'x=a+b%20c','CONTENT_LENGTH':'3','CONTENT_TYPE':'application/json','HTTP_X_TEST':'one,two','HTTP_X_FORWARDED_FOR':'192.0.2.1','wsgi.url_scheme':'http','SCRIPT_NAME':''}.items():check(env,k,text(v))
        check(env,'PATH_INFO',c('text_hex','/cafÃ©/item'.encode().hex()))
        assert get(env,'wsgi.input')==reader and get(env,'wsgi.errors')==errors
        check(env,'wsgi.multithread',multi)
        assert c('probe',poll('http_read_poll',wire,integer(3)))=='OK:Y3:616263'
        def rows(*pairs):
            # tuple and list creation via native constructors
            result=op('list')
            for name,value in pairs:
                pair=op('tuple',text(name),text(value))
                op('append',result,pair)
            return result
        # Use the same validated response framing, with no partial staging
        # after rejecting hop-by-hop or malformed headers.
        invalid=rows(('Connection','close'))
        assert probe('http_wsgi_stage_response',wire,text('200 OK'),invalid).startswith('ERR:ValueError:')
        assert probe('http_wsgi_stage_response',wire,text('200 OK'),rows(('Content-Length','2'),('Content-Length','2'))).startswith('ERR:ValueError:')
        assert probe('http_wsgi_stage_response',wire,text('200 OK'),rows(('Content-Length','2'),('Content-Type','text/plain')))=='OK:N;'
        assert c('probe',poll('http_end_headers_poll',wire))=='OK:N;'
        assert c('probe',poll('http_write_poll',wire,c('bytes','6f6b')))=='OK:I2;'
        op('http_finish',wire,op('true'))
        received=b''
        while True:
            chunk=client.recv(4096)
            if not chunk:break
            received+=chunk
        assert received.startswith(b'HTTP/1.1 200 OK\r\n') and received.endswith(b'\r\n\r\nok')
        assert c('probe',environ(wire,req)).startswith('ERR:TypeError:')
    finally:client.close()
    for target,extra in [('/bad%00path',''),('/','X_LMS_Forwarded: yes\r\n'),('/','Authorization: a\r\nAuthorization: b\r\n'),('/','Content-Type: text/plain\r\n')]:
        client,wire,other=request(target,extra)
        try:assert c('probe',environ(wire,other)).startswith('ERR:ValueError:')
        finally:op('http_socket_close',wire);client.close()
    op('http_shutdown',server)
