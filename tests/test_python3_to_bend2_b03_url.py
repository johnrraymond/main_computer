"""Outbound stdlib ABI and real loopback TLS; full Bend execution is the WSL gate."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
import pytest
from tools.python3_to_bend2.b03_url_binding import url_gate
from tools.python3_to_bend2.native_scalar import assets
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'tests/fixtures/python3_to_bend2'


def test_url_source_link_and_assets(tmp_path):
    row=url_gate(ROOT,tmp_path,SimpleNamespace(source_only=True))
    assert row['status']=='OUTBOUND_URL_ABI_EMITTED_NOT_VERIFIED'
    code=(tmp_path/'program.bend').read_text(encoding='utf8')
    assert row['hub_sha256']==hashlib.sha256((ROOT/'main_computer/stable_hub.py').read_bytes()).hexdigest()
    for fragment in ('url_start','url_poll','url_close','url_read','url_parse','url_query','url_encode_query','erris:HTTPError','erris:URLError','SOAsync.poll'):
        assert fragment in code
    c=assets(code)['native_scalar_effects.c']
    assert b'#include "service_url.h"' not in c and b'libcurl.so.4' in c


def test_url_real_http_tls_wire(tmp_path):
    cc=shutil.which('cc')
    if os.name!='posix' or not cc or not shutil.which('openssl'):pytest.skip('POSIX C compiler and openssl required; WSL runs the native Bend gate')
    url_gate(ROOT,tmp_path,SimpleNamespace(source_only=True))
    exe=tmp_path/'wire'
    subprocess.run([cc,'-std=gnu11','-O2','-pthread','-I',str(ROOT/'tools/python3_to_bend2'),str(FIX/'url_client_wire.c'),'-ldl','-lm','-o',str(exe)],check=True,capture_output=True)
    p=subprocess.run([sys.executable,str(FIX/'url_client_peer.py'),str(tmp_path/'client.py'),str(exe),'c'],capture_output=True,text=True,check=True,timeout=40)
    assert json.loads(p.stdout)=={'candidate':True,'private_guard':True,'reference':True}


@pytest.mark.parametrize('source',[
    'from urllib.request import HTTPSHandler\ndef main(): pass',
    'from urllib.request import urlopen\ndef main(): urlopen("https://localhost", timeout=3, context=None)',
    'from urllib.request import urlopen\ndef main(): urlopen("https://localhost")',
    'from urllib.parse import parse_qs\ndef main(): parse_qs("a=b", strict_parsing=True)',
])
def test_url_unsupported_options_rejected(source):
    with pytest.raises(TranslationError):Compiler(source,'url_rejected.py').compile(service_entry=True)
