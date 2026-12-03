"""Production-bound dependency regressions, not full Stable Hub acceptance."""
from pathlib import Path
import ipaddress
import os
import socket
import ssl
import subprocess
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tests.test_python3_to_bend2_service_objects import native_store

ROOT=Path(__file__).resolve().parents[1]


def test_private_source_emission():
    rel='main_computer/hub_private_https.py'
    code=Compiler((ROOT/rel).read_text(encoding='utf-8-sig'),rel).compile(cases=[])
    assert 'url_start_private' in code and 'ip_address' in code
    assert 'scalar:1' in code and 'ROUTES_ENV' in code and 'REQUIRE_ENV' in code


def test_native_private_tls(native_store,tmp_path,monkeypatch):
    if not shutil.which('openssl'):pytest.skip('openssl required')
    ip=socket.gethostbyname(socket.gethostname())
    if not any(ipaddress.ip_address(ip) in ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):pytest.skip('RFC1918 local interface required')
    host='stable-hub-fixture.invalid'
    cert=tmp_path/'cert.pem';key=tmp_path/'key.pem'
    subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN='+host,'-addext','subjectAltName=DNS:'+host,'-keyout',str(key),'-out',str(cert)],check=True,capture_output=True)
    observed=[]
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            observed.append(('host',self.headers['Host']))
            self.send_response(200);self.send_header('Content-Length','2');self.end_headers();self.wfile.write(b'ok')
        def log_message(self,*args):pass
    server=HTTPServer((ip,0),Handler);port=server.server_port
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(cert,key)
    ctx.set_servername_callback(lambda sock,name,context:observed.append(('sni',name)))
    server.socket=ctx.wrap_socket(server.socket,server_side=True)
    th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
    monkeypatch.setenv('SSL_CERT_FILE',str(cert));monkeypatch.setenv('HTTPS_PROXY','http://127.0.0.1:1');monkeypatch.setenv('https_proxy','http://127.0.0.1:1')
    monkeypatch.setenv('MAIN_COMPUTER_HUB_REQUIRE_PRIVATE_HTTPS_ROUTES','true')
    c=native_store
    def start(name,route):
        return c('url_start_private',','.join([c('text',f'https://{name}:{port}/'),c('integer','3'),c('text',route)]))
    def result(ticket):
        if ticket.startswith('e'):return ticket
        for _ in range(500):
            r=c('url_poll',ticket)
            if r!='n':return r
            time.sleep(.01)
        pytest.fail('native client timeout')
    try:
        r=result(start(host,ip))
        assert c('probe',c('attr:status',r))=='OK:I200;',c('probe',r)
        assert c('probe',c('url_read',r+','+c('integer','-1')))=='OK:Y2:6f6b'
        assert observed==[('sni',host),('host',f'{host}:{port}')]
        assert c('probe',result(start('wrong-fixture.invalid',ip))).startswith('ERR:URLError:')
        assert c('probe',result(start(host,''))).startswith('ERR:URLError:')
        assert c('probe',result(start(host,'127.0.0.1'))).startswith('ERR:URLError:')
        assert len([x for x in observed if x[0]=='host'])==1
    finally:
        server.shutdown();server.server_close();th.join(3)


def test_native_integer_environment_and_views(native_store,monkeypatch):
    c=native_store
    for value,base in [('0x'+('f'*64),0),('-123456789012345678901234567890',10),('  +0b_1010  ',0),('zzzzzz',36),('0_0',0)]:
        expected=str(int(value,base));out=c('probe',c('int_base',c('text',value)+','+c('integer',str(base))))
        assert out=='OK:I'+expected+';'
    for value,base in [('12__3',10),('012',0),('0x_',0),('2',2)]:
        assert c('probe',c('int_base',c('text',value)+','+c('integer',str(base)))).startswith('ERR:ValueError:')
    monkeypatch.setenv('B03D_ENV_PROBE','old');env=c('environment');key=c('text','B03D_ENV_PROBE')
    assert c('probe',c('index',env+','+key))=='OK:S3:old'
    c('itemset',env+','+key+','+c('text','new'))
    assert c('probe',c('get',env+','+key))=='OK:S3:new'
    d=c('dict');c('itemset',d+','+key+','+c('integer','1'));keys=c('keys',d);values=c('values',d)
    c('itemset',d+','+key+','+c('integer','2'))
    assert c('probe',c('next',c('iter',keys)))=='OK:S14:B03D_ENV_PROBE'
    assert c('probe',c('next',c('iter',values)))=='OK:I2;'
