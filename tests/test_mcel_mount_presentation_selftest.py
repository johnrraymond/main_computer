"""One common MCEL presentation self-test, real Law failure and recovery."""
from pathlib import Path
import shutil
import json
import pytest
from main_computer.mcel_wallet_application import render_wallet_page
from main_computer.mcel_onlyoffice_application import render_onlyoffice_page
from test_mcel_onlyoffice_native import STUB
ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture(scope='module')
def browser():
    pw=pytest.importorskip('playwright.sync_api')
    with pw.sync_playwright() as p:
        b=p.chromium.launch(headless=True,executable_path=shutil.which('chromium') or None)
        try:yield b
        finally:b.close()

@pytest.fixture
def wallet_html():
    return render_wallet_page().replace('</head>', '''<script>
    const mem=new Map();Object.defineProperty(window,'localStorage',{value:{getItem:k=>mem.get(k)||null,setItem:(k,v)=>mem.set(k,v)}});
    window.fetch=async()=>({ok:false,status:503,json:async()=>({ok:false,error:'fixture unavailable'})});
    window.__copied=[];Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async t=>window.__copied.push(t)}});
    </script></head>''')
ROOT_JS="document.getElementById('mcel-workbench')"
SNAP_JS=f'McelMountSelfTests.snapshot({ROOT_JS})'

def test_original_wallet_refusal_console_and_ewg(browser,wallet_html):
    original='if(anchors.childElementCount)workspace.append(anchors);'
    assert wallet_html.count(original)==1
    page=browser.new_page();messages=[];page.on('console',lambda msg:messages.append((msg.type,msg.text)))
    try:
        page.set_content(wallet_html.replace(original,'/* deliberate regression: omit canonical anchors */'))
        page.wait_for_function("document.querySelector('#mcel-mount-selftest-ewg-wallet')?.dataset.errors==='01'")
        result=page.evaluate(SNAP_JS)['checks'][0]
        assert result['status']=='fail' and result['phase']=='mount',result
        assert {item['law'] for item in result['failed']}=={'theme','form','chrome'}
        assert any('Region ' in item and 'found 0' in item for item in result['diagnostics']),result
        assert len([m for m in messages if m[0]=='error' and '[MCEL SELFTEST:PRESENTATION]' in m[1]])==1
        page.locator('#mcel-mount-selftest-ewg-wallet').click()
        page.wait_for_function('window.__copied.length===1')
        copied=json.loads(page.evaluate('window.__copied[0]'))
        assert copied['current']['counts']['errors']==1
        assert copied['diagnosticEvidence']['mountSelfTests']['checks'][0]['diagnostics']==result['diagnostics']
        assert page.evaluate('!!window.__mcelWallet.app')
    finally:page.close()

def test_recomposition_failure_recovery_and_cleanup(browser,wallet_html):
    page=browser.new_page();messages=[];page.on('console',lambda msg:messages.append((msg.type,msg.text)))
    try:
        page.set_content(wallet_html)
        page.wait_for_function("document.querySelector('#mcel-mount-selftest-ewg-wallet')?.dataset.ok==='01'")
        assert page.evaluate(SNAP_JS)['checks'][0]['status']=='pass'
        page.evaluate('''()=>{window.removedRegion=document.querySelector('[data-mcel-workarea-region-anchors] [data-mcel-region]');window.regionParent=removedRegion.parentElement;removedRegion.remove();}''')
        page.wait_for_function(SNAP_JS+".checks[0].status==='fail'")
        page.evaluate(f"McelMountSelfTests.postMount({ROOT_JS},'wallet',null)")
        page.wait_for_timeout(80)
        assert len([m for m in messages if m[0]=='error' and '[MCEL SELFTEST:PRESENTATION]' in m[1]])==1
        page.evaluate('regionParent.append(removedRegion)')
        page.wait_for_function(SNAP_JS+".checks[0].status==='pass'")
        assert page.evaluate(SNAP_JS)['checks'][0]['recovered']
        assert page.evaluate("MCELDiagnosticsCounterWidget.getStatus('wallet').report.verdict")=='pass'
        assert page.evaluate("MCELDiagnosticsCounterWidget.getStatus('wallet').counts.errors")==1
        assert any('RECOVERED' in m[1] for m in messages)
        page.evaluate('McelUnifiedPresentationController.cycleChrome()')
        page.wait_for_timeout(100)
        assert page.evaluate(SNAP_JS)['checks'][0]['status']=='pass'
        page.evaluate('__mcelWallet.app.unmount()')
        assert page.evaluate(SNAP_JS) is None
    finally:page.close()

def test_post_mount_mutation(browser,wallet_html):
    page=browser.new_page()
    try:
        html=wallet_html.replace('window.__mcelWallet=Object.freeze', "document.querySelector('[data-mcel-workarea-region-anchors] [data-mcel-region]').remove();window.__mcelWallet=Object.freeze")
        page.set_content(html)
        page.wait_for_function(SNAP_JS+"?.checks[0].status==='fail'")
        assert page.evaluate(SNAP_JS)['checks'][0]['phase']=='post-mount'
    finally:page.close()

def test_onlyoffice_embedded_content(browser):
    page=browser.new_page();messages=[];page.on('console',lambda msg:messages.append(msg.text))
    try:
        html=render_onlyoffice_page().replace('</head>',STUB+'</head>')
        html=html.replace('McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{onStatus:', '''McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{mount:(host,data)=>{const f=document.createElement('iframe');f.srcdoc='<p>Editor</p>';host.append(f);return {ready:Promise.resolve(),destroy:()=>f.remove()};},onStatus:''')
        page.set_content(html)
        expr="McelMountSelfTests.snapshot(document.getElementById('mcel-onlyoffice-root'))"
        page.wait_for_function(expr+"?.checks[0].status==='pass'")
        page.get_by_role('button',name='Probe.xlsx',exact=True).click()
        page.wait_for_selector('#onlyoffice-editor-host > iframe')
        page.get_by_role('button',name='Book.xlsx',exact=True).click()
        page.wait_for_function("__mcelWorkbench.app.readState('state:active-workbook')==='Book.xlsx'")
        page.wait_for_timeout(100)
        assert page.evaluate(expr)['checks'][0]['status']=='pass'
        assert not any('[MCEL SELFTEST:PRESENTATION]' in msg and 'FAIL' in msg for msg in messages)
    finally:page.close()

def test_fast_path_no_geometry_scan_or_network(browser):
    page=browser.new_page()
    try:
        page.set_content('<main id="app"><section data-mcel-region="region:test"></section></main>')
        page.add_script_tag(path=str(ROOT/'main_computer/web/applications/scripts/mcel-mount-selftests.js'))
        data=page.evaluate('''()=>{
          const root=document.getElementById('app'),region=root.firstElementChild;
          const report={steps:{theme:'applied',form:'applied',chrome:'applied'}};
          const counts={geometry:0,selectors:0,network:0};const fail=key=>()=>{counts[key]++;throw Error(key)};
          root.querySelectorAll=fail('selectors');document.querySelectorAll=fail('selectors');
          window.getComputedStyle=fail('geometry');Element.prototype.getBoundingClientRect=fail('geometry');window.fetch=fail('network');
          const elapsed=[];for(let i=0;i<100;i++){const start=performance.now();McelMountSelfTests.record(root,'test',report,[{kind:'region',id:'region:test',element:region}]);elapsed.push(performance.now()-start);}
          return {counts,mean_ms:elapsed.reduce((a,b)=>a+b,0)/elapsed.length,snapshot:McelMountSelfTests.snapshot(root)};
        }''')
        assert data['counts']=={'geometry':0,'selectors':0,'network':0}
        assert data['snapshot']['checks'][0]['status']=='pass'
        print('Self-test synchronous mean ms:', data['mean_ms'])
        page.wait_for_timeout(50)
        assert page.evaluate("McelMountSelfTests.snapshot(document.getElementById('app')).checks[0].status")== 'pass'
    finally:page.close()


def test_existing_calculator_ewg_keeps_its_report_and_includes_selftest(browser):
    from main_computer.mcel_calculator_expanded_host import render_expanded_page
    page=browser.new_page()
    try:
        page.route('**/*',lambda route:route.abort())
        page.evaluate('''()=>{const m=new Map();for(const k of ['localStorage','sessionStorage'])Object.defineProperty(window,k,{configurable:true,value:{getItem:k=>m.get(k)||null,setItem:(k,v)=>m.set(k,v),removeItem:k=>m.delete(k)}});window.__copied=[];Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async t=>window.__copied.push(t)}})}''')
        page.set_content(render_expanded_page(promoted=True))
        counter=page.locator('[data-mcel-diagnostic-title-control]')
        assert counter.count()==1
        counter.click()
        page.wait_for_function('window.__copied.length===1')
        data=json.loads(page.evaluate('window.__copied[0]'))
        evidence=data['diagnosticEvidence']
        assert data['appId']=='calculator'
        assert 'coverage' in evidence and 'layoutDecisions' in evidence
        assert evidence['mountSelfTests']['checks'][0]['status']=='pass'
    finally:page.close()
