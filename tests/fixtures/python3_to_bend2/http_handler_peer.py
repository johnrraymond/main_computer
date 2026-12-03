"""Independent stdlib peer; compare wire behavior, not HTTP Server/Date metadata."""
import concurrent.futures
from contextlib import closing
import http.client
import json
import select
import socket
import subprocess
import sys
import tempfile
from pathlib import Path


def raw_headers(sock):
    data = bytearray()
    while not data.endswith(b'\r\n\r\n'):
        part = sock.recv(1)
        assert part and len(data) < 65536, data
        data.extend(part)
    return bytes(data)


def exact(sock, n):
    result = bytearray()
    while len(result) < n:
        chunk = sock.recv(n-len(result))
        assert chunk, result
        result.extend(chunk)
    return bytes(result)


def campaign(command):
    with tempfile.TemporaryFile() as stderr:
        p = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=stderr, text=True)
        try:
            assert select.select([p.stdout], [], [], 15)[0], 'listener not ready'
            port = int(p.stdout.readline().strip())
            def request(method, path, body=None, conn=None):
                c = conn or http.client.HTTPConnection('127.0.0.1', port, timeout=10)
                try:
                    c.request(method, path, body=body)
                    response = c.getresponse()
                    return response.status, response.read()
                finally:
                    if conn is None:c.close()
            with closing(http.client.HTTPConnection('127.0.0.1', port, timeout=10)) as c:
                assert request('GET','/health',conn=c)==(200,b'ok')
                first=c.sock
                for data in (b'hello\x00world',bytes(range(256))*256,bytes(range(256))*8192):
                    assert request('POST','/echo',data,c)==(200,data)
                    assert c.sock is first
                assert request('GET','/health',conn=c)==(200,b'ok')
                assert c.sock is first
            with socket.create_connection(('127.0.0.1',port),timeout=10) as c:
                c.sendall(b'POST /echo HTTP/1.1\r\nHost: localhost\r\nContent-Length: 5\r\nExpect: 100-continue\r\n\r\n')
                assert raw_headers(c).startswith(b'HTTP/1.1 100 Continue\r\n')
                c.sendall(b'hello')
                assert raw_headers(c).startswith(b'HTTP/1.1 200 OK\r\n')
                assert exact(c,5)==b'hello'
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
                assert list(ex.map(lambda _:request('GET','/health'),range(8)))==[(200,b'ok')]*8
            with socket.create_connection(('127.0.0.1',port),timeout=10) as c:
                upgrade_request=(b'GET /ws HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n')
                frame=bytes([0x81,0x82,1,2,3,4,ord('h')^1,ord('i')^2])
                c.sendall(upgrade_request+frame)
                headers=raw_headers(c)
                assert headers.startswith(b'HTTP/1.1 101 Switching Protocols\r\n')
                assert b'Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=\r\n' in headers
                assert exact(c,4)==b'\x81\x02ok'
            assert request('GET','/health')==(200,b'ok')
            return {'get':True,'binary_post':True,'max_body_bytes':2097152,'keepalive':True,'expect_continue':True,'concurrent_requests':8,'upgrade_buffered_frame':True,'continuity':True}
        except Exception:
            stderr.seek(0);print(stderr.read().decode(errors='replace'),file=sys.stderr)
            raise
        finally:
            p.terminate()
            try:p.wait(timeout=5)
            except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)


if __name__=='__main__':
    reference=campaign([sys.executable,'-u',sys.argv[1]])
    if len(sys.argv)==3:
        actual=campaign([str(Path(sys.argv[2]).resolve())]);assert reference==actual
        print(json.dumps({'reference':reference,'candidate':actual,'matched':True},sort_keys=True))
    else:print(json.dumps({'reference':reference},sort_keys=True))
