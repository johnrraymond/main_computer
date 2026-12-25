"""BA07B Bastion unified COW checkpoint smoke test.

BA07B2 component mode qualifies the checksum-addressed memory block
COW store independently of QEMU, against synthetic images, and writes
a durable JSON report with an explicit PASS, FAIL, or BLOCKED result.
QEMU execution-state modes (BA07B1/BA07B3) are not implemented here;
requesting them reports BLOCKED rather than substituting evidence.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

from tools.stable_hub_lab.bastion_memory_cow import (
    CheckpointRejected,
    MemoryCowError,
    MemoryCowStore,
)

REPORT_ROOT = (Path("/root/main-computer-bastion-reports")
               if os.environ.get("BA07B_IN_WSL")
               else Path("runtime/reports/bastion_checkpoint_smoke"))
BLOCK_SIZE = 1024 * 1024
FIXTURE_BLOCKS = 128


def log(message: str) -> None:
    print(f"BA07B {message}", file=sys.stderr, flush=True)


def fixture_image() -> bytes:
    return b"".join(
        hashlib.sha256(f"ba07b-fixture-block-{i}".encode()).digest()
        * (BLOCK_SIZE // 32)
        for i in range(FIXTURE_BLOCKS)
    )


def flip(image: bytes, offset: int) -> bytes:
    data = bytearray(image)
    data[offset] ^= 0xFF
    return bytes(data)


def run_components() -> dict:
    checks: list[dict] = []

    def check(name: str, condition: bool, detail: str = "") -> None:
        checks.append({"name": name, "pass": bool(condition), "detail": detail})
        log(f"{'PASS' if condition else 'FAIL'} {name} {detail}".rstrip())

    image = fixture_image()
    with tempfile.TemporaryDirectory(prefix="ba07b2-") as tmp:
        store = MemoryCowStore(Path(tmp) / "store", block_size=BLOCK_SIZE)
        c0 = store.create_checkpoint("C0", image)
        check("initial_unique_blocks", c0.new_blocks_written == FIXTURE_BLOCKS,
              f"new={c0.new_blocks_written}")
        c0_again = store.create_checkpoint("C0-again", image, "C0")
        check("identical_image_zero_new", c0_again.new_blocks_written == 0)
        c1_image = flip(image, 17 * BLOCK_SIZE + 5)
        c1 = store.create_checkpoint("C1", c1_image, "C0")
        check("one_byte_one_new_block", c1.new_blocks_written == 1)
        c2_image = flip(c1_image, 83 * BLOCK_SIZE + 5)
        c2 = store.create_checkpoint("C2", c2_image, "C1")
        check("second_block_one_more_new", c2.new_blocks_written == 1)
        back = store.create_checkpoint("C-back", image, "C2")
        check("restore_previous_zero_new", back.new_blocks_written == 0)
        exact = all(
            store.restore(cid) == expected
            for cid, expected in (
                ("C1", c1_image), ("C0", image), ("C2", c2_image)
            )
        )
        check("arbitrary_restore_exact", exact)
        # Corruption negative control.
        victim = store.blocks_dir / c0.blocks[17]
        original = victim.read_bytes()
        corrupted = bytearray(original)
        corrupted[0] ^= 0xFF
        victim.write_bytes(bytes(corrupted))
        try:
            store.restore("C0")
            check("corrupt_block_rejected", False, "restore unexpectedly succeeded")
        except CheckpointRejected:
            check("corrupt_block_rejected", True)
        victim.write_bytes(original)
        # Missing-block negative control.
        missing = store.blocks_dir / c0.blocks[83]
        saved = missing.read_bytes()
        missing.unlink()
        try:
            store.restore("C0")
            check("missing_block_rejected", False, "restore unexpectedly succeeded")
        except CheckpointRejected:
            check("missing_block_rejected", True)
        missing.write_bytes(saved)
        # Interrupted creation publishes nothing; previous stays valid.
        try:
            store.create_checkpoint(
                "C3", flip(image, 0), "C2", _fail_after_blocks=40
            )
            check("interrupted_creation_rejected", False, "no interruption raised")
        except MemoryCowError:
            check("interrupted_creation_rejected", "C3" not in store.checkpoint_ids())
        check("previous_checkpoint_survives_interrupt",
              store.restore("C0") == image)
        stored = store.stored_block_count()
        # +2 checkpoint mutations, +1 orphaned block from the
        # interrupted C3 attempt (content-addressed, deduplicated later).
        check("no_duplicate_storage", stored == FIXTURE_BLOCKS + 3,
              f"stored={stored}")

    passed = all(c["pass"] for c in checks)
    return {
        "schema": "ba07b.bastion-checkpoint-smoke.v1",
        "stage": "BA07B2",
        "mode": "components",
        "evidence_class": "synthetic-image component qualification; no QEMU",
        "result": "PASS" if passed else "FAIL",
        "checks": checks,
        "fixture": {
            "blocks": FIXTURE_BLOCKS,
            "block_size": BLOCK_SIZE,
            "image_bytes": len(image),
        },
    }


def write_report(report: dict) -> Path:
    REPORT_ROOT.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S")
    path = REPORT_ROOT / f"{stamp}-{report['stage'].lower()}-{report['mode']}.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return path


def _delegate_wsl_kvm(argv) -> int | None:
    """BA10G: run wsl-kvm work inside WSL on native Linux storage."""
    if os.environ.get("BA07B_BACKEND") != "wsl-kvm" or os.name != "nt":
        return None
    repo = Path.cwd()
    drive = repo.drive.rstrip(":").lower()
    linux_repo = f"/mnt/{drive}" + repo.as_posix()[len(repo.drive):]
    distro = os.environ.get("BA07B_WSL_DISTRO", "Ubuntu")
    user = os.environ.get("BA07B_WSL_USER", "root")
    args = list(argv) if argv else sys.argv[1:]
    command = ["wsl.exe", "-d", distro, "-u", user, "--exec",
               "bash", "-lc",
               f"cd {linux_repo} && BA07B_BACKEND=wsl-kvm "
               f"BA07B_IN_WSL=1 python3 -u -m "
               f"tools.bastion_checkpoint_smoke " + " ".join(args)]
    log(f"BA10G delegating into WSL native storage: {' '.join(command)}")
    return subprocess.run(command).returncode


def main(argv: list[str] | None = None) -> int:
    delegated = _delegate_wsl_kvm(argv)
    if delegated is not None:
        return delegated
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--components", action="store_true",
                       help="BA07B2 memory COW store qualification")
    group.add_argument("--qemu", action="store_true",
                       help="BA07B1/BA07B3 QEMU execution state (not yet built)")
    group.add_argument("--memory-cow", action="store_true",
                       help="BA07B3 QEMU memory extraction into COW store")
    group.add_argument("--bench", action="store_true",
                       help="guest work-phase CPU benchmark")
    group.add_argument("--unified", action="store_true",
                       help="BA07B4 unified checkpoint capture and rollback")
    group.add_argument("--compress", action="store_true",
                       help="measure compressibility of newest captured RAM dump")
    group.add_argument("--bakeoff", action="store_true",
                       help="BA07B6 block-size bake-off (not yet built)")
    group.add_argument("--all", action="store_true")
    args = parser.parse_args(argv)

    if args.compress:
        from tools.stable_hub_lab import bastion_execution_state as bes
        dumps = sorted(REPORT_ROOT.rglob("guest-memory-*.elf"),
                       key=lambda p: p.stat().st_mtime)
        if not dumps:
            report = {"schema": "ba07b.bastion-checkpoint-smoke.v1",
                      "stage": "BA07B6", "mode": "compress",
                      "result": "BLOCKED",
                      "reason": "no guest memory dump found; run --memory-cow first",
                      "checks": []}
        else:
            data = dumps[-1].read_bytes()
            ram = bes.reconstruct_ram_image(
                data, bes.MEMORY_MB * 1024 * 1024)
            stats = bes.compression_report(ram)
            stats["shard_sizes"] = {
                str(size): bes.compression_report(ram, block_size=size)
                for size in (64*1024, 256*1024, 1024*1024, 4*1024*1024)}
            log(f"compress dump={dumps[-1]} {stats}")
            report = {"schema": "ba07b.bastion-checkpoint-smoke.v1",
                      "stage": "BA07B6", "mode": "compress",
                      "evidence_class": "captured guest RAM dump",
                      "result": "PASS",
                      "checks": [{"name": "compression_measured", "pass": True}],
                      "compression": stats, "dump": str(dumps[-1])}
    elif args.components:
        report = run_components()
    elif args.qemu or args.memory_cow or args.unified or args.bench:
        from tools.stable_hub_lab import bastion_execution_state
        try:
            evidence = (bastion_execution_state.qualify(report_root=REPORT_ROOT)
                        if args.qemu else
                        bastion_execution_state.qualify_memory_cow(
                            report_root=REPORT_ROOT)
                        if args.memory_cow else
                        bastion_execution_state.qualify_unified(
                            report_root=REPORT_ROOT)
                        if args.unified else
                        bastion_execution_state.qualify_bench(
                            report_root=REPORT_ROOT))
        except Exception as exc:
            evidence = {"stage": "BA07B1" if args.qemu else "BA07B3" if args.memory_cow else "BA07B4",
                        "result": "FAIL",
                        "error": f"{type(exc).__name__}: {exc}", "checks": {}}
        report = {
            "schema": "ba07b.bastion-checkpoint-smoke.v1",
            "stage": "BA07B1" if args.qemu else "BA07B3" if args.memory_cow else "BA07B4" if args.unified else "BA07B-BENCH",
            "mode": "qemu" if args.qemu else "memory-cow" if args.memory_cow else "unified" if args.unified else "bench",
            "evidence_class": evidence.get("evidence_class", "docker-tcg qemu"),
            "result": evidence.get("result", "FAIL"),
            "checks": [{"name": k, "pass": v}
                       for k, v in (evidence.get("checks") or {}).items()],
            "evidence": evidence,
        }
    else:
        mode = "bakeoff" if args.bakeoff else "all"
        report = {
            "schema": "ba07b.bastion-checkpoint-smoke.v1",
            "stage": "BA07B6" if args.bakeoff else "BA07B",
            "mode": mode,
            "result": "BLOCKED",
            "reason": "stage not implemented; component evidence does not "
                      "substitute for QEMU execution-state evidence",
            "checks": [],
        }
        log(f"BLOCKED {mode}: stage not implemented")
    path = write_report(report)
    log(f"report {path.resolve()}")
    print(f"BA07B {report['stage']} {report['result']}")
    return 0 if report["result"] == "PASS" else 1 if report["result"] == "FAIL" else 2


if __name__ == "__main__":
    raise SystemExit(main())
