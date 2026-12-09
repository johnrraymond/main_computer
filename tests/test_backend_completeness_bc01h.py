"""BC01H catalog, dispatch, admission and fixture regressions (no Docker)."""
import json
import subprocess
import shutil
import pytest
from tools import backend_completeness as bc
from tools import backend_completeness_bc01d as d
from tools import backend_completeness_bc01e as e
from tools import backend_completeness_bc01h as h


def test_tranche_exactly_matches_prior_remaining_contracts(tmp_path):
    assert len(h.TRANCHE)==42 and len(h.CASES)==31 and len(h.DEFERRED)==11
    assert not set(h.CASES)&set(h.DEFERRED)
    assert h.TRANCHE==set(json.loads(e.CONTRACTS.read_text(encoding='utf-8')))-set(e.f.CASES)
    r=e.build_catalog(tmp_path); rows={x['id']:x for x in r['candidates']}
    for n in h.CASES:
        assert d.FUNCTIONS[n] is h.FUNCTIONS[n]
        assert rows[n]['original_proposed_contract']['required_checks']
        assert rows[n]['contract']['required_checks']==[*h.CASES[n][1],'cleanup']
        assert rows[n]['catalog_state']=='READY_NOT_RUN'
    for n in h.DEFERRED:
        assert rows[n]['implementation_blocker']==h.DEFERRED[n]
        assert rows[n]['catalog_state']=='PROBE_NOT_IMPLEMENTED'
    assert r['summary']['executable']==64 and r['summary']['planned_only']==11


def test_one_tranche_dispatch_never_marks_missing_pass(tmp_path,monkeypatch):
    monkeypatch.setattr(bc,'ROOT',tmp_path); calls=[]
    def run(root,name,*args):
        calls.append(name); return {'id':name,'status':'PASS','report':'fake','stop':False}
    monkeypatch.setattr(e,'run_one',run)
    assert e.main(['sweep','--new-tranche','--pull'])==1
    result=json.loads(next((tmp_path/'runtime/reports/backend-discovery/BC01E').glob('*/sweep.json')).read_text())
    assert set(calls)==set(h.CASES) and set(result['not_implemented'])==set(h.DEFERRED)
    assert len(result['plan'])==42 and result['status']=='INCOMPLETE'


def test_pass_retained_when_resuming_tranche(tmp_path):
    n='pgvector'  # established prior tranche
    n2='dagster'
    p=tmp_path/'runtime/reports/backend-discovery/BC01D/run/report.json'; p.parent.mkdir(parents=True)
    def obs(name): return {'status':'PASS','checks':{k:{'status':'PASS'} for k in e.existing_checks(name)},'images':{},'scope':'unit'}
    p.write_text(json.dumps({'schema':'mc.backend-completeness.bc01d.v1','mode':'qualify','run_id':'run','candidates':{n:obs(n),n2:obs(n2)}}))
    plan={x['id']:x['decision'] for x in e.choose(e.build_catalog(tmp_path))}
    assert plan[n]==plan[n2]=='RETAIN_CURRENT_PASS'
    assert plan['ray']=='RUN' and plan['gofer']=='PROBE_NOT_IMPLEMENTED'


def test_vllm_requires_opt_in_before_image_resolution(monkeypatch):
    monkeypatch.delenv('MC_BC01H_VLLM_CPU',raising=False)
    monkeypatch.setattr(d.Lab,'image',lambda *a:pytest.fail('unapproved image acquisition'))
    monkeypatch.setattr(d.Lab,'start',lambda self:setattr(self,'touched',True))
    monkeypatch.setattr(d.Lab,'cleanup',lambda _:[])
    r=d.execute('vllm',True,20,4,lambda _:None)
    assert r['status']=='BLOCKED' and r['checks']['model_load_identity']['reason']=='VLLM_CPU_EXPLICIT_ADMISSION_REQUIRED'
    assert r['qualification_revision']=='BC01H' and not r['promotion_authorized']


def test_fixture_python_syntax():
    for p in h.FIX.glob('*.py'): compile(p.read_text(encoding='utf-8'),str(p),'exec')


@pytest.mark.skipif(not shutil.which('node'),reason='Node unavailable')
def test_fixture_javascript_syntax():
    for p in h.FIX.glob('*.js'): subprocess.run(['node','--check',str(p)],check=True,capture_output=True)


def test_fixture_json_syntax():
    for p in h.FIX.glob('*.json'): json.loads(p.read_text(encoding='utf-8'))


def test_client_assertion_classification_retains_no_raw_output():
    r=bc.probe_failure_details('secret-fixture-credential','AssertionError: KAFKA_UNEXPECTED_RECORD',1)
    assert r['assertion_codes']==['KAFKA_UNEXPECTED_RECORD'] and 'secret-fixture-credential' not in json.dumps(r)


def test_existing_composition_dispatch_unchanged():
    assert len(d.COMPOSITIONS)==7 and all(n not in h.TRANCHE for n in d.COMPOSITIONS)
