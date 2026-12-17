"""Real local Git integration tests, no live service or financial operations."""
from pathlib import Path
import shutil
import subprocess
import venv

import pytest
from tools import f3g1b9d_release_candidate as rc

ROOT = Path(__file__).resolve().parents[1]


def git(root, *args):
    return rc.git(root, *args)


@pytest.fixture
def project(tmp_path):
    dev = tmp_path/'dev'
    dev.mkdir()
    git(dev, 'init', '--quiet')
    git(dev, 'config', 'user.email', 'test@example.invalid')
    git(dev, 'config', 'user.name', 'Candidate test')
    (dev/'.gitignore').write_text('runtime/\nrelease_reports/\n.venv/\n__pycache__/\n*.ignored\n.env\n')
    (dev/'tools').mkdir()
    for f in ('__init__.py', 'release_diagnosis.py', 'release_harness_source.py'):
        shutil.copyfile(ROOT/'tools'/f, dev/'tools'/f)
    for path in ('main_computer/runtime.py', 'nanojev/research.py', 'tools/python3_to_bend2/compiler.py', 'game_projects/game.py'):
        f = dev/path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('value = 1\n')
    (dev/'tools/release_acceptance.py').write_text(
        'from pathlib import Path\n'
        'p=Path("runtime/reports/execution.txt")\n'
        'p.parent.mkdir(parents=True,exist_ok=True)\n'
        'p.write_text(str(Path.cwd()))\n')
    git(dev, 'add', '.')
    git(dev, 'commit', '-qm', 'baseline')
    return dev, tmp_path/'candidate'


def test_independent_development_does_not_invalidate_candidate(project):
    dev, frozen = project
    (dev/'nanojev/research.py').write_text('value = 2\n')
    (dev/'.env').write_text('not copied\n')
    first = rc.create(dev, frozen)
    assert (frozen/'nanojev/research.py').read_text() == 'value = 1\n'
    assert not (frozen/'.env').exists()
    assert not (frozen/'.git/objects/info/alternates').exists()
    git(dev, 'add', 'nanojev/research.py')
    git(dev, 'commit', '-qm', 'new research')
    for name in ('tools/python3_to_bend2/compiler.py', 'game_projects/game.py', 'main_computer/runtime.py'):
        (dev/name).write_text('value = 3\n')
    assert rc.verify(frozen) == first
    # Even a later freeze sees the new commit; the first cannot be refreshed.
    second = rc.create(dev, frozen.with_name('candidate2'))
    assert second['commit'] != first['commit']
    assert second['portable_manifest_sha256'] != first['portable_manifest_sha256']
    with pytest.raises(ValueError, match='DESTINATION_ALREADY_EXISTS'):
        rc.create(dev, frozen)


@pytest.mark.parametrize('path', ['main_computer/runtime.py', 'nanojev/research.py',
                                 'tools/python3_to_bend2/compiler.py', 'game_projects/game.py'])
def test_changes_within_candidate_block(project, path):
    dev, frozen = project
    rc.create(dev, frozen)
    (frozen/path).write_text('value = 9\n')
    with pytest.raises(ValueError, match='CANDIDATE_GIT_DIRTY'):
        rc.verify(frozen)


def test_ignored_portable_file_blocks_even_when_git_clean(project):
    dev, frozen = project
    rc.create(dev, frozen)
    (frozen/'new.ignored').write_text('portable payload drift\n')
    assert rc.status(frozen) == ''
    with pytest.raises(ValueError, match='CANDIDATE_PORTABLE_SOURCE_CHANGED'):
        rc.verify(frozen)


def test_reports_do_not_change_identity(project):
    dev, frozen = project
    first = rc.create(dev, frozen)
    (frozen/'runtime/reports/test.json').write_text('{}')
    (frozen/'release_reports').mkdir()
    (frozen/'release_reports/package.zip').write_bytes(b'package')
    assert rc.verify(frozen) == first


def test_changed_commit_blocks_even_with_same_tree(project):
    dev, frozen = project
    rc.create(dev, frozen)
    git(frozen, 'config', 'user.email', 'test@example.invalid')
    git(frozen, 'config', 'user.name', 'Candidate test')
    git(frozen, 'commit', '--allow-empty', '-qm', 'different commit same source')
    with pytest.raises(ValueError, match='CANDIDATE_COMMIT_CHANGED'):
        rc.verify(frozen)


def test_reject_nested_candidate_and_index_flags(project):
    dev, frozen = project
    with pytest.raises(ValueError, match='OUTSIDE_DEVELOPMENT_TREE'):
        rc.create(dev, dev/'candidate')
    rc.create(dev, frozen)
    git(frozen, 'update-index', '--assume-unchanged', 'main_computer/runtime.py')
    with pytest.raises(ValueError, match='INDEX_NOT_FULLY_TRACKED'):
        rc.verify(frozen)


def test_candidate_execution_requires_local_venv_and_uses_candidate_cwd(project):
    dev, frozen = project
    rc.create(dev, frozen)
    with pytest.raises(ValueError, match='CANDIDATE_VENV_REQUIRED'):
        rc.run(frozen, 'certify', ['--report-only'])
    venv.EnvBuilder(with_pip=False).create(frozen/'.venv')
    assert rc.run(frozen, 'certify', ['--report-only']) == 0
    assert (frozen/'runtime/reports/execution.txt').read_text() == str(frozen)
    assert not (dev/'runtime/reports/execution.txt').exists()


def test_operation_lock_blocks_second_invocation(project):
    dev, frozen = project
    rc.create(dev, frozen)
    with rc.operation_lock(frozen):
        with pytest.raises(ValueError, match='OPERATION_ALREADY_ACTIVE'):
            with rc.operation_lock(frozen):
                pass
    assert not (frozen/rc.LOCK).exists()


def test_failed_or_mutating_producer_is_not_reported_success(project):
    dev, frozen = project
    rc.create(dev, frozen)
    import sys
    assert rc.execute(frozen, [sys.executable, '-c', 'raise SystemExit(7)'], rc.environment()) == 7
    with pytest.raises(ValueError, match='CANDIDATE_GIT_DIRTY'):
        rc.execute(frozen, [sys.executable, '-c', 'from pathlib import Path; Path("main_computer/runtime.py").write_text("changed")'], rc.environment())
