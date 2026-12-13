[CmdletBinding()]
param([string]$Python='', [string]$GraphReport='', [string]$RangeReceipt='', [string]$ContextFile='', [ValidateSet('cuda','cpu')][string]$Device='cuda',[int]$Threads=4)
$ErrorActionPreference='Stop'
if (-not $Python) {$Python=(Get-Command python -ErrorAction Stop).Source}
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'),'--device',$Device,'--threads',"$Threads")
if ($GraphReport) {$argv+=@('--graph-report',(Resolve-Path -LiteralPath $GraphReport).Path)}
if ($RangeReceipt) {$argv+=@('--range-receipt',(Resolve-Path -LiteralPath $RangeReceipt).Path)}
if ($ContextFile) {$argv+=@('--context-file',(Resolve-Path -LiteralPath $ContextFile).Path)}
& $Python @argv
exit $LASTEXITCODE
