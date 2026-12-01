"""F02: independently witness the native read toggle, automatic read and persistence.

Only a previously accepted disposable core message is eligible. No sends, no
manual provider sync, and no direct flag mutations. Native search is required to
partition the inbox into read and unread memberships; unsupported filters fail
closed. Provider queries are read-only and return only sanitized evidence.
"""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import time

from main_computer import gofer_service as g
from tools.mcel_email_full_functional_acceptance import Blocked, require, restart_cli, gofer_witness
from tools.mcel_email_gofer_functional import native, local_observation, say


def prior_core(root, tag):
    require(bool(re.fullmatch('[a-f0-9]{24}',tag)), 'INVALID_FLAG_SOURCE_RUN')
    saved=json.loads((root/'runtime'/'reports'/'mcel_email_gofer_functional'/tag/'report.json').read_text(encoding='utf-8'))
    require(saved.get('schema')=='mcel.email.gofer-functional.v1' and saved.get('run_id')==tag and saved.get('suite') in ('core','all') and saved.get('status')=='PASS', 'PASSED_CORE_RUN_REQUIRED')
    require(saved.get('mutations',{}).get('forward')=='UI_ACKNOWLEDGED' and saved.get('checks',{}).get('automatic-forward-delivery-and-hydration',{}).get('status')=='PASS','DISPOSABLE_FORWARD_NOT_VERIFIED')
    return saved


def keys(client, query='', account=''):
    rows,total,truncated=client.ids('inbox',query,account)
    require(not truncated and total==len(rows),'FLAG_INVENTORY_TRUNCATED')
    values={(str(r['account']),str(r['id'])) for r in rows}
    require(len(values)==len(rows) and (not account or all(a==account for a,_ in values)),'FLAG_INVENTORY_SCOPE_MISMATCH')
    return values


def partition(client, target):
    # Re-read the unfiltered membership to reject a concurrent delivery/deletion.
    # A complementary filter is required: absence from a query is not evidence.
    all_rows=keys(client); unread=keys(client,'is:unread'); read=keys(client,'is:read')
    require(keys(client)==all_rows,'FLAG_INVENTORY_CHANGED')
    if read & unread or read | unread != all_rows:
        # Only counts, never account IDs, message IDs, subjects or content.
        say('flag-filter-contract',json.dumps({'inbox':len(all_rows),'read':len(read),
            'unread':len(unread),'overlap':len(read&unread),
            'missing':len(all_rows-(read|unread)), 'outside':len((read|unread)-all_rows)}))
        raise Blocked('FLAG_FILTER_CONTRACT_UNVERIFIED')
    require(target in all_rows,'FLAG_FIXTURE_NOT_IN_INBOX')
    own=keys(client,'is:unread',target[0]);
    require(own=={x for x in unread if x[0]==target[0]},'ACCOUNT_UNIFIED_UNREAD_MISMATCH')
    return {'seen':target in read,'account_unread':len(own),'unified_unread':len(unread)}


def remote_seen(record, entry, ae, be, subject, mid):
    script=Path(__file__).with_name('mcel_email_gofer_delivery_probe.js').read_text(encoding='utf-8')
    script+='\nmodule.exports.probe(JSON.parse(require("node:fs").readFileSync(0,"utf8"))).then(r=>console.log(JSON.stringify(r))).catch(()=>console.log(JSON.stringify({error:"PROBE_FAILED"})));'
    # Slot and message identity on stdin only; never log credentials or mail.
    p=subprocess.run(['docker','exec','-i',g.container_name(record),'node','-e',script],input=json.dumps({'slot':entry['slot'],'expected':be,'sender':ae,'recipient':be,'subject':subject,'expectedMessageId':mid}),capture_output=True,text=True,encoding='utf-8',timeout=100)
    require(p.returncode==0,'FLAG_REMOTE_PROBE_PROCESS_FAILED')
    data=json.loads(p.stdout)
    require(isinstance(data,dict),'FLAG_REMOTE_PROBE_INVALID')
    return data


def wait_local(client,target,expected,timeout):
    deadline=time.monotonic()+timeout
    while True:
        snapshot=partition(client,target)
        if snapshot['seen'] is expected:return snapshot
        require(time.monotonic()<deadline,'LOCAL_READ_FLAG_NOT_OBSERVED')
        time.sleep(2)


def wait_remote(record,entry,ae,be,subject,mid,expected,timeout):
    deadline=time.monotonic()+timeout
    while True:
        result=remote_seen(record,entry,ae,be,subject,mid)
        say('flag-provider-observation',json.dumps({'seen':result.get('seen'),'verified':type(result.get('seen')) is bool,'error':result.get('error'),'auth_source':result.get('auth_source')}))
        if result.get('seen') is expected and 'error' not in result:return
        require(time.monotonic()<deadline,'REMOTE_READ_FLAG_NOT_OBSERVED')
        time.sleep(5)


def current_client(root):
    path,record=g.state(root)
    return g.authenticated(root,record,path)


def open_exact(ui, target, ae,be,subject,body,tag,timeout):
    found=ui.find(target[0],'inbox',ae,be,subject,body,tag,timeout)
    require(found and str(found['id'])==target[1],'FLAG_NATIVE_MESSAGE_ID_MISMATCH')


def toggle(ui,report,lane):
    form=ui.form('flag');form.locator('[name=kind]').select_option('read')
    report.attempt(lane);ui.act('flag',form.locator('button[type=submit]').click);report.confirmed(lane)


def ui_unread(ui,account,client,target):
    # Search is a read-only action. Observe each stage separately; never
    # interpret a browser timeout as evidence of a flag mutation failure.
    from playwright.sync_api import TimeoutError as BrowserTimeout
    scope='account' if account else 'unified'
    query='is:unread'
    phase='NAVIGATION'
    def note(phase, **facts):
        say('flag-unread-ui',json.dumps({'scope':scope,'phase':phase,**facts}))
    try:
        ui.page.bring_to_front()
        if account: ui.folder(account,'inbox')
        else: ui.choose('unified')
        phase='SEARCH_FORM'
        form=ui.form('list'); field=form.locator('[name=query]')
        field.wait_for(state='visible',timeout=30000);field.fill(query)
        phase='SEARCH_ADMISSION'
        ui.completed_searches=[]
        ui.act('list',form.locator('button[type=submit]').click,timeout=60000)
        note('ADMITTED')
        phase='SEARCH_COMPLETION'
        deadline=time.monotonic()+60
        while time.monotonic()<deadline:
            matches=[v for q,v in ui.completed_searches if q.get('account')==account and q.get('folder')=='inbox' and q.get('query')==query and q.get('offset',0)==0]
            if matches:break
            ui.page.wait_for_timeout(250)
        else: raise Blocked('NATIVE_UNREAD_SEARCH_NOT_OBSERVED')
        row=matches[-1];ids=[str(x['id']) for x in row['messages']]
        expected=keys(client,query,account)
        note('COMPLETED',total=row.get('total'),available=row.get('available'),rows=len(ids),expected=len(expected))
        require(row.get('truncated') is False and row.get('total')==len(expected) and row.get('available')==len(expected),'NATIVE_UNREAD_COUNT_MISMATCH')
        # Counts are not sufficient: compare identities and reject duplicates.
        # Message ordering is not a read/unread contract.
        require(len(ids)==len(set(ids)) and {(str(x['account']),str(x['id'])) for x in row['messages']}==expected,'NATIVE_UNREAD_PAGE_INCOMPLETE')
        if not account or account==target[0]:require(target in expected,'NATIVE_UNREAD_FIXTURE_MISSING')
        phase='PROJECTION'
        account_key='account:'+account if account else 'unified'
        folder_key='folder:'+json.dumps([account,'inbox'],separators=(',',':')) if account else ''
        # Wait for the actual selected mailbox and rendered rows, not merely
        # the response order. The page range is the native count presentation.
        deadline=time.monotonic()+30
        while True:
            observed=ui.frame.evaluate('''([account,folder,ids])=>{
                const a=window.__mcelEmail.app;
                const state=a.readState('state:messages');
                const holder=document.querySelector('[data-collection="surface-node:email.message-list"]');
                const rows=holder?[...holder.querySelectorAll('[data-record-key]')]:[];
                const same=xs=>xs.length===ids.length&&new Set(xs).size===ids.length&&xs.every(x=>ids.includes(x));
                const selected=a.readState('state:mail-view')==='mail'&&a.readState('state:selected-account')===account&&a.readState('state:selected-folder')===folder;
                const range=a.readState('state:mail-page');
                const count=ids.length?range===`1–${ids.length} of ${ids.length}`:range==='No messages';
                const projected=Array.isArray(state)&&same(state.map(r=>String(r.id)));
                const rendered=!!holder&&holder.getClientRects().length>0&&(holder.checkVisibility?.()??true)&&same(rows.map(r=>r.getAttribute('data-record-key')));
                return {selected,projected,rendered,count,state_rows:Array.isArray(state)?state.length:null,dom_rows:rows.length};
            }''',arg=[account_key,folder_key,ids])
            if all(observed[k] for k in ('selected','projected','rendered','count')):
                note('VERIFIED',**observed);return len(expected)
            if time.monotonic()>=deadline:
                note('PROJECTION_TIMEOUT',**observed)
                raise Blocked('NATIVE_UNREAD_PROJECTION_NOT_OBSERVED')
            ui.page.wait_for_timeout(250)
    except BrowserTimeout:
        note('TIMEOUT',at=phase)
        raise Blocked('NATIVE_UNREAD_'+scope.upper()+'_'+phase+'_TIMEOUT') from None


def restart_gofer(root,record,timeout):
    before=g.inspect(record,require_running=True)
    g.docker('restart',g.container_name(record),timeout=120)
    deadline=time.monotonic()+timeout
    while True:
        try:
            after=g.inspect(record,require_running=True)
            if g.Client(record).call('/healthz',timeout=5)[0]==200:break
        except (g.GoferError,OSError):pass
        require(time.monotonic()<deadline,'FLAG_GOFER_RESTART_TIMEOUT');time.sleep(2)
    require(after['Id']==before['Id'] and after['State']['StartedAt']!=before['State']['StartedAt'],'FLAG_GOFER_RESTART_NOT_OBSERVED')
    return current_client(root)


def background_since(record):
    """Anchor Docker log observations to the Gofer VM, not Windows time."""
    stamp=g.docker('exec',g.container_name(record),'node','-e',
                   'process.stdout.write(new Date().toISOString())',timeout=20).strip()
    require(bool(re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z',stamp)),
            'GOFER_BACKGROUND_CLOCK_INVALID')
    try:
        datetime.fromisoformat(stamp.replace('Z','+00:00'))
    except ValueError:
        require(False,'GOFER_BACKGROUND_CLOCK_INVALID')
    return stamp


def background_cycles(record,aid,since):
    p=subprocess.run(['docker','logs','--since',since,g.container_name(record)],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=20)
    require(p.returncode==0,'FLAG_SYNC_LOGS_UNAVAILABLE')
    marker='jmap atomic personal receive '+aid+': cycle=sync-ok'
    return sum(marker in line for line in (p.stdout+'\n'+p.stderr).splitlines())


def flags(report,browser,client,pair,root,record,tag,timeout):
    (a,ae,_),(b,be,entry)=pair
    subject='MCEL functional '+tag;body='MCEL disposable '+tag+' forward'
    report.data['source_flag_run']=tag
    report.data['remote_flag_witness']='read-only JMAP Email/get; isolated capability mint permitted from existing session'
    report.data['flag_restore_policy']='restore original state after successful checks; no blind retries or cleanup mutations on failure'
    report.data['coverage_limits']['native-unread-badge']='NOT_IMPLEMENTED_IN_INSPECTED_MCEL'
    report.save()
    with report.stage('flag-disposable-fixture-and-baseline'):
        prior_core(root,tag)
        match=local_observation(client,b,'inbox',ae,be,subject,body,tag)['match']
        require(match is not None,'FLAG_FIXTURE_LOCAL_ORIGINAL_MISSING')
        target=(b,match[0]);mid=match[1]
        initial=partition(client,target)
        wait_remote(record,entry,ae,be,subject,mid,initial['seen'],timeout)
        report.data['flag_initial']=initial;report.save()
    # Setup a read message, then explicitly mark unread. Opening may mark it
    # read already; only toggle when the independent local state says unread.
    with native(browser,pair) as ui:
        with report.stage('flag-prepare-read-fixture'):
            open_exact(ui,target,ae,be,subject,body,tag,timeout)
            if not partition(client,target)['seen']:
                toggle(ui,report,'flag-prepare-read')
            wait_local(client,target,True,timeout)
            wait_remote(record,entry,ae,be,subject,mid,True,timeout)
        with report.stage('native-explicit-mark-unread'):
            toggle(ui,report,'flag-mark-unread')
            wait_local(client,target,False,timeout)
        with report.stage('provider-unread-propagation'):
            wait_remote(record,entry,ae,be,subject,mid,False,timeout)
    # The reader/flag operation can leave the prior query and pending refresh
    # in the page. Observe each scope from a fresh native UI session so the
    # count witness does not depend on that previous reader's state.
    with report.stage('account-and-unified-unread-counts'):
        counts={}
        for label,account in [('account',b),('unified','')]:
            with report.stage(label+'-unread-count-projection'):
                with native(browser,pair) as ui:
                    counts[label]=ui_unread(ui,account,client,target)
        snapshot=partition(client,target)
        require(counts=={'account':snapshot['account_unread'],'unified':snapshot['unified_unread']},'UNREAD_COUNT_CHANGED_DURING_OBSERVATION')
        report.data['flag_unread_counts']=counts;report.save()
    with report.stage('browser-refresh-unread-persistence'):
        with native(browser,pair) as ui:
            ui_unread(ui,b,client,target)
            ui.open()
            require(not partition(client,target)['seen'],'BROWSER_REFRESH_REVERSED_FLAG')
            ui_unread(ui,b,client,target)
    with report.stage('cli-restart-unread-persistence'):
        restart_cli(root,timeout);gofer_witness(root);client=current_client(root)
        require(not partition(client,target)['seen'],'CLI_RESTART_REVERSED_FLAG')
        with native(browser,pair) as ui:ui_unread(ui,b,client,target)
    with report.stage('gofer-restart-unread-persistence'):
        client=restart_gofer(root,record,timeout)
        require(not partition(client,target)['seen'],'GOFER_RESTART_REVERSED_FLAG')
        with native(browser,pair) as ui:ui_unread(ui,b,client,target)
    with report.stage('background-sync-preserves-unread'):
        since=background_since(record);deadline=time.monotonic()+timeout
        while True:
            require(not partition(client,target)['seen'],'BACKGROUND_SYNC_REVERSED_FLAG')
            cycles=background_cycles(record,b,since)
            if cycles>=2:break
            require(time.monotonic()<deadline,'FLAG_BACKGROUND_CYCLES_NOT_OBSERVED');time.sleep(5)
        wait_remote(record,entry,ae,be,subject,mid,False,timeout)
        report.data['flag_background_sync_cycles']=cycles;report.save()
    # This is the actual auto-read acceptance gate. No explicit flag command
    # is permitted during the observation. If it fails, do not mark it PASS
    # because the manual toggle worked.
    with native(browser,pair) as ui:
        with report.stage('opening-unread-message-marks-read'):
            open_exact(ui,target,ae,be,subject,body,tag,timeout)
            wait_local(client,target,True,min(30,timeout))
        with report.stage('provider-read-propagation'):
            wait_remote(record,entry,ae,be,subject,mid,True,timeout)
        # Leave a disposable message in its original state on success.
        with report.stage('restore-original-disposable-flag'):
            if not initial['seen']:
                toggle(ui,report,'flag-restore-unread')
            wait_local(client,target,initial['seen'],timeout)
            wait_remote(record,entry,ae,be,subject,mid,initial['seen'],timeout)
    report.data['coverage_limits']['read-unread-flag-independent-witness']='PASS_TESTED_FIXTURE';report.save()
