"""MCA06C: export functionality without mounting the retired application."""
import base64
import io
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from test_mcel_document_candidate import browser, page, open_sample, execute

ROOT=Path(__file__).resolve().parents[1]
CAPTURE=ROOT/'tools/fixtures/mcel_document_pdf_surface_capture.js'

def test_canonical_epub_download(page):
    open_sample(page)
    page.evaluate("s.mutate({operation:'append',expectedRevision:s.getState().revision,html:'<table><tbody><tr><td>cell &amp; value</td></tr></tbody></table>'})")
    page.evaluate('s.insertMath("x^2","paragraph")')
    before=page.evaluate('s.getState()'); count=page.evaluate('calls.length')
    with page.expect_download(timeout=10000) as download:
        page.locator('[data-mcel-node="surface-node:document.export-epub"] button').click(timeout=5000)
    data=Path(download.value.path()).read_bytes()
    assert download.value.suggested_filename.endswith('.epub')
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.testzip() is None
        assert archive.infolist()[0].filename=='mimetype'
        assert archive.infolist()[0].compress_type==zipfile.ZIP_STORED
        assert archive.read('mimetype')==b'application/epub+zip'
        for name in ('META-INF/container.xml','OEBPS/package.opf','OEBPS/nav.xhtml','OEBPS/chapter-1.xhtml'):
            ET.fromstring(archive.read(name))
        chapter=archive.read('OEBPS/chapter-1.xhtml').decode()
        assert 'Hello world' in chapter and '<td>cell &amp; value</td>' in chapter and 'x^2' in chapter
        assert 'contenteditable' not in chapter and 'data-doc-object' not in chapter
    assert page.evaluate('calls.length')==count
    assert page.evaluate('s.getState()')==before

def test_epub_rejects_unsupported_active_content(page):
    assert page.evaluate("""()=>['<script>alert(1)</script>','<p onclick=alert(1)>a</p>','<img src=https://example.com/x>'].every(html=>{try{McelDocumentEpub.buildEpubBlob(html);return false;}catch(e){return String(e).includes('EPUB_UNSUPPORTED');}})""")

def test_canonical_vector_and_raster_capture(page):
    open_sample(page)
    page.add_script_tag(path=str(CAPTURE))
    before=page.evaluate('s.getState()')
    result=page.evaluate('McelDocumentPdfSurfaceCapture.capture(s,document.querySelector("[data-mcel-document-surface]"))')
    assert len(result['vectorPages'])==len(result['pageImages'])==len(result['pages'])==1
    v=result['vectorPages'][0];r=result['pageImages'][0]
    assert v['widthPx']==r['widthPx']==816 and v['heightPx']==r['heightPx']==1056
    assert 'data-vector-live-page="1"' in v['html'] and 'Hello world' in v['html']
    # CSSOM may serialize font longhands as a shorthand (e.g. font: 16px Arial).
    # Validate actual inline typography on the exported page and text nodes,
    # rather than requiring a particular browser's HTML serialization.
    typography = page.evaluate("""html => {
        const live = document.querySelector('[data-mcel-document-surface] .document-canvas > .mc-page');
        const exported = new DOMParser().parseFromString(html, 'text/html')
            .querySelector('[data-vector-live-page="1"]');
        const properties = ['font-size', 'font-family', 'font-weight', 'font-style', 'line-height'];
        const selectors = ['.mc-page-content h1', '.mc-page-content p'];
        const failures = [];
        for (const selector of [null, ...selectors]) {
            const source = selector ? live.querySelector(selector) : live;
            const target = selector ? exported.querySelector(selector) : exported;
            if (!source || !target) { failures.push({selector, reason: 'missing node'}); continue; }
            const computed = getComputedStyle(source);
            const normalized = document.createElement('span').style;
            for (const property of properties) {
                const expected = computed.getPropertyValue(property);
                normalized.setProperty(property, expected);
                const actual = target.style.getPropertyValue(property);
                if (!expected || !actual || actual !== normalized.getPropertyValue(property)) {
                    failures.push({selector, property, expected, actual});
                }
            }
        }
        const editorOnly = '[contenteditable], [draggable], [spellcheck], [data-document-caret-marker], .mc-page-break-guide';
        return {failures, editorOnly: exported.matches(editorOnly) || !!exported.querySelector(editorOnly)};
    }""", v['html'])
    assert typography['failures'] == [], typography['failures']
    assert not typography['editorOnly']
    if r.get('dataUrl'):
        assert base64.b64decode(r['dataUrl'].split(',',1)[1]).startswith(b'\x89PNG\r\n\x1a\n')
    else:
        assert r['method']=='client-svg-foreignobject-backend-rasterize'
        svg=base64.b64decode(r['svgDataUrl'].split(',',1)[1]);assert b'Hello world' in svg
        ET.fromstring(svg)
    assert page.evaluate('s.getState()')==before

def test_pdf_proof_refuses_endless_mode(page):
    page.add_script_tag(path=str(CAPTURE))
    page.evaluate("s.setLayout({...s.getState().layout,view:{...s.getState().layout.view,mode:'endless'}})")
    assert page.evaluate("""McelDocumentPdfSurfaceCapture.capture(s,document.querySelector("[data-mcel-document-surface]")).then(()=>false,e=>String(e).includes('PDF_PROOF_PAGED_MODE_REQUIRED'))""")

def test_existing_pdf_download_still_uses_canonical_backend(page):
    open_sample(page)
    before=page.evaluate('s.getState()')
    with page.expect_download(timeout=10000) as download:
        page.locator('[data-mcel-node="surface-node:document.export-pdf"] button').click(timeout=5000)
    assert Path(download.value.path()).read_bytes().startswith(b'%PDF-1.4')
    url,payload=page.evaluate('calls.at(-1)')
    assert url.endswith('/export/pdf')
    assert payload['contentHtml']==before['html'] and payload['pages']
    assert page.evaluate('s.getState()')==before
