"""Read-only diagnosis of autonomous Gofer JMAP synchronization after delivery.

Never sends, forces sync, changes cursors, prefetches or renews sessions.
Provider probes may mint a temporary capability from an existing valid session.
"""
from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import time
from main_computer import gofer_service as g, mcel_email_gofer_atomic as migration
from tools.mcel_email_gofer_functional import migrated_pair, safe_error
from tools.mcel_email_gofer_migrate import require_blob_image
from tools.mcel_email_gofer_delivery_diagnostic import validate_report, local_scan, capture

PREFIX='MCEL_EMAIL_SYNC_DIAGNOSTIC'


def say(name, value):
    print(PREFIX,name,json.dumps(value,sort_keys=True),flush=True)


def summarize_logs(raw, accounts, *, show_native_errors=False):
    categories=Counter(); scoped={label:Counter() for label in accounts}; previews=0; count=0
    hydration={label:Counter() for label in accounts}
    personal={label:Counter() for label in accounts}
    patterns={label:re.compile(r'(?<![\w-])'+re.escape(aid)+r'(?![\w-])') for label,aid in accounts.items()}
    for line in raw.splitlines():
        low=line.lower()
        if 'jmap atomic personal receive ' in low:
            event=re.search(r'\b(?:policy|cycle)=([a-z-]+)\b',low)
            if event:
                for label,pat in patterns.items():
                    if pat.search(line):personal[label][event[1]]+=1
            continue
        if 'jmap atomic hydration ' in low:
            summary=re.search(r'\battempted=(\d+) persisted=(\d+) deferred=(\d+)\b',line)
            if summary:
                for label,pat in patterns.items():
                    if pat.search(line):
                        hydration[label].update(dict(zip(('attempted','persisted','deferred'),map(int,summary.groups()))))
                continue
        if not any(k in low for k in ('jmap','atomic mail authentication','sync account','sync failed','sync error')):continue
        if not re.search(r'fail|error|refus|timeout|deadline|forbidden|unknownmethod|unavailable|cannotcalculatechanges|401|403|404',low):continue
        cats=[]
        for name,pat in [('MAILBOX_CHANGES',r'mailbox/changes|mailbox changes'),('EMAIL_CHANGES',r'email/changes|email changes'),('FORBIDDEN_METHOD',r'forbiddenmethod|not supported by this proxy'),('UNKNOWN_METHOD',r'unknownmethod'),('CURSOR',r'cannotcalculatechanges'),('AUTHENTICATION',r'authentication unavailable|unauthori[sz]ed|\b40[13]\b'),('TIMEOUT',r'timeout|deadline exceeded'),('EVENT_SOURCE',r'eventsource|event.source|push'),('BODY',r'blob|get body|fetch body|download|hydration'),('HTTP_404',r'\b404\b'),('MAILBOX',r'mailbox'),('SESSION',r'jmap session'),('TRANSPORT',r'connection|transport|tls|no such host')]:
            if re.search(pat,low):cats.append(name)
        if not cats:cats=['OTHER']
        count+=1;categories.update(cats)
        matches=[label for label,pat in patterns.items() if pat.search(line)]
        for label in matches:scoped[label].update(cats)
        if show_native_errors and previews<40:
            say('NATIVE_SYNC_LOG_LOCAL_ONLY',{'scope':matches or ['unattributed'],'line':line[:1600]});previews+=1
    return {'related_lines':count,'categories':dict(categories),'account_id_text_matches_only':{k:dict(v) for k,v in scoped.items()},'native_previews':previews,'hydration_pass_totals':{k:dict(v) for k,v in hydration.items()},'personal_receive_totals':{k:dict(v) for k,v in personal.items()}}


def sync_logs(record, accounts, *, show_native_errors=False):
    try:
        p=subprocess.run(['docker','logs','--since','30m','--tail','3000',g.container_name(record)],stdin=subprocess.DEVNULL,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=20)
        if p.returncode:return {'error':'DOCKER_LOGS_UNAVAILABLE'}
    except (OSError,subprocess.SubprocessError):return {'error':'DOCKER_LOGS_UNAVAILABLE'}
    return summarize_logs(p.stdout+'\n'+p.stderr,accounts,show_native_errors=show_native_errors)


def protocol_probe(record, entry, address):
    script=Path(__file__).with_name('mcel_email_gofer_delivery_probe.js').read_text(encoding='utf-8')
    script+='\nmodule.exports.probe(JSON.parse(require("node:fs").readFileSync(0,"utf8"))).then(r=>console.log(JSON.stringify(r))).catch(()=>console.log(JSON.stringify({error:"PROBE_FAILED"})));'
    try:
        p=subprocess.run(['docker','exec','-i',g.container_name(record),'node','-e',script],input=json.dumps({'slot':entry['slot'],'expected':address,'syncOnly':True}),capture_output=True,text=True,encoding='utf-8',timeout=90)
        if p.returncode:return {'error':'PROBE_PROCESS_FAILED'}
        obj=json.loads(p.stdout)
        if not isinstance(obj,dict):return {'error':'PROBE_INVALID'}
        return obj
    except subprocess.TimeoutExpired:return {'error':'PROBE_TIMEOUT'}
    except (OSError,ValueError):return {'error':'PROBE_FAILED'}


def hydration_witness(result):
    local=result.get('recipient-local-inbox',{})
    logs=result.get('sync-logs',{})
    policy=logs.get('personal_receive_totals',{}).get('recipient',{})
    counts=logs.get('hydration_pass_totals',{}).get('recipient',{})
    exact=local.get('cached_exact_in_folder',0)>0 and local.get('cached_exact_in_search',0)>0
    observed=policy.get('sync-ok',0)>0 and counts.get('persisted',0)>0
    return {'status':'VERIFIED' if exact and observed else 'INCOMPLETE',
            'local_exact_original':exact,'personal_cycle_observed':policy.get('sync-ok',0)>0,
            'account_hydration_observed':counts.get('persisted',0)>0}


def run(root, tag, *, show_native_errors=False, local_only=False, wait_local_seconds=0):
    path=validate_report(root,tag)
    state,record=g.state(root);require_blob_image(record)
    client=g.authenticated(root,record,state)
    (a,ae,ar),(b,be,br)=migrated_pair(migration.load(migration.journal_path(root)),client.sending_accounts())
    result={}
    if show_native_errors:print(PREFIX,'WARNING native logs may contain private data; review locally before sharing',flush=True)
    # Capture native logs before the remote probes, which are observational.
    deadline=time.monotonic()+wait_local_seconds
    while True:
        result['sync-logs']=capture(lambda:sync_logs(record,{'sender':a,'recipient':b},show_native_errors=show_native_errors));say('sync-logs',result['sync-logs'])
        result['recipient-local-inbox']=capture(lambda:local_scan(client,b,'inbox',tag,ae,be));say('recipient-local-inbox',result['recipient-local-inbox'])
        witness=result['recipient-local-inbox']
        if hydration_witness(result)['status']=='VERIFIED' or time.monotonic()>=deadline or 'error' in witness:break
        time.sleep(min(15,max(0,deadline-time.monotonic())))
    for label,address,entry in ([] if local_only else [('recipient',be,br),('sender',ae,ar)]):
        print(PREFIX,label+'-incremental-protocol BEGIN',flush=True)
        result[label+'-incremental-protocol']=capture(lambda:protocol_probe(record,entry,address));say(label+'-incremental-protocol',result[label+'-incremental-protocol'])
    result['hydration-witness']=hydration_witness(result);say('hydration-witness',result['hydration-witness'])
    out=path.with_name('sync-diagnostic.json');out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print('REPORT',out,flush=True)
    # This is diagnostic evidence, not a functional PASS.
    return 2 if any('error' in v for v in result.values()) or (wait_local_seconds and result['hydration-witness']['status']!='VERIFIED') else 0


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run-id',required=True);p.add_argument('--show-native-errors',action='store_true');p.add_argument('--local-only',action='store_true');p.add_argument('--wait-local-seconds',type=int,default=0);a=p.parse_args()
    if not 0<=a.wait_local_seconds<=600 or (a.wait_local_seconds and not a.local_only):p.error('--wait-local-seconds requires --local-only and 0..600 seconds')
    try:return run(Path.cwd().resolve(),a.run_id,show_native_errors=a.show_native_errors,local_only=a.local_only,wait_local_seconds=a.wait_local_seconds)
    except Exception as exc:say('BLOCKED',{'error':safe_error(exc)});return 2


if __name__=='__main__':raise SystemExit(main())
