"""BA07B1 — QEMU execution-state preservation through the bastion QEMU.

Reuses the existing Docker-carried QEMU runtime and guest construction.
Adds a QMP control channel (the existing bastion launch passes
``-monitor none``) and uses QEMU's migration stream to a file as the
conventional serialization this stage qualifies: pause the guest,
migrate RAM + CPU + device state, let the guest run and mutate its
volatile state, then restore into a fresh QEMU instance and prove the
original fixture process resumed with memory, counter, and open file
descriptor intact rather than restarting.

This is mechanism qualification only. It retains a full state file per
capture by design; connecting capture to the BA07B2 memory COW store is
BA07B3, and unified filesystem+memory+execution checkpointing inside
the bastion is BA07B4.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from tools import qemu_python_execution_smoke as base
from . import bastion_cow as cow

MEMORY_MB = 768
SCHEMA = "ba07b1.qemu-execution-state.v1"
STATE_RE = re.compile(
    r"^(READY|MUTATED|STATE|BENCHED|PYBENCHED) digest=([0-9a-f]{16}) counter=(\d+) "
    r"pid=(\d+) fd=([ox?]) stack=(\d+)$"
)


class ExecutionStateError(RuntimeError):
    pass


def parse_fixture_line(line: str) -> dict | None:
    match = STATE_RE.match(line.strip())
    if not match:
        return None
    label, digest, counter, pid, fd, stack = match.groups()
    return {
        "label": label,
        "digest": digest,
        "counter": int(counter),
        "pid": int(pid),
        "fd_open": fd == "o",
        "stack": int(stack),
    }


def validate_evidence(evidence: dict) -> dict:
    """Discriminating verdict: restore must reproduce captured state."""
    checks = {}

    def check(name, condition):
        checks[name] = bool(condition)

    captured = evidence.get("captured") or {}
    mutated = evidence.get("mutated") or {}
    restored = evidence.get("restored") or {}
    check("capture_state_observed", bool(captured.get("digest")))
    check("mutation_changed_state",
          bool(mutated.get("digest")) and mutated["digest"] != captured.get("digest"))
    check("restored_digest_matches_capture",
          bool(restored.get("digest")) and restored["digest"] == captured.get("digest"))
    check("restored_counter_matches_capture",
          restored.get("counter") == captured.get("counter"))
    check("same_process_resumed",
          bool(restored.get("pid")) and restored["pid"] == captured.get("pid"))
    check("open_fd_preserved", restored.get("fd_open") is True)
    check("migration_completed", evidence.get("migration_status") == "completed")
    check("state_file_nonempty", int(evidence.get("state_file_bytes") or 0) > 0)
    evidence["checks"] = checks
    evidence["result"] = "PASS" if all(checks.values()) else "FAIL"
    return evidence


class QmpClient:
    """Minimal QMP client over a connected socket."""

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.buffer = b""
        greeting = self._read_message()
        if "QMP" not in greeting:
            raise ExecutionStateError(f"missing QMP greeting: {greeting!r}")
        self.execute("qmp_capabilities")

    def _read_message(self) -> dict:
        while b"\n" not in self.buffer:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ExecutionStateError("QMP connection closed")
            self.buffer += chunk
        line, self.buffer = self.buffer.split(b"\n", 1)
        return json.loads(line.decode("utf-8"))

    def execute(self, command: str, arguments: dict | None = None) -> dict:
        quiet = command.startswith("query-")
        started = time.monotonic()
        if not quiet:
            cow.log(f"QMP -> {command} {arguments or ''}".rstrip())
        payload = {"execute": command}
        if arguments:
            payload["arguments"] = arguments
        self.sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        while True:
            message = self._read_message()
            if "return" in message:
                if not quiet:
                    cow.log(f"QMP <- {command} ok "
                            f"({time.monotonic() - started:.1f}s) "
                            f"{str(message['return'])[:120]}")
                return message["return"]
            if "error" in message:
                raise ExecutionStateError(f"QMP {command} failed: {message['error']}")
            # Asynchronous events are skipped while awaiting the reply.

    def migrate_to_file(self, guest_path: str, timeout: float = 300) -> str:
        self.execute("stop")
        self.execute("migrate", {"uri": f"exec:cat > {guest_path}"})
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status = self.execute("query-migrate").get("status")
            if status == "completed":
                return status
            if status in ("failed", "cancelled"):
                raise ExecutionStateError(f"migration {status}")
            time.sleep(0.5)
        raise ExecutionStateError("migration timed out")


def command_for(docker, image, runtime, disk_dir, name, qmp_port,
                incoming: bool = False, accel: str = "tcg,thread=multi"):
    argv = [str(docker), "run", "--rm", "-i", "--name", name,
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--read-only",
            "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=32m",
            "--tmpfs", "/mc/stage:rw,nosuid,nodev,noexec,size=2g",
            "--memory", "3584m", "--cpus", "4",
            "-p", f"127.0.0.1:{qmp_port}:4444",
            "-v", f"{runtime.resolve()}:/mc/runtime:ro",
            "-v", f"{disk_dir.resolve()}:/mc/disk:rw"]
    if accel.startswith("kvm"):
        argv += ["--device", "/dev/kvm"]
    argv += [image,
            "-accel", accel, "-machine", "q35", "-cpu", "max", "-smp", "1",
            "-m", f"{MEMORY_MB}M",
            "-display", "none", "-monitor", "none", "-no-reboot", "-nic", "none",
            "-qmp", "tcp:0.0.0.0:4444,server,nowait",
            "-serial", "file:/mc/disk/guest-console.log",
            "-chardev", "stdio,id=agentbridge,signal=off",
            "-device", "virtio-serial-pci,id=agentserial",
            "-device",
            "virtserialport,bus=agentserial.0,chardev=agentbridge,name=mc.agent.bridge",
            "-kernel", "/mc/runtime/vmlinuz",
            "-initrd", "/mc/runtime/initramfs.cpio.gz",
            "-append", "console=ttyS0 rdinit=/sbin/mc-qemu-checkpoint-init panic=-1",
            "-drive", "file=/mc/disk/workspace.img,format=raw,if=virtio,cache=writeback"]
    if incoming:
        argv += ["-incoming", "exec:cat /mc/disk/execution-state.bin"]
    return argv


# --- BA08 native Windows QEMU backend -------------------------------
# BA07B_BACKEND=windows-whpx | windows-tcg selects native QEMU;
# default remains docker-tcg. Native never invokes Docker and never
# silently falls back: missing QEMU/runtime raises BLOCKED-named error.
def backend_name() -> str:
    return os.environ.get("BA07B_BACKEND", "docker-tcg")


def discover_qemu() -> Path:
    configured = os.environ.get("BA07B_QEMU")
    candidates = [configured] if configured else []
    candidates += [r"C:\Program Files\qemu\qemu-system-x86_64.exe",
                   shutil.which("qemu-system-x86_64")]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return Path(candidate)
    raise ExecutionStateError(
        "BLOCKED BA08A: native QEMU not found; set BA07B_QEMU")


def discover_runtime() -> Path:
    configured = os.environ.get("BA07B_RUNTIME_DIR")
    candidates = [Path(configured)] if configured else []
    reports = base.repo_root() / "runtime/reports/bastion_checkpoint_smoke"
    if reports.exists():
        candidates += sorted(
            (d / "runtime" for d in reports.iterdir() if d.is_dir()),
            key=lambda d: d.parent.name, reverse=True)
    candidates.append(base.repo_root() / "runtime/bastion-checkpoint-runtime")
    for candidate in candidates:
        if (candidate / "vmlinuz").exists() and \
                (candidate / "initramfs.cpio.gz").exists():
            return candidate
    raise ExecutionStateError(
        "BLOCKED BA08A: checkpoint guest runtime not found; "
        "set BA07B_RUNTIME_DIR to a prepared runtime directory")


def native_command_for(qemu, runtime, disk_dir, qmp_port,
                       backend="windows-whpx", incoming=False):
    if backend == "windows-whpx":
        accel_args = ["-accel", "whpx", "-machine",
                      "q35,kernel-irqchip=off", "-cpu",
                      os.environ.get("BA07B_CPU", "qemu64")]
    elif backend == "windows-tcg":
        accel_args = ["-accel", "tcg,thread=multi", "-machine", "q35",
                      "-cpu", "max"]
    else:
        raise ExecutionStateError(f"unknown native backend {backend}")
    disk = Path(disk_dir) / "workspace.img"
    argv = [str(qemu), *accel_args, "-smp", "1", "-m", f"{MEMORY_MB}M",
            "-display", "none", "-monitor", "none", "-no-reboot",
            "-nic", "none",
            "-qmp", f"tcp:127.0.0.1:{qmp_port},server,nowait",
            "-serial", f"file:{Path(disk_dir) / 'guest-console.log'}",
            "-chardev", "stdio,id=agentbridge,signal=off",
            "-device", "virtio-serial-pci,id=agentserial",
            "-device",
            "virtserialport,bus=agentserial.0,chardev=agentbridge,"
            "name=mc.agent.bridge",
            "-kernel", str(Path(runtime) / "vmlinuz"),
            "-initrd", str(Path(runtime) / "initramfs.cpio.gz"),
            "-append",
            "console=ttyS0 rdinit=/sbin/mc-qemu-checkpoint-init panic=-1",
            "-drive",
            f"file={disk},format=raw,if=virtio,cache=writeback"]
    if incoming:
        state = Path(disk_dir) / "execution-state.bin"
        argv += ["-incoming", f"file:{state}"]
    cow.log(f"BA08 native command: {' '.join(argv)}")
    return argv


def win_to_wsl(path) -> str:
    """C:\\Users\\x -> /mnt/c/Users/x ; POSIX paths unchanged."""
    text = str(path).replace("\\", "/")
    match = re.match(r"^([A-Za-z]):/(.*)$", text)
    if match:
        return f"/mnt/{match.group(1).lower()}/{match.group(2)}"
    return text


def wsl_command_for(runtime, disk_dir, qmp_port, incoming=False):
    """BA10 wsl-kvm: QEMU inside WSL2 with KVM, launched via wsl.exe.

    No Docker, no TCG fallback. Paths converted to /mnt form.
    QMP on 127.0.0.1 (WSL2 localhost forwarding). Migration and
    dump targets are the same files via converted paths.
    """
    if os.name != "nt":
        # Already inside WSL: launch QEMU directly, native paths.
        disk = str(Path(disk_dir) / "workspace.img")
        argv = ["qemu-system-x86_64",
                "-accel", "kvm", "-machine", "q35", "-cpu", "host",
                "-smp", "1", "-m", f"{MEMORY_MB}M",
                "-display", "none", "-monitor", "none", "-no-reboot",
                "-nic", "none",
                "-qmp", f"tcp:127.0.0.1:{qmp_port},server,nowait",
                "-serial", f"file:{Path(disk_dir) / 'guest-console.log'}",
                "-chardev", "stdio,id=agentbridge,signal=off",
                "-device", "virtio-serial-pci,id=agentserial",
                "-device",
                "virtserialport,bus=agentserial.0,chardev=agentbridge,"
                "name=mc.agent.bridge",
                "-kernel", str(Path(runtime) / "vmlinuz"),
                "-initrd", str(Path(runtime) / "initramfs.cpio.gz"),
                "-append",
                "console=ttyS0 rdinit=/sbin/mc-qemu-checkpoint-init panic=-1",
                "-drive", f"file={disk},format=raw,if=virtio,cache=writeback"]
        if incoming:
            argv += ["-incoming",
                     f"file:{Path(disk_dir) / 'execution-state.bin'}"]
        cow.log(f"BA10 wsl-kvm direct command: {' '.join(argv)}")
        return argv
    distro = os.environ.get("BA07B_WSL_DISTRO", "Ubuntu")
    # /dev/kvm is root-only on this host (unprivileged EACCES,
    # BA10 evidence); default to root, overridable explicitly.
    user = os.environ.get("BA07B_WSL_USER", "root")
    disk = win_to_wsl(Path(disk_dir) / "workspace.img")
    argv = ["wsl.exe", "-d", distro, "-u", user, "--exec",
            "qemu-system-x86_64",
            "-accel", "kvm", "-machine", "q35", "-cpu", "host",
            "-smp", "1", "-m", f"{MEMORY_MB}M",
            "-display", "none", "-monitor", "none", "-no-reboot",
            "-nic", "none",
            "-qmp", f"tcp:127.0.0.1:{qmp_port},server,nowait",
            "-serial",
            f"file:{win_to_wsl(Path(disk_dir) / 'guest-console.log')}",
            "-chardev", "stdio,id=agentbridge,signal=off",
            "-device", "virtio-serial-pci,id=agentserial",
            "-device",
            "virtserialport,bus=agentserial.0,chardev=agentbridge,"
            "name=mc.agent.bridge",
            "-kernel", win_to_wsl(Path(runtime) / "vmlinuz"),
            "-initrd", win_to_wsl(Path(runtime) / "initramfs.cpio.gz"),
            "-append",
            "console=ttyS0 rdinit=/sbin/mc-qemu-checkpoint-init panic=-1",
            "-drive", f"file={disk},format=raw,if=virtio,cache=writeback"]
    if incoming:
        state = win_to_wsl(Path(disk_dir) / "execution-state.bin")
        argv += ["-incoming", f"file:{state}"]
    cow.log(f"BA10 wsl-kvm command: {' '.join(argv)}")
    return argv


class GuestProcess:
    """Docker-carried QEMU with fixture protocol over stdio bridge."""

    def __init__(self, argv):
        self.proc = subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1)
        self.lines: list[str] = []
        self._lock = threading.Lock()
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self):
        for line in self.proc.stdout:
            line = line.rstrip("\n")
            cow.log(f"guest: {line[:200]}")
            with self._lock:
                self.lines.append(line)

    def wait_state(self, label: str, timeout: float = 300) -> dict:
        deadline = time.monotonic() + timeout
        heartbeat = time.monotonic() + 15
        seen = 0
        while time.monotonic() < deadline:
            with self._lock:
                lines = list(self.lines)
            for line in lines[seen:]:
                parsed = parse_fixture_line(line)
                if parsed and parsed["label"] == label:
                    return parsed
            seen = len(lines)
            if self.proc.poll() is not None:
                raise ExecutionStateError(
                    f"guest exited rc={self.proc.returncode}; lines={lines[-10:]}")
            if time.monotonic() > heartbeat:
                heartbeat = time.monotonic() + 15
                cow.log(f"still waiting for {label} "
                        f"({deadline - time.monotonic():.0f}s left, "
                        f"{len(lines)} guest lines so far)")
            time.sleep(0.2)
        with self._lock:
            tail = list(self.lines[-10:])
        raise ExecutionStateError(
            f"timed out waiting for {label}; last guest lines={tail}")

    def send(self, command: str) -> None:
        cow.log(f"host -> guest: {command}")
        self.proc.stdin.write(command + "\n")
        self.proc.stdin.flush()

    def terminate(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _connect_qmp(port: int, timeout: float = 120) -> QmpClient:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            sock = socket.create_connection(("127.0.0.1", port), timeout=10)
            sock.settimeout(600)  # migration/dump replies are slow under TCG
            return QmpClient(sock)
        except (OSError, ExecutionStateError) as exc:
            last = exc
            time.sleep(1)
    raise ExecutionStateError(f"QMP connect failed: {last}")


def qualify(*, report_root) -> dict:
    root = Path(report_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    run_dir = root / time.strftime("%Y%m%dT%H%M%S")
    runtime, disk_dir, context = [run_dir / n for n in ("runtime", "disk", "build")]
    for directory in (runtime, disk_dir, context):
        directory.mkdir(parents=True)
    token = uuid.uuid4().hex[:8]
    builder = f"ba07b1-checkpoint-guest:{token}"
    image = "main-computer-qemu-agent-bastion:runtime"
    evidence: dict = {"schema": SCHEMA, "stage": "BA07B1",
                      "evidence_class": "docker-tcg qemu migration stream",
                      "memory_mb": MEMORY_MB, "result": "FAIL"}
    docker = None
    guests: list[GuestProcess] = []
    try:
        docker = base.command_path(None, ("docker.exe", "docker"))
        source = base.repo_root() / "docker/qemu-python-smoke"
        for filename in ("Dockerfile.bastion-checkpoint-guest",
                         "build_guest_runtime.sh",
                         "bastion_checkpoint_init.sh",
                         "bastion_checkpoint_fixture.c"):
            shutil.copyfile(source / filename, context / filename)
        for filename in ("build_guest_runtime.sh", "bastion_checkpoint_init.sh"):
            path = context / filename
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
        major_minor = f"{sys.version_info.major}.{sys.version_info.minor}"
        cow.log("BA07B1 building checkpoint guest (reused bastion construction)")
        cow.command(docker, "build", "-f",
                    context / "Dockerfile.bastion-checkpoint-guest",
                    "--build-arg", f"PYTHON_MAJOR_MINOR={major_minor}",
                    "-t", builder, context, timeout=900)
        cow.command(docker, "run", "--rm", "--network", "none",
                    "-v", f"{runtime}:/out", builder, timeout=900)
        cow.command(docker, "build", "-f", source / "Dockerfile.qemu-runtime",
                    "-t", image, source, timeout=900)
        image_id = cow.command(docker, "image", "inspect", image,
                               "--format", "{{.Id}}")
        evidence["qemu_image_id"] = image_id
        disk = disk_dir / "workspace.img"
        with disk.open("xb") as handle:
            handle.truncate(512 * 1024 * 1024)

        # Capture: boot, observe volatile state, migrate to state file.
        qmp_port = _free_port()
        guest = GuestProcess(command_for(
            docker, image_id, runtime, disk_dir, f"ba07b1-capture-{token}",
            qmp_port))
        guests.append(guest)
        captured = guest.wait_state("READY")
        evidence["captured"] = captured
        cow.log(f"BA07B1 captured fixture state digest={captured['digest']}")
        qmp = _connect_qmp(qmp_port)
        evidence["migration_status"] = qmp.migrate_to_file(
            "/mc/disk/execution-state.bin")
        qmp.execute("cont")
        # Corrupt volatile state in the still-running guest.
        guest.send("MUTATE")
        mutated = guest.wait_state("MUTATED")
        evidence["mutated"] = mutated
        cow.log(f"BA07B1 mutated volatile state digest={mutated['digest']}")
        qmp.execute("quit")
        guest.terminate()
        state_file = disk_dir / "execution-state.bin"
        evidence["state_file_bytes"] = state_file.stat().st_size
        evidence["state_file"] = str(state_file)

        # Restore into a fresh QEMU instance from the state file.
        qmp_port = _free_port()
        guest = GuestProcess(command_for(
            docker, image_id, runtime, disk_dir, f"ba07b1-restore-{token}",
            qmp_port, incoming=True))
        guests.append(guest)
        qmp = _connect_qmp(qmp_port)
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            status = qmp.execute("query-status")
            if status.get("status") in ("paused", "prelaunch", "running"):
                break
            time.sleep(0.5)
        qmp.execute("cont")
        guest.send("DIGEST")
        restored = guest.wait_state("STATE")
        evidence["restored"] = restored
        cow.log(f"BA07B1 restored fixture state digest={restored['digest']}")
        qmp.execute("quit")
        guest.terminate()
    except BaseException as exc:
        evidence["error"] = f"{type(exc).__name__}: {exc}"
        validate_evidence(evidence)
        raise
    finally:
        for guest in guests:
            guest.terminate()
        if docker:
            for argv in ((docker, "image", "rm", builder),):
                try:
                    cow.command(*argv, timeout=30)
                except (ValueError, OSError, subprocess.SubprocessError):
                    pass
    return validate_evidence(evidence)


# --- BA07B3: QEMU memory extraction into the BA07B2 COW store ---

import struct as _struct


def parse_elf_load_segments(data: bytes) -> list[dict]:
    """Parse ELF64 program headers; return PT_LOAD segments.

    Each segment: physical address (p_paddr), file offset, file size,
    memory size. Raises ExecutionStateError on malformed input.
    """
    if len(data) < 64 or data[:4] != b"\x7fELF":
        raise ExecutionStateError("not an ELF file")
    if data[4] != 2:
        raise ExecutionStateError("expected ELF64 guest memory dump")
    endian = "<" if data[5] == 1 else ">"
    e_phoff = _struct.unpack_from(endian + "Q", data, 32)[0]
    e_phentsize = _struct.unpack_from(endian + "H", data, 54)[0]
    e_phnum = _struct.unpack_from(endian + "H", data, 56)[0]
    segments = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if off + 56 > len(data):
            raise ExecutionStateError("truncated ELF program header")
        p_type, _flags = _struct.unpack_from(endian + "II", data, off)
        p_offset, _vaddr, p_paddr, p_filesz, p_memsz = _struct.unpack_from(
            endian + "QQQQQ", data, off + 8)
        if p_type == 1:  # PT_LOAD
            segments.append({"paddr": p_paddr, "offset": p_offset,
                             "filesz": p_filesz, "memsz": p_memsz})
    if not segments:
        raise ExecutionStateError("no PT_LOAD segments in guest memory dump")
    return sorted(segments, key=lambda s: s["paddr"])


def reconstruct_ram_image(data: bytes, total_bytes: int) -> bytes:
    """Place PT_LOAD segment contents at their physical addresses.

    Gaps and memsz>filesz tails are zero, matching guest RAM semantics
    for regions QEMU did not dump.
    """
    image = bytearray(total_bytes)
    for seg in parse_elf_load_segments(data):
        start = seg["paddr"]
        if start >= total_bytes:
            continue  # device/MMIO region above guest RAM, not memory
        end = min(start + seg["filesz"], total_bytes)
        chunk = data[seg["offset"]:seg["offset"] + (end - start)]
        if len(chunk) != end - start:
            raise ExecutionStateError("truncated ELF segment data")
        image[start:end] = chunk
    return bytes(image)


def validate_memory_cow_evidence(evidence: dict) -> dict:
    checks = {}
    first = evidence.get("first_capture") or {}
    second = evidence.get("second_capture") or {}
    checks["first_capture_stored"] = int(first.get("new_blocks_written") or 0) > 0
    checks["second_capture_deduplicated"] = (
        int(second.get("new_blocks_written") or 0)
        < int(first.get("new_blocks_written") or 0))
    checks["mutation_visible_in_memory"] = (
        bool(first.get("image_sha256"))
        and first["image_sha256"] != second.get("image_sha256"))
    checks["restore_exact"] = evidence.get("restore_exact") is True
    checks["ram_size_matches"] = (
        int(evidence.get("ram_bytes") or 0) == MEMORY_MB * 1024 * 1024)
    evidence["checks"] = checks
    evidence["result"] = "PASS" if all(checks.values()) else "FAIL"
    return evidence


def qualify_memory_cow(*, report_root) -> dict:
    """BA07B3 live: dump guest RAM, COW-store it, mutate, dump again.

    Proves lossless extraction, stable physical addressing, COW
    deduplication of unchanged memory, and exact reconstruction.
    Injecting COW memory back into a restoring guest is not claimed.
    """
    import hashlib as _hashlib
    from .bastion_memory_cow import MemoryCowStore

    root = Path(report_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    run_dir = root / (time.strftime("%Y%m%dT%H%M%S") + "-memory-cow")
    runtime, disk_dir, context = [run_dir / n for n in ("runtime", "disk", "build")]
    for directory in (runtime, disk_dir, context):
        directory.mkdir(parents=True)
    token = uuid.uuid4().hex[:8]
    builder = f"ba07b3-checkpoint-guest:{token}"
    image = "main-computer-qemu-agent-bastion:runtime"
    evidence: dict = {"schema": SCHEMA, "stage": "BA07B3",
                      "evidence_class": "docker-tcg qemu dump-guest-memory + COW store",
                      "ram_bytes": MEMORY_MB * 1024 * 1024, "result": "FAIL"}
    docker = None
    guests: list[GuestProcess] = []
    try:
        docker = base.command_path(None, ("docker.exe", "docker"))
        source = base.repo_root() / "docker/qemu-python-smoke"
        for filename in ("Dockerfile.bastion-checkpoint-guest",
                         "build_guest_runtime.sh",
                         "bastion_checkpoint_init.sh",
                         "bastion_checkpoint_fixture.c"):
            shutil.copyfile(source / filename, context / filename)
        for filename in ("build_guest_runtime.sh", "bastion_checkpoint_init.sh"):
            path = context / filename
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
        major_minor = f"{sys.version_info.major}.{sys.version_info.minor}"
        cow.log("BA07B3 building checkpoint guest")
        cow.command(docker, "build", "-f",
                    context / "Dockerfile.bastion-checkpoint-guest",
                    "--build-arg", f"PYTHON_MAJOR_MINOR={major_minor}",
                    "-t", builder, context, timeout=900)
        cow.command(docker, "run", "--rm", "--network", "none",
                    "-v", f"{runtime}:/out", builder, timeout=900)
        cow.command(docker, "build", "-f", source / "Dockerfile.qemu-runtime",
                    "-t", image, source, timeout=900)
        image_id = cow.command(docker, "image", "inspect", image,
                               "--format", "{{.Id}}")
        disk = disk_dir / "workspace.img"
        with disk.open("xb") as handle:
            handle.truncate(512 * 1024 * 1024)
        store = MemoryCowStore(run_dir / "memory-cow", compress=True)
        qmp_port = _free_port()
        guest = GuestProcess(command_for(
            docker, image_id, runtime, disk_dir, f"ba07b3-{token}", qmp_port))
        guests.append(guest)
        evidence["captured"] = guest.wait_state("READY")
        qmp = _connect_qmp(qmp_port)

        def capture(checkpoint_id, parent):
            qmp.execute("stop")
            dump_name = f"guest-memory-{checkpoint_id}.elf"
            qmp.execute("dump-guest-memory",
                        {"paging": False, "protocol": f"file:/mc/disk/{dump_name}"})
            qmp.execute("cont")
            data = (disk_dir / dump_name).read_bytes()
            ram = reconstruct_ram_image(data, MEMORY_MB * 1024 * 1024)
            before = sum(p.stat().st_size
                         for p in store.blocks_dir.iterdir()) \
                if store.blocks_dir.exists() else 0
            manifest = store.create_checkpoint(checkpoint_id, ram, parent)
            after = sum(p.stat().st_size for p in store.blocks_dir.iterdir())
            cow.log(f"BA07B3 {checkpoint_id} dump={len(data)} "
                    f"new_blocks={manifest.new_blocks_written} "
                    f"dirty_raw={manifest.new_blocks_written * store.block_size} "
                    f"dirty_stored={after - before}")
            return {
                "dump_bytes": len(data),
                "image_sha256": _hashlib.sha256(ram).hexdigest(),
                "new_blocks_written": manifest.new_blocks_written,
                "total_blocks": len(manifest.blocks),
                "dirty_raw_bytes": manifest.new_blocks_written * store.block_size,
                "dirty_stored_bytes": after - before,
            }, ram

        first, first_ram = capture("C0", None)
        evidence["first_capture"] = first
        guest.send("MUTATE")
        evidence["mutated"] = guest.wait_state("MUTATED")
        second, second_ram = capture("C1", "C0")
        evidence["second_capture"] = second
        evidence["restore_exact"] = (
            store.restore("C0") == first_ram
            and store.restore("C1") == second_ram)
        evidence["stored_blocks"] = store.stored_block_count()
        evidence["stored_bytes"] = sum(
            p.stat().st_size for p in store.blocks_dir.iterdir())
        qmp.execute("quit")
        guest.terminate()
    except BaseException as exc:
        evidence["error"] = f"{type(exc).__name__}: {exc}"
        validate_memory_cow_evidence(evidence)
        raise
    finally:
        for guest in guests:
            guest.terminate()
        if docker:
            try:
                cow.command(docker, "image", "rm", builder, timeout=30)
            except (ValueError, OSError, subprocess.SubprocessError):
                pass
    return validate_memory_cow_evidence(evidence)


# --- Memory compression measurement over a captured RAM image ---

def compression_report(image: bytes, block_size: int = 1024 * 1024) -> dict:
    """Measure per-block compressibility of a RAM image.

    Reports whole-image and per-block totals for zlib and lzma, plus
    zero-block and unique-block counts, so storage cost after COW
    deduplication and after compression are separate numbers.
    """
    import hashlib as _hashlib
    import lzma as _lzma
    import zlib as _zlib

    blocks = [image[i:i + block_size]
              for i in range(0, len(image), block_size)]
    unique: dict[str, bytes] = {}
    zero_blocks = 0
    for block in blocks:
        if not any(block):
            zero_blocks += 1
        unique.setdefault(_hashlib.sha256(block).hexdigest(), block)
    unique_bytes = sum(len(b) for b in unique.values())

    def totals(compress):
        per_block = sum(len(compress(b)) for b in unique.values())
        return per_block

    zlib_unique = totals(lambda b: _zlib.compress(b, 6))
    lzma_unique = totals(lambda b: _lzma.compress(b, preset=6))
    return {
        "image_bytes": len(image),
        "block_size": block_size,
        "blocks": len(blocks),
        "zero_blocks": zero_blocks,
        "unique_blocks": len(unique),
        "unique_bytes": unique_bytes,
        "zlib_unique_bytes": zlib_unique,
        "lzma_unique_bytes": lzma_unique,
        "cow_ratio": round(unique_bytes / len(image), 4) if image else 0,
        "zlib_ratio_of_unique": round(zlib_unique / unique_bytes, 4)
        if unique_bytes else 0,
        "lzma_ratio_of_unique": round(lzma_unique / unique_bytes, 4)
        if unique_bytes else 0,
        "lzma_ratio_of_image": round(lzma_unique / len(image), 4)
        if image else 0,
    }


def validate_unified_evidence(evidence: dict) -> dict:
    checks = {}
    checks["manifest_published"] = bool(evidence.get("manifest_sha256"))
    checks["mutation_changed_state"] = (
        (evidence.get("captured") or {}).get("digest")
        != (evidence.get("mutated") or {}).get("digest"))
    checks["rollback_exact"] = (
        (evidence.get("restored") or {}).get("digest")
        == (evidence.get("captured") or {}).get("digest")
        and (evidence.get("restored") or {}).get("pid")
        == (evidence.get("captured") or {}).get("pid"))
    checks["components_verified"] = evidence.get("components_verified") is True
    checks["mismatch_rejected"] = evidence.get("mismatch_rejected") is True
    checks["memory_in_cow"] = int(evidence.get("memory_new_blocks") or 0) > 0
    checks["finding_survives_rollback"] = \
        evidence.get("finding_survives_rollback") is True
    checks["duplicate_external_prevented"] = \
        evidence.get("duplicate_external_prevented") is True
    checks["close_out_verified"] = evidence.get("close_out_verified") is True
    evidence["checks"] = checks
    evidence["result"] = "PASS" if all(checks.values()) else "FAIL"
    return evidence


def qualify_unified(*, report_root) -> dict:
    """BA07B4 live: one boundary, three components, one manifest.

    Stops the guest, dumps RAM into the compressed COW store,
    captures CPU/device execution state, hashes the workspace disk
    as the filesystem component, publishes the unified manifest,
    mutates the guest, then rolls back and verifies every
    component against the manifest. A deliberately mismatched
    component must be rejected.
    """
    import hashlib as _hashlib
    from .bastion_checkpoint import (UnifiedCheckpointError,
                                     UnifiedCheckpointStore, UnifiedManifest)
    from .bastion_ledger import ExternalLedger
    from .bastion_memory_cow import MemoryCowStore

    root = Path(report_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    run_dir = root / (time.strftime("%Y%m%dT%H%M%S") + "-unified")
    runtime, disk_dir, context = [run_dir / n for n in ("runtime", "disk", "build")]
    for directory in (runtime, disk_dir, context):
        directory.mkdir(parents=True)
    token = uuid.uuid4().hex[:8]
    builder = f"ba07b4-checkpoint-guest:{token}"
    image = "main-computer-qemu-agent-bastion:runtime"
    evidence: dict = {"schema": SCHEMA, "stage": "BA07B4",
                      "evidence_class": "docker-tcg qemu unified checkpoint",
                      "result": "FAIL"}
    docker = None
    guests: list[GuestProcess] = []
    backend = backend_name()
    evidence["backend"] = backend
    native = backend.startswith("windows-") or backend == "wsl-kvm"
    qemu = None
    try:
        if native:
            qemu = None if backend == "wsl-kvm" else discover_qemu()
            runtime = discover_runtime()
            if backend == "wsl-kvm" and os.name != "nt":
                staged = run_dir / "runtime"
                staged.mkdir(parents=True, exist_ok=True)
                for name in ("vmlinuz", "initramfs.cpio.gz"):
                    shutil.copyfile(runtime / name, staged / name)
                runtime = staged
                cow.log(f"BA10G staged runtime native: {runtime}")
            image_id = f"native:{qemu or 'wsl-kvm'}"
            evidence["evidence_class"] = f"{backend} qemu unified checkpoint"
            cow.log(f"BA08 backend={backend} qemu={qemu} runtime={runtime}")
        else:
            docker = base.command_path(None, ("docker.exe", "docker"))
            source = base.repo_root() / "docker/qemu-python-smoke"
            for filename in ("Dockerfile.bastion-checkpoint-guest",
                             "build_guest_runtime.sh",
                             "bastion_checkpoint_init.sh",
                             "bastion_checkpoint_fixture.c"):
                shutil.copyfile(source / filename, context / filename)
            for filename in ("build_guest_runtime.sh", "bastion_checkpoint_init.sh"):
                path = context / filename
                path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
            major_minor = f"{sys.version_info.major}.{sys.version_info.minor}"
            cow.log("BA07B4 building checkpoint guest")
            cow.command(docker, "build", "-f",
                        context / "Dockerfile.bastion-checkpoint-guest",
                        "--build-arg", f"PYTHON_MAJOR_MINOR={major_minor}",
                        "-t", builder, context, timeout=900)
            cow.command(docker, "run", "--rm", "--network", "none",
                        "-v", f"{runtime}:/out", builder, timeout=900)
            cow.command(docker, "build", "-f", source / "Dockerfile.qemu-runtime",
                        "-t", image, source, timeout=900)
            image_id = cow.command(docker, "image", "inspect", image,
                                   "--format", "{{.Id}}")
        disk = disk_dir / "workspace.img"
        with disk.open("xb") as handle:
            handle.truncate(512 * 1024 * 1024)
        store = MemoryCowStore(run_dir / "memory-cow", compress=True)
        unified = UnifiedCheckpointStore(run_dir)
        qmp_port = _free_port()
        accel = ("whpx" if backend == "windows-whpx" else
                 "kvm" if backend == "wsl-kvm" else
                 os.environ.get("BA07B_ACCEL", "tcg,thread=multi"))
        evidence["accel"] = accel
        cow.log(f"BA07B4 backend={backend} accelerator={accel}")
        guest = GuestProcess(
            wsl_command_for(runtime, disk_dir, qmp_port)
            if backend == "wsl-kvm" else
            native_command_for(qemu, runtime, disk_dir, qmp_port,
                               backend=backend)
            if native else
            command_for(docker, image_id, runtime, disk_dir,
                        f"ba07b4-{token}", qmp_port, accel=accel))
        guests.append(guest)
        cow.log("BA07B4 waiting for fixture READY")
        evidence["captured"] = guest.wait_state("READY")
        cow.log("BA07B4 fixture ready, stopping guest")
        qmp = _connect_qmp(qmp_port)
        # One consistent boundary: guest stopped for all components.
        qmp.execute("stop")
        cow.log("BA07B4 dumping guest memory")
        dump_target = (win_to_wsl(disk_dir / "guest-memory-U1.elf")
                       if backend == "wsl-kvm" else
                       str(disk_dir / "guest-memory-U1.elf")
                       if native else "/mc/stage/guest-memory-U1.elf")
        state_target = (win_to_wsl(disk_dir / "execution-state.bin")
                        if backend == "wsl-kvm" else
                        str(disk_dir / "execution-state.bin")
                        if native else "/mc/stage/execution-state.bin")
        phases = {}
        _t = time.monotonic()
        qmp.execute("dump-guest-memory",
                    {"paging": False, "protocol": f"file:{dump_target}"})
        phases["memory_capture_seconds"] = round(time.monotonic() - _t, 2)
        cow.log("BA07B4 capturing execution state")
        _t = time.monotonic()
        qmp.execute("migrate",
                    {"uri": f"file:{state_target}" if native else
                     "exec:cat > /mc/stage/execution-state.bin"})
        deadline = time.monotonic() + 600
        while True:
            status = qmp.execute("query-migrate")
            if status.get("status") == "completed":
                break
            if status.get("status") in ("failed", "cancelled") \
                    or time.monotonic() > deadline:
                raise ExecutionStateError(f"migration {status}")
            time.sleep(0.5)
        phases["execution_capture_seconds"] = round(
            time.monotonic() - _t, 2)
        evidence["phases"] = phases
        qmp.execute("cont")
        if native:
            for local in (disk_dir / "guest-memory-U1.elf",
                          disk_dir / "execution-state.bin"):
                cow.log(f"BA08 captured {local.name} "
                        f"bytes={local.stat().st_size}")
        cow.log("BA07B4 streaming staged dump/state out of container")
        for staged, local in (() if native else (
                ("/mc/stage/guest-memory-U1.elf",
                 disk_dir / "guest-memory-U1.elf"),
                ("/mc/stage/execution-state.bin",
                 disk_dir / "execution-state.bin"))):
            # docker cp cannot see tmpfs contents; stream via exec.
            with local.open("wb") as handle:
                proc = subprocess.run(
                    [str(docker), "exec", f"ba07b4-{token}",
                     "cat", staged],
                    stdout=handle, stderr=subprocess.PIPE, timeout=300)
            if proc.returncode != 0:
                raise ExecutionStateError(
                    f"streaming {staged} failed: "
                    f"{proc.stderr.decode(errors='replace')[:300]}")
            cow.log(f"BA07B4 streamed {staged} "
                    f"bytes={local.stat().st_size}")
        ram = reconstruct_ram_image(
            (disk_dir / "guest-memory-U1.elf").read_bytes(),
            MEMORY_MB * 1024 * 1024)
        memory_manifest = store.create_checkpoint("U1-memory", ram)
        execution_sha = _hashlib.sha256(
            (disk_dir / "execution-state.bin").read_bytes()).hexdigest()
        filesystem_sha = _hashlib.sha256(disk.read_bytes()).hexdigest()
        machine_sha = _hashlib.sha256(
            f"q35 {backend} {accel} smp1 mem{MEMORY_MB} image={image_id}".encode()
        ).hexdigest()
        manifest = unified.publish(UnifiedManifest(
            checkpoint_id="U1", parent_checkpoint_id=None,
            machine_configuration_sha256=machine_sha,
            filesystem_checkpoint_id="workspace-disk",
            filesystem_state_sha256=filesystem_sha,
            memory_checkpoint_id="U1-memory",
            memory_manifest_sha256=memory_manifest.manifest_sha256,
            execution_state_sha256=execution_sha,
            includes_cpu=True, includes_devices=True,
            ledger_observed_sequence=0))
        evidence["manifest_sha256"] = manifest.manifest_sha256
        evidence["memory_new_blocks"] = memory_manifest.new_blocks_written
        cow.log(f"BA07B4 unified manifest published "
                f"sha={manifest.manifest_sha256[:16]} "
                f"memory_blocks={memory_manifest.new_blocks_written}")
        guest.send("MUTATE")
        evidence["mutated"] = guest.wait_state("MUTATED")
        cow.log("BA07B4 mutated, recording external finding")
        # BA07B5: external finding + external operation, recorded
        # outside the checkpoint before rollback.
        ledger = ExternalLedger(run_dir / "external-ledger.jsonl")
        finding = ledger.record_finding(
            checkpoint_id="U1",
            finding="volatile state mutated after unified checkpoint",
            evidence_sha256=_hashlib.sha256(
                evidence["mutated"]["digest"].encode()).hexdigest())
        evidence["ledger_finding_sequence"] = finding["sequence"]
        external_calls = []
        first = ledger.execute_external(
            "ba07b5-settlement-1",
            lambda: external_calls.append(1) or "settled")
        evidence["external_executed"] = first["executed"]
        qmp.execute("quit")
        guest.terminate()
        # Rollback: verify components, reject mismatch, restore.
        unified.verify_components(
            "U1", machine_configuration_sha256=machine_sha,
            filesystem_state_sha256=filesystem_sha,
            memory_manifest_sha256=memory_manifest.manifest_sha256,
            execution_state_sha256=execution_sha)
        evidence["components_verified"] = True
        try:
            unified.verify_components(
                "U1", machine_configuration_sha256=machine_sha,
                filesystem_state_sha256=filesystem_sha,
                memory_manifest_sha256=_hashlib.sha256(b"wrong").hexdigest(),
                execution_state_sha256=execution_sha)
            evidence["mismatch_rejected"] = False
        except UnifiedCheckpointError:
            evidence["mismatch_rejected"] = True
        if store.restore("U1-memory") != ram:
            raise ExecutionStateError("memory COW restore mismatch")
        qmp_port = _free_port()
        restored = GuestProcess(
            wsl_command_for(runtime, disk_dir, qmp_port, incoming=True)
            if backend == "wsl-kvm" else
            native_command_for(qemu, runtime, disk_dir, qmp_port,
                               backend=backend, incoming=True)
            if native else
            command_for(docker, image_id, runtime, disk_dir,
                        f"ba07b4r-{token}", qmp_port,
                        incoming="exec:cat /mc/disk/execution-state.bin",
                        accel=accel))
        guests.append(restored)
        qmp = _connect_qmp(qmp_port)
        deadline = time.monotonic() + 300
        while True:
            status = qmp.execute("query-status")
            if status.get("status") in ("paused", "prelaunch", "running"):
                break
            if time.monotonic() > deadline:
                raise ExecutionStateError(f"restore status {status}")
            time.sleep(0.5)
        qmp.execute("cont")
        restored.send("DIGEST")
        evidence["restored"] = restored.wait_state("STATE")
        qmp.execute("quit")
        restored.terminate()
        cow.log(f"BA07B4 rollback restored "
                f"digest={evidence['restored']['digest']}")
        # Finding and settlement record survive rollback; the
        # external operation cannot execute a second time.
        findings = ledger.findings()
        evidence["finding_survives_rollback"] = (
            len(findings) == 1
            and findings[0]["sequence"]
            == evidence["ledger_finding_sequence"]
            and ledger.verify_chain())
        second = ledger.execute_external(
            "ba07b5-settlement-1",
            lambda: external_calls.append(2) or "settled")
        evidence["duplicate_external_prevented"] = (
            second["duplicate_prevented"] and external_calls == [1])
        close = store.close_out("U1-memory")
        evidence["close_out_verified"] = (
            close["verified_before"] and close["verified_after"])
        evidence["ledger_entries"] = len(ledger.entries())
        cow.log(f"BA07B5 finding survived rollback "
                f"sequence={evidence['ledger_finding_sequence']} "
                f"duplicate_prevented="
                f"{evidence['duplicate_external_prevented']}")
    except BaseException as exc:
        evidence["error"] = f"{type(exc).__name__}: {exc}"
        validate_unified_evidence(evidence)
        raise
    finally:
        for guest in guests:
            guest.terminate()
        if docker:
            try:
                cow.command(docker, "image", "rm", builder, timeout=30)
            except (ValueError, OSError, subprocess.SubprocessError):
                pass
    return validate_unified_evidence(evidence)


def qualify_bench(*, report_root) -> dict:
    """Work-phase CPU benchmark inside the guest, host-timed.

    Boots the fixture, sends BENCH (fixed 2e9-iteration loop),
    and measures wall time to BENCHED. Accelerator from
    BA07B_ACCEL env, default TCG. Boot time reported separately
    so work phase is not conflated with startup.
    """
    root = Path(report_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    run_dir = root / (time.strftime("%Y%m%dT%H%M%S") + "-bench")
    runtime, disk_dir, context = [run_dir / n for n in ("runtime", "disk", "build")]
    for directory in (runtime, disk_dir, context):
        directory.mkdir(parents=True)
    token = uuid.uuid4().hex[:8]
    builder = f"ba07b-bench-guest:{token}"
    image = "main-computer-qemu-agent-bastion:runtime"
    backend = backend_name()
    native = backend.startswith("windows-") or backend == "wsl-kvm"
    accel = ("whpx" if backend == "windows-whpx" else
                 "kvm" if backend == "wsl-kvm" else
             os.environ.get("BA07B_ACCEL", "tcg,thread=multi"))
    evidence: dict = {"schema": SCHEMA, "stage": "BA07B-BENCH",
                      "evidence_class": "guest work-phase CPU benchmark",
                      "backend": backend,
                      "accel": accel, "result": "FAIL"}
    docker = None
    guest = None
    qemu = None
    try:
        if native:
            qemu = None if backend == "wsl-kvm" else discover_qemu()
            runtime = discover_runtime()
            if backend == "wsl-kvm" and os.name != "nt":
                staged = run_dir / "runtime"
                staged.mkdir(parents=True, exist_ok=True)
                for name in ("vmlinuz", "initramfs.cpio.gz"):
                    shutil.copyfile(runtime / name, staged / name)
                runtime = staged
                cow.log(f"BA10G staged runtime native: {runtime}")
            image_id = f"native:{qemu or 'wsl-kvm'}"
            cow.log(f"BENCH backend={backend} qemu={qemu} runtime={runtime}")
            disk = disk_dir / "workspace.img"
            with disk.open("xb") as handle:
                handle.truncate(512 * 1024 * 1024)
            qmp_port = _free_port()
            boot_started = time.monotonic()
            guest = GuestProcess(
                wsl_command_for(runtime, disk_dir, qmp_port)
                if backend == "wsl-kvm" else
                native_command_for(qemu, runtime, disk_dir, qmp_port,
                                   backend=backend))
            evidence["captured"] = guest.wait_state("READY")
            evidence["boot_seconds"] = round(
                time.monotonic() - boot_started, 2)
            cow.log(f"BENCH boot_seconds={evidence['boot_seconds']} "
                    f"starting work phase")
            bench_started = time.monotonic()
            guest.send("BENCH")
            benched = guest.wait_state("BENCHED", timeout=1800)
            py_started = time.monotonic()
            guest.send("BENCHPY")
            pybenched = guest.wait_state("PYBENCHED", timeout=1800)
            evidence["python_bench_seconds"] = round(
                time.monotonic() - py_started, 2)
            evidence["python_iterations"] = pybenched["counter"]
            evidence["python_checksum"] = pybenched["digest"]
            if pybenched["counter"]:
                evidence["python_iterations_per_second"] = round(
                    pybenched["counter"] /
                    evidence["python_bench_seconds"])
            cow.log(f"BENCHPY accel={accel} "
                    f"work={evidence['python_bench_seconds']}s "
                    f"iters_per_sec="
                    f"{evidence.get('python_iterations_per_second')}")
            evidence["bench_seconds"] = round(
                py_started - bench_started, 2)
            evidence["iterations"] = benched["counter"]
            evidence["checksum"] = benched["digest"]
            evidence["iterations_per_second"] = round(
                benched["counter"] / evidence["bench_seconds"])
            evidence["result"] = "PASS"
            cow.log(f"BENCH accel={accel} boot={evidence['boot_seconds']}s "
                    f"work={evidence['bench_seconds']}s "
                    f"iters_per_sec={evidence['iterations_per_second']}")
            guest.send("QUIT")
            return evidence
        docker = base.command_path(None, ("docker.exe", "docker"))
        source = base.repo_root() / "docker/qemu-python-smoke"
        for filename in ("Dockerfile.bastion-checkpoint-guest",
                         "build_guest_runtime.sh",
                         "bastion_checkpoint_init.sh",
                         "bastion_checkpoint_fixture.c"):
            shutil.copyfile(source / filename, context / filename)
        for filename in ("build_guest_runtime.sh", "bastion_checkpoint_init.sh"):
            path = context / filename
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
        major_minor = f"{sys.version_info.major}.{sys.version_info.minor}"
        cow.log(f"BENCH building guest accel={accel}")
        cow.command(docker, "build", "-f",
                    context / "Dockerfile.bastion-checkpoint-guest",
                    "--build-arg", f"PYTHON_MAJOR_MINOR={major_minor}",
                    "-t", builder, context, timeout=900)
        cow.command(docker, "run", "--rm", "--network", "none",
                    "-v", f"{runtime}:/out", builder, timeout=900)
        cow.command(docker, "build", "-f", source / "Dockerfile.qemu-runtime",
                    "-t", image, source, timeout=900)
        image_id = cow.command(docker, "image", "inspect", image,
                               "--format", "{{.Id}}")
        disk = disk_dir / "workspace.img"
        with disk.open("xb") as handle:
            handle.truncate(512 * 1024 * 1024)
        qmp_port = _free_port()
        boot_started = time.monotonic()
        guest = GuestProcess(command_for(
            docker, image_id, runtime, disk_dir, f"ba07bbench-{token}",
            qmp_port, accel=accel))
        evidence["captured"] = guest.wait_state("READY")
        evidence["boot_seconds"] = round(time.monotonic() - boot_started, 2)
        cow.log(f"BENCH boot_seconds={evidence['boot_seconds']} "
                f"starting work phase")
        bench_started = time.monotonic()
        guest.send("BENCH")
        benched = guest.wait_state("BENCHED", timeout=1800)
        py_started = time.monotonic()
        guest.send("BENCHPY")
        pybenched = guest.wait_state("PYBENCHED", timeout=1800)
        evidence["python_bench_seconds"] = round(
            time.monotonic() - py_started, 2)
        evidence["python_iterations"] = pybenched["counter"]
        evidence["python_checksum"] = pybenched["digest"]
        if pybenched["counter"]:
            evidence["python_iterations_per_second"] = round(
                pybenched["counter"] / evidence["python_bench_seconds"])
        cow.log(f"BENCHPY accel={accel} "
                f"work={evidence['python_bench_seconds']}s "
                f"iters_per_sec="
                f"{evidence.get('python_iterations_per_second')}")
        evidence["bench_seconds"] = round(time.monotonic() - bench_started, 2)
        evidence["iterations"] = benched["counter"]
        evidence["checksum"] = benched["digest"]
        evidence["iterations_per_second"] = round(
            benched["counter"] / evidence["bench_seconds"])
        evidence["result"] = "PASS"
        cow.log(f"BENCH accel={accel} boot={evidence['boot_seconds']}s "
                f"work={evidence['bench_seconds']}s "
                f"iters_per_sec={evidence['iterations_per_second']}")
        guest.send("QUIT")
    except BaseException as exc:
        evidence["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        if guest is not None:
            guest.terminate()
        if docker:
            try:
                cow.command(docker, "image", "rm", builder, timeout=30)
            except (ValueError, OSError, subprocess.SubprocessError):
                pass
    return evidence
