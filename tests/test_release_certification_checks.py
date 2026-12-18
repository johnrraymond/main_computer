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
    p=source(tmp_path);build_zip(tmp_path,p)
    out=tmp_path.parent/'outside-rc01.txt';out.write_text('private')
    try:
        try:
            (tmp_path/'link').symlink_to(out)
        except OSError:
            pytest.skip('Windows symlink creation unavailable without privilege')
        with pytest.raises(ValueError,match='SOURCE_LINK_OR_SPECIAL_FILE'):checks.verify_source_zip(tmp_path,p)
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
    assert found['source-preflight']['current_source_manifest_drift'] == {
        'status':'CHANGED', 'added_paths':[], 'removed_paths':[], 'modified_paths':['pyproject.toml']}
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


# F3F4B: synthetic bytes and receipts exercise admission, not actual Setup.
@pytest.fixture
def setup_case(tmp_path):
    import subprocess
    from main_computer.bootstrap.upgrade import write_inventory
    root = tmp_path / 'repo'; root.mkdir()
    (root / 'pyproject.toml').write_text('[project]\nversion="0.1.0"\n')
    (root / 'start_v2.bat').write_bytes(b'candidate launcher')
    exporter_files = ('export-main-computer-test.ps1', 'export-main-computer-test.py', 'export-main-computer-test-deprecated.ps1')
    for name in exporter_files: (root / name).write_bytes(b'fixture exporter')
    policy=root/r.POLICY;policy.parent.mkdir(parents=True);policy.write_text('fixture policy')
    for args in (['init'], ['add','.'], ['-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-m','fixture']):
        subprocess.run(['git','-C',str(root),*args],check=True,capture_output=True)
    # All outputs are explicitly outside source selection.
    (root / '.git/info/exclude').write_text('release_reports/\nruntime/\n')
    stage = tmp_path / 'stage'; payload = stage / checks.SETUP_PAYLOAD
    payload.mkdir(parents=True)
    for name in ('pyproject.toml','start_v2.bat',*exporter_files):
        (payload/name).write_bytes((root/name).read_bytes())
    manifest = {'schema':'mc.post-install-manifest.v1','version':r.VERSION,'build_id':'a'*32,
                'files':{'start_v2.bat':r.sha(payload/'start_v2.bat')}}
    manifest_path = payload/checks.SETUP_MANIFEST; manifest_path.parent.mkdir(parents=True)
    manifest_path.write_text(json.dumps(manifest))
    (stage/checks.SETUP_METADATA).write_text(json.dumps({'version':r.VERSION,'mode':'nsis-experimental-v7',
        'postInstallVerification':{'buildId':manifest['build_id'],'manifestSha256':r.sha(manifest_path)}}))
    (stage/checks.SETUP_WRAPPER).write_text('fixture wrapper')
    (stage/checks.SETUP_NSI).write_text('fixture NSIS definition')
    package = root/'release_reports'/'Setup.exe'; package.parent.mkdir()
    # Tiny synthetic PE header; no executable is ever launched by these tests.
    package.write_bytes(b'MZ'+b'\0'*58+(64).to_bytes(4,'little')+b'PE\0\0'+b'\0'*64)
    baseline = checks.setup_source(root)
    prepared = checks.prepare_setup_build(root,stage,baseline,r.VERSION)
    checks.seal_setup_build(root,stage,package,prepared)
    verification = checks.verify_setup_candidate(root,package,baseline['commit'],r.VERSION)
    candidate = {'package':{'path':package.relative_to(root).as_posix(),'sha256':r.sha(package),'verification':verification}}
    installed = tmp_path/'installed'
    import shutil
    shutil.copytree(payload,installed)
    write_inventory(installed,checks.expected_installed_inventory(prepared['inventory']))
    return root,stage,package,prepared,candidate,installed


def test_exact_setup_candidate_and_extraction(setup_case):
    root,stage,package,prepared,candidate,installed = setup_case
    assert candidate['package']['verification']['kind']=='nsis-setup-exe'
    assert checks.verify_setup_extraction(stage,package)==prepared['inventory_sha256']
    assert checks.verify_installed_payload(installed,package)==r.digest(checks.expected_installed_inventory(prepared['inventory']))
    cache=stage/checks.SETUP_PAYLOAD/'__pycache__';cache.mkdir();(cache/'x.pyc').write_bytes(b'generated')
    assert checks.verify_setup_extraction(stage,package)==prepared['inventory_sha256']
    (installed/'start_v2.bat').write_bytes(b'changed')
    with pytest.raises(ValueError,match='SETUP_INSTALLED_PACKAGE_BYTES_MISMATCH'):
        checks.verify_installed_payload(installed,package)


@pytest.mark.parametrize('change,reason',[
    ('exe','SETUP_BUILD_IDENTITY_MISMATCH'),('source','CLEAN_GIT_CANDIDATE_REQUIRED'),
    ('inventory','SETUP_BUILD_INVENTORY_MISMATCH'),('extracted','SETUP_EXTRACTED_PAYLOAD_MISMATCH'),
    ('extra','SETUP_EXTRACTED_PAYLOAD_MISMATCH'),('source-payload','SETUP_PAYLOAD_SOURCE_MISMATCH')])
def test_exact_setup_rejects_mismatch(setup_case,change,reason):
    root,stage,package,prepared,candidate,_=setup_case
    if change=='exe': package.write_bytes(package.read_bytes()+b'changed')
    elif change=='source': (root/'start_v2.bat').write_bytes(b'changed')
    elif change=='inventory':
        sidecar=checks.setup_build_path(package);row=json.loads(sidecar.read_text());row['inventory'][checks.SETUP_PAYLOAD+'start_v2.bat']='0'*64;sidecar.write_text(json.dumps(row))
    elif change=='extracted': (stage/checks.SETUP_PAYLOAD/'start_v2.bat').write_bytes(b'changed')
    elif change=='extra': (stage/checks.SETUP_PAYLOAD/'extra.py').write_bytes(b'extra')
    elif change=='source-payload':
        (stage/checks.SETUP_PAYLOAD/'start_v2.bat').write_bytes(b'changed')
    with pytest.raises(ValueError,match=reason):
        if change in ('extra','extracted'): checks.verify_setup_extraction(stage,package)
        elif change=='source-payload': checks.prepare_setup_build(root,stage,prepared['source'],r.VERSION)
        else: checks.verify_setup_candidate(root,package,prepared['source']['commit'],r.VERSION)


def _setup_run(case, op):
    from datetime import datetime, timedelta, timezone
    from main_computer.bootstrap.installed_verification import CHECKS
    root,stage,package,prepared,candidate,_=case
    ident={'install':'1','upgrade':'2','revert':'3'}[op]*32
    base=checks.SETUP_REPORTS/ident
    directory=root/base;directory.mkdir(parents=True)
    t=datetime.now(timezone.utc)-timedelta(minutes=20 if op=='upgrade' else 10)
    start,end=t.isoformat(),(t+timedelta(minutes=1)).isoformat()
    manifest=json.loads((stage/checks.SETUP_PAYLOAD/checks.SETUP_MANIFEST).read_text())
    old={'schema':'mc.post-install-manifest.v1','version':'0.0.9','build_id':'b'*32,'files':{'start_v2.bat':'c'*64}}
    old_data=json.dumps(old).encode();import hashlib
    old_sha=hashlib.sha256(old_data).hexdigest()
    verification=candidate['package']['verification']; new_sha=verification['manifest_sha256']
    install_root=r'C:\fixture\main_computer_test-test-debug'
    journal_path=r'C:\fixture\upgrade-'+('d'*32)+'.json'
    row={'schema':checks.SETUP_PATH_SCHEMA,'run_id':ident,'release_candidate':True,'status':'PASS','operation':op,'mode':'debug','platform':'win32',
         'financial_replay':False,'release_approval':False,'setup_sha256':r.sha(package),'setup_sha256_after':r.sha(package),
         'build_receipt_sha256':verification['build_receipt']['sha256'],'setup_exit_code':0,'native_exit_code':0,'stop_exit_code':0,
         'stop_verified':True,'started_at':start,'finished_at':end,'before_build':None if op=='install' else ('b'*32 if op=='upgrade' else 'a'*32),
         'before_manifest_sha256':None if op=='install' else (old_sha if op=='upgrade' else new_sha),
         'after_build':'b'*32 if op=='revert' else 'a'*32,'installed_manifest_sha256':old_sha if op=='revert' else new_sha,
         'install_root':install_root,'prior_preservation':None if op=='install' else {'moved':'prior'},'release_details':{}}
    def write(name,data):
        path=directory/name;path.write_bytes(data if isinstance(data,bytes) else json.dumps(data).encode());row['release_details'][name]=r.sha(path)
    action={'install':'new','upgrade':'upgrade','revert':'maintenance'}[op]
    write('operation.txt',(f'{ident[:12]}|debug|{op}|{action}|'+('revert' if op=='revert' else '')).encode())
    write('installed-manifest.json',old_data if op=='revert' else (stage/checks.SETUP_PAYLOAD/checks.SETUP_MANIFEST).read_bytes())
    write('native.json',{'schema':'mc.post-install-verification.v1','scope':'installed-baseline','status':'PASS','mode':'debug',
        'build_id':row['after_build'],'manifest_sha256':row['installed_manifest_sha256'],'financial_replay':False,'release_approval':False,
        'started_at':start,'finished_at':end,'checks':{k:{'status':'PASS'} for k in CHECKS}})
    if op!='revert':
        installed=checks.expected_installed_inventory(prepared['inventory'])
        write('installed-package.json',{'schema':'mc.installed-package-files.v1','files':installed})
        row.update(manifest_sha256=new_sha,extracted_inventory_sha256=verification['inventory_sha256'],installed_inventory_sha256=r.digest(installed),startup_exit_code=0,migration_verified=True)
    if op=='upgrade':
        row.update(upgrade_state_verified=True,upgrade_journal=journal_path)
        write('upgrade-journal.json',{'schema':'mc.install-upgrade.v1','status':'INSTALLED_AWAITING_VERIFICATION','root':install_root,'id':'d'*32,'financial_replay':False,'carried_files':{'documents/test.txt':'e'*64},'migration_receipt':{'status':'PASS','financial_replay':False,'stores':[{'owner':'fixture'}]}})
    elif op=='revert':
        row['rollback_source_journal']=journal_path
        result={'root':install_root,'source_journal':journal_path,'current_build':'a'*32,'target_build':'b'*32,'external_state':'retained; never rewound','financial_replay':False}
        for name,apply in [('rollback-preview.json',False),('rollback-apply.json',True)]:
            write(name,{'schema':'mc.install-recovery-command.v1','action':'ROLLBACK','status':'PASS','financial_replay':False,'started_at':start,'finished_at':end,
                       'result':{**result,'writes':apply,**({'startup_verified':True,'state_files_preserved':1} if apply else {})}})
        write('rollback-journal.json',{'schema':'mc.install-software-rollback.v1','status':'COMMITTED','startup_verified':True,**result})
    path=root/base.with_suffix('.json');path.write_text(json.dumps(row))
    return {'path':path.relative_to(root).as_posix(),'sha256':r.sha(path)},row


def test_exact_setup_lifecycle_accepts_only_complete_operations(setup_case):
    root,_,_,_,candidate,_=setup_case
    install,_=_setup_run(setup_case,'install');upgrade,_=_setup_run(setup_case,'upgrade');revert,_=_setup_run(setup_case,'revert')
    assert checks.setup_lifecycle_proof(root,candidate,[install],'PACKAGE/clean-install')['setup_lifecycle_operations']==['install']
    assert checks.setup_lifecycle_proof(root,candidate,[upgrade,revert],'PACKAGE/upgrade-rollback')['setup_lifecycle_operations']==['upgrade','revert']
    with pytest.raises(ValueError,match='EXACT_INSTALLED_CANDIDATE_EVIDENCE_REQUIRED'):
        checks.setup_lifecycle_proof(root,candidate,[upgrade],'PACKAGE/upgrade-rollback')


@pytest.mark.parametrize('change,reason',[
    ('hash','SETUP_LIFECYCLE_RECEIPT_INVALID'),('fresh','SETUP_CLEAN_INSTALL_REQUIRED'),
    ('stop','SETUP_LIFECYCLE_RECEIPT_INVALID'),('detail','EVIDENCE_HASH_MISMATCH'),
    ('native','SETUP_NATIVE_READINESS_INVALID'),('installed','SETUP_INSTALLED_PACKAGE_INVENTORY_MISMATCH'),
    ('chain','SETUP_UPGRADE_ROLLBACK_CHAIN_MISMATCH')])
def test_exact_setup_lifecycle_rejects_invalid_witness(setup_case,change,reason):
    root,_,_,_,candidate,_=setup_case
    op='revert' if change=='chain' else 'install'
    ref,row=_setup_run(setup_case,op);path=root/ref['path']
    directory=path.with_suffix('')
    if change=='hash': row['setup_sha256_after']='0'*64
    elif change=='fresh': row['before_build']='b'*32
    elif change=='stop': row['stop_verified']=False
    elif change=='detail': (directory/'native.json').write_bytes(b'changed')
    elif change=='native':
        p=directory/'native.json';data=json.loads(p.read_text());data['checks']['platform']={'status':'FAIL'};p.write_text(json.dumps(data));row['release_details']['native.json']=r.sha(p)
    elif change=='installed':
        p=directory/'installed-package.json';data=json.loads(p.read_text());data['files'].pop('start_v2.bat');p.write_text(json.dumps(data));row['release_details']['installed-package.json']=r.sha(p)
    elif change=='chain': row['before_manifest_sha256']='0'*64
    path.write_text(json.dumps(row));ref['sha256']=r.sha(path)
    refs=[ref]
    if op=='revert': refs.append(_setup_run(setup_case,'upgrade')[0])
    with pytest.raises((ValueError,RuntimeError),match=reason):
        checks.setup_lifecycle_proof(root,candidate,refs,'PACKAGE/upgrade-rollback' if op=='revert' else 'PACKAGE/clean-install')


def test_setup_seal_refuses_changed_compiler_input(setup_case):
    root,stage,package,prepared,_,_=setup_case
    checks.setup_build_path(package).unlink()
    (stage/checks.SETUP_NSI).write_text('different NSIS definition')
    with pytest.raises(ValueError,match='SETUP_BUILD_INPUT_CHANGED'):
        checks.seal_setup_build(root,stage,package,prepared)
    assert not checks.setup_build_path(package).exists()


def test_setup_executable_integrates_existing_review_gate(setup_case,monkeypatch):
    from datetime import datetime, timedelta, timezone
    root,_,package,prepared,_,_=setup_case
    install,_=_setup_run(setup_case,'install')
    upgrade,_=_setup_run(setup_case,'upgrade');revert,_=_setup_run(setup_case,'revert')
    summary=put(root,'runtime/reports/fixture.json',{'status':'PASS'})
    detail=put(root,'runtime/reports/fixture-detail.json',{'status':'PASS'})
    proof={**summary,'detail_path':detail['path'],'detail_sha256':detail['sha256'],'matches_current_source':True}
    monkeypatch.setattr(checks,'deployment_observation',lambda name,report:r.digest(name))
    review={'schema':r.REVIEW_SCHEMA,'candidate':{'version':r.VERSION,'commit':prepared['source']['commit'],
        'package':{'path':package.relative_to(root).as_posix(),'sha256':r.sha(package)},
        'deployments':{n:{'identity':r.digest(n),'evidence':summary} for n in r.DEPLOYMENTS}}}
    candidate=r.candidate(root,r.source_identity(root),review)
    assert candidate['status']=='PASS',candidate
    assert candidate['package']['verification']['kind']=='nsis-setup-exe'
    t=datetime.now(timezone.utc)-timedelta(seconds=1)
    for name,refs in [('clean-install',[install]),('upgrade-rollback',[upgrade,revert])]:
        _,scope,criterion,*_=next(s for s in r.SPECS['PACKAGE'] if s[0]==name)
        row={'candidate_fingerprint':candidate['fingerprint'],'scope':scope,'criterion_sha256':r.digest(criterion),'status':'PASS','reviewer':'fixture',
             'evidence':[summary,detail,*refs],'started_at':(t-timedelta(seconds=1)).isoformat(),'ended_at':t.isoformat(),
             'command':'fixture','environment':'fixture','network':'isolated','authorized_effects':'none','observed_effects':'none',
             'exit_code':0,'assertions_verified':True,'candidate_binding_verified':True,'cleanup':'PASS'}
        out=r.reviewed(root,candidate,row,scope,criterion,subgate='PACKAGE/'+name,found={'install-release-fixtures':proof})
        assert out['status']=='PASS' and out['setup_lifecycle_runs']
        row['evidence']=[summary,detail]
        with pytest.raises(ValueError,match='EXACT_INSTALLED_CANDIDATE_EVIDENCE_REQUIRED'):
            r.reviewed(root,candidate,row,scope,criterion,subgate='PACKAGE/'+name,found={'install-release-fixtures':proof})


@pytest.mark.parametrize('kind', ['drift', 'baseline-unavailable', 'final-unavailable', 'failed-junit', 'tampered-junit'])
def test_install_fixture_diagnostic_is_never_proof(tmp_path, monkeypatch, installation_fixture_receipt, kind):
    from xml.etree import ElementTree as ET
    path, row = _scoped_installation_receipt(tmp_path, monkeypatch, installation_fixture_receipt)
    _, _, detail, xml = installation_fixture_receipt
    row.update(status='FAIL', error='SOURCE_CHANGED_DURING_RUN', source_after='b'*64,
               changed_paths_during_run=['tools/python3_to_bend2/service_objects.py'])
    if kind == 'baseline-unavailable':
        for key in ('source_before', 'source_scope', 'source_manifest', 'changed_paths_during_run'):
            row.pop(key)
        row.update(error='SOURCE_STABILITY_UNVERIFIED', source_baseline_error='SOURCE_SCAN_TIME_LIMIT')
    elif kind == 'final-unavailable':
        row.pop('source_after'); row.pop('changed_paths_during_run')
        row.update(error='SOURCE_STABILITY_UNVERIFIED', source_final_error='SOURCE_SCAN_TIME_LIMIT')
    elif kind in ('failed-junit', 'tampered-junit'):
        ET.SubElement(xml[0], 'failure')
        ET.ElementTree(xml).write(detail)
        if kind == 'failed-junit':
            row['junit_sha256'] = r.sha(detail)
    path.write_text(json.dumps(row))
    with pytest.raises(ValueError):
        checks.installation_fixture_proof(tmp_path, path)
    if kind.endswith('junit'):
        with pytest.raises(ValueError):
            checks.installation_fixture_diagnostic(tmp_path, path)
    else:
        observation = checks.installation_fixture_diagnostic(tmp_path, path)
        assert observation['functional_result'] == 'PASS'
        assert observation['tests_passed'] == row['passed']
        assert observation['evidence_admitted'] is False
        assert observation['status'] == ('SOURCE_INVALIDATED' if kind == 'drift' else 'RECEIPT_NOT_ADMITTED')


def test_revalidation_continues_after_fixture_drift_and_preflight_unbound(tmp_path, monkeypatch, installation_fixture_receipt):
    from tools import release_proof_provenance as proofs
    from tools.install_recovery_smoke import RELEASE_BASE
    from subprocess import CompletedProcess
    fixture, preflight = 'install-release-fixtures', 'source-preflight'
    path, row = _scoped_installation_receipt(tmp_path, monkeypatch, installation_fixture_receipt)
    row.update(status='FAIL', error='SOURCE_CHANGED_DURING_RUN', source_after='b'*64,
               changed_paths_during_run=['tools/python3_to_bend2/service_objects.py'])
    path.write_text(json.dumps(row))
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {'PACKAGE/clean-install': (fixture,), 'PACKAGE/source-preflight': (preflight,)})
    calls=[]
    def execute(argv, **kwargs):
        calls.append(argv)
        if 'tools.install_recovery_smoke' in argv:
            new=tmp_path/RELEASE_BASE/'new'; new.mkdir()
            (new/'report.json').write_text(json.dumps(row))
            (new/'pytest.xml').write_bytes((path.parent/'pytest.xml').read_bytes())
            return CompletedProcess(argv,1)
        monkeypatch.setattr(d,'run_step',lambda step,**kw:d.StepResult(step.name,step.command,0,'','',0.01))
        result=d.run_preflight(tmp_path,bind_source=False)
        receipt=d.build_release_evidence(tmp_path,result)
        put(tmp_path,'release_reports/rc-test.json',receipt)
        return CompletedProcess(argv,0)
    monkeypatch.setattr(r,'run_observed',execute)
    # Even an apparently admissible older receipt must not cover this failed refresh.
    monkeypatch.setattr(r,'historical',lambda root,**kw:({fixture:{},preflight:{}},[]))
    found,rejected,rows=r.refresh_missing_proofs(tmp_path,{},[])
    assert len(calls)==2 and not found
    assert rows[fixture]['status']=='SOURCE_INVALIDATED'
    assert rows[fixture]['tests_passed']==row['passed']
    assert rows[preflight]['status']=='RECEIPT_NOT_ADMITTED'
    assert rows[preflight]['functional_result']=='PASS'
    assert not rows[fixture]['evidence_admitted'] and not rows[preflight]['evidence_admitted']
    assert {x['key'] for x in rejected}=={fixture,preflight}
    assert r.producer_diagnostic(tmp_path,fixture,r.diagnostic_report_paths(tmp_path,fixture)) is None


# F3G1B8: compare complete original manifests; exemptions are existing leaf
# revisions only and never change the original receipt's fingerprint.
@pytest.mark.parametrize('relative', sorted(checks._INSTALL_FIXTURE_UNRELATED_LEAVES))
def test_install_fixture_reviewed_leaf_revision_reuses_proof(tmp_path, monkeypatch, installation_fixture_receipt, relative):
    from tools import install_recovery_smoke as smoke
    from tools.release_proof_provenance import needs_refresh
    leaf = tmp_path/relative
    leaf.parent.mkdir(parents=True, exist_ok=True)
    leaf.write_text('original leaf')
    path, row = _scoped_installation_receipt(tmp_path, monkeypatch, installation_fixture_receipt)
    original = path.read_bytes()
    leaf.write_text('revised leaf')
    proof = checks.installation_fixture_proof(tmp_path, path)
    assert proof['matches_current_source'] is False
    assert proof['source_provenance'] == 'SCOPED_SOURCE_EQUIVALENT'
    assert proof['source_scope_comparison']['changed_paths'] == [relative]
    assert proof['source_scope_comparison']['blocking_paths'] == []
    assert proof['source_scope_comparison']['scope_exemptions'] == {relative: checks._INSTALL_FIXTURE_UNRELATED_LEAVES[relative]}
    assert not needs_refresh(proof)
    assert path.read_bytes() == original
    assert proof['native_installed_lifecycle'] is False


@pytest.mark.parametrize('mode', ['add', 'delete', 'mixed', 'unknown-sibling'])
def test_install_fixture_exemptions_are_narrow(tmp_path, monkeypatch, installation_fixture_receipt, mode):
    from tools.release_proof_provenance import needs_refresh
    relative = 'tools/mcel_space_captain_smoke.py'
    leaf = tmp_path/relative
    leaf.parent.mkdir(parents=True)
    if mode != 'add': leaf.write_text('original')
    path, row = _scoped_installation_receipt(tmp_path, monkeypatch, installation_fixture_receipt)
    if mode == 'delete': leaf.unlink()
    else: leaf.write_text('new')
    blocked = relative
    if mode == 'mixed':
        blocked = 'main_computer/bootstrap/upgrade.py'
        (tmp_path/blocked).write_text('different')
    elif mode == 'unknown-sibling':
        blocked = 'tools/mcel_space_captain_new.py'
        (tmp_path/blocked).write_text('different')
    proof = checks.installation_fixture_proof(tmp_path, path)
    assert needs_refresh(proof)
    assert proof['source_scope_comparison']['blocking_paths'] == [blocked]


def test_targeted_installation_validation_retains_original_and_final_scope(tmp_path, monkeypatch, installation_fixture_receipt):
    from tools.install_recovery_smoke import RELEASE_BASE
    from tools.release_proof_provenance import SAFE_REFRESH
    from subprocess import CompletedProcess
    key = 'install-release-fixtures'
    path, row = _scoped_installation_receipt(tmp_path, monkeypatch, installation_fixture_receipt)
    # Start without a receipt. The producer writes an authenticated fixture
    # result; later development changes a relevant source path.
    def execute(argv, **kwargs):
        new = tmp_path/RELEASE_BASE/'new'; new.mkdir()
        (new/'report.json').write_bytes(path.read_bytes())
        (new/'pytest.xml').write_bytes((path.parent/'pytest.xml').read_bytes())
        return CompletedProcess(argv,0)
    monkeypatch.setattr(r, 'REQUIRED_PROOFS', {'PACKAGE/clean-install': (key,)})
    monkeypatch.setattr(r, 'run_observed', execute)
    original_historical = r.historical
    discoveries = []
    def discover(root, **kw):
        discoveries.append(kw.get('only_keys'))
        if kw.get('only_keys') is None:
            (root/'main_computer/bootstrap/upgrade.py').write_text('changed after producer')
        return original_historical(root, **kw)
    monkeypatch.setattr(r, 'historical', discover)
    found, rejected, rows = r.refresh_missing_proofs(tmp_path, {}, [])
    assert discoveries == [{key}, None]
    observed = rows[key]
    assert observed['receipt_validation_after_producer']['status'] == 'VALID'
    assert observed['receipt_validation_after_producer']['validator_result']['tests_passed'] == row['passed']
    assert observed['receipt_validation']['status'] == 'SCOPE_BLOCKED'
    assert observed['receipt_validation']['validator_result']['source_scope_comparison']['blocking_paths'] == ['main_computer/bootstrap/upgrade.py']
    assert observed['reason'] == 'RELEVANT_OR_UNCLASSIFIED_SOURCE_CHANGED'
    assert observed['status'] == 'RECEIPT_NOT_ADMITTED' and key not in found
    assert observed['receipt_validation']['certification_evidence'] is False


@pytest.mark.parametrize('artifact', [
    '.venv-diagram/Lib/data.bin',
    'graphify-vs-website-editor-rag-artifacts/run/result.json',
    'tools/worker_browser_acceptance/node_modules/dependency/index.js',
    'tools/worker_browser_acceptance/.cache-synpress/cache.bin',
    'tools/worker_browser_acceptance/.cache/browser.bin',
    'tools/worker_browser_acceptance/test-results/report.json',
    'tools/worker_browser_acceptance/playwright-report/index.html',
    'tools/worker_browser_acceptance/blob-report/report.zip',
    'tools/pkg.egg-info/PKG-INFO',
    'tools/.eggs/cache.bin',
    'tools/htmlcov/index.html',
    '.foundationdb/native-client/fdb.dll',
    'contracts/out/generated.json',
    'contracts/broadcast/receipt.json',
    'deploy/local-platform/generated/compose.yml',
    'deploy/scheduler-lab/output/report.json',
    'generated_component_docs/work/report.md',
    'generated_component_docs/doc-build.json',
    'graphify-decision-suite-full-run-20260730T230049Z.zip',
    'graphify-vs-website-editor-rag-report.json',
])
def test_portable_zip_excludes_local_artifacts_and_rejects_packaged_copy(tmp_path, artifact):
    package = source(tmp_path)
    output = tmp_path / artifact
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(b'local only')
    build_zip(tmp_path, package)
    assert checks.verify_source_zip(tmp_path, package)['files'] == 2
    output.write_bytes(b'changed local output')
    assert checks.verify_source_zip(tmp_path, package)['files'] == 2
    with zipfile.ZipFile(package, 'a') as archive:
        archive.writestr(artifact, output.read_bytes())
    with pytest.raises(ValueError, match='PACKAGE_SOURCE_INVENTORY_MISMATCH'):
        checks.verify_source_zip(tmp_path, package)


@pytest.mark.parametrize('artifact', ['local.secrets', '.main-computer/lab/state.json',
    '.smoke-runs/run/worktree/app.py', 'reports/smoke.json', 'main_computer_test/app.py',
    'worker_live_session_ai/run_fixture.log', 'patch_metadata/verification.json',
    'main_computer/worker_multisession_keys.json'])
def test_portable_package_excludes_root_local_artifacts(tmp_path, artifact):
    package = source(tmp_path)
    path = tmp_path/artifact
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('disposable fixture')
    build_zip(tmp_path, package)
    assert checks.verify_source_zip(tmp_path, package)['files'] == 2
    with zipfile.ZipFile(package, 'a') as z:
        z.writestr(artifact, 'disposable fixture')
    with pytest.raises(ValueError, match='PACKAGE_SOURCE_INVENTORY_MISMATCH'):
        checks.verify_source_zip(tmp_path, package)


def test_setup_build_requires_exporter_payload(setup_case):
    root, stage, package, prepared, *rest = setup_case
    (stage / checks.SETUP_PAYLOAD / 'export-main-computer-test.py').unlink()
    with pytest.raises(ValueError, match='SETUP_EXPORTER_MISSING'):
        checks.prepare_setup_build(root, stage, prepared['source'], r.VERSION)
