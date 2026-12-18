# Compatibility entry point. Python is the authoritative exporter.
# The legacy implementation is available explicitly as export-main-computer-test-deprecated.ps1.
$ErrorActionPreference = "Stop"
$exporter = Join-Path $PSScriptRoot "export-main-computer-test.py"
if (-not (Test-Path -LiteralPath $exporter -PathType Leaf)) { throw "Python exporter missing: $exporter" }

# Preserve the original named switches, including case-insensitive PowerShell aliases.
# Python's own --options are also accepted. -PythonCommand is consumed here only.
$forward = @()
$explicitPython = ""
$aliases = @{
    '-SourceRoot'='--source-root'; '-ArchiveRoot'='--archive-root'; '-ProjectName'='--project-name';
    '-InstallerReHome'='--installer-rehome'; '-ForInstallerReHome'='--installer-rehome';
    '-InstallerReHomeRoot'='--installer-rehome-root'; '-Follow'='--follow'; '-f'='--follow';
    '-GameOnly'='--game-only'; '-FollowCalmSeconds'='--follow-calm-seconds'
}
for ($i = 0; $i -lt $args.Count; $i++) {
    $arg = [string]$args[$i]
    if ($arg -ieq '-PythonCommand') {
        $i++
        if ($i -ge $args.Count) { throw '-PythonCommand requires an interpreter path.' }
        $explicitPython = [string]$args[$i]
        continue
    }
    if ($aliases.ContainsKey($arg)) { $forward += $aliases[$arg] }
    else { $forward += $arg }
}
if ($forward.Count -gt 0 -and -not $forward[0].StartsWith('-')) {
    $forward = @('--source-root') + $forward
}

# Stage-0 installers supply their already provisioned interpreter explicitly.
# Developer runs use an active venv, repository venv, managed CPython, or PATH.
$candidates = @()
if ($explicitPython) { $candidates += $explicitPython }
else {
    if ($env:VIRTUAL_ENV) { $candidates += (Join-Path $env:VIRTUAL_ENV 'Scripts/python.exe'); $candidates += (Join-Path $env:VIRTUAL_ENV 'bin/python') }
    $candidates += (Join-Path $PSScriptRoot '.venv/Scripts/python.exe')
    $candidates += (Join-Path $PSScriptRoot '.venv/bin/python')
    $profileRoot = [Environment]::GetFolderPath('UserProfile')
    if ($profileRoot) {
        $pointer = Join-Path $profileRoot '.main-computer-tools/cpython/current-python.txt'
        if (Test-Path -LiteralPath $pointer -PathType Leaf) { $candidates += ([string](Get-Content -LiteralPath $pointer -Raw)).Trim() }
    }
    foreach ($name in @('python.exe','python3','python')) {
        $command = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($command) { $candidates += $command.Source }
    }
}
$python = $null
foreach ($candidate in ($candidates | Select-Object -Unique)) {
    if (-not $candidate -or $candidate -match '[\\/]WindowsApps[\\/]' -or -not (Test-Path -LiteralPath $candidate -PathType Leaf)) { continue }
    try {
        & $candidate -I -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>$null
        if ($LASTEXITCODE -eq 0) { $python = $candidate; break }
    } catch { continue }
}
if (-not $python) { throw 'A working Python 3.10+ interpreter is required by the exporter. Pass -PythonCommand with its exact path.' }
if ($forward -contains '--installer-rehome') {
    # Installer consumers expect exactly one pipeline object: the composed root.
    # All ordinary progress goes to the host, not the success-output stream.
    $last = $null
    & $python -u $exporter @forward | ForEach-Object {
        if ($null -ne $last) { Write-Host $last }
        $last = [string]$_
    }
    if ($LASTEXITCODE -ne 0) { throw "Python exporter failed (exit $LASTEXITCODE)." }
    if ([string]::IsNullOrWhiteSpace($last) -or -not [System.IO.Path]::IsPathRooted($last) -or
        -not (Test-Path -LiteralPath $last -PathType Container)) {
        throw 'Python exporter did not return a composed repository root.'
    }
    Write-Output $last
}
else {
    & $python -u $exporter @forward
    if ($LASTEXITCODE -ne 0) { throw "Python exporter failed (exit $LASTEXITCODE)." }
}
