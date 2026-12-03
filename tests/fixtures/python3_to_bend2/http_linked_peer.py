"""Compare admission, virtual dispatch and connection-release behavior."""
import http.client
import json
import select
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def campaign(command):
    with tempfile.TemporaryFile() as stderr:
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=stderr, text=True)
        try:
            assert select.select([proc.stdout], [], [], 20)[0], 'listener not ready'
            port = int(proc.stdout.readline())
            held = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
            try:
                for _ in range(2):
                    held.request('GET', '/')
                    r = held.getresponse()
                    assert r.status == 200 and r.read() == b'linked'
                with socket.create_connection(('127.0.0.1', port), timeout=3) as denied:
                    try:
                        denied.sendall(b'GET / HTTP/1.1\r\nHost: localhost\r\n\r\n')
                        assert denied.recv(1) == b''
                    except ConnectionResetError:
                        pass
            finally:
                held.close()
            for _ in range(30):
                c = http.client.HTTPConnection('127.0.0.1', port, timeout=2)
                try:
                    c.request('GET', '/')
                    r = c.getresponse()
                    assert r.status == 200 and r.read() == b'linked'
                    break
                except (OSError, http.client.RemoteDisconnected):
                    time.sleep(.05)
                finally:
                    c.close()
            else:
                raise AssertionError('admission capacity was not restored')
            return {'virtual_dispatch':True,'persistent_connection':True,'admission_refusal':True,'release_and_readmission':True}
        except BaseException:
            stderr.seek(0); print(stderr.read().decode(errors='replace'),file=sys.stderr); raise
        finally:
            proc.terminate()
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)

if __name__ == '__main__':
    reference=campaign([sys.executable,'-u',sys.argv[1]])
    if len(sys.argv)==3:
        candidate=campaign([str(Path(sys.argv[2]).resolve())]);assert reference==candidate
        print(json.dumps({'reference':reference,'candidate':candidate,'matched':True},sort_keys=True))
    else:print(json.dumps({'reference':reference},sort_keys=True))
