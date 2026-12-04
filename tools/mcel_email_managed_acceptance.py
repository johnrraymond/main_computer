"""CM04B-R: native Email acceptance on CM02B's IP-bound fixture.

No public DNS, ACME or remote shell. Retain the current service for inspection;
on the next authorized campaign, remove only the verified prior fixture on
the selected controller. Local enrollments and temporary Gofer trust are
cleaned up; --cleanup RUN retries only local cleanup.
--resume RUN --only-live-update reuses a verified recovered pre-enrollment fixture.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager, nullcontext
import ipaddress
import json
from pathlib import Path
import re
import secrets
import time
from urllib.parse import urlsplit

from main_computer import gofer_service as g, mcel_email_rfc as r
from main_computer import mcel_email_managed_servers as m, mcel_email_coolify_deployment as d
from main_computer.auth_bootstrap import _private_folder, _replace_private, _load_json
from tools import mcel_email_rfc_functional as f
from tools.mcel_email_gofer_functional import Results, NativeUI, core, attachments, native, live_update, observe_delivery
from tools.mcel_email_full_functional_acceptance import require, gofer_witness
from tools.mcel_functional_auth import ORIGIN, new_context
from tools.mcel_phase2b_browser import launch_semantic_browser

PORTS=dict(d.DEFAULT_PORTS)
RUN=re.compile(r'[0-9a-f]{24}\Z')

class Report(Results):
    def __init__(self,root,tag,cleanup=False):
        self.run_id=tag;self.path=root/'runtime'/'reports'/'mcel_email_managed_acceptance'/(secrets.token_hex(12) if cleanup else tag)/'report.json'
        self.data={'schema':'mcel.email.managed-acceptance.v1','run_id':self.path.parent.name,'source_run':tag,'status':'RUNNING','checks':{},'mutations':{},'manual_sync':False,'manual_prefetch':False,'scope':'native managed SMTP/IMAP workflow; IP-bound fixture TLS; intra-domain mail; mailbox-credential isolation only; remote service retained','coverage_limits':{k:'NOT_CERTIFIED' for k in ('public-MX-interdomain','production-DNS-TLS','DKIM','PTR','certificate-renewal','credential-replacement','local-principal-isolation','controller-registration','independent-Docker-absence','legacy-migration','network-interruption-recovery','restart-persistence')}};self.save()
    @contextmanager
    def stage(self,name):
        self.check(name,'RUNNING');start=time.monotonic()
        try:yield
        except BaseException as e:
            self.check(name,'FAIL',error=error(e),elapsed_ms=round((time.monotonic()-start)*1000));raise
        else:self.check(name,'PASS',elapsed_ms=round((time.monotonic()-start)*1000))

def error(e):
    s=str(e)
    return s if isinstance(e,(r.RFCError,f.Blocked,g.GoferError)) and re.fullmatch(r'[A-Z0-9_]{1,160}',s) else type(e).__name__

class Journal:
    def __init__(self,root,tag,initial=None):
        require(RUN.fullmatch(tag),'CM04_RUN_INVALID');self.folder=_private_folder(g.private_state(root).parent/'cm04-acceptance'/tag);self.path=self.folder/'journal.json'
        self.data=initial if initial is not None else _load_json(self.path)
        require(self.data['tag']==tag,'CM04_JOURNAL_INVALID')
        if initial is not None:self.save()
    def save(self):_replace_private(self.path,json.dumps(self.data).encode())
    def set(self,**kw):self.data.update(kw);self.save()

@contextmanager
def browser_ui(browser):
    ctx=new_context(browser,ORIGIN,viewport={'width':1400,'height':850})
    try:yield NativeUI(ctx)
    finally:ctx.close()

def response(ui,action,click,expected=None,confirm=False):
    def match(resp):
        try:
            q=resp.request.post_data_json
            return urlsplit(resp.url).path=='/api/applications/email' and resp.request.method=='POST' and q.get('action')=='rfc-cm03-'+action and all(q.get(k)==v for k,v in (expected or {}).items())
        except Exception:return False
    ui.confirm=confirm
    try:
        with ui.page.expect_response(match,timeout=90000) as wait:click()
        resp=wait.value;data=resp.json()
        if resp.status!=200 or data.get('ok') is not True:
            code=data.get('error','');require(False,code if isinstance(code,str) and re.fullmatch(r'[A-Z][A-Z0-9_]{1,140}',code) else 'CM04_NATIVE_'+action.upper().replace('-','_')+'_REFUSED')
        return data
    finally:ui.confirm=False

def area(ui):return ui.frame.locator('.cm03-workarea')
def act(ui,key):return area(ui).locator('[data-cm-action='+json.dumps(key)+']')
def field(ui,key):return area(ui).locator('[data-cm-field='+json.dumps(key)+']')
def workspace_ready(ui,uid=None,*,identities=False):
    selector='.cm03-workarea[data-cm-busy="false"][data-cm-inventory="verified"]'
    if uid is not None:selector+='[data-cm-selected-server='+json.dumps(uid)+']'
    if identities:selector+='[data-cm-identities="verified"]'
    ui_step('WORKSPACE_READY',lambda:ui.frame.locator(selector).wait_for(state='visible',timeout=90000))

def open_servers(ui):
    ui.nav('servers').click();ui.wait_state('mail-view','servers');workspace_ready(ui)

def pick(ui,uid):
    workspace_ready(ui)
    if area(ui).get_attribute('data-cm-selected-server')!=uid:
        act(ui,'server:'+uid).click()
    workspace_ready(ui,uid);act(ui,'tab:deployment').wait_for()

def ui_step(code,fn):
    # Playwright exceptions can include locators, page content or request data.
    # Record only a fixed, stage-specific error rather than raw exception text.
    from playwright.sync_api import TimeoutError as BrowserTimeout
    try:return fn()
    except BrowserTimeout:raise f.Blocked('CM04_'+code+'_TIMEOUT') from None


def mailbox_observation(root,uid,email,ui):
    # Read-only witness, even if an earlier mutation's outcome is uncertain.
    result={}
    try:
        j=m.journal(root,uid);t=j.data.get('cm03_task',{});entry=j.data.get('managed_mailboxes',{}).get(email,{})
        result['journal']={'action':t.get('action'),'state':t.get('state'),'mailbox_state':entry.get('state','ABSENT')}
        code=t.get('error','')
        if isinstance(code,str) and re.fullmatch(r'[A-Z][A-Z0-9_]{1,140}',code):result['journal']['error']=code
    except Exception as e:result['journal_error']=type(e).__name__
    try:
        result['browser']=area(ui).evaluate("""(el)=>({busy:el.dataset.cmBusy,inventory:el.dataset.cmInventory,identities:el.dataset.cmIdentities,selected_server:el.dataset.cmSelectedServer,create_present:!!el.querySelector('[data-cm-action=create]'),create_enabled:!!el.querySelector('[data-cm-action=create]:not(:disabled)'),editor_present:!!el.querySelector('[data-cm-field=mailbox]'),task_action:el.querySelector('[data-cm-task-action]')?.dataset.cmTaskAction,task_state:el.querySelector('[data-cm-task-state]')?.dataset.cmTaskState})""",timeout=2000)
    except Exception as e:result['browser_error']=type(e).__name__
    return result


def wait_task(ui,root,uid,action,timeout,*,report=None,prefix=None):
    # Require both the protected task receipt and the visible native console.
    def journal_completion():
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            j=m.journal(root,uid);t=j.data.get('cm03_task',{})
            if t.get('state')=='RUNNING':
                j=m.reconcile_task(root,j);t=j.data.get('cm03_task',{})
            if t.get('action')==action and t.get('state') in ('PASS','FAIL','INTERRUPTED'):
                code=t.get('error','');require(t['state']=='PASS',code if isinstance(code,str) and re.fullmatch(r'[A-Z][A-Z0-9_]{1,140}',code) else 'CM04_NATIVE_TASK_'+str(t['state']));return j
            ui.page.wait_for_timeout(500)
        raise f.Blocked('CM04_NATIVE_TASK_TIMEOUT')
    with report.stage(prefix+'-backend') if report and prefix else nullcontext():j=journal_completion()
    if action!='undeploy':
        with report.stage(prefix+'-projection') if report and prefix else nullcontext():
            selector='[data-cm-task-server='+json.dumps(uid)+'][data-cm-task-action='+json.dumps(action)+'][data-cm-task-state="PASS"]'
            ui_step('NATIVE_TASK_PROJECTION',lambda:area(ui).locator(selector).wait_for(state='visible',timeout=90000))
    return j

def deploy_native(ui,root,j,place,timeout):
    q=j.data;open_servers(ui);require(not area(ui).get_by_role('button',name='Return to email address setup').count(),'CM04_DIRECT_RETURN_VISIBLE')
    act(ui,'add').click();field(ui,'tls_mode').select_option('fixture-ca');field(ui,'controller').select_option(q['network']+'/'+q['controller'])
    for key,value in {'name':q['name'],'domain':q['domain'],'host':q['host']}.items():field(ui,key).fill(value)
    response(ui,'discover',act(ui,'discover').click)
    field(ui,'server_uuid').select_option(place['server_uuid']);field(ui,'project_uuid').select_option(place['project_uuid'])
    response(ui,'discover',act(ui,'environments').click);field(ui,'environment_uuid').select_option(place['environment_uuid'])
    j.set(prepare_intent=True)
    v=response(ui,'prepare',act(ui,'prepare').click,{'domain':q['domain'],'host':q['host'],'tls_mode':'fixture-ca'})['server'];uid=v['id'];j.set(server_id=uid)
    require(uid==q['tag'] and v['domain']==q['domain'] and v['host']==q['host'] and v['controller']==q['controller'] and v['network']==q['network'] and v['placement']==place and v['ports']==PORTS and v['tls_mode']=='fixture-ca' and v['connection_host']==q['ip'] and v['state']=='PREPARED','CM04_NATIVE_PREPARE_MISMATCH')
    j.set(deploy_intent=True)
    response(ui,'deploy',act(ui,'deploy').click,{'server_id':uid,'confirmation':q['domain']},True)
    remote=wait_task(ui,root,uid,'deploy',timeout+300);require(remote.data['state']=='READY','CM04_NATIVE_DEPLOY_NOT_READY');return remote

def create_ui(ui,root,uid,email,timeout,report=None):
    prefix='CM04-ADM-create-independent'
    def stage(suffix):return report.stage(prefix+'-'+suffix) if report else nullcontext()
    try:
        with stage('inventory'):
            # The workspace starts on Mailboxes. Do not reselect the current
            # tab while the asynchronous initial identity query is running.
            workspace_ready(ui,uid)
            tab=act(ui,'tab:mailboxes')
            if tab.get_attribute('aria-pressed')!='true':ui_step('MAILBOX_TAB',tab.click)
            selector='.cm03-workarea[data-cm-busy="false"][data-cm-selected-server='+json.dumps(uid)+'][data-cm-identities="verified"]'
            ui_step('MAILBOX_INVENTORY',lambda:ui.frame.locator(selector).wait_for(state='visible',timeout=90000))
        with stage('editor'):
            ui_step('MAILBOX_ADD',act(ui,'create').click)
            ui_step('MAILBOX_EDITOR',lambda:field(ui,'mailbox').fill(email))
            require(field(ui,'mailbox').input_value()==email,'CM04_MAILBOX_EDITOR_VALUE_MISMATCH')
        with stage('submission'):
            ui_step('MAILBOX_SUBMISSION',lambda:response(ui,'create-mailbox',act(ui,'save-mailbox').click,{'server_id':uid,'email':email},True))
        remote=wait_task(ui,root,uid,'create-mailbox',timeout,report=report,prefix=prefix)
        require(remote.data['managed_mailboxes'].get(email,{}).get('state')=='READY','CM04_NATIVE_MAILBOX_NOT_READY')
        with stage('identity-projection'):
            ui_step('MAILBOX_INVENTORY_PROJECTION',lambda:ui.frame.locator(selector).wait_for(state='visible',timeout=90000))
            ui_step('MAILBOX_ROW_PROJECTION',lambda:area(ui).locator('.cm03-mailbox strong').filter(has_text=re.compile('^'+re.escape(email)+'$')).wait_for(state='visible',timeout=90000))
        return remote.data['managed_mailboxes'][email]['password']
    except Exception:
        if report:
            report.data['first_mailbox_failure_witness']=mailbox_observation(root,uid,email,ui);report.save()
        raise

def account_pair(browser,root,j,report,timeout,*,only_live_update=False):
    q=j.data;uid=q['server_id'];remote=m.journal(root,uid);p=remote.data['plan'];a,b,reset=q['emails'];w=f.Witness(q['ip'],q['ip'],PORTS['imap'],{'tls':PORTS['tls'],'starttls':PORTS['starttls']},d.tls_context(p));pws={}
    with browser_ui(browser) as ui:
        open_servers(ui);pick(ui,uid)
        with report.stage('CM04-ADM-create-independent'):
            pws[b]=create_ui(ui,root,uid,b,timeout,report)
        if only_live_update:
            # The focused lane needs two connected identities, not another
            # exercise of the previously certified managed setup/return path.
            a=p['initial_email'];pws[a]=remote.data['password']
            pair=[]
            for role,email,mode in (('sender',a,'tls'),('receiver',b,'starttls')):
                with report.stage('CM04-LIVE-enroll-'+role):
                    payload=r.Target(q['domain'],q['host'],imap_port=PORTS['imap'],smtp_port=PORTS[mode],smtp_mode=mode).enrollment(email,pws[email])
                    payload.update(imap_host=q['ip'],smtp_host=q['ip'])
                    pair.append(f.enroll(browser,root,j,payload,report))
            with report.stage('CM04-LIVE-independent-authentication'):
                w.accepted(a,pws[a]);w.accepted(b,pws[b]);d.old_credential_rejected(p,a,pws[b])
            return pair,w,pws
        if not only_live_update:
            with report.stage('CM04-ADM-seed-reset-identity'):
                # Seed an independent identity outside the native reset operation.
                old=r.new_password();admin=m.admin(m.journal(root,uid));admin.add(reset,old)
            with report.stage('CM04-ADM-independent-authentication'):
                f.eventually(lambda:d.login(p,reset,old),timeout,'CM04_RESET_IDENTITY_NOT_READY')
            with report.stage('CM04-ADM-independent-delivery'):
                mid='<cm04-reset-'+q['tag']+'@'+q['domain']+'>';body='CM04 reset '+q['tag']
                d.send_fixture(p,b,pws[b],reset,'tls',mid,body);d.poll(lambda:d.mail_witness(p,reset,old,mid,body),timeout,'CM04_RESET_MAIL_MISSING')
            with report.stage('CM04-ADM-native-reset'):
                response(ui,'identities',act(ui,'identities').click,{'server_id':uid})
                response(ui,'reset-mailbox',act(ui,'reset:'+reset).click,{'server_id':uid,'email':reset},True)
                remote=wait_task(ui,root,uid,'reset-mailbox',timeout);new=remote.data['managed_mailboxes'][reset]['password']
                d.old_credential_rejected(p,reset,old);w.accepted(reset,new);w.accepted(b,pws[b]);require(d.mail_witness(p,reset,new,mid,body),'CM04_RESET_MAIL_NOT_PRESERVED')
        with report.stage('CM04-SETUP-missing-mailbox-return'):
            ui.choose('add');ui.button('Advanced').click();ui.button('Other').click();form=ui.form('enroll-other');form.locator('[name=email]').fill(a)
            node=ui.frame.locator('[data-mcel-node="surface-node:email.add-other-account"]');node.get_by_role('button',name='My Mail Servers',exact=True).click();ui.wait_state('mail-view','servers')
            workspace_ready(ui,uid,identities=True)
            act(ui,'create-requested').click();require(field(ui,'mailbox').input_value()==a,'CM04_SETUP_ADDRESS_LOST')
            response(ui,'create-mailbox',act(ui,'save-mailbox').click,{'server_id':uid,'email':a},True)
            remote=wait_task(ui,root,uid,'create-mailbox',timeout);pws[a]=remote.data['managed_mailboxes'][a]['password']
            ui_step('SETUP_RETURN_PROJECTION',lambda:area(ui).get_by_text(a+' selected for connection.',exact=True).wait_for(timeout=90000));require(sum(x.data['plan']['domain']==q['domain'] for x in m.journals(root))==1,'CM04_DUPLICATE_SERVER')
            act(ui,'return').click();ui.wait_state('mail-view','add');require(form.locator('[name=email]').input_value()==a,'CM04_SETUP_FORM_NOT_PRESERVED')
            j.data['enrollment_attempts'].append(a);j.save()
            v=response(ui,'enroll',node.get_by_role('button',name='Connect managed mailbox',exact=True).click,{'server_id':uid,'email':a});aid=v['account'];f.wait_enrollment_projection(ui,a,aid);require(aid not in j.data['baseline'] and f.client(root).sending_accounts().get(aid,{}).get('email')==a,'CM04_MANAGED_ACCOUNT_BINDING_UNVERIFIED')
    with report.stage('CM04-USER-ordinary-connect'):
        # RFC native enrollment uses a fresh disposable gateway session, not a
        # separate installation. The mailbox-only protocol authority is tested
        # independently below; local AAA tenant isolation is NOT certified.
        payload=r.Target(q['domain'],q['host'],imap_port=PORTS['imap'],smtp_port=PORTS['starttls'],smtp_mode='starttls').enrollment(b,pws[b]);payload.update(imap_host=q['ip'],smtp_host=q['ip']);second=f.enroll(browser,root,j,payload,report)
        w.accepted(a,pws[a]);w.accepted(b,pws[b]);d.old_credential_rejected(p,a,pws[b])
        if not only_live_update:
            # Mailbox-only credentials must not grant ANY administrative action.
            unauthorized=d.FixtureAdmin(p,pws[b]);unauthorized.rejected()
            password_hash=r.password_hash(r.new_password());negative='denied-'+q['tag']+'@'+q['domain']
            unauthorized.request('add',{'email':negative,'hash':password_hash},denied=True)
            unauthorized.request('reset',{'email':reset,'hash':password_hash},denied=True)
            unauthorized.request('revoke',denied=True)
            require(m.admin(m.journal(root,uid)).identities()=={p['initial_email'],a,b,reset},'CM04_ADMIN_IDENTITY_SET_CHANGED')
    return [(aid,a,{}),second],w,pws

def exercise_live_update(browser,root,report,pair,w,pws,timeout):
    """Only seed the inbox and prove autonomous arrival after the expiry horizon."""
    client=f.client(root);(aid,a,_),(bid,b,_)=pair;tag=report.run_id
    subject='MCEL live seed '+tag;body='MCEL disposable '+tag+' seed'
    with report.stage('CM04-LIVE-seed-submission'):
        with native(browser,pair) as ui:ui.send(report,'live-seed',aid,a,b,subject,body)
    observe_delivery(report,'CM04-LIVE-seed-delivery',client,bid,'inbox',a,b,subject,body,tag,timeout)
    try:
        live_update(report,browser,client,pair,subject,timeout,90,min_open_seconds=61)
    finally:
        f.record_live_update_delivery_witness(report,w,pws,a,b)
    with report.stage('CM04-LIVE-independent-delivery'):
        require(report.data.get('live_update_delivery_witness',{}).get('status')=='VERIFIED','CM04_LIVE_INDEPENDENT_DELIVERY_UNVERIFIED')


def exercise(browser,root,j,report,pair,w,pws,timeout):
    c=f.client(root);a,b=[x[1] for x in pair];tag=report.run_id
    try:core(report,browser,c,pair,timeout,90,continue_after_live_update_failure=True)
    finally:f.record_live_update_delivery_witness(report,w,pws,a,b)
    attachments(report,browser,c,pair,timeout)
    with report.stage('CM04-MAIL-independent-delivery-attachments'):
        for sub,sender,recipient in [('MCEL functional '+tag,a,b),('Re: MCEL functional '+tag,b,a),('MCEL attachment '+tag,a,b)]:f.independent(w,recipient,pws[recipient],tag,sub,'inbox',sender,recipient,timeout,sub.startswith('MCEL attachment'))
    f.folder_flags(report,browser,c,pair,w,pws,timeout,root=None)
    with report.stage('CM04-AUTH-native-withdrawal'):
        uid=j.data['server_id'];remote=m.journal(root,uid);p=remote.data['plan'];token=remote.data['admin_token']
        with browser_ui(browser) as ui:
            open_servers(ui);pick(ui,uid);act(ui,'tab:diagnostics').click();response(ui,'withdraw',act(ui,'withdraw').click,{'server_id':uid,'confirmation':j.data['domain']},True);wait_task(ui,root,uid,'withdraw',timeout)
        d.FixtureAdmin(p,token).rejected()
        for mode,(sender,recipient) in zip(('tls','starttls'),((a,b),(b,a))):
            mid='<cm04-withdraw-'+mode+'-'+tag+'@'+j.data['domain']+'>';body='CM04 withdrawal '+tag+' '+mode
            d.send_fixture(p,sender,pws[sender],recipient,mode,mid,body);d.poll(lambda:d.mail_witness(p,recipient,pws[recipient],mid,body),timeout,'CM04_POST_WITHDRAWAL_DELIVERY_MISSING')
        from tools.mcel_email_gofer_functional import observe_delivery
        sub='MCEL native post-withdrawal '+tag;body='MCEL disposable '+tag+' post-withdrawal'
        with native(browser,pair) as ui:ui.send(report,'post-withdrawal-native',pair[0][0],a,b,sub,body)
        observe_delivery(report,'CM04-AUTH-native-delivery',c,pair[1][0],'inbox',a,b,sub,body,tag,timeout)
        f.independent(w,b,pws[b],tag,sub,'inbox',a,b,timeout)


def gofer_identity(root):
    _,record=g.state(root);obj=g.inspect(record,require_running=True)
    return {'id':obj['Id'],'networks':{k:v.get('NetworkID') for k,v in obj.get('NetworkSettings',{}).get('Networks',{}).items()},'mounts':sorted([str(x.get('Source'))+'|'+str(x.get('Destination')) for x in obj.get('Mounts',[])])}


def trust_target(root,j):
    require(gofer_identity(root)==j.data['gofer_identity'],'CM04_GOFER_CONTAINER_STORAGE_OR_NETWORK_CHANGED')
    _,record=g.state(root)
    return record,g.container_name(record),'/usr/local/share/ca-certificates/mc-email-cm04-'+j.data['tag']+'.crt'


def trust_absent(cname,cert):
    # Use a read-only existence probe; Docker command failures are not absence.
    output=g.docker('exec','-u','0',cname,'sh','-c','if [ -e "$1" ] || [ -L "$1" ]; then printf present; else printf absent; fi','sh',cert).strip()
    require(output in ('present','absent'),'CM04_GOFER_CA_PROBE_INVALID')
    return output=='absent'


def install_trust(root,j,remote):
    p=remote.data['plan'];require(p['tls_mode']=='fixture-ca' and p['target_ip']==j.data['ip'] and p['operation_id']==j.data['tag'],'CM04_CA_BINDING_INVALID')
    record,cname,cert=trust_target(root,j)
    require(trust_absent(cname,cert),'CM04_GOFER_CA_ALREADY_PRESENT')
    ca=p['fixture_ca'];path=j.folder/'ca.crt';_replace_private(path,ca.encode('ascii'))
    j.set(ca_attempted=True,fixture_ca=ca)
    g.docker('cp',str(path),cname+':'+cert)
    require(g.docker('exec','-u','0',cname,'cat',cert).strip()==ca.strip(),'CM04_GOFER_CA_COPY_UNVERIFIED')
    g.docker('exec','-u','0',cname,'update-ca-certificates')
    f.restart_gofer(root,record,120)
    trust_target(root,j);j.set(ca_ready=True)


def remove_trust(root,j):
    if not j.data.get('ca_attempted'):return
    record,cname,cert=trust_target(root,j)
    if not trust_absent(cname,cert):
        require(g.docker('exec','-u','0',cname,'cat',cert).strip()==j.data['fixture_ca'].strip(),'CM04_GOFER_CA_OWNERSHIP_UNVERIFIED')
        g.docker('exec','-u','0',cname,'rm','-f',cert)
    require(trust_absent(cname,cert),'CM04_GOFER_CA_STILL_PRESENT')
    # Also refresh and restart if a previous removal was interrupted.
    g.docker('exec','-u','0',cname,'update-ca-certificates')
    f.restart_gofer(root,record,120)
    trust_target(root,j);(j.folder/'ca.crt').unlink(missing_ok=True);j.set(ca_attempted=False,ca_ready=False,fixture_ca=None)


def cleanup(root,j,report):
    q=j.data
    with report.stage('CM04-CLEAN-gofer-accounts'):
        if q['enrollment_attempts']:f.remove_accounts(root,j)
    with report.stage('CM04-CLEAN-gofer-trust'):remove_trust(root,j)
    with report.stage('CM04-CLEAN-incumbent-gofer'):
        c=f.client(root);rows=c.sending_accounts();require(all(rows.get(k,{}).get('email')==email for k,email in q['baseline'].items()),'CM04_INCUMBENT_ACCOUNT_CHANGED')
        require(gofer_identity(root)==q['gofer_identity'],'CM04_GOFER_CONTAINER_STORAGE_OR_NETWORK_CHANGED')
    j.set(cleanup_verified=True)
    # Deliberately no remote mutation, even on a failed campaign.
    report.data['remote_cleanup']='RETAINED_UNTIL_NEXT_AUTHORIZED_RUN' if q.get('prepare_intent') else 'NO_DEPLOYMENT_ATTEMPT';report.save()


def owned_fixture(j,remote):
    q=j.data
    p=remote.data['plan'];tag=q['tag'];domain='cm02-'+tag+'.test'
    require(p.get('managed') is True and p['tls_mode']=='fixture-ca' and p['operation_id']==tag and p['controller']==q['controller'] and p['network']==q['network'] and p['domain']==q['domain']==domain and p['host']=='mail.'+domain and p['marker']=='mc-rfc-'+tag and p['placement']==q['placement'] and p['target_ip']==q['ip'] and p['ports']==PORTS and not p.get('mx_port') and not p.get('ssh_target'),'CM04_PREVIOUS_SERVER_OWNERSHIP_UNVERIFIED')
    return p


def resume_fixture(root,j,host,network,base):
    # Resume only the clean, pre-enrollment deployment interruption. Never
    # adopt a general managed server or replay mailbox/account mutations.
    q=j.data;uid=q['tag']
    require(q.get('controller')==host and q.get('network')==network,'CM04_RESUME_CONTROLLER_MISMATCH')
    require(q.get('cleanup_verified') is True and q.get('prepare_intent') is True and q.get('deploy_intent') is True and q.get('server_id')==uid,'CM04_RESUME_JOURNAL_NOT_READY')
    require(q.get('enrollment_attempts')==[] and not q.get('ca_attempted') and not q.get('ca_ready'),'CM04_RESUME_MUTATION_HISTORY')
    require(base==q['baseline'] and gofer_identity(root)==q['gofer_identity'],'CM04_RESUME_GOFER_CHANGED')
    folder=_private_folder(g.private_state(root).parent/'cm04-acceptance')
    with g._auth_lock(_private_folder(g.private_state(root).parent/'cm02-lifecycle-lock')/'lock'):
        for entry in sorted(folder.glob('*/journal.json')):
            require(RUN.fullmatch(entry.parent.name),'CM04_PRIOR_JOURNAL_INVALID')
            require(Journal(root,entry.parent.name).data.get('cleanup_verified') is True,'CM04_PRIOR_CLEANUP_REQUIRED')
        remote=m.journal(root,uid);p=owned_fixture(j,remote);data=remote.data
        require(data['state']=='READY' and data.get('cm03_task')=={'action':'recover','state':'PASS'} and data.get('create_intent') is True and data.get('start_intent') is True and not data.get('delete_intent') and bool(data.get('resource')) and bool(data.get('admin_token')),'CM04_RESUME_RECOVERY_NOT_VERIFIED')
        require(all(data['checks'].get(k)=='PASS' for k in ('smtp-imap-tls-readiness','roundtrip-tls','roundtrip-starttls','mailbox-administration-ready')),'CM04_RESUME_RECOVERY_CHECKS_MISSING')
        require(not data.get('managed_mailboxes') and not data.get('admin_withdraw_intent'),'CM04_RESUME_MAILBOX_HISTORY')
        require(not any(email.casefold().endswith('@'+p['domain']) for email in base.values()),'CM04_RESUME_HOSTED_ACCOUNTS_CONNECTED')
        _,cname,cert=trust_target(root,j)
        require(trust_absent(cname,cert),'CM04_RESUME_CA_PRESENT')
        item=d.matching(m.binding(root,remote),remote)
        require(item is not None and item.get('uuid')==data['resource'],'CM04_RESUME_RESOURCE_NOT_VERIFIED')
        require(d.login(p,p['initial_email'],data['password']),'CM04_RESUME_LOGIN_NOT_VERIFIED')
        require(m.admin(remote).identities()=={p['initial_email']},'CM04_RESUME_UNEXPECTED_MAILBOXES')
    return remote


def reconcile_previous(root,j,timeout=300):
    q=j.data;require(q.get('cleanup_verified') is True,'CM04_PRIOR_CLEANUP_REQUIRED')
    if not q.get('prepare_intent'):return
    uid=q.get('server_id') or q['tag'];require(uid==q['tag'],'CM04_PREVIOUS_SERVER_OWNERSHIP_UNVERIFIED')
    remote=d.Journal(root,uid)
    if remote.data is None:
        require(not q.get('deploy_intent'),'CM04_PREVIOUS_DEPLOYMENT_OUTCOME_UNCERTAIN');return
    p=owned_fixture(j,remote);domain=p['domain']
    if remote.data['state']=='REMOVED':
        if remote.data.get('managed_mailboxes'):remote.set(managed_mailboxes={})
        return
    require(remote.data.get('cm03_task',{}).get('state')!='RUNNING','CM04_PREVIOUS_OPERATION_UNCERTAIN')
    if not remote.data['create_intent']:
        remote.set(state='REMOVED',password=None,fixture_tls=None,admin_token=None,managed_mailboxes={});return
    require(remote.data.get('resource'),'CM04_PREVIOUS_DEPLOYMENT_OUTCOME_UNCERTAIN')
    c=m.binding(root,remote)
    rid=remote.data['resource']
    # Preserve the native undeploy guard even if a mailbox was enrolled by
    # the operator after the campaign's original local cleanup passed.
    accounts=g.operation(root,{'action':'status'},local_only=True)['senders']
    require(isinstance(accounts,dict) and all(isinstance(x,dict) and isinstance(x.get('email'),str) and '@' in x['email'] for x in accounts.values()),'CM04_PREVIOUS_ACCOUNT_INVENTORY_UNVERIFIED')
    require(not any(x['email'].casefold().endswith('@'+domain) for x in accounts.values()),'CM04_PREVIOUS_HOSTED_ACCOUNTS_CONNECTED')
    # An already-absent service (including a manual removal) or a recorded
    # delete intent is reconciled read-only. Never replay uncertain deletes.
    if remote.data['delete_intent'] or c.request('GET','/services/'+rid,missing=True) is None:
        d.verify_deleted(c,remote,timeout)
    else:
        # Canonical CM02 removal rechecks exact name, UUID, description,
        # environment and hosting server; records intent before the request;
        # and verifies absence through service and server inventory witnesses.
        # No shared networks or host-wide Docker cleanup are authorized.
        d.undeploy(c,remote,timeout)
    remote.set(managed_mailboxes={})
    print('CM04 PREVIOUS-SERVICE-ABSENT',p['marker'],flush=True)


def check_prior(root,host,network,timeout=300):
    folder=_private_folder(g.private_state(root).parent/'cm04-acceptance')
    # Serialize removal against the same lifecycle lock as native deployment,
    # mailbox administration and enrollment. The outer acceptance lock is
    # held by main throughout this preflight and the subsequent campaign.
    with g._auth_lock(_private_folder(g.private_state(root).parent/'cm02-lifecycle-lock')/'lock'):
        for entry in sorted(folder.glob('*/journal.json')):
            require(RUN.fullmatch(entry.parent.name),'CM04_PRIOR_JOURNAL_INVALID')
            prior=Journal(root,entry.parent.name)
            try:
                # Local Gofer accounts and trust are shared across controllers.
                require(prior.data.get('cleanup_verified') is True,'CM04_PRIOR_CLEANUP_REQUIRED')
                if prior.data.get('controller')!=host or prior.data.get('network')!=network:continue
                reconcile_previous(root,prior,timeout)
            except Exception:
                print('CM04 PREVIOUS-RUN',entry.parent.name,flush=True);raise


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--host',required=True);parser.add_argument('--authorize-disposable-writes',action='store_true');parser.add_argument('--authorize-gofer-restart',action='store_true');parser.add_argument('--network');parser.add_argument('--timeout',type=int,default=300);parser.add_argument('--cleanup');parser.add_argument('--resume',help='reuse a clean, recovered pre-enrollment fixture (live-update only)');parser.add_argument('--only-live-update',action='store_true',help='exercise only open-inbox arrival with a 61-second dwell');a=parser.parse_args(argv)
    if a.resume and (a.cleanup or not a.only_live_update):parser.error('--resume requires --only-live-update and excludes --cleanup')
    if a.cleanup and a.only_live_update:parser.error('--cleanup and --only-live-update are mutually exclusive')
    if not a.authorize_disposable_writes:parser.error('--authorize-disposable-writes required')
    if not a.authorize_gofer_restart:parser.error('--authorize-gofer-restart required for temporary fixture CA installation/removal')
    if not re.fullmatch(r'coolify-[A-Za-z0-9_-]+',a.host) or not 60<=a.timeout<=1800:parser.error('invalid host or timeout')
    root=Path.cwd().resolve();tag=a.cleanup or a.resume or secrets.token_hex(12)
    if not RUN.fullmatch(tag):parser.error('invalid run ID')
    report=Report(root,tag,bool(a.cleanup or a.resume));j=None
    if a.only_live_update:
        report.data.update(suite='live-update-only',scope='native managed fixture setup and autonomous open-inbox arrival only; remote service retained');report.save()
    try:
        with g._auth_lock(_private_folder(g.private_state(root).parent/'functional-acceptance-lock')/'lock'):
            if a.cleanup:
                j=Journal(root,tag);require(j.data['controller']==a.host,'CM04_CLEANUP_CONTROLLER_MISMATCH');cleanup(root,j,report)
            else:
                with report.stage('CM04-PRE-controller-binding' if a.resume else 'CM04-PRE-prior-cleanup'):
                    coolify,hints,gen,net=m.client(root,a.host,a.network)
                    if not a.resume:check_prior(root,a.host,net,a.timeout)
                with report.stage('CM04-PRE-gofer'):
                    require(g.local_store_mode(root),'CM04_GOFER_CUTOVER_REQUIRED');gofer_witness(root);gofer=f.client(root);base={k:v['email'] for k,v in gofer.sending_accounts().items()}
                if a.resume:
                    with report.stage('CM04-PRE-resume-fixture'):
                        j=Journal(root,tag);remote=resume_fixture(root,j,a.host,net,base);plan=remote.data['plan']
                        report.data.update(resumed_fixture=tag,domain=plan['domain'],hostname=plan['host'],connection_endpoint=plan['target_ip'],ports=PORTS,controller=a.host,network=net,remote_service=plan['marker'],remote_resource=remote.data['resource'],remote_cleanup='RETAINED_UNTIL_NEXT_AUTHORIZED_RUN');report.save()
                        report.data['coverage_limits']['native-deployment']='RECOVERED_NOT_RETESTED';report.save()
                        j.set(cleanup_verified=False)
                else:
                    with report.stage('CM04-PRE-controller-placement'):
                        place=d.placement(coolify,hints,{})
                        plan=d.make_fixture_plan(coolify,tag,a.host,net,gen,place,PORTS)
                        ip=plan['target_ip'];require(ipaddress.ip_address(ip).is_global,'CM04_PUBLIC_FIXTURE_IP_REQUIRED')
                        d.external_ports_free(plan);require(not any(x.get('name')==plan['marker'] for x in coolify.services()),'CM04_PREEXISTING_SERVICE')
                        domain=plan['domain'];host=plan['host']
                        j=Journal(root,tag,{'tag':tag,'controller':a.host,'network':net,'placement':place,'domain':domain,'host':host,'ip':ip,'name':'CM04 '+tag,'emails':[x+'-'+tag+'@'+domain for x in ('a','b','reset')],'baseline':base,'gofer_identity':gofer_identity(root),'enrollment_attempts':[]})
                        report.data.update(domain=domain,hostname=host,connection_endpoint=ip,ports=PORTS,controller=a.host,network=net,remote_service=plan['marker'],remote_cleanup='RETAINED_UNTIL_NEXT_AUTHORIZED_RUN');report.save()
                try:
                    from playwright.sync_api import sync_playwright
                    with sync_playwright() as pw:
                        browser,_=launch_semantic_browser(pw)
                        try:
                            if a.resume:
                                with report.stage('CM04-DEP-recovered-projection'):
                                    with browser_ui(browser) as ui:
                                        open_servers(ui);pick(ui,tag);act(ui,'tab:deployment').click()
                                        remote=wait_task(ui,root,tag,'recover',a.timeout)
                                        require(remote.data['state']=='READY','CM04_NATIVE_DEPLOY_NOT_READY')
                            else:
                                with report.stage('CM04-DEP-native'):
                                    with browser_ui(browser) as ui:remote=deploy_native(ui,root,j,place,a.timeout)
                                    report.data['remote_resource']=remote.data['resource'];report.save()
                                    d.login(remote.data['plan'],remote.data['plan']['initial_email'],remote.data['password'])
                            with report.stage('CM04-PRE-fixture-trust'):install_trust(root,j,remote)
                            pair,w,pws=account_pair(browser,root,j,report,a.timeout,only_live_update=a.only_live_update)
                            if a.only_live_update:
                                exercise_live_update(browser,root,report,pair,w,pws,a.timeout)
                                report.data['coverage_limits']['open-inbox-autonomous-ui-update']='PASS_TESTED_FIXTURE'
                                report.data['coverage_limits']['native-managed-workflow']='NOT_RETESTED'
                            else:
                                exercise(browser,root,j,report,pair,w,pws,a.timeout)
                                report.data['coverage_limits']['mailbox-authority-isolation']='PASS_TESTED_MAILBOX_CREDENTIALS'
                                report.data['coverage_limits']['native-managed-workflow']='PASS_TESTED_FIXTURE' if all(x['status']=='PASS' for x in report.data['checks'].values()) else 'INCOMPLETE'
                            report.save()
                        finally:browser.close()
                except BaseException as e:report.check('campaign','FAIL',error=error(e))
                finally:
                    try:cleanup(root,j,report)
                    except BaseException as e:report.check('cleanup','FAIL',error=error(e))
                    print('CM04 RETAINED-SERVICE' if j.data.get('deploy_intent') else 'CM04 NO-DEPLOY-INTENT',plan['marker'],flush=True)
    except BaseException as e:report.check('campaign','FAIL',error=error(e))
    return report.finish()

if __name__=='__main__':raise SystemExit(main())
