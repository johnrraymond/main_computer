"""Read-only canonical Email acceptance against the real authenticated dev gateway.
No provider enrollment, mail transmission, or synthetic API interception.
"""
from pathlib import Path
import json
import time
from urllib.parse import urlsplit

from tools.mcel_functional_auth import ORIGIN, new_context
from tools.mcel_phase2b_browser import launch_semantic_browser


def require(condition, code):
    if not condition:
        raise RuntimeError(code)


def main():
    from playwright.sync_api import sync_playwright
    report = {'status':'BLOCKED','checks':[]}
    def passed(name):
        report['checks'].append(name)
        print('MCEL_EMAIL',name,'PASS',flush=True)
    try:
        with sync_playwright() as p:
            browser, _ = launch_semantic_browser(p)
            try:
                ctx = new_context(browser, ORIGIN, viewport={'width':1400,'height':850})
                try:
                    passed('authenticated-gateway')
                    page = ctx.new_page()
                    inventories=[]
                    inventory_jobs=set()
                    def observe(response):
                        if urlsplit(response.url).path != '/api/applications/email' or response.request.method!='POST': return
                        try:
                            q=response.request.post_data_json
                            snapshot=response.json()
                            if q.get('action')=='read-start' and q.get('request',{}).get('action')=='status':
                                inventory_jobs.add(snapshot.get('job'))
                            elif q.get('action')!='read-poll' or q.get('job') not in inventory_jobs: return
                            result=snapshot.get('result')
                            if not isinstance(result,dict): return
                            if not snapshot.get('done') or snapshot.get('errors'): return
                            inventories.append((response.status,result.get('ok'),len(result['senders']) if isinstance(result.get('senders'),dict) else None))
                        except Exception:
                            inventories.append((response.status,False,None))
                    page.on('response',observe)
                    response=page.goto(ORIGIN+'/applications/email',wait_until='domcontentloaded',timeout=120000)
                    require(response is not None and response.ok,'CANONICAL_ROUTE_FAILED')
                    deadline=time.monotonic()+60
                    app=None
                    while time.monotonic()<deadline:
                        for frame in page.frames:
                            if frame.url.startswith(ORIGIN+'/applications/email') and frame.locator('#mcel-workbench').count():
                                app=frame;break
                        if app: break
                        page.wait_for_timeout(200)
                    require(app is not None,'NATIVE_EMAIL_FRAME_MISSING')
                    passed('canonical-native-route')
                    app.wait_for_function("window.__mcelEmail?.app.readState('state:mail-view') !== 'connecting' && !!window.__mcelEmail",timeout=60000)
                    deadline=time.monotonic()+120
                    while not inventories and time.monotonic()<deadline: page.wait_for_timeout(250)
                    require(inventories and inventories[-1][0:2]==(200,True) and inventories[-1][2] is not None,'LIVE_ACCOUNT_INVENTORY_FAILED')
                    count=inventories[-1][2]; report['account_count']=count
                    passed('live-owner-session-and-inventory')
                    labels=app.locator('[data-mcel-navigation-list] button[data-select-key]').all_text_contents()
                    require(labels and labels[-1]=='Add Account','ADD_ACCOUNT_NAV_MISSING')
                    if count==0:
                        require(labels==['Add Account'],'EMPTY_NAV_INVALID')
                    else:
                        require(('Unified Inbox' in labels)==(count>1),'UNIFIED_INBOX_INVALID')
                    app.locator('[data-select-key="add"]').click()
                    app.wait_for_function("window.__mcelEmail?.app.readState('state:mail-view')==='add'")
                    require(app.get_by_role('button',name='Create Mailpal',exact=True).count()==0,'MAILPAL_CREATION_PRESENT')
                    require(app.locator('form[data-intent="intent:create-atomic"]').is_visible(),'ATOMIC_CREATION_NOT_VISIBLE')
                    require(not app.locator('form[data-intent="intent:enroll"]').is_visible(),'ADVANCED_NOT_HIDDEN')
                    app.get_by_role('button',name='Advanced',exact=True).click()
                    for label in ('Gmail','Yahoo','Outlook','Other'):
                        require(app.get_by_role('button',name=label,exact=True).is_visible(),'ADVANCED_PROVIDER_MISSING')
                    app.get_by_role('button',name='Other',exact=True).click()
                    require(app.locator('form[data-intent="intent:enroll-other"]').is_visible(),'STANDARD_RFC_FORM_MISSING')
                    passed('public-creation-and-advanced-rfc-presentation')
                    text=app.locator('#mcel-workbench').inner_text()
                    require('Measurements and results' not in text and 'No observation loaded' not in text,'GENERIC_PRESENTATION_LEAK')
                    require(app.get_by_role('button',name='Reconnect',exact=True).count()==0,'MANUAL_RECONNECT_PRESENT')
                    passed('account-centric-presentation')
                finally:
                    ctx.close()
                passed('disposable-gateway-session-revoked')
            finally:
                browser.close()
        report['status']='PASS'
    except Exception as exc:
        report['error_type']=type(exc).__name__
        if type(exc) is RuntimeError and str(exc).isupper() and str(exc).replace('_','').isalnum():
            report['error_code']=str(exc)
        print('MCEL_EMAIL BLOCKED',report.get('error_code',type(exc).__name__),flush=True)
    finally:
        dest=Path('runtime/reports/mcel_email_live_acceptance/report.json');dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_text(json.dumps(report,indent=2),encoding='utf-8')
        print('MCEL_EMAIL_LIVE',report['status'],flush=True)
    return 0 if report['status']=='PASS' else 1

if __name__=='__main__': raise SystemExit(main())
