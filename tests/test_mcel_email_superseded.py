"""Race tests use real native Chromium renderer and a controllable mail transport."""
from test_mcel_email_native import browser, page, nav, wait_view
from main_computer.mcel_email_application import render_email_page


def setup_clock(page):
    page.evaluate('''()=>{const original=window.setInterval;window.emailPoll=null;
      window.setInterval=(fn,ms,...args)=>{if(ms===60000){window.emailPoll=fn;return 123456;}return original(fn,ms,...args);};
      const fetch=window.fetch;
      window.fetch=async(url,options)=>{const envelope=JSON.parse(options.body),q=envelope.request||envelope;
        if(q.action==='status'&&window.deferInventory){window.deferInventory=false;await new Promise(resolve=>window.releaseInventory=resolve);}
        return fetch(url,options);};}''')


def test_provider_selection_does_not_contend_with_background_inventory(page):
    setup_clock(page)
    page.set_content(render_email_page());wait_view(page,'add')
    page.evaluate('()=>{window.deferInventory=true;window.emailPoll();}')
    page.wait_for_timeout(100)
    assert not page.evaluate('!!window.releaseInventory')
    page.get_by_role('button',name='Advanced',exact=True).click()
    page.get_by_role('button',name='Yahoo',exact=True).click()
    assert page.evaluate('window.__mcelEmail.app.readState("state:email-provider")')=='yahoo'
    assert page.locator('#mcel-workbench-status').inner_text()=='Connected to email service'


def test_superseded_poll_preserves_connection_and_recovers(page):
    setup_clock(page)
    page.evaluate("()=>{window.testMail.senders={alpha:{email:'alpha@example.test',default_identity:''},beta:{email:'beta@example.test',default_identity:''}}}")
    page.set_content(render_email_page());wait_view(page,'mail')
    page.wait_for_function("document.getElementById('mcel-workbench-status').textContent==='Connected to email service'")
    page.evaluate('()=>{window.deferInventory=true;window.emailPoll();}')
    page.wait_for_function('!!window.releaseInventory')
    page.locator('[data-select-key="account:alpha"]').click()
    page.evaluate('()=>window.releaseInventory()')
    page.wait_for_function('''()=>window.__mcelEmail.app.readState('state:mail-view')==='mail' && document.querySelector('[data-select-key^="folder:"]')!==null''')
    assert page.locator('#mcel-workbench-status').inner_text()=='Connected to email service'
    before=page.evaluate('window.testMail.calls.filter(x=>x.action==="status").length')
    page.evaluate('()=>window.emailPoll()')
    page.wait_for_function('(before)=>window.testMail.calls.filter(x=>x.action==="status").length>before',arg=before)
    assert page.locator('#mcel-workbench-status').inner_text()=='Connected to email service'
