[CmdletBinding()]
param([string]$Python='', [string]$SmokeReport='', [string]$ResumeControl='', [int]$Seed=0, [string]$Plan='', [int]$MaxStages=2, [int]$Threads=4, [ValidateSet(3,7,15,31)][int]$DegreeCap=15, [double]$MaxErrorPP=3, [ValidateSet('M1','M2','M3','M4','M5','M4w','M6','M6q','M7','M8')][string[]]$Candidate=@())
$ErrorActionPreference='Stop'
if (-not $Python) {$Python=(Get-Command python -ErrorAction Stop).Source}
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'),'--max-stages',"$MaxStages",'--threads',"$Threads",'--degree-cap',"$DegreeCap",'--max-error-pp',"$MaxErrorPP")
if ($ResumeControl) {$argv+=@('--resume-control',(Resolve-Path -LiteralPath $ResumeControl).Path)}
if ($SmokeReport) {$argv+=@('--smoke-report',(Resolve-Path -LiteralPath $SmokeReport).Path)}
if ($Seed) {$argv+=@('--seed',"$Seed")}
if ($Plan) {$argv+=@('--plan',(Resolve-Path -LiteralPath $Plan).Path)}
foreach ($c in $Candidate) {$argv+=@('--candidate',$c)}
& $Python @argv
exit $LASTEXITCODE
