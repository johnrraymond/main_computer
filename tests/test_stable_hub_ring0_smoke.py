"""Smoke orchestration tests; live FDB qualification is the smoke itself."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import stable_hub_ring0_smoke as smoke
from main_computer.stable_hub_topology import load_stable_hub_topology, StableHubTopologyError


def test_generated_topology_is_disposable_and_loopback(tmp_path):
    ports = smoke._ports(4)
    assert len(set(ports)) == 4
    path = smoke._write_topology(tmp_path, 'test', tmp_path / 'isolated.cluster', ports[1:3], ports[3])
    topology = load_stable_hub_topology(path)
    assert topology.cluster_id == topology.storage['namespace'] == 'ring0-smoke-test'
    assert topology.network['network_key'] == 'dev'
    assert topology.network['chain_id'] == '42424242'
    assert topology.storage['cluster_file'] == str(tmp_path / 'isolated.cluster')
    assert len(topology.hubs) == 2
    assert tuple(h.hub_url for h in topology.hubs) == tuple(f'http://127.0.0.1:{p}' for p in ports[1:3])


class Child:
    def __init__(self):
        self.code = None
    def poll(self):
        return self.code
    def terminate(self):
        self.code = 0
    def kill(self):
        self.code = -9
    def wait(self, timeout):
        assert self.code is not None
        return self.code


@pytest.fixture
def isolated(monkeypatch):
    state = SimpleNamespace(events=[], children=[], fail_readiness=False, fail_lifecycle=False,
                            fail_fdb=False, fail_cleanup=False, collision=False, path=None, name=None)
    monkeypatch.setattr(smoke, '_local_docker', lambda options: None)
    monkeypatch.setattr(importlib.util, 'find_spec', lambda name: object())
    monkeypatch.setattr(smoke.fdb, 'ensure_native_client_from_nuget', lambda options: None)
    monkeypatch.setattr(smoke.fdb, 'container_exists', lambda options, name: state.collision)
    def start(options):
        state.events.append('start-fdb')
        state.name = options.fdb_container_name
        if state.fail_fdb:
            raise RuntimeError('injected failure')
        file = Path(options.cluster_file)
        file.write_text(f'docker:docker@127.0.0.1:{options.fdb_port}\n')
        return SimpleNamespace(cluster_file=file)
    monkeypatch.setattr(smoke.fdb, 'start_foundationdb_container', start)
    def popen(command, **kwargs):
        assert command[2:4] == ['-m', 'main_computer.stable_hub']
        assert kwargs['cwd'] == smoke.ROOT
        assert 'MAIN_COMPUTER_STABLE_TEMPORAL_ADDRESS' not in kwargs['env']
        state.events.append('start-hub')
        child = Child()
        state.children.append(child)
        return child
    monkeypatch.setattr(smoke.subprocess, 'Popen', popen)
    def readiness(*, topology_path, timeout):
        state.events.append('readiness')
        state.path = topology_path
        topology = load_stable_hub_topology(topology_path)
        # Public readiness does not disclose storage namespace.
        return {'ok': not state.fail_readiness, 'checks': [{'hub_id': h.hub_id, 'ok': not state.fail_readiness} for h in topology.hubs]}
    monkeypatch.setattr(smoke.lab, 'check_cluster', readiness)
    def verify(*, topology_path, timeout, progress):
        state.events.append('verify')
        assert topology_path == state.path
        progress('first_check', True)
        if state.fail_lifecycle:
            progress('second_check', False)
            raise StableHubTopologyError('secret-example-not-for-report')
        return {'ok': True, 'checks': {'first_check': True}, 'not_qualified': ['paid execution']}
    monkeypatch.setattr(smoke, 'verify_ring0_enrollment', verify)
    def stop(options, name):
        assert all(c.poll() is not None for c in state.children)
        assert name == state.name
        state.events.append('stop-fdb')
    monkeypatch.setattr(smoke.fdb, 'stop_foundationdb_container', stop)
    def run(command, **kwargs):
        assert command[-4:] == ['ps', '-a', '--format', '{{.Names}}']
        return SimpleNamespace(stdout=state.name+'\n' if state.fail_cleanup else 'unrelated-container\n')
    monkeypatch.setattr(smoke.subprocess, 'run', run)
    return state


def test_one_command_lifecycle_and_cleanup(tmp_path, isolated, monkeypatch):
    monkeypatch.setenv('MAIN_COMPUTER_STABLE_TEMPORAL_ADDRESS', 'remote.example')
    report = smoke.run(report_root=tmp_path)
    assert report['ok'] and report['stage'] == 'complete'
    assert report['cleanup'] == {'hubs': True, 'foundationdb': True}
    assert isolated.events == ['start-fdb', 'start-hub', 'start-hub', 'readiness', 'verify', 'stop-fdb']
    assert all(c.poll() is not None for c in isolated.children)
    assert not isolated.path.exists()
    assert json.loads((tmp_path / report['run_id'] / 'report.json').read_text()) == report


@pytest.mark.parametrize('failure,stage', [('fail_fdb', 'foundationdb'), ('fail_readiness', 'hub-readiness'), ('fail_lifecycle', 'enrollment'), ('fail_cleanup', 'complete')])
def test_fail_closed_and_cleanup(tmp_path, isolated, failure, stage):
    setattr(isolated, failure, True)
    report = smoke.run(report_root=tmp_path)
    assert not report['ok'] and report['stage'] == stage
    assert isolated.events[-1] == 'stop-fdb'
    assert all(c.poll() is not None for c in isolated.children)
    assert 'secret-example-not-for-report' not in json.dumps(report)
    if failure in {'fail_fdb', 'fail_readiness'}:
        assert 'verify' not in isolated.events
    if failure == 'fail_lifecycle':
        assert report['checks'] == {'first_check': True, 'second_check': False}
    if failure == 'fail_cleanup':
        assert report['cleanup']['foundationdb'] is False
        assert report['cleanup_container_name'] == isolated.name


def test_name_collision_never_mutates_existing_container(tmp_path, isolated):
    isolated.collision = True
    report = smoke.run(report_root=tmp_path)
    assert not report['ok'] and report['stage'] == 'preflight'
    assert isolated.events == []


def test_missing_docker_fails_before_provisioning(tmp_path, isolated, monkeypatch):
    def unavailable(options):
        raise StableHubTopologyError('Docker CLI unavailable')
    monkeypatch.setattr(smoke, '_local_docker', unavailable)
    report = smoke.run(report_root=tmp_path)
    assert not report['ok'] and report['error'] == 'Docker CLI unavailable'
    assert isolated.events == []
