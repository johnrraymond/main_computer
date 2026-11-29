"""Native Gofer JMAP enrollment; stores credentials and migration proof, never mail."""
from __future__ import annotations
import json
import hashlib
import secrets
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import quote
from main_computer import gofer_service as g
from main_computer import mcel_email_public_accounts as public
from main_computer.auth_bootstrap import _private_folder, _protect, _replace_private, _load_json
from tools.mcel_email_public_smoke import Atomic, CORE, MAIL

SESSION_URL = 'https://api.atomicmail.ai/.well-known/jmap'
PREFIX = 'mc-atomic-jmap-v1:'


def journal_path(root):
    return g.private_state(root).parent / 'atomic-migration.json'


def load(path):
    if not path.exists(): return {'schema': 1, 'accounts': {}}
    _protect(path, directory=False)
    row = _load_json(path)
    if row.get('schema') != 1 or not isinstance(row.get('accounts'), dict):
        raise g.GoferError('GOFER_ATOMIC_JOURNAL_INVALID')
    return row


def save(path, value):
    _replace_private(path, json.dumps(value).encode())


def copy_secret(record, slot, name, data):
    if not re.fullmatch(r'[a-f0-9]{64}', slot) or name not in ('credentials.json','session.jwt','capability.jwt','probe.json'):
        raise ValueError('INVALID_ATOMIC_CREDENTIAL_SLOT')
    # Secrets via stdin only; no shell interpolation, Docker command arguments,
    # environment variables, or terminal output contain credentials.
    proc = subprocess.run(['docker','exec','-i',g.container_name(record),'sh','-c',
        'umask 077; mkdir -p "$1" && chmod 700 "$1" && cat > "$1/$2.tmp" && mv "$1/$2.tmp" "$1/$2"',
        'sh','/data/mc-atomic-auth/'+slot,name], input=data, capture_output=True, timeout=30)
    if proc.returncode: raise g.GoferError('GOFER_ATOMIC_CREDENTIAL_IMPORT_FAILED')


def message_ids(at, folder):
    filt = {} if folder == 'all' else {'inMailbox': at.inbox()[0]}
    calls = [['Email/query',{'accountId':'$ACCOUNT_ID','filter':filt,'sort':[{'property':'receivedAt','isAscending':False}], 'limit':20,'calculateTotal':True},'q'],
             ['Email/get',{'accountId':'$ACCOUNT_ID','#ids':{'resultOf':'q','name':'Email/query','path':'/ids'},'properties':['id','messageId']},'g']]
    rows = at.jmap(calls)
    q = at.response(rows,'q','Email/query'); items = at.response(rows,'g','Email/get')['list']
    if len(items) != len(q['ids']) or set(x['id'] for x in items) != set(q['ids']):
        raise g.GoferError('GOFER_ATOMIC_REMOTE_SAMPLE_INCOMPLETE')
    mids = [normalize(x['messageId'][0]) for x in items if len(x.get('messageId') or []) == 1]
    if len(mids) != len(items) or len(set(mids)) != len(mids) or any(not mid for mid in mids):
        raise g.GoferError('GOFER_ATOMIC_REMOTE_SAMPLE_UNVERIFIED')
    return mids


def normalize(mid):
    return str(mid or '').strip().strip('<>')


def digest(mid):
    return hashlib.sha256(mid.encode()).hexdigest()

def local_sample(client, account, folder, expected, *, hashed=False):
    rows, _, _ = client.ids(folder, '', account)
    if not expected: return not rows
    seen = set()
    for row in rows[:100]:
        if str(row['account']) != account: raise g.GoferError('GOFER_ATOMIC_LOCAL_ACCOUNT_MISMATCH')
        try: msg = client.message(row['id'],local_only=True)
        except g.GoferError as exc:
            if str(exc)=='GOFER_LOCAL_SOURCE_CONTRACT_UNVERIFIED': raise
            continue
        except (OSError,ValueError): continue
        mid=normalize(msg.get('Message-ID'))
        seen.add(digest(mid) if hashed else mid)
        if set(expected) <= seen: return True
    return False


def prefetch_missing(client, account, samples, attempts, deadline):
    """Populate Gofer's own raw/body storage; do not download/export to MC."""
    stats={}
    missing=set()
    for folder, expected in samples.items():
        rows, total, truncated=client.ids(folder,'',account)
        found=set(); cached=0
        for row in rows[:100]:
            if str(row['account'])!=account:
                raise g.GoferError('GOFER_ATOMIC_LOCAL_ACCOUNT_MISMATCH')
            mid=g.message_id(row['id'])
            try:
                msg=client.message(mid,local_only=True)
                cached+=1; found.add(normalize(msg.get('Message-ID')))
            except g.GoferError as exc:
                if str(exc)=='GOFER_LOCAL_SOURCE_CONTRACT_UNVERIFIED': raise
                missing.add(mid)
            except (OSError,ValueError):
                missing.add(mid)
        stats[folder]={'remote_sample':len(expected),'local_rows':len(rows),'local_total':total,
                       'truncated':bool(truncated),'local_originals':cached,'matched':len(set(expected)&found)}
    # Each message appears only once per pass, across all and inbox.
    # Native prefetch is background-priority and stores via Gofer, not export.
    statuses={}
    if missing:
        client.page('/')
    for mid in sorted(missing):
        now=time.monotonic()
        if now>=deadline: break
        if now-attempts.get(mid,-1e9)<20: continue
        attempts[mid]=now
        try:
            code,_,_=client.call('/api/messages/'+mid+'/prefetch-body','POST',form={},page='/',
                                  timeout=max(1,min(40,deadline-now)))
            label='http_'+str(code)
        except (OSError,ValueError,g.GoferError) as exc:
            label=type(exc).__name__
        statuses[label]=statuses.get(label,0)+1
    return stats,statuses


def report_sync_signals(record):
    # Docker output may contain addresses or remote response content. Emit only
    # aggregate categories, never the raw log or arbitrary exception text.
    try:
        p=subprocess.run(['docker','logs','--since','15m','--tail','500',g.container_name(record)],
                         stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=15)
        if p.returncode: return {'docker_logs_unavailable':1}
    except (OSError,subprocess.SubprocessError): return {'docker_logs_unavailable':1}
    counts={}
    for line in (p.stdout+'\n'+p.stderr).splitlines():
        lower=line.lower()
        if 'jmap' not in lower and 'atomic mail authentication' not in lower: continue
        for kind, pattern in (
            ('authentication',r'http 40[13]|unauthori[sz]ed|authentication unavailable'),
            ('protocol',r'unknownmethod|invalidarguments|invalidresultreference|cannotcalculatechanges|method error|decode'),
            ('transport',r'timeout|deadline exceeded|connection refused|tls|no such host'),
            ('body_download',r'blob|fetch body|download'),
            ('sync_error',r'failed|error|refused')):
            if re.search(pattern,lower): counts[kind]=counts.get(kind,0)+1
    return counts


def enroll_owned(root, username, *, require_existing_messages=True, timeout=300):
    """Enrollment is journaled; ambiguous remote writes are never retried."""
    root=Path(root).resolve()
    folder=public.slot(root,'atomicmail',username)
    jpath=journal_path(root)
    with g._auth_lock(_private_folder(jpath.parent/'atomic-migration-lock')/'lock'):
        journal=load(jpath); accounts=journal['accounts']
        entry=accounts.setdefault(username, {'slot':secrets.token_hex(32),'phase':'new'})
        path, record=g.state(root)
        if g.configured_image(record)==g.IMAGE: raise g.GoferError('GOFER_ATOMIC_IMAGE_REQUIRED')
        g.inspect(record,require_running=True)
        client=g.authenticated(root,record,path)
        address=username+'@atomicmail.ai'
        if entry['phase']=='attempted': raise g.GoferError('GOFER_ATOMIC_ENROLLMENT_UNCERTAIN_NO_RETRY')
        if entry['phase']=='verified':
            if client.sending_accounts().get(entry['account'],{}).get('email')!=address:
                raise g.GoferError('GOFER_ATOMIC_LOCAL_ACCOUNT_MISMATCH')
            return entry['account']
        at=Atomic(folder/'credentials',username,'on-demand')
        with g._auth_lock(_private_folder(folder/'mail-lock')/'lock'):
            if at.existing()!=address: raise g.GoferError('GOFER_ATOMIC_ADDRESS_UNVERIFIED')
            samples={name:message_ids(at,name) for name in ('all','inbox')}
            if require_existing_messages and not samples['all']:
                raise g.GoferError('GOFER_ATOMIC_EMPTY_REMOTE_PROOF_REQUIRED')
            if entry['phase']=='new':
                if any(v['email'].casefold()==address.casefold() for v in client.sending_accounts().values()):
                    raise g.GoferError('GOFER_ATOMIC_ACCOUNT_ALREADY_EXISTS_NO_ADOPTION')
                save(jpath,journal)
                for filename in ('credentials.json','session.jwt','capability.jwt'):
                    f=at.directory/filename
                    if not f.exists():
                        if filename=='credentials.json': raise g.GoferError('GOFER_ATOMIC_CREDENTIAL_MISSING')
                        continue
                    _protect(f,directory=False)
                    raw=f.read_bytes()
                    if not 0<len(raw)<=65536: raise g.GoferError('GOFER_ATOMIC_CREDENTIAL_INVALID')
                    copy_secret(record,entry['slot'],filename,raw)
                probe={'using':[CORE,MAIL],'methodCalls':[['Mailbox/get',{'accountId':'$ACCOUNT_ID','properties':['id']},'probe']]}
                copy_secret(record,entry['slot'],'probe.json',json.dumps(probe).encode())
                fields={'provider':'jmap','email_address':address,'display_name':address,'username':address,
                        'password':PREFIX+entry['slot'],'auth_method':'plain','jmap_session_url':SESSION_URL,'proxy':''}
                def before_write():
                    entry['phase']='attempted'; save(jpath,journal)
                result=g.enroll_fields(client,fields,before_write=before_write)
                entry.update(phase='enrolled',account=result['account']); save(jpath,journal)
        aid=entry['account']
        if client.sending_accounts().get(aid,{}).get('email')!=address:
            raise g.GoferError('GOFER_ATOMIC_LOCAL_ACCOUNT_MISMATCH')
        # One background sync request per migration attempt, not per mailbox click.
        code,_,_=client.post('/api/mail/sync/accounts/'+quote(aid,safe=''),{},page='/')
        if not 200<=code<300: raise g.GoferError('GOFER_ATOMIC_ACCOUNT_SYNC_REFUSED')
        print('MC_GOFER_ATOMIC sync requested',flush=True)
        deadline=time.monotonic()+timeout
        attempts={}; last=None; last_print=0
        while True:
            stats,statuses=prefetch_missing(client,aid,samples,attempts,deadline)
            now=time.monotonic()
            if stats!=last or statuses or now-last_print>=20:
                print('MC_GOFER_ATOMIC local progress '+json.dumps({'folders':stats,'prefetch':statuses},sort_keys=True),flush=True)
                last=stats; last_print=now
            if all(local_sample(client,aid,f,expected) for f,expected in samples.items()):
                entry.update(phase='verified',sample_hashes={f:[digest(mid) for mid in v] for f,v in samples.items()})
                save(jpath,journal)
                return aid
            if now>=deadline:
                print('MC_GOFER_ATOMIC sync diagnostics '+json.dumps(report_sync_signals(record),sort_keys=True),flush=True)
                if not stats['all']['local_rows'] and samples['all']:
                    raise g.GoferError('GOFER_ATOMIC_HEADERS_NOT_SYNCED')
                if stats['all']['local_originals']<stats['all']['local_rows']:
                    raise g.GoferError('GOFER_ATOMIC_ORIGINALS_NOT_CACHED')
                raise g.GoferError('GOFER_ATOMIC_MESSAGE_IDENTITY_OR_FOLDER_MISMATCH')
            time.sleep(min(5,max(0,deadline-time.monotonic())))
