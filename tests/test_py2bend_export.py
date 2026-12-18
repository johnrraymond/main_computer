"""Exercise the four-way exporter on a small repository when PowerShell is available."""
import shutil
import subprocess
import zipfile
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_py2bend_export_contract():
    script = (ROOT / 'export-main-computer-test-deprecated.ps1').read_text()
    for token in ('Test-Py2BendOwnedPath', 'Test-Py2BendExportPathAllowed',
                  '-ExportPy2Bend:$pendingPy2BendExport',
                  'Expand-Archive -LiteralPath $py2bendResult.ZipPath',
                  'Invoke-ExportSnapshot -ExportMain -ExportGame -ExportNanoJev -ExportPy2Bend'):
        assert token in script
    assert script.count('Test-Py2BendExportPathAllowed -RepoPath $repoPath') == 2


def test_four_archive_payloads(tmp_path):
    shell = shutil.which('pwsh') or shutil.which('powershell')
    if not shell:
        pytest.skip('PowerShell unavailable')
    source = tmp_path / 'repo'
    archive = tmp_path / 'archive'
    compiler = {'tools/python3_to_bend2/__main__.py',
                'tools/python3_to_bend2/kernel.bend',
                'tests/fixtures/python3_to_bend2/sample.c',
                'tests/test_python3_to_bend2_cli.py',
                'tools/seh_lifetime_certify.py', 'tests/test_seh_lifetime_certify.py'}
    shared = {'tools/__init__.py', 'pyproject.toml', 'requirements.txt', 'conftest.py'}
    main = {'deploy/seh/Dockerfile', 'deploy/seh/target.example.json',
            'main_computer/seh/proof.py', 'main_computer/slh/proof.py',
            'tools/unrelated.py', 'tests/test_unrelated.py'}
    game = {'game_projects/demo/game.json'}
    nano = {'nanojev/example.py'}
    for path in compiler | shared | main | game | nano | {'tools/python3_to_bend2/__pycache__/bad.pyc'}:
        target = source / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('fixture')
    subprocess.run([shell, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                    str(ROOT / 'export-main-computer-test-deprecated.ps1'), '-SourceRoot', str(source),
                    '-ArchiveRoot', str(archive)], check=True, timeout=120)
    files = list(archive.glob('*.zip'))
    assert len(files) == 4
    for component, expected in [('py2bend', compiler | shared), ('game', game),
                                ('nanojev', nano), ('main', main | shared)]:
        pattern = 'main_computer_test-' + (component + '-' if component != 'main' else '') + '[0-9]*.zip'
        [path] = archive.glob(pattern)
        with zipfile.ZipFile(path) as z:
            actual = {n.replace('\\', '/').split('/', 1)[1] for n in z.namelist() if not n.endswith(('/', '\\'))}
        assert actual == expected
