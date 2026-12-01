from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "main_computer/web"

def test_legacy_code_editor_is_not_loaded_in_lab_shell():
    shell = (WEB / "applications.html").read_text()
    bindings = (WEB / "applications/scripts/dom-bindings.js").read_text()
    routing = (WEB / "applications/scripts/app-routing.js").read_text()
    for name in ("code-editor-aider-output.js", "code-editor-aider-actions.js", "code-editor-mcel-studio.js", "code-editor.js", "apps/code-editor.html"):
        assert name not in shell
    assert "dom-bindings/aider.js" not in bindings
    assert "dom-bindings/aider-state.js" not in bindings
    assert "MainComputerCodeEditorRuntime" not in routing
    assert 'window.location.assign(applicationPath(normalizedApp))' in routing
    assert 'mcel-lab.js' in shell
