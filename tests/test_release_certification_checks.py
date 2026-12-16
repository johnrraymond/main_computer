"""RC01A negative tests. No production mutation, external service or payment."""
from copy import deepcopy
from pathlib import Path
import json
import stat
import zipfile

import pytest

from tools import release_acceptance as r
from tools import release_diagnosis as d
from tools import release_certification_checks as checks
from test_fa01_acceptance import report,chain_row,quorum_row
from test_fa03b_slh_acceptance import lifecycle_report as resident_report
from test_fa04_seh_acceptance import lifecycle_report as seh_report


def hub_row(n):
    from tools.chain_hub_functional_acceptance import NETWORKS
    ids=[n+'-hub']
    return {'network':n,'chain_id':NETWORKS[n],'members':ids,'mother_coolify_agree':True,'entry_verified':True,
            'hubs':{ids[0]:{'members':ids,'cluster':n+'-cluster','version':'main_computer.stable_hub_topology.v1','public_url':'https://'+n+'.example',
                            'checks':dict.fromkeys(('healthy','stable_identity','stable_topology','fdb_backend','fdb_cluster_file','fdb_namespace','chain_id','chain_rpc'),True)}}}


def chain_hub_report():
    return report(**{**{'chain-'+n:chain_row(n) for n in ('mainnet','testnet')},**{'hubs-'+n:hub_row(n) for n in ('mainnet','testnet')}})


def source(root):
    (root/'pyproject.toml').write_text('[project]\nversion="0.1.0"\n')
    p=root/r.POLICY;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('policy')
    (root/'release_reports').mkdir(exist_ok=True)
    return root/'release_reports/package.zip'


def build_zip(root,path,*,prefix='',mutate=None):
    rows=d.build_source_manifest(root)['files']
    with zipfile.ZipFile(path,'w') as z:
        for row in rows:
            name=prefix+row['path']; data=(root/row['path']).read_bytes()
            if mutate:
                name,data=mutate(name,data)
            if name is not None:z.writestr(name,data)


def put(root,path,row):
    p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(row))
    return {'path':p.relative_to(root).as_posix(),'sha256':r.sha(p)}


@pytest.mark.parametrize('prefix',['','main_computer/','main_computer\\'])
def test_exact_source_zip(tmp_path,prefix):
    path=source(tmp_path);build_zip(tmp_path,path,prefix=prefix)
    assert checks.verify_source_zip(tmp_path,path)['files']==2


@pytest.mark.parametrize('bad,reason',[
    ('notzip','INVALID_RELEASE_ZIP'),('missing','PACKAGE_SOURCE_INVENTORY_MISMATCH'),
    ('tampered','PACKAGE_SOURCE_BYTES_MISMATCH'),('extra','PACKAGE_SOURCE_INVENTORY_MISMATCH'),
    ('traversal','UNSAFE_PACKAGE_MEMBER'),('drive','UNSAFE_PACKAGE_MEMBER'),
    ('duplicate','DUPLICATE_PACKAGE_MEMBER'),('case-alias','DUPLICATE_PACKAGE_MEMBER'),
    ('symlink','UNSAFE_PACKAGE_MEMBER_TYPE'),('secret','PRIVATE_PACKAGE_MEMBER'),
    ('device','UNSAFE_PACKAGE_MEMBER'),('trailing-dot','UNSAFE_PACKAGE_MEMBER'),
    ('alt-stream','UNSAFE_PACKAGE_MEMBER'),('backslash-alias','DUPLICATE_PACKAGE_MEMBER'),
    ('unsupported-format','PACKAGE_FORMAT_VALIDATOR_UNAVAILABLE'),
])
def test_reject_invalid_package(tmp_path,bad,reason):
    p=source(tmp_path)
    if bad=='notzip':p.write_bytes(b'not a zip')
    elif bad=='unsupported-format':p=p.with_suffix('.exe');p.write_bytes(b'MZ')
    elif bad=='missing':build_zip(tmp_path,p,mutate=lambda n,b:(None,b) if n=='pyproject.toml' else (n,b))
    elif bad=='tampered':build_zip(tmp_path,p,mutate=lambda n,b:(n,b'changed') if n=='pyproject.toml' else (n,b))
    else:
        build_zip(tmp_path,p)
        with zipfile.ZipFile(p,'a') as z:
            name={'extra':'unexpected.txt','traversal':'../outside','drive':'C:/outside','duplicate':'pyproject.toml','case-alias':'PYPROJECT.TOML',
                  'symlink':'link','secret':'.env','device':'NUL.txt','trailing-dot':'name.','alt-stream':'name:secret','backslash-alias':r.POLICY.as_posix().replace('/','\\')}[bad]
            if bad=='symlink':
                info=zipfile.ZipInfo(name);info.create_system=3;info.external_attr=(stat.S_IFLNK|0o777)<<16;z.writestr(info,'target')
            else:z.writestr(name,'injected')
    with pytest.raises(ValueError,match=reason):checks.verify_source_zip(tmp_path,p)


def test_source_symlink_outside_refused(tmp_path):
    p=source(tmp_path);out=tmp_path.parent/'outside-rc01.txt';out.write_text('private')
    try:
        try:
            (tmp_path/'link').symlink_to(out)
        except OSError:
            pytest.skip('Windows symlink creation unavailable without privilege')
        build_zip(tmp_path,p)
        with pytest.raises(ValueError,match='SOURCE_LINK_UNSAFE'):checks.verify_source_zip(tmp_path,p)
    finally:out.unlink(missing_ok=True)


def test_candidate_binder_uses_real_typed_deployment_validators(tmp_path,monkeypatch):
    p=source(tmp_path);build_zip(tmp_path,p)
    reports={name:chain_hub_report() for name in r.DEPLOYMENTS}
    reports['resident_slh']=resident_report(monkeypatch);reports['deployed_seh']=seh_report()
    # Both networks and all Hubs legitimately share the same typed FA01 bytes;
    # the four identity projections must nevertheless be distinct.
    refs={name:put(tmp_path,'runtime/reports/'+('fa01' if name.endswith(('_chain','_hubs')) else name)+'.json',row) for name,row in reports.items()}
    deployments={name:{'identity':checks.deployment_observation(name,row),'evidence':refs[name]} for name,row in reports.items()}
    assert len({x['identity'] for x in deployments.values()})==6
    commit='a'*40;src={'clean':True,'commit':commit}
    review={'schema':r.REVIEW_SCHEMA,'candidate':{'version':r.VERSION,'commit':commit,'package':{'path':p.relative_to(tmp_path).as_posix(),'sha256':r.sha(p)},'deployments':deployments}}
    c=r.candidate(tmp_path,src,review);assert c['status']=='PASS',c
    assert all(v['provenance']=='OBSERVED_IDENTITY_ONLY' for v in c['deployments'].values())
    bad=deepcopy(review);bad['candidate']['deployments']['testnet_chain']['identity']=deployments['mainnet_chain']['identity']
    assert r.candidate(tmp_path,src,bad)['reason']=='DEPLOYMENT_IDENTITY_OBSERVATION_MISMATCH'
    generic=put(tmp_path,'runtime/reports/generic.json',{'status':'PASS'})
    bad=deepcopy(review);bad['candidate']['deployments']={name:{'identity':name,'evidence':generic} for name in r.DEPLOYMENTS}
    assert r.candidate(tmp_path,src,bad)['status']=='BLOCKED'
    p.write_bytes(b'fake zip');review['candidate']['package']['sha256']=r.sha(p)
    assert r.candidate(tmp_path,src,review)['reason']=='INVALID_RELEASE_ZIP'


@pytest.mark.parametrize('name',r.DEPLOYMENTS)
def test_generic_deployment_report_refused(name):
    with pytest.raises(ValueError):checks.deployment_observation(name,{'status':'PASS'})


def test_certification_discovers_real_functional_quorum(tmp_path):
    from tools.chain_hub_functional_acceptance import BASE
    ref=put(tmp_path,BASE/'quorum.json',report(quorum=quorum_row()))
    found,_=r.historical(tmp_path)
    assert found['fa01-quorum']['sha256']==ref['sha256']


def test_complete_preflight_binds_source(tmp_path,monkeypatch):
    source(tmp_path)
    monkeypatch.setattr(d,'run_step',lambda step,**kw:d.StepResult(step.name,step.command,0,'','',0.01))
    result=d.run_preflight(tmp_path,bind_source=True)
    row=d.build_release_evidence(tmp_path,result)
    assert row['release_status']=='candidate-preflight-passed' and checks.valid_preflight(row,tmp_path)
    for mutate in (lambda x:x['preflight']['steps'].pop(),lambda x:x['preflight']['steps'][0].update(command=['python','not-health.py']),lambda x:x.update(source_manifest_unchanged=False),lambda x:x.update(source_manifest_before_sha256='0'*64)):
        bad=deepcopy(row);mutate(bad);assert not checks.valid_preflight(bad,tmp_path)
    (tmp_path/'pyproject.toml').write_text('changed')
    row=d.build_release_evidence(tmp_path,result)
    assert row['release_status']=='diagnostic-only' and not checks.valid_preflight(row,tmp_path)


@pytest.mark.parametrize('health,tests',[(False,True),(True,False),(False,False)])
def test_partial_preflight_not_certification(tmp_path,monkeypatch,health,tests):
    source(tmp_path)
    monkeypatch.setattr(d,'run_step',lambda step,**kw:d.StepResult(step.name,step.command,0,'','',0.01))
    result=d.run_preflight(tmp_path,include_health=health,include_pytest=tests,include_executor=True,bind_source=True)
    assert result.ok
    row=d.build_release_evidence(tmp_path,result)
    assert row['release_status']=='diagnostic-only' and not checks.valid_preflight(row,tmp_path)
    row['release_status']='candidate-preflight-passed'
    assert not checks.valid_preflight(row,tmp_path)
    put(tmp_path,'release_reports/partial.json',row)
    found,_=r.historical(tmp_path)
    assert 'source-preflight' not in found


def test_preflight_discovery_distinguishes_historical_and_current_source(tmp_path, monkeypatch):
    from tools.release_proof_provenance import needs_refresh
    source(tmp_path)
    monkeypatch.setattr(d, 'run_step', lambda step, **kw: d.StepResult(step.name, step.command, 0, '', '', 0.01))
    old = d.build_release_evidence(tmp_path, d.run_preflight(tmp_path, bind_source=True))
    old_ref = put(tmp_path, 'release_reports/old.json', old)
    found, _ = r.historical(tmp_path)
    assert found['source-preflight']['matches_current_source'] is True
    assert not needs_refresh(found['source-preflight'])
    (tmp_path/'pyproject.toml').write_text('[project]\nversion="0.1.0"\n# changed\n')
    found, _ = r.historical(tmp_path)
    assert found['source-preflight']['sha256'] == old_ref['sha256']
    assert needs_refresh(found['source-preflight'])
    current = d.build_release_evidence(tmp_path, d.run_preflight(tmp_path, bind_source=True))
    new_ref = put(tmp_path, 'release_reports/current.json', current)
    # Even a more recently copied historical report must not shadow exact proof.
    import os
    new_path = tmp_path/'release_reports/current.json'
    old_path = tmp_path/'release_reports/old.json'
    latest = new_path.stat().st_mtime + 10
    os.utime(old_path, (latest, latest))
    found, _ = r.historical(tmp_path)
    assert found['source-preflight']['sha256'] == new_ref['sha256']
    assert found['source-preflight']['matches_current_source'] is True


@pytest.fixture
def installation_fixture_receipt(tmp_path,monkeypatch):
    from xml.etree import ElementTree as ET
    from tools import install_recovery_smoke as smoke
    from datetime import datetime,timezone
    monkeypatch.setattr(smoke,'release_source_digest',lambda root:'a'*64)
    directory=tmp_path/smoke.RELEASE_BASE/'run'
    directory.mkdir(parents=True)
    counts={'test_install_user_file_revert':12,'test_install_recovery_inventory':15,
            'test_install_software_rollback':34,'test_install_data_recovery':22,
            'test_install_migrations':15}
    xml=ET.Element('testsuite')
    for selector in smoke.RELEASE_TESTS:
        name=Path(selector).stem
        for i in range(counts.get(name,1)):
            ET.SubElement(xml,'testcase',classname=name+'.TestFixture',name=f'test_{i}')
    witnesses={
        'test_installed_readiness_boundary':['test_windows_native_powershell_driver_and_caller'],
        'test_post_install_verification':['test_real_install_copy_preserves_manifest_and_verifier'],
        'test_installer_recovery_integration':['test_native_nsis_definition_compiles','test_setup_revert_uses_production_swap','test_setup_backup_restore_real_bytes_and_other_lane_untouched'],
        'test_windows_nsis_installer_v7_host_requirements':['test_v7_hard_gates_selected_container_runtime_with_runtime_specific_guidance'],
        'test_managed_install_upgrade':['test_confirmed_replacement_not_builder_preflight_owns_shutdown'],
    }
    for module,tests in witnesses.items():
        for name in tests:
            ET.SubElement(xml,'testcase',classname=module,name=name)
    detail=directory/'pytest.xml'; ET.ElementTree(xml).write(detail)
    row={'schema':'mc.install-recovery-smoke.v1','scope':'disposable-installations-real-storage',
         'release_fixtures':True,'platform':'win32','selectors':list(smoke.RELEASE_TESTS),
         'status':'PASS','exit_code':0,'failures':[],'skipped':[],
         'native_installed_lifecycle':False,'live_state_mutated':False,'financial_replay':False,
         'started_at':datetime.now(timezone.utc).isoformat(),'finished_at':datetime.now(timezone.utc).isoformat(),
         'source_before':'a'*64,'source_after':'a'*64,'junit_sha256':r.sha(detail),
         'total':len(xml),'passed':len(xml)}
    for key,count in [('user_file',12),('cleanup',15),('rollback',34),('recovery',22)]:
        row[key+'_cases']=row[key+'_passed']=count
    path=directory/'report.json';path.write_text(json.dumps(row))
    return path,row,detail,xml


def test_install_fixture_proof_exact_and_stale(tmp_path,monkeypatch,installation_fixture_receipt):
    from tools import install_recovery_smoke as smoke
    path,row,detail,_=installation_fixture_receipt
    proof=checks.installation_fixture_proof(tmp_path,path)
    assert proof['matches_current_source'] is True
    assert proof['native_installed_lifecycle'] is False
    assert proof['detail_sha256']==r.sha(detail)
    monkeypatch.setattr(smoke,'release_source_digest',lambda root:'b'*64)
    assert checks.installation_fixture_proof(tmp_path,path)['matches_current_source'] is False


@pytest.mark.parametrize('change', [{'platform':'linux'},{'release_fixtures':False},
    {'native_installed_lifecycle':True},{'source_after':'b'*64},{'exit_code':1},
    {'status':'FAIL'},{'selectors':[]},{'passed':0},{'live_state_mutated':True}])
def test_install_fixture_refuses_invalid_envelope(tmp_path,installation_fixture_receipt,change):
    path,row,_,_=installation_fixture_receipt
    path.write_text(json.dumps({**row,**change}))
    with pytest.raises(ValueError): checks.installation_fixture_proof(tmp_path,path)


@pytest.mark.parametrize('kind',['missing-suite','missing-witness','failed','skipped','duplicate','tamper'])
def test_install_fixture_refuses_invalid_junit(tmp_path,installation_fixture_receipt,kind):
    from xml.etree import ElementTree as ET
    path,row,detail,xml=installation_fixture_receipt
    if kind=='missing-suite':
        for child in list(xml):
            if child.get('classname','').split('.')[0]=='test_installed_readiness_boundary': xml.remove(child)
    elif kind=='missing-witness': xml.remove(xml[-1])
    elif kind=='failed': ET.SubElement(xml[0],'failure')
    elif kind=='skipped': ET.SubElement(xml[0],'skipped')
    elif kind=='duplicate': xml.append(deepcopy(xml[0]))
    else: xml[0].set('name','tampered')
    ET.ElementTree(xml).write(detail)
    if kind!='tamper':
        row.update(junit_sha256=r.sha(detail),total=len(xml),passed=len(xml))
        path.write_text(json.dumps(row))
    with pytest.raises(ValueError): checks.installation_fixture_proof(tmp_path,path)


def _scoped_installation_receipt(tmp_path, monkeypatch, receipt):
    from tools import install_recovery_smoke as smoke
    path, row, _, _ = receipt
    for relative in (*smoke.RELEASE_TESTS, 'tests/conftest.py',
                     'tests/test_unrelated.py', 'tests/fixtures/fixture.txt',
                     'main_computer/bootstrap/upgrade.py', 'main_computer/config/settings.json',
                     'scripts/windows/installer.ps1', 'tools/install_recovery_smoke.py',
                     'tools/release_acceptance.py', 'pretty_docs/release-acceptance-0.1.0.md',
                     'pretty_docs/requirements.md', 'pyproject.toml'):
        p = tmp_path/relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text('# '+relative)
    snap = smoke.release_fixture_snapshot(tmp_path)
    row.update(source_scope=smoke.RELEASE_FIXTURE_SOURCE_SCOPE, source_manifest=snap['manifest'],
               source_before=snap['digest'], source_after=snap['digest'])
    path.write_text(json.dumps(row))
    return path, row


def test_scoped_install_fixtures_reuse_despite_unrelated_test_and_review_changes(tmp_path, monkeypatch, installation_fixture_receipt):
    from tools import release_harness_source as source
    from tools.release_proof_provenance import needs_refresh
    path, row = _scoped_installation_receipt(tmp_path, monkeypatch, installation_fixture_receipt)
    whole_before = source.scan(tmp_path,progress=lambda _:None)['digest']
    (tmp_path/'tests/test_unrelated.py').write_text('different')
    (tmp_path/'tests/test_new_unrelated.py').write_text('new test')
    (tmp_path/'tools/release_acceptance.py').write_text('new review logic')
    (tmp_path/'pretty_docs/release-acceptance-0.1.0.md').write_text('new release review')
    assert source.scan(tmp_path,progress=lambda _:None)['digest'] != whole_before
    proof = checks.installation_fixture_proof(tmp_path,path)
    assert proof['matches_current_source'] is True
    assert proof['source_scope_comparison']['equivalent'] is True
    assert not needs_refresh(proof)
    assert proof['native_installed_lifecycle'] is False


@pytest.mark.parametrize('relative', ['main_computer/bootstrap/upgrade.py',
    'main_computer/config/settings.json', 'scripts/windows/installer.ps1',
    'tests/test_install_migrations.py', 'tests/conftest.py', 'tests/fixtures/fixture.txt',
    'tools/install_recovery_smoke.py', 'pretty_docs/requirements.md', 'pyproject.toml',
    'main_computer/new_unknown_dependency.py'])
def test_scoped_install_fixtures_require_refresh_for_relevant_or_unknown_changes(tmp_path,monkeypatch,installation_fixture_receipt,relative):
    from tools.release_proof_provenance import needs_refresh, proof_plan
    path, row = _scoped_installation_receipt(tmp_path,monkeypatch,installation_fixture_receipt)
    (tmp_path/relative).write_text('changed')
    proof = checks.installation_fixture_proof(tmp_path,path)
    assert proof['matches_current_source'] is False
    assert proof['source_scope_comparison']['blocking_paths'] == [relative]
    assert needs_refresh(proof)
    plan = proof_plan({'install-release-fixtures':proof}, [], {}, {'PACKAGE/clean-install': ['install-release-fixtures']})
    assert plan['install-release-fixtures']['blocking_paths'] == [relative]


def test_scoped_install_fixtures_deleted_dependency_blocks_reuse(tmp_path,monkeypatch,installation_fixture_receipt):
    path, row = _scoped_installation_receipt(tmp_path,monkeypatch,installation_fixture_receipt)
    relative = 'main_computer/bootstrap/upgrade.py'
    (tmp_path/relative).unlink()
    proof = checks.installation_fixture_proof(tmp_path,path)
    assert proof['source_scope_comparison']['blocking_paths'] == [relative]


@pytest.mark.parametrize('kind', ['altered-digest','missing-selector','unknown-scope','missing-scope','missing-manifest','excluded-path','recorded-drift'])
def test_scoped_install_fixtures_refuse_invalid_scope(tmp_path,monkeypatch,installation_fixture_receipt,kind):
    from tools import install_recovery_smoke as smoke
    path,row = _scoped_installation_receipt(tmp_path,monkeypatch,installation_fixture_receipt)
    if kind == 'altered-digest':
        row['source_manifest']['main_computer/bootstrap/upgrade.py'] = 'a'*64
    elif kind == 'missing-selector':
        row['source_manifest'].pop(smoke.RELEASE_TESTS[0])
        row['source_before'] = row['source_after'] = smoke.release_fixture_digest(row['source_manifest'])
    elif kind == 'unknown-scope': row['source_scope'] = 'unknown'
    elif kind == 'missing-scope': row.pop('source_scope')
    elif kind == 'missing-manifest': row.pop('source_manifest')
    elif kind == 'excluded-path':
        row['source_manifest']['tests/test_unrelated.py'] = 'a'*64
        row['source_before'] = row['source_after'] = smoke.release_fixture_digest(row['source_manifest'])
    else: row['changed_paths_during_run'] = ['main_computer/bootstrap/upgrade.py']
    path.write_text(json.dumps(row))
    with pytest.raises(ValueError): checks.installation_fixture_proof(tmp_path,path)


def test_installation_fixture_selected_test_imports_are_in_scope():
    from tools import install_recovery_smoke as smoke
    # Real current source, not a synthetic selection.
    smoke.release_fixture_snapshot(smoke.ROOT)


@pytest.mark.parametrize('new_import', ['from test_unrelated import helper',
    'from tests import test_unrelated', 'from tools import release_acceptance'])
def test_installation_fixture_refuses_new_unscoped_test_import(tmp_path,monkeypatch,installation_fixture_receipt,new_import):
    from tools import install_recovery_smoke as smoke
    _scoped_installation_receipt(tmp_path,monkeypatch,installation_fixture_receipt)
    (tmp_path/smoke.RELEASE_TESTS[0]).write_text(new_import+'\n')
    with pytest.raises(ValueError,match='INSTALL_FIXTURE_TEST_DEPENDENCY_OUT_OF_SCOPE'):
        smoke.release_fixture_snapshot(tmp_path)
