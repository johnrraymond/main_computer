# Setup-only dispatch; the packaged Python recovery owner performs all mutations.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidateSet('debug','safe','unleashed')][string]$Mode,
    [Parameter(Mandatory=$true)][ValidateSet('backup','restore','revert','portable')][string]$Action,
    [Parameter(Mandatory=$true)][ValidateSet('preview','apply')][string]$Phase,
    [string]$RecoveryPath = '',
    [Parameter(Mandatory=$true)][string]$Ticket
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
try {
    $homeRoot = [Environment]::GetFolderPath('UserProfile')
    $root = Join-Path $homeRoot ".main-computer-tools\installs\main_computer_test-test-$Mode"
    $record = Get-Content -LiteralPath (Join-Path $root 'runtime\main-computer-install.json') -Raw | ConvertFrom-Json
    $launcher = Get-Content -LiteralPath (Join-Path $root 'runtime\start_stop\main-computer-launcher.json') -Raw | ConvertFrom-Json
    $state = Join-Path $homeRoot ".main-computer-tools\instances\main-computer\$Mode"
    $venv = [IO.Path]::GetFullPath([string]$record.venv_root)
    $python = Join-Path $venv 'Scripts\python.exe'
    if ($record.mode -ne $Mode -or $launcher.mode -ne $Mode -or
        $record.install_root -ne $root -or $launcher.install_root -ne $root -or
        $record.state_root -ne $state -or [IO.Path]::GetDirectoryName($venv) -ne $state -or
        [IO.Path]::GetFileName($venv) -notmatch '^venv(?:-upgrade-[a-f0-9]{12})?$' -or
        $record.venv_python -ne $python -or $launcher.venv_python -ne $python) {
        throw 'Selected installation or registered Python environment does not match the managed slot.'
    }
    # Refuse redirected paths before executing the registered interpreter.
    foreach ($path in @($root, (Join-Path $root 'runtime\main-computer-install.json'),
            (Join-Path $root 'runtime\start_stop\main-computer-launcher.json'), $python)) {
        $item = Get-Item -LiteralPath $path -Force
        while ($null -ne $item) {
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw 'A managed installation or interpreter path is redirected.'
            }
            if ($item -is [IO.FileInfo]) { $item = $item.Directory } else { $item = $item.Parent }
        }
    }
    if ($record.container_runtime -notin @('docker','podman')) { throw 'Installed runtime is not supported.' }
    $env:MAIN_COMPUTER_CONTAINER_RUNTIME = $record.container_runtime
    foreach ($name in @('MAIN_COMPUTER_CONTAINER_COMMAND','MAIN_COMPUTER_CONTAINER_COMPOSE_COMMAND',
        'MAIN_COMPUTER_DOCKER_COMMAND','MAIN_COMPUTER_DOCKER','MAIN_COMPUTER_DOCKER_COMPOSE',
        'MAIN_COMPUTER_DOCKER_COMPOSE_COMMAND','PYTHONPATH','PYTHONHOME','VIRTUAL_ENV')) {
        [Environment]::SetEnvironmentVariable($name, $null, 'Process')
    }
    $driver = Join-Path $PSScriptRoot 'installer-recovery.py'
    # Never hold the active tree as the working directory: revert renames it.
    Push-Location -LiteralPath $PSScriptRoot
    try {
        & $python -I -B -u $driver --root $root --mode $Mode --action $Action --phase $Phase --path $RecoveryPath --ticket $Ticket
        $code = $LASTEXITCODE
    } finally { Pop-Location }
    exit $code
} catch {
    Write-Host 'MC SETUP RECOVERY FAIL: managed recovery launcher could not run. Check the selected installation and Python environment.'
    Write-Host $_.Exception.Message
    exit 1
}
