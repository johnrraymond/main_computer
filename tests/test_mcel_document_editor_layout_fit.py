from __future__ import annotations

import re
import pytest
from test_mcel_document_candidate import browser, page, open_sample
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "main_computer" / "web" / "applications"
BASE_CSS = WEB / "styles" / "base.css"
SELF_DIAGNOSIS_JS = WEB / "scripts" / "mcel-self-diagnosis.js"
DOC = ROOT / "pretty_docs" / "mcel-document-editor-layout-fit.md"














def test_document_editor_visual_fit_diagnostics_cover_document_regions() -> None:
    diagnosis = SELF_DIAGNOSIS_JS.read_text(encoding="utf-8")

    for expected in [
        'if (appId === "document")',
        '".document-shell"',
        '".document-library"',
        '".document-object-stage"',
        '".document-canvas"',
        '".document-ai-pane"',
        '".document-ai-anchor-summary"',
        '".document-ai-preview"',
        '"#document-editor"',
        'appId === "document"',
        '"semantic-content-fit"',
        '"visual-integrity-violation"',
    ]:
        assert expected in diagnosis

    assert 'selector: ".document-shell", label: "Document workspace shell"' in diagnosis
    assert '".document-workspace"' not in diagnosis
    assert "isDocumentFloatingMenuElement" in diagnosis
    assert "isLayoutProbeIgnoredElement" in diagnosis
    assert '.mc-page-overlay-layer[aria-hidden=' in diagnosis
    assert 'String(current.display || "") === "contents"' in diagnosis
    assert 'directVisibleChildren(container, context)' in diagnosis
    assert re.search(
        r'appId\s*===\s*"document"\s*\|\|\s*appId\s*===\s*"file-explorer"',
        diagnosis,
    )
    assert "contentFitViolationSeverity(contract, snapshot)" in diagnosis
    assert "contentFitPolicyFor(el)" in diagnosis
    assert "declaredFitPolicyAllowsClip" in diagnosis
    assert "fitPolicy," in diagnosis




def test_document_editor_visual_fit_ignores_intentional_overlay_and_display_contents_owner() -> None:
    diagnosis = SELF_DIAGNOSIS_JS.read_text(encoding="utf-8")

    assert 'isLayoutProbeIgnoredElement(el, appId)' in diagnosis
    assert '.mc-page-overlay-layer[contenteditable=' in diagnosis
    assert '#document-mcel-surface-carriers' in diagnosis
    assert 'if (String(current.display || "") === "contents" || String(parent.display || "") === "contents")' in diagnosis
    assert 'const children = directVisibleChildren(container, context);' in diagnosis
    assert 'const children = directVisibleChildren(container, context)\n        .filter' in diagnosis


def test_document_editor_content_fit_violations_are_hard_failures_for_semantic_runtime_apps() -> None:
    diagnosis = SELF_DIAGNOSIS_JS.read_text(encoding="utf-8")

    assert 'function contentFitViolationSeverity(contract, snapshot)' in diagnosis
    assert 'appId === "document" || appId === "file-explorer"' in diagnosis
    assert '"semantic-content-fit-violation"' in diagnosis
    assert 'contentFitViolationSeverity(contract, snapshot)' in diagnosis



def test_document_editor_layout_fit_documentation_exists() -> None:
    text = DOC.read_text(encoding="utf-8")

    assert "Document Editor layout fit" in text
    assert "container width" in text
    assert "diagnostics counter" in text
    assert "runtime visual-fit" in text
    assert "right rail" in text


def test_patch24a_layout_spec_assigns_outline_modal_and_docked_companion() -> None:
    text = " ".join(DOC.read_text(encoding="utf-8").split())

    required_phrases = [
        "left Document Outline | editable document page | right Document AI dock",
        "The Pretty Docs file list is no longer a persistent lane",
        "heading hierarchy of the loaded document",
        "MUST NOT fall back to displaying the Pretty Docs file list",
        "The center lane remains the primary width owner",
        "companion expanded/docked transition",
        "docked -> compact right-side affordance",
        "Docking preserves thread, draft, result, and selection context",
        "The companion must not auto-dock during a running request",
        "The file picker is a temporary overlay, not a fourth persistent lane",
        "pass through save/discard/cancel",
        "dynamic outline/file rows do not pollute static layout collision evidence",
        "conceptual zones, not three columns that must always consume width",
        "Independent scroll ownership (Patch 24a1)",
        "Document scrolling MUST NOT move either side panel",
        "The outline list owns its own vertical scrollbar",
        "Only the companion conversation/result body scrolls",
        "The editor shell is not the document scroll owner",
        "Viewport containment correction (Patch 24a2)",
        "Long outline or file-list content MUST NOT increase the height of the editor shell",
        "Responsive rules MUST NOT impose a positive minimum height on the companion",
        "Patch 24a is specification and contract-test work only",
    ]
    for phrase in required_phrases:
        assert phrase in text

def test_patch24a4_focused_host_reserves_apps_gutter_for_code_and_document() -> None:
    base = BASE_CSS.read_text(encoding="utf-8")
    code_doc = (ROOT / "pretty_docs" / "mcel-code-editor-surface-diagnostics.md").read_text(encoding="utf-8")

    assert "Patch 24a4: focused application host" in base
    assert '[data-active-app="code-editor"]' in base
    assert '[data-active-app="document"]' in base
    assert "inset: 0 0 0 var(--app-taskbar-reserved-width);" in base
    assert "grid-template-rows: minmax(0, 1fr);" in base
    assert ") .stage-head," in base
    assert ") .demo-controls {" in base
    assert "display: none !important;" in base
    assert ") .canvas-wrap {" in base
    assert "height: 100%;" in base






# Measure the deployed composition, not the retired SPA's CSS or DOM ids.
@pytest.mark.parametrize('width',[900,1180,1440])
def test_canonical_document_lanes_are_bounded_and_resize(page,width):
    open_sample(page)
    page.set_viewport_size({'width':width,'height':900})
    canvas=page.locator('.document-canvas')
    header=page.locator('[data-mcel-region="interface-region:document.header"]')
    library=page.locator('[data-mcel-region="interface-region:document.library"]')
    ai=page.locator('[data-mcel-region="interface-region:document.companion"]')
    assert canvas.is_visible() and header.is_visible()
    c=canvas.bounding_box(); l=library.bounding_box(); a=ai.bounding_box(); h=header.bounding_box()
    assert l['x']+l['width'] <= c['x']+1
    assert c['x']+c['width'] <= a['x']+1
    assert h['y']+h['height'] <= c['y']+1
    assert c['height']>300 and c['y']+c['height']<=901
    assert page.evaluate('document.documentElement.scrollWidth <= document.documentElement.clientWidth')
    page.get_by_role('button',name='Fit width',exact=True).click()
    before=page.locator('[aria-label="Document zoom"]').inner_text()
    page.get_by_role('button',name='Library / outline').click()
    assert not library.is_visible() and ai.is_visible()
    assert canvas.bounding_box()['width']>c['width']
    page.wait_for_function("""before=>parseInt(document.querySelector('[aria-label="Document zoom"]').textContent)>=parseInt(before)""",arg=before)
    assert header.bounding_box()['y']==h['y']
    assert page.locator('.mcel-document-surface-element').count()==1
