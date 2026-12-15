"""GLR10B4: static archive must not relocate any Git repository boundary."""
import json
import subprocess

import pytest

from main_computer import website_project_manifest as w
from main_computer.revision_service.service import Git


def init(path, *args):
    subprocess.run(['git', '-C', str(path), 'init', '-q', *args], check=True)


@pytest.fixture
def site(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    init(root)
    monkeypatch.setattr(w, '_inspect_running_container_env', lambda *a, **k: {'checked': True, 'found': False, 'env': {}})
    monkeypatch.setattr(w, '_docker_containers_publishing_port', lambda *a, **k: {'checked': True, 'owners': [], 'error': ''})
    monkeypatch.setattr(w, '_site_web_port_can_bind', lambda port: True)
    project, _ = w.create_local_platform_website_project(root, 'client-site', 'Client Site')
    return root, project


@pytest.mark.parametrize('kind', ['root', 'descendant', 'gitfile', 'malformed', 'bare'])
def test_archive_refuses_all_contained_git_boundaries(site, kind):
    root, project = site
    repo = project.path
    if kind == 'descendant' or kind == 'bare':
        repo = repo / 'embedded'; repo.mkdir()
    if kind == 'gitfile':
        (repo / '.git').write_text('gitdir: missing\n')
    elif kind == 'malformed':
        (repo / '.git').mkdir()
    elif kind == 'bare':
        init(repo, '--bare')
    else:
        init(repo)
    manifest = (project.path / 'site.json').read_bytes()
    registry = root / 'runtime/local-platform/sites.json'
    before = registry.read_bytes()
    assert Git().contained_boundary(project.path) == repo
    with pytest.raises(w.WebsiteProjectError, match='Independent repository boundary'):
        w.archive_website_project(root, project.id)
    assert (project.path / 'site.json').read_bytes() == manifest
    assert registry.read_bytes() == before
    assert not (root / 'runtime/websites-archive').exists()
    assert repo.exists()


def test_parent_repository_does_not_prevent_native_archive(site):
    root, project = site
    assert Git().contained_boundary(project.path) is None
    result = w.archive_website_project(root, project.id)
    assert result['ok'] and not project.path.exists()
    archived = root / result['archived_repo_relative_path']
    assert json.loads((archived / 'site.json').read_bytes())['id'] == project.id


def test_scan_error_is_not_permission_to_archive(site, monkeypatch):
    root, project = site
    def denied(*a, **k):
        k['onerror'](PermissionError('denied'))
        yield  # make a generator
    monkeypatch.setattr('main_computer.revision_service.service.os.walk', denied)
    before = (project.path / 'site.json').read_bytes()
    with pytest.raises(w.WebsiteProjectError, match='inspection refused'):
        w.archive_website_project(root, project.id)
    assert (project.path / 'site.json').read_bytes() == before
