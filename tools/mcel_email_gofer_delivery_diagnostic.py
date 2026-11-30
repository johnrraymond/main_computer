"""Diagnose a previously acknowledged core or attachment submission without resending.

Reads Gofer's local inventory and existing provider JMAP accounts. Does not
request synchronization, prefetch, or enrollment. A fresh capability may be
minted from a valid existing session. With explicit authorization, an isolated
existing-account renewal probe may recover a remote witness; production files
are not changed.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlencode

from main_computer import gofer_service as g, mcel_email_gofer_atomic as migration
from tools.mcel_email_gofer_functional import migrated_pair, safe_error
from tools.mcel_email_gofer_migrate import require_blob_image, renew_blob_token

PREFIX = 'MCEL_EMAIL_DELIVERY_DIAGNOSTIC'


def say(label, value):
    print(PREFIX, label, json.dumps(value, sort_keys=True), flush=True)


def validate_report(root, run_id, *, allow_attachments=False):
    if not re.fullmatch('[a-f0-9]{24}',run_id): raise ValueError('INVALID_RUN_ID')
    path=root/'runtime'/'reports'/'mcel_email_gofer_functional'/run_id/'report.json'
    data=json.loads(path.read_text(encoding='utf-8'))
    if (not isinstance(data,dict) or data.get('schema')!='mcel.email.gofer-functional.v1' or data.get('run_id')!=run_id or
        not isinstance(data.get('mutations'),dict)):
        raise ValueError('INVALID_FUNCTIONAL_REPORT')
    suite=data.get('suite')
    if allow_attachments and suite=='attachments':
        if data['mutations'].get('attachments')!='UI_ACKNOWLEDGED':
            raise ValueError('ACKNOWLEDGED_ATTACHMENT_RUN_REQUIRED')
    elif suite not in ('core','all') or data['mutations'].get('forward')!='UI_ACKNOWLEDGED':
        raise ValueError('ACKNOWLEDGED_CORE_RUN_REQUIRED')
    return path


def diagnostic_target(root, tag):
    path=validate_report(root,tag,allow_attachments=True)
    data=json.loads(path.read_text(encoding='utf-8'))
    subject=('MCEL attachment ' if data['suite']=='attachments' else 'MCEL functional ')+tag
    return path,subject


def report_error(exc):
    if isinstance(exc,ValueError) and str(exc) in {
        'INVALID_RUN_ID','INVALID_FUNCTIONAL_REPORT','ACKNOWLEDGED_ATTACHMENT_RUN_REQUIRED','ACKNOWLEDGED_CORE_RUN_REQUIRED'}:
        return str(exc)
    return safe_error(exc)


def local_scan(client, aid, folder, tag, sender, recipient, *, limit=100, subject=None):
    if subject is None: subject='MCEL functional '+tag
    # Direct native local endpoints: no implicit grouping mutation in Client.ids.
    def inventory(path):
        data=client.obj(path); rows=data['ids']; total=data['total']
        if (not isinstance(rows,list) or type(total) is not int or
            any(not isinstance(r,dict) or not str(r.get('id','')).isdigit() or not r.get('account') for r in rows)):
            raise ValueError('INVALID_LOCAL_INVENTORY')
        return {str(r['id']) for r in rows if str(r['account'])==aid}, bool(data.get('truncated') or total!=len(rows))
    try: native,truncated=inventory('/mail/folder/'+folder+'/ids')
    except g.GoferError:
        if folder!='inbox': raise
        native,truncated=inventory('/mail/folder/unified-inbox/ids')
    query,qtruncated=inventory('/mail/search/ids?'+urlencode({'scope':'account','scope_account_id':aid,'q':tag}))
    candidates=native&query
    # Inspect both search hits and unfiltered folder originals, never download.
    scanned=sorted(native|query,key=int,reverse=True)
    matches=set();uncached=0
    from email.utils import getaddresses
    def addresses(msg,header): return {email.casefold() for _,email in getaddresses([str(v) for v in msg.get_all(header,[])])}
    for mid in scanned[:limit]:
        try: msg=client.message(mid,local_only=True)
        except g.GoferError as e:
            if str(e)!='GOFER_MESSAGE_UNAVAILABLE': raise
            uncached+=1;continue
        if (str(msg.get('Subject',''))==subject and sender.casefold() in addresses(msg,'From') and recipient.casefold() in addresses(msg,'To')):
            matches.add(mid)
    return {'folder_rows':len(native),'search_rows':len(query),'folder_search_intersection':len(candidates),
            'scanned':min(len(scanned),limit),'uncached':uncached,'cached_exact_matches':len(matches),
            'cached_exact_in_folder':len(matches&native),'cached_exact_in_search':len(matches&query),
            'scan_incomplete':truncated or qtruncated or len(scanned)>limit}


def remote(record, entry, expected, sender, recipient, subject, *, token=None, identity_only=False):
    script=Path(__file__).with_name('mcel_email_gofer_delivery_probe.js').read_text(encoding='utf-8')
    script+='\nmodule.exports.probe(JSON.parse(require("node:fs").readFileSync(0,"utf8"))).then(r=>console.log(JSON.stringify(r))).catch(()=>console.log(JSON.stringify({error:"PROBE_FAILED"})));'
    # In node -e require.main is undefined; only the appended entry executes.
    try:
        p=subprocess.run(['docker','exec','-i',g.container_name(record),'node','-e',script],input=json.dumps({**({'slot':entry['slot']} if token is None else {'token':token}),'expected':expected,'sender':sender,'recipient':recipient,'subject':subject,'identityOnly':identity_only}),capture_output=True,text=True,encoding='utf-8',timeout=100)
        if p.returncode: return {'error':'REMOTE_PROBE_PROCESS_FAILED'}
        obj=json.loads(p.stdout)
        if not isinstance(obj,dict): return {'error':'REMOTE_PROBE_INVALID'}
        return obj
    except subprocess.TimeoutExpired: return {'error':'REMOTE_PROBE_TIMEOUT'}
    except (OSError,ValueError): return {'error':'REMOTE_PROBE_FAILED'}


def capture(action):
    try: return action()
    except Exception as exc: return {'error':safe_error(exc)}


def auth_blocked(report):
    if report.get('error') in {'SESSION_EXPIRED_OR_INVALID','SESSION_UNAVAILABLE','TOKEN_EXPIRED_OR_INVALID'}:
        return True
    return any(isinstance(report.get(key),dict) and report[key].get('http') in (401,403)
               for key in ('mint','session','identity','mailboxes','email_query','email_get'))


def renewed_witness(record, entry, expected, sender, recipient, subject):
    # Never write the returned capability to a report or production credential file.
    token=renew_blob_token(g.container_name(record),entry['slot'],expected)
    if not token: return {'error':'ISOLATED_SESSION_RENEWAL_NOT_VERIFIED'}
    report=remote(record,entry,expected,sender,recipient,subject,token=token)
    return {'isolated_renewal':True, **report}


def run(root,tag,*,authorize_session_probe=False):
    path,subject=diagnostic_target(root,tag)
    state,record=g.state(root); require_blob_image(record)
    client=g.authenticated(root,record,state)
    (a,ae,ar),(b,be,br)=migrated_pair(migration.load(migration.journal_path(root)),client.sending_accounts())
    result={}
    # Local observations precede any provider witness so the latter cannot
    # manufacture the earlier automatic synchronization result.
    for name,aid,folder in [('sender-local-sent',a,'sent'),('recipient-local-inbox',b,'inbox')]:
        result[name]=capture(lambda:local_scan(client,aid,folder,tag,ae,be,subject=subject));say(name,result[name])
    result['sync-diagnostics']=capture(lambda:migration.report_sync_signals(record));say('sync-diagnostics',result['sync-diagnostics'])
    for name,entry,email in [('sender-remote',ar,ae),('recipient-remote',br,be)]:
        result[name]=capture(lambda:remote(record,entry,email,ae,be,subject));say(name,result[name])
    # Preserve the original failed witness; the renewed witness is separate.
    for name,entry,email in [('sender-remote',ar,ae),('recipient-remote',br,be)]:
        if not auth_blocked(result[name]): continue
        key=name+'-renewed'
        if not authorize_session_probe:
            result[key]={'error':'ISOLATED_RENEWAL_AUTHORIZATION_REQUIRED'}
        else:
            result[key]=capture(lambda:renewed_witness(record,entry,email,ae,be,subject))
        say(key,result[key])
    out=path.with_name('delivery-diagnostic.json');out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print('REPORT',out,flush=True)
    # Diagnostic completion is not functional acceptance.
    effective=[result.get(k+'-renewed',v) if k in ('sender-remote','recipient-remote') else v
               for k,v in result.items() if not k.endswith('-renewed')]
    return 2 if any('error' in x for x in effective) else 0


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run-id',required=True);p.add_argument('--authorize-session-probe',action='store_true');a=p.parse_args()
    try:return run(Path.cwd().resolve(),a.run_id,authorize_session_probe=a.authorize_session_probe)
    except Exception as exc:say('BLOCKED',{'error':report_error(exc)});return 2

if __name__=='__main__':raise SystemExit(main())
