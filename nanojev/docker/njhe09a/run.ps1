[CmdletBinding()]
param([string]$Python='', [string]$SmokeReport='', [int]$Seed=0, [int]$MaxStages=2, [int]$Threads=4, [ValidateSet('w8a8-dynamic','w8a8-fixed','w4a8-fixed','torchao-w4a16')][string[]]$Candidate=@(), [switch]$PlanOnly, [switch]$CompileGraph, [string]$Plan='')
$ErrorActionPreference='Stop'
if (-not $Python) {$Python=(Get-Command python -ErrorAction Stop).Source}
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'),'--max-stages',"$MaxStages",'--threads',"$Threads")
if ($SmokeReport) {$argv+=@('--smoke-report',(Resolve-Path -LiteralPath $SmokeReport).Path)}
if ($Seed) {$argv+=@('--seed',"$Seed")}
foreach ($c in $Candidate) {$argv+=@('--candidate',$c)}
if ($CompileGraph) {$argv+='--compile-graph'}
if ($Plan) {$argv+=@('--plan',(Resolve-Path -LiteralPath $Plan).Path)}
if ($PlanOnly) {$argv+='--plan-only'}
& $Python @argv
exit $LASTEXITCODE
