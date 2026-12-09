"""Scoped executable-level service transport gate (not SEH equivalence).

The generated Bend program owns the callbacks and routing; a disposable Python
peer only drives protocol witnesses against its loopback socket. No live
service, production config, Python server fallback or deployment is used.
"""
from __future__ import annotations
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from . import native_execution as native
from .build import compile_native, unpack_native
from .service_objects import Compiler

SOURCE = '''from http import HTTPStatus
from websockets.exceptions import ConnectionClosed

QUEUE_DEPTH = 4
OPEN_TIMEOUT = 8

class Writer:
    def __init__(self, seen):
        self.seen = seen
    def close(self):
        self.seen.append("writer_closed")

def main():
    from websockets.sync.server import serve
    seen = []
    def handler(ws):
        if ws.request.path == "/iterate":
            writer = Writer(seen)
            for message in ws:
                seen.append(message)
                ws.send(message)
            writer.close()
            return
        if ws.request.path == "/stop":
            ws.send("stopping")
            ws.close()
            server.shutdown()
            return
        if ws.request.path == "/large":
            message = ws.recv(timeout=12)
            ws.send(message)
            ws.close()
            return
        if ws.request.path == "/echo":
            message = ws.recv(timeout=2)
            seen.append(message)
            ws.send(message)
            ws.close()
            return
        ws.close(code=1008, reason="UNKNOWN_ROUTE")
    def request(conn, req):
        if req.path == "/healthz":
            return conn.respond(HTTPStatus.OK, "ok")
        return None
    with serve(handler, "127.0.0.1", 0, process_request=request,
               compression=None, max_size=2105344, max_queue=QUEUE_DEPTH, open_timeout=OPEN_TIMEOUT,
               ping_interval=None, close_timeout=0) as server:
        print(server.socket.getsockname()[1], flush=True)
        server.serve_forever()
    return seen
'''

# The peer uses the standard library and runs in the same disposable network
# namespace as the binary (WSL for Windows). It drives an independent RFC6455
# handshake and wire codec; the server cannot generate its own test results.
PEER = r'''
import base64, hashlib, json, os, select, socket, struct, subprocess, sys, time

def until(sock, marker):
    buf=b''
    while not buf.endswith(marker):
        part=sock.recv(1)
        if not part: raise RuntimeError('unexpected EOF')
        buf+=part
        if len(buf)>16384: raise RuntimeError('oversize response')
    return buf

def exact(sock,n):
    buf=b''
    while len(buf)<n:
        part=sock.recv(n-len(buf))
        if not part: raise RuntimeError('truncated response')
        buf+=part
    return buf

def frame(sock):
    a,b=exact(sock,2)
    assert a&0xf0==0x80 and not b&128
    n=b&127
    if n==126:n=struct.unpack('!H',exact(sock,2))[0]
    if n==127:n=struct.unpack('!Q',exact(sock,8))[0]
    assert n<=2105344
    return a&15,exact(sock,n)

def packet(op,data,fin=True):
    mask=b'AbCd';n=len(data);first=(0x80 if fin else 0)|op
    h=bytes([first,0x80|n]) if n<126 else bytes([first,254])+struct.pack('!H',n) if n<=65535 else bytes([first,255])+struct.pack('!Q',n)
    return h+mask+bytes(x^mask[i%4] for i,x in enumerate(data))

def upgrade(port,path):
    s=socket.create_connection(('127.0.0.1',port),timeout=4)
    try:
        key=base64.b64encode(os.urandom(16)).decode()
        s.sendall(('GET '+path+' HTTP/1.1\r\nHost: local\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: '+key+'\r\n\r\n').encode())
        header=until(s,b'\r\n\r\n')
        accept=base64.b64encode(hashlib.sha1((key+'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest())
        assert header.startswith(b'HTTP/1.1 101 ') and b'Sec-WebSocket-Accept: '+accept+b'\r\n' in header
        return s
    except BaseException:s.close();raise

def run(binary):
    checks={};p=subprocess.Popen([binary],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        if not select.select([p.stdout],[],[],12)[0]:raise RuntimeError('native listener readiness timeout')
        port=int(p.stdout.readline().strip());assert 0<port<65536
        with socket.create_connection(('127.0.0.1',port),timeout=4) as s:
            s.sendall(b'GET /healthz HTTP/1.1\r\nHost: local\r\n');time.sleep(.02);s.sendall(b'\r\n')
            header=until(s,b'\r\n\r\n');assert header.startswith(b'HTTP/1.1 200 ') and exact(s,2)==b'ok';checks['http_callback']=True
        with upgrade(port,'/echo') as s:
            raw=packet(1,b'hello');s.sendall(raw[:3]);time.sleep(.02);s.sendall(raw[3:]);assert frame(s)==(1,b'hello');assert frame(s)==(8,b'\x03\xe8');checks['text_callback']=True
        with upgrade(port,'/echo') as s:
            raw=bytes(range(256));s.sendall(packet(2,raw));assert frame(s)==(2,raw);assert frame(s)[0]==8;checks['binary_callback']=True
        with upgrade(port,'/large') as s:
            s.settimeout(12)
            body=b'x'*2105344
            s.sendall(packet(1,body[:700000],False));s.sendall(packet(0,body[700000:]))
            assert frame(s)==(1,body);assert frame(s)[0]==8
            checks['large_fragmented_envelope']=True
        with upgrade(port,'/iterate') as s:
            for item in (b'one',b'two'):
                s.sendall(packet(1,item));assert frame(s)==(1,item)
            s.sendall(packet(8,b'\x03\xe8'));assert frame(s)==(8,b'\x03\xe8')
            checks['websocket_iteration']=True
        with upgrade(port,'/unknown') as s:
            assert frame(s)==(8,b'\x03\xf0UNKNOWN_ROUTE');checks['routing_refusal']=True
        with upgrade(port,'/echo') as s:
            s.sendall(b'\x81\x01x');assert frame(s)[0]==8;checks['unmasked_refusal']=True
        with upgrade(port,'/stop') as s:
            assert frame(s)==(1,b'stopping');assert frame(s)[0]==8;checks['shutdown_callback']=True
        out,err=p.communicate(timeout=8)
        assert p.returncode==0 and not err,(p.returncode,out,err)
        # Callback mutations occur in the same lexical list; compare the full
        # generated value with its expected object-probe encoding.
        expected=b'OK:L[S5:helloY256:'+bytes(range(256)).hex().encode()+b'S3:oneS3:twoS13:writer_closed]\n'
        assert out==expected,(out[:100],expected[:100])
        checks['captured_state_and_cleanup']=True
        with socket.socket() as s:
            s.settimeout(.5);assert s.connect_ex(('127.0.0.1',port))!=0
        checks['listener_retired']=True
        return checks
    finally:
        if p.poll() is None:p.kill();p.communicate(timeout=3)
print(json.dumps(run(sys.argv[1]),sort_keys=True))
'''


def run(folder, *, bend='bend', wsl=False, timeout=600, source_only=False, ready=False):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    row={'status':'REJECTED','scope':'BOUNDED_LOOPBACK_HTTP_WEBSOCKET_CALLBACK_AND_SEH_MAX_ENVELOPE_PROBE_ONLY','production_promotion':False,'service_functional_equivalence':'NOT_ESTABLISHED'}
    try:
        code=Compiler(SOURCE,'transport_fixture.py').compile(entry=True)
        (folder/'fixture.py').write_text(SOURCE,encoding='utf-8');(folder/'program.bend').write_text(code,encoding='utf-8')
        row.update(status='EMITTED',bend_sha256=hashlib.sha256(code.encode()).hexdigest())
        if not source_only:
            if not ready:row['status']='NATIVE_UNAVAILABLE'
            else:
                proc=compile_native(code,bend,wsl,timeout);(folder/'compiler.stderr.txt').write_text(proc.stderr,encoding='utf-8')
                binary,compiler,h=unpack_native(proc);elf=folder/'program.bin';elf.write_bytes(binary);row.update(binary_sha256=h,compiler_sha256=compiler)
                if wsl:
                    script='''set -eu
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cat > "$work/program.bin"
chmod 700 "$work/program.bin"
printf '%s' "$2" | base64 -d > "$work/peer.py"
cd "$work"
python3 "$work/peer.py" "$work/program.bin"
'''
                    p=native._wsl(script,bend,base64.b64encode(PEER.encode()).decode(),source=binary,timeout=min(timeout,45))
                else:
                    elf.chmod(0o700);(folder/'peer.py').write_text(PEER,encoding='utf8')
                    p=subprocess.run([sys.executable,str((folder/'peer.py').resolve()),str(elf.resolve())],capture_output=True,encoding='utf8',timeout=min(timeout,45))
                row.update(exit=p.returncode,stdout=p.stdout,stderr=p.stderr)
                if p.returncode or p.stderr:row['status']='NATIVE_TRANSPORT_PROBE_FAILED'
                else:
                    checks=json.loads(p.stdout);row['checks']=checks
                    required={'http_callback','text_callback','binary_callback','websocket_iteration','routing_refusal','unmasked_refusal','shutdown_callback','captured_state_and_cleanup','listener_retired','large_fragmented_envelope'}
                    row['status']='SCOPED_NATIVE_TRANSPORT_PASS' if set(checks)==required and all(x is True for x in checks.values()) else 'NATIVE_TRANSPORT_PROBE_FAILED'
    except Exception as exc:row.update(status='NATIVE_TRANSPORT_PROBE_FAILED' if 'bend_sha256' in row else 'REJECTED',error=f'{type(exc).__name__}: {exc}')
    (folder/'report.json').write_text(json.dumps(row,indent=2)+'\n',encoding='utf8');return row
