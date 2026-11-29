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
                    mailbox_jobs={}
                    mailbox_reads={}
                    def observe_mailbox(q, snapshot, response):
                        request=q.get('request',{})
                        if q.get('action')=='read-start' and request.get('action')=='list':
                            key=(request.get('account'),request.get('folder'))
                            mailbox_reads[key]={'started':time.monotonic(),'admission_ms':round(response.request.timing.get('responseEnd',-1)), 'state':'pending','poll_count':0}
                            if snapshot.get('job'):
                                mailbox_jobs[snapshot['job']]=key
                        elif q.get('action')=='read-poll' and q.get('job') in mailbox_jobs:
                            key=mailbox_jobs[q['job']]
                        else:
                            return
                        row=mailbox_reads[key]
                        if q.get('action')=='read-poll': row['poll_count']+=1
                        if snapshot.get('done'):
                            result=snapshot.get('result')
                            row.update(state='complete' if isinstance(result,dict) and isinstance(result.get('messages'),list) and not snapshot.get('errors') else 'failed',
                                       messages=len(result['messages']) if isinstance(result,dict) and isinstance(result.get('messages'),list) else None,
                                       after_admission_ms=round((time.monotonic()-row['started'])*1000),
                                       source_error_count=len(snapshot.get('errors') or {}),
                                       backend_ms=snapshot.get('elapsed_ms'),
                                       provider_ms=list((snapshot.get('source_timings_ms') or {}).values()))

                    def observe(response):
                        if urlsplit(response.url).path != '/api/applications/email' or response.request.method!='POST': return
                        try:
                            q=response.request.post_data_json
                            snapshot=response.json()
                            observe_mailbox(q,snapshot,response)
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
                    labels=app.locator('[data-mcel-navigation-list] button[data-select-key]:not([data-select-key^="folder:"])').all_text_contents()
                    require(labels and labels[-1]=='Add Account','ADD_ACCOUNT_NAV_MISSING')
                    if count==0:
                        require(labels==['Add Account'],'EMPTY_NAV_INVALID')
                    else:
                        require(('Unified Inbox' in labels)==(count>1),'UNIFIED_INBOX_INVALID')
                    if count:
                        # Selection is local native MCEL state; do not wait for a slow provider read.
                        account_button=app.locator('[data-mcel-navigation-list] button[data-select-key^="account:"]').first
                        account_key=account_button.get_attribute('data-select-key')
                        account_button.click()
                        def wait_pair(folder):
                            expected='folder:'+json.dumps([account_key[8:],folder],separators=(',',':'),ensure_ascii=False)
                            app.wait_for_function("""([account,folder])=>{
                                const a=window.__mcelEmail.app;
                                const selected=Array.from(document.querySelectorAll('[data-mcel-navigation-list] > [aria-selected="true"]')).map(row=>row.getAttribute('data-record-key'));
                                return a.readState('state:selected-account')===account && a.readState('state:selected-folder')===folder && selected.length===2 && selected.includes(account) && selected.includes(folder);
                            }""",arg=[account_key,expected],timeout=60000)
                        wait_pair('inbox')
                        # Inventory and selection alone cannot certify mailbox retrieval.
                        # Verify a completed inbox snapshot and its native UI projection.
                        deadline=time.monotonic()+120
                        key=(account_key[8:],'inbox')
                        while time.monotonic()<deadline:
                            row=mailbox_reads.get(key,{})
                            if row.get('state') in ('complete','failed'):
                                break
                            page.wait_for_timeout(250)
                        row=mailbox_reads.get(key,{})
                        report['selected_inbox_read']={k:v for k,v in row.items() if k!='started'} or {'state':'no-admission-response'}
                        require(row.get('state')=='complete','LIVE_SELECTED_INBOX_RETRIEVAL_FAILED')
                        app.wait_for_function(r"""count=>{
                            const a=window.__mcelEmail.app, rows=a.readState('state:messages'), label=a.readState('state:mail-page');
                            return a.readState('state:mail-view')==='mail' && Array.isArray(rows) && rows.length===count && (count===0?label==='No messages':/^\d+–\d+ of /.test(label));
                        }""",arg=row['messages'],timeout=15000)
                        passed('live-selected-inbox-retrieval')
                        print('MCEL_EMAIL inbox performance '+json.dumps(report['selected_inbox_read'],separators=(',',':')),flush=True)
                        app.get_by_role('button',name='Sent',exact=True).click()
                        wait_pair('sent')
                        passed('independent-native-account-folder-selection')
                    else:
                        report['independent_selection']='NOT_RUN_NO_ACCOUNTS'
                    app.locator('[data-select-key="add"]').click()
                    app.wait_for_function("window.__mcelEmail?.app.readState('state:mail-view')==='add'")
                    require(app.evaluate("window.__mcelEmail.app.readState('state:selected-folder')")=='' and app.locator('[data-select-key^="folder:"]').count()==0,'STALE_FOLDER_SELECTION')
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
