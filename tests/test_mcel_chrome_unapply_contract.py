from pathlib import Path
import shutil
import pytest
from playwright.sync_api import sync_playwright
SCRIPTS=Path(__file__).resolve().parents[1]/'main_computer/web/applications/scripts'
@pytest.fixture
def page():
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True, executable_path=shutil.which('chromium') or None)
        page=browser.new_page()
        page.set_content('<main id="a" style="--mcel-tng-rail-primary: red !important; color:black"><section><button>Run</button></section></main><main id="b"><section><button>Run</button></section></main>')
        page.add_script_tag(path=str(SCRIPTS/'mcel-semantic-chrome-presentation-law.js'))
        page.add_script_tag(path=str(SCRIPTS/'mcel-unified-presentation-controller.js'))
        page.evaluate('''()=>{window.a=document.querySelector('#a');window.b=document.querySelector('#b');window.law=McelSemanticChromePresentationLaw;window.tng='chrome-tng-side-rails';window.vulcan='chrome-vulcan';window.bridge={observeRuntimePresentationTargets:({root})=>({status:'source-bound',targets:[{kind:'region',element:root.querySelector('section'),role:'workspace'}]})};window.styleLaw={themePaletteFor:theme=>Object.fromEntries(['primary','inset','glass','phosphor'].map(n=>['--mcel-theme-chrome-'+n,theme==='theme-civic'?'#dddddd':'#aabbcc']))};window.apply=(root,profile,theme='theme-machine')=>law.apply({root,profile,theme,ir:{application:{appId:'probe'}},bridge,styleLaw});window.tree=e=>({tag:e.tagName,attrs:e.getAttributeNames().sort().map(n=>[n,n==='style'?[...e.style].sort().map(k=>[k,e.style.getPropertyValue(k),e.style.getPropertyPriority(k)]):e.getAttribute(n)]),children:[...e.children].map(tree),text:e.textContent});window.state=()=>JSON.stringify({a:tree(a),b:tree(b),head:[...document.head.children].filter(e=>e.tagName!=='SCRIPT').map(e=>e.outerHTML),decor:[...document.body.children].filter(e=>e!==a&&e!==b&&e.tagName!=='SCRIPT').map(e=>e.outerHTML),adopted:document.adoptedStyleSheets.length});window.paint=root=>JSON.stringify([root,...root.querySelectorAll('button')].map(e=>{const s=getComputedStyle(e);return [s.color,s.backgroundColor,s.borderRadius,s.colorScheme]}));}''')
        yield page
        browser.close()

def test_transitions(page):
    result=page.evaluate('''()=>{const base=state();let checks=[];for(const theme of ['theme-machine','theme-civic'])for(const target of [tng,vulcan]){checks.push(apply(a,target,theme).status==='applied');const expected=paint(a);checks.push(law.unapply(a).status==='unapplied',state()===base);checks.push(apply(a,target===tng?vulcan:tng,theme).status==='applied',apply(a,target,theme).status==='applied',paint(a)===expected,law.unapply(a).status==='unapplied',state()===base);}apply(a,tng);apply(b,tng);law.unapply(a);checks.push(!!document.getElementById('mcel-lab-tng-side-rails-css'));law.unapply(b);checks.push(state()===base);for(let i=0;i<10;i++)checks.push(apply(a,i%2?tng:vulcan).status==='applied');law.unapply(a);checks.push(state()===base);return checks;}''')
    assert all(result),result

@pytest.mark.parametrize('fault',['MutationObserver','ResizeObserver','matchMedia'])
def test_failed_mount_cleanup(page,fault):
    result=page.evaluate('''fault=>{const before=state(),original=window[fault];window[fault]=function(){throw Error('injected');};const result=apply(a,tng);window[fault]=original;return [result.status,result.rollback,state()===before];}''',fault)
    assert result==['refused','unapplied',True],result

def test_failed_cleanup_refuses_incoming(page):
    result=page.evaluate('''()=>{const before=state();apply(a,tng);const overlay=document.querySelector('[data-mcel-tng-stationary-glass]');const remove=overlay.remove;overlay.remove=()=>{throw Error('injected');};const fail=apply(a,vulcan);const incoming=!!document.getElementById('mcel-lab-vulcan-css');overlay.remove=remove;const retry=apply(a,vulcan);const final=law.unapply(a);return [fail.status,incoming,retry.status,final.status,state()===before];}''')
    assert result==['refused',False,'applied','unapplied',True],result

def test_controller_gate(page):
    result=page.evaluate('''()=>{const ctl=McelUnifiedPresentationController,events=[];window.McelSemanticPresentationBridge=bridge;window.McelLabStyleLaw=styleLaw;window.McelSemanticColorPresentation={mount:()=>({status:'applied',report:()=>({status:'applied'})})};window.McelSemanticFormPresentationLaw={apply:()=>({status:'applied-in-isolated-lab-frame'})};window.McelSemanticChromePresentationLaw={apply:input=>{events.push('apply:'+input.profile);return law.apply(input)},unapply:root=>{events.push('unapply');return law.unapply(root)}};ctl.mountOperationalColor({root:a});ctl.applyOperationalPresentation({root:a,appId:'probe',ir:{},profiles:{theme:'theme-machine',form:'form-current',chrome:tng}});events.length=0;const overlay=document.querySelector('[data-mcel-tng-stationary-glass]'),remove=overlay.remove;overlay.remove=()=>{throw Error('injected cleanup')};const fail=ctl.setPreferredChrome(vulcan),first=[...events];overlay.remove=remove;events.length=0;const retry=ctl.setPreferredChrome(vulcan),second=[...events];ctl.release(a);return [fail.status,fail.phase,first,retry.status,second];}''')
    assert result==['refused','unapply',['unapply'],'applied',['unapply','apply:chrome-vulcan']],result


def test_stationary_glass_dynamic_boundary_and_cleanup(page):
    page.evaluate("""()=>{const e=document.createElement('div');e.id='native-boundary';e.setAttribute('data-mcel-chrome-exclusion','');e.style.cssText='width:100px;height:40px';a.querySelector('section').append(e);if(apply(a,tng).status!=='applied')throw Error('TNG mount refused');}""")
    glass=page.locator('[data-mcel-tng-stationary-glass]')
    page.wait_for_function("document.querySelector('[data-mcel-tng-stationary-glass]')?.style.clipPath.includes('evenodd')")
    before=glass.evaluate('e=>e.style.clipPath')
    page.evaluate("document.querySelector('#native-boundary').style.width='180px'")
    page.wait_for_function("before=>document.querySelector('[data-mcel-tng-stationary-glass]')?.style.clipPath!==before",arg=before)
    page.evaluate("document.querySelector('#native-boundary').removeAttribute('data-mcel-chrome-exclusion')")
    page.wait_for_function("document.querySelector('[data-mcel-tng-stationary-glass]')?.style.clipPath==='none'")
    assert page.evaluate('law.unapply(a).status')=='unapplied'
    assert glass.count()==0
