"""Live acceptance of the existing Gofer-only Email cutover; never repairs it.

Uses the two already migrated Atomic accounts, with explicit authorization for
new uniquely labelled test mail. No enrollment, sync, prefetch or remote reads
are issued by the witness. Reports contain neither addresses nor message text.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from pathlib import Path
import json
import re
import secrets
import time

from main_computer import gofer_service as g, mcel_email_gofer_atomic as migration
from tools.mcel_email_full_functional_acceptance import (
    UI, Blocked, require, message_matches, gofer_witness, restart_cli,
)
from tools.mcel_functional_auth import ORIGIN, new_context
from tools.mcel_phase2b_browser import launch_semantic_browser

PREFIX = 'MCEL_EMAIL_GOFER_FUNCTIONAL'
UNSUPPORTED = {
    'move-delete-native-mcel': 'NOT_CERTIFIED',
    'read-unread-flag-independent-witness': 'NOT_CERTIFIED',
    'attachment-roundtrip': 'NOT_CERTIFIED',
    'other-provider-live-write-certification': 'NOT_CERTIFIED',
    'new-account-enrollment': 'NOT_CERTIFIED',
}


def say(*args):
    print(PREFIX, *args, flush=True)


def safe_error(exc):
    code = str(exc)
    if isinstance(exc, (Blocked, g.GoferError)) and re.fullmatch('[A-Z0-9_]{1,160}', code):
        return code
    return type(exc).__name__


class Results:
    def __init__(self, root, suite):
        self.run_id = secrets.token_hex(12)
        self.path = root / 'runtime' / 'reports' / 'mcel_email_gofer_functional' / self.run_id / 'report.json'
        self.data = {'schema': 'mcel.email.gofer-functional.v1', 'run_id': self.run_id,
                     'suite': suite, 'status': 'RUNNING', 'checks': {}, 'mutations': {},
                     'coverage_limits': UNSUPPORTED.copy(), 'manual_sync': False,
                     'manual_prefetch': False, 'manual_provider_renewal': False, 'pass_scope': 'requested executable suites only'}
        self.save()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix('.tmp')
        temp.write_text(json.dumps(self.data, indent=2)+'\n', encoding='utf-8')
        temp.replace(self.path)

    def check(self, name, state, **facts):
        self.data['checks'][name] = {'status': state, **facts}
        self.save()
        say(name, state, json.dumps(facts, sort_keys=True) if facts else '')

    @contextmanager
    def stage(self, name):
        self.check(name, 'RUNNING')
        start = time.monotonic()
        try:
            yield
        except BaseException as exc:
            self.check(name, 'BLOCKED' if isinstance(exc, (KeyboardInterrupt, g.GoferError)) else 'FAIL',
                       error=safe_error(exc), elapsed_ms=round(1000*(time.monotonic()-start)))
            raise
        else:
            self.check(name, 'PASS', elapsed_ms=round(1000*(time.monotonic()-start)))

    # UI.send uses this interface. Submission acknowledgement is not delivery.
    def attempt(self, lane):
        require(lane not in self.data['mutations'], 'MUTATION_ALREADY_ATTEMPTED_NO_RETRY')
        self.data['mutations'][lane] = 'ATTEMPTED_NO_AUTO_RETRY'
        self.save()

    def confirmed(self, lane):
        self.data['mutations'][lane] = 'UI_ACKNOWLEDGED'
        self.save()

    def finish(self):
        self.data['status'] = ('PASS' if self.data['checks'] and all(
            x['status'] == 'PASS' for x in self.data['checks'].values()) else 'INCOMPLETE')
        self.save()
        say(self.data['status']); print('REPORT', self.path, flush=True)
        return 0 if self.data['status'] == 'PASS' else 1


def migrated_pair(journal, senders):
    """Use existing verified identities only; never infer binding from display order."""
    rows = []
    for username, entry in sorted(journal['accounts'].items()):
        if entry.get('phase') != 'verified':
            raise Blocked('MIGRATION_JOURNAL_NOT_VERIFIED')
        require(re.fullmatch('[a-f0-9]{64}', str(entry.get('slot', ''))), 'INVALID_MIGRATED_SLOT')
        aid = str(entry.get('account', ''))
        email = username+'@atomicmail.ai'
        require(senders.get(aid, {}).get('email') == email and
                not senders[aid].get('default_identity'), 'MIGRATED_ACCOUNT_BINDING_MISMATCH')
        require(sum(v.get('email', '').casefold() == email.casefold() for v in senders.values()) == 1,
                'MIGRATED_ACCOUNT_AMBIGUOUS')
        rows.append((aid, email, entry))
    require(len(rows) >= 2, 'TWO_MIGRATED_ACCOUNTS_REQUIRED')
    require(len({x[0] for x in rows}) == len(rows) and len({x[2]['slot'] for x in rows}) == len(rows),
            'DUPLICATE_MIGRATED_BINDING')
    require(not any(k.startswith('atomic:') for k in senders), 'LEGACY_ATOMIC_ACCOUNT_PRESENT')
    return rows[:2]


def detail(msg):
    return {'subject': str(msg.get('Subject', '')), 'from': str(msg.get('From', '')),
            'to': str(msg.get('To', '')), 'body': g.body_text(msg)}


def local_observation(client, account, folder, sender, recipient, subject, body, query):
    """Only local list and local-only original endpoints; never hydrate on demand."""
    rows, _, truncated = client.ids(folder, query, account)
    require(not truncated, 'TEST_SEARCH_TRUNCATED')
    found = []; uncached = 0
    for row in rows:
        require(not account or str(row['account']) == account, 'LOCAL_ACCOUNT_SCOPE_MISMATCH')
        try:
            msg = client.message(row['id'], local_only=True)
        except g.GoferError as exc:
            if str(exc) != 'GOFER_MESSAGE_UNAVAILABLE': raise
            uncached += 1
            continue
        if str(msg.get('Subject', '')) != subject: continue
        require(message_matches(detail(msg), sender, recipient, subject, body), 'DISPOSABLE_MESSAGE_CONTENT_MISMATCH')
        mid = migration.normalize(msg.get('Message-ID'))
        require(bool(mid), 'DISPOSABLE_MESSAGE_ID_MISSING')
        found.append((str(row['id']), mid))
    require(len(found) <= 1, 'DUPLICATE_DISPOSABLE_MESSAGE')
    return {'rows': len(rows), 'uncached': uncached, 'match': found[0] if found else None}


def await_local(client, account, folder, sender, recipient, subject, body, query, timeout, *, pause=time.sleep, outgoing_observer=None):
    start = time.monotonic(); deadline = start+timeout; header_ms = None; last = None; next_notice = 0
    while True:
        obs = local_observation(client, account, folder, sender, recipient, subject, body, query)
        elapsed = round((time.monotonic()-start)*1000)
        if obs['rows'] and header_ms is None: header_ms = elapsed
        state = (obs['rows'], obs['uncached'], bool(obs['match']))
        if state != last or time.monotonic() >= next_notice:
            say('local-observation', folder, json.dumps({'candidate_rows':obs['rows'], 'uncached':obs['uncached'], 'matched':bool(obs['match']), 'elapsed_ms':elapsed}))
            last = state; next_notice = time.monotonic()+30
        if obs['match']:
            return obs['match'], {'candidate_header_ms':header_ms, 'local_original_ms':elapsed}
        if outgoing_observer is not None: outgoing_observer()
        if time.monotonic() >= deadline:
            raise Blocked('AUTOMATIC_ORIGINAL_HYDRATION_NOT_OBSERVED' if header_ms is not None else 'AUTOMATIC_HEADER_SYNC_NOT_OBSERVED')
        pause(min(5, max(0, deadline-time.monotonic())))


class NativeUI(UI):
    # Observe the real final read response, and wait until those exact row IDs
    # have been projected. A receipt or matching row count is not sufficient.
    def __init__(self, ctx):
        super().__init__(ctx)
        self.completed_searches = []
        self.search_jobs = {}
        def observe(response):
            try:
                from urllib.parse import urlsplit
                if urlsplit(response.url).path != '/api/applications/email' or response.request.method != 'POST': return
                q=response.request.post_data_json; snap=response.json()
                if response.status!=200 or snap.get('ok') is not True: return
                if q.get('action')=='read-start':
                    request=q.get('request',{}); self.search_jobs[snap['job']]=request
                elif q.get('action')=='read-poll': request=self.search_jobs.get(q.get('job'),{})
                else: return
                if not snap.get('done'): return
                self.search_jobs.pop(snap.get('job'),None)
                if request.get('action')!='list' or snap.get('errors'): return
                result=snap.get('result') or {}; messages=result.get('messages')
                if not isinstance(messages,list): return
                self.completed_searches.append((request, result))
                self.completed_searches=self.completed_searches[-30:]
            except Exception:
                # Missing evidence will time out; never manufacture a result.
                pass
        self.page.on('response',observe)

    def search(self, account, folder, subject, query):
        self.folder(account, folder)
        form = self.form('list'); form.locator('[name=query]').fill(query)
        self.completed_searches = []; self.act('list', form.locator('button[type=submit]').click)
        deadline = time.monotonic()+60
        while time.monotonic() < deadline:
            matching = [v for q,v in self.completed_searches if q.get('account')==account and q.get('folder')==folder and q.get('query')==query]
            if matching:
                row = matching[-1]; messages=row['messages']; ids=[str(x['id']) for x in messages]
                require(row['truncated'] is False and row['available']==len(ids)==row['total'], 'MESSAGE_SEARCH_INCOMPLETE')
                require(not any(x.get('unavailable') for x in messages),'TEST_SEARCH_ORIGINAL_UNAVAILABLE')
                self.frame.wait_for_function('(ids)=>JSON.stringify(window.__mcelEmail.app.readState("state:messages")?.map(r=>String(r.id)))===JSON.stringify(ids)',arg=ids,timeout=30000)
                return [r for r in self.state('messages') if r['subject']==subject]
            self.page.wait_for_timeout(250)
        raise Blocked('MESSAGE_SEARCH_COMPLETION_NOT_OBSERVED')


@contextmanager
def native(browser, pair):
    ctx = new_context(browser, ORIGIN, viewport={'width':1400,'height':850})
    try:
        ui = NativeUI(ctx)
        deadline=time.monotonic()+60
        while time.monotonic()<deadline and not all((ui.inventory or {}).get(aid)==email for aid,email,_ in pair):
            ui.page.wait_for_timeout(250)
        for aid,email,_ in pair:
            require(ui.account_id(email)==aid, 'MCEL_MIGRATED_ACCOUNT_ID_MISMATCH')
        yield ui
    finally:
        ctx.close()


def outgoing_snapshot(client, account):
    from tools.mcel_email_gofer_outgoing_diagnostic import active_rows, account_id, send_id
    return {send_id(row): row for row in active_rows(client.obj('/api/outgoing-sends/active'))
            if account_id(row) == account and send_id(row)}


def outgoing_observer(report, lane, client, account, subject, baseline):
    from tools.mcel_email_gofer_outgoing_diagnostic import summary, exact_subject
    last = None
    def observe():
        nonlocal last
        rows = outgoing_snapshot(client, account)
        fresh = [row for key,row in rows.items() if key not in baseline]
        exact = [row for row in fresh if exact_subject(row,subject)]
        candidates = exact or fresh
        evidence = {'scope':'exact-subject' if exact else 'new-account-job-candidates',
                    'candidate_count':len(candidates),'jobs':[summary(row) for row in candidates]}
        if evidence != last:
            report.data.setdefault('outgoing_observations',{})[lane]=evidence;report.save()
            say('outgoing-observation',lane,json.dumps(evidence,sort_keys=True));last=evidence
        if len(candidates)==1:
            job=evidence['jobs'][0]
            # A failed attempt with a scheduled retry is not terminal. Let the
            # existing bounded delivery observation witness autonomous recovery;
            # never resend or treat queue state alone as delivery evidence.
            if job['state']=='ambiguous' or (job['state']=='failed' and not job['next_retry_scheduled']):
                raise Blocked('OUTGOING_JOB_FAILED' if exact else 'OUTGOING_CANDIDATE_FAILED')
    return observe


def observe_delivery(report, lane, client, account, folder, sender, recipient, subject, body, query, timeout, *, outgoing=None):
    with report.stage(lane):
        match, timing = await_local(client, account, folder, sender, recipient, subject, body, query, timeout, outgoing_observer=outgoing)
    report.data['checks'][lane].update(timing); report.save()
    return match


def core(report, browser, client, pair, timeout, ui_timeout, *, continue_after_live_update_failure=False):
    (a, ae, _), (b, be, _) = pair
    tag = report.run_id
    sub = 'MCEL functional '+tag; body = 'MCEL disposable '+tag+' forward'
    replysub = 'Re: '+sub; replybody = 'MCEL disposable '+tag+' reply'
    forward_baseline = outgoing_snapshot(client,a)
    with report.stage('native-ui-forward-submission'):
        with native(browser,pair) as ui:
            ui.send(report,'forward',a,ae,be,sub,body)
    # No test browser is open, and there are no sync, prefetch or provider requests.
    forward = observe_delivery(report,'automatic-forward-delivery-and-hydration',client,b,'inbox',ae,be,sub,body,tag,timeout,outgoing=outgoing_observer(report,'forward',client,a,sub,forward_baseline))
    observe_delivery(report,'forward-sent-local-copy',client,a,'sent',ae,be,sub,body,tag,timeout)
    reply_baseline = outgoing_snapshot(client,b)
    with report.stage('native-ui-read-search-and-reply'):
        with native(browser,pair) as ui:
            found=ui.find(b,'inbox',ae,be,sub,body,tag,timeout)
            require(found and found['id']==forward[0], 'NATIVE_FORWARD_ID_MISMATCH')
            ui.send(report,'reply',b,be,ae,replysub,replybody,reply=True)
    received=observe_delivery(report,'automatic-reply-delivery-and-hydration',client,a,'inbox',be,ae,replysub,replybody,tag,timeout,outgoing=outgoing_observer(report,'reply',client,b,replysub,reply_baseline))
    observe_delivery(report,'reply-sent-local-copy',client,b,'sent',be,ae,replysub,replybody,tag,timeout)
    with report.stage('reply-thread-identity'):
        msg=client.message(received[0],local_only=True)
        refs=str(msg.get('In-Reply-To',''))+' '+str(msg.get('References',''))
        require(forward[1] in re.findall(r'<([^<>]+)>',refs), 'REPLY_THREAD_REFERENCE_MISSING')
    with report.stage('unified-inbox-local-search'):
        # Unified query must contain both exact message IDs with the correct account.
        rows,_,truncated=client.ids('inbox',tag,'')
        require(not truncated,'UNIFIED_TEST_SEARCH_TRUNCATED')
        keys={(str(x['id']),str(x['account'])) for x in rows}
        require({(forward[0],b),(received[0],a)} <= keys,'UNIFIED_TEST_MESSAGES_MISSING')
    with report.stage('native-ui-star-and-unstar'):
        with native(browser,pair) as ui:
            found=ui.find(a,'inbox',be,ae,replysub,replybody,tag,timeout)
            require(found and found['id']==received[0],'NATIVE_REPLY_ID_MISMATCH')
            initial=local_observation(client,a,'starred',be,ae,replysub,replybody,tag)
            require(not initial['rows'],'DISPOSABLE_REPLY_ALREADY_STARRED')
            for expected in (True,False):
                form=ui.form('flag'); form.locator('[name=kind]').select_option('star')
                lane='star' if expected else 'unstar'; report.attempt(lane)
                ui.act('flag',form.locator('button[type=submit]').click); report.confirmed(lane)
                deadline=time.monotonic()+timeout
                while True:
                    obs=local_observation(client,a,'starred',be,ae,replysub,replybody,tag)
                    if bool(obs['match'])==expected and not obs['uncached']: break
                    require(time.monotonic()<deadline,'STAR_STATE_NOT_OBSERVED')
                    ui.page.wait_for_timeout(1000)
    live_update(report,browser,client,pair,sub,timeout,ui_timeout,
                continue_after_live_update_failure=continue_after_live_update_failure)


def live_update_browser_failure(report,phase,exc):
    """Classify a browser error without exporting exception text or mail data."""
    import traceback
    from pathlib import Path
    frames = [{'file':Path(f.filename).name,'function':f.name,'line':f.lineno}
              for f in traceback.extract_tb(exc.__traceback__)
              if Path(f.filename).name in ('mcel_email_gofer_functional.py',
                                           'mcel_email_full_functional_acceptance.py')]
    text=str(exc).lower()
    categories=[name for name,markers in (
        ('TARGET_CLOSED',('target page, context or browser has been closed','target closed','browser has been closed')),
        ('FRAME_DETACHED',('frame was detached','frame has been detached','frame detached')),
        ('EXECUTION_CONTEXT_LOST',('execution context was destroyed','cannot find context with specified id')),
        ('TIMEOUT',('timeout','timed out')),
        ('STRICT_LOCATOR',('strict mode violation',)),
        ('NAVIGATION_TRANSPORT',('net::err_',)),
        ('JAVASCRIPT',('referenceerror','typeerror','syntaxerror')),
    ) if any(marker in text for marker in markers)]
    facts={'phase':phase,'error':safe_error(exc),'categories':categories or ['UNCLASSIFIED_BROWSER_ERROR'],
           'mutation':report.data['mutations'].get('live-update','NOT_ATTEMPTED'),
           'harness_frames':frames[-8:]}
    report.data.setdefault('live_update_browser_failures',[]).append(facts);report.save()
    say('live-update-browser-failure',json.dumps(facts,sort_keys=True))


def live_update(report,browser,client,pair,original_subject,timeout,ui_timeout,*,continue_after_live_update_failure=False,min_open_seconds=0):
    """Keep the independent live projection lane isolated from other RFC checks.

    Never replay a send, even if its browser acknowledgement is uncertain.
    A browser error after submission cannot substitute for delivery evidence.
    """
    from playwright.sync_api import Error as BrowserError
    (a,ae,_),(b,be,_)=pair
    tag=report.run_id
    sub2='MCEL live update '+tag; body2='MCEL disposable '+tag+' update'
    phase='receiver-ready'
    try:
        with native(browser,pair) as receiver:
            with report.stage('live-update-receiver-ready'):
                receiver.folder(b,'inbox')
                receiver.frame.wait_for_function('''(sub)=>{const a=window.__mcelEmail.app;return a.readState('state:mail-view')==='mail' && a.readState('state:messages')?.some(r=>r.subject===sub);}''',arg=original_subject,timeout=60000)
                receiver.completed_searches=[]
            if min_open_seconds:
                # No navigation, search or manual refresh during the dwell.
                # The same open workspace must still show its original row.
                with report.stage('live-update-receiver-dwell'):
                    start=time.monotonic()
                    receiver.page.wait_for_timeout(min_open_seconds*1000)
                    require(time.monotonic()-start>=min_open_seconds,'LIVE_UPDATE_DWELL_INCOMPLETE')
                    require(receiver.frame.evaluate('''([account,folder,sub])=>{const a=window.__mcelEmail.app;const row=a.readState('state:messages')?.find(r=>r.subject===sub);return !document.hidden&&a.readState('state:mail-view')==='mail'&&a.readState('state:selected-account')===account&&a.readState('state:selected-folder')===folder&&!!row&&[...document.querySelectorAll('[data-mcel-node="surface-node:email.message-list"] [data-record-key]')].some(r=>r.getAttribute('data-record-key')===String(row.id)&&r.getClientRects().length>0&&(r.checkVisibility?.()??true));}''',['account:'+b,'folder:'+json.dumps([b,'inbox'],separators=(',',':')),original_subject]),'LIVE_UPDATE_INBOX_NOT_VISIBLE_AFTER_DWELL')
                    report.data['live_update_open_seconds']=round(time.monotonic()-start,3);report.save()
            baseline=outgoing_snapshot(client,a)
            phase='sender-open'
            try:
                with report.stage('live-update-submission'):
                    with native(browser,pair) as sender:
                        phase='sender-send'
                        sender.send(report,'live-update',a,ae,be,sub2,body2)
                        phase='sender-close'
            except BrowserError as exc:
                live_update_browser_failure(report,phase,exc)
                if not continue_after_live_update_failure: raise
                if 'live-update' not in report.data['mutations']:
                    report.check('live-update-local-delivery','BLOCKED',error='LIVE_UPDATE_NOT_SUBMITTED')
                    report.check('open-inbox-autonomous-ui-update','BLOCKED',error='LIVE_UPDATE_NOT_SUBMITTED')
                    return
                # An attempted or acknowledged mutation might already have committed.
                # Continue read-only observation, not another send.
            phase='receiver-focus'
            focused=True
            try:
                with report.stage('live-update-receiver-focus'):
                    receiver.page.bring_to_front()
            except BrowserError as exc:
                live_update_browser_failure(report,phase,exc)
                if not continue_after_live_update_failure: raise
                focused=False
            phase='local-delivery'
            try:
                update=observe_delivery(report,'live-update-local-delivery',client,b,'inbox',ae,be,sub2,body2,tag,timeout,
                                        outgoing=outgoing_observer(report,'live-update',client,a,sub2,baseline))
            except Blocked as exc:
                if not continue_after_live_update_failure or str(exc) not in (
                    'AUTOMATIC_ORIGINAL_HYDRATION_NOT_OBSERVED','AUTOMATIC_HEADER_SYNC_NOT_OBSERVED',
                    'OUTGOING_JOB_FAILED','OUTGOING_CANDIDATE_FAILED'): raise
                report.check('open-inbox-autonomous-ui-update','BLOCKED',error='LIVE_UPDATE_DELIVERY_UNVERIFIED')
                return
            if not focused:
                report.check('open-inbox-autonomous-ui-update','BLOCKED',error='LIVE_UPDATE_RECEIVER_FOCUS_FAILED')
                return
            phase='receiver-projection'
            wait_open_inbox_update(report,receiver,b,update[0],sub2,ui_timeout,continue_after_live_update_failure=continue_after_live_update_failure)
            phase='receiver-close'
    except BrowserError as exc:
        # Opening or closing the dedicated receiver context may also fail.
        # Keep the failure visible; independent later RFC tests get new contexts.
        if not continue_after_live_update_failure: raise
        live_update_browser_failure(report,phase,exc)
        report.check('live-update-browser-lifecycle','FAIL',error=safe_error(exc))


def wait_open_inbox_update(report,receiver,account,message_id,subject,ui_timeout,*,continue_after_live_update_failure=False):
    from playwright.sync_api import Error as BrowserError
    try:
        with report.stage('open-inbox-autonomous-ui-update'):
            receiver.frame.wait_for_function('''([account,folder,id,sub])=>{
                const a=window.__mcelEmail.app;
                return !document.hidden && a.readState('state:mail-view')==='mail' &&
                    a.readState('state:selected-account')===account && a.readState('state:selected-folder')===folder &&
                    a.readState('state:messages')?.some(r=>String(r.id)===id && r.subject===sub) &&
                    [...document.querySelectorAll('[data-mcel-node="surface-node:email.message-list"] [data-record-key]')]
                       .some(r=>r.getAttribute('data-record-key')===id && r.getClientRects().length>0 && (r.checkVisibility?.()??true));
            }''',arg=['account:'+account,'folder:'+json.dumps([account,'inbox'],separators=(',',':')),message_id,subject],polling=250,timeout=ui_timeout*1000)
    except BrowserError as exc:
        live_update_browser_failure(report,'receiver-projection',exc)
        record_live_update_timeout(report,receiver,account,message_id,subject)
        if not continue_after_live_update_failure: raise


def record_live_update_timeout(report,receiver,account,message_id,subject):
    """Read-only, sanitized evidence; no refresh, navigation or message content."""
    account_key='account:'+account
    folder_key='folder:'+json.dumps([account,'inbox'],separators=(',',':'))
    facts={'scope':'open inbox only','completed_inbox_snapshots':0,'snapshot_contains_exact_message':False}
    try:
        snapshots=[result for q,result in receiver.completed_searches
                   if q.get('account')==account and q.get('folder')=='inbox' and q.get('query')=='']
        facts['completed_inbox_snapshots']=len(snapshots)
        facts['snapshot_contains_exact_message']=any(str(r.get('id'))==message_id and r.get('subject')==subject for result in snapshots for r in result.get('messages',[]))
        facts['browser']=receiver.frame.evaluate('''([account,folder,id,sub])=>{
            const a=window.__mcelEmail.app;
            const rows=a.readState('state:messages')||[];
            const elements=[...document.querySelectorAll('[data-mcel-node="surface-node:email.message-list"] [data-record-key]')].filter(r=>r.getAttribute('data-record-key')===id);
            const refresh=a.receipts().filter(r=>r.intentId==='intent:refresh');
            return {visible_document:!document.hidden,mail_view:a.readState('state:mail-view')==='mail',expected_account:a.readState('state:selected-account')===account,expected_folder:a.readState('state:selected-folder')===folder,state_exact_match:rows.some(r=>String(r.id)===id&&r.subject===sub),dom_exact_match:elements.length>0,dom_visible:elements.some(r=>r.getClientRects().length>0&&(r.checkVisibility?.()??true)),refresh_receipts:refresh.length,completed_refresh_receipts:refresh.filter(r=>r.disposition==='completed').length};
        }''',[account_key,folder_key,message_id,subject])
    except Exception as exc:
        facts['diagnostic_error']=safe_error(exc)
    report.data['open_inbox_update_timeout']=facts;report.save()
    say('open-inbox-update-diagnostic',json.dumps(facts,sort_keys=True))


def verify_attachment_parts(msg, fixtures):
    expected = {name:(kind,raw) for name,kind,raw in fixtures}
    actual = {}
    for part in msg.iter_attachments():
        name=part.get_filename()
        require(name not in actual, 'DUPLICATE_ATTACHMENT_NAME')
        actual[name]=(part.get_content_type(),part.get_payload(decode=True))
    require(actual==expected,'ATTACHMENT_MIME_BYTES_MISMATCH')


def attachment_fixtures(tag):
    return [('fixture-'+tag+'.bin','application/octet-stream',bytes(range(256))*16),
              ('fixture-'+tag+'.txt','text/plain',('MCEL attachment '+tag+'\r\n').encode('ascii'))]


def attachment_manifest(fixtures):
    import hashlib
    return [{'size':len(raw),'sha256':hashlib.sha256(raw).hexdigest()} for _,_,raw in fixtures]


def attachments(report, browser, client, pair, timeout):
    (a,ae,_),(b,be,_)=pair
    tag=report.run_id; subject='MCEL attachment '+tag; body='MCEL disposable attachment '+tag
    fixtures=attachment_fixtures(tag)
    report.data['attachment_fixtures']=attachment_manifest(fixtures);report.save()
    attachment_baseline=outgoing_snapshot(client,a)
    with report.stage('native-ui-attachment-submission'):
        with native(browser,pair) as ui:
            ui.choose('account:'+a);before=ui.sequence()
            try:
                ui.act('compose',ui.button('Compose').click)
                ui.receipt('prepare-draft',before);ui.wait_state('mail-view','compose')
            except Exception:
                # Record safe receipt categories only, never draft text, raw
                # provider messages or arbitrary receipt reasons.
                try:
                    rows=ui.frame.evaluate('''s=>window.__mcelEmail.app.receipts().filter(r=>r.sequence>s&&['intent:compose','intent:prepare-draft'].includes(r.intentId)).map(r=>({intent:r.intentId,disposition:r.disposition,reason:r.reason==='authority-denied'?'authority-denied':r.reason==='Mail operation not admitted'?'port-busy-or-not-admitted':r.reason?'other':''}))''',before)
                    report.data['attachment_compose_receipts']=rows;report.save()
                    say('attachment-compose-receipts',json.dumps(rows,sort_keys=True))
                except Exception:
                    pass  # Diagnostic failure must not mask the original error.
                raise
            form=ui.form('send')
            for k,v in {'from_email':ae,'to':be,'subject':subject,'body':body}.items():form.locator('[name='+k+']').fill(v)
            form.locator('input[type=file]').set_input_files([{'name':name,'mimeType':kind,'buffer':raw} for name,kind,raw in fixtures])
            manifest=form.locator('[name=attachment_manifest]').input_value()
            require(all(name in manifest and str(len(raw))+' bytes' in manifest for name,_,raw in fixtures),'ATTACHMENT_MANIFEST_MISSING')
            report.attempt('attachments');ui.act('send',form.locator('button[type=submit]').click,confirm=True);report.confirmed('attachments');ui.wait_state('mail-view','mail')
    received=observe_delivery(report,'attachment-automatic-receive',client,b,'inbox',ae,be,subject,body,tag,timeout,outgoing=outgoing_observer(report,'attachments',client,a,subject,attachment_baseline))
    sent=observe_delivery(report,'attachment-local-sent-copy',client,a,'sent',ae,be,subject,body,tag,timeout)
    with report.stage('attachment-mime-byte-integrity'):
        for key in (sent[0],received[0]):verify_attachment_parts(client.message(key,local_only=True),fixtures)
    verify_native_download(report,browser,pair,received[0],tag,fixtures,timeout)


def verify_native_download(report,browser,pair,received_id,tag,fixtures,timeout):
    (a,ae,_),(b,be,_)=pair
    subject='MCEL attachment '+tag; body='MCEL disposable attachment '+tag
    with report.stage('native-ui-attachment-download-integrity'):
        with native(browser,pair) as ui:
            found=ui.find(b,'inbox',ae,be,subject,body,tag,timeout)
            require(found and found['id']==received_id,'NATIVE_ATTACHMENT_MESSAGE_ID_MISMATCH')
            ui.frame.wait_for_function('n=>window.__mcelEmail.app.readState("state:attachments")?.length===n',arg=len(fixtures))
            rows=ui.state('attachments');require({r['name'] for r in rows}=={n for n,_,_ in fixtures},'ATTACHMENT_NAMES_MISMATCH')
            for name,_,raw in fixtures:
                key=next(r['id'] for r in rows if r['name']==name)
                row=ui.frame.locator('[data-mcel-node="surface-node:email.attachment-list"] [data-select-key='+json.dumps(key)+']')
                ui.act('choose-attachment',row.click)
                ui.wait_state('attachment',key)
                # MCEL presentation may shorten a semantic action's label.
                # Bind to the visible native intent, not the authored label.
                button=ui.frame.locator('button[data-intent="intent:download"]:visible')
                require(button.count()==1,'NATIVE_ATTACHMENT_DOWNLOAD_CONTROL_MISSING')
                with ui.page.expect_download(timeout=60000) as info:
                    ui.act('download',button.click,timeout=60000)
                download=info.value
                require(download.suggested_filename==name and Path(download.path()).read_bytes()==raw,'NATIVE_ATTACHMENT_DOWNLOAD_MISMATCH')
    report.data['coverage_limits']['attachment-roundtrip']='PASS_TESTED_FIXTURES';report.save()


def prior_attachment_run(root,tag):
    require(bool(re.fullmatch('[a-f0-9]{24}',tag)),'INVALID_ATTACHMENT_RUN_ID')
    saved=json.loads((root/'runtime'/'reports'/'mcel_email_gofer_functional'/tag/'report.json').read_text(encoding='utf-8'))
    require(saved.get('schema')=='mcel.email.gofer-functional.v1' and saved.get('run_id')==tag and saved.get('suite')=='attachments' and saved.get('mutations',{}).get('attachments')=='UI_ACKNOWLEDGED','ACKNOWLEDGED_ATTACHMENT_RUN_REQUIRED')
    checks=saved.get('checks',{})
    require(all(checks.get(k,{}).get('status')=='PASS' for k in ('native-ui-attachment-submission','attachment-automatic-receive','attachment-local-sent-copy','attachment-mime-byte-integrity')),'PRIOR_ATTACHMENT_TRANSPORT_NOT_VERIFIED')
    require(saved.get('attachment_fixtures')==attachment_manifest(attachment_fixtures(tag)),'ATTACHMENT_FIXTURE_MANIFEST_MISMATCH')
    require(all(saved.get(k) is False for k in ('manual_sync','manual_prefetch','manual_provider_renewal')),'PRIOR_ATTACHMENT_AUTONOMY_NOT_VERIFIED')
    return saved


def retest_attachment_download(report,browser,client,pair,root,tag,timeout):
    prior_attachment_run(root,tag)
    report.data['source_attachment_run']=tag;report.save()
    (a,ae,_),(b,be,_)=pair
    subject='MCEL attachment '+tag;body='MCEL disposable attachment '+tag
    fixtures=attachment_fixtures(tag)
    report.data['attachment_fixtures']=attachment_manifest(fixtures);report.save()
    with report.stage('existing-attachment-local-mime-integrity'):
        received=local_observation(client,b,'inbox',ae,be,subject,body,tag)['match']
        sent=local_observation(client,a,'sent',ae,be,subject,body,tag)['match']
        require(received is not None and sent is not None,'EXISTING_ATTACHMENT_ORIGINAL_MISSING')
        for key in (sent[0],received[0]):verify_attachment_parts(client.message(key,local_only=True),fixtures)
    verify_native_download(report,browser,pair,received[0],tag,fixtures,timeout)


TOKEN_META_JS = r'''const fs=require('fs'),crypto=require('crypto');const out=[];
for(const slot of process.argv.slice(1)) {
 if(!/^[a-f0-9]{64}$/.test(slot))process.exit(2);
 const row={};for(const name of ['session','capability']) {
  try {const raw=fs.readFileSync('/data/mc-atomic-auth/'+slot+'/'+name+'.jwt','utf8').trim();
   if(raw.length>32768)throw Error();const c=JSON.parse(Buffer.from(raw.split('.')[1],'base64url'));
   if(!Number.isSafeInteger(c.exp))throw Error();
   row[name]={exp:c.exp,digest:crypto.createHash('sha256').update(raw).digest('hex')};
  } catch {row[name]=null;}
 }out.push(row);
}process.stdout.write(JSON.stringify({container_unix_seconds:Date.now()/1000,rows:out}));'''


def token_meta(record, pair):
    slots=[entry['slot'] for _,_,entry in pair]
    raw=g.docker('exec',g.container_name(record),'node','-e',TOKEN_META_JS,*slots,timeout=15)
    try:
        sample=json.loads(raw)
    except (ValueError, TypeError):
        raise Blocked('TOKEN_METADATA_INVALID') from None
    require(isinstance(sample,dict),'TOKEN_METADATA_INVALID')
    # Sample the same clock that Gofer uses, in the same invocation as the
    # token reads. Never substitute host wall time for an unavailable sample.
    now=sample.get('container_unix_seconds')
    require(type(now) in (int,float) and 0<now<=8.64e12,'TOKEN_CONTAINER_TIME_INVALID')
    rows=sample.get('rows')
    require(isinstance(rows,list) and len(rows)==len(pair) and all(isinstance(row,dict) for row in rows),'TOKEN_METADATA_INVALID')
    return now,rows


def renewed(before, after, now):
    return bool(before and after and after['digest']!=before['digest'] and
                after['exp']>before['exp'] and after['exp']>now)


def renewal(report,browser,root,record,pair,timeout,delivery_timeout):
    # No forced expiry, token deletion, SDK invocation or test-triggered provider calls.
    with report.stage('autonomous-session-and-capability-renewal'):
        _,baseline=token_meta(record,pair)
        require(all(row.get('session') and row.get('capability') for row in baseline),'RENEWAL_BASELINE_TOKEN_MISSING')
        deadline=time.monotonic()+timeout; observed=[{'session':False,'capability':False} for _ in pair]; next_notice=0
        while True:
            now,rows=token_meta(record,pair)
            for i,row in enumerate(rows):
                for key in ('session','capability'):
                    observed[i][key]|=renewed(baseline[i][key],row.get(key),now)
            if time.monotonic()>=next_notice:
                say('renewal-progress',json.dumps({'accounts':observed,'original_session_seconds_remaining':[max(0,int(r['session']['exp']-now)) for r in baseline]})); next_notice=time.monotonic()+60
            # Cross the original session expiration and prove valid replacement on both accounts.
            if all(all(r.values()) for r in observed) and all(now>=r['session']['exp'] for r in baseline) and all(r.get('session') and r['session']['exp']>now and r.get('capability') and r['capability']['exp']>now for r in rows): break
            require(time.monotonic()<deadline,'AUTONOMOUS_RENEWAL_NOT_OBSERVED')
            time.sleep(min(15,max(0,deadline-time.monotonic())))
    (a,ae,_),(b,be,_)=pair
    tag=report.run_id; sub='MCEL renewal '+tag; body='MCEL disposable '+tag+' renewal'
    with report.stage('post-renewal-native-send'):
        with native(browser,pair) as ui: ui.send(report,'renewal-send',a,ae,be,sub,body)
    path,record=g.state(root); client=g.authenticated(root,record,path)
    observe_delivery(report,'post-renewal-automatic-receive',client,b,'inbox',ae,be,sub,body,tag,delivery_timeout)


PAUSE='/data/mc-atomic-auth/proof-offline'


@contextmanager
def atomic_auth_denial(record, owner):
    name=g.container_name(record)
    require(re.fullmatch('[a-f0-9]{24}',owner),'INVALID_OUTAGE_OWNER')
    # Atomic create, refuse stale/migration markers; only remove this run's marker.
    g.docker('exec',name,'sh','-c','umask 077; set -C; printf %s "$2" > "$1"','sh',PAUSE,owner)
    try:
        yield
    finally:
        clear_atomic_auth_denial(record,owner)


def clear_atomic_auth_denial(record, owner):
    require(re.fullmatch('[a-f0-9]{24}',owner),'INVALID_OUTAGE_OWNER')
    g.docker('exec',g.container_name(record),'sh','-c','if [ ! -e "$1" ]; then exit 0; fi; [ "$(cat "$1")" = "$2" ] && rm -f "$1"','sh',PAUSE,owner)


def prove_samples(client,pair):
    for aid,_,entry in pair:
        samples=entry.get('sample_hashes',{})
        require(bool(samples.get('all')),'MIGRATION_SAMPLE_MISSING')
        for folder, hashes in samples.items():
            if hashes:
                require(migration.local_sample(client,aid,folder,hashes,hashed=True),'PERSISTED_LOCAL_SAMPLE_MISSING')


def outage(report,browser,root,record,client,pair,restart,timeout):
    with report.stage('local-samples-before-outage'):
        prove_samples(client,pair)
    with report.stage('atomic-auth-denial-local-access'):
        with atomic_auth_denial(record,report.run_id):
            prove_samples(client,pair)
            # Gateway reads of actual local messages, not direct provider reads.
            with native(browser,pair) as ui:
                for aid,_,entry in pair:
                    rows,_,_=client.ids('all','',aid)
                    hashes=set(entry['sample_hashes']['all']); witness=None
                    for row in rows[:100]:
                        try: msg=client.message(row['id'],local_only=True)
                        except g.GoferError as exc:
                            if str(exc)!='GOFER_MESSAGE_UNAVAILABLE': raise
                            continue
                        if migration.digest(migration.normalize(msg.get('Message-ID'))) in hashes:
                            witness=str(row['id']); break
                    require(witness is not None,'OUTAGE_GATEWAY_SAMPLE_MISSING')
                    ui.folder(aid,'all')
                    # The existing migrated sample may not be on the first page; the
                    # gateway detail is checked directly via its authenticated API.
                    r=ui.page.evaluate('''async id=>{const r=await fetch('/api/applications/email',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'detail',id})});const x=await r.json();return {http:r.status,ok:x.ok,id:x.id,message_id:x.message_id}}''',witness)
                    require(r['http']==200 and r['ok'] is True and str(r['id'])==witness and migration.digest(migration.normalize(r['message_id'])) in hashes,'OUTAGE_AUTHENTICATED_DETAIL_FAILED')
            if restart:
                before=g.inspect(record,require_running=True)
                g.docker('restart',g.container_name(record),timeout=120)
                deadline=time.monotonic()+timeout
                while True:
                    try:
                        after=g.inspect(record,require_running=True)
                        if g.Client(record).call('/healthz',timeout=5)[0]==200: break
                    except (g.GoferError,OSError): pass
                    require(time.monotonic()<deadline,'GOFER_RESTART_READINESS_TIMEOUT'); time.sleep(2)
                require(after['Id']==before['Id'] and after['State']['StartedAt']!=before['State']['StartedAt'],'GOFER_RESTART_NOT_OBSERVED')
                path,_=g.state(root); prove_samples(g.authenticated(root,record,path),pair)
                report.check('gofer-restart-under-atomic-auth-denial','PASS')
    with report.stage('atomic-auth-denial-cleanup'):
        g.docker('exec',g.container_name(record),'sh','-c','test ! -e "$1"','sh',PAUSE)


def run(args):
    root=Path.cwd().resolve(); report=Results(root,args.suite)
    from main_computer.auth_bootstrap import _private_folder
    try:
        lock=_private_folder(g.private_state(root).parent/'functional-acceptance-lock')/'lock'
        with g._auth_lock(lock):
            return run_locked(args,root,report)
    except Exception as exc:
        report.check('acceptance-lock','BLOCKED',error=safe_error(exc)); return report.finish()


def run_locked(args,root,report):
    try:
        with report.stage('gofer-only-preflight'):
            require(g.local_store_mode(root),'GOFER_ONLY_CUTOVER_REQUIRED')
            if args.authorize_gofer_restart:
                report.data['gofer_preflight_recovery']=g.recover_published_endpoint(root);report.save()
            gofer_witness(root)
            path,record=g.state(root)
            from tools.mcel_email_gofer_migrate import require_blob_image
            require_blob_image(record)
            client=g.authenticated(root,record,path)
            pair=migrated_pair(migration.load(migration.journal_path(root)),client.sending_accounts())
            report.data['tested_migrated_accounts']=len(pair); report.save()
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser,_=launch_semantic_browser(p)
            try:
                suites=('core','renewal','outage') if args.suite=='all' else (args.suite,)
                for suite in suites:
                    try:
                        path,record=g.state(root); client=g.authenticated(root,record,path)
                        if suite=='core': core(report,browser,client,pair,args.timeout,args.ui_timeout)
                        elif suite=='attachments':
                            if args.retest_attachment_download: retest_attachment_download(report,browser,client,pair,root,args.retest_attachment_download,args.timeout)
                            else: attachments(report,browser,client,pair,args.timeout)
                        elif suite=='flags':
                            from tools.mcel_email_gofer_flags_acceptance import flags
                            flags(report,browser,client,pair,root,record,args.source_flag_run,args.timeout)
                        elif suite=='folders':
                            from tools.mcel_email_gofer_folders_acceptance import folders
                            folders(report,browser,client,pair,root,record,args.timeout)
                        elif suite=='renewal': renewal(report,browser,root,record,pair,args.renewal_timeout,args.timeout)
                        elif suite=='outage': outage(report,browser,root,record,client,pair,args.authorize_gofer_restart,args.timeout)
                    except Exception as exc:
                        report.check(suite+'-suite','FAIL',error=safe_error(exc))
                    else: report.check(suite+'-suite','PASS')
                if args.authorize_cli_restart and args.suite not in ('flags','folders'):
                    with report.stage('cli-restart-persistent-local-store'):
                        restart_cli(root,args.timeout); gofer_witness(root)
                        with native(browser,pair): pass
                        path,record=g.state(root); prove_samples(g.authenticated(root,record,path),pair)
            finally: browser.close()
    except KeyboardInterrupt:
        report.check('runner','BLOCKED',error='INTERRUPTED')
    except Exception as exc:
        report.check('runner','BLOCKED',error=safe_error(exc))
    return report.finish()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--suite',choices=('core','renewal','outage','attachments','flags','folders','all'),default='core')
    p.add_argument('--authorize-test-mail',action='store_true')
    p.add_argument('--authorize-test-flags',action='store_true')
    p.add_argument('--authorize-test-folder-mutations',action='store_true')
    p.add_argument('--authorize-test-permanent-delete',action='store_true')
    p.add_argument('--source-flag-run',metavar='RUN_ID',help='Previously passed core run supplying a disposable message')
    p.add_argument('--retest-attachment-download',metavar='RUN_ID',help='Verify existing delivered attachment fixtures without sending another message')
    p.add_argument('--authorize-atomic-auth-denial',action='store_true')
    p.add_argument('--authorize-gofer-restart',action='store_true')
    p.add_argument('--authorize-cli-restart',action='store_true')
    p.add_argument('--recover-outage',metavar='RUN_ID',help='Clear only a marker owned by a previous interrupted acceptance run')
    p.add_argument('--timeout',type=int,default=300)
    p.add_argument('--ui-timeout',type=int,default=90)
    p.add_argument('--renewal-timeout',type=int,default=4500)
    args=p.parse_args(argv)
    if args.recover_outage:
        root=Path.cwd().resolve(); owner=args.recover_outage
        if not re.fullmatch('[a-f0-9]{24}',owner): p.error('invalid run ID')
        report=root/'runtime'/'reports'/'mcel_email_gofer_functional'/owner/'report.json'
        if not report.is_file(): p.error('matching acceptance report required')
        saved=json.loads(report.read_text(encoding='utf-8'))
        if saved.get('run_id')!=owner or saved.get('suite') not in ('outage','all'): p.error('matching outage report required')
        from main_computer.auth_bootstrap import _private_folder
        lock=_private_folder(g.private_state(root).parent/'functional-acceptance-lock')/'lock'
        with g._auth_lock(lock):
            _,record=g.state(root); g.inspect(record,require_running=True); clear_atomic_auth_denial(record,owner)
        say('OUTAGE_MARKER_CLEARED'); return 0
    if args.retest_attachment_download:
        if args.suite!='attachments' or args.authorize_test_mail or args.authorize_cli_restart or args.authorize_gofer_restart or args.authorize_atomic_auth_denial: p.error('read-only retest requires --suite attachments and no mutation authorization')
        if not re.fullmatch('[a-f0-9]{24}',args.retest_attachment_download): p.error('invalid run ID')
    elif args.suite in ('core','renewal','attachments','folders','all') and not args.authorize_test_mail: p.error('--authorize-test-mail required')
    if args.suite in ('outage','all') and not args.authorize_atomic_auth_denial: p.error('--authorize-atomic-auth-denial required')
    if args.suite=='flags':
        if not args.source_flag_run or not re.fullmatch('[a-f0-9]{24}',args.source_flag_run): p.error('flags requires --source-flag-run with a passed core run ID')
        if not (args.authorize_test_flags and args.authorize_gofer_restart and args.authorize_cli_restart): p.error('flags requires explicit flag mutation and both restart authorizations')
        if args.authorize_test_mail or args.authorize_atomic_auth_denial: p.error('flags must not send email or deny provider authentication')
    elif args.source_flag_run or args.authorize_test_flags: p.error('flag options require --suite flags')
    if args.suite=='folders':
        if not (args.authorize_test_folder_mutations and args.authorize_test_permanent_delete and args.authorize_cli_restart and args.authorize_gofer_restart): p.error('folders requires explicit folder mutation, permanent delete, and both restart authorizations')
        if args.authorize_atomic_auth_denial: p.error('folders must not deny provider authentication')
    elif args.authorize_test_folder_mutations or args.authorize_test_permanent_delete: p.error('folder options require --suite folders')
    if not (30<=args.timeout<=1800 and 10<=args.ui_timeout<=600 and 60<=args.renewal_timeout<=7200): p.error('invalid timeout')
    return run(args)

if __name__=='__main__': raise SystemExit(main())
