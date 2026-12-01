"""Production agent-owned public mail accounts; no smoke identities are adopted.

Registration runs in an isolated worker (SDK uses process environment). All state
is installation-scoped, private, and journaled before provider mutations.
"""
from __future__ import annotations
import json
import base64
import os
import re
import secrets
import subprocess
import sys
import time
from email.utils import getaddresses, parsedate_to_datetime
from datetime import datetime, timezone
from pathlib import Path
import threading
from main_computer import gofer_service as g, mcel_email_profile as prof
from main_computer.auth_bootstrap import _private_folder, _protect, _replace_private, _load_json
# Share the already live-proven provider protocol implementation, not its smoke
# journal, synthetic messages, or gateway harness.
from tools.mcel_email_public_smoke import Atomic, MailPal, MODEL, USER, error_code

_protect = prof.timed('security.acl')(_protect)
_private_folder = prof.timed('security.private_folder')(_private_folder)

PREFIX = 'atomic:'
MAX_UNIFIED = 200
_PROCESS_LOCK = threading.RLock()
_ROLE_LOCK = threading.Lock()
_ROLE_CACHE = {}
_ROLE_TTL = 60
_ROLE_MAX = 64
PUBLIC_PROVIDERS = ('mailpal', 'atomicmail')


def refuse(code):
    raise g.GoferError(code)


@prof.timed('atomic.directory')
def directory(root):
    return _private_folder(g.private_state(root).parent / 'public-mail-accounts')


@prof.timed('atomic.job_record')
def read(path):
    if not path.exists(): return {}
    _protect(path, directory=False)
    return _load_json(path)


def save(path, record):
    _replace_private(path, json.dumps(record).encode())


def slot(root, provider, username=''):
    if provider not in PUBLIC_PROVIDERS: raise ValueError('INVALID_MAIL_PROVIDER')
    if provider == 'mailpal':
        if username: raise ValueError('INVALID_MAILPAL_USERNAME')
        name = 'mailpal'
    else:
        if not isinstance(username, str) or not USER.fullmatch(username): raise ValueError('INVALID_ATOMIC_USERNAME')
        name = 'atomic-' + username
    return _private_folder(directory(root) / name)


def default_username(root):
    base = directory(root)
    path = base / 'default-atomic.json'
    with _PROCESS_LOCK, g._auth_lock(path):
        row = read(path)
        if not row:
            row = {'username': 'mc' + secrets.token_hex(7)}
            save(path, row)
        return row['username']


def public_job(root, provider, username, *, start=False):
    if start and provider != 'atomicmail': raise ValueError('EMAIL_PUBLIC_PROVIDER_CREATION_DISABLED')
    if not isinstance(username, str): raise ValueError('INVALID_ATOMIC_USERNAME')
    if provider == 'atomicmail' and not username:
        if not start: raise ValueError('INVALID_ATOMIC_USERNAME')
        username = default_username(root)
    folder = slot(root, provider, username)
    path = folder / 'job.json'
    with _PROCESS_LOCK, g._auth_lock(path):
        row = read(path)
        if start and row.get('state') != 'ready' and not (row.get('state') == 'running' and time.time() - row.get('started', 0) < 1200):
            row.update(provider=provider, username=username, state='running', started=time.time(), error='')
            save(path, row)
            try:
                subprocess.Popen([sys.executable, '-m', 'main_computer.mcel_email_public_accounts', '--worker', provider, username],
                                 cwd=str(Path(root).resolve()), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 **({'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {'start_new_session': True}))
            except OSError:
                row.update(state='blocked', error='EMAIL_PROVISION_WORKER_UNAVAILABLE'); save(path, row)
        if row.get('state') == 'running' and time.time() - row.get('started',0) >= 1200:
            row.update(state='blocked',error='EMAIL_PROVISION_INTERRUPTED'); save(path,row)
        return {'ok': True, 'state': row.get('state', 'not-started'), 'username': username,
                'email': row.get('email',''), 'error': row.get('error','')}


def provisioning_error(exc):
    # Keep error classifications, never exception messages or provider payloads
    # which can include challenge answers, credentials, tokens or headers.
    code = str(exc) if isinstance(exc,g.GoferError) else error_code(exc)
    if re.fullmatch(r'[A-Z0-9_]{1,160}',code): return code
    name=type(exc).__name__
    code='EMAIL_PUBLIC_'+re.sub(r'[^A-Z0-9_]', '_', name.upper())[:100]
    for source in (exc,getattr(exc,'response',None)):
        for field in ('status_code','status','code'):
            status=getattr(source,field,None)
            if type(status) is int and 400<=status<=599:
                return code+'_HTTP_'+str(status)
    return code


def worker(root, provider, username):
    folder = slot(root, provider, username)
    path = folder / 'job.json'
    # Separate long-running worker lock from short status reads. A concurrent
    # worker cannot create a second identity after an uncertain operation.
    lockdir = _private_folder(folder / 'worker-lock')
    with g._auth_lock(lockdir / 'lock'):
        row = read(path)
        if row.get('state') != 'running': return
        def persist():
            with _PROCESS_LOCK, g._auth_lock(path): save(path,row)
        try:
            if provider == 'mailpal':
                p = MailPal(folder / 'credentials', MODEL)
                profile = p.existing()
                if not profile:
                    p.preflight()
                    profile = p.provision(row.setdefault('provision_steps', {}), persist, recover_activation=True)
                email = profile['email']
                inventory = g.operation(root, {'action':'status'})['senders']
                matches = [k for k,v in inventory.items() if v['email'].casefold() == email.casefold()]
                if len(matches)>1: refuse('EMAIL_PUBLIC_ACCOUNT_AMBIGUOUS')
                if not matches:
                    if row.get('enrollment') == 'ATTEMPTED': refuse('EMAIL_ENROLLMENT_UNCERTAIN_NO_RETRY')
                    row['enrollment']='ATTEMPTED'; persist()
                    g.operation(root, profile)
                    inventory = g.operation(root, {'action':'status'})['senders']
                    matches = [k for k,v in inventory.items() if v['email'].casefold() == email.casefold()]
                if len(matches)!=1: refuse('EMAIL_PUBLIC_ENROLLMENT_UNVERIFIED')
                row['enrollment']='PASS'
            else:
                p = Atomic(folder / 'credentials', username, 'on-demand')
                email = p.existing()
                if not email:
                    if row.get('registration') == 'ATTEMPTED': refuse('EMAIL_REGISTRATION_UNCERTAIN_NO_RETRY')
                    p.preflight(); row['registration']='ATTEMPTED'; persist()
                    email=p.provision()
                if email != username+'@atomicmail.ai': refuse('EMAIL_ATOMIC_ADDRESS_UNVERIFIED')
                row['registration']='PASS'; persist()
                if g.local_store_mode(root):
                    from main_computer.mcel_email_gofer_atomic import enroll_owned
                    enroll_owned(root, username, require_existing_messages=False)
                    row['enrollment']='PASS'
            row.update(state='ready',email=email,error='')
        except Exception as exc:
            row.update(state='blocked',error=provisioning_error(exc))
        persist()


@prof.timed('atomic.inventory')
def atomic_inventory(root):
    result={}
    for folder in directory(root).glob('atomic-*'):
        username=folder.name[7:]
        if not USER.fullmatch(username): continue
        # The directory is already verified by directory(); protect the actual child.
        row=read(_private_folder(folder)/'job.json')
        if row.get('state')=='ready' and row.get('email')==username+'@atomicmail.ai':
            result[PREFIX+username]={'email':row['email'],'default_identity':'','provider':'atomicmail'}
    return result


def atomic_id(account, mid):
    return account + ':' + mid


def split_id(mid):
    if not isinstance(mid,str) or len(mid)>512: raise ValueError('INVALID_MESSAGE_ID')
    match=re.fullmatch(r'atomic:([a-z][a-z0-9]{4,20}):([A-Za-z0-9_-]{1,256})',mid)
    if not match: raise ValueError('INVALID_MESSAGE_ID')
    return PREFIX+match[1],match[2]


def addresses(values):
    return ', '.join(str(x.get('email','')) for x in values or [] if x.get('email'))


def summary(account,row):
    return {'id':atomic_id(account,row['id']),'account':account,'sender':addresses(row.get('from'))[:500],
            'subject':str(row.get('subject') or '(No subject)')[:500],'date':str(row.get('receivedAt') or row.get('sentAt') or '')[:150],
            'snippet':str(row.get('preview') or '')[:160], 'attachments':bool(row.get('hasAttachment'))}


def jmap_read(at,method,args,submission=False):
    rows=at.jmap([[method,{'accountId':'$ACCOUNT_ID',**args},'r']],submission=submission)
    return at.response(rows,'r',method)


@prof.timed('atomic.role_discovery')
def mailbox_roles(at):
    boxes=jmap_read(at,'Mailbox/get',{'properties':['id','role']})['list']
    result={}
    for box in boxes:
        role=box.get('role')
        if role:
            if role in result: refuse('EMAIL_ATOMIC_MAILBOX_AMBIGUOUS')
            result[role]=box['id']
    return result


@prof.timed('atomic.operation')
def atomic_operation(root,account,payload):
    if not isinstance(account,str) or not account.startswith(PREFIX) or not USER.fullmatch(account[len(PREFIX):]):
        refuse('EMAIL_ATOMIC_ACCOUNT_NOT_FOUND')
    username=account[len(PREFIX):]
    base=directory(root)/('atomic-'+username)
    if not base.is_dir(): refuse('EMAIL_ATOMIC_ACCOUNT_NOT_FOUND')
    folder=_private_folder(base)
    row=read(folder/'job.json')
    if row.get('state')!='ready' or row.get('email')!=username+'@atomicmail.ai':
        refuse('EMAIL_ATOMIC_ACCOUNT_NOT_FOUND')
    at=Atomic(folder/'credentials',username,'on-demand')
    # CLI writes one operation file and refreshes tokens in its private directory.
    with g._auth_lock(_private_folder(folder/'mail-lock')/'lock'):
        try: return _atomic_operation(at,account,payload)
        except (ValueError,g.GoferError):
            with _ROLE_LOCK: _ROLE_CACHE.pop((str(at.directory), username), None)
            raise
        except Exception as exc:
            with _ROLE_LOCK: _ROLE_CACHE.pop((str(at.directory), username), None)
            code=error_code(exc)
            refuse('EMAIL_ATOMIC_'+code if re.fullmatch(r'[A-Z0-9_]{1,100}',code) else 'EMAIL_ATOMIC_OPERATION_FAILED')


@prof.timed('atomic.role_lookup')
def _list_mailbox_roles(at, *, reload=False):
    # Role IDs are server metadata, not authorization. Cache per private
    # credential directory, never across accounts or installations. Direct
    # test adapters without a directory retain the uncached behavior.
    directory = getattr(at, 'directory', None)
    if directory is None:
        return mailbox_roles(at)
    key = (str(directory), at.username)
    now = time.monotonic()
    with _ROLE_LOCK:
        cached = _ROLE_CACHE.get(key)
        if not reload and cached and now-cached[0] < _ROLE_TTL:
            return cached[1]
    roles = mailbox_roles(at)
    with _ROLE_LOCK:
        _ROLE_CACHE.pop(key, None)
        _ROLE_CACHE[key] = (time.monotonic(), roles)
        if len(_ROLE_CACHE)>_ROLE_MAX:
            del _ROLE_CACHE[next(iter(_ROLE_CACHE))]
    return roles


@prof.timed('atomic.mail_operation')
def _atomic_operation(at,account,p):
    action=p['action']; email=at.username+'@atomicmail.ai'
    if action=='list':
        folder=p.get('folder','inbox'); query=p.get('query',''); offset=p.get('offset',0)
        if folder not in g.FOLDERS or not isinstance(query,str) or len(query)>500 or type(offset) is not int or offset<0: raise ValueError('INVALID_MAIL_QUERY')
        filt={}
        if folder=='starred': filt['hasKeyword']='$flagged'
        elif folder!='all':
            role='junk' if folder=='spam' else folder
            boxes=_list_mailbox_roles(at)
            if role not in boxes: boxes=_list_mailbox_roles(at,reload=True)
            if role not in boxes: refuse('EMAIL_ATOMIC_MAILBOX_UNAVAILABLE')
            filt['inMailbox']=boxes[role]
        if query: filt['text']=query
        rows=at.jmap([['Email/query',{'accountId':'$ACCOUNT_ID','filter':filt,'sort':[{'property':'receivedAt','isAscending':False}], 'position':offset,'limit':g.PAGE_SIZE,'calculateTotal':True},'q'],
                      ['Email/get',{'accountId':'$ACCOUNT_ID','#ids':{'resultOf':'q','name':'Email/query','path':'/ids'},'properties':['id','from','subject','receivedAt','sentAt','preview','hasAttachment']},'g']])
        q=at.response(rows,'q','Email/query'); items=at.response(rows,'g','Email/get')['list']
        indexed={x['id']:x for x in items}; ids=q['ids']
        if len(indexed)!=len(ids) or set(indexed)!=set(ids): refuse('EMAIL_ATOMIC_LIST_INCOMPLETE')
        total=q.get('total',offset+len(ids))
        return {'ok':True,'messages':[summary(account,indexed[i]) for i in ids],'total':total,'available':total,'offset':offset,'page_size':g.PAGE_SIZE,'truncated':False}
    if action in ('detail','attachment','flag'):
        aid,mid=split_id(p.get('id'))
        if aid!=account: refuse('EMAIL_ATOMIC_ACCOUNT_MISMATCH')
        row=jmap_read(at,'Email/get',{'ids':[mid],'properties':['id','from','to','replyTo','subject','receivedAt','sentAt','preview','messageId','textBody','htmlBody','bodyValues','attachments','keywords'],'fetchTextBodyValues':True,'fetchHTMLBodyValues':True})['list']
        if len(row)!=1 or row[0].get('id')!=mid: refuse('EMAIL_ATOMIC_MESSAGE_NOT_FOUND')
        row=row[0]
        if action=='flag':
            keyword={'read':'$seen','star':'$flagged'}.get(p.get('kind'))
            if not keyword: raise ValueError('INVALID_FLAG')
            result=jmap_read(at,'Email/set',{'update':{mid:{'keywords/'+keyword:None if row.get('keywords',{}).get(keyword) else True}}})
            if mid not in (result.get('updated') or {}): refuse('EMAIL_ATOMIC_FLAG_REFUSED')
            return {'ok':True,'state':'requested'}
        if action=='attachment':
            index=p.get('index'); attachments=row.get('attachments') or []
            if type(index) is not int or not 0<=index<len(attachments): raise ValueError('INVALID_ATTACHMENT')
            part=attachments[index]; blob=part.get('blobId'); size=part.get('size')
            if not isinstance(blob,str) or not blob: refuse('EMAIL_ATOMIC_ATTACHMENT_UNVERIFIED')
            if type(size) is not int or not 0<=size<=1_000_000: refuse('ATTACHMENT_TOO_LARGE_USE_GOFER')
            ops={'using':['urn:ietf:params:jmap:core','urn:ietf:params:jmap:blob'],'methodCalls':[['Blob/get',{'accountId':'$ACCOUNT_ID','ids':[blob],'properties':['data:asBase64','size']},'b']]}
            path=at.directory/'attachment-ops.json'; _replace_private(path,json.dumps(ops).encode())
            result=at.cli('jmap_request','--ops-file',str(path)); responses=result.get('methodResponses') or (result.get('result') or {}).get('methodResponses') or []
            records=[r[1] for r in responses if isinstance(r,list) and len(r)==3 and r[0]=='Blob/get' and r[2]=='b']
            if len(records)!=1: refuse('EMAIL_ATOMIC_ATTACHMENT_UNVERIFIED')
            items=records[0].get('list') or []
            if len(items)!=1 or items[0].get('id')!=blob: refuse('EMAIL_ATOMIC_ATTACHMENT_UNVERIFIED')
            encoded=items[0].get('data:asBase64')
            if not isinstance(encoded,str) or len(encoded)>1_333_340: refuse('EMAIL_ATOMIC_ATTACHMENT_UNVERIFIED')
            try: raw=base64.b64decode(encoded,validate=True)
            except ValueError: refuse('EMAIL_ATOMIC_ATTACHMENT_UNVERIFIED')
            if len(raw)!=size or items[0].get('size')!=size: refuse('EMAIL_ATOMIC_ATTACHMENT_UNVERIFIED')
            return {'ok':True,'name':str(part.get('name') or 'attachment')[:200],'data':encoded}
        vals=row.get('bodyValues',{}); parts=row.get('textBody') or row.get('htmlBody') or []
        chunks=[]
        for part in parts:
            value=vals.get(part.get('partId'),{})
            text=str(value.get('value',''))
            if part.get('type')=='text/html': text=''.join(g.PlainHTML(text).parts)
            chunks.append(text)
        return {'ok':True,**summary(account,row),'to':addresses(row.get('to')),'reply_to':addresses(row.get('replyTo') or row.get('from')),
                'message_id':str((row.get('messageId') or [''])[0]),'body':'\n'.join(chunks)[:250000],
                'files':[{'index':i,'name':x.get('name') or 'attachment'} for i,x in enumerate(row.get('attachments') or [])]}
    if action=='send':
        fields={k:p.get(k,'') for k in ('from_email','to','subject','body','in_reply_to','references')}
        if any(not isinstance(v,str) for v in fields.values()) or fields['from_email']!=email or not all(fields[k] for k in ('to','subject','body')) or len(fields['body'])>100000 or any(len(v)>1000 or '\r' in v or '\n' in v for k,v in fields.items() if k!='body'): raise ValueError('INVALID_COMPOSE')
        recipients=[a for _,a in getaddresses([fields['to']])]
        if not recipients or len(recipients)>20 or any(not re.fullmatch(r'[^\s@<>]+@[^\s@<>]+',a) for a in recipients): raise ValueError('INVALID_MAIL_ADDRESS')
        _,identity=at.inbox(); boxes=mailbox_roles(at)
        if not boxes.get('sent'): refuse('EMAIL_ATOMIC_SENT_MAILBOX_UNVERIFIED')
        draft={'mailboxIds':{boxes['sent']:True},'from':[{'email':email}],'to':[{'email':a} for a in recipients], 'subject':fields['subject'], 'textBody':[{'partId':'b','type':'text/plain'}],'bodyValues':{'b':{'value':fields['body']}},'keywords':{'$draft':True,'$seen':True}}
        if fields['in_reply_to']: draft['inReplyTo']=[fields['in_reply_to'].strip('<>')]
        if fields['references']: draft['references']=[x.strip('<>') for x in fields['references'].split()]
        rows=at.jmap([['Email/set',{'accountId':'$ACCOUNT_ID','create':{'d':draft}},'e'],['EmailSubmission/set',{'accountId':'$ACCOUNT_ID','create':{'s':{'emailId':'#d',**({'identityId':identity} if identity else {}),'envelope':{'mailFrom':{'email':email},'rcptTo':[{'email':a} for a in recipients]}}},'onSuccessUpdateEmail':{'#s':{'keywords/$draft':None,'keywords/$sent':True}}},'s']],submission=True)
        if 'd' not in (at.response(rows,'e','Email/set').get('created') or {}) or 's' not in (at.response(rows,'s','EmailSubmission/set').get('created') or {}): refuse('EMAIL_ATOMIC_SUBMISSION_UNVERIFIED')
        return {'ok':True,'state':'submitted_unverified'}
    raise ValueError('INVALID_EMAIL_ACTION')


def date_key(row):
    value=row.get('date','')
    try: dt=datetime.fromisoformat(value.replace('Z','+00:00'))
    except (ValueError,AttributeError):
        try: dt=parsedate_to_datetime(value)
        except (ValueError,TypeError,OverflowError): return 0
    try: return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()
    except (AttributeError,ValueError,OverflowError,OSError): return 0


def operation(root,payload):
    action=payload.get('action')
    if action in ('create-account','provision-status'):
        if action=='create-account' and payload.get('agent_mailbox_consent') is not True: raise ValueError('EMAIL_AGENT_MAILBOX_CONSENT_REQUIRED')
        return public_job(root,payload.get('provider'),payload.get('username',''),start=action=='create-account')
    if g.local_store_mode(root):
        if any(str(payload.get(k,'')).startswith(PREFIX) for k in ('account','account_id','id')):
            refuse('EMAIL_ATOMIC_MIGRATED_REFRESH')
        return g.operation(root,payload,local_only=True)
    if action=='folder-mutation':
        refuse('EMAIL_FOLDER_MUTATION_REQUIRES_GOFER_LOCAL_STORE')
    if action=='send' and payload.get('attachments'):
        refuse('EMAIL_ATTACHMENT_REQUIRES_GOFER_LOCAL_STORE')
    atomic=atomic_inventory(root)
    if action=='status':
        result=g.operation(root,payload); result['senders']={**result['senders'],**atomic}; return result
    account=payload.get('account_id' if action=='send' else 'account','')
    if action in ('detail','attachment','flag') and str(payload.get('id','')).startswith(PREFIX): account,_=split_id(payload['id'])
    if isinstance(account,str) and account.startswith(PREFIX):
        result=atomic_operation(root,account,payload)
        if action=='list':
            result['senders']=atomic
            result['observed_sources']=['atomic']
            result['accounts']=sorted(result['senders'])
        return result
    if action=='list' and not account and atomic:
        offset=payload.get('offset',0)
        if type(offset) is not int or offset<0: raise ValueError('INVALID_MAIL_QUERY')
        # Bound the merged window, rather than misleadingly claim a complete
        # unified result when a provider has more than the bounded scan.
        merged=[]; total=0; available=0; truncated=False; senders={}
        limit=min(MAX_UNIFIED,offset+g.PAGE_SIZE)
        for aid in ['',*atomic]:
            for start in range(0,limit,g.PAGE_SIZE):
                q={**payload,'account':aid,'offset':start}
                r=atomic_operation(root,aid,q) if aid else g.operation(root,q)
                if start==0:
                    total+=r['total']; available+=min(MAX_UNIFIED,r['available']); truncated|=bool(r['truncated'] or r['available']>MAX_UNIFIED)
                if not aid: senders=r['senders']
                merged.extend(r['messages'])
                if start+g.PAGE_SIZE>=r['available']: break
        merged.sort(key=date_key,reverse=True)
        truncated |= available>MAX_UNIFIED
        if offset>=MAX_UNIFIED: merged=[]
        return {'ok':True,'messages':merged[offset:offset+g.PAGE_SIZE],'total':total,'available':min(MAX_UNIFIED,available),'offset':offset,'page_size':g.PAGE_SIZE,'truncated':truncated,'senders':{**senders,**atomic},'accounts':sorted({**senders,**atomic})}
    result=g.operation(root,payload)
    if 'senders' in result:
        result['senders']={**result['senders'],**atomic}
        if 'accounts' in result: result['accounts']=sorted(result['senders'])
    return result


if __name__=='__main__':
    if len(sys.argv)!=4 or sys.argv[1]!='--worker': raise SystemExit(2)
    worker(Path.cwd(),sys.argv[2],sys.argv[3])
