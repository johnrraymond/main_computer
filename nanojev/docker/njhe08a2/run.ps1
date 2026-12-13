[CmdletBinding()]
param([string]$Python='', [string]$PriorReport='..\runtime\reports\nanojev-he\NJHE08A1\run-20261212T235448961544Z-b20e6c\report.json', [ValidateSet('both','hera','rubato')][string]$Technique='both', [int]$WorkerSeconds=60, [int]$SetupSeconds=180, [int]$TotalSeconds=600, [switch]$PlanOnly)
$ErrorActionPreference='Stop'
if (-not $Python) {$Python=(Get-Command python -ErrorAction Stop).Source}
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'),'--prior-report',(Resolve-Path -LiteralPath $PriorReport).Path,'--technique',$Technique,'--worker-seconds',"$WorkerSeconds",'--setup-seconds',"$SetupSeconds",'--total-seconds',"$TotalSeconds")
if ($PlanOnly) {$argv+='--plan-only'}
& $Python @argv
exit $LASTEXITCODE
