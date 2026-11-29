"""Live production UI acceptance. No simulated delivery, direct sends or credential import."""
from __future__ import annotations
import argparse
from contextlib import contextmanager
from email.utils import getaddresses
import json
from pathlib import Path
import re
import secrets
import time
from urllib.parse import urlsplit
import psutil
from main_computer import gofer_service as g, mcel_email_public_accounts as accounts
from main_computer.auth_bootstrap import _private_folder
from tools.mcel_functional_auth import ORIGIN, new_context
from tools.mcel_phase2b_browser import launch_semantic_browser
from tools.mcel_terminal_lifecycle_smoke import Lifecycle, alive, identity, read
from tools.mcel_email_public_smoke import address, USER

class Blocked(RuntimeError): pass

def require(ok, code):
    if not ok: raise Blocked(code)

def emails(value):
    return [a.casefold() for _,a in getaddresses([str(value or '')]) if a]

def message_matches(detail, sender, recipient, subject, body):
    lines=str(detail.get('body') or '').replace('\r\n','\n').replace('\r','\n').split('\n')
    return (detail.get('subject')==subject and emails(detail.get('from'))==[sender.casefold()]
            and emails(detail.get('to'))==[recipient.casefold()] and lines[0]==body)

def gofer_witness(root):
    # Never start Gofer in the battery: that could hide a default-start defect.
    _,record=g.state(root); obj=g.inspect(record,require_running=True)
    require((obj.get('HostConfig',{}).get('RestartPolicy') or {}).get('Name')=='unless-stopped','GOFER_DEFAULT_RESTART_POLICY_MISSING')
    require(g.Client(record).call('/healthz',timeout=5)[0]==200,'GOFER_HEALTH_UNVERIFIED')
    require(bool(obj.get('Id')),'GOFER_CONTAINER_ID_UNVERIFIED')
    return {'container_id':obj['Id'],'restart_policy':'unless-stopped','healthy':True}

class Journal:
    def __init__(self,root,fresh=False):
        self.root=root
        self.path=_private_folder(g.private_state(root).parent/'public-email-atomic-ui-acceptance')/'journal.json'
        self.row=accounts.read(self.path)
        if not self.row:
            self.row={'schema':'mcel.email.atomic-ui-journal.v1','username':'mcui'+secrets.token_hex(6),'owned':{},'run_id':secrets.token_hex(12),'attempts':{},'complete':False}
            self.save()
        require(self.row.get('schema')=='mcel.email.atomic-ui-journal.v1' and USER.fullmatch(self.row.get('username','')) and re.fullmatch('[0-9a-f]{24}',self.row.get('run_id','')),'INVALID_UI_TEST_JOURNAL')
        if fresh: require(self.row.get('complete'),'PREVIOUS_ROUNDTRIP_INCOMPLETE')
        if self.row.get('complete'):
            self.row.update(run_id=secrets.token_hex(12),attempts={},complete=False); self.row.pop('restart',None); self.save()
    def save(self): accounts.save(self.path,self.row)
    def reserve(self,provider):
        require(provider in ('atomic-a','atomic-b'),'INVALID_TEST_ACCOUNT_ROLE')
        username=self.row['username']+provider[-1]
        folder=accounts.slot(self.root,'atomicmail',username); owned=self.row['owned']
        if provider not in owned:
            require(not any(folder.iterdir()),'PREEXISTING_PRODUCTION_ACCOUNT_NOT_TEST_OWNED')
            owned[provider]={'username':username,'creation_attempted':False}; self.save()
        require(owned[provider]['username']==username,'TEST_ACCOUNT_SLOT_MISMATCH')
        return folder,owned[provider]
    def attempt(self,lane):
        require(lane not in self.row['attempts'],'PRIOR_MUTATION_UNCERTAIN_NO_RETRY')
        self.row['attempts'][lane]='ATTEMPTED'; self.save()
    def confirmed(self,lane): self.row['attempts'][lane]='PASS'; self.save()

class UI:
    def __init__(self,ctx):
        self.page=ctx.new_page(); self.inventory=None; self.lists=[]; self.confirm=False; self.read_jobs={}
        def observe(r):
            try:
                if urlsplit(r.url).path!='/api/applications/email' or r.request.method!='POST': return
                q=r.request.post_data_json
                v=r.json()
                if r.status!=200 or v.get('ok') is not True: return
                if q.get('action')=='read-start':
                    q=q['request']; self.read_jobs[v['job']]=q
                elif q.get('action')=='read-poll':
                    q=self.read_jobs.get(q.get('job'),{})
                else: return
                snapshot=v; v=snapshot.get('result')
                if snapshot.get('done'): self.read_jobs.pop(snapshot.get('job'),None)
                if not isinstance(v,dict): return
                if q.get('action')=='status' and isinstance(v.get('senders'),dict):
                    observed=set(v.get('observed_sources',[]))
                    prior={k:x for k,x in (self.inventory or {}).items() if ('atomic' if k.startswith('atomic:') else 'gofer') not in observed}
                    self.inventory={**prior,**{k:x['email'] for k,x in v['senders'].items()}}
                if q.get('action')=='list' and snapshot.get('done') and not snapshot.get('errors'):
                    self.lists.append({**{k:q.get(k) for k in ('account','folder','query')},**{k:v.get(k) for k in ('total','available','truncated')},'count':len(v.get('messages',[]))})
                    self.lists=self.lists[-30:]
            except Exception: pass
        self.page.on('response',observe)
        self.page.on('dialog',lambda d:d.accept() if self.confirm and d.type=='confirm' else d.dismiss())
        self.open()
    def open(self):
        self.inventory=None
        r=self.page.goto(ORIGIN+'/applications/email',wait_until='domcontentloaded',timeout=120000)
        require(r is not None and r.ok,'CANONICAL_EMAIL_ROUTE_FAILED')
        deadline=time.monotonic()+120; self.frame=None
        while time.monotonic()<deadline:
            for f in self.page.frames:
                if f.url.startswith(ORIGIN+'/applications/email') and f.locator('#mcel-workbench').count(): self.frame=f; break
            if self.frame: break
            self.page.wait_for_timeout(250)
        require(self.frame is not None,'NATIVE_EMAIL_FRAME_MISSING')
        self.frame.wait_for_function("!!window.__mcelEmail && ['add','mail'].includes(window.__mcelEmail.app.readState('state:mail-view'))",timeout=180000)
        require(self.inventory is not None,'LIVE_INVENTORY_UNVERIFIED')
    def state(self,name): return self.frame.evaluate('(n)=>window.__mcelEmail.app.readState("state:"+n)',name)
    def wait_state(self,name,value): self.frame.wait_for_function('([n,v])=>window.__mcelEmail?.app.readState("state:"+n)===v',arg=[name,value],timeout=180000)
    def sequence(self): return self.frame.evaluate('Math.max(0,...window.__mcelEmail.app.receipts().map(r=>r.sequence))')
    def receipt(self,name,after,timeout=180000):
        self.frame.wait_for_function('([n,s])=>window.__mcelEmail.app.receipts().some(r=>r.sequence>s&&r.intentId==="intent:"+n)',arg=[name,after],timeout=timeout)
        rows=self.frame.evaluate('([n,s])=>window.__mcelEmail.app.receipts().filter(r=>r.sequence>s&&r.intentId==="intent:"+n)',[name,after])
        require(rows[-1]['disposition'] in ('completed','selected'),'UI_'+name.upper().replace('-','_')+'_REFUSED')
    def act(self,name,click,*,confirm=False,timeout=180000,progress=None):
        before=self.sequence(); self.confirm=confirm
        try:
            click()
            if progress is None: self.receipt(name,before,timeout)
            else:
                from playwright.sync_api import TimeoutError as BrowserTimeout
                deadline=time.monotonic()+timeout/1000
                while True:
                    remaining=deadline-time.monotonic()
                    if remaining<=0: raise Blocked('UI_PROVISION_DEADLINE_EXPIRED')
                    progress()
                    try:
                        self.receipt(name,before,max(1,min(5000,int(remaining*1000))))
                        break
                    except BrowserTimeout: continue
        finally: self.confirm=False
    def button(self,label): return self.frame.get_by_role('button',name=label,exact=True)
    def form(self,intent): return self.frame.locator('form[data-intent="intent:'+intent+'"]')
    def nav(self,key): return self.frame.locator('[data-mcel-navigation-list] button[data-select-key='+json.dumps(key)+']')
    def choose(self,key):
        is_folder=key.startswith('folder:')
        state='selected-folder' if is_folder else 'selected-account'
        if self.state(state)==key and self.state('mail-view') in ('mail','add'): return
        before=self.sequence(); self.act('choose-folder' if is_folder else 'choose-account',self.nav(key).click)
        self.wait_state(state,key)
        if key!='add': self.receipt('load-mailbox',before)
        self.wait_state('mail-view','add' if key=='add' else 'mail')
    def folder(self,account,folder):
        key='folder:'+json.dumps([account,folder],separators=(',',':'))
        if self.state('selected-account')=='account:'+account and self.state('selected-folder')==key and self.state('mail-view')=='mail': return
        self.choose('account:'+account)
        self.nav(key).wait_for(state='visible',timeout=60000); self.choose(key)
    def account_id(self,email):
        matches=[k for k,v in (self.inventory or {}).items() if v.casefold()==email.casefold()]
        require(len(matches)==1,'ACCOUNT_INVENTORY_AMBIGUOUS_OR_MISSING')
        self.nav('account:'+matches[0]).wait_for(state='visible',timeout=60000)
        return matches[0]
    def create(self,journal,provider):
        folder,owned=journal.reserve(provider); job=accounts.read(folder/'job.json')
        def progress():
            current=accounts.read(folder/'job.json')
            safe={'state':current.get('state','not-started'),'provision_steps':current.get('provision_steps',{}),
                  'registration':current.get('registration'),'enrollment':current.get('enrollment'),'error':current.get('error')}
            print('MCEL_EMAIL_FULL',provider+'-ui-provision','PROGRESS',json.dumps(safe),flush=True)
            return current
        if not owned['creation_attempted'] or job.get('state')=='blocked':
            require(owned['creation_attempted'] or not job,'PREEXISTING_PRODUCTION_JOB'); self.choose('add')
            owned['creation_attempted']=True; journal.save()
            try:
                form=self.form('create-atomic'); form.locator('[name=username]').fill(owned['username'])
                self.act('create-atomic',form.locator('button[type=submit]').click,confirm=True,timeout=1230000,progress=progress)
            except Exception:
                current=progress()
                code=current.get('error','')
                if current.get('state')=='blocked' and re.fullmatch('[A-Z0-9_]{1,160}',code): raise Blocked(code) from None
                raise
            self.wait_state('mail-view','mail'); job=accounts.read(folder/'job.json')
        elif job.get('state')=='running':
            deadline=time.monotonic()+1200
            while job.get('state')=='running' and time.monotonic()<deadline:
                self.page.wait_for_timeout(5000); job=progress()
            self.open()
        code=job.get('error','')
        require(job.get('state')=='ready',code if isinstance(code,str) and re.fullmatch('[A-Z0-9_]{1,160}',code) else 'TEST_PROVISION_PENDING_OR_BLOCKED')
        email=address(job.get('email'),'atomicmail.ai')
        require(email==owned['username']+'@atomicmail.ai','TEST_ATOMIC_ADDRESS_MISMATCH')
        require(not owned.get('email') or owned['email']==email,'TEST_ACCOUNT_CHANGED')
        aid=self.account_id(email)
        require(not owned.get('account_id') or owned['account_id']==aid,'TEST_ACCOUNT_ID_CHANGED')
        owned.update(email=email,account_id=aid); journal.save(); return aid,email
    def search(self,account,folder,subject,query):
        self.folder(account,folder); form=self.form('list'); form.locator('[name=query]').fill(query)
        self.lists=[]; self.act('list',form.locator('button[type=submit]').click)
        matching=[x for x in self.lists if x['account']==account and x['folder']==folder and x['query']==query]
        require(matching and matching[-1]['truncated'] is False and matching[-1]['available']==matching[-1]['count']==matching[-1]['total'],'MESSAGE_SEARCH_INCOMPLETE')
        return [r for r in self.state('messages') if r['subject']==subject]
    def back(self):
        if self.state('mail-view')=='reader': self.act('back',self.frame.locator('button[data-intent="intent:back"]:visible').click); self.wait_state('mail-view','mail')
    def find(self,account,folder,sender,recipient,subject,body,query,timeout):
        deadline=time.monotonic()+timeout
        while True:
            self.back()
            try: rows=self.search(account,folder,subject,query)
            except Blocked as exc:
                if str(exc) not in ('UI_LIST_REFUSED','UI_LOAD_MAILBOX_REFUSED') or time.monotonic()>=deadline: raise
                self.open(); continue
            require(len(rows)<=1,'DUPLICATE_TEST_MESSAGE')
            if rows:
                row=rows[0]; require(row['account'].casefold()==self.inventory[account].casefold(),'MESSAGE_ACCOUNT_SCOPE_MISMATCH')
                before=self.sequence(); self.act('choose-message',self.frame.locator('[data-select-key='+json.dumps(row['id'])+']').click)
                self.receipt('read',before); self.wait_state('mail-view','reader')
                require(message_matches(self.state('message-detail'),sender,recipient,subject,body),'MESSAGE_CONTENT_MISMATCH'); return row
            if time.monotonic()>=deadline: return None
            self.page.wait_for_timeout(3000)
    def send(self,journal,lane,account,sender,recipient,subject,body,*,reply=False):
        if reply:
            require(self.state('mail-view')=='reader','REPLY_MESSAGE_NOT_OPEN'); before=self.sequence(); self.act('reply',self.button('Reply').click)
        else:
            self.choose('account:'+account); before=self.sequence(); self.act('compose',self.button('Compose').click)
        self.receipt('prepare-draft',before); self.wait_state('mail-view','compose'); form=self.form('send')
        if reply:
            self.frame.wait_for_function('([sender,subject])=>{const f=document.querySelector(`form[data-intent="intent:send"]`);return f?.elements.from_email?.value===sender && f?.elements.subject?.value===subject}',arg=[sender,subject],timeout=15000)
            require(form.locator('[name=from_email]').input_value()==sender and form.locator('[name=subject]').input_value()==subject,'REPLY_DRAFT_MISMATCH')
            require(emails(form.locator('[name=to]').input_value())==[recipient.casefold()],'REPLY_DRAFT_RECIPIENT_MISMATCH')
        for k,v in {'from_email':sender,'to':recipient,'subject':subject,'body':body}.items(): form.locator('[name='+k+']').fill(v)
        journal.attempt(lane); self.act('send',form.locator('button[type=submit]').click,confirm=True); journal.confirmed(lane); self.wait_state('mail-view','mail')
    def star(self,journal,lane,account,sender,recipient,subject,body,query,timeout):
        if not self.find(account,'starred',sender,recipient,subject,body,query,0):
            require(lane not in journal.row['attempts'],'FLAG_UNCERTAIN_NO_RETRY')
            require(self.find(account,'inbox',sender,recipient,subject,body,query,timeout),'INBOX_MESSAGE_MISSING')
            form=self.form('flag'); form.locator('[name=kind]').select_option('star')
            journal.attempt(lane); self.act('flag',form.locator('button[type=submit]').click)
            require(self.find(account,'starred',sender,recipient,subject,body,query,timeout),'STARRED_MESSAGE_NOT_OBSERVED')
        journal.confirmed(lane); self.back()

def restart_cli(root,timeout):
    from main_computer.service_control import enqueue_supervisor_action
    life=Lifecycle(root,timeout,{}); supervisor,child,listener=life.owned_viewport(); env=supervisor.environ()
    require(env.get('MAIN_COMPUTER_DEPLOYMENT_MANAGED')=='1' and env.get('MAIN_COMPUTER_HARDENED_CANDIDATE')=='1','HARDENED_SUPERVISOR_REQUIRED')
    life.supervisor=identity(supervisor); before=identity(listener); old_child=identity(child)
    queued=enqueue_supervisor_action(root,action='restart',target='app',source='mcel-email-full-functional-acceptance',parameters={'attach_cli':True,'supervisor_pid':supervisor.pid,'expires_at':time.time()+timeout})
    pending=Path(queued['path']); processed=pending.parent.parent/'processed'/pending.name
    try:
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            if processed.exists():
                ack=read(processed).get('result') or {}; require(ack.get('ok') is True,'SUPERVISOR_RESTART_REFUSED')
                if not alive(listener) and not alive(child):
                    try:
                        _,newchild,newlistener=life.owned_viewport(); after=identity(newlistener)
                        if before!=after and old_child!=identity(newchild) and int(ack['pid'])==newchild.pid: return {'before':before,'after':after,'old_cli_terminated':True}
                    except (OSError,ValueError,KeyError,RuntimeError,psutil.Error): pass
            time.sleep(.5)
        raise Blocked('CLI_PROCESS_TRANSITION_UNVERIFIED')
    finally: pending.unlink(missing_ok=True)

@contextmanager
def session(browser):
    ctx=new_context(browser,ORIGIN,viewport={'width':1400,'height':850})
    try: yield UI(ctx)
    finally: ctx.close()

def run(args):
    root=Path.cwd().resolve(); report={'schema':'mcel.email.full-functional.v2','delivery_scope':'same-provider-two-accounts','status':'BLOCKED','checks':{},'operation_errors':{}}; stage='gofer-default-readiness'
    def passed(name): report['checks'][name]='PASS'; print('MCEL_EMAIL_FULL',name,'PASS',flush=True)
    def begin(name):
        nonlocal stage
        stage=name; print('MCEL_EMAIL_FULL',name,'BEGIN',flush=True)
    dest=root/'runtime/reports/mcel_email_full_functional_acceptance'/f'{time.time_ns()}.json'
    try:
        begin(stage); gofer=gofer_witness(root); report['gofer_before']=gofer; passed(stage)
        private=_private_folder(g.private_state(root).parent/'public-email-atomic-ui-acceptance')
        with g._auth_lock(private/'lock'):
            journal=Journal(root,args.new_roundtrip); runid=journal.row['run_id']; report['run_id']=runid
            subject='MCEL UI acceptance '+runid; body='MCEL UI '+runid+' outbound'; reply='MCEL UI '+runid+' reply'
            second='MCEL UI restart '+runid; secondbody='MCEL UI '+runid+' after restart'; secondreply='MCEL UI '+runid+' restart reply'
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser,_=launch_semantic_browser(p)
                try:
                    begin('authenticated-production-ui')
                    with session(browser) as ui:
                        passed(stage); provisioned={}
                        for provider in ('atomic-a','atomic-b'):
                            begin(provider+'-ui-provision')
                            try:
                                provisioned[provider]=ui.create(journal,provider); passed(stage)
                            except Exception as exc:
                                code=str(exc) if isinstance(exc,(Blocked,g.GoferError)) and re.fullmatch('[A-Z0-9_]{1,160}',str(exc)) else type(exc).__name__
                                report['operation_errors'][stage]=code; report['checks'][stage]='BLOCKED'
                                print('MCEL_EMAIL_FULL',stage,'BLOCKED',code,flush=True)
                        report['accounts']={provider:result[1] for provider,result in provisioned.items()}
                        if len(provisioned)!=2:
                            begin('public-pair-readiness'); raise Blocked('PUBLIC_PAIR_NOT_READY')
                        ma,me=provisioned['atomic-a']; aa,ae=provisioned['atomic-b']
                        require(ma!=aa and me!=ae,'TEST_ACCOUNTS_NOT_DISTINCT')
                        def exchange(ui,prefix,sub,body,reply):
                            forward=prefix+'-forward'; reverse=prefix+'-reply'; begin(forward)
                            if forward not in journal.row['attempts']: ui.send(journal,forward,ma,me,ae,sub,body)
                            require(ui.find(aa,'inbox',me,ae,sub,body,runid,args.timeout),'ATOMIC_B_INBOX_DELIVERY_NOT_OBSERVED'); journal.confirmed(forward); passed(forward)
                            begin(reverse)
                            if reverse not in journal.row['attempts']: ui.send(journal,reverse,aa,ae,me,'Re: '+sub,reply,reply=True)
                            require(ui.find(ma,'inbox',ae,me,'Re: '+sub,reply,runid,args.timeout),'ATOMIC_A_INBOX_DELIVERY_NOT_OBSERVED'); journal.confirmed(reverse); passed(reverse); ui.back()
                            for label,aid,src,dst,s,b in [('atomic-a',ma,me,ae,sub,body),('atomic-b',aa,ae,me,'Re: '+sub,reply)]:
                                begin(prefix+'-'+label+'-sent'); require(ui.find(aid,'sent',src,dst,s,b,runid,args.timeout),'SENT_COPY_NOT_OBSERVED'); passed(stage); ui.back()
                        exchange(ui,'pre-restart',subject,body,reply)
                        for label,aid,src,dst,s,b in [('atomic-a',ma,ae,me,'Re: '+subject,reply),('atomic-b',aa,me,ae,subject,body)]:
                            begin(label+'-starred-folder'); ui.star(journal,stage,aid,src,dst,s,b,runid,args.timeout); passed(stage)
                    passed('pre-restart-session-revoked'); begin('cli-restart')
                    if 'restart' not in journal.row:
                        journal.row['restart']={'process_transition':restart_cli(root,args.restart_timeout),'gofer_container_id':gofer['container_id']}; journal.save()
                    require(journal.row['restart']['gofer_container_id']==gofer['container_id'],'GOFER_CONTAINER_CHANGED_SINCE_RESTART')
                    report['process_transition']=journal.row['restart']['process_transition']; passed(stage)
                    begin('gofer-after-cli-restart'); report['gofer_after']=gofer_witness(root); require(report['gofer_after']['container_id']==gofer['container_id'],'GOFER_CONTAINER_REPLACED'); passed(stage)
                    begin('post-restart-authenticated-ui')
                    with session(browser) as ui:
                        passed(stage); begin('persistent-account-inventory'); require(ui.account_id(me)==ma and ui.account_id(ae)==aa,'ACCOUNT_ID_CHANGED_AFTER_RESTART'); passed(stage)
                        for label,aid,src,dst,s,b in [('atomic-a',ma,ae,me,'Re: '+subject,reply),('atomic-b',aa,me,ae,subject,body)]:
                            begin(label+'-persistent-starred-message'); require(ui.find(aid,'starred',src,dst,s,b,runid,args.timeout),'PERSISTED_MESSAGE_NOT_OBSERVED'); passed(stage); ui.back()
                        exchange(ui,'post-restart',second,secondbody,secondreply)
                    passed('post-restart-session-revoked')
                finally: browser.close()
            journal.row['complete']=True; journal.save()
        report['status']='PASS'
    except Exception as exc:
        error=str(exc) if isinstance(exc,(Blocked,g.GoferError)) and re.fullmatch('[A-Z0-9_]{1,160}',str(exc)) else type(exc).__name__
        report['operation_errors'][stage]=error; print('MCEL_EMAIL_FULL',stage,'BLOCKED',error,flush=True)
    finally:
        report['stage']='complete' if report['status']=='PASS' else stage
        dest.parent.mkdir(parents=True,exist_ok=True); dest.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print('MCEL_EMAIL_FULL',report['status'],flush=True); print('REPORT',dest,flush=True)
    return 0 if report['status']=='PASS' else 1

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for opt in ('provision','test-mail','cli-restart'): p.add_argument('--authorize-'+opt,action='store_true',required=True)
    p.add_argument('--new-roundtrip',action='store_true',help='Fresh messages after previous complete run; same accounts')
    p.add_argument('--timeout',type=int,default=180); p.add_argument('--restart-timeout',type=int,default=180)
    args=p.parse_args(argv)
    if not 30<=args.timeout<=900 or not 30<=args.restart_timeout<=600: p.error('timeout 30..900; restart-timeout 30..600')
    return run(args)

if __name__=='__main__': raise SystemExit(main())
