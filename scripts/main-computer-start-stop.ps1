[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)]
  [ValidateSet("start", "stop", "status", "dev-hub-start", "diagnose-app", "restart-cli")]
  [string]$Action,

  [string]$Root = (Get-Location).Path,

  [string]$StartedBy = "",

  [switch]$NoDocker,

  [switch]$RestartTerminalServer,

  [switch]$NoDevHub,

  [switch]$NoSLHHub,

  [switch]$NanoJevManaged,

  [int]$NanoJevIdleSeconds = 300
)

$ErrorActionPreference = "Stop"

function Get-UtcNowText {
  return [DateTime]::UtcNow.ToString("o")
}

function Resolve-MainComputerRoot([string]$Value) {
  return (Resolve-Path -LiteralPath $Value).Path
}

function Ensure-Directory([string]$Path) {
  New-Item -ItemType Directory -Force -Path $Path | Out-Null
}

function Write-JsonFile([string]$Path, [object]$Payload) {
  $parent = Split-Path -Parent $Path
  if ($parent) {
    Ensure-Directory $parent
  }
  $Payload | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath $Path -Encoding UTF8
}

function Read-JsonFile([string]$Path) {
  if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
    return $null
  }
  try {
    return Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json
  } catch {
    Write-Warning "Could not read JSON file ${Path}: $($_.Exception.Message)"
    return $null
  }
}

function Join-CommandLine([string[]]$Arguments) {
  $quoted = foreach ($arg in $Arguments) {
    $text = [string]$arg
    if ($text -match '[\s"]') {
      '"' + ($text -replace '"', '\"') + '"'
    } else {
      $text
    }
  }
  return ($quoted -join " ")
}

function Get-EnvFirstValue([string[]]$Names, [string]$Default) {
  foreach ($name in $Names) {
    $value = [Environment]::GetEnvironmentVariable($name)
    if (-not [string]::IsNullOrWhiteSpace($value)) {
      return $value
    }
  }
  return $Default
}

function Get-SafeDockerName([string]$Value, [string]$Fallback = "main-computer") {
  $candidate = ([regex]::Replace([string]$Value, "[^a-zA-Z0-9_.-]+", "-")).Trim("-_.").ToLowerInvariant()
  if ([string]::IsNullOrWhiteSpace($candidate)) {
    $candidate = $Fallback
  }
  if ($candidate.Length -gt 63) {
    $candidate = $candidate.Substring(0, 63).Trim("-_.")
  }
  if ([string]::IsNullOrWhiteSpace($candidate)) {
    return $Fallback
  }
  return $candidate
}

function Get-StartStopRuntime([string]$RootPath) {
  return Join-Path $RootPath "runtime\start_stop"
}

function Get-StartSessionPath([string]$RootPath) {
  return Join-Path (Get-StartStopRuntime $RootPath) "start-session.json"
}

function Get-DevHubPidPath([string]$RootPath) {
  return Join-Path $RootPath ".main_computer_dev_hub.pid"
}

function Get-LauncherConfigPath([string]$RootPath) {
  return Join-Path (Get-StartStopRuntime $RootPath) "main-computer-launcher.json"
}

function Get-ObjectPropertyValue([object]$Object, [string]$Name, [object]$Default = $null) {
  if ($null -eq $Object) {
    return $Default
  }

  if ($Object -is [System.Collections.IDictionary]) {
    if ($Object.Contains($Name)) {
      return $Object[$Name]
    }
    return $Default
  }

  $property = $Object.PSObject.Properties[$Name]
  if ($null -eq $property) {
    return $Default
  }
  return $property.Value
}

function ConvertTo-StringValue([object]$Value, [string]$Default = "") {
  if ($null -eq $Value) {
    return $Default
  }
  $text = [string]$Value
  if ([string]::IsNullOrWhiteSpace($text)) {
    return $Default
  }
  return $text
}

function Resolve-MainComputerPythonCommand([string]$RootPath, [string]$Candidate = "") {
  $text = ConvertTo-StringValue $Candidate ""
  $generic = [string]::IsNullOrWhiteSpace($text) -or @("python", "python.exe", "python3", "python3.exe", "py", "py.exe") -contains $text.Trim().ToLowerInvariant()

  if (-not $generic) {
    return $text
  }

  foreach ($candidatePath in @(
      (Join-Path $RootPath ".venv\Scripts\python.exe"),
      (Join-Path (Split-Path -Parent $RootPath) ".venv\Scripts\python.exe")
    )) {
    if (Test-Path -LiteralPath $candidatePath -PathType Leaf) {
      return (Resolve-Path -LiteralPath $candidatePath).Path
    }
  }

  try {
    $command = Get-Command $text -CommandType Application -ErrorAction Stop
    if ($null -ne $command -and -not [string]::IsNullOrWhiteSpace($command.Source)) {
      return $command.Source
    }
  } catch {}

  return $(if ([string]::IsNullOrWhiteSpace($text)) { "python" } else { $text })
}


function Get-ModeDefaultEnvironment([string]$RootPath, [string]$Mode) {
  $normalized = $Mode.Trim().ToLowerInvariant()
  if ([string]::IsNullOrWhiteSpace($normalized)) {
    $normalized = "unleashed"
  }

  switch ($normalized) {
    "safe" {
      $label = "Safe Mode"
      $guidance = "guided"
      $safe = "1"
      $port = "38865"
      $heartbeat = "38866"
      $mainLogPort = "38867"
    }
    "debug" {
      $label = "Debug"
      $guidance = "debug"
      $safe = "0"
      $port = "28865"
      $heartbeat = "28866"
      $mainLogPort = "28867"
    }
    default {
      $normalized = "unleashed"
      $label = "Unleashed Mode"
      $guidance = "developer"
      $safe = "0"
      $port = "8765"
      $heartbeat = "8766"
      $mainLogPort = "8767"
    }
  }

  return [ordered]@{
    MAIN_COMPUTER_INSTALL_ROOT = $RootPath
    MAIN_COMPUTER_WORKSPACE = $RootPath
    MAIN_COMPUTER_INSTALL_MODE = $normalized
    MAIN_COMPUTER_MODE_LABEL = $label
    MAIN_COMPUTER_GUIDANCE_LEVEL = $guidance
    MAIN_COMPUTER_SAFE_MODE = $safe
    MAIN_COMPUTER_CONTROL_PORT = $port
    MAIN_COMPUTER_HEARTBEAT_PORT = $heartbeat
    MAIN_COMPUTER_MAIN_LOG_HOST = "127.0.0.1"
    MAIN_COMPUTER_MAIN_LOG_PORT = $mainLogPort
    MAIN_COMPUTER_MAIN_LOG_URL = "http://127.0.0.1:$mainLogPort"
    MAIN_COMPUTER_PATH_MODE = "local"
    MAIN_COMPUTER_HOST_OS = "windows"
    MAIN_COMPUTER_GITEA_SCOPE = "shared-machine"
    MAIN_COMPUTER_GITEA_ROOT_URL = "http://127.0.0.1:3000/"
    MAIN_COMPUTER_GITEA_HTTP_PORT = "3000"
    MAIN_COMPUTER_GITEA_COMPOSE_PROJECT = "main-computer-gitea"
    MAIN_COMPUTER_APPLICATIONS_COMPOSE_PROJECT = "main-computer-applications"
    MAIN_COMPUTER_ONLYOFFICE_ENABLED = "1"
    MAIN_COMPUTER_ONLYOFFICE_MODE = "docker"
    MAIN_COMPUTER_ONLYOFFICE_PORT = "18085"
    MAIN_COMPUTER_ONLYOFFICE_PROJECT = "main-computer-onlyoffice"
    MAIN_COMPUTER_ONLYOFFICE_CONTAINER_NAME = "main-computer-onlyoffice-documentserver"
    MAIN_COMPUTER_ONLYOFFICE_PUBLIC_URL = "http://127.0.0.1:18085"
    MAIN_COMPUTER_ONLYOFFICE_INTERNAL_URL = "http://127.0.0.1:18085"
    MAIN_COMPUTER_ONLYOFFICE_BROWSER_PUBLIC_URL = "http://127.0.0.1:18085"
    MAIN_COMPUTER_ONLYOFFICE_CALLBACK_BASE_URL = "http://host.docker.internal:$port"
    MAIN_COMPUTER_ONLYOFFICE_JWT_ENABLED = "false"
    MAIN_COMPUTER_ONLYOFFICE_JWT_SECRET = ""
    MAIN_COMPUTER_ONLYOFFICE_ALLOW_PRIVATE_IP_ADDRESS = "true"
    MAIN_COMPUTER_ONLYOFFICE_ALLOW_META_IP_ADDRESS = "true"
    MAIN_COMPUTER_DEV_COMPOSE_PROJECT = "main-computer-unleashed"
    MAIN_COMPUTER_EXECUTOR_COMPOSE_PROJECT = "main-computer-unleashed"
    MAIN_COMPUTER_DOCKER_VIEWPORT_PORT = "18765"
    MAIN_COMPUTER_HUB_PORT = "8871"
    MAIN_COMPUTER_HUB_WORKER_PORT = "8771"
    MAIN_COMPUTER_HUB_URL = "http://127.0.0.1:8871"
    MAIN_COMPUTER_HUB_NETWORK = "dev"
    MAIN_COMPUTER_HUB_ALLOW_INSECURE_DEV_NETWORK = "1"
    OLLAMA_BASE_URL = "http://127.0.0.1:11434"
    MAIN_COMPUTER_ENERGY_CHAIN_RPC_URL = "http://127.0.0.1:18545"
    MAIN_COMPUTER_ENERGY_CHAIN_ID = "42424242"
    MAIN_COMPUTER_NANOJEV_ENABLED = "1"
    MAIN_COMPUTER_NANOJEV_PORT = "9765"
    MAIN_COMPUTER_NANOJEV_URL = "http://127.0.0.1:9765"
    MAIN_COMPUTER_NANOJEV_MANAGED = "0"
    MAIN_COMPUTER_NANOJEV_MANAGER_PORT = "9765"
    MAIN_COMPUTER_NANOJEV_BACKEND_PORT = "9766"
    MAIN_COMPUTER_NANOJEV_BIND_PORT = "9765"
    MAIN_COMPUTER_NANOJEV_IDLE_SECONDS = "300"
    MAIN_COMPUTER_NANOJEV_COMPOSE_PROJECT = "main-computer-nanojev"
    MAIN_COMPUTER_NANOJEV_START_TIMEOUT_SECONDS = "180"
  }
}

function Merge-Environment([System.Collections.Specialized.OrderedDictionary]$Base, [object]$Overlay) {
  if ($null -eq $Overlay) {
    return $Base
  }

  if ($Overlay -is [System.Collections.IDictionary]) {
    foreach ($key in $Overlay.Keys) {
      $name = [string]$key
      $value = ConvertTo-StringValue $Overlay[$key] ""
      if (-not [string]::IsNullOrWhiteSpace($name) -and -not [string]::IsNullOrWhiteSpace($value)) {
        $Base[$name] = $value
      }
    }
    return $Base
  }

  foreach ($property in $Overlay.PSObject.Properties) {
    $name = [string]$property.Name
    $value = ConvertTo-StringValue $property.Value ""
    if (-not [string]::IsNullOrWhiteSpace($name) -and -not [string]::IsNullOrWhiteSpace($value)) {
      $Base[$name] = $value
    }
  }
  return $Base
}

function Read-MainComputerRuntimeEnvFile([string]$Path) {
  $values = [ordered]@{}
  if ([string]::IsNullOrWhiteSpace($Path) -or -not (Test-Path -LiteralPath $Path -PathType Leaf)) {
    return $values
  }

  $lineNumber = 0
  foreach ($line in Get-Content -LiteralPath $Path) {
    $lineNumber += 1
    $trimmed = ([string]$line).Trim()
    if ([string]::IsNullOrWhiteSpace($trimmed) -or $trimmed.StartsWith("#")) {
      continue
    }
    if ($trimmed.StartsWith("export ")) {
      $trimmed = $trimmed.Substring(7).Trim()
    }
    $equals = $trimmed.IndexOf("=")
    if ($equals -le 0) {
      throw "Invalid Hub runtime env line ${Path}:${lineNumber}; expected KEY=VALUE."
    }
    $name = $trimmed.Substring(0, $equals).Trim()
    if ($name -notmatch "^[A-Za-z_][A-Za-z0-9_]*$") {
      throw "Invalid Hub runtime env key ${name} at ${Path}:${lineNumber}."
    }
    $value = $trimmed.Substring($equals + 1).Trim()
    if ($value.Length -ge 2) {
      $first = $value.Substring(0, 1)
      $last = $value.Substring($value.Length - 1, 1)
      if (($first -eq '"' -and $last -eq '"') -or ($first -eq "'" -and $last -eq "'")) {
        $value = $value.Substring(1, $value.Length - 2)
      }
    }
    $values[$name] = $value
  }
  return $values
}

function Ensure-MainComputerRuntimeEnvFile([string]$Path) {
  if ([string]::IsNullOrWhiteSpace($Path)) {
    return [ordered]@{ path = $Path; created = $false; exists = $false; skipped = $true }
  }
  if (Test-Path -LiteralPath $Path -PathType Leaf) {
    return [ordered]@{ path = $Path; created = $false; exists = $true; skipped = $false }
  }

  $parent = Split-Path -Parent $Path
  if (-not [string]::IsNullOrWhiteSpace($parent)) {
    Ensure-Directory $parent
  }

  $defaultText = @(
    "# Main Computer dev Hub runtime overrides.",
    "# Add KEY=VALUE lines here to override the generated dev Hub environment.",
    "# This file is intentionally host-local and may be empty.",
    ""
  ) -join [Environment]::NewLine

  Set-Content -LiteralPath $Path -Value $defaultText -Encoding UTF8
  return [ordered]@{ path = $Path; created = $true; exists = $true; skipped = $false }
}

function Merge-MainComputerRuntimeEnvFile([object]$LaunchContext, [string]$Path) {
  $environment = Get-ObjectPropertyValue $LaunchContext "environment" $null
  if ($null -eq $environment) {
    return [ordered]@{ path = $Path; loaded = $false; count = 0 }
  }

  $values = Read-MainComputerRuntimeEnvFile $Path
  if ($values.Count -gt 0) {
    Merge-Environment $environment $values | Out-Null
  }
  return [ordered]@{
    path = $Path
    loaded = ($values.Count -gt 0)
    count = $values.Count
  }
}


function New-LaunchContextFromManifest([string]$RootPath, [object]$Manifest, [string]$ManifestPath) {
  $mode = ConvertTo-StringValue (Get-ObjectPropertyValue $Manifest "mode" "unleashed") "unleashed"
  $environment = Get-ModeDefaultEnvironment $RootPath $mode

  $profile = $null
  $modes = Get-ObjectPropertyValue $Manifest "modes" $null
  if ($null -ne $modes) {
    $modeProperty = $modes.PSObject.Properties[$mode]
    if ($null -ne $modeProperty) {
      $profile = $modeProperty.Value
    }
  }

  if ($null -ne $profile) {
    $environment["MAIN_COMPUTER_INSTALL_MODE"] = ConvertTo-StringValue (Get-ObjectPropertyValue $profile "key" $mode) $mode
    $environment["MAIN_COMPUTER_MODE_LABEL"] = ConvertTo-StringValue (Get-ObjectPropertyValue $profile "label" $environment["MAIN_COMPUTER_MODE_LABEL"]) $environment["MAIN_COMPUTER_MODE_LABEL"]
    $environment["MAIN_COMPUTER_GUIDANCE_LEVEL"] = ConvertTo-StringValue (Get-ObjectPropertyValue $profile "guidance_level" $environment["MAIN_COMPUTER_GUIDANCE_LEVEL"]) $environment["MAIN_COMPUTER_GUIDANCE_LEVEL"]
    $environment["MAIN_COMPUTER_SAFE_MODE"] = $(if ($mode -eq "safe") { "1" } else { "0" })
    $environment["MAIN_COMPUTER_CONTROL_PORT"] = ConvertTo-StringValue (Get-ObjectPropertyValue $profile "port" $environment["MAIN_COMPUTER_CONTROL_PORT"]) $environment["MAIN_COMPUTER_CONTROL_PORT"]
    $environment["MAIN_COMPUTER_HEARTBEAT_PORT"] = ConvertTo-StringValue (Get-ObjectPropertyValue $profile "heartbeat_port" $environment["MAIN_COMPUTER_HEARTBEAT_PORT"]) $environment["MAIN_COMPUTER_HEARTBEAT_PORT"]
    $environment["MAIN_COMPUTER_STATE_ROOT"] = ConvertTo-StringValue (Get-ObjectPropertyValue $profile "state_root" "") ""
    $environment["MAIN_COMPUTER_CONTROL_ROOT"] = ConvertTo-StringValue (Get-ObjectPropertyValue $profile "control_root" "") ""
    $environment["MAIN_COMPUTER_EXECUTOR_ENABLED"] = "1"
    $environment["MAIN_COMPUTER_EXECUTOR_BACKEND"] = "wsl"
    $environment["MAIN_COMPUTER_EXECUTOR_WSL_DISTRIBUTION"] = ConvertTo-StringValue (Get-ObjectPropertyValue $profile "distribution" "") ""
    $environment["MAIN_COMPUTER_EXECUTOR_ROOT"] = ConvertTo-StringValue (Get-ObjectPropertyValue $profile "executor_root" "") ""
  }

  $workspace = ConvertTo-StringValue (Get-ObjectPropertyValue $Manifest "workspace" $RootPath) $RootPath
  $environment["MAIN_COMPUTER_WORKSPACE"] = $workspace

  return [pscustomobject]@{
    tree_kind = "installed"
    mode = $mode
    mode_label = ConvertTo-StringValue (Get-ObjectPropertyValue $Manifest "mode_label" $environment["MAIN_COMPUTER_MODE_LABEL"]) $environment["MAIN_COMPUTER_MODE_LABEL"]
    python = Resolve-MainComputerPythonCommand $RootPath (ConvertTo-StringValue (Get-ObjectPropertyValue $Manifest "venv_python" "python") "python")
    environment = $environment
    context_file = $ManifestPath
  }
}

function Resolve-MainComputerLegacyLaunchContext([string]$RootPath) {
  $launcherPath = Get-LauncherConfigPath $RootPath
  if (Test-Path -LiteralPath $launcherPath -PathType Leaf) {
    $launcherConfig = Read-JsonFile $launcherPath
    if ($null -ne $launcherConfig) {
      $mode = ConvertTo-StringValue (Get-ObjectPropertyValue $launcherConfig "mode" "unleashed") "unleashed"
      $environment = Get-ModeDefaultEnvironment $RootPath $mode
      Merge-Environment $environment (Get-ObjectPropertyValue $launcherConfig "environment" $null) | Out-Null
      $pythonPath = Resolve-MainComputerPythonCommand $RootPath (ConvertTo-StringValue (Get-ObjectPropertyValue $launcherConfig "python" "python") "python")
      $environment["MAIN_COMPUTER_PYTHON_COMMAND"] = $pythonPath
      return [pscustomobject]@{
        tree_kind = ConvertTo-StringValue (Get-ObjectPropertyValue $launcherConfig "tree_kind" "installed") "installed"
        mode = $mode
        mode_label = ConvertTo-StringValue (Get-ObjectPropertyValue $launcherConfig "mode_label" $environment["MAIN_COMPUTER_MODE_LABEL"]) $environment["MAIN_COMPUTER_MODE_LABEL"]
        python = $pythonPath
        environment = $environment
        context_file = $launcherPath
      }
    }
  }

  foreach ($manifestPath in @(
      (Join-Path $RootPath "runtime\main-computer-install.json"),
      (Join-Path $RootPath "main-computer-install.json")
    )) {
    if (Test-Path -LiteralPath $manifestPath -PathType Leaf) {
      $manifest = Read-JsonFile $manifestPath
      if ($null -ne $manifest) {
        return New-LaunchContextFromManifest $RootPath $manifest $manifestPath
      }
    }
  }

  $defaultPython = Resolve-MainComputerPythonCommand $RootPath "python"
  $defaultEnvironment = Get-ModeDefaultEnvironment $RootPath "unleashed"
  $defaultEnvironment["MAIN_COMPUTER_PYTHON_COMMAND"] = $defaultPython
  return [pscustomobject]@{
    tree_kind = "source"
    mode = "unleashed"
    mode_label = "Unleashed Mode"
    python = $defaultPython
    environment = $defaultEnvironment
    context_file = $null
  }
}

# The selected deployment is account-local, not a mutable shell setting or
# a copy of credentials in the start-session manifest.
function Resolve-MainComputerLaunchContext([string]$RootPath) {
  $context = Resolve-MainComputerLegacyLaunchContext $RootPath
  $policy = Join-Path $env:LOCALAPPDATA "MainComputer\AuthBootstrap\onlyoffice-deployment.json"
  if ($context.tree_kind -eq "installed" -or (Test-Path -LiteralPath $policy -PathType Leaf)) {
    Push-Location $RootPath
    try {
      $deploymentArgs = @("-m", "tools.mcel_onlyoffice_deployment", "environment", "--root", $RootPath)
      if ($Action -eq "stop") { $deploymentArgs += "--for-stop" }
      if ($Action -eq "start") { $deploymentArgs += "--prepare" }
      $raw = & ([string]$context.python) @deploymentArgs
      if ($LASTEXITCODE -ne 0) { throw "Selected MC deployment configuration refused. No legacy fallback." }
      $settings = ($raw -join "`n") | ConvertFrom-Json
      foreach ($item in $settings.PSObject.Properties) { $context.environment[$item.Name] = [string]$item.Value }
      if ($context.environment["MAIN_COMPUTER_DEPLOYMENT_MANAGED"] -eq "1") {
        # Neither a manifest nor inherited shell can disable the hardened boundary.
        $context.environment["MAIN_COMPUTER_ONLYOFFICE_JWT_SECRET"] = ""
        $context.environment["MAIN_COMPUTER_MAIN_LOG_TOKEN"] = ""
      }
    } finally { Pop-Location }
  }
  return $context
}

function Test-MainComputerHardenedContext([object]$LaunchContext) {
  return (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_DEPLOYMENT_MANAGED" "0") -eq "1"
}

function Test-MainComputerNonPrimaryInfrastructureContext([object]$LaunchContext) {
  return (Test-MainComputerHardenedContext $LaunchContext) -and ((Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_INSTALLATION_MODE") -in @("debug", "safe"))
}

function Test-MainComputerSecondaryContext([object]$LaunchContext) {
  return (Test-MainComputerHardenedContext $LaunchContext) -and ((Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_AUTH_BOOTSTRAP_ENABLED" "1") -eq "0")
}

function Set-MainComputerLaunchEnvironment([object]$LaunchContext) {
  $environment = Get-ObjectPropertyValue $LaunchContext "environment" $null
  if ($null -eq $environment) {
    return
  }

  $treeKind = ConvertTo-StringValue (Get-ObjectPropertyValue $LaunchContext "tree_kind" "source") "source"
  if ($treeKind -eq "installed") {
    foreach ($name in @("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP", "PYTHON_BASIC_REPL", "VIRTUAL_ENV", "VIRTUAL_ENV_PROMPT")) {
      [Environment]::SetEnvironmentVariable($name, $null, "Process")
    }
  }

  # The applications/Coolify core stack is owned by the applications service.
  # Legacy standalone/publish variables must not leak from the user's shell into
  # start_v2 or the supervisor process, otherwise Docker Compose sees multiple
  # project names for the same services.
  foreach ($name in @("MAIN_COMPUTER_COOLIFY_PROJECT", "COOLIFY_COMPOSE_PROJECT", "COMPOSE_PROJECT_NAME")) {
    [Environment]::SetEnvironmentVariable($name, $null, "Process")
  }

  if ($environment -is [System.Collections.IDictionary]) {
    foreach ($key in $environment.Keys) {
      [Environment]::SetEnvironmentVariable([string]$key, [string]$environment[$key], "Process")
    }
  } else {
    foreach ($property in $environment.PSObject.Properties) {
      [Environment]::SetEnvironmentVariable([string]$property.Name, [string]$property.Value, "Process")
    }
  }

  $pythonCommand = ConvertTo-StringValue (Get-ObjectPropertyValue $LaunchContext "python" "") ""
  if (-not [string]::IsNullOrWhiteSpace($pythonCommand)) {
    [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_PYTHON_COMMAND", $pythonCommand, "Process")
  }
}



function Get-LaunchEnvironmentValue([object]$LaunchContext, [string]$Name, [string]$Default = "") {
  $environment = Get-ObjectPropertyValue $LaunchContext "environment" $null
  if ($null -eq $environment) {
    return $Default
  }

  if ($environment -is [System.Collections.IDictionary]) {
    if ($environment.Contains($Name)) {
      return ConvertTo-StringValue $environment[$Name] $Default
    }
    return $Default
  }

  $property = $environment.PSObject.Properties[$Name]
  if ($null -ne $property) {
    return ConvertTo-StringValue $property.Value $Default
  }

  return $Default
}

function Get-MainComputerCallerContainerRuntimeOverride {
  $value = [Environment]::GetEnvironmentVariable("MAIN_COMPUTER_CONTAINER_RUNTIME")
  if ([string]::IsNullOrWhiteSpace($value)) {
    return ""
  }

  $normalized = $value.Trim().ToLowerInvariant()
  if ($normalized -in @("podman", "podman-desktop")) {
    return "podman"
  }
  if ($normalized -in @("docker", "docker-desktop")) {
    return "docker"
  }

  return ""
}

function Set-MainComputerLaunchEnvironmentValue([object]$LaunchContext, [string]$Name, [string]$Value) {
  $environment = Get-ObjectPropertyValue $LaunchContext "environment" $null
  if ($null -eq $environment -or [string]::IsNullOrWhiteSpace($Name)) {
    return
  }

  if ($environment -is [System.Collections.IDictionary]) {
    $environment[$Name] = $Value
    return
  }

  $property = $environment.PSObject.Properties[$Name]
  if ($null -ne $property) {
    $property.Value = $Value
    return
  }

  Add-Member -InputObject $environment -NotePropertyName $Name -NotePropertyValue $Value -Force
}

function Restore-MainComputerCallerContainerRuntimeOverride([object]$LaunchContext, [string]$RuntimeOverride) {
  if ([string]::IsNullOrWhiteSpace($RuntimeOverride)) {
    return
  }

  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_CONTAINER_RUNTIME", $RuntimeOverride, "Process")
  Set-MainComputerLaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_CONTAINER_RUNTIME" $RuntimeOverride
  Write-Host ("Caller container runtime override preserved: MAIN_COMPUTER_CONTAINER_RUNTIME={0}" -f $RuntimeOverride)
}


function Get-ControlRoot([string]$RootPath, [object]$LaunchContext) {
  $controlRoot = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_CONTROL_ROOT" ""
  if ([string]::IsNullOrWhiteSpace($controlRoot)) {
    return $RootPath
  }
  return $controlRoot
}

function Test-MainComputerTcpPortOpen([int]$Port) {
  try {
    $client = [System.Net.Sockets.TcpClient]::new()
    try {
      $async = $client.BeginConnect("127.0.0.1", $Port, $null, $null)
      if (-not $async.AsyncWaitHandle.WaitOne(500, $false)) {
        return $false
      }
      $client.EndConnect($async)
      return $true
    } finally {
      $client.Close()
    }
  } catch {
    return $false
  }
}


$script:MainComputerContainerRuntimeCache = @{}

function ConvertTo-MainComputerStringArray([object]$Value) {
  if ($null -eq $Value) {
    return @()
  }

  if ($Value -is [System.Array]) {
    return @($Value | ForEach-Object { [string]$_ })
  }

  return @([string]$Value)
}

function Get-MainComputerCommandDisplay([object]$Command) {
  $parts = ConvertTo-MainComputerStringArray $Command
  return ($parts -join " ")
}

function Get-MainComputerContainerRuntime([string]$RootPath, [string]$PythonCommand) {
  $cacheKey = @(
    $RootPath,
    $PythonCommand,
    [string]$env:MAIN_COMPUTER_CONTAINER_RUNTIME,
    [string]$env:MAIN_COMPUTER_CONTAINER_COMMAND,
    [string]$env:MAIN_COMPUTER_CONTAINER_COMPOSE_COMMAND,
    [string]$env:MAIN_COMPUTER_DOCKER_COMMAND,
    [string]$env:MAIN_COMPUTER_DOCKER,
    [string]$env:MAIN_COMPUTER_DOCKER_COMPOSE,
    [string]$env:MAIN_COMPUTER_DOCKER_COMPOSE_COMMAND
  ) -join "`n"

  if ($script:MainComputerContainerRuntimeCache.ContainsKey($cacheKey)) {
    return $script:MainComputerContainerRuntimeCache[$cacheKey]
  }

  if ([string]::IsNullOrWhiteSpace($PythonCommand)) {
    throw "Cannot resolve the Main Computer container runtime because the Python command is empty."
  }

  $arguments = @(
    "-m",
    "main_computer.container_runtime",
    "--check",
    "--cwd",
    $RootPath,
    "--json"
  )

  $output = @(& $PythonCommand @arguments 2>&1)
  $exitCode = $LASTEXITCODE
  if ($exitCode -ne 0) {
    $detail = ($output | ForEach-Object { [string]$_ }) -join [Environment]::NewLine
    throw "Main Computer container runtime resolution failed with exit code $exitCode.$([Environment]::NewLine)$detail"
  }

  $json = ($output | ForEach-Object { [string]$_ } | Where-Object { -not [string]::IsNullOrWhiteSpace($_) } | Select-Object -Last 1)
  if ([string]::IsNullOrWhiteSpace($json)) {
    throw "Main Computer container runtime resolution returned no JSON output."
  }

  try {
    $runtime = $json | ConvertFrom-Json
  } catch {
    throw "Main Computer container runtime JSON could not be parsed: $json"
  }

  $script:MainComputerContainerRuntimeCache[$cacheKey] = $runtime
  return $runtime
}

function Invoke-MainComputerRuntimeCommand {
  param(
    [Parameter(Mandatory = $true)][object]$Command,
    [Parameter(Mandatory = $true)][string[]]$Arguments,
    [switch]$CaptureOutput,
    [switch]$SuppressErrors
  )

  $parts = ConvertTo-MainComputerStringArray $Command
  if ($parts.Count -eq 0 -or [string]::IsNullOrWhiteSpace($parts[0])) {
    throw "Cannot invoke an empty container runtime command."
  }

  $executable = [string]$parts[0]
  $prefix = @()
  if ($parts.Count -gt 1) {
    $prefix = @($parts[1..($parts.Count - 1)])
  }
  $allArgs = @($prefix + $Arguments)

  if ($CaptureOutput) {
    if ($SuppressErrors) {
      return @(& $executable @allArgs 2>$null)
    }
    return @(& $executable @allArgs 2>&1)
  }

  if ($SuppressErrors) {
    & $executable @allArgs 2>$null
    return
  }
  & $executable @allArgs
}

function Get-MainComputerRequestedContainerRuntime([object]$LaunchContext) {
  $requested = (Get-EnvFirstValue @("MAIN_COMPUTER_CONTAINER_RUNTIME") (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_CONTAINER_RUNTIME" "")).Trim().ToLowerInvariant()
  if ($requested -in @("podman", "podman-desktop")) {
    return "podman"
  }
  if ($requested -in @("docker", "docker-desktop")) {
    return "docker"
  }
  return ""
}

function Resolve-MainComputerDockerCommand {
  $command = Get-Command "docker" -ErrorAction SilentlyContinue
  if ($command) {
    return $command.Source
  }

  if (-not [string]::IsNullOrWhiteSpace($env:ProgramFiles)) {
    $candidate = Join-Path $env:ProgramFiles "Docker\Docker\resources\bin\docker.exe"
    if (Test-Path -LiteralPath $candidate -PathType Leaf) {
      return $candidate
    }
  }

  return ""
}

function Test-MainComputerDockerRuntimeReachable([string]$DockerCommand) {
  if ([string]::IsNullOrWhiteSpace($DockerCommand)) {
    return $false
  }

  $previousErrorActionPreference = $ErrorActionPreference
  try {
    $ErrorActionPreference = "SilentlyContinue"
    & $DockerCommand version *> $null
    return ($LASTEXITCODE -eq 0)
  } catch {
    return $false
  } finally {
    $ErrorActionPreference = $previousErrorActionPreference
  }
}

function Resolve-MainComputerDockerDesktopExecutable {
  $override = [Environment]::GetEnvironmentVariable("MAIN_COMPUTER_DOCKER_DESKTOP_EXE")
  if (-not [string]::IsNullOrWhiteSpace($override)) {
    if (Test-Path -LiteralPath $override -PathType Leaf) {
      return $override
    }
    throw "MAIN_COMPUTER_DOCKER_DESKTOP_EXE points to a missing file: $override"
  }

  $candidate = "C:\Program Files\Docker\Docker\Docker Desktop.exe"
  if (-not [string]::IsNullOrWhiteSpace($env:ProgramFiles)) {
    $candidate = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
  }
  if (Test-Path -LiteralPath $candidate -PathType Leaf) {
    return $candidate
  }

  return ""
}

function Ensure-MainComputerDockerDesktopStarted([string]$RootPath, [object]$LaunchContext, [string]$PythonCommand) {
  if ($NoDocker) {
    return
  }

  $requested = Get-MainComputerRequestedContainerRuntime $LaunchContext
  if ($requested -eq "podman") {
    return
  }

  $dockerRequired = ($requested -eq "docker") -or (Test-MainComputerNanoJevManaged $LaunchContext)
  if (-not $dockerRequired) {
    try {
      $resolvedRuntime = Get-MainComputerContainerRuntime $RootPath $PythonCommand
      $dockerRequired = ([string]$resolvedRuntime.runtime -eq "docker")
    } catch {
      return
    }
  }
  if (-not $dockerRequired) {
    return
  }

  $docker = Resolve-MainComputerDockerCommand
  if ([string]::IsNullOrWhiteSpace($docker)) {
    throw "Docker is required for Main Computer startup, but docker.exe was not found."
  }
  if (Test-MainComputerDockerRuntimeReachable $docker) {
    Write-Host "Docker runtime is reachable."
    return
  }

  if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
    throw "Docker is required for Main Computer startup, but the Docker runtime is not reachable."
  }

  $dockerDesktop = Resolve-MainComputerDockerDesktopExecutable
  if ([string]::IsNullOrWhiteSpace($dockerDesktop)) {
    throw "Docker is required for Main Computer startup, but Docker Desktop.exe was not found. Set MAIN_COMPUTER_DOCKER_DESKTOP_EXE if it is installed elsewhere."
  }

  Write-Host "Docker runtime is not reachable; starting Docker Desktop before container-backed startup work."
  try {
    Start-Process -FilePath $dockerDesktop -ErrorAction Stop | Out-Null
  } catch {
    throw ("Failed to start Docker Desktop: {0}" -f $_.Exception.Message)
  }

  $timeoutSeconds = 180
  $timeoutText = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_DOCKER_DESKTOP_START_TIMEOUT_SECONDS" "180"
  try { $timeoutSeconds = [Math]::Max(15, [int]$timeoutText) } catch { $timeoutSeconds = 180 }
  $deadline = (Get-Date).AddSeconds($timeoutSeconds)

  do {
    Start-Sleep -Seconds 2
    if (Test-MainComputerDockerRuntimeReachable $docker) {
      Write-Host "Docker Desktop started and the Docker runtime is reachable."
      return
    }
  } while ((Get-Date) -lt $deadline)

  throw ("Docker Desktop was started, but the Docker runtime did not become reachable within {0} seconds." -f $timeoutSeconds)
}

function Resolve-MainComputerPodmanCommand {
  $candidates = @()
  if (-not [string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
    $candidates += (Join-Path $env:LOCALAPPDATA "Programs\Podman\podman.exe")
  }
  if (-not [string]::IsNullOrWhiteSpace($env:ProgramFiles)) {
    $candidates += (Join-Path $env:ProgramFiles "RedHat\Podman\podman.exe")
    $candidates += (Join-Path $env:ProgramFiles "Podman\podman.exe")
  }
  $programFilesX86 = [Environment]::GetEnvironmentVariable("ProgramFiles(x86)")
  if (-not [string]::IsNullOrWhiteSpace($programFilesX86)) {
    $candidates += (Join-Path $programFilesX86 "RedHat\Podman\podman.exe")
    $candidates += (Join-Path $programFilesX86 "Podman\podman.exe")
  }

  foreach ($candidate in $candidates) {
    if (Test-Path -LiteralPath $candidate -PathType Leaf) {
      return $candidate
    }
  }

  $command = Get-Command "podman" -ErrorAction SilentlyContinue
  if ($command) {
    return $command.Source
  }

  return ""
}

function Invoke-MainComputerPodmanTool {
  param(
    [Parameter(Mandatory = $true)][string]$PodmanCommand,
    [Parameter(Mandatory = $true)][string[]]$Arguments,
    [int]$TimeoutSeconds = 90
  )

  $psi = [System.Diagnostics.ProcessStartInfo]::new()
  $psi.FileName = $PodmanCommand
  $psi.Arguments = Join-CommandLine $Arguments
  $psi.UseShellExecute = $false
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true

  $workdir = $env:USERPROFILE
  if ([string]::IsNullOrWhiteSpace($workdir) -or -not (Test-Path -LiteralPath $workdir -PathType Container)) {
    $workdir = [System.IO.Path]::GetTempPath()
  }
  $psi.WorkingDirectory = $workdir

  $process = [System.Diagnostics.Process]::new()
  $process.StartInfo = $psi
  try {
    [void]$process.Start()
  } catch {
    return [ordered]@{
      ok = $false
      exit_code = $null
      stdout = ""
      stderr = $_.Exception.Message
      command = @($PodmanCommand) + $Arguments
    }
  }

  $stdoutTask = $process.StandardOutput.ReadToEndAsync()
  $stderrTask = $process.StandardError.ReadToEndAsync()

  if (-not $process.WaitForExit($TimeoutSeconds * 1000)) {
    try { $process.Kill() } catch {}
    try { $process.WaitForExit() } catch {}
    return [ordered]@{
      ok = $false
      exit_code = 124
      stdout = $stdoutTask.Result
      stderr = "Timed out after $TimeoutSeconds seconds."
      command = @($PodmanCommand) + $Arguments
    }
  }

  return [ordered]@{
    ok = ($process.ExitCode -eq 0)
    exit_code = $process.ExitCode
    stdout = $stdoutTask.Result
    stderr = $stderrTask.Result
    command = @($PodmanCommand) + $Arguments
  }
}

function Get-MainComputerPodmanMachineNames([string]$PodmanCommand) {
  $result = Invoke-MainComputerPodmanTool -PodmanCommand $PodmanCommand -Arguments @("machine", "list", "--format", "{{.Name}}") -TimeoutSeconds 30
  if (-not $result.ok) {
    return @()
  }

  return @(
    $result.stdout -split "(`r`n|`n|`r)" |
      ForEach-Object { ([string]$_).Trim() } |
      Where-Object { -not [string]::IsNullOrWhiteSpace($_) }
  )
}

function Get-MainComputerPodmanFailureText([object]$Result) {
  if ($null -eq $Result) {
    return ""
  }

  $parts = @()
  $exitCode = Get-ObjectPropertyValue $Result "exit_code" $null
  if ($null -ne $exitCode) {
    $parts += "exit code $exitCode"
  }
  $stderr = ConvertTo-StringValue (Get-ObjectPropertyValue $Result "stderr" "") ""
  $stdout = ConvertTo-StringValue (Get-ObjectPropertyValue $Result "stdout" "") ""
  if (-not [string]::IsNullOrWhiteSpace($stderr)) {
    $parts += ($stderr.Trim())
  }
  if (-not [string]::IsNullOrWhiteSpace($stdout)) {
    $parts += ($stdout.Trim())
  }
  return ($parts -join "; ")
}

function Ensure-MainComputerPodmanMachineStarted([object]$LaunchContext) {
  $requested = Get-MainComputerRequestedContainerRuntime $LaunchContext
  if ($requested -ne "podman") {
    return
  }

  $podman = Resolve-MainComputerPodmanCommand
  if ([string]::IsNullOrWhiteSpace($podman)) {
    throw "Podman was selected for Main Computer startup, but podman.exe was not found."
  }

  Write-Host "Podman runtime selected; ensuring the Podman machine is running."

  $probe = Invoke-MainComputerPodmanTool -PodmanCommand $podman -Arguments @("ps") -TimeoutSeconds 30
  if ($probe.ok) {
    Write-Host "Podman runtime is reachable."
    return
  }

  Write-Host "Podman is installed but not reachable; attempting 'podman machine start'."
  $start = Invoke-MainComputerPodmanTool -PodmanCommand $podman -Arguments @("machine", "start") -TimeoutSeconds 180
  $probe = Invoke-MainComputerPodmanTool -PodmanCommand $podman -Arguments @("ps") -TimeoutSeconds 30
  if ($probe.ok) {
    Write-Host "Podman machine started and runtime is reachable."
    return
  }

  $machineNames = @(Get-MainComputerPodmanMachineNames $podman)
  if ($machineNames.Count -eq 0) {
    Write-Host "No Podman machine was found; attempting 'podman machine init' then 'podman machine start'."
    $init = Invoke-MainComputerPodmanTool -PodmanCommand $podman -Arguments @("machine", "init") -TimeoutSeconds 180
    if (-not $init.ok) {
      throw ("Podman was selected, but 'podman machine init' failed: {0}" -f (Get-MainComputerPodmanFailureText $init))
    }

    $start = Invoke-MainComputerPodmanTool -PodmanCommand $podman -Arguments @("machine", "start") -TimeoutSeconds 180
    $probe = Invoke-MainComputerPodmanTool -PodmanCommand $podman -Arguments @("ps") -TimeoutSeconds 30
    if ($probe.ok) {
      Write-Host "Podman machine initialized, started, and runtime is reachable."
      return
    }
  }

  $detail = Get-MainComputerPodmanFailureText $probe
  $startDetail = Get-MainComputerPodmanFailureText $start
  if (-not [string]::IsNullOrWhiteSpace($startDetail)) {
    $detail = "$detail; start detail: $startDetail"
  }
  throw ("Podman was selected, but the Podman runtime is still not reachable after attempting to start its machine: {0}" -f $detail)
}

function Assert-MainComputerExplicitContainerRuntimeAvailable([string]$RootPath, [object]$LaunchContext, [string]$PythonCommand) {
  $requested = (Get-EnvFirstValue @("MAIN_COMPUTER_CONTAINER_RUNTIME") (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_CONTAINER_RUNTIME" "")).Trim().ToLowerInvariant()
  if ([string]::IsNullOrWhiteSpace($requested) -or @("auto", "default", "detect", "container", "containers") -contains $requested) {
    return
  }

  if ($requested -notin @("docker", "docker-desktop", "podman", "podman-desktop")) {
    return
  }

  if ((Get-MainComputerRequestedContainerRuntime $LaunchContext) -eq "podman") {
    Ensure-MainComputerPodmanMachineStarted $LaunchContext
  }

  $runtime = Get-MainComputerContainerRuntime $RootPath $PythonCommand
  Write-Host ("Container runtime requested: {0}; direct={1}; compose={2}" -f [string]$runtime.runtime, (Get-MainComputerCommandDisplay $runtime.container_command), (Get-MainComputerCommandDisplay $runtime.compose_command))
}


function Test-MainComputerNanoJevEnabled([object]$LaunchContext) {
  $value = (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_NANOJEV_ENABLED" "1").Trim().ToLowerInvariant()
  return $value -notin @("0", "false", "no", "off", "disabled")
}

function Get-MainComputerNanoJevUrl([object]$LaunchContext) {
  return Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_NANOJEV_URL" "http://127.0.0.1:9765"
}

function Test-MainComputerNanoJevHealth([string]$BaseUrl) {
  if ([string]::IsNullOrWhiteSpace($BaseUrl)) {
    return $false
  }
  try {
    $healthUrl = $BaseUrl.TrimEnd("/") + "/api/health"
    $response = Invoke-RestMethod -Uri $healthUrl -Method Get -TimeoutSec 3
    return (
      (Get-ObjectPropertyValue $response "ready" $false) -eq $true -and
      (Get-ObjectPropertyValue $response "model_loaded_once" $false) -eq $true
    )
  } catch {
    return $false
  }
}

function Start-MainComputerNanoJev([string]$RootPath, [object]$LaunchContext, [string]$PythonCommand) {
  $composePath = Join-Path $RootPath "docker-compose.nanojev.yml"
  $projectName = Get-SafeDockerName `
    (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_NANOJEV_COMPOSE_PROJECT" "main-computer-nanojev") `
    "main-computer-nanojev"
  $baseUrl = Get-MainComputerNanoJevUrl $LaunchContext

  if (-not (Test-MainComputerNanoJevEnabled $LaunchContext)) {
    return [ordered]@{
      ok = $true
      requested = $false
      state = "skipped-disabled"
      compose_project = $projectName
      compose_file = $composePath
      url = $baseUrl
    }
  }

  if ($NoDocker) {
    return [ordered]@{
      ok = $true
      requested = $false
      state = "skipped-no-docker"
      compose_project = $projectName
      compose_file = $composePath
      url = $baseUrl
    }
  }

  if (-not (Test-Path -LiteralPath $composePath -PathType Leaf)) {
    return [ordered]@{
      ok = $false
      requested = $true
      state = "missing-compose"
      compose_project = $projectName
      compose_file = $composePath
      url = $baseUrl
      message = "docker-compose.nanojev.yml is missing."
    }
  }

  try {
    $containerRuntime = Get-MainComputerContainerRuntime $RootPath $PythonCommand
  } catch {
    return [ordered]@{
      ok = $false
      requested = $true
      state = "missing-container-runtime"
      compose_project = $projectName
      compose_file = $composePath
      url = $baseUrl
      message = $_.Exception.Message
    }
  }

  $composeCommand = ConvertTo-MainComputerStringArray $containerRuntime.compose_command
  Write-Host ("Starting NanoJev GPU service: {0}" -f $baseUrl)
  $arguments = @(
    "--project-name", $projectName,
    "-f", $composePath,
    "up", "-d", "--no-build", "--pull", "never", "nanojev"
  )
  Invoke-MainComputerRuntimeCommand -Command $composeCommand -Arguments $arguments
  $exitCode = $LASTEXITCODE
  if ($exitCode -ne 0) {
    return [ordered]@{
      ok = $false
      requested = $true
      state = "compose-up-failed"
      compose_project = $projectName
      compose_file = $composePath
      url = $baseUrl
      command = @($composeCommand) + $arguments
      exit_code = $exitCode
      message = "NanoJev Docker Compose startup failed. Stop any host process already using port 9765 and inspect Docker output."
    }
  }

  $timeoutText = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_NANOJEV_START_TIMEOUT_SECONDS" "900"
  try { $timeoutSeconds = [Math]::Max(1, [int]$timeoutText) } catch { $timeoutSeconds = 180 }
  $deadline = (Get-Date).AddSeconds($timeoutSeconds)
  while ((Get-Date) -lt $deadline) {
    if (Test-MainComputerNanoJevHealth $baseUrl) {
      return [ordered]@{
        ok = $true
        requested = $true
        state = "healthy"
        compose_project = $projectName
        compose_file = $composePath
        url = $baseUrl
        health_url = ($baseUrl.TrimEnd("/") + "/api/health")
        evaluate_url = ($baseUrl.TrimEnd("/") + "/api/evaluate")
        command = @($composeCommand) + $arguments
        exit_code = 0
      }
    }
    Start-Sleep -Seconds 2
  }

  $logs = @(
    Invoke-MainComputerRuntimeCommand `
      -Command $composeCommand `
      -Arguments @("--project-name", $projectName, "-f", $composePath, "logs", "--tail", "80", "nanojev") `
      -CaptureOutput `
      -SuppressErrors
  )
  return [ordered]@{
    ok = $false
    requested = $true
    state = "health-timeout"
    compose_project = $projectName
    compose_file = $composePath
    url = $baseUrl
    health_url = ($baseUrl.TrimEnd("/") + "/api/health")
    exit_code = 124
    message = ("NanoJev did not become healthy within {0} seconds." -f $timeoutSeconds)
    logs = (($logs | ForEach-Object { [string]$_ }) -join [Environment]::NewLine)
  }
}


function Test-MainComputerNanoJevManaged([object]$LaunchContext) {
  $value = (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_NANOJEV_MANAGED" "0").Trim().ToLowerInvariant()
  return $value -in @("1", "true", "yes", "on", "managed", "lazy")
}

function Get-MainComputerNanoJevManagerUrl([object]$LaunchContext) {
  $port = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_NANOJEV_MANAGER_PORT" "9765"
  return ("http://127.0.0.1:{0}" -f $port)
}

function Get-MainComputerNanoJevManagerStatus([string]$ManagerUrl) {
  if ([string]::IsNullOrWhiteSpace($ManagerUrl)) {
    return $null
  }
  try {
    return Invoke-RestMethod -Uri ($ManagerUrl.TrimEnd("/") + "/control/status") -Method Get -TimeoutSec 2
  } catch {
    return $null
  }
}

function Stop-MainComputerNanoJevManagerAtUrl([string]$ManagerUrl, [int]$RequestTimeoutSeconds = 30, [int]$ExitTimeoutSeconds = 15) {
  $status = Get-MainComputerNanoJevManagerStatus $ManagerUrl
  if ($null -eq $status) {
    return [ordered]@{ ok = $true; state = "manager-absent"; url = $ManagerUrl }
  }

  $mode = ConvertTo-StringValue (Get-ObjectPropertyValue $status "mode" "") ""
  if ($mode -ne "lazy-managed") {
    return [ordered]@{
      ok = $false
      state = "manager-port-owned-by-foreign-service"
      url = $ManagerUrl
      message = "NanoJev manager URL responds, but it is not a lazy-managed NanoJev lifecycle manager."
    }
  }

  # A repeated start.bat must not kill the existing model while real
  # inference is still running. Wait for a bounded idle window, then fail
  # without stopping the manager if work remains. The manager independently
  # verifies active_requests under its transition lock at shutdown time.
  $idleDeadline = (Get-Date).AddSeconds([Math]::Max(1, $RequestTimeoutSeconds))
  while ([int](Get-ObjectPropertyValue $status "active_requests" 0) -gt 0) {
    if ((Get-Date) -ge $idleDeadline) {
      return [ordered]@{
        ok = $false
        state = "nanojev-inference-active"
        url = $ManagerUrl
        message = "NanoJev is executing requests; startup/stop will not interrupt them. Retry start.bat after they complete."
      }
    }
    Start-Sleep -Milliseconds 250
    $status = Get-MainComputerNanoJevManagerStatus $ManagerUrl
    if ($null -eq $status) {
      return [ordered]@{ ok = $true; state = "manager-absent"; url = $ManagerUrl }
    }
  }

  try {
    $timeout = [Math]::Max(1, $RequestTimeoutSeconds)
    $response = Invoke-RestMethod -Uri ($ManagerUrl.TrimEnd("/") + "/control/shutdown") -Method Post -TimeoutSec $timeout
  } catch {
    return [ordered]@{ ok = $false; state = "shutdown-request-failed"; url = $ManagerUrl; message = $_.Exception.Message }
  }

  $deadline = (Get-Date).AddSeconds([Math]::Max(1, $ExitTimeoutSeconds))
  while ((Get-Date) -lt $deadline) {
    if ($null -eq (Get-MainComputerNanoJevManagerStatus $ManagerUrl)) {
      return [ordered]@{ ok = $true; state = "shutdown-complete"; url = $ManagerUrl; response = $response }
    }
    Start-Sleep -Milliseconds 250
  }

  return [ordered]@{
    ok = $false
    state = "shutdown-exit-timeout"
    url = $ManagerUrl
    response = $response
    message = ("NanoJev lifecycle manager still answered after {0} seconds." -f [Math]::Max(1, $ExitTimeoutSeconds))
  }
}

function Start-MainComputerNanoJevImageBootstrap([string]$RootPath, [object]$LaunchContext, [string]$PythonCommand) {
  # Fire and forget. The worker owns the image inspection/build and enforces
  # single-flight across repeated ./start invocations. Other services must not wait.
  if (-not (Test-MainComputerNanoJevEnabled $LaunchContext) -or $NoDocker) { return }
  $scriptPath = Join-Path $RootPath "tools\nanojev_image_bootstrap.py"
  $composePath = Join-Path $RootPath "docker-compose.nanojev.yml"
  if (-not (Test-Path -LiteralPath $scriptPath -PathType Leaf) -or
      -not (Test-Path -LiteralPath $composePath -PathType Leaf)) {
    Write-Warning "NanoJev image bootstrap unavailable: script or Compose file missing."
    return
  }
  $projectName = Get-SafeDockerName `
    (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_NANOJEV_COMPOSE_PROJECT" "main-computer-nanojev") `
    "main-computer-nanojev"
  $runtime = Get-StartStopRuntime $RootPath
  Ensure-Directory $runtime
  # Unique redirects: a repeated ./start must not truncate a running worker's logs.
  $invocation = [Guid]::NewGuid().ToString("N").Substring(0, 12)
  $stdout = Join-Path $runtime ("nanojev-bootstrap-launch-" + $invocation + ".stdout.log")
  $stderr = Join-Path $runtime ("nanojev-bootstrap-launch-" + $invocation + ".stderr.log")
  $arguments = @(
    $scriptPath,
    "--root", $RootPath,
    "--compose-file", $composePath,
    "--project-name", $projectName,
    "--docker-command", "docker",
    "--image-name", "main-computer/nanojev:managed-v2"
  )
  try {
    $process = Start-Process `
      -FilePath $PythonCommand `
      -ArgumentList (Join-CommandLine $arguments) `
      -WorkingDirectory $RootPath `
      -WindowStyle Hidden `
      -RedirectStandardOutput $stdout `
      -RedirectStandardError $stderr `
      -PassThru
    Write-Host ("NanoJev image bootstrap dispatched in background (PID {0}); status: {1}" -f $process.Id, (Join-Path $runtime "nanojev-image-bootstrap.json"))
  } catch {
    # Bootstrap failure is independently observable; do not block Main Computer.
    Write-Warning ("Could not launch NanoJev image bootstrap: {0}" -f $_.Exception.Message)
  }
}

function Start-MainComputerNanoJevManager([string]$RootPath, [object]$LaunchContext, [string]$PythonCommand) {
  $composePath = Join-Path $RootPath "docker-compose.nanojev.yml"
  $managerScript = Join-Path $RootPath "tools\nanojev_lifecycle_service.py"
  $projectName = Get-SafeDockerName `
    (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_NANOJEV_COMPOSE_PROJECT" "main-computer-nanojev") `
    "main-computer-nanojev"
  $managerUrl = Get-MainComputerNanoJevManagerUrl $LaunchContext
  $managerPort = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_NANOJEV_MANAGER_PORT" "9765"
  $backendPort = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_NANOJEV_BACKEND_PORT" "9766"
  $idleSeconds = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_NANOJEV_IDLE_SECONDS" "300"
  $startTimeout = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_NANOJEV_START_TIMEOUT_SECONDS" "900"
  $healthPollSeconds = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_NANOJEV_HEALTH_POLL_SECONDS" "0.5"
  $stopTimeoutSeconds = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_NANOJEV_STOP_TIMEOUT_SECONDS" "10"
  $proxyTimeoutSeconds = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_NANOJEV_PROXY_TIMEOUT_SECONDS" "300"
  $sweepIntervalSeconds = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_NANOJEV_SWEEP_INTERVAL_SECONDS" "1"

  if (-not (Test-MainComputerNanoJevEnabled $LaunchContext)) {
    return [ordered]@{
      ok = $true
      requested = $false
      mode = "lazy-managed"
      state = "skipped-disabled"
      url = $managerUrl
      backend_url = ("http://127.0.0.1:{0}" -f $backendPort)
    }
  }

  if ($NoDocker) {
    return [ordered]@{
      ok = $true
      requested = $false
      mode = "lazy-managed"
      state = "skipped-no-docker"
      url = $managerUrl
      backend_url = ("http://127.0.0.1:{0}" -f $backendPort)
    }
  }

  if (-not (Test-Path -LiteralPath $composePath -PathType Leaf)) {
    return [ordered]@{ ok = $false; requested = $true; mode = "lazy-managed"; state = "missing-compose"; message = "docker-compose.nanojev.yml is missing." }
  }
  if (-not (Test-Path -LiteralPath $managerScript -PathType Leaf)) {
    return [ordered]@{ ok = $false; requested = $true; mode = "lazy-managed"; state = "missing-manager"; message = "tools\\nanojev_lifecycle_service.py is missing." }
  }

  try {
    $containerRuntime = Get-MainComputerContainerRuntime $RootPath $PythonCommand
  } catch {
    return [ordered]@{ ok = $false; requested = $true; mode = "lazy-managed"; state = "missing-container-runtime"; message = $_.Exception.Message }
  }
  if ([string]$containerRuntime.runtime -ne "docker") {
    return [ordered]@{ ok = $false; requested = $true; mode = "lazy-managed"; state = "docker-required"; message = "Lazy NanoJev lifecycle manager currently requires Docker." }
  }

  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_NANOJEV_BIND_PORT", [string]$backendPort, "Process")

  # A repeated start must not accidentally accept an older manager that still owns
  # the public port. Shut down the previous generation before starting this one.
  $existingManagerStop = Stop-MainComputerNanoJevManagerAtUrl $managerUrl 30 15
  if (-not [bool](Get-ObjectPropertyValue $existingManagerStop "ok" $false)) {
    return [ordered]@{
      ok = $false
      requested = $true
      mode = "lazy-managed"
      state = (ConvertTo-StringValue (Get-ObjectPropertyValue $existingManagerStop "state" "existing-manager-stop-failed") "existing-manager-stop-failed")
      url = $managerUrl
      message = (ConvertTo-StringValue (Get-ObjectPropertyValue $existingManagerStop "message" "Could not stop the existing NanoJev lifecycle manager.") "Could not stop the existing NanoJev lifecycle manager.")
    }
  }

  # Do not issue a second, unconditional `compose stop` during startup.
  # The previous manager already stops its backend during /control/shutdown;
  # a separately started backend can be adopted by the new manager. More
  # importantly, ./start's async bootstrap may be creating the container at
  # this moment. A concurrent stop is unnecessary and can turn Docker's
  # ordinary stderr progress into a terminating PowerShell NativeCommandError.
  # Only the lifecycle manager owns backend start/stop transitions.
  Write-Host "Starting NanoJev lazy manager; existing container will be reused without a startup stop; image bootstrap runs independently."

  $runtime = Get-StartStopRuntime $RootPath
  Ensure-Directory $runtime
  $pidPath = Join-Path $RootPath ".main_computer_nanojev_manager.pid"
  $stdout = Join-Path $runtime "nanojev-manager.stdout.log"
  $stderr = Join-Path $runtime "nanojev-manager.stderr.log"

  $arguments = @(
    $managerScript,
    "--root", $RootPath,
    "--compose-file", $composePath,
    "--project-name", $projectName,
    "--listen-host", "127.0.0.1",
    "--listen-port", [string]$managerPort,
    "--backend-port", [string]$backendPort,
    "--idle-seconds", [string]$idleSeconds,
    "--start-timeout-seconds", [string]$startTimeout,
    "--health-poll-seconds", [string]$healthPollSeconds,
    "--stop-timeout-seconds", [string]$stopTimeoutSeconds,
    "--proxy-timeout-seconds", [string]$proxyTimeoutSeconds,
    "--sweep-interval-seconds", [string]$sweepIntervalSeconds,
    "--docker-command", "docker",
    "--image-name", "main-computer/nanojev:managed-v2"
  )
  $argString = Join-CommandLine $arguments
  $process = Start-Process `
    -FilePath $PythonCommand `
    -ArgumentList $argString `
    -WorkingDirectory $RootPath `
    -WindowStyle Hidden `
    -RedirectStandardOutput $stdout `
    -RedirectStandardError $stderr `
    -PassThru
  Set-Content -LiteralPath $pidPath -Value ([string]$process.Id) -Encoding ASCII

  $deadline = (Get-Date).AddSeconds(15)
  $status = $null
  while ((Get-Date) -lt $deadline) {
    if ($process.HasExited) {
      $stderrTail = ""
      try {
        if (Test-Path -LiteralPath $stderr -PathType Leaf) {
          $stderrTail = ((Get-Content -LiteralPath $stderr -Tail 40 -ErrorAction SilentlyContinue) -join "`n").Trim()
        }
      } catch {}
      return [ordered]@{
        ok = $false
        requested = $true
        mode = "lazy-managed"
        state = "manager-exited-during-startup"
        url = $managerUrl
        pid = $process.Id
        stdout = $stdout
        stderr = $stderr
        message = $(if ([string]::IsNullOrWhiteSpace($stderrTail)) { "NanoJev lifecycle manager exited before becoming ready." } else { $stderrTail })
      }
    }
    $status = Get-MainComputerNanoJevManagerStatus $managerUrl
    if ($null -ne $status -and [bool](Get-ObjectPropertyValue $status "ok" $false)) {
      return [ordered]@{
        ok = $true
        requested = $true
        mode = "lazy-managed"
        state = "manager-ready-container-idle"
        url = $managerUrl
        manager_url = $managerUrl
        backend_url = ("http://127.0.0.1:{0}" -f $backendPort)
        idle_seconds = [int]$idleSeconds
        pid = $process.Id
        pid_file = $pidPath
        stdout = $stdout
        stderr = $stderr
        compose_project = $projectName
        compose_file = $composePath
      }
    }
    Start-Sleep -Milliseconds 250
  }

  try { Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue } catch {}
  return [ordered]@{
    ok = $false
    requested = $true
    mode = "lazy-managed"
    state = "manager-health-timeout"
    url = $managerUrl
    pid = $process.Id
    stdout = $stdout
    stderr = $stderr
    message = "NanoJev lifecycle manager did not become ready within 15 seconds."
  }
}

function Stop-MainComputerNanoJevManagerGracefully([object]$Session) {
  if ($null -eq $Session) {
    return $null
  }
  $nanoJev = Get-ObjectPropertyValue $Session "nanojev" $null
  if ($null -eq $nanoJev) {
    return $null
  }
  $mode = ConvertTo-StringValue (Get-ObjectPropertyValue $nanoJev "mode" "") ""
  if ($mode -ne "lazy-managed") {
    return $null
  }
  $managerUrl = ConvertTo-StringValue (Get-ObjectPropertyValue $nanoJev "manager_url" (Get-ObjectPropertyValue $nanoJev "url" "")) ""
  if ([string]::IsNullOrWhiteSpace($managerUrl)) {
    return $null
  }
  return Stop-MainComputerNanoJevManagerAtUrl $managerUrl 30 15
}

function Show-MainComputerNanoJevStatus([object]$LaunchContext) {
  if (-not (Test-MainComputerNanoJevEnabled $LaunchContext)) {
    Write-Host "NanoJev:          disabled"
    return
  }

  $managerUrl = Get-MainComputerNanoJevManagerUrl $LaunchContext
  $managedStatus = Get-MainComputerNanoJevManagerStatus $managerUrl
  if ($null -ne $managedStatus -and (ConvertTo-StringValue (Get-ObjectPropertyValue $managedStatus "mode" "") "") -eq "lazy-managed") {
    $running = [bool](Get-ObjectPropertyValue $managedStatus "running" $false)
    $pinned = [bool](Get-ObjectPropertyValue $managedStatus "pinned" $false)
    $dirty = [bool](Get-ObjectPropertyValue $managedStatus "dirty" $false)
    $remaining = Get-ObjectPropertyValue $managedStatus "idle_remaining_seconds" $null
    if ($running) {
      Write-Host ("NanoJev:          managed/running at {0}; pinned={1}; dirty={2}; idle_remaining={3}" -f $managerUrl, $pinned, $dirty, $remaining)
    } else {
      Write-Host ("NanoJev:          managed/idle at {0}; container unloaded" -f $managerUrl)
    }
    return
  }

  $baseUrl = Get-MainComputerNanoJevUrl $LaunchContext
  if (Test-MainComputerNanoJevHealth $baseUrl) {
    Write-Host ("NanoJev:          healthy at {0}" -f $baseUrl)
  } else {
    Write-Warning ("NanoJev is not healthy at {0}" -f $baseUrl)
  }
}

function Get-MainComputerGiteaPort([object]$LaunchContext) {
  $rootUrl = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_GITEA_ROOT_URL" "http://127.0.0.1:3000/"
  try {
    $uri = [uri]$rootUrl
    if ($uri.Port -gt 0) {
      return [int]$uri.Port
    }
  } catch {}

  $portText = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_GITEA_HTTP_PORT" "3000"
  try {
    return [int]$portText
  } catch {
    return 3000
  }
}

function Start-MainComputerGiteaIfMissing([string]$RootPath, [object]$LaunchContext, [string]$PythonCommand) {
  $giteaPort = Get-MainComputerGiteaPort $LaunchContext
  $projectName = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_GITEA_COMPOSE_PROJECT" "main-computer-gitea"
  $composePath = Join-Path $RootPath "docker-compose.gitea.yml"

  if (Test-MainComputerTcpPortOpen -Port $giteaPort) {
    Write-Host ("Shared Gitea already present on port {0}; installer/start path will not recreate it." -f $giteaPort)
    return [ordered]@{
      ok = $true
      state = "already-present"
      installed = $false
      compose_project = $projectName
      compose_file = $composePath
      port = $giteaPort
    }
  }

  if ($NoDocker) {
    return [ordered]@{
      ok = $false
      state = "docker-disabled"
      installed = $false
      compose_project = $projectName
      compose_file = $composePath
      port = $giteaPort
      message = "Docker startup was disabled; shared Gitea cannot be prepared."
    }
  }

  if (-not (Test-Path -LiteralPath $composePath -PathType Leaf)) {
    return [ordered]@{
      ok = $false
      state = "missing-compose"
      installed = $false
      compose_project = $projectName
      compose_file = $composePath
      port = $giteaPort
      message = "docker-compose.gitea.yml is missing."
    }
  }

  try {
    $containerRuntime = Get-MainComputerContainerRuntime $RootPath $PythonCommand
  } catch {
    return [ordered]@{
      ok = $false
      state = "missing-container-runtime"
      installed = $false
      compose_project = $projectName
      compose_file = $composePath
      port = $giteaPort
      message = $_.Exception.Message
    }
  }

  $composeCommand = ConvertTo-MainComputerStringArray $containerRuntime.compose_command
  $containerIds = @(Invoke-MainComputerRuntimeCommand -Command $composeCommand -Arguments @("--project-name", $projectName, "-f", $composePath, "ps", "-a", "-q", "gitea") -CaptureOutput -SuppressErrors)
  $containerExists = ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace(($containerIds -join "").Trim()))

  if ($containerExists) {
    Write-Host ("Shared Gitea container already exists but is not reachable on port {0}; starting existing container without reinstalling." -f $giteaPort)
    $arguments = @("--project-name", $projectName, "-f", $composePath, "start", "gitea")
    $stateOnSuccess = "started-existing"
    $stateOnFailure = "start-existing-failed"
    $installed = $false
  } else {
    Write-Host ("Shared Gitea not found on this machine; installing machine-wide Gitea with docker-compose.gitea.yml.")
    $arguments = @("--project-name", $projectName, "-f", $composePath, "up", "-d", "gitea")
    $stateOnSuccess = "installed-missing"
    $stateOnFailure = "install-missing-failed"
    $installed = $true
  }

  Invoke-MainComputerRuntimeCommand -Command $composeCommand -Arguments $arguments
  $exitCode = $LASTEXITCODE
  return [ordered]@{
    ok = ($exitCode -eq 0)
    state = $(if ($exitCode -eq 0) { $stateOnSuccess } else { $stateOnFailure })
    installed = ($installed -and $exitCode -eq 0)
    container_exists = $containerExists
    compose_project = $projectName
    compose_file = $composePath
    port = $giteaPort
    command = @($composeCommand) + $arguments
    exit_code = $exitCode
  }
}

function Write-MainComputerGiteaWarning([object]$GiteaStart) {
  $state = ConvertTo-StringValue (Get-ObjectPropertyValue $GiteaStart "state" "unknown") "unknown"
  Write-Warning ("Shared Gitea preparation failed ({0}). Continuing Main Computer startup; Local Gitea publishing may be unavailable." -f $state)
  $message = ConvertTo-StringValue (Get-ObjectPropertyValue $GiteaStart "message" "") ""
  if (-not [string]::IsNullOrWhiteSpace($message)) {
    Write-Warning ("Shared Gitea error: {0}" -f $message)
  }
  $exitCode = Get-ObjectPropertyValue $GiteaStart "exit_code" $null
  if ($null -ne $exitCode) {
    Write-Warning ("Shared Gitea command exit code: {0}" -f $exitCode)
  }
}


function Invoke-MainComputerPythonTool {
  param(
    [Parameter(Mandatory = $true)][string]$PythonCommand,
    [Parameter(Mandatory = $true)][string]$RootPath,
    [Parameter(Mandatory = $true)][string[]]$Arguments,
    [int]$TimeoutSeconds = 240
  )

  $psi = [System.Diagnostics.ProcessStartInfo]::new()
  $psi.FileName = $PythonCommand
  $psi.Arguments = Join-CommandLine $Arguments
  $psi.WorkingDirectory = $RootPath
  $psi.UseShellExecute = $false
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true

  $process = [System.Diagnostics.Process]::new()
  $process.StartInfo = $psi
  [void]$process.Start()

  $stdoutTask = $process.StandardOutput.ReadToEndAsync()
  $stderrTask = $process.StandardError.ReadToEndAsync()

  if (-not $process.WaitForExit($TimeoutSeconds * 1000)) {
    try {
      $process.Kill()
    } catch {}
    try {
      $process.WaitForExit()
    } catch {}
    return [ordered]@{
      ok = $false
      state = "timeout"
      command = @($PythonCommand) + $Arguments
      exit_code = 124
      stdout = $stdoutTask.Result
      stderr = $stderrTask.Result
    }
  }

  return [ordered]@{
    ok = ($process.ExitCode -eq 0)
    state = $(if ($process.ExitCode -eq 0) { "completed" } else { "failed" })
    command = @($PythonCommand) + $Arguments
    exit_code = $process.ExitCode
    stdout = $stdoutTask.Result
    stderr = $stderrTask.Result
  }
}

function Write-MainComputerLocalPlatformWarning([object]$LocalPlatformStart) {
  $state = ConvertTo-StringValue (Get-ObjectPropertyValue $LocalPlatformStart "state" "unknown") "unknown"
  Write-Warning ("Local platform startup failed ({0}). Continuing Main Computer startup; local hub/blog website containers may be unavailable." -f $state)

  $site = ConvertTo-StringValue (Get-ObjectPropertyValue $LocalPlatformStart "site" "") ""
  $lane = ConvertTo-StringValue (Get-ObjectPropertyValue $LocalPlatformStart "lane" "") ""
  if (-not [string]::IsNullOrWhiteSpace($site)) {
    if (-not [string]::IsNullOrWhiteSpace($lane)) {
      Write-Warning ("Local platform target: {0} lane {1}" -f $site, $lane)
    } else {
      Write-Warning ("Local platform target: {0}" -f $site)
    }
  }

  $message = ConvertTo-StringValue (Get-ObjectPropertyValue $LocalPlatformStart "message" "") ""
  if (-not [string]::IsNullOrWhiteSpace($message)) {
    Write-Warning ("Local platform error: {0}" -f $message)
  }

  $results = @(Get-ObjectPropertyValue $LocalPlatformStart "results" @())
  if ($results.Count -gt 0) {
    $lastResult = $results[$results.Count - 1]
    $exitCode = Get-ObjectPropertyValue $lastResult "exit_code" $null
    if ($null -ne $exitCode) {
      Write-Warning ("Last local platform command exit code: {0}" -f $exitCode)
    }

    $detail = ConvertTo-StringValue (Get-ObjectPropertyValue $lastResult "stderr" "") ""
    if ([string]::IsNullOrWhiteSpace($detail)) {
      $detail = ConvertTo-StringValue (Get-ObjectPropertyValue $lastResult "stdout" "") ""
    }
    if (-not [string]::IsNullOrWhiteSpace($detail)) {
      $line = @($detail -split "(`r`n|`n|`r)" | Where-Object { -not [string]::IsNullOrWhiteSpace($_) } | Select-Object -First 1)
      if ($line.Count -gt 0) {
        Write-Warning ("Last local platform output: {0}" -f [string]$line[0])
      }
    }
  }
}

function Write-MainComputerDevHubWarning([object]$DevHubStart) {
  $state = ConvertTo-StringValue (Get-ObjectPropertyValue $DevHubStart "state" "unknown") "unknown"
  Write-Warning ("Dev Hub startup failed ({0}). Continuing Main Computer startup; Hub-dependent features may be unavailable." -f $state)

  $message = ConvertTo-StringValue (Get-ObjectPropertyValue $DevHubStart "message" "") ""
  if (-not [string]::IsNullOrWhiteSpace($message)) {
    Write-Warning ("Dev Hub error: {0}" -f $message)
  }

  $prerequisites = Get-ObjectPropertyValue $DevHubStart "prerequisites" $null
  if ($null -ne $prerequisites) {
    $prerequisiteState = ConvertTo-StringValue (Get-ObjectPropertyValue $prerequisites "state" "") ""
    if (-not [string]::IsNullOrWhiteSpace($prerequisiteState)) {
      Write-Warning ("Dev Hub prerequisite state: {0}" -f $prerequisiteState)
    }
  }
}

function Start-MainComputerLocalPlatform([string]$RootPath, [string]$PythonCommand) {
  if ($env:MAIN_COMPUTER_LOCAL_SERVER_ENABLED -ne "1") {
    return [ordered]@{
      ok = $true
      state = "disabled"
      compose_project = $env:MAIN_COMPUTER_LOCAL_PLATFORM_COMPOSE_PROJECT
      compose_file = $env:MAIN_COMPUTER_LOCAL_PLATFORM_GENERATED_COMPOSE_PATH
    }
  }

  $tool = Join-Path $RootPath "tools\local-platform\website-docker.py"
  if (-not (Test-Path -LiteralPath $tool -PathType Leaf)) {
    return [ordered]@{
      ok = $false
      state = "missing-tool"
      tool = $tool
      compose_project = $env:MAIN_COMPUTER_LOCAL_PLATFORM_COMPOSE_PROJECT
      compose_file = $env:MAIN_COMPUTER_LOCAL_PLATFORM_GENERATED_COMPOSE_PATH
    }
  }

  $results = @()

  foreach ($site in @("hub-site", "blog-site")) {
    $result = Invoke-MainComputerPythonTool `
      -PythonCommand $PythonCommand `
      -RootPath $RootPath `
      -Arguments @($tool, "install", $site, "--repo-root", $RootPath) `
      -TimeoutSeconds 120
    $results += $result
    if (-not $result.ok) {
      return [ordered]@{
        ok = $false
        state = "install-failed"
        site = $site
        compose_project = $env:MAIN_COMPUTER_LOCAL_PLATFORM_COMPOSE_PROJECT
        compose_file = $env:MAIN_COMPUTER_LOCAL_PLATFORM_GENERATED_COMPOSE_PATH
        results = $results
      }
    }
  }

  foreach ($target in @(
    @("hub-site", "local"),
    @("blog-site", "local"),
    @("hub-site", "dev"),
    @("blog-site", "dev")
  )) {
    $result = Invoke-MainComputerPythonTool `
      -PythonCommand $PythonCommand `
      -RootPath $RootPath `
      -Arguments @($tool, "publish", $target[0], "--lane", $target[1], "--repo-root", $RootPath, "--timeout", "180", "--no-verify") `
      -TimeoutSeconds 240
    $results += $result
    if (-not $result.ok) {
      return [ordered]@{
        ok = $false
        state = "publish-failed"
        site = $target[0]
        lane = $target[1]
        compose_project = $env:MAIN_COMPUTER_LOCAL_PLATFORM_COMPOSE_PROJECT
        compose_file = $env:MAIN_COMPUTER_LOCAL_PLATFORM_GENERATED_COMPOSE_PATH
        results = $results
      }
    }
  }

  return [ordered]@{
    ok = $true
    state = "ready"
    compose_project = $env:MAIN_COMPUTER_LOCAL_PLATFORM_COMPOSE_PROJECT
    compose_file = $env:MAIN_COMPUTER_LOCAL_PLATFORM_GENERATED_COMPOSE_PATH
    results = $results
  }
}

function ConvertTo-MainComputerChainIdHex([string]$ChainId) {
  $text = ConvertTo-StringValue $ChainId ""
  if ([string]::IsNullOrWhiteSpace($text)) {
    return ""
  }

  $trimmed = $text.Trim()
  if ($trimmed.StartsWith("0x", [System.StringComparison]::OrdinalIgnoreCase)) {
    return $trimmed.ToLowerInvariant()
  }

  try {
    return ("0x" + [Convert]::ToString([int64]$trimmed, 16)).ToLowerInvariant()
  } catch {
    return $trimmed.ToLowerInvariant()
  }
}

function Test-MainComputerDevChainRpc([string]$RpcUrl, [string]$ExpectedChainId) {
  $expectedHex = ConvertTo-MainComputerChainIdHex $ExpectedChainId
  if ([string]::IsNullOrWhiteSpace($RpcUrl)) {
    return [ordered]@{
      ok = $false
      state = "missing-rpc-url"
      rpc_url = $RpcUrl
      expected_chain_id = $ExpectedChainId
      expected_chain_id_hex = $expectedHex
    }
  }

  $body = @{
    jsonrpc = "2.0"
    id = 1
    method = "eth_chainId"
    params = @()
  } | ConvertTo-Json -Compress

  try {
    $response = Invoke-RestMethod `
      -Method Post `
      -Uri $RpcUrl `
      -ContentType "application/json" `
      -Body $body `
      -TimeoutSec 5
  } catch {
    return [ordered]@{
      ok = $false
      state = "unreachable"
      rpc_url = $RpcUrl
      expected_chain_id = $ExpectedChainId
      expected_chain_id_hex = $expectedHex
      message = $_.Exception.Message
    }
  }

  $actualHex = ConvertTo-StringValue (Get-ObjectPropertyValue $response "result" "") ""
  $actualHex = $actualHex.Trim().ToLowerInvariant()

  if ([string]::IsNullOrWhiteSpace($actualHex)) {
    return [ordered]@{
      ok = $false
      state = "missing-chain-id"
      rpc_url = $RpcUrl
      expected_chain_id = $ExpectedChainId
      expected_chain_id_hex = $expectedHex
      actual_chain_id_hex = $actualHex
    }
  }

  return [ordered]@{
    ok = ($actualHex -eq $expectedHex)
    state = $(if ($actualHex -eq $expectedHex) { "healthy" } else { "wrong-chain-id" })
    rpc_url = $RpcUrl
    expected_chain_id = $ExpectedChainId
    expected_chain_id_hex = $expectedHex
    actual_chain_id_hex = $actualHex
  }
}

function Wait-MainComputerDevChainRpc([string]$RpcUrl, [string]$ExpectedChainId, [int]$TimeoutSeconds = 120) {
  $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
  $last = $null

  do {
    $last = Test-MainComputerDevChainRpc $RpcUrl $ExpectedChainId
    if ($last.ok) {
      return $last
    }
    Start-Sleep -Milliseconds 500
  } while ((Get-Date) -lt $deadline)

  return [ordered]@{
    ok = $false
    state = "timeout"
    rpc_url = $RpcUrl
    expected_chain_id = $ExpectedChainId
    last_health_check = $last
  }
}

function Get-MainComputerDevHubStartTimeoutSeconds([object]$LaunchContext, [string]$HubKind) {
  $defaultTimeout = $(if ($HubKind -eq "exp-fdb") { "180" } else { "30" })
  $raw = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_DEV_HUB_START_TIMEOUT_SECONDS" $defaultTimeout
  try {
    $value = [int]$raw
    if ($value -gt 0) {
      return $value
    }
  } catch {}
  return [int]$defaultTimeout
}

function Get-MainComputerFdbClusterEndpoint([string]$ClusterFile) {
  if ([string]::IsNullOrWhiteSpace($ClusterFile) -or -not (Test-Path -LiteralPath $ClusterFile -PathType Leaf)) {
    return [ordered]@{
      ok = $false
      state = "missing-cluster-file"
      cluster_file = $ClusterFile
    }
  }

  $text = ""
  try {
    $text = (Get-Content -LiteralPath $ClusterFile -Raw).Trim()
  } catch {
    return [ordered]@{
      ok = $false
      state = "read-cluster-file-failed"
      cluster_file = $ClusterFile
      message = $_.Exception.Message
    }
  }

  $match = [regex]::Match($text, "([A-Za-z0-9_.-]+):([A-Za-z0-9_.-]+)@([^:,\s]+):([0-9]+)")
  if (-not $match.Success) {
    return [ordered]@{
      ok = $false
      state = "malformed-cluster-file"
      cluster_file = $ClusterFile
      content = $text
    }
  }

  return [ordered]@{
    ok = $true
    state = "parsed"
    cluster_file = $ClusterFile
    host = [string]$match.Groups[3].Value
    port = [int]$match.Groups[4].Value
  }
}

function Test-MainComputerFdbClusterReady([string]$ClusterFile) {
  $endpoint = Get-MainComputerFdbClusterEndpoint $ClusterFile
  if (-not $endpoint.ok) {
    return $endpoint
  }

  if (-not (Test-MainComputerTcpPortOpen -Port ([int]$endpoint.port))) {
    return [ordered]@{
      ok = $false
      state = "fdb-port-unreachable"
      cluster_file = $ClusterFile
      host = $endpoint.host
      port = $endpoint.port
      message = "FoundationDB coordinator port is not reachable yet; the resident executor service should start or reuse the default Docker/FDB container after Docker is ready."
    }
  }

  return [ordered]@{
    ok = $true
    state = "ready"
    cluster_file = $ClusterFile
    host = $endpoint.host
    port = $endpoint.port
  }
}

function Wait-MainComputerFdbClusterReady([string]$ClusterFile, [int]$TimeoutSeconds = 120) {
  $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
  $last = $null

  do {
    $last = Test-MainComputerFdbClusterReady $ClusterFile
    if ($last.ok) {
      return $last
    }
    Start-Sleep -Milliseconds 500
  } while ((Get-Date) -lt $deadline)

  return [ordered]@{
    ok = $false
    state = "timeout"
    cluster_file = $ClusterFile
    last_health_check = $last
    message = "FoundationDB did not become ready before timeout; the resident executor service should bootstrap the default Docker/FDB container after Docker is ready."
  }
}

function Test-MainComputerExpFdbHubPrerequisites(
  [string]$RootPath,
  [object]$LaunchContext,
  [object]$Endpoint,
  [string]$TopologyPath,
  [string]$ClusterFile,
  [string]$DevChainDeploymentPath,
  [string]$ContractsPath,
  [string]$BridgeBackend,
  [int]$TimeoutSeconds
) {
  if (-not (Test-Path -LiteralPath $TopologyPath -PathType Leaf)) {
    return [ordered]@{
      ok = $false
      state = "missing-topology"
      topology = $TopologyPath
      message = "The exp/FDB Hub dev topology must exist before the dev Hub can start."
    }
  }

  Write-Host ("Checking dev Hub prerequisite: FoundationDB cluster file {0}; waiting up to {1}s." -f $ClusterFile, $TimeoutSeconds)
  $fdb = Wait-MainComputerFdbClusterReady $ClusterFile $TimeoutSeconds
  if (-not $fdb.ok) {
    return [ordered]@{
      ok = $false
      state = "foundationdb-not-ready"
      fdb = $fdb
      message = "FoundationDB is not ready; run start.bat first or wait for the resident executor service to bootstrap Docker/FDB, then run dev-hub-start.bat again."
    }
  }

  $backend = ([string]$BridgeBackend).Trim().ToLowerInvariant()
  if ($backend -in @("dev-chain", "credit-bridge-contract")) {
    Write-Host ("Checking dev Hub prerequisite: dev-chain deployment manifest {0}." -f $DevChainDeploymentPath)
    if (-not (Test-Path -LiteralPath $DevChainDeploymentPath -PathType Leaf)) {
      return [ordered]@{
        ok = $false
        state = "missing-dev-chain-deployment"
        dev_chain_deployment_path = $DevChainDeploymentPath
        message = "The dev-chain deployment manifest must exist before the exp/FDB Hub starts; run start.bat first so the resident blockchain service can prepare it."
      }
    }

    Write-Host ("Checking dev Hub prerequisite: dev-chain RPC {0} chainId={1}; waiting up to {2}s." -f ([string]$Endpoint.chain_rpc_url), ([string]$Endpoint.chain_id), $TimeoutSeconds)
    $chain = Wait-MainComputerDevChainRpc ([string]$Endpoint.chain_rpc_url) ([string]$Endpoint.chain_id) $TimeoutSeconds
    if (-not $chain.ok) {
      return [ordered]@{
        ok = $false
        state = "dev-chain-not-ready"
        rpc_url = [string]$Endpoint.chain_rpc_url
        expected_chain_id = [string]$Endpoint.chain_id
        health_check = $chain
        message = "The dev-chain RPC is not healthy yet; run start.bat first or wait for the resident blockchain service to prepare it, then run dev-hub-start.bat again."
      }
    }
  }

  return [ordered]@{
    ok = $true
    state = "ready"
    topology = $TopologyPath
    fdb = $fdb
    dev_chain_deployment_path = $DevChainDeploymentPath
    contracts_path = $ContractsPath
  }
}


function Test-MainComputerDisabledFlag([string]$Value) {
  $text = ConvertTo-StringValue $Value ""
  if ([string]::IsNullOrWhiteSpace($text)) {
    return $false
  }

  return @("0", "false", "no", "off", "disabled") -contains $text.Trim().ToLowerInvariant()
}

function Invoke-MainComputerDevChainResetNoDeploy([string]$RootPath, [object]$LaunchContext, [string]$PythonCommand) {
  $tool = Join-Path $RootPath "tools\dev-chain-reset.py"
  if (-not (Test-Path -LiteralPath $tool -PathType Leaf)) {
    return [ordered]@{
      ok = $false
      state = "missing-tool"
      tool = $tool
      command = @($PythonCommand, $tool)
    }
  }

  $runId = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_DEV_CHAIN_RUN_ID" "test-machine-dev"
  $environment = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_DEV_CHAIN_ENVIRONMENT" "dev"
  $portStrategy = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_DEV_CHAIN_PORT_STRATEGY" "replace-project"
  $waitTimeout = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_DEV_CHAIN_WAIT_TIMEOUT_S" "30"

  $arguments = @(
    $tool,
    "--yes",
    "--run-id", $runId,
    "--environment", $environment,
    "--no-deploy",
    "--port-strategy", $portStrategy,
    "--wait-timeout-s", $waitTimeout
  )

  return Invoke-MainComputerPythonTool `
    -PythonCommand $PythonCommand `
    -RootPath $RootPath `
    -Arguments $arguments `
    -TimeoutSeconds 180
}

function Start-MainComputerDevChainIfNeeded([string]$RootPath, [object]$LaunchContext, [string]$PythonCommand) {
  $treeKind = ConvertTo-StringValue (Get-ObjectPropertyValue $LaunchContext "tree_kind" "source") "source"
  if ($treeKind -ne "source") {
    return [ordered]@{
      ok = $true
      state = "skipped-non-source-tree"
      tree_kind = $treeKind
    }
  }

  $autoStart = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_DEV_CHAIN_AUTO_START" "1"
  if (Test-MainComputerDisabledFlag $autoStart) {
    return [ordered]@{
      ok = $true
      state = "disabled"
      setting = "MAIN_COMPUTER_DEV_CHAIN_AUTO_START"
      value = $autoStart
    }
  }

  $rpcUrl = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_ENERGY_CHAIN_RPC_URL" "http://127.0.0.1:18545"
  $expectedChainId = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_ENERGY_CHAIN_ID" "42424242"

  $probe = Test-MainComputerDevChainRpc $rpcUrl $expectedChainId
  if ($probe.ok) {
    Write-Host ("Dev chain RPC is already healthy at {0} chainId={1}; start path will not reset it." -f $rpcUrl, $probe.actual_chain_id_hex)
    return [ordered]@{
      ok = $true
      state = "already-running"
      rpc_url = $rpcUrl
      expected_chain_id = $expectedChainId
      health_check = $probe
    }
  }

  Write-Host ("Dev chain RPC health check failed ({0}); startup will continue and blockchain service will retry dev-chain reset after executor Docker readiness." -f $probe.state)
  return [ordered]@{
    ok = $true
    state = "deferred-to-blockchain-service"
    rpc_url = $rpcUrl
    expected_chain_id = $expectedChainId
    health_check = $probe
    retry_owner = "main_computer.blockchain_service"
    message = "Dev-chain reset is handled by the resident blockchain service so transient Docker startup does not break Main Computer startup."
  }
}


function Resolve-MainComputerRepoPath([string]$RootPath, [string]$Value) {
  $text = ConvertTo-StringValue $Value ""
  if ([string]::IsNullOrWhiteSpace($text)) {
    return ""
  }
  if ([System.IO.Path]::IsPathRooted($text)) {
    return $text
  }
  return Join-Path $RootPath $text
}

function New-MainComputerDevHubEndpointFromUrl(
  [string]$HubUrl,
  [string]$HubId,
  [string]$Network,
  [string]$ChainRpcUrl,
  [string]$ChainId,
  [string]$ClusterId = ""
) {
  $hubBindHost = "127.0.0.1"
  $hubBindPort = 8871
  $cleanUrl = ConvertTo-StringValue $HubUrl ""

  try {
    $uri = [uri]$cleanUrl
    if (-not [string]::IsNullOrWhiteSpace($uri.Host)) {
      $hubBindHost = $uri.Host
    }
    if ($uri.Port -gt 0) {
      $hubBindPort = [int]$uri.Port
    }
  } catch {}

  if ([string]::IsNullOrWhiteSpace($cleanUrl)) {
    $cleanUrl = ("http://{0}:{1}" -f $hubBindHost, $hubBindPort)
  }

  return [ordered]@{
    hub_id = $HubId
    hub_url = $cleanUrl
    status_url = ($cleanUrl.TrimEnd([char[]]"/") + "/health")
    identity_url = ($cleanUrl.TrimEnd([char[]]"/") + "/api/hub/v1/hub-identity")
    cluster_id = $ClusterId
    host = $hubBindHost
    port = $hubBindPort
    network = $Network
    chain_rpc_url = $ChainRpcUrl
    chain_id = $ChainId
  }
}

function Resolve-MainComputerDevHubEndpoints([string]$RootPath, [object]$LaunchContext) {
  $network = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_NETWORK" "dev"
  $chainRpcUrl = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_ENERGY_CHAIN_RPC_URL" "http://127.0.0.1:18545"
  $chainId = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_ENERGY_CHAIN_ID" "42424242"
  $topologyMode = (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_DEV_HUB_TOPOLOGY_MODE" "cluster").Trim().ToLowerInvariant()
  if ([string]::IsNullOrWhiteSpace($topologyMode)) {
    $topologyMode = "cluster"
  }

  $topologyPath = Resolve-MainComputerRepoPath `
    $RootPath `
    (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_TOPOLOGY" "deploy\hub-topology\dev-topology.json")

  if ($topologyMode -ne "single" -and -not [string]::IsNullOrWhiteSpace($topologyPath) -and (Test-Path -LiteralPath $topologyPath -PathType Leaf)) {
    $topology = Read-JsonFile $topologyPath
    if ($null -ne $topology -and $null -ne $topology.hubs) {
      $topologyNetwork = Get-ObjectPropertyValue $topology "network" $null
      if ($null -ne $topologyNetwork) {
        $network = ConvertTo-StringValue (Get-ObjectPropertyValue $topologyNetwork "network_key" $network) $network
        $chainRpcUrl = ConvertTo-StringValue (Get-ObjectPropertyValue $topologyNetwork "chain_rpc_url" $chainRpcUrl) $chainRpcUrl
        $chainId = ConvertTo-StringValue (Get-ObjectPropertyValue $topologyNetwork "chain_id" $chainId) $chainId
      }

      $endpoints = @()
      foreach ($hub in @($topology.hubs)) {
        $hubId = ConvertTo-StringValue (Get-ObjectPropertyValue $hub "hub_id" "") ""
        $hubUrl = ConvertTo-StringValue (Get-ObjectPropertyValue $hub "hub_url" (Get-ObjectPropertyValue $hub "public_url" "")) ""
        if ([string]::IsNullOrWhiteSpace($hubId) -or [string]::IsNullOrWhiteSpace($hubUrl)) {
          continue
        }
        $endpoints += New-MainComputerDevHubEndpointFromUrl $hubUrl $hubId $network $chainRpcUrl $chainId ([string]$topology.cluster_id)
      }
      if ($endpoints.Count -gt 0) {
        return @($endpoints)
      }
    }
  }

  $hubUrl = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_URL" "http://127.0.0.1:8871"
  $hubBindHost = "127.0.0.1"
  $hubBindPort = 8871

  try {
    $uri = [uri]$hubUrl
    if (-not [string]::IsNullOrWhiteSpace($uri.Host)) {
      $hubBindHost = $uri.Host
    }
    if ($uri.Port -gt 0) {
      $hubBindPort = [int]$uri.Port
    }
  } catch {}

  $hubBindHost = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_BIND_HOST" (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_HOST" $hubBindHost)
  $hubPortText = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_BIND_PORT" (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_PORT" ([string]$hubBindPort))
  try {
    $hubBindPort = [int]$hubPortText
  } catch {
    $hubBindPort = 8871
  }

  $hubUrl = ("http://{0}:{1}" -f $hubBindHost, $hubBindPort)
  $hubId = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_ID" "dev-hub1"

  return @((New-MainComputerDevHubEndpointFromUrl $hubUrl $hubId $network $chainRpcUrl $chainId))
}

function Resolve-MainComputerDevHubEndpoint([string]$RootPath, [object]$LaunchContext) {
  $endpoints = @(Resolve-MainComputerDevHubEndpoints $RootPath $LaunchContext)
  if ($endpoints.Count -eq 0) {
    return New-MainComputerDevHubEndpointFromUrl "http://127.0.0.1:8871" "dev-hub1" "dev" "http://127.0.0.1:18545" "42424242"
  }
  return $endpoints[0]
}

function Test-MainComputerDevHubStatus([string]$StatusUrl, [int]$TimeoutSeconds = 5) {
  try {
    $response = Invoke-RestMethod -Method Get -Uri $StatusUrl -TimeoutSec $TimeoutSeconds
    $ok = (Get-ObjectPropertyValue $response "ok" $false) -eq $true
    return [ordered]@{
      ok = $ok
      state = $(if ($ok) { "healthy" } else { "not-ok" })
      status_url = $StatusUrl
      response = $response
    }
  } catch {
    $httpStatus = $null
    try { $httpStatus = [int]$_.Exception.Response.StatusCode } catch {}
    return [ordered]@{
      ok = $false
      state = $(if ($httpStatus -eq 404) { "protocol-mismatch" } else { "unreachable" })
      status_url = $StatusUrl
      http_status = $httpStatus
      message = $_.Exception.Message
    }
  }
}

function Wait-MainComputerDevHubEndpointsStatus([object[]]$Endpoints, [int]$TimeoutSeconds = 30, [object]$Process = $null) {
  # One monotonic budget for the whole topology, not one timeout per port.
  $clock = [System.Diagnostics.Stopwatch]::StartNew()
  $checks = @()
  $lastReport = ""
  $lastReportAt = -10.0
  do {
    if ($null -ne $Process -and $Process.HasExited) {
      return [ordered]@{ ok = $false; state = "process-exited"; exit_code = $Process.ExitCode; checks = $checks }
    }
    $checks = @()
    foreach ($endpoint in @($Endpoints)) {
      if ($null -ne $Process -and $Process.HasExited) {
        return [ordered]@{ ok = $false; state = "process-exited"; exit_code = $Process.ExitCode; checks = $checks }
      }
      $remaining = $TimeoutSeconds - $clock.Elapsed.TotalSeconds
      if ($remaining -lt 1) { break }
      $requestTimeout = [int][Math]::Min(5, [Math]::Floor($remaining))
      $health = Test-MainComputerDevHubStatus ([string]$endpoint.status_url) $requestTimeout
      $identity = $null
      if ($health.ok) {
        $remaining = $TimeoutSeconds - $clock.Elapsed.TotalSeconds
        if ($remaining -lt 1) { break }
        $identity = Test-MainComputerDevHubStatus ([string]$endpoint.identity_url) ([int][Math]::Min(5, [Math]::Floor($remaining)))
        if ($identity.ok) {
          $body = $identity.response
          $network = Get-ObjectPropertyValue $body "network" $null
          $cluster = [string](Get-ObjectPropertyValue $body "cluster_id" "")
          $valid = (
            [string](Get-ObjectPropertyValue $body "service" "") -eq "main_computer.exp_fdb_hub" -and
            [string](Get-ObjectPropertyValue $health.response "service" "") -eq "main_computer.exp_fdb_hub" -and
            [string](Get-ObjectPropertyValue $body "hub_id" "") -eq [string]$endpoint.hub_id -and
            [string](Get-ObjectPropertyValue $health.response "hub_id" "") -eq [string]$endpoint.hub_id -and
            [string](Get-ObjectPropertyValue $network "network_key" "") -eq [string]$endpoint.network -and
            [string](Get-ObjectPropertyValue $network "chain_id" "") -eq [string]$endpoint.chain_id -and
            -not [string]::IsNullOrWhiteSpace($cluster) -and
            $cluster -eq [string](Get-ObjectPropertyValue $health.response "cluster_id" "") -and
            ([string]::IsNullOrWhiteSpace([string]$endpoint.cluster_id) -or $cluster -eq [string]$endpoint.cluster_id)
          )
          if (-not $valid) {
            $identity.ok = $false
            $identity.state = "identity-mismatch"
          }
        }
      }
      $check = [ordered]@{
        hub_id = [string]$endpoint.hub_id
        hub_url = [string]$endpoint.hub_url
        status_url = [string]$endpoint.status_url
        health_check = $health
        identity_check = $identity
        ok = [bool]($health.ok -and $null -ne $identity -and $identity.ok)
      }
      $checks += $check
      if ($health.state -eq "protocol-mismatch" -or ($null -ne $identity -and $identity.state -in @("protocol-mismatch", "identity-mismatch"))) {
        Write-Host ("Dev Hub readiness contract refused: {0}; health={1}; identity={2}" -f $endpoint.hub_url, $health.state, $identity.state)
        return [ordered]@{ ok = $false; state = "readiness-contract-mismatch"; checks = $checks }
      }
    }
    if ($null -ne $Process -and $Process.HasExited) {
      return [ordered]@{ ok = $false; state = "process-exited"; exit_code = $Process.ExitCode; checks = $checks }
    }
    if ($checks.Count -eq $Endpoints.Count -and $checks.Count -gt 0 -and @($checks | Where-Object { -not $_.ok }).Count -eq 0) {
      return [ordered]@{ ok = $true; state = "healthy"; checks = $checks }
    }
    $report = (@($checks | ForEach-Object { "{0}={1}/{2}" -f $_.hub_id, $_.health_check.state, $_.identity_check.state }) -join ", ")
    if ($report -ne $lastReport -or $clock.Elapsed.TotalSeconds - $lastReportAt -ge 10) {
      Write-Host ("Dev Hub pending ({0:N1}s/{1}s): {2}" -f $clock.Elapsed.TotalSeconds, $TimeoutSeconds, $report)
      $lastReport = $report
      $lastReportAt = $clock.Elapsed.TotalSeconds
    }
    if ($clock.Elapsed.TotalSeconds -ge ($TimeoutSeconds - 1)) { break }
    Start-Sleep -Milliseconds 500
  } while ($clock.Elapsed.TotalSeconds -lt $TimeoutSeconds)
  return [ordered]@{ ok = $false; state = "timeout"; checks = $checks }
}


function Stop-MainComputerDevHubForRestart([string]$RootPath, [object]$LaunchContext) {
  $endpoints = @(Resolve-MainComputerDevHubEndpoints $RootPath $LaunchContext)
  if ($endpoints.Count -eq 0) {
    $endpoints = @((Resolve-MainComputerDevHubEndpoint $RootPath $LaunchContext))
  }
  $entryEndpoint = $endpoints[0]
  $pidPath = Get-DevHubPidPath $RootPath
  $candidates = @{}

  Add-PidCandidate $candidates (Get-PidFromFile $pidPath) "dev-hub" $pidPath 15 $true

  $ports = @()
  foreach ($endpoint in @($endpoints)) {
    try {
      $port = [int]$endpoint.port
      if ($port -gt 0 -and $ports -notcontains $port) {
        $ports += $port
      }
    } catch {}
  }

  $portText = ($ports | ForEach-Object { [string]$_ }) -join ","
  Write-Host ("Scanning for existing dev Hub listeners on ports {0}." -f $portText)
  foreach ($row in @(Get-NetstatListenRows -Ports $ports)) {
    $processId = [int]$row.OwningProcess
    if ($processId -le 0 -or $processId -eq $PID) {
      continue
    }

    $commandLine = Get-ProcessCommandLine $processId
    $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
    $processName = ""
    if ($null -ne $process) {
      $processName = [string]$process.ProcessName
    }

    if ((Test-MainComputerServiceCommandLine $commandLine $RootPath) -or ([string]::IsNullOrWhiteSpace($commandLine) -and $processName -like "python*")) {
      Add-PidCandidate $candidates $processId "dev-hub-port-listener" ("listener on dev Hub topology port " + [string]$row.LocalPort) 15 $true
    }
  }

  $results = @()
  $candidateList = @($candidates.Values | Sort-Object -Property @{ Expression = { [int]$_['order'] } }, @{ Expression = { [int]$_['pid'] } })
  if ($candidateList.Count -eq 0) {
    Write-Host "No existing dev Hub process was found."
  } else {
    Write-Host ("Stopping {0} existing dev Hub process candidate(s)." -f $candidateList.Count)
  }
  foreach ($candidate in $candidateList) {
    Write-Host ("Stopping dev Hub candidate PID {0} ({1})." -f ([int]$candidate.pid), ([string]$candidate.role))
    $results += Stop-OnePid $candidate $RootPath
  }

  try {
    if (Test-Path -LiteralPath $pidPath -PathType Leaf) {
      Remove-Item -LiteralPath $pidPath -Force
    }
  } catch {
    Write-Warning "Could not remove dev Hub PID file ${pidPath}: $($_.Exception.Message)"
  }

  return [ordered]@{
    endpoint = $entryEndpoint
    endpoints = $endpoints
    ports = $ports
    pid_file = $pidPath
    process_results = $results
  }
}


function Start-MainComputerDevHubFresh([string]$RootPath, [object]$LaunchContext, [string]$PythonCommand) {
  $treeKind = ConvertTo-StringValue (Get-ObjectPropertyValue $LaunchContext "tree_kind" "source") "source"
  if ($treeKind -ne "source") {
    return [ordered]@{
      ok = $true
      state = "skipped-non-source-tree"
      tree_kind = $treeKind
    }
  }

  $autoStart = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_DEV_HUB_AUTO_START" "1"
  if (Test-MainComputerDisabledFlag $autoStart) {
    return [ordered]@{
      ok = $true
      state = "disabled"
      setting = "MAIN_COMPUTER_DEV_HUB_AUTO_START"
      value = $autoStart
    }
  }

  $endpoints = @(Resolve-MainComputerDevHubEndpoints $RootPath $LaunchContext)
  if ($endpoints.Count -eq 0) {
    $endpoints = @((Resolve-MainComputerDevHubEndpoint $RootPath $LaunchContext))
  }
  $endpoint = $endpoints[0]

  # P3: check the explicit Dev-Test Hub boundary BEFORE replacing any listener,
  # changing runtime state, or starting a child. Never fall back to the registry's
  # production default (mainnet) when local topology or environment is wrong.
  $hubKind = (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_DEV_HUB_KIND" "exp-fdb").Trim().ToLowerInvariant()
  if ([string]::IsNullOrWhiteSpace($hubKind)) { $hubKind = "exp-fdb" }
  if ($hubKind -ne "exp-fdb") {
    throw "Dev-Test Hub startup requires exp-fdb; got '$hubKind'. The legacy Hub has no canonical readiness contract."
  }
  $requestedNetwork = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_NETWORK" "dev"
  $topologyMode = (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_DEV_HUB_TOPOLOGY_MODE" "cluster").Trim().ToLowerInvariant()
  if ($topologyMode -notin @("cluster", "single")) {
    throw "Dev-Test Hub topology mode must be cluster or single."
  }
  $preflightArgs = @(
    "-m", "main_computer.dev_test_hub", "preflight",
    "--network", [string]$endpoint.network,
    "--network-kind", [string]$endpoint.network,
    "--requested-network", [string]$requestedNetwork,
    "--chain-rpc-url", [string]$endpoint.chain_rpc_url,
    "--chain-id", [string]$endpoint.chain_id,
    "--host", [string]$endpoint.host
  )
  foreach ($item in @($endpoints)) {
    $preflightArgs += @("--hub-url", [string]$item.hub_url)
  }
  if ($topologyMode -eq "cluster") {
    $preflightTopologyPath = Resolve-MainComputerRepoPath `
      $RootPath `
      (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_TOPOLOGY" "deploy\hub-topology\dev-topology.json")
    if (-not (Test-Path -LiteralPath $preflightTopologyPath -PathType Leaf)) {
      throw "Dev-Test Hub cluster topology is missing: $preflightTopologyPath"
    }
    $preflightArgs += @("--topology", [string]$preflightTopologyPath)
  }
  $preflightOutput = & $PythonCommand @preflightArgs 2>&1
  if ($LASTEXITCODE -ne 0) {
    throw ("Dev-Test Hub isolation preflight refused startup: " + (($preflightOutput | Out-String).Trim()))
  }
  Write-Host "Dev-Test Hub network/loopback preflight passed."
  $hubPorts = @()
  foreach ($item in @($endpoints)) {
    try {
      $port = [int]$item.port
      if ($port -gt 0 -and $hubPorts -notcontains $port) {
        $hubPorts += $port
      }
    } catch {}
  }
  if ($hubPorts.Count -eq 0) {
    $hubPorts = @([int]$endpoint.port)
  }
  $hubPortsText = ($hubPorts | ForEach-Object { [string]$_ }) -join ","

  $hubRuntime = Join-Path $RootPath ("runtime\hub\" + [string]$endpoint.network)
  $runtimeEnvFile = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_RUNTIME_ENV_FILE" (Join-Path $hubRuntime "hub-runtime.env")
  $runtimeEnvEnsure = Ensure-MainComputerRuntimeEnvFile $runtimeEnvFile
  if ($runtimeEnvEnsure.created) {
    Write-Host ("Created default dev Hub runtime env file at {0}." -f ([string]$runtimeEnvFile))
  }
  $runtimeEnvStatus = Merge-MainComputerRuntimeEnvFile $LaunchContext $runtimeEnvFile
  $runtimeEnvStatus["created"] = [bool]$runtimeEnvEnsure.created
  $runtimeEnvStatus["exists"] = [bool]$runtimeEnvEnsure.exists
  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_HUB_RUNTIME_ENV_FILE", [string]$runtimeEnvFile, "Process")

  $pidPath = Get-DevHubPidPath $RootPath
  Write-Host ("Resetting dev Hub topology on start path at {0}; any previous dev Hub process on ports {1} will be stopped first." -f $endpoint.hub_url, $hubPortsText)
  $stopResult = Stop-MainComputerDevHubForRestart $RootPath $LaunchContext
  Write-Host "Previous dev Hub stop check completed."

  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_HUB_ALLOW_INSECURE_DEV_NETWORK", "1", "Process")
  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_HUB_NETWORK", [string]$endpoint.network, "Process")
  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_HUB_URL", [string]$endpoint.hub_url, "Process")
  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_HUB_ENTRY_URLS", (($endpoints | ForEach-Object { [string]$_.hub_url }) -join ","), "Process")
  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_ENERGY_CHAIN_RPC_URL", [string]$endpoint.chain_rpc_url, "Process")
  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_ENERGY_CHAIN_ID", [string]$endpoint.chain_id, "Process")
  $smokeBridgeSetting = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_ENABLE_SMOKE_BRIDGE" "1"
  $missingBridgeSignerSetting = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_ALLOW_MISSING_BRIDGE_SIGNER" "0"
  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_DEV_HUB_KIND", $hubKind, "Process")
  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_HUB_ENABLE_SMOKE_BRIDGE", $smokeBridgeSetting, "Process")
  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_HUB_ALLOW_MISSING_BRIDGE_SIGNER", $missingBridgeSignerSetting, "Process")
  $bridgeBackend = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_BRIDGE_BACKEND" "dev-chain"
  if ([string]::IsNullOrWhiteSpace($bridgeBackend)) {
    $bridgeBackend = "dev-chain"
  }
  $devChainDeploymentPath = Get-LaunchEnvironmentValue `
    $LaunchContext `
    "MAIN_COMPUTER_HUB_DEV_CHAIN_DEPLOYMENT_PATH" `
    (Join-Path $RootPath ("runtime\deployments\" + [string]$endpoint.network + "\latest.json"))
  $contractsPath = Get-LaunchEnvironmentValue `
    $LaunchContext `
    "MAIN_COMPUTER_HUB_CONTRACTS_PATH" `
    (Join-Path $RootPath ("main_computer\config\" + [string]$endpoint.network + "_contracts.json"))
  $clusterFile = Get-LaunchEnvironmentValue `
    $LaunchContext `
    "MAIN_COMPUTER_HUB_FDB_CLUSTER_FILE" `
    (Join-Path $RootPath ".foundationdb\docker.cluster")
  $topologyPath = Resolve-MainComputerRepoPath `
    $RootPath `
    (Get-LaunchEnvironmentValue `
      $LaunchContext `
      "MAIN_COMPUTER_HUB_TOPOLOGY" `
      (Join-Path $RootPath "deploy\hub-topology\dev-topology.json"))
  $hubId = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_ID" "dev-hub1"
  $hubStartTimeoutSeconds = Get-MainComputerDevHubStartTimeoutSeconds $LaunchContext $hubKind

  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_HUB_BRIDGE_BACKEND", [string]$bridgeBackend, "Process")
  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_HUB_DEV_CHAIN_DEPLOYMENT_PATH", [string]$devChainDeploymentPath, "Process")
  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_HUB_CONTRACTS_PATH", [string]$contractsPath, "Process")
  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_HUB_TOPOLOGY", [string]$topologyPath, "Process")
  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_HUB_ID", [string]$hubId, "Process")
  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_HUB_FDB_CLUSTER_FILE", [string]$clusterFile, "Process")
  [Environment]::SetEnvironmentVariable("MAIN_COMPUTER_DEV_HUB_START_TIMEOUT_SECONDS", ([string]$hubStartTimeoutSeconds), "Process")

  if ($hubKind -eq "exp-fdb") {
    $prerequisites = Test-MainComputerExpFdbHubPrerequisites `
      $RootPath `
      $LaunchContext `
      $endpoint `
      ([string]$topologyPath) `
      ([string]$clusterFile) `
      ([string]$devChainDeploymentPath) `
      ([string]$contractsPath) `
      ([string]$bridgeBackend) `
      ([int]$hubStartTimeoutSeconds)
    if (-not $prerequisites.ok) {
      return [ordered]@{
        ok = $false
        state = "dependency-not-ready"
        endpoint = $endpoint
        endpoints = $endpoints
        ports = $hubPorts
        prerequisites = $prerequisites
        message = $prerequisites.message
      }
    }
  }

  $hubRuntime = Join-Path $RootPath ("runtime\hub\" + [string]$endpoint.network)
  Ensure-Directory $hubRuntime
  $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
  $stdout = Join-Path $hubRuntime ("dev-hub-topology-" + $stamp + ".stdout.log")
  $stderr = Join-Path $hubRuntime ("dev-hub-topology-" + $stamp + ".stderr.log")

    $arguments = @(
      "-u", "exp-fdb-hub.py",
      "--runtime-env-file", [string]$runtimeEnvFile,
      "--host", [string]$endpoint.host,
      "-ports", [string]$hubPortsText,
      "--hub-url", [string]$endpoint.hub_url,
      "--cluster-file", [string]$clusterFile,
      "--no-fdb-autostart",
      "--network-key", [string]$endpoint.network,
      "--network-display-name", "Main Computer Local Dev",
      "--network-kind", [string]$endpoint.network,
      "--chain-rpc-url", [string]$endpoint.chain_rpc_url,
      "--chain-id", [string]$endpoint.chain_id,
      "--bridge-backend", [string]$bridgeBackend,
      "--dev-chain-deployment-path", [string]$devChainDeploymentPath,
      "--contracts-path", [string]$contractsPath,
      "--topology", [string]$topologyPath,
      "--require-multisession-auth",
      "-noverbose"
    )
    if ($endpoints.Count -le 1 -and -not [string]::IsNullOrWhiteSpace($hubId)) {
      $arguments += @("--hub-id", [string]$hubId)
    }
    if (-not (Test-MainComputerDisabledFlag $smokeBridgeSetting)) {
      $arguments += "--enable-smoke-bridge"
    }
    if (-not (Test-MainComputerDisabledFlag $missingBridgeSignerSetting)) {
      $arguments += "--allow-missing-bridge-signer"
    }
  $argString = Join-CommandLine $arguments

  $process = Start-Process `
    -FilePath $PythonCommand `
    -ArgumentList $argString `
    -WorkingDirectory $RootPath `
    -WindowStyle Hidden `
    -RedirectStandardOutput $stdout `
    -RedirectStandardError $stderr `
    -PassThru

  Set-Content -LiteralPath $pidPath -Value ([string]$process.Id) -Encoding ASCII

  Write-Host ("Waiting for dev Hub topology health on ports {0}; timeout {1}s." -f $hubPortsText, ([int]$hubStartTimeoutSeconds))
  $health = Wait-MainComputerDevHubEndpointsStatus $endpoints ([int]$hubStartTimeoutSeconds) $process
  if (-not $health.ok) {
    Write-Host ("Dev Hub startup failed: {0}; stdout={1}; stderr={2}" -f $health.state, $stdout, $stderr)
    if (Test-Path -LiteralPath $stderr) { Get-Content -LiteralPath $stderr -Tail 30 | ForEach-Object { Write-Host $_ } }
    return [ordered]@{
      ok = $false
      state = "unhealthy-after-start"
      role = "dev-test-hub"
      implementation = $hubKind
      network = [string]$endpoint.network
      endpoint = $endpoint
      endpoints = $endpoints
      ports = $hubPorts
      pid = $process.Id
      pid_file = $pidPath
      stdout = $stdout
      stderr = $stderr
      command = @($PythonCommand) + $arguments
      stop_before_start = $stopResult
      health_check = $health
      runtime_env_file = $runtimeEnvStatus
    }
  }

  Write-Host ("Dev Hub topology is running at {0} as PID {1}; ports {2}." -f $endpoint.hub_url, $process.Id, $hubPortsText)
  return [ordered]@{
    ok = $true
    state = $(if ($endpoints.Count -gt 1) { "started-topology" } else { "started" })
    role = "dev-test-hub"
    implementation = $hubKind
    network = [string]$endpoint.network
    endpoint = $endpoint
    endpoints = $endpoints
    ports = $hubPorts
    pid = $process.Id
    pid_file = $pidPath
    stdout = $stdout
    stderr = $stderr
    command = @($PythonCommand) + $arguments
    stop_before_start = $stopResult
    runtime_env_file = $runtimeEnvStatus
    health_check = $health
  }
}

function New-StartSession(
  [string]$RootPath,
  [object]$LaunchContext,
  [int]$LauncherPid,
  [string]$StdoutPath,
  [string]$StderrPath,
  [string[]]$LauncherArgs,
  [string]$StartedByName,
  [object]$GiteaStart,
  [object]$LocalPlatformStart,
  [object]$DevChainStart,
  [object]$DevHubStart,
  [object]$NanoJevStart,
  [object]$SLHStart
) {
  $applicationsProject = Get-SafeDockerName `
    (Get-EnvFirstValue @("MAIN_COMPUTER_APPLICATIONS_COMPOSE_PROJECT") "main-computer-applications") `
    "main-computer-applications"

  $devComposeProject = Get-SafeDockerName `
    (Get-EnvFirstValue @("MAIN_COMPUTER_DEV_COMPOSE_PROJECT", "MAIN_COMPUTER_EXECUTOR_COMPOSE_PROJECT") "main-computer-unleashed") `
    "main-computer-unleashed"

  $localPlatformProject = Get-SafeDockerName `
    (Get-EnvFirstValue @("MAIN_COMPUTER_LOCAL_PLATFORM_COMPOSE_PROJECT") "main-computer-local-platform-unleashed") `
    "main-computer-local-platform-unleashed"

  $applicationsEnv = Join-Path $RootPath "runtime\applications_service\applications.env"
  $devCompose = Join-Path $RootPath "docker-compose.dev.yml"
  $nanoJevCompose = Join-Path $RootPath "docker-compose.nanojev.yml"
  $nanoJevProject = Get-SafeDockerName `
    (Get-EnvFirstValue @("MAIN_COMPUTER_NANOJEV_COMPOSE_PROJECT") "main-computer-nanojev") `
    "main-computer-nanojev"
  $applicationsCompose = Join-Path $RootPath "docker-compose.applications.yml"
  $localPlatformCompose = Get-EnvFirstValue @("MAIN_COMPUTER_LOCAL_PLATFORM_GENERATED_COMPOSE_PATH") ""
  $launcherName = $(if ([string]::IsNullOrWhiteSpace($StartedByName)) { "start_v2.bat" } else { $StartedByName })
  $controlRoot = Get-ControlRoot $RootPath $LaunchContext

  return [ordered]@{
    schema_version = 2
    mode = [string]$LaunchContext.mode
    tree_kind = [string]$LaunchContext.tree_kind
    started_by = $launcherName
    started_at = Get-UtcNowText
    root = $RootPath
    control_root = $controlRoot
    launcher = [ordered]@{
      file = [string]$LaunchContext.python
      arguments = $LauncherArgs
      pid = $LauncherPid
      stdout = $StdoutPath
      stderr = $StderrPath
      context_file = [string]$LaunchContext.context_file
    }
    environment = $LaunchContext.environment
    gitea = $GiteaStart
    nanojev = $NanoJevStart
    local_platform = $LocalPlatformStart
    dev_chain = $DevChainStart
    dev_hub = $DevHubStart
    slh = $SLHStart
    managed_pid_files = @(
      (Join-Path $RootPath ".main_computer_service_supervisor.pid"),
      (Join-Path $RootPath ".main_computer_main_log_service.pid"),
      (Join-Path $RootPath ".main_computer_auth_bootstrap.pid"),
      (Join-Path $RootPath ".main_computer_nanojev_manager.pid"),
      (Get-DevHubPidPath $RootPath),
      (Join-Path $controlRoot ".main_computer_viewport.pid"),
      (Join-Path $controlRoot ".main_computer_heartbeat.pid"),
      (Join-Path $RootPath ".main_computer_executor_service.pid"),
      (Join-Path $RootPath ".main_computer_applications_service.pid")
    )
    managed_state_files = @(
      (Join-Path $RootPath "runtime\service_supervisor\state.json"),
      (Join-Path $RootPath "runtime\main_log\state.json"),
      (Join-Path $RootPath "runtime\executor_service\state.json"),
      (Join-Path $RootPath "runtime\applications_service\state.json"),
      (Join-Path $RootPath "runtime\blockchain_service\state.json")
    )
    managed_python_services = @(
      [ordered]@{
        name = "supervisor"
        module = "main_computer.app_control bootstrap"
        pid_file = Join-Path $RootPath ".main_computer_service_supervisor.pid"
        state_file = Join-Path $RootPath "runtime\service_supervisor\state.json"
      },
      [ordered]@{
        name = "main-log"
        module = "main_computer.main_log_service serve"
        pid_file = Join-Path $RootPath ".main_computer_main_log_service.pid"
        state_file = Join-Path $RootPath "runtime\main_log\state.json"
        health_url = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_MAIN_LOG_URL" "http://127.0.0.1:8767"
        follow_url = ((Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_MAIN_LOG_URL" "http://127.0.0.1:8767") + "/v1/log/follow")
        surprise_url = ((Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_MAIN_LOG_URL" "http://127.0.0.1:8767") + "/v1/log/surprise")
      },
      [ordered]@{
        name = "auth"
        module = "main_computer.auth_bootstrap_service run"
        pid_file = Join-Path $RootPath ".main_computer_auth_bootstrap.pid"
        health_url = $(if (Test-MainComputerHardenedContext $LaunchContext) { "https://" + (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_INSTALLATION_MODE") + ".main-computer.localhost:" + (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_AUTH_BOOTSTRAP_PORT" "8875") + "/api/auth/bootstrap/session" } else { "https://mc.test:8875/api/auth/bootstrap/session" })
      },
      [ordered]@{
        name = "nanojev-manager"
        module = "tools/nanojev_lifecycle_service.py"
        pid_file = Join-Path $RootPath ".main_computer_nanojev_manager.pid"
        health_url = "http://127.0.0.1:9765/control/status"
      },
      [ordered]@{
        name = "viewport"
        module = "main_computer.app_control run"
        pid_file = Join-Path $controlRoot ".main_computer_viewport.pid"
      },
      [ordered]@{
        name = "heartbeat"
        module = "main_computer.cli heartbeat"
        pid_file = Join-Path $controlRoot ".main_computer_heartbeat.pid"
      },
      [ordered]@{
        name = "executor"
        module = "main_computer.executor_service boot --watch"
        pid_file = Join-Path $RootPath ".main_computer_executor_service.pid"
        state_file = Join-Path $RootPath "runtime\executor_service\state.json"
      },
      [ordered]@{
        name = "applications"
        module = "main_computer.applications_service boot --watch"
        pid_file = Join-Path $RootPath ".main_computer_applications_service.pid"
        state_file = Join-Path $RootPath "runtime\applications_service\state.json"
      },
      [ordered]@{
        name = "dev-hub"
        display_name = "Dev-Test Hub"
        module = ("exp-fdb-hub.py --network-key " + (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_NETWORK" "dev"))
        pid_file = Get-DevHubPidPath $RootPath
        state_file = Join-Path $RootPath "runtime\hub\dev"
      },
      [ordered]@{
        name = "blockchain"
        module = "main_computer.blockchain_service boot --watch"
        state_file = Join-Path $RootPath "runtime\blockchain_service\state.json"
      }
    )
    docker_stacks = @(
      [ordered]@{
        name = "nanojev"
        docker_command = "docker"
        compose_file = $nanoJevCompose
        project_name = $nanoJevProject
        env_file = $null
        started_by = @("start_v2.bat")
        start_commands = @(
          @("docker", "compose", "--project-name", $nanoJevProject, "-f", $nanoJevCompose, "up", "-d", "--no-build", "--pull", "never", "nanojev")
        )
        stop_command = @("docker", "compose", "--project-name", $nanoJevProject, "-f", $nanoJevCompose, "stop", "nanojev")
      },
      [ordered]@{
        name = "executor-unleashed"
        docker_command = "docker"
        compose_file = $devCompose
        project_name = $devComposeProject
        env_file = $null
        started_by = @("main_computer.executor_service")
        start_commands = @(
          @("docker", "compose", "--project-name", $devComposeProject, "-f", $devCompose, "--profile", "executor", "build", "executor-image")
        )
        stop_command = @("docker", "compose", "--project-name", $devComposeProject, "-f", $devCompose, "down", "--remove-orphans")
      },
      [ordered]@{
        name = "local-platform"
        docker_command = "docker"
        compose_file = $localPlatformCompose
        project_name = $localPlatformProject
        env_file = $null
        started_by = @("start_v2.bat", "tools/local-platform/website-docker.py")
        start_commands = @(
          @("docker", "compose", "--project-name", $localPlatformProject, "-f", $localPlatformCompose, "up", "-d", "--build")
        )
        stop_command = @("docker", "compose", "--project-name", $localPlatformProject, "-f", $localPlatformCompose, "down", "--remove-orphans")
      },
      [ordered]@{
        name = "applications"
        docker_command = "docker"
        compose_file = $applicationsCompose
        project_name = $applicationsProject
        env_file = $applicationsEnv
        started_by = @("main_computer.applications_service")
        start_commands = @(
          @("docker", "compose", "--project-name", $applicationsProject, "--env-file", $applicationsEnv, "-f", $applicationsCompose, "up", "-d", "--remove-orphans", "postgres", "redis", "soketi", "coolify")
        )
        stop_command = @("docker", "compose", "--project-name", $applicationsProject, "--env-file", $applicationsEnv, "-f", $applicationsCompose, "down", "--remove-orphans")
      }
    )
  }
}

function Invoke-MainComputerOnlyOfficeControl {
  param(
    [Parameter(Mandatory = $true)][string]$RootPath,
    [Parameter(Mandatory = $true)][object]$LaunchContext,
    [Parameter(Mandatory = $true)][string]$OnlyOfficeAction
  )

  if (Test-MainComputerHardenedContext $LaunchContext) {
    Push-Location $RootPath
    try {
      & ([string]$LaunchContext.python) -m tools.mcel_onlyoffice_deployment docker --root $RootPath --docker-action $OnlyOfficeAction
      if ($LASTEXITCODE -ne 0) { throw "Hardened shared ONLYOFFICE $OnlyOfficeAction failed; refusing unsigned fallback." }
    } finally { Pop-Location }
    return
  }

  $enabled = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_ONLYOFFICE_ENABLED" "1"
  if ($enabled -eq "0" -or $enabled -eq "false" -or $enabled -eq "disabled") {
    Write-Host "ONLYOFFICE Docker startup skipped because MAIN_COMPUTER_ONLYOFFICE_ENABLED=$enabled."
    return
  }

  $mode = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_ONLYOFFICE_MODE" "docker"
  if ([string]::IsNullOrWhiteSpace($mode)) {
    $mode = "docker"
  }
  if ($mode -ne "docker" -and $mode -ne "disabled") {
    Write-Warning "MAIN_COMPUTER_ONLYOFFICE_MODE=$mode is unsupported; using Docker ONLYOFFICE mode instead."
    $mode = "docker"
  }
  if ($mode -eq "disabled") {
    Write-Host "ONLYOFFICE Docker startup skipped because MAIN_COMPUTER_ONLYOFFICE_MODE=disabled."
    return
  }

  $onlyOfficePortText = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_ONLYOFFICE_PORT" "18085"
  $appPortText = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_CONTROL_PORT" "8765"
  $projectName = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_ONLYOFFICE_PROJECT" "main-computer-onlyoffice"
  $jwtEnabled = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_ONLYOFFICE_JWT_ENABLED" "false"
  $jwtSecret = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_ONLYOFFICE_JWT_SECRET" $(if ($jwtEnabled -eq "false" -or $jwtEnabled -eq "0" -or $jwtEnabled -eq "disabled") { "" } else { "main-computer-onlyoffice-local-secret" })
  $containerName = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_ONLYOFFICE_CONTAINER_NAME" "main-computer-onlyoffice-documentserver"
  $onlyOfficePort = 18085
  $appPort = 8765
  try { $onlyOfficePort = [int]$onlyOfficePortText } catch { $onlyOfficePort = 18085 }
  try { $appPort = [int]$appPortText } catch { $appPort = 8765 }

  $controlScript = Join-Path $RootPath "tools\onlyoffice\onlyoffice-control.ps1"
  if (-not (Test-Path -LiteralPath $controlScript -PathType Leaf)) {
    Write-Warning "ONLYOFFICE control script not found: $controlScript"
    return
  }

  $env:MAIN_COMPUTER_ONLYOFFICE_CONTAINER_NAME = $containerName
  $env:MAIN_COMPUTER_ONLYOFFICE_JWT_ENABLED = $jwtEnabled
  $env:MAIN_COMPUTER_ONLYOFFICE_ALLOW_PRIVATE_IP_ADDRESS = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_ONLYOFFICE_ALLOW_PRIVATE_IP_ADDRESS" "true"
  $env:MAIN_COMPUTER_ONLYOFFICE_ALLOW_META_IP_ADDRESS = Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_ONLYOFFICE_ALLOW_META_IP_ADDRESS" "true"

  $runtimeDisplay = Get-MainComputerRequestedContainerRuntime $LaunchContext
  if ([string]::IsNullOrWhiteSpace($runtimeDisplay)) {
    $runtimeDisplay = ConvertTo-StringValue ([Environment]::GetEnvironmentVariable("MAIN_COMPUTER_CONTAINER_RUNTIME")) "auto"
  }

  Write-Host ""
  Write-Host ("ONLYOFFICE container control: {0} mode={1} runtime={2} port={3} appPort={4}" -f $OnlyOfficeAction, $mode, $runtimeDisplay, $onlyOfficePort, $appPort)
  try {
    $controlArgs = @(
      "-NoProfile",
      "-ExecutionPolicy", "Bypass",
      "-File", $controlScript,
      $OnlyOfficeAction,
      "-Mode", $mode,
      "-Port", $onlyOfficePort,
      "-AppPort", $appPort,
      "-ProjectName", $projectName,
      "-JwtEnabled", $jwtEnabled
    )
    if (-not [string]::IsNullOrWhiteSpace($jwtSecret)) {
      $controlArgs += @("-JwtSecret", $jwtSecret)
    }

    & powershell @controlArgs

    if ($LASTEXITCODE -ne 0) {
      Write-Warning "ONLYOFFICE control action '$OnlyOfficeAction' returned exit code $LASTEXITCODE."
    }
  } catch {
    Write-Warning "ONLYOFFICE control action '$OnlyOfficeAction' failed: $($_.Exception.Message)"
  }
}

# The optional Windows boot task can own the same 127.0.0.1:8897 SLH API
# as a supervised gateway.  Shutdown must stop the task before its child;
# explicit startup uses the supervisor, not a dormant task registration.
function Get-MainComputerSLHBootTask([string]$RootPath) {
  if ($env:OS -ne "Windows_NT") {
    return $null
  }
  $taskName = "MainComputer-SLH-Local"
  $task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
  if ($null -eq $task -or [string]$task.State -ne "Running") {
    # No independently running SLH to stop.  In particular, an installed but
    # disabled/stopped boot task must never be started by ordinary ./start.
    return $null
  }

  $actions = @($task.Actions)
  if ($actions.Count -ne 1) {
    throw "SLH boot task has an unexpected action count. Refusing to stop an unverified task."
  }
  $action = $actions[0]
  $executable = [System.IO.Path]::GetFileName([string]$action.Execute)
  if ($executable -notin @("powershell.exe", "pwsh.exe")) {
    throw "SLH boot task uses an unexpected executable; refusing to stop it."
  }
  $arguments = [string]$action.Arguments
  $rootMatch = [regex]::Match($arguments, '(?i)(?:^|\s)-Root\s+"([^"]+)"(?:\s|$)')
  $scriptMatch = [regex]::Match($arguments, '(?i)(?:^|\s)-File\s+"([^"]+)"(?:\s|$)')
  $pythonMatch = [regex]::Match($arguments, '(?i)(?:^|\s)-Python\s+"([^"]+)"(?:\s|$)')
  if (-not $rootMatch.Success -or -not $scriptMatch.Success -or -not $pythonMatch.Success) {
    throw "SLH boot task arguments do not match the registered SLH boot launcher; refusing to stop it."
  }
  $expectedScript = Join-Path $RootPath "scripts\slh-local-service-boot.ps1"
  $taskRoot = [System.IO.Path]::GetFullPath($rootMatch.Groups[1].Value).TrimEnd([char[]]@('\', '/'))
  $taskScript = [System.IO.Path]::GetFullPath($scriptMatch.Groups[1].Value).TrimEnd([char[]]@('\', '/'))
  $expectedRoot = [System.IO.Path]::GetFullPath($RootPath).TrimEnd([char[]]@('\', '/'))
  $expectedScript = [System.IO.Path]::GetFullPath($expectedScript).TrimEnd([char[]]@('\', '/'))
  if (-not [string]::Equals($taskRoot, $expectedRoot, [StringComparison]::OrdinalIgnoreCase) -or
      -not [string]::Equals($taskScript, $expectedScript, [StringComparison]::OrdinalIgnoreCase)) {
    throw "SLH boot task belongs to a different installation; refusing to stop or adopt its listener."
  }
  return $task
}

function Get-MainComputerSLHListenerPid {
  $rows = @(Get-NetstatListenRows -Ports @(8897))
  $ids = @($rows | ForEach-Object { [int]$_.OwningProcess } | Select-Object -Unique)
  if ($ids.Count -gt 1) {
    throw "Multiple processes listen on SLH port 8897; refusing automatic SLH takeover."
  }
  if ($ids.Count -eq 1) {
    return [int]$ids[0]
  }
  return 0
}

# Task Scheduler can be an alternative SLH launcher.  Stopping only its
# listener first races the launcher, which may immediately recreate it.
# Once the task is stopped, an existing task-owned local_service child may
# need explicit cleanup (Task Scheduler need not kill an orphaned child).
function Get-MainComputerVerifiedBootSLHListener([string]$RootPath, [object]$VerifiedTask) {
  if ($null -eq $VerifiedTask) {
    return $null
  }
  $listenerPid = Get-MainComputerSLHListenerPid
  if ($listenerPid -le 0) {
    return $null
  }
  try {
    $proc = Get-CimInstance Win32_Process -Filter ("ProcessId = " + $listenerPid) -ErrorAction Stop
    if ($null -eq $proc) { return $null }
    $commandLine = [string]$proc.CommandLine
    if (-not $commandLine.ToLowerInvariant().Contains("main_computer.slh.local_service")) {
      return $null
    }
    $parent = Get-CimInstance Win32_Process -Filter ("ProcessId = " + [int]$proc.ParentProcessId) -ErrorAction Stop
    if ($null -eq $parent) { return $null }
    $parentCommand = [string]$parent.CommandLine
    $expectedScript = [System.IO.Path]::GetFullPath((Join-Path $RootPath "scripts\slh-local-service-boot.ps1"))
    $expectedRoot = [System.IO.Path]::GetFullPath($RootPath)
    # The task's PowerShell process, rather than the child module string,
    # establishes ownership by this checkout.
    if (-not ($parentCommand.IndexOf($expectedScript, [StringComparison]::OrdinalIgnoreCase) -ge 0 -and
              $parentCommand.IndexOf($expectedRoot, [StringComparison]::OrdinalIgnoreCase) -ge 0)) {
      return $null
    }
    $pythonMatch = [regex]::Match([string]$VerifiedTask.Actions[0].Arguments, '(?i)(?:^|\s)-Python\s+"([^"]+)"(?:\s|$)')
    if (-not $pythonMatch.Success) { return $null }
    $expectedPython = [System.IO.Path]::GetFullPath($pythonMatch.Groups[1].Value)
    $actualPython = [System.IO.Path]::GetFullPath([string]$proc.ExecutablePath)
    if (-not [string]::Equals($expectedPython, $actualPython, [StringComparison]::OrdinalIgnoreCase)) {
      return $null
    }
    return [ordered]@{
      pid = $listenerPid
      creation_date = [string]$proc.CreationDate
      role = "slh-boot-child"
      sources = @("verified SLH boot-task PowerShell child")
      order = 11
      allow_foreign_main_computer = $true
    }
  } catch {
    return $null
  }
}

function Stop-MainComputerSLHBootLauncher([string]$RootPath) {
  $task = Get-MainComputerSLHBootTask $RootPath
  if ($null -eq $task) {
    return [ordered]@{ state = "not-running"; owned_listener = $null }
  }
  $ownedListener = Get-MainComputerVerifiedBootSLHListener $RootPath $task
  try {
    Stop-ScheduledTask -TaskName "MainComputer-SLH-Local" -ErrorAction Stop
  } catch {
    # The service can exit between our first task-state query and stop.
    $currentTask = Get-ScheduledTask -TaskName "MainComputer-SLH-Local" -ErrorAction SilentlyContinue
    if ($null -eq $currentTask -or [string]$currentTask.State -eq "Running") {
      throw "Could not stop the verified SLH boot launcher: $($_.Exception.Message)"
    }
  }
  for ($attempt = 0; $attempt -lt 80; $attempt++) {
    $state = Get-ScheduledTask -TaskName "MainComputer-SLH-Local" -ErrorAction Stop
    if ([string]$state.State -ne "Running") {
      return [ordered]@{ state = "launcher-stopped"; owned_listener = $ownedListener }
    }
    Start-Sleep -Milliseconds 250
  }
  throw "SLH boot launcher did not stop; refusing to kill its child while it can restart it."
}

# Only a gateway launched with an exact --root pointing at this checkout can
# be recovered without supervisor state.  A recognizable module name alone
# never establishes process ownership.
# Return the decision and its inputs together.  The stop diagnostics must use
# exactly the same predicate as the ownership gate (no second, divergent guess).
function Test-MainComputerOwnedSLHGateway([string]$CommandLine, [string]$RootPath) {
  return [bool](Get-MainComputerSLHGatewayIdentityFacts $CommandLine $RootPath).owned
}

function Get-MainComputerSLHGatewayIdentityFacts([string]$CommandLine, [string]$RootPath) {
  $facts = [ordered]@{
    owned = $false
    reason = "unknown"
    command_line_available = (-not [string]::IsNullOrWhiteSpace($CommandLine))
    gateway_module_present = $false
    root_argument_present = $false
    actual_root = ""
    expected_root = $RootPath
    root_matches = $false
  }
  if (-not $facts.command_line_available) {
    $facts.reason = "command-line-unavailable"
    return $facts
  }
  $facts.gateway_module_present = $CommandLine.ToLowerInvariant().Contains("main_computer.slh.gateway_service")
  if (-not $facts.gateway_module_present) {
    $facts.reason = "gateway-module-missing"
    return $facts
  }
  $rootMatch = [regex]::Match($CommandLine, '(?i)(?:^|\s)--root\s+(?:"([^"]+)"|''([^'']+)''|(\S+))')
  if (-not $rootMatch.Success) {
    $facts.reason = "root-argument-missing"
    return $facts
  }
  $facts.root_argument_present = $true
  foreach ($group in @($rootMatch.Groups[1], $rootMatch.Groups[2], $rootMatch.Groups[3])) {
    if ($group.Success) { $facts.actual_root = $group.Value; break }
  }
  try {
    $actualRoot = [System.IO.Path]::GetFullPath($facts.actual_root).TrimEnd([char[]]@('\', '/'))
    $expectedRoot = [System.IO.Path]::GetFullPath($RootPath).TrimEnd([char[]]@('\', '/'))
    $facts.actual_root = $actualRoot
    $facts.expected_root = $expectedRoot
    $facts.root_matches = [string]::Equals($actualRoot, $expectedRoot, [StringComparison]::OrdinalIgnoreCase)
    $facts.owned = $facts.root_matches
    $facts.reason = $(if ($facts.root_matches) { "verified" } else { "checkout-root-mismatch" })
  } catch {
    $facts.reason = "root-normalization-failed: " + $_.Exception.Message
  }
  return $facts
}

# A boot task can exit while its child remains.  When that PowerShell
# parent is already gone, the checkout's *own* virtualenv interpreter plus
# the local_service module and port ownership can still identify the child.
function Test-MainComputerOwnedSLHLocalService([int]$ProcessId, [string]$RootPath) {
  try {
    $proc = Get-CimInstance Win32_Process -Filter ("ProcessId = " + $ProcessId) -ErrorAction Stop
    if ($null -eq $proc) { return $false }
    $commandLine = [string]$proc.CommandLine
    if ($commandLine -notmatch '(?i)(?:^|\s)-m\s+main_computer\.slh\.local_service(?:\s|$)') {
      return $false
    }
    $exe = [System.IO.Path]::GetFullPath([string]$proc.ExecutablePath)
    $venvRoot = [System.IO.Path]::GetFullPath((Join-Path $RootPath ".venv"))
    $venvPrefix = $venvRoot.TrimEnd([char[]]@('\', '/')) + [System.IO.Path]::DirectorySeparatorChar
    return $exe.StartsWith($venvPrefix, [StringComparison]::OrdinalIgnoreCase)
  } catch {
    return $false
  }
}

function Stop-MainComputerSLHListenerAfterLaunchers([string]$RootPath, [object]$BootListener) {
  $listenerPid = Get-MainComputerSLHListenerPid
  if ($listenerPid -le 0) {
    return [ordered]@{ state = "not-running"; pid = 0 }
  }
  $commandLine = Get-ProcessCommandLine $listenerPid
  if (Test-MainComputerOwnedSLHGateway $commandLine $RootPath) {
    $candidate = [ordered]@{
      pid = $listenerPid
      role = "slh-supervised-orphan"
      sources = @("verified gateway --root and port 8897")
      order = 20
      allow_foreign_main_computer = $false
    }
    return Stop-OnePid $candidate $RootPath
  }
  if ($null -ne $BootListener -and $listenerPid -eq [int]$BootListener.pid) {
    # Recheck the task-owned PID's creation time and module identity before
    # terminating it.  A recycled PID is not authority to kill its new owner.
    try {
      $proc = Get-CimInstance Win32_Process -Filter ("ProcessId = " + $listenerPid) -ErrorAction Stop
      if ($null -ne $proc -and
          [string]$proc.CreationDate -eq [string]$BootListener.creation_date -and
          ([string]$proc.CommandLine).ToLowerInvariant().Contains("main_computer.slh.local_service")) {
        return Stop-OnePid $BootListener $RootPath
      }
    } catch {}
  }
  if (Test-MainComputerOwnedSLHLocalService $listenerPid $RootPath) {
    $candidate = [ordered]@{
      pid = $listenerPid
      role = "slh-local-orphan"
      sources = @("port 8897 and verified checkout virtualenv local_service")
      order = 20
      allow_foreign_main_computer = $true
    }
    return Stop-OnePid $candidate $RootPath
  }
  return [ordered]@{ state = "not-owned"; pid = $listenerPid; command_line = $commandLine }
}

function Stop-MainComputerORGService([string]$RootPath, [object]$LaunchContext, [bool]$ForceShutdown = $false) {
  $stateDir = Join-Path $RootPath "runtime\state\slh"
  $pidPath = Join-Path $stateDir "organization-service.pid"
  if (-not (Test-Path -LiteralPath $pidPath -PathType Leaf)) {
    return [ordered]@{ state = "not-running"; pid = $null }
  }
  $pythonCommand = [string]$LaunchContext.python
  try {
    # The shared start/stop forced-shutdown policy permits terminating the
    # recorded PID without process identity proof; the helper's default API
    # remains strict for callers that do not explicitly enable the override.
    # In Windows PowerShell 5.1, stderr from a native command redirected with
    # 2>&1 can become a *terminating* error when ErrorActionPreference=Stop.
    # Then only the first diagnostic line survives (not the actual refusal).
    # Temporarily capture the full native output and restore the caller policy.
    $previousErrorActionPreference = $ErrorActionPreference
    try {
      $ErrorActionPreference = "Continue"
      if ($ForceShutdown) {
        $output = @(& $pythonCommand -m main_computer.slh.organization_process stop --state-dir $stateDir --force-unverified 2>&1)
      } else {
        $output = @(& $pythonCommand -m main_computer.slh.organization_process stop --state-dir $stateDir 2>&1)
      }
      $helperExitCode = $LASTEXITCODE
    } finally {
      $ErrorActionPreference = $previousErrorActionPreference
    }
    if ($helperExitCode -ne 0) {
      throw ("ORG-SLH stop helper exited {0}: {1}" -f $helperExitCode, (($output | Out-String).Trim()))
    }
    $result = ($output | Out-String) | ConvertFrom-Json -ErrorAction Stop
    if ($ForceShutdown) {
      if (-not [string]::IsNullOrWhiteSpace([string]$result.warning)) {
        Write-Warning ([string]$result.warning)
      }
      if ([string]$result.state -eq "force-termination-failed") {
        Write-Warning ("FORCED STOP: could not terminate ORG-SLH PID " + [string]$result.pid + "; shutdown continues")
      }
    } elseif ([string]$result.state -notin @("not-running", "terminated")) {
      throw "ORG-SLH stop helper did not verify termination"
    }
    return $result
  } catch {
    if ($ForceShutdown) {
      Write-Warning ("FORCED STOP: ORG-SLH cleanup failed; continuing shutdown: " + $_.Exception.Message)
    }
    # The forced start/stop entry points treat failure as a warning, not a fatal error.
    return [ordered]@{ state = "failed"; error = $_.Exception.Message }
  }
}

function Assert-MainComputerSLHListenerReleased {
  for ($attempt = 0; $attempt -lt 80; $attempt++) {
    $listenerPid = Get-MainComputerSLHListenerPid
    if ($listenerPid -eq 0) {
      return [ordered]@{ state = "supervisor-will-own-listener"; port = 8897 }
    }
    Start-Sleep -Milliseconds 250
  }
  $listenerPid = Get-MainComputerSLHListenerPid
  throw "SLH port 8897 is still occupied (PID $listenerPid) after launcher shutdown. Refusing to attach an unverified listener."
}

function Start-MainComputer([string]$RootPath, [string]$StartedByName, [bool]$NoDevHubRequested, [bool]$NoSLHHubRequested, [bool]$NanoJevManagedRequested, [int]$NanoJevIdleSecondsRequested) {
  $callerContainerRuntimeOverride = Get-MainComputerCallerContainerRuntimeOverride

  # Provision/validate The proof file durable authority BEFORE stopping the currently
  # running MC. A bootstrap prerequisite failure must not destroy a working
  # session or silently start an insecure replacement.
  $authContext = Resolve-MainComputerLaunchContext $RootPath
  $authPython = [string]$authContext.python
  $hardened = Test-MainComputerHardenedContext $authContext
  $secondary = Test-MainComputerNonPrimaryInfrastructureContext $authContext
  $sharedAuth = Test-MainComputerSecondaryContext $authContext
  if ($hardened) { Set-MainComputerLaunchEnvironment $authContext }
  if ($secondary) {
    # Dedicated gateways do not imply ownership of global SLH/Dev Hub/NanoJev.
    $NoDevHubRequested = $true
    $NoSLHHubRequested = $true
    $NanoJevManagedRequested = $false
  }
  if ($sharedAuth) {
    & $authPython -m main_computer.auth_bootstrap_service --root $RootPath status --wait-seconds 120
    if ($LASTEXITCODE -ne 0) { throw "Start the selected primary MC installation first." }
  } elseif ($hardened -or $env:MAIN_COMPUTER_AUTH_BOOTSTRAP_ENABLED -ne "0") {
    Write-Host "Checking the supervised MC HTTPS authentication bootstrap..."
    & $authPython -m main_computer.auth_bootstrap_service --root $RootPath preflight
    if ($LASTEXITCODE -ne 0) {
      throw "MC authentication preflight failed; existing MC services were not stopped."
    }
  } else {
    Write-Warning "MC authentication bootstrap explicitly disabled; legacy HTTP ingress is not authenticated."
  }

  # SLH and Dev-Test Hub have independent startup policies.  A restart stops
  # all verified local SLH launchers; --no-slh-hub prevents the new supervisor
  # from relaunching SLH.  Never start a dormant Windows SLH boot task.
  Write-Host "Force-stopping current Main Computer app processes before launch; Docker stacks are left alone..."
  try {
    Stop-MainComputer $RootPath $true $true | Out-Null
  } catch {
    if ($hardened) { throw }
    Write-Warning ("RESTART cleanup raised an error; proceeding with launch anyway: " + $_.Exception.Message)
  }
  $slhStart = [ordered]@{
    ok = $true
    requested = (-not $NoSLHHubRequested)
    state = "skipped-disabled"
    message = "SLH startup disabled by --no-slh-hub; verified local SLH launchers were stopped."
  }
  if (-not $NoSLHHubRequested) {
    try {
      $slhRelease = Assert-MainComputerSLHListenerReleased
    } catch {
      $listenerPid = Get-MainComputerSLHListenerPid
      if ($listenerPid -gt 0) {
        $listener = [ordered]@{ pid = $listenerPid; role = "slh-local-orphan"; sources = @("occupied SLH listener 8897") }
        $forcedListener = Force-StopUnverifiedPid $listener ([ordered]@{ state = "listener-occupied"; reason = "slh-listener-still-occupied-after-cleanup" }) $RootPath
        $slhRelease = [ordered]@{ state = [string]$forcedListener.state; port = 8897 }
      } else {
        $slhRelease = [ordered]@{ state = "listener-unverified"; port = 8897 }
      }
      Write-Warning ("RESTART proceeding despite SLH listener check: " + $_.Exception.Message)
    }
    $slhStart = [ordered]@{
      ok = $true
      requested = $true
      state = [string]$slhRelease.state
      message = "SLH supervision requested; check supervisor state for listener readiness."
    }
    Write-Host ("SLH local listener: " + [string]$slhRelease.state)
  } else {
    Write-Host ([string]$slhStart.message)
  }

  $launchContext = Resolve-MainComputerLaunchContext $RootPath
  # ./start owns the bootstrap process through the resident supervisor.
  # Direct Python test supervisors remain opt-in and unchanged.
  if (-not $hardened) {
  Set-MainComputerLaunchEnvironmentValue $launchContext "MAIN_COMPUTER_AUTH_BOOTSTRAP_ENABLED" $(if ($env:MAIN_COMPUTER_AUTH_BOOTSTRAP_ENABLED -eq "0") { "0" } else { "1" })
  }
  # The supervisor starts or skips its SLH child solely according to the SLH
  # opt-out, regardless of whether Dev-Test Hub is started.
  Set-MainComputerLaunchEnvironmentValue $launchContext "MAIN_COMPUTER_SUPERVISE_SLH" $(if ($NoSLHHubRequested) { "0" } else { "1" })
  if ($NanoJevManagedRequested) {
    $idleSeconds = [Math]::Max(0, $NanoJevIdleSecondsRequested)
    Set-MainComputerLaunchEnvironmentValue $launchContext "MAIN_COMPUTER_NANOJEV_MANAGED" "1"
    Set-MainComputerLaunchEnvironmentValue $launchContext "MAIN_COMPUTER_NANOJEV_IDLE_SECONDS" ([string]$idleSeconds)
    Set-MainComputerLaunchEnvironmentValue $launchContext "MAIN_COMPUTER_NANOJEV_BIND_PORT" (Get-LaunchEnvironmentValue $launchContext "MAIN_COMPUTER_NANOJEV_BACKEND_PORT" "9766")
    Set-MainComputerLaunchEnvironmentValue $launchContext "MAIN_COMPUTER_NANOJEV_URL" ("http://127.0.0.1:" + (Get-LaunchEnvironmentValue $launchContext "MAIN_COMPUTER_NANOJEV_MANAGER_PORT" "9765"))
  }
  Set-MainComputerLaunchEnvironment $launchContext
  Restore-MainComputerCallerContainerRuntimeOverride $launchContext $callerContainerRuntimeOverride
  $controlRoot = Get-ControlRoot $RootPath $launchContext
  $pythonCommand = [string]$launchContext.python

  Ensure-MainComputerDockerDesktopStarted $RootPath $launchContext $pythonCommand
  Assert-MainComputerExplicitContainerRuntimeAvailable $RootPath $launchContext $pythonCommand
  if ($hardened) { Invoke-MainComputerOnlyOfficeControl $RootPath $launchContext "start" }
  # Gofer is installation-scoped, not shared across dev/prod lanes. Do not
  # start it under unauthenticated legacy ingress. A mail service failure
  # must not prevent unrelated Main Computer applications from starting.
  if ($hardened) {
    Write-Host "Starting managed Gofer email engine..."
    & $pythonCommand -m main_computer.gofer_service start --root $RootPath
    if ($LASTEXITCODE -ne 0) { Write-Warning "Gofer startup blocked; Email will report unavailable." }
  }


  if ((-not $secondary) -and (Test-MainComputerNanoJevManaged $launchContext)) {
    Start-MainComputerNanoJevImageBootstrap $RootPath $launchContext $pythonCommand
  }

  $devChainStart = $(if ($secondary) { [ordered]@{ ok = $true; state = "shared-primary" } } else { Start-MainComputerDevChainIfNeeded $RootPath $launchContext $pythonCommand })
  if ($null -eq $devChainStart) {
    throw "Dev chain startup returned no status."
  }
  if (-not $devChainStart.ok) {
    $message = ConvertTo-StringValue (Get-ObjectPropertyValue $devChainStart "state" "unknown") "unknown"
    throw ("Dev chain startup failed: {0}" -f $message)
  }

  if ($secondary) {
    $nanoJevStart = [ordered]@{ ok = $true; state = "shared-primary" }
  } elseif (Test-MainComputerNanoJevManaged $launchContext) {
    $nanoJevStart = Start-MainComputerNanoJevManager $RootPath $launchContext $pythonCommand
  } else {
    $nanoJevStart = Start-MainComputerNanoJev $RootPath $launchContext $pythonCommand
  }
  if ($null -eq $nanoJevStart) {
    throw "NanoJev startup returned no status."
  }
  if (-not $nanoJevStart.ok) {
    $state = ConvertTo-StringValue (Get-ObjectPropertyValue $nanoJevStart "state" "unknown") "unknown"
    $detail = ConvertTo-StringValue (Get-ObjectPropertyValue $nanoJevStart "message" "") ""
    if (-not [string]::IsNullOrWhiteSpace($detail)) {
      throw ("NanoJev startup failed ({0}): {1}" -f $state, $detail)
    }
    throw ("NanoJev startup failed: {0}" -f $state)
  }

  $devHubStart = [ordered]@{
    ok = $true
    state = "pending"
    requested = $true
    message = "Dev Hub startup is enabled by default. Run start.bat --no-dev-hub to skip it."
  }
  if ($NoDevHubRequested) {
    $devHubStart = [ordered]@{
      ok = $true
      state = "skipped-disabled"
      requested = $false
      message = "Dev Hub startup disabled by --no-dev-hub."
    }
  }

  $serviceRuntime = Join-Path $RootPath "runtime\service_supervisor"
  Ensure-Directory $serviceRuntime
  Ensure-Directory (Get-StartStopRuntime $RootPath)

  $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
  $stdout = Join-Path $serviceRuntime ("service_supervisor-" + $stamp + ".stdout.log")
  $stderr = Join-Path $serviceRuntime ("service_supervisor-" + $stamp + ".stderr.log")
  $launcherArgs = @("-m", "main_computer.app_control", "--root", $RootPath)
  $controlPort = Get-LaunchEnvironmentValue $launchContext "MAIN_COMPUTER_CONTROL_PORT" ""
  if (-not [string]::IsNullOrWhiteSpace($controlPort)) {
    $launcherArgs += @("--port", $controlPort)
  }
  if (-not [string]::IsNullOrWhiteSpace($pythonCommand)) {
    $launcherArgs += @("--python-command", $pythonCommand)
  }
  $launcherArgs += @("bootstrap")
  $argString = Join-CommandLine $launcherArgs

  try {
    $giteaStart = $(if ($secondary) { [ordered]@{ ok = $true; state = "shared-primary" } } else { Start-MainComputerGiteaIfMissing $RootPath $launchContext $pythonCommand })
  } catch {
    $giteaStart = [ordered]@{
      ok = $false
      state = "exception"
      message = $_.Exception.Message
      compose_project = $env:MAIN_COMPUTER_GITEA_COMPOSE_PROJECT
      compose_file = (Join-Path $RootPath "docker-compose.gitea.yml")
    }
  }
  if ($null -eq $giteaStart) {
    $giteaStart = [ordered]@{
      ok = $false
      state = "unknown"
      message = "Start-MainComputerGiteaIfMissing returned no status."
      compose_project = $env:MAIN_COMPUTER_GITEA_COMPOSE_PROJECT
      compose_file = (Join-Path $RootPath "docker-compose.gitea.yml")
    }
  }
  if (-not $giteaStart.ok) {
    Write-MainComputerGiteaWarning $giteaStart
  }

  try {
    $localPlatformStart = $(if ($secondary) { [ordered]@{ ok = $true; state = "shared-primary" } } else { Start-MainComputerLocalPlatform $RootPath $pythonCommand })
  } catch {
    $localPlatformStart = [ordered]@{
      ok = $false
      state = "exception"
      message = $_.Exception.Message
      compose_project = $env:MAIN_COMPUTER_LOCAL_PLATFORM_COMPOSE_PROJECT
      compose_file = $env:MAIN_COMPUTER_LOCAL_PLATFORM_GENERATED_COMPOSE_PATH
    }
  }
  if ($null -eq $localPlatformStart) {
    $localPlatformStart = [ordered]@{
      ok = $false
      state = "unknown"
      message = "Start-MainComputerLocalPlatform returned no status."
      compose_project = $env:MAIN_COMPUTER_LOCAL_PLATFORM_COMPOSE_PROJECT
      compose_file = $env:MAIN_COMPUTER_LOCAL_PLATFORM_GENERATED_COMPOSE_PATH
    }
  }
  if (-not $localPlatformStart.ok) {
    Write-MainComputerLocalPlatformWarning $localPlatformStart
  }

  $process = Start-Process `
    -FilePath $pythonCommand `
    -ArgumentList $argString `
    -WorkingDirectory $RootPath `
    -WindowStyle Hidden `
    -RedirectStandardOutput $stdout `
    -RedirectStandardError $stderr `
    -PassThru

  if (-not $NoDevHubRequested) {
    try {
      $devHubStart = Start-MainComputerDevHubFresh $RootPath $launchContext $pythonCommand
    } catch {
      $devHubStart = [ordered]@{
        ok = $false
        state = "exception"
        requested = $true
        message = $_.Exception.Message
      }
    }
    if ($null -eq $devHubStart) {
      $devHubStart = [ordered]@{
        ok = $false
        state = "unknown"
        requested = $true
        message = "Start-MainComputerDevHubFresh returned no status."
      }
    }
    if (-not $devHubStart.ok) {
      Write-MainComputerDevHubWarning $devHubStart
    }
  }

  $session = New-StartSession $RootPath $launchContext $process.Id $stdout $stderr $launcherArgs $StartedByName $giteaStart $localPlatformStart $devChainStart $devHubStart $nanoJevStart $slhStart
  $sessionPath = Get-StartSessionPath $RootPath
  Write-JsonFile $sessionPath $session

  if (-not $hardened) { Invoke-MainComputerOnlyOfficeControl $RootPath $launchContext "start" }

  Write-Host ("Main Computer {0} supervisor launch requested, detached as PID {1}." -f [string]$launchContext.tree_kind, $process.Id)
  Write-Host ("Mode:             " + [string]$launchContext.mode)
  Write-Host ("Python:           " + $pythonCommand)
  if (-not [string]::IsNullOrWhiteSpace([string]$launchContext.context_file)) {
    Write-Host ("Launcher config:  " + [string]$launchContext.context_file)
  }
  Write-Host ("Start session:    " + $sessionPath)
  Write-Host ("Control root:     " + $controlRoot)
  Write-Host ("Supervisor state: " + (Join-Path $serviceRuntime "state.json"))
  Write-Host ("Supervisor PID:   " + (Join-Path $RootPath ".main_computer_service_supervisor.pid"))
  Write-Host ("Main Log state:   " + (Join-Path $RootPath "runtime\main_log\state.json"))
  Write-Host ("Main Log PID:     " + (Join-Path $RootPath ".main_computer_main_log_service.pid"))
  Write-Host ("Main Log API:     " + (Get-LaunchEnvironmentValue $launchContext "MAIN_COMPUTER_MAIN_LOG_URL" "http://127.0.0.1:8767"))
  Write-Host ("App PID:          " + (Join-Path $controlRoot ".main_computer_viewport.pid"))
  Write-Host ("Heartbeat PID:    " + (Join-Path $controlRoot ".main_computer_heartbeat.pid"))
  Write-Host ("Executor state:   " + (Join-Path $RootPath "runtime\executor_service\state.json"))
  Write-Host ("Applications:     " + (Join-Path $RootPath "runtime\applications_service\state.json"))
  Write-Host ("Dev Hub PID:      " + (Get-DevHubPidPath $RootPath))
  Write-Host ("Dev Hub runtime:  " + (Join-Path $RootPath "runtime\hub\dev"))
  Write-Host ("SLH startup:      " + [string]$slhStart.state)
  Write-Host ("Blockchain:       " + (Join-Path $RootPath "runtime\blockchain_service\state.json"))
  Write-Host ("NanoJev API:      " + (Get-MainComputerNanoJevUrl $launchContext))
  if ($hardened) {
    Write-Host ("Authentication:   https://" + $env:MAIN_COMPUTER_INSTALLATION_MODE + ".main-computer.localhost:" + $env:MAIN_COMPUTER_AUTH_BOOTSTRAP_PORT + "/auth/login (gateway domain)")
  } else { Write-Host "Authentication:   https://mc.test:8875/auth/login (managed by supervisor)" }
  Write-Host ("Auth PID:         " + (Join-Path $RootPath ".main_computer_auth_bootstrap.pid"))
  Write-Host ("stdout:           " + $stdout)
  Write-Host ("stderr:           " + $stderr)
}


function Start-MainComputerDevHubOnly([string]$RootPath, [string]$StartedByName) {
  Write-Host "Starting only the Main Computer dev Hub; app/supervisor startup is not requested."

  $callerContainerRuntimeOverride = Get-MainComputerCallerContainerRuntimeOverride
  $launchContext = Resolve-MainComputerLaunchContext $RootPath
  $environment = Get-ObjectPropertyValue $launchContext "environment" $null
  $callerTimeout = [Environment]::GetEnvironmentVariable("MAIN_COMPUTER_DEV_HUB_START_TIMEOUT_SECONDS")
  $configuredTimeout = Get-LaunchEnvironmentValue $launchContext "MAIN_COMPUTER_DEV_HUB_START_TIMEOUT_SECONDS" ""
  if (-not [string]::IsNullOrWhiteSpace($callerTimeout)) {
    Merge-Environment $environment ([ordered]@{ "MAIN_COMPUTER_DEV_HUB_START_TIMEOUT_SECONDS" = $callerTimeout }) | Out-Null
  } elseif ([string]::IsNullOrWhiteSpace($configuredTimeout)) {
    Merge-Environment $environment ([ordered]@{ "MAIN_COMPUTER_DEV_HUB_START_TIMEOUT_SECONDS" = "20" }) | Out-Null
    Write-Host "Dev-Hub-only startup uses MAIN_COMPUTER_DEV_HUB_START_TIMEOUT_SECONDS=20 by default; set it before launch to wait longer."
  }
  Set-MainComputerLaunchEnvironment $launchContext
  Restore-MainComputerCallerContainerRuntimeOverride $launchContext $callerContainerRuntimeOverride
  $pythonCommand = [string]$launchContext.python

  Assert-MainComputerExplicitContainerRuntimeAvailable $RootPath $launchContext $pythonCommand

  try {
    $devHubStart = Start-MainComputerDevHubFresh $RootPath $launchContext $pythonCommand
  } catch {
    $devHubStart = [ordered]@{
      ok = $false
      state = "exception"
      requested = $true
      message = $_.Exception.Message
    }
  }
  if ($null -eq $devHubStart) {
    $devHubStart = [ordered]@{
      ok = $false
      state = "unknown"
      requested = $true
      message = "Start-MainComputerDevHubFresh returned no status."
    }
  }

  $runtime = Get-StartStopRuntime $RootPath
  Ensure-Directory $runtime
  $statusPath = Join-Path $runtime "dev-hub-start.json"
  Write-JsonFile $statusPath ([ordered]@{
      schema_version = 1
      action = "dev-hub-start"
      started_by = $(if ([string]::IsNullOrWhiteSpace($StartedByName)) { "dev-hub-start.bat" } else { $StartedByName })
      started_at = Get-UtcNowText
      root = $RootPath
      tree_kind = [string]$launchContext.tree_kind
      python = $pythonCommand
      dev_hub = $devHubStart
    })

  if (-not $devHubStart.ok) {
    Write-MainComputerDevHubWarning $devHubStart
    $state = ConvertTo-StringValue (Get-ObjectPropertyValue $devHubStart "state" "unknown") "unknown"
    throw ("Dev Hub startup failed: {0}" -f $state)
  }

  Write-Host ("Dev Hub startup requested by {0}." -f $(if ([string]::IsNullOrWhiteSpace($StartedByName)) { "dev-hub-start.bat" } else { $StartedByName }))
  Write-Host ("Dev Hub PID:      " + (Get-DevHubPidPath $RootPath))
  Write-Host ("Dev Hub runtime:  " + (Join-Path $RootPath "runtime\hub\dev"))
  Write-Host ("Dev Hub status:   " + $statusPath)
}


function Show-MainComputerStatus([string]$RootPath) {
  $callerContainerRuntimeOverride = Get-MainComputerCallerContainerRuntimeOverride
  $launchContext = Resolve-MainComputerLaunchContext $RootPath
  Set-MainComputerLaunchEnvironment $launchContext
  Restore-MainComputerCallerContainerRuntimeOverride $launchContext $callerContainerRuntimeOverride

  $statusArgs = @(
    "-m",
    "main_computer.service_supervisor",
    "--root",
    $RootPath,
    "status",
    "--summary",
    "--wait-s",
    "30",
    "--interval-s",
    "2"
  )

  $pythonCommand = [string]$launchContext.python
  Write-Host ("Status via Python: " + $pythonCommand)
  & $pythonCommand @statusArgs
  $statusExitCode = $LASTEXITCODE
  if ((Test-MainComputerHardenedContext $launchContext) -or $env:MAIN_COMPUTER_AUTH_BOOTSTRAP_ENABLED -ne "0") {
    $authWaitSeconds = if (Test-MainComputerHardenedContext $launchContext) { 120 } else { 25 }
    Write-Host ("Waiting for HTTPS authentication readiness (up to {0}s)..." -f $authWaitSeconds)
    & $pythonCommand -m main_computer.auth_bootstrap_service --root $RootPath status --wait-seconds $authWaitSeconds
    if ($LASTEXITCODE -ne 0) {
      Write-Warning "MC HTTPS authentication readiness failed; the auth status command above reports the failing TCP, TLS, or session-API stage."
      $statusExitCode = 1
    }
  }
  Invoke-MainComputerOnlyOfficeControl $RootPath $launchContext "status"
  if (Test-MainComputerHardenedContext $launchContext) {
    & $pythonCommand -m main_computer.gofer_service status --root $RootPath
  }

  Show-MainComputerNanoJevStatus $launchContext
  return $statusExitCode
}

function Invoke-MainComputerStartupAppDiagnostic([string]$RootPath, [switch]$RestartCli) {
  $session = Read-JsonFile (Get-StartSessionPath $RootPath)
  $validSession = ($null -ne $session -and $null -ne $session.launcher -and [int]$session.launcher.pid -gt 0 -and [string]$session.root -eq $RootPath)
  if (-not $validSession -and -not $RestartCli) {
    Write-Warning "No startup session was recorded; refusing an unverified diagnostic launch."
    return 1
  }
  $callerContainerRuntimeOverride = Get-MainComputerCallerContainerRuntimeOverride
  $launchContext = Resolve-MainComputerLaunchContext $RootPath
  # Reuse the environment recorded by this start, including the selected lane
  # and managed-service options, rather than reverting to source defaults.
  if ($validSession -and $null -ne $session.environment) {
    # A recorded startup session cannot override the current secure deployment
    # policy. Refuse a stale or pre-cutover session rather than start legacy HTTP.
    if (Test-MainComputerHardenedContext $launchContext) {
      $recordedContext = [pscustomobject]@{ environment = $session.environment }
      foreach ($name in @("MAIN_COMPUTER_DEPLOYMENT_MANAGED", "MAIN_COMPUTER_HARDENED_CANDIDATE", "MAIN_COMPUTER_PRIMARY_OWNER", "MAIN_COMPUTER_INSTALLATION_MODE", "MAIN_COMPUTER_AUTH_BOOTSTRAP_ENABLED", "MAIN_COMPUTER_AUTH_BOOTSTRAP_PORT", "MAIN_COMPUTER_CONTROL_PORT", "MAIN_COMPUTER_HEARTBEAT_PORT", "MAIN_COMPUTER_ONLYOFFICE_JWT_ENABLED")) {
        $selected = Get-LaunchEnvironmentValue $launchContext $name ""
        $recorded = Get-LaunchEnvironmentValue $recordedContext $name ""
        if ($selected -ne $recorded) {
          Write-Warning ("Recorded startup session differs from current hardened deployment: " + $name + ". Run normal start; refusing CLI-only downgrade or lane change.")
          return 1
        }
      }
      # Keep the freshly resolved security and routing policy authoritative,
      # including empty secret overrides. Restore other recorded launch options.
      foreach ($property in $session.environment.PSObject.Properties) {
        if ($property.Name -notmatch '^MAIN_COMPUTER_(DEPLOYMENT_MANAGED|HARDENED_CANDIDATE|PRIMARY_OWNER|INSTALLATION_MODE|AUTH_BOOTSTRAP_.*|CONTROL_PORT|HEARTBEAT_PORT|MAIN_LOG_.*|ONLYOFFICE_.*)$') {
          $launchContext.environment[$property.Name] = [string]$property.Value
        }
      }
    } else {
      $launchContext.environment = $session.environment
    }
  }
  Set-MainComputerLaunchEnvironment $launchContext
  Restore-MainComputerCallerContainerRuntimeOverride $launchContext $callerContainerRuntimeOverride
  $port = Get-LaunchEnvironmentValue $launchContext "MAIN_COMPUTER_CONTROL_PORT" "8765"
  if ([string]::IsNullOrWhiteSpace($port)) { $port = "8765" }
  $pythonCommand = if ($validSession) { [string]$session.launcher.file } else { [string]$launchContext.python }
  $launcherPid = if ($validSession) { [string]$session.launcher.pid } else { "0" }
  # CLI-only startup must recover the installation-scoped mail engine too.
  # Keep the same hardened policy as the normal startup; do not start Gofer
  # for legacy ingress or for a read-only diagnostic. Start is idempotent.
  if ($RestartCli -and (Test-MainComputerHardenedContext $launchContext)) {
    Write-Host "Ensuring managed Gofer email engine..."
    & $pythonCommand -m main_computer.gofer_service start --root $RootPath
    if ($LASTEXITCODE -ne 0) { Write-Warning "Gofer startup blocked; Email will report unavailable." }
  }
  $diagnosticArgs = @("-u", "-m", "main_computer.startup_app_diagnostic", "--root", $RootPath, "--port", $port, "--launcher-pid", $launcherPid)
  if ($RestartCli) { $diagnosticArgs += "--restart-cli" }
  # Inherit the actual console handles. Capturing native output in an exit
  # expression or PowerShell pipeline would hide the diagnostic traceback.
  $diagnostic = Start-Process -FilePath $pythonCommand -ArgumentList (Join-CommandLine $diagnosticArgs) -WorkingDirectory $RootPath -NoNewWindow -PassThru
  $diagnostic.WaitForExit()
  return $diagnostic.ExitCode
}

function Get-PidFromPayload([object]$Payload) {
  if ($null -eq $Payload) {
    return $null
  }
  if ($Payload -is [int] -or $Payload -is [long]) {
    if ([int64]$Payload -gt 0) {
      return [int]$Payload
    }
    return $null
  }
  $pidValue = $null
  try {
    $pidValue = $Payload.pid
  } catch {
    $pidValue = $null
  }
  if ($null -eq $pidValue) {
    return $null
  }
  try {
    $processId = [int]$pidValue
    if ($processId -gt 0) {
      return $processId
    }
  } catch {
    return $null
  }
  return $null
}

function Get-PidFromFile([string]$Path) {
  if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
    return $null
  }

  $raw = ""
  try {
    $raw = (Get-Content -LiteralPath $Path -Raw).Trim()
  } catch {
    Write-Warning "Could not read PID file ${Path}: $($_.Exception.Message)"
    return $null
  }

  if ([string]::IsNullOrWhiteSpace($raw)) {
    return $null
  }

  if ($raw.StartsWith("{")) {
    try {
      $payload = $raw | ConvertFrom-Json
      return Get-PidFromPayload $payload
    } catch {
      return $null
    }
  }

  try {
    $processId = [int]$raw.Split([Environment]::NewLine)[0].Trim()
    if ($processId -gt 0) {
      return $processId
    }
  } catch {
    return $null
  }
  return $null
}

function Get-PidFileCandidateMetadata([string]$PidFile) {
  $fileName = [System.IO.Path]::GetFileName($PidFile)

  switch -Exact ($fileName) {
    ".main_computer_service_supervisor.pid" {
      return [pscustomobject]@{ role = "supervisor"; order = 90 }
    }
    ".main_computer_main_log_service.pid" {
      return [pscustomobject]@{ role = "main-log"; order = 80 }
    }
    ".main_computer_auth_bootstrap.pid" {
      return [pscustomobject]@{ role = "auth"; order = 20 }
    }
    ".main_computer_executor_service.pid" {
      return [pscustomobject]@{ role = "executor"; order = 20 }
    }
    ".main_computer_applications_service.pid" {
      return [pscustomobject]@{ role = "applications"; order = 20 }
    }
    ".main_computer_viewport.pid" {
      return [pscustomobject]@{ role = "viewport"; order = 20 }
    }
    ".main_computer_heartbeat.pid" {
      return [pscustomobject]@{ role = "heartbeat"; order = 20 }
    }
    ".main_computer_nanojev_manager.pid" {
      return [pscustomobject]@{ role = "nanojev-manager"; order = 25 }
    }
    ".main_computer_dev_hub.pid" {
      return [pscustomobject]@{ role = "dev-hub"; order = 20 }
    }
    default {
      return [pscustomobject]@{ role = "pid-file"; order = 30 }
    }
  }
}

function Add-PidCandidate([hashtable]$Candidates, [object]$PidValue, [string]$Role, [string]$Source, [int]$Order, [bool]$AllowForeignMainComputer = $false, [string]$VerifiedCommandLine = "", [object]$VerifiedCreationDate = $null) {
  if ($null -eq $PidValue) {
    return
  }
  try {
    $processId = [int]$PidValue
  } catch {
    return
  }
  if ($processId -le 0 -or $processId -eq $PID) {
    return
  }

  $key = [string]$processId
  if (-not $Candidates.ContainsKey($key)) {
    $Candidates[$key] = [ordered]@{
      pid = $processId
      role = $Role
      sources = @($Source)
      order = $Order
      allow_foreign_main_computer = $AllowForeignMainComputer
      verified_command_line = $VerifiedCommandLine
      verified_creation_date = $VerifiedCreationDate
    }
    return
  }

  $existing = $Candidates[$key]
  if (-not [string]::IsNullOrWhiteSpace($VerifiedCommandLine) -and $null -ne $VerifiedCreationDate) {
    $existing.verified_command_line = $VerifiedCommandLine
    $existing.verified_creation_date = $VerifiedCreationDate
  }
  $existing.sources = @($existing.sources + $Source | Select-Object -Unique)
  if ($AllowForeignMainComputer) {
    $existing.allow_foreign_main_computer = $true
  }

  # A duplicate PID can arrive from the generic managed_pid_files list before
  # the supervisor-specific state/session source. Keep supervisor ownership and
  # its later stop order so child services are stopped first.
  if ($Role -eq "supervisor") {
    $existing.role = $Role
    $existing.order = $Order
    return
  }
  if ([string]$existing.role -eq "supervisor") {
    return
  }

  if ($Order -lt [int]$existing.order) {
    $existing.order = $Order
    $existing.role = $Role
  }
}

function Add-PidsFromSupervisorState([hashtable]$Candidates, [object]$State) {
  if ($null -eq $State) {
    return
  }

  try {
    Add-PidCandidate $Candidates $State.service.pid "supervisor" "runtime/service_supervisor/state.json service.pid" 90
  } catch {}

  $children = $null
  try {
    $children = $State.children
  } catch {
    $children = $null
  }
  if ($null -eq $children) {
    return
  }

  foreach ($property in $children.PSObject.Properties) {
    $name = [string]$property.Name
    $child = $property.Value
    try {
      $order = $(if ($name -eq "main-log") { 80 } else { 20 })
      Add-PidCandidate $Candidates $child.pid $name ("runtime/service_supervisor/state.json children." + $name + ".pid") $order
    } catch {}
  }
}


function Get-MainComputerManagedPorts([object]$LaunchContext) {
  $ports = New-Object System.Collections.Generic.List[int]
  if (Test-MainComputerHardenedContext $LaunchContext) {
    $lanePorts = @("MAIN_COMPUTER_CONTROL_PORT", "MAIN_COMPUTER_HEARTBEAT_PORT", "MAIN_COMPUTER_MAIN_LOG_PORT")
    if (-not (Test-MainComputerSecondaryContext $LaunchContext)) { $lanePorts += "MAIN_COMPUTER_AUTH_BOOTSTRAP_PORT" }
    foreach ($name in $lanePorts) { $ports.Add([int](Get-LaunchEnvironmentValue $LaunchContext $name)) }
    return @($ports)
  }

  # Only inspect ports assigned to the launch context being started/stopped.
  # Debug and Safe installs must not kill an Unleashed/dev server just because
  # it also looks like Main Computer. Unleashed still owns 8765/8766 and may
  # replace a dev listener on those ports by design.
  foreach ($value in @(
      (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_CONTROL_PORT" "8765"),
      (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HEARTBEAT_PORT" "8766"),
      (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_MAIN_LOG_PORT" "8767"),
      (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_AUTH_BOOTSTRAP_PORT" "8875"),
      # SLH ports are owned by the supervisor's SLH child or an independent
      # local service, never by the Viewport-wide port sweep.
      (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_DOCKER_VIEWPORT_PORT" ""),
      (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_HUB_PORT" "8871")
    )) {
    try {
      $port = [int]$value
      if ($port -gt 0 -and -not $ports.Contains($port)) {
        $ports.Add($port)
      }
    } catch {}
  }

  try {
    $rootPath = ConvertTo-StringValue (Get-LaunchEnvironmentValue $LaunchContext "MAIN_COMPUTER_INSTALL_ROOT" "") ""
    if (-not [string]::IsNullOrWhiteSpace($rootPath)) {
      foreach ($endpoint in @(Resolve-MainComputerDevHubEndpoints $rootPath $LaunchContext)) {
        try {
          $port = [int]$endpoint.port
          if ($port -gt 0 -and -not $ports.Contains($port)) {
            $ports.Add($port)
          }
        } catch {}
      }
    }
  } catch {}

  return @($ports)
}

# A substring is not an installation identity: main_computer_debug can share
# the prefix of main_computer. Never use that coincidence to stop another lane.
function Test-MainComputerExactRootMarker([string]$CommandLine, [string]$RootPath) {
  if ([string]::IsNullOrWhiteSpace($CommandLine)) { return $false }
  $normalized = $CommandLine.Replace("\", "/")
  $rootMarker = [regex]::Escape($RootPath.Replace("\", "/").TrimEnd('/'))
  return ($normalized -match ('(?i)(?:^|[\s"''])' + $rootMarker + '(?:$|[/\s"''])'))
}

function Test-MainComputerServiceCommandLine([string]$CommandLine, [string]$RootPath) {
  if ([string]::IsNullOrWhiteSpace($CommandLine)) {
    return $false
  }

  $normalizedCommand = $CommandLine.ToLowerInvariant()
  $normalizedRoot = $RootPath.ToLowerInvariant()
  $normalizedRootAlt = $normalizedRoot.Replace("\", "/")

  $hasRootMarker = (
    $normalizedCommand.Contains($normalizedRoot) -or
    $normalizedCommand.Contains($normalizedRootAlt)
  )

  $serviceMarkers = @(
    "main_computer.app_control",
    "main_computer.service_supervisor",
    "main_computer.main_log_service",
    "main_computer.auth_bootstrap_service",
    "main_computer.executor_service",
    "main_computer.applications_service",
    "main_computer.blockchain_service",
    "main_computer.slh.gateway_service",
    "tools.slh_managed_gateway",
    "main_computer.cli",
    "main_computer.exp_fdb_hub",
    "exp-fdb-hub.py"
  )

  $hasServiceMarker = $false
  foreach ($marker in $serviceMarkers) {
    if ($normalizedCommand.Contains($marker)) {
      $hasServiceMarker = $true
      break
    }
  }

  $hasPidFileMarker = $normalizedCommand.Contains(".main_computer_")

  return ($hasServiceMarker -or ($hasPidFileMarker -and $hasRootMarker))
}

function Get-NetstatListenRows {
  param([int[]]$Ports)

  $wantedPorts = @{}
  foreach ($port in $Ports) {
    if ($port -gt 0) {
      $wantedPorts[[string]$port] = $true
    }
  }

  if ($wantedPorts.Count -eq 0) {
    return @()
  }

  try {
    $lines = @(netstat -ano -p tcp 2>$null)
  } catch {
    return @()
  }

  $rows = @()
  foreach ($line in $lines) {
    if ($line -notmatch '^\s*TCP\s+(\S+)\s+\S+\s+LISTENING\s+(\d+)\s*$') {
      continue
    }

    $localEndpoint = [string]$matches[1]
    $pidText = [string]$matches[2]
    $portText = ""

    if ($localEndpoint -match '^\[(.*)\]:(\d+)$') {
      $portText = [string]$matches[2]
    } elseif ($localEndpoint -match '^(.*):(\d+)$') {
      $portText = [string]$matches[2]
    } else {
      continue
    }

    if (-not $wantedPorts.ContainsKey($portText)) {
      continue
    }

    try {
      $rows += [pscustomobject]@{
        LocalPort = [int]$portText
        OwningProcess = [int]$pidText
      }
    } catch {
      continue
    }
  }

  return $rows
}

function Test-MainComputerSeparatelyOwnedSLH([string]$CommandLine) {
  if ([string]::IsNullOrWhiteSpace($CommandLine)) {
    return $false
  }
  $normalized = $CommandLine.ToLowerInvariant()
  return ($normalized.Contains("main_computer.slh.gateway_service") -or
          $normalized.Contains("tools.slh_managed_gateway") -or
          $normalized.Contains("main_computer.slh.local_service"))
}

function Add-CurrentMainComputerProcessCandidates([hashtable]$Candidates, [string]$RootPath, [object]$LaunchContext) {
  # start_v2/stop_v2 are intended to clear the app that is actually running now,
  # even when stale PID/session files no longer point at it.  Add live
  # Main Computer service processes and known app-port listeners as force-kill
  # candidates before launch or shutdown.
  try {
    $processes = @(Get-CimInstance Win32_Process -ErrorAction Stop)
  } catch {
    $processes = @()
  }

  foreach ($process in $processes) {
    $commandLine = [string]$process.CommandLine
    if ((Test-MainComputerHardenedContext $LaunchContext) -and (-not (Test-MainComputerExactRootMarker $commandLine $RootPath))) { continue }
    # A gateway carrying the exact checkout --root is ours even when the
    # supervisor state is gone.  Do not adopt local_service merely by name:
    # it has no --root marker and requires a separate owner proof.
    if (Test-MainComputerSeparatelyOwnedSLH $commandLine) {
      if (Test-MainComputerOwnedSLHGateway $commandLine $RootPath) {
        Add-PidCandidate $Candidates $process.ProcessId "slh" "verified live gateway for this checkout" 20 $false $commandLine $process.CreationDate
      }
      continue
    }
    if ((Test-MainComputerServiceCommandLine $commandLine $RootPath) -and (Test-OwnedMainComputerPid ([int]$process.ProcessId) $RootPath $commandLine)) {
      $processName = [string]$process.Name
      if ($processName -match '^(python|pythonw)\.exe$') {
        $isSupervisor = ($commandLine.ToLowerInvariant().Contains("main_computer.app_control") -and
                         $commandLine -match '(?i)(?:^|\s)bootstrap(?:\s|$)')
        if ($isSupervisor) {
          Add-PidCandidate $Candidates $process.ProcessId "supervisor" "verified live supervisor bootstrap for this tree" 90 $false $commandLine $process.CreationDate
        } else {
          Add-PidCandidate $Candidates $process.ProcessId "current-main-computer-service" "live Main Computer service command line for this tree" 10 $true
        }
      }
    }
  }

  foreach ($row in @(Get-NetstatListenRows -Ports (Get-MainComputerManagedPorts $LaunchContext))) {
    $processId = [int]$row.OwningProcess
    if ($processId -le 0 -or $processId -eq $PID) {
      continue
    }

    $commandLine = Get-ProcessCommandLine $processId
    if ((Test-MainComputerHardenedContext $LaunchContext) -and (-not (Test-MainComputerExactRootMarker $commandLine $RootPath))) { continue }
    if (Test-MainComputerSeparatelyOwnedSLH $commandLine) {
      continue
    }
    $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
    $processName = ""
    if ($null -ne $process) {
      $processName = [string]$process.ProcessName
    }

    if ((Test-MainComputerServiceCommandLine $commandLine $RootPath) -or ([string]::IsNullOrWhiteSpace($commandLine) -and $processName -like "python*")) {
      Add-PidCandidate $Candidates $processId "current-main-computer-port-listener" ("listener on Main Computer port " + [string]$row.LocalPort) 5 $true
    }
  }
}

function Get-ProcessCommandLine([int]$ProcessId) {
  # A transient CIM failure/empty CommandLine is not proof that the process
  # changed owners. Retry before falling back to a verified prior identity.
  for ($attempt = 0; $attempt -lt 3; $attempt++) {
    try {
      $proc = Get-CimInstance Win32_Process -Filter ("ProcessId = " + $ProcessId) -ErrorAction Stop
      if ($null -ne $proc -and -not [string]::IsNullOrWhiteSpace([string]$proc.CommandLine)) {
        return [string]$proc.CommandLine
      }
    } catch {}
    if (-not (Test-ProcessStillRunning $ProcessId)) { return $null }
    if ($attempt -lt 2) { Start-Sleep -Milliseconds 150 }
  }
  return $null
}

function Test-OwnedMainComputerPid([int]$ProcessId, [string]$RootPath, [string]$CommandLine) {
  if ([string]::IsNullOrWhiteSpace($CommandLine)) {
    return $true
  }

  $normalizedCommand = $CommandLine.ToLowerInvariant()
  $normalizedRoot = $RootPath.ToLowerInvariant()
  $normalizedRootAlt = $normalizedRoot.Replace("\", "/")

  $hasMainComputerMarker = (
    $normalizedCommand.Contains("main_computer") -or
    $normalizedCommand.Contains("main-computer") -or
    $normalizedCommand.Contains(".main_computer_")
  )
  $hasRootMarker = (
    $normalizedCommand.Contains($normalizedRoot) -or
    $normalizedCommand.Contains($normalizedRootAlt)
  )

  return ($hasMainComputerMarker -and $hasRootMarker)
}

function Test-ProcessStillRunning([int]$ProcessId) {
  return ($null -ne (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue))
}

function Wait-ProcessGone([int]$ProcessId, [int]$TimeoutSeconds = 5) {
  $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
  do {
    if (-not (Test-ProcessStillRunning $ProcessId)) {
      return $true
    }
    Start-Sleep -Milliseconds 250
  } while ((Get-Date) -lt $deadline)

  return (-not (Test-ProcessStillRunning $ProcessId))
}

function Invoke-ProcessKill([int]$ProcessId, [bool]$StopTree = $true) {
  $output = ""
  $exitCode = $null

  if (($IsWindows) -or ($env:OS -eq "Windows_NT")) {
    try {
      # Stop the supervisor process alone; its child services must be handled
      # only after its restart loop is gone.  Keep /T for normal child trees.
      $killArgs = @("/PID", [string]$ProcessId)
      if ($StopTree) { $killArgs += "/T" }
      $killArgs += "/F"
      $output = (& taskkill.exe @killArgs 2>&1 | Out-String).Trim()
      $exitCode = $LASTEXITCODE
    } catch {
      $output = $_.Exception.Message
      $exitCode = 1
    }
  } else {
    try {
      Stop-Process -Id $ProcessId -Force -ErrorAction Stop
      $output = "Stop-Process succeeded"
      $exitCode = 0
    } catch {
      $output = $_.Exception.Message
      $exitCode = 1
    }
  }

  return [ordered]@{
    exit_code = $exitCode
    output = $output
  }
}

# Capture the identity evidence BEFORE taskkill changes it. Emit actionable
# console lines and retain the identical record in stop-report JSON.
function Get-UnverifiedPidDiagnostic([object]$Candidate, [object]$PreviousResult, [string]$RootPath) {
  $processId = [int]$Candidate.pid
  $role = [string]$Candidate.role
  $diag = [ordered]@{
    pid = $processId
    role = $role
    prior_state = [string]$PreviousResult.state
    prior_error = [string]$PreviousResult.error
    prior_reason = [string]$PreviousResult.reason
    sources = @($Candidate.sources)
    expected_root = $RootPath
    previous_command_line = [string]$PreviousResult.command_line
    discovery_command_line = [string](Get-ObjectPropertyValue $Candidate "verified_command_line" "")
    discovery_creation_date = [string](Get-ObjectPropertyValue $Candidate "verified_creation_date" "")
    live_command_line = ""
    live_executable = ""
    live_name = ""
    live_creation_date = ""
    live_parent_pid = $null
    live_cim_state = "not-queried"
    live_process_present = (Test-ProcessStillRunning $processId)
    main_computer_marker_and_root_match = $null
    gateway_identity = $null
    discovery_gateway_identity = $null
    live_matches_discovery_creation = $null
  }
  try {
    $live = Get-CimInstance Win32_Process -Filter ("ProcessId = " + $processId) -ErrorAction Stop
    if ($null -eq $live) {
      $diag.live_cim_state = "not-present"
    } else {
      $diag.live_cim_state = "present"
      $diag.live_command_line = [string]$live.CommandLine
      $diag.live_executable = [string]$live.ExecutablePath
      $diag.live_name = [string]$live.Name
      $diag.live_creation_date = [string]$live.CreationDate
      $diag.live_parent_pid = [int]$live.ParentProcessId
      if (-not [string]::IsNullOrWhiteSpace($diag.live_command_line)) {
        $diag.main_computer_marker_and_root_match = [bool](Test-OwnedMainComputerPid $processId $RootPath $diag.live_command_line)
      }
      if (-not [string]::IsNullOrWhiteSpace($diag.discovery_creation_date) -and -not [string]::IsNullOrWhiteSpace($diag.live_creation_date)) {
        try {
          $diag.live_matches_discovery_creation = ([math]::Abs((([datetime]$live.CreationDate).ToUniversalTime() -
              ([datetime](Get-ObjectPropertyValue $Candidate "verified_creation_date" $null)).ToUniversalTime()).TotalMilliseconds) -lt 1000)
        } catch { $diag.live_matches_discovery_creation = "comparison-failed: " + $_.Exception.Message }
      }
    }
  } catch {
    $diag.live_cim_state = "query-failed: " + $_.Exception.Message
  }
  if ($role -in @("slh", "slh-supervised-orphan")) {
    $diag.discovery_gateway_identity = Get-MainComputerSLHGatewayIdentityFacts $diag.discovery_command_line $RootPath
    $diag.gateway_identity = Get-MainComputerSLHGatewayIdentityFacts $diag.live_command_line $RootPath
  }
  return $diag
}

function Write-UnverifiedPidDiagnostic([object]$Diagnostic) {
  # One warning explains the decision.  The subsequent lines are ordinary
  # console output, so a user can paste them with the stop report.
  Write-Warning ("PID IDENTITY DIAGNOSTIC pid={0} role={1} state={2} reason={3}" -f
    $Diagnostic.pid, $Diagnostic.role, $Diagnostic.prior_state, $Diagnostic.prior_reason)
  Write-Host ("  source: " + (@($Diagnostic.sources) -join "; "))
  Write-Host ("  expected checkout: " + [string]$Diagnostic.expected_root)
  Write-Host ("  prior command: " + [string]$Diagnostic.previous_command_line)
  Write-Host ("  discovered command: " + [string]$Diagnostic.discovery_command_line)
  Write-Host ("  discovered creation: " + [string]$Diagnostic.discovery_creation_date)
  Write-Host ("  current CIM: " + [string]$Diagnostic.live_cim_state)
  Write-Host ("  live PID visible to Get-Process: " + [string]$Diagnostic.live_process_present)
  Write-Host ("  live executable/name: " + [string]$Diagnostic.live_executable + " / " + [string]$Diagnostic.live_name)
  Write-Host ("  live created/parent: " + [string]$Diagnostic.live_creation_date + " / " + [string]$Diagnostic.live_parent_pid)
  Write-Host ("  same creation as discovery: " + [string]$Diagnostic.live_matches_discovery_creation)
  Write-Host ("  live command: " + [string]$Diagnostic.live_command_line)
  $markerDecision = $(if ($null -eq $Diagnostic.main_computer_marker_and_root_match) { "not-evaluated (live command unavailable)" } else { [string]$Diagnostic.main_computer_marker_and_root_match })
  Write-Host ("  main-computer marker + root: " + $markerDecision)
  if ($null -ne $Diagnostic.discovery_gateway_identity) {
    $d = $Diagnostic.discovery_gateway_identity
    Write-Host ("  discovery gateway decision: {0}; module={1}; --root={2}; root-matches={3}; actual-root={4}" -f
      $d.reason, $d.gateway_module_present, $d.root_argument_present, $d.root_matches, $d.actual_root)
  }
  if ($null -ne $Diagnostic.gateway_identity) {
    $g = $Diagnostic.gateway_identity
    Write-Host ("  gateway decision: {0}; module={1}; --root={2}; root-matches={3}; actual-root={4}" -f
      $g.reason, $g.gateway_module_present, $g.root_argument_present, $g.root_matches, $g.actual_root)
  }
  if (-not [string]::IsNullOrWhiteSpace([string]$Diagnostic.prior_error)) {
    Write-Host ("  previous error: " + [string]$Diagnostic.prior_error)
  }
}

function Force-StopUnverifiedPid([object]$Candidate, [object]$PreviousResult, [string]$RootPath) {
  # Explicit shared start/stop policy. PID-file/scan candidates may be stale
  # or reused: this CAN kill an unrelated process. Requested operator override.
  $processId = [int]$Candidate.pid
  $role = [string]$Candidate.role
  $identityDiagnostic = Get-UnverifiedPidDiagnostic $Candidate $PreviousResult $RootPath
  # Supervisors and their descendants can exit while identity diagnostics are
  # assembled. Never warn that we are *killing* an already-absent PID.
  if ($processId -gt 0 -and $processId -ne $PID -and -not (Test-ProcessStillRunning $processId)) {
    Write-Host "STOP: PID $processId ($role) exited before forced termination; no kill required."
    return [ordered]@{ pid = $processId; role = $role; sources = $Candidate.sources; state = "not-running"; reason = "exited-before-forced-termination"; identity_verified = $false; prior_state = [string]$PreviousResult.state; identity_diagnostic = $identityDiagnostic }
  }
  Write-UnverifiedPidDiagnostic $identityDiagnostic
  if ($processId -le 0 -or $processId -eq $PID) {
    Write-Warning "FORCED STOP: invalid or self PID $processId ($role); cannot kill launcher, continuing."
    return [ordered]@{ pid = $processId; role = $role; sources = $Candidate.sources; state = "force-termination-failed"; identity_verified = $false; prior_state = [string]$PreviousResult.state; identity_diagnostic = $identityDiagnostic }
  }
  Write-Warning ("FORCED STOP: killing unverified PID $processId ($role); prior state: " + [string]$PreviousResult.state)
  $attempts = @()
  for ($attempt = 1; $attempt -le 2; $attempt++) {
    try {
      $killResult = Invoke-ProcessKill $processId ($role -ne "supervisor")
      $gone = Wait-ProcessGone $processId 5
      $attempts += [ordered]@{ attempt = $attempt; exit_code = $killResult.exit_code; output = $killResult.output; process_gone_after_attempt = $gone }
      if ($gone) {
        return [ordered]@{ pid = $processId; role = $role; sources = $Candidate.sources; state = "terminated-unverified"; identity_verified = $false; prior_state = [string]$PreviousResult.state; prior_error = [string]$PreviousResult.error; attempts = $attempts; identity_diagnostic = $identityDiagnostic }
      }
    } catch {
      $attempts += [ordered]@{ attempt = $attempt; error = $_.Exception.Message }
    }
  }
  Write-Warning "FORCED STOP: PID $processId ($role) could not be killed. Continuing shutdown anyway."
  return [ordered]@{ pid = $processId; role = $role; sources = $Candidate.sources; state = "force-termination-failed"; identity_verified = $false; prior_state = [string]$PreviousResult.state; prior_error = [string]$PreviousResult.error; attempts = $attempts; identity_diagnostic = $identityDiagnostic }
}

function Stop-OnePid([object]$Candidate, [string]$RootPath) {
  $processId = [int]$Candidate.pid
  $role = [string]$Candidate.role
  $sourceText = ([string[]]$Candidate.sources) -join "; "

  $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
  if ($null -eq $process) {
    return [ordered]@{
      pid = $processId
      role = $role
      state = "not-running"
      sources = $Candidate.sources
    }
  }

  $commandLine = Get-ProcessCommandLine $processId
  if ($role -in @("slh", "slh-supervised-orphan")) {
    # During live Windows shutdown, CIM may briefly return no CommandLine.
    # Reuse an earlier verified gateway identity ONLY if CIM's creation time
    # confirms that this is the same process, never on PID alone.
    if ([string]::IsNullOrWhiteSpace($commandLine)) {
      $cachedCommand = [string](Get-ObjectPropertyValue $Candidate "verified_command_line" "")
      $cachedCreated = Get-ObjectPropertyValue $Candidate "verified_creation_date" $null
      if (-not [string]::IsNullOrWhiteSpace($cachedCommand) -and $null -ne $cachedCreated) {
        try {
          $liveIdentity = Get-CimInstance Win32_Process -Filter ("ProcessId = " + $processId) -ErrorAction Stop
          if ($null -ne $liveIdentity -and $null -ne $liveIdentity.CreationDate -and
              ([math]::Abs((([datetime]$liveIdentity.CreationDate).ToUniversalTime() -
                ([datetime]$cachedCreated).ToUniversalTime()).TotalMilliseconds) -lt 1000) -and
              (Test-MainComputerOwnedSLHGateway $cachedCommand $RootPath)) {
            $commandLine = $cachedCommand
            Write-Host "SLH IDENTITY: PID $processId live command line unreadable; same CIM creation date verified, using discovery command line."
          }
        } catch {
          # Do not invent identity on a failed CIM recheck.  Forced policy will
          # log live and cached inputs before attempting taskkill.
        }
      }
    }
    # The discovery pass precedes supervisor shutdown. Stopping the
    # supervisor may itself stop this gateway before the later CIM lookup.
    # That is success, not a lost-ownership failure requiring a forced kill.
    # Check process existence again after the command-line retry and cached
    # identity recheck, since either may have outlived the gateway.
    if (-not (Test-ProcessStillRunning $processId)) {
      Write-Host "SLH STOP: PID $processId exited before identity recheck completed; no kill required."
      return [ordered]@{ pid = $processId; role = $role; state = "not-running"; reason = "exited-during-identity-recheck"; sources = $Candidate.sources }
    }
    $gatewayFacts = Get-MainComputerSLHGatewayIdentityFacts $commandLine $RootPath
    if (-not $gatewayFacts.owned) {
      return [ordered]@{ pid = $processId; role = $role; state = "skipped-not-owned"; reason = $gatewayFacts.reason; sources = $Candidate.sources; command_line = $commandLine }
    }
  }
  if ($role -eq "slh-local-orphan" -and
      -not (Test-MainComputerOwnedSLHLocalService $processId $RootPath)) {
    return [ordered]@{ pid = $processId; role = $role; state = "skipped-not-owned"; reason = "local-service-module-or-virtualenv-mismatch"; sources = $Candidate.sources; command_line = $commandLine }
  }
  if ($role -eq "slh-boot-child") {
    try {
      $live = Get-CimInstance Win32_Process -Filter ("ProcessId = " + $processId) -ErrorAction Stop
      if ($null -eq $live -or [string]$live.CreationDate -ne [string]$Candidate.creation_date -or
          -not ([string]$live.CommandLine).ToLowerInvariant().Contains("main_computer.slh.local_service")) {
        return [ordered]@{ pid = $processId; role = $role; state = "skipped-not-owned"; sources = $Candidate.sources; command_line = $commandLine }
      }
    } catch {
      return [ordered]@{ pid = $processId; role = $role; state = "skipped-not-owned"; sources = $Candidate.sources; command_line = $commandLine }
    }
  }
  $allowForeignMainComputer = $false
  try {
    $allowForeignMainComputer = [bool]$Candidate.allow_foreign_main_computer
  } catch {
    $allowForeignMainComputer = $false
  }

  $verifiedSupervisor = $true
  if ($role -eq "supervisor") {
    # The live scan established supervisor identity using Win32_Process.
    # Revalidate against the SAME source: Get-Process.StartTime may be denied
    # or disagree with CIM CreationDate even while the original PID is alive.
    # Never turn a stale/recycled PID into permission to kill a new process.
    $cachedCommand = [string](Get-ObjectPropertyValue $Candidate "verified_command_line" "")
    $cachedCreated = Get-ObjectPropertyValue $Candidate "verified_creation_date" $null
    if (-not [string]::IsNullOrWhiteSpace($cachedCommand) -and $null -ne $cachedCreated) {
      $liveIdentity = $null
      $identityError = ""
      for ($identityAttempt = 0; $identityAttempt -lt 3; $identityAttempt++) {
        try {
          $liveIdentity = Get-CimInstance Win32_Process -Filter ("ProcessId = " + $processId) -ErrorAction Stop
          if ($null -ne $liveIdentity) { break }
        } catch {
          $identityError = $_.Exception.Message
        }
        if (-not (Test-ProcessStillRunning $processId)) {
          return [ordered]@{ pid = $processId; role = $role; state = "not-running"; sources = $Candidate.sources }
        }
        if ($identityAttempt -lt 2) { Start-Sleep -Milliseconds 150 }
      }
      if ($null -eq $liveIdentity) {
        if (-not (Test-ProcessStillRunning $processId)) {
          return [ordered]@{ pid = $processId; role = $role; state = "not-running"; sources = $Candidate.sources }
        }
        Write-Warning "Supervisor PID $processId is still present but CIM identity recheck failed ($identityError); refusing to kill it."
        return [ordered]@{ pid = $processId; role = $role; state = "skipped-unverified"; sources = $Candidate.sources }
      }
      # Missing/unparseable creation times are NOT proof of a recycled PID.
      # Fail closed instead of allowing the child services to be stopped.
      if ($null -eq $liveIdentity.CreationDate) {
        Write-Warning "Supervisor PID $processId returned no creation time; refusing to stop its children."
        return [ordered]@{ pid = $processId; role = $role; state = "skipped-unverified"; sources = $Candidate.sources }
      }
      $sameProcess = $false
      try {
        $sameProcess = ([math]::Abs((([datetime]$liveIdentity.CreationDate).ToUniversalTime() -
                         ([datetime]$cachedCreated).ToUniversalTime()).TotalMilliseconds) -lt 1000)
      } catch {
        Write-Warning "Supervisor PID $processId creation time could not be compared: $($_.Exception.Message)"
        return [ordered]@{ pid = $processId; role = $role; state = "skipped-unverified"; sources = $Candidate.sources }
      }
      if (-not $sameProcess) {
        # The previous supervisor exited and its PID was reused. If the new
        # owner is not a Main Computer supervisor, this is a successful no-op;
        # if it is another supervisor, keep the child-shutdown guard engaged.
        $newCommand = [string]$liveIdentity.CommandLine
        # A replacement PID with an unreadable command line might still be an
        # active supervisor. Do not assume foreign ownership from missing data.
        if ([string]::IsNullOrWhiteSpace($newCommand)) {
          Write-Warning "Supervisor PID $processId was reused, but the new process command line is unavailable; refusing to stop its children."
          return [ordered]@{ pid = $processId; role = $role; state = "skipped-unverified"; sources = $Candidate.sources }
        }
        $newIsSupervisor = ((Test-OwnedMainComputerPid $processId $RootPath $newCommand) -and
          -not [string]::IsNullOrWhiteSpace($newCommand) -and
          ($newCommand.ToLowerInvariant().Contains("main_computer.service_supervisor") -or
           ($newCommand.ToLowerInvariant().Contains("main_computer.app_control") -and
            $newCommand -match '(?i)(?:^|\s)bootstrap(?:\s|$)')))
        if (-not $newIsSupervisor) {
          return [ordered]@{ pid = $processId; role = $role; state = "skipped-not-owned"; sources = $Candidate.sources; command_line = $newCommand }
        }
        Write-Warning "Supervisor PID $processId was replaced by a new supervisor since discovery; refusing to stop its children."
        return [ordered]@{ pid = $processId; role = $role; state = "skipped-unverified"; sources = $Candidate.sources }
      }
      # An intermittent empty CommandLine does not invalidate the earlier
      # owner proof once CreationDate establishes this is the same process.
      if ([string]::IsNullOrWhiteSpace($commandLine)) { $commandLine = $cachedCommand }
    }
    $normalizedCommand = ([string]$commandLine).ToLowerInvariant()
    $verifiedSupervisor = ((Test-OwnedMainComputerPid $processId $RootPath $commandLine) -and
      -not [string]::IsNullOrWhiteSpace($commandLine) -and
      ($normalizedCommand.Contains("main_computer.service_supervisor") -or
       ($normalizedCommand.Contains("main_computer.app_control") -and
        $commandLine -match '(?i)(?:^|\s)bootstrap(?:\s|$)')))
  }
  if (-not $verifiedSupervisor -or (-not $allowForeignMainComputer -and -not (Test-OwnedMainComputerPid $processId $RootPath $commandLine))) {
    Write-Warning "Skipping PID $processId for ${role}; it no longer looks like this Main Computer tree. Source: $sourceText"
    return [ordered]@{
      pid = $processId
      role = $role
      reason = "main-computer-checkout-or-supervisor-identity-mismatch"
      state = $(if ($role -eq "supervisor" -and [string]::IsNullOrWhiteSpace($commandLine)) { "skipped-unverified" } else { "skipped-not-owned" })
      sources = $Candidate.sources
      command_line = $commandLine
    }
  }

  $attempts = @()
  $lastResult = $null

  for ($attempt = 1; $attempt -le 2; $attempt++) {
    $lastResult = Invoke-ProcessKill $processId ($role -ne "supervisor")
    $gone = Wait-ProcessGone $processId 5
    $attempts += [ordered]@{
      attempt = $attempt
      exit_code = $lastResult.exit_code
      output = $lastResult.output
      process_gone_after_attempt = $gone
    }

    if ($gone) {
      return [ordered]@{
        pid = $processId
        role = $role
        state = $(if ($lastResult.exit_code -eq 0) { "terminated" } else { "terminated-after-check" })
        exit_code = $lastResult.exit_code
        sources = $Candidate.sources
        command_line = $commandLine
        allow_foreign_main_computer = $allowForeignMainComputer
        output = $lastResult.output
        attempts = $attempts
      }
    }

    if ($attempt -lt 2) {
      Start-Sleep -Seconds 1
    }
  }

  return [ordered]@{
    pid = $processId
    role = $role
    state = "termination-attempted"
    exit_code = $lastResult.exit_code
    sources = $Candidate.sources
    command_line = $commandLine
    allow_foreign_main_computer = $allowForeignMainComputer
    output = $lastResult.output
    attempts = $attempts
  }
}

function Remove-ManagedRuntimeFiles([string]$RootPath, [object]$Session, [string]$ControlRoot = "") {
  $paths = New-Object System.Collections.Generic.List[string]

  foreach ($relative in @(
      ".main_computer_service_supervisor.pid",
      ".main_computer_main_log_service.pid",
      ".main_computer_auth_bootstrap.pid",
      ".main_computer_nanojev_manager.pid",
      ".main_computer_viewport.pid",
      ".main_computer_heartbeat.pid",
      ".main_computer_executor_service.pid",
      ".main_computer_applications_service.pid",
      ".main_computer_dev_hub.pid"
    )) {
    $paths.Add((Join-Path $RootPath $relative))
  }

  if (-not [string]::IsNullOrWhiteSpace($ControlRoot) -and $ControlRoot -ne $RootPath) {
    foreach ($relative in @(
        ".main_computer_viewport.pid",
        ".main_computer_heartbeat.pid"
      )) {
      $paths.Add((Join-Path $ControlRoot $relative))
    }
  }

  if ($null -ne $Session) {
    try {
      foreach ($path in $Session.managed_pid_files) {
        if (-not [string]::IsNullOrWhiteSpace([string]$path)) {
          $paths.Add([string]$path)
        }
      }
    } catch {}
  }

  $removed = @()
  foreach ($path in ($paths | Select-Object -Unique)) {
    try {
      if (Test-Path -LiteralPath $path -PathType Leaf) {
        Remove-Item -LiteralPath $path -Force
        $removed += $path
      }
    } catch {
      Write-Warning "Could not remove runtime PID file ${path}: $($_.Exception.Message)"
    }
  }
  return $removed
}

function Get-DockerStacks([string]$RootPath, [object]$Session) {
  $stacks = @()
  if ($null -ne $Session) {
    try {
      foreach ($stack in $Session.docker_stacks) {
        $stacks += $stack
      }
    } catch {}
  }

  if ($stacks.Count -gt 0) {
    return $stacks
  }

  $applicationsProject = Get-SafeDockerName `
    (Get-EnvFirstValue @("MAIN_COMPUTER_APPLICATIONS_COMPOSE_PROJECT") "main-computer-applications") `
    "main-computer-applications"

  $devComposeProject = Get-SafeDockerName `
    (Get-EnvFirstValue @("MAIN_COMPUTER_DEV_COMPOSE_PROJECT", "MAIN_COMPUTER_EXECUTOR_COMPOSE_PROJECT") "main-computer-unleashed") `
    "main-computer-unleashed"

  $localPlatformProject = Get-SafeDockerName `
    (Get-EnvFirstValue @("MAIN_COMPUTER_LOCAL_PLATFORM_COMPOSE_PROJECT") "main-computer-local-platform-unleashed") `
    "main-computer-local-platform-unleashed"
  $localPlatformCompose = Get-EnvFirstValue @("MAIN_COMPUTER_LOCAL_PLATFORM_GENERATED_COMPOSE_PATH") ""
  $nanoJevProject = Get-SafeDockerName `
    (Get-EnvFirstValue @("MAIN_COMPUTER_NANOJEV_COMPOSE_PROJECT") "main-computer-nanojev") `
    "main-computer-nanojev"

  return @(
    [pscustomobject]@{
      name = "nanojev"
      docker_command = "docker"
      compose_file = Join-Path $RootPath "docker-compose.nanojev.yml"
      project_name = $nanoJevProject
      env_file = $null
    },
    [pscustomobject]@{
      name = "executor-and-blockchain-unleashed"
      docker_command = "docker"
      compose_file = Join-Path $RootPath "docker-compose.dev.yml"
      project_name = $devComposeProject
      env_file = $null
    },
    [pscustomobject]@{
      name = "local-platform"
      docker_command = "docker"
      compose_file = $localPlatformCompose
      project_name = $localPlatformProject
      env_file = $null
    },
    [pscustomobject]@{
      name = "applications"
      docker_command = "docker"
      compose_file = Join-Path $RootPath "docker-compose.applications.yml"
      project_name = $applicationsProject
      env_file = Join-Path $RootPath "runtime\applications_service\applications.env"
    }
  )
}

function Invoke-DockerCommand([string]$DockerCommand, [string[]]$Arguments) {
  $output = ""
  $exitCode = $null
  try {
    $output = (& $DockerCommand @Arguments 2>&1 | Out-String).Trim()
    $exitCode = $LASTEXITCODE
  } catch {
    $output = $_.Exception.Message
    $exitCode = 1
  }

  return [ordered]@{
    exit_code = $exitCode
    output = $output
  }
}

function Get-DockerComposeBaseArgs([object]$Stack) {
  $args = @("compose")

  $projectName = [string]$Stack.project_name
  if (-not [string]::IsNullOrWhiteSpace($projectName)) {
    $args += @("--project-name", $projectName)
  }

  $envFile = [string]$Stack.env_file
  if (-not [string]::IsNullOrWhiteSpace($envFile) -and (Test-Path -LiteralPath $envFile -PathType Leaf)) {
    $args += @("--env-file", $envFile)
  }

  $args += @("-f", [string]$Stack.compose_file)
  return $args
}

function Test-DockerComposeStackGone([string]$DockerCommand, [string[]]$BaseArgs) {
  $psArgs = @($BaseArgs + @("ps", "-a", "-q"))
  $result = Invoke-DockerCommand $DockerCommand $psArgs
  $containerIds = @()
  if (-not [string]::IsNullOrWhiteSpace([string]$result.output)) {
    $containerIds = @(
      ([string]$result.output -split "\r?\n") |
        ForEach-Object { $_.Trim() } |
        Where-Object { $_ -match "^[0-9a-fA-F]{12,64}$" }
    )
  }

  return [ordered]@{
    state = $(if (($result.exit_code -eq 0) -and ($containerIds.Count -eq 0)) { "gone" } else { "present" })
    exit_code = $result.exit_code
    output = $result.output
    container_ids = $containerIds
  }
}

function Wait-DockerComposeStackGone([string]$DockerCommand, [string[]]$BaseArgs, [int]$TimeoutSeconds) {
  $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
  $lastCheck = $null

  do {
    $lastCheck = Test-DockerComposeStackGone $DockerCommand $BaseArgs
    if ([string]$lastCheck.state -eq "gone") {
      return [ordered]@{
        state = "gone"
        timeout_seconds = $TimeoutSeconds
        last_check = $lastCheck
      }
    }

    Start-Sleep -Seconds 2
  } while ((Get-Date) -lt $deadline)

  return [ordered]@{
    state = "containers-remain"
    timeout_seconds = $TimeoutSeconds
    last_check = $lastCheck
  }
}

function Invoke-DockerComposeDown([object]$Stack) {
  $name = [string]$Stack.name
  $dockerCommand = [string]$Stack.docker_command
  if ([string]::IsNullOrWhiteSpace($dockerCommand)) {
    $dockerCommand = "docker"
  }

  $composeFile = [string]$Stack.compose_file
  if ([string]::IsNullOrWhiteSpace($composeFile) -or -not (Test-Path -LiteralPath $composeFile -PathType Leaf)) {
    return [ordered]@{
      name = $name
      state = "skipped-missing-compose-file"
      compose_file = $composeFile
    }
  }

  $baseArgs = Get-DockerComposeBaseArgs $Stack
  $downArgs = @($baseArgs + @("down", "--remove-orphans", "--timeout", "30"))
  $attempts = @()
  $lastWait = $null

  for ($attempt = 1; $attempt -le 3; $attempt++) {
    $result = Invoke-DockerCommand $dockerCommand $downArgs
    $attempts += [ordered]@{
      attempt = $attempt
      exit_code = $result.exit_code
      output = $result.output
    }

    $waitSeconds = $(if ($result.exit_code -eq 0) { 60 } else { 20 })
    $lastWait = Wait-DockerComposeStackGone $dockerCommand $baseArgs $waitSeconds
    if ([string]$lastWait.state -eq "gone") {
      return [ordered]@{
        name = $name
        state = $(if ($result.exit_code -eq 0) { "down" } else { "down-after-wait" })
        docker_command = $dockerCommand
        arguments = $downArgs
        exit_code = $result.exit_code
        attempts = $attempts
        final_check = $lastWait
      }
    }

    if ($attempt -lt 3) {
      Start-Sleep -Seconds 3
    }
  }

  return [ordered]@{
    name = $name
    state = "down-failed"
    docker_command = $dockerCommand
    arguments = $downArgs
    exit_code = $attempts[-1].exit_code
    attempts = $attempts
    final_check = $lastWait
  }
}

function Stop-MainComputer([string]$RootPath, [bool]$SkipDocker = $false, [bool]$ForceShutdown = $false) {
  $callerContainerRuntimeOverride = Get-MainComputerCallerContainerRuntimeOverride
  $runtime = Get-StartStopRuntime $RootPath
  Ensure-Directory $runtime

  $launchContext = Resolve-MainComputerLaunchContext $RootPath
  Set-MainComputerLaunchEnvironment $launchContext
  Restore-MainComputerCallerContainerRuntimeOverride $launchContext $callerContainerRuntimeOverride
  $controlRoot = Get-ControlRoot $RootPath $launchContext

  # Gofer follows app lifecycle even for the normal app-only stop. Its
  # named data volume and container are retained (never down -v).
  & ([string]$launchContext.python) -m main_computer.gofer_service stop --root $RootPath
  if ($LASTEXITCODE -ne 0) { Write-Warning "Gofer did not report a clean stop; inspect managed service status." }

  $stopOnlyOfficeOnStop = Get-LaunchEnvironmentValue $launchContext "MAIN_COMPUTER_ONLYOFFICE_STOP_ON_STOP" "0"
  if ($stopOnlyOfficeOnStop -eq "1" -or $stopOnlyOfficeOnStop -eq "true" -or $stopOnlyOfficeOnStop -eq "yes") {
    Invoke-MainComputerOnlyOfficeControl $RootPath $launchContext "stop"
  } else {
    Write-Host "Leaving ONLYOFFICE Docker container running for faster next startup."
    Write-Host "Set MAIN_COMPUTER_ONLYOFFICE_STOP_ON_STOP=1 or run tools\onlyoffice\onlyoffice-control.ps1 stop to stop it."
  }

  $sessionPath = Get-StartSessionPath $RootPath
  $session = Read-JsonFile $sessionPath
  $secondary = Test-MainComputerNonPrimaryInfrastructureContext $launchContext
  $sharedAuth = Test-MainComputerSecondaryContext $launchContext
  $nanoJevManagerStop = $(if ($secondary) { [ordered]@{ ok = $true; state = "shared-primary" } } else { Stop-MainComputerNanoJevManagerGracefully $session })
  if ($null -ne $nanoJevManagerStop -and -not [bool](Get-ObjectPropertyValue $nanoJevManagerStop "ok" $false)) {
    $nanoJevError = ("Main Computer NanoJev manager could not stop cleanly: {0}" -f
      (ConvertTo-StringValue (Get-ObjectPropertyValue $nanoJevManagerStop "message" "NanoJev manager did not stop safely") "NanoJev manager did not stop safely"))
    if ($ForceShutdown) { Write-Warning ("FORCED STOP continuing: " + $nanoJevError) }
    else { throw $nanoJevError }
  }
  $candidates = @{}

  if ($null -ne $session) {
    try {
      Add-PidCandidate $candidates $session.launcher.pid "supervisor" "runtime/start_stop/start-session.json launcher.pid" 90
    } catch {}
    try {
      foreach ($pidFile in $session.managed_pid_files) {
        $metadata = Get-PidFileCandidateMetadata ([string]$pidFile)
        Add-PidCandidate $candidates (Get-PidFromFile ([string]$pidFile)) $metadata.role ([string]$pidFile) $metadata.order
      }
    } catch {}
  }

  foreach ($relative in @(
      ".main_computer_service_supervisor.pid",
      ".main_computer_main_log_service.pid",
      ".main_computer_auth_bootstrap.pid",
      ".main_computer_nanojev_manager.pid",
      ".main_computer_viewport.pid",
      ".main_computer_heartbeat.pid",
      ".main_computer_executor_service.pid",
      ".main_computer_applications_service.pid",
      ".main_computer_dev_hub.pid"
    )) {
    $path = Join-Path $RootPath $relative
    $metadata = Get-PidFileCandidateMetadata $path
    Add-PidCandidate $candidates (Get-PidFromFile $path) $metadata.role $path $metadata.order
  }

  if (-not [string]::IsNullOrWhiteSpace($controlRoot) -and $controlRoot -ne $RootPath) {
    foreach ($relative in @(
        ".main_computer_viewport.pid",
        ".main_computer_heartbeat.pid"
      )) {
      $path = Join-Path $controlRoot $relative
      $metadata = Get-PidFileCandidateMetadata $path
      Add-PidCandidate $candidates (Get-PidFromFile $path) $metadata.role $path $metadata.order
    }
  }

  Add-PidsFromSupervisorState $candidates (Read-JsonFile (Join-Path $RootPath "runtime\service_supervisor\state.json"))
  Add-CurrentMainComputerProcessCandidates $candidates $RootPath $launchContext
  if (Test-MainComputerHardenedContext $launchContext) {
    foreach ($key in @($candidates.Keys)) {
      $candidateCommand = Get-ProcessCommandLine ([int]$candidates[$key].pid)
      if (-not (Test-MainComputerExactRootMarker $candidateCommand $RootPath)) { $candidates.Remove($key) }
    }
  }
  if ($secondary) {
    foreach ($key in @($candidates.Keys)) {
      if ([string]$candidates[$key].role -in @("slh", "slh-supervised-orphan", "slh-boot-child", "slh-local-orphan", "nanojev-manager", "dev-hub")) { $candidates.Remove($key) }
    }
  }

  if ($sharedAuth) {
    foreach ($key in @($candidates.Keys)) { if ([string]$candidates[$key].role -eq "auth") { $candidates.Remove($key) } }
  }
  $processResults = @()
  # Stop both potential SLH launchers *before* their processes.  In particular,
  # a live supervisor can otherwise respawn a child between kill and port check.
  # A missing/stopped Windows task is a successful no-op.
  try {
    $slhBootStop = $(if ($secondary) { [ordered]@{ state = "shared-primary"; owned_listener = $null } } else { Stop-MainComputerSLHBootLauncher $RootPath })
  } catch {
    if (-not $ForceShutdown) { throw }
    Write-Warning ("FORCED STOP: could not verify the SLH boot launcher; continuing process shutdown: " + $_.Exception.Message)
    $slhBootStop = [ordered]@{ state = "failed"; owned_listener = $null; error = $_.Exception.Message }
  }
  foreach ($candidate in @($candidates.Values | Where-Object { [string]$_.role -eq "supervisor" })) {
    try {
      $stopResult = Stop-OnePid $candidate $RootPath
    } catch {
      if (-not $ForceShutdown) { throw }
      $stopResult = [ordered]@{ state = "failed"; error = $_.Exception.Message }
    }
    if ($ForceShutdown -and [string]$stopResult.state -in @("skipped-unverified", "skipped-not-owned", "termination-attempted", "failed")) {
      $stopResult = Force-StopUnverifiedPid $candidate $stopResult $RootPath
    }
    $processResults += $stopResult
  }
  # Do not kill any SLH child until the launcher is confirmed absent.
  $supervisorFailures = @($processResults | Where-Object {
    [string]$_.role -eq "supervisor" -and [string]$_.state -in @("termination-attempted", "skipped-unverified")
  })
  if ($supervisorFailures.Count -gt 0) {
    if ($ForceShutdown) {
      Write-Warning "FORCED STOP: continuing despite unresolved supervisor shutdown verification."
    } else {
      throw "Supervisor shutdown was not verified; refusing to terminate an SLH child while its launcher may still restart it."
    }
  }
  foreach ($candidate in ($candidates.Values | Where-Object { [string]$_.role -ne "supervisor" } |
      Sort-Object -Property @{ Expression = { [int]$_['order'] } }, @{ Expression = { [int]$_['pid'] } })) {
    try {
      $stopResult = Stop-OnePid $candidate $RootPath
    } catch {
      if (-not $ForceShutdown) { throw }
      $stopResult = [ordered]@{ state = "failed"; error = $_.Exception.Message }
    }
    if ($ForceShutdown -and [string]$stopResult.state -in @("skipped-unverified", "skipped-not-owned", "termination-attempted", "failed")) {
      $stopResult = Force-StopUnverifiedPid $candidate $stopResult $RootPath
    }
    $processResults += $stopResult
  }
  # The supervisor is now dead (or was not a verified local launcher).
  try {
    $slhChildStop = $(if ($secondary) { [ordered]@{ state = "not-owned"; pid = 0 } } else { Stop-MainComputerSLHListenerAfterLaunchers $RootPath $slhBootStop.owned_listener })
  } catch {
    if (-not $ForceShutdown) { throw }
    $slhChildStop = [ordered]@{ state = "failed"; error = $_.Exception.Message; pid = (Get-MainComputerSLHListenerPid) }
  }
  if ($ForceShutdown -and [string]$slhChildStop.state -in @("skipped-not-owned", "termination-attempted", "failed") -and [int]$slhChildStop.pid -gt 0) {
    $slhCandidate = [ordered]@{ pid = [int]$slhChildStop.pid; role = "slh-local-orphan"; sources = @("SLH listener port 8897") }
    $slhChildStop = Force-StopUnverifiedPid $slhCandidate $slhChildStop $RootPath
  }
  if ([string]$slhChildStop.state -notin @("not-running", "not-owned")) {
    $processResults += $slhChildStop
  }
  # ORG-SLH may have survived its Local Service. Under shared forced-shutdown
  # policy, a recorded PID is killed even when identity cannot be verified.
  $orgChildStop = $(if ($secondary) { [ordered]@{ state = "not-owned" } } else { Stop-MainComputerORGService $RootPath $launchContext $ForceShutdown })

  Start-Sleep -Milliseconds 500

  $dockerResults = @()
  $skipDockerStacks = ($SkipDocker -or [bool]$NoDocker -or $secondary)
  if ($skipDockerStacks) {
    $dockerResults += [ordered]@{
      state = "skipped"
      reason = $(if ($SkipDocker) { "Docker stacks are left alone for app-only stop" } else { "NoDocker was requested" })
    }
  } else {
    foreach ($stack in Get-DockerStacks $RootPath $session) {
      Write-Host ("Stopping Docker Compose stack: " + [string]$stack.name)
      $dockerResults += Invoke-DockerComposeDown $stack
    }
  }

  $slhListenerStillRunning = (Get-MainComputerSLHListenerPid) -gt 0
  $slhFailedResults = @($processResults | Where-Object {
    [string]$_.role -in @("slh", "slh-supervised-orphan", "slh-boot-child", "slh-local-orphan") -and
    [string]$_.state -in @("termination-attempted", "force-termination-failed")
  })
  $slhFailure = $slhFailedResults.Count -gt 0 -or
    [string]$slhChildStop.state -in @("termination-attempted", "skipped-not-owned", "force-termination-failed") -or
    [string]$orgChildStop.state -in @("failed", "force-termination-failed")
  # Both start and stop explicitly accept forced termination and clear old
  # managed records; the stop report preserves unresolved kill failures.
  $removedPidFiles = @()
  if (-not $slhFailure) {
    $removedPidFiles = Remove-ManagedRuntimeFiles $RootPath $session $controlRoot
  } elseif ($ForceShutdown) {
    Write-Warning "FORCED STOP: shutdown has unresolved failures; clearing stale managed PID records."
    $removedPidFiles = Remove-ManagedRuntimeFiles $RootPath $session $controlRoot
  }

  $report = [ordered]@{
    schema_version = 1
    action = "stop"
    force_unverified_policy = $ForceShutdown
    stopped_at = Get-UtcNowText
    root = $RootPath
    session_path = $sessionPath
    had_start_session = ($null -ne $session)
    process_results = $processResults
    slh_boot_launcher_stop = $slhBootStop
    slh_listener_stop = $slhChildStop
    org_service_stop = $orgChildStop
    slh_listener_still_running = $slhListenerStillRunning
    nanojev_manager_stop = $nanoJevManagerStop
    docker_results = $dockerResults
    removed_pid_files = $removedPidFiles
  }

  $reportPath = Join-Path $runtime ("stop-report-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".json")
  Write-JsonFile $reportPath $report

  Write-Host ""
  if ($slhFailure -and $ForceShutdown) {
    Write-Warning ("FORCED STOP: shutdown has unresolved failures. Stop report: " + $reportPath)
  } elseif ($slhFailure) {
    if ($slhFailedResults.Count -eq 0 -and
        [string]$slhChildStop.state -notin @("termination-attempted", "skipped-not-owned") -and
        [string]$orgChildStop.state -eq "failed") {
      throw ("ORG-SLH shutdown verification failed: {0}. Stop report: {1}" -f ([string]$orgChildStop.error), $reportPath)
    }
    throw "Verified SLH process did not terminate. Stop report: $reportPath"
  }
  if ($slhFailure) {
    Write-Host "Main Computer stop completed with warnings."
  } else {
    Write-Host "Main Computer stop completed."
  }
  Write-Host ("Stop report: " + $reportPath)
  return $report
}

$resolvedRoot = Resolve-MainComputerRoot $Root

if ($Action -in @("start", "dev-hub-start", "restart-cli") -and
    (Test-Path -LiteralPath (Join-Path $resolvedRoot 'runtime/install-lifecycle/migration-pending.json'))) {
  throw "INSTALL_MIGRATION_RECOVERY_REQUIRED: incomplete migration; see runtime/install-lifecycle/migration-receipt.json before starting."
}

if ($Action -in @("start", "dev-hub-start", "restart-cli") -and
    (Test-Path -LiteralPath (Join-Path $resolvedRoot 'runtime/install-lifecycle/upgrade-pending.json'))) {
  throw "INSTALL_UPGRADE_RECOVERY_REQUIRED: incomplete upgrade; see the upgrade journal before starting."
}

if ($RestartTerminalServer) {
  if ($Action -notin @("start", "restart-cli")) { throw "Terminal restart requires start or restart-cli" }
  $terminalContext = Resolve-MainComputerLaunchContext $resolvedRoot
  $terminalPython = [string]$terminalContext.python
  Push-Location $resolvedRoot
  try {
    & $terminalPython -m main_computer.terminal_server restart --root $resolvedRoot
    if ($LASTEXITCODE -ne 0) { throw "Terminal Server restart failed" }
  } finally { Pop-Location }
}

switch ($Action) {
  "start" {
    Start-MainComputer $resolvedRoot $StartedBy ([bool]$NoDevHub) ([bool]$NoSLHHub) ([bool]$NanoJevManaged) $NanoJevIdleSeconds
  }
  "dev-hub-start" {
    Start-MainComputerDevHubOnly $resolvedRoot $StartedBy
  }
  "status" {
    exit (Show-MainComputerStatus $resolvedRoot)
  }
  "diagnose-app" {
    exit (Invoke-MainComputerStartupAppDiagnostic $resolvedRoot)
  }
  "restart-cli" {
    exit (Invoke-MainComputerStartupAppDiagnostic $resolvedRoot -RestartCli)
  }
  "stop" {
    Stop-MainComputer $resolvedRoot ([bool]$NoDocker) $true | Out-Null
  }
}
