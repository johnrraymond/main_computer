"""Provision new test mailboxes using provider-supported APIs, then exercise MCEL.
No consumer-account form automation, verification bypass, paid upgrades or send retries.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from tools import mcel_email_provider_bakein as b

CATALOG = {
    'ethereal': 'AUTO_PROVISION_CAPTURE_ONLY',
    'mailslurp': 'AUTO_PROVISION_WITH_SERVICE_API_KEY',
    **dict.fromkeys(b.PROVIDERS, 'REGISTRATION_NOT_AUTOMATION_CERTIFIED'),
    'mailpal': 'IDENTITY_ENROLLMENT_REQUIRES_SEPARATE_REVIEW',
}

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request_json(url, payload=None, headers=None):
    # Only fixed, documented provider endpoints; do not forward credentials on redirects.
    req = Request(url, data=None if payload is None else json.dumps(payload).encode(),
                  headers={'Accept':'application/json','Content-Type':'application/json', **(headers or {})},
                  method='GET' if payload is None else 'POST')
    try:
        with build_opener(NoRedirect()).open(req, timeout=30) as response:
            raw=response.read(65537)
            b.require(len(raw)<=65536,'PROVISION_RESPONSE_TOO_LARGE')
            obj=json.loads(raw)
    except HTTPError as e:
        raise b.Blocked(f'PROVISION_HTTP_{e.code}') from None
    except (URLError, OSError, ValueError):
        # An uncertain create request must never be automatically repeated.
        raise b.Blocked('PROVISION_RESPONSE_UNVERIFIED_NO_RETRY') from None
    b.require(isinstance(obj,dict),'INVALID_PROVISION_RESPONSE')
    return obj


def text(value, code, limit=4096):
    b.require(isinstance(value,str) and 0<len(value)<=limit and not any(c in value for c in '\r\n\x00'), code)
    return value


def valid_address(address):
    return isinstance(address,str) and bool(re.fullmatch(r'[A-Za-z0-9.!#$%&\x27*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+',address)) and len(address)<=254


def profile(address, user, password, imap, ip, smtp, sp, mode='tls'):
    b.require(valid_address(address),'PROVISION_INVALID_ADDRESS')
    return {'action':'enroll','provider':'other','email':address,'username':text(user,'INVALID_USERNAME',320),
            'password':text(password,'INVALID_PASSWORD'),'imap_host':imap,'imap_port':ip,'imap_tls_mode':'tls',
            'smtp_host':smtp,'smtp_port':sp,'smtp_tls_mode':mode}


def ethereal(run_id, side, record, http=request_json):
    headers={}
    if os.environ.get('ETHEREAL_API_KEY'):
        headers['Authorization']='Bearer '+os.environ['ETHEREAL_API_KEY']
    result=http('https://api.nodemailer.com/user',{'requestor':'main-computer','version':'1.0'},headers)
    b.require(result.get('status')=='success' and not result.get('error'),'ETHEREAL_PROVISION_REFUSED')
    address=result.get('user')
    b.require(valid_address(address) and address.lower().endswith('@ethereal.email'),'ETHEREAL_INVALID_ADDRESS')
    record(side,{'address':address,'mode':'capture-only'})
    imap=result.get('imap'); smtp=result.get('smtp')
    b.require(isinstance(imap,dict) and isinstance(smtp,dict),'ETHEREAL_MISSING_PROTOCOLS')
    b.require(imap.get('host')=='imap.ethereal.email' and imap.get('port')==993 and imap.get('secure') is True,'ETHEREAL_IMAP_PROFILE_UNVERIFIED')
    b.require(smtp.get('host')=='smtp.ethereal.email' and ((smtp.get('port')==587 and smtp.get('secure') is False) or (smtp.get('port')==465 and smtp.get('secure') is True)),'ETHEREAL_SMTP_PROFILE_UNVERIFIED')
    return profile(address,address,result.get('pass'),imap['host'],993,smtp['host'],smtp['port'],'tls' if smtp['secure'] else 'starttls')


def mailslurp(run_id, side, record, key, http=request_json):
    headers={'x-api-key':key}
    result=http('https://api.mailslurp.com/inboxes/withOptions',{'inboxType':'SMTP_INBOX','name':f'MCEL-{run_id}-{side}','expiresIn':86400000},headers)
    address=result.get('emailAddress'); inbox_id=result.get('id')
    b.require(valid_address(address) and isinstance(inbox_id,str) and re.fullmatch(r'[0-9a-fA-F-]{36}',inbox_id),'MAILSLURP_INVALID_INBOX')
    expiry=result.get('expiresAt')
    record(side,{'address':address,'inbox_id':inbox_id,'expires_at':expiry if isinstance(expiry,str) and re.fullmatch(r'[0-9T:.+Z-]{10,40}',expiry) else None,'mode':'same-service-roundtrip'})
    b.require(result.get('inboxType')=='SMTP_INBOX','MAILSLURP_WRONG_INBOX_TYPE')
    access=http('https://api.mailslurp.com/inboxes/imap-smtp-access?'+urlencode({'inboxId':inbox_id}),None,headers)
    ih=access.get('secureImapServerHost'); sh=access.get('secureSmtpServerHost')
    def allowed(host):
        return isinstance(host,str) and bool(re.fullmatch(r'(?:[A-Za-z0-9-]+\.)*mailslurp\.(?:com|mx|click|dev)',host,re.I))
    b.require(allowed(ih) and allowed(sh),'MAILSLURP_UNVERIFIED_SERVER_HOST')
    ip=access.get('secureImapServerPort'); sp=access.get('secureSmtpServerPort')
    b.require(type(ip) is int and 1<=ip<=65535 and type(sp) is int and 1<=sp<=65535,'MAILSLURP_INVALID_SECURE_PORT')
    iu=text(access.get('secureImapUsername'),'MAILSLURP_MISSING_IMAP_USERNAME',320)
    pw=text(access.get('secureImapPassword'),'MAILSLURP_MISSING_IMAP_PASSWORD')
    su=text(access.get('secureSmtpUsername'),'MAILSLURP_MISSING_SMTP_USERNAME',320)
    sw=text(access.get('secureSmtpPassword'),'MAILSLURP_MISSING_SMTP_PASSWORD')
    fields = profile(address,iu,pw,ih,ip,sh,sp)
    fields.update(smtp_username=su,smtp_password=sw)
    return fields


def enroll(call, fields):
    address=fields['email']
    b.require(not b.account_id(b.inventory(call),address),'PROVISIONED_ADDRESS_ALREADY_CONNECTED')
    try:
        result=call(fields)
    finally:
        fields.clear()
    account=b.account_id(b.inventory(call),address)
    b.require(account and str(result.get('account'))==account,'ENROLLMENT_UNVERIFIED')
    return account


def exercise(call, provision, report, save, timeout, capture=False):
    def mark(stage,status='PASS'):
        report['checks'][stage]=status; save(); print('MCEL_EMAIL_SIGNUP',stage,status,flush=True)
    def record(side,value):
        report['mailboxes'][side]=value; save(); mark('provision-'+side)
    a=provision('a',record); aa=a['email']
    try:
        c=provision('b',record); ab=c['email']
        try:
            b.require(aa.casefold()!=ab.casefold(),'DISTINCT_MAILBOXES_REQUIRED')
            ia=enroll(call,a); mark('enroll-a')
            ib=enroll(call,c); mark('enroll-b')
        finally:
            c.clear()
    finally:
        a.clear()
    b.require(ia!=ib,'DISTINCT_ACCOUNT_IDS_REQUIRED')
    for side,src,dst,sender,recipient in [('a',ia,ib,aa,ab),('b',ib,ia,ab,aa)]:
        subject='MCEL signup '+report['run_id']+' '+side
        body='MCEL provisioned mailbox test '+report['run_id']+' '+side
        mark('submit-'+side,'ATTEMPTED'); b.submit(call,src,sender,recipient,subject,body); mark('submit-'+side)
        # Ethereal documents that its capture is in the sender's INBOX.
        # Restrict the query to INBOX (not local Sent copies) in both modes.
        # A capture is never reported as a recipient-side delivery.
        def inbox_call(payload):
            return call({**payload,'folder':'inbox'} if payload.get('action')=='list' else payload)
        _,elapsed=b.wait_received(inbox_call,src if capture else dst,sender,recipient,subject,body,timeout)
        report['delivery_seconds'][side]=elapsed
        mark(('capture-' if capture else 'receive-')+side)
    rows=b.inventory(call)
    b.require(b.account_id(rows,aa)==ia and b.account_id(rows,ab)==ib,'ACCOUNT_IDENTITY_CHANGED')
    mark('final-inventory')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--list',action='store_true'); p.add_argument('--service',choices=CATALOG)
    p.add_argument('--authorize-provision',action='store_true'); p.add_argument('--authorize-enrollment',action='store_true'); p.add_argument('--authorize-test-mail',action='store_true')
    p.add_argument('--confirm-free-plan',action='store_true',help='Confirm your existing MailSlurp plan permits two expiring SMTP inboxes and internal sends without charges.')
    p.add_argument('--timeout',type=int,default=300)
    args=p.parse_args(argv)
    if args.list:
        for name,status in CATALOG.items(): print(name,status)
        return 0
    if not args.service: p.error('Choose --service or --list')
    if args.service not in ('ethereal','mailslurp'):
        print('MCEL_EMAIL_SIGNUP BLOCKED',CATALOG[args.service]); return 1
    if not (args.authorize_provision and args.authorize_enrollment and args.authorize_test_mail and 30<=args.timeout<=900):
        p.error('Require explicit provisioning, enrollment and test-mail authorization; timeout 30..900.')
    key=os.environ.get('MAILSLURP_API_KEY')
    if args.service=='mailslurp' and not (key and args.confirm_free_plan):
        print('MCEL_EMAIL_SIGNUP BLOCKED MAILSLURP_FREE_PLAN_AND_API_KEY_REQUIRED'); return 1
    # All new runs use the protected journal and non-replay semantics.
    from tools.mcel_email_provider_battery import main as battery_main
    # When invoked as a module, the import above uses the canonical module name.
    argv=['--service',args.service,'--authorize-provision','--authorize-enrollment',
          '--authorize-test-mail','--timeout',str(args.timeout)]
    if args.confirm_free_plan: argv.append('--confirm-free-plan')
    return battery_main(argv)

if __name__=='__main__': raise SystemExit(main())
