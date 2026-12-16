[CmdletBinding()]
param([string]$Python='', [string]$PriorReport='', [string[]]$SmokeReport=@(), [int[]]$CollectSeeds=@(), [int]$Turns=3, [int]$Pairs=4, [switch]$NoEncrypted, [int]$MaxLivePairs=128, [int]$FrameTimeout=60)
$ErrorActionPreference='Stop'
if (-not $Python) {$Python=(Get-Command python -ErrorAction Stop).Source}
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'),'--turns',"$Turns",'--pairs',"$Pairs",'--max-live-pairs',"$MaxLivePairs",'--frame-timeout',"$FrameTimeout")
if ($PriorReport) {$argv+=@('--prior-report',(Resolve-Path -LiteralPath $PriorReport).Path)}
foreach ($p in $SmokeReport) {$argv+=@('--smoke-report',(Resolve-Path -LiteralPath $p).Path)}
if ($CollectSeeds.Count) {$argv+='--collect-seeds';foreach($seed in $CollectSeeds){$argv+="$seed"}}
if ($NoEncrypted) {$argv+='--no-encrypted'}
& $Python @argv
exit $LASTEXITCODE
