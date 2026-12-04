"""OO06 post-deletion guard; run with the consolidated live acceptance battery."""
from pathlib import Path
import ast
from main_computer.mcel_applications_registry import read_registry, canonical_route_names
from main_computer.mcel_applications_shell_host import legacy_desktop_reference, render_applications_shell_candidate
from main_computer.mcel_onlyoffice_application import render_onlyoffice_page

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "main_computer/web/applications"

def test_onlyoffice_is_the_only_spreadsheet_application():
    routes = canonical_route_names(ROOT)
    apps = {entry["id"]: entry for entry in read_registry(ROOT)["apps"]}
    assert "spreadsheet" not in routes and "spreadsheet" not in apps
    assert apps["onlyoffice"]["mount"] == "semantic"
    ref = legacy_desktop_reference(ROOT)
    assert "spreadsheet" not in ref["svg"]
    assert {a["id"] for a in ref["launcher"]} == set(apps)
    assert 'data-shell-launch="spreadsheet"' not in render_applications_shell_candidate(ROOT)
    assert 'mcel-onlyoffice-root' in render_onlyoffice_page(ROOT)

def test_legacy_editor_sources_and_routes_are_gone():
    for path in (ROOT / "main_computer/viewport_routes_spreadsheet.py", WEB / "apps/spreadsheet.html", WEB / "apps/spreadsheet-smoke.html", WEB / "styles/spreadsheet.css", WEB / "scripts/dom-bindings/spreadsheet.js"):
        assert not path.exists(), path
    assert not list((WEB / "scripts").glob("spreadsheet-*.js"))
    for vendor in ("revogrid", "hyperformula"):
        assert not any(p.is_file() for p in (WEB / "vendor" / vendor).rglob("*"))
    dispatch = (ROOT / "main_computer/viewport_route_dispatch.py").read_text(encoding="utf-8")
    assert "/api/applications/spreadsheet/" not in dispatch
    assert "/applications/spreadsheet/smoke" not in dispatch
    assert "ViewportSpreadsheetRoutesMixin" not in (ROOT / "main_computer/viewport_server.py").read_text(encoding="utf-8")
    from main_computer.mcel_navigation_contract import file_resource_handler
    assert file_resource_handler("spreadsheet") == "onlyoffice"
    assert 'return "spreadsheet", file_resource_handler("spreadsheet")' in (ROOT / "main_computer/viewport_routes_file_explorer.py").read_text(encoding="utf-8")
    assert '/applications/onlyoffice?chat_vars=' in (ROOT / "main_computer/mcel_navigation_receipts.py").read_text(encoding="utf-8")
    assert 'ledger.lookup(owner' in (ROOT / "main_computer/viewport_routes_onlyoffice.py").read_text(encoding="utf-8")
    assert "window.MainComputerWorkbookImportSnippet" in (WEB / "scripts/chat-console.js").read_text(encoding="utf-8")
