import json
from pathlib import Path


def test_email_package_does_not_claim_live_certification():
    manifest = json.loads((Path(__file__).resolve().parents[1] / "mcel.app.json").read_text(encoding="utf-8"))
    assert manifest["conformance"]["currentMode"] == "structural-only"
    assert manifest["conformance"]["missingBridges"]
    assert manifest["promotion"]["promotionEligible"] is False
