from pathlib import Path
from main_computer.mcel_semantic_other_apps_host import compile_semantic_app, render_semantic_page

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "main_computer/web/applications/scripts"

def test_retired_adapter_is_absent_and_canonical_effects_are_authoritative():
    assert not (SCRIPTS / "code-editor-semantic-adapter.js").exists()
    ir = compile_semantic_app("code-editor", ROOT)
    intents = {i["id"]: i for i in ir["intents"]}
    assert intents["intent:save-source"]["risk"] == "source-write"
    assert intents["intent:apply-reviewed-change"]["risk"] == "source-write"
    assert intents["intent:run-aider"]["risk"] == "consequential"
    page = render_semantic_page("code-editor", ROOT, promoted=True)
    assert "McelSemanticReadPorts.create" in page
    assert "installMainComputerCodeEditorRuntime" not in page
