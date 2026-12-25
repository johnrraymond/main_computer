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
    (dev/'.gitignore').write_text('runtime/\nrelease_reports/\n.venv/\n__pycache__/\n*.ignored\n.env\ncontracts/out/\n')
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
    # Deployment manifests live in ignored operator runtime; dispatch
    # provisions them into the candidate with a receipt.
    for network in ('mainnet', 'testnet'):
        manifest = dev/'runtime/deployments'/network/'latest.json'
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text('{"network": "%s"}\n' % network)
    # Genesis contract artifacts likewise live in ignored build output;
    # dispatch provisions them for fa01 genesis reconstruction.
    for name in ('XLagBridgeReserve', 'HubCreditBridgeEscrow'):
        artifact = dev/'contracts/out'/f'{name}.sol'/f'{name}.json'
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text('{}\n')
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


def test_harness_first_dirty_checkout_captures_working_source(project, monkeypatch):
    dev, frozen = project
    monkeypatch.setattr(harness, 'ROOT', dev)
    (dev/'nanojev/research.py').write_text('value = 8\n')
    monkeypatch.setattr(lifecycle, 'python_ready', lambda *a, **kw: None)
    cmd = ['--version', rc.VERSION, '--certify', '--candidate-root', str(frozen)]
    assert harness.cli(cmd + ['--prepare-candidate']) == 0
    first = rc.verify(frozen)
    assert (frozen/'nanojev/research.py').read_text() == 'value = 8\n'
    assert first['working_capture']['base_commit'] == git(dev, 'rev-parse', 'HEAD')
    assert first['commit'] != first['working_capture']['base_commit']
    assert git(frozen, 'rev-parse', '--abbrev-ref', 'HEAD') == 'HEAD'
    (dev/'nanojev/research.py').write_text('value = 9\n')
    assert harness.cli(cmd + ['--prepare-candidate']) == 0
    assert rc.verify(frozen) == first
    assert harness.cli(cmd + ['--candidate-commit', 'HEAD', '--prepare-candidate']) == 2


def test_harness_explicit_commit_excludes_working_changes(project, monkeypatch):
    dev, frozen = project
    monkeypatch.setattr(harness, 'ROOT', dev)
    monkeypatch.setattr(lifecycle, 'python_ready', lambda *a, **kw: None)
    (dev/'nanojev/research.py').write_text('value = 8\n')
    cmd = ['--version', rc.VERSION, '--certify', '--candidate-root', str(frozen)]
    assert harness.cli(cmd + ['--candidate-commit', 'HEAD', '--prepare-candidate']) == 0
    assert (frozen/'nanojev/research.py').read_text() == 'value = 1\n'
    assert 'working_capture' not in rc.verify(frozen)
    git(dev, 'add', 'nanojev/research.py')
    git(dev, 'commit', '-qm', 'new source')
    assert harness.cli(cmd + ['--candidate-commit', 'HEAD', '--prepare-candidate']) == 2


def test_working_capture_staged_unstaged_untracked_deletions_and_private_state(project):
    dev, frozen = project
    p = dev/'main_computer/runtime.py'
    p.write_bytes(b'value = 2\r\n')
    git(dev, 'add', 'main_computer/runtime.py')
    p.write_bytes(b'value = 3\r\n')
    (dev/'new.py').write_bytes(b'value = 4\n')
    (dev/'game_projects/game.py').unlink()
    (dev/'.env').write_text('private fixture')
    (dev/'local.ignored').write_text('ignored fixture')
    (dev/'runtime/reports').mkdir(parents=True)
    (dev/'runtime/reports/old.json').write_text('{}')
    # Explicitly tracked source outside the portable manifest is retained.
    web = dev/'runtime/websites/site/index.html'
    web.parent.mkdir(parents=True)
    web.write_bytes(b'<html>site</html>')
    git(dev, 'add', '-f', 'runtime/websites/site/index.html')
    index_before = (dev/'.git/index').read_bytes()
    head_before = git(dev, 'rev-parse', 'HEAD')
    first = rc.create_working(dev, frozen)
    assert (frozen/'main_computer/runtime.py').read_bytes() == p.read_bytes()
    assert (frozen/'new.py').read_bytes() == b'value = 4\n'
    assert not (frozen/'game_projects/game.py').exists()
    assert not (frozen/'.env').exists()
    assert not (frozen/'local.ignored').exists()
    assert not (frozen/'runtime/reports/old.json').exists()
    assert (frozen/'runtime/websites/site/index.html').read_bytes() == web.read_bytes()
    assert git(dev, 'rev-parse', 'HEAD') == head_before
    assert (dev/'.git/index').read_bytes() == index_before
    assert rc.verify(frozen) == first
    assert not rc.status(frozen)
    # Tracked files omitted by preflight still participate in the capture receipt.
    assert any(r['path'] == 'runtime/websites/site/index.html' for r in first['working_capture']['files'])
    assert not any(r['path'] == 'runtime/websites/site/index.html' for r in first['portable_manifest']['files'])


def test_working_capture_blocks_source_mutation_between_scans(project, monkeypatch):
    dev, frozen = project
    real = rc.working_inventory
    def mutate(root, destination=None):
        value = real(root, destination)
        if destination is not None:
            (dev/'main_computer/runtime.py').write_bytes(b'changed\n')
        return value
    monkeypatch.setattr(rc, 'working_inventory', mutate)
    with pytest.raises(ValueError, match='WORKING_SOURCE_CHANGED_DURING_CAPTURE'):
        rc.create_working(dev, frozen)
    assert not frozen.exists()
    assert not frozen.with_name(frozen.name + '.capture.lock').exists()
    monkeypatch.setattr(rc, 'working_inventory', real)
    assert rc.create_working(dev, frozen)['working_capture']['file_count'] > 0


def test_working_capture_preserves_index_executable_mode(project):
    dev, frozen = project
    git(dev, 'config', 'core.filemode', 'false')
    git(dev, 'update-index', '--chmod=+x', 'main_computer/runtime.py')
    rc.create_working(dev, frozen)
    assert git(frozen, 'ls-files', '--stage', 'main_computer/runtime.py').startswith('100755 ')


def test_working_capture_with_windows_like_git_settings(project, monkeypatch):
    dev, frozen = project
    git(dev, 'config', 'core.filemode', 'false')
    git(dev, 'config', 'core.autocrlf', 'true')
    git(dev, 'update-index', '--chmod=+x', 'main_computer/runtime.py')
    (dev/'main_computer/runtime.py').write_bytes(b'value = 3\r\n')
    (dev/'new.py').write_bytes(b'value = 4\n')
    original_git = rc.git
    def configured_git(root, *args):
        result = original_git(root, *args)
        if args == ('init', '--quiet'):
            original_git(root, 'config', 'core.filemode', 'false')
            original_git(root, 'config', 'core.autocrlf', 'true')
        return result
    monkeypatch.setattr(rc, 'git', configured_git)
    first = rc.create_working(dev, frozen)
    assert (frozen/'main_computer/runtime.py').read_bytes() == b'value = 3\r\n'
    assert (frozen/'new.py').read_bytes() == b'value = 4\n'
    assert git(frozen, 'ls-files', '--stage', 'main_computer/runtime.py').startswith('100755 ')
    assert rc.verify(frozen) == first


def test_harness_first_preflight_captures_dirty_source(project, monkeypatch):
    dev, frozen = project
    monkeypatch.setattr(harness, 'ROOT', dev)
    (dev/'main_computer/runtime.py').write_bytes(b'value = 5\n')
    monkeypatch.setattr(lifecycle, 'python_ready', lambda *a, **kw: None)
    def run(root, operation, args=()):
        assert root == frozen
        assert operation == 'preflight'
        assert args == ['--timeout', '2700']
        assert rc.verify(root)['working_capture']['file_count'] > 0
        assert (root/'main_computer/runtime.py').read_bytes() == b'value = 5\n'
        return 0
    monkeypatch.setattr(rc, 'run', run)
    assert harness.cli(['--version', rc.VERSION, '--certify', '--candidate-root', str(frozen), '--preflight']) == 0


def test_working_capture_rejects_sparse_or_hidden_index(project):
    dev, frozen = project
    git(dev, 'update-index', '--skip-worktree', 'main_computer/runtime.py')
    with pytest.raises(ValueError, match='WORKING_SOURCE_INDEX_NOT_FULLY_TRACKED'):
        rc.create_working(dev, frozen)
    assert not frozen.exists()


def test_working_capture_lock_blocks_concurrent_create(project):
    dev, frozen = project
    lock = frozen.with_name(frozen.name + '.capture.lock')
    lock.write_text('active')
    with pytest.raises(ValueError, match='CANDIDATE_CAPTURE_ALREADY_ACTIVE'):
        rc.create_working(dev, frozen)
    assert lock.read_text() == 'active'
    assert not frozen.exists()


def test_working_capture_rejects_visible_credential_name(project):
    dev, frozen = project
    (dev/'.env').write_text('private fixture')
    git(dev, 'add', '-f', '.env')
    with pytest.raises(ValueError, match='WORKING_SOURCE_LOCAL_CREDENTIAL_PATH'):
        rc.create_working(dev, frozen)
    assert not (frozen/'.env').exists()
    assert not (frozen/rc.RECEIPT).exists()


def test_working_capture_blocks_hidden_byte_drift_outside_portable_manifest(project):
    dev, frozen = project
    web = dev/'runtime/websites/site/index.html'
    web.parent.mkdir(parents=True)
    # Git normalizes text here, so an LF/CRLF-only change can leave Git clean.
    (dev/'.gitattributes').write_bytes(b'*.html text\n')
    web.write_bytes(b'<html>site</html>\r\n')
    git(dev, 'add', '-f', 'runtime/websites/site/index.html')
    rc.create_working(dev, frozen)
    (frozen/'runtime/websites/site/index.html').write_bytes(b'<html>site</html>\n')
    with pytest.raises(ValueError, match='CANDIDATE_CAPTURED_SOURCE_CHANGED|CANDIDATE_GIT_DIRTY'):
        rc.verify(frozen)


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
    assert calls[-1] == ('certify', frozen, ['--report-only', '--review', str(Path('runtime/reports/review.json'))])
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


def test_working_scan_budget_is_independent_of_instrumentation_deadline(project, monkeypatch, capsys):
    from types import SimpleNamespace
    from tools import release_harness_source as source
    dev, _ = project
    monkeypatch.setattr(source, 'TIME_LIMIT', 1)
    # Model a slow filesystem without making the suite sleep. Both copy and
    # reread must complete even after exceeding the short witness budget.
    ticks = iter(range(0, 100000, 5))
    monkeypatch.setattr(rc, 'time', SimpleNamespace(monotonic=lambda: next(ticks)))
    stage = dev.parent/'stage'
    stage.mkdir()
    copied = rc.working_inventory(dev, stage)
    assert rc.working_inventory(dev) == copied
    out = capsys.readouterr().out
    assert 'phase=COPY' in out and 'phase=VERIFY' in out
    assert 'limit=900s current=complete' in out
    assert rc.WORKING_SCAN_TIME_LIMIT > source.TIME_LIMIT


def test_working_scan_deadline_still_blocks_and_allows_retry(project, monkeypatch):
    from types import SimpleNamespace
    dev, frozen = project
    ticks = iter(range(0, 100000, 301))
    with monkeypatch.context() as m:
        m.setattr(rc, 'time', SimpleNamespace(monotonic=lambda: next(ticks)))
        with pytest.raises(ValueError, match=r'WORKING_SOURCE_SCAN_TIME_LIMIT phase=COPY.*limit=900s'):
            rc.create_working(dev, frozen)
    assert not frozen.exists()
    assert not frozen.with_name(frozen.name + '.capture.lock').exists()
    assert rc.create_working(dev, frozen)['working_capture']['file_count'] > 0


def test_working_verify_deadline_is_bounded(project, monkeypatch):
    from types import SimpleNamespace
    dev, _ = project
    ticks = iter(range(0, 100000, 301))
    monkeypatch.setattr(rc, 'time', SimpleNamespace(monotonic=lambda: next(ticks)))
    with pytest.raises(ValueError, match=r'WORKING_SOURCE_SCAN_TIME_LIMIT phase=VERIFY.*limit=900s'):
        rc.working_inventory(dev)



def test_candidate_manifest_subprocess_uses_shared_budget_and_streams_progress(project, monkeypatch, capfd):
    from tools import release_harness_source as source
    dev, frozen = project
    original = subprocess.check_output
    observed = []

    def capture(command, *args, **kwargs):
        if '-I' in command and '-S' in command:
            observed.append(kwargs['timeout'])
        return original(command, *args, **kwargs)

    monkeypatch.setattr(subprocess, 'check_output', capture)
    record = rc.create_working(dev, frozen)
    assert rc.verify(frozen) == record
    assert observed and set(observed) == {source.PROCESS_TIMEOUT}
    assert source.PROCESS_TIMEOUT > source.TIME_LIMIT >= 900
    assert 'RELEASE_CANDIDATE MANIFEST RC01 SOURCE' in capfd.readouterr().err


def test_candidate_manifest_process_deadline_fails_closed(project, monkeypatch):
    from tools import release_harness_source as source
    dev, frozen = project
    rc.create_working(dev, frozen)
    original = subprocess.check_output
    def timeout(command, *args, **kwargs):
        if '-I' in command and '-S' in command:
            raise subprocess.TimeoutExpired(command, kwargs['timeout'])
        return original(command, *args, **kwargs)
    monkeypatch.setattr(subprocess, 'check_output', timeout)
    with pytest.raises(ValueError, match=f'CANDIDATE_MANIFEST_PROCESS_TIMEOUT limit={source.PROCESS_TIMEOUT}s'):
        rc.verify(frozen)


@pytest.mark.parametrize('code,status', [(0, 'candidate-preflight-passed'), (1, 'candidate-preflight-failed'), (0, 'diagnostic-only')])
def test_preflight_report_footer_follows_outer_verification(tmp_path, monkeypatch, capsys, code, status):
    import json
    root = tmp_path
    (root/rc.RECEIPT).parent.mkdir(parents=True)
    (root/rc.RECEIPT).write_text('{}')
    report_dir = root/'release_reports'
    report_dir.mkdir()
    old = report_dir/'rc-old.json'
    old.write_text('{}')
    report = report_dir/'rc-new.json'
    detail = root/'runtime/reports/release-preflight-diagnostics/rc-new/observations.json'
    checkpoint = detail.parent.parent/'initial/observations.json'
    monkeypatch.setattr(rc, 'git_root', lambda root: root)
    monkeypatch.setattr(rc, 'verify', lambda root: print('VERIFY SOURCE COMPLETE'))
    monkeypatch.setattr(rc, 'candidate_python', lambda root: ('python', {}))
    def child(command, **kwargs):
        report.write_text(json.dumps({'release_status': status, 'preflight': {'steps': [
            {'name': 'release-critical-tests', 'ok': code == 0, 'returncode': code, 'elapsed_s': 900.1}]}}))
        detail.parent.mkdir(parents=True)
        detail.write_text('{}')
        checkpoint.parent.mkdir(parents=True)
        checkpoint.write_text(json.dumps({'final_diagnostic': str(detail)}))
        print(f'Release report: {report}')
        return subprocess.CompletedProcess(command, code)
    monkeypatch.setattr(rc.subprocess, 'run', child)
    assert rc.run(root, 'preflight') == code
    output = capsys.readouterr().out
    assert output.rstrip().endswith(f'Release report: {report}')
    footer = output.rsplit('VERIFY SOURCE COMPLETE', 1)[1]
    assert f'REPORT_STATUS {status}' in footer
    assert f'DIAGNOSTICS {detail}' in footer
    assert str(checkpoint) not in footer and str(old) not in footer
    assert ('FAILED_STEP release-critical-tests' in footer) == bool(code)
    assert not (root/rc.LOCK).exists()


def test_footer_does_not_report_stale_evidence_when_no_new_report(tmp_path, capsys):
    directory = tmp_path/'release_reports'
    directory.mkdir()
    (directory/'rc-old.json').write_text('{}')
    with rc.operation_reporting(tmp_path, 'preflight') as outcome:
        outcome['code'] = 1
    output = capsys.readouterr().out
    assert 'status=FAILED exit=1' in output
    assert 'NO_NEW_RELEASE_REPORT' in output
    assert 'rc-old.json' not in output


def test_footer_retains_diagnostics_on_final_verification_failure(tmp_path, capsys):
    directory = tmp_path/'release_reports'
    directory.mkdir()
    report = directory/'rc-new.json'
    detail = tmp_path/'runtime/reports/release-preflight-diagnostics/rc-new/observations.json'
    with pytest.raises(ValueError, match='CANDIDATE_GIT_DIRTY'):
        with rc.operation_reporting(tmp_path, 'preflight'):
            report.write_text('{"release_status": "candidate-preflight-passed"}')
            detail.parent.mkdir(parents=True)
            detail.write_text('{}')
            raise ValueError('CANDIDATE_GIT_DIRTY')
    output = capsys.readouterr().out
    assert 'status=BLOCKED exit=2' in output
    assert 'FINAL BLOCKER CANDIDATE_GIT_DIRTY' in output
    assert 'outer operation did not complete' in output
    assert output.rstrip().endswith(f'Release report: {report}')


def test_certification_footer_reports_updated_fixed_path(tmp_path, capsys):
    base = tmp_path/'runtime/reports/release_acceptance'/rc.VERSION
    base.mkdir(parents=True)
    report = base/'report.json'
    report.write_text('{"status":"OLD"}')
    with rc.operation_reporting(tmp_path, 'certify') as outcome:
        report.write_text('{"status":"NO_GO","next_action":"qualify source"}')
        outcome['code'] = 1
    output = capsys.readouterr().out
    assert 'REPORT_STATUS NO_GO' in output
    assert 'NEXT_ACTION "qualify source"' in output
    assert output.rstrip().endswith(f'Release report: {report}')


def test_public_dispatch_preserves_footer_as_last_output_on_blocker(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace
    root = tmp_path
    monkeypatch.setattr(lifecycle, 'select', lambda *a, **kw: root)
    monkeypatch.setattr(lifecycle, 'python_ready', lambda *a, **kw: None)
    monkeypatch.setattr(lifecycle, 'provision_deployment_manifests', lambda *a, **kw: {})
    report = root/'release_reports/rc-new.json'
    report.parent.mkdir()
    def run(root, op, args):
        with rc.operation_reporting(root, op):
            report.write_text('{"release_status":"candidate-preflight-passed"}')
            raise ValueError('CANDIDATE_GIT_DIRTY')
    monkeypatch.setattr(rc, 'run', run)
    args = SimpleNamespace(candidate_status=False, report_only=False, write_review_template=False,
                           approve_release=None, candidate_root=None, candidate_commit=None,
                           review=Path('runtime/reports/review.json'), prepare_candidate=False,
                           preflight=True, preflight_timeout=900, build_installer=False)
    assert lifecycle.dispatch(root, args, cert_args=[]) == 2
    captured = capsys.readouterr()
    assert captured.out.rstrip().endswith(f'Release report: {report}')
    assert 'FINAL BLOCKER CANDIDATE_GIT_DIRTY' in captured.out
    assert captured.err == ''
