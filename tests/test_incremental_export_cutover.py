"""IEX01L: active exporter and installer handoff, independent of legacy policy tests."""
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXPORTERS = ('export-main-computer-test.ps1', 'export-main-computer-test.py',
             'export-main-computer-test-deprecated.ps1')
PREFIXES = ('main_computer', 'game_mc', 'nanojev_mc', 'bend_mc')


def fixture_repo(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    for name in EXPORTERS:
        shutil.copyfile(ROOT / name, source / name)
    for name in ('AGENTS.md', 'main_computer/engine.py', 'tools/bootstrap_main_computer.py',
                 'deploy/seh/Dockerfile', 'deploy/seh/target.example.json',
                 'game_projects/webgl-demo/game.json', 'nanojev/example.py',
                 'tools/python3_to_bend2/__main__.py', 'tests/fixtures/python3_to_bend2/sample.py',
                 'tests/test_python3_to_bend2_cli.py', 'deploy/py2bend/Dockerfile',
                 'deploy/py2bend/smoke.sh', 'deploy/py2bend/requirements-toolchain.txt'):
        p = source / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(name, encoding='utf-8')
    return source


def invoke(tmp_path, source, *args, shell=None):
    if shell:
        cmd = [shell, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
               '-File', str(ROOT / EXPORTERS[0]), '-PythonCommand', sys.executable]
    else:
        cmd = [sys.executable, '-u', str(ROOT / EXPORTERS[1])]
    proc = subprocess.run(cmd + ['-SourceRoot', str(source), '--cache-root', str(tmp_path / 'cache'), *args],
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc.stdout


def assert_composition(output, tmp_path, source):
    repo = Path(output.strip().splitlines()[-1])
    assert repo.name == 'main_computer_test'
    assert repo.parent.name == 'x'
    assert repo.is_relative_to(tmp_path / 'compose')
    zip_root = repo.parent.parent / 'z'
    names = list(zip_root.glob('*.zip'))
    assert len(names) == 4
    for prefix in PREFIXES:
        [path] = [p for p in names if re.fullmatch(prefix + r'-\d{8}-\d{6}-[0-9a-f]{8}\.zip', p.name)]
        with zipfile.ZipFile(path) as z:
            assert z.testzip() is None
            assert all(n.startswith('main_computer_test/') for n in z.namelist())
            for name in EXPORTERS:
                assert ('main_computer_test/' + name in z.namelist()) == (prefix == 'main_computer')
    for name in EXPORTERS + ('game_projects/webgl-demo/game.json', 'nanojev/example.py',
                              'tools/python3_to_bend2/__main__.py'):
        assert (repo / name).read_bytes() == (source / name).read_bytes()


def test_python_exporter_build_and_rehome(tmp_path):
    source = fixture_repo(tmp_path)
    archive = tmp_path / 'archive'
    invoke(tmp_path, source, '-ArchiveRoot', str(archive))
    before = {p.name: p.read_bytes() for p in archive.glob('*.zip')}
    assert len(before) == 4
    output = invoke(tmp_path, source, '-ArchiveRoot', str(archive))
    assert 'main: 0 files changed' in output
    assert before == {p.name: p.read_bytes() for p in archive.glob('*.zip')}
    (source / 'game_projects/webgl-demo/game.json').write_text('edited game')
    output = invoke(tmp_path, source, '-ArchiveRoot', str(archive))
    assert 'game: 1 file changed -> game_mc-' in output
    assert len(set(p.name for p in archive.glob('*.zip')) - before.keys()) == 1
    output = invoke(tmp_path, source, '-InstallerReHome', '-InstallerReHomeRoot', str(tmp_path / 'compose'))
    assert_composition(output, tmp_path, source)


@pytest.mark.skipif(not (shutil.which('pwsh') or shutil.which('powershell')), reason='PowerShell unavailable')
def test_powershell_wrapper_real_rehome_and_error_propagation(tmp_path):
    source = fixture_repo(tmp_path)
    shell = shutil.which('pwsh') or shutil.which('powershell')
    output = invoke(tmp_path, source, '-InstallerReHome', '-InstallerReHomeRoot', str(tmp_path / 'compose'), shell=shell)
    assert_composition(output, tmp_path, source)
    failure = subprocess.run([shell, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
                              str(ROOT / EXPORTERS[0]), '-PythonCommand', sys.executable, '--not-a-valid-option'],
                             capture_output=True, text=True, timeout=30)
    assert failure.returncode != 0


def test_active_exporter_smoke():
    p = subprocess.run([sys.executable, '-u', str(ROOT / EXPORTERS[1]), '--self-test'],
                       capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stdout + p.stderr


def test_builder_and_release_require_active_exporter():
    from tools.project_diagnosis import check_required_release_files
    result = check_required_release_files(ROOT)
    assert set(EXPORTERS).issubset(result.detail['required'])
    from main_computer.static_code_analyzer import load_export_rules
    rules = load_export_rules(ROOT)
    assert set(EXPORTERS).issubset(rules.export_items)
    wrapper = (ROOT / EXPORTERS[0]).read_text()
    assert '& $python -u $exporter @forward' in wrapper and 'Compress-Archive' not in wrapper
    assert 'Compress-Archive' in (ROOT / EXPORTERS[2]).read_text()
    stage0 = (ROOT / 'bootstrap-main-computer-python-windows.ps1').read_text()
    assert stage0.index('$pythonExe = Resolve-ManagedPython', stage0.index('$bootstrapExitCode = 0')) < stage0.index('Invoke-InstallerReHome -SourceRoot $resolvedRepoRoot')
    builder = (ROOT / 'scripts/windows/build-main-computer-nsis-installer.experimental-v7.ps1').read_text()
    for name in EXPORTERS:
        assert f'RelativePath = "{name}"' in builder
