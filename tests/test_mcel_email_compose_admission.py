"""A background mailbox read must not consume a user's Compose click."""
import pytest
from main_computer.mcel_email_application import render_email_page
from test_mcel_email_native import browser, page, wait_view
from test_mcel_email_superseded import setup_clock


@pytest.mark.parametrize('lane', ['inventory', 'refresh'])
def test_compose_during_read(page, lane):
    setup_clock(page)
    page.evaluate('''()=>{window.testMail.senders={alpha:{email:'alpha@example.test',default_identity:''}};
      const original=window.fetch;window.fetch=async(url,options)=>{const q=JSON.parse(options.body);
        if(window.holdList&&q.request?.action==='list'){window.holdList=false;await new Promise(resolve=>window.releaseList=resolve);}
        return original(url,options);};}''')
    page.set_content(render_email_page());wait_view(page,'mail')
    page.wait_for_function("document.getElementById('mcel-workbench-status').textContent==='Connected to email service'")
    if lane=='inventory':
        page.evaluate('()=>{window.deferInventory=true;window.emailPoll();}')
        page.wait_for_function('!!window.releaseInventory')
    else:
        page.evaluate("()=>{window.holdList=true;void window.__mcelEmail.app.execute('intent:refresh');}")
        page.wait_for_function('!!window.releaseList')
    before=page.evaluate('Math.max(0,...window.__mcelEmail.app.receipts().map(r=>r.sequence))')
    page.get_by_role('button',name='Compose',exact=True).click()
    page.evaluate('()=>{(window.releaseInventory||window.releaseList)()}')
    page.wait_for_function('''s=>window.__mcelEmail.app.receipts().some(r=>r.sequence>s&&r.intentId==='intent:compose')''',arg=before,timeout=5000)
    rows=page.evaluate('''s=>window.__mcelEmail.app.receipts().filter(r=>r.sequence>s&&r.intentId==='intent:compose')''',before)
    assert [r['disposition'] for r in rows]==['completed'], rows
    wait_view(page,'compose')
    page.wait_for_function("document.querySelector('form[data-intent=\"intent:send\"] [name=from_email]').value==='alpha@example.test'")
    assert not page.evaluate('!!window.testMail.sent')


def test_repeated_compose_clicks_and_navigation(page):
    setup_clock(page)
    page.evaluate("()=>{window.testMail.senders={alpha:{email:'alpha@example.test',default_identity:''},beta:{email:'beta@example.test',default_identity:''}}}")
    page.set_content(render_email_page());wait_view(page,'mail')
    page.wait_for_function("document.getElementById('mcel-workbench-status').textContent==='Connected to email service'")
    page.evaluate('()=>{window.deferInventory=true;window.emailPoll();}')
    page.wait_for_function('!!window.releaseInventory')
    before=page.evaluate('Math.max(0,...window.__mcelEmail.app.receipts().map(r=>r.sequence))')
    compose=page.get_by_role('button',name='Compose',exact=True)
    compose.evaluate('(b)=>{b.click();b.click();}')
    page.locator('[data-select-key="account:alpha"]').click()
    page.evaluate('()=>window.releaseInventory()')
    page.wait_for_function('''()=>window.__mcelEmail.app.readState('state:selected-account')==='account:alpha' && !!document.querySelector('[data-select-key^="folder:"]') && window.__mcelEmail.app.readState('state:mail-view')==='mail' ''')
    assert page.evaluate('''s=>window.__mcelEmail.app.receipts().filter(r=>r.sequence>s&&r.intentId==='intent:compose').length''',before)==0
    assert not page.evaluate('!!window.testMail.sent')
    # A subsequent click on the newly selected account opens the correct draft.
    compose.click();wait_view(page,'compose')
    page.wait_for_function("document.querySelector('form[data-intent=\"intent:send\"] [name=from_email]').value==='alpha@example.test'")
    assert page.evaluate('''s=>window.__mcelEmail.app.receipts().filter(r=>r.sequence>s&&r.intentId==='intent:compose').map(r=>r.disposition)''',before)==['completed']
