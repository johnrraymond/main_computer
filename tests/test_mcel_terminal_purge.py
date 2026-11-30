from pathlib import Path
from main_computer.mcel_terminal_application import render_terminal_page
from main_computer.mcel_application_authority import audit

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "main_computer/web/applications"


def test_terminal_has_no_legacy_shell_mount():
    shell = (WEB.parent / "applications.html").read_text()
    routing = (WEB / "scripts/app-routing.js").read_text()
    for path in ("apps/terminal.html", "scripts/terminal.js", "scripts/dom-bindings/terminal.js", "styles/terminal.css", "scripts/terminal-mcel.js"):
        assert not (WEB / path).exists(), path
        assert "@include applications/" + path not in shell
    assert '"onlyoffice", "terminal"' in routing
    assert 'window.location.assign(applicationPath(normalizedApp))' in routing
    assert 'initXtermTerminal' not in routing
    assert 'task-manager-operations.js' in shell
    assert 'shell-html-escape.js' in shell
    assert 'async function runTaskManagerRefresh' in (WEB / "scripts/task-manager-operations.js").read_text()


def test_terminal_enrolled_and_canonical_renderer_uses_shared_port():
    result = audit(ROOT)
    assert not [f for f in result['findings'] if f['appId'] == 'terminal']
    page = render_terminal_page()
    assert 'McelTerminalPort.create()' in page
    assert '<meta name="color-scheme" content="dark">' in page
    assert 'Native MCEL Terminal' in page
