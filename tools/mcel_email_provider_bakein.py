"""Opt-in, low-volume real provider interoperability through MC's secure gateway.
No direct provider SMTP, no automatic account registration, no destructive cleanup.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from email.utils import getaddresses
from getpass import getpass
import json
from pathlib import Path
import re
import secrets
import time

# Documented candidates, NOT a list of certified providers. The latter requires
# live evidence and a separate product promotion decision.
PROVIDERS = {
    'gmx': ('GMX', 'imap.gmx.com', 'mail.gmx.com', 587, 'starttls', 'Enable IMAP in webmail; use the required account/app password.', 'https://support.gmx.com/pop-imap/imap/server.html'),
    'aol': ('AOL', 'imap.aol.com', 'smtp.aol.com', 465, 'tls', 'Generate an app password.', 'https://help.aol.com/articles/how-do-i-use-other-email-applications-to-send-and-receive-my-aol-mail'),
    'icloud': ('iCloud', 'imap.mail.me.com', 'smtp.mail.me.com', 587, 'starttls', 'Create a primary iCloud address and generate an app-specific password.', 'https://support.apple.com/en-us/102525'),
    'webde': ('WEB.DE', 'imap.web.de', 'smtp.web.de', 587, 'starttls', 'Enable IMAP; check regional and app-password requirements.', 'https://hilfe.web.de/pop-imap/imap/imap-serverdaten.html'),
    'gmail': ('Gmail', 'imap.gmail.com', 'smtp.gmail.com', 465, 'tls', 'Enable two-step verification and generate an app password.', 'https://support.google.com/accounts/answer/185833'),
    'yahoo': ('Yahoo', 'imap.mail.yahoo.com', 'smtp.mail.yahoo.com', 465, 'tls', 'Generate an app password.', 'https://help.yahoo.com/kb/SLN15241.html'),
}
DOMAINS = {'gmx': {'gmx.com'}, 'aol': {'aol.com','aim.com'},
           'icloud': {'icloud.com','me.com','mac.com'}, 'webde': {'web.de'},
           'gmail': {'gmail.com','googlemail.com'}, 'yahoo': {'yahoo.com'}}
CHECKS = ('gateway-native-route','account-a','account-b','a-to-b-submit','a-to-b-receive',
          'b-to-a-reply-submit','b-to-a-receive','final-inventory','session-revoked')

class Blocked(RuntimeError):
    pass


def require(ok, code):
    if not ok:
        raise Blocked(code)


def address_valid(provider, address):
    return bool(re.fullmatch(r'[A-Za-z0-9.!#$%&\'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+', address)
                and len(address) <= 254 and address.rsplit('@',1)[1].lower() in DOMAINS[provider])


def enrollment(provider, address, password):
    _, imap, smtp, port, mode, _, _ = PROVIDERS[provider]
    if provider in ('gmail','yahoo'):
        return {'action':'enroll','provider':provider,'email':address,'password':password}
    return {'action':'enroll','provider':'other','email':address,'password':password,
            'username':address,'imap_host':imap,'imap_port':993,'imap_tls_mode':'tls',
            'smtp_host':smtp,'smtp_port':port,'smtp_tls_mode':mode}


def api(request, origin, payload):
    response = request.post(origin+'/api/applications/email', data=payload, timeout=90000)
    try:
        value = response.json()
    except (ValueError, TypeError):
        raise Blocked('EMAIL_RESPONSE_NOT_JSON') from None
    if response.status != 200 or not isinstance(value,dict) or value.get('ok') is not True:
        # Never print arbitrary error text, message bodies, secrets or traces.
        code = value.get('error') if isinstance(value,dict) else None
        if not isinstance(code,str) or not re.fullmatch(r'(?:GOFER|EMAIL|INVALID)_[A-Z0-9_]{1,100}',code):
            code = 'EMAIL_API_REFUSED'
        raise Blocked(f'{code}_HTTP_{response.status}')
    return value


def inventory(call):
    rows = call({'action':'status'}).get('senders')
    require(isinstance(rows,dict) and all(isinstance(k,str) and isinstance(v,dict)
            and isinstance(v.get('email'),str) for k,v in rows.items()), 'INVALID_INVENTORY')
    return rows


def account_id(rows,address):
    matches=[k for k,v in rows.items() if v['email'].casefold()==address.casefold() and not v.get('default_identity')]
    require(len(matches)<=1,'AMBIGUOUS_SENDER')
    return matches[0] if matches else None


def ensure_account(call, provider, address, authorize_enrollment, password_reader=getpass):
    found=account_id(inventory(call),address)
    if found:
        return found,'existing'
    require(authorize_enrollment,'ENROLLMENT_REQUIRED')
    password=password_reader(f'{provider} test mailbox password/app password (hidden): ')
    require(bool(password),'EMPTY_PASSWORD')
    fields=enrollment(provider,address,password)
    try:
        # Never retry a potentially completed enrollment.
        value=call(fields)
    finally:
        fields.clear()
        del password
    found=account_id(inventory(call),address)
    require(found and str(value.get('account'))==found,'ENROLLMENT_UNVERIFIED')
    return found,'new'


def addresses(value):
    return {addr.casefold() for _,addr in getaddresses([str(value or '')]) if addr}


def received(call, account, sender, recipient, subject, body):
    # Account-scoped search is the actual Gofer/MC search path. Reject a sender's
    # sent copy, a different account, and unrelated messages with similar subjects.
    result=call({'action':'list','folder':'inbox','account':account,'query':subject.removeprefix('Re: '),'offset':0})
    rows=result.get('messages')
    require(isinstance(rows,list),'INVALID_SEARCH_RESULT')
    matches=[]
    for row in rows:
        if not isinstance(row,dict) or str(row.get('account'))!=account or row.get('subject')!=subject:
            continue
        detail=call({'action':'detail','id':str(row['id'])})
        if (detail.get('subject')==subject and addresses(detail.get('sender'))=={sender.casefold()}
                and addresses(detail.get('to'))=={recipient.casefold()} and str(detail.get('body','')).strip()==body
                and detail.get('message_id')):
            matches.append(detail)
    require(len(matches)<=1,'DUPLICATE_TEST_DELIVERY')
    if matches:
        require(not result.get('truncated') and (result.get('available',len(rows))<=len(rows)), 'DELIVERY_INVENTORY_INCOMPLETE')
    return matches[0] if matches else None


def wait_received(call, account, sender, recipient, subject, body, timeout, *, clock=time.monotonic, sleep=time.sleep):
    start=clock(); deadline=start+timeout
    while clock()<deadline:
        detail=received(call,account,sender,recipient,subject,body)
        if detail:
            return detail,round(clock()-start,2)
        sleep(min(10,max(0,deadline-clock())))
    raise Blocked('DELIVERY_NOT_OBSERVED_BEFORE_DEADLINE')


def submit(call, account, sender, recipient, subject, body, reply_to=''):
    result=call({'action':'send','account_id':account,'from_email':sender,'to':recipient,
                 'subject':subject,'body':body,'in_reply_to':reply_to,'references':reply_to})
    require(result.get('state')=='submitted_unverified','SEND_SUBMISSION_UNVERIFIED')


def exercise(call, a, b, report, mark, timeout, allow_enroll=False, password_reader=getpass):
    pa,aa=a; pb,ab=b
    require(address_valid(pa,aa) and address_valid(pb,ab),'ADDRESS_PROVIDER_MISMATCH')
    require(aa.casefold()!=ab.casefold(),'DISTINCT_MAILBOXES_REQUIRED')
    ia,ma=ensure_account(call,pa,aa,allow_enroll,password_reader)
    report['account_modes']['a']=ma; mark('account-a')
    ib,mb=ensure_account(call,pb,ab,allow_enroll,password_reader)
    report['account_modes']['b']=mb; mark('account-b')
    require(ia!=ib,'DISTINCT_ACCOUNT_IDS_REQUIRED')
    subject='MCEL provider test '+report['run_id']
    body='MCEL external interoperability test '+report['run_id']+' A to B.'
    mark('a-to-b-submit','ATTEMPTED')
    submit(call,ia,aa,ab,subject,body); mark('a-to-b-submit')
    message,elapsed=wait_received(call,ib,aa,ab,subject,body,timeout)
    report['delivery_seconds']['a_to_b']=elapsed; mark('a-to-b-receive')
    response_body='MCEL external interoperability test '+report['run_id']+' B to A.'
    mark('b-to-a-reply-submit','ATTEMPTED')
    submit(call,ib,ab,aa,'Re: '+subject,response_body,message['message_id']); mark('b-to-a-reply-submit')
    _,elapsed=wait_received(call,ia,ab,aa,'Re: '+subject,response_body,timeout)
    report['delivery_seconds']['b_to_a']=elapsed; mark('b-to-a-receive')
    rows=inventory(call)
    require(account_id(rows,aa)==ia and account_id(rows,ab)==ib,'ACCOUNT_IDENTITY_CHANGED')
    mark('final-inventory')


def summarize(root):
    """Compare pair evidence without conflating a partner failure with a provider failure."""
    pairs={}
    for path in sorted(root.glob('*/report.json')):
        try:
            value=json.loads(path.read_text(encoding='utf-8'))
            if value.get('schema')!='mcel.email.provider-bakein.v1': continue
            a,b=value['providers']['a'],value['providers']['b']
            if a not in PROVIDERS or b not in PROVIDERS: continue
            checks=value['checks']
            verified=value.get('status')=='PASS' and all(checks.get(k)=='PASS' for k in CHECKS)
            key=tuple(sorted((a,b)))
            stats=pairs.setdefault(key,{'runs':0,'round_trip_passes':0,'other_runs':0,'new_enrollment_passes':{}})
            stats['runs']+=1
            stats['round_trip_passes']+=int(verified)
            stats['other_runs']+=int(not verified)
            if verified:
                for side,provider in (('a',a),('b',b)):
                    if value.get('account_modes',{}).get(side)=='new':
                        counts=stats['new_enrollment_passes']; counts[provider]=counts.get(provider,0)+1
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            continue
    return [{'pair':list(pair),**stats} for pair,stats in sorted(pairs.items())]


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--summary',action='store_true',help='Compare saved pair results; no network calls'); p.add_argument('--list',action='store_true'); p.add_argument('--a',choices=PROVIDERS); p.add_argument('--b',choices=PROVIDERS)
    p.add_argument('--authorize-test-mail',action='store_true'); p.add_argument('--authorize-enrollment',action='store_true')
    p.add_argument('--timeout',type=int,default=300,help='Delivery polling budget per direction, seconds')
    p.add_argument('--authorize-gofer-restart',action='store_true',help='Allow one verified Gofer forwarding recovery before mail tests')
    args=p.parse_args(argv)
    if args.summary:
        print(json.dumps(summarize(Path('runtime/reports/mcel_email_provider_bakein')),indent=2))
        return 0
    if args.list:
        for key,(name,imap,smtp,port,mode,help_text,source) in PROVIDERS.items():
            print(f'{key}: {name} | {imap}:993 TLS | {smtp}:{port} {mode} | {help_text}\n  {source}')
        return 0
    if not args.a or not args.b or not args.authorize_test_mail or not 30<=args.timeout<=900:
        p.error('Choose --a and --b, --authorize-test-mail, and timeout 30..900. Use --list for providers.')
    print('Use two independent dedicated test mailboxes you control. Check each provider permits this low-volume interoperability test. Two messages maximum; no automatic send retries or deletion. Enrollment, if authorized, persists in Gofer.')
    aa=input(f'{args.a} account A address: ').strip(); ab=input(f'{args.b} account B address: ').strip()
    if not address_valid(args.a,aa) or not address_valid(args.b,ab) or aa.casefold()==ab.casefold():
        p.error('Invalid or non-distinct mailbox addresses for selected providers.')
    if input('Type TEST to authorize these two mailboxes: ').strip()!='TEST':
        return 2
    run_id=secrets.token_hex(12)
    dest=Path('runtime/reports/mcel_email_provider_bakein')/run_id/'report.json'
    dest.parent.mkdir(parents=True,exist_ok=False)
    report={'schema':'mcel.email.provider-bakein.v1','run_id':run_id,'started_utc':datetime.now(timezone.utc).isoformat(),
            'providers':{'a':args.a,'b':args.b},'checks':dict.fromkeys(CHECKS,'NOT_RUN'),'status':'INCOMPLETE',
            'account_modes':{},'delivery_seconds':{},'scope':'gateway API round trip, not UI, exact provider configuration of preexisting accounts, or provider policy certification',
            'cleanup':'manual; only exact test subject MCEL provider test '+run_id+' (and its reply)',
            'promotion_authorized':False}
    def save():
        temp=dest.with_suffix('.tmp'); temp.write_text(json.dumps(report,indent=2),encoding='utf-8'); temp.replace(dest)
    def mark(stage,status='PASS'):
        report['checks'][stage]=status; save(); print('MCEL_EMAIL_PROVIDER',stage,status,flush=True)
    save()
    try:
        if args.authorize_gofer_restart:
            from main_computer import gofer_service as g
            report['gofer_preflight_recovery']=g.recover_published_endpoint(Path.cwd().resolve());save()
        from tools.mcel_functional_auth import ORIGIN, authenticated_request
        with authenticated_request(ORIGIN) as request:
            response=request.get(ORIGIN+'/applications/email?mcel-shell-child=1',timeout=90000)
            html=response.body()
            require(response.status==200 and b'id="mcel-workbench"' in html and b'id="mcel-generated-data"' in html and b'id="gl-status"' not in html,'CANONICAL_EMAIL_ROUTE_INVALID')
            mark('gateway-native-route')
            exercise(lambda payload:api(request,ORIGIN,payload),(args.a,aa),(args.b,ab),report,mark,args.timeout,args.authorize_enrollment)
        mark('session-revoked')
        report['status']='PASS' if all(v=='PASS' for v in report['checks'].values()) else 'INCOMPLETE'
    except Blocked as e:
        report['error']=str(e); report['status']='BLOCKED'
    except Exception as e:
        report['error']=type(e).__name__; report['status']='BLOCKED'
    finally:
        save(); print('MCEL_EMAIL_PROVIDER_BAKEIN',report['status'],report.get('error',''),flush=True); print('REPORT',dest,flush=True)
    return 0 if report['status']=='PASS' else 1

if __name__=='__main__':
    raise SystemExit(main())
