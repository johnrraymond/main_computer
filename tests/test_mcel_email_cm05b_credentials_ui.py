"""CM05B native browser projection with an intercepted authenticated API.
These tests prove intent admission and UI semantics, not live SMTP credentials.
"""
import pytest
from main_computer.mcel_email_application import render_email_page, compile_email_application
from tests.test_mcel_email_native import browser, page, wait_view
from tests.test_mcel_email_managed_servers import mock_managed

SECRET='fixture-new-password-934!'
SMTP='fixture-smtp-password-417!'


def install(page,senders=None):
    mock_managed(page)
    page.evaluate('''senders=>{window.testMail.senders=senders;const previous=window.fetch;
      window.cm05b={requests:[],pending:null,refuse:false,hold:false,release:null};
      window.fetch=async(url,opts)=>{const q=JSON.parse(opts.body);if(!q.action.startsWith('rfc-cm05-'))return previous(url,opts);
       const x=window.cm05b;const {action,account,email,server_id,confirmation,password,smtp_password,...extra}=q;
       x.requests.push(JSON.parse(JSON.stringify({action,account,email,server_id,confirmation,password_present:!!password,smtp_present:!!smtp_password,extra:Object.keys(extra)})));
       let result={ok:true,account,state:'VERIFIED'};
       if(action==='rfc-cm05-managed-status')result={ok:true,pending:x.pending};
       else if(x.hold){await new Promise(r=>x.release=r);x.hold=false;}
       if(action!=='rfc-cm05-managed-status'&&x.refuse){x.refuse=false;result={ok:false,error:action==='rfc-cm05-replace'?'EMAIL_CM05A_CANDIDATE_AUTHENTICATION_REFUSED':'EMAIL_CM05A_LOCAL_UPDATE_UNCERTAIN_WRITE_ACK'};}
       if(action==='rfc-cm05-managed-recover'&&result.ok)x.pending=null;
       return {ok:result.ok,json:async()=>result};};}''',senders or {'alpha':{'email':'support@example.test','default_identity':''}})
    page.set_content(render_email_page());wait_view(page,'mail')


def modal(page,phase='READY'):
    box=page.locator('[data-mcel-semantic-modal="email-credentials"]')
    page.locator('[data-mcel-semantic-modal="email-credentials"][data-credential-phase="'+phase+'"]:not([hidden])').wait_for(timeout=15000)
    return box


def fill(box,pw=SECRET,smtp=None):
    box.locator('[name=password]').fill(pw)
    box.locator('[name=confirmation_password]').fill(pw)
    if smtp:box.locator('[name=smtp_password]').fill(smtp)


def test_semantic_intents_are_authoritative_and_password_free():
    ir,_=compile_email_application()
    intents={i['id']:i for i in ir['intents']}
    assert all('intent:'+name in intents for name in ('change-credentials','rfc-cm05-replace','rfc-cm05-managed-change','rfc-cm05-managed-status','rfc-cm05-managed-recover'))
    for cap in ir['capabilities']:
        for op in cap['operations']:
            if op['name'].startswith('rfc-cm05-'):
                assert 'password' not in op.get('inputs',{}) and 'smtp_password' not in op.get('inputs',{})


def test_local_change_validation_refusal_success_and_cleanup(page):
    install(page)
    opener=page.get_by_role('button',name='Change Credentials',exact=True)
    opener.click();box=modal(page)
    assert box.get_by_text('support@example.test',exact=True).is_visible()
    assert page.locator('#mcel-workbench').evaluate('(e)=>e.inert')
    assert box.locator('[name=password]').get_attribute('type')=='password'
    box.locator('[name=password]').fill(SECRET)
    box.locator('[name=confirmation_password]').fill('wrong')
    box.get_by_role('button',name='Verify & Save').click();modal(page,'INVALID')
    assert page.evaluate('window.cm05b.requests.length')==0
    fill(box,smtp=SMTP);page.evaluate('window.cm05b.refuse=true')
    box.get_by_role('button',name='Verify & Save').click();modal(page,'FAILED')
    assert box.locator('[name=password]').input_value()==''
    assert box.locator('[name=smtp_password]').input_value()==''
    assert 'CANDIDATE_AUTHENTICATION_REFUSED' in box.locator('[data-credential-status]').inner_text()
    fill(box,smtp=SMTP);box.get_by_role('button',name='Verify & Save').click();modal(page,'VERIFIED')
    calls=page.evaluate('window.cm05b.requests')
    assert len(calls)==2 and all(x=={'action':'rfc-cm05-replace','account':'alpha','email':'support@example.test','password_present':True,'smtp_present':True,'extra':[]} for x in calls)
    assert page.evaluate('window.__mcelEmail.app.readState("state:credential-result")')=='VERIFIED'
    assert SECRET not in page.evaluate('JSON.stringify(window.__mcelEmail.app.receipts())')
    assert SECRET not in page.content() and SMTP not in page.content()
    box.get_by_role('button',name='Close',exact=True).click();assert not box.is_visible()
    assert not page.locator('#mcel-workbench').evaluate('(e)=>e.inert')
    assert page.evaluate('window.__mcelEmail.app.readState("state:selected-account")')=='account:alpha'


def managed(page):
    page.locator('[data-select-key="servers"]').click();wait_view(page,'servers')
    area=page.locator('.cm03-workarea[data-cm-busy="false"][data-cm-identities="verified"]')
    area.wait_for();return area


def test_managed_change_and_recovery_rebind_without_password(page):
    install(page);area=managed(page)
    assert area.get_by_role('button',name='Change Password',exact=True).count()==1
    area.get_by_role('button',name='Change Password',exact=True).click();box=modal(page)
    assert not box.locator('[name=smtp_password]').is_visible()
    fill(box);box.get_by_role('button',name='Change Password',exact=True).click();modal(page,'VERIFIED')
    calls=page.evaluate('window.cm05b.requests')
    assert [c['action'] for c in calls]==['rfc-cm05-managed-status','rfc-cm05-managed-change']
    assert calls[1]=={'action':'rfc-cm05-managed-change','account':'alpha','email':'support@example.test','server_id':'managed-1','confirmation':'support@example.test','password_present':True,'smtp_present':False,'extra':[]}
    box.get_by_role('button',name='Close',exact=True).click()
    page.evaluate('window.cm05b.pending={state:"REMOTE_VERIFIED",account:"alpha",email:"support@example.test"}')
    area.get_by_role('button',name='Credential Transaction Status',exact=True).click();box=modal(page,'RECOVERY_REQUIRED')
    assert not box.locator('[name=password]').is_visible()
    box.get_by_role('button',name='Recover',exact=True).click();modal(page,'VERIFIED')
    calls=page.evaluate('window.cm05b.requests')
    assert calls[-1]=={'action':'rfc-cm05-managed-recover','account':'alpha','email':'support@example.test','server_id':'managed-1','confirmation':'support@example.test','password_present':False,'smtp_present':False,'extra':[]}
    assert page.evaluate('window.cm05b.pending') is None
    assert [c['action'] for c in calls].count('rfc-cm05-managed-change')==1


def test_no_credentials_on_unified_atomic_or_ambiguous_managed(page):
    install(page,{'alpha':{'email':'support@example.test','default_identity':''},'beta':{'email':'support@example.test','default_identity':''},'atomic:agent':{'email':'agent@atomicmail.ai','default_identity':''}})
    button=page.get_by_role('button',name='Change Credentials',exact=True)
    assert not button.is_visible()
    page.locator('[data-select-key="account:atomic:agent"]').click();wait_view(page,'mail');assert not button.is_visible()
    page.locator('[data-select-key="account:alpha"]').click();wait_view(page,'mail');assert not button.is_visible()
    area=managed(page);assert area.get_by_role('button',name='Change Password',exact=True).is_disabled()
    assert page.evaluate('window.cm05b.requests.length')==0


def test_dismiss_inflight_does_not_cancel_or_retry(page):
    install(page);page.get_by_role('button',name='Change Credentials',exact=True).click();box=modal(page)
    fill(box);page.evaluate('window.cm05b.hold=true');box.get_by_role('button',name='Verify & Save').click();modal(page,'SUBMITTING')
    page.wait_for_function('window.cm05b.release!==null');assert box.locator('[name=password]').input_value()==''
    box.get_by_role('button',name='Dismiss').click();assert not box.is_visible()
    page.get_by_role('button',name='Change Credentials',exact=True).click()
    assert not box.is_visible()
    page.evaluate('window.cm05b.release()');page.wait_for_function('window.__mcelEmail.app.readState("state:credential-result")==="VERIFIED"')
    assert page.evaluate('window.cm05b.requests.length')==1
    page.get_by_role('button',name='Change Credentials',exact=True).click();box=modal(page)
    assert box.locator('[name=password]').input_value()==''


def test_pending_wrong_account_refuses_recovery(page):
    install(page);area=managed(page)
    page.evaluate('window.cm05b.pending={state:"REMOTE_VERIFIED",account:"wrong",email:"support@example.test"}')
    area.get_by_role('button',name='Credential Transaction Status',exact=True).click();box=modal(page,'FAILED')
    assert not box.locator('[data-credential-submit]').is_visible()
    assert 'Recovery account is not in the observed inventory' in box.locator('[data-credential-status]').inner_text()
    assert [x['action'] for x in page.evaluate('window.cm05b.requests')]==['rfc-cm05-managed-status']


def test_managed_uncertain_outcome_only_recovery_on_reopen(page):
    install(page);area=managed(page);area.get_by_role('button',name='Change Password',exact=True).click();box=modal(page)
    page.evaluate('window.cm05b.refuse=true;window.cm05b.pending={state:"REMOTE_VERIFIED",account:"alpha",email:"support@example.test"}')
    fill(box);box.get_by_role('button',name='Change Password',exact=True).click();modal(page,'FAILED')
    assert not box.locator('[data-credential-submit]').is_visible()
    box.get_by_role('button',name='Close',exact=True).click()
    area.get_by_role('button',name='Change Password',exact=True).click();box=modal(page,'RECOVERY_REQUIRED')
    assert box.get_by_role('button',name='Recover',exact=True).is_visible()
    assert page.evaluate('window.cm05b.requests.filter(x=>x.action==="rfc-cm05-managed-change").length')==1
    assert page.evaluate('window.cm05b.requests.filter(x=>x.action==="rfc-cm05-managed-recover").length')==0


def test_generic_read_problem_exposes_repair_without_password_diagnosis(page):
    page.evaluate('''()=>{const prior=window.fetch;window.fetch=async(url,opts)=>{const q=JSON.parse(opts.body);if(q.action==='read-start'&&q.request.action==='list')return {ok:true,json:async()=>({ok:true,job:'mail',done:true,errors:{alpha:'EMAIL_READ_UNAVAILABLE'},pending:[],result:{messages:[],available:0,total:0,page_size:20,truncated:false}})};return prior(url,opts);};}''')
    install(page);repair=page.get_by_role('button',name='Update Credentials',exact=True)
    repair.wait_for();assert not page.get_by_role('button',name='Change Credentials',exact=True).is_visible()
    assert 'Authentication required' not in page.locator('body').inner_text()
    repair.click();box=modal(page);assert box.get_by_text('support@example.test',exact=True).is_visible()


def test_modal_geometry_and_escape_clear_at_narrow_viewport(page):
    install(page);page.set_viewport_size({'width':520,'height':580});page.get_by_role('button',name='Change Credentials',exact=True).click();box=modal(page)
    assert box.locator('[role=dialog]').bounding_box()['width']<=520
    addr=box.locator('[data-credential-address]').bounding_box(); assert addr and addr['height']>0
    assert box.locator('[data-credential-address]').evaluate('(e)=>{const a=e.getBoundingClientRect(),p=e.parentElement.getBoundingClientRect();return a.top>=p.top&&a.bottom<=p.bottom+1}')
    fill(box);box.locator('[name=password]').press('Tab');assert box.locator('[name=confirmation_password]').evaluate('(e)=>e===document.activeElement')
    page.keyboard.press('Escape');assert not box.is_visible();assert box.locator('[name=password]').input_value()==''
    assert not page.locator('#mcel-workbench').evaluate('(e)=>e.inert')
    assert page.evaluate('window.cm05b.requests.length')==0
