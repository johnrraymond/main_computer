import sys
from http.server import BaseHTTPRequestHandler,HTTPServer
nonce=sys.argv[1]
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path!='/': self.send_error(404); return
        body=f'<html><main id="source">quasar astronomy {nonce}</main></html>'.encode()
        self.send_response(200); self.send_header('Content-Type','text/html'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
HTTPServer(('0.0.0.0',8000),Handler).serve_forever()
