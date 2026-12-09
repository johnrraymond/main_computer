import json, subprocess, sys
from pathlib import Path
import pytest
from tools import backend_completeness as bc
from tools import backend_completeness_bc01c as c
from tools import backend_completeness_bc01d as d


def test_approved_inventory_and_scope():
    approved={x['id'] for x in c.catalog()['candidates']}
    assert set(d.CASES)|set(d.DEFERRED) <= approved
    assert not set(d.CASES)&set(d.DEFERRED)
    assert len(d.CASES)==45 and len(d.DEFERRED)==11 and len(d.COMPOSITIONS)==7
    assert set(d.FUNCTIONS)==set(d.CASES)|set(d.COMPOSITIONS)
    assert all(len(set(checks))==len(checks) and 'cleanup' not in checks for _,checks in (d.CASES|d.COMPOSITIONS).values())


def test_all_python_fixtures_compile():
    for p in d.FIX.glob('*.py'): compile(p.read_text(),str(p),'exec')
    compile(d.HTTP,'http','exec')


def test_local_disk_reserve_blocks_before_docker(monkeypatch):
    monkeypatch.setattr(d.shutil,'disk_usage',lambda _:type('Usage',(),{'free':0})())
    monkeypatch.setattr(bc,'docker',lambda *a,**k:pytest.fail('Docker invoked despite host reserve'))
    result=d.execute('duckdb',True,20,4,lambda _:None)
    assert result['status']=='BLOCKED'
    assert result['checks']['artifact_query']['reason']=='HOST_DISK_RESERVE'
    assert result['checks']['cleanup']['status']=='NOT_RUN'
    assert not result['promotion_authorized']


def test_docker_reserve(monkeypatch):
    monkeypatch.setattr(bc,'image_id',lambda tag,pull:'sha256:cached')
    calls=[]
    def docker(args,**kw): calls.append(args); return '1'
    monkeypatch.setattr(bc,'docker',docker)
    lab=d.Lab({'images':{}},True,20,4)
    with pytest.raises(bc.Blocked,match='DOCKER_DISK_RESERVE'): lab.docker_disk()
    assert calls[0][0]=='run' and 'none' in calls[0] and 'never' in calls[0]


def test_image_budget_is_independent_of_promotion(monkeypatch):
    monkeypatch.setattr(d.Lab,'disk',lambda _:None); monkeypatch.setattr(d.Lab,'docker_disk',lambda _:None)
    monkeypatch.setattr(bc,'docker',lambda *a,**k:str(5*d.GIB))
    lab=d.Lab({'images':{}},False,20,4)
    with pytest.raises(bc.Blocked,match='IMAGE_FOOTPRINT_BUDGET'): lab.account('x','test:tag','sha256:x')
    assert lab.r['distinct_image_bytes']==5*d.GIB


def test_cached_images_are_not_pulled(monkeypatch):
    monkeypatch.setattr(d.Lab,'disk',lambda _:None); monkeypatch.setattr(d.Lab,'docker_disk',lambda _:None)
    calls=[]
    monkeypatch.setattr(bc,'image_id',lambda tag,pull:(calls.append((tag,pull)) or 'sha256:x'))
    monkeypatch.setattr(bc,'docker',lambda *a,**k:'1')
    l=d.Lab({'images':{}},True,20,4); l.image('postgres'); l.image('postgres')
    assert calls==[(d.IMAGES['postgres'],False)]


def test_sdk_build_requires_explicit_permission(monkeypatch):
    monkeypatch.setattr(d.Lab,'image',lambda *a:'sha256:base')
    def missing(*a): raise bc.Blocked('IMAGE_NOT_LOCAL')
    monkeypatch.setattr(bc,'image_id',missing)
    monkeypatch.setattr(bc,'docker',lambda *a,**k:pytest.fail('unexpected build'))
    lab=d.Lab({'images':{}},False,20,4)
    with pytest.raises(bc.Blocked,match='SDK_FIXTURE_NOT_LOCAL'): lab.sdk('duckdb')


def test_service_and_probe_use_isolated_resources(monkeypatch):
    calls=[]; monkeypatch.setattr(bc,'docker',lambda args,**kw:(calls.append(args) or 'ok'))
    l=d.Lab({'images':{}},False,20,4); l.service('one','sha256:x',env={'TEST':'value'}); l.run('sha256:x',['-c','code'],entry='python')
    for cmd in calls:
        assert '--network' in cmd and l.net in cmd and '--memory' in cmd and '--pids-limit' in cmd
        assert 'never' in cmd and l.label in cmd and not set(cmd)&{'--privileged','-p','--publish','--cap-add','--network=host'}


def test_cleanup_queries_only_exact_labels(monkeypatch):
    calls=[]; monkeypatch.setattr(bc,'docker',lambda args,**kw:(calls.append(args) or ''))
    l=d.Lab({'images':{}},False,20,4); assert l.cleanup()==[]
    assert len(calls)==6 and all('--filter' in x and 'label='+l.label in x for x in calls)


@pytest.mark.parametrize('case',list(d.FUNCTIONS))
def test_result_contract_pass(case,monkeypatch):
    monkeypatch.setattr(d.Lab,'start',lambda self:setattr(self,'touched',True))
    monkeypatch.setattr(d.Lab,'cleanup',lambda _:[])
    _,checks=(d.CASES|d.COMPOSITIONS)[case]
    monkeypatch.setitem(d.FUNCTIONS,case,lambda l,step:[step(k,lambda:None) for k in checks])
    r=d.execute(case,False,20,4,lambda _:None)
    assert r['status']=='PASS' and r['score']['passed']==len(checks)+1
    assert r['managed_bakein']=='NOT_RUN' and not r['weakness_closure_authorized']


def test_failure_retains_unrun_and_cleanup(monkeypatch):
    monkeypatch.setattr(d.Lab,'start',lambda self:setattr(self,'touched',True)); monkeypatch.setattr(d.Lab,'cleanup',lambda _:[])
    def run(l,step):
        step('artifact_query',lambda:(_ for _ in ()).throw(bc.Failed('PROBE_ASSERTION_FAILED')))
    monkeypatch.setitem(d.FUNCTIONS,'duckdb',run)
    r=d.execute('duckdb',False,20,4,lambda _:None)
    assert [v['status'] for v in r['checks'].values()]==['FAIL','NOT_RUN','PASS']
    assert r['score']['lower']==33.33 and r['score']['upper']==66.67


def test_coverage_combines_old_and_new_without_weakness_closure(tmp_path):
    root=tmp_path/'runtime/reports/backend-discovery/BC01D/run'; root.mkdir(parents=True)
    def row(status): return {'status':status,'checks':{'x':{'status':status}},'images':{},'scope':'local'}
    (root/'report.json').write_text(json.dumps({'schema':'mc.backend-completeness.bc01d.v1','run_id':'run','mode':'qualify','candidates':{'duckdb':row('PASS'),'comp01':row('PASS')}}))
    r=d.coverage(tmp_path); assert len(r['candidates'])==75
    duck=next(x for x in r['candidates'] if x['id']=='duckdb'); assert duck['local_pass_observed'] and duck['qualification']=='IMPLEMENTED_BC01D'
    assert r['compositions'][0]['local_pass_observed'] and all(w['closure']=='NOT_AUTHORIZED' for w in r['weaknesses'])


def test_probe_does_not_use_real_provider_or_host_network():
    source=Path(d.__file__).read_text()
    assert 'http://upstream:8000/v1' in source and 'fixture-only' in source
    assert "'--internal'" in source
