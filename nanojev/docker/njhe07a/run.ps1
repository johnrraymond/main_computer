[CmdletBinding()]
param([string]$Python='',[switch]$KernelTrace,[string]$Qualification='',[string]$ScheduleReport='')
$ErrorActionPreference='Stop'
if (-not $Python) {$Python=(Get-Command python -ErrorAction Stop).Source}
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'))
if ($KernelTrace) {$argv+='--kernel-trace'}
if ($ScheduleReport) {$argv+=@('--schedule-report',(Resolve-Path -LiteralPath $ScheduleReport).Path)}
if ($Qualification) {$argv+=@('--qualification',(Resolve-Path -LiteralPath $Qualification).Path)}
& $Python @argv
exit $LASTEXITCODE
