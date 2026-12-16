"""Release instrumentation acceptance; all inputs are disposable fixtures."""
from copy import deepcopy
from pathlib import Path
import json
import pytest

from tools import release_acceptance as r
from tools import release_proof_provenance as p
from tools import release_application_gate as a
from tools import fa10b_native_worker as native
from tools import fa06_fa08_acceptance as fa


def native_receipt():
    cases=[]
    for target in native.TARGETS:
        module,name=target.split('::')
        names=[name+'[revoked]',name+'[expired]'] if name.startswith('test_pending_offer_refuses_revoked_or_expired_msk') else [name]
        cases.extend({'module':'tests.'+Path(module).stem,'name':n,'outcome':'passed'} for n in names)
    old={'main_computer/hardened_ingress.py':'a'*64}
    h=fa.manifest_fingerprint(old)
    return {'schema':native.SCHEMA,'scope':native.SCOPE,'public_mutations':False,'status':'PASS',
            'source_manifest':old,'source_fingerprint':h,'source_fingerprint_after':h,
            'tests':{'targets':list(native.TARGETS),'returncode':0,'cases':cases}}


def test_stale_guard_is_preserved_but_never_current(tmp_path,monkeypatch):
    row=native_receipt()
    current={'main_computer/hardened_ingress.py':'b'*64}
    monkeypatch.setattr(native,'manifest',lambda root:current)
    path=tmp_path/native.REPORT; path.parent.mkdir(parents=True); path.write_text(json.dumps(row))
    original=path.read_bytes()
    assert p.core_original_valid('fa10b-native-worker',row)
    assert not native.valid_report(tmp_path,row)
    rejected=[{'key':'fa10b-native-worker','path':native.REPORT.as_posix()}]
    result=r.evaluate_functional(tmp_path,observations=({'R03A':{}},rejected))
    assert result['gates']['P0-10']['status']=='BLOCKED'
    prior=result['historical_but_not_current']['fa10b-native-worker']
    assert prior['matches_current_source'] is False
    assert prior['source_scope_comparison']['blocking_paths']==list(current)
    assert result['proof_revalidation_plan']['fa10b-native-worker']['financial_replay_authorized'] is False
    assert len(result['proof_revalidation_plan']['fa10b-native-worker']['criteria'])==3
    assert original==path.read_bytes()


@pytest.mark.parametrize('change',[
    lambda x:x.update(source_fingerprint='0'*64),
    lambda x:x.update(source_fingerprint_after='0'*64),
    lambda x:x.update(changed_paths_during_run=['something']),
    lambda x:x.update(public_mutations=True),
    lambda x:x['tests']['cases'].pop(),
    lambda x:x['tests']['cases'][0].update(outcome='skipped'),
])
def test_historical_core_rejects_invalid_original(change):
    row=native_receipt(); change(row)
    assert not p.core_original_valid('fa10b-native-worker',row)


def test_plan_does_not_authorize_replaying_money():
    req=r.REQUIRED_PROOFS
    plan=p.proof_plan({},[],{},req)
    assert set(plan)=={k for v in req.values() for k in v}
    assert all(x['automatic_execution'] is False and x['financial_replay_authorized'] is False for x in plan.values())
    for key in ('R03A','R03C','fa09-reserve-sweep','fa05-wallet-msk','browser-work-cycle'):
        assert 'isolated_refresh_command' not in plan[key]


def app_fixture():
    authority={'status':'PASS','canonicalCount':1,'applications':[{'appId':'worker','declaredMount':'semantic',
        'routeEvidence':{'active':True},'acceptanceBindings':['worker-contract'],'requirementsRegistered':True}]}
    truth={'configuration':{**dict.fromkeys(('releaseGate','check','requireAcceptance','requireRepositoryMatch'),True),
                            'requireFreshRuntime':False,'releaseRuntimePolicy':'flog-excluded'},
           'summary':{'status':'pass','blockingAppCount':0},'auditLevelReasons':[],
           'apps':[{'appId':'worker','claims':{'runtimeSurfaceProven':True,'semanticRuntimeProven':True,'acceptanceProven':True},'enforcement':{'blocking':False}}]}
    requirements={'strict_schema_ready':True,'valid':True,'app_contracts':{'worker':{'contract_complete':True}}}
    return authority,truth,requirements


def test_application_gate_positive_control():
    assert a.assess(*app_fixture())['status']=='PASS'


@pytest.mark.parametrize('change',[
    lambda x,y,z:x.update(status='FAIL'),
    lambda x,y,z:x['applications'].append(deepcopy(x['applications'][0])),
    lambda x,y,z:y['apps'].clear(),
    lambda x,y,z:y['configuration'].update(requireRepositoryMatch=False),
    lambda x,y,z:y['summary'].update(status='fail'),
    lambda x,y,z:y['configuration'].update(requireFreshRuntime=True),
    lambda x,y,z:y['configuration'].pop('releaseRuntimePolicy'),
    lambda x,y,z:y['apps'][0]['claims'].update(acceptanceProven=False),
    lambda x,y,z:x['applications'][0]['routeEvidence'].update(active=False),
    lambda x,y,z:x['applications'][0].update(acceptanceBindings=[]),
    lambda x,y,z:z.update(strict_schema_ready=False),
    lambda x,y,z:z['app_contracts']['worker'].update(contract_complete=False),
])
def test_application_gate_negative_controls(change):
    fixture=app_fixture(); change(*fixture)
    assert a.assess(*fixture)['status']=='BLOCKED'


def test_release_gate_checks_retirement_projection_agreement():
    authority, truth, requirements = app_fixture()
    retired = ['git-tools', 'website-builder']
    authority['retiredApplications'] = retired
    truth['retiredApplications'] = retired
    result = a.assess(authority, truth, requirements)
    assert result['status'] == 'PASS'
    assert result['retired_applications'] == retired
    truth['retiredApplications'] = []
    assert a.assess(authority, truth, requirements)['status'] == 'BLOCKED'
    truth['retiredApplications'] = retired
    truth['apps'].append({**deepcopy(truth['apps'][0]), 'appId': 'git-tools'})
    result = a.assess(authority, truth, requirements)
    assert result['status'] == 'BLOCKED'
    assert {'code': 'APPLICATION_RETIREMENT_SCOPE_MISMATCH'} in result['blockers']


def test_reviewer_cannot_override_application_machine_gate(tmp_path,monkeypatch):
    monkeypatch.setattr(a,'audit',lambda root:{'status':'BLOCKED','reason':'APPLICATION_ACCEPTANCE_INCOMPLETE'})
    monkeypatch.setattr(r,'candidate',lambda *args:{'status':'PASS','fingerprint':'f'*64})
    out=r.evaluate(tmp_path,{'subgates':{'APPLICATIONS/authority-and-truth':{'status':'PASS'}}},source={'clean':True,'commit':'a'*40},observations=({},[]))
    assert out['gates']['APPLICATIONS']['status']=='BLOCKED'
    assert out['status']=='NO_GO'


def test_harness_execution_requires_complete_pass(monkeypatch):
    from tools import release_harness_acceptance as h
    monkeypatch.setattr(h,'TARGETS',('tests/test_one.py','tests/test_two.py::test_two'))
    nodes=['tests/test_one.py::test_one','tests/test_two.py::test_two']
    passed=[{'phase':phase,'outcome':'passed','xfail':False,'skip_reason':''} for phase in ('setup','call','teardown')]
    row={'returncode':0,'collection_errors':[],'deselected':[],'collected':nodes,'reports':{n:deepcopy(passed) for n in nodes}}
    assert h.validate_execution(row,platform='nt')==(True,[])
    for mutate in (lambda r:r['reports'].pop(nodes[0]),lambda r:r['collected'].pop(),lambda r:r['deselected'].append(nodes[0]),lambda r:r['reports'][nodes[0]][1].update(outcome='skipped'),lambda r:r['reports'][nodes[0]][2].update(outcome='failed'),lambda r:r['reports'][nodes[1]][1].update(xfail=True),lambda r:r.update(returncode=1)):
        bad=deepcopy(row);mutate(bad);assert not h.validate_execution(bad,platform='nt')[0]


def test_visible_stage_heartbeat_and_completion(capsys):
    from tools import release_harness_acceptance as h
    import time
    with h.visible_stage('fixture',interval=0.005):
        # Wait for the actual heartbeat, allowing slow CI scheduling.
        deadline=time.monotonic()+2
        seen=''
        while 'RUNNING' not in seen and time.monotonic()<deadline:
            time.sleep(0.01)
            seen+=capsys.readouterr().out
    seen+=capsys.readouterr().out
    assert 'fixture BEGIN' in seen
    assert 'fixture RUNNING' in seen
    assert 'fixture END' in seen


def test_visible_stage_reports_interrupt(capsys):
    from tools import release_harness_acceptance as h
    with pytest.raises(RuntimeError):
        with h.visible_stage('fixture'):
            raise RuntimeError('fixture')
    out=capsys.readouterr().out
    assert 'fixture BEGIN' in out and 'fixture INTERRUPTED' in out
    assert 'fixture END' not in out


def test_bounded_source_scan_prunes_research_and_generated_data(tmp_path):
    from tools.release_harness_source import scan
    (tmp_path/'tools').mkdir(); source=tmp_path/'tools'/'a.py';source.write_text('a=1')
    for name in ('nanojev','game_projects','runtime','tools/node_modules','.venv'):
        folder=tmp_path/name;folder.mkdir(parents=True)
        with (folder/'huge.bin').open('wb') as f: f.truncate(1024*1024*1024)
    first=scan(tmp_path,max_bytes=64,progress=lambda _:None)
    assert first['file_count']==1 and first['total_bytes']==3 and first['pruned_count']==5
    source.write_text('a=2')
    assert scan(tmp_path,max_bytes=64,progress=lambda _:None)['digest']!=first['digest']
    (tmp_path/'tools'/'new.py').write_text('x=3')
    assert scan(tmp_path,max_bytes=64,progress=lambda _:None)['file_count']==2


def test_bounded_source_scan_refuses_unclassified_large_file(tmp_path):
    from tools.release_harness_source import scan
    (tmp_path/'tools').mkdir()
    with (tmp_path/'tools'/'unclassified.bin').open('wb') as f: f.truncate(1000)
    with pytest.raises(ValueError,match='SOURCE_BYTE_LIMIT.*unclassified.bin'):
        scan(tmp_path,max_bytes=10,progress=lambda _:None)


def test_bounded_source_scan_refuses_limits_and_empty(tmp_path):
    from tools.release_harness_source import scan
    with pytest.raises(ValueError,match='EMPTY_HARNESS_SOURCE'):scan(tmp_path,progress=lambda _:None)
    (tmp_path/'one.py').write_text('a=1')
    with pytest.raises(ValueError,match='SOURCE_FILE_LIMIT'):scan(tmp_path,max_files=0,progress=lambda _:None)
    with pytest.raises(ValueError,match='SOURCE_SCAN_TIME_LIMIT'):scan(tmp_path,time_limit=-1,progress=lambda _:None)


def test_harness_scan_failure_persists_blocked_report(tmp_path,monkeypatch):
    from tools import release_harness_acceptance as h
    def fail(*args):raise ValueError('SOURCE_BYTE_LIMIT')
    monkeypatch.setattr(h,'source_witness',fail)
    assert h.run(tmp_path)==2
    report=json.loads(next((tmp_path/h.BASE).glob('*/report.json')).read_text())
    assert report['error_stage']=='source-before' and report['status']=='BLOCKED' and not report['regression_passed']


def test_harness_source_timeout_is_bounded(monkeypatch,tmp_path):
    import subprocess
    from tools import release_harness_acceptance as h
    from tools.release_harness_source import PROCESS_TIMEOUT
    def timeout(*args,**kwargs):
        assert kwargs['timeout']==PROCESS_TIMEOUT
        raise subprocess.TimeoutExpired(args[0],kwargs['timeout'])
    monkeypatch.setattr(h.subprocess,'run',timeout)
    assert h.run(tmp_path)==2
    report=json.loads(next((tmp_path/h.BASE).glob('*/report.json')).read_text())
    assert report['error_class']=='TimeoutExpired' and report['error_stage']=='source-before'


def _rc01_stat_variant(st, **changes):
    from types import SimpleNamespace
    fields=('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns')
    values={name:getattr(st,name) for name in fields}
    values.update(changes)
    return SimpleNamespace(**values)


def test_windows_cross_api_ctime_difference_is_not_source_drift(tmp_path,monkeypatch):
    from tools import release_harness_source as s
    import os
    (tmp_path/'.dockerignore').write_bytes(b'fixture\n')
    baseline=s.scan(tmp_path,progress=lambda _:None)
    real_fstat=os.fstat
    def different_ctime(fd):
        st=real_fstat(fd)
        return _rc01_stat_variant(st,st_ctime_ns=st.st_ctime_ns+123456789)
    monkeypatch.setattr(s,'WINDOWS',True)
    monkeypatch.setattr(s.os,'fstat',different_ctime)
    observed=s.scan(tmp_path,progress=lambda _:None)
    assert observed['digest']==baseline['digest'] and observed['total_bytes']==8


@pytest.mark.parametrize('field', ['st_dev','st_ino','st_size','st_mtime_ns'])
def test_windows_cross_api_real_identity_difference_refused(tmp_path,monkeypatch,field):
    from tools import release_harness_source as s
    (tmp_path/'.dockerignore').write_bytes(b'fixture\n')
    real_fstat=s.os.fstat
    def changed(fd):
        st=real_fstat(fd)
        return _rc01_stat_variant(st,**{field:getattr(st,field)+1})
    monkeypatch.setattr(s,'WINDOWS',True)
    monkeypatch.setattr(s.os,'fstat',changed)
    with pytest.raises(ValueError,match=r'SOURCE_CHANGED_DURING_SCAN: \.dockerignore stage=open fields='):
        s.scan(tmp_path,progress=lambda _:None)


@pytest.mark.parametrize('stage',['handle-after-read','path-after-read'])
def test_windows_same_api_ctime_drift_still_refused(tmp_path,monkeypatch,stage):
    from tools import release_harness_source as s
    (tmp_path/'.dockerignore').write_bytes(b'fixture\n')
    monkeypatch.setattr(s,'WINDOWS',True)
    if stage=='handle-after-read':
        original=s.os.fstat
        calls=0
        def changed(fd):
            nonlocal calls
            calls+=1
            st=original(fd)
            return _rc01_stat_variant(st,st_ctime_ns=st.st_ctime_ns+calls)
        monkeypatch.setattr(s.os,'fstat',changed)
    else:
        original=s._safe_stat
        calls=0
        def changed(path,**kwargs):
            nonlocal calls
            st=original(path,**kwargs)
            if kwargs.get('directory'): return st
            calls+=1
            return _rc01_stat_variant(st,st_ctime_ns=st.st_ctime_ns+calls)
        monkeypatch.setattr(s,'_safe_stat',changed)
    with pytest.raises(ValueError,match=rf'SOURCE_CHANGED_DURING_SCAN: \.dockerignore stage={stage} fields=ctime_ns'):
        s.scan(tmp_path,progress=lambda _:None)


def test_posix_cross_api_ctime_drift_refused(tmp_path,monkeypatch):
    from tools import release_harness_source as s
    (tmp_path/'.dockerignore').write_bytes(b'fixture\n')
    real_fstat=s.os.fstat
    def changed(fd):
        st=real_fstat(fd)
        return _rc01_stat_variant(st,st_ctime_ns=st.st_ctime_ns+1)
    monkeypatch.setattr(s,'WINDOWS',False)
    monkeypatch.setattr(s.os,'fstat',changed)
    with pytest.raises(ValueError,match=r'SOURCE_CHANGED_DURING_SCAN: \.dockerignore stage=open fields=ctime_ns'):
        s.scan(tmp_path,progress=lambda _:None)


def test_source_boundary_prunes_actual_windows_artifact_layout(tmp_path):
    from tools.release_harness_source import scan
    (tmp_path/'tools').mkdir()
    (tmp_path/'tools'/'release.py').write_bytes(b'x=1')
    (tmp_path/'pyproject.toml').write_bytes(b'[project]')
    (tmp_path/'.dockerignore').write_bytes(b'runtime')
    before=scan(tmp_path,max_bytes=64,progress=lambda _:None)
    for name in ('.venv-diagram','.foundationdb','graphify-vs-website-editor-rag-artifacts',
                 'unknown-local-project','tools/.venv-other','py2bend'):
        folder=tmp_path/name;folder.mkdir(parents=True)
        with (folder/'huge.bin').open('wb') as f:f.truncate(1024**3)
    for name in ('graphify-decision-suite-full-run-20260730T230049Z.zip',
                 'graphify-vs-website-editor-rag-report.json','unknown-local-archive.zip'):
        with (tmp_path/name).open('wb') as f:f.truncate(1024**3)
    after=scan(tmp_path,max_bytes=64,progress=lambda _:None)
    assert after['digest']==before['digest'] and after['file_count']==3
    assert '.venv-diagram/' in after['outside_root_entries']
    assert 'graphify-vs-website-editor-rag-report.json' in after['outside_root_entries']
    assert 'tools' in after['source_roots']
    (tmp_path/'tools'/'new_module.py').write_bytes(b'new=1')
    assert scan(tmp_path,max_bytes=64,progress=lambda _:None)['digest']!=after['digest']


def test_source_boundary_preserves_all_export_source_trees(tmp_path):
    from tools.release_harness_source import scan,SOURCE_ROOTS
    for name in SOURCE_ROOTS:
        folder=tmp_path/name;folder.mkdir()
        (folder/'config.json').write_bytes(b'{}')
    for name in ('conftest.py','requirements-dev.txt','Dockerfile.executor','docker-compose.dev.yml'):
        (tmp_path/name).write_bytes(b'x')
    baseline=scan(tmp_path,progress=lambda _:None)
    assert baseline['file_count']==len(SOURCE_ROOTS)+4
    for name in SOURCE_ROOTS:
        file=tmp_path/name/'config.json';file.write_bytes(b'{ }')
        assert scan(tmp_path,progress=lambda _:None)['digest']!=baseline['digest']
        file.write_bytes(b'{}')
    assert scan(tmp_path,progress=lambda _:None)['digest']==baseline['digest']


def test_release_application_gate_does_not_require_flog_or_semantic_maturity():
    authority, truth, requirements = app_fixture()
    truth['apps'][0]['claims'].update(runtimeSurfaceProven=False, semanticRuntimeProven=False)
    assert a.assess(authority, truth, requirements)['status'] == 'PASS'
    truth['apps'][0]['claims']['acceptanceProven'] = False
    assert a.assess(authority, truth, requirements)['status'] == 'BLOCKED'
