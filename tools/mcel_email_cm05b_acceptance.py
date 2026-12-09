"""CM05B: focused live credential UI acceptance on the retained CM04 fixture.

Inherits the scoped CM05A backend proof. No server provisioning, no incumbent
account mutation, no password/HTTP body in the public report, no automatic
retry of uncertain writes. Actual process-interruption recovery remains a
separate operational certification; UI recovery is exercised by browser mocks.
"""
from __future__ import annotations
import argparse
from copy import copy, deepcopy
import hashlib
import json
from pathlib import Path
import secrets
from urllib.parse import urlsplit

from main_computer import mcel_email_credentials as cred
from tools import mcel_email_cm05a_acceptance as a1
from tools import mcel_email_cm05_acceptance as cm05
from tools import mcel_email_managed_acceptance as h
from tools import mcel_email_rfc_functional as f
from tools.mcel_email_gofer_functional import native, observe_delivery
from tools.mcel_email_full_functional_acceptance import require, gofer_witness

g,m,d,r=h.g,h.m,h.d,h.r
MODAL='[data-mcel-semantic-modal="email-credentials"]'
FINAL=('CM05A-resume-evidence','CM05A-resume-admission','CM05A-managed-resume-originals',
       'CM05A-managed-recover','CM05A-after-managed-submit','CM05A-managed-outgoing',
       'CM05A-after-managed-inbound-submit','CM05A-managed-incoming','CM05A-final-independent-witness',
       'CM05A-managed-resume-preserved-inbound',*cm05.CLEAN)
EARLIER={'interrupted_cm05a':('CM05A-invalid-candidate-refused','CM05A-external-password-change'),
         'managed_interruption':('CM05A-resume-saved-credentials','CM05A-local-outgoing','CM05A-local-incoming','CM05A-managed-interruption')}

class Report(h.Report):
    def __init__(self,root,fixture):
        self.run_id=secrets.token_hex(12)
        self.path=root/'runtime'/'reports'/'mcel_email_cm05b_acceptance'/self.run_id/'report.json'
        self.data={'schema':'mcel.email.cm05b-acceptance.v1','run_id':self.run_id,'fixture':fixture,
                   'status':'RUNNING','checks':{},'mutations':{},'manual_sync':False,'manual_prefetch':False,
                   'scope':'native credential UI; retained disposable managed fixture; scoped live local and coordinated change',
                   'coverage_limits':{'actual-process-restart':'NOT_CERTIFIED','production-mail':'NOT_CERTIFIED','local-principal-isolation':'NOT_CERTIFIED','live-ui-interruption-recovery':'NOT_CERTIFIED_BROWSER_MOCK_ONLY','automatic-authentication-failure-detection':'NOT_EXPOSED_BY_CURRENT_READ_API'}}
        self.save()


def read_backend(root,run,fixture):
    require(bool(h.RUN.fullmatch(run)),'CM05B_BACKEND_REPORT_ID_INVALID')
    raw=(root/'runtime'/'reports'/'mcel_email_cm05a_acceptance'/run/'report.json').read_bytes();row=json.loads(raw)
    require(row.get('schema')=='mcel.email.cm05a-acceptance.v1' and row.get('run_id')==run and row.get('fixture')==fixture and row.get('manual_sync') is False and row.get('manual_prefetch') is False,'CM05B_BACKEND_REPORT_INVALID')
    return row,hashlib.sha256(raw).hexdigest()


def evidence(root,a):
    prior,prior_hash=a1.evidence(root,a.cm05_report,a.fixture);source,_=cm05.load_evidence(root,a.live_report)
    require(cm05.live_evidence(source,a.fixture) and prior.get('inherited_evidence',{}).get('live-update',{}).get('run_id')==a.live_report,'CM05B_LIVE_EVIDENCE_INVALID')
    backend,digest=read_backend(root,a.cm05a_report,a.fixture)
    refs=backend.get('inherited_evidence',{})
    require(backend.get('status')=='PASS' and bool(backend.get('checks')) and all(x.get('status')=='PASS' for x in backend['checks'].values()) and refs.get('cm05',{}).get('run_id')==a.cm05_report and refs.get('cm05',{}).get('sha256')==prior_hash,'CM05B_BACKEND_EVIDENCE_INVALID')
    scope=backend.get('coverage_limits',{}).get('credential-replacement')
    if scope=='PASS_RECOVERED_EXTERNAL_AND_TESTED_MANAGED_BACKEND':
        require(cm05.all_pass(backend,FINAL),'CM05B_BACKEND_FINAL_CHECKS_MISSING')
        for key,checks in EARLIER.items():
            ref=refs.get(key,{})
            old,old_hash=read_backend(root,ref.get('run_id',''),a.fixture)
            require(old_hash==ref.get('sha256') and set(checks)<=set(ref.get('checks',[])) and cm05.all_pass(old,checks),'CM05B_BACKEND_CHAIN_INVALID')
    else:
        require(scope=='PASS_TESTED_FIXTURE_BACKEND' and cm05.all_pass(backend,('CM05A-invalid-candidate-refused','CM05A-external-password-change','CM05A-local-replace','CM05A-local-outgoing','CM05A-local-incoming','CM05A-managed-interruption','CM05A-managed-recover','CM05A-managed-outgoing','CM05A-managed-incoming','CM05A-final-independent-witness',*cm05.CLEAN)),'CM05B_BACKEND_SCOPE_INVALID')
    return source,{'run_id':a.cm05a_report,'sha256':digest,'credential-replacement':scope}


def inventory(root):
    return {k:v['email'] for k,v in f.client(root).sending_accounts().items()}


def admit_fixture(root,j,source,host,net,base,authorize_network_refresh=False):
    """Validate with a provisional identity; do not write the journal here.

    Only network ID replacement under identical network names is permitted.
    Historical evidence and the original account/container/mount bindings
    are not waived. The caller holds the functional acceptance lock.
    """
    previous=j.data['gofer_identity'];current=h.gofer_identity(root)
    require(base==j.data['baseline'],'CM05B_INCUMBENT_ACCOUNTS_CHANGED')
    refresh=None;view=j
    if previous!=current:
        require(set(previous)==set(current)=={'id','networks','mounts'}
                and previous['id']==current['id'] and previous['mounts']==current['mounts'],
                'CM05B_CONTAINER_OR_MOUNTS_CHANGED')
        old,new=previous['networks'],current['networks']
        require(isinstance(old,dict) and isinstance(new,dict) and bool(old)
                and old.keys()==new.keys()
                and all(isinstance(v,str) and bool(v) for v in (*old.values(),*new.values())),
                'CM05B_NETWORK_MEMBERSHIP_CHANGED_OR_UNVERIFIED')
        require(authorize_network_refresh,'CM05B_NETWORK_REFRESH_AUTHORIZATION_REQUIRED')
        # All existing admission checks, including the trust target, see the
        # proposed identity. No persistent baseline is changed until they pass.
        view=copy(j);view.data=deepcopy(j.data);view.data['gofer_identity']=deepcopy(current)
        refresh={'previous':deepcopy(previous),'current':deepcopy(current),
                 'changed_network_count':sum(old[k]!=new[k] for k in old)}
    remote,pws=cm05.admit(root,view,source,host,net,base)
    require(not cred.pending(remote),'CM05B_MANAGED_RECOVERY_PENDING')
    require(inventory(root)==base,'CM05B_INCUMBENT_ACCOUNTS_CHANGED_DURING_ADMISSION')
    require(h.gofer_identity(root)==current,'CM05B_GOFER_IDENTITY_CHANGED_DURING_ADMISSION')
    return remote,pws,refresh


def identity_digest(identity):
    return hashlib.sha256(json.dumps(identity,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def modal(ui,phase,timeout=180000):
    box=ui.frame.locator(MODAL)
    ui.frame.locator(MODAL+'[data-credential-phase='+json.dumps(phase)+']:not([hidden])').wait_for(timeout=timeout)
    return box


def open_local(ui,aid,email):
    ui.choose('account:'+aid)
    ui.frame.wait_for_function('(key)=>window.__mcelEmail.app.readState("state:selected-account")===key && ["available","repair"].includes(window.__mcelEmail.app.readState("state:credential-availability"))',arg='account:'+aid,timeout=90000)
    ui.frame.locator('button[data-intent="intent:change-credentials"]:visible,button[data-intent="intent:update-credentials"]:visible').click(timeout=90000)
    box=modal(ui,'READY');require(box.get_by_text(email,exact=True).is_visible(),'CM05B_LOCAL_TARGET_UNVERIFIED');return box


def open_managed(ui,fixture,email):
    h.open_servers(ui);h.pick(ui,fixture);h.workspace_ready(ui,fixture,identities=True)
    h.act(ui,'credential:'+email).click(timeout=90000)
    box=modal(ui,'READY');require(box.get_by_text(email,exact=True).is_visible(),'CM05B_MANAGED_TARGET_UNVERIFIED');return box


def submit(ui,box,report,lane,action,aid,email,pw,fixture=None,refusal=False):
    # The browser is the sole writer for the replacement. Capture the exact
    # gateway response, then verify its semantic receipt and projected result.
    require(box.locator('[name=password]').get_attribute('type')=='password','CM05B_PASSWORD_NOT_MASKED')
    box.locator('[name=password]').fill(pw);box.locator('[name=confirmation_password]').fill(pw)
    button=box.locator('[data-credential-submit]');before=ui.sequence()
    def match(resp):
        try:
            q=resp.request.post_data_json
            return urlsplit(resp.url).path=='/api/applications/email' and resp.request.method=='POST' and q.get('action')==action and q.get('account')==aid and q.get('email')==email
        except Exception:return False
    report.attempt(lane)
    with ui.page.expect_response(match,timeout=360000) as wait:button.click()
    resp=wait.value;out=resp.json();q=resp.request.post_data_json
    expected={'action','account','email','password'}|({'server_id','confirmation'} if fixture else set())
    require(set(q)==expected and q.get('password')==pw and (not fixture or q.get('server_id')==fixture and q.get('confirmation')==email),'CM05B_GATEWAY_PAYLOAD_BINDING_INVALID')
    if refusal:
        require(resp.status!=200 and out.get('error')=='EMAIL_CM05A_CANDIDATE_AUTHENTICATION_REFUSED','CM05B_INVALID_CANDIDATE_NOT_REFUSED')
        modal(ui,'FAILED');report.data['mutations'][lane]='EXPECTED_REFUSAL';report.save()
    else:
        require(resp.status==200 and out.get('ok') is True and out.get('account')==aid and out.get('state')=='VERIFIED','CM05B_GATEWAY_RESULT_UNVERIFIED')
        ui.receipt(action,before,timeout=180000);modal(ui,'VERIFIED');report.confirmed(lane)
    require(box.locator('[name=password]').input_value()=='' and box.locator('[name=confirmation_password]').input_value()=='' and box.locator('[name=smtp_password]').input_value()=='','CM05B_SECRET_NOT_CLEARED')
    # Runtime semantic state/receipts must not contain password material.
    require(ui.frame.evaluate('''pw=>!JSON.stringify(window.__mcelEmail.app.receipts()).includes(pw)&&!document.documentElement.outerHTML.includes(pw)''',pw),'CM05B_SECRET_IN_PUBLIC_PROJECTION')
    if refusal:box.get_by_role('button',name='Cancel',exact=True).click()
    else:box.get_by_role('button',name='Close',exact=True).click()
    require(not box.is_visible(),'CM05B_MODAL_DISMISS_UNVERIFIED')


def saved(root,aid,email,config,seed,sender,tag):
    c=f.client(root);a1.preservation(c,aid,email,config,seed,sender,tag)
    c.page('/settings/accounts');code,headers,_=c.call('/api/accounts/'+aid+'/test?wizard=check','POST',form={},timeout=135)
    require(code==200 and headers.get('X-Gofer-Connection-Test')=='ok','CM05B_SAVED_CONNECTION_UNVERIFIED')
    return c


def send(root,report,lane,aid,sender,recipient):
    subject='MCEL CM05B '+lane+' '+report.run_id;body='CM05B disposable '+lane+' '+report.run_id
    with report.stage('CM05B-'+lane+'-submit'):
        report.attempt(lane);out=g.operation(root,{'action':'send','account_id':aid,'from_email':sender,'to':recipient,'subject':subject,'body':body},local_only=True)
        require(out.get('ok') is True,'CM05B_SEND_REFUSED');report.data['mutations'][lane]='BACKEND_ACKNOWLEDGED';report.save()
    return subject,body


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('host','fixture','live-report','cm05-report','cm05a-report'):p.add_argument('--'+name,required=True)
    p.add_argument('--network');p.add_argument('--timeout',type=int,default=300)
    p.add_argument('--authorize-network-refresh',action='store_true',help='Permit network ID replacement only, under identical network names and unchanged incumbent accounts/container/mounts; renew after full clean fixture admission')
    p.add_argument('--authorize-disposable-writes',action='store_true');p.add_argument('--authorize-gofer-restart',action='store_true')
    a=p.parse_args(argv)
    if not a.authorize_disposable_writes or not a.authorize_gofer_restart:p.error('both authorization flags required (temporary fixture CA only)')
    if not all(h.RUN.fullmatch(x) for x in (a.fixture,a.live_report,a.cm05_report,a.cm05a_report)) or not 60<=a.timeout<=1800:p.error('invalid report ID or timeout')
    root=Path.cwd().resolve();report=Report(root,a.fixture);j=None;admitted=False;restored=True
    try:
        with g._auth_lock(h._private_folder(g.private_state(root).parent/'functional-acceptance-lock')/'lock'):
            with report.stage('CM05B-backend-evidence'):
                source,ref=evidence(root,a);report.data['inherited_evidence']={'cm05a':ref};report.save()
            with report.stage('CM05B-fixture-admission'):
                require(g.local_store_mode(root),'CM05B_GOFER_CUTOVER_REQUIRED');gofer_witness(root)
                _,_,_,net=m.client(root,a.host,a.network);base=inventory(root)
                j=h.Journal(root,a.fixture);remote,pws,refresh=admit_fixture(root,j,source,a.host,net,base,a.authorize_network_refresh)
                plan=remote.data['plan'];sender=plan['initial_email'];email=next(x for x in pws if x!=sender);old=pws[email]
                renewal={}
                if refresh is not None:
                    event={**refresh,'run_id':report.run_id}
                    renewal={'gofer_identity':refresh['current'],'cm05b_network_refresh_history':[*j.data.get('cm05b_network_refresh_history',[]),event]}
                    report.data['network_baseline_refresh']={'authorization':'EXPLICIT','previous_sha256':identity_digest(refresh['previous']),'current_sha256':identity_digest(refresh['current']),'changed_network_count':refresh['changed_network_count']}
                    report.save()
                j.set(cleanup_verified=False,enrollment_attempts=[],cm05b={'run_id':report.run_id,'state':'ENROLLING'},**renewal);admitted=True
            try:
                with report.stage('CM05B-fixture-trust'):h.install_trust(root,j,remote)
                with report.stage('CM05B-enrollment'):
                    a_id=a1.enroll(root,j,plan,sender,pws[sender],'tls');b_id=a1.enroll(root,j,plan,email,old,'starttls');c=f.client(root);config=cred.account_config(c,b_id,email)
                    pair=[(a_id,sender,None),(b_id,email,None)];w=f.Witness(d.connection_host(plan),d.connection_host(plan),plan['ports']['imap'],{'tls':plan['ports']['tls'],'starttls':plan['ports']['starttls']},d.tls_context(plan));w.accepted(email,old)
                subject,body=send(root,report,'seed',a_id,sender,email)
                match=observe_delivery(report,'CM05B-seed-local',c,b_id,'inbox',sender,email,subject,body,report.run_id,a.timeout);seed=(subject,body,match)
                from playwright.sync_api import sync_playwright
                with sync_playwright() as pw:
                    browser,_=h.launch_semantic_browser(pw)
                    try:
                        with native(browser,pair) as ui:
                            with report.stage('CM05B-invalid-candidate-ui'):
                                box=open_local(ui,b_id,email);submit(ui,box,report,'invalid-candidate','rfc-cm05-replace',b_id,email,r.new_password(),refusal=True)
                                saved(root,b_id,email,config,seed,sender,report.run_id);w.accepted(email,old)
                            new=r.new_password()
                            with report.stage('CM05B-external-provider-change'):
                                j.set(cm05b={'run_id':report.run_id,'state':'EXTERNAL_RESET_INTENT','account':b_id,'email':email,'original':old,'candidate':new});restored=False
                                with cred.authority(root):m.admin(m.journal(root,a.fixture)).reset(email,new)
                                f.eventually(lambda:d.login(plan,email,new),a.timeout,'CM05B_NEW_REMOTE_PASSWORD_UNVERIFIED');f.eventually(lambda:w.rejected(email,old),a.timeout,'CM05B_OLD_REMOTE_PASSWORD_ACCEPTED')
                            with report.stage('CM05B-local-replacement-ui'):
                                box=open_local(ui,b_id,email);submit(ui,box,report,'local-replace','rfc-cm05-replace',b_id,email,new)
                                c=saved(root,b_id,email,config,seed,sender,report.run_id)
                            subject,body=send(root,report,'after-local',b_id,email,sender)
                            observe_delivery(report,'CM05B-after-local-outgoing',c,a_id,'inbox',email,sender,subject,body,report.run_id,a.timeout)
                            with report.stage('CM05B-managed-change-ui'):
                                j.set(cm05b={**j.data['cm05b'],'state':'MANAGED_RESTORE_INTENT'});box=open_managed(ui,a.fixture,email);submit(ui,box,report,'managed-change','rfc-cm05-managed-change',b_id,email,old,fixture=a.fixture)
                                w.accepted(email,old);f.eventually(lambda:w.rejected(email,new),a.timeout,'CM05B_REPLACED_REMOTE_PASSWORD_ACCEPTED')
                                current=m.journal(root,a.fixture);require(not cred.pending(current) and current.data['managed_mailboxes'][email]=={'state':'READY','password':old},'CM05B_REMOTE_RESTORE_UNVERIFIED')
                                c=saved(root,b_id,email,config,seed,sender,report.run_id);restored=True;j.set(cm05b={'run_id':report.run_id,'state':'RESTORED'})
                            with report.stage('CM05B-managed-status-ui'):
                                h.act(ui,'credential-status').click();box=modal(ui,'NONE');require(not box.locator('[data-credential-submit]').is_visible(),'CM05B_UNEXPECTED_RECOVERY_CONTROL');box.get_by_role('button',name='Cancel',exact=True).click()
                    finally:browser.close()
                subject,body=send(root,report,'after-managed',a_id,sender,email)
                observe_delivery(report,'CM05B-after-managed-incoming',c,b_id,'inbox',sender,email,subject,body,report.run_id,a.timeout)
                with report.stage('CM05B-final-independent-witness'):
                    f.independent(w,email,old,report.run_id,subject,'inbox',sender,email,a.timeout)
                    a1.preservation(c,b_id,email,config,seed,sender,report.run_id)
                    require(set(c.sending_accounts())==set(j.data['baseline'])|{a_id,b_id},'CM05B_ACCOUNT_IDENTITY_CHANGED')
            finally:
                if admitted and restored:h.cleanup(root,j,report)
                elif admitted:report.check('CM05B-cleanup','BLOCKED',error='CM05B_CREDENTIAL_RECOVERY_REQUIRED_RETAINED')
    except BaseException as exc:report.check('CM05B-campaign','FAIL',error=h.error(exc))
    return report.finish()

if __name__=='__main__':raise SystemExit(main())
