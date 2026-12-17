"""Host-side BA07A1 contract tests; these do not claim guest execution."""
import hashlib
import json
from pathlib import Path
import subprocess

import pytest

from tools import qemu_bastion_filesystem_smoke as smoke

TOKEN = "a" * 32
FS_UUID = "12345678-1234-1234-1234-123456789abc"


def evidence(phase):
    before = hashlib.sha256((TOKEN + ":checkpoint\n").encode()).hexdigest()
    after = hashlib.sha256((TOKEN + ":changed\n").encode()).hexdigest()
    return {"phase": phase, "token": TOKEN, "filesystem": "btrfs", "device": "/dev/vda",
            "filesystem_uuid": FS_UUID, "checkpoint_readonly": True, "checkpoint_sha256": before,
            "active_before_sha256": before if phase == "verify" else after,
            "active_sha256": after if phase == "create" else before,
            "later_before": phase != "verify", "later_present": phase == "create"}


def test_carrier_has_only_one_writable_disk_mount(tmp_path):
    argv = smoke.command_for("docker", "sha256:test", tmp_path / "runtime", tmp_path / "job",
                             tmp_path / "disk", "ba07a1-test-create", 768)
    assert "--privileged" not in argv and "--device" not in argv
    assert "--rm" in argv and "--read-only" in argv
    assert argv[argv.index("--cap-drop") + 1] == "ALL"
    assert argv[argv.index("--network") + 1] == "none"
    assert argv[argv.index("-nic") + 1] == "none"
    assert argv[argv.index("-accel") + 1] == "tcg"
    mounts = [argv[i+1] for i, v in enumerate(argv) if v == "-v"]
    assert len(mounts) == 3
    assert sum(m.endswith(":rw") for m in mounts) == 1
    assert mounts[-1].endswith(":/mc/disk:rw")
    assert argv[argv.index("-drive") + 1] == "file=/mc/disk/workspace.img,format=raw,if=virtio,cache=writeback"
    assert "-virtfs" not in argv and "-fsdev" not in argv


def test_three_phase_evidence_matches_independent_host_expectations():
    previous = None
    for phase in smoke.PHASES:
        previous = smoke.validate_phase(phase, TOKEN, evidence(phase), previous)
    assert previous == FS_UUID


@pytest.mark.parametrize("key,value", [("active_sha256", "bad"), ("later_present", True),
                                      ("checkpoint_readonly", False), ("filesystem", "tmpfs"),
                                      ("device", "/dev/loop0"), ("token", "other"),
                                      ("filesystem_uuid", "not-a-uuid")])
def test_invalid_restore_evidence_is_rejected(key, value):
    bad = evidence("restore")
    bad[key] = value
    with pytest.raises(smoke.base.SmokeError):
        smoke.validate_phase("restore", TOKEN, bad, FS_UUID)


def test_fresh_filesystem_on_later_boot_is_rejected():
    bad = evidence("verify")
    bad["filesystem_uuid"] = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    with pytest.raises(smoke.base.SmokeError, match="UUID changed"):
        smoke.validate_phase("verify", TOKEN, bad, FS_UUID)


def test_container_removal_must_be_observed(monkeypatch, tmp_path):
    def fake(*args, **kwargs):
        return subprocess.CompletedProcess([], 0, stdout="still-present\n", stderr="")
    monkeypatch.setattr(smoke, "run_logged", fake)
    with pytest.raises(smoke.base.SmokeError, match="container remains"):
        smoke.ensure_removed("docker", "still-present", tmp_path, "create")


def test_missing_docker_leaves_failure_report(monkeypatch, tmp_path):
    def missing(*args, **kwargs):
        raise smoke.base.SmokeError("missing docker")
    monkeypatch.setattr(smoke.base, "command_path", missing)
    assert smoke.main(["--report-root", str(tmp_path)]) == 1
    report = json.loads(next(tmp_path.glob("run-*/report.json")).read_text())
    assert report["status"] == "FAIL"
    assert report["phases"] == []
    assert not report["disk_retained"]
    assert not report["production_security_qualification"]
