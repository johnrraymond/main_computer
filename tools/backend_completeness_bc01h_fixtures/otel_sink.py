from http.server import BaseHTTPRequestHandler,HTTPServer
import pathlib,json
class Sink(BaseHTTPRequestHandler):
 def do_POST(self):
  raw=self.rfile.read(int(self.headers['Content-Length'])); body=json.loads(raw); name=self.path.rsplit('/',1)[-1]; assert name in ('traces','metrics'); p=pathlib.Path('/data/'+name+'.jsonl')
  with p.open('a') as f: f.write(json.dumps(body)+'\n')
  self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(b'{}')
HTTPServer(('0.0.0.0',8000),Sink).serve_forever()
