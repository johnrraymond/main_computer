[CmdletBinding()]
param([string]$Python='', [string]$SmokeReport='')
$ErrorActionPreference='Stop'
if (-not $Python) {$Python=(Get-Command python -ErrorAction Stop).Source}
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'))
if ($SmokeReport) {$argv+=@('--smoke-report',(Resolve-Path -LiteralPath $SmokeReport).Path)}
& $Python @argv
exit $LASTEXITCODE
