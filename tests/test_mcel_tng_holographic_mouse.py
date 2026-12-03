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


def assert_gaze_gap(matrix, angle, x, y, width):
    # Independent geometric projection of the nose support point.
    r = math.radians(angle)
    pitch = math.radians(35 + 35*math.cos(r))
    c, sn, cp, sp = math.cos(r), math.sin(r), math.cos(pitch), math.sin(pitch)
    heading = math.atan2(sp*c, sn)
    u = (math.cos(heading), math.sin(heading))
    right, down = (c, 0, sn), (-sp*sn, -cp, sp*c)
    direction = tuple(u[0]*a + u[1]*b for a, b in zip(right, down))
    radii = (.065, .052, .048)
    support = math.sqrt(sum((a*b)**2 for a, b in zip(direction, radii)))
    nose = tuple(a + d*b*b/support for a, d, b in zip((0,.06,.815), direction, radii))
    nx, ny = [64*.43*sum(a*b for a,b in zip(nose, row)) for row in (right, down)]
    m = [float(v) for v in matrix.split(',')]
    px, py = 32+m[12]+m[0]*nx+m[4]*ny, 32+m[13]+m[1]*nx+m[5]*ny
    dx, dy = x-px, y-py
    assert 4 <= math.hypot(dx, dy) <= 5
    gx, gy = m[0]*u[0]+m[4]*u[1], m[1]*u[0]+m[5]*u[1]
    assert abs(dx*gy-dy*gx) < .01 and dx*gx+dy*gy > 0
    target = math.radians(max(-1,min(1,2*x/width-1))*80)
    heading_target = math.atan2(math.sin(math.radians(35+35*math.cos(target)))*math.cos(target),math.sin(target))
    assert abs(gx-math.cos(heading_target)) < .001 and abs(gy-math.sin(heading_target)) < .001
    # The actual nose is on the inward side of the pointer, not outside it.
    if x < width/2-1:
        assert px > x and gx < 0
    elif x > width/2+1:
        assert px < x and gx > 0
    assert py < y and gy > 0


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
                angle = max(-80, min(80, math.floor((2*x/1280-1)*16+.5)*5))
                result = button.evaluate("""(el,image)=>{
                  const surface=document.querySelector('[data-mcel-tng-holographic-mouse-surface]');
                  const s=getComputedStyle(surface);
                  return {correct:s.backgroundImage===`url("${image}")`,
                    preserved:!getComputedStyle(el).backgroundImage.includes(image),
                    size:s.backgroundSize,rect:surface.getBoundingClientRect().toJSON(),
                    matrix:new DOMMatrix(s.transform).toFloat64Array().join(","),
                    count:document.querySelectorAll('[data-mcel-tng-holographic-mouse-surface]').length,
                    fixed:s.position==='fixed',noninteractive:s.pointerEvents==='none'&&surface.inert,
                    independent:surface.parentElement===document.body};
                }""", images[(angle+80)//5])
                assert result['correct'] and result['preserved'], (label,result)
                assert result['fixed'] and result['noninteractive'] and result['independent']
                assert result['size']=='64px 64px' and result['count']==1
                assert_gaze_gap(result['matrix'], angle, x, y, 1280)
                assert page.evaluate("([x,y])=>!!document.elementFromPoint(x,y)?.closest('button')", [x,y])
                y = bounds['y'] + 2
                page.mouse.move(x,y)
                page.wait_for_timeout(90)
                assert page.locator(f'[{MARK}]').bounding_box()['y'] < bounds['y']
            # Verify pointer motion on an existing button does not mutate
            # its semantic style/class attributes; idle glitter stays unallocated.
            page.evaluate('holoMutations.length=0')
            for d in range(-12, 13, 3):
                page.mouse.move(x+d, y)
                page.wait_for_timeout(25)
            assert page.evaluate('holoMutations') == []
            assert page.locator('[data-mcel-tng-oil-layer]').count() == 0
            assert not page.locator('[data-mcel-tng-localized-glitter]').is_visible()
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
