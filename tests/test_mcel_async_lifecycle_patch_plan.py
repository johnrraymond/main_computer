"""Red-first lifecycle gates: real MCEL runtime and hosts, isolated transport."""
import pytest
from test_mcel_p3_operational import browser
from main_computer.mcel_semantic_generated_host import render_p3_generated_page
from main_computer.mcel_worker_application import render_worker_page
from main_computer.mcel_slh_application import render_slh_page
from main_computer.mcel_onlyoffice_application import render_onlyoffice_page
from test_mcel_worker_hub_navigation import MOCK_LOCAL_BACKEND
from test_mcel_slh_observation_recovery import MOCK as SLH_MOCK
from test_mcel_onlyoffice_native import STUB as OFFICE_STUB

@pytest.fixture
def page(browser):
    p=browser.new_page(viewport={'width':1400,'height':900})
    p.set_default_timeout(10000)
    p.route('**/*',lambda route:route.abort())
    try: yield p
    finally: p.close()

TASK_TRANSPORT='''()=>{
 window.fetch=async(url,opts)=>{
   if(!String(url).endsWith('/overview'))throw Error('Unexpected fixture route');
   const q=JSON.parse(opts.body).query;
   if(q==='old')await new Promise(r=>window.releaseOld=r);
   if((q==='old'&&window.oldFails)||(q==='new'&&window.newFails))throw Error(q==='old'?'OLD_REQUEST_FAILED':'CURRENT_REQUEST_FAILED');
   return {ok:true,status:200,json:async()=>({ok:true,processes:[{pid:q==='old'?501:502,name:q,created_at:'2026-11-01T12:00:00+00:00'}]})};
 };
 window.readTask=q=>__mcelP3.app.execute('intent:refresh',{query:q,limit:'100',includeConnections:'false'});
}'''

@pytest.mark.parametrize('old_fails,new_fails',[(True,False),(True,True),(False,False),(False,True)],ids=['late-failure-after-success','late-failure-after-failure','late-success-after-success','late-success-after-failure'])
def test_runtime_latest_read_owns_outcome(page,old_fails,new_fails):
    page.evaluate(TASK_TRANSPORT)
    page.evaluate('([a,b])=>{window.oldFails=a;window.newFails=b}',[old_fails,new_fails])
    page.set_content(render_p3_generated_page())
    page.evaluate('()=>{window.oldRead=readTask("old")}')
    page.wait_for_function('!!window.releaseOld')
    fresh=page.evaluate('()=>readTask("new")')
    assert fresh['disposition']==('failed' if new_fails else 'completed'),fresh
    before=page.evaluate('()=>({state:__mcelP3.app.readState("state:processes"),receipts:__mcelP3.app.receipts()})')
    page.evaluate('()=>window.releaseOld()')
    stale=page.evaluate('()=>window.oldRead')
    after=page.evaluate('()=>({state:__mcelP3.app.readState("state:processes"),receipts:__mcelP3.app.receipts()})')
    assert stale['disposition']=='superseded',{'fresh':fresh,'stale':stale,'receipts':after['receipts']}
    assert before==after,{'before':before,'after':after}

@pytest.mark.parametrize('old_fails',[True,False],ids=['failure','success'])
def test_runtime_unmounted_read_cannot_publish(page,old_fails):
    page.evaluate(TASK_TRANSPORT)
    page.evaluate('v=>window.oldFails=v',old_fails)
    page.set_content(render_p3_generated_page())
    page.evaluate('()=>{window.oldRead=readTask("old")}')
    page.wait_for_function('!!window.releaseOld')
    page.evaluate('()=>__mcelP3.app.unmount()')
    before=page.evaluate('()=>__mcelP3.app.receipts()')
    page.evaluate('()=>window.releaseOld()')
    stale=page.evaluate('()=>window.oldRead')
    assert stale['disposition']=='superseded',stale
    assert page.evaluate('()=>__mcelP3.app.receipts()')==before

IDENTITIES='''()=>{const prior=fetch;window.identityCalls=0;window.fetch=async(url,opts)=>{
 if(String(url)!=='/api/applications/slh/identities')return prior(url,opts);
 if(++window.identityCalls===1)await new Promise(r=>window.releaseIdentity=r);
 return {ok:true,status:200,json:async()=>({schema:'mcel.slh.identities.v4b',state:'AVAILABLE',defaultDeviceId:'fixture-a',explanation:'Fixture',identities:[{deviceId:'fixture-a',label:'Fixture',fingerprint:'a'.repeat(64),defaultStatus:'DEFAULT'}]})};
 };}'''

def test_worker_superseded_identity_read_is_not_service_failure(page):
    page.evaluate(MOCK_LOCAL_BACKEND)
    page.evaluate(IDENTITIES)
    warnings=[]
    page.on('console',lambda msg:warnings.append(msg.text) if 'MCEL_WORKER_IDENTITY_REFRESH' in msg.text else None)
    page.set_content(render_worker_page(),wait_until='domcontentloaded')
    page.wait_for_function('!!window.releaseIdentity && !!window.__mcelWorker')
    fresh=page.evaluate('()=>__mcelWorker.app.execute("intent:refresh-identity-status")')
    assert fresh['disposition']=='completed',fresh
    page.evaluate('()=>window.releaseIdentity()')
    page.wait_for_function('''()=>{const s=document.getElementById('mcel-workbench-status');return s.textContent.includes('identity inventory unavailable')||s.textContent.includes('identities observed')||__mcelWorker.app.readState('state:local-identities')?.length===1;}''')
    assert not warnings,warnings


def test_slh_superseded_identity_read_is_not_failed_observation(page):
    page.evaluate(SLH_MOCK)
    page.evaluate(IDENTITIES)
    page.set_content(render_slh_page(),wait_until='domcontentloaded')
    page.wait_for_function('!!window.releaseIdentity && !!window.__mcelSlh')
    fresh=page.evaluate('()=>__mcelSlh.app.execute("intent:refresh-identities")')
    assert fresh['disposition']=='completed',fresh
    page.evaluate("""()=>{window.identityNotices=[];const status=document.getElementById('mcel-workbench-status');new MutationObserver(records=>{for(const r of records)for(const n of r.addedNodes)identityNotices.push(n.textContent);}).observe(status,{childList:true,subtree:true,characterData:true});}""")
    page.evaluate('()=>window.releaseIdentity()')
    page.wait_for_function("""()=>__mcelSlh.diagnostics().timeline.some(e=>e.stage==='identity-directory'&&e.directoryState==='AVAILABLE')""")
    report=page.evaluate('()=>({notices:identityNotices,startup:__mcelSlh.diagnostics().startup,timeline:__mcelSlh.diagnostics().timeline.filter(e=>e.intent==="intent:refresh-identities")})')
    assert not any(n.startswith('Local identity directory unavailable') for n in report['notices']),report


def test_onlyoffice_obsolete_configuration_never_mounts_or_reports_failure(page):
    html=render_onlyoffice_page().replace('</head>',OFFICE_STUB+'''<script>
      window.mountPaths=[];window.notices=[];
      const originalFetch=window.fetch;
      window.fetch=async(url,opts)=>{
        const path=JSON.parse(opts.body||'{}').path;
        if(url.endsWith('/config')&&path==='Probe.xlsx')await new Promise(r=>window.releaseConfig=r);
        const result=await originalFetch(url,opts);
        if(url.endsWith('/config')){const data=await result.json();data.fixturePath=path;return {...result,json:async()=>data};}
        return result;
      };
      new MutationObserver(records=>{for(const r of records){if(r.target.id==='onlyoffice-status'||r.target.parentElement?.id==='onlyoffice-status'){for(const n of r.addedNodes)window.notices.push(n.textContent);}}}).observe(document.documentElement,{subtree:true,childList:true,characterData:true});
    </script></head>''')
    anchor='McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{onStatus:'
    assert anchor in html
    html=html.replace(anchor,'''McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{mount:(host,data)=>{window.mountPaths.push(data.fixturePath);const f=document.createElement('div');f.textContent=data.fixturePath;host.append(f);return {ready:Promise.resolve(),destroy:()=>f.remove()};},onStatus:''',1)
    page.set_content(html,wait_until='domcontentloaded')
    page.wait_for_function("window.__mcelWorkbench?.app.readState('state:server-status')?.startsWith('Document Server reachable')")
    page.get_by_role('button',name='Probe.xlsx',exact=True).click()
    page.wait_for_function('!!window.releaseConfig')
    page.get_by_role('button',name='Book.xlsx',exact=True).click()
    page.evaluate('()=>window.releaseConfig()')
    page.wait_for_function("__mcelWorkbench.app.readState('state:active-workbook')==='Book.xlsx'")
    report=page.evaluate('()=>({mounts:mountPaths,notices})')
    assert report['mounts']==['Book.xlsx'] and not any('Open failed: superseded' in n for n in report['notices']),report


def test_task_stale_success_cannot_replace_process_admission_inventory(page):
    page.evaluate(TASK_TRANSPORT)
    html=render_p3_generated_page()
    anchor='const app=McelSemanticOperationalRuntime.mount('
    assert anchor in html
    html=html.replace(anchor,'window.fixturePort=port;'+anchor,1)
    page.set_content(html)
    page.evaluate('()=>{window.oldRead=readTask("old")}')
    page.wait_for_function('!!window.releaseOld')
    fresh=page.evaluate('()=>readTask("new")')
    assert fresh['disposition']=='completed',fresh
    # Probe admission only. Never invoke termination or any other write.
    probe="""async()=>{const req=key=>({appId:__mcelP3.appId,intentId:'intent:terminate-process',effectId:'effect:terminate-process.request',capabilityId:'capability:task-control',operation:'terminate',runtimeMethod:'terminateObservedProcess',risk:'consequential',arguments:{selected:key+':2026-11-01T12:00:00+00:00'}});return {old:await fixturePort.authorize(req(501)),fresh:await fixturePort.authorize(req(502))};}"""
    assert page.evaluate(probe)=={'old':False,'fresh':True}
    page.evaluate('()=>window.releaseOld()')
    assert page.evaluate('()=>window.oldRead')['disposition']=='superseded'
    assert page.evaluate(probe)=={'old':False,'fresh':True}
