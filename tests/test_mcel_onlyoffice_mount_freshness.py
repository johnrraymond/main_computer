"""Deterministic isolated-editor lifecycle tests; no real workbook writes."""
import pytest
from test_mcel_async_lifecycle_patch_plan import page, browser, OFFICE_STUB
from main_computer.mcel_onlyoffice_application import render_onlyoffice_page


SETUP = '''<script>
window.mountPaths=[];window.destroyPaths=[];window.notices=[];
window.delayConfig='';window.delayReady='';window.failConfig='';
window.configReturned=false;
const originalFetch=window.fetch;
window.fetch=async(url,opts)=>{
  const path=JSON.parse(opts.body||'{}').path;
  if(url.endsWith('/config')){
    if(path===window.delayConfig){
      await new Promise(resolve=>window.releaseConfig=resolve);
      window.configReturned=true;
    }
    if(path===window.failConfig)throw Error('FIXTURE_CONFIG_FAILED');
    const result=await originalFetch(url,opts),data=await result.json();
    data.fixturePath=path;return {...result,json:async()=>data};
  }
  return originalFetch(url,opts);
};
new MutationObserver(records=>{for(const r of records){
  if(r.target.id==='onlyoffice-status'||r.target.parentElement?.id==='onlyoffice-status'){
    for(const n of r.addedNodes)window.notices.push(n.textContent);
  }
}}).observe(document.documentElement,{subtree:true,childList:true,characterData:true});
</script>'''

MOUNT = '''mount:(host,data)=>{
  const path=data.fixturePath;mountPaths.push(path);
  const frame=document.createElement('div');frame.dataset.fixturePath=path;host.append(frame);
  const ready=path===window.delayReady?new Promise((resolve,reject)=>{
    window.releaseReady=fail=>fail?reject(Error('FIXTURE_READY_FAILED')):resolve();
  }):Promise.resolve();
  return {ready,destroy:()=>{destroyPaths.push(path);frame.remove();}};
},'''


def start(page):
    html=render_onlyoffice_page().replace('</head>',OFFICE_STUB+SETUP+'</head>')
    anchor='McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{onStatus:'
    assert anchor in html
    html=html.replace(anchor,anchor.replace('{onStatus:', '{'+MOUNT+'onStatus:'),1)
    # Inject an invalid result only when requested, after actual port preparation.
    # This verifies the runtime's discard callback rather than port-local errors.
    binding="{capabilities:port,presentation:'expert'}"
    assert binding in html
    html=html.replace(binding,"""{capabilities:{...port,invoke:async(req,settlement)=>{
      const value=await port.invoke(req,settlement);
      return window.invalidOpen&&req.runtimeMethod==='openWorkbook'?42:value;
    }},presentation:'expert'}""",1)
    page.set_content(html,wait_until='domcontentloaded')
    page.wait_for_function("window.__mcelWorkbench?.app.readState('state:server-status')?.startsWith('Document Server reachable')")


def choose(page,path):
    page.get_by_role('button',name=path,exact=True).click()


def active(page,path):
    page.wait_for_function('p=>__mcelWorkbench.app.readState("state:active-workbook")===p',arg=path)


def report(page):
    return page.evaluate('()=>({mounts:mountPaths,destroys:destroyPaths,notices,frames:[...document.querySelectorAll("[data-fixture-path]")].map(n=>n.dataset.fixturePath)})')


def no_false_failure(r):
    assert not any('failed' in n.lower() or 'unavailable' in n.lower() or 'obsolete' in n.lower() for n in r['notices']),r


def test_obsolete_configuration_failure_does_not_publish_error(page):
    start(page)
    page.evaluate("()=>{delayConfig='Probe.xlsx';failConfig='Probe.xlsx';}")
    choose(page,'Probe.xlsx')
    page.wait_for_function('!!window.releaseConfig')
    choose(page,'Book.xlsx')
    page.evaluate('()=>releaseConfig()')
    active(page,'Book.xlsx')
    r=report(page)
    assert r['mounts']==r['frames']==['Book.xlsx'],r
    no_false_failure(r)


@pytest.mark.parametrize('late_failure',[False,True],ids=['late-success','late-failure'])
def test_selection_cancels_pending_editor_readiness(page,late_failure):
    start(page)
    page.evaluate("delayReady='Probe.xlsx'")
    choose(page,'Probe.xlsx')
    page.wait_for_function('!!window.releaseReady')
    choose(page,'Book.xlsx')
    # New workbook must open without waiting for the old iframe's readiness.
    active(page,'Book.xlsx')
    before=report(page)
    receipts=page.evaluate('()=>__mcelWorkbench.app.receipts()')
    assert before['mounts']==['Probe.xlsx','Book.xlsx'] and before['destroys']==['Probe.xlsx'],before
    assert before['frames']==['Book.xlsx'],before
    page.evaluate('async fail=>{releaseReady(fail);await new Promise(r=>setTimeout(r,0));}',late_failure)
    assert report(page)==before
    assert page.evaluate('()=>__mcelWorkbench.app.receipts()')==receipts
    no_false_failure(before)


@pytest.mark.parametrize('stage',['config','ready'])
def test_unmount_disposes_pending_open_and_does_not_publish(page,stage):
    start(page)
    page.evaluate("s=>{if(s==='config')delayConfig='Probe.xlsx';else delayReady='Probe.xlsx';}",stage)
    choose(page,'Probe.xlsx')
    page.wait_for_function('!!window.releaseConfig' if stage=='config' else '!!window.releaseReady')
    page.evaluate('()=>__mcelWorkbench.app.unmount()')
    receipts=page.evaluate('()=>__mcelWorkbench.app.receipts()')
    page.evaluate('async s=>{if(s==="config")releaseConfig();else releaseReady(true);await new Promise(r=>setTimeout(r,0));}',stage)
    r=report(page)
    assert r['mounts']==([] if stage=='config' else ['Probe.xlsx']),r
    assert r['destroys']==r['mounts'] and r['frames']==[],r
    assert page.evaluate('()=>__mcelWorkbench.app.receipts()')==receipts
    no_false_failure(r)


def test_current_configuration_failure_preserves_existing_editor(page):
    start(page)
    choose(page,'Book.xlsx');active(page,'Book.xlsx')
    page.evaluate("failConfig='Probe.xlsx'")
    choose(page,'Probe.xlsx')
    page.wait_for_function("document.getElementById('onlyoffice-status').textContent.includes('FIXTURE_CONFIG_FAILED')")
    r=report(page)
    assert r['mounts']==r['frames']==['Book.xlsx'] and not r['destroys'],r
    assert page.evaluate("__mcelWorkbench.app.readState('state:active-workbook')")=='Book.xlsx'
    assert any(x['disposition']=='failed' and x['reason']=='FIXTURE_CONFIG_FAILED' for x in page.evaluate('()=>__mcelWorkbench.app.receipts()'))


def test_selection_during_direct_reload_drains_after_supersession(page):
    start(page)
    choose(page,'Probe.xlsx');active(page,'Probe.xlsx')
    page.evaluate("()=>{delayConfig='Probe.xlsx';window.reloadResult=__mcelWorkbench.app.execute('intent:reload-editor');}")
    page.wait_for_function('!!window.releaseConfig')
    choose(page,'Book.xlsx')
    page.evaluate('()=>releaseConfig()')
    assert page.evaluate('()=>window.reloadResult')['disposition']=='superseded'
    active(page,'Book.xlsx')
    r=report(page)
    assert r['mounts']==['Probe.xlsx','Book.xlsx'] and r['destroys']==['Probe.xlsx'] and r['frames']==['Book.xlsx'],r
    no_false_failure(r)


def test_schema_rejection_discards_prepared_editor(page):
    start(page)
    page.evaluate('window.invalidOpen=true')
    choose(page,'Probe.xlsx')
    page.wait_for_function("__mcelWorkbench.app.receipts().some(r=>r.intentId==='intent:open-workbook'&&r.disposition==='failed')")
    r=report(page)
    assert r['mounts']==r['destroys']==['Probe.xlsx'] and not r['frames'],r
    assert not any(n=='Editor open: Probe.xlsx' for n in r['notices']),r
    assert page.evaluate("__mcelWorkbench.app.readState('state:active-workbook')")=='No workbook open'
    assert page.evaluate("async()=>await __mcelWorkbench.app.execute('intent:save-now')")['disposition']=='failed'
    assert not page.evaluate("calls.some(c=>c[0].endsWith('/force-save'))")


def test_current_readiness_failure_remains_visible(page):
    start(page)
    page.evaluate("delayReady='Probe.xlsx'")
    choose(page,'Probe.xlsx')
    page.wait_for_function('!!window.releaseReady')
    page.evaluate('()=>releaseReady(true)')
    page.wait_for_function("document.getElementById('onlyoffice-status').textContent.includes('FIXTURE_READY_FAILED')")
    r=report(page)
    assert r['mounts']==r['destroys']==['Probe.xlsx'] and not r['frames'],r
    assert any(x['disposition']=='failed' and x['reason']=='FIXTURE_READY_FAILED' for x in page.evaluate('()=>__mcelWorkbench.app.receipts()'))


def test_pagehide_closes_pending_config_without_receipt(page):
    start(page)
    page.evaluate("delayConfig='Probe.xlsx'")
    choose(page,'Probe.xlsx')
    page.wait_for_function('!!window.releaseConfig')
    page.evaluate("()=>window.dispatchEvent(new Event('pagehide'))")
    receipts=page.evaluate('()=>__mcelWorkbench.app.receipts()')
    page.evaluate('async()=>{releaseConfig();await new Promise(r=>setTimeout(r,0));}')
    r=report(page)
    assert r['mounts']==r['destroys']==r['frames']==[],r
    assert page.evaluate('()=>__mcelWorkbench.app.receipts()')==receipts
    no_false_failure(r)
