from __future__ import annotations

import importlib.util
import json
from email.message import Message
from pathlib import Path
import re
import sys
import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts/windows'
spec = importlib.util.spec_from_file_location('post_install_verify', SCRIPTS / 'post-install-verify.py')
V = importlib.util.module_from_spec(spec)
assert spec.loader
spec.loader.exec_module(V)


def fixture(root):
    for rel in V.REQUIRED:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(rel.encode())
    m = {'schema': 'mc.post-install-manifest.v1', 'version': '0.1.0', 'build_id': '1' * 32,
         'files': {rel: V.sha(root / rel) for rel in V.REQUIRED}}
    (root / V.MANIFEST).write_text(json.dumps(m), encoding='utf-8')
    return m


def test_real_install_copy_preserves_manifest_and_verifier(tmp_path):
    from main_computer.bootstrap.install_root import copy_clean_tree
    source = tmp_path / 'source'
    fixture(source)
    dest = tmp_path / 'installed'
    copy_clean_tree(source, dest)
    assert V.verify_manifest(dest, V.sha(source / V.MANIFEST))['critical_files'] == len(V.REQUIRED)
    assert (dest / V.MANIFEST).read_bytes() == (source / V.MANIFEST).read_bytes()


@pytest.mark.parametrize('defect,reason', [('missing','MISSING_OR_EXTERNAL_FILE'), ('tampered','FILE_HASH_MISMATCH'), ('wrong-build','WRONG_INSTALLER_MANIFEST'), ('empty','INVALID_INSTALLER_MANIFEST'), ('arbitrary','INVALID_INSTALLER_MANIFEST')])
def test_invalid_manifest_rejected(tmp_path, defect, reason):
    m = fixture(tmp_path)
    expected = None
    target = tmp_path / 'start_v2.bat'
    if defect == 'missing': target.unlink()
    if defect == 'tampered': target.write_bytes(b'tampered')
    if defect == 'wrong-build': expected = 'a' * 64
    if defect in ('empty', 'arbitrary'):
        m['files'] = {} if defect == 'empty' else {'../../unrelated': 'a' * 64}
        (tmp_path / V.MANIFEST).write_text(json.dumps(m))
    with pytest.raises(ValueError, match=reason): V.verify_manifest(tmp_path, expected)


def test_launcher_must_bind_real_install(tmp_path, monkeypatch):
    python = tmp_path / 'venv/python.exe'
    python.parent.mkdir()
    python.touch()
    monkeypatch.setattr(sys, 'executable', str(python))
    monkeypatch.setattr(sys, 'prefix', str(python.parent))
    m = {'schema_version': 1, 'tree_kind': 'installed', 'mode': 'debug', 'container_runtime': 'podman',
         'install_root': str(tmp_path), 'venv_python': str(python)}
    p = tmp_path / V.LAUNCHER
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps(m))
    assert V.verify_launcher(tmp_path)['mode'] == 'debug'
    m['install_root'] = str(tmp_path / 'other')
    p.write_text(json.dumps(m))
    with pytest.raises(ValueError, match='INVALID_INSTALLED_LAUNCHER'): V.verify_launcher(tmp_path)


class AuthFixture:
    def __init__(self, defect=None):
        self.live = False
        self.defect = defect
        self.calls = []

    def send(self, host, path, *, cookie=None, body=None):
        assert host == 'unleashed.main-computer.localhost'
        self.calls.append(path)
        headers = Message()
        value = {'ok': True}
        status = 200
        if path == V.AUTH + 'session':
            value.update(authenticated=bool(cookie and self.live), proof_available=True)
        elif path == V.AUTH + 'challenge':
            value.update(algorithm='HMAC-SHA256', challenge_id='cid', nonce='nonce')
        elif path == V.AUTH + 'verify':
            self.live = True
            value['authenticated'] = True
            headers['Set-Cookie'] = f'{V.COOKIE}=disposable; Path=/; HttpOnly; SameSite=Strict' + ('' if self.defect == 'cookie' else '; Secure')
        elif path == V.AUTH + 'logout':
            if self.defect != 'logout': self.live = False
            value['authenticated'] = False
        elif path == V.IDENTITIES:
            if cookie and self.live:
                value.update(schema='mcel.slh.identities.v4b', state='AVAILABLE', identities=[])
            else: status = 200 if self.defect == 'anonymous' else 401
        elif path == '/applications/worker':
            assert cookie and self.live
            return (200, headers, b'wrong' if self.defect == 'shell' else b'<body data-mcel-shell-canonical-promoted="true"><iframe id="mcel-shell-frame"></iframe></body>')
        else:
            raise AssertionError(path)
        return status, headers, json.dumps(value).encode()


@pytest.mark.parametrize('defect', [None, 'cookie', 'shell', 'logout', 'anonymous'])
def test_authentication_requires_real_checks_and_revokes_on_failure(defect):
    f = AuthFixture(defect)
    checks = {}
    def check(name, ok, reason=None): checks[name] = ok
    def invoke():
        V.auth_checks('unleashed.main-computer.localhost', None, check, send=f.send, sign=lambda *_: {'challenge_id':'cid','signature':'test'})
    if defect:
        with pytest.raises(ValueError): invoke()
    else:
        invoke()
        assert all(checks.values()) and checks['canonical-worker-shell'] and checks['protected-backend-api']
    if defect not in ('logout', 'anonymous'):
        assert not f.live and checks['disposable-session-revoked']
    if defect == 'logout': assert checks['disposable-session-revoked'] is False
    if defect == 'anonymous': assert V.AUTH + 'verify' not in f.calls


def test_builder_binds_the_same_manifest_and_runs_real_setup_and_installed_verifier():
    helper = (SCRIPTS / 'installer-post-verification.ps1').read_text()
    manifest = helper.split('$paths = @(', 1)[1].split(')',1)[0]
    assert set(re.findall(r"'([^']+)'", manifest)) == V.REQUIRED
    builder = (SCRIPTS / 'build-main-computer-nsis-installer.experimental-v7.ps1').read_text()
    assert builder.index('$postInstallManifest = Write-PostInstallManifest') < builder.index('& $compiler.Path @nsisArgs') < builder.index('Invoke-InstallerPostVerification -SetupExe')
    assert 'if ($VerifyDebugInstall) { Assert-DebugInstallTarget | Out-Null }' in builder
    assert 'Start-Process -FilePath $SetupExe -ArgumentList "/VERIFYDEBUG /D=$setupRoot" -PassThru' in helper
    assert 'start_v2.bat -OpenBrowser' in helper
    assert 'VERIFY_INSTALL_EXISTING_DEBUG_IDENTITY_MISMATCH' in helper
    assert 'VERIFY_INSTALL_WRONG_MANIFEST' in helper
    assert 'VERIFY_INSTALL_INVALID_RECEIPT' in helper
    assert 'VERIFY_INSTALL_NORMAL_STARTUP_FAILED' in helper


def test_actual_source_manifest_inputs_exist_and_survive_install_filter():
    from main_computer.bootstrap.install_root import repo_path_allowed
    for rel in V.REQUIRED:
        assert (ROOT / rel).is_file(), rel
        assert repo_path_allowed(rel, is_dir=False)
    assert repo_path_allowed(V.MANIFEST, is_dir=False)


def test_debug_verification_is_an_explicit_runtime_option_not_a_different_build():
    builder = (SCRIPTS / 'build-main-computer-nsis-installer.experimental-v7.ps1').read_text()
    helper = (SCRIPTS / 'installer-post-verification.ps1').read_text()
    init = builder.split('Function .onInit', 1)[1].split('FunctionEnd', 1)[0]
    assert init.index('StrCpy $InstallModeKey "unleashed"') < init.index('${GetOptions} $0 "/VERIFYDEBUG" $1') < init.index('StrCpy $InstallModeKey "debug"')
    assert 'EnableWindow $ModeRadioUnleashed 0' in builder and 'EnableWindow $ModeRadioSafe 0' in builder
    assert builder.count('$InstallModeKey != "debug"') == 2
    assert helper.index('VERIFY_INSTALL_DEBUG_ROOT_REQUIRED') < helper.index('start_v2.bat -OpenBrowser')
    assert helper.index('VERIFY_INSTALL_DEBUG_LAUNCHER_REQUIRED') < helper.index('start_v2.bat -OpenBrowser')
    assert "$observed.mode -ne 'debug'" in helper
    assert "mode='debug'" in helper
    assert '[switch]$VerifyDebugInstall' in builder


@pytest.mark.parametrize('defect', [None, 'mode', 'root', 'python', 'launcher', 'runtime'])
def test_install_record_must_match_launcher(tmp_path, defect):
    launcher = {'mode':'debug', 'container_runtime':'docker', 'runtime_profile':'test'}
    record = {**launcher, 'install_root':str(tmp_path), 'venv_python':sys.executable,
              'launcher_context':str(tmp_path / V.LAUNCHER)}
    if defect == 'mode': record['mode'] = 'unleashed'
    if defect == 'root': record['install_root'] = str(tmp_path / 'other')
    if defect == 'python': record['venv_python'] = str(tmp_path / 'other-python.exe')
    if defect == 'launcher': record['launcher_context'] = str(tmp_path / 'elsewhere.json')
    if defect == 'runtime': record['container_runtime'] = 'podman'
    p = tmp_path / V.INSTALL_MANIFEST
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps(record))
    if defect:
        with pytest.raises(ValueError, match='INSTALL_RECORD_LAUNCHER_MISMATCH'):
            V.verify_install_record(tmp_path, launcher)
    else:
        assert V.verify_install_record(tmp_path, launcher) == record


def test_debug_refresh_preserves_existing_managed_slot_and_does_not_require_primary_shutdown():
    helper = (SCRIPTS / 'installer-post-verification.ps1').read_text()
    guard = helper.split('function Assert-DebugInstallTarget {', 1)[1].split('function Confirm-DebugPreservation', 1)[0]
    assert 'VERIFY_INSTALL_DEBUG_RUNNING' not in guard
    assert 'Get-NetTCPConnection' not in guard
    assert 'Stop-Process' not in guard
    assert 'ReparsePoint' in guard
    assert 'VERIFY_INSTALL_EXISTING_DEBUG_IDENTITY_MISMATCH' in guard
    assert 'REFUSED_EXISTING_AUTHORITY' not in helper
    assert 'Get-PostInstallDefaultRoots' not in helper
    assert "Join-Path $env:USERPROFILE '.mcv'" in helper
    assert helper.index('Confirm-DebugPreservation -Before $before') < helper.index('start_v2.bat -OpenBrowser')
    assert 'VERIFY_INSTALL_DEBUG_PRESERVATION_ARCHIVE_REQUIRED' in helper
    assert 'VERIFY_INSTALL_DEBUG_PRESERVATION_IDENTITY_MISMATCH' in helper
    assert 'AutoForceInstall' not in helper


def test_debug_setup_path_budget_uses_actual_composed_payload_before_compile_and_launch():
    from pathlib import PureWindowsPath
    relative = PureWindowsPath('payload/main_computer_test/game_projects/webgl-demo/generated/gameplay-plugins/plugin.hand-authored.opening-shuttle-ambush.001/content/encounters/opening-shuttle-ambush-elite-wave.json')
    old = PureWindowsPath(r'C:\Users\subsi\AppData\Local\MainComputer\DebugVerification\95ff3492b4ab48ee9392425eebed0aac')
    new = PureWindowsPath(r'C:\Users\subsi\.mcv\95ff3492b4ab')
    assert len(str(old / relative)) == 277
    assert len(str(new / relative)) == 217
    assert len(str(new / relative)) <= 259
    helper = (SCRIPTS / 'installer-post-verification.ps1').read_text()
    builder = (SCRIPTS / 'build-main-computer-nsis-installer.experimental-v7.ps1').read_text()
    assert 'Get-ChildItem -LiteralPath $source -Recurse -Force -ErrorAction Stop' in helper
    assert 'if ($item.PSIsContainer) { 247 } else { 259 }' in helper
    assert 'VERIFY_INSTALL_NSIS_PATH_LIMIT' in helper
    assert 'VERIFY_INSTALL_UNSAFE_SETUP_STAGE' in helper
    assert 'VERIFY_INSTALL_SETUP_STAGE_EXISTS' in helper
    assert builder.index('Assert-DebugSetupPathBudget -PayloadRoot $payloadRoot') < builder.index('& $compiler.Path @nsisArgs')
    assert helper.index('Assert-DebugSetupPathBudget -PayloadRoot (Split-Path') < helper.index('Start-Process -FilePath $SetupExe')


def test_interactive_setup_and_launcher_have_no_overall_wait_deadline():
    helper = (SCRIPTS / 'installer-post-verification.ps1').read_text()
    wait = helper.split('function Wait-VerificationProcess {', 1)[1].split('function Invoke-InstallerPostVerification', 1)[0]
    assert 'while (-not $Process.WaitForExit(10000))' in wait
    assert 'WAITING pid=' in wait and 'Elapsed.TotalSeconds' in wait
    assert 'EXIT pid=' in wait
    assert 'throw ' not in wait and 'break' not in wait and 'Stop-Process' not in wait
    invoke = helper.split('function Invoke-InstallerPostVerification {', 1)[1]
    assert invoke.index('Start-Process -FilePath $SetupExe') < invoke.index('Wait-VerificationProcess -Process $process') < invoke.index('$record.installer_exit_code = $process.ExitCode') < invoke.index('VERIFY_INSTALL_SETUP_EXIT_')
    assert invoke.index('Wait-VerificationProcess -Process $startup') < invoke.index('$record.startup_exit_code = $startup.ExitCode') < invoke.index('VERIFY_INSTALL_NORMAL_STARTUP_FAILED')
    assert 'WaitForExit(' not in invoke
    assert 'VERIFY_INSTALL_SETUP_TIMEOUT' not in helper
    assert 'VERIFY_INSTALL_STARTUP_TIMEOUT' not in helper


@pytest.mark.parametrize('responses,passes,waits', [
    ([503, 200, 'ready'], True, 2),
    ([200, 200, 200], False, 2),
    ([401], False, 0),
    ([403], False, 0),
    ([500], False, 0),
    ([302], False, 0),
])
def test_worker_readiness_requires_canonical_shell_without_retrying_auth_denial(responses, passes, waits):
    values = iter(responses)
    elapsed = [0]
    slept = []
    def send(host, path, *, cookie):
        assert path == '/applications/worker' and cookie == 'fixture'
        value = next(values)
        if value == 'ready':
            return 200, None, b'<body data-mcel-shell-canonical-promoted="true"><iframe id="mcel-shell-frame"></iframe>'
        return value, None, b'not ready'
    def sleep(seconds):
        slept.append(seconds)
        elapsed[0] += seconds
    def invoke():
        V.wait_worker_shell('debug.main-computer.localhost', 'fixture', send=send, readiness_seconds=10,
                            clock=lambda: elapsed[0], sleep=sleep)
    if passes:
        invoke()
    else:
        with pytest.raises(ValueError, match=('WORKER_SHELL_ACCESS_DENIED' if responses[0] in (401,403) else
                                             'WORKER_SHELL_UNEXPECTED_STATUS' if responses[0] in (500,302) else
                                             'WORKER_CANONICAL_SHELL_UNAVAILABLE')):
            invoke()
    assert len(slept) == waits
