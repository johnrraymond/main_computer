"""HTTP native wire and source linkage; full Bend peer is a separate WSL gate."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.b03_http_binding import http_gate
from tools.python3_to_bend2.native_scalar import assets
from tools.python3_to_bend2.syntax import TranslationError

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'tests/fixtures/python3_to_bend2'
SOURCE=(FIX/'http_handler.py').read_text(encoding='utf8')


def test_http_native_loopback_wire(tmp_path):
    cc=shutil.which('cc')
    if not cc or os.name!='posix':pytest.skip('POSIX C compiler required')
    exe=tmp_path/'wire'
    subprocess.run([cc,'-std=gnu11','-O2','-pthread','-I',str(ROOT/'tools/python3_to_bend2'),str(FIX/'http_wire.c'),'-ldl','-lm','-o',str(exe)],check=True,capture_output=True)
    p=subprocess.run([str(exe)],capture_output=True,check=True,text=True,timeout=20)
    assert p.stdout.strip()=='HTTP_WIRE_NATIVE_PASS'


def test_http_handler_emission_and_assets(tmp_path):
    row=http_gate(ROOT,tmp_path/'gate',SimpleNamespace(source_only=True))
    assert row['status']=='HTTP_HANDLER_ABI_EMITTED_NOT_VERIFIED'
    code=(tmp_path/'gate/program.bend').read_text()
    assert all(x in code for x in ('def SOHttp.connection','def SOWs.websocket_connection','http_listen','http_read_poll','http_write_poll','http_response_header','http_end_headers_poll','http_finish','http_shutdown','gc_park'))
    c=assets(code)['native_scalar_effects.c']
    assert b'#include "service_http.h"' not in c and b'so_http_request' in c
    assert code.count('"gc_pin"')==code.count('"gc_unpin"')>0


def test_http_reference_peer():
    if os.name!='posix':pytest.skip('POSIX pipe select required; WSL gate runs peer on Linux')
    p=subprocess.run([sys.executable,str(FIX/'http_handler_peer.py'),str(FIX/'http_handler.py')],capture_output=True,text=True,check=True,timeout=30)
    assert json.loads(p.stdout)['reference']['max_body_bytes']==2097152


@pytest.mark.parametrize('source,why',[(SOURCE.replace('    protocol_version = "HTTP/1.1"\n',''),'explicit HTTP/1.1'),(SOURCE.replace('    def do_GET(self):','    def parse_request(self):\n        return super().parse_request()\n    def do_GET(self):'),'custom handler lifecycle'),('import _py3_http_wire\ndef main(): pass','compiler-owned'),('from http.server import BaseHTTPRequestHandler\nclass C(BaseHTTPRequestHandler): pass','cross-module/custom')])
def test_unsupported_http_source_refused(source,why):
    with pytest.raises(TranslationError,match=why):Compiler(source,'refused.py')
