from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "main_computer" / "web" / "applications"
SCRIPTS = WEB / "scripts"


def test_code_editor_authoring_status_files_are_wired() -> None:
    assert (SCRIPTS / "mcel-authored-surface-document.js").exists()
    assert (SCRIPTS / "mcel-code-editor-authoring-status.js").exists()

    app_shell = (ROOT / "main_computer" / "web" / "applications.html").read_text(encoding="utf-8")
    assert "mcel-authored-surface-document.js" in app_shell
    assert "mcel-code-editor-authoring-status.js" not in app_shell
    assert "mcel-code-editor-ridge-inspector.js" not in app_shell






def test_code_editor_authoring_status_uses_reusable_mcel_analyzer() -> None:
    script = (SCRIPTS / "mcel-code-editor-authoring-status.js").read_text(encoding="utf-8")
    assert "McelAuthoredSurfaceDocument" in script
    assert ".analyzeText(" in script
    assert "MainComputerMonacoAdapter" in script
    assert "element.hidden = !model.visible" in script
    assert "not-applicable" in script
    assert "Health" not in script
    assert "BIO_HEALTH" not in script
