"""BA07B1 host-side qualification against a fake QMP transport.

Live QEMU evidence comes only from tools.bastion_checkpoint_smoke
--qemu on a machine with Docker; these tests qualify the protocol and
the discriminating verdict, never the hypervisor.
"""
from __future__ import annotations

import json
import socket
import threading

import pytest

from tools.stable_hub_lab.bastion_execution_state import (
    ExecutionStateError,
    QmpClient,
    command_for,
    parse_fixture_line,
    validate_evidence,
)


def test_parse_fixture_line():
    parsed = parse_fixture_line(
        "READY digest=e1cb84397b708dac counter=1 pid=42 fd=o stack=36")
    assert parsed == {"label": "READY", "digest": "e1cb84397b708dac",
                      "counter": 1, "pid": 42, "fd_open": True, "stack": 36}
    assert parse_fixture_line("kernel noise") is None


def good_evidence():
    return {
        "captured": {"digest": "a" * 16, "counter": 1, "pid": 42},
        "mutated": {"digest": "b" * 16, "counter": 1001, "pid": 42},
        "restored": {"digest": "a" * 16, "counter": 1, "pid": 42,
                     "fd_open": True},
        "migration_status": "completed",
        "state_file_bytes": 12345,
    }


def test_validate_evidence_passes_exact_restore():
    assert validate_evidence(good_evidence())["result"] == "PASS"


@pytest.mark.parametrize("mutate", [
    lambda e: e["restored"].update(digest="b" * 16),      # mutated state kept
    lambda e: e["restored"].update(counter=1001),         # counter not restored
    lambda e: e["restored"].update(pid=43),               # process restarted
    lambda e: e["restored"].update(fd_open=False),        # fd lost
    lambda e: e.update(migration_status="failed"),
    lambda e: e.update(state_file_bytes=0),
    lambda e: e["mutated"].update(digest="a" * 16),       # mutation never happened
])
def test_validate_evidence_rejects_each_defect(mutate):
    evidence = good_evidence()
    mutate(evidence)
    assert validate_evidence(evidence)["result"] == "FAIL"


class FakeQmpServer(threading.Thread):
    def __init__(self, sock):
        super().__init__(daemon=True)
        self.sock = sock
        self.commands = []
        self.migrate_polls = 0

    def run(self):
        stream = self.sock.makefile("rwb")
        stream.write(b'{"QMP": {"version": {"qemu": {"major": 8}}, '
                     b'"capabilities": []}}\n')
        stream.flush()
        for line in stream:
            request = json.loads(line)
            command = request["execute"]
            self.commands.append(request)
            if command == "query-migrate":
                self.migrate_polls += 1
                status = "active" if self.migrate_polls < 2 else "completed"
                reply = {"return": {"status": status}}
            elif command == "bad-command":
                reply = {"error": {"class": "GenericError", "desc": "nope"}}
            else:
                # An async event before the reply must be skipped.
                stream.write(b'{"event": "STOP", "data": {}}\n')
                reply = {"return": {}}
            stream.write((json.dumps(reply) + "\n").encode())
            stream.flush()


@pytest.fixture()
def qmp_pair():
    client_sock, server_sock = socket.socketpair()
    server = FakeQmpServer(server_sock)
    server.start()
    client = QmpClient(client_sock)
    yield client, server
    client_sock.close()


def test_qmp_handshake_and_migrate(qmp_pair):
    client, server = qmp_pair
    assert client.migrate_to_file("/mc/disk/execution-state.bin") == "completed"
    commands = [c["execute"] for c in server.commands]
    assert commands[0] == "qmp_capabilities"
    assert "stop" in commands and "migrate" in commands
    migrate = next(c for c in server.commands if c["execute"] == "migrate")
    assert migrate["arguments"]["uri"] == "exec:cat > /mc/disk/execution-state.bin"


def test_qmp_error_raises(qmp_pair):
    client, _ = qmp_pair
    with pytest.raises(ExecutionStateError, match="bad-command"):
        client.execute("bad-command")


def test_command_for_reuses_bastion_shape(tmp_path):
    argv = command_for("docker", "img", tmp_path, tmp_path, "name", 4444)
    joined = " ".join(argv)
    assert "-qmp tcp:0.0.0.0:4444,server,nowait" in joined
    assert "127.0.0.1:4444:4444" in joined
    assert "-m 768M" in joined
    assert "rdinit=/sbin/mc-qemu-checkpoint-init" in joined
    assert "-incoming" not in joined
    restore = command_for("docker", "img", tmp_path, tmp_path, "name", 4444,
                          incoming=True)
    assert restore[-2:] == ["-incoming", "exec:cat /mc/disk/execution-state.bin"]


def synthetic_elf(segments):
    """segments: list of (paddr, data). Builds ELF64 with PT_LOADs."""
    import struct
    header_size = 64
    phentsize = 56
    data_offset = header_size + phentsize * len(segments)
    ident = b"\x7fELF" + bytes([2, 1, 1, 0]) + b"\x00" * 8
    header = ident + struct.pack("<HHIQQQIHHHHHH", 2, 62, 1, 0,
                                 header_size, 0, 0, header_size,
                                 phentsize, len(segments), 0, 0, 0)
    phdrs = b""
    blobs = b""
    for paddr, data in segments:
        phdrs += struct.pack("<IIQQQQQQ", 1, 5, data_offset + len(blobs),
                             paddr, paddr, len(data), len(data), 0x1000)
        blobs += data
    return header + phdrs + blobs


def test_elf_reconstruction_places_segments_at_paddr():
    from tools.stable_hub_lab.bastion_execution_state import (
        parse_elf_load_segments, reconstruct_ram_image)
    elf = synthetic_elf([(0, b"A" * 100), (4096, b"B" * 50)])
    segments = parse_elf_load_segments(elf)
    assert [s["paddr"] for s in segments] == [0, 4096]
    image = reconstruct_ram_image(elf, 8192)
    assert image[:100] == b"A" * 100
    assert image[100:4096] == b"\x00" * 3996
    assert image[4096:4146] == b"B" * 50


def test_elf_reconstruction_rejects_garbage_and_overflow():
    from tools.stable_hub_lab.bastion_execution_state import (
        reconstruct_ram_image)
    with pytest.raises(ExecutionStateError):
        reconstruct_ram_image(b"not elf", 8192)
    # Device/MMIO segments above RAM are skipped, not fatal (q35
    # dumps include a segment at 0xfd000000).
    elf = synthetic_elf([(0, b"A" * 10), (0xFD000000, b"X" * 1000)])
    image = reconstruct_ram_image(elf, 8192)
    assert image[:10] == b"A" * 10
    # A segment crossing the RAM boundary is clamped.
    elf = synthetic_elf([(8000, b"X" * 1000)])
    image = reconstruct_ram_image(elf, 8192)
    assert image[8000:] == b"X" * 192


def test_memory_cow_evidence_verdict():
    from tools.stable_hub_lab.bastion_execution_state import (
        validate_memory_cow_evidence)
    good = {"first_capture": {"new_blocks_written": 700,
                              "image_sha256": "a"},
            "second_capture": {"new_blocks_written": 3,
                               "image_sha256": "b"},
            "restore_exact": True, "ram_bytes": 768 * 1024 * 1024}
    assert validate_memory_cow_evidence(dict(good))["result"] == "PASS"
    bad = dict(good, second_capture={"new_blocks_written": 700,
                                     "image_sha256": "b"})
    assert validate_memory_cow_evidence(bad)["result"] == "FAIL"


def test_compression_report_separates_cow_and_compression():
    from tools.stable_hub_lab.bastion_execution_state import compression_report
    block = 1024
    image = (b"\x00" * block) * 4 + (b"A" * block) * 2 + bytes(range(256)) * 4
    stats = compression_report(image, block_size=block)
    assert stats["blocks"] == 7
    assert stats["zero_blocks"] == 4
    assert stats["unique_blocks"] == 3
    assert stats["unique_bytes"] == 3 * block
    assert stats["lzma_unique_bytes"] < stats["unique_bytes"]
    assert stats["cow_ratio"] == round(3 / 7, 4)


def test_unified_evidence_verdict():
    from tools.stable_hub_lab.bastion_execution_state import (
        validate_unified_evidence)
    good = {"manifest_sha256": "abc", "memory_new_blocks": 500,
            "captured": {"digest": "a", "pid": 1},
            "mutated": {"digest": "b", "pid": 1},
            "restored": {"digest": "a", "pid": 1},
            "components_verified": True, "mismatch_rejected": True,
            "finding_survives_rollback": True,
            "duplicate_external_prevented": True,
            "close_out_verified": True}
    assert validate_unified_evidence(dict(good))["result"] == "PASS"
    bad = dict(good, restored={"digest": "b", "pid": 1})
    assert validate_unified_evidence(bad)["result"] == "FAIL"


def test_native_whpx_command_uses_qualified_config(tmp_path):
    from tools.stable_hub_lab.bastion_execution_state import native_command_for
    argv = native_command_for("qemu.exe", tmp_path, tmp_path, 4444,
                              backend="windows-whpx", incoming=True)
    joined = " ".join(argv)
    assert "-accel whpx" in joined
    assert "q35,kernel-irqchip=off" in joined
    assert "-cpu qemu64" in joined
    assert "docker" not in joined.lower()
    assert "-incoming file:" in joined
    assert "-nic none" in joined


def test_native_unknown_backend_rejected(tmp_path):
    from tools.stable_hub_lab.bastion_execution_state import (
        ExecutionStateError, native_command_for)
    import pytest
    with pytest.raises(ExecutionStateError):
        native_command_for("qemu.exe", tmp_path, tmp_path, 4444,
                           backend="windows-kvm")


def test_wsl_kvm_command_and_path_conversion(tmp_path):
    from tools.stable_hub_lab.bastion_execution_state import (
        win_to_wsl, wsl_command_for)
    assert win_to_wsl(r"C:\Users\subsi\main_computer\x.img") == \
        "/mnt/c/Users/subsi/main_computer/x.img"
    argv = wsl_command_for(tmp_path, tmp_path, 4444, incoming=True)
    joined = " ".join(argv)
    import os
    if os.name == "nt":
        assert argv[:6] == ["wsl.exe", "-d", "Ubuntu", "-u", "root", "--exec"]
    else:  # inside WSL/Linux: direct QEMU, native paths
        assert argv[0] == "qemu-system-x86_64"
    assert "-accel kvm" in joined and "-cpu host" in joined
    assert "docker" not in joined.lower()
    assert "tcg" not in joined.lower()
    assert "-incoming file:" in joined and "-nic none" in joined


def test_wsl_native_storage_no_mnt_targets(tmp_path):
    # BA10G: inside WSL, dump/state/disk paths must be native Linux,
    # never /mnt/c Windows-backed storage.
    from tools.stable_hub_lab.bastion_execution_state import win_to_wsl
    native = "/root/main-computer-bastion-reports/run/disk"
    assert win_to_wsl(f"{native}/guest-memory-U1.elf").startswith("/root/")
    assert "/mnt/" not in win_to_wsl(f"{native}/execution-state.bin")
