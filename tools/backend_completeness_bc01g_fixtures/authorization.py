"""Trusted HTTP gateway: validate scoped Bao token before any broker publication."""
import os
import urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer

nonce=os.environ['BC_NONCE']
password=os.environ['BC_NATS_PASSWORD']

class Gateway(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def answer(self,status,body):
        raw=json.dumps(body).encode()
        self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self):
        if self.path=='/health': self.answer(200,{'ready':True})
        else: self.answer(404,{})
    def do_POST(self):
        if self.path!='/execute': return self.answer(404,{})
        token=self.headers.get('X-Fixture-Token','')
        if not token: return self.answer(403,{'accepted':False})
        try:
            req=urllib.request.Request('http://bao:8200/v1/secret/data/bc_command',headers={'X-Vault-Token':token})
            with urllib.request.urlopen(req,timeout=8) as response:
                if response.status!=200: return self.answer(503,{'accepted':False})
                grant=json.load(response)['data']['data']
        except urllib.error.HTTPError as exc:
            return self.answer(403 if exc.code==403 else 503,{'accepted':False})
        except Exception: return self.answer(503,{'accepted':False})
        if grant!={'scope':'execute','nonce':nonce}: return self.answer(403,{'accepted':False})
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=1024: return self.answer(400,{'accepted':False})
            body=json.loads(self.rfile.read(size))
            if set(body)!={'id','value'} or not isinstance(body['id'],str) or not body['id'].startswith(nonce) or type(body['value']) is not int:
                return self.answer(400,{'accepted':False})
            c=NATS('nats',password)
            try: ack=c.request('bc.command',json.dumps(body).encode())
            finally: c.close()
            assert ack['stream']=='BC'
            self.answer(202,{'accepted':True,'seq':ack['seq']})
        except Exception: self.answer(503,{'accepted':False})

HTTPServer(('0.0.0.0',8000),Gateway).serve_forever()
