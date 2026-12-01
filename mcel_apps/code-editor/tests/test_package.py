from pathlib import Path
import json
from main_computer.mcel_application_packages import build_application_package_catalog

PACKAGE = Path(__file__).resolve().parents[1]
REPO = PACKAGE.parents[1]

def test_code_editor_has_only_canonical_paired_authority():
    manifest = json.loads((PACKAGE / "mcel.app.json").read_text())
    assert manifest["appId"] == "code-editor"
    assert manifest["authoring"] == {"format":"mcel.paired-html-js.v1", "html":"application.html", "script":"application.js"}
    assert manifest["nativeRoute"] == "/applications/code-editor"
    for name in ("blueprint.json", "contracts", "generated", "mcel.generated.json", "src"):
        assert not (PACKAGE / name).exists()
    catalog = build_application_package_catalog(REPO)
    assert catalog.ok
    assert len([p for p in catalog.packages if p.app_id == "code-editor" and p.valid]) == 1
