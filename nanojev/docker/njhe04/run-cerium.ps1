[CmdletBinding()]
param(
    [string]$Root = (Join-Path $PSScriptRoot '..\..\..'),
    [string]$Revision = 'main',
    [ValidateRange(30,86400)][int]$StageSeconds = 1800,
    [ValidateRange(1,8)][int]$BuildThreads = 2,
    [string]$Memory = '18g',
    [switch]$NoBuild
)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path -LiteralPath $Root).Path
$src = Join-Path $Root 'nanojev\docker\njhe04\cerium_host.py'
$stamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffffffZ')
$run = Join-Path $Root "runtime\reports\nanojev-he\NJHE04\cerium-$stamp"
New-Item -ItemType Directory -Force -Path $run | Out-Null
$code = 1
$stage = 'host_docker_runner'
try {
    $py = Join-Path $Root '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $py)) { $py = (Get-Command python -ErrorAction Stop).Source }
    $runnerArgs = @('-u',$src,$run,'--revision',$Revision,'--seconds',"$StageSeconds",'--threads',"$BuildThreads",'--memory',$Memory)
    if ($NoBuild) { $runnerArgs += '--no-build' }
    & $py @runnerArgs
    $code = $LASTEXITCODE
} catch { Write-Error -ErrorAction Continue $_.Exception.Message }
finally {
    @{schema='nanojev.he04.cerium.launch.v1'; stage=$stage; exit_code=$code; requested_revision=$Revision; orchestration='host_docker_cli'} | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $run 'launch.json')
    Write-Host "NJHE04 CERIUM REPORT $run (exit $code)"
}
exit $code
