"""Incumbent-aligned Directus test; offline contract checks, not live evidence."""
import ast
import io
import json
import urllib.error
import urllib.request
import pytest
from tools import backend_completeness_bc01h as h
from tools import backend_completeness_bc01d as d
from tools import backend_completeness as bc

class Lab:
    pw='synthetic-password'; nonce='synthetic-nonce'
    def __init__(self): self.events=[]; self.services=[]
    def image(self,k):
        assert k=='directus'; return 'image'
    def volume(self,k): return 'disposable-'+k
    def py(self,code,**kw): self.events.append(('prepare',kw))
    def service(self,k,img,**kw):
        self.events.append(('start',k)); self.services.append(kw)
    def wait(self,fn,*a): fn()
    def check(self,code,args,**kw): self.events.append(('check',args[0]))
    def remove(self,k): self.events.append(('remove',k))

def test_incumbent_profile_and_recreation():
    lab=Lab(); stages=[]
    def step(k,fn): stages.append(k); fn()
    h.directus(lab,step)
    assert h.IMAGES['directus']==d.IMAGES['directus']=='directus/directus:11.5.1'
    assert stages==list(h.CASES['directus'][1])
    assert len(lab.services)==2 and lab.services[0]==lab.services[1]
    env=lab.services[0]['env']; mounts=lab.services[0]['mounts']
    assert env['DB_CLIENT']=='sqlite3' and env['DB_FILENAME']=='/directus/database/data.db'
    assert env['STORAGE_LOCATIONS']=='local' and env['STORAGE_LOCAL_ROOT']=='/directus/uploads'
    assert not {'DB_HOST','DB_PORT','DB_DATABASE','DB_PASSWORD'} & env.keys()
    assert mounts==['disposable-db:/directus/database','disposable-uploads:/directus/uploads']
    assert lab.events[-4:]==[('remove','directus'),('start','directus'),('check','ready'),('check','restart_read')]
    assert sum(e[0]=='prepare' for e in lab.events)==1
    assert sum(e==('check','collection_create') for e in lab.events)==1

def functions(*names,**ns):
    tree=ast.parse(h.fixture('directus.py'))
    body=[x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name in names]
    exec(compile(ast.Module(body=body,type_ignores=[]),'directus','exec'),ns)
    return ns

@pytest.mark.parametrize('code',[401,403])
def test_expected_denial_does_not_require_json(monkeypatch,code):
    def reject(request,**kw):
        raise urllib.error.HTTPError(request.full_url,code,'denied',{},io.BytesIO(b'not JSON'))
    monkeypatch.setattr(urllib.request,'urlopen',reject)
    req=functions('req',u=urllib.request,urllib=__import__('urllib'),json=json,base='http://directus:8055')['req']
    assert req('/items/bc_fixture/1','PATCH',{'value':'forbidden'},expected=(401,403)) is None
    with pytest.raises(AssertionError): req('/items/bc_fixture/1')

def test_success_cannot_be_mistaken_for_denial(monkeypatch):
    class Response(io.BytesIO): status=200
    monkeypatch.setattr(urllib.request,'urlopen',lambda *a,**kw:Response(b'{"data":{}}'))
    req=functions('req',u=urllib.request,urllib=__import__('urllib'),json=json,base='http://directus:8055')['req']
    with pytest.raises(AssertionError): req('/items/bc_fixture/1','PATCH',{'value':'forbidden'},expected=(401,403))

def test_reader_must_not_receive_secret():
    f=functions('verify_reader',req=lambda *a,**kw:{'value':'nonce','secret':'hidden'},item=lambda:'/items/bc_fixture/1',reader=lambda:'reader',nonce='nonce')['verify_reader']
    with pytest.raises(AssertionError): f()

def test_admin_proves_original_secret_and_value():
    f=functions('verify_admin',req=lambda *a,**kw:{'value':'nonce','secret':'changed'},item=lambda:'/items/bc_fixture/1',admin=lambda:'admin',nonce='nonce')['verify_admin']
    with pytest.raises(AssertionError): f()

def test_recreated_service_readiness_failure_stops_before_read():
    lab=Lab(); check=lab.check
    def fail(code,args,**kw):
        if args[0]=='ready' and len(lab.services)==2: raise bc.Failed('docker run exit 1')
        check(code,args,**kw)
    lab.check=fail
    with pytest.raises(bc.Failed): h.directus(lab,lambda k,fn:fn())
    assert ('check','restart_read') not in lab.events
