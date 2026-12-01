"""Composition-added toolbar controls receive canonical Theme before first operation."""
from test_mcel_document_candidate import browser, page, execute


def test_document_toolbar_theme_before_any_operation(page):
    snapshot = '''() => Object.fromEntries([...document.querySelectorAll(
      '[data-mcel-region="interface-region:document.header"] button')].map(b => {
        const s=getComputedStyle(b);return [b.textContent.trim(),{
          role:b.getAttribute('data-mcel-color-role'),
          bound:b.hasAttribute('data-mcel-color-state'),
          material:b.getAttribute('data-mcel-chrome-material'),
          border:s.borderTopColor,style:s.borderTopStyle,width:s.borderTopWidth}];
      }))'''
    assert page.evaluate('calls.length') == 0
    before = page.evaluate(snapshot)
    for label in ('New Document', 'Library / outline', 'Document AI'):
        assert before[label]['bound'], before
        assert before[label]['role'] == 'action.generic', before
        assert before[label]['border'] == before['Save']['border'], before
        assert before[label]['style'] == before['Save']['style'], before
    execute(page, 'list-documents')
    assert page.evaluate(snapshot) == before
