"""Supersession is neutral; genuine current errors remain observable."""
import pytest
from test_mcel_async_lifecycle_patch_plan import page, browser, MOCK_LOCAL_BACKEND, SLH_MOCK, IDENTITIES
from main_computer.mcel_worker_application import render_worker_page
from main_computer.mcel_slh_application import render_slh_page

@pytest.mark.parametrize('host', ['worker','slh'])
def test_late_identity_transport_failure_is_neutral(page,host):
    page.evaluate(MOCK_LOCAL_BACKEND if host=='worker' else SLH_MOCK)
    page.evaluate(IDENTITIES)
    page.evaluate('''()=>{
      const previous=fetch;let calls=0;
      window.fetch=async(url,opts)=>{
        if(String(url)!=='/api/applications/slh/identities')return previous(url,opts);
        const n=++calls;const result=await previous(url,opts);
        if(n===1)throw Error('OBSOLETE_TRANSPORT_FAILURE');
        return result;
      };
    }''')
    warnings=[]
    page.on('console',lambda msg:warnings.append(msg.text) if 'MCEL_WORKER_IDENTITY_REFRESH' in msg.text else None)
    page.set_content((render_worker_page if host=='worker' else render_slh_page)(),wait_until='domcontentloaded')
    page.wait_for_function('!!window.releaseIdentity')
    result=page.evaluate('''host=>{
      const app=host==='worker'?__mcelWorker.app:__mcelSlh.app;
      return app.execute(host==='worker'?'intent:refresh-identity-status':'intent:refresh-identities');
    }''',host)
    assert result['disposition']=='completed',result
    page.evaluate('()=>{window.notices=[];new MutationObserver(rs=>{for(const r of rs)for(const n of r.addedNodes)notices.push(n.textContent);}).observe(document.getElementById("mcel-workbench-status"),{childList:true,subtree:true,characterData:true});window.releaseIdentity();}')
    if host=='worker':
        page.wait_for_function("__mcelWorker.app.readState('state:local-identities')?.length===1")
        assert not warnings,warnings
    else:
        page.wait_for_function("__mcelSlh.diagnostics().startup.identityRefresh==='completed' && __mcelSlh.diagnostics().startup.identityStatus==='completed' && __mcelSlh.diagnostics().startup.identityDirectory==='AVAILABLE'")
        diag=page.evaluate('()=>__mcelSlh.diagnostics()')
        assert any(x.get('outcome')=='superseded' and x.get('intent')=='intent:refresh-identities' for x in diag['timeline']),diag
    assert not any('identity directory unavailable' in n.lower() or 'identity inventory unavailable' in n.lower() for n in page.evaluate('notices'))

@pytest.mark.parametrize('host', ['worker','slh'])
def test_current_identity_transport_failure_remains_visible(page,host):
    page.evaluate(MOCK_LOCAL_BACKEND if host=='worker' else SLH_MOCK)
    page.evaluate('''()=>{const previous=fetch;window.fetch=async(url,opts)=>{
      if(String(url)==='/api/applications/slh/identities')throw Error('CURRENT_IDENTITY_UNAVAILABLE');
      return previous(url,opts);
    };}''')
    warnings=[]
    page.on('console',lambda msg:warnings.append(msg.text) if 'MCEL_WORKER_IDENTITY_REFRESH' in msg.text else None)
    page.set_content((render_worker_page if host=='worker' else render_slh_page)(),wait_until='domcontentloaded')
    if host=='worker':
        page.wait_for_function("document.getElementById('mcel-workbench-status').textContent.includes('identity inventory unavailable')")
        assert any('CURRENT_IDENTITY_UNAVAILABLE' in w for w in warnings),warnings
    else:
        page.wait_for_function("__mcelSlh.diagnostics().startup.identityRefresh==='failed' && __mcelSlh.diagnostics().startup.identityStatus==='failed'")
        assert 'Local identity directory unavailable' in page.locator('#mcel-workbench-status').inner_text()
        assert page.evaluate('mutationLog')==[]

@pytest.mark.parametrize('host', ['worker','slh'])
def test_unmounted_identity_observation_does_not_restart_reads(page,host):
    page.evaluate(MOCK_LOCAL_BACKEND if host=='worker' else SLH_MOCK)
    page.evaluate(IDENTITIES)
    warnings=[]
    page.on('console',lambda msg:warnings.append(msg.text) if 'MCEL_WORKER_IDENTITY_REFRESH' in msg.text else None)
    page.set_content((render_worker_page if host=='worker' else render_slh_page)(),wait_until='domcontentloaded')
    page.wait_for_function('!!window.releaseIdentity')
    page.evaluate('''host=>{const app=host==='worker'?__mcelWorker.app:__mcelSlh.app;
      app.unmount();window.callsAtUnmount=identityCalls;window.releaseIdentity();}''',host)
    # Allow the bounded first reconciliation timer to run if wrongly scheduled.
    page.wait_for_timeout(850)
    assert page.evaluate('identityCalls===callsAtUnmount')
    assert not warnings,warnings
    if host=='slh':
        assert not any(r['outcome']=='failed' and r.get('intent')=='intent:refresh-identities' for r in page.evaluate('__mcelSlh.diagnostics().timeline'))
