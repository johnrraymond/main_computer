# Exercise the exact built Setup.exe, not a separately invoked recovery command.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$SetupExe,
    [Parameter(Mandatory=$true)][ValidateSet('Install','Upgrade','Revert','Backup','Restore')][string]$Operation,
    [ValidateSet('docker','podman')][string]$ContainerRuntime = 'docker',
    [string]$BackupPath = '',
    [switch]$Apply,
    [switch]$AllowFreshInstall,
    [switch]$ReleaseCandidate
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'installer-post-verification.ps1')
if (-not $Apply) { throw 'This exercises a real Debug installation. Specify -Apply to authorize the selected operation.' }
$exe = (Resolve-Path -LiteralPath $SetupExe).Path
if (-not (Test-Path -LiteralPath $exe -PathType Leaf) -or [IO.Path]::GetExtension($exe) -ine '.exe') { throw 'SetupExe must be an existing executable.' }
$operationKey = $Operation.ToLowerInvariant()
$before = Assert-DebugInstallTarget
$root = $before.Root
if ($operationKey -in @('upgrade','revert','backup') -and -not $before.Existing) { throw 'This operation requires an existing Debug installation.' }
if ($operationKey -eq 'install' -and $before.Existing -and -not $AllowFreshInstall) { throw 'Debug is occupied. Install is a fresh replacement; use -AllowFreshInstall only if you explicitly want to archive and replace it.' }
if ($AllowFreshInstall -and $operationKey -ne 'install') { throw '-AllowFreshInstall is only valid for Install.' }
$run = [guid]::NewGuid().ToString('N')
$short = $run.Substring(0,12)
$stage = Get-DebugSetupRoot -BuildId $run
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$reports = Join-Path $repo 'runtime\reports\setup-path-verification'
New-Item -ItemType Directory -Path $reports -Force | Out-Null
$reportPath = Join-Path $reports ($run + '.json')
$detailRoot = Join-Path $reports $run
if ($ReleaseCandidate) {
    if ($operationKey -notin @('install','upgrade','revert') -or $AllowFreshInstall) {
        throw 'Release lifecycle requires empty-slot Install, Upgrade, or Revert; fresh replacement is not clean installation.'
    }
    # Verify candidate provenance before launching the real Debug installer.
    Push-Location -LiteralPath $repo
    try {
        $buildOutput = & python -m tools.release_certification_checks check-build --package $exe
        if ($LASTEXITCODE -ne 0) { throw 'SETUP_RELEASE_BUILD_UNVERIFIED' }
        $releaseBuild = ($buildOutput | Out-String | ConvertFrom-Json)
    } finally { Pop-Location }
    if ($operationKey -eq 'upgrade' -and (Get-Content -LiteralPath (Join-Path $root 'scripts/windows/post-install-manifest.json') -Raw | ConvertFrom-Json).build_id -eq $releaseBuild.build_id) {
        throw 'SETUP_RELEASE_DISTINCT_PREDECESSOR_REQUIRED'
    }
    if ($operationKey -eq 'revert' -and (Get-Content -LiteralPath (Join-Path $root 'scripts/windows/post-install-manifest.json') -Raw | ConvertFrom-Json).build_id -ne $releaseBuild.build_id) {
        throw 'SETUP_RELEASE_ROLLBACK_CANDIDATE_REQUIRED'
    }
    # Recovery journals contain local authority metadata and file inventories.
    # Retain them only inside an existing-policy private evidence directory.
    Push-Location -LiteralPath $repo
    try {
        & python -c "from pathlib import Path; import sys; from main_computer.bootstrap.data_recovery import private_dir; private_dir(Path(sys.argv[1]))" $detailRoot
        if ($LASTEXITCODE -ne 0) { throw 'SETUP_RELEASE_PRIVATE_EVIDENCE_REQUIRED' }
    } finally { Pop-Location }
}
$recoveryLogs = Join-Path $env:USERPROFILE '.main-computer-tools\setup-recovery'
function Get-RecoveryReportPaths {
    if (Test-Path -LiteralPath $recoveryLogs -PathType Container) {
        foreach ($folder in @(Get-ChildItem -LiteralPath $recoveryLogs -Directory)) {
            $dir = Join-Path $folder.FullName 'runtime\reports\install-recovery'
            if (Test-Path -LiteralPath $dir -PathType Container) {
                Get-ChildItem -LiteralPath $dir -File -Filter '*.json' | ForEach-Object { $_.FullName }
            }
        }
    }
}
function Read-JsonFile([string]$Path) { Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json }
function Get-Sha([string]$Path) { (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant() }
function Save-ReleaseDetail([string]$Name, [string]$Path) {
    if (-not $ReleaseCandidate) { return }
    $destination = Join-Path $detailRoot $Name
    if (Test-Path -LiteralPath $destination) { throw 'SETUP_RELEASE_DETAIL_ALREADY_EXISTS' }
    Copy-Item -LiteralPath $Path -Destination $destination -ErrorAction Stop
    $record.release_details[$Name] = Get-Sha $destination
    if ((Get-Sha $Path) -ne $record.release_details[$Name]) { throw 'SETUP_RELEASE_DETAIL_CHANGED' }
}
function Get-BuildId {
    (Read-JsonFile (Join-Path $root 'scripts\windows\post-install-manifest.json')).build_id
}
# Fresh evidence is mandatory; never reuse a report from a previous invocation.
$oldReports = @(Get-RecoveryReportPaths)
function Get-NativeReportPaths {
    $dir = Join-Path $root 'runtime\reports\post-install-verification'
    if (Test-Path -LiteralPath $dir -PathType Container) {
        Get-ChildItem -LiteralPath $dir -File -Filter '*.json' | ForEach-Object { $_.FullName }
    }
}
$oldNativeReports = @(Get-NativeReportPaths)
$record = [ordered]@{schema='mc.setup-path-verification.v1'; status='FAIL'; mode='debug'; operation=$operationKey;
    run_id=$run; setup=$exe; setup_sha256=(Get-Sha $exe); setup_stage=$stage;
    started_at=(Get-Date).ToUniversalTime().ToString('o'); release_approval=$false; financial_replay=$false}
$oldBuild = if ($before.Existing) { Get-BuildId } else { $null }
$record['before_build'] = $oldBuild
if ($ReleaseCandidate) {
    $record['release_candidate'] = $true
    $record['platform'] = 'win32'
    $record['install_root'] = $root
    $record['build_receipt_sha256'] = $releaseBuild.build_receipt.sha256
    $record['release_details'] = [ordered]@{}
    $record['before_manifest_sha256'] = if ($before.Existing) { Get-Sha (Join-Path $root 'scripts/windows/post-install-manifest.json') } else { $null }
    if ($operationKey -eq 'revert' -and $record.before_manifest_sha256 -ne $releaseBuild.manifest_sha256) {
        throw 'SETUP_RELEASE_ROLLBACK_MANIFEST_MISMATCH'
    }
}
$oldPath = [Environment]::GetEnvironmentVariable('MC_SETUP_VERIFY_BACKUP_PATH','Process')
try {
    if ($operationKey -in @('backup','restore')) {
        if (-not $BackupPath) {
            if ($operationKey -eq 'restore') { throw 'Restore requires -BackupPath pointing to a verified backup directory.' }
            $BackupPath = Join-Path $env:USERPROFILE "MCBackups\verify-$short"
        }
        $BackupPath = [IO.Path]::GetFullPath($BackupPath).TrimEnd('\')
        if ($BackupPath -match '["\r\n]' -or -not [IO.Path]::IsPathRooted($BackupPath)) { throw 'Invalid backup path.' }
        if ($operationKey -eq 'backup' -and (Test-Path -LiteralPath $BackupPath)) { throw 'Use a new backup destination for unambiguous acceptance evidence.' }
        if ($operationKey -eq 'restore' -and -not (Test-Path -LiteralPath (Join-Path $BackupPath 'manifest.json') -PathType Leaf)) { throw 'Backup manifest not found.' }
        $record['backup_path'] = $BackupPath
        [Environment]::SetEnvironmentVariable('MC_SETUP_VERIFY_BACKUP_PATH',$BackupPath,'Process')
    } elseif ($BackupPath) { throw '-BackupPath is only valid for Backup or Restore.' }
    $argsLine = "/VERIFYDEBUG /VERIFYOP=$operationKey /VERIFYRUN=$short /VERIFYRUNTIME=$ContainerRuntime"
    if ($AllowFreshInstall) { $argsLine += ' /VERIFYFRESH' }
    $record['setup_arguments'] = $argsLine
    if ($operationKey -in @('backup','restore')) {
        $record['backup_parent_exists_at_launch'] = (Test-Path -LiteralPath (Split-Path -Parent $BackupPath) -PathType Container)
    }
    Write-Host "MC SETUP VERIFY operation=$operationKey mode=debug setup=$exe"
    Write-Host "MC SETUP VERIFY report=$reportPath stage=$stage"
    $process = Start-Process -FilePath $exe -ArgumentList $argsLine -PassThru
    Wait-VerificationProcess -Process $process -Stage "setup $operationKey"
    $record['setup_exit_code'] = $process.ExitCode
    if ($process.ExitCode -ne 0) {
        $admission = switch ($process.ExitCode) {
            20 {'DEBUG_REQUIRED'}
            21 {'INVALID_OPERATION'}
            22 {'INVALID_RUN_TOKEN'}
            23 {'UNSAFE_OR_OCCUPIED_STAGE'}
            24 {'INSTALLATION_SLOT_POLICY'}
            25 {'INVALID_RECOVERY_PATH'}
            26 {'RESTORE_MANIFEST_MISSING'}
            27 {'INVALID_CONTAINER_RUNTIME'}
            28 {'STAGE_CREATION_FAILED'}
            2  {'LEGACY_OR_OTHER_SETUP_REFUSAL'}
            default {''}
        }
        $record['setup_stage_exists'] = (Test-Path -LiteralPath $stage -PathType Container)
        $failedReports = @(Get-RecoveryReportPaths | Where-Object { $oldReports -notcontains $_ })
        $record['recovery_reports'] = $failedReports
        $record['recovery_failures'] = @()
        foreach ($path in $failedReports) {
            try {
                $failure = Read-JsonFile $path
                if ($failure.status -eq 'FAIL') {
                    $entry = [ordered]@{report=$path; action=$failure.action; error=$failure.error}
                    if ($failure.PSObject.Properties['data_committed']) { $entry['data_committed'] = $failure.data_committed }
                    if ($failure.PSObject.Properties['startup_verified']) { $entry['startup_verified'] = $failure.startup_verified }
                    if ($failure.PSObject.Properties['result'] -and $failure.result.PSObject.Properties['journal']) { $entry['journal'] = $failure.result.journal }
                    $record['recovery_failures'] += $entry
                    Write-Host "MC SETUP VERIFY recovery failure: $($entry.error) report=$path"
                }
            } catch { Write-Host "MC SETUP VERIFY unreadable recovery report: $path" }
        }
        if ($admission) {
            $record['setup_admission_reason'] = $admission
            throw "SETUP_VERIFY_EXIT_$($process.ExitCode): $admission"
        }
        throw "SETUP_VERIFY_EXIT_$($process.ExitCode)"
    }
    if ((Get-Sha $exe) -ne $record.setup_sha256) { throw 'SETUP_VERIFY_EXECUTABLE_CHANGED' }
    $receipt = Join-Path $stage 'setup-verification.txt'
    $expectedAction = switch ($operationKey) {
        'install' { if ($before.Existing) {'fresh'} else {'new'} }
        'upgrade' {'upgrade'}
        'restore' { if ($before.Existing) {'maintenance'} else {'new'} }
        default {'maintenance'}
    }
    $expectedRecovery = switch ($operationKey) {
        'restore' { if ($before.Existing) {'restore'} else {'portable'} }
        'revert' {'revert'}
        'backup' {'backup'}
        default {''}
    }
    $expected = "$short|debug|$operationKey|$expectedAction|$expectedRecovery"
    if (-not (Test-Path -LiteralPath $receipt -PathType Leaf) -or (Get-Content -LiteralPath $receipt -Raw).TrimEnd([char[]]"`r`n") -cne $expected) { throw 'SETUP_VERIFY_OPERATION_RECEIPT_MISSING_OR_WRONG' }
    $record['setup_receipt'] = $receipt
    Save-ReleaseDetail 'operation.txt' $receipt
    $after = Assert-DebugInstallTarget
    if (-not $after.Existing) { throw 'SETUP_VERIFY_DEBUG_INSTALLATION_MISSING' }
    $newBuild = Get-BuildId
    $record['after_build'] = $newBuild
    if ($expectedAction -ne 'maintenance') {
        $manifestPath = Join-Path $stage 'payload\main_computer_test\scripts\windows\post-install-manifest.json'
        $manifestSha = Get-Sha $manifestPath
        $manifest = Read-JsonFile $manifestPath
        if ($manifest.build_id -ne $newBuild -or (Get-Sha (Join-Path $root 'scripts\windows\post-install-manifest.json')) -ne $manifestSha) { throw 'SETUP_VERIFY_WRONG_INSTALLED_PACKAGE' }
        $record['manifest_sha256'] = $manifestSha
        if ($ReleaseCandidate) {
            Push-Location -LiteralPath $repo
            try {
                $observedInventory = & python -m tools.release_certification_checks check-payload --stage $stage --package $exe
                if ($LASTEXITCODE -ne 0) { throw 'SETUP_RELEASE_EXTRACTED_PAYLOAD_UNVERIFIED' }
                $record['extracted_inventory_sha256'] = ($observedInventory | Out-String).Trim()
                if ($record.extracted_inventory_sha256 -ne $releaseBuild.inventory_sha256) { throw 'SETUP_RELEASE_WRONG_INVENTORY' }
            } finally { Pop-Location }
        }
        $record['prior_preservation'] = Confirm-DebugPreservation -Before $before
        # Validate the actual package's critical files before executing its launcher.
        foreach ($property in $manifest.files.PSObject.Properties) {
            if ((Get-Sha (Join-Path $root $property.Name)) -ne $property.Value) { throw "SETUP_VERIFY_CRITICAL_FILE_CHANGED: $($property.Name)" }
        }
        $installed = Read-JsonFile (Join-Path $root 'runtime\main-computer-install.json')
        if ($installed.install_action -ne $expectedAction) { throw 'SETUP_VERIFY_WRONG_INSTALL_ACTION' }
        if ($ReleaseCandidate) {
            Push-Location -LiteralPath $repo
            try {
                $installedInventory = & python -m tools.release_certification_checks check-installed --installed $root --package $exe
                if ($LASTEXITCODE -ne 0) { throw 'SETUP_RELEASE_INSTALLED_PACKAGE_UNVERIFIED' }
                $record['installed_inventory_sha256'] = ($installedInventory | Out-String).Trim()
            } finally { Pop-Location }
            Save-ReleaseDetail 'installed-package.json' (Join-Path $root 'runtime/install-lifecycle/package-files.json')
        }
        if ($expectedAction -eq 'upgrade') {
            $record['upgrade_journal'] = $installed.upgrade_journal
            Push-Location -LiteralPath $root
            try {
                & ([string]$installed.venv_python) -m tools.install_upgrade_recovery verify --root $root --journal $installed.upgrade_journal
                if ($LASTEXITCODE -ne 0) { throw 'SETUP_VERIFY_UPGRADE_STATE_FAILED' }
            } finally { Pop-Location }
            $record['upgrade_state_verified'] = $true
            Save-ReleaseDetail 'upgrade-journal.json' $installed.upgrade_journal
        }
        # Empty-slot Restore has already used the managed recovery start path.
        if ($expectedRecovery -ne 'portable') {
            Push-Location -LiteralPath $root
            try {
                & ([string]$installed.venv_python) -m main_computer.bootstrap.install_state_migrations --root $root --prestart
                if ($LASTEXITCODE -ne 0) { throw 'SETUP_VERIFY_MIGRATION_FAILED' }
            } finally { Pop-Location }
            $record['migration_verified'] = $true
            $startup = Start-Process -FilePath $env:ComSpec -ArgumentList '/d /c start_v2.bat' -WorkingDirectory $root -PassThru
            Wait-VerificationProcess -Process $startup -Stage 'normal Debug launcher'
            $record['startup_exit_code'] = $startup.ExitCode
            if ($startup.ExitCode -ne 0) { throw 'SETUP_VERIFY_STARTUP_FAILED' }
        }
    }
    if ($expectedRecovery) {
        $paths = @(Get-RecoveryReportPaths | Where-Object { $oldReports -notcontains $_ })
        if ($paths.Count -ne 2) { throw 'SETUP_VERIFY_EXPECTED_TWO_NEW_RECOVERY_REPORTS; do not run simultaneous recovery operations' }
        $parsed = @($paths | ForEach-Object { Read-JsonFile $_ })
        $action = if ($operationKey -eq 'revert') {'ROLLBACK'} else {$Operation.ToUpperInvariant()}
        foreach ($r in $parsed) {
            if ($r.schema -ne 'mc.install-recovery-command.v1' -or $r.action -ne $action -or $r.status -ne 'PASS' -or $r.financial_replay -ne $false) { throw 'SETUP_VERIFY_RECOVERY_REPORT_FAILED' }
        }
        $preview = @($parsed | Where-Object { $_.result.PSObject.Properties['writes'] -and $_.result.writes -eq $false })
        $applyReport = @($parsed | Where-Object { $_.result.PSObject.Properties['journal'] })
        if ($preview.Count -ne 1 -or $applyReport.Count -ne 1) { throw 'SETUP_VERIFY_PREVIEW_APPLY_EVIDENCE_MISSING' }
        $r = $applyReport[0].result
        $record['recovery_reports'] = $paths
        $record['recovery_journal'] = $r.journal
        if (-not (Test-Path -LiteralPath $r.journal -PathType Leaf)) { throw 'SETUP_VERIFY_RECOVERY_JOURNAL_MISSING' }
        if ($operationKey -eq 'revert') {
            if ($r.root -ine $root -or $r.current_build -ne $oldBuild -or $r.target_build -ne $newBuild -or $r.startup_verified -ne $true -or $r.writes -ne $true -or -not (Test-Path -LiteralPath $r.displaced -PathType Container)) { throw 'SETUP_VERIFY_REVERT_RESULT_MISMATCH' }
            $record['state_files_preserved'] = $r.state_files_preserved
            if ($ReleaseCandidate) {
                $record['rollback_source_journal'] = $r.source_journal
                foreach ($path in $paths) {
                    $operationReport = Read-JsonFile $path
                    $name = if ($operationReport.result.writes -eq $false) { 'rollback-preview.json' } else { 'rollback-apply.json' }
                    Save-ReleaseDetail $name $path
                }
                Save-ReleaseDetail 'rollback-journal.json' $r.journal
            }
        } elseif ($operationKey -eq 'backup') {
            $manifest = Read-JsonFile (Join-Path $r.backup 'manifest.json')
            if ($manifest.status -ne 'PASS' -or $manifest.identity.root -ine $root -or $manifest.identity.mode -ne 'debug' -or (Split-Path -Parent $r.backup) -ine $BackupPath -or $newBuild -ne $oldBuild) { throw 'SETUP_VERIFY_BACKUP_RESULT_MISMATCH' }
            $record['verified_backup'] = $r.backup
            $record['backup_bytes'] = $r.bytes
            Write-Host "MC SETUP VERIFY backup=$($r.backup)"
        } else {
            if ($r.identity.root -ine $root -or $r.identity.mode -ne 'debug' -or $r.backup -ine $BackupPath -or ($before.Existing -and $newBuild -ne $oldBuild) -or -not (Test-Path -LiteralPath $r.prior -PathType Container)) { throw 'SETUP_VERIFY_RESTORE_RESULT_MISMATCH' }
            $record['restored_owners'] = $r.selected
        }
    }
    # Reuse the existing native installed verifier. A backup must not start a
    # previously stopped application merely for testing: run the full verifier
    # on other paths; for Backup the production verified snapshot is the gate.
    if ($operationKey -ne 'backup') {
        $verifier = Join-Path $root 'scripts\windows\verify-main-computer-installation.ps1'
        $installedManifest = Join-Path $root 'scripts\windows\post-install-manifest.json'
        $manifest = Read-JsonFile $installedManifest
        foreach ($relative in @('scripts/windows/verify-main-computer-installation.ps1','scripts/windows/post-install-verify.py')) {
            if ((Get-Sha (Join-Path $root $relative)) -ne $manifest.files.PSObject.Properties[$relative].Value) { throw 'SETUP_VERIFY_VERIFIER_HASH_MISMATCH' }
        }
        $nativeReport = Join-Path $root "runtime\reports\post-install-verification\setup-path-$run.json"
        Invoke-InstalledReadiness -Root $root -Mode debug -ManifestSha256 (Get-Sha $installedManifest) -ReportPath $nativeReport
        $record['native_report'] = $nativeReport
        $record['native_exit_code'] = $LASTEXITCODE
        if ($LASTEXITCODE -ne 0) { throw 'SETUP_VERIFY_NATIVE_CHECK_FAILED' }
        $native = Read-JsonFile $nativeReport
        if ($native.status -ne 'PASS' -or $native.mode -ne 'debug' -or $native.build_id -ne $newBuild) { throw 'SETUP_VERIFY_NATIVE_RECEIPT_MISMATCH' }
    }
    if ($ReleaseCandidate) {
        Save-ReleaseDetail 'native.json' $nativeReport
        Save-ReleaseDetail 'installed-manifest.json' $installedManifest
        $record['installed_manifest_sha256'] = $record.release_details['installed-manifest.json']
        # Reuse the existing lane-aware stop authority, including its independent
        # process/listener quiescence checks. This is explicitly authorized by -Apply.
        $installed = Read-JsonFile (Join-Path $root 'runtime/main-computer-install.json')
        Push-Location -LiteralPath $root
        try {
            & ([string]$installed.venv_python) -c "from pathlib import Path; from main_computer.bootstrap.upgrade import stop_selected_installation; stop_selected_installation(Path.cwd(), 'debug')"
            $record['stop_exit_code'] = $LASTEXITCODE
            if ($LASTEXITCODE -ne 0) { throw 'SETUP_RELEASE_STOP_FAILED' }
        } finally { Pop-Location }
        $record['stop_verified'] = $true
        $record['setup_sha256_after'] = Get-Sha $exe
        if ($record.setup_sha256_after -ne $record.setup_sha256 -or (Get-Sha "$exe.release.json") -ne $record.build_receipt_sha256) {
            throw 'SETUP_RELEASE_CANDIDATE_CHANGED'
        }
    }
    $record.status = 'PASS'
} catch {
    $record['reason'] = $_.Exception.Message
    $record['native_failures'] = @()
    foreach ($path in @(Get-NativeReportPaths | Where-Object { $oldNativeReports -notcontains $_ })) {
        try {
            $native = Read-JsonFile $path
            if ($native.schema -eq 'mc.post-install-verification.v1' -and $native.status -eq 'FAIL') {
                foreach ($check in $native.checks.PSObject.Properties) {
                    if ($check.Value.status -eq 'FAIL') {
                        $why = if ($check.Value.PSObject.Properties['reason']) { $check.Value.reason } else { 'FAILED' }
                        $record['native_failures'] += [ordered]@{report=$path; check=$check.Name; reason=$why}
                        Write-Host "MC SETUP VERIFY installed check failed: $($check.Name) $why report=$path"
                    }
                }
            }
        } catch { Write-Host "MC SETUP VERIFY unreadable installed report: $path" }
    }
    throw
} finally {
    [Environment]::SetEnvironmentVariable('MC_SETUP_VERIFY_BACKUP_PATH',$oldPath,'Process')
    $record['finished_at'] = (Get-Date).ToUniversalTime().ToString('o')
    $record | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $reportPath -Encoding UTF8
    Write-Host "MC SETUP VERIFY $($record.status) operation=$operationKey report=$reportPath"
}
