[CmdletBinding()]
param(
 [string]$Root=(Join-Path $PSScriptRoot '..\..\..'),
 [string]$PriorReport='',
 [string]$Qualification='', [string]$Plan='', [string]$Checkpoint='',
 [ValidateSet('qkv','block')][string]$Scope='block',
 [ValidateRange(2,5)][int]$Repeats=2,
 [ValidateRange(1,3)][int]$BlockRepeats=1,
 [ValidateSet(64,128,256)][int]$Chunk=128,
 [ValidateRange(30,86400)][int]$StageSeconds=1800,
 [ValidateRange(30,86400)][int]$TrialSeconds=21600,
 [ValidateRange(1,8)][int]$BuildThreads=2,
 [ValidateRange(12,128)][int]$ReserveGiB=12,
 [string]$Memory='18g'
)
$ErrorActionPreference='Stop'
$Root=(Resolve-Path -LiteralPath $Root).Path
$py=(Get-Command python -ErrorAction Stop).Source
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'),'--root',$Root,'--scope',$Scope,'--repeats',"$Repeats",'--block-repeats',"$BlockRepeats",'--chunk',"$Chunk",'--stage-seconds',"$StageSeconds",'--trial-seconds',"$TrialSeconds",'--threads',"$BuildThreads",'--reserve-gib',"$ReserveGiB",'--memory',$Memory)
if ($PriorReport) {$argv+=@('--prior-report',(Resolve-Path -LiteralPath $PriorReport).Path)}
if ($Qualification) {$argv+=@('--qualification',(Resolve-Path -LiteralPath $Qualification).Path)}
if ($Plan) {$argv+=@('--plan',(Resolve-Path -LiteralPath $Plan).Path)}
if ($Checkpoint) {$argv+=@('--checkpoint',(Resolve-Path -LiteralPath $Checkpoint).Path)}
& $py @argv
exit $LASTEXITCODE
