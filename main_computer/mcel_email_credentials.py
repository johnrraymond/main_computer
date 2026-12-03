"""CM05A: password-only MCEL authority over pinned Gofer's native edit API.

No direct database access; do not use Gofer's general edit form as a browser
contract. Read its server-rendered, account-bound configuration privately.
"""
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path
import re
import logging

from main_computer import gofer_service as g, mcel_email_managed_servers as m
from main_computer import mcel_email_coolify_deployment as d
from main_computer.auth_bootstrap import _private_folder

FIELDS = {'provider','email_address','display_name','imap_host','imap_port',
          'imap_tls_mode','smtp_host','smtp_port','smtp_tls_mode','username',
          'auth_method','smtp_username'}
SELECTS = {'imap_tls_mode','smtp_tls_mode','auth_method'}
ID = re.compile(r'[A-Za-z0-9_-]{1,150}\Z')
# Pinned 99956ddb: handleUpdateAccount (non-routed) does not set an
# account-ID header. AccountChangesSaved renders this exact fragment after
# UpdateAccount and RestartAccount; AccountFormError also returns HTTP 200.
_SAVED_CLASS = b'rounded-md border border-emerald-500/25 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-800 dark:text-emerald-200'
_SAVED_TEXT = ('Changes saved.', 'Cambios guardados.', '更改已保存。', 'Alterações salvas.')
_SAVED_FRAGMENTS = frozenset(b'<div role="status" class="'+_SAVED_CLASS+b'">'+t.encode('utf-8')+b'</div>' for t in _SAVED_TEXT)


def acknowledged(code, headers, raw, aid):
    identity = headers.get('X-Gofer-Account-ID')
    # A contradictory identity is never overridden by a success fragment.
    return code == 200 and (identity == aid or (
        identity is None and isinstance(raw, bytes) and
        raw.strip() in _SAVED_FRAGMENTS))



def require(ok, code):
    if not ok: raise g.GoferError('EMAIL_CM05A_' + code)


def password(value):
    require(isinstance(value,str) and 0 < len(value) <= 4096 and not any(c in value for c in '\r\n\0'), 'PASSWORD_INVALID')
    return value


class EditForm(HTMLParser):
    """Pinned templ selectboxes have blank hidden inputs until JS initializes.
    Read the single selected option inside each matching select-container.
    Never read a saved password, and reject ambiguous/missing form fields.
    """
    def __init__(self, raw, aid):
        super().__init__(convert_charrefs=True)
        self.path='/api/accounts/'+aid+'/edit'; self.active=False; self.count=0
        self.depth=0; self.containers=[]; self.fields={}; self.invalid=False
        self.feed(raw.decode('utf-8','strict')); self.close()
        require(self.count==1 and not self.active and not self.invalid and set(self.fields)==FIELDS, 'EDIT_FORM_UNSUPPORTED')
        require(self.fields['provider']=='imap' and self.fields['auth_method']=='plain', 'AUTH_METHOD_UNSUPPORTED')
        require(all(self.fields[k] in ('tls','starttls') for k in ('imap_tls_mode','smtp_tls_mode')), 'ENCRYPTED_TRANSPORT_REQUIRED')
        require(all(self.fields[k] for k in ('email_address','imap_host','smtp_host','username')), 'EDIT_FORM_UNSUPPORTED')
        require(all(self.fields[k].isascii() and self.fields[k].isdigit() and 1<=int(self.fields[k])<=65535 for k in ('imap_port','smtp_port')), 'EDIT_FORM_UNSUPPORTED')

    def put(self,k,v):
        if k in self.fields or not isinstance(v,str): self.invalid=True
        else: self.fields[k]=v

    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if 'data-edit-account-reconnect-pending' in a: self.invalid=True
        if tag=='form' and a.get('id')=='edit-account-form':
            self.count+=1; self.active=True
            if a.get('hx-post')!=self.path: self.invalid=True
        if not self.active: return
        if tag=='div':
            self.depth+=1
            if 'select-container' in (a.get('class') or '').split():
                self.containers.append({'depth':self.depth,'names':[],'selected':[]})
        if tag=='input':
            k=a.get('name')
            if k=='mail_service': self.invalid=True
            if k in SELECTS:
                if not self.containers or 'data-tui-selectbox-hidden-input' not in a: self.invalid=True
                else: self.containers[-1]['names'].append(k)
            elif k in FIELDS: self.put(k,a.get('value',''))
        if a.get('data-tui-selectbox-selected')=='true' and self.containers:
            self.containers[-1]['selected'].append(a.get('data-tui-selectbox-value'))

    def handle_endtag(self,tag):
        if not self.active:return
        if tag=='form':
            self.active=False
            if self.containers: self.invalid=True
        elif tag=='div':
            if self.containers and self.containers[-1]['depth']==self.depth:
                c=self.containers.pop()
                if c['names']:
                    if len(c['names'])!=1 or len(c['selected'])!=1: self.invalid=True
                    else:self.put(c['names'][0],c['selected'][0])
            self.depth-=1

    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in ('input','br','hr','img','meta','link'): self.handle_endtag(tag)


def account_config(c, aid, email):
    require(isinstance(aid,str) and ID.fullmatch(aid) and isinstance(email,str) and bool(email), 'ACCOUNT_REQUIRED')
    before=c.sending_accounts()
    require(before.get(aid,{}).get('email')==email and sum(x.get('email','').casefold()==email.casefold() for x in before.values())==1, 'ACCOUNT_BINDING_INVALID')
    code,_,raw=c.call('/api/accounts/'+aid+'/edit')
    require(code==200,'EDIT_FORM_UNAVAILABLE')
    fields=EditForm(raw,aid).fields
    require(fields['email_address']==email,'ACCOUNT_BINDING_INVALID')
    return fields


def candidate(fields, imap_password, smtp_password=None):
    values={**fields,'password':password(imap_password)}
    # Upstream treats a nonempty SMTP username as a separate secret even when
    # it equals the IMAP username and the browser disables the SMTP controls.
    if fields['smtp_username']:
        if smtp_password is None:
            require(fields['smtp_username']==fields['username'],'SEPARATE_SMTP_PASSWORD_REQUIRED')
            smtp_password=imap_password
        values['smtp_password']=password(smtp_password)
    else:
        require(smtp_password is None or smtp_password==imap_password,'SHARED_SMTP_LOGIN_REQUIRED')
    return values


def replace(c, aid, email, imap_password, smtp_password=None, *, expected=None):
    fields=account_config(c,aid,email)
    require(expected is None or fields==expected,'ACCOUNT_CONFIGURATION_CHANGED')
    values=candidate(fields,imap_password,smtp_password)
    path='/api/accounts/'+aid
    c.page('/settings/accounts')
    code,headers,_=c.call(path+'/test-changes','POST',form=values,timeout=135)
    require(code==200 and headers.get('X-Gofer-Connection-Test')=='ok','CANDIDATE_AUTHENTICATION_REFUSED')
    require(account_config(c,aid,email)==fields,'ACCOUNT_CONFIGURATION_CHANGED')
    c.page('/settings/accounts')
    # The native update commits the encrypted fields before restarting the
    # worker. A lost response/503 is ambiguous; never claim rollback or PASS.
    try:
        code,headers,raw=c.call(path+'/edit','POST',form=values,timeout=135)
    except Exception:
        raise g.GoferError('EMAIL_CM05A_LOCAL_UPDATE_UNCERTAIN_WRITE_RESPONSE') from None
    # Pinned routed handler sets the account ID after saving and before
    # restarting the worker. A 503 with that ID is not a rollback.
    if code==503 and headers.get('X-Gofer-Account-ID')==aid:
        raise g.GoferError('EMAIL_CM05A_LOCAL_UPDATE_UNCERTAIN_WORKER_RESTART')
    if not acknowledged(code,headers,raw,aid):
        # Only safe metadata: never log the form, response body or credentials.
        logging.getLogger(__name__).warning('CM05A native edit acknowledgment: http=%s identity=%s saved_fragment=%s',
            code, 'absent' if headers.get('X-Gofer-Account-ID') is None else ('matched' if headers.get('X-Gofer-Account-ID')==aid else 'mismatch'),
            isinstance(raw,bytes) and raw.strip() in _SAVED_FRAGMENTS)
        require(False,'LOCAL_UPDATE_UNCERTAIN_WRITE_ACK')
    try:
        unchanged=account_config(c,aid,email)==fields
    except Exception:
        raise g.GoferError('EMAIL_CM05A_LOCAL_UPDATE_UNCERTAIN_CONFIGURATION_READ') from None
    require(unchanged,'LOCAL_UPDATE_UNCERTAIN_CONFIGURATION_CHANGED')
    try:
        c.page('/settings/accounts')
        code,headers,_=c.call(path+'/test?wizard=check','POST',form={},timeout=135)
    except Exception:
        raise g.GoferError('EMAIL_CM05A_LOCAL_UPDATE_UNCERTAIN_SAVED_TEST_RESPONSE') from None
    require(code==200 and headers.get('X-Gofer-Connection-Test')=='ok','LOCAL_UPDATE_UNCERTAIN_SAVED_TEST')
    return {'ok':True,'account':aid,'state':'VERIFIED'}


def pending(j):
    return j.data.get('credential_change') or None


@contextmanager
def authority(root):
    require(g.local_store_mode(root),'GOFER_LOCAL_STORE_REQUIRED')
    with m.LOCK:
        key=str(Path(root).resolve())
        require(not any(k[0]==key for k in m.ACTIVE),'MANAGED_OPERATION_RUNNING')
        with g._auth_lock(_private_folder(g.private_state(root).parent/'cm02-lifecycle-lock')/'lock'),g._WRITE_LOCK:
            path,record=g.state(root);g.inspect(record,require_running=True)
            yield g.authenticated(root,record,path)


def managed_binding(c,j,aid,email):
    plan=j.data['plan']
    require(email!=plan['initial_email'],'BOOTSTRAP_IDENTITY_RESERVED')
    require(email in m.admin(j).identities(),'REMOTE_MAILBOX_NOT_FOUND')
    fields=account_config(c,aid,email)
    host=d.connection_host(plan)
    require(fields['username']==email and fields['smtp_username'] in ('',email)
            and fields['imap_host']==fields['smtp_host']==host
            and int(fields['imap_port'])==plan['ports']['imap'] and fields['imap_tls_mode']=='tls'
            and int(fields['smtp_port'])==plan['ports'][fields['smtp_tls_mode']], 'MANAGED_ACCOUNT_BINDING_INVALID')
    return fields


def managed(root,c,p,owner):
    j=m.journal(root,p.get('server_id')); action=p['action']; email=p.get('email'); aid=p.get('account')
    require(isinstance(email,str) and p.get('confirmation')==email,'EXACT_MAILBOX_CONFIRMATION_REQUIRED')
    m.binding(root,j)
    require(j.data['state']=='READY' and not j.data.get('delete_intent') and not j.data.get('admin_withdraw_intent'),'SERVER_NOT_READY')
    fields=managed_binding(c,j,aid,email)
    rec=pending(j)
    records=dict(j.data.get('managed_mailboxes',{}))
    if action=='rfc-cm05-managed-change':
        require(not rec,'RECOVERY_REQUIRED')
        pw=password(p.get('password'))
        entry=records.get(email,{})
        require(entry.get('state') in (None,'READY','ENROLLED'),'MAILBOX_OPERATION_PENDING')
        rec={'owner':owner,'email':email,'account':aid,'fields':fields,'password':pw,'state':'REMOTE_RESET_INTENT'}
        j.set(credential_change=rec)
        # At most one remote mutation; ambiguous outcomes are observed, not replayed.
        try:m.admin(j).reset(email,pw)
        except Exception:raise g.GoferError('EMAIL_CM05A_REMOTE_RESET_UNCERTAIN') from None
    else:
        require(rec and rec.get('owner')==owner and rec.get('email')==email and rec.get('account')==aid and rec.get('fields')==fields,'RECOVERY_BINDING_INVALID')
        pw=password(rec.get('password'))
    def witness():
        try:return d.login(j.data['plan'],email,pw)
        except (OSError,d.imaplib.IMAP4.error,d.smtplib.SMTPException):return False
    try:d.poll(witness,90,'MANAGED_PASSWORD_READINESS_NOT_OBSERVED')
    except Exception:raise g.GoferError('EMAIL_CM05A_REMOTE_AUTHENTICATION_UNVERIFIED') from None
    rec={**rec,'state':'REMOTE_VERIFIED'};j.set(credential_change=rec)
    result=replace(c,aid,email,pw,pw,expected=fields)
    # READY records already own a private mailbox secret. ENROLLED accounts
    # keep Gofer as the only long-term credential authority.
    if records.get(email,{}).get('state')=='READY': records[email]={'state':'READY','password':pw}
    else:records[email]={'state':'ENROLLED'}
    j.set(managed_mailboxes=records,credential_change=None)
    return result


def operation(root,p,owner):
    require(isinstance(owner,str) and bool(owner),'OWNER_REQUIRED')
    action=p.get('action')
    require(action in ('rfc-cm05-replace','rfc-cm05-managed-change','rfc-cm05-managed-recover','rfc-cm05-managed-status'),'ACTION_INVALID')
    with authority(root) as c:
        if action=='rfc-cm05-managed-status':
            rec=pending(m.journal(root,p.get('server_id')))
            require(not rec or rec.get('owner')==owner,'RECOVERY_BINDING_INVALID')
            return {'ok':True,'pending':{k:rec[k] for k in ('state','email','account')} if rec else None}
        if action=='rfc-cm05-replace':
            require(not any(pending(j) and pending(j).get('account')==p.get('account') for j in m.journals(root)),'MANAGED_RECOVERY_REQUIRED')
            return replace(c,p.get('account'),p.get('email'),p.get('password'),p.get('smtp_password'))
        return managed(root,c,p,owner)
