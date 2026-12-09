"""WS09C1: existing-site conservation and block admission.

Default tests run Chromium with the explicitly labeled WS03 protocol double.
MCEL_WS09C1_LIVE_GRAPES=1 additionally exercises the actual pinned engine.
No production website, deployment, or database is written.
"""
import hashlib
import os
import shutil
from pathlib import Path

import pytest

from main_computer.website_project_manifest import read_website_project_files
from test_mcel_web_studio_ws02 import BASE, call
from test_mcel_web_studio_ws03 import (CDN, ICON_CSS, ICON_FONT, ENGINE_DOUBLE, TEST_URL,
                                      is_editor_resource, _navigation_evidence, _write_navigation_evidence)

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / 'main_computer/web/applications/scripts/mcel-web-studio-design.js'
HOST = TEST_URL
SITES = ('hub-site', 'johnrraymond')
BLOCKS = ('ws-section', 'ws-text', 'ws-heading', 'ws-hero', 'ws-features', 'ws-split', 'ws-cta', 'ws-blog', 'ws-blog-post', 'ws-footer')


def inventory(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file() and not p.is_symlink()}


def copy_site(tmp_path, site):
    source = ROOT / 'runtime/websites' / site
    assert source.is_dir(), f'Missing existing-site witness: {site}'
    dest = tmp_path / 'runtime/websites' / site
    shutil.copytree(source, dest, symlinks=True)
    # Use the actual shared runtime sources, not an empty fixture runtime.
    runtimes = ROOT / 'deploy/local-platform/site-runtimes'
    shutil.copytree(runtimes, tmp_path / 'deploy/local-platform/site-runtimes')
    return source, dest


# Compare tags, meaningful text and every original attribute, ignoring formatting
# whitespace and extra GrapesJS-generated element IDs. Class order is not semantic.
COMPARE = r'''([original,edited,replacement])=>{
 const parse=s=>{const t=document.createElement('template');t.innerHTML=McelWebStudioDesign.splitDocument(s).body;return t.content;};
 const a=parse(original),b=parse(edited);
 a.querySelector('h1').textContent=replacement;
 const normalize=s=>s.replace(/\s+/g,' ').trim();
 function check(x,y,path){
   if(x.nodeType!==y.nodeType)return path+': node type';
   if(x.nodeType===3||x.nodeType===8)return normalize(x.data)===normalize(y.data)?null:path+': text';
   if(x.nodeType===1){
     if(x.localName!==y.localName)return path+': tag '+x.localName+' != '+y.localName;
     for(const {name,value} of x.attributes){
       const other=y.getAttribute(name);
       if(name==='class'?value.split(/\s+/).sort().join(' ')!==String(other||'').split(/\s+/).sort().join(' '):other!==value)return path+': attribute '+name;
     }
     for(const {name} of y.attributes)if(!x.hasAttribute(name)&&name!=='id')return path+': unexpected '+name;
   }
   const kids=n=>[...n.childNodes].filter(c=>c.nodeType!==3||normalize(c.data));
   const l=kids(x),r=kids(y);
   if(l.length!==r.length)return path+': children '+l.length+' != '+r.length;
   for(let i=0;i<l.length;i++){const mismatch=check(l[i],r[i],path+'/'+i);if(mismatch)return mismatch;}
   return null;
 }
 return check(a,b,'body');
}'''


def workflow(tmp_path, site, actual):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    source, dest = copy_site(tmp_path, site)
    original_bytes = inventory(source)
    before = inventory(dest)
    original = read_website_project_files(tmp_path, site)
    with sync_playwright() as pw:
        browser, browser_source = launch_semantic_browser(pw)
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        evidence, mark = _navigation_evidence(page, actual, browser_source, browser.version)
        evidence['site'] = site
        failure = None
        try:
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            # Use a stable HTTPS host, as in WS03A. No real host is contacted.
            hook = """<script>const append=document.head.append.bind(document.head);document.head.append=(...nodes)=>{for(const n of nodes)if(n.tagName==='SCRIPT'&&n.src.includes('/grapesjs/')){const loaded=n.onload;n.onload=(e)=>{const init=window.grapesjs.init.bind(window.grapesjs);window.grapesjs.init=(opts)=>{const editor=init(opts);window.wsTestEditor=editor;return editor;};loaded(e);};}return append(...nodes);};</script>"""
            html = '<!doctype html><html><head>'+hook+'</head><body><div id="design"></div></body></html>'
            served = False
            def host_route(route):
                nonlocal served
                if not served and route.request.is_navigation_request():
                    served = True
                    route.fulfill(status=200, content_type='text/html', body=html)
                else:
                    mark('unexpected-host-request', url=route.request.url)
                    route.abort()
            page.route(HOST, host_route)
            if not actual:
                def assets(route):
                    css = route.request.url.endswith('.css')
                    route.fulfill(status=200, content_type='text/css' if css else 'text/javascript', headers={'Access-Control-Allow-Origin':'*'}, body='' if css else ENGINE_DOUBLE)
                page.route(CDN+'**', assets)
                page.route(ICON_CSS, assets)
            # Only the synthetic host and exact pinned editor-chrome resources
            # may load. The same CDN URL in an authored canvas is not admitted.
            unexpected = []
            def observe_request(r):
                if r.url.startswith(('http:', 'https:')) and r.url != HOST and not is_editor_resource(r, page.main_frame):
                    unexpected.append(r.url)
            page.on('request', observe_request)
            if actual:
                page.goto(HOST, wait_until='load')
                assert served
            else:
                page.set_content(html, wait_until='load')
            page.add_script_tag(content=DESIGN.read_text(encoding='utf-8'))
            page.evaluate('window.design=McelWebStudioDesign.create({host:()=>document.getElementById("design")})')
            page.evaluate('v=>design.open(v)', {'site':site,'html':original['html'],'css':original['css']})
            assert page.evaluate('window.grapesjs.version') == '0.22.14'
            assert page.locator(f'link[href="{ICON_CSS}"]').count() == 1
            assert not page.evaluate('''url=>[...wsTestEditor.Canvas.getDocument().querySelectorAll('link')].some(el=>el.href===url)''', ICON_CSS)
            assert page.evaluate('!!wsTestEditor.Canvas.getDocument().head.querySelector("[data-web-studio-design-policy]")')
            assert page.evaluate('design.changed()') is False
            assert page.evaluate('s=>design.serialize(s)',site) == {'html':original['html'],'css':original['css']}
            assert inventory(dest) == before
            # Validate catalog after registration, not merely source literals.
            catalog = page.evaluate('''ids=>Object.fromEntries(ids.map(id=>{const e=wsTestEditor;const b=e.testBlocks?e.testBlocks.get(id):e.BlockManager.get(id);return [id,e.testBlocks?b.content:b.get('content')];}))''',list(BLOCKS))
            assert set(catalog) == set(BLOCKS)
            assert page.evaluate('''blocks=>{const p=id=>{const t=document.createElement('template');t.innerHTML=blocks[id];return t.content;};return p('ws-hero').querySelectorAll('h1,img').length===2&&p('ws-split').querySelectorAll('img,h2').length===2&&p('ws-features').querySelectorAll('.mc-feature').length===3&&!!p('ws-blog').querySelector('[data-mc-widget="blog-list"][data-source-ref="blog.posts"][data-limit="3"] .mc-blog-widget__items[data-mc-blog-posts] .mc-blog-widget__placeholder')&&!!p('ws-blog-post').querySelector('[data-mc-widget="blog-post-viewer"][data-route-prefix="/blog/"] [data-mc-blog-post-viewer] .mc-blog-post-widget__empty')&&Object.values(blocks).every(b=>{McelWebStudioDesign.splitDocument(b);return true;});}''',catalog)
            if not actual:
                # Verify layout and image decoding in real Chromium even when
                # the GrapesJS dependency is unavailable. This is not engine parity.
                page.evaluate("""blocks=>{const mount=document.createElement('div');mount.id='catalog-check';mount.style.width='1100px';mount.innerHTML=blocks['ws-hero']+blocks['ws-split']+blocks['ws-features'];document.body.append(mount);}""", catalog)
                page.wait_for_function("""()=>[...document.querySelectorAll('#catalog-check img')].every(i=>i.complete&&i.naturalWidth>0)""")
                assert page.evaluate("""()=>{const e=document.querySelector('#catalog-check .mc-feature-grid');return getComputedStyle(e).gridTemplateColumns.split(' ').length===3;}""")
                page.evaluate("document.getElementById('catalog-check').style.width='320px'")
                assert page.evaluate("""()=>{const e=document.querySelector('#catalog-check .mc-feature-grid');return getComputedStyle(e).gridTemplateColumns.split(' ').length===1;}""")
                page.evaluate("document.getElementById('catalog-check').remove()")
            # The actual engine changes a component, not an HTML string supplied
            # to the editor wholesale. The default double only proves contract.
            replacement = 'WS09C1 disposable headline'
            if actual:
                page.evaluate('text=>{const h=wsTestEditor.getWrapper().find("h1")[0];if(!h)throw Error("No headline component");h.components(text);}', replacement)
            else:
                page.evaluate('text=>{const t=document.createElement("template");t.innerHTML=wsTestEditor.getHtml();t.content.querySelector("h1").textContent=text;wsTestEditor.setComponents(t.innerHTML);}',replacement)
            assert page.evaluate('design.changed()') is True
            staged = page.evaluate('s=>design.serialize(s)',site)
            assert staged['html'].split('<body',1)[0] == original['html'].split('<body',1)[0]
            assert staged['html'].count('<body>') == original['html'].count('<body>')
            assert staged['css'] == original['css'], 'Headline edit must not replace the stylesheet'
            assert page.evaluate(COMPARE,[original['html'],staged['html'],replacement]) is None
            assert inventory(dest) == before
            status, saved = call(tmp_path, BASE+'/save', {'site_id':site,'revision':original['revision'],'files':{'html':staged['html']}})
            assert status == 200, saved
            assert saved['revision'] != original['revision']
            assert page.evaluate(COMPARE,[original['html'],saved['html'],replacement]) is None
            for key in ('js','builder','css'):
                assert saved[key] == original[key], key
            # Compare the persistence payload, not the HTTP success envelope.
            assert saved['ok'] is True
            persisted = {key: value for key, value in saved.items() if key != 'ok'}
            assert read_website_project_files(tmp_path, site) == persisted
            saved_bytes = inventory(dest)
            # Add blocks to a disposable draft. Verify real GrapesJS renders
            # the layout and data images, not just that a string was registered.
            if actual:
                page.evaluate('''blocks=>{for(const id of ['ws-hero','ws-features','ws-split','ws-cta','ws-blog','ws-blog-post','ws-footer'])wsTestEditor.addComponents(blocks[id]);}''',catalog)
                page.wait_for_function('''()=>{const d=wsTestEditor.Canvas.getDocument();return [...d.querySelectorAll('img')].length>=2&&[...d.querySelectorAll('img')].every(i=>i.complete&&i.naturalWidth>0);}''')
                assert page.evaluate('''()=>{const d=wsTestEditor.Canvas.getDocument();const blocks=[...d.querySelectorAll('.mc-hero,.mc-split,.mc-feature-grid')].filter(e=>e.style.display==='grid'||d.defaultView.getComputedStyle(e).display==='grid');return blocks.length>=3;}''')
                after_blocks = page.evaluate('s=>design.serialize(s)',site)
                assert 'data-mc-blog-post-viewer' in after_blocks['html'] and 'data:image/png;base64,' in after_blocks['html']
                assert read_website_project_files(tmp_path, site) == persisted
                assert inventory(dest) == saved_bytes, "Block insertion persisted an unsaved draft"
            page.evaluate('design.dispose()')
            assert page.evaluate('design.active()') is False
            assert page.locator('[data-web-studio-canvas]').count() == 0
            assert page.locator('link[href*="/grapesjs/0.22.14/"]').count() == 0
            assert page.locator(f'link[href="{ICON_CSS}"]').count() == 0
            assert not unexpected, unexpected
            assert not any(e['kind']=='unexpected-host-request' for e in evidence['events']), evidence
            assert not errors, errors
        except BaseException as exc:
            failure = exc
            raise
        finally:
            try:
                if actual or failure: _write_navigation_evidence(page,evidence,failure)
            finally: browser.close()
            assert inventory(source)==original_bytes, 'Original website changed'


@pytest.mark.parametrize('site', SITES)
def test_existing_site_visual_contract_double(tmp_path, site):
    workflow(tmp_path, site, False)


@pytest.mark.skipif(os.environ.get('MCEL_WS09C1_LIVE_GRAPES')!='1',reason='Actual pinned GrapesJS requires explicitly enabled CDN access')
@pytest.mark.parametrize('site', SITES)
def test_existing_site_actual_grapes(tmp_path, site):
    workflow(tmp_path, site, True)


def test_editor_dependency_admission():
    from types import SimpleNamespace
    host, canvas = object(), object()
    def admitted(url, kind, frame=host, method='GET', navigation=False):
        return is_editor_resource(SimpleNamespace(url=url, resource_type=kind, frame=frame,
                    method=method, is_navigation_request=lambda: navigation), host)
    for url, kind in ((CDN+'css/grapes.min.css','stylesheet'), (CDN+'grapes.min.js','script'),
                      (ICON_CSS,'stylesheet'), (ICON_FONT,'font')):
        assert admitted(url,kind)
        assert not admitted(url,kind,frame=canvas)
        assert not admitted(url,kind,method='POST')
        assert not admitted(url,kind,navigation=True)
        assert not admitted(url+'#unexpected',kind)
    assert not admitted(ICON_CSS,'script')
    assert not admitted(CDN+'other.js','script')
    assert not admitted('https://cdnjs.cloudflare.com/ajax/libs/font-awesome/4.7.0/other.css','stylesheet')
