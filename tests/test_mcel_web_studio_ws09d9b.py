"""WS09D9B: canonical composed publication, private code and actual routed execution.

Docker acceptance doubles the controller and HTTPS edge only. The exact admitted
Compose command runs in isolated local containers, not a parallel fixture builder.
"""
import base64
import http.client
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import types
import uuid
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from main_computer import web_studio_runtime_release as release
from main_computer import web_studio_coolify as api, web_studio_remote_release as remote
from main_computer import website_project_manifest as w
from main_computer.website_mutation_authority import atomic_bytes
from deploy.coolify import remote_site_release as protocol
from test_mcel_web_studio_ws09d3 import ROOT, SITE, CONFIG, BINDING, repo, op, ok, publish, create_via_mcel
from test_mcel_web_studio_ws05 import ok as configure, inspect
from test_mcel_web_studio_ws09d9 import declaration
from test_mcel_web_studio_ws09d7a import IsolatedDestination
from test_mcel_web_studio_ws09d7d import LocalDocker


def save_source(root, nonce, config=None):
    config=config or declaration()
    project=w.load_website_project(root,SITE)
    paths={r['runtime']:r['entry'] for r in config['runtimes']}
    sources={
        'fastapi':'''from fastapi import FastAPI, Request
app=FastAPI()
@app.get('/api/python/health')
def health():return {'runtime':'fastapi','nonce':'''+repr(nonce)+'''}
@app.post('/api/python/echo')
async def echo(req:Request):return {'echo':await req.json()}
@app.get('/api/python/item/{item}')
def item(item:str):return {'item':item}
@app.get('/api/python/undeclared')
def hidden():return {'private':True}
''',
        'node-express':'''const express=require('express');const app=express();app.use(express.json());
app.get('/api/node/health',(_req,res)=>res.json({runtime:'node-express',nonce:'''+json.dumps(nonce)+'''}));
app.post('/api/node/echo',(req,res)=>res.json({echo:req.body}));
app.get('/api/node/undeclared',(_req,res)=>res.json({private:true}));
app.listen(8080,'0.0.0.0');
''',
        'worker':'''import json,time,urllib.request
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
for kind,host in [('fastapi','runtime-fastapi'),('node-express','runtime-node')]:
 path='/api/python/health' if kind=='fastapi' else '/api/node/health'
 deadline=time.monotonic()+150
 while True:
  try:
   with opener.open('http://'+host+':8080'+path,timeout=3) as r:
    assert json.load(r)=={'runtime':kind,'nonce':'''+repr(nonce)+'''}
   break
  except OSError:
   if time.monotonic()>=deadline:raise
   time.sleep(1)
print('WS09D9B_WORKER_COMPLETED',flush=True)
'''}
    for kind,path in paths.items():
        p=project.path/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(sources[kind],encoding='utf-8')
    return project


def full_declaration():
    config=declaration()
    for row in config['runtimes']:
        kind=row['runtime']
        if kind=='worker':continue
        base=row['base_path'];row['routes'].append({'method':'POST','path':base+'/echo','name':'Echo','source':row['entry']})
        if kind=='fastapi':row['routes'].append({'method':'GET','path':base+'/item/{item}','name':'Item','source':row['entry']})
    return config


def unpack(command,kind):
    index=3 if kind=='node-express' else 4
    return json.loads(zlib.decompress(base64.b64decode(''.join(command[index:]))))


@pytest.mark.parametrize('mask',range(8))
def test_canonical_service_combinations(repo,mask):
    root,client=repo;config=full_declaration();config['runtimes']=[r for i,r in enumerate(config['runtimes']) if mask&(1<<i)]
    project=save_source(root,'first',config);configure(root,'configure-backend',config=json.dumps(config))
    plan=ok(root,'plan',lane='remote-prod');target=plan['target'];files,_=remote.capture(root,w.load_website_project(root,SITE))
    # Use the target's actual captured bytes (CMS/site manifest normalization).
    _,target,files=api.target(root,w.load_website_project(root,SITE),CONFIG)
    spec=api.spec(root,target,files,'a'*32,'b'*32)
    wanted={release.NAMES[r['runtime']] for r in config['runtimes']}
    assert set(spec['services'])=={'web'}|wanted
    assert api.payload(target,spec)['urls']==[{'name':'web','url':CONFIG['domain'].rstrip('/')+':8080'}]
    assert all(not name.startswith('backend/') for name in files)
    web=unpack(spec['services']['web']['command'],'web')
    assert all(not name.startswith('backend/') for name in protocol.unpack(base64.b64decode(web['archive']),target['artifact_digest']))
    for row in config['runtimes']:
        kind=row['runtime'];service=spec['services'][release.NAMES[kind]];bundle=unpack(service['command'],kind)
        assert not {'ports','volumes','privileged','network_mode'}&set(service)
        assert base64.b64decode(bundle['files'][row['entry']])==(project.path/row['entry']).read_bytes()
        assert release.sha(bundle['files'])==bundle['witness']['source_digest']
        assert bundle['witness']['receipt']=='b'*32
        assert row['entry'] not in web.get('archive','')  # no private source in public archive
    assert not client.calls
    evidence=inspect(root)['runtime_composition'];assert not evidence['publication_blocked']
    if wanted:assert evidence['execution']=='remote_admission_required'


def test_private_source_change_invalidates_plan(repo):
    root,client=repo;config=full_declaration();project=save_source(root,'one',config)
    configure(root,'configure-backend',config=json.dumps(config))
    first=ok(root,'plan',lane='remote-prod');save_source(root,'two',config)
    code,result=op(root,'publish',lane='remote-prod',plan_id=first['plan_id'],confirm=True)
    assert code==400 and not client.calls,result
    (project.path/config['runtimes'][0]['entry']).unlink()
    assert op(root,'plan',lane='remote-prod')[0]==400 and not client.calls


def test_runtime_verification_requires_all_witnesses(repo,monkeypatch):
    root,client=repo;config=full_declaration();save_source(root,'one',config);configure(root,'configure-backend',config=json.dumps(config))
    _,target,files=api.target(root,w.load_website_project(root,SITE),CONFIG)
    receipt='b'*32;composition=target['runtime_release'];witnesses={r['service']:{'receipt':receipt,'runtime':r['runtime'],'source_digest':r['source_digest']} for r in composition['runtimes']}
    payload={'receipt':receipt,'digest':composition['digest'],'runtimes':witnesses}
    def read(url,path,limit,**kwargs):
        if path.startswith('/api/site/status?'):return json.dumps({'ok':True,'site_id':SITE,'site_lane':'production','runtime_sha256':target['runtime_sha256'],'remote_release':{'receipt':receipt,'digest':target['artifact_digest']}}).encode()
        if path.startswith('/api/site/runtime-composition?'):return json.dumps(payload).encode()
        assert path.startswith('/?');return files['index.html']
    # The base fixture doubles verify_public; restore the real function here.
    monkeypatch.undo()
    monkeypatch.setattr(remote,'https_read',read)
    assert remote.verify_public(target,receipt)
    missing=witnesses.pop('runtime-worker')
    with pytest.raises(ValueError,match='readiness'):remote.verify_public(target,receipt)
    witnesses['runtime-worker']=missing|{'receipt':'c'*32}
    with pytest.raises(ValueError,match='readiness'):remote.verify_public(target,receipt)


def test_existing_runtime_topology_requires_new_plan(repo):
    root,client=repo;assert publish(root)['verified'];before=client.calls[:]
    config=full_declaration();save_source(root,'one',config);configure(root,'configure-backend',config=json.dumps(config))
    status,result=op(root,'plan',lane='remote-prod');assert status==200,result
    transition=result['target']['runtime_topology']
    assert transition['before']==[] and transition['after']==sorted(release.NAMES.values()) and transition['retired']==[]
    assert client.calls==before


def test_gateway_real_http_routing():
    # Exercise the actual gateway's dispatch using local ephemeral HTTP ports.
    # The stand-ins here verify transport and refusal, not FastAPI/Express.
    receipt='b'*32;rows=full_declaration()['runtimes'];rows=[r|{'service':release.NAMES[r['runtime']],'source_digest':'a'*64} for r in rows]
    composition={'runtimes':rows,'digest':'d'*64};servers=[];threads=[];ports={};witness={'receipt':receipt}
    def server(handler):
        s=ThreadingHTTPServer(('127.0.0.1',0),handler);t=threading.Thread(target=s.serve_forever,daemon=True);t.start();servers.append(s);threads.append(t);return s.server_port
    def send(h,code,value):
        data=json.dumps(value).encode();h.send_response(code);h.send_header('Content-Type','application/json');h.send_header('Content-Length',str(len(data)));h.end_headers();h.wfile.write(data)
    class Backend(BaseHTTPRequestHandler):
        def do_GET(self):send(self,200,{'path':self.path})
        def do_POST(self):send(self,200,{'body':json.loads(self.rfile.read(int(self.headers['Content-Length'])))})
        def log_message(self,*_):pass
    class Witness(BaseHTTPRequestHandler):
        def do_GET(self):send(self,200,{'receipt':witness['receipt'],'runtime':'fastapi','source_digest':'a'*64})
        def log_message(self,*_):pass
    class Web(BaseHTTPRequestHandler):
        def _send_json(self,payload,code=200):send(self,code,payload)
        def do_GET(self):send(self,404,{'static':True})
        def log_message(self,*_):pass
    app=types.SimpleNamespace(SiteServerHandler=Web,read_remote_release=lambda:{'ready':True})
    ctx={};exec(compile(release.GATEWAY,'<gateway>','exec'),ctx)
    try:
        ports[('runtime-fastapi',8080)]=server(Backend);ports[('runtime-fastapi',8081)]=server(Witness)
        ctx['http']=types.SimpleNamespace(client=types.SimpleNamespace(HTTPConnection=lambda host,port,timeout:http.client.HTTPConnection('127.0.0.1',ports[(host,port)],timeout=timeout),HTTPException=http.client.HTTPException))
        ctx['attach'](app,composition,receipt);port=server(app.SiteServerHandler)
        def request(method,path,body=None):
            c=http.client.HTTPConnection('127.0.0.1',port,timeout=5)
            try:c.request(method,path,body=body,headers={'Content-Type':'application/json'});r=c.getresponse();return r.status,json.loads(r.read())
            finally:c.close()
        assert request('GET','/api/python/item/42?x=1')==(200,{'path':'/api/python/item/42?x=1'})
        assert request('POST','/api/python/echo',b'{"a":1}')==(200,{'body':{'a':1}})
        assert request('GET','/api/python/undeclared')[0]==404
        assert request('GET','/backend/python/app.py')[0]==404
        witness['receipt']='c'*32
        assert request('GET','/api/python/health')[0]==503
    finally:
        for s in servers:s.shutdown();s.server_close()
        for t in threads:t.join(timeout=5)


class ComposedDestination(IsolatedDestination):
    def __init__(self,root,config,run_id):
        super().__init__(root,config,run_id);self.project='ws09d9b-'+run_id;self.d=LocalDocker()
    def docker(self,*args,timeout=120):return self.d.compose(self.project,self.compose,*args,timeout=timeout)
    def request(self,method,path,body=None):
        result=super().request(method,path,body)
        if method=='PATCH' or method=='POST' and path=='/services':
            spec=api.saved_spec(self.item)
            self.item['applications']=[{'name':name,'fqdn':self.config['domain'] if name=='web' else '', 'status':'exited'} for name in spec['services']]
        return result
    def start(self):
        spec=api.saved_spec(self.item);assert set(spec)=={'services'} and set(spec['services'])=={'web',*release.NAMES.values()}
        assert all(not {'ports','volumes','privileged','network_mode','build'}&set(s) for s in spec['services'].values())
        # Preserve delivered commands, images, network topology and constraints.
        # No host ports, no mounts; outbound access is needed for pinned deps.
        self.compose.write_text(json.dumps(spec),encoding='utf-8');self.started=True
        self.docker('up','-d','--force-recreate','--no-build',timeout=300)
        deadline=time.monotonic()+240
        while True:
            try:
                if self.http('/api/site/runtime-composition',128*1024)[0]==200:break
            except (AssertionError,RuntimeError):pass
            assert time.monotonic()<deadline,'Composed release never became ready'
            time.sleep(2)
        self.item['status']='running:unknown:excluded'
        for row in self.item['applications']:row['status']=self.item['status']
    def http_request(self,method,path,body):
        script='''import http.client,sys
c=http.client.HTTPConnection('127.0.0.1',8080,timeout=15)
body=sys.argv[3].encode() if sys.argv[3] else None
headers={'Content-Type':'application/json'} if body is not None else {}
c.request(sys.argv[1],sys.argv[2],body=body,headers=headers);r=c.getresponse();sys.stdout.buffer.write(str(r.status).encode()+b'\\n'+r.read(1048577));c.close()'''
        raw=self.docker('exec','-T','web','python','-c',script,method,path,
                        '' if body is None else json.dumps(body),timeout=25)
        status,data=raw.split(b'\n',1)
        try:return int(status),json.loads(data)
        except ValueError as exc:
            raise AssertionError(f'{method} {path}: HTTP {status.decode()} returned non-JSON: {data[:512]!r}') from exc


def test_composed_client_request_body_contract():
    # Exercise the exact Docker-side request script against a real HTTP server.
    # GET must not synthesize a JSON null body; POST must preserve JSON bytes.
    class Echo(BaseHTTPRequestHandler):
        def reply(self):
            payload=self.rfile.read(int(self.headers.get('Content-Length','0')))
            data=json.dumps({'body':payload.decode(),'content_type':self.headers.get('Content-Type')}).encode()
            self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
        do_GET=do_POST=reply
        def log_message(self,*_):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Echo)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    def docker(*args,timeout):
        assert args[:5]==('exec','-T','web','python','-c')
        script=args[5].replace("'127.0.0.1',8080,",f"'127.0.0.1',{server.server_port},")
        return subprocess.check_output([sys.executable,'-c',script,*args[6:]],timeout=timeout)
    client=types.SimpleNamespace(docker=docker)
    try:
        assert ComposedDestination.http_request(client,'GET','/health',None)==(200,{'body':'','content_type':None})
        assert ComposedDestination.http_request(client,'POST','/echo',{'nonce':'test'})==(200,{'body':json.dumps({'nonce':'test'}),'content_type':'application/json'})
    finally:
        server.shutdown();server.server_close();thread.join(timeout=5)


@pytest.mark.skipif(os.environ.get('MCEL_WS09D9B_DOCKER')!='1',reason='Explicit opt-in composed publication to isolated local Docker')
def test_composed_publication_two_revisions(tmp_path,monkeypatch):
    run=uuid.uuid4().hex[:16];root=tmp_path/'repo';root.mkdir();create_via_mcel(root,SITE)
    for n in (w.SITE_RUNTIME_SOURCE,Path('deploy/coolify/remote_site_release.py')):
        p=root/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/n,p)
    cfg=CONFIG|{'domain':'https://ws09d9b-'+run+'.example.test/'};binding=BINDING|{'server_ip':'192.0.2.1'}
    client=ComposedDestination(root,cfg,run);folder=ROOT/'runtime/reports/web-studio/WS09D9B'/run;folder.mkdir(parents=True,exist_ok=False)
    report={'schema':'web-studio.ws09d9b.v1','status':'INCOMPLETE','transport':'MOCK_COOLIFY_LOCAL_DOCKER','releases':[]}
    def journal():atomic_bytes(folder/'report.json',(json.dumps(report,indent=2)+'\n').encode())
    def context(r,c):assert r==root and c==cfg;return client,binding.copy()
    def forbidden(*a,**k):pytest.fail('Real controller forbidden')
    monkeypatch.setattr(api,'context',context);monkeypatch.setattr(api,'Coolify',forbidden);monkeypatch.setattr(api,'registered_controller',forbidden);monkeypatch.setattr(remote,'https_read',client.read)
    journal();print('WS09D9B REPORT',folder/'report.json',flush=True)
    try:
        config=full_declaration();ok(root,'configure-target',config=json.dumps(cfg),confirm=True)
        for nonce in (run+'-one',run+'-two'):
            print('WS09D9B publish',nonce,flush=True)
            save_source(root,nonce,config)
            if not report['releases']:configure(root,'configure-backend',config=json.dumps(config))
            receipt=publish(root);assert receipt['verified'],receipt;assert receipt['resource_uuid']==client.rid
            for kind,base in (('fastapi','python'),('node-express','node')):
                assert client.http_request('GET','/api/'+base+'/health',None)==(200,{'runtime':kind,'nonce':nonce})
                assert client.http_request('POST','/api/'+base+'/echo',{'nonce':nonce})==(200,{'echo':{'nonce':nonce}})
                assert client.http('/api/'+base+'/undeclared',4096)[0]==404
            assert client.http_request('GET','/api/python/item/42',None)==(200,{'item':'42'})
            for row in config['runtimes']:assert client.http('/'+row['entry'],4096)[0]==404
            assert b'WS09D9B_WORKER_COMPLETED' in client.docker('logs','runtime-worker',timeout=30)
            report['releases'].append({'receipt':receipt['receipt_id'],'resource_uuid':receipt['resource_uuid'],'digest':receipt['target']['runtime_release']['digest']});journal()
        assert report['releases'][0]['digest']!=report['releases'][1]['digest']
        assert client.writes==[('POST','/services'),('POST','/services/'+client.rid+'/start'),('PATCH','/services/'+client.rid),('POST','/services/'+client.rid+'/restart?latest=false')]
        report['status']='PASS_COMPOSED_PUBLICATION';journal()
    except BaseException as exc:report.update(status='FAIL',error_type=type(exc).__name__);journal();raise
    finally:
        try:client.close();report['cleanup']='PASS'
        except Exception:report.update(status='FAIL_CLEANUP',cleanup='FAIL');journal();raise
        journal()
    print('WS09D9B',report['status'],flush=True)
