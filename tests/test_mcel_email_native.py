"""Native renderer acceptance; mocked secured backend, not provider certification."""
import ast
import shutil
from pathlib import Path
import pytest
from main_computer.mcel_email_application import compile_email_application, render_email_page
from main_computer.mcel_applications_registry import read_registry, resolve_presentation

ROOT = Path(__file__).resolve().parents[1]


def test_native_email_route_and_presentation():
    registry = read_registry(ROOT)
    assert next(a for a in registry['apps'] if a['id'] == 'email')['mount'] == 'semantic'
    assert resolve_presentation(registry, 'email')['rolloutEnabled']
    tree = ast.parse((ROOT/'main_computer/viewport_route_dispatch.py').read_text())
    names = {'_SEMANTIC_CANONICAL_APPLICATIONS', '_SEMANTIC_TASK_TABS'}
    nodes = [n for n in tree.body if (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in n.targets)) or (isinstance(n, ast.FunctionDef) and n.name == '_semantic_canonical_route')]
    from urllib.parse import urlsplit
    from main_computer.mcel_navigation_contract import TASK_MANAGER_VIEW_TABS
    ns = {'urlsplit':urlsplit,'TASK_MANAGER_VIEW_TABS':TASK_MANAGER_VIEW_TABS}
    exec(compile(ast.Module(body=nodes,type_ignores=[]),'<route>', 'exec'),ns)
    assert all(ns['_semantic_canonical_route']('/'+p+'/email') == ('email',None) for p in ('applications','app','apps'))
    ir, composition = compile_email_application()
    assert not ir.get('layouts') and ir['application']['appId'] == 'email'
    assert any(r['recipe']=='navigation' for r in composition['regions'])
    html = render_email_page()
    assert 'McelSemanticOperationalRuntime.mount(root,data.ir' in html
    assert 'mcel-semantic-email-ports' not in html or 'mcel-workbench' in html
    assert 'mc-mail-compose-modal' not in html


@pytest.fixture(scope='module')
def browser():
    playwright = pytest.importorskip('playwright.sync_api')
    with playwright.sync_playwright() as p:
        executable = shutil.which('chromium') or shutil.which('chrome')
        kwargs = {'executable_path':executable} if executable else {}
        try:
            b = p.chromium.launch(**kwargs,args=['--no-sandbox'])
        except playwright.Error as exc:
            pytest.skip('Chromium unavailable: '+str(exc))
        yield b
        b.close()


@pytest.fixture
def page(browser):
    p=browser.new_page(viewport={'width':1400,'height':850})
    errors=[]
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.evaluate('''()=>{window.testMail={senders:{},calls:[]};window.fetch=async(url,options)=>{
      const envelope=JSON.parse(options.body), q=envelope.action==='read-start'?envelope.request:envelope, x=window.testMail; x.calls.push({action:q.action,account:q.account,folder:q.folder});
      if(q.action==='create-account'){const email=q.provider==='mailpal'?'agent@mailpal.com':(q.username||'defaultagent')+'@atomicmail.ai';x.senders[q.provider]={email,default_identity:''};x.created=q;return {ok:true,json:async()=>({ok:true,state:'ready',email,username:q.username})};}
      if(q.action==='enroll'){if(q.password!=='test-app-password')throw Error('invalid fixture');x.senders.alpha={email:q.email,default_identity:''};}
      if(q.action==='send'){x.attachments=q.attachments;x.sent={account_id:q.account_id,to:q.to,subject:q.subject,in_reply_to:q.in_reply_to};}
      const result={ok:true,senders:x.senders};
      if(q.action==='list')Object.assign(result,{messages:[{id:'1',account:q.account||'alpha',sender:'Team',subject:'Weekly report',date:'26 Nov',snippet:'Fixture preview'}],available:1,total:1,page_size:20,truncated:false});
      if(q.action==='detail')Object.assign(result,{id:'1',subject:'Weekly report',sender:'Team',to:'alpha@example.test',date:'26 Nov',body:'Fixture body <script>not executable</script>',reply_to:'team@example.test',message_id:'<fixture>',files:[{index:0,name:'report.txt'}]});
      return {ok:true,json:async()=>envelope.action==='read-start'?{ok:true,job:'fixture',done:true,pending:[],errors:{},result:{...result,observed_sources:['gofer','atomic']}}:result};};}''')
    yield p
    assert not errors
    p.close()


def wait_view(page,view):
    page.wait_for_function('(view)=>window.__mcelEmail?.app.readState("state:mail-view")===view',arg=view)


def nav(page):
    return page.locator('[data-mcel-navigation-list] button[data-select-key]').all_text_contents()


def test_empty_enrollment_and_first_account(page):
    page.set_content(render_email_page());wait_view(page,'add')
    assert nav(page)==['Add Account','My Mail Servers']
    assert page.get_by_role('button',name='Reconnect',exact=True).count()==0
    assert 'Measurements and results' not in page.locator('#mcel-workbench').inner_text()
    assert 'No observation loaded' not in page.locator('#mcel-workbench').inner_text()
    assert page.get_by_role('button',name='Create Mailpal',exact=True).count()==0
    assert page.locator('form[data-intent="intent:create-atomic"]').is_visible()
    assert not page.get_by_role('button',name='Gmail',exact=True).is_visible()
    page.get_by_role('button',name='Advanced',exact=True).click()
    form=page.locator('form[data-intent="intent:enroll"]')
    secret=form.locator('[name=password]')
    assert secret.get_attribute('type')=='password'
    form.locator('[name=email]').fill('alpha@example.test')
    secret.fill('test-app-password')
    form.locator('button[type=submit]').click()
    wait_view(page,'mail')
    assert secret.input_value()==''
    assert nav(page)[:2]==['alpha@example.test','Add Account']
    assert 'Unified Inbox' not in nav(page)
    assert 'test-app-password' not in page.evaluate('JSON.stringify(window.__mcelEmail.app.getState())')


def test_multiple_accounts_message_and_reply(page):
    page.evaluate("()=>{window.testMail.senders={alpha:{email:'alpha@example.test',default_identity:''},beta:{email:'beta@example.test',default_identity:''}}}")
    page.set_content(render_email_page());wait_view(page,'mail')
    assert nav(page)==['Unified Inbox','alpha@example.test','beta@example.test','Add Account','My Mail Servers']
    page.locator('[data-select-key="account:alpha"]').click()
    page.wait_for_function('()=>document.querySelector("[data-mcel-navigation-list] button[data-select-key^=folder]")!==null')
    wait_view(page,'mail')
    assert 'Inbox' in nav(page)
    page.locator('[data-select-key="1"]').click();wait_view(page,'reader')
    assert 'Fixture body <script>not executable</script>' in page.locator('body').inner_text()
    page.locator('[data-mcel-node="surface-node:reply"] button').count() # node id is runtime-defined; select intent via semantic label
    page.get_by_role('button',name='Reply',exact=True).click();wait_view(page,'compose')
    compose=page.locator('form[data-intent="intent:send"]')
    page.wait_for_function('()=>document.querySelector(\'form[data-intent="intent:send"] [name=to]\')?.value==="team@example.test"')
    assert compose.locator('[name=from_email]').input_value()=='alpha@example.test'
    assert compose.locator('[name=subject]').input_value()=='Re: Weekly report'
    compose.locator('[name=body]').fill('Test reply')
    page.on('dialog',lambda dialog:dialog.accept())
    compose.locator('button[type=submit]').click();wait_view(page,'mail')
    assert page.evaluate('window.testMail.sent')=={'account_id':'alpha','to':'team@example.test','subject':'Re: Weekly report','in_reply_to':'<fixture>'}


def test_failed_inventory_is_not_empty_inventory(page):
    page.evaluate("()=>{window.fetch=async()=>({ok:false,json:async()=>({ok:false,error:'GOFER_AUTH_RATE_LIMITED'})})}")
    page.set_content(render_email_page())
    page.wait_for_function("document.getElementById('mcel-workbench-status').textContent.includes('GOFER_AUTH_RATE_LIMITED')")
    assert nav(page)==['My Mail Servers']
    assert not page.locator('form[data-intent="intent:enroll"]').is_visible()
    assert 'No observation loaded' not in page.locator('#mcel-workbench').inner_text()


@pytest.mark.parametrize('provider,username', [('atomicmail','testagent'),('atomicmail','')])
def test_public_creation_primary(page,provider,username):
    page.set_content(render_email_page());wait_view(page,'add')
    page.on('dialog',lambda d:d.accept())
    form=page.locator('form[data-intent="intent:create-atomic"]')
    form.locator('[name=username]').fill(username)
    form.locator('button[type=submit]').click()
    wait_view(page,'mail')
    assert page.evaluate('window.testMail.created.provider')==provider
    assert page.evaluate('window.testMail.created.agent_mailbox_consent') is True
    assert nav(page)[0]==('agent@mailpal.com' if provider=='mailpal' else (username or 'defaultagent')+'@atomicmail.ai')

def test_advanced_rfc_and_outlook(page):
    page.set_content(render_email_page());wait_view(page,'add')
    page.get_by_role('button',name='Advanced',exact=True).click()
    assert not page.get_by_role('button',name='Create Mailpal',exact=True).is_visible()
    for label in ('Gmail','Yahoo','Outlook','Other'):
        assert page.get_by_role('button',name=label,exact=True).is_visible()
    page.get_by_role('button',name='Other',exact=True).click()
    form=page.locator('form[data-intent="intent:enroll-other"]')
    assert form.is_visible()
    assert form.locator('[name=imap_port]').input_value()=='993'
    assert form.locator('[name=smtp_port]').input_value()=='465'
    page.get_by_role('button',name='Outlook',exact=True).click()
    assert not form.is_visible()
    assert 'Outlook requires Microsoft OAuth' in page.locator('body').inner_text()


def test_compose_attachment_bytes_and_clear(page):
    page.evaluate("()=>{window.testMail.senders={alpha:{email:'alpha@example.test',default_identity:''}}}")
    page.set_content(render_email_page());wait_view(page,'mail')
    page.get_by_role('button',name='Compose',exact=True).click();wait_view(page,'compose')
    form=page.locator('form[data-intent="intent:send"]')
    page.wait_for_function("()=>document.querySelector('[name=from_email]').value==='alpha@example.test'")
    picker=form.locator('input[type=file]');manifest=form.locator('[name=attachment_manifest]')
    assert manifest.get_attribute('readonly') is not None
    fixture={'name':'sample.bin','mimeType':'application/octet-stream','buffer':b'\x00\xff\x80abc'}
    picker.set_input_files(fixture);assert 'sample.bin (6 bytes' in manifest.input_value()
    form.get_by_role('button',name='Remove attachments').click();assert manifest.input_value()==''
    picker.set_input_files(fixture)
    for k,v in {'to':'beta@example.test','subject':'Attachment','body':'Fixture'}.items():form.locator('[name='+k+']').fill(v)
    confirmations=[]
    def confirm(d): confirmations.append(d.message);d.accept()
    page.on('dialog',confirm)
    form.locator('button[type=submit]').click();wait_view(page,'mail')
    assert page.evaluate('window.testMail.attachments')==[{'name':'sample.bin','content_type':'application/octet-stream','data':'AP+AYWJj'}]
    assert any('sample.bin' in x for x in confirmations)
    assert manifest.input_value()==''
