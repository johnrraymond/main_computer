[CmdletBinding()]
param([string]$Python='', [switch]$NativeOnly, [string[]]$Contexts=@(), [string]$Qualification='', [ValidateSet('cuda','cpu')][string]$Device='cuda')
$ErrorActionPreference='Stop'
if (-not $Python) {$Python=(Get-Command python -ErrorAction Stop).Source}
$argv=@('-u',(Join-Path $PSScriptRoot 'host.py'),'--device',$Device)
if ($NativeOnly) {$argv+=@('--native-only')}
foreach ($c in $Contexts) {$argv+=@('--context',(Resolve-Path -LiteralPath $c).Path)}
if ($Qualification) {$argv+=@('--qualification',(Resolve-Path -LiteralPath $Qualification).Path)}
& $Python @argv
exit $LASTEXITCODE
