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
