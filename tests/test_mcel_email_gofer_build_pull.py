"""Exact-digest bootstrap tests: no Docker or network required."""
import json
import pytest
from main_computer import gofer_service as g
from tools import mcel_email_gofer_migrate as tool

IMAGE = {'Config': {'Labels': {'org.opencontainers.image.revision': '9'*40}}}
INSPECT = ('image', 'inspect', g.IMAGE)
PULL = ('pull', g.IMAGE)


def mock_docker(monkeypatch, responses):
    calls = []
    def docker(*args, **kwargs):
        calls.append((args, kwargs))
        response = next(responses)
        if isinstance(response, Exception):
            raise response
        return response
    monkeypatch.setattr(g, 'docker', docker)
    return calls


def test_existing_pin_needs_no_pull(monkeypatch):
    calls = mock_docker(monkeypatch, iter([json.dumps([IMAGE])]))
    assert tool.pinned_base_image() == IMAGE
    assert calls == [(INSPECT, {'allow_missing': True})]


def test_missing_pin_pulls_exact_digest_and_reinspects(monkeypatch):
    calls = mock_docker(monkeypatch, iter([None, '', json.dumps([IMAGE])]))
    assert tool.pinned_base_image() == IMAGE
    assert calls == [(INSPECT, {'allow_missing': True}), (PULL, {'timeout': 1800}), (INSPECT, {'allow_missing': True})]
    assert '@sha256:' in g.IMAGE


def test_failed_pull_blocks_without_fallback(monkeypatch):
    calls = mock_docker(monkeypatch, iter([None, g.GoferError('GOFER_DOCKER_COMMAND_FAILED')]))
    with pytest.raises(g.GoferError, match='GOFER_ATOMIC_PINNED_IMAGE_PULL_FAILED'):
        tool.pinned_base_image()
    assert [args for args, _ in calls] == [INSPECT, PULL]


def test_successful_pull_without_inspectable_pin_blocks(monkeypatch):
    calls = mock_docker(monkeypatch, iter([None, '', None]))
    with pytest.raises(g.GoferError, match='GOFER_ATOMIC_PINNED_IMAGE_REQUIRED'):
        tool.pinned_base_image()
    assert [args for args, _ in calls] == [INSPECT, PULL, INSPECT]


def test_docker_inspect_failure_is_not_treated_as_missing(monkeypatch):
    calls = mock_docker(monkeypatch, iter([g.GoferError('GOFER_DOCKER_UNAVAILABLE')]))
    with pytest.raises(g.GoferError, match='GOFER_DOCKER_UNAVAILABLE'):
        tool.pinned_base_image()
    assert [args for args, _ in calls] == [INSPECT]


def test_build_still_requires_source_revision(tmp_path, monkeypatch):
    monkeypatch.setattr(tool, 'pinned_base_image', lambda: {'Config': {'Labels': {}}})
    monkeypatch.setattr(tool, 'command', lambda *a, **k: pytest.fail('source checkout attempted'))
    with pytest.raises(g.GoferError, match='GOFER_ATOMIC_PINNED_SOURCE_REVISION_UNAVAILABLE'):
        tool.build(tmp_path, '1.2.3')
