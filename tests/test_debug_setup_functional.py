"""Exercise the campaign's actual fixture and evidence checks; native Setup is a live gate."""
import shutil
from pathlib import Path

import pytest

from tools import verify_debug_setup as F


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setattr(F.R, 'resolve_target', lambda mode, root: root)
    monkeypatch.setattr(F.R, 'require_no_package_collision', lambda root, owners: None)
    monkeypatch.setattr(F.R, 'verify_backup', lambda path: F.R.read_json(path / 'manifest.json'))
    def create(*, existing=True, fresh=False, corrupt=False, fail_at=None):
        root = tmp_path / 'debug'
        setup = tmp_path / 'Setup.exe'
        setup.write_bytes(b'fixture setup')
        c = F.Campaign(setup, root, tmp_path / 'reports', tmp_path / 'backups', fresh=fresh)
        def build(value):
            F.R.atomic_json(root / 'scripts/windows/post-install-manifest.json', {'build_id': value})
        if existing:
            build('A')
        calls = []
        def invoke(op, *, backup=None, fresh=False):
            before = c.build() if root.exists() else None
            calls.append((op, fresh))
            if op == fail_at:
                raise RuntimeError('fixture failure')
            record = {'before_build': before}
            if op == 'Install':
                if root.exists():
                    root.rename(tmp_path / 'archived-debug')
                build('B')
            elif op == 'Backup':
                target = backup / 'backup-fixture'
                owners = {owner: {'files': {}} for owner in F.OWNERS}
                for owner, rel in c.paths.items():
                    dest = target / 'data' / owner / rel.name
                    dest.parent.mkdir(parents=True)
                    shutil.copyfile(root / rel, dest)
                    owners[owner]['files'][rel.name] = {'sha256': F.R.sha(dest)}
                F.R.atomic_json(target / 'manifest.json', {'schema': 'mc.install-data-backup.v2', 'owners': owners})
                record['verified_backup'] = str(target)
                if corrupt:
                    (target / 'data/documents' / c.paths['documents'].name).write_bytes(b'corrupt')
            elif op == 'Restore':
                prior = tmp_path / 'displaced'
                for owner, rel in c.paths.items():
                    if (root / rel).exists():
                        dest = prior / owner / rel.name
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(root / rel, dest)
                    shutil.copyfile(backup / 'data' / owner / rel.name, root / rel)
                report = tmp_path / 'restore.json'
                F.R.atomic_json(report, {'result': {'journal': 'fixture', 'prior': str(prior)}})
                record['recovery_reports'] = [str(report)]
            elif op == 'Upgrade':
                build('B')
            elif op == 'Revert':
                build('B' if fresh_install else 'A')
            return record
        fresh_install = fresh or not existing
        c.invoke = invoke
        return c, calls
    return create


def test_occupied_slot_runs_full_recovery_without_fresh_replacement(make):
    c, calls = make()
    c.run()
    assert calls == [('Backup', False), ('Restore', False), ('Upgrade', False), ('Revert', False), ('Upgrade', False)]
    report = F.R.read_json(c.report)
    assert report['status'] == 'PASS'
    assert report['distinct_builds_exercised'] is True
    assert report['all_five_paths_exercised'] is False
    assert Path(report['verified_backup']).is_dir()
    assert not any((c.root / p).exists() for p in [*c.paths.values(), c.canary])


@pytest.mark.parametrize('existing,fresh', [(False, False), (True, True)])
def test_install_path_when_empty_or_explicitly_authorized(make, existing, fresh):
    c, calls = make(existing=existing, fresh=fresh)
    c.run()
    assert calls[0] == ('Install', existing)
    assert len(calls) == 6
    report = F.R.read_json(c.report)
    assert report['all_five_paths_exercised'] is True
    assert report['distinct_builds_exercised'] is False


def test_corrupt_backup_fails_before_restore_or_upgrade(make):
    c, calls = make(corrupt=True)
    with pytest.raises(RuntimeError, match='FIXTURE_CONTENT_MISMATCH'):
        c.run()
    assert calls == [('Backup', False)]
    report = F.R.read_json(c.report)
    assert report['status'] == 'FAIL'
    assert report['stages'][-1]['name'] == 'backup'
    assert (c.root / c.paths['documents']).exists()


def test_path_failure_stops_campaign_and_preserves_evidence(make):
    c, calls = make(fail_at='Revert')
    with pytest.raises(RuntimeError, match='fixture failure'):
        c.run()
    assert calls[-1] == ('Revert', False)
    report = F.R.read_json(c.report)
    assert report['status'] == 'FAIL'
    assert report['stages'][-1]['name'] == 'revert'
    assert Path(report['verified_backup']).exists()
    c.verify_fixtures(c.contents('post-upgrade'))


def test_runner_rejects_stale_receipt(tmp_path, monkeypatch):
    root = tmp_path / 'debug'
    setup = tmp_path / 'Setup.exe'; setup.write_bytes(b'setup')
    monkeypatch.setattr(F, 'REPO', tmp_path)
    path = tmp_path / 'runtime/reports/setup-path-verification/old.json'
    F.R.atomic_json(path, {'status': 'PASS'})
    monkeypatch.setattr(F.subprocess, 'run', lambda *a, **k: type('Result', (), {'returncode': 0})())
    c = F.Campaign(setup, root, tmp_path / 'reports', tmp_path / 'backups')
    with pytest.raises(RuntimeError, match='EXPECTED_ONE_NEW_SETUP_PATH_REPORT'):
        c.stage('backup', lambda: c.invoke('Backup', backup=c.backup_dest))
