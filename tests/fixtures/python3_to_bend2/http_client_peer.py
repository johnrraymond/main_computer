"""Loopback-only native HTTP and verified HTTPS integration tests."""
import http.server
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import threading
class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def log_message(self,*_): pass
    def respond(self,status,body):
        self.send_response(status)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('X-Peer',str(self.client_address[1]))
        self.send_header('X-Tag','one')
        self.send_header('X-Tag','two')
        self.end_headers()
        self.wfile.write(body)
    def do_POST(self):
        assert self.path=='/echo'
        self.respond(201,self.rfile.read(int(self.headers['Content-Length'])))
    def do_GET(self):
        if self.path=='/chunk':
            self.send_response(200)
            self.send_header('Transfer-Encoding','chunked')
            self.end_headers()
            self.wfile.write(b'2\r\nab\r\n3\r\ncde\r\n0\r\n\r\n')
        elif self.path=='/error': self.respond(403,b'denied')
        else: self.respond(200,b'ok')
with tempfile.TemporaryDirectory() as directory:
    p=Path(directory)
    def cert(name):
        key,crt=p/(name+'.key'),p/(name+'.crt')
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost','-keyout',str(key),'-out',str(crt)],check=True,capture_output=True)
        return key,crt
    good,bad=cert('good'),cert('bad')
    servers=[]
    def serve(cert=None):
        srv=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler)
        srv.daemon_threads=True
        if cert:
            ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(str(cert[1]),str(cert[0]));srv.socket=ctx.wrap_socket(srv.socket,server_side=True)
        threading.Thread(target=srv.serve_forever,daemon=True).start();servers.append(srv);return srv.server_port
    env={k:v for k,v in os.environ.items() if not k.lower().endswith('_proxy') and k not in ('SSL_CERT_DIR','MAIN_COMPUTER_HUB_PRIVATE_HTTPS_ROUTES','MAIN_COMPUTER_HUB_REQUIRE_PRIVATE_HTTPS_ROUTES')}
    env.update(HTTP_PORT=str(serve()),TLS_PORT=str(serve(good)),BAD_TLS_PORT=str(serve(bad)),SSL_CERT_FILE=str(good[1]))
    try:
        result=subprocess.run([sys.argv[1]],env=env,capture_output=True,text=True,timeout=15)
        if result.returncode: raise RuntimeError(f'{result.returncode}: {result.stdout}\n{result.stderr}')
        print(result.stdout.strip())
    finally:
        for server in servers:server.shutdown();server.server_close()
