"""Explicit recovery of the observed healthy-container / stalled-publish path."""
from contextlib import nullcontext
from urllib.error import URLError
from types import SimpleNamespace
import pytest
from main_computer import gofer_service as g
from tools import mcel_email_gofer_migrate as migrate
from tools import mcel_email_rfc_functional as rfc

CID = 'a' * 64
REC = {'installation': 'owned', 'port': 52475}

@pytest.fixture
def fixture(monkeypatch):
    f = SimpleNamespace(health=['HEALTHY'], internal='HEALTHY', calls=[], started='old', cid=CID, ticks=0, recover=True)
    def inspect(record, *, require_running):
        assert record == REC and require_running
        return {'Id': f.cid, 'State': {'StartedAt': f.started}}
    def health(record):
        assert record == REC
        f.calls.append('health')
        return f.health.pop(0) if len(f.health) > 1 else f.health[0]
    def tcp(addr, timeout):
        assert addr == ('127.0.0.1', REC['port'])
        f.calls.append('tcp')
        return nullcontext()
    def docker(*args, **kwargs):
        f.calls.append(args[:2])
        assert args[1] == CID
        if args[0] == 'exec':
            assert args[2:4] == ('node', '-e')
            return f.internal
        assert args == ('restart', CID)
        f.started = 'new'
        if f.recover: f.health = ['HEALTHY']
        return CID
    def monotonic():
        f.ticks += 10
        return f.ticks
    monkeypatch.setattr(g, 'inspect', inspect)
    monkeypatch.setattr(g, '_published_health', health)
    monkeypatch.setattr(g.socket, 'create_connection', tcp)
    monkeypatch.setattr(g, 'docker', docker)
    monkeypatch.setattr(g, 'time', SimpleNamespace(monotonic=monotonic, sleep=lambda _:None))
    return f

def test_healthy_path_never_restarts(fixture):
    assert g._recover_published_endpoint(REC) == 'HEALTHY'
    assert fixture.calls == ['health']

def test_transient_does_not_restart(fixture):
    fixture.health = ['TIMEOUT', 'HEALTHY']
    assert g._recover_published_endpoint(REC) == 'TRANSIENT_RECOVERED'
    assert fixture.calls == ['health', 'tcp', ('exec', CID), 'health']

def test_recovery_exact_container_once(fixture):
    fixture.health = ['TIMEOUT']
    assert g._recover_published_endpoint(REC) == 'RESTARTED'
    assert fixture.calls == ['health', 'tcp', ('exec', CID), 'health', ('restart', CID), 'health']

def test_persistent_failure_never_restarts_twice(fixture):
    fixture.health = ['TIMEOUT']; fixture.recover = False
    with pytest.raises(g.GoferError, match='RECOVERY_FAILED'):
        g._recover_published_endpoint(REC)
    assert fixture.calls.count(('restart', CID)) == 1

@pytest.mark.parametrize('value', ['UNHEALTHY', '', 'HEALTHY\nother'])
def test_internal_failure_never_restarts(fixture, value):
    fixture.health = ['TIMEOUT']; fixture.internal = value
    with pytest.raises(g.GoferError, match='INTERNAL_HEALTH_UNVERIFIED'):
        g._recover_published_endpoint(REC)
    assert ('restart', CID) not in fixture.calls

def test_no_tcp_never_restarts(fixture, monkeypatch):
    fixture.health = ['TIMEOUT']
    def fail(*a, **k): raise ConnectionRefusedError()
    monkeypatch.setattr(g.socket, 'create_connection', fail)
    with pytest.raises(g.GoferError, match='TCP_UNREACHABLE'):
        g._recover_published_endpoint(REC)
    assert ('restart', CID) not in fixture.calls

def test_container_change_never_restarts(fixture, monkeypatch):
    fixture.health = ['TIMEOUT']
    old = g.inspect
    n = 0
    def changed(*a, **k):
        nonlocal n
        n += 1
        if n == 2: fixture.cid = 'b'*64
        return old(*a, **k)
    monkeypatch.setattr(g,'inspect',changed)
    with pytest.raises(g.GoferError, match='CONTAINER_CHANGED'):
        g._recover_published_endpoint(REC)
    assert ('restart', CID) not in fixture.calls

@pytest.mark.parametrize('status,reason,expected', [(200,None,'HEALTHY'),(503,None,'GOFER_PUBLISHED_HEALTH_REJECTED'),(None,TimeoutError(),'TIMEOUT'),(None,URLError(TimeoutError()),'TIMEOUT'),(None,URLError(ConnectionRefusedError()),'GOFER_PUBLISHED_ENDPOINT_UNREACHABLE')])
def test_host_probe_classifies_narrowly(monkeypatch,status,reason,expected):
    def call(*a, **k):
        if reason: raise reason
        return status,{},b''
    monkeypatch.setattr(g,'Client',lambda r:SimpleNamespace(call=call))
    if expected.startswith('GOFER_'):
        with pytest.raises(g.GoferError,match=expected):g._published_health(REC)
    else: assert g._published_health(REC)==expected

@pytest.mark.parametrize('initial,fail,expected_calls', [
    ('HEALTHY',TimeoutError(),['recover','verify','recover','verify']),
    ('RESTARTED',TimeoutError(),['recover','verify']),
    ('HEALTHY',g.GoferError('GOFER_ATOMIC_UPGRADE_LOCAL_PERSISTENCE_UNVERIFIED'),['recover','verify']),
    ('HEALTHY',None,['recover','verify']),
])
def test_install_recovery_does_not_bypass_witness(monkeypatch,initial,fail,expected_calls):
    calls=[]
    def verify(*a):
        calls.append('verify')
        if fail and calls.count('verify')==1: raise fail
    def recover(*a):
        calls.append('recover');return initial if calls.count('recover')==1 else 'RESTARTED'
    monkeypatch.setattr(migrate,'verify_cutover_store',verify)
    monkeypatch.setattr(g,'_recover_published_endpoint',recover)
    if fail and (initial=='RESTARTED' or isinstance(fail,g.GoferError)):
        with pytest.raises(type(fail)):migrate.verify_upgrade_store(None,REC,None)
    else:migrate.verify_upgrade_store(None,REC,None)
    assert calls==expected_calls

def test_cleanup_defers_provider_cleanup_when_gofer_recovery_fails(tmp_path,monkeypatch):
    calls=[]
    class Journal:
        data={'suite':'docker'}
        def set(self,**kw):self.data.update(kw)
    def fail(*a):raise g.GoferError('GOFER_PUBLISHED_ENDPOINT_RECOVERY_FAILED')
    monkeypatch.setattr(g,'recover_published_endpoint',fail)
    monkeypatch.setattr(rfc,'remove_accounts',lambda *a:calls.append('remove'))
    j=Journal();report=rfc.Report(tmp_path,'docker')
    rfc.cleanup(tmp_path,report,j,SimpleNamespace(cleanup=lambda:calls.append('provider')),None,{})
    assert calls==[] and j.data['cleanup_verified'] is False
    assert report.data['checks']['cleanup-gofer-enrollments']['status']=='BLOCKED'
    assert report.data['checks']['cleanup-provider-resources']['error']=='RFC_PROVIDER_CLEANUP_DEFERRED_GOFER_ENROLLMENTS_UNVERIFIED'
