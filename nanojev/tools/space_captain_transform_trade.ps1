# Additive V3 conditional trade policy; original launcher and recordings remain intact.
[CmdletBinding()]
param(
    [ValidateSet('Current','Restructured')][string]$Version = 'Current',
    [switch]$Sim,
    [switch]$Replay,
    [switch]$MathOnly,
    [ValidateSet(0,2.5,5,10)][double]$NeuralInfluence = 5,
    [string]$Root,
    [string]$Base,
    [int]$Seed = 62027015,
    [ValidateRange(1,30)][int]$Turns = 6,
    [ValidateRange(1,12)][int]$Width = 4,
    [ValidateRange(0,65535)][int]$Port = 0,
    [switch]$NoBrowser,
    [string]$Python = 'python'
)
$ErrorActionPreference = 'Stop'
if ($Sim -and $Replay) { throw '-Sim and -Replay are mutually exclusive' }
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $args2 = @('-u','-m','tools.nanojev_sc08b_transform_trade','--version',$Version.ToLowerInvariant(),'--seed',"$Seed",'--turns',"$Turns",'--width',"$Width",'--port',"$Port",'--neural-influence',$NeuralInfluence.ToString([Globalization.CultureInfo]::InvariantCulture))
    if ($Sim) { $args2 += '--sim' }
    if ($Replay) { $args2 += '--replay' }
    if ($MathOnly) { $args2 += '--math-only' }
    if ($Root) { $args2 += @('--root',$Root) }
    if ($Base) { $args2 += @('--base',$Base) }
    if ($NoBrowser) { $args2 += '--no-browser' }
    & $Python @args2
    $code = $LASTEXITCODE
} finally { Pop-Location }
exit $code
