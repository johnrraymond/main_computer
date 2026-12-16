[CmdletBinding()]
param([string]$Python='', [string]$ScopeReport='', [string]$Plan='')
$ErrorActionPreference='Stop'
if (-not $Python) {$Python=(Get-Command python -ErrorAction Stop).Source}
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'))
if ($ScopeReport) {$argv+=@('--scope-report',(Resolve-Path -LiteralPath $ScopeReport).Path)}
if ($Plan) {$argv+=@('--plan',(Resolve-Path -LiteralPath $Plan).Path)}
& $Python @argv
exit $LASTEXITCODE
