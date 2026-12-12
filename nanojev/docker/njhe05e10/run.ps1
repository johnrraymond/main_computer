[CmdletBinding()]
param(
 [string]$Root=(Join-Path $PSScriptRoot '..\..\..'),
 [string]$PriorReport='', [string]$PriorE6='', [string]$PriorE8='',
 [ValidateSet(1536,3072,1024,4096)][int[]]$Profiles=@(1536,3072),
 [switch]$BatchOnly, [string]$Qualification='', [string]$Plan='', [string]$Checkpoint='',
 [ValidateRange(30,86400)][int]$StageSeconds=1800,
 [ValidateRange(30,86400)][int]$TrialSeconds=3600,
 [ValidateRange(1,8)][int]$BuildThreads=2,
 [ValidateRange(12,128)][int]$ReserveGiB=12,
 [string]$Memory='18g'
)
$ErrorActionPreference='Stop'
$Root=(Resolve-Path -LiteralPath $Root).Path
$py=(Get-Command python -ErrorAction Stop).Source
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'),'--root',$Root,'--stage-seconds',"$StageSeconds",'--trial-seconds',"$TrialSeconds",'--threads',"$BuildThreads",'--reserve-gib',"$ReserveGiB",'--memory',$Memory)
$argv+='--profiles'
foreach ($p in $Profiles) {$argv+="$p"}
if ($BatchOnly) {$argv+='--batch-only'}
if ($PriorE8) {$argv+=@('--prior-e8',(Resolve-Path -LiteralPath $PriorE8).Path)}
if ($PriorE6) {$argv+=@('--prior-e6',(Resolve-Path -LiteralPath $PriorE6).Path)}
if ($PriorReport) {$argv+=@('--prior-report',(Resolve-Path -LiteralPath $PriorReport).Path)}
if ($Qualification) {$argv+=@('--qualification',(Resolve-Path -LiteralPath $Qualification).Path)}
if ($Plan) {$argv+=@('--plan',(Resolve-Path -LiteralPath $Plan).Path)}
if ($Checkpoint) {$argv+=@('--checkpoint',(Resolve-Path -LiteralPath $Checkpoint).Path)}
& $py @argv
exit $LASTEXITCODE
