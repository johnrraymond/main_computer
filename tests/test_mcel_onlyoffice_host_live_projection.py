"""Canonical host projection and source ownership."""
from pathlib import Path
from main_computer.mcel_onlyoffice_application import render_onlyoffice_page, compile_onlyoffice
ROOT = Path(__file__).resolve().parents[1]

def test_host_projection_preserves_critical_controls():
    page = render_onlyoffice_page(ROOT)
    assert 'id="mcel-onlyoffice-root"' in page
    assert 'meta name="color-scheme" content="dark"' in page
    assert 'onlyofficeLoadApiScript' not in page
    ir = compile_onlyoffice(ROOT)
    assert {'intent:save-now','intent:reload-editor','intent:create-workbook','intent:upload-workbook','intent:import-file'} <= {x['id'] for x in ir['intents']}

def test_canonical_viewport_uses_native_package_not_old_html():
    assert (ROOT / 'mcel_apps/onlyoffice/application.js').is_file()
    assert 'render_onlyoffice_page' in (ROOT / 'main_computer/viewport_route_dispatch.py').read_text(encoding='utf-8')
