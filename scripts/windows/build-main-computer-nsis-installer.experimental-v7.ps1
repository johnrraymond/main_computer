[CmdletBinding()]
param(
    [string]$Version = "",
    [string]$OutputRoot = "",
    [string]$StageRoot = "",
    [string]$MakeNsisCompiler = "",
    [switch]$IncludeRevisionControl,
    [switch]$IncludePatchingTools,
    [Alias("VerifyInstallOnDisposableWindows")]
    [switch]$VerifyDebugInstall,
    [switch]$ReleaseCandidate
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

. (Join-Path $PSScriptRoot "installer-post-verification.ps1")

function Write-Section {
    param([Parameter(Mandatory = $true)][string]$Title)
    Write-Host ""
    Write-Host $Title
    Write-Host ("-" * $Title.Length)
}

function Fail {
    param([Parameter(Mandatory = $true)][string]$Message)
    throw "[main-computer-nsis-installer-experimental-v7] $Message"
}

function Resolve-FullPath {
    param([Parameter(Mandatory = $true)][string]$Path)
    return [System.IO.Path]::GetFullPath($Path).TrimEnd([char[]]@('\', '/'))
}

function Convert-ToExtendedLengthPath {
    param([Parameter(Mandatory = $true)][string]$Path)

    $fullPath = [System.IO.Path]::GetFullPath($Path)

    if ($fullPath.StartsWith("\\?\", [System.StringComparison]::Ordinal)) {
        return $fullPath
    }

    if ($fullPath.StartsWith("\\", [System.StringComparison]::Ordinal)) {
        return "\\?\UNC\" + $fullPath.Substring(2)
    }

    return "\\?\" + $fullPath
}

function New-DirectoryLongPath {
    param([Parameter(Mandatory = $true)][string]$Path)
    [System.IO.Directory]::CreateDirectory((Convert-ToExtendedLengthPath $Path)) | Out-Null
}

function Remove-DirectoryLongPath {
    param([Parameter(Mandatory = $true)][string]$Path)

    $extendedPath = Convert-ToExtendedLengthPath $Path
    if ([System.IO.Directory]::Exists($extendedPath)) {
        [System.IO.Directory]::Delete($extendedPath, $true)
    }
}

function Get-RepoRoot {
    return (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..\..")).Path
}

function Get-RelativePathCompat {
    param(
        [Parameter(Mandatory = $true)][string]$BasePath,
        [Parameter(Mandatory = $true)][string]$FullPath
    )

    $baseFull = [System.IO.Path]::GetFullPath($BasePath).TrimEnd([char[]]@('\', '/')) + [System.IO.Path]::DirectorySeparatorChar
    $targetFull = [System.IO.Path]::GetFullPath($FullPath)
    $baseUri = New-Object System.Uri($baseFull)
    $targetUri = New-Object System.Uri($targetFull)
    $relativeUri = $baseUri.MakeRelativeUri($targetUri)
    return [System.Uri]::UnescapeDataString($relativeUri.ToString()).Replace('/', [System.IO.Path]::DirectorySeparatorChar)
}

function Convert-ToRepoPath {
    param([Parameter(Mandatory = $true)][string]$Path)
    return ($Path -replace "\\", "/").Trim("/")
}

function Test-RepoPathSkipped {
    param(
        [Parameter(Mandatory = $true)][string]$RepoPath,
        [bool]$IsDirectory = $false
    )

    $repoPath = Convert-ToRepoPath $RepoPath
    if ([string]::IsNullOrWhiteSpace($repoPath)) {
        return $false
    }

    $parts = @($repoPath.Split("/") | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })

    if (-not $IncludeRevisionControl) {
        if ($repoPath.Equals("revision_control", [System.StringComparison]::OrdinalIgnoreCase)) {
            return $true
        }
        if ($repoPath.StartsWith("revision_control/", [System.StringComparison]::OrdinalIgnoreCase)) {
            return $true
        }
    }

    if (-not $IncludePatchingTools) {
        if ($repoPath.Equals("tools/patching", [System.StringComparison]::OrdinalIgnoreCase)) {
            return $true
        }
        if ($repoPath.StartsWith("tools/patching/", [System.StringComparison]::OrdinalIgnoreCase)) {
            return $true
        }
    }

    if ($repoPath.IndexOf("/new_patch_runs/", [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {
        return $true
    }
    if ($repoPath.EndsWith("/new_patch_runs", [System.StringComparison]::OrdinalIgnoreCase)) {
        return $true
    }

    $blockedDirectoryNames = @(
        ".git",
        ".hg",
        ".svn",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".venv",
        "venv",
        "__pycache__",
        "node_modules",
        "dist",
        "build",
        "release_reports",
        "harness_output",
        "harness_output_pretty_docs",
        "harness_output_game_editor",
        "debug_assets",
        "diagnostics_output",
        "cache",
        "tmp",
        "temp",
        "new_patch_runs"
    )

    foreach ($part in $parts) {
        if ($blockedDirectoryNames -contains $part) {
            return $true
        }
        if ($part.EndsWith(".egg-info", [System.StringComparison]::OrdinalIgnoreCase)) {
            return $true
        }
        if ($part.StartsWith("diagnostics_output", [System.StringComparison]::OrdinalIgnoreCase)) {
            return $true
        }
        if ($part.StartsWith("ollama_prompt_space_", [System.StringComparison]::OrdinalIgnoreCase)) {
            return $true
        }
        if ($part.StartsWith("harness_output", [System.StringComparison]::OrdinalIgnoreCase)) {
            return $true
        }
        if ($part.StartsWith("installer-nsis-experimental", [System.StringComparison]::OrdinalIgnoreCase)) {
            return $true
        }
    }

    $blockedPrefixes = @(
        "runtime/",
        "energy_credits/",
        "generated_component_docs/work/",
        "generated_component_docs/archive/",
        "main_computer/.main_computer_browser_profile/",
        "main_computer/debug_assets/",
        "contracts/cache/",
        "contracts/out/",
        "tools/patching/reports/",
        "tools/patching/patches/incoming/",
        "reports/new_patch_runs/"
    )

    foreach ($prefix in $blockedPrefixes) {
        if ($repoPath.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) {
            return $true
        }
    }

    $blockedExtensions = @(
        ".map",
        ".pyc",
        ".pyo",
        ".tmp"
    )

    $extension = [System.IO.Path]::GetExtension($repoPath)
    if ($blockedExtensions -contains $extension) {
        return $true
    }

    $blockedExactPaths = @(
        ".prod.lock",
        "aider.log",
        "generated_component_docs/doc-build.json",
        "generated_component_docs/doc-health.json",
        "generated_component_docs/graph.json"
    )

    return ($blockedExactPaths -contains $repoPath)
}

function Get-PyProjectVersion {
    param([Parameter(Mandatory = $true)][string]$RepoRoot)

    $pyproject = Join-Path $RepoRoot "pyproject.toml"
    if (-not (Test-Path -LiteralPath $pyproject -PathType Leaf)) {
        return "0.1.0"
    }

    $match = Select-String -LiteralPath $pyproject -Pattern '^\s*version\s*=\s*"([^"]+)"' | Select-Object -First 1
    if ($null -eq $match) {
        return "0.1.0"
    }

    return $match.Matches[0].Groups[1].Value
}

function Get-MakeNsisVersionText {
    param([Parameter(Mandatory = $true)][string]$CompilerPath)

    $versionOutput = & $CompilerPath /VERSION 2>&1
    if ($LASTEXITCODE -ne 0) {
        Fail "makensis version probe failed for: $CompilerPath`n$versionOutput"
    }

    return (($versionOutput | Out-String).Trim())
}

function Resolve-MakeNsisCompiler {
    param([string]$RequestedCompiler)

    $candidates = @()

    if (-not [string]::IsNullOrWhiteSpace($RequestedCompiler)) {
        $candidates += (Resolve-FullPath $RequestedCompiler)
    }

    $command = Get-Command "makensis.exe" -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -ne $command -and -not [string]::IsNullOrWhiteSpace($command.Source)) {
        $candidates += $command.Source
    }

    $command = Get-Command "makensis" -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -ne $command -and -not [string]::IsNullOrWhiteSpace($command.Source)) {
        $candidates += $command.Source
    }

    if (-not [string]::IsNullOrWhiteSpace(${env:ProgramFiles(x86)})) {
        $candidates += (Join-Path ${env:ProgramFiles(x86)} "NSIS\makensis.exe")
    }
    if (-not [string]::IsNullOrWhiteSpace($env:ProgramFiles)) {
        $candidates += (Join-Path $env:ProgramFiles "NSIS\makensis.exe")
    }

    foreach ($candidate in ($candidates | Select-Object -Unique)) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            $versionText = Get-MakeNsisVersionText -CompilerPath $candidate
            if ($versionText -match "v?([0-9]+)\.") {
                $major = [int]$Matches[1]
                if ($major -lt 3) {
                    Fail "NSIS 3.x or newer is required for this experiment. Found $versionText at $candidate"
                }
            }
            else {
                Fail "Could not parse makensis version from: $versionText"
            }

            return [pscustomobject]@{
                Path = (Resolve-FullPath $candidate)
                Version = $versionText
            }
        }
    }

    Fail "makensis.exe was not found. Install NSIS 3.x, or pass -MakeNsisCompiler with the full path to makensis.exe."
}

function Copy-FileLongPath {
    param(
        [Parameter(Mandatory = $true)][string]$SourcePath,
        [Parameter(Mandatory = $true)][string]$DestinationPath
    )

    $parent = [System.IO.Path]::GetDirectoryName($DestinationPath)
    if (-not [string]::IsNullOrWhiteSpace($parent)) {
        New-DirectoryLongPath -Path $parent
    }

    [System.IO.File]::Copy(
        (Convert-ToExtendedLengthPath $SourcePath),
        (Convert-ToExtendedLengthPath $DestinationPath),
        $true
    )
}

function Copy-DirectoryFiltered {
    param(
        [Parameter(Mandatory = $true)][string]$SourceDir,
        [Parameter(Mandatory = $true)][string]$DestinationDir,
        [Parameter(Mandatory = $true)][string]$RepoRoot
    )

    foreach ($directory in [System.IO.Directory]::EnumerateDirectories($SourceDir)) {
        $relativeDirectory = Get-RelativePathCompat -BasePath $RepoRoot -FullPath $directory
        if (Test-RepoPathSkipped -RepoPath $relativeDirectory -IsDirectory $true) {
            continue
        }

        $destinationSubdir = Join-Path $DestinationDir ([System.IO.Path]::GetFileName($directory))
        New-DirectoryLongPath -Path $destinationSubdir
        Copy-DirectoryFiltered -SourceDir $directory -DestinationDir $destinationSubdir -RepoRoot $RepoRoot
    }

    foreach ($file in [System.IO.Directory]::EnumerateFiles($SourceDir)) {
        $relativeFile = Get-RelativePathCompat -BasePath $RepoRoot -FullPath $file
        if (Test-RepoPathSkipped -RepoPath $relativeFile -IsDirectory $false) {
            continue
        }

        $destinationFile = Join-Path $DestinationDir ([System.IO.Path]::GetFileName($file))
        Copy-FileLongPath -SourcePath $file -DestinationPath $destinationFile
    }
}

function Copy-RepoPayload {
    param(
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $true)][string]$PayloadRoot
    )

    if (Test-Path -LiteralPath $PayloadRoot) {
        Remove-DirectoryLongPath -Path $PayloadRoot
    }

    New-DirectoryLongPath -Path $PayloadRoot
    Copy-DirectoryFiltered -SourceDir $RepoRoot -DestinationDir $PayloadRoot -RepoRoot $RepoRoot
}

function Invoke-SplitExportComposition {
    param(
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $true)][string]$CompositionRoot
    )

    $exportScript = Join-Path $RepoRoot "export-main-computer-test.ps1"
    if (-not (Test-Path -LiteralPath $exportScript -PathType Leaf) -or
        -not (Test-Path -LiteralPath (Join-Path $RepoRoot "export-main-computer-test.py") -PathType Leaf)) {
        Fail "Split export wrapper or Python exporter is missing under $RepoRoot"
    }

    if (Test-Path -LiteralPath $CompositionRoot) {
        Remove-DirectoryLongPath -Path $CompositionRoot
    }
    New-DirectoryLongPath -Path $CompositionRoot

    Write-Host "Creating fresh Main Computer + Game + NanoJev + Py2Bend exports for installer composition..."
    $exportOutput = @(& $exportScript `
        -SourceRoot $RepoRoot `
        -InstallerReHome `
        -InstallerReHomeRoot $CompositionRoot)

    $composedRepoRoot = $null
    foreach ($value in $exportOutput) {
        if ($value -is [string] -and (Test-Path -LiteralPath $value -PathType Container)) {
            $candidate = Resolve-FullPath $value
            if ((Split-Path -Leaf $candidate) -eq "main_computer_test") {
                $composedRepoRoot = $candidate
            }
        }
    }

    if ([string]::IsNullOrWhiteSpace($composedRepoRoot)) {
        Fail "Split exporter did not return the composed main_computer_test repository root."
    }

    $extractRoot = Split-Path -Parent $composedRepoRoot
    $runRoot = Split-Path -Parent $extractRoot
    $zipRoot = Join-Path $runRoot "z"

    $mainArchives = @(
        Get-ChildItem -LiteralPath $zipRoot -File -Filter "main_computer-*.zip" |
            Where-Object { $_.Name -match '^main_computer-[0-9]{8}-[0-9]{6}-[0-9a-f]{8}\.zip$' }
    )
    $gameArchives = @(
        Get-ChildItem -LiteralPath $zipRoot -File -Filter "game_mc-*.zip" |
            Where-Object { $_.Name -match '^game_mc-[0-9]{8}-[0-9]{6}-[0-9a-f]{8}\.zip$' }
    )
    $nanojevArchives = @(
        Get-ChildItem -LiteralPath $zipRoot -File -Filter "nanojev_mc-*.zip" |
            Where-Object { $_.Name -match '^nanojev_mc-[0-9]{8}-[0-9]{6}-[0-9a-f]{8}\.zip$' }
    )

    $py2bendArchives = @(
        Get-ChildItem -LiteralPath $zipRoot -File -Filter "bend_mc-*.zip" |
            Where-Object { $_.Name -match '^bend_mc-[0-9]{8}-[0-9]{6}-[0-9a-f]{8}\.zip$' }
    )
    if ($py2bendArchives.Count -ne 1) {
        Fail "Installer composition expected exactly one fresh Py2Bend export ZIP under $zipRoot."
    }
    if ($mainArchives.Count -ne 1) {
        Fail "Installer composition expected exactly one fresh main export ZIP under $zipRoot; found $($mainArchives.Count)."
    }
    if ($gameArchives.Count -ne 1) {
        Fail "Installer composition expected exactly one fresh game export ZIP under $zipRoot; found $($gameArchives.Count)."
    }

    if ($nanojevArchives.Count -ne 1) {
        Fail "Installer composition expected exactly one fresh NanoJev export ZIP under $zipRoot; found $($nanojevArchives.Count)."
    }

    $nanojevRoot = Join-Path $composedRepoRoot "nanojev"
    if (-not (Test-Path -LiteralPath $nanojevRoot -PathType Container)) {
        Fail "Split export composition is incomplete; missing nanojev/ from composed installer source."
    }

    $requiredComposedPaths = @(
        "export-main-computer-test.ps1",
        "export-main-computer-test.py",
        "export-main-computer-test-deprecated.ps1",
        "tools/python3_to_bend2/__main__.py",
        "main_computer/game_web_loader.py",
        "game_projects/webgl-demo/game.json",
        "game_projects/webgl-demo/web/apps/webgl.html"
    )
    foreach ($relativePath in $requiredComposedPaths) {
        $nativeRelative = $relativePath.Replace('/', [System.IO.Path]::DirectorySeparatorChar)
        $candidate = Join-Path $composedRepoRoot $nativeRelative
        if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            Fail "Split export composition is incomplete; missing $relativePath from composed installer source."
        }
    }

    $legacyGamesRoot = Join-Path $composedRepoRoot "games"
    if (Test-Path -LiteralPath $legacyGamesRoot) {
        Fail "Split export composition unexpectedly contains legacy top-level games/. game_projects/ must be the only game root."
    }

    $mainHash = (Get-FileHash -LiteralPath $mainArchives[0].FullName -Algorithm SHA256).Hash
    $gameHash = (Get-FileHash -LiteralPath $gameArchives[0].FullName -Algorithm SHA256).Hash
    $nanojevHash = (Get-FileHash -LiteralPath $nanojevArchives[0].FullName -Algorithm SHA256).Hash

    $py2bendHash = (Get-FileHash -LiteralPath $py2bendArchives[0].FullName -Algorithm SHA256).Hash
    Write-Host "Installer split export composition ready:"
    Write-Host "  py2bend: $($py2bendArchives[0].FullName) sha256=$py2bendHash"
    Write-Host "  main: $($mainArchives[0].FullName) sha256=$mainHash"
    Write-Host "  game: $($gameArchives[0].FullName) sha256=$gameHash"
    Write-Host "  nanojev: $($nanojevArchives[0].FullName) sha256=$nanojevHash"
    Write-Host "  composed root: $composedRepoRoot"

    return [pscustomobject]@{
        RepoRoot = $composedRepoRoot
        MainArchive = $mainArchives[0].FullName
        MainArchiveSha256 = $mainHash
        GameArchive = $gameArchives[0].FullName
        GameArchiveSha256 = $gameHash
        NanoJevArchive = $nanojevArchives[0].FullName
        NanoJevArchiveSha256 = $nanojevHash
        Py2BendArchive = $py2bendArchives[0].FullName
        Py2BendArchiveSha256 = $py2bendHash
    }
}

function Assert-PayloadFileStagedFromRepo {
    param(
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $true)][string]$PayloadRoot,
        [Parameter(Mandatory = $true)][string]$RelativePath,
        [string[]]$RequiredMarkers = @()
    )

    $nativeRelativePath = $RelativePath.Replace('/', [System.IO.Path]::DirectorySeparatorChar)
    $repoFile = Join-Path $RepoRoot $nativeRelativePath
    $payloadFile = Join-Path $PayloadRoot $nativeRelativePath

    if (-not (Test-Path -LiteralPath $repoFile -PathType Leaf)) {
        Fail "NSIS payload staging source is missing: $RelativePath ($repoFile)"
    }
    if (-not (Test-Path -LiteralPath $payloadFile -PathType Leaf)) {
        Fail "NSIS payload staging missing staged copy: $RelativePath ($payloadFile). The installer would package incomplete payload. Aborting."
    }

    $repoHash = (Get-FileHash -LiteralPath $repoFile -Algorithm SHA256).Hash
    $payloadHash = (Get-FileHash -LiteralPath $payloadFile -Algorithm SHA256).Hash
    if ($repoHash -ne $payloadHash) {
        Fail "NSIS payload staging mismatch for ${RelativePath}: repo hash ${repoHash}; stage hash ${payloadHash}. The installer would package stale payload. Aborting."
    }

    if ($RequiredMarkers.Count -gt 0) {
        $payloadText = [System.IO.File]::ReadAllText($payloadFile)
        foreach ($marker in $RequiredMarkers) {
            if (-not $payloadText.Contains($marker)) {
                Fail "NSIS payload staging marker missing for ${RelativePath}: ${marker}. The installer would package stale or incomplete payload. Aborting."
            }
        }
    }

    return [ordered]@{
        relativePath = $RelativePath
        sha256 = $payloadHash
    }
}

function Assert-RepoPayloadStagingIntegrity {
    param(
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $true)][string]$PayloadRoot
    )

    $criticalPayloadFiles = @(
        @{ RelativePath = "export-main-computer-test.ps1"; RequiredMarkers = @("export-main-computer-test.py") },
        @{ RelativePath = "export-main-computer-test.py"; RequiredMarkers = @("def build(", "--installer-rehome") },
        @{ RelativePath = "export-main-computer-test-deprecated.ps1"; RequiredMarkers = @("Compress-Archive") },
        @{ RelativePath = "main_computer/bootstrap/installed_verification.py"; RequiredMarkers = @("def verify_installed", "VERIFY_READINESS_NATIVE_FAILED") },
        @{ RelativePath = "main_computer/bootstrap/data_recovery.py"; RequiredMarkers = @("verify_installed(self.root, self.mode, runner=native)") },
        @{ RelativePath = "scripts/windows/installer-recovery.ps1"; RequiredMarkers = @("installer-recovery.py", "venv_python") },
        @{ RelativePath = "scripts/windows/installer-recovery.py"; RequiredMarkers = @("install_backup.main", "install_restore.main", "install_rollback.main") },
        @{ RelativePath = "tools/install_backup.py"; RequiredMarkers = @("backup_create") },
        @{ RelativePath = "tools/install_restore.py"; RequiredMarkers = @("restore_apply") },
        @{ RelativePath = "tools/install_rollback.py"; RequiredMarkers = @("S.apply") },
        @{
            RelativePath = "scripts/main-computer-start-stop.ps1"
            RequiredMarkers = @(
                "Ensure-MainComputerPodmanMachineStarted",
                "podman machine start",
                "MAIN_COMPUTER_CONTAINER_RUNTIME"
            )
        },
        @{
            RelativePath = "bootstrap-main-computer-python-windows.ps1"
            RequiredMarkers = @(
                "The installer-selected runtime must win over stale user/machine",
                "MAIN_COMPUTER_CONTAINER_RUNTIME",
                "MAIN_COMPUTER_CONTAINER_COMMAND"
            )
        },
        @{
            RelativePath = "requirements.txt"
            RequiredMarkers = @(
                "podman-compose"
            )
        },
        @{
            RelativePath = "main_computer/bootstrap/cli.py"
            RequiredMarkers = @(
                "podman_compose_provider_path",
                "PODMAN_COMPOSE_PROVIDER",
                "apply_podman_compose_provider_env"
            )
        },
        @{
            RelativePath = "main_computer/bootstrap/install_root.py"
            RequiredMarkers = @(
                "INSTALL_ROOT_ARCHIVE_BLOCKED_PREFIXES",
                "iter_install_root_archive_files",
                "Archive note"
            )
        },
        @{
            RelativePath = "main_computer/container_runtime.py"
            RequiredMarkers = @(
                "podman_command_cwd",
                "MAIN_COMPUTER_PODMAN_COMMAND_CWD",
                "win-sshproxy.exe"
            )
        },
        @{
            RelativePath = "main_computer/game_web_loader.py"
            RequiredMarkers = @(
                'repository_root / "game_projects" / game_id',
                'GAME_MANIFEST_SCHEMA = "main-computer-game-web.v1"'
            )
        },
        @{
            RelativePath = "game_projects/webgl-demo/game.json"
            RequiredMarkers = @(
                '"schema": "main-computer-game-web.v1"',
                '"gameId": "webgl-demo"',
                '"web": {'
            )
        },
        @{
            RelativePath = "scripts/windows/build-main-computer-nsis-installer.experimental-v7.ps1"
            RequiredMarkers = @(
                "Invoke-SplitExportComposition",
                "Assert-RepoPayloadStagingIntegrity",
                "NSIS payload staging mismatch",
                "The installer would package stale payload. Aborting."
            )
        }
    )

    $verified = @()
    foreach ($file in $criticalPayloadFiles) {
        $verified += Assert-PayloadFileStagedFromRepo `
            -RepoRoot $RepoRoot `
            -PayloadRoot $PayloadRoot `
            -RelativePath $file["RelativePath"] `
            -RequiredMarkers $file["RequiredMarkers"]
    }

    Write-Host "Verified NSIS payload staging integrity for critical files:"
    foreach ($file in $verified) {
        Write-Host ("  {0} sha256={1}" -f $file["relativePath"], $file["sha256"])
    }

    return $verified
}


function Write-PackageWrapper {
    param([Parameter(Mandatory = $true)][string]$WrapperPath)

    $wrapper = @'
# Experimental NSIS package launcher with diagnostic logging.
#
# This file is generated into the installer staging directory by
# build-main-computer-nsis-installer.experimental-v7.ps1. It delegates to the
# Python-owned Windows bootstrap inside the packaged repository payload.
#
# v5 runs the Python bootstrap in a child PowerShell process so its stdout,
# stderr, command line, and exit code can be written to an install log before
# this wrapper exits back to NSIS.

[CmdletBinding()]
param(
    [ValidateSet("test", "prod")]
    [string]$RuntimeProfile = "test",

    [string]$Mode = "Unleashed",

    [ValidateSet("docker", "podman")]
    [string]$ContainerRuntime = "docker",

    [string]$InstallRoot = "",

    [ValidateSet("new", "upgrade", "fresh")]
    [string]$InstallAction = "new",

    [switch]$AllowReHome,

    [switch]$SkipAppStart,

    [switch]$PrecheckOnly,

    [switch]$NoPythonDownload,

    [switch]$VerboseBootstrap,

    [switch]$SkipDockerRequirement,

    [switch]$SkipHostRequirementInstall,

    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$RemainingBootstrapArgs = @()
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Fail {
    param([Parameter(Mandatory = $true)][string]$Message)
    throw "[main-computer-nsis-package-installer-v7] $Message"
}

function Resolve-FullPath {
    param([Parameter(Mandatory = $true)][string]$Path)
    return [System.IO.Path]::GetFullPath($Path).TrimEnd([char[]]@('\', '/'))
}

function Quote-ProcessArgument {
    param([AllowEmptyString()][string]$Value)

    if ($null -eq $Value) {
        return '""'
    }

    if ($Value.Length -gt 0 -and $Value.IndexOfAny([char[]]@(' ', "`t", '"')) -lt 0) {
        return $Value
    }

    # Conservative quoting for Windows command-line arguments used by
    # Start-Process -ArgumentList. The paths/values generated here do not
    # contain embedded newlines.
    return '"' + ($Value -replace '"', '\"') + '"'
}

function Write-LogLine {
    param(
        [Parameter(Mandatory = $true)][string]$LogPath,
        [AllowEmptyString()][string]$Message = ""
    )

    Add-Content -LiteralPath $LogPath -Encoding UTF8 -Value $Message
}

function Write-LogBlock {
    param(
        [Parameter(Mandatory = $true)][string]$LogPath,
        [Parameter(Mandatory = $true)][string]$Title,
        [AllowEmptyString()][string]$Text = ""
    )

    Write-LogLine -LogPath $LogPath -Message ""
    Write-LogLine -LogPath $LogPath -Message "[$Title]"
    Write-LogLine -LogPath $LogPath -Message $Text
}


function Write-RequirementLog {
    param(
        [Parameter(Mandatory = $true)][string]$LogPath,
        [AllowEmptyString()][string]$Message = ""
    )

    Write-Host $Message
    Write-LogLine -LogPath $LogPath -Message $Message
}

function Add-ProcessPathIfPresent {
    param([Parameter(Mandatory = $true)][string]$Directory)

    if ([string]::IsNullOrWhiteSpace($Directory) -or -not (Test-Path -LiteralPath $Directory -PathType Container)) {
        return
    }

    $parts = @($env:Path -split ';' | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
    foreach ($part in $parts) {
        if ($part.TrimEnd('\') -ieq $Directory.TrimEnd('\')) {
            return
        }
    }

    $env:Path = "$Directory;$env:Path"
}

function Refresh-CommonToolPaths {
    $machinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    foreach ($pathText in @($machinePath, $userPath)) {
        if (-not [string]::IsNullOrWhiteSpace($pathText)) {
            foreach ($part in ($pathText -split ';')) {
                if (-not [string]::IsNullOrWhiteSpace($part) -and (Test-Path -LiteralPath $part -PathType Container)) {
                    Add-ProcessPathIfPresent -Directory $part
                }
            }
        }
    }

    Add-ProcessPathIfPresent -Directory "$env:ProgramFiles\Git\cmd"
    Add-ProcessPathIfPresent -Directory "$env:ProgramFiles\Git\bin"
    Add-ProcessPathIfPresent -Directory "${env:ProgramFiles(x86)}\Git\cmd"
    Add-ProcessPathIfPresent -Directory "${env:ProgramFiles(x86)}\Git\bin"
    Add-ProcessPathIfPresent -Directory "$env:LOCALAPPDATA\Programs\Ollama"
    Add-ProcessPathIfPresent -Directory "$env:ProgramFiles\Ollama"
    Add-ProcessPathIfPresent -Directory "$env:LOCALAPPDATA\Programs\Podman"
    Add-ProcessPathIfPresent -Directory "$env:SystemRoot\System32\OpenSSH"
    Add-ProcessPathIfPresent -Directory "$env:SystemRoot\Sysnative\OpenSSH"
    Add-ProcessPathIfPresent -Directory "$env:LOCALAPPDATA\Microsoft\WindowsApps"
    Add-ProcessPathIfPresent -Directory "$env:ProgramFiles\Docker\Docker\resources\bin"
    Add-ProcessPathIfPresent -Directory "${env:ProgramFiles(x86)}\Docker\Docker\resources\bin"
    Add-ProcessPathIfPresent -Directory "$env:ProgramFiles\RedHat\Podman"
    Add-ProcessPathIfPresent -Directory "$env:ProgramFiles\Podman"
    Add-ProcessPathIfPresent -Directory "${env:ProgramFiles(x86)}\RedHat\Podman"
    Add-ProcessPathIfPresent -Directory "${env:ProgramFiles(x86)}\Podman"
}

function Resolve-ApplicationCommand {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [string[]]$CandidatePaths = @()
    )

    Refresh-CommonToolPaths

    $command = Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -ne $command -and -not [string]::IsNullOrWhiteSpace($command.Source)) {
        return (Resolve-FullPath $command.Source)
    }

    foreach ($candidate in $CandidatePaths) {
        if (-not [string]::IsNullOrWhiteSpace($candidate) -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            return (Resolve-FullPath $candidate)
        }
    }

    return ""
}

function Invoke-ToolCapture {
    param(
        [Parameter(Mandatory = $true)][string]$LogPath,
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$Arguments = @(),
        [switch]$Check
    )

    $display = $FilePath
    if ($Arguments.Count -gt 0) {
        $display = "$FilePath $($Arguments -join ' ')"
    }
    Write-RequirementLog -LogPath $LogPath -Message "Running: $display"

    $output = ""
    $exitCode = 0
    try {
        $output = (& $FilePath @Arguments 2>&1 | Out-String)
        if ($null -eq $LASTEXITCODE) {
            $exitCode = 0
        }
        else {
            $exitCode = [int]$LASTEXITCODE
        }
    }
    catch {
        $output = $_.Exception.Message
        $exitCode = 1
    }

    if (-not [string]::IsNullOrWhiteSpace($output)) {
        Write-LogBlock -LogPath $LogPath -Title "output: $display" -Text $output
    }
    Write-RequirementLog -LogPath $LogPath -Message "Exit code: $exitCode"

    if ($Check -and $exitCode -ne 0) {
        throw "Command failed with exit code ${exitCode}: $display"
    }

    return @{
        ExitCode = $exitCode
        Output = $output
    }
}

function Resolve-ContainerRuntimeCli {
    param([Parameter(Mandatory = $true)][ValidateSet("docker", "podman")][string]$Runtime)

    if ($Runtime -eq "podman") {
        return Resolve-ApplicationCommand -Name "podman" -CandidatePaths @(
            "$env:LOCALAPPDATA\Programs\Podman\podman.exe",
            "$env:ProgramFiles\RedHat\Podman\podman.exe",
            "$env:ProgramFiles\Podman\podman.exe",
            "${env:ProgramFiles(x86)}\RedHat\Podman\podman.exe",
            "${env:ProgramFiles(x86)}\Podman\podman.exe"
        )
    }

    return Resolve-ApplicationCommand -Name "docker" -CandidatePaths @(
        "$env:ProgramFiles\Docker\Docker\resources\bin\docker.exe",
        "${env:ProgramFiles(x86)}\Docker\Docker\resources\bin\docker.exe"
    )
}

function Test-ContainerRuntimeRequirement {
    param(
        [Parameter(Mandatory = $true)][string]$LogPath,
        [Parameter(Mandatory = $true)][ValidateSet("docker", "podman")][string]$Runtime,
        [switch]$Quiet
    )

    $containerCli = Resolve-ContainerRuntimeCli -Runtime $Runtime
    if ([string]::IsNullOrWhiteSpace($containerCli)) {
        if (-not $Quiet) {
            Write-RequirementLog -LogPath $LogPath -Message "$Runtime executable was not found on PATH or in the expected install directory."
        }
        return $false
    }

    if (-not $Quiet) {
        Write-RequirementLog -LogPath $LogPath -Message "Requested container runtime: $Runtime"
        Write-RequirementLog -LogPath $LogPath -Message "Container CLI: $containerCli"
    }

    $version = Invoke-ToolCapture -LogPath $LogPath -FilePath $containerCli -Arguments @("version")
    if ([int]$version.ExitCode -ne 0) {
        if (-not $Quiet) {
            Write-RequirementLog -LogPath $LogPath -Message "$Runtime version failed. The container runtime may not be installed correctly or may not be initialized/running."
        }
        return $false
    }

    $composeOk = $false
    $compose = Invoke-ToolCapture -LogPath $LogPath -FilePath $containerCli -Arguments @("compose", "version")
    if ([int]$compose.ExitCode -eq 0) {
        $composeOk = $true
        if (-not $Quiet) {
            Write-RequirementLog -LogPath $LogPath -Message "Container Compose CLI: $containerCli compose"
        }
    }
    elseif ($Runtime -eq "podman") {
        $podmanCompose = Resolve-ApplicationCommand -Name "podman-compose" -CandidatePaths @()
        if (-not [string]::IsNullOrWhiteSpace($podmanCompose)) {
            $compose = Invoke-ToolCapture -LogPath $LogPath -FilePath $podmanCompose -Arguments @("version")
            if ([int]$compose.ExitCode -eq 0) {
                $composeOk = $true
                if (-not $Quiet) {
                    Write-RequirementLog -LogPath $LogPath -Message "Container Compose CLI: $podmanCompose"
                }
            }
        }
    }

    if (-not $composeOk) {
        if (-not $Quiet) {
            if ($Runtime -eq "podman") {
                Write-RequirementLog -LogPath $LogPath -Message "podman compose version and podman-compose version both failed. Podman Compose support is required."
            }
            else {
                Write-RequirementLog -LogPath $LogPath -Message "docker compose version failed. Docker Compose v2 is required."
            }
        }
        return $false
    }

    $ps = Invoke-ToolCapture -LogPath $LogPath -FilePath $containerCli -Arguments @("ps")
    if ([int]$ps.ExitCode -ne 0) {
        if (-not $Quiet) {
            Write-RequirementLog -LogPath $LogPath -Message "$Runtime ps failed. Start or initialize the selected container runtime and wait for the engine to be ready."
        }
        return $false
    }

    if (-not $Quiet) {
        Write-RequirementLog -LogPath $LogPath -Message "Container runtime requirement: OK ($Runtime)"
    }
    return $true
}

function Resolve-InstallerContainerRuntime {
    param(
        [Parameter(Mandatory = $true)][string]$LogPath,
        [Parameter(Mandatory = $true)][ValidateSet("docker", "podman")][string]$SelectedRuntime
    )

    # Deliberately use the installer selection, not the environment of the shell
    # that built or launched the setup EXE. The setup maker's
    # MAIN_COMPUTER_CONTAINER_RUNTIME must not change the generated installer.
    # The NSIS page requires an explicit Docker Desktop or Podman choice.
    return $SelectedRuntime.Trim().ToLowerInvariant()
}

function Get-ContainerRuntimeDisplayName {
    param([Parameter(Mandatory = $true)][ValidateSet("docker", "podman")][string]$Runtime)

    if ($Runtime -eq "podman") {
        return "Podman"
    }
    return "Docker Desktop"
}

function Fail-ContainerRuntimeRequirement {
    param(
        [Parameter(Mandatory = $true)][string]$LogPath,
        [Parameter(Mandatory = $true)][ValidateSet("docker", "podman")][string]$Runtime,
        [Parameter(Mandatory = $true)][string]$Reason
    )

    $dockerInstallUrl = "https://docs.docker.com/desktop/setup/install/windows-install/"
    $podmanInstallUrl = "https://podman.io/docs/installation"
    $displayName = Get-ContainerRuntimeDisplayName -Runtime $Runtime

    Write-RequirementLog -LogPath $LogPath -Message ""
    Write-RequirementLog -LogPath $LogPath -Message "A Docker-compatible container runtime is required for this version of Main Computer."
    Write-RequirementLog -LogPath $LogPath -Message "Requested runtime: $Runtime ($displayName)"
    Write-RequirementLog -LogPath $LogPath -Message "Reason: $Reason"
    Write-RequirementLog -LogPath $LogPath -Message ""

    if ($Runtime -eq "podman") {
        Write-RequirementLog -LogPath $LogPath -Message "The installer Podman runtime choice requires Podman to be installed and resolvable on PATH or in the standard per-user Podman install directory."
        Write-RequirementLog -LogPath $LogPath -Message "Install guide: $podmanInstallUrl"
        Write-RequirementLog -LogPath $LogPath -Message ""
        Write-RequirementLog -LogPath $LogPath -Message "After installing Podman, these commands should work:"
        Write-RequirementLog -LogPath $LogPath -Message "  podman version"
        Write-RequirementLog -LogPath $LogPath -Message "  podman compose version   # or: podman-compose version"
        Write-RequirementLog -LogPath $LogPath -Message "  podman ps"
        exit 43
    }

    Write-RequirementLog -LogPath $LogPath -Message "The installer Docker Desktop runtime choice requires Docker Desktop to be installed, running, and resolvable on PATH."
    Write-RequirementLog -LogPath $LogPath -Message "Install Docker Desktop for Windows, start Docker Desktop once, complete any first-run prompts, then rerun this installer."
    Write-RequirementLog -LogPath $LogPath -Message "Install guide: $dockerInstallUrl"
    Write-RequirementLog -LogPath $LogPath -Message ""
    Write-RequirementLog -LogPath $LogPath -Message "After installing Docker, these commands should work:"
    Write-RequirementLog -LogPath $LogPath -Message "  docker version"
    Write-RequirementLog -LogPath $LogPath -Message "  docker compose version"
    Write-RequirementLog -LogPath $LogPath -Message "  docker ps"
    exit 43
}

function Assert-ContainerRuntimeRequirement {
    param(
        [Parameter(Mandatory = $true)][string]$LogPath,
        [Parameter(Mandatory = $true)][ValidateSet("docker", "podman")][string]$SelectedRuntime
    )

    if (-not (Test-ContainerRuntimeRequirement -LogPath $LogPath -Runtime $SelectedRuntime)) {
        if ($SelectedRuntime -eq "podman") {
            Fail-ContainerRuntimeRequirement -LogPath $LogPath -Runtime $SelectedRuntime -Reason "The selected Podman runtime did not pass version, compose version, and ps checks."
        }
        Fail-ContainerRuntimeRequirement -LogPath $LogPath -Runtime $SelectedRuntime -Reason "The selected Docker Desktop runtime did not pass version, compose version, and ps checks."
    }
}

function Resolve-WingetRequirement {
    param([Parameter(Mandatory = $true)][string]$LogPath)

    $winget = Resolve-ApplicationCommand -Name "winget" -CandidatePaths @(
        "$env:LOCALAPPDATA\Microsoft\WindowsApps\winget.exe"
    )

    if ([string]::IsNullOrWhiteSpace($winget)) {
        Write-RequirementLog -LogPath $LogPath -Message "winget.exe was not found. Automatic install/repair of Git and Ollama cannot continue."
        throw "winget.exe was not found. Install App Installer from Microsoft Store or install missing tools manually, then rerun this installer."
    }

    Write-RequirementLog -LogPath $LogPath -Message "winget: $winget"
    return $winget
}

function Install-WingetPackage {
    param(
        [Parameter(Mandatory = $true)][string]$LogPath,
        [Parameter(Mandatory = $true)][string]$PackageId,
        [Parameter(Mandatory = $true)][string]$DisplayName
    )

    $winget = Resolve-WingetRequirement -LogPath $LogPath
    Write-RequirementLog -LogPath $LogPath -Message "Installing $DisplayName with winget package id: $PackageId"
    Invoke-ToolCapture -LogPath $LogPath -FilePath $winget -Arguments @(
        "install",
        "--id", $PackageId,
        "-e",
        "--source", "winget",
        "--accept-package-agreements",
        "--accept-source-agreements",
        "--silent"
    ) -Check | Out-Null

    Refresh-CommonToolPaths
}

function Install-PodmanWithWinget {
    param([Parameter(Mandatory = $true)][string]$LogPath)

    $errors = New-Object System.Collections.Generic.List[string]
    foreach ($packageId in @("Podman.CLI", "RedHat.Podman")) {
        try {
            Install-WingetPackage -LogPath $LogPath -PackageId $packageId -DisplayName "Podman"
            return
        }
        catch {
            $message = $_.Exception.Message
            $errors.Add("${packageId}: ${message}") | Out-Null
            Write-RequirementLog -LogPath $LogPath -Message "Podman winget package attempt failed for ${packageId}: ${message}"
        }
    }

    throw "Podman could not be installed with winget. Attempts: $($errors -join ' ; ')"
}

function Ensure-PodmanRequirement {
    param([Parameter(Mandatory = $true)][string]$LogPath)

    $podman = Resolve-ContainerRuntimeCli -Runtime "podman"
    if ([string]::IsNullOrWhiteSpace($podman)) {
        Write-RequirementLog -LogPath $LogPath -Message "Podman was selected but podman.exe was not found. Attempting winget install."
        Install-PodmanWithWinget -LogPath $LogPath
        Refresh-CommonToolPaths
        $podman = Resolve-ContainerRuntimeCli -Runtime "podman"
    }

    if ([string]::IsNullOrWhiteSpace($podman)) {
        Write-RequirementLog -LogPath $LogPath -Message "Podman was installed or requested, but podman.exe could not be found afterward. Expected locations include `%LOCALAPPDATA%\Programs\Podman\podman.exe`."
        exit 43
    }

    Write-RequirementLog -LogPath $LogPath -Message "Podman CLI: $podman"

    $inspect = Invoke-ToolCapture -LogPath $LogPath -FilePath $podman -Arguments @("machine", "inspect")
    if ([int]$inspect.ExitCode -ne 0) {
        Write-RequirementLog -LogPath $LogPath -Message "No initialized Podman machine was detected. Running podman machine init."
        Invoke-ToolCapture -LogPath $LogPath -FilePath $podman -Arguments @("machine", "init") -Check | Out-Null
    }

    $start = Invoke-ToolCapture -LogPath $LogPath -FilePath $podman -Arguments @("machine", "start")
    if ([int]$start.ExitCode -ne 0) {
        Write-RequirementLog -LogPath $LogPath -Message "podman machine start did not complete cleanly. The final runtime check will report whether Podman is usable."
    }

    Refresh-CommonToolPaths
}

function Ensure-GitRequirement {
    param([Parameter(Mandatory = $true)][string]$LogPath)

    $git = Resolve-ApplicationCommand -Name "git" -CandidatePaths @(
        "$env:ProgramFiles\Git\cmd\git.exe",
        "$env:ProgramFiles\Git\bin\git.exe",
        "${env:ProgramFiles(x86)}\Git\cmd\git.exe",
        "${env:ProgramFiles(x86)}\Git\bin\git.exe"
    )

    if ([string]::IsNullOrWhiteSpace($git)) {
        Install-WingetPackage -LogPath $LogPath -PackageId "Git.Git" -DisplayName "Git"
        $git = Resolve-ApplicationCommand -Name "git" -CandidatePaths @(
            "$env:ProgramFiles\Git\cmd\git.exe",
            "$env:ProgramFiles\Git\bin\git.exe",
            "${env:ProgramFiles(x86)}\Git\cmd\git.exe",
            "${env:ProgramFiles(x86)}\Git\bin\git.exe"
        )
    }

    if ([string]::IsNullOrWhiteSpace($git)) {
        throw "Git was installed or requested, but git.exe could not be found afterward."
    }

    Write-RequirementLog -LogPath $LogPath -Message "Git: $git"
    Invoke-ToolCapture -LogPath $LogPath -FilePath $git -Arguments @("--version") -Check | Out-Null
    Write-RequirementLog -LogPath $LogPath -Message "Git requirement: OK"
}

function Ensure-OpenSSHClientRequirement {
    param([Parameter(Mandatory = $true)][string]$LogPath)

    $sshCandidates = @("$env:SystemRoot\System32\OpenSSH\ssh.exe", "$env:SystemRoot\Sysnative\OpenSSH\ssh.exe")
    $scpCandidates = @("$env:SystemRoot\System32\OpenSSH\scp.exe", "$env:SystemRoot\Sysnative\OpenSSH\scp.exe")
    $keygenCandidates = @("$env:SystemRoot\System32\OpenSSH\ssh-keygen.exe", "$env:SystemRoot\Sysnative\OpenSSH\ssh-keygen.exe")

    $ssh = Resolve-ApplicationCommand -Name "ssh" -CandidatePaths $sshCandidates
    $scp = Resolve-ApplicationCommand -Name "scp" -CandidatePaths $scpCandidates
    $sshKeygen = Resolve-ApplicationCommand -Name "ssh-keygen" -CandidatePaths $keygenCandidates

    if ([string]::IsNullOrWhiteSpace($ssh) -or [string]::IsNullOrWhiteSpace($scp) -or [string]::IsNullOrWhiteSpace($sshKeygen)) {
        Write-RequirementLog -LogPath $LogPath -Message "OpenSSH Client tools are missing. Attempting to enable the Windows OpenSSH Client capability."
        try {
            $capabilityName = "OpenSSH.Client~~~~0.0.1.0"
            $capability = Get-WindowsCapability -Online -Name $capabilityName -ErrorAction Stop
            if ($null -eq $capability -or $capability.State -ne "Installed") {
                Add-WindowsCapability -Online -Name $capabilityName -ErrorAction Stop | Out-Null
            }
        }
        catch {
            Write-RequirementLog -LogPath $LogPath -Message "OpenSSH Client automatic installation failed: $($_.Exception.Message)"
            throw "OpenSSH Client is required for website publishing. Enable the Windows OpenSSH Client optional feature or run PowerShell as Administrator: Add-WindowsCapability -Online -Name OpenSSH.Client~~~~0.0.1.0"
        }

        Refresh-CommonToolPaths
        $ssh = Resolve-ApplicationCommand -Name "ssh" -CandidatePaths $sshCandidates
        $scp = Resolve-ApplicationCommand -Name "scp" -CandidatePaths $scpCandidates
        $sshKeygen = Resolve-ApplicationCommand -Name "ssh-keygen" -CandidatePaths $keygenCandidates
    }

    if ([string]::IsNullOrWhiteSpace($ssh) -or [string]::IsNullOrWhiteSpace($scp) -or [string]::IsNullOrWhiteSpace($sshKeygen)) {
        throw "OpenSSH Client installation completed, but ssh.exe/scp.exe/ssh-keygen.exe could not all be found."
    }

    Write-RequirementLog -LogPath $LogPath -Message "ssh: $ssh"
    Write-RequirementLog -LogPath $LogPath -Message "scp: $scp"
    Write-RequirementLog -LogPath $LogPath -Message "ssh-keygen: $sshKeygen"
    Invoke-ToolCapture -LogPath $LogPath -FilePath $ssh -Arguments @("-V") | Out-Null
    Write-RequirementLog -LogPath $LogPath -Message "OpenSSH Client requirement: OK"
}

function Test-OllamaApi {
    try {
        Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -Method Get -TimeoutSec 3 | Out-Null
        return $true
    }
    catch {
        return $false
    }
}

function Ensure-OllamaRequirement {
    param([Parameter(Mandatory = $true)][string]$LogPath)

    $ollama = Resolve-ApplicationCommand -Name "ollama" -CandidatePaths @(
        "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe",
        "$env:ProgramFiles\Ollama\ollama.exe",
        "${env:ProgramFiles(x86)}\Ollama\ollama.exe"
    )

    if ([string]::IsNullOrWhiteSpace($ollama)) {
        Install-WingetPackage -LogPath $LogPath -PackageId "Ollama.Ollama" -DisplayName "Ollama"
        $ollama = Resolve-ApplicationCommand -Name "ollama" -CandidatePaths @(
            "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe",
            "$env:ProgramFiles\Ollama\ollama.exe",
            "${env:ProgramFiles(x86)}\Ollama\ollama.exe"
        )
    }

    if ([string]::IsNullOrWhiteSpace($ollama)) {
        throw "Ollama was installed or requested, but ollama.exe could not be found afterward."
    }

    Write-RequirementLog -LogPath $LogPath -Message "Ollama: $ollama"
    Invoke-ToolCapture -LogPath $LogPath -FilePath $ollama -Arguments @("--version") | Out-Null

    if (-not (Test-OllamaApi)) {
        Write-RequirementLog -LogPath $LogPath -Message "Ollama API is not reachable at http://127.0.0.1:11434/api/tags. Attempting to start ollama serve in the background."
        try {
            Start-Process -FilePath $ollama -ArgumentList "serve" -WindowStyle Hidden -ErrorAction SilentlyContinue | Out-Null
            Start-Sleep -Seconds 3
        }
        catch {
            Write-RequirementLog -LogPath $LogPath -Message "Could not start ollama serve automatically: $($_.Exception.Message)"
        }
    }

    if (Test-OllamaApi) {
        Write-RequirementLog -LogPath $LogPath -Message "Ollama API requirement: OK"
    }
    else {
        Write-RequirementLog -LogPath $LogPath -Message "WARNING: Ollama CLI is installed, but the local API is not reachable yet. Start Ollama after installation if local model features are needed."
    }
}

function Check-WslRequirement {
    param([Parameter(Mandatory = $true)][string]$LogPath)

    $wsl = Resolve-ApplicationCommand -Name "wsl" -CandidatePaths @(
        "$env:SystemRoot\System32\wsl.exe",
        "$env:SystemRoot\Sysnative\wsl.exe"
    )

    if ([string]::IsNullOrWhiteSpace($wsl)) {
        Write-RequirementLog -LogPath $LogPath -Message "WARNING: wsl.exe was not found. The container runtime may still be usable, but WSL-backed Main Computer features will need WSL installed."
        Write-RequirementLog -LogPath $LogPath -Message "Install WSL with: wsl --install"
        return
    }

    Write-RequirementLog -LogPath $LogPath -Message "WSL: $wsl"
    Invoke-ToolCapture -LogPath $LogPath -FilePath $wsl -Arguments @("--status") | Out-Null
    Invoke-ToolCapture -LogPath $LogPath -FilePath $wsl -Arguments @("--list", "--verbose") | Out-Null
}

function Invoke-HostRequirementPreparation {
    param(
        [Parameter(Mandatory = $true)][string]$LogPath,
        [Parameter(Mandatory = $true)][ValidateSet("docker", "podman")][string]$SelectedRuntime,
        [switch]$SkipDockerRequirement,
        [switch]$SkipHostRequirementInstall
    )

    Write-LogBlock -LogPath $LogPath -Title "host requirements" -Text "Checking container runtime, Git, OpenSSH Client, Ollama, and WSL host requirements."
    Write-RequirementLog -LogPath $LogPath -Message ""
    Write-RequirementLog -LogPath $LogPath -Message "Checking Main Computer host requirements."

    if ($SkipDockerRequirement) {
        Write-RequirementLog -LogPath $LogPath -Message "Skipping container runtime requirement check because -SkipDockerRequirement was set."
    }
    else {
        if ($SelectedRuntime -eq "podman") {
            Ensure-PodmanRequirement -LogPath $LogPath
        }
        Assert-ContainerRuntimeRequirement -LogPath $LogPath -SelectedRuntime $SelectedRuntime
    }

    if ($SkipHostRequirementInstall) {
        Write-RequirementLog -LogPath $LogPath -Message "Skipping Git/OpenSSH/Ollama install/repair because -SkipHostRequirementInstall was set."
    }
    else {
        Ensure-GitRequirement -LogPath $LogPath
        Ensure-OpenSSHClientRequirement -LogPath $LogPath
        Ensure-OllamaRequirement -LogPath $LogPath
    }

    Check-WslRequirement -LogPath $LogPath
    Write-RequirementLog -LogPath $LogPath -Message "Host requirement preparation complete."
    Write-RequirementLog -LogPath $LogPath -Message ""
}

$packageRoot = Resolve-FullPath (Split-Path -Parent $MyInvocation.MyCommand.Path)
$payloadRoot = Join-Path $packageRoot "payload\main_computer_test"
$bootstrapScript = Join-Path $payloadRoot "bootstrap-main-computer-python-windows.ps1"
$logDir = Join-Path $packageRoot "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

$timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$logPath = Join-Path $logDir "main-computer-python-installer-$timestamp.log"
$stdoutPath = Join-Path $logDir "main-computer-python-installer-$timestamp.stdout.txt"
$stderrPath = Join-Path $logDir "main-computer-python-installer-$timestamp.stderr.txt"

Write-Host "Main Computer package root: $packageRoot"
Write-Host "Main Computer wrapper log: $logPath"

Write-LogLine -LogPath $logPath -Message "Main Computer NSIS package installer v7"
Write-LogLine -LogPath $logPath -Message "Timestamp UTC: $((Get-Date).ToUniversalTime().ToString('o'))"
Write-LogLine -LogPath $logPath -Message "Package root:  $packageRoot"
Write-LogLine -LogPath $logPath -Message "Payload root:  $payloadRoot"
Write-LogLine -LogPath $logPath -Message "Bootstrap:     $bootstrapScript"
Write-LogLine -LogPath $logPath -Message "Container runtime selected by installer UI/parameter: $ContainerRuntime"
$EffectiveContainerRuntime = Resolve-InstallerContainerRuntime -LogPath $logPath -SelectedRuntime $ContainerRuntime
Write-LogLine -LogPath $logPath -Message "Effective container runtime for this install: $EffectiveContainerRuntime"

Invoke-HostRequirementPreparation -LogPath $logPath -SelectedRuntime $EffectiveContainerRuntime -SkipDockerRequirement:$SkipDockerRequirement -SkipHostRequirementInstall:$SkipHostRequirementInstall

if (-not (Test-Path -LiteralPath $payloadRoot -PathType Container)) {
    Write-LogLine -LogPath $logPath -Message "ERROR: Packaged payload directory was not found: $payloadRoot"
    Fail "Packaged payload directory was not found: $payloadRoot"
}
if (-not (Test-Path -LiteralPath $bootstrapScript -PathType Leaf)) {
    Write-LogLine -LogPath $logPath -Message "ERROR: Packaged Python bootstrap script was not found: $bootstrapScript"
    Fail "Packaged Python bootstrap script was not found: $bootstrapScript"
}

$bootstrapArgs = @(
    "-NoProfile",
    "-ExecutionPolicy", "Bypass",
    "-File", $bootstrapScript,
    "-RepoRoot", $payloadRoot,
    "-RuntimeProfile", $RuntimeProfile,
    "-Mode", $Mode,
    "-InstallAction", $InstallAction,
    "-ContainerRuntime", $EffectiveContainerRuntime
)

if (-not [string]::IsNullOrWhiteSpace($InstallRoot)) {
    $bootstrapArgs += @("-InstallRoot", $InstallRoot)
}
if (-not $AllowReHome) {
    $bootstrapArgs += "-NoReHome"
}
if ($SkipAppStart) {
    $bootstrapArgs += "-SkipAppStart"
}
if ($PrecheckOnly) {
    $bootstrapArgs += "-PrecheckOnly"
}
if ($NoPythonDownload) {
    $bootstrapArgs += "-NoPythonDownload"
}
if ($VerboseBootstrap) {
    $bootstrapArgs += "-VerboseBootstrap"
}
if ($RemainingBootstrapArgs.Count -gt 0) {
    $bootstrapArgs += $RemainingBootstrapArgs
}

$powershellCommand = (Get-Command "powershell.exe" -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1)
if ($null -eq $powershellCommand -or [string]::IsNullOrWhiteSpace($powershellCommand.Source)) {
    Write-LogLine -LogPath $logPath -Message "ERROR: powershell.exe was not found on PATH."
    Fail "powershell.exe was not found on PATH."
}

$argumentLine = ($bootstrapArgs | ForEach-Object { Quote-ProcessArgument ([string]$_) }) -join " "

# The installer-selected runtime must win over stale inherited environment
# variables.  The Python bootstrap and installed services still receive an
# explicit --container-runtime argument, but the lower-level resolver also
# honors MAIN_COMPUTER_CONTAINER_RUNTIME for spawned helpers.
Write-LogLine -LogPath $logPath -Message "Fencing container runtime environment for Python bootstrap child: MAIN_COMPUTER_CONTAINER_RUNTIME=$EffectiveContainerRuntime"
$env:MAIN_COMPUTER_CONTAINER_RUNTIME = $EffectiveContainerRuntime
foreach ($containerOverrideName in @(
    "MAIN_COMPUTER_CONTAINER_COMMAND",
    "MAIN_COMPUTER_CONTAINER_COMPOSE_COMMAND",
    "MAIN_COMPUTER_DOCKER_COMMAND",
    "MAIN_COMPUTER_DOCKER",
    "MAIN_COMPUTER_DOCKER_COMPOSE",
    "MAIN_COMPUTER_DOCKER_COMPOSE_COMMAND"
)) {
    if (-not [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($containerOverrideName, "Process"))) {
        Write-LogLine -LogPath $logPath -Message "Ignoring inherited $containerOverrideName because installer selected container runtime $EffectiveContainerRuntime."
    }
    [Environment]::SetEnvironmentVariable($containerOverrideName, $null, "Process")
}

Write-Host "Running packaged Main Computer Python installer from:"
Write-Host "  $payloadRoot"
Write-Host "Python bootstrap log:"
Write-Host "  $logPath"
Write-Host "Selected container runtime:"
Write-Host "  $ContainerRuntime"
Write-Host "Effective container runtime:"
Write-Host "  $EffectiveContainerRuntime"
Write-Host ""

Write-LogBlock -LogPath $logPath -Title "command" -Text "$($powershellCommand.Source) $argumentLine"

# RC04I1: keep the existing redirected logs and Start-Process -Wait contract.
# Only project recognized progress records onto the installer details window.
# Arbitrary command lines, paths, URLs, exception text and pip -vvv noise stay
# in the existing diagnostic files, not in the UI.
function Get-InstallerProgressLine {
    param([AllowEmptyString()][string]$Line)
    $lineText = $Line.Trim()
    switch -Regex ($lineText) {
        '^Verifying managed Python:' { return 'Verifying managed Python' }
        '^Provisioning managed CPython' { return 'Provisioning managed Python' }
        '^Downloading:' { return 'Downloading managed Python prerequisite' }
        '^Using cached download:' { return 'Using cached prerequisite' }
        '^Handing off to Python bootstrap driver:' { return 'Starting Python bootstrap' }
        '^Starting Python-owned Main Computer golden path install\.' { return 'Preparing Main Computer installation' }
        '^MC INSTALL STOP (debug|safe|unleashed) (BEGIN|PASS|ALREADY_STOPPED)(?:\s|$)' { return "Stopping selected installation: $($Matches[2])" }
        '^MC UPGRADE journal=' { return 'Preparing upgrade recovery point' }
        '^MC UPGRADE directory ACLs copied=(\d+/\d+)' { return "Preserving directory permissions: $($Matches[1])" }
        '^MC UPGRADE state copied=(\d+/\d+)' { return "Preserving user files: $($Matches[1])" }
        '^MC UPGRADE preserved user files=(\d+)' { return "Preserved user files: $($Matches[1])" }
        '^MC UPGRADE (INSTALLED_AWAITING_VERIFICATION|PREPARED|COMMITTED|ABORTED|FAILED|FAILED_BEFORE_REPLACEMENT)(?:\s|$)' { return "Upgrade: $($Matches[1])" }
        '^MC INSTALL MIGRATIONS BEGIN' { return 'Checking and migrating persistent data' }
        '^MC INSTALL MIGRATIONS PASS stores=(\d+)' { return "Persistent data migrations: PASS ($($Matches[1]) stores)" }
        '^MC INSTALL MIGRATIONS FAIL' { return 'Persistent data migration failed; see diagnostic log' }
        '^MC USER FILE MIGRATE ' { return 'Migrating a user file (original retained)' }
        '^MC USER FILE REACTIVATE ' { return 'Recovering preserved user work' }
        '^Existing install root found\. Preserving' { return 'Archiving previous installation' }
        '^Zip verified:' { return 'Installation archive verified' }
        '^Building clean install export' { return 'Building installation export' }
        '^Extracting install tree' { return 'Extracting installation files' }
        '^Using existing virtual environment:' { return 'Using existing Python environment' }
        '^Removing incomplete virtual environment:' { return 'Replacing incomplete Python environment' }
        '^\S.* -m venv --without-pip(?:\s|$)' { return 'Creating Python environment' }
        '^Seeding pip from wheel:' { return 'Installing pip from local wheel' }
        '^Pip requirements log:' { return 'Installing Python requirements' }
        '^Pip install log:' { return 'Installing Main Computer Python package' }
        '^Collecting ([A-Za-z0-9][A-Za-z0-9_.-]{0,79})(?=\s|[<>=!~;\[]|$)' { return "Collecting $($Matches[1])" }
        '^Installing collected packages:' { return 'Installing collected Python packages' }
        '^Installing build dependencies(?:\s|:|$)' { return 'Installing Python build dependencies' }
        '^Getting requirements to build editable(?:\s|:|$)' { return 'Resolving editable package build requirements' }
        '^Preparing editable metadata(?:\s|:|$)' { return 'Preparing editable package metadata' }
        '^Building editable for main-computer-test' { return 'Building Main Computer package' }
        '^Successfully installed main-computer-test(?:-[A-Za-z0-9_.+-]+)?(?:\s|$)' { return 'Main Computer package installed' }
        '^Successfully installed\s' { return 'Python package installation completed' }
        '^Main Computer CLI:' { return 'Main Computer CLI created' }
        '^Pip check log:' { return 'Checking Python dependencies' }
        '^No broken requirements found\.$' { return 'Dependency check: PASS' }
        '^main_computer import ok$' { return 'Main Computer import: PASS' }
        '^Skipping Mathics optional dependency install' { return 'Skipping optional Mathics install' }
        '^\S.* -m tools\.mcel_gateway_domains provision(?:\s|$)' { return 'Provisioning gateway domain' }
        '^MC GATEWAY DOMAIN PROVISIONED (debug|safe|unleashed)$' { return "Gateway provisioned: $($Matches[1])" }
        '^Python-owned golden path install complete\.$' { return 'Python bootstrap complete' }
        '^App start skipped' { return 'Application startup deferred to launcher' }
        '^ERROR:|^\[FAIL\]|^Traceback \(most recent call last\):' { return 'Bootstrap reported an error; see diagnostic log' }
    }
    return $null
}

function Write-InstallerProgressLine {
    param([AllowEmptyString()][string]$Line, $State)
    $message = Get-InstallerProgressLine -Line $Line
    if ($null -ne $message -and $message -ne $State.Last) {
        $State.Last = $message
        Write-Host "MC INSTALL $message"
    }
}

function Read-InstallerProgressFile {
    param($Tail, $State, [switch]$Final)
    if ($null -eq $Tail.Reader) {
        if (-not (Test-Path -LiteralPath $Tail.Path -PathType Leaf)) { return }
        $stream = [IO.File]::Open($Tail.Path, [IO.FileMode]::Open, [IO.FileAccess]::Read,
            ([IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete))
        try { $Tail.Reader = [IO.StreamReader]::new($stream, [Text.Encoding]::UTF8, $true) }
        catch { $stream.Dispose(); throw }
    }
    # Read only new characters. Buffer unfinished records between polls so a
    # split write cannot expose an unrecognized suffix or replay a whole file.
    $buffer = New-Object char[] 4096
    $limit = if ($Final) { [int]::MaxValue } else { 16 }
    for ($i = 0; $i -lt $limit; $i++) {
        $count = $Tail.Reader.Read($buffer, 0, $buffer.Length)
        if ($count -eq 0) { break }
        $text = $Tail.Pending + [string]::new($buffer, 0, $count)
        $lines = @($text -split "`n")
        for ($j = 0; $j -lt ($lines.Count - 1); $j++) {
            if (-not $Tail.Discard) { Write-InstallerProgressLine -Line $lines[$j] -State $State }
            $Tail.Discard = $false
        }
        $Tail.Pending = $lines[$lines.Count - 1]
        if ($Tail.Pending.Length -gt 16384) { $Tail.Pending = ''; $Tail.Discard = $true }
    }
    if ($Final -and -not $Tail.Discard -and $Tail.Pending.Length -gt 0) {
        Write-InstallerProgressLine -Line $Tail.Pending -State $State
        $Tail.Pending = ''
    }
}

function Invoke-BootstrapWithLiveOutput {
    param([string]$Executable, [string]$Arguments, [string]$StdoutPath, [string]$StderrPath,
        [int]$HeartbeatSeconds = 10)
    $worker = [PowerShell]::Create()
    $tails = @(
        [pscustomobject]@{Path=$StdoutPath; Reader=$null; Pending=''; Discard=$false; Disabled=$false},
        [pscustomobject]@{Path=$StderrPath; Reader=$null; Pending=''; Discard=$false; Disabled=$false}
    )
    $state = [pscustomobject]@{Last='Launching Python bootstrap'}
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $lastHeartbeat = 0.0
    Write-Host "MC INSTALL $($state.Last)"
    try {
        # The runspace only performs the original synchronous launch. In
        # particular -Wait is retained (Windows process-tree wait), while the
        # calling runspace can stream logs and heartbeats into nsExec.
        $launch = {
            param($Exe, $ArgLine, $OutPath, $ErrPath)
            $ErrorActionPreference = 'Stop'
            $process = Start-Process -FilePath $Exe -ArgumentList $ArgLine -Wait -PassThru -NoNewWindow `
                -RedirectStandardOutput $OutPath -RedirectStandardError $ErrPath
            [int]$process.ExitCode
        }
        [void]$worker.AddScript($launch.ToString()).AddArgument($Executable).AddArgument($Arguments).AddArgument($StdoutPath).AddArgument($StderrPath)
        $async = $worker.BeginInvoke()
        do {
            foreach ($tail in $tails) {
                if ($tail.Disabled) { continue }
                try { Read-InstallerProgressFile -Tail $tail -State $state }
                catch {
                    $tail.Disabled = $true
                    Write-Host 'MC INSTALL Live log display unavailable for one stream; original diagnostic log retained.'
                }
            }
            $elapsed = $clock.Elapsed.TotalSeconds
            if (($elapsed - $lastHeartbeat) -ge $HeartbeatSeconds) {
                Write-Host ('MC INSTALL RUNNING elapsed={0}s last={1}' -f [int]$elapsed, $state.Last)
                $lastHeartbeat = $elapsed
            }
            if (-not $async.IsCompleted) { Start-Sleep -Milliseconds 200 }
        } while (-not $async.IsCompleted)
        $result = @($worker.EndInvoke($async))
        foreach ($tail in $tails) {
            if ($tail.Disabled) { continue }
            try { Read-InstallerProgressFile -Tail $tail -State $state -Final }
            catch { Write-Host 'MC INSTALL Final live log display unavailable; original diagnostic log retained.' }
        }
        if ($worker.HadErrors -or $result.Count -ne 1) { throw 'Could not obtain bootstrap child exit code.' }
        return [int]$result[0]
    }
    finally {
        foreach ($tail in $tails) { if ($null -ne $tail.Reader) { $tail.Reader.Dispose() } }
        $worker.Dispose()
    }
}

$exitCode = Invoke-BootstrapWithLiveOutput -Executable $powershellCommand.Source -Arguments $argumentLine `
    -StdoutPath $stdoutPath -StderrPath $stderrPath

$stdoutText = ""
$stderrText = ""
if (Test-Path -LiteralPath $stdoutPath -PathType Leaf) {
    $stdoutText = Get-Content -LiteralPath $stdoutPath -Raw -ErrorAction SilentlyContinue
}
if (Test-Path -LiteralPath $stderrPath -PathType Leaf) {
    $stderrText = Get-Content -LiteralPath $stderrPath -Raw -ErrorAction SilentlyContinue
}

# Classify the actual terminal exception, never a runtime setting printed
# during a successful preflight. Keep the child exit code distinct from NSIS.
function Get-BootstrapFailureResult {
    param([int]$ChildExitCode, [string]$Output, [string]$ErrorOutput)
    $code = $ChildExitCode
    $reason = if ($code -eq 0) { 'PASS' } else { 'BOOTSTRAP_FAILED' }
    if ($code -ne 0) {
        $combined = "$Output`n$ErrorOutput"
        $exceptions = [regex]::Matches($combined, '(?m)^(?:[A-Za-z_][A-Za-z0-9_]*\.)*(?<kind>[A-Za-z_][A-Za-z0-9_]*(?:Error|Exception)):[ \t]*(?<message>[^\r\n]*)')
        $terminal = if ($exceptions.Count -gt 0) { $exceptions[$exceptions.Count - 1] } else { $null }
        if ($null -ne $terminal) {
            $kind = $terminal.Groups['kind'].Value
            $message = $terminal.Groups['message'].Value
            $reason = $kind
            # Report the machine-readable token, not arbitrary exception text
            # that may contain private paths or credentials. Raw logs stay local.
            if ($message -cmatch '^([A-Z][A-Z0-9_]{2,})(?:\s|:|$)') { $reason = $Matches[1] }
            if ($kind -eq 'ContainerRuntimeResolutionError') { $code = 43 }
            elseif ($message -match '^(Archive verification failed|Could not archive existing install root)') { $code = 61; $reason = 'INSTALL_ARCHIVE_FAILED' }
        }
        elseif ($combined -match '(?m)^(Archive verification failed|Could not archive existing install root)') { $code = 61; $reason = 'INSTALL_ARCHIVE_FAILED' }
        # Exit 43 is reserved for the explicit container readiness error.
        if ($code -eq 43 -and ($null -eq $terminal -or $kind -ne 'ContainerRuntimeResolutionError')) { $code = 1 }
    }
    return [pscustomobject]@{child_exit_code=$ChildExitCode; wrapper_exit_code=$code; failure_code=$reason}
}
$result = Get-BootstrapFailureResult -ChildExitCode $exitCode -Output $stdoutText -ErrorOutput $stderrText
$exitCode = $result.wrapper_exit_code
if ($exitCode -eq 61) {
    Write-LogLine -LogPath $logPath -Message 'Detected install-root archive preservation failure; returning installer-specific exit code 61.'
} elseif ($exitCode -eq 43) {
    Write-LogLine -LogPath $logPath -Message 'Detected container runtime resolution failure; returning installer-specific exit code 43.'
}
# The maintainer can retrieve this specific execution result without guessing
# from NSIS's generic outer exit code. Preserve all original log files.
[ordered]@{schema='mc.installer-bootstrap-result.v1'; child_exit_code=$result.child_exit_code;
    wrapper_exit_code=$exitCode; failure_code=$result.failure_code; log=$logPath;
    stdout=$stdoutPath; stderr=$stderrPath} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $logDir 'bootstrap-result.json') -Encoding UTF8
Write-Host "MC INSTALL BOOTSTRAP child_exit=$($result.child_exit_code) wrapper_exit=$exitCode reason=$($result.failure_code) log=$logPath"

Write-LogBlock -LogPath $logPath -Title "stdout" -Text $stdoutText
Write-LogBlock -LogPath $logPath -Title "stderr" -Text $stderrText
Write-LogBlock -LogPath $logPath -Title "exit" -Text "Exit code: $exitCode"

# Raw stdout/stderr are retained in the logs above, not replayed to NSIS.

if ($exitCode -ne 0) {
    Write-Host ""
    Write-Host "Main Computer Python installer failed with exit code $exitCode."
    Write-Host "Log file: $logPath"
}
else {
    Write-Host ""
    Write-Host "Main Computer Python installer completed successfully."
    Write-Host "Log file: $logPath"
}

exit $exitCode

'@

    $parent = Split-Path -Parent $WrapperPath
    New-DirectoryLongPath -Path $parent
    $wrapper | Set-Content -LiteralPath $WrapperPath -Encoding UTF8
}

function Write-NsisDefinition {
    param([Parameter(Mandatory = $true)][string]$NsiPath)

    $nsi = @'
; MainComputer.experimental-v7.generated.nsi
;
; Generated by build-main-computer-nsis-installer.experimental-v7.ps1.
; This keeps the NSIS experiment additive and avoids depending on an external
; installer definition while the installer flow is still being proven.
;
; v7 keeps v6 mode/shortcut behavior, checks host requirements, and uses requirements.txt during the Python install path. It keeps the real installer question page for Unleashed/Debug/Safe mode, adds a separate required Docker/Podman runtime page, and
; creates a user-visible shortcut that starts the installed tree with
; start_v2.bat -OpenBrowser.

!ifndef MainComputerVersion
  !define MainComputerVersion "0.1.0"
!endif

!ifndef StageRoot
  !error "StageRoot must be passed by build-main-computer-nsis-installer.experimental-v7.ps1"
!endif

!ifndef OutputRoot
  !error "OutputRoot must be passed by build-main-computer-nsis-installer.experimental-v7.ps1"
!endif

!include "LogicLib.nsh"
!include "nsDialogs.nsh"
!include "FileFunc.nsh"

Unicode true
Name "Main Computer"
OutFile "${OutputRoot}\MainComputer-${MainComputerVersion}-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\Main Computer"
RequestExecutionLevel user
ShowInstDetails show
ShowUninstDetails show
SetCompressor /SOLID lzma
XPStyle on

Var VerifyDebugRun
Var VerifyOperation
Var VerifyRunId
Var VerifyRejectCode
Var InstallAction
Var UpgradeRadio
Var FreshRadio
Var UpgradeDialog
Var RecoveryAction
Var RevertRadio
Var BackupRadio
Var RestoreRadio
Var RecoveryDialog
Var RecoveryPath
Var RecoveryPathText
Var RecoveryBrowse
Var PackageRoot
Var ExistingSlotAtSelection
Var ModeDialog
Var ModeRadioUnleashed
Var ModeRadioDebug
Var ModeRadioSafe
Var DesktopShortcutCheckbox
Var InstallModeKey
Var InstallModeArg
Var ShortcutModeName
Var ResolvedInstallRoot
Var ShouldCreateDesktopShortcut
Var ContainerRuntimeDialog
Var ContainerRuntimeRadioDocker
Var ContainerRuntimeRadioPodman
Var ContainerRuntimeArg
Var ContainerRuntimeName

Page custom ModePage ModePageLeave
Page custom ExistingInstallPage ExistingInstallPageLeave
Page custom RecoveryPathPage RecoveryPathPageLeave
Page custom ContainerRuntimePage ContainerRuntimePageLeave
Page instfiles

Function .onInit
  StrCpy $InstallModeKey "unleashed"
  StrCpy $InstallModeArg "Unleashed"
  StrCpy $ShortcutModeName "Unleashed"
  StrCpy $ResolvedInstallRoot "$PROFILE\.main-computer-tools\installs\main_computer_test-test-unleashed"
  StrCpy $ShouldCreateDesktopShortcut "1"
  StrCpy $ContainerRuntimeArg ""
  StrCpy $ContainerRuntimeName ""
  StrCpy $VerifyDebugRun "0"
  StrCpy $InstallAction "new"
  StrCpy $RecoveryAction ""
  StrCpy $RecoveryPath ""
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/VERIFYDEBUG" $1
  ${IfNot} ${Errors}
    StrCpy $VerifyDebugRun "1"
    StrCpy $InstallModeKey "debug"
    StrCpy $InstallModeArg "Debug"
    StrCpy $ShortcutModeName "Debug"
    Call ResolveSelectedInstallRoot
  ${EndIf}
  StrCpy $VerifyOperation ""
  ClearErrors
  ${GetOptions} $0 "/VERIFYOP=" $1
  ${IfNot} ${Errors}
    StrCpy $VerifyOperation $1
    Call ConfigureVerificationOperation
  ${Else}
    ; Unattended execution without a selected operation must never default
    ; to a new Unleashed installation.
    IfSilent 0 normal_init
    SetErrorLevel 2
    Quit
    normal_init:
  ${EndIf}
FunctionEnd

; Debug acceptance entry point. Ordinary interactive pages are unchanged.
; All five paths enter the SAME sections and recovery preview/apply code.
Function ConfigureVerificationOperation
  StrCpy $VerifyRejectCode "20" ; Debug-only guard
  ${If} $VerifyDebugRun != "1"
    Goto invalid_verify_operation
  ${EndIf}
  StrCpy $VerifyRejectCode "21" ; operation name
  ${If} $VerifyOperation != "install"
  ${AndIf} $VerifyOperation != "upgrade"
  ${AndIf} $VerifyOperation != "revert"
  ${AndIf} $VerifyOperation != "backup"
  ${AndIf} $VerifyOperation != "restore"
    Goto invalid_verify_operation
  ${EndIf}
  StrCpy $VerifyRejectCode "22" ; run token
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/VERIFYRUN=" $VerifyRunId
  IfErrors invalid_verify_operation
  StrLen $1 $VerifyRunId
  StrCmp $1 "12" 0 invalid_verify_operation
  StrCpy $2 0
  verify_id_loop:
    StrCpy $3 $VerifyRunId 1 $2
    ; Require a fixed-length lower-case hex token, never an arbitrary path.
    StrCpy $4 "0123456789abcdef"
    StrCpy $5 0
    verify_hex_loop:
      StrCpy $6 $4 1 $5
      StrCmp $6 "" invalid_verify_operation
      StrCmpS $3 $6 verify_hex_ok
      IntOp $5 $5 + 1
      Goto verify_hex_loop
    verify_hex_ok:
    IntOp $2 $2 + 1
    IntCmp $2 12 verify_id_done verify_id_loop invalid_verify_operation
  verify_id_done:
  StrCpy $VerifyRejectCode "23" ; isolated staging root
  ; Ignore any /D override for the automated lane. Use a new isolated
  ; short package directory; never replace the shared Setup payload.
  StrCpy $INSTDIR "$PROFILE\.mcv\$VerifyRunId"
  System::Call 'kernel32::GetFileAttributesW(w "$PROFILE\.mcv") i.r1'
  ${If} $1 != -1
    IntOp $2 $1 & 0x410
    ${If} $2 != 16
      Goto invalid_verify_operation
    ${EndIf}
  ${EndIf}
  IfFileExists "$INSTDIR" invalid_verify_operation 0
  IfFileExists "$INSTDIR\*.*" invalid_verify_operation 0
  StrCpy $VerifyRejectCode "24" ; existing-slot policy
  StrCpy $ShouldCreateDesktopShortcut "0"
  StrCpy $ExistingSlotAtSelection "0"
  IfFileExists "$ResolvedInstallRoot\*.*" 0 +2
  StrCpy $ExistingSlotAtSelection "1"
  ${If} $VerifyOperation == "install"
    StrCpy $InstallAction "new"
    ${If} $ExistingSlotAtSelection == "1"
      ClearErrors
      ${GetOptions} $0 "/VERIFYFRESH" $1
      IfErrors invalid_verify_operation
      StrCpy $InstallAction "fresh"
    ${EndIf}
  ${ElseIf} $VerifyOperation == "upgrade"
    StrCmp $ExistingSlotAtSelection "1" 0 invalid_verify_operation
    StrCpy $InstallAction "upgrade"
  ${Else}
    StrCpy $RecoveryAction $VerifyOperation
    StrCpy $InstallAction "maintenance"
    ${If} $ExistingSlotAtSelection != "1"
      ; Restore into an empty slot follows the existing portable route.
      StrCmp $VerifyOperation "restore" 0 invalid_verify_operation
      StrCpy $RecoveryAction "portable"
      StrCpy $InstallAction "new"
    ${EndIf}
    ${If} $VerifyOperation != "revert"
      ; The runner supplies the absolute path as data, not a shell fragment.
      StrCpy $VerifyRejectCode "25" ; recovery path validation
      ReadEnvStr $RecoveryPath "MC_SETUP_VERIFY_BACKUP_PATH"
      StrCmp $RecoveryPath "" invalid_verify_operation
      StrCpy $2 0
      verify_path_loop:
        StrCpy $3 $RecoveryPath 1 $2
        StrCmp $3 "" verify_path_done
        StrCmp $3 '$\"' invalid_verify_operation
        StrCmp $3 "$\r" invalid_verify_operation
        StrCmp $3 "$\n" invalid_verify_operation
        IntOp $2 $2 + 1
        Goto verify_path_loop
      verify_path_done:
      ; NSIS GetFullPathName fails when the path's parent does not exist.
      ; Backup intentionally accepts a new nested destination. Use Win32
      ; lexical normalization instead; the production recovery authority
      ; still verifies ancestry, ownership and the destination before writes.
      ; Use a register, never interpolate the supplied path into call syntax.
      StrCpy $3 $RecoveryPath
      System::Call 'kernel32::GetFullPathNameW(w r3, i ${NSIS_MAX_STRLEN}, w .r1, p 0) i.r2'
      StrCmp $2 "0" invalid_verify_operation
      IntCmpU $2 ${NSIS_MAX_STRLEN} invalid_verify_operation +1 invalid_verify_operation
      StrCmp $1 $RecoveryPath 0 invalid_verify_operation
      ${If} $VerifyOperation == "restore"
        StrCpy $VerifyRejectCode "26" ; restore manifest
        IfFileExists "$RecoveryPath\manifest.json" 0 invalid_verify_operation
      ${EndIf}
    ${EndIf}
  ${EndIf}
  StrCpy $VerifyRejectCode "27" ; runtime selection
  ${If} $InstallAction != "maintenance"
    ClearErrors
    ${GetOptions} $0 "/VERIFYRUNTIME=" $ContainerRuntimeArg
    IfErrors invalid_verify_operation
    ${If} $ContainerRuntimeArg == "docker"
      StrCpy $ContainerRuntimeName "Docker Desktop"
    ${ElseIf} $ContainerRuntimeArg == "podman"
      StrCpy $ContainerRuntimeName "Podman"
    ${Else}
      Goto invalid_verify_operation
    ${EndIf}
  ${EndIf}
  StrCpy $VerifyRejectCode "28" ; staging creation
  ClearErrors
  CreateDirectory "$INSTDIR"
  IfErrors invalid_verify_operation
  ; Keep the details window visible; skip only selection pages. Explicit
  ; operation arguments supply the confirmation for the Debug test.
  SetAutoClose true
  Return
  invalid_verify_operation:
  SetErrorLevel $VerifyRejectCode
  Quit
FunctionEnd

Function .onInstSuccess
  ${If} $VerifyOperation != ""
    ClearErrors
    FileOpen $0 "$INSTDIR\setup-verification.txt" w
    IfErrors verify_receipt_failed
    FileWrite $0 "$VerifyRunId|debug|$VerifyOperation|$InstallAction|$RecoveryAction$\r$\n"
    FileClose $0
    IfErrors verify_receipt_failed
    SetErrorLevel 0
    Return
    verify_receipt_failed:
    SetErrorLevel 3
  ${EndIf}
FunctionEnd

Function .onInstFailed
  ${If} $VerifyOperation != ""
    SetErrorLevel 1
  ${EndIf}
FunctionEnd

Function ResolveSelectedInstallRoot
  StrCpy $ResolvedInstallRoot "$PROFILE\.main-computer-tools\installs\main_computer_test-test-$InstallModeKey"
FunctionEnd

Function ModePage
  ${If} $VerifyOperation != ""
    Abort
  ${EndIf}
  nsDialogs::Create 1018
  Pop $ModeDialog

  ${If} $ModeDialog == error
    Abort
  ${EndIf}

  ${NSD_CreateLabel} 0 0 100% 16u "Choose the Main Computer install mode."
  Pop $0

  ${NSD_CreateLabel} 0 20u 100% 10u "Install mode"
  Pop $0

  ${NSD_CreateRadioButton} 0 34u 100% 12u "Main Computer - Unleashed"
  Pop $ModeRadioUnleashed

  ${NSD_CreateRadioButton} 0 52u 100% 12u "Main Computer - Debug"
  Pop $ModeRadioDebug

  ${NSD_CreateRadioButton} 0 70u 100% 12u "Main Computer - Safe"
  Pop $ModeRadioSafe

  ${NSD_CreateCheckbox} 0 92u 100% 12u "Create a desktop shortcut that starts Main Computer and opens the browser"
  Pop $DesktopShortcutCheckbox

  ${If} $InstallModeKey == "debug"
    ${NSD_Check} $ModeRadioDebug
  ${ElseIf} $InstallModeKey == "safe"
    ${NSD_Check} $ModeRadioSafe
  ${Else}
    ${NSD_Check} $ModeRadioUnleashed
  ${EndIf}

  ${If} $VerifyDebugRun == "1"
    EnableWindow $ModeRadioUnleashed 0
    EnableWindow $ModeRadioSafe 0
  ${EndIf}

  ${If} $ShouldCreateDesktopShortcut == "1"
    ${NSD_Check} $DesktopShortcutCheckbox
  ${EndIf}

  nsDialogs::Show
FunctionEnd

Function ModePageLeave
  ${NSD_GetState} $ModeRadioDebug $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $InstallModeKey "debug"
    StrCpy $InstallModeArg "Debug"
    StrCpy $ShortcutModeName "Debug"
  ${Else}
    ${NSD_GetState} $ModeRadioSafe $0
    ${If} $0 == ${BST_CHECKED}
      StrCpy $InstallModeKey "safe"
      StrCpy $InstallModeArg "Safe"
      StrCpy $ShortcutModeName "Safe"
    ${Else}
      StrCpy $InstallModeKey "unleashed"
      StrCpy $InstallModeArg "Unleashed"
      StrCpy $ShortcutModeName "Unleashed"
    ${EndIf}
  ${EndIf}

  ${NSD_GetState} $DesktopShortcutCheckbox $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $ShouldCreateDesktopShortcut "1"
  ${Else}
    StrCpy $ShouldCreateDesktopShortcut "0"
  ${EndIf}

  ${If} $VerifyDebugRun == "1"
  ${AndIf} $InstallModeKey != "debug"
    MessageBox MB_ICONSTOP "Verification requires Debug mode."
    Abort
  ${EndIf}
  Call ResolveSelectedInstallRoot
FunctionEnd

Function ExistingInstallPage
  ${If} $VerifyOperation != ""
    Abort
  ${EndIf}
  StrCpy $InstallAction "new"
  StrCpy $RecoveryAction ""
  StrCpy $RecoveryPath ""
  StrCpy $ExistingSlotAtSelection "0"
  IfFileExists "$ResolvedInstallRoot\*.*" existing_install 0
  ${If} $VerifyDebugRun == "1"
    Abort
  ${EndIf}
  nsDialogs::Create 1018
  Pop $UpgradeDialog
  ${If} $UpgradeDialog == error
    SetErrorLevel 2
    Quit
  ${EndIf}
  ${NSD_CreateLabel} 0 0 100% 20u "Install Main Computer - $ShortcutModeName in an empty slot."
  Pop $0
  ${NSD_CreateRadioButton} 0 26u 100% 12u "Install"
  Pop $UpgradeRadio
  ${NSD_Check} $UpgradeRadio
  ${NSD_CreateRadioButton} 0 48u 100% 12u "Restore"
  Pop $RestoreRadio
  ${NSD_CreateLabel} 12u 64u 88% 36u "Restore installs Main Computer first, then recovers portable documents and workbooks. Accounts and transaction authorities are not transferred."
  Pop $0
  nsDialogs::Show
  Return
  existing_install:
  StrCpy $ExistingSlotAtSelection "1"
  nsDialogs::Create 1018
  Pop $UpgradeDialog
  ${If} $UpgradeDialog == error
    SetErrorLevel 2
    Quit
  ${EndIf}
  ${NSD_CreateLabel} 0 0 100% 20u "Choose an operation for the selected installation."
  Pop $0
  ${NSD_CreateRadioButton} 0 24u 100% 12u "Upgrade"
  Pop $UpgradeRadio
  ${NSD_Check} $UpgradeRadio
  ${NSD_CreateRadioButton} 0 40u 100% 12u "Revert"
  Pop $RevertRadio
  ${NSD_CreateRadioButton} 0 56u 100% 12u "Backup"
  Pop $BackupRadio
  ${NSD_CreateRadioButton} 0 72u 100% 12u "Restore"
  Pop $RestoreRadio
  ${NSD_CreateRadioButton} 0 88u 100% 12u "Install"
  Pop $FreshRadio
  ${NSD_CreateLabel} 12u 104u 88% 26u "Install creates a fresh installation and archives the current one. Backup and Restore do not replace software."
  Pop $0
  ${If} $VerifyDebugRun == "1"
    EnableWindow $RevertRadio 0
    EnableWindow $BackupRadio 0
    EnableWindow $RestoreRadio 0
  ${EndIf}
  nsDialogs::Show
FunctionEnd

Function ExistingInstallPageLeave
  StrCmp $ExistingSlotAtSelection "1" existing_selection
  ${NSD_GetState} $RestoreRadio $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $RecoveryAction "portable"
  ${EndIf}
  Return
  existing_selection:
  ${NSD_GetState} $FreshRadio $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $InstallAction "fresh"
    Return
  ${EndIf}
  StrCpy $InstallAction "upgrade"
  ${If} $VerifyDebugRun == "1"
    Return
  ${EndIf}
  ${NSD_GetState} $RevertRadio $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $RecoveryAction "revert"
  ${EndIf}
  ${NSD_GetState} $BackupRadio $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $RecoveryAction "backup"
  ${EndIf}
  ${NSD_GetState} $RestoreRadio $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $RecoveryAction "restore"
  ${EndIf}
  ${If} $RecoveryAction != ""
    StrCpy $InstallAction "maintenance"
  ${EndIf}
FunctionEnd

Function RecoveryPathPage
  ${If} $VerifyOperation != ""
    Abort
  ${EndIf}
  ${If} $RecoveryAction == ""
  ${OrIf} $RecoveryAction == "revert"
    Abort
  ${EndIf}
  nsDialogs::Create 1018
  Pop $RecoveryDialog
  ${If} $RecoveryDialog == error
    SetErrorLevel 2
    Quit
  ${EndIf}
  ${If} $RecoveryAction == "backup"
    ${NSD_CreateLabel} 0 0 100% 32u "Choose a backup destination outside Main Computer storage. Setup creates a verified backup directory. Use a separate disk for disk-failure recovery."
  ${Else}
    ${NSD_CreateLabel} 0 0 100% 32u "Choose the existing backup directory containing manifest.json. Setup will preview the selected data before asking permission to restore."
  ${EndIf}
  Pop $0
  ${NSD_CreateText} 0 40u 100% 14u "$RecoveryPath"
  Pop $RecoveryPathText
  SendMessage $RecoveryPathText 0x00CF 1 0
  ${NSD_CreateButton} 0 60u 50% 16u "Browse for folder..."
  Pop $RecoveryBrowse
  ${NSD_OnClick} $RecoveryBrowse BrowseRecoveryFolder
  ${NSD_CreateLabel} 0 84u 100% 36u "Backups contain registered documents, workbooks, local configuration and consistency records only. Software, identity, repository trees and external state are excluded. The selected installation may stop and restart."
  Pop $0
  nsDialogs::Show
FunctionEnd

Function BrowseRecoveryFolder
  Pop $0
  nsDialogs::SelectFolderDialog "Select backup folder" "$RecoveryPath"
  Pop $0
  ${If} $0 != "error"
    StrCpy $RecoveryPath $0
    ${NSD_SetText} $RecoveryPathText $RecoveryPath
  ${EndIf}
FunctionEnd

Function RecoveryPathPageLeave
  ${If} $RecoveryPath == ""
    MessageBox MB_ICONEXCLAMATION "Select a backup folder before continuing."
    Abort
  ${EndIf}
  ${If} $RecoveryAction != "backup"
    IfFileExists "$RecoveryPath\manifest.json" backup_found 0
    MessageBox MB_ICONEXCLAMATION "Select the backup directory containing manifest.json."
    Abort
    backup_found:
  ${EndIf}
FunctionEnd

Function ContainerRuntimePage
  ${If} $VerifyOperation != ""
    Abort
  ${EndIf}
  ${If} $InstallAction == "maintenance"
    Abort
  ${EndIf}
  nsDialogs::Create 1018
  Pop $ContainerRuntimeDialog

  ${If} $ContainerRuntimeDialog == error
    Abort
  ${EndIf}

  ${NSD_CreateLabel} 0 0 100% 16u "Choose the Docker-compatible container runtime Main Computer should use."
  Pop $0

  ${NSD_CreateLabel} 0 22u 100% 20u "This installer will not auto-detect here. Pick Docker Desktop or Podman before files are installed."
  Pop $0

  ${NSD_CreateRadioButton} 0 54u 100% 12u "Docker Desktop"
  Pop $ContainerRuntimeRadioDocker

  ${NSD_CreateRadioButton} 0 76u 100% 12u "Podman"
  Pop $ContainerRuntimeRadioPodman

  ${If} $ExistingSlotAtSelection == "1"
    ${If} $InstallAction == "upgrade"
    ${OrIf} $InstallAction == "fresh"
      ${NSD_CreateLabel} 0 100u 100% 24u "Setup will stop this installation after you confirm."
      Pop $0
    ${EndIf}
  ${EndIf}

  ${If} $ContainerRuntimeArg == "docker"
    ${NSD_Check} $ContainerRuntimeRadioDocker
  ${ElseIf} $ContainerRuntimeArg == "podman"
    ${NSD_Check} $ContainerRuntimeRadioPodman
  ${EndIf}

  nsDialogs::Show
FunctionEnd

Function ContainerRuntimePageLeave
  ${NSD_GetState} $ContainerRuntimeRadioDocker $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $ContainerRuntimeArg "docker"
    StrCpy $ContainerRuntimeName "Docker Desktop"
    Return
  ${EndIf}

  ${NSD_GetState} $ContainerRuntimeRadioPodman $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $ContainerRuntimeArg "podman"
    StrCpy $ContainerRuntimeName "Podman"
    Return
  ${EndIf}

  MessageBox MB_ICONEXCLAMATION "Choose Docker Desktop or Podman before continuing."
  Abort
FunctionEnd

Function CreateMainComputerModeShortcuts
  SetShellVarContext current

  CreateDirectory "$SMPROGRAMS\Main Computer"
  CreateShortCut "$SMPROGRAMS\Main Computer\Main Computer - $ShortcutModeName.lnk" "$ResolvedInstallRoot\start_v2.bat" "-OpenBrowser" "$ResolvedInstallRoot\start_v2.bat" 0

  ${If} $ShouldCreateDesktopShortcut == "1"
    CreateShortCut "$DESKTOP\Main Computer - $ShortcutModeName.lnk" "$ResolvedInstallRoot\start_v2.bat" "-OpenBrowser" "$ResolvedInstallRoot\start_v2.bat" 0
  ${EndIf}
FunctionEnd

Function un.RemoveMainComputerModeShortcuts
  SetShellVarContext current

  Delete "$SMPROGRAMS\Main Computer\Main Computer - Unleashed.lnk"
  Delete "$SMPROGRAMS\Main Computer\Main Computer - Debug.lnk"
  Delete "$SMPROGRAMS\Main Computer\Main Computer - Safe.lnk"

  Delete "$DESKTOP\Main Computer - Unleashed.lnk"
  Delete "$DESKTOP\Main Computer - Debug.lnk"
  Delete "$DESKTOP\Main Computer - Safe.lnk"
FunctionEnd

Section "Install Main Computer package files" SecInstall
  ${If} $VerifyDebugRun == "1"
  ${AndIf} $InstallModeKey != "debug"
    SetErrorLevel 2
    Abort "Verification requires Debug mode."
  ${EndIf}
  SetShellVarContext current
  InitPluginsDir
  StrCpy $PackageRoot "$INSTDIR"
  ${If} $InstallAction == "maintenance"
    StrCpy $PackageRoot "$PLUGINSDIR\recovery"
  ${EndIf}
  SetOutPath "$PackageRoot"

  DetailPrint "Preparing Main Computer package files at $PackageRoot"
  DetailPrint "Selected mode: $ShortcutModeName"
  DetailPrint "Container runtime selection: $ContainerRuntimeName"
  DetailPrint "Resolved install root: $ResolvedInstallRoot"

  ${If} $InstallAction != "maintenance"
    RMDir /r "$INSTDIR\payload\main_computer_test"
    Delete "$INSTDIR\Install-MainComputer-from-Package.nsis-experimental-v7.ps1"
    Delete "$INSTDIR\installer-package.json"
  ${EndIf}

  File "${StageRoot}\Install-MainComputer-from-Package.nsis-experimental-v7.ps1"
  File "${StageRoot}\installer-package.json"

  SetOutPath "$PackageRoot\payload"
  File /r "${StageRoot}\payload\main_computer_test"

  SetOutPath "$PackageRoot"
  ${If} $InstallAction != "maintenance"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
  ${EndIf}
SectionEnd

Section "Run Main Computer Python installer" SecBootstrap
  SetShellVarContext current
  SetOutPath "$PackageRoot"
  Call ResolveSelectedInstallRoot
  ${If} $InstallAction == "maintenance"
    Call RunSetupRecovery
    Goto bootstrap_done
  ${EndIf}

  DetailPrint "Checking host requirements and running the packaged Main Computer Python installer."
  DetailPrint "Mode: $ShortcutModeName"
  DetailPrint "Installation action: $InstallAction"
  DetailPrint "Container runtime selection: $ContainerRuntimeName"
  DetailPrint "Install root: $ResolvedInstallRoot"
  DetailPrint "Installer diagnostics will be written under: $INSTDIR\logs"
  DetailPrint "A Docker-compatible container runtime is required. Git, OpenSSH Client, and Ollama will be installed or repaired when missing."

  nsExec::ExecToLog 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\Install-MainComputer-from-Package.nsis-experimental-v7.ps1" -RuntimeProfile test -Mode "$InstallModeArg" -InstallAction "$InstallAction" -ContainerRuntime "$ContainerRuntimeArg" -InstallRoot "$ResolvedInstallRoot" -VerboseBootstrap'
  Pop $0

  StrCmp $0 "0" bootstrap_ok
  StrCmp $0 "43" bootstrap_runtime_failed
  StrCmp $0 "61" bootstrap_archive_failed
    ${If} $VerifyOperation != ""
      SetErrorLevel 1
      Quit
    ${EndIf}
    MessageBox MB_ICONSTOP "Main Computer installer failed with exit code $0.$\r$\n$\r$\nThis was not classified as a container runtime failure. See installer details and log files under:$\r$\n$INSTDIR\logs"
    Abort "Main Computer installer failed with exit code $0. See $INSTDIR\logs."

  bootstrap_runtime_failed:
    ${If} $VerifyOperation != ""
      SetErrorLevel 1
      Quit
    ${EndIf}
    MessageBox MB_ICONSTOP "Main Computer installer failed with exit code $0.$\r$\n$\r$\nContainer runtime selection: $ContainerRuntimeName.$\r$\nNo selected Docker-compatible container runtime is ready.$\r$\n$\r$\nDocker Desktop: install/start Docker Desktop for Windows.$\r$\nPodman: install/initialize Podman, then select Podman on the runtime page.$\r$\n$\r$\nSee installer details and log files under:$\r$\n$INSTDIR\logs"
    Abort "Main Computer installer failed with exit code $0. See $INSTDIR\logs."

  bootstrap_archive_failed:
    ${If} $VerifyOperation != ""
      SetErrorLevel 1
      Quit
    ${EndIf}
    MessageBox MB_ICONSTOP "Main Computer installer failed with exit code $0.$\r$\n$\r$\nThe existing install root could not be archived and verified before replacement, so it was left in place.$\r$\n$\r$\nThis is not a Docker/Podman runtime failure. Close running Main Computer windows and rerun the installer, or remove the managed install slot manually after backing up anything you need.$\r$\n$\r$\nSee installer details and log files under:$\r$\n$INSTDIR\logs"
    Abort "Main Computer installer failed with exit code $0. See $INSTDIR\logs."

  bootstrap_ok:

  DetailPrint "Creating shortcut: Main Computer - $ShortcutModeName"
  DetailPrint "Shortcut target: $ResolvedInstallRoot\start_v2.bat -OpenBrowser"
  Call CreateMainComputerModeShortcuts
  ${If} $RecoveryAction == "portable"
    Call RunSetupRecovery
  ${EndIf}
  bootstrap_done:
SectionEnd

Function RunSetupRecovery
  ; The backup directory comes only from the native folder picker. Append
  ; a dot component so a drive-root trailing slash cannot escape a quote.
  ${If} $RecoveryAction == "revert"
    StrCpy $RecoveryPath "$PLUGINSDIR"
  ${EndIf}
  Delete "$PLUGINSDIR\recovery-ticket.json"
  DetailPrint "Previewing $RecoveryAction for $ShortcutModeName"
  nsExec::ExecToLog 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$PackageRoot\payload\main_computer_test\scripts\windows\installer-recovery.ps1" -Mode "$InstallModeKey" -Action "$RecoveryAction" -Phase preview -RecoveryPath "$RecoveryPath\." -Ticket "$PLUGINSDIR\recovery-ticket.json"'
  Pop $0
  ${If} $0 != "0"
    SetErrorLevel 1
    ${If} $VerifyOperation != ""
      Quit
    ${EndIf}
    Abort "Recovery preview failed. See the installer details and retained diagnostics."
  ${EndIf}
  ${If} $VerifyOperation != ""
    Goto approved
  ${EndIf}
  ${If} $RecoveryAction == "backup"
    MessageBox MB_YESNO|MB_DEFBUTTON2|MB_ICONQUESTION "Create the verified backup at the selected destination? The selected installation may be stopped and restarted." IDYES approved
  ${ElseIf} $RecoveryAction == "revert"
    MessageBox MB_YESNO|MB_DEFBUTTON2|MB_ICONQUESTION "Revert $ShortcutModeName to the preceding verified software? Incompatible newer work is retained separately. Review the preview in Details before confirming." IDYES approved
  ${Else}
    MessageBox MB_YESNO|MB_DEFBUTTON2|MB_ICONQUESTION "Restore the selected user data into $ShortcutModeName? Current affected data will be retained separately. Review the preview in Details before confirming." IDYES approved
  ${EndIf}
  Delete "$PLUGINSDIR\recovery-ticket.json"
  SetErrorLevel 2
  Abort "Recovery cancelled before applying changes. Any completed fresh installation remains installed."
  approved:
  nsExec::ExecToLog 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$PackageRoot\payload\main_computer_test\scripts\windows\installer-recovery.ps1" -Mode "$InstallModeKey" -Action "$RecoveryAction" -Phase apply -RecoveryPath "$RecoveryPath\." -Ticket "$PLUGINSDIR\recovery-ticket.json"'
  Pop $0
  Delete "$PLUGINSDIR\recovery-ticket.json"
  ${If} $0 != "0"
    SetErrorLevel 1
    ${If} $VerifyOperation != ""
      Quit
    ${EndIf}
    Abort "Recovery failed. See installer details and retained diagnostics; do not remove recovery archives."
  ${EndIf}
  DetailPrint "Selected recovery operation completed successfully."
FunctionEnd

Section "Uninstall"
  SetShellVarContext current

  Call un.RemoveMainComputerModeShortcuts
  RMDir "$SMPROGRAMS\Main Computer"

  Delete "$INSTDIR\Install-MainComputer-from-Package.nsis-experimental-v7.ps1"
  Delete "$INSTDIR\installer-package.json"
  RMDir /r "$INSTDIR\payload"

  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd

'@

    $parent = Split-Path -Parent $NsiPath
    New-DirectoryLongPath -Path $parent
    $nsi | Set-Content -LiteralPath $NsiPath -Encoding ASCII
}

$repoRoot = Resolve-FullPath (Get-RepoRoot)
if ($VerifyDebugInstall) { Assert-DebugInstallTarget | Out-Null }
if ([string]::IsNullOrWhiteSpace($Version)) {
    $Version = Get-PyProjectVersion -RepoRoot $repoRoot
}
if ([string]::IsNullOrWhiteSpace($OutputRoot)) {
    $OutputRoot = Join-Path $repoRoot "release_reports\installer-nsis-experimental-v7"
}
if ([string]::IsNullOrWhiteSpace($StageRoot)) {
    # Keep the NSIS source tree short. NSIS opens each source file while
    # compiling, and long repository-relative history/report paths can still
    # fail even when PowerShell/.NET can stage them successfully.
    $shortStageBase = Join-Path ([System.IO.Path]::GetTempPath()) "mc-nsis-v7"
    $StageRoot = Join-Path $shortStageBase "stage"
}

$outputRootFull = Resolve-FullPath $OutputRoot
$stageRootFull = Resolve-FullPath $StageRoot
$payloadRoot = Join-Path $stageRootFull "payload\main_computer_test"
$nsiDefinition = Join-Path $stageRootFull "MainComputer.experimental-v7.generated.nsi"
$wrapperPath = Join-Path $stageRootFull "Install-MainComputer-from-Package.nsis-experimental-v7.ps1"

$compiler = Resolve-MakeNsisCompiler -RequestedCompiler $MakeNsisCompiler

Write-Section "Preparing experimental NSIS installer payload (v7)"
if (Test-Path -LiteralPath $stageRootFull) {
    Remove-DirectoryLongPath -Path $stageRootFull
}
New-DirectoryLongPath -Path $stageRootFull
New-DirectoryLongPath -Path $outputRootFull

# Opt-in certification build: ordinary development builds retain their existing behavior.
function Invoke-ReleaseBuildEvidence {
    param([string[]]$EvidenceArgs)
    Push-Location -LiteralPath $repoRoot
    try {
        & python -m tools.release_certification_checks @EvidenceArgs
        if ($LASTEXITCODE -ne 0) { Fail "Release build evidence rejected (exit $LASTEXITCODE)." }
    } finally { Pop-Location }
}
$releaseBaseline = Join-Path $stageRootFull 'release-source.json'
$releasePrepared = Join-Path $stageRootFull 'release-prepared.json'
if ($ReleaseCandidate) {
    $releaseExe = Join-Path $outputRootFull "MainComputer-$Version-Setup.exe"
    if ((Test-Path -LiteralPath $releaseExe) -or (Test-Path -LiteralPath "$releaseExe.release.json")) {
        Fail 'Release candidate output already exists. Use a new output directory.'
    }
    Invoke-ReleaseBuildEvidence -EvidenceArgs @('snapshot','--output',$releaseBaseline)
}

$splitCompositionRoot = Join-Path $stageRootFull "split-export-composition"
$splitComposition = Invoke-SplitExportComposition -RepoRoot $repoRoot -CompositionRoot $splitCompositionRoot

Copy-RepoPayload -RepoRoot $splitComposition.RepoRoot -PayloadRoot $payloadRoot
$payloadIntegrity = Assert-RepoPayloadStagingIntegrity -RepoRoot $splitComposition.RepoRoot -PayloadRoot $payloadRoot
$postInstallManifest = Write-PostInstallManifest -PayloadRoot $payloadRoot -Version $Version
if ($VerifyDebugInstall) {
    $verificationSetupRoot = Get-DebugSetupRoot -BuildId $postInstallManifest.BuildId
    Assert-DebugSetupPathBudget -PayloadRoot $payloadRoot -SetupRoot $verificationSetupRoot
}

# The composed repository has now been copied into the NSIS payload. Remove the
# temporary split-export workspace so only the installer payload is compiled.
Remove-DirectoryLongPath -Path $splitCompositionRoot

Write-PackageWrapper -WrapperPath $wrapperPath
Write-NsisDefinition -NsiPath $nsiDefinition

$packageJson = [ordered]@{
    name = "Main Computer"
    version = $Version
    generatedAtUtc = (Get-Date).ToUniversalTime().ToString("o")
    mode = "nsis-experimental-v7"
    builder = "scripts/windows/build-main-computer-nsis-installer.experimental-v7.ps1"
    nsisCompiler = $compiler.Path
    nsisVersion = $compiler.Version
    payloadRoot = "payload/main_computer_test"
    payloadSource = "fresh-split-export-composition"
    componentExports = [ordered]@{
        main = [ordered]@{
            fileName = [System.IO.Path]::GetFileName($splitComposition.MainArchive)
            sha256 = $splitComposition.MainArchiveSha256
        }
        game = [ordered]@{
            fileName = [System.IO.Path]::GetFileName($splitComposition.GameArchive)
            sha256 = $splitComposition.GameArchiveSha256
        }
        py2bend = [ordered]@{
            fileName = [System.IO.Path]::GetFileName($splitComposition.Py2BendArchive)
            sha256 = $splitComposition.Py2BendArchiveSha256
        }
        nanojev = [ordered]@{
            fileName = [System.IO.Path]::GetFileName($splitComposition.NanoJevArchive)
            sha256 = $splitComposition.NanoJevArchiveSha256
        }
    }
    payloadIntegrityVerified = $payloadIntegrity
    postInstallVerification = [ordered]@{ buildId = $postInstallManifest.BuildId; manifestSha256 = $postInstallManifest.Sha256; script = "scripts/windows/verify-main-computer-installation.ps1" }
    hostRequirementsPolicy = [ordered]@{
        containerRuntime = "required; installer shows a separate required Docker Desktop or Podman choice page; setup-maker environment variables are ignored; fail with runtime-specific install guidance when unusable"
        podmanCompose = "installed into the Main Computer Python venv from requirements.txt and pinned through PODMAN_COMPOSE_PROVIDER when Podman is selected so Podman does not delegate Compose to Docker Desktop"
        git = "install or repair with winget when missing"
        opensshClient = "install or repair Windows OpenSSH Client capability when ssh/scp/ssh-keygen are missing"
        ollama = "install or repair with winget when missing; warn if local API is not reachable after install"
        wsl = "check and log status; warn when missing"
        python = "bootstrap installs requirements.txt before editable project install and then runs pip check"
    }
    excludedGeneratedTrees = @(
        "revision_control",
        "tools/patching",
        "tools/patching/reports",
        "new_patch_runs",
        "diagnostics_output*",
        "ollama_prompt_space_*",
        "harness_output*",
        "release_reports",
        "runtime",
        "energy_credits"
    )
} | ConvertTo-Json -Depth 6
$packageJson | Set-Content -LiteralPath (Join-Path $stageRootFull "installer-package.json") -Encoding UTF8
if ($ReleaseCandidate) {
    Invoke-ReleaseBuildEvidence -EvidenceArgs @('prepare','--stage',$stageRootFull,'--record',$releaseBaseline,'--version',$Version,'--output',$releasePrepared)
}

Write-Section "Compiling experimental NSIS setup EXE (v7)"
Write-Host "NSIS compiler: $($compiler.Path)"
Write-Host "NSIS version:  $($compiler.Version)"
Write-Host "Definition:    $nsiDefinition"
Write-Host "Output root:   $outputRootFull"

$expectedExe = Join-Path $outputRootFull "MainComputer-$Version-Setup.exe"
if (Test-Path -LiteralPath $expectedExe -PathType Leaf) {
    Write-Host "Removing stale setup EXE before compile: $expectedExe"
    Remove-Item -LiteralPath $expectedExe -Force
}

$nsisArgs = @(
    "/V2",
    "/DMainComputerVersion=$Version",
    "/DStageRoot=$stageRootFull",
    "/DOutputRoot=$outputRootFull",
    $nsiDefinition
)

& $compiler.Path @nsisArgs
if ($LASTEXITCODE -ne 0) {
    Fail "makensis failed with exit code $LASTEXITCODE"
}

if (-not (Test-Path -LiteralPath $expectedExe -PathType Leaf)) {
    Fail "NSIS completed but the expected setup EXE was not found: $expectedExe"
}

if ($ReleaseCandidate) {
    Invoke-ReleaseBuildEvidence -EvidenceArgs @('seal','--stage',$stageRootFull,'--record',$releasePrepared,'--package',$expectedExe)
    Write-Host "Release candidate receipt: $expectedExe.release.json"
}

Write-Section "Experimental NSIS installer ready (v7)"
Write-Host $expectedExe

if ($VerifyDebugInstall) {
    Invoke-InstallerPostVerification -SetupExe $expectedExe -Manifest $postInstallManifest -OutputRoot (Join-Path $repoRoot "runtime/reports/post-install-build-verification")
}
