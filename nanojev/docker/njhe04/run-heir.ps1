[CmdletBinding()]
param(
    [string]$Root = (Join-Path $PSScriptRoot '..\..\..'),
    [string]$HubCache = '',
    [ValidateSet('lattigo','openfhe')][string]$Backend = 'lattigo',
    [ValidateRange(2,8)][int]$Tokens = 4,
    [ValidateRange(30,86400)][int]$StageSeconds = 1800,
    [string]$Memory = '18g',
    [switch]$NoBuild,
    [switch]$NoDownload,
    [switch]$ControlOnly,
    [switch]$SkipLayoutProbe,
    [switch]$LayoutOnly,
    [switch]$OperationsOnly,
    [ValidateSet('op_public_linear','op_secret_matmul','op_secret_multiply','op_reduce_sum','op_dot_reduce','op_broadcast','op_weighted_sum','op_slice_concat','op_transpose','op_rmsnorm','op_rope','op_softmax','op_silu')][string[]]$Operation = @()
)
$ErrorActionPreference = 'Stop'
if ($Operation.Count -gt 0) { $OperationsOnly = $true }
$Root = (Resolve-Path -LiteralPath $Root).Path
$src = Join-Path $Root 'nanojev\docker\njhe04'
$stamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffffffZ')
$run = Join-Path $Root "runtime\reports\nanojev-he\NJHE04\heir-$stamp"
New-Item -ItemType Directory -Force -Path $run | Out-Null
$image = 'nanojev-njhe04-heir:2026.12.1'
$rev = 'c1899de289a04d12100db370d81485cdf75e47ca'
$stage = 'docker_engine'
$results = @{}
function Checked([string[]]$argv) { & docker @argv; if ($LASTEXITCODE -ne 0) { throw "Docker $($argv[0]) failed: $LASTEXITCODE" } }
try {
    $os = & docker info --format '{{.OSType}}'; if ($LASTEXITCODE -ne 0 -or $os -ne 'linux') { throw 'Linux Docker engine required' }
    $stage = 'build'
    if (-not $NoBuild) { Checked @('build','-f',(Join-Path $src 'Dockerfile.heir'),'-t',$image,$src) }
    $stage = 'cache'
    if (-not $HubCache) {
        if ($env:HF_HUB_CACHE) { $HubCache = $env:HF_HUB_CACHE }
        elseif ($env:HUGGINGFACE_HUB_CACHE) { $HubCache = $env:HUGGINGFACE_HUB_CACHE }
        elseif ($env:HF_HOME) { $HubCache = Join-Path $env:HF_HOME 'hub' }
        else { $HubCache = Join-Path $env:USERPROFILE '.cache\huggingface\hub' }
    }
    $cacheMount = $null
    if (-not $ControlOnly -and -not $LayoutOnly -and -not $OperationsOnly) {
        $check = "from huggingface_hub import snapshot_download; from pathlib import Path; p=Path(snapshot_download('Qwen/Qwen3-0.6B',revision='$rev',local_files_only=True)); assert (p/'config.json').is_file() and (p/'tokenizer.json').is_file() and any(p.glob('*.safetensors')); print(p)"
        if (Test-Path -LiteralPath $HubCache) {
            $candidate = "type=bind,source=$((Resolve-Path -LiteralPath $HubCache).Path),target=/model-cache/hub,readonly"
            & docker run --rm --network none --mount $candidate $image python -c $check
            if ($LASTEXITCODE -eq 0) { $cacheMount = $candidate }
        }
        if (-not $cacheMount) {
            $cacheMount = 'type=volume,source=nanojev-njhe03-hf-cache,target=/model-cache'
            & docker run --rm --network none --mount $cacheMount $image python -c $check
            if ($LASTEXITCODE -ne 0) {
                if ($NoDownload) { throw 'Pinned checkpoint unavailable in local cache' }
                Checked @('run','--rm','--mount',$cacheMount,$image,'python','-c',"from huggingface_hub import snapshot_download; print(snapshot_download('Qwen/Qwen3-0.6B',revision='$rev',allow_patterns=['*.json','*.safetensors','*.model','*.txt']))")
            }
            $cacheMount += ',readonly'
        }
    }
    $targets = @('control')
    if ($OperationsOnly) {
        $targets = @('op_public_linear','op_secret_matmul','op_secret_multiply','op_reduce_sum','op_dot_reduce','op_broadcast','op_weighted_sum','op_slice_concat','op_transpose','op_rmsnorm','op_rope','op_softmax','op_silu')
        if ($Operation.Count -gt 0) { $targets = @($Operation | Select-Object -Unique) }
    }
    elseif ($LayoutOnly) { $targets = @('layout') }
    elseif (-not $ControlOnly) { if (-not $SkipLayoutProbe) { $targets += 'layout' }; $targets += 'qwen' }
    foreach ($target in $targets) {
        $stage = $target
        $common = @('run','--rm','--init','--memory',$Memory,'--memory-swap',$Memory,'--cap-drop','ALL','--security-opt','no-new-privileges','--mount',"type=bind,source=$src,target=/smoke,readonly",'--mount',"type=bind,source=$run,target=/reports",'-e','HF_HUB_OFFLINE=1','-e','TRANSFORMERS_OFFLINE=1')
        if ($cacheMount) { $common += @('--mount',$cacheMount) }
        $container = "nanojev-njhe04-heir-$target-$stamp".ToLowerInvariant()
        & docker @common --name $container $image python -u /smoke/heir_smoke.py "/reports/$target" $target --backend $Backend --tokens $Tokens --seconds $StageSeconds
        $results[$target] = $LASTEXITCODE
        Write-Host "NJHE04 HEIR $target exit $LASTEXITCODE report $run\$target\report.json"
        if ($target -eq 'layout' -and $results[$target] -ne 0 -and -not $LayoutOnly) {
            $results['qwen'] = 'BLOCKED_LAYOUT_PROBE'
            Write-Host 'NJHE04 HEIR qwen not attempted: headwise CKKS layout probe failed'
            break
        }
    }
    if ($OperationsOnly) {
        $matrix = @()
        foreach ($target in $targets) {
            $reportPath = Join-Path $run "$target\report.json"
            if (Test-Path -LiteralPath $reportPath) {
                $item = Get-Content -LiteralPath $reportPath -Raw | ConvertFrom-Json
                $failed = $item.stages | Where-Object { $_.status -ne 'PASS' } | Select-Object -First 1
                $matrix += [ordered]@{operation=$target; status=$item.status; failed_stage=$failed.stage; diagnostic=(@($failed.stderr_tail,$failed.stdout_tail) | Where-Object { $_ } | Out-String).Trim(); exit_code=$results[$target]; encrypted_cases=$item.encrypted_cases}
            } else {
                $matrix += [ordered]@{operation=$target; status='NO_REPORT'; exit_code=$results[$target]}
            }
        }
        $matrix | Format-Table operation,status,failed_stage -AutoSize | Out-Host
        @{schema='nanojev.he04.operation_coverage.v1'; backend=$Backend; scope='independent synthetic operations, not full backbone'; operations=$matrix} | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 (Join-Path $run 'operation-coverage.json')
        Write-Host "NJHE04 OPERATION COVERAGE $run\operation-coverage.json"
    }
    $stage='complete'
    if ($results.Values -contains 1 -or @($results.Values | Where-Object { $_ -ne 0 }).Count -gt 0) { exit 1 }
    exit 0
} catch {
    $results['error'] = $_.Exception.Message
    Write-Error -ErrorAction Continue $_.Exception.Message
    exit 1
} finally {
    @{schema='nanojev.he04.launch.v1'; stage=$stage; backend=$Backend; results=$results; image=$image; revision=$rev} | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 (Join-Path $run 'launch.json')
    Write-Host "NJHE04 HEIR REPORT $run"
}
