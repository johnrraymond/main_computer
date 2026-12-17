"""Fixed BA07A1 probe executed by the existing QEMU guest Python runner."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time


def command(*argv):
    return subprocess.run(argv, check=True, text=True, capture_output=True).stdout.strip()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    inputs = json.loads(os.environ["MC_INPUTS_JSON"])
    phase, token = inputs["phase"], inputs["token"]
    require(phase in ("create", "restore", "verify"), "unknown phase")
    require(re.fullmatch(r"[0-9a-f]{32}", token), "invalid run token")
    device = Path("/dev/vda")
    for module in ("virtio_pci", "virtio_blk", "btrfs"):
        subprocess.run(["modprobe", module], capture_output=True, check=False)
    for _ in range(100):
        if device.exists():
            break
        time.sleep(0.1)
    require(device.exists() and stat.S_ISBLK(device.stat().st_mode), "missing virtual block device")
    require(not Path("/dev/vdb").exists(), "unexpected second virtual disk")
    root = Path("/mnt/ba07a1")
    root.mkdir(parents=True, exist_ok=True)
    if phase == "create":
        # Only the freshly allocated test disk is eligible for formatting.
        require(Path("/sys/class/block/vda/size").read_text().strip() == "1048576", "unexpected disk size")
        with device.open("rb") as handle:
            require(handle.read(1024 * 1024) == bytes(1024 * 1024), "disk is not blank")
        command("mkfs.btrfs", "-f", str(device))
    command("mount", "-t", "btrfs", "-o", "nodev,nosuid,noexec", str(device), str(root))
    try:
        mount_lines = Path("/proc/self/mountinfo").read_text().splitlines()
        require(any(line.split()[4] == str(root) and " - btrfs /dev/vda " in line
                    for line in mount_lines), "workspace is not native Btrfs on vda")
        fs_info = command("btrfs", "filesystem", "show", str(root))
        match = re.search(r"uuid:\s*([0-9a-f-]{36})", fs_info, re.I)
        require(match is not None, "missing filesystem UUID")
        active, snapshot = root / "active", root / "checkpoint"
        before = (token + ":checkpoint\n").encode()
        after = (token + ":changed\n").encode()
        if phase == "create":
            command("btrfs", "subvolume", "create", str(active))
            (active / "work.txt").write_bytes(before)
            command("btrfs", "subvolume", "snapshot", "-r", str(active), str(snapshot))
            (active / "work.txt").write_bytes(after)
            (active / "later.txt").write_text(token, encoding="utf-8")
        # Prove the actual native subvolume and read-only property on every boot.
        command("btrfs", "subvolume", "show", str(active))
        command("btrfs", "subvolume", "show", str(snapshot))
        require(command("btrfs", "property", "get", "-ts", str(snapshot), "ro") == "ro=true", "checkpoint not read-only")
        require((snapshot / "work.txt").read_bytes() == before, "checkpoint content changed")
        require(not (snapshot / "later.txt").exists(), "checkpoint contains later file")
        observed_before = digest(active / "work.txt")
        later_before = (active / "later.txt").exists()
        if phase in ("create", "restore"):
            require((active / "work.txt").read_bytes() == after, "changed state absent")
            require(later_before and (active / "later.txt").read_text() == token, "later file absent or wrong")
        if phase == "restore":
            command("btrfs", "subvolume", "delete", str(active))
            command("btrfs", "subvolume", "snapshot", str(snapshot), str(active))
        if phase in ("restore", "verify"):
            require((active / "work.txt").read_bytes() == before, "restored content incorrect")
            require(not (active / "later.txt").exists(), "later file survived rollback")
            require(command("btrfs", "property", "get", "-ts", str(active), "ro") == "ro=false", "active subvolume not writable")
        command("btrfs", "filesystem", "sync", str(root))
        result = {"phase": phase, "token": token, "filesystem": "btrfs", "device": str(device),
                  "filesystem_uuid": match.group(1).lower(), "checkpoint_readonly": True,
                  "checkpoint_sha256": digest(snapshot / "work.txt"),
                  "active_before_sha256": observed_before, "later_before": later_before,
                  "active_sha256": digest(active / "work.txt"), "later_present": (active / "later.txt").exists()}
    finally:
        command("umount", str(root))
    print(json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
