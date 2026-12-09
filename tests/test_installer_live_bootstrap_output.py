"""RC04I1: exercise the actual generated wrapper, not a parallel logger."""
from __future__ import annotations

import queue
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / 'scripts/windows/build-main-computer-nsis-installer.experimental-v7.ps1'
PS = shutil.which('powershell.exe')


def source():
    return BUILDER.read_text(encoding='utf-8-sig')


def functions():
    return source().split('# RC04I1: keep the existing', 1)[1].split(
        '$exitCode = Invoke-BootstrapWithLiveOutput', 1)[0].split('\n', 1)[1]


def test_generated_wrapper_retains_existing_transport_and_exit_contract():
    text = source()
    wrapper = functions()
    assert 'nsExec::ExecToLog' in text and 'ShowInstDetails show' in text
    assert '-Wait -PassThru -NoNewWindow' in wrapper
    assert '-RedirectStandardOutput $OutPath -RedirectStandardError $ErrPath' in wrapper
    assert '$worker.BeginInvoke()' in wrapper and '$worker.EndInvoke($async)' in wrapper
    assert '$async.IsCompleted' in wrapper and '$HeartbeatSeconds = 10' in wrapper
    assert 'MC INSTALL RUNNING elapsed=' in wrapper
    assert 'Read-InstallerProgressFile -Tail $tail -State $state -Final' in wrapper
    assert 'Write-Host $stdoutText' not in text and 'Write-Host $stderrText' not in text
    assert 'Write-LogBlock -LogPath $logPath -Title "stdout" -Text $stdoutText' in text
    assert 'Write-LogBlock -LogPath $logPath -Title "stderr" -Text $stderrText' in text
    assert '$result = Get-BootstrapFailureResult -ChildExitCode $exitCode' in text
    assert 'exit $exitCode' in text
    assert 'Write-Host "MC INSTALL $message"' in wrapper
    assert 'Write-Host $Line' not in wrapper


@pytest.mark.skipif(PS is None, reason='Requires native Windows PowerShell')
def test_real_generated_wrapper_streams_before_exit_retains_raw_logs_and_exit_code(tmp_path):
    # Child blocks on a signal created only after the parent sees real live
    # output and a heartbeat. A post-exit log dump cannot pass this test.
    child = tmp_path / 'child.ps1'
    gate = tmp_path / 'release'
    out = tmp_path / 'stdout.txt'
    err = tmp_path / 'stderr.txt'
    child.write_text(r'''
param([string]$Gate)
[Console]::WriteLine('Collecting setuptools>=40.8.0')
[Console]::WriteLine('Found link https://user:DO_NOT_DISPLAY@private.example/a')
[Console]::Error.WriteLine('ERROR: secret=DO_NOT_DISPLAY')
[Console]::Out.Flush()
[Console]::Error.Flush()
$clock = [Diagnostics.Stopwatch]::StartNew()
while (-not (Test-Path -LiteralPath $Gate)) {
    if ($clock.Elapsed.TotalSeconds -gt 25) { exit 99 }
    Start-Sleep -Milliseconds 100
}
[Console]::WriteLine('No broken requirements found.')
[Console]::Out.Flush()
exit 17
''', encoding='utf-8-sig')
    def psquote(s):
        return "'" + str(s).replace("'", "''") + "'"
    driver = tmp_path / 'driver.ps1'
    args = f'-NoProfile -ExecutionPolicy Bypass -File "{child}" "{gate}"'
    driver.write_text("Set-StrictMode -Version Latest\n$ErrorActionPreference='Stop'\n" + functions() + '\n' +
        f'$code = Invoke-BootstrapWithLiveOutput -Executable {psquote(PS)} -Arguments {psquote(args)} '
        f'-StdoutPath {psquote(out)} -StderrPath {psquote(err)} -HeartbeatSeconds 1\nexit $code\n', encoding='utf-8-sig')
    proc = subprocess.Popen([PS, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(driver)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    lines = queue.Queue()
    def reader():
        for line in proc.stdout:
            lines.put(line)
        lines.put(None)
    threading.Thread(target=reader, daemon=True).start()
    seen = []
    try:
        while True:
            line = lines.get(timeout=35)
            if line is None:
                break
            seen.append(line)
            if ('MC INSTALL Collecting setuptools' in ''.join(seen)
                    and 'MC INSTALL RUNNING elapsed=' in ''.join(seen)):
                assert proc.poll() is None
                gate.touch()
        assert proc.wait(timeout=10) == 17, ''.join(seen)
    finally:
        gate.touch(exist_ok=True)
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)
    display = ''.join(seen)
    assert display.count('MC INSTALL Collecting setuptools') == 1
    assert 'MC INSTALL Dependency check: PASS' in display
    assert 'MC INSTALL Bootstrap reported an error' in display
    assert 'DO_NOT_DISPLAY' not in display
    assert 'DO_NOT_DISPLAY' in out.read_bytes().decode('utf-8', errors='replace').replace('\x00', '')
    assert 'DO_NOT_DISPLAY' in err.read_bytes().decode('utf-8', errors='replace').replace('\x00', '')
