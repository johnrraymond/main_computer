from http.server import BaseHTTPRequestHandler,HTTPServer
import sys
class H(BaseHTTPRequestHandler):
 def do_GET(self):
  self.send_response(200); self.send_header('Content-Type','text/html'); self.end_headers(); self.wfile.write(('<html><title>Fixture</title><button id="go" onclick="localStorage.setItem(\'fixture\',\''+sys.argv[1]+'\');document.getElementById(\'out\').textContent=\''+sys.argv[1]+'\'">go</button><div id="out"></div></html>').encode())
HTTPServer(('0.0.0.0',8000),H).serve_forever()
