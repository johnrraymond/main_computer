"""FA04 evidence/guard regression tests; no live access or resident mutations."""
from copy import deepcopy
import json
from pathlib import Path

import pytest
from tools import fa04_seh_acceptance as f
from tools import release_acceptance as release
from tools.mcel_worker_approval_live import permitted, ENROLLMENT
from tools.mcel_worker_identity_live_acceptance import ProbeFailure
from tools.mcel_functional_auth import ORIGIN


def primary():
    return {'uri':'wss://fixture.example','signingIdentitySha256':'a'*64,
            'health':{'path':'/healthz','http_status':200,'service_verified':True,'live':True},
            'readiness':{'path':'/readyz','http_status':200,'service_verified':True,'slh_connected':True}}


def lifecycle_tests():
    # Use real collection witnesses, not a fabricated aggregate PASS count.
    cases=[]
    for path in f.LIFECYCLE_TESTS:
        module=Path(path).stem
        text=(f.ROOT/path).read_text()
        cases.extend({'module':module,'name':name,'outcome':'passed'} for name in f.WITNESSES
                     if 'def '+name+'(' in text)
    return {'returncode':0,'targets':list(f.LIFECYCLE_TESTS),'cases':cases}


def scope_tests():
    return {'returncode':0,'targets':list(f.SCOPE_TESTS), 'cases':[
        {'module':Path(t.split('::')[0]).stem,'name':t.split('::')[1],'outcome':'passed'} for t in f.SCOPE_TESTS]}


def browser_report(methods=f.METHODS):
    return {'schema':'mcel.worker.identity-live.v1','status':'PASS','stage':'complete',
            'scope':'canonical-worker-remote-seh-disposable-approval','remoteTransport':'seh',
            'remoteEndpoint':'wss://fixture.example','organizationCleanup':'REMOVED','sessionCleanup':'REVOKED',
            'localTestIdentityRetained':True,'checks':dict.fromkeys(f.REMOTE_CHECKS,True),
            'remoteSurfaceScope':{'runtimeMethods':sorted(methods),'servedIrMatchesSource':True,
                                  'persistentRemoteConnect':'NOT_SHIPPED_IN_CANONICAL_UI'}}


def lifecycle_report():
    return {'schema':f.SCHEMA,'scope':'isolated-seh-lifecycle','status':'PASS','stage':'complete','productionDeploymentMutations':'NONE',
            'primaryBefore':primary(),'primaryAfter':primary(),'tests':lifecycle_tests()}


def remote_report(methods=f.METHODS):
    return {'schema':f.SCHEMA,'scope':'live-canonical-worker-remote-seh','status':'PASS','stage':'complete',
            'productionDeploymentMutations':'NONE','authorized':True,'residentPeerVerified':True,
            'primaryBefore':primary(),'primaryAfter':primary(),'scopeTests':scope_tests(),'browser':browser_report(methods)}


@pytest.mark.parametrize('change',['missing-witness','skipped','failure','lost-primary','different-primary','deployment-mutation'])
def test_lifecycle_requires_complete_scoped_evidence(change):
    r=lifecycle_report();assert f.valid_lifecycle(r)
    if change=='missing-witness':r['tests']['cases'].pop()
    elif change=='skipped':r['tests']['cases'][0]['outcome']='skipped'
    elif change=='failure':r['tests']['returncode']=1
    elif change=='lost-primary':r['primaryAfter']['readiness']['slh_connected']=False
    elif change=='different-primary':r['primaryAfter']['uri']='wss://elsewhere.example'
    else:r['productionDeploymentMutations']='UNKNOWN'
    assert not f.valid_lifecycle(r)


@pytest.mark.parametrize('key',sorted(f.REMOTE_CHECKS))
def test_remote_requires_each_browser_witness(key):
    r=remote_report();assert f.valid_remote(r)
    r['browser']['checks'][key]=False
    assert not f.valid_remote(r)


@pytest.mark.parametrize('field,value',[('remoteTransport','local'),('remoteEndpoint','wss://wrong.example'),
                                       ('organizationCleanup','ATTEMPTED_REVIEW_REQUIRED'),('sessionCleanup','UNVERIFIED')])
def test_remote_requires_exact_target_and_cleanup(field,value):
    r=remote_report();r['browser'][field]=value
    assert not f.valid_remote(r)


def test_remote_refuses_unknown_scope():
    r=remote_report();r['browser']['remoteSurfaceScope']['runtimeMethods'].append('connectRemoteWorker')
    assert not f.valid_remote(r)
    r=remote_report();r['residentPeerVerified']=False
    assert not f.valid_remote(r)


def test_remote_guard_only_accepts_owned_identity_and_exact_relay():
    args={'device':'worker-e2e-test','label':'fixture','admin':'resident','requests':set(),
          'transport':'seh','endpoint':'wss://fixture.example'}
    body={'action':'request','arguments':{'deviceId':args['device'],'transport':'seh','endpoint':args['endpoint']}}
    def ok(b):return permitted(ORIGIN+ENROLLMENT,'POST',json.dumps(b),**args)
    assert ok(body)
    assert ok({**body,'action':'status'})
    assert not ok({**body,'action':'connect'})
    for key,value in [('deviceId','foreign'),('transport','local'),('endpoint','wss://other.example')]:
        assert not ok({**body,'arguments':{**body['arguments'],key:value}})


def test_actual_canonical_scope_matches_source():
    from main_computer.mcel_worker_application import compile_worker_application
    ir,_=compile_worker_application()
    scope=f.remote_surface_scope(ir)
    assert scope['persistentRemoteConnect']=='NOT_SHIPPED_IN_CANONICAL_UI'
    assert scope['runtimeMethods']==sorted(f.METHODS)
    assert len(f.HISTORICAL_METHODS)==24 and len(f.METHODS)==50
    assert f.HISTORICAL_METHODS < f.METHODS
    # A served IR matching newly altered authored source must still fail review.
    from main_computer import mcel_worker_application as worker
    from unittest.mock import patch
    added=deepcopy(ir)
    added['capabilities'][0]['operations'].append({'runtimeMethod':'connectRemoteWorker'})
    with patch.object(worker,'compile_worker_application',return_value=(added,None)):
        with pytest.raises(ProbeFailure,match='REMOTE_UI_CAPABILITY_SCOPE_CHANGED'):
            f.remote_surface_scope(added)
    altered=deepcopy(ir);altered['capabilities'][0]['operations'][0]['runtimeMethod']='connectRemoteWorker'
    with pytest.raises(ProbeFailure):f.remote_surface_scope(altered)


@pytest.mark.parametrize('methods',[f.HISTORICAL_METHODS,f.METHODS])
def test_reviewed_inventory_discovered_without_candidate_certification(tmp_path,methods):
    r=remote_report(methods)
    assert f.valid_remote(r)
    assert f.valid_remote(r,require_current_scope=True)==(methods==f.METHODS)
    dest=tmp_path/f.REMOTE;dest.parent.mkdir(parents=True);dest.write_text(json.dumps(r))
    found,rejected=release.historical(tmp_path,include_release=False)
    assert 'fa04-remote-ui' in found and not rejected


@pytest.mark.parametrize('methods',[f.METHODS-{'executeWalletConnect'},
                                     f.HISTORICAL_METHODS|{'executeWalletConnect'},
                                     f.HISTORICAL_METHODS|{'connectRemoteWorker'},
                                     f.METHODS|{'connectRemoteWorker'}])
def test_remote_refuses_unreviewed_inventory(methods):
    r=remote_report(methods)
    assert not f.valid_remote(r)
    assert not f.valid_remote(r,require_current_scope=True)


def test_new_live_run_refuses_historical_inventory(monkeypatch):
    from tools import mcel_worker_approval_live as approval
    monkeypatch.setattr(f,'primary',primary)
    monkeypatch.setattr(f,'verify_resident_peer',lambda uri,evidence:True)
    monkeypatch.setattr(f,'run_tests',lambda targets:scope_tests())
    monkeypatch.setattr(approval,'run_approval',lambda **kw:browser_report(f.HISTORICAL_METHODS))
    r=f.run('remote-ui',authorized=True)
    assert r['status']=='INCOMPLETE' and r['reason']=='EVIDENCE_NOT_VERIFIED'


def test_remote_requires_authorization_before_any_primary_probe(monkeypatch):
    monkeypatch.setattr(f,'primary',lambda:pytest.fail('unexpected primary access'))
    r=f.run('remote-ui');assert r['status']=='INCOMPLETE' and r['stage']=='authorization-required'


def test_primary_postflight_runs_on_isolated_failure(monkeypatch):
    calls=[]
    monkeypatch.setattr(f,'primary',lambda:(calls.append('primary'),primary())[1])
    monkeypatch.setattr(f,'run_tests',lambda targets:{'targets':list(targets),'returncode':1,'cases':[]})
    r=f.run('lifecycle');assert r['status']=='INCOMPLETE' and calls==['primary','primary']


def test_reports_registered_and_prior_isolated_evidence_still_required(tmp_path):
    for path,r in [(f.LIFECYCLE,lifecycle_report()),(f.REMOTE,remote_report())]:
        dest=tmp_path/path;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(json.dumps(r))
    found,rejected=release.historical(tmp_path,include_release=False)
    assert {'fa04-seh-lifecycle','fa04-remote-ui'} <= set(found)
    assert not rejected
    result=release.evaluate_functional(tmp_path,observations=(found,rejected))
    assert result['gates']['P0-07']['subgates']['lifecycle']['status']!='PASS'
    assert result['gates']['P0-08']['subgates']['remote-ui']['status']=='PASS'
    found['seh-isolated-lifecycle']={}
    result=release.evaluate_functional(tmp_path,observations=(found,rejected))
    assert result['gates']['P0-07']['subgates']['lifecycle']['status']=='PASS'


def test_peer_checks_use_production_connection_and_never_expose_pin(tmp_path,monkeypatch):
    from main_computer import mcel_worker_enrollment as w
    from main_computer.mcel_seh_remote_client import RemoteSEHClient
    import ssl
    path=tmp_path/'trusted-remote-seh-slh.json'
    uri='wss://fixture.example'
    pin='c'*64
    path.write_text(json.dumps({'seh:'+uri:pin}))
    (tmp_path/'managed-tls-cert.pem').write_text('-----BEGIN CERTIFICATE-----\nYQ==\n-----END CERTIFICATE-----\n')
    monkeypatch.setattr(w,'slh_state_dir',lambda:tmp_path)
    monkeypatch.setattr(w,'read_config',lambda _:dict(enabled=True,configured=True,host='127.0.0.1',api_port=8899))
    monkeypatch.setattr(w,'RemoteSEHClient',lambda:RemoteSEHClient(trust_path=path))
    calls=[]
    class Conn:
        def close(self):pass
    def connection(host,port,actual_pin,**kwargs):
        calls.append(port)
        if port==443:assert actual_pin==pin
        return Conn(),actual_pin
    monkeypatch.setattr(w,'_connection',connection)
    monkeypatch.setattr(w,'_json_request',lambda *a,**kw:{'schema':'main-computer.slh-org-identity.v1','service_fingerprint':'b'*64})
    r={};assert f.verify_resident_peer(uri,r)
    assert calls==[8899,443] and r['sameResidentIdentity']
    assert r['context']['pinPresent'] and r['context']['pinValid']
    assert pin not in json.dumps(r)
    path.write_text('{}');r={}
    with pytest.raises(w.NetworkConnectionError,match='SLH_PAIRING_REQUIRED'):
        f.verify_resident_peer(uri,r)
    assert r['failedTransport']=='seh' and r['failedOperation']=='resolve-transport'
    assert r['seh']['actualPinPresent'] is False and r['seh']['actualPinValid'] is False
    assert r['seh']['actualTrustPath']==str(path) and r['seh']['actualTrustKey']=='seh:'+uri
    assert calls==[8899,443,8899]
    assert r['local']['status']=='PASS' and r['seh']['status']=='FAIL'


def test_remote_pre_and_post_scope_must_both_verify(monkeypatch):
    from main_computer.mcel_slh_network_client import NetworkConnectionError
    from tools import mcel_worker_approval_live as approval
    calls=[]
    monkeypatch.setattr(f,'primary',primary)
    def verify(uri,evidence):
        calls.append('peer');evidence['witness']=len(calls)
        if len(calls)>1:raise NetworkConnectionError('SLH_PAIRING_REQUIRED',409)
        return True
    def tests(targets):
        calls.append('tests');return scope_tests()
    monkeypatch.setattr(f,'verify_resident_peer',verify)
    monkeypatch.setattr(f,'run_tests',tests)
    monkeypatch.setattr(approval,'run_approval',lambda **kw:pytest.fail('browser reached without verified pairing'))
    r=f.run('remote-ui',authorized=True)
    assert calls==['peer','tests','peer']
    assert r['stage']=='resident-peer-after-scope-tests' and r['reason']=='SLH_PAIRING_REQUIRED'
    assert r['peerBeforeScope']['witness']==1 and r['peerAfterScope']['witness']==3
    assert r['status']=='INCOMPLETE' and f.primary_preserved(r)
    assert not f.valid_remote(r)


def test_remote_peer_baseline_failure_stops_before_scope_tests(monkeypatch):
    from main_computer.mcel_slh_network_client import NetworkConnectionError
    monkeypatch.setattr(f,'primary',primary)
    def verify(uri,evidence):
        raise NetworkConnectionError('SLH_PAIRING_REQUIRED',409)
    monkeypatch.setattr(f,'verify_resident_peer',verify)
    monkeypatch.setattr(f,'run_tests',lambda *a:pytest.fail('scope tests ran despite failed baseline'))
    r=f.run('remote-ui',authorized=True)
    assert r['stage']=='resident-peer-before-scope-tests' and r['reason']=='SLH_PAIRING_REQUIRED'
    assert 'scopeTests' not in r and 'browser' not in r
    assert f.primary_preserved(r)


def test_remote_peer_success_continues_to_actual_browser_contract(monkeypatch):
    from tools import mcel_worker_approval_live as approval
    calls=[]
    monkeypatch.setattr(f,'primary',primary)
    monkeypatch.setattr(f,'verify_resident_peer',lambda uri,evidence:(calls.append('peer'),True)[1])
    monkeypatch.setattr(f,'run_tests',lambda targets:(calls.append('tests'),scope_tests())[1])
    def browser(**kw):
        assert kw=={'transport':'seh','endpoint':'wss://fixture.example'}
        calls.append('browser');return browser_report()
    monkeypatch.setattr(approval,'run_approval',browser)
    r=f.run('remote-ui',authorized=True)
    assert calls==['peer','tests','peer','browser'] and f.valid_remote(r)
