"""Native browser coverage of stable account navigation and progressive polls."""
from main_computer.mcel_email_application import render_email_page
from test_mcel_email_native import browser, page, nav, wait_view
from test_mcel_email_superseded import setup_clock


def seed(page):
    setup_clock(page)
    page.evaluate("""()=>{window.testMail.senders={alpha:{email:'alpha@example.test',default_identity:''},beta:{email:'beta@example.test',default_identity:''}}}""")
    page.set_content(render_email_page()); wait_view(page,'mail')


def test_account_block_and_native_nodes_stay_stable(page):
    seed(page)
    initial=['Unified Inbox','alpha@example.test','beta@example.test','Add Account','My Mail Servers']
    assert nav(page)==initial
    page.evaluate('''()=>window.originalAccounts=[...document.querySelectorAll('[data-mcel-navigation-list] button[data-select-key]')]''')
    page.locator('[data-select-key="account:alpha"]').click()
    page.wait_for_function("document.querySelector('[data-select-key^=folder]')!==null")
    wait_view(page,'mail')
    assert nav(page)[:len(initial)]==initial
    assert 'Inbox' in nav(page)
    page.get_by_role('button',name='Sent',exact=True).click();wait_view(page,'mail')
    page.wait_for_function("window.testMail.calls.some(x=>x.action==='list'&&x.account==='alpha'&&x.folder==='sent')")
    assert nav(page)[:len(initial)]==initial
    page.locator('[data-select-key="account:beta"]').click()
    page.wait_for_function("document.querySelector('[data-select-key^=folder]').getAttribute('data-select-key').includes('beta')")
    wait_view(page,'mail')
    assert nav(page)[:len(initial)]==initial
    assert page.evaluate("window.originalAccounts.every((node,i)=>node===document.querySelectorAll('[data-mcel-navigation-list] button[data-select-key]')[i])")
    page.locator('[data-select-key="unified"]').click();wait_view(page,'mail')
    page.wait_for_function("!document.querySelector('[data-select-key^=folder]')")
    assert nav(page)==initial
    # Reverse server enumeration and add an account with a new ID.
    page.evaluate('''()=>{const s=window.testMail.senders;window.testMail.senders={z:s.beta,beta:s.beta,alpha:s.alpha};window.testMail.senders.z={email:'new@example.test',default_identity:''};window.emailPoll()}''')
    page.wait_for_function("!!document.querySelector('[data-select-key=\"account:z\"]')")
    assert nav(page)==initial[:3]+['new@example.test','Add Account','My Mail Servers']
    assert page.evaluate("window.originalAccounts.slice(0,3).every((node,i)=>node===document.querySelectorAll('[data-mcel-navigation-list] button[data-select-key]')[i])")
    assert page.evaluate("window.__mcelEmail.app.readState('state:selected-account')")=='unified'
    page.locator('[data-select-key="account:alpha"]').click();wait_view(page,'mail')
    page.locator('[data-select-key="add"]').click();wait_view(page,'add')
    assert nav(page)==initial[:3]+['new@example.test','Add Account','My Mail Servers']


def test_duplicate_address_uses_exact_transport_and_real_email(page):
    page.evaluate('''()=>{window.testMail.senders={gofer:{email:'same@example.test',default_identity:''},'atomic:agent':{email:'same@example.test',default_identity:''}};
       const original=window.fetch;window.fetch=async(url,options)=>{const q=JSON.parse(options.body);if(q.action==='send')window.sendEnvelope=q;return original(url,options)}}''')
    page.set_content(render_email_page());wait_view(page,'mail')
    assert 'same@example.test · Atomic Mail' in nav(page)
    assert 'same@example.test · Gofer' in nav(page)
    page.locator('[data-select-key="account:atomic:agent"]').click();wait_view(page,'mail')
    page.get_by_role('button',name='Compose',exact=True).click();wait_view(page,'compose')
    form=page.locator('form[data-intent="intent:send"]')
    page.wait_for_function("document.querySelector('form[data-intent=\"intent:send\"] [name=from_email]').value==='same@example.test · Atomic Mail'")
    for field,value in {'from_email':'same@example.test','to':'recipient@example.test','subject':'Transport test','body':'test'}.items():
        form.locator('[name='+field+']').fill(value)
    page.on('dialog',lambda d:d.accept())
    form.locator('button[type=submit]').click()
    page.wait_for_function("document.getElementById('mcel-workbench-status').textContent.includes('unavailable')")
    assert not page.evaluate('!!window.sendEnvelope')
    form.locator('[name=from_email]').fill('same@example.test · Atomic Mail')
    form.locator('button[type=submit]').click();wait_view(page,'mail')
    assert page.evaluate('window.sendEnvelope.account_id')=='atomic:agent'
    assert page.evaluate('window.sendEnvelope.from_email')=='same@example.test'


def test_pending_background_inventory_does_not_hold_port(page):
    seed(page)
    page.evaluate('''()=>{const original=window.fetch;window.pendingStatusCalls=0;window.fetch=async(url,options)=>{const q=JSON.parse(options.body);
       if(q.request?.action==='status'||q.job==='pending-inventory'){window.pendingStatusCalls++;return {ok:true,json:async()=>({ok:true,job:'pending-inventory',done:false,pending:['gofer','atomic'],errors:{},result:null})};}
       return original(url,options)};window.emailPoll()}''')
    page.wait_for_function("window.pendingStatusCalls>0 && document.getElementById('mcel-workbench-status').textContent.includes('Loading remaining sources')")
    assert nav(page)==['Unified Inbox','alpha@example.test','beta@example.test','Add Account','My Mail Servers']
    page.get_by_role('button',name='Compose',exact=True).click();wait_view(page,'compose')
    assert page.locator('form[data-intent="intent:send"]').is_visible()


def test_compact_mailbox_has_single_record_scroller(page):
    page.set_viewport_size({'width':777,'height':552})
    page.evaluate('''()=>{window.testMail.senders={alpha:{email:'alpha@example.test',default_identity:''}};
       const original=window.fetch;window.fetch=async(url,options)=>{const q=JSON.parse(options.body);if(q.request?.action==='list'){return {ok:true,json:async()=>({ok:true,job:'rows',done:true,pending:[],errors:{},result:{messages:Array.from({length:20},(_,i)=>({id:String(i),account:'alpha',sender:'Team',subject:'Subject '+i,snippet:'Preview text',date:'Today'})),available:20,total:20,page_size:20,truncated:false}})}}return original(url,options)}}''')
    page.set_content(render_email_page());wait_view(page,'mail')
    page.wait_for_function("document.querySelector('[data-collection=\"surface-node:email.message-list\"]').querySelectorAll('[data-record-key]').length===20")
    workspace=page.locator('[data-mcel-natural-scroller="workspace"]')
    records=page.locator('[data-collection="surface-node:email.message-list"]')
    assert workspace.evaluate('(e)=>e.scrollHeight<=e.clientHeight+2')
    assert records.evaluate('(e)=>e.clientHeight>100&&e.scrollHeight>e.clientHeight')
    for control in (page.get_by_role('button',name='Compose',exact=True),page.get_by_role('button',name='Search mail',exact=True),page.get_by_role('button',name='Refresh',exact=True)):
        assert control.evaluate('(e)=>{const r=e.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight}')
    page.get_by_role('button',name='Compose',exact=True).click();wait_view(page,'compose')
    assert page.locator('form[data-intent="intent:send"]').is_visible()


def assert_selected_pair(page,account,folder=None):
    """The shared renderer, not Email DOM decoration, owns both highlights."""
    import json
    expected=[account]+([folder] if folder else [])
    page.wait_for_function('''expected=>Array.from(document.querySelectorAll('[data-mcel-navigation-list] > [aria-selected="true"]')).map(row=>row.getAttribute('data-record-key')).join('|')===expected.join('|')''',arg=expected)
    assert page.evaluate("window.__mcelEmail.app.readState('state:selected-account')")==account
    assert page.evaluate("window.__mcelEmail.app.readState('state:selected-folder')")== (folder or '')
    for key in expected:
        button=page.locator('[data-mcel-navigation-list] > [aria-selected="true"] button[data-select-key='+json.dumps(key)+']')
        assert button.is_visible()
        assert button.evaluate('''e=>{const other=e.closest('[data-collection]').querySelector('[aria-selected="false"] button');if(!other)return true;const a=getComputedStyle(e),b=getComputedStyle(other);return a.backgroundColor!==b.backgroundColor||a.borderColor!==b.borderColor}''')


def test_independent_native_selection_and_folder_memory(page):
    seed(page)
    alpha='account:alpha'; beta='account:beta'
    ai='folder:["alpha","inbox"]'; af='folder:["alpha","sent"]'; bi='folder:["beta","inbox"]'
    assert_selected_pair(page,'unified')
    page.locator('[data-select-key="account:alpha"]').click();assert_selected_pair(page,alpha,ai);wait_view(page,'mail')
    page.get_by_role('button',name='Sent',exact=True).click();assert_selected_pair(page,alpha,af);wait_view(page,'mail')
    page.wait_for_function("window.testMail.calls.some(x=>x.action==='list'&&x.account==='alpha'&&x.folder==='sent')")
    page.locator('[data-select-key="account:beta"]').click();assert_selected_pair(page,beta,bi);wait_view(page,'mail')
    page.locator('[data-select-key="account:alpha"]').click();assert_selected_pair(page,alpha,af);wait_view(page,'mail')
    # The cached folder can be projected before its asynchronous refresh starts.
    page.wait_for_function("()=>{const q=window.testMail.calls.filter(x=>x.action==='list').at(-1);return q?.account==='alpha'&&q?.folder==='sent';}")
    # Refresh and an inventory reorder must not change either selection.
    page.get_by_role('button',name='Refresh',exact=True).click()
    page.wait_for_function("document.getElementById('mcel-workbench-status').textContent==='Connected to email service'")
    before=page.evaluate('window.testMail.calls.filter(x=>x.action==="status").length')
    page.evaluate('()=>{const s=window.testMail.senders;window.testMail.senders={beta:s.beta,alpha:s.alpha};window.emailPoll()}')
    page.wait_for_function('n=>window.testMail.calls.filter(x=>x.action==="status").length>n',arg=before)
    assert_selected_pair(page,alpha,af)
    page.locator('[data-select-key="unified"]').click();assert_selected_pair(page,'unified');wait_view(page,'mail')
    assert page.locator('[data-select-key^="folder:"]').count()==0
    page.locator('[data-select-key="account:alpha"]').click();assert_selected_pair(page,alpha,af);wait_view(page,'mail')
    page.locator('[data-select-key="add"]').click();assert_selected_pair(page,'add');wait_view(page,'add')
    assert page.locator('[data-select-key^="folder:"]').count()==0


def test_folder_switch_during_blocked_read_keeps_both_selections(page):
    seed(page)
    page.locator('[data-select-key="account:alpha"]').click();assert_selected_pair(page,'account:alpha','folder:["alpha","inbox"]');wait_view(page,'mail')
    page.evaluate('''()=>{const original=window.fetch;window.fetch=async(url,options)=>{const q=JSON.parse(options.body);
      if(q.request?.action==='list'&&q.request.folder==='sent'){await new Promise(r=>window.releaseSent=r);}
      return original(url,options)}}''')
    page.get_by_role('button',name='Sent',exact=True).click();assert_selected_pair(page,'account:alpha','folder:["alpha","sent"]')
    page.wait_for_function('!!window.releaseSent')
    page.get_by_role('button',name='Trash',exact=True).click();assert_selected_pair(page,'account:alpha','folder:["alpha","trash"]');wait_view(page,'mail')
    page.evaluate('window.releaseSent()')
    page.wait_for_timeout(100)
    assert_selected_pair(page,'account:alpha','folder:["alpha","trash"]')
    assert page.evaluate("window.testMail.calls.some(x=>x.action==='list'&&x.account==='alpha'&&x.folder==='trash')")
