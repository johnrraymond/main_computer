from http.server import BaseHTTPRequestHandler,HTTPServer
from urllib.parse import urlparse,parse_qs
import json,sys
nonce=sys.argv[1]; calls=[]
class H(BaseHTTPRequestHandler):
 def do_GET(self):
  path=urlparse(self.path); q=parse_qs(path.query).get('q',[''])[0]; status=200
  if path.path=='/calls': body=calls
  elif path.path=='/search': calls.append(['search',q]); body={'results':[{'title':'fixture '+nonce,'url':'http://source:8000/document','content':q}]}
  elif path.path=='/fail': calls.append(['fail',q]); status=503; body={}
  else: status=404; body={}
  self.send_response(status); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(json.dumps(body).encode())
HTTPServer(('0.0.0.0',8000),H).serve_forever()
