"""Stateful HTTP client integration with the existing libcurl native engine."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
ROOT=Path(__file__).resolve().parents[1]

def test_client_emission_and_source_dispatch():
    source='''import http.client
import ssl
class Other:
    def request(self, method, *args, **kwargs):
        return method

def main():
    c = http.client.HTTPConnection('127.0.0.1', 81, timeout=2)
    try:
        c.request('POST', '/echo', body=b'a', headers={'Content-Type':'application/octet-stream'})
        r = c.getresponse()
        print((r.status, r.getheader('Content-Type'), r.getheaders(), r.read(10)))
        print(Other().request('source', x=1))
    except http.client.HTTPException:
        print('http error')
    finally:
        c.close()
    secure = http.client.HTTPSConnection('localhost', 443, timeout=3, context=ssl.create_default_context())
    secure.close()
'''
    code=Compiler(source,'http_client_fixture.py').compile(service_entry=True)
    for op in ('http_client_new','http_client_request','http_client_poll','http_client_response','http_client_getheader','http_client_getheaders','url_read','http_client_close','erris:HTTPException','call_bind','isclass:'):
        assert op in code,op


def test_direct_import():
    code=Compiler('from http.client import HTTPConnection\ndef main():\n    c=HTTPConnection("localhost", 80, timeout=1)\n    c.request("GET", "/")\n    c.close()\n','client.py').compile(service_entry=True)
    assert 'http_client_new' in code and 'http_client_request' in code


def test_explicit_socket_handshake():
    code=Compiler('import http.client\ndef main():\n    c=http.client.HTTPSConnection("localhost",443,timeout=1)\n    c.connect()\n    print(c.sock.getpeercert(binary_form=True))\n    c.request("GET", "/")\n    c.close()\n','client.py').compile(service_entry=True)
    assert 'http_client_connect' in code and 'http_client_peer' in code


def test_native_http_client(tmp_path):
    if os.name!='posix' or not shutil.which('cc') or not shutil.which('openssl'):
        pytest.skip('POSIX compiler and openssl required')
    exe=tmp_path/'wire'
    subprocess.run(['cc','-std=gnu11','-O1','-pthread','-I',str(ROOT/'tools/python3_to_bend2'),str(ROOT/'tests/fixtures/python3_to_bend2/http_client_wire.c'),'-ldl','-lm','-o',str(exe)],check=True,capture_output=True)
    result=subprocess.run([sys.executable,str(ROOT/'tests/fixtures/python3_to_bend2/http_client_peer.py'),str(exe)],check=True,capture_output=True,text=True,timeout=30)
    assert result.stdout.strip()=='HTTP_CLIENT_NATIVE_PASS'
