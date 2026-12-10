import os
import sys
import pytest
from tools.python3_to_bend2.service_http_flush_gate import prepare,campaign,FIXTURE,EXPECTED
from tools.python3_to_bend2.service_objects import Compiler


def test_linked_writer_flush_and_file_fallback():
    code=prepare()
    assert 'isclass:http_flush_handler._Py3HTTPWriter' in code
    assert 'is_file_handle' in code and '"file_flush"' in code
    assert 'http_write_poll' in code


def test_mixed_custom_and_file_flush_dispatch():
    src='''class Writer:
    def flush(self):
        return 7

def call(writer):
    return writer.flush()

def main():
    return call(Writer())
'''
    code=Compiler(src,'mixed.py').compile(cases=[('main',[])])
    assert 'isclass:mixed.Writer' in code and 'is_file_handle' in code and '"file_flush"' in code


@pytest.mark.skipif(os.name!='posix',reason='POSIX pipe select')
def test_reference_frames(tmp_path):
    assert campaign([sys.executable,'-u',str(FIXTURE)],tmp_path,'reference')==EXPECTED


def test_failure_records_protocol_stage_and_process_status(tmp_path):
    stub = tmp_path / 'eof.py'
    stub.write_text('''import socket, time
with socket.socket() as s:
    s.bind(('127.0.0.1',0)); s.listen()
    print(s.getsockname()[1],flush=True)
    c,_=s.accept()
    with c:
        c.recv(4096)
        c.sendall(b'HTTP/1.1 101 Switching Protocols\\r\\n\\r\\n')
    time.sleep(2)
''')
    evidence={}
    with pytest.raises(RuntimeError,match='unexpected EOF'):
        campaign([sys.executable,'-u',str(stub)],tmp_path,'candidate',evidence)
    assert evidence['stage']=='auth_frame'
    assert evidence['completed']==['listener_ready','websocket_connect','upgrade_response']
    assert evidence['upgrade_status_line']=='HTTP/1.1 101 Switching Protocols'
    assert evidence['process_exit_at_failure'] is None
    assert evidence['cleanup_terminated']
    assert evidence['exit_after_cleanup'] is not None
    assert (tmp_path/'candidate.stdout.log').read_text().strip().isdigit()


def test_replay_checks_receipt_and_exact_binary_hash(tmp_path,monkeypatch):
    import hashlib,json
    from tools.python3_to_bend2 import service_http_flush_gate as gate
    monkeypatch.setattr(gate,'ROOT',tmp_path)
    run='a'*32; source=tmp_path/'runtime/reports/service-http-flush'/run
    source.mkdir(parents=True)
    binary=b'\x7fELFfixture';digest=hashlib.sha256(binary).hexdigest()
    (source/'program.bin').write_bytes(binary)
    (source/'report.json').write_text(json.dumps({'binary_sha256':digest}))
    assert gate.replay_binary(run,digest)[0]==binary
    (source/'program.bin').write_bytes(binary+b'changed')
    with pytest.raises(ValueError,match='SHA-256 mismatch'):
        gate.replay_binary(run,digest)
    with pytest.raises(ValueError,match='invalid replay'):
        gate.replay_binary('../bad',digest)
