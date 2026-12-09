"""Validate new workload contracts and fail-closed orchestration without Docker."""
import hashlib,json,runpy,sys,urllib.request
from pathlib import Path
import pytest
from tools import backend_completeness as bc
from tools import backend_completeness_bc01d as d
from tools import backend_completeness_bc01e as e
from tools import backend_completeness_bc01f as f

@pytest.mark.parametrize('name',list(f.FUNCTIONS))
def test_new_contract_has_concrete_runner_and_checks(name):
    assert d.FUNCTIONS[name] is f.FUNCTIONS[name]
    checks=(d.CASES|d.COMPOSITIONS)[name][1]
    assert len(checks)>=3 and len(checks)==len(set(checks))
    if name in f.CASES:
        assert e.existing_checks(name)==[*checks,'cleanup']
        assert name in f.SDK or name in f.IMAGES

def test_new_catalog_retains_original_proposed_contracts(tmp_path):
    result=e.build_catalog(tmp_path); rows={x['id']:x for x in result['candidates']}
    assert result['summary']['executable']==64 and result['summary']['planned_only']==11
    for name in f.CASES:
        assert rows[name]['catalog_state']=='READY_NOT_RUN'
        assert rows[name]['original_proposed_contract']['contract_status']=='PROPOSED_NOT_IMPLEMENTED'
        assert rows[name]['contract']['required_checks']==e.existing_checks(name)
        assert rows[name]['release_admission']=='NOT_AUTHORIZED_BY_BC01E'
    assert {x['id'] for x in result['compositions'] if x['qualification']=='IMPLEMENTED'}=={'comp01','comp02','comp03','comp04','comp05','comp06','comp07'}

def test_tranche_only_preserves_existing_fail_and_excludes_ray(tmp_path,monkeypatch):
    monkeypatch.setattr(bc,'ROOT',tmp_path); invoked=[]
    def fake(root,name,*args):
        invoked.append(name); return {'id':name,'status':'PASS','report':'fake','stop':False}
    monkeypatch.setattr(e,'run_one',fake)
    assert e.main(['sweep',*[arg for name in f.CASES for arg in ('--candidate',name)]])==0
    assert set(invoked)==set(f.CASES) and 'ray' not in invoked
    path=next((tmp_path/'runtime/reports/backend-discovery/BC01E').glob('*/sweep.json'))
    assert json.loads(path.read_text())['not_implemented']==[]

def test_new_composition_only(tmp_path,monkeypatch):
    monkeypatch.setattr(bc,'ROOT',tmp_path); invoked=[]
    def fake(root,name,pull,min_free,max_images,composition):
        assert composition; invoked.append(name); return {'id':name,'status':'PASS','report':'fake','stop':False}
    monkeypatch.setattr(e,'run_one',fake)
    assert e.main(['compose','--new-tranche'])==0 and invoked==['comp04','comp05','comp06','comp07']

def test_failure_never_passes_or_erases_unrun(tmp_path,monkeypatch):
    monkeypatch.setattr(d.Lab,'start',lambda self:setattr(self,'touched',True)); monkeypatch.setattr(d.Lab,'cleanup',lambda _:[])
    def fn(l,step):
        step('typed_upload',lambda:None)
        step('independent_stream',lambda:(_ for _ in ()).throw(bc.Failed('PROBE_ASSERTION_FAILED')))
    monkeypatch.setitem(d.FUNCTIONS,'arrow-flight',fn)
    r=d.execute('arrow-flight',False,20,4,lambda _:None)
    assert r['qualification_revision']=='BC01F' and r['status']=='FAIL'
    assert [x['status'] for x in r['checks'].values()]==['PASS','FAIL','NOT_RUN','PASS']
    assert not r['promotion_authorized']

def test_compile_new_python_fixtures():
    for p in f.FIX.glob('*.py'): compile(p.read_text(encoding='utf-8'),str(p),'exec')

def test_comp03_index_rejects_bad_identity_before_network(monkeypatch):
    bad={'source':'http://source:8000/wrong','text':'quasar astronomy fixture','id':'wrong'}
    monkeypatch.setattr(sys,'argv',['fixture','index','secret','fixture',json.dumps(bad)])
    monkeypatch.setattr(urllib.request,'urlopen',lambda *a,**k:pytest.fail('mismatched record reached backend'))
    with pytest.raises(ValueError,match='FIXTURE_IDENTITY_MISMATCH'): runpy.run_path(str(f.FIX/'comp03_fixture.py'))

def test_comp03_retrieval_requires_matching_vector_payload(monkeypatch):
    doc={'source':'http://source:8000/','text':'quasar astronomy fixture'};doc['id']=hashlib.sha256((doc['source']+'\n'+doc['text']).encode()).hexdigest()
    class Response:
        status=200
        def __init__(self,data): self.data=data
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def read(self): return json.dumps(self.data).encode()
    def urlopen(req,**kw):
        if 'meili:' in req.full_url: return Response({'hits':[doc]})
        assert json.loads(req.data)['vector']==[1,1,0]
        return Response({'result':[{'id':1,'payload':{**doc,'source':'http://source:8000/wrong'}}]})
    monkeypatch.setattr(sys,'argv',['fixture','retrieve','secret','fixture',json.dumps(doc)])
    monkeypatch.setattr(urllib.request,'urlopen',urlopen)
    with pytest.raises(AssertionError): runpy.run_path(str(f.FIX/'comp03_fixture.py'))
