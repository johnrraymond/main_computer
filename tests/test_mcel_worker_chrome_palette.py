"""Worker's retained wallet markup consumes a reversible effective palette.

Uses the production compatibility HTML/CSS, Worker renderer's inline CSS,
shared workbench CSS, Chrome Law, and Theme palettes. The source-bound
bridge is stubbed; no wallet or network operations are executed.
"""
from pathlib import Path
import shutil
import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'main_computer/web/applications'

@pytest.mark.parametrize('theme', ['theme-machine', 'theme-civic'])
def test_worker_wallet_palette_and_chrome_reversal(theme):
    worker = (ROOT / 'main_computer/mcel_worker_application.py').read_text(encoding='utf-8')
    inline = worker.split('{wallet_css}', 1)[1].split('</style>', 1)[0].replace('{{', '{').replace('}}', '}')
    wallet = (WEB / 'apps/worker-wallet-compat.html').read_text(encoding='utf-8')
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=shutil.which('chromium') or None)
        try:
            page = browser.new_page()
            page.set_content('''<body class="mcel-workbench-page"><main id="root" data-mcel-presentation="expert" data-mcel-semantic-color-full="true"><section data-mcel-purpose="workspace">
            <div data-collection data-mcel-radio-choices><label id="unselected" data-record-key="none" data-mcel-radio-choice aria-selected="false"><input type="radio" name="hub"><span data-record-field="label">None</span></label><label id="selected" data-record-key="testnet" data-mcel-radio-choice aria-selected="true"><input type="radio" name="hub" checked><span data-record-field="label">Testnet</span></label></div>
            <section class="mcel-worker-wallet-compat is-visible">'''+wallet+'''</section></section><section data-mcel-purpose="inspection"><dl data-mcel-operation-fields><dt>Selected Network</dt><dd>testnet</dd></dl></section></main></body>''')
            for filename in ('mcel-semantic-workbench.css', 'mcel-worker-wallet.css'):
                page.add_style_tag(path=str(WEB / 'styles' / filename))
            page.add_style_tag(content=inline)
            for filename in ('mcel-contract.js', 'mcel-law-registry.js', 'mcel-style-law.js', 'mcel-semantic-chrome-presentation-law.js'):
                page.add_script_tag(path=str(WEB / 'scripts' / filename))
            result = page.evaluate('''theme=>{
              const root=document.querySelector('#root');
              const law=McelSemanticChromePresentationLaw,styleLaw=McelLabStyleLaw;
              const colors=styleLaw.themePaletteFor(theme);
              const themeSheet=document.createElement('style');
              // Exact token emission mechanism used by semantic Color Law.
              themeSheet.textContent='@layer mcel-semantic-color-canonical{[data-mcel-semantic-color-full]{'+Object.entries(colors).map(([k,v])=>`${k}:${v}!important;`).join('')+'}}';
              document.head.append(themeSheet);
              const bridge={observeRuntimePresentationTargets:()=>({status:'source-bound',targets:[...root.children].map(element=>({element,kind:'region',role:element.dataset.mcelPurpose}))})};
              const apply=profile=>law.apply({root,ir:{application:{appId:'worker'}},bridge,theme,styleLaw,profile});
              const selectors=['.worker-wallet-compat-header strong','.worker-card','.worker-card h4','.worker-card-note','.worker-bridge-status-grid dt','.worker-bridge-status-grid dd','#worker-connect-wallet','#worker-recovery-email-input','#selected','#selected span','#unselected span','[data-mcel-operation-fields] dt'];
              const paint=()=>selectors.map(selector=>{const e=root.querySelector(selector),s=getComputedStyle(e);return {selector,color:s.color,bg:s.backgroundColor}});
              const tokens=()=>Object.keys(colors).map(k=>getComputedStyle(root).getPropertyValue(k).trim());
              const initialTokens=tokens(),before=paint(),button=root.querySelector('#worker-connect-wallet');
              const statuses=[apply('chrome-vulcan').status];const fresh=paint();
              statuses.push(law.unapply(root).status);const restored=JSON.stringify(paint())===JSON.stringify(before)&&JSON.stringify(tokens())===JSON.stringify(initialTokens);
              statuses.push(apply('chrome-tng-side-rails').status,apply('chrome-vulcan').status);
              const switched=paint();
              const input=root.querySelector('#worker-recovery-email-input');input.value='preserve@example.com';
              const selected=root.querySelector('#selected input');
              statuses.push(law.unapply(root).status);
              return {statuses,fresh,switched,restored,finalTokens:JSON.stringify(tokens())===JSON.stringify(initialTokens),preserved:button===root.querySelector('#worker-connect-wallet')&&input.value==='preserve@example.com'&&selected.checked};
            }''',theme)
            assert all(s in ('applied','unapplied') for s in result['statuses']), result
            assert result['restored'] and result['finalTokens'] and result['preserved'],result
            assert result['fresh']==result['switched'],result
            by_selector={r['selector']:r for r in result['fresh']}
            assert by_selector['.worker-card']['bg']=='rgb(255, 255, 255)',result
            assert by_selector['#selected']['bg']=='rgb(236, 236, 238)',result
            for selector in ['.worker-wallet-compat-header strong','.worker-card h4','#worker-connect-wallet','#selected span','#unselected span']:
                assert by_selector[selector]['color']=='rgb(32, 33, 35)',result
            assert by_selector['.worker-bridge-status-grid dt']['color']=='rgb(96, 99, 106)',result
            assert by_selector['[data-mcel-operation-fields] dt']['color']=='rgb(96, 99, 106)',result
        finally:
            browser.close()
