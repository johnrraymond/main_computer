import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_fixture_smoke_passes_and_live_hub_wired(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "tools.byzantine_scheduler_smoke", "--fixture"],
        cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "BS01A-C FIXTURE PASS" in result.stdout
    assert "NOT_TESTED" in result.stdout
    help_out = subprocess.run(
        [sys.executable, "-m", "tools.byzantine_scheduler_smoke", "--help"],
        capture_output=True, text=True)
    assert "--live-hub" in help_out.stdout
