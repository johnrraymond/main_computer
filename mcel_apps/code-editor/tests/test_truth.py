from pathlib import Path
import json
from main_computer.mcel_application_authority import audit

PACKAGE = Path(__file__).resolve().parents[1]
REPO = PACKAGE.parents[1]

def test_code_editor_remains_enrolled_without_asserting_unearned_proof():
    manifest = json.loads((PACKAGE / "mcel.app.json").read_text())
    assert manifest["conformance"]["targetMode"] == "semantic-runtime-proven"
    assert manifest["conformance"]["currentMode"] == "paired-source-compiled"
    assert not [f for f in audit(REPO)["findings"] if f["appId"] == "code-editor"]
