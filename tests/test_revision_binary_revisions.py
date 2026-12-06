import hashlib
from pathlib import Path
import pytest
from main_computer.revision_service.binaries import BinaryRevisions
from main_computer.revision_service import RevisionError
from main_computer.revision_service.official_binaries import OfficialBinaries

class MemoryRegistry:
    def __init__(self):self.objects={};self.calls=[]
    def put(self,n,r,f,p):
        self.calls.append(('put',f));self.objects.setdefault((n,r,f),Path(p).read_bytes())
    def get(self,n,r,f,p,maximum):
        self.calls.append(('get',f));data=self.objects[n,r,f];assert len(data)<=maximum;Path(p).write_bytes(data)

@pytest.fixture
def fixture(tmp_path):
    registry=MemoryRegistry();src=tmp_path/'input';src.write_bytes(b'abc');evidence=tmp_path/'proof';evidence.write_bytes(b'proof');svc=BinaryRevisions(tmp_path/'state',registry)
    OfficialBinaries(svc.root.parent).set_auto(False)
    return registry,src,evidence,svc

def publish(f):
    registry,src,evidence,svc=f
    return svc.publish('slh',src,'a'*40,evidence,'opaque')['revision']

def test_publish_fetch_select(fixture,tmp_path):
    reg,src,e,svc=fixture;r=publish(fixture)
    assert reg.calls==[('put','artifact.bin'),('get','artifact.bin'),('put','manifest.json'),('get','manifest.json')]
    assert publish(fixture)==r
    other=BinaryRevisions(tmp_path/'other',reg);OfficialBinaries(other.root.parent).set_auto(False);other.fetch('slh',r);other.select('slh',r)
    assert Path(other.selected('slh')['path']).read_bytes()==b'abc'
    assert other.selected('slh')['manifest']['evidence_sha256']==hashlib.sha256(b'proof').hexdigest()

def test_conflict_no_manifest(fixture):
    reg,src,e,svc=fixture;r=publish(fixture);reg.objects['slh',r,'artifact.bin']=b'bad';del reg.objects['slh',r,'manifest.json']
    with pytest.raises(RevisionError,match='SHA-256'):publish(fixture)
    assert ('slh',r,'manifest.json') not in reg.objects

def test_manifest_tampering(fixture,tmp_path):
    reg,src,e,svc=fixture;r=publish(fixture);reg.objects['slh',r,'manifest.json']=b'{}'
    with pytest.raises(RevisionError,match='pinned'):BinaryRevisions(tmp_path/'other',reg).fetch('slh',r)

def test_blob_tampering(fixture,tmp_path):
    reg,src,e,svc=fixture;r=publish(fixture);reg.objects['slh',r,'artifact.bin']=b'bad'
    with pytest.raises(RevisionError,match='SHA-256'):BinaryRevisions(tmp_path/'other',reg).fetch('slh',r)

def test_rollback_and_cache_tampering(fixture):
    reg,src,e,svc=fixture;r1=publish(fixture);src.write_bytes(b'def');r2=publish(fixture)
    assert r1!=r2;svc.select('slh',r2);svc.select('slh',r1)
    path=Path(svc.selected('slh')['path']);assert path.read_bytes()==b'abc';path.write_bytes(b'bad')
    with pytest.raises(RevisionError,match='SHA-256'):svc.selected('slh')

@pytest.mark.parametrize('name',['../bad','a/b','SLH','', 'a'*49])
def test_path_rejection(fixture,name):
    with pytest.raises(RevisionError):fixture[-1].fetch(name,'a'*64)

def test_elf_mismatch(fixture):
    reg,src,e,svc=fixture
    with pytest.raises(RevisionError,match='ELF64'):svc.publish('slh',src,'a'*40,e,'linux-x86_64')
    assert not reg.calls

def test_http_package_transport(tmp_path):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread
    from main_computer.revision_service.binaries import PackageTransport
    data={};calls=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_PUT(self):
            assert self.headers['Authorization']=='token test-token'
            raw=self.rfile.read(int(self.headers['Content-Length']));calls.append(('PUT',self.path))
            status=409 if self.path in data else 201
            data.setdefault(self.path,raw);self.send_response(status);self.end_headers()
        def do_GET(self):
            assert self.headers['Authorization']=='token test-token'
            calls.append(('GET',self.path));self.send_response(200 if self.path in data else 404);self.end_headers();self.wfile.write(data.get(self.path,b''))
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);t=Thread(target=server.serve_forever,daemon=True);t.start()
    class Incumbent:
        user='local';base='http://127.0.0.1:'+str(server.server_port)
        def identity(self):return {'login':'local','id':1}
        def auth(self):return 'token test-token'
    try:
        p=tmp_path/'source';p.write_bytes(b'data');e=tmp_path/'proof';e.write_bytes(b'proof');svc=BinaryRevisions(tmp_path/'state',PackageTransport(Incumbent()))
        OfficialBinaries(svc.root.parent).set_auto(False)
        rev=svc.publish('seh',p,'a'*40,e,'opaque')['revision'];assert svc.publish('seh',p,'a'*40,e,'opaque')['revision']==rev
        assert len(data)==2;assert all(path.startswith('/api/packages/local/generic/mc-binary-seh/'+rev+'/') for _,path in calls)
        remote=BinaryRevisions(tmp_path/'remote',PackageTransport(Incumbent()));assert Path(remote.fetch('seh',rev)['path']).read_bytes()==b'data'
    finally:server.shutdown();server.server_close();t.join()

def test_valid_elf_header(fixture):
    reg,src,e,svc=fixture;header=bytearray(64);header[:6]=b'\x7fELF\x02\x01';header[16:18]=(2).to_bytes(2,'little');header[18:20]=(62).to_bytes(2,'little');src.write_bytes(header)
    r=svc.publish('slh',src,'a'*40,e,'linux-x86_64')['revision'];assert svc.cached('slh',r)['manifest']['platform']=='linux-x86_64'
