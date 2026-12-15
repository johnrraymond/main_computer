"""GLR10B1: common read-only Git authority; real local repositories only."""
from pathlib import Path
import subprocess

import pytest

from main_computer.editor_repository import resolve_editor_target, resolve_repository
from main_computer.revision_service import RevisionError, RevisionService
from main_computer.revision_service.service import Git
from main_computer.revision_service.website_scope import resolve
from test_mcel_web_studio_ws02 import seed
from test_revision_service_revctrl02b1 import commit_fixture, enroll, git


@pytest.fixture
def layout(tmp_path):
    root = tmp_path.resolve() / 'main'
    root.mkdir(); commit_fixture(root); seed(root)
    native = root / 'runtime/websites/alpha-site'
    nested = root / 'runtime/websites/beta-site'
    commit_fixture(nested)
    service = RevisionService(tmp_path / 'state', [root], main_root=root)
    return root, native, nested, service


def test_native_and_independent_ownership(layout):
    root, native, nested, service = layout
    for website, repository, prefix in [(native, root, 'runtime/websites/alpha-site'), (nested, nested, '')]:
        owner = service.resolve_owner(str(website))
        assert owner.repository == repository and owner.relative_path == prefix
        target = website / 'index.html'
        own_file = service.resolve_owner(str(target))
        assert own_file.repository == repository
        assert own_file.relative_path == target.relative_to(repository).as_posix()
        editor, file = resolve_editor_target(root, target)
        assert editor.path == repository and file == own_file.relative_path
        # Explicit directory workspaces remain independent of Git ownership.
        assert resolve_repository(root, website.relative_to(root).as_posix()).path == website
    assert not service.state_root.exists()
    assert not service.writable(root) and not service.writable(nested)
    for site in (native, nested):
        with pytest.raises(RevisionError, match='Register the actual'):
            resolve(service, site.name)
    p = enroll(service, root, 'Native')['id']; q = enroll(service, nested, 'Independent')['id']
    assert resolve(service, native.name)['project_id'] == p
    assert resolve(service, nested.name)['project_id'] == q


def test_unsupported_nearest_boundary_never_becomes_parent(layout):
    root, native, nested, service = layout
    git(nested, 'config', 'filter.example.clean', 'unused')
    owner = service.resolve_owner(str(nested / 'index.html'))
    assert owner.boundary == nested and owner.repository is None
    assert owner.kind == 'unsupported_repository_config'
    editor, file = resolve_editor_target(root, nested / 'index.html')
    assert editor.path == nested and file == 'index.html'
    with pytest.raises(RevisionError) as err:
        resolve(service, nested.name)
    assert err.value.code == 'REPOSITORY_NOT_PROVEN'
    # A plain .git file and an invalid .git directory also stop discovery.
    (native / '.git').write_text('gitdir: nowhere\n')
    assert service.resolve_owner(str(native)).kind == 'linked_or_indirect_metadata'
    (native / '.git').unlink(); (native / '.git').mkdir()
    owner = service.resolve_owner(str(native))
    assert owner.boundary == native and owner.repository is None


def test_no_repository_and_scope_ceiling(layout, tmp_path):
    root, native, nested, service = layout
    plain = tmp_path / 'plain'; plain.mkdir(); file = plain / 'file.py'; file.write_text('pass\n')
    assert Git().discover_owner(file, ceiling=plain).public() == {'boundary':None,'repository':None,'relative_path':None,'kind':'not_repository','supported':False}
    assert Git().discover_owner(native / 'index.html', ceiling=native).repository is None
    with pytest.raises(RevisionError) as exc:
        service.resolve_owner(str(file))
    assert exc.value.code == 'SCOPE_DENIED'
    editor, relative = resolve_editor_target(plain, file)
    assert editor.path == plain and relative == 'file.py'


def test_discovery_does_not_change_git_state(layout):
    root, native, nested, service = layout
    watched = [repo / '.git' / name for repo in (root, nested) for name in ('HEAD', 'index', 'config')]
    before = [p.read_bytes() for p in watched]
    for path in (root, native, nested, nested / 'index.html'):
        assert service.resolve_owner(str(path)).supported
    assert [p.read_bytes() for p in watched] == before
    assert not service.state_root.exists()
