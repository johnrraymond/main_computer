[CmdletBinding()]
param(
    [string]$Root = (Join-Path $PSScriptRoot '..\..\..'),
    [string]$Qualification = '',
    [string]$Plan = '',
    [string]$Checkpoint = '',
    [ValidateRange(1,8)][int]$BatchMax = 8,
    [ValidateRange(8,256)][int]$NativeMax = 32,
    [ValidateRange(2,10)][int]$Confirmations = 2,
    [ValidateRange(30,86400)][int]$StageSeconds = 1800,
    [ValidateRange(30,86400)][int]$TrialSeconds = 7200,
    [ValidateRange(1,8)][int]$BuildThreads = 2,
    [ValidateRange(8,128)][int]$ReserveGiB = 12,
    [string]$Memory = '18g',
    [double]$RefreshDivisor = 64
)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path -LiteralPath $Root).Path
$py = (Get-Command python -ErrorAction Stop).Source
$runner = Join-Path $PSScriptRoot 'host.py'
$argv = @('-u',$runner,'--root',$Root,'--batch-max',"$BatchMax",'--native-max',"$NativeMax",'--confirmations',"$Confirmations",'--stage-seconds',"$StageSeconds",'--trial-seconds',"$TrialSeconds",'--threads',"$BuildThreads",'--reserve-gib',"$ReserveGiB",'--memory',$Memory,'--refresh-divisor',"$RefreshDivisor")
if ($Qualification) { $argv += @('--qualification',(Resolve-Path -LiteralPath $Qualification).Path) }
if ($Plan) { $argv += @('--plan',(Resolve-Path -LiteralPath $Plan).Path) }
if ($Checkpoint) { $argv += @('--checkpoint',(Resolve-Path -LiteralPath $Checkpoint).Path) }
& $py @argv
exit $LASTEXITCODE
