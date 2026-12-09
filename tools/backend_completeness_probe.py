"""Disposable network client; no dependencies beyond Python standard library."""
import base64
import json
import socket
import sys
import uuid


class RESP:
    def __init__(self, host, password=None):
        self.sock = socket.create_connection((host, 6379), 4)
        self.sock.settimeout(4)
        self.file = self.sock.makefile('rb')
        if password:
            assert self.call('AUTH', password) == 'OK'

    def close(self):
        self.file.close(); self.sock.close()

    def read(self):
        line = self.file.readline()
        if not line.endswith(b'\r\n'):
            raise EOFError('RESP truncated')
        kind, data = line[:1], line[1:-2]
        if kind == b'-':
            raise RuntimeError(data.decode())
        if kind == b'+': return data.decode()
        if kind == b':': return int(data)
        if kind == b'$':
            size = int(data)
            if size == -1: return None
            result = self.file.read(size)
            assert self.file.read(2) == b'\r\n'
            return result.decode()
        if kind == b'*':
            size = int(data)
            return None if size == -1 else [self.read() for _ in range(size)]
        raise ValueError('Unexpected RESP type')

    def call(self, *args):
        parts = [str(x).encode() for x in args]
        self.sock.sendall(b'*%d\r\n' % len(parts) + b''.join(b'$%d\r\n'%len(p)+p+b'\r\n' for p in parts))
        return self.read()


class NATS:
    def __init__(self, host, password=None):
        self.sock = socket.create_connection((host, 4222), 4)
        self.sock.settimeout(4)
        self.file = self.sock.makefile('rb')
        assert self.file.readline().startswith(b'INFO ')
        options = {'verbose': False, 'pedantic': True, 'tls_required': False, 'lang':'python', 'version':'1', 'protocol':1}
        if password: options.update({'user': 'bc', 'pass': password})
        self.sock.sendall(b'CONNECT '+json.dumps(options).encode()+b'\r\nPING\r\n')
        while True:
            line = self.line()
            if line == b'PONG': break

    def close(self):
        self.file.close(); self.sock.close()

    def line(self):
        while True:
            raw = self.file.readline()
            if not raw.endswith(b'\r\n'): raise EOFError('NATS truncated')
            line = raw[:-2]
            if line == b'PING': self.sock.sendall(b'PONG\r\n'); continue
            if line.startswith(b'-ERR'): raise RuntimeError(line.decode())
            if line.startswith(b'INFO ') or line == b'+OK': continue
            return line

    def request(self, subject, payload):
        inbox = '_INBOX.'+uuid.uuid4().hex
        self.sock.sendall(f'SUB {inbox} 1\r\nUNSUB 1 1\r\nPUB {subject} {inbox} {len(payload)}\r\n'.encode()+payload+b'\r\n')
        # Each request uses a distinct connection in the caller, or a new SID below.
        while True:
            line = self.line()
            if line.startswith(b'MSG '):
                size = int(line.split()[-1]); data = self.file.read(size)
                assert self.file.read(2) == b'\r\n'
                result = json.loads(data)
                if 'error' in result: raise RuntimeError('JetStream API error')
                return result


def run(kind, host, password, action, nonce):
    def req(subject, data):
        c = NATS(host, password)
        try: return c.request(subject, data)
        finally: c.close()
    def redis(*args, auth=True):
        c = RESP(host, password if auth else None)
        try: return c.call(*args)
        finally: c.close()
    if action == 'ready':
        if kind == 'nats': assert 'streams' in req('$JS.API.INFO', b'{}')
        else: assert redis('PING') == 'PONG'
    elif action == 'append':
        if kind == 'nats':
            r = req('$JS.API.STREAM.CREATE.BC', json.dumps({'name':'BC','subjects':['bc.event'],'storage':'file'}).encode())
            assert r['config']['name'] == 'BC'
            for i in (1,2):
                r = req('bc.event', f'{nonce}:{i}'.encode()); assert r['stream']=='BC' and r['seq']==i
        else:
            for i in (1,2): assert redis('XADD','bc.events',f'{i}-0','body',f'{nonce}:{i}')==f'{i}-0'
    elif action == 'read':
        if kind == 'nats':
            for i in (1,2):
                r=req('$JS.API.STREAM.MSG.GET.BC',json.dumps({'seq':i}).encode())['message']
                assert r['seq']==i and r['subject']=='bc.event' and base64.b64decode(r['data']).decode()==f'{nonce}:{i}'
        else:
            assert redis('XRANGE','bc.events','-','+') == [[f'{i}-0',['body',f'{nonce}:{i}']] for i in (1,2)]
    elif action == 'deny':
        try:
            if kind == 'nats':
                c=NATS(host)
                try: c.request('$JS.API.STREAM.MSG.GET.BC',b'{"seq":1}')
                finally: c.close()
            else: redis('XRANGE','bc.events','-','+',auth=False)
        except RuntimeError as e:
            assert ('authorization' in str(e).lower() if kind=='nats' else 'NOAUTH' in str(e)), 'Wrong rejection'
        else: raise AssertionError('Unauthenticated read accepted')
    else: raise ValueError('Unknown action')


if __name__ == '__main__':
    try:
        kind, host, action, nonce = sys.argv[1:]
        password = sys.stdin.readline().strip()
        run(kind, host, password, action, nonce)
        print('BC01_PROBE_PASS')
    except Exception as exc:
        # No protocol payload or credential may enter a persistent report.
        reason = 'AUTH_REJECTED' if isinstance(exc, RuntimeError) and 'authorization violation' in str(exc).lower() else {
            'TimeoutError': 'TIMEOUT', 'ConnectionRefusedError': 'CONNECTION_REFUSED',
            'gaierror': 'DNS_ERROR', 'EOFError': 'TRUNCATED_PROTOCOL',
            'AssertionError': 'ASSERTION_FAILED', 'RuntimeError': 'PROTOCOL_ERROR',
            'JSONDecodeError': 'INVALID_JSON',
        }.get(type(exc).__name__, 'OTHER_ERROR')
        print('BC01_PROBE_FAIL '+reason)
        sys.exit(1)
