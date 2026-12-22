"""WEC scheduler smoke policy: binary tamper, priority dispatch, ledger."""
from tools.wec_scheduler_smoke import FakeRuntime, run, tamper_text
import random


def test_tamper_flips_digit():
    assert tamper_text("7 + 1 = 8", random.Random(1)) != "7 + 1 = 8"


def test_fake_run_priority_and_confusion(tmp_path):
    report = run(FakeRuntime(), out_dir=tmp_path, log=lambda m: None)
    assert report["verdict"] == "PASS", report["checks"]
    assert report["mean_lag_priority_s"] < report["mean_lag_background_s"]
    conf = report["confusion"]
    assert conf["tampered_flagged"] > 0
    assert conf["tampered_missed"] == 0
    assert conf["natural_flagged"] == 0
    assert (tmp_path / "report.html").exists()
    assert (tmp_path / "ledger.db").exists()
