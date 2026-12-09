[CmdletBinding()]
param(
    [string]$Root = (Join-Path $PSScriptRoot '..\..\..'),
    [string]$HubCache = '',
    [ValidateRange(1,64)][int]$Threads = 4,
    [ValidateRange(1,64)][int]$BatchMax = 64,
    [ValidateRange(1,86400)][int]$AttemptSeconds = 1800,
    [ValidateRange(2,6)][int]$Tokens = 4,
    [ValidateRange(3,127)][int]$Degree = 31,
    [ValidateRange(12,40)][int]$Levels = 14,
    [ValidateSet('auto','50','45','40','35')][string]$CkksProfile = 'auto',
    [ValidateRange(256,65536)][int]$RamReserveMiB = 2048,
    [ValidateRange(1024,1048576)][int]$DiskReserveMiB = 4096,
    [switch]$AttemptFailedOracle,
    [switch]$NoDownload,
    [switch]$NoBuild
)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path -LiteralPath $Root).Path
$source = Join-Path $Root 'nanojev'
$reports = Join-Path $Root 'runtime\reports\nanojev-he'
New-Item -ItemType Directory -Force -Path $reports | Out-Null
$stamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffffffZ')
$run = Join-Path $reports "NJHE03\docker-$stamp"
New-Item -ItemType Directory -Force -Path $run | Out-Null
$image = 'nanojev-njhe03-openfhe:1.5.1-ubuntu24.04'
$revision = 'c1899de289a04d12100db370d81485cdf75e47ca'
$volume = 'nanojev-njhe03-hf-cache'
$containerName = "nanojev-njhe03-$stamp".ToLowerInvariant()
function Invoke-DockerChecked {
    param([string[]]$Arguments)
    & docker @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Docker failed ($LASTEXITCODE): $($Arguments[0])" }
}
$stage = 'docker_engine'
try {
    $os = & docker info --format '{{.OSType}}'
    if ($LASTEXITCODE -ne 0 -or $os -ne 'linux') { throw 'Docker Desktop must be running Linux containers.' }
    $stage = 'build'
    if (-not $NoBuild) { Invoke-DockerChecked -Arguments @('build','--platform','linux/amd64','-t',$image,(Join-Path $source 'docker\njhe03')) }
    $stage = 'cache'
    if (-not $HubCache) {
        if ($env:HF_HUB_CACHE) { $HubCache = $env:HF_HUB_CACHE }
        elseif ($env:HUGGINGFACE_HUB_CACHE) { $HubCache = $env:HUGGINGFACE_HUB_CACHE }
        elseif ($env:HF_HOME) { $HubCache = Join-Path $env:HF_HOME 'hub' }
        else { $HubCache = Join-Path $env:USERPROFILE '.cache\huggingface\hub' }
    }
    $cacheMount = $null
    if (Test-Path -LiteralPath $HubCache) {
        $HubCache = (Resolve-Path -LiteralPath $HubCache).Path
        $candidate = "type=bind,source=$HubCache,target=/model-cache/hub,readonly"
        $check = "from huggingface_hub import snapshot_download; from pathlib import Path; p=Path(snapshot_download('Qwen/Qwen3-0.6B',revision='$revision',local_files_only=True)); assert (p/'config.json').is_file() and (p/'tokenizer.json').is_file() and any(p.glob('*.safetensors')); print(p)"
        & docker run --rm --network none --mount $candidate $image python -c $check
        if ($LASTEXITCODE -eq 0) { $cacheMount = $candidate; Write-Host "Using cached checkpoint: $HubCache" }
    }
    if (-not $cacheMount) {
        $cacheMount = "type=volume,source=$volume,target=/model-cache"
        $check = "from huggingface_hub import snapshot_download; from pathlib import Path; p=Path(snapshot_download('Qwen/Qwen3-0.6B',revision='$revision',local_files_only=True)); assert (p/'config.json').is_file() and (p/'tokenizer.json').is_file() and any(p.glob('*.safetensors')); print(p)"
        & docker run --rm --network none --mount $cacheMount $image python -c $check
        if ($LASTEXITCODE -ne 0) {
            if ($NoDownload) { throw 'Pinned checkpoint not found in host or Docker cache; remove -NoDownload or specify -HubCache.' }
            Write-Host 'Caching the original pinned public Qwen3-0.6B checkpoint in the dedicated Docker volume.'
            $download = "from huggingface_hub import snapshot_download; print(snapshot_download('Qwen/Qwen3-0.6B',revision='$revision',allow_patterns=['*.json','*.safetensors','*.model','*.txt']))"
            Invoke-DockerChecked -Arguments @('run','--rm','--mount',$cacheMount,$image,'python','-c',$download)
        }
        $cacheMount += ',readonly'
    }
    $common = @('run','--rm','--init','--network','none','--cap-drop','ALL','--security-opt','no-new-privileges','--mount',"type=bind,source=$source,target=/repo/nanojev,readonly",'--mount',"type=bind,source=$reports,target=/repo/runtime/reports/nanojev-he",'--mount',$cacheMount,'-e','HF_HUB_OFFLINE=1','-e','TRANSFORMERS_OFFLINE=1','-e',"OMP_NUM_THREADS=$Threads",'-e',"OPENBLAS_NUM_THREADS=$Threads",'-e',"MKL_NUM_THREADS=$Threads")
    $output = "/repo/runtime/reports/nanojev-he/NJHE03/docker-$stamp"
    $stage = 'encrypted_backend_preflight'
    Invoke-DockerChecked -Arguments ($common + @($image,'python','-u','-m','tools.nanojev_he_openfhe_probe','--report',"$output/openfhe-preflight.json"))
    $stage = 'full_backbone'
    $argv = $common + @('--name',$containerName,$image,'python','-u','-m','tools.nanojev_he02_compiler_smoke','--mode','full-backbone','--device','cpu','--revision',$revision,'--output',"$output/report.json",'--full-tokens',"$Tokens",'--full-degree',"$Degree",'--full-levels',"$Levels",'--full-ckks-profile',"$CkksProfile",'--full-seconds',"$AttemptSeconds",'--full-batch-max',"$BatchMax",'--batch-ram-reserve-mib',"$RamReserveMiB",'--full-disk-reserve-mib',"$DiskReserveMiB")
    if ($AttemptFailedOracle) { $argv += '--full-attempt-failed-oracle' }
    & docker @argv
    $code = $LASTEXITCODE
    @{stage=$stage; docker_exit_code=$code; report=(Join-Path $run 'report.json'); image=$image; revision=$revision} | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $run 'docker-launch.json')
    Write-Host "NJHE03 DOCKER REPORT $run (exit $code)"
    exit $code
} catch {
    @{stage=$stage; status='DOCKER_LAUNCH_OR_PREFLIGHT_FAILURE'; error=$_.Exception.Message; image=$image; revision=$revision} | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $run 'docker-launch.json')
    Write-Error -ErrorAction Continue "NJHE03 $stage : $($_.Exception.Message). Reports: $run"
    exit 1
} finally {
    # Only this explicitly named disposable full-backbone container, if it still exists.
    try { if (Get-Command docker -ErrorAction SilentlyContinue) { & docker rm -f $containerName 2>$null | Out-Null } } catch { }
}
