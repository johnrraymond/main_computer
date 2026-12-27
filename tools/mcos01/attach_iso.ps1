# MCOS01C transfer: build an immutable ISO in a container, place it in the
# ReactOS container's /var/lib/qemu/cd/ (auto-attached read-only at QEMU start),
# restart the container. IDE does not hotplug; guest disk persists in container.
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
docker run --rm -v "${here}:/work" debian:bookworm-slim sh -c "apt-get update -qq && apt-get install -y -qq xorriso >/dev/null && xorriso -as mkisofs -iso-level 2 -o /work/mc_smoke.iso /work/mc_smoke32.exe /work/mc_dll_test32.exe /work/main_computer_guest32.dll /work/mc_registry_test32.exe /work/mc_framebuffer32.exe /work/mc_independent32.exe /work/mc_integrated32.exe && ls -l /work/mc_smoke.iso"
if ($LASTEXITCODE -ne 0) { throw "iso build failed" }
docker cp "$here\mc_smoke.iso" reactos-smoke:/mnt/mc_smoke.iso
docker exec reactos-smoke sh -c "mkdir -p /var/lib/qemu/cd && cp /mnt/mc_smoke.iso /var/lib/qemu/cd/ && ls -la /var/lib/qemu/cd/"
docker restart reactos-smoke
Write-Host "ReactOS restarting; desktop at http://127.0.0.1:6080/vnc.html, run D:\mc_smoke32.exe --self-test"
