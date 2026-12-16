[CmdletBinding()]
param([string]$Python='',[string]$Plan='',[string]$HeadReport='',[string]$ScheduleReport='',[string]$JointReport='')
$ErrorActionPreference='Stop'
if (-not $Python) {$Python=(Get-Command python -ErrorAction Stop).Source}
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'))
if ($Plan) {$argv+=@('--plan',(Resolve-Path -LiteralPath $Plan).Path)}
if ($HeadReport) {$argv+=@('--head-report',(Resolve-Path -LiteralPath $HeadReport).Path)}
if ($ScheduleReport) {$argv+=@('--schedule-report',(Resolve-Path -LiteralPath $ScheduleReport).Path)}
if ($JointReport) {$argv+=@('--joint-report',(Resolve-Path -LiteralPath $JointReport).Path)}
& $Python @argv
exit $LASTEXITCODE
