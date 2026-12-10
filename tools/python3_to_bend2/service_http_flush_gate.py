"""Linked HTTP writer flush: real loopback frames and independent CPython peer."""
from __future__ import annotations
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import time
import socket
import subprocess
import sys
import uuid
from .build import compile_native, unpack_native
from .docker_guest import atomic_json
from .service_objects import Compiler
from contextlib import closing
from .declaration_order import reorder_bend_declarations

ROOT=Path(__file__).resolve().parents[2]
FIXTURE=ROOT/'tests/fixtures/python3_to_bend2/http_flush_handler.py'
EXPECTED={'auth_frame':True,'heartbeat':True,'pong_ack':True,'post_flush_health':True,'file_flush_and_invalid_receiver':True}


def prepare():
    return reorder_bend_declarations(Compiler(FIXTURE.read_text(),FIXTURE.name,project_root=FIXTURE.parent).compile(service_entry=True))


def exact(sock,n):
    data=bytearray()
    while len(data)<n:
        part=sock.recv(n-len(data))
        if not part:raise RuntimeError(f'unexpected EOF: received {len(data)} of {n} requested bytes')
        data.extend(part)
    return bytes(data)


def frame(sock):
    first,length=exact(sock,2)
    assert first==0x81 and not length&128
    if length==126:length=int.from_bytes(exact(sock,2),'big')
    elif length==127:length=int.from_bytes(exact(sock,8),'big')
    assert length<=1024
    return json.loads(exact(sock,length))


def campaign(command,folder,label,evidence=None):
    folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=True)
    (folder/'flush-input.bin').write_bytes(b'file')
    env=os.environ.copy();env['PY3_SERVICE_FAILURE_TRACE']='1';env['PY3_SERVICE_EXCEPTION_TRACE']='1';env['PY3_SERVICE_SOURCE_ROOT']=str(folder)
    ev=evidence if evidence is not None else {}
    ev.update(stage='launch',completed=[],stdout=label+'.stdout.log',stderr=label+'.stderr.log')
    def begin(stage):ev['stage']=stage
    def done(stage):ev['completed'].append(stage)
    with (folder/ev['stderr']).open('wb') as err,(folder/ev['stdout']).open('wb') as out:
        p=subprocess.Popen(command,cwd=folder,env=env,stdout=out,stderr=err)
        try:
            begin('listener_ready')
            deadline=time.monotonic()+20
            while True:
                data=(folder/ev['stdout']).read_bytes()
                if b'\n' in data:
                    port=int(data.splitlines()[0].strip());assert 0<port<=65535;break
                if p.poll() is not None:raise RuntimeError(f'server exited {p.returncode} before listener readiness')
                if time.monotonic()>=deadline:raise RuntimeError('listener not ready')
                time.sleep(0.02)
            ev['port']=port;done('listener_ready')
            begin('websocket_connect')
            with socket.create_connection(('127.0.0.1',port),timeout=10) as c:
                done('websocket_connect');begin('upgrade_response')
                c.sendall(b'GET /ws HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n')
                headers=bytearray()
                try:
                    while not headers.endswith(b'\r\n\r\n'):
                        headers.extend(exact(c,1));assert len(headers)<65536
                finally:ev['upgrade_header_bytes']=len(headers);ev['upgrade_status_line']=bytes(headers).split(b'\r\n',1)[0][:512].decode('ascii','replace')
                assert headers.startswith(b'HTTP/1.1 101 ')
                done('upgrade_response');begin('auth_frame')
                assert frame(c)=={'type':'hub.auth.accepted','padding':'x'*130}
                done('auth_frame');begin('heartbeat')
                assert frame(c)=={'type':'hub.ping'}
                done('heartbeat');begin('client_reply')
                c.sendall(bytes([0x81,0x82,1,2,3,4,ord('o')^1,ord('k')^2]))
                done('client_reply');begin('pong_ack')
                assert frame(c)=={'type':'hub.pong.accepted'}
                done('pong_ack')
            begin('post_flush_health')
            with closing(http.client.HTTPConnection('127.0.0.1',port,timeout=10)) as c:
                c.request('GET','/health');r=c.getresponse();assert r.status==200 and r.read()==b'ok'
            done('post_flush_health');begin('service_alive')
            assert p.poll() is None,'service terminated after flush'
            done('service_alive');ev['stage']='complete'
            return dict(EXPECTED)
        except Exception as exc:
            ev['failure']=f'{type(exc).__name__}: {exc}'
            # EOF may precede process exit by a few milliseconds. Record
            # natural exit separately from harness-initiated termination.
            ev['process_exit_at_failure']=p.poll()
            raise
        finally:
            ev['exit_before_cleanup']=p.poll()
            ev['cleanup_terminated']=p.poll() is None
            if p.poll() is None:p.terminate()
            try:p.wait(timeout=5)
            except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
            ev['exit_after_cleanup']=p.returncode


def replay_binary(run_id,expected_sha):
    if not re.fullmatch(r'[0-9a-f]{32}',run_id) or not re.fullmatch(r'[0-9a-f]{64}',expected_sha):
        raise ValueError('invalid replay run ID or SHA-256')
    source=ROOT/'runtime/reports/service-http-flush'/run_id
    receipt=json.loads((source/'report.json').read_text(encoding='utf-8'))
    exe=source/'program.bin';binary=exe.read_bytes()
    if receipt.get('binary_sha256')!=expected_sha or hashlib.sha256(binary).hexdigest()!=expected_sha:
        raise ValueError('replay binary SHA-256 mismatch')
    if not binary.startswith(b'\x7fELF'):raise ValueError('replay binary is not ELF')
    return binary,receipt


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-only',action='store_true');p.add_argument('--timeout',type=int,default=600)
    p.add_argument('--replay-run');p.add_argument('--replay-sha256');a=p.parse_args(argv)
    if bool(a.replay_run)!=bool(a.replay_sha256) or (a.source_only and a.replay_run):p.error('replay requires both --replay-run and --replay-sha256 and cannot be source-only')
    if not a.source_only:
        from .docker_toolchain import route_campaign
        routed=route_campaign('service_http_flush_gate',argv)
        if routed is not None:return routed
    folder=ROOT/'runtime/reports/service-http-flush'/uuid.uuid4().hex;folder.mkdir(parents=True)
    report={'status':'FAIL','scope':'LINKED_HTTP_WRITER_FLUSH_WIRE_DIFFERENTIAL_NOT_FULL_SLH','production_promotion':False,'publication':False,'diagnostics':{}}
    try:
        if a.replay_run:
            report['scope']='REPLAY_EXISTING_ELF_DIAGNOSTIC_NOT_CERTIFICATION'
            report['replay_run']=a.replay_run
            binary,prior=replay_binary(a.replay_run,a.replay_sha256)
            report.update(binary_sha256=a.replay_sha256,compiler_sha256=prior.get('compiler_sha256'),bend_sha256=prior.get('bend_sha256'))
        else:
            code=prepare();(folder/'program.bend').write_bytes(code.encode());report['bend_sha256']=hashlib.sha256(code.encode()).hexdigest()
            if not a.source_only:
                result=compile_native(code,'bend',False,a.timeout);(folder/'compiler.stderr.log').write_text(result.stderr)
                binary,compiler,digest=unpack_native(result);report.update(binary_sha256=digest,compiler_sha256=compiler)
        if a.source_only:report['status']='SOURCE_EMITTED_NOT_NATIVE_CERTIFIED'
        else:
            exe=folder/'program.bin';exe.write_bytes(binary);exe.chmod(0o700)
            report['reference']=campaign([sys.executable,'-u',str(FIXTURE)],folder,'reference',report['diagnostics'].setdefault('reference',{}))
            report['candidate']=campaign([str(exe.resolve())],folder,'candidate',report['diagnostics'].setdefault('candidate',{}))
            assert report['reference']==report['candidate']==EXPECTED
            assert 'PY3_SERVICE_PRIMITIVE_FAILURE' not in (folder/'candidate.stderr.log').read_text()
            report['status']='REPLAY_PASS_NOT_CERTIFICATION' if a.replay_run else 'NATIVE_HTTP_WRITER_FLUSH_DIFFERENTIAL_PASS'
    except Exception as exc:report['diagnostic']=f'{type(exc).__name__}: {exc}'
    atomic_json(folder/'report.json',report);print(report['status'],folder/'report.json',report.get('diagnostic',''),flush=True)
    for label,ev in report['diagnostics'].items():
        print('HTTP_FLUSH_DIAGNOSTIC',label,json.dumps(ev,sort_keys=True),flush=True)
        if label=='candidate' and report['status']=='FAIL':
            for suffix in ('stderr','stdout'):
                log=folder/(label+'.'+suffix+'.log')
                if log.exists():print('HTTP_FLUSH_'+suffix.upper(),log.read_text(errors='replace')[-20000:],flush=True)
    return 0 if report['status'] in ('NATIVE_HTTP_WRITER_FLUSH_DIFFERENTIAL_PASS','SOURCE_EMITTED_NOT_NATIVE_CERTIFIED','REPLAY_PASS_NOT_CERTIFICATION') else 1

if __name__=='__main__':raise SystemExit(main())
