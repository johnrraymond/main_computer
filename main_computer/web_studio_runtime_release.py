"""Bounded private runtime delivery over the canonical website Compose transport.

Only explicitly declared source files are admitted. No host paths, additional
credentials, persistent volumes, shell commands or public runtime ports.
"""
import base64
import hashlib
import json
import re
import zlib
from pathlib import Path
from deploy.coolify import remote_site_release as protocol
from main_computer.web_studio_runtime import builder, record, composition_config, require, PACKAGED_RUNTIME, PACKAGED_PENDING

NAMES = {'fastapi':'runtime-fastapi','node-express':'runtime-node','worker':'runtime-worker'}
IMAGES = {'fastapi':'python:3.12-slim','node-express':'node:22-alpine','worker':'python:3.12-slim'}
MAX_SOURCE = 128 * 1024
MAX_SOURCE_FILES = 64

# The worker signals readiness after its own initialization (or completes a
# one-shot job successfully). No successful process exit is inferred for APIs.
PY_START = r'''
import base64, hashlib, http.server, json, os, pathlib, signal, socket, subprocess, sys, tempfile, threading, zlib
b=json.loads(zlib.decompress(base64.b64decode(''.join(sys.argv[1:]))))
assert hashlib.sha256(json.dumps(b['files'],sort_keys=True,separators=(',',':')).encode()).hexdigest()==b['witness']['source_digest']
root=pathlib.Path(tempfile.mkdtemp(prefix='ws-runtime-'))
for name, value in b['files'].items():
    p=root/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(base64.b64decode(value))
entry=root/b['entry']; ready=root/'worker-ready'; env=dict(os.environ,MC_RUNTIME_READY_FILE=str(ready),MC_RUNTIME_RECEIPT=b['receipt'])
if b['kind']=='fastapi':
    subprocess.run([sys.executable,'-m','pip','install','--no-cache-dir','--disable-pip-version-check','fastapi==0.115.12','uvicorn==0.34.2'],check=True)
    args=[sys.executable,'-m','uvicorn',entry.stem+':app','--host','0.0.0.0','--port','8080']
else:args=[sys.executable,str(entry)]
p=subprocess.Popen(args,cwd=entry.parent,env=env)
def stop(*_):
    if p.poll() is None:
        p.terminate()
        try:p.wait(timeout=5)
        except subprocess.TimeoutExpired:p.kill();p.wait()
    sys.exit(0)
signal.signal(signal.SIGTERM,stop)
def healthy():
    code=p.poll()
    if b['kind']=='worker':
        return code==0 or (code is None and ready.is_file() and ready.read_bytes()==b['receipt'].encode())
    if code is not None:return False
    try:
        with socket.create_connection(('127.0.0.1',8080),timeout=1):return True
    except OSError:return False
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        good=self.path=='/ready' and healthy(); data=json.dumps(b['witness'] if good else {'ok':False}).encode()
        self.send_response(200 if good else 503);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    def log_message(self,*args):pass
server=http.server.ThreadingHTTPServer(('0.0.0.0',8081),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
code=p.wait()
if b['kind']=='worker' and code==0:
    threading.Event().wait()
else:sys.exit(code or 1)
'''
NODE_START = r'''
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),zlib=require('node:zlib'),cp=require('node:child_process'),net=require('node:net'),http=require('node:http');
const b=JSON.parse(zlib.inflateSync(Buffer.from(process.argv.slice(1).join(''),'base64')));
const ordered=Object.fromEntries(Object.keys(b.files).sort().map(k=>[k,b.files[k]]));
if(require('node:crypto').createHash('sha256').update(JSON.stringify(ordered)).digest('hex')!==b.witness.source_digest)process.exit(1);
const root=fs.mkdtempSync(path.join(os.tmpdir(),'ws-runtime-'));
for(const [name,value] of Object.entries(b.files)){const p=path.join(root,name);fs.mkdirSync(path.dirname(p),{recursive:true});fs.writeFileSync(p,Buffer.from(value,'base64'));}
cp.execFileSync('npm',['install','--no-audit','--no-fund','--ignore-scripts','--save-exact','express@5.1.0'],{cwd:root,stdio:'inherit'});
const entry=path.join(root,b.entry), child=cp.spawn(process.execPath,[entry],{cwd:path.dirname(entry),stdio:'inherit'});
let stopping=false;process.on('SIGTERM',()=>{stopping=true;child.kill('SIGTERM');setTimeout(()=>process.exit(0),5000).unref();});
child.on('error',()=>process.exit(1));child.on('exit',code=>process.exit(stopping?0:code||1));
http.createServer((req,res)=>{let done=false;function finish(ok){if(done)return;done=true;const data=JSON.stringify(ok?b.witness:{ok:false});res.writeHead(ok?200:503,{'Content-Type':'application/json','Content-Length':Buffer.byteLength(data)});res.end(data);}
if(req.url!='/ready'){finish(false);return;}const s=net.connect(8080,'127.0.0.1');s.setTimeout(1000);s.on('connect',()=>{s.destroy();finish(true);});s.on('error',()=>finish(false));s.on('timeout',()=>{s.destroy();finish(false);});}).listen(8081,'0.0.0.0');
'''

# This code runs only inside the web container; it has no backend source.
# Static and CMS requests continue to use the established site handler.
GATEWAY = r'''
import http.client, json, re
from urllib.parse import urlsplit
from http import HTTPStatus
LIMIT=1024*1024
HOP={'connection','proxy-connection','keep-alive','transfer-encoding','te','trailer','upgrade','proxy-authenticate','proxy-authorization','host','content-length','expect'}
def blocked(headers):
    return HOP | {v.strip().lower() for k,x in headers if k.lower()=='connection' for v in x.split(',')}
def attach(app, composition, receipt, *, ready_override=None, admitted=None):
    routes=[]
    for row in composition['runtimes']:
        for r in row['routes']:
            pattern='/'.join('[A-Za-z0-9_-][A-Za-z0-9_.-]*' if x.startswith('{') else re.escape(x) for x in r['path'].split('/'))
            request_limit=response_limit=LIMIT
            if row['runtime']=='great-library':
                if (row['service']!='runtime-great-library' or not r['path'].startswith('/api/v1/')
                        or r['path'].startswith('/api/v1/operator/')
                        or (r['method']!='GET' and (r['path'].startswith('/api/v1/culturecoin/') or r['path'].endswith('/offering')))):
                    raise ValueError('Unadmitted Great Library gateway route')
                if (r['method'],r['path'])==('POST','/api/v1/publications/{pid}/editions'):request_limit=12*LIMIT
                if r['method']=='GET' and r['path'] in ('/api/v1/editions/{eid}/assets/{role}','/api/v1/editions/{eid}/content'):response_limit=8*LIMIT
            routes.append((r['method'],re.compile(pattern),row['service'],request_limit,response_limit))
    expected={r['service']:{'receipt':receipt,'runtime':r['runtime'],'source_digest':r['source_digest']} for r in composition['runtimes']}
    admitted = admitted or (lambda: app.read_remote_release() is not None)
    def ready(service):
        if ready_override is not None:return ready_override(service)
        conn=http.client.HTTPConnection(service,8081,timeout=3)
        try:
            conn.request('GET','/ready');response=conn.getresponse();data=response.read(4097)
            return response.status==200 and len(data)<=4096 and json.loads(data)==expected[service]
        except (OSError,ValueError,http.client.HTTPException):return False
        finally:conn.close()
    class Handler(app.SiteServerHandler):
        def do_GET(self):self.dispatch('GET')
        def do_HEAD(self):self.dispatch('HEAD')
        def do_POST(self):self.dispatch('POST')
        def do_PUT(self):self.dispatch('PUT')
        def do_PATCH(self):self.dispatch('PATCH')
        def do_DELETE(self):self.dispatch('DELETE')
        def do_OPTIONS(self):self.dispatch('OPTIONS')
        def error(self,code):
            self.close_connection=True
            self._send_json({'ok':False},HTTPStatus(code))
        def dispatch(self,method):
            parsed=urlsplit(self.path);path=parsed.path
            if parsed.scheme or parsed.netloc or parsed.fragment or not path.startswith('/') or any(ord(x)<32 for x in self.path):return self.error(400)
            if path=='/api/site/runtime-composition' and method=='GET':
                if not admitted():return self.error(503)
                if not all(ready(service) for service in expected):return self.error(503)
                return self._send_json({'receipt':receipt,'digest':composition['digest'],'runtimes':expected})
            matches=[(service,request_limit,response_limit) for verb,pattern,service,request_limit,response_limit in routes if (method==verb or method=='HEAD' and verb=='GET') and pattern.fullmatch(path)]
            if not matches:
                if any(row['runtime']=='great-library' for row in composition['runtimes']) and (path=='/api/v1' or path.startswith('/api/v1/')):return self.error(404)
                if method=='GET':return super().do_GET()
                return self.error(404)
            if len(matches)!=1 or not admitted() or not ready(matches[0][0]):return self.error(503)
            service,request_limit,response_limit=matches[0]
            if self.headers.get('Transfer-Encoding') or self.headers.get('Expect'):return self.error(400)
            lengths=self.headers.get_all('Content-Length',[])
            if len(lengths)>1 or lengths and (len(lengths[0])>10 or not lengths[0].isascii() or not lengths[0].isdigit()):return self.error(400)
            length=int(lengths[0]) if lengths else 0
            if length>request_limit:return self.error(413)
            conn=http.client.HTTPConnection(service,8080,timeout=10)
            try:
                self.connection.settimeout(10)
                body=self.rfile.read(length) if length else None
                if length and len(body)!=length:return self.error(400)
                pairs=self.headers.items();skip=blocked(pairs)|{'forwarded','x-forwarded-for','x-forwarded-host','x-forwarded-proto'}
                headers={k:v for k,v in pairs if k.lower() not in skip}
                conn.request(method,self.path,body=body,headers=headers);response=conn.getresponse();data=response.read(response_limit+1)
                if len(data)>response_limit:return self.error(502)
                pairs=response.getheaders();skip=blocked(pairs)
                self.send_response(response.status)
                for k,v in pairs:
                    if k.lower() not in skip:self.send_header(k,v)
                size=response.getheader('Content-Length') if method=='HEAD' else None
                self.send_header('Content-Length',size if size and size.isascii() and size.isdigit() else str(len(data)));self.end_headers()
                if method!='HEAD':self.wfile.write(data)
            except (OSError,ValueError,http.client.HTTPException):self.error(502)
            finally:conn.close()
    app.SiteServerHandler=Handler
'''


def sha(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def capture(project):
    raw=record(builder(project).get('backend'))
    if 'runtimes' not in raw:return None,{}
    rows=composition_config(raw)['runtimes']
    if not rows:return None,{}
    require(not any(row['runtime']==PACKAGED_RUNTIME for row in rows), PACKAGED_PENDING)
    packages={};evidence=[];total=0;count=0
    for row in sorted(rows,key=lambda r:r['runtime']):
        kind=row['runtime'];suffix='.js' if kind=='node-express' else '.py'
        names=sorted({row['entry'],*(r['source'] for r in row['routes'])})
        files={}
        require(kind!='fastapi' or re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*\.py',Path(row['entry']).name),'FastAPI entry must be an importable Python module')
        require(all(r['path'].startswith('/api/') for r in row['routes']),'Executable composition routes must be under /api/')
        for name in names:
            require(Path(name).suffix==suffix and all(protocol.SEGMENT.fullmatch(p) and not p.endswith('.') and not protocol.PRIVATE.search(p) for p in name.split('/')),'Unsupported or sensitive backend source path')
            p=project.path/name
            require(p.is_file() and not p.is_symlink() and not getattr(p,'is_junction',lambda:False)() and p.resolve()==p.absolute() and p.stat().st_nlink==1,'Declared backend source missing or indirect')
            count+=1;require(count<=MAX_SOURCE_FILES and p.stat().st_size<=MAX_SOURCE-total,'Private backend source budget exceeded')
            with p.open('rb') as f:data=f.read(MAX_SOURCE-total+1)
            total+=len(data);require(total<=MAX_SOURCE,'Private backend source budget exceeded')
            try:data.decode('utf-8')
            except UnicodeError:raise ValueError('Backend source must be UTF-8') from None
            require(b'\x00' not in data,'Invalid backend source')
            files[name]=base64.b64encode(data).decode('ascii')
        ev={**row,'service':NAMES[kind],'source_digest':sha(files)}
        evidence.append(ev);packages[kind]=files
    recipe=sha([PY_START,NODE_START,GATEWAY,IMAGES])
    result={'runtimes':evidence,'recipe':recipe};result['digest']=sha(result)
    return result,packages


def services(evidence,packages,owner,receipt,*,chunk,max_inline,label):
    result={}
    for row in evidence['runtimes']:
        kind=row['runtime'];files=packages[kind]
        require(sha(files)==row['source_digest'],'Private backend source changed')
        witness={'receipt':receipt,'runtime':kind,'source_digest':row['source_digest']}
        bundle={'kind':kind,'entry':row['entry'],'files':files,'receipt':receipt,'witness':witness}
        packed=base64.b64encode(zlib.compress(json.dumps(bundle,separators=(',',':')).encode(),9)).decode('ascii')
        command=(['node','-e',NODE_START] if kind=='node-express' else ['python','-B','-c',PY_START])+[packed[i:i+chunk] for i in range(0,len(packed),chunk)]
        require(all(len(x.encode())+1<=chunk+1 for x in command) and sum(len(x.encode())+1 for x in command)<=max_inline,'Runtime command budget exceeded')
        result[row['service']]={'image':IMAGES[kind],'command':command,'expose':['8081'] if kind=='worker' else ['8080','8081'],'labels':{label:owner},'restart':'unless-stopped','mem_limit':'384m','cpus':0.5,'cap_drop':['ALL'],'security_opt':['no-new-privileges:true']}
    return result


def names(target):
    return {r['service'] for r in (target.get('runtime_release') or {}).get('runtimes',[])}
