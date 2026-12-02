"""CM02B disposable DMS configuration authority. Standard library only.

This module is also the exact source executed in the fixture sidecar. It has no
Docker socket, host filesystem mounts, shell executor or mail data access.
"""
import fcntl
import hashlib
import hmac
import http.server
import json
import os
from pathlib import Path
import re
import ssl
import stat
import tempfile

HASH = re.compile(r'\{SHA512-CRYPT\}\$6\$rounds=10000\$[a-zA-Z0-9./]{1,16}\$[a-zA-Z0-9./]{86}\Z')


class Refused(Exception):
    pass


class Store:
    def __init__(self, directory, initial, external, created, token_hash, domain=None):
        self.directory = Path(directory)
        self.initial, self.external, self.created = initial, external, created
        self.token_hash = token_hash
        self.domain = domain
        self.file = self.directory / 'postfix-accounts.cf'
        self.revoked = self.directory / '.mc-cm02-admin-revoked'

    def authorized(self, token):
        return (not self.revoked.exists() and isinstance(token, str) and len(token) <= 256
                and hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), self.token_hash))

    def execute(self, token, action, data):
        # Same cooperative lock as the existing DMS file-provisioning adapter.
        with (self.directory / '.mc-rfc-account.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not self.authorized(token):
                return 403, {'error': 'AUTHORITY_REFUSED'}
            if action == 'revoke' and data == {}:
                with self.revoked.open('x') as out:
                    out.write('revoked\n'); out.flush(); os.fsync(out.fileno())
                return 200, {'revoked': True}
            st = self.file.lstat()
            if not stat.S_ISREG(st.st_mode) or st.st_size > 65536:
                raise Refused()
            lines = self.file.read_text(encoding='utf-8').splitlines()
            identities = [line.split('|', 1)[0] for line in lines if line and '|' in line]
            allowed = {self.initial, self.external, self.created}
            def valid(email):
                return isinstance(email,str) and re.fullmatch(r'[a-z0-9][a-z0-9._+-]{0,63}@[a-z0-9.-]{1,253}',email) and email.rsplit('@',1)[1] == self.domain
            scope_ok = (self.initial in identities and all(valid(x) for x in identities)) if self.domain else {self.initial, self.external} <= set(identities) <= allowed
            if (len(lines) != len(identities) or len(identities) != len(set(identities)) or not scope_ok):
                raise Refused()
            if action == 'identities' and data == {}:
                return 200, {'identities': sorted(identities)}
            if set(data) != {'email', 'hash'} or not isinstance(data['hash'], str) or not HASH.fullmatch(data['hash']):
                raise Refused()
            email, password_hash = data['email'], data['hash']
            if action == 'add' and (valid(email) if self.domain else email == self.created) and email not in identities:
                alias = self.directory / 'postfix-virtual.cf'
                if alias.exists() and any(row.split() and row.split()[0] == email for row in alias.read_text().splitlines()):
                    raise Refused()
                lines.append(email + '|' + password_hash)
            elif action == 'reset' and (valid(email) and email != self.initial if self.domain else email == self.external) and email in identities:
                # No old password or hash is required. Preserve other userdb fields.
                for i, line in enumerate(lines):
                    fields = line.split('|')
                    if fields[0] == email:
                        fields[1] = password_hash
                        lines[i] = '|'.join(fields)
            else:
                raise Refused()
            fd, tmp = tempfile.mkstemp(prefix='.mc-cm02-', dir=self.directory)
            try:
                with os.fdopen(fd, 'w', encoding='utf-8') as out:
                    os.fchmod(out.fileno(), stat.S_IMODE(st.st_mode))
                    if (st.st_uid, st.st_gid) != (os.geteuid(), os.getegid()):
                        os.fchown(out.fileno(), st.st_uid, st.st_gid)
                    out.write('\n'.join(lines) + '\n'); out.flush(); os.fsync(out.fileno())
                os.replace(tmp, self.file)
            finally:
                if os.path.exists(tmp): os.unlink(tmp)
            return 200, {'changed': True}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Never emit request bodies, hashes, or credentials.

    def reply(self, status, body):
        raw = json.dumps(body).encode()
        self.send_response(status); self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw))); self.send_header('Connection', 'close')
        self.end_headers(); self.wfile.write(raw); self.close_connection = True

    def do_POST(self):
        token = self.headers.get('Authorization', '')
        token = token[7:] if token.startswith('Bearer ') else ''
        if not self.server.store.authorized(token):
            return self.reply(403, {'error': 'AUTHORITY_REFUSED'})
        action = {'/identities':'identities', '/add':'add', '/reset':'reset', '/revoke':'revoke'}.get(self.path)
        try:
            length = int(self.headers.get('Content-Length', '-1'))
            if action is None or not 0 < length <= 4096 or self.headers.get('Transfer-Encoding'):
                raise Refused()
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict): raise Refused()
            status, result = self.server.store.execute(token, action, data)
        except (Refused, ValueError, TypeError):
            status, result = 409, {'error':'OPERATION_REFUSED'}
        except OSError:
            status, result = 503, {'error':'CONFIGURATION_UNAVAILABLE'}
        self.reply(status, result)


class Server(http.server.HTTPServer):
    def get_request(self):
        conn, addr = super().get_request()
        conn.settimeout(5)
        try:
            return self.tls.wrap_socket(conn, server_side=True), addr
        except BaseException:
            conn.close(); raise

    def handle_error(self, *args):
        pass


def main():
    os.umask(0o077)
    store = Store('/tmp/docker-mailserver', os.environ['MC_INITIAL'], os.environ.get('MC_EXTERNAL'),
                  os.environ.get('MC_CREATED'), os.environ['MC_TOKEN_SHA256'], os.environ.get('MC_DOMAIN'))
    server = Server(('0.0.0.0', 8443), Handler)
    server.store = store
    server.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.tls.minimum_version = ssl.TLSVersion.TLSv1_2
    server.tls.load_cert_chain(os.environ.get('MC_CERT_PATH','/mc-tls/cert.pem'), os.environ.get('MC_KEY_PATH','/mc-tls/key.pem'))
    server.serve_forever()


if __name__ == '__main__':
    main()
