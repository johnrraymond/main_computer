"""Patch 1: freshness begins before asynchronous admission, not invocation."""
import pytest
from test_mcel_async_lifecycle_patch_plan import page, TASK_TRANSPORT
from test_mcel_p3_operational import browser
from main_computer.mcel_semantic_generated_host import render_p3_generated_page


@pytest.mark.parametrize('settlement',['allow','deny','reject'])
def test_late_read_authorization_cannot_steal_newer_read(page, settlement):
    # Do not hold the transport in this test: a buggy late authorization
    # must fail the assertion promptly rather than leave a pending promise.
    page.evaluate(TASK_TRANSPORT.replace(
        "if(q==='old')await new Promise(r=>window.releaseOld=r);",
        "if(q==='old')window.obsoleteTransportInvoked=true;"))
    html=render_p3_generated_page()
    anchor='capabilities:port,composition:data.composition'
    assert anchor in html
    html=html.replace(anchor, '''capabilities:{...port,authorize:async req=>{
      if(req.arguments.query==='old')return await new Promise((resolve,reject)=>{
        window.releaseAdmission=kind=>kind==='reject'?reject(Error('STALE_AUTHORIZATION')):resolve(kind==='allow');
      });
      return port.authorize(req);
    }},composition:data.composition''',1)
    page.set_content(html)
    page.evaluate('()=>{window.oldRead=readTask("old")}')
    page.wait_for_function('!!window.releaseAdmission')
    assert page.evaluate('()=>readTask("new")')['disposition']=='completed'
    before=page.evaluate('()=>({state:__mcelP3.app.readState("state:processes"),receipts:__mcelP3.app.receipts()})')
    page.evaluate('v=>window.releaseAdmission(v)', settlement)
    assert page.evaluate('()=>window.oldRead')['disposition']=='superseded'
    assert page.evaluate('()=>({state:__mcelP3.app.readState("state:processes"),receipts:__mcelP3.app.receipts()})')==before
    assert not page.evaluate('!!window.obsoleteTransportInvoked'), 'Obsolete admission invoked its transport'
