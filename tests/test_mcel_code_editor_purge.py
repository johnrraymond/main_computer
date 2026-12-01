from pathlib import Path
import json
from main_computer.mcel_application_authority import audit
from main_computer.mcel_semantic_other_apps_host import render_semantic_page

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "main_computer/web"

def test_legacy_editor_no_longer_mounts_or_loads_in_shared_shell():
    shell = (WEB / "applications.html").read_text()
    routing = (WEB / "applications/scripts/app-routing.js").read_text()
    projection = (ROOT / "main_computer/viewport_pages.py").read_text()
    for name in ("apps/code-editor.html", "styles/code-editor.css", "scripts/code-editor.js", "scripts/code-editor-mcel-studio.js", "scripts/code-editor-file-map.js", "scripts/code-editor-aider-actions.js"):
        assert "@include applications/"+name not in shell
    assert '"code-editor"' in routing.split('const semanticCanonicalApps =',1)[1].split(';',1)[0]
    assert 'MainComputerCodeEditorRuntime' not in routing
    assert 'applications/apps/code-editor.html' not in projection
    for name in ("dom-bindings/aider.js", "dom-bindings/aider-state.js", "code-editor-semantic-adapter.js"):
        assert not (WEB / "applications/scripts" / name).exists()

def test_canonical_editor_retains_terminal_and_enrollment():
    assert not [f for f in audit(ROOT)["findings"] if f["appId"] == "code-editor"]
    page = render_semantic_page("code-editor", ROOT, promoted=True)
    assert 'McelTerminalPort?.create()' in page
    assert 'Semantic application ready' in page
    assert '<meta name="color-scheme" content="dark">' in page
    assert 'installMainComputerCodeEditorRuntime' not in page


def test_retired_studio_controller_is_physically_absent():
    assert not (WEB / "applications/scripts/code-editor-mcel-studio.js").exists()
    page = render_semantic_page("code-editor", ROOT, promoted=True)
    import re
    assert not re.search(r"window\.MainComputerCodeStudio\s*=(?!=)", page)
    assert "MainComputerCodeEditorRuntime.mount" not in page


def test_canonical_editor_has_no_wallet_provider_authority():
    import re
    from main_computer.mcel_semantic_other_apps_host import compile_semantic_app
    ir = compile_semantic_app("code-editor", ROOT)
    assert not any("wallet" in entry["id"].lower() for entry in ir["capabilities"] + ir["intents"] + ir["effects"])
    for path in (ROOT / "mcel_apps/code-editor/application.js",
                 WEB / "applications/scripts/mcel-semantic-operational-runtime.js",
                 WEB / "applications/scripts/mcel-semantic-read-ports.js"):
        source = path.read_text()
        for method in ("eth_sendTransaction", "eth_signTransaction", "personal_sign", "broadcastTransaction", "eth_signTypedData", "wallet_switchEthereumChain", "wallet_addEthereumChain"):
            assert method not in source, (path, method)
        assert not re.search(r"\.sendTransaction\s*\(", source), path


def test_predecessor_editor_files_are_physically_absent():
    for name in ("apps/code-editor.html", "styles/code-editor.css", "scripts/code-editor.js", "scripts/code-editor-mcel-studio.js", "scripts/code-editor-view-model.js", "scripts/code-editor-file-map.js", "scripts/code-editor-aider-actions.js"):
        assert not (WEB / "applications" / name).exists(), name
