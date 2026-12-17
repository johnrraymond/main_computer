"""BA07A1: native persistent Btrfs in three disposable Docker/QEMU guests."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid

from tools import qemu_python_execution_smoke as base

PHASES = ("create", "restore", "verify")
DISK_BYTES = 512 * 1024 * 1024
SCHEMA = "mcel-ba07a1-qemu-bastion-filesystem-v1"


def command_for(docker, image, runtime, job, disk_dir, name, memory_mb):
    return [docker, "run", "--rm", "--name", name, "--network", "none",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=32m",
            "--memory", f"{memory_mb + 512}m", "--cpus", "2",
            "-v", f"{runtime.resolve()}:/mc/runtime:ro",
            "-v", f"{job.resolve()}:/mc/job:ro",
            "-v", f"{disk_dir.resolve()}:/mc/disk:rw", image,
            *base.QemuExecutionBackend.qemu_guest_args(
                kernel="/mc/runtime/vmlinuz", initramfs="/mc/runtime/initramfs.cpio.gz",
                request_path="/mc/job/request.json", memory_mb=memory_mb),
            "-drive", "file=/mc/disk/workspace.img,format=raw,if=virtio,cache=writeback"]


def validate_phase(phase, token, result, previous_uuid=None):
    checkpoint = hashlib.sha256((token + ":checkpoint\n").encode()).hexdigest()
    changed = hashlib.sha256((token + ":changed\n").encode()).hexdigest()
    expected = {"phase": phase, "token": token, "filesystem": "btrfs", "device": "/dev/vda",
                "checkpoint_readonly": True, "checkpoint_sha256": checkpoint,
                "active_before_sha256": checkpoint if phase == "verify" else changed,
                "active_sha256": changed if phase == "create" else checkpoint,
                "later_before": phase != "verify", "later_present": phase == "create"}
    for key, value in expected.items():
        if result.get(key) != value:
            raise base.SmokeError(f"{phase}: {key}: expected {value!r}, got {result.get(key)!r}")
    fs_uuid = result.get("filesystem_uuid", "")
    if not isinstance(fs_uuid, str) or not re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", fs_uuid):
        raise base.SmokeError(f"{phase}: invalid filesystem UUID")
    if previous_uuid is not None and fs_uuid != previous_uuid:
        raise base.SmokeError(f"{phase}: filesystem UUID changed")
    return fs_uuid


def write_report(path, report):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def run_logged(argv, logs, name, timeout):
    print(f"BA07A1 {name} START", flush=True)
    started = time.monotonic()
    try:
        result = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        for label, data in (("stdout", exc.stdout), ("stderr", exc.stderr)):
            (logs / f"{name}.{label}.log").write_bytes(data if isinstance(data, bytes) else (data or "").encode())
        raise base.SmokeError(f"{name}: timeout after {timeout}s") from exc
    for label in ("stdout", "stderr"):
        (logs / f"{name}.{label}.log").write_text(getattr(result, label), encoding="utf-8")
    if result.returncode:
        raise base.SmokeError(f"{name}: exit {result.returncode}; {result.stderr[-2000:]}")
    print(f"BA07A1 {name} OK {time.monotonic() - started:.2f}s", flush=True)
    return result


def ensure_removed(docker, name, logs, phase):
    result = run_logged([docker, "ps", "-a", "--filter", f"name=^/{name}$", "--format", "{{.Names}}"],
                        logs, f"{phase}-container-removed", 30)
    if result.stdout.strip():
        raise base.SmokeError(f"{phase}: disposable container remains: {result.stdout.strip()}")


def run(args):
    token = uuid.uuid4().hex
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    root = Path(args.report_root).resolve() / f"run-{stamp}-{token[:12]}"
    root.mkdir(parents=True)
    logs, runtime, disk_dir = (root / name for name in ("logs", "runtime", "disk"))
    for directory in (logs, runtime, disk_dir):
        directory.mkdir()
    report_path = root / "report.json"
    report = {"schema": SCHEMA, "status": "RUNNING", "token": token, "disk_bytes": DISK_BYTES,
              "disk_path": str(disk_dir / "workspace.img"), "phases": [], "backend": "docker-tcg",
              "production_security_qualification": False}
    write_report(report_path, report)
    print(f"BA07A1 REPORT {report_path}", flush=True)
    active_container = None
    docker = None
    try:
        docker = base.command_path(args.docker, ("docker.exe", "docker"))
        context = base.repo_root() / "docker" / "qemu-python-smoke"
        source = (context / "bastion_filesystem_probe.py").read_text(encoding="utf-8")
        major_minor = f"{sys.version_info.major}.{sys.version_info.minor}"
        builder = f"main-computer-qemu-bastion-guest:{major_minor.replace('.', '')}"
        run_logged([docker, "build", "-f", str(context / "Dockerfile.bastion-guest-runtime"),
                    "--build-arg", f"PYTHON_MAJOR_MINOR={major_minor}", "-t", builder, str(context)],
                   logs, "guest-build", args.build_timeout)
        run_logged([docker, "run", "--rm", "--network", "none", "-v", f"{runtime}:/out", builder],
                   logs, "guest-materialize", args.build_timeout)
        report["runtime"] = base.load_runtime_metadata(runtime)
        if report["runtime"].get("python_major_minor") != major_minor:
            raise base.SmokeError("guest Python version mismatch")
        image = args.image
        run_logged([docker, "build", "-f", str(context / "Dockerfile.qemu-runtime"), "-t", image, str(context)],
                   logs, "qemu-build", args.build_timeout)
        image_id = run_logged([docker, "image", "inspect", image, "--format", "{{.Id}}"],
                              logs, "qemu-image", 30).stdout.strip()
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
            raise base.SmokeError("missing QEMU image identity")
        report["qemu_image_id"] = image_id
        report["guest_probe_sha256"] = hashlib.sha256(source.encode()).hexdigest()
        disk = disk_dir / "workspace.img"
        with disk.open("xb") as handle:
            handle.truncate(DISK_BYTES)
        fs_uuid = None
        for phase in PHASES:
            job = root / phase
            job.mkdir()
            request = base.build_execution_request(source=source, inputs={"phase": phase, "token": token},
                                                   timeout_seconds=args.timeout - 30)
            (job / "request.json").write_bytes(base.canonical_json_bytes(request))
            active_container = f"ba07a1-{token[:16]}-{phase}"
            argv = command_for(docker, image_id, runtime, job, disk_dir, active_container, args.memory_mb)
            record = {"phase": phase, "container": active_container, "command": argv, "status": "RUNNING"}
            report["phases"].append(record)
            write_report(report_path, report)
            started = time.monotonic()
            completed = run_logged(argv, logs, phase, args.timeout)
            ensure_removed(docker, active_container, logs, phase)
            active_container = None
            guest = base.parse_guest_result(completed.stdout + "\n" + completed.stderr, request=request)
            if not guest.get("ok") or guest.get("exit_code") != 0 or guest.get("timed_out"):
                raise base.SmokeError(f"{phase}: guest failed: {guest.get('stderr')}")
            if guest.get("source_sha256") != request["source_sha256"]:
                raise base.SmokeError(f"{phase}: guest probe source identity mismatch")
            result = json.loads(guest["stdout"])
            fs_uuid = validate_phase(phase, token, result, fs_uuid)
            if disk.stat().st_size != DISK_BYTES:
                raise base.SmokeError(f"{phase}: disk size changed")
            record.update(status="PASS", guest=result, result_id=guest["result_id"],
                          container_removed=True, elapsed_seconds=round(time.monotonic()-started, 3))
            write_report(report_path, report)
            print(f"BA07A1 {phase} PASS UUID={fs_uuid}", flush=True)
        report.update(status="PASS", filesystem_uuid=fs_uuid)
        # Retain evidence, not a large runtime/disk by default.
        shutil.rmtree(runtime)
        if not args.keep_disk:
            disk.unlink()
        report["disk_retained"] = disk.exists()
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        if active_container and docker:
            try:
                subprocess.run([docker, "rm", "-f", active_container], capture_output=True, timeout=30, check=False)
            except (OSError, subprocess.TimeoutExpired):
                pass
        report.update(status="FAIL", error=f"{type(exc).__name__}: {exc}",
                      disk_retained=(disk_dir / "workspace.img").exists())
        if report["phases"] and report["phases"][-1]["status"] == "RUNNING":
            report["phases"][-1].update(status="FAIL", error=report["error"])
        print(f"BA07A1 FAIL {report['error']}", flush=True)
        return 1
    finally:
        write_report(report_path, report)
        print(f"BA07A1 {report['status']} {report_path}", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docker")
    parser.add_argument("--image", default=base.DEFAULT_DOCKER_QEMU_IMAGE)
    parser.add_argument("--memory-mb", type=int, default=768)
    parser.add_argument("--timeout", type=int, default=240, help="seconds per VM boot")
    parser.add_argument("--build-timeout", type=int, default=900)
    parser.add_argument("--keep-disk", action="store_true")
    parser.add_argument("--report-root", default=str(base.repo_root() / "runtime/reports/qemu-bastion/BA07A1"))
    args = parser.parse_args(argv)
    if args.timeout <= 30 or args.build_timeout <= 0 or args.memory_mb < 512:
        parser.error("timeout must exceed 30s, build timeout must be positive, and memory must be at least 512 MiB")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
