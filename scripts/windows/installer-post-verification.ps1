# Called by the build and Setup-path acceptance runners. Do not load retry
# policy from the selected (possibly older) installation.
$script:InstalledReadinessDriver = Join-Path $PSScriptRoot '../../main_computer/bootstrap/installed_verification.py'
function Invoke-InstalledReadiness {
    param([string]$Root, [string]$Mode, [string]$ManifestSha256, [string]$ReportPath)
    $launcherPath = Join-Path $Root 'runtime/start_stop/main-computer-launcher.json'
    $recordPath = Join-Path $Root 'runtime/main-computer-install.json'
    $launch = Get-Content -LiteralPath $launcherPath -Raw | ConvertFrom-Json
    $record = Get-Content -LiteralPath $recordPath -Raw | ConvertFrom-Json
    $python = [string]$launch.venv_python
    if ($launch.schema_version -ne 1 -or $launch.tree_kind -ne 'installed' -or $launch.mode -ne $Mode -or
        $record.mode -ne $Mode -or [IO.Path]::GetFullPath([string]$launch.install_root) -ine [IO.Path]::GetFullPath($Root) -or
        [IO.Path]::GetFullPath([string]$record.install_root) -ine [IO.Path]::GetFullPath($Root) -or
        -not [IO.Path]::IsPathRooted($python) -or $python -ine $record.venv_python -or
        -not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'VERIFY_READINESS_LAUNCHER_MISMATCH' }
    foreach ($path in @($Root, $launcherPath, $recordPath, $python, $script:InstalledReadinessDriver)) {
        $item = Get-Item -LiteralPath $path -Force
        while ($null -ne $item) {
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'VERIFY_READINESS_REDIRECTED_PATH' }
            if ($item -is [IO.FileInfo]) { $item = $item.Directory } else { $item = $item.Parent }
        }
    }
    & $python -I -B -u $script:InstalledReadinessDriver --root $Root --mode $Mode --expected-manifest-sha256 $ManifestSha256 --report-path $ReportPath
}

# Dot-sourced by the existing NSIS builder. No installer or resident services
# are started unless the maintainer explicitly requests the Debug lane.
function Write-PostInstallManifest {
    param([string]$PayloadRoot, [string]$Version)
    $paths = @(
        'pyproject.toml', 'requirements.txt', 'start_v2.bat', 'stop_v2.bat',
        'main_computer/bootstrap/cli.py', 'main_computer/bootstrap/install_root.py', 'main_computer/bootstrap/upgrade.py', 'tools/install_upgrade_recovery.py', 'main_computer/auth_bootstrap.py',
    'main_computer/bootstrap/install_data_contract.py', 'main_computer/install_data_contract.json',
    'main_computer/bootstrap/user_file_lifecycle.py', 'main_computer/install_user_file_contract.json',
    'main_computer/bootstrap/install_migrations.py', 'main_computer/bootstrap/install_state_migrations.py', 'main_computer/navigation_receipt_migrations.py', 'main_computer/mcel_navigation_receipts.py',
        'main_computer/auth_windows_acl.py', 'main_computer/hardened_ingress.py',
        'main_computer/onlyoffice_deployment.py', 'main_computer/mcel_applications_shell_host.py',
        'main_computer/auth_hostnames.py', 'main_computer/slh/storage.py',
        'tools/mcel_functional_auth.py', 'scripts/main-computer-start-stop.ps1',
        'scripts/windows/post-install-verify.py', 'scripts/windows/verify-main-computer-installation.ps1',
        'main_computer/bootstrap/installed_verification.py', 'main_computer/bootstrap/data_recovery.py',
        'main_computer/gateway_domains.py',
        'main_computer/auth_bootstrap_service.py',
        'main_computer/auth_bootstrap_service_deployment.py',
        'main_computer/onlyoffice_secure_runtime.py',
        'main_computer/viewport_routes_onlyoffice.py',
        'main_computer/viewport_server.py',
        'main_computer/heartbeat.py',
        'main_computer/service_supervisor.py',
        'main_computer/app_control.py',
        'main_computer/web/applications/scripts/mcel-onlyoffice-port.js',
        'tools/mcel_gateway_domains.py',
        'tools/mcel_onlyoffice_deployment.py',
        'docker-compose.onlyoffice.yml',
        'scripts/open-main-computer-browser.ps1',
        'deploy/onlyoffice-hardened-nginx.conf',
        'deploy/onlyoffice-editor-host.html',
        'deploy/onlyoffice-editor-host.js',
        'deploy/onlyoffice-workbook-capabilities.js',
        'deploy/onlyoffice-workbook-plugin/config.json',
        'deploy/onlyoffice-workbook-plugin/index.html',
        'deploy/onlyoffice-workbook-plugin/probe.js',
        'docker-compose.onlyoffice.hardened.yml'
    )
    $files = [ordered]@{}
    foreach ($rel in $paths) {
        $file = Join-Path $PayloadRoot $rel
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "POST_INSTALL_MANIFEST_MISSING_FILE: $rel" }
        $files[$rel] = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
    }
    $manifest = [ordered]@{schema='mc.post-install-manifest.v1'; version=$Version; build_id=[guid]::NewGuid().ToString('N'); files=$files}
    $path = Join-Path $PayloadRoot 'scripts/windows/post-install-manifest.json'
    $manifest | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $path -Encoding UTF8
    Write-Host "MC POST INSTALL manifest=$path files=$($files.Count) build=$($manifest.build_id)"
    return [pscustomobject]@{ Path=$path; Sha256=(Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant(); BuildId=$manifest.build_id }
}

function Get-DebugInstallRoot {
    Join-Path $env:USERPROFILE '.main-computer-tools\installs\main_computer_test-test-debug'
}

function Get-DebugArchiveEntries {
    $debugRoot = Get-DebugInstallRoot
    $archiveRoot = Join-Path (Join-Path (Split-Path -Parent $debugRoot) '.main-computer-install-archives') (Split-Path -Leaf $debugRoot)
    if (Test-Path -LiteralPath $archiveRoot -PathType Container) {
        Get-ChildItem -LiteralPath $archiveRoot -Force | ForEach-Object { $_.Name }
    }
}

function Assert-DebugInstallTarget {
    $debugRoot = Get-DebugInstallRoot
    # Never follow a junction or symlink into another installation.
    $cursor = $debugRoot
    while ($cursor -and $cursor -ine $env:USERPROFILE) {
        if (Test-Path -LiteralPath $cursor) {
            $item = Get-Item -LiteralPath $cursor -Force
            if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw "VERIFY_INSTALL_UNSAFE_DEBUG_PATH: $cursor" }
        }
        $cursor = Split-Path -Parent $cursor
    }
    # A running Debug instance is permitted here: Setup stops the selected
    # installation only after the user confirms Upgrade or Fresh.
    $existing = Test-Path -LiteralPath $debugRoot -PathType Container
    $launcherHash = $null
    if ($existing) {
        $launcher = Join-Path $debugRoot 'runtime/start_stop/main-computer-launcher.json'
        if (-not (Test-Path -LiteralPath $launcher -PathType Leaf)) { throw 'VERIFY_INSTALL_EXISTING_DEBUG_LAUNCHER_MISSING' }
        $context = Get-Content -LiteralPath $launcher -Raw | ConvertFrom-Json
        if ($context.mode -ne 'debug' -or $context.tree_kind -ne 'installed' -or [IO.Path]::GetFullPath([string]$context.install_root) -ine [IO.Path]::GetFullPath($debugRoot)) { throw 'VERIFY_INSTALL_EXISTING_DEBUG_IDENTITY_MISMATCH' }
        $launcherHash = (Get-FileHash -LiteralPath $launcher -Algorithm SHA256).Hash.ToLowerInvariant()
        Write-Host "MC BUILD VERIFY existing managed Debug slot will be refreshed by the normal archive-and-move installer: $debugRoot"
    }
    # Other lanes and shared authentication authority are expected to coexist.
    return [pscustomobject]@{ Root=$debugRoot; Existing=$existing; LauncherHash=$launcherHash; ArchiveEntries=@(Get-DebugArchiveEntries) }
}

function Confirm-DebugPreservation {
    param([object]$Before)
    if (-not $Before.Existing) { return $null }
    $archiveRoot = Join-Path (Join-Path (Split-Path -Parent $Before.Root) '.main-computer-install-archives') (Split-Path -Leaf $Before.Root)
    $newMoves = @(Get-ChildItem -LiteralPath $archiveRoot -Directory -Filter '*.moved' | Where-Object { $Before.ArchiveEntries -notcontains $_.Name })
    if ($newMoves.Count -ne 1) { throw 'VERIFY_INSTALL_DEBUG_PRESERVATION_MOVE_REQUIRED' }
    $move = $newMoves[0]
    $zipName = [IO.Path]::GetFileNameWithoutExtension($move.Name) + '.zip'
    $zip = Join-Path $archiveRoot $zipName
    if ($Before.ArchiveEntries -contains $zipName -or -not (Test-Path -LiteralPath $zip -PathType Leaf) -or (Get-Item -LiteralPath $zip).Length -le 0) { throw 'VERIFY_INSTALL_DEBUG_PRESERVATION_ARCHIVE_REQUIRED' }
    $oldLauncher = Join-Path $move.FullName 'runtime/start_stop/main-computer-launcher.json'
    if ((Get-FileHash -LiteralPath $oldLauncher -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Before.LauncherHash) { throw 'VERIFY_INSTALL_DEBUG_PRESERVATION_IDENTITY_MISMATCH' }
    return [pscustomobject]@{ moved=$move.FullName; archive=$zip; prior_launcher_sha256=$Before.LauncherHash }
}

function Get-DebugSetupRoot {
    param([string]$BuildId)
    if ($BuildId -cnotmatch '^[a-f0-9]{32}$') { throw 'VERIFY_INSTALL_INVALID_BUILD_ID' }
    # Short, private per-build stage. The installed Debug root is unchanged.
    $base = Join-Path $env:USERPROFILE '.mcv'
    if (Test-Path -LiteralPath $base) {
        $item = Get-Item -LiteralPath $base -Force
        if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw "VERIFY_INSTALL_UNSAFE_SETUP_STAGE: $base" }
    }
    $root = Join-Path $base ($BuildId.Substring(0,12))
    if (Test-Path -LiteralPath $root) { throw "VERIFY_INSTALL_SETUP_STAGE_EXISTS: $root" }
    return $root
}

function Assert-DebugSetupPathBudget {
    param([string]$PayloadRoot, [string]$SetupRoot)
    # NSIS extraction may use legacy Win32 path APIs. Check the real composed
    # payload, including game and compiler content, not the main export alone.
    $source = [IO.Path]::GetFullPath($PayloadRoot).TrimEnd([char[]]@('\','/'))
    $destination = Join-Path $SetupRoot 'payload\main_computer_test'
    $longest = 0
    $count = 0
    foreach ($item in @(Get-ChildItem -LiteralPath $source -Recurse -Force -ErrorAction Stop)) {
        $relative = $item.FullName.Substring($source.Length + 1)
        $target = $destination + '\' + $relative
        $limit = if ($item.PSIsContainer) { 247 } else { 259 }
        if ($target.Length -gt $limit) { throw "VERIFY_INSTALL_NSIS_PATH_LIMIT: length=$($target.Length) limit=$limit path=$target" }
        $longest = [Math]::Max($longest, $target.Length)
        $count++
    }
    if ($count -eq 0) { throw 'VERIFY_INSTALL_EMPTY_SETUP_PAYLOAD' }
    Write-Host "MC BUILD VERIFY extraction path budget PASS entries=$count longest=$longest stage=$SetupRoot"
}

# Interactive setup and the normal launcher have no overall elapsed-time limit.
# Poll only to keep the maintainer informed and allow console interruption.
function Wait-VerificationProcess {
    param([System.Diagnostics.Process]$Process, [string]$Stage)
    $clock = [System.Diagnostics.Stopwatch]::StartNew()
    Write-Host "MC BUILD VERIFY $Stage WAITING pid=$($Process.Id) (no deadline; Ctrl+C to stop waiting)"
    while (-not $Process.WaitForExit(10000)) {
        Write-Host "MC BUILD VERIFY $Stage WAITING pid=$($Process.Id) elapsed=$([Math]::Floor($clock.Elapsed.TotalSeconds))s"
    }
    Write-Host "MC BUILD VERIFY $Stage EXIT pid=$($Process.Id) code=$($Process.ExitCode) elapsed=$([Math]::Floor($clock.Elapsed.TotalSeconds))s"
}

function Invoke-InstallerPostVerification {
    param([string]$SetupExe, [object]$Manifest, [string]$OutputRoot)
    New-Item -ItemType Directory -Force -Path $OutputRoot | Out-Null
    $reportPath = Join-Path $OutputRoot ("post-install-build-verification-" + $Manifest.BuildId + '.json')
    $record = [ordered]@{schema='mc.post-install-build-verification.v1'; status='FAIL'; scope='interactive-managed-windows-debug'; mode='debug';
        build_id=$Manifest.BuildId; manifest_sha256=$Manifest.Sha256; setup_sha256=$null;
        installer_exit_code=$null; startup_exit_code=$null; verifier_exit_code=$null; installed_report=$null; release_approval=$false; financial_replay=$false}
    try {
        $before = Assert-DebugInstallTarget
        $record['existing_debug'] = $before.Existing
        $record.setup_sha256 = (Get-FileHash -LiteralPath $SetupExe -Algorithm SHA256).Hash.ToLowerInvariant()
        Write-Host "MC BUILD VERIFY setup SHA256=$($record.setup_sha256)"
        Write-Host 'MC BUILD VERIFY Running ordinary Setup.exe in Debug verification mode. Select the container runtime in the setup UI.'
        # NSIS /D must be last and unquoted. Isolate its unpacked payload and
        # uninstaller from the shared setup directory; the Debug slot is unchanged.
        $setupRoot = Get-DebugSetupRoot -BuildId $Manifest.BuildId
        Assert-DebugSetupPathBudget -PayloadRoot (Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $Manifest.Path))) -SetupRoot $setupRoot
        $record['setup_stage'] = $setupRoot
        $process = Start-Process -FilePath $SetupExe -ArgumentList "/VERIFYDEBUG /D=$setupRoot" -PassThru
        Wait-VerificationProcess -Process $process -Stage 'setup (click Close when complete)'
        $record.installer_exit_code = $process.ExitCode
        if ($process.ExitCode -ne 0) {
            $logs = Join-Path $setupRoot 'logs'
            $record['installer_logs'] = $logs
            $resultPath = Join-Path $logs 'bootstrap-result.json'
            if (Test-Path -LiteralPath $resultPath -PathType Leaf) {
                try {
                    $result = Get-Content -LiteralPath $resultPath -Raw | ConvertFrom-Json
                    if ($result.schema -eq 'mc.installer-bootstrap-result.v1') {
                        $record['bootstrap_result'] = $result
                        Write-Host "MC BUILD VERIFY BOOTSTRAP child_exit=$($result.child_exit_code) wrapper_exit=$($result.wrapper_exit_code) reason=$($result.failure_code) log=$($result.log) stderr=$($result.stderr)"
                    }
                } catch { Write-Warning "Could not read bootstrap result: $resultPath" }
            }
            Write-Host "MC BUILD VERIFY installer logs=$logs"
            throw "VERIFY_INSTALL_SETUP_EXIT_$($process.ExitCode)"
        }
        if ((Get-FileHash -LiteralPath $SetupExe -Algorithm SHA256).Hash.ToLowerInvariant() -ne $record.setup_sha256) { throw 'VERIFY_INSTALL_SETUP_CHANGED' }
        $debugRoot = $before.Root
        $installed = $debugRoot
        if (-not (Test-Path -LiteralPath $installed -PathType Container)) { throw 'VERIFY_INSTALL_DEBUG_ROOT_REQUIRED' }
        $record['prior_debug_preservation'] = Confirm-DebugPreservation -Before $before
        $launch = Get-Content -LiteralPath (Join-Path $installed 'runtime/start_stop/main-computer-launcher.json') -Raw | ConvertFrom-Json
        if ($launch.mode -ne 'debug' -or $launch.tree_kind -ne 'installed' -or [IO.Path]::GetFullPath([string]$launch.install_root) -ine [IO.Path]::GetFullPath($debugRoot)) { throw 'VERIFY_INSTALL_DEBUG_LAUNCHER_REQUIRED' }
        $installedManifest = Join-Path $installed 'scripts/windows/post-install-manifest.json'
        if ((Get-FileHash -LiteralPath $installedManifest -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Manifest.Sha256) { throw 'VERIFY_INSTALL_WRONG_MANIFEST' }
        # Do not execute a verifier from a different or stale package.
        $expected = Get-Content -LiteralPath $Manifest.Path -Raw | ConvertFrom-Json
        foreach ($relative in @('scripts/windows/verify-main-computer-installation.ps1','scripts/windows/post-install-verify.py','main_computer/bootstrap/upgrade.py','tools/install_upgrade_recovery.py','main_computer/bootstrap/install_migrations.py','main_computer/bootstrap/install_state_migrations.py','main_computer/navigation_receipt_migrations.py','main_computer/mcel_navigation_receipts.py')) {
            $digest = (Get-FileHash -LiteralPath (Join-Path $installed $relative) -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($digest -ne $expected.files.PSObject.Properties[$relative].Value) { throw "VERIFY_INSTALL_VERIFIER_CHANGED: $relative" }
        }
        $installedRecord = Get-Content -LiteralPath (Join-Path $installed 'runtime/main-computer-install.json') -Raw | ConvertFrom-Json
        $record['install_action'] = $installedRecord.install_action
        if ($installedRecord.install_action -eq 'upgrade') {
            if (-not $before.Existing -or -not $installedRecord.upgrade_journal) { throw 'VERIFY_INSTALL_UPGRADE_JOURNAL_REQUIRED' }
            $record['upgrade_journal'] = $installedRecord.upgrade_journal
            # Check carried state before the real startup can write to it.
            Push-Location $installed
            try {
                & ([string]$launch.venv_python) -m tools.install_upgrade_recovery verify --root $installed --journal $installedRecord.upgrade_journal
                if ($LASTEXITCODE -ne 0) { throw 'VERIFY_INSTALL_UPGRADE_STATE_FAILED' }
            } finally { Pop-Location }
            $record['upgrade_state_verified'] = $true
        } elseif (($before.Existing -and $installedRecord.install_action -ne 'fresh') -or (-not $before.Existing -and $installedRecord.install_action -ne 'new')) {
            throw 'VERIFY_INSTALL_UNEXPECTED_INSTALL_ACTION'
        }
        Push-Location $installed
        try {
            & ([string]$launch.venv_python) -m main_computer.bootstrap.install_state_migrations --root $installed --prestart
            if ($LASTEXITCODE -ne 0) { throw 'VERIFY_INSTALL_MIGRATION_FAILED' }
        } finally { Pop-Location }
        $record['migration_verified'] = $true
        $record['migration_receipt'] = Join-Path $installed 'runtime/install-lifecycle/migration-receipt.json'
        # The existing setup deliberately leaves startup to the user. Exercise
        # the same batch launcher as the installed shortcut, not a test backend.
        $startDigest = (Get-FileHash -LiteralPath (Join-Path $installed 'start_v2.bat') -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($startDigest -ne $expected.files.PSObject.Properties['start_v2.bat'].Value) { throw 'VERIFY_INSTALL_START_SCRIPT_CHANGED' }
        Write-Host 'MC BUILD VERIFY starting installed Main Computer via normal user launcher'
        $startup = Start-Process -FilePath $env:ComSpec -ArgumentList '/d /c start_v2.bat -OpenBrowser' -WorkingDirectory $installed -PassThru
        Wait-VerificationProcess -Process $startup -Stage 'normal launcher'
        $record.startup_exit_code = $startup.ExitCode
        $receipt = Join-Path $installed ("runtime/reports/post-install-verification/" + $Manifest.BuildId + '.json')
        $record.installed_report = $receipt
        Invoke-InstalledReadiness -Root $installed -Mode debug -ManifestSha256 $Manifest.Sha256 -ReportPath $receipt
        $record.verifier_exit_code = $LASTEXITCODE
        if ($LASTEXITCODE -ne 0) { throw 'VERIFY_INSTALL_POST_INSTALL_CHECK_FAILED' }
        $observed = Get-Content -LiteralPath $receipt -Raw | ConvertFrom-Json
        if ($observed.schema -ne 'mc.post-install-verification.v1' -or $observed.status -ne 'PASS' -or $observed.mode -ne 'debug' -or $observed.build_id -ne $Manifest.BuildId -or $observed.manifest_sha256 -ne $Manifest.Sha256) { throw 'VERIFY_INSTALL_INVALID_RECEIPT' }
        $record['installed_report_sha256'] = (Get-FileHash -LiteralPath $receipt -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($record.startup_exit_code -ne 0) { throw 'VERIFY_INSTALL_NORMAL_STARTUP_FAILED' }
        $record.status = 'PASS'
    }
    catch {
        $record['reason'] = $_.Exception.Message
        if ($record.Contains('upgrade_journal')) {
            Write-Warning "Upgrade recovery point retained: $($record['upgrade_journal']). Do not restore old live data without checking compatibility."
        }
        throw
    }
    finally {
        $record | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $reportPath -Encoding UTF8
        Write-Host "MC BUILD VERIFY $($record.status) report=$reportPath"
    }
}
