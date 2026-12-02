"""Native, source-bound gold holographic pointer acceptance (no live effects)."""
import base64
import json
import math
import re
import struct
from pathlib import Path

from playwright.sync_api import sync_playwright
from main_computer.mcel_semantic_other_apps_host import render_semantic_page
from tools.mcel_phase2b_browser import launch_semantic_browser

ROOT = Path(__file__).resolve().parents[1]
CHROME = ROOT / 'main_computer/web/applications/scripts/mcel-semantic-chrome-presentation-law.js'
PROFILE = '[data-mcel-semantic-chrome="chrome-tng-side-rails"]'
MARK = 'data-mcel-tng-holographic-mouse-surface'


def atlas():
    source = CHROME.read_text(encoding='utf-8')
    return json.loads(re.search(r'const holographicMouseAtlas = Object.freeze\((\[.*?\])\);', source, re.S)[1])


def test_baked_optical_atlas_and_shared_pointer_authority():
    images = atlas()
    assert len(images) == len(set(images)) == 33
    for image in images:
        png = base64.b64decode(image.split(',', 1)[1])
        assert png[:8] == b'\x89PNG\r\n\x1a\n'
        assert struct.unpack('>II', png[16:24]) == (64, 64)
    source = CHROME.read_text(encoding='utf-8')
    impl = source[source.index('function mountHolographicMouse('):source.index('function mountPointerGlow(')]
    assert 'pointermove' not in impl
    assert all(x not in impl for x in ('toDataURL', 'createImageData', 'requestAnimationFrame', 'fft('))
    assert 'hologram.illuminate(hit,x,y)' in source
    assert 'hologram.clear()' in source


def test_native_monitoring_unclipped_angles_and_cleanup():
    images = atlas()
    with sync_playwright() as pw:
        browser, _ = launch_semantic_browser(pw)
        try:
            page = browser.new_page(viewport={'width': 1280, 'height': 880})
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.evaluate("window.fetch=async()=>({ok:false,status:503,json:async()=>({error:{code:'MCEL_TEST_INERT_PORT'}})})")
            page.set_content(render_semantic_page('task-manager', ROOT, promoted=True, initial_view='server-processes'))
            page.wait_for_selector(PROFILE)
            page.evaluate('''() => {
              window.holoMutations=[];
              window.holoObserver=new MutationObserver(rs=>{
                for(const r of rs)if(r.target.matches('button,input,textarea,select,[role=button]'))
                  holoMutations.push(r.attributeName);
              });
              holoObserver.observe(document.querySelector('[data-mcel-semantic-chrome="chrome-tng-side-rails"]'),
                {subtree:true,attributes:true,attributeFilter:['style','class']});
            }''')
            # Use real Monitoring controls, without invoking their effects.
            root = page.locator(PROFILE)
            for label in ('Pause automatic refresh', 'Refresh', 'Reset inputs'):
                button = root.get_by_role('button', name=label, exact=True)
                bounds = button.bounding_box()
                assert bounds
                x = bounds['x'] + bounds['width'] * .5
                y = bounds['y'] + bounds['height'] * .5
                page.mouse.move(x, y)
                page.wait_for_selector(f'[{MARK}]', state='visible')
                # Wait for the pointer frame to settle before sampling.
                page.wait_for_timeout(90)
                angle = max(-80, min(80, math.floor((1-2*x/1280)*16+.5)*5))
                result = button.evaluate("""(el,image)=>{
                  const surface=document.querySelector('[data-mcel-tng-holographic-mouse-surface]');
                  const s=getComputedStyle(surface);
                  return {correct:s.backgroundImage===`url("${image}")`,
                    preserved:!getComputedStyle(el).backgroundImage.includes(image),
                    size:s.backgroundSize,rect:surface.getBoundingClientRect().toJSON(),
                    count:document.querySelectorAll('[data-mcel-tng-holographic-mouse-surface]').length,
                    fixed:s.position==='fixed',noninteractive:s.pointerEvents==='none'&&surface.inert,
                    independent:surface.parentElement===document.body};
                }""", images[(angle+80)//5])
                assert result['correct'] and result['preserved'], (label,result)
                assert result['fixed'] and result['noninteractive'] and result['independent']
                assert result['size']=='64px 64px' and result['count']==1
                nx = .5 + .43*.67*math.sin(math.radians(angle))
                ny = .5 - .43*.11
                assert abs(result['rect']['left'] + nx*64 - x) <= 1
                assert abs(result['rect']['top'] + ny*64 - y) <= 1
                assert page.evaluate("([x,y])=>!!document.elementFromPoint(x,y)?.closest('button')", [x,y])
                y = bounds['y'] + 2
                page.mouse.move(x,y)
                page.wait_for_timeout(90)
                assert page.locator(f'[{MARK}]').bounding_box()['y'] < bounds['y']
            # Verify pointer motion on an existing button does not mutate
            # its semantic style/class attributes; existing glitter is intact.
            page.evaluate('holoMutations.length=0')
            for d in range(-12, 13, 3):
                page.mouse.move(x+d, y)
                page.wait_for_timeout(25)
            assert page.evaluate('holoMutations') == []
            assert page.locator('[data-mcel-tng-oil-layer]').count() == 17
            # Leaving the page clears the hologram; no sticky background.
            page.evaluate("window.dispatchEvent(new Event('blur'))")
            assert not page.locator(f'[{MARK}]').is_visible()
            page.mouse.move(x+5, y)
            page.wait_for_selector(f'[{MARK}]')
            root.evaluate('el=>McelSemanticChromePresentationLaw.clear(el)')
            assert page.locator(f'[{MARK}]').count() == 0
            assert page.evaluate('''() => !document.adoptedStyleSheets.some(s=>
              [...s.cssRules].some(r=>r.selectorText?.includes('data-mcel-tng-holographic-mouse-target')))''')
            assert not errors, errors
        finally:
            browser.close()
