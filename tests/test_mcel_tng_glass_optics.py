"""Regression for the native Chrome-owned horizontal LCD and secondary acquisition glitter."""
from pathlib import Path
import shutil
import pytest
from playwright.sync_api import sync_playwright
from main_computer.mcel_worker_application import render_worker_page

ROOT = Path(__file__).resolve().parents[1]
CHROME = '[data-mcel-semantic-chrome="chrome-tng-side-rails"]'
GLASS = '[data-mcel-tng-optical-glass]'
LCD = '[data-mcel-tng-optical-lcd]'
LCD_HOST = '[data-mcel-tng-optical-lcd-host]'
GLITTER = '[data-mcel-tng-localized-glitter]'


@pytest.mark.parametrize('dpr', [1, 2])
def test_worker_horizontal_lcd_and_acquisition_glitter(dpr):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True,
            executable_path=shutil.which('chromium'),
            args=['--no-sandbox'],
        )
        try:
            page = browser.new_page(
                viewport={'width': 1280, 'height': 575},
                device_scale_factor=dpr,
            )
            errors = []
            page.on('pageerror', lambda exc: errors.append(str(exc)))
            page.set_content(
                render_worker_page(ROOT, canonical=True),
                wait_until='domcontentloaded',
            )
            page.wait_for_selector(GLASS)
            chrome = page.locator(CHROME)
            glass = page.locator(GLASS)
            assert page.locator('[data-mcel-tng-optical-ambient]').count() == 0
            assert page.locator('[data-mcel-tng-optical-spark]').count() == 0
            assert page.locator('[data-mcel-tng-optical-ray]').count() == 0
            assert page.locator('[data-mcel-tng-suspended-glints]').count() == 0
            assert glass.evaluate('e=>e.inert && getComputedStyle(e).pointerEvents==="none"')

            glitter = page.locator(GLITTER)
            assert glitter.count() == 1
            assert not glitter.is_visible()
            assert glitter.evaluate('e=>e.inert && getComputedStyle(e).pointerEvents==="none"')
            button = chrome.locator('button:visible:enabled').first
            # Capture the actual texture-generator draw calls before first hover.
            page.evaluate('''() => {
              const proto=CanvasRenderingContext2D.prototype, original=proto.fillRect;
              window.testOilParticles=[];
              proto.fillRect=function(x,y,w,h){
                const c=this.canvas;
                if((c.width===480&&c.height===320)||(c.width===384&&c.height===256))
                  window.testOilParticles.push({x,y,w,h,color:this.fillStyle,alpha:this.globalAlpha,blur:this.shadowBlur});
                return original.call(this,x,y,w,h);
              };
              window.restoreOilCapture=()=>{proto.fillRect=original;};
            }''')
            button.hover()
            page.wait_for_selector(LCD)
            lines = glass.locator(LCD)
            assert lines.count() == 8
            assert lines.first.evaluate(
                'e=>[e.width,e.height,getComputedStyle(e).imageRendering]'
            ) == [1, 575 * dpr, 'pixelated']
            assert page.locator('[data-mcel-tng-optical-ambient]').count() == 0
            assert page.locator('[data-mcel-tng-optical-spark]').count() == 0
            assert page.locator('[data-mcel-tng-optical-ray]').count() == 0

            page.evaluate(
                'window.testOpticalRaster=document.querySelector("[data-mcel-tng-optical-lcd]")'
            )
            bounds = button.bounding_box()
            page.mouse.move(bounds['x'] + bounds['width'] * 0.6, bounds['y'] + bounds['height'] * 0.5)
            page.wait_for_timeout(100)
            assert page.evaluate(
                'testOpticalRaster===document.querySelector("[data-mcel-tng-optical-lcd]")'
            )

            assert not glitter.is_visible()
            assert glitter.locator('[data-mcel-tng-oil-layer]').count() == 0
            assert page.evaluate('testOilParticles.length') == 0
            # Ordinary text inside the real canonical application root.
            chrome.evaluate("""root=>{
              const el=document.createElement('div');el.id='oil-text-witness';
              el.textContent='Alpha bravo charlie delta echo foxtrot';
              el.style.cssText='position:fixed;top:180px;left:180px;z-index:10000;'+
                'font:22px monospace;background:#222;color:white;user-select:text';
              root.append(el);
            }""")
            rect = page.locator('#oil-text-witness').bounding_box()
            x, y = rect['x']+2, rect['y']+rect['height']/2
            page.mouse.move(x,y)
            page.mouse.down()
            assert chrome.get_attribute('data-mcel-mouse-buffer') == 'acquiring'
            assert not glitter.is_visible()
            page.mouse.move(x+2,y)
            assert not glitter.is_visible()
            page.mouse.move(x+120,y,steps=12)
            page.wait_for_selector(GLITTER)
            assert chrome.get_attribute('data-mcel-mouse-buffer-dragging') == 'true'
            assert glitter.evaluate("""e=>{
              const r=e.getBoundingClientRect();
              const root=document.querySelector('[data-mcel-semantic-chrome="chrome-tng-side-rails"]').getBoundingClientRect();
              return r.width<=56.01 && r.height<=56.01 &&
                r.left>=Math.max(0,root.left)-.01 && r.right<=Math.min(innerWidth,root.right)+.01 &&
                r.top>=Math.max(0,root.top)-.01 && r.bottom<=Math.min(innerHeight,root.bottom)+.01;
            }""")
            assert glitter.get_attribute('data-mcel-tng-oil-density') == '20'
            assert glitter.locator('[data-mcel-tng-oil-layer]').count() == 17
            assert glitter.evaluate('e=>e.getAnimations({subtree:true}).length') == 33
            assert glitter.evaluate('e=>[getComputedStyle(e).opacity,getComputedStyle(e).filter,getComputedStyle(e).mixBlendMode]') == ['1', 'none', 'normal']
            assert chrome.evaluate('e=>McelSemanticChromePresentationLaw.setOilGlitter(e)') == {
                'alpha': 1, 'brightness': 1, 'radius': 28, 'density': 20}
            particles = page.evaluate('''() => {window.restoreOilCapture();return window.testOilParticles;}''')
            assert len(particles) == 210 + 16 * 148
            assert all(p['w'] == p['h'] == 2 and p['x'] % 1 == p['y'] % 1 == 0 and p['blur'] == 0 for p in particles)
            primaries = {'#ff0000', '#00ff00', '#0000ff'}
            colored = [p for p in particles if p['color'] in primaries]
            assert .04 <= len(colored) / len(particles) <= .06
            assert {p['color'] for p in colored} == primaries
            assert all(p['alpha'] >= .449 for p in colored)
            assert len({p['alpha'] for p in particles}) > 100
            assert glitter.evaluate(r'''e=>[...e.children].every(layer=>
              getComputedStyle(layer).imageRendering==='pixelated' &&
              layer.getAnimations().flatMap(a=>a.effect.getKeyframes()).every(k=>
                !k.transform || /^translate3d\(-?\d+px,\s*-?\d+px,\s*0(?:px)?\)$/.test(k.transform)))''')
            # Verify all baked textures decode and contain visible pigment.
            assert glitter.evaluate('''async e=>{
              for(const layer of e.children){
                const img=new Image();img.src=layer.style.backgroundImage.slice(5,-2);await img.decode();
                const c=document.createElement('canvas');c.width=img.width;c.height=img.height;
                const ctx=c.getContext('2d');ctx.drawImage(img,0,0);
                if(!ctx.getImageData(0,0,c.width,c.height).data.some((v,i)=>i%4===3&&v>0))return false;
              }
              return true;
            }''')
            page.evaluate('window.testOilLayer=document.querySelector("[data-mcel-tng-oil-layer]")')
            result = chrome.evaluate('''e=>McelSemanticChromePresentationLaw.setOilGlitter(e,
                {alpha:.65,brightness:2,radius:100,density:1})''')
            assert result == {'alpha': .65, 'brightness': 2, 'radius': 100, 'density': 20}
            assert glitter.evaluate('e=>[getComputedStyle(e).opacity,getComputedStyle(e).filter]') == ['0.65', 'brightness(2)']
            assert glitter.evaluate('e=>e.firstElementChild===testOilLayer')
            page.emulate_media(reduced_motion='reduce')
            page.wait_for_function('document.querySelector("[data-mcel-tng-localized-glitter]").getAnimations({subtree:true}).length===0')
            assert glitter.is_visible()
            page.emulate_media(reduced_motion='no-preference')
            page.wait_for_function('document.querySelector("[data-mcel-tng-localized-glitter]").getAnimations({subtree:true}).length===33')
            page.mouse.up()
            page.wait_for_selector(GLITTER,state='hidden')
            assert chrome.get_attribute('data-mcel-mouse-buffer') == 'ready'
            assert chrome.get_attribute('data-mcel-mouse-buffer-dragging') is None
            assert page.evaluate('McelMouseBuffer.get().inspect().populated')
            assert glitter.evaluate('e=>e.getAnimations({subtree:true}).every(a=>a.playState==="paused")')
            page.keyboard.press('Control+c')
            assert not glitter.is_visible()
            button.hover()
            assert not glitter.is_visible()
            page.mouse.down()
            page.mouse.move(bounds['x']+bounds['width']*.6,bounds['y']+bounds['height']*.5)
            page.mouse.up()
            assert not glitter.is_visible()
            page.mouse.move(x,y)
            page.mouse.down()
            page.mouse.move(x+100,y,steps=10)
            page.wait_for_selector(GLITTER)
            page.keyboard.press('Escape')
            page.wait_for_selector(GLITTER,state='hidden')
            page.mouse.up()
            button.hover()
            button.evaluate('e=>e.disabled=true')
            page.wait_for_function(
                'document.querySelector("[data-mcel-tng-optical-lcd-host]").style.display==="none"'
            )
            assert page.locator('[data-mcel-tng-optical-ambient]').count() == 0
            assert page.locator('[data-mcel-tng-optical-spark]').count() == 0
            assert page.locator('[data-mcel-tng-optical-ray]').count() == 0

            assert not glitter.is_visible()
            assert glitter.evaluate('e=>e.getAnimations({subtree:true}).every(a=>a.playState==="paused")')
            button.evaluate('e=>e.disabled=false')
            page.mouse.move(1, 1)
            page.wait_for_timeout(150)
            assert page.locator('[data-mcel-tng-optical-ambient]').count() == 0
            assert page.locator('[data-mcel-tng-optical-spark]').count() == 0
            assert page.locator('[data-mcel-tng-optical-ray]').count() == 0

            page.evaluate(f'McelSemanticChromePresentationLaw.clear(document.querySelector({CHROME!r}))')
            assert glass.count() == 0
            assert glitter.count() == 0
            assert page.locator('[data-mcel-tng-optical-style]').count() == 0
            assert errors == [], errors
        finally:
            browser.close()
