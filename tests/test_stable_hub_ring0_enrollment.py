"""Ring 0 regression coverage: real local HTTP/WS, fake transactional FDB.
Actual multi-process FDB qualification is owned by --verify-ring0-enrollment.
"""
from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from main_computer.stable_hub_msk import FoundationDbStableMultiSessionKeyStore, InMemoryStableMultiSessionKeyStore
from main_computer.stable_hub_ring0 import Ring0Registry, Ring0PassError, pass_id
from main_computer.stable_hub_worker_sessions import InMemoryStableWorkerSessionStore, FoundationDbStableWorkerSessionStore
from main_computer.stable_hub_topology import load_stable_hub_topology, StableHubTopologyError
from tools.hub_control.ring0_passes import create_pass, read_pass, local_ring0_topology
from tools.stable_hub_lab import run_lab as lab
from test_stable_hub_worker_live_session import _start_server, _write_test_topology
from test_stable_hub_fdb_atomic_accounting import _FakeDatabase, _FakeFdb

ROOT = Path(__file__).resolve().parents[1]
TOPOLOGY = ROOT / 'deploy/hub-topology/dev-topology.json'
WALLET = '0x' + 'ab' * 20
OTHER = '0x' + 'cd' * 20


def make_pass(tmp_path, wallet=WALLET):
    info = create_pass(network='dev', wallet=wallet, directory=tmp_path)
    return read_pass(Path(info['path']), network='dev')


def test_registry_transitions_wallet_scope_collision_and_privacy(tmp_path):
    topology = load_stable_hub_topology(TOPOLOGY)
    store = InMemoryStableMultiSessionKeyStore()
    registry = Ring0Registry(topology, store)
    other_cluster = Ring0Registry(replace(topology, cluster_id='another-cluster'), store)
    record = make_pass(tmp_path)
    with pytest.raises(Ring0PassError, match='not registered'):
        registry.redeem(record, authenticated_wallet=WALLET)
    assert registry.register(record)['status'] == 'registered'
    assert registry.assigned_ring(WALLET) == 3
    assert registry.assigned_ring(OTHER) == 3
    with pytest.raises(Ring0PassError, match='authenticated wallet'):
        registry.redeem(record, authenticated_wallet=OTHER)
    with pytest.raises(Ring0PassError, match='not registered'):
        other_cluster.redeem(record, authenticated_wallet=WALLET)
    # Recalculating a commitment after changing a bound field is not authority.
    changed = {**record, 'wallet_address': OTHER}
    changed['pass_id'] = pass_id(changed)
    with pytest.raises(Ring0PassError, match='not registered'):
        registry.redeem(changed, authenticated_wallet=OTHER)
    collision = {**make_pass(tmp_path, OTHER), 'slug': record['slug']}
    collision['pass_id'] = pass_id(collision)
    with pytest.raises(Ring0PassError, match='slug already registered'):
        registry.register(collision)
    assert registry.redeem(record, authenticated_wallet=WALLET) == 0
    assert registry.redeem(record, authenticated_wallet=WALLET) == 0
    second = make_pass(tmp_path)
    registry.register(second)
    with pytest.raises(Ring0PassError, match='already has active'):
        registry.redeem(second, authenticated_wallet=WALLET)
    assert registry.assigned_ring(WALLET) == 0
    assert other_cluster.assigned_ring(WALLET) == 3
    assert registry.revoke({'slug': record['slug']})['status'] == 'revoked'
    assert registry.revoke({'pass_id': record['pass_id']})['status'] == 'revoked'
    assert registry.assigned_ring(WALLET) == 3
    with pytest.raises(Ring0PassError, match='revoked'):
        registry.register(record)
    with pytest.raises(Ring0PassError, match='not registered'):
        registry.redeem(record, authenticated_wallet=WALLET)
    assert registry.redeem(second, authenticated_wallet=WALLET) == 0
    # Repeated old-pass revoke must not revoke membership from a different pass.
    registry.revoke({'pass_id': record['pass_id']})
    assert registry.assigned_ring(WALLET) == 0
    assert record['credential'] not in repr(store._ring0_records)
    assert second['credential'] not in repr(store._ring0_records)


def test_cross_hub_http_msk_worker_and_pass_revocation(tmp_path):
    store = InMemoryStableMultiSessionKeyStore()
    workers = InMemoryStableWorkerSessionStore()
    hub1, thread1 = _start_server('dev-hub1', store, workers)
    hub3, thread3 = _start_server('dev-hub3', store, workers)
    path = tmp_path / 'topology.json'
    _write_test_topology(path, hub1_url=f'http://127.0.0.1:{hub1.server_port}', hub3_url=f'http://127.0.0.1:{hub3.server_port}')
    wallet_path = tmp_path / 'wallet.json'
    _, wallet, _, _ = lab._load_or_create_wallet_private_key(wallet_path)
    other_path = tmp_path / 'other.json'
    lab._load_or_create_wallet_private_key(other_path)
    created = create_pass(network='dev', wallet=wallet, directory=tmp_path)
    pass_path = Path(created['path'])
    record = read_pass(pass_path, network='dev')
    registry = hub1.multisession_key_service.ring0_registry
    def msk(*, expected, pass_file=None, wallet_file=wallet_path):
        return lab.build_stable_msk_smoke_result(topology_path=path, wallet_path=wallet_file,
            ring0_pass_path=pass_file, expected_ring=expected, timeout=5)
    def worker(expected, pass_file=None):
        return lab.build_worker_live_session_smoke_result(topology_path=path, wallet_path=wallet_path,
            ring0_pass_path=pass_file, expected_ring=expected, timeout=5)
    try:
        assert msk(expected=3)['ok']
        assert worker(3)['ok']
        with pytest.raises(StableHubTopologyError, match='not registered and active'):
            msk(expected=0, pass_file=pass_path)
        registry.register(record)
        assert msk(expected=3)['ok']
        with pytest.raises(StableHubTopologyError, match='does not belong to authenticated wallet'):
            msk(expected=0, pass_file=pass_path, wallet_file=other_path)
        assert worker(0, pass_path)['ok']
        issued = msk(expected=0, pass_file=pass_path)
        assert issued['ok'] and record['credential'] not in json.dumps(issued)
        assert record['credential'] not in json.dumps(store.load())
        assert worker(0)['ok']
        # No FDB acceptance transaction exists in this test store. Ring 0
        # execution cannot be authorized on it despite admitted membership.
        assert registry.assigned_ring_for_acceptance(wallet, workers) == 3
        hub3.multisession_key_service.ring0_registry.revoke({'pass_id': record['pass_id']})
        auth = {'multisession_authorization': {'kind': 'multisession_key', 'multisession_key_id': issued['multisession_key_id']}}
        for hub in (hub1, hub3):
            validation = lab._post_json_url(f'http://127.0.0.1:{hub.server_port}/api/hub/v1/credits/multisession-keys/validate', auth, timeout=5)
            assert validation['valid'] and validation['assigned_ring'] == 3
        with pytest.raises(StableHubTopologyError, match='not registered and active'):
            msk(expected=0, pass_file=pass_path)
        assert worker(3)['ok']
    finally:
        for server in (hub1, hub3):
            server.shutdown()
            server.server_close()
        for thread in (thread1, thread3):
            thread.join(timeout=2)


def test_fake_fdb_revocation_conflicts_with_accepted_work_transaction(tmp_path):
    topology = load_stable_hub_topology(TOPOLOGY)
    db, fdb = _FakeDatabase(), _FakeFdb()
    msk_a = FoundationDbStableMultiSessionKeyStore(cluster_file='local.cluster', namespace='test')
    msk_b = FoundationDbStableMultiSessionKeyStore(cluster_file='local.cluster', namespace='test')
    worker = FoundationDbStableWorkerSessionStore(cluster_file='local.cluster', namespace='test')
    for store in (msk_a, msk_b, worker):
        store._opened, store._fdb, store._db = True, fdb, db
    registry = Ring0Registry(topology, msk_a)
    remote = Ring0Registry(topology, msk_b)
    record = make_pass(tmp_path)
    registry.register(record)
    registry.redeem(record, authenticated_wallet=WALLET)
    assert remote.assigned_ring(WALLET) == 0
    assert record['credential'].encode() not in b''.join(db.data.values())
    seen = []
    def durable_acceptance():
        ring = registry.assigned_ring_for_acceptance(WALLET, worker)
        seen.append(ring)
        if ring == 0:
            # Independent transaction commits revocation after the admission
            # read but before accepted-work commit. Retry must now deny work.
            remote.revoke({'slug': record['slug']})
            tr = worker.current_ring0_acceptance_transaction(msk_a)
            tr[b'accepted-work-test-marker'] = b'accepted'
        return ring
    assert worker.atomic(durable_acceptance) == 3
    assert seen == [0, 3] and db.conflicts == 1
    assert b'accepted-work-test-marker' not in db.data
    assert remote.assigned_ring(WALLET) == 3
    wrong = FoundationDbStableWorkerSessionStore(cluster_file='other.cluster', namespace='test')
    assert registry.assigned_ring_for_acceptance(WALLET, wrong) == 3


def test_real_harness_subprocess_creation_and_plan(tmp_path):
    cmd = [sys.executable, str(ROOT / 'hub_mutate_harness.py')]
    def run(*args):
        return subprocess.run([*cmd, *args], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    created = run('create-ring0-pass', '--network', 'dev', '--wallet', WALLET)
    assert created.returncode == 0, created.stderr
    info = json.loads(created.stdout)
    path = Path(info['path'])
    record = json.loads(path.read_text())
    assert record['credential'] not in created.stdout
    assert path.name == f"ring0-pass-{WALLET}-{record['slug']}.json"
    result = run('register-ring0-pass', '--network', 'dev', str(path), '--ring0-topology', str(TOPOLOGY))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['status'] == 'PLAN_ONLY_LOCAL_REGISTRY'
    for reference in [str(path), record['slug'], record['pass_id']]:
        result = run('revoke-ring0-pass', '--network', 'dev', reference, '--ring0-topology', str(TOPOLOGY))
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)['registry_verified'] is False
    assert run('revoke-ring0-pass', '--network', 'dev', str(path), '--execute-mutations').returncode != 0
    with pytest.raises(Ring0PassError, match='local dev'):
        local_ring0_topology(ROOT / 'deploy/hub-topology/mainnet-topology.json', network='mainnet')
