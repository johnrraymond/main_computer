# BA07A1 — Persistent QEMU Bastion Filesystem

Status: smoke implementation; live Docker/QEMU evidence required. This does not change the existing Byzantine Agent, Monitor, Hub, RAG, or Btrfs laboratory authority.

From the repository root on Windows PowerShell:

```powershell
python -u -m tools.qemu_bastion_filesystem_smoke
```

The smoke builds a separate Alpine guest with `btrfs-progs` and reuses the existing QEMU Python smoke kernel/initramfs builder, serial result contract and `fw_cfg` request transport. Docker and its daemon must be available in Linux-container mode, and the initial image builds may require registry/package network access. The runtime containers and guests have no network. No KVM or privileged container is requested; TCG is used. The test creates its own fresh 512 MiB raw image, never opens an existing user disk, and gives QEMU an exclusive virtual block device (`/dev/vda`). Docker sees only a disk image in a dedicated writable directory; guest inputs and runtime are mounted read-only to the carrier. No guest host-directory sharing, Docker socket, loop-device passthrough or host Btrfs mount is used.

Three separate `docker run --rm` invocations use the same disk, with distinct container names and observed removal between invocations:

1. Create: format the fresh disk inside the guest, mount native Btrfs, create active subvolume and read-only checkpoint, modify the active file and create a later file, sync and unmount.
2. Restore: boot again without formatting, confirm the same filesystem UUID, changed active state and intact checkpoint; replace active with a writable snapshot of the checkpoint, sync and unmount.
3. Verify: boot again without formatting, confirm the same UUID, original file digest, absent later file and intact read-only checkpoint, then unmount.

PASS requires successful guest execution and host validation of each phase against the run-specific token, expected digests, native block-device/mount evidence and unchanged UUID. The report records container commands, image ID, runtime hashes, guest probe hash, result identities and per-phase outcome. Serial and Docker diagnostics are under the run's `logs/` directory. A successful run removes its generated initramfs and disk by default; `--keep-disk` keeps the disk for inspection. Failed runs retain artifacts for diagnosis. `--timeout` increases per-boot time (default 240 seconds), `--build-timeout` controls build/materialization time (default 900 seconds).

Reports: `runtime/reports/qemu-bastion/BA07A1/run-*/report.json`.

Host-side tests (not live proof):

```powershell
python -m pytest -q --confcutdir=tests tests/test_qemu_bastion_filesystem_smoke.py tests/test_qemu_python_execution_smoke.py
```

This is a functional, clean-reboot filesystem boundary smoke, not a security certification, crash-consistency test, production persistence service, or end-to-end Byzantine recovery integration. No host directory is exposed directly to the guest; a later controlled exchange boundary remains separate.
