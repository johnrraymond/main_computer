"""Canonical document layout: real browser composition, not the retired SPA."""
from test_mcel_document_candidate import browser, document_origin, page, open_sample


def test_document_editor_lanes_and_stationary_controls(page):
    open_sample(page)
    canvas=page.locator('.document-canvas')
    toolbar=page.locator('.mcel-document-surface-toolbar')
    library=page.locator('[data-mcel-region="interface-region:document.library"]')
    companion=page.locator('[data-mcel-region="interface-region:document.companion"]')
    assert library.is_visible() and companion.is_visible()
    assert toolbar.is_visible()
    assert library.bounding_box()['x'] < canvas.bounding_box()['x'] < companion.bounding_box()['x']
    initial=canvas.bounding_box()['width']
    page.get_by_role('button',name='Library / outline').click()
    assert not library.is_visible() and companion.is_visible()
    assert canvas.bounding_box()['width']>initial
    page.get_by_role('button',name='Library / outline').click()
    assert library.is_visible()
    page.get_by_role('button',name='Document AI',exact=True).click()
    assert library.is_visible() and not companion.is_visible()
    assert canvas.bounding_box()['width']>initial
    assert page.locator('.mcel-document-surface-element').count()==1
    assert page.locator('[data-mwsl-slot], .mwsl-workbench-card').count()==0
    assert page.evaluate('document.documentElement.scrollWidth<=document.documentElement.clientWidth')
