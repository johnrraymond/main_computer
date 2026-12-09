"""RC04I2: Setup calls the real recovery CLI on real disposable storage."""
from __future__ import annotations
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from test_install_data_recovery import Offline, put, slot
from test_install_software_rollback import fixture, metadata_env

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts/windows'
BUILDER = SCRIPTS / 'build-main-computer-nsis-installer.experimental-v7.ps1'
SPEC = importlib.util.spec_from_file_location('setup_recovery_driver', SCRIPTS / 'installer-recovery.py')
D = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(D)


def call(root, action, phase, path, ticket):
    return D.main(['--root', str(root), '--mode', 'debug', '--action', action,
                   '--phase', phase, '--path', str(path), '--ticket', str(ticket)])


def offline(monkeypatch):
    life = Offline()
    for module in (D.install_backup, D.install_restore, D.install_rollback):
        original = module.main
        monkeypatch.setattr(module, 'main', lambda args, fn=original: fn(args, lifecycle_factory=lambda *_: life))
    return life


def test_setup_backup_restore_real_bytes_and_other_lane_untouched(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    monkeypatch.delenv('MAIN_COMPUTER_ONLYOFFICE_STORAGE_ROOT', raising=False)
    life = offline(monkeypatch)
    root = slot(tmp_path, 'debug')
    dev = slot(tmp_path, 'dev', 'unleashed')
    doc = put(root, 'documents/report.txt', b'original')
    protected = put(dev, 'documents/report.txt', b'untouched')
    dest = tmp_path / 'backups with spaces'
    ticket = tmp_path / 'ticket.json'
    assert call(root, 'backup', 'preview', dest, ticket) == 0
    assert ticket.exists() and life.stops == 0 and not dest.exists()
    assert call(root, 'backup', 'apply', dest, ticket) == 0
    assert not ticket.exists() and life.stops == life.starts == 1
    backup, = dest.glob('backup-*')
    assert D.R.verify_backup(backup)['status'] == 'PASS'
    assert 'Verified backup:' in capsys.readouterr().out
    doc.write_bytes(b'newer work')
    assert call(root, 'restore', 'preview', backup, ticket) == 0
    assert doc.read_bytes() == b'newer work' and life.stops == 1
    assert call(root, 'restore', 'apply', backup, ticket) == 0
    assert doc.read_bytes() == b'original' and protected.read_bytes() == b'untouched'
    assert life.stops == life.starts == 2
    assert not ticket.exists()
    reports = list((tmp_path/'.main-computer-tools/setup-recovery').glob('*/runtime/reports/install-recovery/*.json'))
    assert len(reports) == 4 and all(json.loads(p.read_text())['status']=='PASS' for p in reports)
    report = next(json.loads(p.read_text()) for p in reports if p.name.startswith('restore-') and 'prior' in json.loads(p.read_text())['result'])
    assert (Path(report['result']['prior'])/'documents/report.txt').read_bytes() == b'newer work'


def test_setup_portable_restore_uses_existing_owner(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    monkeypatch.delenv('MAIN_COMPUTER_ONLYOFFICE_STORAGE_ROOT', raising=False)
    offline(monkeypatch)
    root = slot(tmp_path, 'debug')
    target = slot(tmp_path, 'replacement')
    put(root, 'documents/report.txt', b'portable')
    put(root, 'runtime/state/secret.txt', b'not portable')
    dest, ticket = tmp_path/'backups', tmp_path/'ticket.json'
    assert call(root, 'backup', 'preview', dest, ticket) == 0
    assert call(root, 'backup', 'apply', dest, ticket) == 0
    backup, = dest.glob('backup-*')
    assert call(target, 'restore', 'preview', backup, ticket) == 0
    assert call(target, 'restore', 'apply', backup, ticket) == 0
    assert (target/'documents/report.txt').read_bytes() == b'portable'
    assert not (target/'runtime/state/secret.txt').exists()


def test_setup_revert_uses_production_swap(tmp_path, monkeypatch):
    metadata_env(tmp_path, monkeypatch)
    root, previous, _ = fixture(tmp_path)
    life = offline(monkeypatch)
    ticket = tmp_path/'ticket.json'
    assert call(root, 'revert', 'preview', '', ticket) == 0
    assert life.stops == 0
    assert call(root, 'revert', 'apply', '', ticket) == 0
    assert (root/'mcel_apps/example/application.js').read_bytes() == b'old'
    assert (root/'documents/after-upgrade.txt').read_bytes() == b'new document'
    assert life.stops == life.starts == 1


def test_setup_requires_preview_and_refuses_stale_approval(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    life = offline(monkeypatch)
    root = slot(tmp_path, 'debug')
    dest, ticket = tmp_path/'backups', tmp_path/'ticket.json'
    assert call(root, 'backup', 'apply', dest, ticket) == 1
    assert call(root, 'backup', 'preview', dest, ticket) == 0
    record = root/'runtime/main-computer-install.json'
    data = json.loads(record.read_text()); data['new_field'] = True
    D.R.atomic_json(record, data)
    assert call(root, 'backup', 'apply', dest, ticket) == 1
    assert life.stops == 0 and not dest.exists()


def test_setup_cancel_preview_does_not_mutate_selected_data(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    life = offline(monkeypatch)
    root = slot(tmp_path, 'debug')
    doc = put(root, 'documents/report.txt', b'original')
    ticket = tmp_path/'ticket.json'
    assert call(root, 'backup', 'preview', tmp_path/'backups', ticket) == 0
    ticket.unlink()  # NSIS No branch
    assert doc.read_bytes() == b'original' and life.stops == 0


def test_live_projection_keeps_full_raw_log_and_filters_secrets():
    log, messages = io.StringIO(), []
    p = D.Progress(log, messages.append)
    p.write('MC ROLLBACK PROGRESS stage=verify-package-hashes elapsed=1.2s completed=1/'); p.write('10 root=SECRET\n')
    p.write('https://user:SECRET@example.com\nMC BACKUP documents PASS files=7\n')
    assert messages == ['verify-package-hashes: PROGRESS (1.2s) 1/10', 'Backed up documents: 7 files']
    assert 'SECRET' in log.getvalue() and 'SECRET' not in ''.join(messages)


def test_nsis_recovery_routes_bypass_installation_and_require_confirmation():
    s = BUILDER.read_text(encoding='utf-8-sig')
    assert 'Page custom RecoveryPathPage RecoveryPathPageLeave' in s
    assert 'nsDialogs::SelectFolderDialog' in s
    assert 'EnableWindow $RevertRadio 0' in s and 'EnableWindow $BackupRadio 0' in s
    assert 'StrCpy $PackageRoot "$PLUGINSDIR\\recovery"' in s
    assert '${If} $InstallAction != "maintenance"\n    RMDir /r "$INSTDIR\\payload\\main_computer_test"' in s
    section = s.split('Section "Run Main Computer Python installer" SecBootstrap',1)[1].split('SectionEnd',1)[0]
    assert section.index('Call RunSetupRecovery') < section.index('Checking host requirements')
    assert 'Goto bootstrap_done' in section
    assert section.index('Call CreateMainComputerModeShortcuts') < section.rindex('Call RunSetupRecovery')
    recovery = s.split('Function RunSetupRecovery\n',1)[1].split('FunctionEnd',1)[0]
    assert recovery.index('-Phase preview') < recovery.index('MB_YESNO|MB_DEFBUTTON2') < recovery.index('-Phase apply')
    assert 'SetErrorLevel 2' in recovery and 'Abort "Recovery cancelled' in recovery
    assert 'SetErrorLevel 1' in recovery
    assert 'StrCpy $ExistingSlotAtSelection "1"' in s
    assert 'StrCmp $ExistingSlotAtSelection "1" existing_selection' in s


def test_powershell_bridge_binds_registered_python_and_runtime():
    s = (SCRIPTS/'installer-recovery.ps1').read_text()
    assert '$record.venv_python -ne $python -or $launcher.venv_python -ne $python' in s
    assert 'ReparsePoint' in s and 'Push-Location -LiteralPath $PSScriptRoot' in s
    assert '& $python -I -B -u $driver' in s and 'exit $code' in s
    assert '$env:MAIN_COMPUTER_CONTAINER_RUNTIME = $record.container_runtime' in s


def test_native_nsis_definition_compiles(tmp_path):
    compiler = shutil.which('makensis.exe') or shutil.which('makensis')
    if not compiler and os.name == 'nt':
        for env in ('ProgramFiles(x86)', 'ProgramFiles'):
            path = Path(os.environ.get(env, 'C:/Program Files'))/'NSIS/makensis.exe'
            if path.is_file():
                compiler = str(path); break
    if not compiler or os.name != 'nt':
        pytest.skip('Native Windows NSIS compiler required')
    s = BUILDER.read_text(encoding='utf-8-sig').split("$nsi = @'\n",1)[1].split("\n'@",1)[0]
    (tmp_path/'payload/main_computer_test').mkdir(parents=True)
    (tmp_path/'payload/main_computer_test/sample.txt').write_text('sample')
    (tmp_path/'Install-MainComputer-from-Package.nsis-experimental-v7.ps1').write_text('exit 0')
    (tmp_path/'installer-package.json').write_text('{}')
    nsi = tmp_path/'test.nsi'; nsi.write_text(s, encoding='ascii')
    output = subprocess.run([compiler, '/V3', '/DMainComputerVersion=0.1.0', f'/DStageRoot={tmp_path}', f'/DOutputRoot={tmp_path}', str(nsi)], capture_output=True, text=True)
    assert output.returncode == 0, output.stdout + output.stderr
    assert (tmp_path/'MainComputer-0.1.0-Setup.exe').is_file()


def test_setup_only_five_operation_names():
    import re
    s = BUILDER.read_text(encoding='utf-8-sig')
    page = s.split('Function ExistingInstallPage\n',1)[1].split('FunctionEnd',1)[0]
    empty, existing = page.split('existing_install:',1)
    names = lambda text: re.findall(r'NSD_CreateRadioButton[^\n]+"([^"\n]+)"', text)
    assert names(empty) == ['Install','Restore']
    assert names(existing) == ['Upgrade','Revert','Backup','Restore','Install']
    assert '$PortableRadio' not in s and '$CancelRadio' not in s


def test_setup_restore_other_installation_refuses_occupied_target_at_preview(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    monkeypatch.delenv('MAIN_COMPUTER_ONLYOFFICE_STORAGE_ROOT', raising=False)
    life = offline(monkeypatch)
    root = slot(tmp_path, 'debug')
    target = slot(tmp_path, 'replacement')
    put(root, 'documents/report.txt', b'original')
    existing = put(target, 'documents/report.txt', b'other work')
    dest, ticket = tmp_path/'backups', tmp_path/'ticket.json'
    assert call(root, 'backup', 'preview', dest, ticket) == 0
    assert call(root, 'backup', 'apply', dest, ticket) == 0
    backup, = dest.glob('backup-*')
    assert call(target, 'restore', 'preview', backup, ticket) == 1
    assert not ticket.exists() and existing.read_bytes() == b'other work'
    assert life.stops == life.starts == 1
