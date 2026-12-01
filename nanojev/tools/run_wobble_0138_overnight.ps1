# Run from a second PowerShell window while the existing 0137 process finishes.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $py = (Resolve-Path '..\..\NanoJev\.venv\Scripts\python.exe').Path
    $reportDir = [IO.Path]::GetFullPath((Join-Path (Get-Location).Path '..\runtime\reports\gamer-v1\g1-g2-extended-aggregate-convergence-0137'))
    $result = Join-Path $reportDir 'result.json'
    $pattern = '(?i)(?:^|\s)-m\s+["'']?tools\.nanojev_gamer_v1_extended_aggregate_convergence_0137["'']?\s+run(?:\s|$)'
    while ($true) {
        $parents = @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'pythonw.exe'" | Where-Object { $_.CommandLine -match $pattern })
        if ($parents.Count -eq 0) {
            if (Test-Path -LiteralPath $result -PathType Leaf) { break }
            throw '0137 is not running and its final result.json is missing. Refusing to start 0138.'
        }
        $latest = Get-ChildItem -LiteralPath $reportDir -File -Filter '*eval.json' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
        $last = if ($null -ne $latest) { "$($latest.Name) at $($latest.LastWriteTime)" } else { 'No evaluation file yet' }
        Write-Host "$(Get-Date -Format o) Waiting for 0137 process(es) $($parents.ProcessId -join ','); latest evaluation: $last"
        Start-Sleep -Seconds 60
    }
    Write-Host "$(Get-Date -Format o) 0137 exited and final report exists. Starting 0138 audit."
    $module = 'tools.nanojev_gamer_v1_wobble_verification_0138'
    foreach ($stage in @('audit','selftest','run')) {
        Write-Host "$(Get-Date -Format o) 0138 $stage"
        & $py -u -m $module $stage --device cuda
        if ($LASTEXITCODE -ne 0) { throw "0138 $stage failed with exit code $LASTEXITCODE. Further stages refused." }
    }
    Write-Host "$(Get-Date -Format o) 0138 finished. Inspect its result.json for replay qualification."
} finally {
    Pop-Location
}
