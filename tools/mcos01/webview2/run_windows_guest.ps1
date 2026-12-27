# MCOS01K Windows guest in QEMU-in-Docker. Guest only; never host desktop.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
Write-Host "Checking KVM visibility inside Docker..."
docker run --rm --device=/dev/kvm alpine sh -c "ls -l /dev/kvm"
if ($LASTEXITCODE -ne 0) {
    Write-Host "KVM NOT VISIBLE. Enable nested virtualization for WSL2:"
    Write-Host "  Add nestedVirtualization=true under [wsl2] in $env:USERPROFILE\.wslconfig"
    Write-Host "  Then: wsl --shutdown, restart Docker Desktop, rerun this script."
    exit 1
}
New-Item -ItemType Directory -Force windows-storage, shared | Out-Null
if (Test-Path mc_webview2_test.exe) { Copy-Item mc_webview2_test.exe shared\ -Force }
docker compose -f compose.windows.yml up -d
Write-Host "Guest viewer: http://127.0.0.1:8006  (first boot installs Windows 11, ~32GB disk)"
Write-Host "Inside guest, test exe appears in the shared folder; run it there only."
