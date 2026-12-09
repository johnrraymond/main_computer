[CmdletBinding()]
param(
 [string]$Root=(Join-Path $PSScriptRoot '..\..\..'),
 [string]$Qualification='', [string]$Plan='', [string]$Checkpoint='',
 [string[]]$Cases=@(), [ValidateRange(0,1)][int]$Offset=0,
 [ValidateRange(30,86400)][int]$StageSeconds=1800,
 [ValidateRange(30,86400)][int]$TrialSeconds=7200,
 [ValidateRange(1,8)][int]$BuildThreads=2,
 [ValidateRange(8,128)][int]$ReserveGiB=12,
 [ValidateSet(64,128,256)][int]$Chunk=128,
 [string]$Memory='18g'
)
$ErrorActionPreference='Stop'
$Root=(Resolve-Path -LiteralPath $Root).Path
$py=(Get-Command python -ErrorAction Stop).Source
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'),'--root',$Root,'--offset',"$Offset",'--stage-seconds',"$StageSeconds",'--trial-seconds',"$TrialSeconds",'--threads',"$BuildThreads",'--reserve-gib',"$ReserveGiB",'--memory',$Memory,'--chunk',"$Chunk")
if ($Qualification) {$argv+=@('--qualification',(Resolve-Path -LiteralPath $Qualification).Path)}
if ($Plan) {$argv+=@('--plan',(Resolve-Path -LiteralPath $Plan).Path)}
if ($Checkpoint) {$argv+=@('--checkpoint',(Resolve-Path -LiteralPath $Checkpoint).Path)}
foreach ($case in $Cases) {$argv+=@('--case',$case)}
& $py @argv
exit $LASTEXITCODE
