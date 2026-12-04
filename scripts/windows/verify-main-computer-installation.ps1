[CmdletBinding()]
param(
    [string]$ExpectedManifestSha256 = "",
    [string]$ReportPath = ""
)
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..\..")).Path
$reportDir = Join-Path $root "runtime\reports\post-install-verification"
if (-not $ReportPath) { $ReportPath = Join-Path $reportDir (([guid]::NewGuid().ToString('N')) + '.json') }
$ReportPath = [IO.Path]::GetFullPath($ReportPath)
$prefix = [IO.Path]::GetFullPath($reportDir).TrimEnd('\') + '\'
if (-not $ReportPath.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase) -or (Test-Path -LiteralPath $ReportPath)) {
    throw 'ReportPath must be a new file under runtime/reports/post-install-verification.'
}
Write-Host "MC POST INSTALL root=$root"
Write-Host "MC POST INSTALL report=$ReportPath"
try {
    $context = Get-Content -LiteralPath (Join-Path $root "runtime\start_stop\main-computer-launcher.json") -Raw | ConvertFrom-Json
    if ($context.tree_kind -ne 'installed' -or $context.schema_version -ne 1 -or
        [IO.Path]::GetFullPath([string]$context.install_root) -ine $root) { throw 'INVALID_INSTALLED_LAUNCHER' }
    $python = [string]$context.venv_python
    if (-not [IO.Path]::IsPathRooted($python) -or -not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'INSTALLED_PYTHON_NOT_FOUND' }
    $script = Join-Path $PSScriptRoot 'post-install-verify.py'
    $argsForPython = @('-I', $script, '--root', $root, '--report-path', $ReportPath)
    if ($ExpectedManifestSha256) { $argsForPython += @('--expected-manifest-sha256', $ExpectedManifestSha256) }
    & $python @argsForPython
    $code = $LASTEXITCODE
    if (-not (Test-Path -LiteralPath $ReportPath -PathType Leaf)) { throw 'VERIFIER_REPORT_MISSING' }
    exit $code
}
catch {
    if (-not (Test-Path -LiteralPath $ReportPath)) {
        New-Item -ItemType Directory -Force -Path $reportDir | Out-Null
        [ordered]@{schema='mc.post-install-verification.v1'; status='FAIL'; scope='installed-baseline';
            checks=@{'verifier-launch'=@{status='FAIL'; reason='INSTALLED_LAUNCHER_OR_PYTHON_OR_REPORT_UNAVAILABLE'}};
            financial_replay=$false; release_approval=$false} | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $ReportPath -Encoding UTF8
    }
    Write-Host "MC POST INSTALL FAIL verifier-launch; check the installed launcher and Python environment. Report: $ReportPath"
    exit 1
}
