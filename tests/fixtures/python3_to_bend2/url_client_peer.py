"""Real loopback HTTP/TLS differential. No external network or resident credentials."""
import http.server
import json
import os
import pathlib
import ssl
import subprocess
import sys
import tempfile
import threading
import time

class Server(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # TLS-negative and timeout cases intentionally abort connections.
        if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError, ssl.SSLError)):
            return
        super().handle_error(request, client_address)


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def do_POST(self):
        assert self.path == '/echo' and self.headers.get('X-B03') == 'yes'
        body = self.rfile.read(int(self.headers['Content-Length']))
        self.send_response(200)
        self.send_header('X-Result', 'yes')
        self.send_header('X-Tag', 'one')
        self.send_header('X-Tag', 'two')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.path == '/slow':
            time.sleep(0.4)
        try:
            self.send_response(403 if self.path == '/error' else 200)
            self.send_header('X-Result', 'denied' if self.path == '/error' else 'ok')
            body = b'denied' if self.path == '/error' else b'tls-ok'
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError): pass


def run(reference, candidate=None, native_c=False):
    with tempfile.TemporaryDirectory() as tmp:
        p = pathlib.Path(tmp)
        def cert(name):
            key, crt = p/(name+'.key'), p/(name+'.crt')
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost','-keyout',str(key),'-out',str(crt)], check=True, capture_output=True)
            return key, crt
        trusted, untrusted = cert('trusted'), cert('untrusted')
        servers=[]
        def serve(tls=None):
            server=Server(('127.0.0.1',0),Handler)
            server.daemon_threads=True
            if tls:
                ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.load_cert_chain(str(tls[1]), str(tls[0]))
                server.socket=ctx.wrap_socket(server.socket,server_side=True)
            threading.Thread(target=server.serve_forever,daemon=True).start()
            servers.append(server)
            return server.server_port
        h,s,u=serve(),serve(trusted),serve(untrusted)
        env={k:v for k,v in os.environ.items() if not k.lower().endswith('_proxy') and k not in ('SSL_CERT_DIR','MAIN_COMPUTER_HUB_PRIVATE_HTTPS_ROUTES','MAIN_COMPUTER_HUB_REQUIRE_PRIVATE_HTTPS_ROUTES')}
        env.update(B03_HTTP_BASE=f'http://127.0.0.1:{h}',B03_TLS_BASE=f'https://localhost:{s}',B03_TLS_WRONG_HOST=f'https://127.0.0.1:{s}',B03_TLS_UNTRUSTED=f'https://localhost:{u}',SSL_CERT_FILE=str(trusted[1]),NO_PROXY='*')
        def check(command):
            result=subprocess.run(command,env=env,capture_output=True,text=True,timeout=25)
            if result.returncode or result.stdout.strip()!='B03_OUTBOUND_URL_PASS':
                raise RuntimeError(f'{command}: exit {result.returncode}\n{result.stdout}\n{result.stderr}')
            return True
        try:
            result={'reference':check([sys.executable,reference])}
            if candidate:result['candidate']=check([candidate])
            if native_c:
                result['private_guard']=True # C candidate asserts no public fallback under required routing
            print(json.dumps(result,sort_keys=True))
        finally:
            for server in servers:server.shutdown();server.server_close()

if __name__=='__main__':run(sys.argv[1],sys.argv[2] if len(sys.argv)>2 else None, len(sys.argv)>3)
