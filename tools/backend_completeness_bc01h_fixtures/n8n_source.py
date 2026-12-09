from http.server import HTTPServer,BaseHTTPRequestHandler
import json,sys
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  if self.path!='/fixture': self.send_error(404); return
  self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(json.dumps({'nonce':sys.argv[1],'factor':7}).encode())
HTTPServer(('0.0.0.0',8000),Handler).serve_forever()
