import json,sys
from http.server import BaseHTTPRequestHandler,HTTPServer
nonce=sys.argv[1]
calls=0
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path!='/count': self.send_error(404); return
        out=json.dumps({'calls':calls}).encode()
        self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(out))); self.end_headers(); self.wfile.write(out)
    def do_POST(self):
        global calls
        calls+=1
        try:
            b=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            assert self.path=='/v1/chat/completions' and b['model']=='fixture' and b['messages'][-1]['content']=='test'
            assert self.headers['Authorization']=='Bearer fixture-only'
        except (AssertionError,KeyError,ValueError): self.send_error(400); return
        out=json.dumps({'id':'bc','object':'chat.completion','created':1,'model':'fixture','choices':[{'index':0,'message':{'role':'assistant','content':nonce},'finish_reason':'stop'}],'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2}}).encode()
        self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(out))); self.end_headers(); self.wfile.write(out)
    def log_message(self,*args): pass
HTTPServer(('0.0.0.0',8000),Handler).serve_forever()
