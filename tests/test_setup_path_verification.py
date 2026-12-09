"""RC04I3: executable argument routing, not a second recovery implementation."""
from pathlib import Path
import os
import re
import shutil
import subprocess

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts/windows'
BUILDER = SCRIPTS / 'build-main-computer-nsis-installer.experimental-v7.ps1'
RUNNER = SCRIPTS / 'verify-main-computer-setup-path.ps1'


def definition():
    return BUILDER.read_text(encoding='utf-8-sig').split("$nsi = @'\n", 1)[1].split("\n'@", 1)[0]


def fn(s, name):
    return re.search(r'^Function ' + re.escape(name) + r'\n.*?^FunctionEnd$', s, re.M | re.S)[0]


def test_explicit_debug_only_routes_and_stage():
    s = definition()
    init = fn(s, '.onInit')
    configure = fn(s, 'ConfigureVerificationOperation')
    assert init.index('"/VERIFYDEBUG"') < init.index('"/VERIFYOP="')
    assert 'IfSilent 0 normal_init' in init
    assert '${If} $VerifyDebugRun != "1"' in configure
    for operation in ('install', 'upgrade', 'backup', 'restore', 'revert'):
        assert f'$VerifyOperation != "{operation}"' in configure
    assert '"/VERIFYFRESH"' in configure
    assert '"/VERIFYRUN="' in configure and 'StrCmp $1 "12"' in configure
    assert 'StrCpy $INSTDIR "$PROFILE\\.mcv\\$VerifyRunId"' in configure
    assert 'IfFileExists "$INSTDIR" invalid_verify_operation' in configure
    assert 'GetFileAttributesW' in configure
    assert 'StrCpy $InstallAction "maintenance"' in configure
    assert 'StrCpy $RecoveryAction "portable"' in configure
    assert 'SetAutoClose true' in configure
    for page in ('ModePage', 'ExistingInstallPage', 'RecoveryPathPage', 'ContainerRuntimePage'):
        assert fn(s, page).splitlines()[1:4] == ['  ${If} $VerifyOperation != ""', '    Abort', '  ${EndIf}']


def test_automation_reuses_same_preview_and_mutating_sections():
    s = definition()
    recovery = fn(s, 'RunSetupRecovery')
    assert recovery.index('-Phase preview') < recovery.index('Goto approved') < recovery.index('-Phase apply')
    assert 'SetErrorLevel 1' in recovery and 'Quit' in recovery
    assert 'FileWrite $0 "$VerifyRunId|debug|$VerifyOperation|$InstallAction|$RecoveryAction' in fn(s, '.onInstSuccess')
    assert 'SetErrorLevel 1' in fn(s, '.onInstFailed')
    assert s.count('-InstallRoot "$ResolvedInstallRoot" -VerboseBootstrap') == 1


def test_runner_requires_explicit_operation_and_verifies_actual_executable():
    s = RUNNER.read_text()
    assert "ValidateSet('Install','Upgrade','Revert','Backup','Restore')" in s
    assert 'if (-not $Apply)' in s and ' -not $AllowFreshInstall' in s
    assert 'Assert-DebugInstallTarget' in s
    assert 'Start-Process -FilePath $exe -ArgumentList $argsLine' in s
    assert '/VERIFYDEBUG /VERIFYOP=$operationKey /VERIFYRUN=$short' in s
    assert 'Wait-VerificationProcess' in s
    assert 'SETUP_VERIFY_OPERATION_RECEIPT_MISSING_OR_WRONG' in s
    assert 'SETUP_VERIFY_EXPECTED_TWO_NEW_RECOVERY_REPORTS' in s
    assert 'SETUP_VERIFY_WRONG_INSTALLED_PACKAGE' in s
    assert 'Confirm-DebugPreservation' in s
    assert 'verify-main-computer-installation.ps1' in s
    assert 'release_approval=$false' in s
    assert 'tools.install_backup' not in s and 'tools.install_restore' not in s and 'tools.install_revert' not in s


def windows_compiler():
    if os.name != 'nt':
        pytest.skip('Native Windows NSIS required')
    compiler = shutil.which('makensis.exe') or shutil.which('makensis')
    if not compiler:
        for env in ('ProgramFiles(x86)', 'ProgramFiles'):
            candidate = Path(os.environ.get(env, 'C:/Program Files')) / 'NSIS/makensis.exe'
            if candidate.is_file():
                return str(candidate)
        pytest.skip('Native Windows NSIS compiler not installed')
    return compiler


def test_backup_admission_does_not_require_existing_parent():
    configure = fn(definition(), 'ConfigureVerificationOperation')
    assert 'GetFullPathName $1 $RecoveryPath' not in configure
    assert "GetFullPathNameW(w r3, i ${NSIS_MAX_STRLEN}, w .r1, p 0) i.r2" in configure
    assert 'StrCmp $1 $RecoveryPath 0 invalid_verify_operation' in configure
    assert 'SetErrorLevel $VerifyRejectCode' in configure
    for code in range(20, 29):
        assert f'StrCpy $VerifyRejectCode "{code}"' in configure
        assert re.search(rf"^\s*{code} \{{'[^']+'\}}", RUNNER.read_text(), re.M)


def test_native_debug_argument_routing_without_touching_real_installation(tmp_path):
    compiler = windows_compiler()
    s = definition()
    # Compile the actual argument and receipt callbacks, but do not include
    # the actual extraction/mutation sections. Both roots are fixture-only.
    vars_ = '\n'.join(re.findall(r'^Var \w+$', s, re.M))
    callbacks = '\n\n'.join(fn(s, n) for n in ('.onInit', 'ConfigureVerificationOperation',
                                               'ResolveSelectedInstallRoot', '.onInstSuccess', '.onInstFailed'))
    stages = tmp_path / 'stages'
    stages.mkdir()
    callbacks = callbacks.replace(r'$PROFILE\.mcv', str(stages))
    callbacks = callbacks.replace(r'$PROFILE\.main-computer-tools\installs\main_computer_test-test-',
                                  str(tmp_path / 'fixture-'))
    exe = tmp_path / 'route-fixture.exe'
    nsi = tmp_path / 'route-fixture.nsi'
    nsi.write_text('\n'.join(['Unicode true', '!include "LogicLib.nsh"', '!include "FileFunc.nsh"',
                             'Name "Debug routing fixture"', f'OutFile "{exe}"',
                             f'InstallDir "{tmp_path / "unused"}"', 'RequestExecutionLevel user',
                             'Page instfiles', vars_, callbacks,
                             'Section', '  DetailPrint "Routing only; no production actions"', 'SectionEnd']),
                   encoding='ascii')
    result = subprocess.run([compiler, '/V3', str(nsi)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    backup = tmp_path / 'backup with spaces'
    backup.mkdir()
    (backup / 'manifest.json').write_text('{}')
    env = {**os.environ, 'MC_SETUP_VERIFY_BACKUP_PATH': str(backup)}
    debug = tmp_path / 'fixture-debug'

    def run(id_, args, expected=None, *, path=None, expected_code=None):
        # The fixture has no extraction, host provisioning, or recovery code.
        child_env = dict(env)
        if path is not None:
            child_env['MC_SETUP_VERIFY_BACKUP_PATH'] = str(path)
        result = subprocess.run([str(exe), '/S', *args, f'/VERIFYRUN={id_}'], env=child_env, timeout=60)
        if expected_code is not None:
            assert result.returncode == expected_code
        receipt = stages / id_ / 'setup-verification.txt'
        if expected is None:
            assert result.returncode != 0 and not receipt.exists()
        else:
            assert result.returncode == 0
            assert receipt.read_text().strip() == f'{id_}|debug|{expected}'

    prefix = ['/VERIFYDEBUG', '/VERIFYRUNTIME=docker']
    run('000000000001', [], None)
    run('000000000002', ['/VERIFYOP=install'], None)
    run('000000000003', prefix + ['/VERIFYOP=upgrade'], None)
    run('000000000004', prefix + ['/VERIFYOP=install'], 'install|new|')
    run('000000000005', prefix + ['/VERIFYOP=restore'], 'restore|new|portable')
    debug.mkdir()
    (debug / 'installed.txt').write_text('fixture')
    run('000000000006', prefix + ['/VERIFYOP=install'], None)
    run('000000000007', prefix + ['/VERIFYOP=install', '/VERIFYFRESH'], 'install|fresh|')
    for i, (operation, expected) in enumerate([('upgrade', 'upgrade|upgrade|'),
                                                ('backup', 'backup|maintenance|backup'),
                                                ('restore', 'restore|maintenance|restore'),
                                                ('revert', 'revert|maintenance|revert')], 8):
        run(f'{i:012x}', prefix + [f'/VERIFYOP={operation}'], expected)
    # Real functional campaign supplies a new destination with a missing
    # parent directory. It must reach the shared operation without creating
    # the backup directory during argument admission.
    new_dest = tmp_path / 'missing parent' / 'new backup'
    run('000000000020', prefix + ['/VERIFYOP=backup'], 'backup|maintenance|backup', path=new_dest)
    assert not new_dest.parent.exists()
    run('000000000021', prefix + ['/VERIFYOP=backup'], path=r'relative\backup', expected_code=25)
    run('000000000022', prefix + ['/VERIFYOP=restore'], path=new_dest, expected_code=26)
    run('000000000023', ['/VERIFYOP=backup'], expected_code=20)
    run('000000000024', prefix + ['/VERIFYOP=bad'], expected_code=21)
    run('000000000025', prefix + ['/VERIFYOP=install'], expected_code=24)
    # A rejected reused token must leave the original receipt untouched.
    reused = subprocess.run([str(exe), '/S', *prefix, '/VERIFYOP=backup', '/VERIFYRUN=000000000020'], env=env, timeout=60)
    assert reused.returncode == 23
    assert (stages / '000000000020' / 'setup-verification.txt').read_text().strip() == '000000000020|debug|backup|maintenance|backup'
    assert not (tmp_path / 'fixture-unleashed').exists()


def test_native_powershell_runner_parses():
    if os.name != 'nt' or not shutil.which('powershell.exe'):
        pytest.skip('Native Windows PowerShell required')
    command = ("$tokens=$null; $errors=$null; "
               "[System.Management.Automation.Language.Parser]::ParseFile($env:MC_SETUP_TEST_SCRIPT,[ref]$tokens,[ref]$errors) | Out-Null; "
               "if ($errors.Count) { $errors | Out-String | Write-Host; exit 1 }; exit 0")
    result = subprocess.run(['powershell.exe', '-NoProfile', '-Command', command],
                            env={**os.environ, 'MC_SETUP_TEST_SCRIPT': str(RUNNER)}, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
