[CmdletBinding()]
param([string]$Python='', [string]$WireReport='', [ValidateSet('all','aes','hera','rubato')][string]$Technique='all', [int]$Timeout=1800, [string]$AesRevision='', [string]$RtfRevision='', [switch]$PlanOnly)
$ErrorActionPreference='Stop'
if (-not $Python) {$Python=(Get-Command python -ErrorAction Stop).Source}
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'),'--technique',$Technique,'--timeout',"$Timeout")
if ($WireReport) {$argv+=@('--wire-report',(Resolve-Path -LiteralPath $WireReport).Path)}
if ($AesRevision) {$argv+=@('--aes-revision',$AesRevision)}
if ($RtfRevision) {$argv+=@('--rtf-revision',$RtfRevision)}
if ($PlanOnly) {$argv+='--plan-only'}
& $Python @argv
exit $LASTEXITCODE
