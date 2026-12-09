# One small-world game; default player, -sim autonomous, -replay recorded.
[CmdletBinding()]
param(
    [switch]$Sim,
    [switch]$Replay,
    [string]$Root,
    [string]$Base,
    [int]$Seed = 62027015,
    [ValidateRange(1,30)][int]$Turns = 6,
    [ValidateRange(0,65535)][int]$Port = 0,
    [switch]$NoBrowser,
    [string]$Python = "python"
)
$ErrorActionPreference = 'Stop'
if ($Sim -and $Replay) { throw '-Sim and -Replay are mutually exclusive' }
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
    $arguments = @('-u','-m','tools.nanojev_sc08b_smoke','--seed',"$Seed",'--turns',"$Turns",'--port',"$Port")
    if ($Sim) { $arguments += '--sim' }
    if ($Replay) { $arguments += '--replay' }
    if ($Root) { $arguments += @('--root',$Root) }
    if ($Base) { $arguments += @('--base',$Base) }
    if ($NoBrowser) { $arguments += '--no-browser' }
    & $Python @arguments
    $code = $LASTEXITCODE
} finally { Pop-Location }
exit $code
