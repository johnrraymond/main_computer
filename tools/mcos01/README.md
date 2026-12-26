# MCOS01A/B — producer/consumer smoke and ReactOS laboratory

`mc_smoke.c` is the single-file native C experiment: producer/consumer A/B
plus `--self-test`, which launches four independent processes against two
paging-file-backed shared allocations, 100 acknowledged frames each,
read-only consumer mappings, deterministic identity-bearing payloads.

Binaries are not allowed in patches. The container makes the executables:

```powershell
Get-Command gcc, cl -ErrorAction SilentlyContinue | Select-Object Name, Source
gcc --version
```

Build native 64-bit (MinGW) and run:

```powershell
gcc -O2 -Wall -Wextra tools\mcos01\mc_smoke.c -o mc_smoke.exe
.\mc_smoke.exe --self-test
```

Build 32-bit for a 32-bit ReactOS guest (32-bit MinGW):

```powershell
i686-w64-mingw32-gcc -O2 -Wall -Wextra tools\mcos01\mc_smoke.c -o mc_smoke32.exe
```

MSVC alternative:

```powershell
cl /O2 /W4 tools\mcos01\mc_smoke.c /Fe:mc_smoke.exe
.\mc_smoke.exe --self-test
```

Expected: `MCOS01A PASS` with PASS lines for both producers and both
consumers at frames=100. Compilation success is not an execution PASS.

ReactOS laboratory (MCOS01B): `hectorm/qemu-reactos` on Docker Hub
(312.8 MB image, latest tag). Documented defaults VM_CPU=2, VM_RAM=1024M,
VM_KVM=true (requires --device /dev/kvm, Linux hosts), VNC 5900 and noVNC
6080. On Windows Docker Desktop there is no /dev/kvm device passthrough of
that form, so run with VM_KVM=false (TCG emulation, separate configuration
from KVM) and localhost-only ports:

```powershell
docker run -d --name reactos-smoke --stop-timeout 30 --memory 2g --cpus 2 -e VM_KVM=false -e VM_RAM=1024M -e VM_CPU=2 -p 127.0.0.1:6080:6080 -p 127.0.0.1:5900:5900 hectorm/qemu-reactos:latest
```

Then open http://127.0.0.1:6080/vnc.html and capture actual guest evidence
(desktop screenshot, boot duration). A running container is not kernel-boot
evidence. Cleanup:

```powershell
docker rm -f reactos-smoke
```

Reports go under `runtime/reports/mcos01/` with PASS/FAIL/BLOCKED/NOT TESTED
per stage. ReactOS PASS is not Windows PASS.
