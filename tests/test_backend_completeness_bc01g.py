"""Composition contract tests, including negative fixture behavior; no Docker required."""
import ast
import io
import json
import runpy
import sys
import shutil
import subprocess
import urllib.error
from types import SimpleNamespace
import pytest
from tools import backend_completeness as bc
from tools import backend_completeness_bc01d as d
from tools import backend_completeness_bc01e as e
from tools import backend_completeness_bc01g as g


def test_catalog_all_seven_and_no_new_candidate_scope(tmp_path):
    r=e.build_catalog(tmp_path)
    assert r['summary']['registered']==75 and r['summary']['executable']==64
    assert r['summary']['executable_compositions']==7
    assert set(g.COMPOSITIONS)=={'comp04','comp05','comp06','comp07'}
    for n in g.COMPOSITIONS:
        assert d.FUNCTIONS[n] is g.FUNCTIONS[n]
        assert len(d.COMPOSITIONS[n][1])==4


def test_compose_default_retains_only_complete_current_evidence(tmp_path):
    path=tmp_path/'runtime/reports/backend-discovery/BC01D/run/report.json'
    path.parent.mkdir(parents=True)
    def obs(n,complete):
        checks=(*d.COMPOSITIONS[n][1],'cleanup') if complete else ('cleanup',)
        return {'status':'PASS','checks':{k:{'status':'PASS'} for k in checks},'images':{},'scope':'unit'}
    path.write_text(json.dumps({'schema':'mc.backend-completeness.bc01d.v1','mode':'compose','run_id':'run','candidates':{'comp01':obs('comp01',True),'comp02':obs('comp02',False)}}))
    decisions={x['id']:x['decision'] for x in e.choose(e.build_catalog(tmp_path),compositions=True)}
    assert decisions['comp01']=='RETAIN_CURRENT_PASS' and decisions['comp02']=='RUN'
    assert all(decisions[n]=='RUN' for n in g.COMPOSITIONS)


def test_fixture_source_compiles():
    for name in ('knowledge.py','authorization.py','telemetry.py','recovery.py'):
        compile(g.fixture(name),name,'exec')
    compile(g.helpers(wire=True)+g.fixture('authorization.py'),'gateway','exec')
    compile(g.helpers(mqtt=True)+g.fixture('telemetry.py'),'telemetry','exec')


def gateway(monkeypatch, response, token='token'):
    import os, urllib.request
    monkeypatch.setenv('BC_NONCE','fixture'); monkeypatch.setenv('BC_NATS_PASSWORD','broker-only')
    tree=ast.parse(g.fixture('authorization.py')); tree.body.pop() # no listener in unit tests
    messages=[]
    class Nats:
        def __init__(self,host,pw): assert (host,pw)==('nats','broker-only')
        def request(self,subject,body): messages.append((subject,json.loads(body))); return {'stream':'BC','seq':1}
        def close(self): pass
    def urlopen(*a,**k):
        if isinstance(response,Exception): raise response
        return response
    monkeypatch.setattr(urllib.request,'urlopen',urlopen)
    ns={'json':json,'NATS':Nats}; exec(compile(tree,'gateway','exec'),ns)
    handler=object.__new__(ns['Gateway']); handler.path='/execute'; data=json.dumps({'id':'fixture-approved','value':7}).encode()
    handler.headers={'X-Fixture-Token':token,'Content-Length':str(len(data))}; handler.rfile=io.BytesIO(data); replies=[]
    handler.answer=lambda status,body:replies.append((status,body)); handler.do_POST()
    return replies,messages


class Response(io.BytesIO):
    status=200
    def __init__(self,data): super().__init__(json.dumps(data).encode())


@pytest.mark.parametrize('response,token,code',[('denied','revoked',403),('outage','valid',503),('wrong_scope','valid',403),('valid','',403),('valid','valid',202)])
def test_gateway_broker_publication_only_after_positive_auth(monkeypatch,response,token,code):
    if response in ('denied','outage'):
        response=urllib.error.HTTPError('http://bao',403 if response=='denied' else 500,'fixture',{},None)
    else:
        response=Response({'data':{'data':{'scope':'execute' if response=='valid' else 'admin','nonce':'fixture'}}})
    replies,messages=gateway(monkeypatch,response,token)
    assert replies[0][0]==code
    assert messages==([('bc.command',{'id':'fixture-approved','value':7})] if code==202 else [])


def test_stale_vector_rejection(monkeypatch):
    # Run the actual independent resolver against deterministic response doubles.
    a,b,other=[f'urn:bc:fixture:{x}' for x in ('source','target','other')]
    def js(host,port,path,*args,**kw):
        if host=='rdf': return {'results':{'bindings':[{k:{'value':v} for k,v in zip(('a','b','rev'),(a,b,'fixture'))}]}}
        if host=='graph': return {'errors':[],'results':[{'data':[{'row':[a,b,'fixture']}]}]}
        return {'status':'ok','result':[{'id':1,'score':1,'payload':{'entity':b,'revision':'stale'}},{'id':2,'score':0,'payload':{'entity':other,'revision':'fixture'}}]}
    monkeypatch.setattr(sys,'argv',['knowledge','resolve','pw','fixture'])
    with pytest.raises(ValueError,match='COMP04_STALE_VECTOR'):
        runpy.run_path(str(g.FIX/'knowledge.py'),init_globals={'js':js,'basic':lambda *a:{}})


@pytest.mark.skipif(not shutil.which('node'),reason='Node not installed for local function evaluation')
def test_telemetry_real_node_red_functions_deduplicate(monkeypatch):
    captured=[]
    monkeypatch.setattr(sys,'argv',['telemetry','deploy','fixture'])
    runpy.run_path(str(g.FIX/'telemetry.py'),init_globals={'sys':sys,'json':json,'js':lambda *a:[],'http':lambda *a:captured.extend(a[4])})
    transform=next(x['func'] for x in captured if x['id']=='transform'); metrics=next(x['func'] for x in captured if x['id']=='metrics')
    script='''const state={}; const flow={get:k=>state[k],set:(k,v)=>state[k]=v};
const transform=new Function('msg','flow',TRANSFORM), metrics=new Function('msg','flow',METRICS);
for(const p of [{nonce:'fixture',seq:1,value:7},{nonce:'fixture',seq:1,value:7},{nonce:'other',seq:99,value:999},{nonce:'fixture',seq:2,value:8}]) transform({payload:p},flow);
console.log(metrics({},flow).payload);'''.replace('TRANSFORM',json.dumps(transform)).replace('METRICS',json.dumps(metrics))
    out=subprocess.check_output(['node','-e',script],text=True)
    assert out.split()==['bc_measurements_total','2','bc_duplicates_total','1','bc_transformed_sum','30','bc_transformed_last','16']


def test_recovery_requires_actual_restored_bytes_and_sql(monkeypatch,tmp_path):
    import hashlib,pathlib,urllib.request
    original=pathlib.Path; restored=tmp_path/'work'; restored.mkdir()
    raw=(b'BC\x00\xff'+b'fixture'+bytes(range(256)))*17
    digest=hashlib.sha256(raw).hexdigest(); (restored/'artifact.bin').write_bytes(raw)
    (restored/'manifest.json').write_text(json.dumps({'id':'fixture','sha256':digest,'bytes':len(raw)})); (restored/'metadata.sql').write_text('RESTORED_SQL_MARKER')
    monkeypatch.setattr(sys,'argv',['recovery','rehydrate','fixture'])
    # Compile with local test path instead of Docker volume path; retain exact fixture operations.
    code=g.fixture('recovery.py').replace("pathlib.Path('/restore/work')",f'pathlib.Path({str(restored)!r})')
    uploads=[]
    class Resp(io.BytesIO): status=200
    def request(req,**kw):
        if isinstance(req,urllib.request.Request): uploads.append(req.data); return Resp()
        return Resp(raw)
    monkeypatch.setattr(urllib.request,'urlopen',request)
    out=io.StringIO(); monkeypatch.setattr(sys,'stdout',out)
    exec(compile(code,'recovery','exec'),{})
    assert uploads==[raw] and out.getvalue().strip()=='RESTORED_SQL_MARKER'
    (restored/'artifact.bin').write_bytes(b'corrupt'); uploads.clear()
    with pytest.raises(AssertionError,match='COMP07_BYTES_MISMATCH'): exec(compile(code,'recovery','exec'),{})
    assert not uploads
