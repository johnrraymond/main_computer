"""Public-mail smoke: one dedicated MailPal agent and one Atomic Mail agent.

Uses MCEL's authenticated Email API on the MailPal side and Atomic's official
JMAP client on the other. This is not certification of an Atomic MCEL adapter.
No consumer account promotion, no scheduled reads, no third-party recipients.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager, redirect_stdout, redirect_stderr
import io
import importlib.metadata
import imaplib
import ssl
from email import policy
from email.parser import BytesParser
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

from main_computer import gofer_service as g, mcel_email_profile as prof
from main_computer.auth_bootstrap import _private_folder, _protect, _replace_private, _load_json
from tools import mcel_email_provider_bakein as b

_protect = prof.timed('security.acl')(_protect)
_private_folder = prof.timed('security.private_folder')(_private_folder)
_replace_private = prof.timed('security.private_write')(_replace_private)

TARGETS = ('mailpal', 'atomicmail')
MODEL = 'gemma4:26b-a4b-it-q4_K_M'
CORE = 'urn:ietf:params:jmap:core'
MAIL = 'urn:ietf:params:jmap:mail'
SUBMISSION = 'urn:ietf:params:jmap:submission'
RUN = re.compile(r'[0-9a-f]{24}\Z')
USER = re.compile(r'[a-z][a-z0-9]{4,20}\Z')


def require(ok, code):
    b.require(ok, code)


def address(value, domain):
    require(isinstance(value,str) and bool(re.fullmatch(r'[A-Za-z0-9.!#$%&\'*+/=?^_`{|}~-]+@'+re.escape(domain),value,re.I)) and len(value)<=254,'INVALID_PROVIDER_ADDRESS')
    return value.casefold()


def error_code(exc):
    if isinstance(exc,b.Blocked) and re.fullmatch(r'[A-Z0-9_]{1,160}',str(exc)):
        return str(exc)
    if isinstance(exc,HTTPError): return "HTTP_"+str(exc.code)
    return type(exc).__name__


@contextmanager
def scoped_environment(values):
    old={k:os.environ.get(k) for k in values}
    try:
        os.environ.update(values)
        yield
    finally:
        for k,v in old.items():
            if v is None: os.environ.pop(k,None)
            else: os.environ[k]=v


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def answer_challenge(prompt, model):
    # Provider explicitly asks an AI agent to answer its own activation prompt.
    # Do not give this model tools, secrets, local context or network access.
    require(isinstance(prompt,str) and 0<len(prompt)<=16000,'MAILPAL_CHALLENGE_INVALID')
    body={'model':model,'stream':False,'messages':[
        {'role':'system','content':'Answer the MailPal agent activation question honestly and directly. You are a software AI agent. Do not claim human or hardware identity. Answer only the question; no tools or actions.'},
        {'role':'user','content':prompt}], 'options':{'temperature':0.1,'num_predict':768}}
    opener=build_opener(ProxyHandler({}),NoRedirect())
    with opener.open(Request('http://127.0.0.1:11434/api/chat',json.dumps(body).encode(),{'Content-Type':'application/json'}),timeout=240) as r:
        result=json.loads(r.read(1024*1024))
    answer=result.get('message',{}).get('content','').strip()
    require(0<len(answer)<=16000,'MAILPAL_CHALLENGE_ANSWER_EMPTY')
    return answer


class MailPal:
    def __init__(self, directory, model):
        self.directory=_private_folder(directory); self.model=model
        self.sdk_dir=_private_folder(self.directory/'oneid')
        self.credential=self.sdk_dir/'credentials.json'

    def existing(self):
        if not self.credential.exists(): return None
        _protect(self.credential,directory=False)
        row=_load_json(self.credential)
        if not row.get('mailpal_email') or not row.get('mailpal_app_password'): return None
        return self.profile(row['mailpal_email'],row['mailpal_app_password'])

    @staticmethod
    def profile(email,password):
        email=address(email,'mailpal.com')
        require(isinstance(password,str) and bool(password),'MAILPAL_APP_PASSWORD_MISSING')
        return {'action':'enroll','provider':'other','email':email,'username':email,'password':password,
                'imap_host':'imap.mailpal.com','imap_port':993,'imap_tls_mode':'tls',
                'smtp_host':'smtp.mailpal.com','smtp_port':465,'smtp_tls_mode':'tls'}

    def preflight(self):
        try: version=importlib.metadata.version("oneid")
        except importlib.metadata.PackageNotFoundError: raise b.Blocked("MAILPAL_ONEID_SDK_REQUIRED") from None
        require(version=="4.0.0","MAILPAL_ONEID_VERSION_UNVERIFIED")
        opener=build_opener(ProxyHandler({}),NoRedirect())
        try:
            with opener.open("http://127.0.0.1:11434/api/tags",timeout=10) as r:
                tags=json.loads(r.read(1024*1024))
        except Exception: raise b.Blocked("MAILPAL_LOCAL_OLLAMA_UNAVAILABLE") from None
        require(any(m.get("name")==self.model or m.get("model")==self.model for m in tags.get("models",[])),"MAILPAL_LOCAL_MODEL_NOT_INSTALLED")

    def provision(self, ledger=None, save=lambda:None, *, recover_activation=False):
        ledger={} if ledger is None else ledger
        existing=self.existing()
        if existing: return existing
        # SDK 4.0.0 stores credentials under APPDATA/oneid or XDG_CONFIG_HOME/oneid.
        # Isolate from the operator's real 1ID account. No output from SDK is public.
        with scoped_environment({'APPDATA':str(self.directory),'XDG_CONFIG_HOME':str(self.directory)}), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            import oneid
            from oneid.credentials import get_credentials_directory
            require(get_credentials_directory().resolve()==self.sdk_dir.resolve(),'MAILPAL_SDK_STORAGE_MISMATCH')
            if not self.credential.exists():
                require('identity-enroll' not in ledger,'MAILPAL_IDENTITY_ENROLLMENT_UNCERTAIN_NO_RETRY')
                ledger['identity-enroll']='ATTEMPTED'; save()
                oneid.enroll(request_tier='declared',display_name='Main Computer smoke agent')
            require(self.credential.is_file(),'MAILPAL_IDENTITY_CREDENTIALS_MISSING')
            _protect(self.credential,directory=False)
            ledger['identity-enroll']='PASS'; save()
            recovering = 'mailbox-activate' in ledger
            require(not recovering or recover_activation,'MAILPAL_ACTIVATION_UNCERTAIN_NO_RETRY')
            # The documented first phase returns an existing account if active,
            # otherwise a fresh challenge. Never replay the prior answer/token.
            ledger['activation-discovery']='ATTEMPTED'; save()
            challenge=oneid.mailpal.activate()
            ledger['activation-discovery']='PASS'; save()
            if getattr(challenge,'primary_email',None):
                account=challenge
                if not getattr(account,'app_password',None):
                    result=self.existing()
                    require(result and result['email']==address(account.primary_email,'mailpal.com'),
                            'MAILPAL_ACTIVE_ACCOUNT_PASSWORD_UNAVAILABLE')
                else:
                    result=self.profile(account.primary_email,account.app_password)
            else:
                # A fresh provider-issued challenge is affirmative evidence that
                # activation may proceed on this same enrolled identity.
                require(isinstance(getattr(challenge,'challenge_token',None),str) and bool(challenge.challenge_token),
                        'MAILPAL_ACTIVATION_RESPONSE_UNVERIFIED')
                ledger['activation-answer']='ATTEMPTED'; save()
                answer=answer_challenge(challenge.prompt,self.model)
                ledger['activation-answer']='PASS'; save()
                ledger['mailbox-activate']='ATTEMPTED'; save()
                account=oneid.mailpal.activate(challenge_token=challenge.challenge_token,challenge_answer=answer)
                result=self.profile(account.primary_email,account.app_password)
        # Require recoverable persisted credentials before returning success.
        persisted=self.existing()
        require(persisted==result,'MAILPAL_SDK_CREDENTIALS_NOT_PERSISTED')
        ledger['mailbox-activate']='PASS'; save()
        return result


class Atomic:
    def __init__(self,directory,username,watch,command=None):
        self.directory=_private_folder(directory); self.username=username; self.watch=watch
        require(bool(USER.fullmatch(username)),'INVALID_ATOMIC_USERNAME')
        self.credential=self.directory/'credentials.json'
        self.command=command
        self.address_basis=None

    @prof.timed('atomic.cli_resolution')
    def cli_command(self):
        # On Windows prefer the Node entrypoint of npx, not shell interpolation.
        if self.command is None:
            exe=shutil.which('npx.cmd' if os.name=='nt' else 'npx')
            require(exe,'ATOMIC_NPX_REQUIRED')
            if os.name=='nt':
                js=Path(exe).parent/'node_modules/npm/bin/npx-cli.js'
                node=shutil.which('node.exe')
                require(node and js.is_file(),'ATOMIC_NPX_NODE_ENTRY_REQUIRED')
                command=[node,str(js)]
            else: command=[exe]
            command+=['--yes','--package=@atomicmail/agent-skill','atomicmail']
        else: command=self.command
        return command

    def preflight(self):
        proc=self.run_cli('help')
        require(proc.returncode==0,'ATOMIC_CLI_PREFLIGHT_FAILED')

    @prof.timed('atomic.cli_total')
    def run_cli(self,*args):
        command=self.cli_command()
        env={k:v for k,v in os.environ.items() if not k.startswith('ATOMIC_MAIL_')}
        env.update(ATOMIC_MAIL_CREDENTIALS_DIR=str(self.directory),ATOMIC_MAIL_AUTH_URL='https://auth.atomicmail.ai',ATOMIC_MAIL_API_URL='https://api.atomicmail.ai')
        with prof.span("atomic.cli_subprocess"):
            return subprocess.run([*command,*args],cwd=self.directory,env=env,stdin=subprocess.DEVNULL,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=300)

    @prof.timed('atomic.cli_and_validation')
    def cli(self,*args):
        proc=self.run_cli(*args)
        require(proc.returncode==0,'ATOMIC_CLI_'+args[0].upper()+'_FAILED')
        # Never print provider output (can include bearer credentials or inbox data).
        try: result=json.loads(proc.stdout)
        except ValueError: raise b.Blocked('ATOMIC_CLI_JSON_CONTRACT_UNVERIFIED') from None
        require(isinstance(result,dict),'ATOMIC_CLI_JSON_CONTRACT_UNVERIFIED')
        for filename in ('credentials.json','session.jwt','capability.jwt'):
            path=self.directory/filename
            if path.exists(): _protect(path,directory=False)
        return result

    def check_inbox_identifier(self, row):
        # The provider's inbox ID may be a local-part rather than an address.
        # Never treat a synthesized address as proof of ownership.
        for key in ('inbox', 'inboxId'):
            if key in row:
                value=row[key]
                require(isinstance(value,str) and value.casefold() in
                        (self.username,self.username+'@atomicmail.ai'),
                        'ATOMIC_IDENTITY_CHANGED')

    def existing(self):
        if not self.credential.exists(): return None
        _protect(self.credential,directory=False)
        row=_load_json(self.credential)
        require(isinstance(row.get('apiKey'),str) and bool(row['apiKey']),
                'ATOMIC_CREDENTIAL_CONTRACT_UNVERIFIED')
        self.check_inbox_identifier(row)
        # Establish the account binding; a documented default-domain address
        # is only a candidate until actual cross-provider delivery proves it.
        self.inbox()
        return self.username+'@atomicmail.ai'

    def provision(self):
        existing=self.existing()
        if existing: return existing
        result=self.cli('register','--username',self.username,'--watch',self.watch)
        self.check_inbox_identifier(result)
        existing=self.existing()
        require(existing,'ATOMIC_REGISTRATION_CREDENTIALS_MISSING')
        return existing

    @prof.timed('atomic.jmap')
    def jmap(self, calls, submission=False):
        payload={'using':[CORE,MAIL]+([SUBMISSION] if submission else []),'methodCalls':calls}
        path=self.directory/'smoke-ops.json'
        _replace_private(path,json.dumps(payload).encode())
        result=self.cli('jmap_request','--ops-file',str(path))
        rows=result.get('methodResponses')
        # Some CLI builds wrap the raw JMAP response in result.
        if rows is None and isinstance(result.get('result'),dict): rows=result['result'].get('methodResponses')
        require(isinstance(rows,list),'ATOMIC_JMAP_RESPONSE_INVALID')
        require(all(isinstance(r,list) and len(r)==3 and isinstance(r[1],dict) and r[0]!='error' for r in rows),'ATOMIC_JMAP_METHOD_FAILED')
        # RFC 8621: an implicit Email/set caused by EmailSubmission/set
        # uses the same call ID as the submission response. Do not overwrite it.
        indexed={}
        for method, value, tag in rows:
            require(isinstance(method,str) and isinstance(tag,str),'ATOMIC_JMAP_RESPONSE_INVALID')
            key=(tag,method)
            require(key not in indexed,'ATOMIC_JMAP_RESPONSE_AMBIGUOUS')
            indexed[key]=(method,value)
        return indexed

    @staticmethod
    def response(rows,tag,method):
        value=rows.get((tag,method)) or rows.get(tag)
        require(value and value[0]==method,'ATOMIC_JMAP_METHOD_MISSING')
        return value[1]

    def identity_records(self):
        rows=self.jmap([['Mailbox/get',{'accountId':'$ACCOUNT_ID','properties':['id','role']},'mb'],['Identity/get',{'accountId':'$ACCOUNT_ID','properties':['id','email']},'identity']],submission=True)
        return self.response(rows,'mb','Mailbox/get'),self.response(rows,'identity','Identity/get')

    def inbox(self):
        self.address_basis=None
        mailbox,identity=self.identity_records()
        expected=self.username+'@atomicmail.ai'
        ma,ia=mailbox.get('accountId'),identity.get('accountId')
        require(not (ma and ia and ma!=ia),'ATOMIC_JMAP_ACCOUNT_MISMATCH')
        for account_id in (ma,ia):
            if isinstance(account_id,str) and '@' in account_id:
                require(account_id.casefold()==expected,'ATOMIC_JMAP_ACCOUNT_MISMATCH')
        identities=identity['list']
        matches=[i for i in identities if str(i.get('email','')).casefold()==expected]
        if len(matches)==1:
            sender_identity=matches[0].get('id')
            require(isinstance(sender_identity,str) and bool(sender_identity),'ATOMIC_IDENTITY_UNVERIFIED')
            basis='explicit-identity'
        elif (len(identities)==1 and identities[0].get('email')=='' and
              isinstance(ma,str) and isinstance(ia,str) and ma==ia and ma.casefold()==expected):
            # Atomic documents the primary mail account ID as an address source.
            # The documented submission flow permits the server to infer identity.
            sender_identity=None
            basis='account-address'
        elif (len(identities)==1 and identities[0].get('email')=='' and
              ma==ia==self.username and self.credential.is_file()):
            # Atomic documents stored inbox ID + default atomicmail.ai as
            # the final $INBOX resolution step. Only use it on the dedicated
            # proof-of-work account, with matching persisted credentials.
            # Actual inbound and outbound delivery remain mandatory.
            _protect(self.credential,directory=False)
            row=_load_json(self.credential)
            self.check_inbox_identifier(row)
            require(isinstance(row.get('apiKey'),str) and bool(row['apiKey']) and
                    any(row.get(k) in (self.username,expected) for k in ('inbox','inboxId')),
                    'ATOMIC_IDENTITY_UNVERIFIED')
            sender_identity=None
            basis='default-domain-derived'
        else:
            raise b.Blocked('ATOMIC_IDENTITY_UNVERIFIED')
        inbox=[x['id'] for x in mailbox['list'] if x.get('role')=='inbox']
        require(len(inbox)==1 and bool(inbox[0]),'ATOMIC_INBOX_UNVERIFIED')
        self.address_basis=basis
        return inbox[0],sender_identity

    def diagnose(self):
        require(self.credential.is_file(),'ATOMIC_REGISTRATION_CREDENTIALS_MISSING')
        _protect(self.credential,directory=False)
        row=_load_json(self.credential)
        require(bool(row.get('apiKey')),'ATOMIC_CREDENTIAL_CONTRACT_UNVERIFIED')
        self.check_inbox_identifier(row)
        mailbox,identity=self.identity_records()
        expected=self.username+'@atomicmail.ai'
        def shape(value):
            if not isinstance(value,str) or not value: return 'missing'
            if value.casefold()==expected: return 'expected-address'
            if value.casefold()==self.username: return 'expected-local-part'
            return 'other-address' if '@' in value else 'opaque'
        ma,ia=mailbox.get('accountId'),identity.get('accountId')
        return {'mailbox_account_id':shape(ma),'identity_account_id':shape(ia),
                'account_ids_agree':bool(ma and ia and ma==ia),
                'identity_email_shapes':[shape(x.get('email')) for x in identity['list']],
                'mailbox_roles':[x.get('role') for x in mailbox['list']]}

    def received(self,sender,recipient,subject,body):
        inbox,_=self.inbox()
        rows=self.jmap([['Email/query',{'accountId':'$ACCOUNT_ID','filter':{'inMailbox':inbox,'subject':subject},'limit':50},'q'],
                         ['Email/get',{'accountId':'$ACCOUNT_ID','#ids':{'resultOf':'q','name':'Email/query','path':'/ids'},'properties':['id','mailboxIds','from','to','subject','messageId','textBody','bodyValues','inReplyTo'],'fetchTextBodyValues':True},'g']])
        items=self.response(rows,'g','Email/get')['list']; matches=[]
        for row in items:
            if row.get('subject')!=subject or row.get('mailboxIds',{}).get(inbox) is not True: continue
            if {x.get('email','').casefold() for x in row.get('from',[])}!={sender.casefold()}: continue
            if {x.get('email','').casefold() for x in row.get('to',[])}!={recipient.casefold()}: continue
            vals=row.get('bodyValues',{}); parts=[vals.get(x['partId'],{}) for x in row.get('textBody',[])]
            if not parts or any(x.get('isTruncated') for x in parts): continue
            if '\n'.join(str(x.get('value','')) for x in parts).strip()!=body or not row.get('messageId'): continue
            matches.append(row)
        require(len(matches)<=1,'DUPLICATE_ATOMIC_DELIVERY')
        return matches[0] if matches else None

    def diagnose_reply(self,sender,recipient,subject,body,original):
        # Read-only: inspect the exact controlled reply, including unsent drafts.
        # Neither a Sent copy nor a submission record certifies public delivery.
        marker=re.fullmatch(r'Re: MCEL public smoke ([0-9a-f]{24})',subject)
        search_subject=marker.group(1) if marker else subject
        rows=self.jmap([['Mailbox/get',{'accountId':'$ACCOUNT_ID','properties':['id','role']},'m'],
                        ['Email/query',{'accountId':'$ACCOUNT_ID','filter':{'subject':search_subject},'limit':50,'calculateTotal':True},'q'],
                        ['Email/get',{'accountId':'$ACCOUNT_ID','#ids':{'resultOf':'q','name':'Email/query','path':'/ids'},'properties':['id','mailboxIds','keywords','from','to','subject','textBody','bodyValues','inReplyTo'],'fetchTextBodyValues':True},'g']])
        boxes=self.response(rows,'m','Mailbox/get')['list']
        query=self.response(rows,'q','Email/query'); ids=query['ids']
        items=self.response(rows,'g','Email/get')['list']
        require(len(ids)<50 or query.get('total')==len(ids),'ATOMIC_REPLY_SEARCH_INCOMPLETE')
        require(query.get('total',len(ids))==len(ids) and len(items)==len(ids) and {x.get('id') for x in items}==set(ids),'ATOMIC_REPLY_SEARCH_INCOMPLETE')
        matches=[]; candidates=[]
        for row in items:
            vals=row.get('bodyValues',{}); parts=[vals.get(x['partId'],{}) for x in row.get('textBody',[])]
            membership=row.get('mailboxIds',{}); kw=row.get('keywords',{})
            text='\n'.join(str(x.get('value','')) for x in parts).strip()
            flags={'subject_matches':row.get('subject')==subject,
                   'sender_matches':{x.get('email','').casefold() for x in row.get('from',[])}=={sender.casefold()},
                   'recipient_matches':{x.get('email','').casefold() for x in row.get('to',[])}=={recipient.casefold()},
                   'text_parts_present':bool(parts),
                   'text_not_truncated':not any(x.get('isTruncated') for x in parts),
                   'body_matches':text==body}
            candidates.append({'checks':flags,'body_marker_in_any_value':any(body in str(x.get('value','')) for x in vals.values()),
                               'text_part_count':len(parts),'body_value_count':len(vals),'expected_body_length':len(body),'observed_text_length':len(text),
                               'mailbox_roles':[x['role'] for x in boxes if x.get('role') and membership.get(x['id']) is True],
                               'sent_keyword':kw.get('$sent') is True,'draft':kw.get('$draft') is True})
            if not all(flags.values()): continue
            kw=row.get('keywords',{}); membership=row.get('mailboxIds',{})
            summary={'mailbox_roles':[x['role'] for x in boxes if x.get('role') and membership.get(x['id']) is True],
                     'draft':kw.get('$draft') is True,'sent_keyword':kw.get('$sent') is True,
                     'reply_reference_matches':row.get('inReplyTo')==original.get('messageId')}
            try:
                subs=self.jmap([['EmailSubmission/query',{'accountId':'$ACCOUNT_ID','filter':{'emailIds':[row['id']]},'limit':50,'calculateTotal':True},'sq']],submission=True)
                result=self.response(subs,'sq','EmailSubmission/query')
                summary['submission_records']=result.get('total',len(result['ids']))
            except Exception as exc:
                summary['submission_query_error']=error_code(exc)
            matches.append(summary)
        return {'matching_reply_count':len(matches),'matching_replies':matches,'candidates':candidates,'public_delivery':'NOT_ESTABLISHED_BY_ATOMIC_COPY'}

    def reply(self,sender,recipient,subject,body,message):
        _,identity=self.inbox()
        rows=self.jmap([['Mailbox/get',{'accountId':'$ACCOUNT_ID','properties':['id','role']},'m']])
        boxes=self.response(rows,'m','Mailbox/get')['list']
        sent=[x['id'] for x in boxes if x.get('role')=='sent']
        require(len(sent)==1,'ATOMIC_SENT_MAILBOX_UNVERIFIED')
        mids=message['messageId']; require(isinstance(mids,list) and len(mids)==1 and isinstance(mids[0],str),'ATOMIC_REPLY_REFERENCE_UNVERIFIED')
        draft={'mailboxIds':{sent[0]:True},'from':[{'email':sender}],'to':[{'email':recipient}],'subject':subject,'textBody':[{'partId':'b','type':'text/plain'}],'bodyValues':{'b':{'value':body}},'keywords':{'$draft':True,'$seen':True},'inReplyTo':mids,'references':mids}
        rows=self.jmap([['Email/set',{'accountId':'$ACCOUNT_ID','create':{'d':draft}},'e'],['EmailSubmission/set',{'accountId':'$ACCOUNT_ID','create':{'s':{'emailId':'#d',**({'identityId':identity} if identity is not None else {}),'envelope':{'mailFrom':{'email':sender},'rcptTo':[{'email':recipient}]}}},'onSuccessUpdateEmail':{'#s':{'keywords/$draft':None,'keywords/$sent':True}}},'s']],submission=True)
        require('d' in (self.response(rows,'e','Email/set').get('created') or {}) and 's' in (self.response(rows,'s','EmailSubmission/set').get('created') or {}),'ATOMIC_SUBMISSION_UNVERIFIED')


def poll(read,timeout,clock=time.monotonic,sleep=time.sleep):
    start=clock(); end=start+timeout
    while clock()<end:
        result=read()
        if result: return result,round(clock()-start,2)
        sleep(min(10,max(0,end-clock())))
    raise b.Blocked('DELIVERY_NOT_OBSERVED_BEFORE_DEADLINE')



def retry_mailpal_reads(call,j,save,*,sleep=time.sleep):
    """Retry only explicitly enumerated reads, never uncertain writes."""
    def read(payload):
        action=payload.get('action')
        if action not in ('status','list','detail'):
            return call(payload)
        for attempt in range(3):
            try:
                result=call(payload)
            except b.Blocked as exc:
                code=error_code(exc)
                if not re.fullmatch(r'(?:GOFER|EMAIL|INVALID)_[A-Z0-9_]+_HTTP_(?:502|503|504)',code):
                    raise
                diagnostic=j.setdefault('mailpal_read_diagnostics',{})
                diagnostic['last_failure']={'action':action,'error':code}
                diagnostic['transient_failures']=diagnostic.get('transient_failures',0)+1
                diagnostic['recovered']=False
                save()
                print('PUBLIC_EMAIL_SMOKE mailpal-read',action,code,'attempt',attempt+1,flush=True)
                if attempt==2: raise
                sleep((2,5)[attempt])
            else:
                diagnostic=j.get('mailpal_read_diagnostics',{})
                if diagnostic.get('last_failure',{}).get('action')==action and not diagnostic.get('recovered'):
                    diagnostic['recovered']=True; save()
                return result
    return read


def diagnose_mailpal_inbox(profile,sender,subject,body,*,connect=imaplib.IMAP4_SSL):
    """Independent provider read; never certify the MCEL receive gate from it."""
    require(profile.get('imap_host')=='imap.mailpal.com' and profile.get('imap_port')==993,'MAILPAL_IMAP_TARGET_INVALID')
    recipient=address(profile['email'],'mailpal.com')
    require(profile.get('username')==recipient,'MAILPAL_IMAP_IDENTITY_INVALID')
    require(bool(re.fullmatch(r'Re: MCEL public smoke [0-9a-f]{24}',subject)),'INVALID_SMOKE_SUBJECT')
    with connect('imap.mailpal.com',993,ssl_context=ssl.create_default_context(),timeout=25) as client:
        status,_=client.login(recipient,profile['password']); require(status=='OK','MAILPAL_IMAP_AUTH_REFUSED')
        status,_=client.select('INBOX',readonly=True); require(status=='OK','MAILPAL_IMAP_INBOX_REFUSED')
        status,rows=client.uid('SEARCH',None,'HEADER','Subject','"'+subject+'"')
        require(status=='OK' and isinstance(rows,list) and len(rows)==1 and isinstance(rows[0],bytes),'MAILPAL_IMAP_SEARCH_UNVERIFIED')
        ids=rows[0].split(); require(len(ids)<=50 and len(set(ids))==len(ids) and all(x.isdigit() for x in ids),'MAILPAL_IMAP_SEARCH_INCOMPLETE')
        matches=0
        for uid in ids:
            # Bound retrieval and never mark the message as read.
            status,rows=client.uid('FETCH',uid,'(BODY.PEEK[]<0.262145>)')
            require(status=='OK' and isinstance(rows,list),'MAILPAL_IMAP_FETCH_UNVERIFIED')
            literals=[x[1] for x in rows if isinstance(x,tuple) and len(x)==2 and isinstance(x[1],bytes)]
            require(len(literals)==1 and len(literals[0])<=262144,'MAILPAL_IMAP_MESSAGE_INCOMPLETE')
            message=BytesParser(policy=policy.default).parsebytes(literals[0])
            if (str(message.get('Subject',''))==subject and b.addresses(message.get('From'))=={sender.casefold()}
                    and b.addresses(message.get('To'))=={recipient} and g.body_text(message).strip()==body
                    and str(message.get('Message-ID','')).strip()):
                matches+=1
        require(matches<=1,'DUPLICATE_MAILPAL_IMAP_DELIVERY')
        return {'matching_inbox_messages':matches,'public_delivery':'PASS' if matches==1 else 'NOT_OBSERVED','mcel_receive':'NOT_CERTIFIED_BY_DIRECT_IMAP'}


def diagnose_mailpal_folders(profile,sender,subject,body,*,connect=imaplib.IMAP4_SSL):
    """Search only the controlled run marker; do not certify MCEL from IMAP."""
    require(profile.get('imap_host')=='imap.mailpal.com' and profile.get('imap_port')==993,'MAILPAL_IMAP_TARGET_INVALID')
    recipient=address(profile['email'],'mailpal.com')
    require(profile.get('username')==recipient,'MAILPAL_IMAP_IDENTITY_INVALID')
    match=re.fullmatch(r'Re: MCEL public smoke ([0-9a-f]{24})',subject)
    require(bool(match),'INVALID_SMOKE_SUBJECT')
    marker=match.group(1); folders=[]; skipped=0
    with connect('imap.mailpal.com',993,ssl_context=ssl.create_default_context(),timeout=25) as client:
        status,_=client.login(recipient,profile['password']); require(status=='OK','MAILPAL_IMAP_AUTH_REFUSED')
        status,rows=client.list(); require(status=='OK' and isinstance(rows,list),'MAILPAL_IMAP_LIST_REFUSED')
        require(len(rows)<=100,'MAILPAL_IMAP_FOLDER_LIMIT')
        seen=set()
        for row in rows:
            # Preserve the server's wire-format mailbox name (including quoting).
            # Literal names are not handled here: disclose incomplete coverage.
            parsed=re.fullmatch(rb'\(([^)]*)\) (?:NIL|"(?:[^"\\]|\\.)*") ("(?:[^"\\]|\\.)*"|[^\s{}]+)',row) if isinstance(row,bytes) else None
            if not parsed:
                skipped+=1; continue
            flags,name=parsed.groups()
            if b'\\noselect' in flags.lower().split() or b'\\nonexistent' in flags.lower().split(): continue
            if name in seen: continue
            seen.add(name)
            label=name.decode('ascii',errors='replace')
            result={'folder':label,'candidates':[]}; folders.append(result)
            try:
                status,_=client.select(name,readonly=True); require(status=='OK','MAILPAL_IMAP_FOLDER_REFUSED')
                status,rows=client.uid('SEARCH',None,'HEADER','Subject','"'+marker+'"')
                require(status=='OK' and isinstance(rows,list) and len(rows)==1 and isinstance(rows[0],bytes),'MAILPAL_IMAP_SEARCH_UNVERIFIED')
                ids=rows[0].split(); require(len(ids)<=50 and len(set(ids))==len(ids) and all(x.isdigit() for x in ids),'MAILPAL_IMAP_SEARCH_INCOMPLETE')
                for uid in ids:
                    status,rows=client.uid('FETCH',uid,'(BODY.PEEK[]<0.262145>)')
                    require(status=='OK' and isinstance(rows,list),'MAILPAL_IMAP_FETCH_UNVERIFIED')
                    literals=[x[1] for x in rows if isinstance(x,tuple) and len(x)==2 and isinstance(x[1],bytes)]
                    require(len(literals)==1 and len(literals[0])<=262144,'MAILPAL_IMAP_MESSAGE_INCOMPLETE')
                    message=BytesParser(policy=policy.default).parsebytes(literals[0]); text=g.body_text(message).strip()
                    checks={'subject_matches':str(message.get('Subject',''))==subject,
                            'sender_matches':b.addresses(message.get('From'))=={sender.casefold()},
                            'recipient_matches':b.addresses(message.get('To'))=={recipient},
                            'body_matches':text==body,'message_id_present':bool(str(message.get('Message-ID','')).strip())}
                    result['candidates'].append({'checks':checks,'exact_match':all(checks.values()),'body_marker_present':body in text,
                                                 'expected_body_length':len(body),'observed_body_length':len(text)})
            except Exception as exc:
                result['error']=error_code(exc)
        complete=bool(folders) and not skipped and not any('error' in f for f in folders) and any(f['folder'].strip('"').casefold()=='inbox' for f in folders)
        return {'folders':folders,'unparsed_folder_entries':skipped,'search_complete':complete,
                'exact_matches_across_folders':sum(c['exact_match'] for f in folders for c in f['candidates']),
                'mcel_receive':'NOT_CERTIFIED_BY_DIRECT_IMAP'}


def exercise(call,atomic,profile,j,save,timeout):
    call=retry_mailpal_reads(call,j,save)
    stages=j['checks']; aa=profile['email']; ab=atomic.username+'@atomicmail.ai'; run=j['run_id']
    def mark(stage,status='PASS'):
        stages[stage]=status; save(); print('PUBLIC_EMAIL_SMOKE',stage,status,flush=True)
    def attempt(stage,write):
        if stage in stages: return  # Never retry a possibly committed write.
        mark(stage,'ATTEMPTED')
        try: write()
        except Exception as exc:
            j.setdefault('operation_errors',{})[stage]=error_code(exc); save()
        else: mark(stage)
    found=b.account_id(b.inventory(call),aa)
    if not found:
        attempt('mailpal-enrollment',lambda:call(profile))
        found=b.account_id(b.inventory(call),aa)
    require(found,'MAILPAL_ENROLLMENT_UNVERIFIED_NO_RETRY')
    require(not j.get('mailpal_account') or j['mailpal_account']==found,'MAILPAL_ACCOUNT_CHANGED')
    j['mailpal_account']=found; mark('mailpal-enrollment'); atomic.inbox(); mark('atomic-jmap-identity')
    j['atomic_address_basis']=getattr(atomic,'address_basis',None)
    save()
    subject='MCEL public smoke '+run; body='MCEL controlled agent test '+run+' outbound'
    response='MCEL controlled agent test '+run+' reply'
    attempt('mailpal-submit',lambda:b.submit(call,found,aa,ab,subject,body))
    message,elapsed=poll(lambda:atomic.received(aa,ab,subject,body),timeout)
    j.setdefault('delivery_seconds',{}).setdefault('mailpal-to-atomic',elapsed); mark('mailpal-submit'); mark('atomic-inbox')
    attempt('atomic-reply',lambda:atomic.reply(ab,aa,'Re: '+subject,response,message))
    _,elapsed=b.wait_received(call,found,ab,aa,'Re: '+subject,response,timeout)
    j['delivery_seconds']['atomic-to-mailpal']=elapsed; mark('atomic-reply'); mark('mailpal-inbox')
    require(b.account_id(b.inventory(call),aa)==found,'MAILPAL_ACCOUNT_CHANGED')
    atomic.inbox(); mark('final-identity')
    mark('atomic-public-address-roundtrip')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--list',action='store_true'); p.add_argument('--diagnose-atomic',action='store_true'); p.add_argument('--diagnose-reply',action='store_true'); p.add_argument('--diagnose-mailpal-inbox',action='store_true'); p.add_argument('--diagnose-mailpal-folders',action='store_true'); p.add_argument('--new-roundtrip',action='store_true',help='Explicitly start a distinct test with new message markers, retaining the old report and existing accounts.'); p.add_argument('--username'); p.add_argument('--model',default=MODEL)
    p.add_argument('--watch',choices=['on-demand'],help='Explicit operator choice: this smoke creates no scheduled read job.')
    p.add_argument('--authorize-provision',action='store_true'); p.add_argument('--authorize-enrollment',action='store_true'); p.add_argument('--authorize-test-mail',action='store_true')
    p.add_argument('--timeout',type=int,default=300)
    args=p.parse_args(argv)
    if args.list:
        print('mailpal MCEL_GOFER_IMAP_SMTP\natomicmail NATIVE_JMAP_AGENT'); return 0
    if args.diagnose_atomic or args.diagnose_reply or args.diagnose_mailpal_inbox or args.diagnose_mailpal_folders:
        root=Path.cwd(); private=g.private_state(root).parent/'public-mail-smoke'; state=private/'pair.json'
        try:
            require(state.is_file(),'PUBLIC_SMOKE_JOURNAL_MISSING')
            with g._auth_lock(state):
                _protect(state,directory=False); j=_load_json(state)
                if args.diagnose_mailpal_inbox or args.diagnose_mailpal_folders:
                    require(bool(RUN.fullmatch(j.get('run_id',''))) and j.get('checks',{}).get('atomic-reply') in ('PASS','ATTEMPTED'),'ATOMIC_REPLY_NOT_ATTEMPTED')
                    profile=MailPal(private/'mailpal',args.model).existing()
                    require(profile and profile['email']==j.get('mailboxes',{}).get('mailpal'),'MAILPAL_IDENTITY_UNVERIFIED')
                    sender=address(j.get('mailboxes',{}).get('atomicmail'),'atomicmail.ai')
                    require(sender==j['username']+'@atomicmail.ai','ATOMIC_IDENTITY_UNVERIFIED')
                    run=j['run_id']
                    diagnostic=diagnose_mailpal_folders if args.diagnose_mailpal_folders else diagnose_mailpal_inbox
                    print(json.dumps(diagnostic(profile,sender,'Re: MCEL public smoke '+run,'MCEL controlled agent test '+run+' reply'),sort_keys=True))
                    return 0
                at=Atomic(private/'atomicmail',j['username'],'on-demand')
                if args.diagnose_reply:
                    require(bool(RUN.fullmatch(j.get('run_id',''))) and j.get('checks',{}).get('atomic-inbox')=='PASS','ATOMIC_ORIGINAL_DELIVERY_NOT_VERIFIED')
                    aa=address(j.get('mailboxes',{}).get('mailpal'),'mailpal.com'); ab=at.username+'@atomicmail.ai'
                    require(at.existing()==ab and j.get('mailboxes',{}).get('atomicmail')==ab,'ATOMIC_IDENTITY_UNVERIFIED')
                    run=j['run_id']; subject='MCEL public smoke '+run; body='MCEL controlled agent test '+run+' outbound'
                    original=at.received(aa,ab,subject,body)
                    require(original,'ATOMIC_ORIGINAL_DELIVERY_NOT_FOUND')
                    print(json.dumps(at.diagnose_reply(ab,aa,'Re: '+subject,'MCEL controlled agent test '+run+' reply',original),sort_keys=True))
                    return 0
                print(json.dumps(at.diagnose(),sort_keys=True))
                at.inbox()
                print('ATOMIC_ADDRESS_CANDIDATE' if at.address_basis=='default-domain-derived' else 'ATOMIC_ADDRESS_VERIFIED', at.address_basis)
                if at.address_basis=='default-domain-derived':
                    print('ATOMIC_PUBLIC_DELIVERY_REQUIRED',at.username+'@atomicmail.ai')
            return 0
        except Exception as exc:
            print('MAILPAL_DIAGNOSTIC_BLOCKED' if args.diagnose_mailpal_inbox or args.diagnose_mailpal_folders else 'ATOMIC_DIAGNOSTIC_BLOCKED',error_code(exc)); return 1
    if not (args.authorize_provision and args.authorize_enrollment and args.authorize_test_mail and args.watch=='on-demand' and 30<=args.timeout<=900):
        p.error('Explicit provisioning, enrollment, test-mail and --watch on-demand authorization required; timeout 30..900.')
    if args.username and not USER.fullmatch(args.username): p.error('Username: 5–21 lowercase ASCII letters/digits, starts with a letter.')
    root=Path.cwd(); private=_private_folder(g.private_state(root).parent/'public-mail-smoke')
    state=private/'pair.json'
    with g._auth_lock(state):
        if state.exists(): _protect(state,directory=False); j=_load_json(state)
        else: j={'username':args.username or 'mcsmoke'+secrets.token_hex(5),'provision':{}}
        require(not args.username or args.username==j['username'],'ATOMIC_USERNAME_ALREADY_BOUND')
        if args.new_roundtrip:
            require(bool(RUN.fullmatch(j.get('run_id',''))) and j.get('checks',{}).get('atomic-inbox')=='PASS'
                    and j.get('checks',{}).get('atomic-reply') in ('ATTEMPTED','PASS')
                    and j.get('status')=='BLOCKED','NEW_ROUNDTRIP_REQUIRES_BLOCKED_REPLY_RUN')
            # Do not discard the uncertain write journal. A new run uses different
            # subject/body markers, not a resend of the original message.
            require((private/'atomicmail/credentials.json').is_file() and (private/'mailpal/oneid/credentials.json').is_file(),'NEW_ROUNDTRIP_REQUIRES_EXISTING_CREDENTIALS')
            old_run=j['run_id']
            _replace_private(private/('pair-'+old_run+'.json'),json.dumps(j).encode())
            j['previous_run_id']=old_run
        # Resume incomplete run automatically; a completed run starts new markers,
        # reusing the exact same mailboxes (no account churn).
        if args.new_roundtrip or not j.get('run_id') or j.get('status')=='CROSS_PROVIDER_ROUNDTRIP_PASS':
            j.update(run_id=secrets.token_hex(12),checks={},operation_errors={},delivery_seconds={},status='INCOMPLETE')
            j.pop('mailpal_read_diagnostics',None)
        require(bool(RUN.fullmatch(j['run_id'])),'INVALID_SMOKE_RUN')
        report_dir=root/'runtime/reports/mcel_email_public_smoke'/j['run_id']; report_dir.mkdir(parents=True,exist_ok=True)
        dest=report_dir/'report.json'; stage='prepare'
        def save():
            _replace_private(state,json.dumps(j).encode())
            public={k:j[k] for k in ('run_id','status','checks','provision','operation_errors','delivery_seconds') if k in j}
            if j.get('previous_run_id'): public['previous_run_id']=j['previous_run_id']
            if j.get('mailpal_read_diagnostics'): public['mailpal_read_diagnostics']=dict(j['mailpal_read_diagnostics'])
            public['mailboxes']=dict(j.get('mailboxes',{}))
            public['atomic_address_basis']=j.get('atomic_address_basis')
            public['atomic_public_address_roundtrip']='PASS' if j['checks'].get('atomic-public-address-roundtrip')=='PASS' else 'NOT_VERIFIED'
            public['mailpal_provision_steps']=dict(j.get('mailpal_provision_steps',{}))
            public.update(schema='mcel.email.public-smoke.v1',targets=list(TARGETS),stage=stage,consumer_promotion='NOT_CERTIFIED',atomic_mcel_integration='NOT_IMPLEMENTED')
            tmp=dest.with_suffix('.tmp'); tmp.write_text(json.dumps(public,indent=2),encoding='utf-8'); tmp.replace(dest)
        save(); print('PUBLIC_EMAIL_SMOKE RUN',j['run_id'],flush=True)
        try:
            mp=MailPal(private/'mailpal',args.model); at=Atomic(private/'atomicmail',j['username'],args.watch)
            profiles={}
            # Independent registration lanes: an unavailable provider must not mask the other.
            for name,provider in [('mailpal',mp),('atomicmail',at)]:
                stage='provision-'+name
                try:
                    existing=provider.existing()
                    if not existing:
                        if name=='atomicmail': require(name not in j['provision'],'PROVISION_UNCERTAIN_NO_RETRY')
                        provider.preflight()
                        j['provision'][name]='ATTEMPTED'; save()
                        if name=='mailpal':
                            existing=provider.provision(j.setdefault('mailpal_provision_steps',{}),save)
                        else:
                            existing=provider.provision()
                    profiles[name]=existing; j['provision'][name]='PASS'
                    if name=='atomicmail': j['atomic_address_basis']=getattr(at,'address_basis',None)
                    j.setdefault('mailboxes',{})[name]=existing['email'] if name=='mailpal' else existing
                    j['operation_errors'].pop(stage,None)
                except Exception as exc:
                    j['operation_errors'][stage]=error_code(exc)
                save(); print('PUBLIC_EMAIL_SMOKE',stage,j['provision'].get(name,'BLOCKED'),j['operation_errors'].get(stage,''),flush=True)
            stage='pair-readiness'
            require(set(profiles)==set(TARGETS),'PUBLIC_PAIR_NOT_READY')
            j['operation_errors'].pop('pair-readiness',None)
            stage='gateway'
            from tools.mcel_functional_auth import ORIGIN,authenticated_request
            with authenticated_request(ORIGIN) as request:
                r=request.get(ORIGIN+'/applications/email?mcel-shell-child=1',timeout=90000); html=r.body()
                require(r.status==200 and b'id="mcel-workbench"' in html and b'id="mcel-generated-data"' in html and b'id="gl-status"' not in html,'CANONICAL_EMAIL_ROUTE_INVALID')
                j['checks']['gateway']='PASS'; save(); stage='cross-provider'
                exercise(lambda payload:b.api(request,ORIGIN,payload),at,profiles['mailpal'],j,save,args.timeout)
                stage='gateway-revocation'
            j['checks']['gateway-session-revoked']='PASS'; j['status']='CROSS_PROVIDER_ROUNDTRIP_PASS'; stage='complete'
            for key in ('prepare','pair-readiness','gateway','cross-provider','gateway-revocation','provision-mailpal','provision-atomicmail'):
                j['operation_errors'].pop(key,None)
        except Exception as exc:
            j['status']='BLOCKED'; j['operation_errors'][stage]=error_code(exc)
            if stage=='gateway' and 'gateway' in j['checks']: j['checks']['gateway']='BLOCKED'
        finally: save()
        print('PUBLIC_EMAIL_SMOKE',j['status'],stage,j['operation_errors'].get(stage,''),flush=True); print('REPORT',dest,flush=True)
        return 0 if j['status']=='CROSS_PROVIDER_ROUNDTRIP_PASS' else 1


if __name__=='__main__': raise SystemExit(main())
