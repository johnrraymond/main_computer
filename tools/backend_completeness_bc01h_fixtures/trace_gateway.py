from http.server import BaseHTTPRequestHandler,HTTPServer
import urllib.request,sys,hmac
secret=sys.argv[1]
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  if not hmac.compare_digest(self.headers.get('Authorization',''),'Bearer '+secret): self.send_error(403); return
  if not self.path.startswith('/api/traces/'): self.send_error(404); return
  with urllib.request.urlopen('http://jaeger:16686'+self.path,timeout=10) as r: data=r.read(); self.send_response(r.status); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(data)
HTTPServer(('0.0.0.0',8000),Handler).serve_forever()
