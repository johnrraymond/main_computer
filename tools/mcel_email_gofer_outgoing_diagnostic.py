"""Read-only diagnosis of the native outgoing queue for an existing test send.

Never send, retry, cancel, synchronize, hydrate or renew provider credentials.
Reports contain only closed categories and metadata. Optional native errors
are displayed locally on the console, never written to the report.
"""
from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import quote
from main_computer import gofer_service as g, mcel_email_gofer_atomic as migration
from tools.mcel_email_gofer_migrate import require_blob_image
from tools.mcel_email_gofer_functional import migrated_pair, safe_error
from tools.mcel_email_gofer_delivery_diagnostic import diagnostic_target, local_scan, report_error

PREFIX = 'MCEL_EMAIL_OUTGOING_DIAGNOSTIC'
ERROR_FIELDS = ('last_error','error','error_text','lastError','sent_copy_last_error')
STATES = {'pending','queued','sending','sent','failed','ambiguous','retrying','scheduled','cancelled','canceled','blocked','delivered','completed','sent_copy_pending','sent_copy_copying','sent_copy_failed','sent_copy_ambiguous'}


def say(label, value):
    print(PREFIX, label, json.dumps(value, sort_keys=True), flush=True)


def error_categories(value):
    if not isinstance(value,str) or not value.strip(): return []
    s=value.lower()
    categories=[]
    for name, pattern in (
        ('AUTHENTICATION',r'\b(?:401|403)\b|unauthori[sz]ed|authentication|expired|invalid token|credential'),
        ('HTTP_404',r'\b404\b|not found'),
        ('HTTP_429',r'\b429\b|rate.limit'),
        ('HTTP_5XX',r'\b50[0-9]\b|server unavailable'),
        ('UPLOAD',r'upload|blob/set|blob/upload'),
        ('IMPORT',r'email/import|\bimport\b'),
        ('CREATE',r'email/set|jmap: create|atomic structured message'),
        ('SUBMISSION',r'emailsubmission|\bsubmission\b'),
        ('IDENTITY',r'identity|mailfrom|rcptto|does not let this account send as'),
        ('MAILBOX',r'mailbox|drafts folder|sent folder'),
        ('PROTOCOL',r'unknownmethod|invalidarguments|invalidresultreference|method error|decode|notcreated|unsupported'),
        ('TRANSPORT',r'timeout|deadline exceeded|connection|tls|no such host|network|eof'),
    ):
        if re.search(pattern,s): categories.append(name)
    return categories or ['OTHER_ERROR']


def status(row):
    v=row.get('status',row.get('state'))
    return v if isinstance(v,str) and v in STATES else 'unknown'


def summary(row):
    count=row.get('attempt_count',row.get('attempts'))
    return {'state':status(row),'attempts':count if type(count) is int and count>=0 else None,
            'error_categories':sorted(set(x for k in ERROR_FIELDS for x in error_categories(row.get(k)))),
            'next_retry_scheduled':bool(row.get('next_attempt_at') or row.get('next_retry_at'))}


def active_rows(value):
    # The native endpoint is versioned with Gofer, not Main Computer. Accept
    # an array or a named array envelope; never guess at arbitrary nested data.
    if isinstance(value,list): rows=value
    elif isinstance(value,dict):
        arrays=[value[k] for k in ('sends','outgoing_sends','items','active','jobs','outgoing','operations') if isinstance(value.get(k),list)]
        if len(arrays)!=1: raise ValueError('OUTGOING_LIST_CONTRACT_UNRECOGNIZED')
        rows=arrays[0]
    else: raise ValueError('OUTGOING_LIST_CONTRACT_UNRECOGNIZED')
    if not all(isinstance(row,dict) for row in rows): raise ValueError('OUTGOING_LIST_CONTRACT_UNRECOGNIZED')
    return rows


def account_id(row):
    a=row.get('account_id',row.get('accountId'))
    return str(a) if isinstance(a,(str,int)) and not isinstance(a,bool) else None


def send_id(row):
    v=row.get('id',row.get('send_id'))
    return v if isinstance(v,str) and re.fullmatch(r'[a-zA-Z0-9_-]{1,128}',v) else None


def exact_subject(row,subject):
    return row.get('subject')==subject


def native_error_preview(row, label, enabled):
    # Opt-in, console only. Native text may contain private information;
    # JSON encoding escapes terminal control characters. Do not dump payloads.
    if not enabled: return
    errors={k:row[k][:1600] for k in ERROR_FIELDS
            if isinstance(row.get(k),str) and row[k].strip()}
    if errors: say('NATIVE_ERROR_LOCAL_ONLY',{'job':label,'errors':errors})


def probe_queue(client, aid, subject, *, show_native_errors=False):
    rows=active_rows(client.obj('/api/outgoing-sends/active'))
    scoped=[r for r in rows if account_id(r)==aid]
    unknown=sum(account_id(r) is None for r in rows)
    exact=[r for r in scoped if exact_subject(r,subject)]
    # Native summaries need not include subjects. Inspect failed account-scoped
    # candidates separately, without claiming they represent the test send.
    candidates=[r for r in scoped if not exact_subject(r,subject)
                and status(r) in ('failed','ambiguous','sent_copy_failed','sent_copy_ambiguous')]
    reports=[]; candidate_reports=[]; ids=[]; candidate_ids=[]
    for group, target, target_ids, prefix in ((exact,reports,ids,'exact'),
                                             (candidates,candidate_reports,candidate_ids,'candidate')):
        for i,row in enumerate(group[:20],1):
            label=f'{prefix}-{i}'
            item=summary(row); item['job_label']=label
            identifier=send_id(row)
            native_error_preview(row,label+'-summary',show_native_errors)
            if identifier:
                target_ids.append(identifier)
                try:
                    detail=client.obj('/api/outgoing-sends/'+quote(identifier,safe=''))
                    if not isinstance(detail,dict): raise ValueError('OUTGOING_DETAIL_CONTRACT_UNRECOGNIZED')
                    for key in ('send','outgoing_send'):
                        if isinstance(detail.get(key),dict): detail=detail[key]; break
                    if (send_id(detail) not in (None,identifier) or account_id(detail) not in (None,aid)):
                        raise ValueError('OUTGOING_DETAIL_BINDING_MISMATCH')
                    item['detail']=summary(detail)
                    native_error_preview(detail,label+'-detail',show_native_errors)
                    if 'subject' in detail:
                        item['detail_subject_matches_test']=exact_subject(detail,subject)
                except Exception as exc: item['detail_error']=diagnostic_error(exc)
            else: item['detail_error']='OUTGOING_JOB_ID_UNAVAILABLE'
            target.append(item)
    return ({'active_total':len(rows),'sender_active':len(scoped),'unscoped_rows':unknown,
             'sender_states':dict(Counter(status(r) for r in scoped)),
             'sender_error_categories':dict(Counter(x for r in scoped for x in summary(r)['error_categories'])),
             'sender_rows_with_subject':sum(isinstance(r.get('subject'),str) for r in scoped),
             'exact_account_subject_matches':len(exact),'exact_jobs':reports,'exact_jobs_truncated':len(exact)>20,
             'failed_sender_candidates':candidate_reports,'failed_sender_candidates_truncated':len(candidates)>20},ids,candidate_ids)


def operations(client, aid):
    value=client.obj('/api/mail-operations')
    if not isinstance(value,dict) or not isinstance(value.get('operations'),list): raise ValueError('MAIL_OPERATIONS_CONTRACT_UNRECOGNIZED')
    rows=value['operations']
    if not all(isinstance(r,dict) for r in rows): raise ValueError('MAIL_OPERATIONS_CONTRACT_UNRECOGNIZED')
    scoped=[r for r in rows if account_id(r)==aid]
    return {'sender_operations':len(scoped),'sender_states':dict(Counter(status(r) for r in scoped)),
            'sender_error_categories':dict(Counter(x for r in scoped for x in summary(r)['error_categories'])),
            'sent_copy_operations':sum(r.get('type')=='sent_copy' or r.get('operation')=='sent_copy' for r in scoped),
            'scope':'account-wide, not attributed to the test message'}


def log_summary(record, ids, candidate_ids=(), *, show_native_errors=False):
    try:
        p=subprocess.run(['docker','logs','--since','24h','--tail','3000',g.container_name(record)],stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=20)
        if p.returncode: return {'error':'DOCKER_LOGS_UNAVAILABLE'}
    except (OSError,subprocess.SubprocessError): return {'error':'DOCKER_LOGS_UNAVAILABLE'}
    all_counts=Counter(); exact_counts=Counter(); candidate_counts=Counter(); all_lines=0; exact_lines=0; candidate_lines=0; previews=0
    patterns=[re.compile(r'(?<![\w-])'+re.escape(v)+r'(?![\w-])') for v in ids]
    candidate_patterns=[re.compile(r'(?<![\w-])'+re.escape(v)+r'(?![\w-])') for v in candidate_ids]
    for line in (p.stdout+'\n'+p.stderr).splitlines():
        lower=line.lower()
        exact_match=any(r.search(line) for r in patterns)
        candidate_match=any(r.search(line) for r in candidate_patterns)
        if not (exact_match or candidate_match or 'outgoing-send' in lower or 'outgoing send' in lower or 'jmap' in lower): continue
        # Log text may include addresses, message text, bearer tokens and IDs.
        # Return only allowlisted categories; never return original lines.
        cats=error_categories(line) if re.search(r'fail|error|refus|retry|timeout|deadline|ambiguous|\b40[1349]\b|\b50[0-9]\b',lower) else []
        if not cats: continue
        all_lines+=1;all_counts.update(cats)
        if exact_match: exact_lines+=1;exact_counts.update(cats)
        if candidate_match: candidate_lines+=1;candidate_counts.update(cats)
        if show_native_errors and (exact_match or candidate_match) and previews<20:
            say('NATIVE_LOG_LOCAL_ONLY',{'scope':'exact' if exact_match else 'sender-candidate','line':line[:1600]})
            previews+=1
    return {'related_error_lines':all_lines,'all_account_categories':dict(all_counts),
            'exact_job_error_lines':exact_lines,'exact_job_categories':dict(exact_counts),
            'candidate_job_error_lines':candidate_lines,'candidate_job_categories':dict(candidate_counts),
            'bounded_log_window':'24h / last 3000 lines'}


def diagnostic_error(exc):
    # Only our own closed codes may escape a ValueError; never echo native
    # JSON parsing errors or values from a mail server.
    if isinstance(exc,ValueError) and str(exc) in {
        'OUTGOING_LIST_CONTRACT_UNRECOGNIZED','OUTGOING_DETAIL_CONTRACT_UNRECOGNIZED',
        'OUTGOING_DETAIL_BINDING_MISMATCH','MAIL_OPERATIONS_CONTRACT_UNRECOGNIZED'}:
        return str(exc)
    return safe_error(exc)


def capture(fn):
    try:return fn()
    except Exception as exc:return {'error':diagnostic_error(exc)}


def run(root,tag,*,show_native_errors=False):
    path,subject=diagnostic_target(root,tag)
    state,record=g.state(root); require_blob_image(record)
    client=g.authenticated(root,record,state)
    (aid,ae,_),(_,be,_)=migrated_pair(migration.load(migration.journal_path(root)),client.sending_accounts())
    result={};ids=[];candidate_ids=[]
    if show_native_errors: print(PREFIX,'WARNING native errors may contain private data; review locally before sharing',flush=True)
    try: result['outgoing-queue'],ids,candidate_ids=probe_queue(client,aid,subject,show_native_errors=show_native_errors)
    except Exception as exc: result['outgoing-queue']={'error':diagnostic_error(exc)}
    say('outgoing-queue',result['outgoing-queue'])
    result['sender-drafts']=capture(lambda:local_scan(client,aid,'drafts',tag,ae,be,subject=subject));say('sender-drafts',result['sender-drafts'])
    result['mail-operations']=capture(lambda:operations(client,aid));say('mail-operations',result['mail-operations'])
    result['outgoing-logs']=capture(lambda:log_summary(record,ids,candidate_ids,show_native_errors=show_native_errors));say('outgoing-logs',result['outgoing-logs'])
    out=path.with_name('outgoing-diagnostic.json');out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print('REPORT',out,flush=True)
    return 2 if any('error' in v for v in result.values()) else 0


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run-id',required=True);p.add_argument('--show-native-errors',action='store_true',help='Print bounded native errors and correlated log lines locally; may contain private data');a=p.parse_args()
    try:return run(Path.cwd().resolve(),a.run_id,show_native_errors=a.show_native_errors)
    except Exception as exc:say('BLOCKED',{'error':report_error(exc)});return 2

if __name__=='__main__':raise SystemExit(main())
