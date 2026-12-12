[CmdletBinding()]
param(
 [string]$Root=(Join-Path $PSScriptRoot '..\..\..'),
 [string]$LedgerReport='', [string]$BaselineReport='', [switch]$PlanOnly,
 [string]$PriorReport='', [string]$Qualification='', [string]$Plan='', [string]$Checkpoint='',
 [ValidateRange(3,8)][int]$Cycles=3,
 [ValidateRange(30,86400)][int]$StageSeconds=1800,
 [ValidateRange(30,86400)][int]$TrialSeconds=2700,
 [ValidateRange(1,8)][int]$BuildThreads=2,
 [ValidateRange(12,128)][int]$ReserveGiB=12,
 [switch]$AllCandidates,
 [string]$Memory='18g'
)
$ErrorActionPreference='Stop'
$Root=(Resolve-Path -LiteralPath $Root).Path
$py=(Get-Command python -ErrorAction Stop).Source
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'),'--root',$Root,'--cycles',"$Cycles",'--stage-seconds',"$StageSeconds",'--trial-seconds',"$TrialSeconds",'--threads',"$BuildThreads",'--reserve-gib',"$ReserveGiB",'--memory',$Memory)
if ($LedgerReport) {$argv+=@('--ledger-report',(Resolve-Path -LiteralPath $LedgerReport).Path)}
if ($BaselineReport) {$argv+=@('--baseline-report',(Resolve-Path -LiteralPath $BaselineReport).Path)}
if ($PlanOnly) {$argv+=@('--plan-only')}
if ($AllCandidates) {$argv+=@('--all-candidates')}
if ($PriorReport) {$argv+=@('--prior-report',(Resolve-Path -LiteralPath $PriorReport).Path)}
if ($Qualification) {$argv+=@('--qualification',(Resolve-Path -LiteralPath $Qualification).Path)}
if ($Plan) {$argv+=@('--plan',(Resolve-Path -LiteralPath $Plan).Path)}
if ($Checkpoint) {$argv+=@('--checkpoint',(Resolve-Path -LiteralPath $Checkpoint).Path)}
& $py @argv
exit $LASTEXITCODE
