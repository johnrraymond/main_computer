[CmdletBinding()]
param([string]$Python='', [string]$PlayReport='', [string]$HeadReport='', [switch]$HeadReference, [string]$ContextFile='', [double]$Gain=33)
$ErrorActionPreference='Stop'
if (-not $Python) {$Python=(Get-Command python -ErrorAction Stop).Source}
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'),'--gain',$Gain.ToString([System.Globalization.CultureInfo]::InvariantCulture))
if ($PlayReport) {$argv+=@('--play-report',(Resolve-Path -LiteralPath $PlayReport).Path)}
if ($HeadReport) {$argv+=@('--head-report',(Resolve-Path -LiteralPath $HeadReport).Path)}
if ($ContextFile) {$argv+=@('--context-file',(Resolve-Path -LiteralPath $ContextFile).Path)}
if ($HeadReference) {$argv+='--head-reference'}
& $Python @argv
exit $LASTEXITCODE
