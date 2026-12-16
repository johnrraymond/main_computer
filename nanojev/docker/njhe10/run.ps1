param([string]$Python = "python", [switch]$Fixture, [switch]$ClearOnly, [ValidateSet('cuda','cpu')][string]$Device='cuda')
$ErrorActionPreference='Stop'
$argv2=@('-u',(Join-Path $PSScriptRoot 'host.py'),'--device',$Device)
if($Fixture){$argv2+='--fixture'}
if($ClearOnly){$argv2+='--clear-only'}
& $Python @argv2
exit $LASTEXITCODE
