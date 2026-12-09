"""Fail-closed FA03B evidence and stopped-state checks; never touch a resident."""
from copy import deepcopy
from types import SimpleNamespace
import socket

import pytest

from tools import mcel_slh_dangerous_functional_acceptance as authority
from tools.slh_seh_lab import resident_restart as life
from tools import release_acceptance as release


def authority_report():
    return {'schema': 'mcel.slh.dangerous-functional.v1', 'mode': 'live', 'scope': 'identities',
            'status': 'PASS_LIVE_MUTATIONS', 'safety': {'real_mutation_approval': True,
                'nonowned_identity_mutation': 'FORBIDDEN'},
            'administrator_discovery': {'status': 'VERIFIED', 'device_id': 'resident',
                'basis': 'lms-local-authenticator-signed-session-and-admin-directory'},
            'groups': {'identities': {'administrator_device': 'resident', 'status': 'PASS',
                'lane': 'real-http-mutating', 'cleanup': 'VERIFIED_REMOVED', 'cleanup_errors': [],
                'proved': sorted(authority.AUTHORITY_PROOFS),
                'created': [{'id': f'slhacc-{i}', 'role': role, 'removed': i != 4}
                    for i,role in enumerate(['worker','admin','requester','worker','requester'])]}}}


def restart_snapshot(pid, created, captured):
    return {'status': 'PASS_PREFLIGHT_ONLY', 'restart_evidence': {'schema': life.SCHEMA,
        'process': {'pid': pid, 'created': created}, 'process_stable': True, 'captured_at': captured,
        'readiness_checked_at': captured-1, 'binding': {'wallet_address': 'fixture', 'account_id':'account', 'hub_url':'https://entry.example',
            'chain_id':'42424240', 'cluster_id':'cluster', 'trust_mode':'SYSTEM_TLS'},
        'policy': {'fixture': 'unchanged'}, 'signer_acl': {'platform':'WINDOWS',
        'directory_private': True, 'file_private': True}}}


def lifecycle_report(monkeypatch):
    monkeypatch.setattr(life, 'old_process_gone', lambda _: True)
    return {'schema': life.LIFECYCLE_SCHEMA, 'scope': 'live-resident-windows', 'platform': 'win32',
            'status': 'PASS', 'authorized': True, 'cleanup': 'VERIFIED_RUNNING',
            'checks': dict.fromkeys(life.LIFECYCLE_CHECKS, True), 'stopped_seconds': 10.1,
            'stopped_samples': 11,
            'ui': {k: {'state': state, 'toggle': label, 'enablement':'Disable'} for k,state,label in
                [('before','running','Stop'),('stopped','stopped','Start'),('after','running','Stop')]},
            'restart': life.compare(restart_snapshot(1,100,105), restart_snapshot(2,120,125))}


@pytest.mark.parametrize('proof', sorted(authority.AUTHORITY_PROOFS))
def test_authority_requires_every_proof(proof):
    r = authority_report()
    assert authority.valid_resident_authority(r)
    r['groups']['identities']['proved'].remove(proof)
    assert not authority.valid_resident_authority(r)


@pytest.mark.parametrize('field,value', [('mode','isolated'),('scope','all'),('status','INCOMPLETE')])
def test_authority_scope(field,value):
    r = authority_report(); r[field] = value
    assert not authority.valid_resident_authority(r)


@pytest.mark.parametrize('proof', sorted(life.LIFECYCLE_CHECKS))
def test_lifecycle_requires_every_proof(monkeypatch,proof):
    r = lifecycle_report(monkeypatch)
    assert life.valid_lifecycle(r)
    r['checks'][proof] = False
    assert not life.valid_lifecycle(r)


@pytest.mark.parametrize('field,value', [('stopped_seconds',1),('stopped_samples',1),('authorized',False),
    ('cleanup','STOP_MAY_HAVE_COMMITTED'),('platform','linux'),('scope','isolated')])
def test_lifecycle_refuses_incomplete_scope(monkeypatch,field,value):
    r = lifecycle_report(monkeypatch); r[field] = value
    assert not life.valid_lifecycle(r)


def test_lifecycle_refuses_wrong_ui_and_changed_identity(monkeypatch):
    r = lifecycle_report(monkeypatch)
    wrong = deepcopy(r); wrong['ui']['stopped']['toggle'] = 'Stop'
    assert not life.valid_lifecycle(wrong)
    wrong = deepcopy(r); wrong['restart']['current']['restart_evidence']['binding'] = {'wallet_address':'wrong'}
    assert not life.valid_lifecycle(wrong)
    wrong = deepcopy(r); wrong['restart']['current']['restart_evidence']['process']['created'] = 100
    assert not life.valid_lifecycle(wrong)


def test_stopped_requires_closed_listener_and_gone_child(monkeypatch,tmp_path):
    org = {'state':'stopped','enabled':True,'configured':True,'listening':False,'pid':None}
    ctl = SimpleNamespace(state_dir=tmp_path, _request=lambda *_: {
        'schema':'main-computer.slh-local-status.v1','organization_service':org})
    monkeypatch.setattr(life, 'read_record',lambda _:None)
    monkeypatch.setattr(life,'old_process_gone',lambda _:True)
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0)); listener.listen()
        cfg = {'host':'127.0.0.1','api_port':listener.getsockname()[1]}
        assert not life.stopped_observation(ctl,{},cfg)
    assert life.stopped_observation(ctl,{},cfg)
    org['state']='running'; assert not life.stopped_observation(ctl,{},cfg)
    org['state']='stopped'; monkeypatch.setattr(life,'read_record',lambda _: {'pid':123})
    assert not life.stopped_observation(ctl,{},cfg)


def test_unavailable_listener_table_is_not_proof(monkeypatch,tmp_path):
    ctl = SimpleNamespace(state_dir=tmp_path, _request=lambda *_:{'schema':'main-computer.slh-local-status.v1',
        'organization_service': {'state':'stopped','enabled':True,'configured':True,'listening':False,'pid':None}})
    monkeypatch.setattr(life,'old_process_gone',lambda _:True)
    monkeypatch.setattr(life,'read_record',lambda _:None)
    def unavailable(*args,**kwargs): raise life.psutil.AccessDenied()
    monkeypatch.setattr(life.psutil, 'net_connections', unavailable)
    assert not life.stopped_observation(ctl,{}, {'host':'127.0.0.1','api_port':1234})


def test_live_scope_registered(tmp_path,monkeypatch):
    release.write_json(tmp_path/authority.AUTHORITY_REPORT, authority_report())
    release.write_json(tmp_path/life.LIFECYCLE_REPORT, lifecycle_report(monkeypatch))
    found,bad = release.historical(tmp_path)
    assert 'slh-resident-authority' in found and 'slh-resident-lifecycle' in found and not bad
    def evaluate(): return release.evaluate_functional(tmp_path,observations=(found,bad))['gates']['P0-06']
    assert evaluate()['status'] != 'PASS'
    found.update({'slh-protected-ui':{},'approval':{},'slh-isolated-lifecycle':{}})
    assert evaluate()['status'] == 'PASS'
    del found['slh-protected-ui']; assert evaluate()['subgates']['authority']['status'] != 'PASS'


def test_no_outage_without_authorization(tmp_path):
    r = life.run_lifecycle(authorized=False,report_path=tmp_path/'report.json')
    assert r['status'] == 'INCOMPLETE' and r['cleanup'] == 'NOT_STARTED' and not r['checks']


def test_stop_observation_records_missing_conditions(monkeypatch, tmp_path):
    ctl = SimpleNamespace(state_dir=tmp_path, _request=lambda *_: {
        'schema':'main-computer.slh-local-status.v1', 'organization_service': {
            'state':'stopped','enabled':True,'configured':True,'listening':False,'pid':None}})
    monkeypatch.setattr(life, 'read_record', lambda _: {'pid':8,'created':20})
    monkeypatch.setattr(life, 'old_process_gone', lambda _: False)
    monkeypatch.setattr(life.psutil, 'net_connections', lambda **_: [])
    r = life.stop_observation(ctl, {'pid':7,'created':10}, {'api_port':8899})
    assert not r['verified'] and not r['old_process_gone'] and not r['record_absent']
    assert r['recorded_process'] == {'pid':8,'created':20}
    assert r['listener_table_verified'] and not r['listeners']
    seen = []
    assert not life.await_stopped(ctl, {'pid':7,'created':10}, {'api_port':8899}, seen.append)
    assert seen == [r]  # replacement is immediate failure, not polled away


def test_stop_observation_retries_only_observation_lag(monkeypatch):
    old = {'pid':7,'created':10}
    observation = {'verified':False,'schema_verified':True,'state':'stopped',
                   'enabled':True,'configured':True,'recorded_process':old,'pid':None}
    replies = iter([observation, {**observation,'recorded_process':None,'verified':True}])
    monkeypatch.setattr(life, 'stop_observation', lambda *_: next(replies))
    monkeypatch.setattr(life.time, 'sleep', lambda *_:None)
    seen=[]
    assert life.await_stopped(None, old, {}, seen.append)
    assert len(seen) == 2


def test_recovery_waits_for_verified_new_process(monkeypatch, tmp_path):
    cfg = {'enabled':True}
    replies = iter([{'state':'starting','listening':False,'pid':None},
                    {'state':'running','listening':True,'pid':99,'enabled':True,'configured':True}])
    ctl = SimpleNamespace(state_dir=tmp_path, _request=lambda *_: {
        'schema':'main-computer.slh-local-status.v1','organization_service':next(replies)})
    monkeypatch.setattr(life, 'process_identity', lambda _: {'pid':99,'created':20})
    monkeypatch.setattr(life.time, 'sleep', lambda *_:None)
    seen=[]
    assert life.await_running(ctl, cfg, lambda:cfg, seen.append)
    assert [r['verified'] for r in seen] == [False,True]


def test_recovery_does_not_accept_unrelated_or_changed_process(monkeypatch, tmp_path):
    cfg = {'enabled':True}
    ctl = SimpleNamespace(state_dir=tmp_path, _request=lambda *_: {
        'schema':'main-computer.slh-local-status.v1','organization_service':{
            'state':'running','listening':True,'pid':99,'enabled':True,'configured':True}})
    monkeypatch.setattr(life, 'process_identity', lambda _: {'pid':100,'created':20})
    seen=[]
    assert not life.await_running(ctl, cfg, lambda:cfg, seen.append, timeout=0)
    assert not life.await_running(ctl, cfg, lambda:{'enabled':False}, seen.append, timeout=0)
    assert not any(r['verified'] for r in seen)
