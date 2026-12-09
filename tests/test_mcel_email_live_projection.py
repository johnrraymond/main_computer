"""Exercise the mounted MCEL mailbox after its initial read job is completed."""
from test_mcel_email_native import browser, page, wait_view
from main_computer.mcel_email_application import render_email_page


def test_completed_mailbox_refreshes_without_navigation_and_preserves_query(page):
    page.evaluate('''()=>{
      window.testMail.senders={alpha:{email:'alpha@example.test'},beta:{email:'beta@example.test'}};
      window.testNow=100000; Date.now=()=>window.testNow;
      const original=window.fetch;
      window.fixtureArrived=false;window.listRequests=[];
      window.fetch=async(url,options)=>{
        const envelope=JSON.parse(options.body), q=envelope.request;
        if(envelope.action!=='read-start'||q?.action!=='list')return original(url,options);
        window.listRequests.push(q);
        const messages=[{id:'old',account:q.account||'alpha',subject:'Original'}];
        if(window.fixtureArrived&&q.account==='alpha')messages.unshift({id:'new',account:'alpha',subject:'Arrived'});
        return {ok:true,json:async()=>({ok:true,job:'fixture-'+window.listRequests.length,done:true,pending:[],errors:{},result:{messages,available:messages.length,total:messages.length,page_size:20,truncated:false}})};
      };
    }''')
    page.set_content(render_email_page());wait_view(page,'mail')
    page.locator('[data-select-key="account:alpha"]').click()
    page.wait_for_function('''()=>window.__mcelEmail.app.readState('state:selected-account')==='account:alpha'&&window.__mcelEmail.app.readState('state:mail-view')==='mail'&&window.listRequests.at(-1)?.account==='alpha' ''')
    form=page.locator('form[data-intent="intent:list"]')
    form.locator('[name=query]').fill('fixture')
    form.locator('button[type=submit]').click()
    page.wait_for_function("()=>window.listRequests.at(-1)?.query==='fixture' && window.__mcelEmail.app.readState('state:messages')?.some(r=>r.id==='old')")
    baseline=page.evaluate('window.listRequests.length')
    page.evaluate('()=>{window.fixtureArrived=true;window.testNow+=14000;}')
    page.wait_for_timeout(1200)
    assert page.evaluate('window.listRequests.length')==baseline
    page.evaluate('()=>{window.testNow+=1000;}')
    page.wait_for_function("()=>window.__mcelEmail.app.readState('state:messages')?.some(r=>r.id==='new')")
    assert page.locator('[data-mcel-node="surface-node:email.message-list"] [data-record-key="new"]').is_visible()
    assert page.evaluate('window.listRequests.length')==baseline+1
    assert page.evaluate('window.listRequests.at(-1)')=={'action':'list','folder':'inbox','query':'fixture','account':'alpha','offset':0}
    # An unchanged completed snapshot does not cause continuous polling.
    page.wait_for_timeout(1200)
    assert page.evaluate('window.listRequests.length')==baseline+1
    # Do not refresh while a user is composing.
    page.get_by_role('button',name='Compose',exact=True).click();wait_view(page,'compose')
    page.evaluate('()=>{window.testNow+=30000;}')
    page.wait_for_timeout(1200)
    assert page.evaluate('window.listRequests.length')==baseline+1


def test_open_inbox_survives_view_expiry_horizon(page):
    page.evaluate('''()=>{
      window.testMail.senders={alpha:{email:'alpha@example.test'}};
      const original=window.fetch;
      window.testNow=100000; Date.now=()=>window.testNow;
      window.fixtureArrived=false;
      window.fetch=async(url,options)=>{
        const e=JSON.parse(options.body),q=e.request;
        if(e.action!=='read-start'||q?.action!=='list')return original(url,options);
        const messages=[{id:'old',account:'alpha',subject:'Original'}];
        if(window.fixtureArrived)messages.unshift({id:'new',account:'alpha',subject:'Arrived after 60 seconds'});
        return {ok:true,json:async()=>({ok:true,job:'fixture',done:true,pending:[],errors:{},result:{messages,available:messages.length,total:messages.length,page_size:20,truncated:false}})};
      };
    }''')
    page.set_content(render_email_page());wait_view(page,'mail')
    old=page.locator('[data-mcel-node="surface-node:email.message-list"] [data-record-key="old"]')
    old.wait_for(state='visible')
    # Do not dispatch an intent or reselect the account to renew the view.
    page.evaluate('()=>{window.testNow+=61000;window.fixtureArrived=true;}')
    page.wait_for_function("window.__mcelEmail.app.readState('state:messages')?.some(r=>r.id==='new')",timeout=10000)
    assert old.is_visible()
    assert page.locator('[data-mcel-node="surface-node:email.message-list"] [data-record-key="new"]').is_visible()
    assert page.get_by_role('button',name='Refresh',exact=True).is_enabled()
    assert page.evaluate("window.__mcelEmail.app.receipts().some(r=>r.intentId==='intent:refresh'&&r.disposition==='completed')")
    page.get_by_role('button',name='Compose',exact=True).click();wait_view(page,'compose')
    page.locator('button[data-intent="intent:back"]:visible').click();wait_view(page,'mail')
