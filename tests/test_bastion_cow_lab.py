"""Orchestration tests; the native smoke, not these doubles, qualifies CoW."""
import json
from pathlib import Path
import shutil

import pytest

from tools.stable_hub_lab import bastion_cow as cow
from tools.stable_hub_lab import bastion_recovery as lab


def test_checkpoint_files_and_divergence(tmp_path):
    db = tmp_path / 'ledger.sqlite3'
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    lab.initialize(db)
    cow.initialize_workspace(workspace)
    cow.advance(db, workspace)
    assert (workspace / 'products' / 'A.txt').read_text() == '5\n'
    (workspace / 'products' / 'A.txt').write_text('999\n')
    before = lab.inspect(db)
    with pytest.raises(ValueError, match='diverge'):
        cow.advance(db, workspace)
    assert lab.inspect(db) == before


def test_native_backend_rejects_wrong_filesystem(tmp_path, monkeypatch):
    monkeypatch.setattr(cow, 'command', lambda *args, **kw: 'ext4')
    with pytest.raises(ValueError, match='not a mounted Btrfs'):
        cow.Btrfs(tmp_path)


def test_snapshot_flags_and_extent_accounting(tmp_path, monkeypatch):
    calls = []
    def run(*args, **kw):
        calls.append(args)
        if args[0] == 'findmnt': return 'btrfs'
        if args[1:3] == ('property', 'get'): return 'ro=true'
        if args[1:3] == ('filesystem', 'du'):
            return 'Total Exclusive Set shared Filename\n4096 0 4096 asset.bin'
        return ''
    monkeypatch.setattr(cow, 'command', run)
    backend = cow.Btrfs(tmp_path)
    checkpoint, elapsed = backend.snapshot(tmp_path / 'workspace', 'checkpoint-1', readonly=True)
    assert ('btrfs', 'subvolume', 'snapshot', '-r', tmp_path / 'workspace', checkpoint) in calls
    assert elapsed >= 0
    assert backend.extent_usage(checkpoint)['exclusive_bytes'] == 0
    backend.cleanup()
    assert ('btrfs', 'subvolume', 'delete', checkpoint) in calls


def test_failed_preflight_is_reported_not_emulated(tmp_path, monkeypatch):
    def fail():
        raise ValueError('Btrfs unavailable')
    monkeypatch.setattr(cow, 'docker_qualify', fail)
    report = cow.qualify(report_root=tmp_path)
    assert report['ok'] is False
    assert 'Btrfs unavailable' in report['error']
    assert json.loads(Path(report['report']).read_text()) == report


class DirectoryDouble:
    """Only tests the work fixture and checkpoint orchestration, never CoW."""
    def __init__(self, root):
        self.root = root
        self.extent_calls = 0
    def create(self, name):
        dest = self.root / name
        dest.mkdir()
        return dest
    def snapshot(self, source, name, *, readonly):
        dest = self.root / name
        shutil.copytree(source, dest)
        return dest, 0.0
    def extent_usage(self, path):
        self.extent_calls += 1
        return {'total_bytes': cow.ASSET_BYTES, 'exclusive_bytes': 4096 if self.extent_calls == 2 else 0,
                'set_shared_bytes': cow.ASSET_BYTES}


def test_all_checkpoint_recovery_orchestration(tmp_path):
    fs = tmp_path / 'fs'
    metadata = tmp_path / 'metadata'
    fs.mkdir(); metadata.mkdir()
    report = cow.qualification(DirectoryDouble(fs), metadata, cow.LocalFixtureExecutor())
    assert report['ok']
    assert report['execution_backend'] == 'test-local'
    assert not report['native_docker_btrfs_qualified']
    assert len(report['checks']) == 24
    assert all(row['restart'] and row['rollback'] for row in report['checks'])
    assert report['corrupted_checkpoints']
    assert report['final_manifest']['products/F.txt'] == cow.bytes_hash(b'28\n')
    assert (fs / 'checkpoint-7' / 'products' / 'F.txt').read_text() == '29\n'
    assert (fs / 'branch-7' / 'products' / 'F.txt').read_text() == '28\n'


def test_fixture_process_drops_privileges(tmp_path, monkeypatch):
    calls = []
    workspace = tmp_path / 'workspace'
    ledger = tmp_path / 'ledger'
    workspace.mkdir(); ledger.mkdir()
    db = ledger / 'work.sqlite3'
    db.touch()
    def run(*args, **kwargs):
        calls.append(args)
        return json.dumps([4, {'checkpoint': 4}])
    monkeypatch.setattr(cow, 'command', run)
    monkeypatch.setattr(cow.os, 'chown', lambda *args: None, raising=False)
    executor = cow.DockerFixtureExecutor(uid=1000, gid=1000)
    assert executor.advance(db, workspace) == (4, {'checkpoint': 4})
    args = calls[0]
    assert args[:5] == ('setpriv', '--reuid', '1000', '--regid', '1000')
    assert '--bounding-set=-all' in args and '--no-new-privs' in args
    assert '--clear-groups' in args
    assert args[-4:] == ('--docker-child', '--advance', str(db), str(workspace))
    assert executor.invocations == 1


def test_docker_child_rejects_non_btrfs_before_work(tmp_path, monkeypatch):
    monkeypatch.setattr(cow.os, 'geteuid', lambda: 1000, raising=False)
    monkeypatch.setattr(cow, 'command', lambda *a, **k: '9p')
    def forbidden(*args):
        pytest.fail('Non-Btrfs mount must never be written')
    monkeypatch.setattr(cow, 'initialize_workspace', forbidden)
    assert cow.main(['--docker-child', '--workspace-init', str(tmp_path)]) == 1


def test_host_uses_docker_only_and_builds_dependencies(tmp_path, monkeypatch):
    from types import SimpleNamespace
    calls = []
    def command(*args, **kwargs):
        calls.append(args)
        if args[:2] == ('docker', 'info'):
            return 'linux'
        if args[:2] == ('docker', 'build'):
            context = Path(args[-1])
            assert set(p.name for p in context.iterdir()) == {'Dockerfile', 'bastion_cow.py', 'bastion_recovery.py'}
            assert 'btrfs-progs util-linux mount' in (context / 'Dockerfile').read_text()
        return ''
    def run(args, **kwargs):
        calls.append(tuple(args))
        assert args[:3] == ['docker', 'run', '--rm']
        assert args[args.index('--network') + 1] == 'none'
        assert '--mount' not in args and '-v' not in args
        assert '--privileged' in args and args[-1] == '--controller'
        assert kwargs.get('stderr') is None  # stream progress to host
        return SimpleNamespace(returncode=0, stdout=json.dumps({'ok': True, 'native_docker_btrfs_qualified': True}))
    monkeypatch.setattr(cow.shutil, 'which', lambda name: 'docker' if name == 'docker' else None)
    monkeypatch.setattr(cow, 'command', command)
    monkeypatch.setattr(cow.subprocess, 'run', run)
    result = cow.qualify(report_root=tmp_path)
    assert result['ok']
    assert all(args[0] == 'docker' for args in calls)
    assert calls[-2][:3] == ('docker', 'rm', '-f')
    assert calls[-1][:3] == ('docker', 'image', 'rm')


def test_docker_timeout_removes_only_own_container(tmp_path, monkeypatch):
    import subprocess
    calls = []
    def command(*args, **kwargs):
        calls.append(args)
        return 'linux' if args[:2] == ('docker', 'info') else ''
    def run(args, **kwargs):
        calls.append(tuple(args))
        raise subprocess.TimeoutExpired('docker run', 2400)
    monkeypatch.setattr(cow.shutil, 'which', lambda name: 'docker')
    monkeypatch.setattr(cow, 'command', command)
    monkeypatch.setattr(cow.subprocess, 'run', run)
    result = cow.qualify(report_root=tmp_path)
    assert not result['ok'] and not result['native_docker_btrfs_qualified']
    args = next(a for a in calls if a[:2] == ('docker', 'run'))
    name = args[args.index('--name') + 1]
    assert ('docker', 'rm', '-f', name) in calls


def test_native_fixture_cannot_run_as_root():
    with pytest.raises(ValueError, match='must not run as root'):
        cow.DockerFixtureExecutor(uid=0, gid=0)


def test_no_host_native_execution_or_external_mount(tmp_path, monkeypatch):
    monkeypatch.delenv('BASTION_COW_CONTROLLER', raising=False)
    with pytest.raises(ValueError, match='disposable Docker controller'):
        cow.native_qualify()
    def forbidden():
        pytest.fail('Host path option must fail before starting Docker')
    monkeypatch.setattr(cow, 'docker_qualify', forbidden)
    result = cow.qualify(str(tmp_path), report_root=tmp_path)
    assert not result['ok'] and 'no longer supported' in result['error']
