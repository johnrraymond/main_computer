[CmdletBinding()]
param([string]$Python='', [string]$SmokeReport='', [double]$MaxErrorPP=3, [int]$FrameTimeout=60, [int]$MaxLivePairs=64, [int]$LiveFinalists=3, [switch]$NoEncrypted)
$ErrorActionPreference='Stop'
if (-not $Python) {$Python=(Get-Command python -ErrorAction Stop).Source}
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'),'--max-error-pp',"$MaxErrorPP",'--frame-timeout',"$FrameTimeout",'--max-live-pairs',"$MaxLivePairs",'--live-finalists',"$LiveFinalists")
if ($SmokeReport) {$argv+=@('--smoke-report',(Resolve-Path -LiteralPath $SmokeReport).Path)}
if ($NoEncrypted) {$argv+='--no-encrypted'}
& $Python @argv
exit $LASTEXITCODE
