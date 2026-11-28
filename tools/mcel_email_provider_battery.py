"""Full provider battery. Separate provisioning, TLS, live MCEL and consumer promotion evidence.
Only documented provisioning APIs; never automate protected consumer signup forms.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import imaplib
import json
import os
from pathlib import Path
import re
import secrets
import smtplib
import ssl
from tools import mcel_email_signup_bakein as signup
from tools import mcel_email_provider_bakein as b
from main_computer import gofer_service as g
from main_computer.auth_bootstrap import _private_folder, _protect, _replace_private, _load_json

# Public TLS probes do not use credentials or send mail. These are not proof of
# account provisioning, login, delivery or free plan eligibility.
PROFILES = {k:(v[1],993,v[2],v[3],v[4]) for k,v in b.PROVIDERS.items()}
PROFILES.update(ethereal=('imap.ethereal.email',993,'smtp.ethereal.email',587,'starttls'),
                outlook=('outlook.office365.com',993,'smtp-mail.outlook.com',587,'starttls'),
                vivaldi=('imap.vivaldi.net',993,'smtp.vivaldi.net',587,'starttls'),
                disroot=('disroot.org',993,'disroot.org',587,'starttls'))
CATALOG = dict(signup.CATALOG, outlook='OAUTH_REQUIRED', vivaldi='REGISTRATION_NOT_AUTOMATION_CERTIFIED',
               disroot='REGISTRATION_NOT_AUTOMATION_CERTIFIED', greenmail='ISOLATED_ENGINE_LAB')
RUN_ID = re.compile(r'[0-9a-f]{24}\Z')


def public_probe(profile):
    ih, ip, sh, sp, mode = profile
    result={}
    ctx=ssl.create_default_context()
    try:
        with imaplib.IMAP4_SSL(ih,ip,ssl_context=ctx,timeout=8) as c:
            status,_=c.capability()
            result['imap_tls']='PASS' if status=='OK' else 'CAPABILITY_REFUSED'
    except Exception as e:
        result['imap_tls']='UNVERIFIED_'+type(e).__name__
    try:
        if mode=='tls':
            with smtplib.SMTP_SSL(sh,sp,context=ctx,timeout=8) as c:
                status,_=c.ehlo()
                result['smtp_tls']='PASS' if status==250 else 'EHLO_REFUSED'
        else:
            with smtplib.SMTP(sh,sp,timeout=8) as c:
                status,_=c.ehlo()
                if status!=250 or not c.has_extn('starttls'):
                    result['smtp_tls']='STARTTLS_UNAVAILABLE'
                else:
                    c.starttls(context=ctx); status,_=c.ehlo()
                    result['smtp_tls']='PASS' if status==250 else 'EHLO_REFUSED'
    except Exception as e:
        result['smtp_tls']='UNVERIFIED_'+type(e).__name__
    return result


def journal_path(root, run, service):
    b.require(bool(RUN_ID.fullmatch(run)) and service in CATALOG,'INVALID_BATTERY_ID')
    folder=_private_folder(g.private_state(root).parent/'provider-battery')
    folder=_private_folder(folder/run)
    return folder/(service+'.json')


def load_journal(path):
    if path.exists():
        _protect(path,directory=False)
        return _load_json(path)
    return {'profiles':{},'stages':{},'mailboxes':{},'accounts':{}}


def safe_error(exc):
    # No raw exception messages or tracebacks in reports: they can contain credentials.
    from tools.mcel_functional_auth import SmokeFailure
    if isinstance(exc, (b.Blocked, g.GoferError, SmokeFailure)) and re.fullmatch(r'[A-Za-z0-9_-]{1,160}', str(exc)):
        return str(exc)
    # Chromium's fixed network error code is safe; do not expose URLs or request bodies.
    m = re.search(r'\bnet::(ERR_[A-Z0-9_]{1,80})\b', str(exc))
    if m:
        return type(exc).__name__ + ':' + m.group(1)
    if 'TimeoutError' == type(exc).__name__:
        return 'TimeoutError'
    return type(exc).__name__


def exercise(call, provision, j, save, timeout, capture, report):
    """Journal before each write. On resume, reconcile only; never replay an uncertain write."""
    stages=j['stages']; profiles=j['profiles']; accounts=j['accounts']
    def error(stage,exc):
        code=safe_error(exc)
        j.setdefault('errors',{})[stage]=code; save()
    def mark(stage,status):
        stages[stage]=status; save(); print('MCEL_EMAIL_BATTERY',report['service'],stage,status,flush=True)
    for side in ('a','b'):
        stage='provision-'+side
        report['stage']=stage
        if side not in profiles:
            b.require(stage not in stages,'PROVISION_UNCERTAIN_NO_RETRY')
            mark(stage,'ATTEMPTED')
            def record(s,value):
                j['mailboxes'][s]=value; save()
            profiles[side]=provision(side,record)
            mark(stage,'PASS')
    a,c=profiles['a'],profiles['b']; aa,ab=a['email'],c['email']
    b.require(aa.casefold()!=ab.casefold(),'DISTINCT_MAILBOXES_REQUIRED')
    for side,fields in [('a',a),('b',c)]:
        stage='enroll-'+side; address=fields['email']
        report['stage']=stage
        found=b.account_id(b.inventory(call),address)
        if found:
            b.require(not accounts.get(side) or accounts[side]==found,'ACCOUNT_IDENTITY_CHANGED')
            accounts[side]=found; mark(stage,'PASS'); continue
        b.require(stage not in stages,'ENROLLMENT_UNCERTAIN_NO_RETRY')
        b.require('password' in fields,'RECOVERED_ACCOUNT_NOT_CONNECTED')
        mark(stage,'ATTEMPTED')
        try:
            call(dict(fields))
        except Exception as exc:
            error(stage,exc)
            # Enrollment can have committed even when its response failed.
            # Read-only confirmation below; no repeated mutation.
            pass
        found=b.account_id(b.inventory(call),address)
        b.require(found,'ENROLLMENT_UNVERIFIED_NO_RETRY')
        accounts[side]=found; mark(stage,'PASS')
    ia,ib=accounts['a'],accounts['b']; b.require(ia!=ib,'DISTINCT_ACCOUNT_IDS_REQUIRED')
    for side,src,dst,sender,recipient in [('a',ia,ib,aa,ab),('b',ib,ia,ab,aa)]:
        subject='MCEL battery '+report['run_id']+' '+report['service']+' '+side
        body='MCEL provisioned mailbox '+report['run_id']+' '+report['service']+' '+side
        submit='submit-'+side; receive=('capture-' if capture else 'receive-')+side
        if receive in stages and stages[receive]=='PASS': continue
        report['stage']=submit
        if submit not in stages:
            mark(submit,'ATTEMPTED')
            try:
                b.submit(call,src,sender,recipient,subject,body)
            except Exception as exc:
                error(submit,exc)
                # Observe first; never repeat an ambiguous SMTP submission.
                pass
            else:
                mark(submit,'PASS')
        # Query must be restricted to native Inbox membership in the adapter.
        report['stage']=receive
        _,elapsed=b.wait_received(call,src if capture else dst,sender,recipient,subject,body,timeout)
        j.setdefault('delivery_seconds',{})[side]=elapsed
        report['delivery_seconds']=dict(j['delivery_seconds'])
        mark(submit,'PASS'); mark(receive,'PASS')
    report['stage']='final-inventory'
    rows=b.inventory(call)
    b.require(b.account_id(rows,aa)==ia and b.account_id(rows,ab)==ib,'ACCOUNT_IDENTITY_CHANGED')
    mark('final-inventory','PASS')


def diagnose(root):
    path,record=g.state(root); g.inspect(record,require_running=True)
    c=g.authenticated(root,record,path)
    for endpoint in ('/','/settings/accounts','/api/accounts'):
        code,h,raw=c.call(endpoint)
        p=g.Forms(raw) if 'html' in h.get('Content-Type','').lower() else None
        result={'endpoint':endpoint,'http':code,'type':h.get('Content-Type','').split(';')[0]}
        if p:
            result.update(template=p.compose_inventory_seen,recognized=len(set(p.senders) | set(p.native_senders)),
                          template_senders=len(p.senders),native_senders=len(p.native_senders),
                          settings_cards=len(p.settings_accounts),local_folder_cards=len(p.local_folder_accounts),
                          sidebar_accounts=len(p.sidebar_accounts),external_sidebar_accounts=len(p.sidebar_external_accounts),
                          nonempty_default_identities=sum(bool(x['default_identity']) for x in p.native_senders.values()),
                          invalid=p.compose_invalid or p.native_invalid or p.settings_invalid,
                          metadata_shapes=sorted(p.compose_metadata_shapes))
        elif 'json' in h.get('Content-Type','').lower():
            try:
                obj=json.loads(raw); result['json_type']=type(obj).__name__
                if isinstance(obj,list):
                    result['rows']=len(obj); result['keys']=sorted({k for row in obj if isinstance(row,dict) for k in row})
            except ValueError: result['json_type']='invalid'
        print(json.dumps(result),flush=True)

    verified=c.sending_accounts()
    print(json.dumps({'verified_inventory':len(verified),
                      'nonempty_default_identities':sum(bool(x['default_identity']) for x in verified.values())}),flush=True)


def run_one(service, args, run, root, report_root, probe=public_probe):
    dest=report_root/(service+'.json')
    report={'service':service,'run_id':run,'registration_policy':CATALOG[service],
            'status':'INCOMPLETE','checks':{},'consumer_promotion':'NOT_CERTIFIED','stage':'initialization'}
    def public_save():
        tmp=dest.with_suffix('.tmp'); tmp.write_text(json.dumps(report,indent=2),encoding='utf-8'); tmp.replace(dest)
    try:
        if service in PROFILES and not args.no_tls_probe:
            report['stage']='public-tls'
            report['public_protocols']=probe(PROFILES[service]); public_save()
        if service=='greenmail':
            if not args.authorize_engine_lab:
                report['status']='ENGINE_LAB_NOT_AUTHORIZED'; return report
            report['stage']='isolated-engine-lab'
            from types import SimpleNamespace
            from tools import email_engine_bakeoff as lab
            lab.command(['docker','info','--format','{{.ServerVersion}}'],30)
            lab.command(['docker','compose','version'],30)
            lane=report_root/'greenmail-engine.json'
            result=lab.run_candidate('gofer','mc-email-gofer-'+secrets.token_hex(6),
                SimpleNamespace(messages=2,idle_seconds=0,sync_timeout=args.timeout),lane)
            gates=('headless_auth','imap_two_accounts','smtp_delivery','send_reply','account_scope','accounts_recreate','fresh_delivery_recreate')
            report['checks']={k:result['checks'][k]['status'] for k in gates}
            report['checks']['cleanup']=result.get('cleanup','NOT_RUN')
            report['status']='ISOLATED_ENGINE_PASS' if all(v=='PASS' for v in report['checks'].values()) else 'ISOLATED_ENGINE_INCOMPLETE'
            return report
        if service not in ('ethereal','mailslurp'):
            report['status']='REGISTRATION_BLOCKED'
            return report
        key=os.environ.get('MAILSLURP_API_KEY')
        if service=='mailslurp' and not (key and args.confirm_free_plan):
            report['status']='PREREQUISITE_REQUIRED'; report['error']='MAILSLURP_FREE_PLAN_AND_API_KEY_REQUIRED'; return report
        if not (args.authorize_provision and args.authorize_enrollment and args.authorize_test_mail):
            report['status']='NOT_AUTHORIZED'; return report
        report['stage']='protected-journal'
        path=journal_path(root,run,service)
        # One lock per run/provider; same protected lock helper as owner sessions.
        with g._auth_lock(path):
            j=load_journal(path)
            def save():
                _replace_private(path,json.dumps(j).encode())
                report['checks']=dict(j['stages']); report['mailboxes']=dict(j['mailboxes']); report['operation_errors']=dict(j.get('errors',{})); report['delivery_seconds']=dict(j.get('delivery_seconds',{})); public_save()
            save()
            from tools.mcel_functional_auth import ORIGIN, authenticated_request
            report['stage']='gateway-authentication'
            with authenticated_request(ORIGIN) as request:
                report['stage']='canonical-email-route'
                r=request.get(ORIGIN+'/applications/email?mcel-shell-child=1',timeout=90000); html=r.body()
                b.require(r.status==200 and b'id="mcel-workbench"' in html and b'id="mcel-generated-data"' in html and b'id="gl-status"' not in html,'CANONICAL_EMAIL_ROUTE_INVALID')
                # Prove inventory before creating more accounts.
                call=lambda payload:b.api(request,ORIGIN,payload)
                report['stage']='initial-inventory'
                inventory=b.inventory(call)
                if service=='ethereal' and args.recover_signup and not j['profiles']:
                    # Adopt only an identity provisioned by the earlier test and
                    # independently observed as connected. Never guess account IDs.
                    report['stage']='recover-signup'
                    old=args.root/'runtime/reports/mcel_email_signup_bakein'/args.recover_signup/'report.json'
                    previous=json.loads(old.read_text(encoding='utf-8'))
                    b.require(previous.get('run_id')==args.recover_signup and previous.get('service')=='ethereal','RECOVERY_REPORT_INVALID')
                    for side in ('a','b'):
                        row=previous.get('mailboxes',{}).get(side,{})
                        address=row.get('address')
                        if not signup.valid_address(address) or not address.lower().endswith('@ethereal.email'):
                            continue
                        account=b.account_id(inventory,address)
                        if account:
                            j['profiles'][side]={'email':address}
                            j['accounts'][side]=account
                            j['mailboxes'][side]={'address':address,'mode':'capture-only','recovered_from':args.recover_signup}
                            j['stages']['provision-'+side]='PASS'
                    b.require('a' in j['profiles'],'PREVIOUS_ENROLLMENT_NOT_DISCOVERED')
                j['stages']['gateway']='PASS'; save()
                provision=(lambda side,record:signup.ethereal(run,side,record)) if service=='ethereal' else (lambda side,record:signup.mailslurp(run,side,record,key))
                exercise(call,provision,j,save,args.timeout,service=='ethereal',report)
                report['stage']='gateway-session-revocation'
            report['stage']='complete'
            report['checks']['session-revoked']='PASS'
            report['status']='CAPTURE_ONLY_PASS' if service=='ethereal' else 'SAME_SERVICE_ROUNDTRIP_PASS'
    except b.Blocked as e:
        report['status']='BLOCKED'; report['error']=safe_error(e)
    except Exception as e:
        report['status']='BLOCKED'; report['error']=safe_error(e)
    finally:
        public_save()
        print('MCEL_EMAIL_BATTERY',service,report['status'],report.get('stage',''),report.get('error',''),flush=True)
    return report


def run_catalog(services, args, run, root, report_root, runner=run_one):
    results={}
    for service in services:
        try:
            results[service]=runner(service,args,run,root,report_root)
        except Exception as e:
            results[service]={'service':service,'status':'BLOCKED','error':type(e).__name__,'consumer_promotion':'NOT_CERTIFIED'}
        print('BATTERY_RESULT',service,results[service]['status'],flush=True)
    return results


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--all',action='store_true'); p.add_argument('--service',choices=CATALOG)
    p.add_argument('--resume'); p.add_argument('--recover-signup',help='Adopt connected Ethereal test accounts from an earlier signup report; never guess IDs.'); p.add_argument('--list',action='store_true'); p.add_argument('--diagnose-inventory',action='store_true')
    p.add_argument('--authorize-provision',action='store_true'); p.add_argument('--authorize-enrollment',action='store_true'); p.add_argument('--authorize-test-mail',action='store_true'); p.add_argument('--confirm-free-plan',action='store_true')
    p.add_argument('--authorize-engine-lab',action='store_true',help='Run the existing isolated Gofer/GreenMail TLS engine lab; pulls Docker images and creates disposable containers.')
    p.add_argument('--no-tls-probe',action='store_true'); p.add_argument('--timeout',type=int,default=300); p.add_argument('--root',type=Path,default=Path.cwd())
    args=p.parse_args(argv)
    args.root=args.root.resolve()
    if args.root!=Path.cwd().resolve(): p.error('Run from the repository root; --root must match it.')
    if args.list:
        for name,policy in CATALOG.items(): print(name,policy)
        return 0
    if args.diagnose_inventory:
        try: diagnose(args.root); return 0
        except Exception as e:
            reason=str(e) if isinstance(e,g.GoferError) and re.fullmatch(r'[A-Z0-9_]{1,160}',str(e)) else type(e).__name__
            print('INVENTORY_DIAGNOSTIC_BLOCKED',reason); return 1
    if args.all==bool(args.service) or not 30<=args.timeout<=900: p.error('Choose --all or --service; timeout 30..900')
    if args.resume and not RUN_ID.fullmatch(args.resume): p.error('Invalid run ID')
    if args.recover_signup and not RUN_ID.fullmatch(args.recover_signup): p.error('Invalid signup run ID')
    run=args.resume or secrets.token_hex(12)
    report_root=args.root/'runtime/reports/mcel_email_provider_battery'/run
    if args.resume and not report_root.is_dir(): p.error('Unknown resume run')
    report_root.mkdir(parents=True,exist_ok=bool(args.resume))
    print('BATTERY_RUN',run,flush=True)
    services=list(CATALOG) if args.all else [args.service]
    dest=report_root/'summary.json'
    # A focused resume must not erase the results of unrelated providers.
    results={}
    if args.resume and dest.is_file():
        previous=json.loads(dest.read_text(encoding='utf-8'))
        if previous.get('run_id')!=run or previous.get('schema')!='mcel.email.provider-battery.v1' or not isinstance(previous.get('results'),dict):
            p.error('Invalid prior battery summary')
        results.update(previous['results'])
    current=run_catalog(services,args,run,args.root,report_root)
    results.update(current)
    dest.write_text(json.dumps({'schema':'mcel.email.provider-battery.v1','run_id':run,'results':results,'consumer_certified':[]},indent=2),encoding='utf-8')
    print('SUMMARY',dest,flush=True)
    return 0 if all(r['status'] in ('CAPTURE_ONLY_PASS','SAME_SERVICE_ROUNDTRIP_PASS','ISOLATED_ENGINE_PASS') for r in current.values()) else 1

if __name__=='__main__': raise SystemExit(main())
