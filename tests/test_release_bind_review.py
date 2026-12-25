import hashlib
import json

import pytest

from tools import release_acceptance as ra


def _report(candidates=None):
    if candidates is None:
        candidates = {n: {'identity': 'id-' + n,
                          'evidence': {'path': 'runtime/reports/x.json', 'sha256': 'a' * 64}}
                      for n in ra.DEPLOYMENTS}
    return {
        'source': {'commit': 'abc123'},
        'candidate': {'fingerprint': None},
        'deployment_observation_candidates': candidates,
        'gates': {'P0-01': {'subgates': {'quorum': {'scope': 'live', 'criterion_sha256': 'b' * 64, 'historical_evidence_keys': []}}}},
    }


def _package(root, digest=None):
    package = root / 'release_reports/installer-nsis-experimental-v7/MainComputer-0.1.0-Setup.exe'
    package.parent.mkdir(parents=True)
    package.write_bytes(b'fake-installer')
    actual = hashlib.sha256(b'fake-installer').hexdigest()
    (package.parent / (package.name + '.release.json')).write_text(
        json.dumps({'setup_sha256': digest or actual}), encoding='utf-8')
    return actual


def test_bind_review_writes_binding_subgates_not_run(tmp_path, monkeypatch):
    monkeypatch.setattr(ra, 'BASE', tmp_path / 'base')
    digest = _package(tmp_path)
    path = ra.bind_review(_report(), root=tmp_path)
    bound = json.loads(path.read_text(encoding='utf-8'))
    assert bound['candidate']['package']['sha256'] == digest
    assert sorted(bound['candidate']['deployments']) == sorted(ra.DEPLOYMENTS)
    assert all(v['status'] == 'NOT_RUN' for v in bound['subgates'].values())


def test_bind_review_refuses_overwrite(tmp_path, monkeypatch):
    monkeypatch.setattr(ra, 'BASE', tmp_path / 'base')
    _package(tmp_path)
    ra.bind_review(_report(), root=tmp_path)
    with pytest.raises(ValueError, match='REVIEW_ALREADY_BOUND'):
        ra.bind_review(_report(), root=tmp_path)


def test_bind_review_refuses_missing_identity(tmp_path, monkeypatch):
    monkeypatch.setattr(ra, 'BASE', tmp_path / 'base')
    _package(tmp_path)
    candidates = {n: {'identity': 'x', 'evidence': {'path': 'p', 'sha256': 'a' * 64}}
                  for n in ra.DEPLOYMENTS if n != 'resident_slh'}
    with pytest.raises(ValueError, match='DEPLOYMENT_IDENTITIES_MISSING:resident_slh'):
        ra.bind_review(_report(candidates), root=tmp_path)


def test_bind_review_refuses_missing_package(tmp_path, monkeypatch):
    monkeypatch.setattr(ra, 'BASE', tmp_path / 'base')
    with pytest.raises(ValueError, match='RELEASE_PACKAGE_MISSING'):
        ra.bind_review(_report(), root=tmp_path)


def test_bind_review_refuses_hash_mismatch(tmp_path, monkeypatch):
    monkeypatch.setattr(ra, 'BASE', tmp_path / 'base')
    _package(tmp_path, digest='0' * 64)
    with pytest.raises(ValueError, match='RELEASE_PACKAGE_HASH_MISMATCH'):
        ra.bind_review(_report(), root=tmp_path)
