import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import pytest
from tools.python3_to_bend2.b03_http_linked import linked_http_gate, EXPECTED
from tools.python3_to_bend2.service_objects import Compiler

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'tests/fixtures/python3_to_bend2'


def test_linked_http_emission(tmp_path):
    row=linked_http_gate(ROOT,tmp_path,SimpleNamespace(source_only=True))
    assert row['status']=='HTTP_LINKED_LIFECYCLE_EMITTED_NOT_VERIFIED'
    code=(tmp_path/'program.bend').read_text()
    assert all(x in code for x in ('SOHttpLinked.accept_loop','http_linked_listen','http_socket_bind','http_socket_object','http_admission_finish','ws_task_begin','SOHttpLinked.route'))
    assert code.count('"gc_pin"')==code.count('"gc_unpin"')>0


def test_linked_http_reference():
    if os.name!='posix':pytest.skip('POSIX pipe select; WSL gate runs peer on Linux')
    p=subprocess.run([sys.executable,str(FIX/'http_linked_peer.py'),str(FIX/'http_linked_handler.py')],capture_output=True,text=True,check=True,timeout=30)
    assert json.loads(p.stdout)['reference']==EXPECTED
