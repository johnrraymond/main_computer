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
    (dev/'requirements.txt').write_text('# empty offline test environment\n')
    (dev/'tools').mkdir()
    for f in ('__init__.py', 'release_diagnosis.py', 'release_harness_source.py'):
        shutil.copyfile(ROOT/'tools'/f, dev/'tools'/f)
    for path in ('main_computer/runtime.py', 'nanojev/research.py', 'tools/python3_to_bend2/compiler.py', 'game_projects/game.py'):
        f = dev/path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('value = 1\n')
    (dev/'tools/release_acceptance.py').write_text(
        'from pathlib import Path\n'
        'def main(argv=None):\n'
        '    p=Path("runtime/reports/execution.txt")\n'
        '    p.parent.mkdir(parents=True,exist_ok=True)\n'
        '    p.write_text(str(Path.cwd()))\n'
        '    return 0\n')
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


# Harness integration: real disposable Git trees; no product/live producers.
from tools import release_acceptance as harness
from tools import release_candidate_lifecycle as lifecycle


def test_harness_default_freezes_prepares_and_reuses(project, monkeypatch):
    dev, _ = project
    monkeypatch.setattr(harness, 'ROOT', dev)
    frozen = dev.parent / (dev.name + '-rc-' + rc.VERSION)
    command = ['--version', rc.VERSION, '--certify']
    # Normal first invocation owns the complete lifecycle. The fixture has an
    # empty requirements file and a disposable evaluator, so no downloads or
    # real producers are involved.
    assert harness.cli(command) == 0
    first = rc.verify(frozen)
    assert (frozen/lifecycle.READY).is_file()
    assert (frozen/'runtime/reports/execution.txt').read_text() == str(frozen)
    (dev/'nanojev/research.py').write_text('value = 8\n')
    git(dev, 'add', 'nanojev/research.py')
    git(dev, 'commit', '-qm', 'research advances')
    assert harness.cli(command + ['--report-only']) == 0
    assert rc.verify(frozen) == first
    assert not (dev/'runtime/reports/execution.txt').exists()
    # A changed candidate blocks even inspection, without rebaselining.
    (frozen/'nanojev/research.py').write_text('value = 9\n')
    assert harness.cli(command + ['--report-only']) == 2


@pytest.mark.parametrize('option', ['--report-only', '--candidate-status', '--write-review-template'])
def test_harness_inspection_never_creates(project, monkeypatch, option):
    dev, frozen = project
    monkeypatch.setattr(harness, 'ROOT', dev)
    assert harness.cli(['--version', rc.VERSION, '--certify', '--candidate-root', str(frozen), option]) == 2
    assert not frozen.exists()


def test_harness_first_dirty_checkout_requires_explicit_revision(project, monkeypatch):
    dev, frozen = project
    monkeypatch.setattr(harness, 'ROOT', dev)
    (dev/'nanojev/research.py').write_text('value = 8\n')
    cmd = ['--version', rc.VERSION, '--certify', '--candidate-root', str(frozen)]
    assert harness.cli(cmd) == 2
    assert not frozen.exists()
    # Avoid installing anything in this source-selection-only experiment.
    monkeypatch.setattr(lifecycle, 'python_ready', lambda *a, **kw: None)
    assert harness.cli(cmd + ['--candidate-commit', 'HEAD', '--prepare-candidate']) == 0
    assert (frozen/'nanojev/research.py').read_text() == 'value = 1\n'
    git(dev, 'add', 'nanojev/research.py')
    git(dev, 'commit', '-qm', 'new source')
    assert harness.cli(cmd + ['--candidate-commit', 'HEAD', '--prepare-candidate']) == 2


def test_harness_routes_existing_producers_and_options(project, monkeypatch):
    dev, frozen = project
    monkeypatch.setattr(harness, 'ROOT', dev)
    rc.create(dev, frozen)
    calls = []
    monkeypatch.setattr(lifecycle, 'python_ready', lambda root, *, provision: calls.append(('environment', root, provision)))
    monkeypatch.setattr(rc, 'run', lambda root, op, args=(): calls.append((op, root, list(args))) or 7)
    cmd = ['--version', rc.VERSION, '--certify', '--candidate-root', str(frozen)]
    assert harness.cli(cmd + ['--preflight', '--preflight-timeout', '321']) == 7
    assert calls[-1] == ('preflight', frozen, ['--timeout', '321'])
    assert harness.cli(cmd + ['--build-installer']) == 7
    assert calls[-1] == ('installer', frozen, [])
    assert harness.cli(cmd + ['--report-only', '--review', 'runtime/reports/review.json']) == 7
    assert calls[-2] == ('environment', frozen, False)
    assert calls[-1] == ('certify', frozen, ['--report-only', '--review', 'runtime/reports/review.json'])
    before = len(calls)
    assert harness.cli(cmd + ['--report-only', '--review', str(dev/'review.json')]) == 2
    assert len(calls) == before
    assert harness.cli(cmd + ['--candidate-status']) == 0
    assert len(calls) == before


@pytest.mark.parametrize('extra', [
    ['--certify', '--dry-run', '--prepare-candidate'],
    ['--certify', '--preflight', '--report-only'],
    ['--certify', '--preflight-timeout', '20'],
    ['--certify', '--preflight', '--preflight-timeout', '0'],
    ['--certify', '--report-only', '--authorize-testnet-org-signing'],
    ['--certify', '--approve-release', 'x'],
    ['--candidate-status'],
])
def test_invalid_harness_flags_do_not_create(project, monkeypatch, extra):
    dev, _ = project
    monkeypatch.setattr(harness, 'ROOT', dev)
    with pytest.raises(SystemExit):
        harness.cli(['--version', rc.VERSION, *extra])
    assert not (dev.parent / (dev.name + '-rc-' + rc.VERSION)).exists()


def test_working_tree_inventory_and_rehearsal_unchanged(monkeypatch):
    calls = []
    monkeypatch.setattr(harness, 'main', lambda argv: calls.append(argv) or 9)
    assert harness.cli(['--version', rc.VERSION]) == 9
    assert harness.cli(['--version', rc.VERSION, '--certify', '--dry-run']) == 9
    assert len(calls) == 2


def test_failed_environment_setup_does_not_run_certification(project, monkeypatch):
    dev, frozen = project
    monkeypatch.setattr(harness, 'ROOT', dev)
    rc.create(dev, frozen)
    venv.EnvBuilder(with_pip=False).create(frozen/'.venv')
    def fail(*a, **kw):
        raise subprocess.CalledProcessError(1, 'pip')
    # subprocess.run is used by environment installation and no source Git
    # commands, which use check_output (internally run); patch only candidate
    # Python setup directly to model the pip failure.
    monkeypatch.setattr(lifecycle, 'python_ready', fail)
    monkeypatch.setattr(rc, 'run', lambda *a, **kw: pytest.fail('certification ran'))
    assert harness.cli(['--version', rc.VERSION, '--certify', '--candidate-root', str(frozen)]) == 2
    assert not (frozen/lifecycle.READY).exists()
