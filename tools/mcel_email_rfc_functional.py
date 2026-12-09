"""RFC mail acceptance against installed Gofer. Destructive operations are run-owned.

The journal stores identifiers, never passwords. Recover an interrupted run with
--cleanup RUN_ID. Coolify mode requires a dedicated test host, DNS and TLS.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.parser import BytesParser
from email.policy import default
from email.utils import getaddresses
from getpass import getpass
from html.parser import HTMLParser
from urllib.parse import parse_qs
from urllib.parse import urlsplit
import imaplib
import ipaddress
import json
from pathlib import Path
import re
import secrets
import smtplib
import ssl
import time
from main_computer import gofer_service as g, mcel_email_rfc as r
from main_computer.auth_bootstrap import _private_folder, _replace_private, _load_json
from tools.mcel_email_gofer_functional import (Results, NativeUI, native, core, attachments, attachment_fixtures, verify_attachment_parts, observe_delivery, outgoing_snapshot, outgoing_observer, safe_error)
from tools.mcel_email_full_functional_acceptance import Blocked, require, gofer_witness, restart_cli, message_matches
from tools.mcel_email_gofer_flags_acceptance import restart_gofer
from tools.mcel_functional_auth import ORIGIN, new_context
from tools.mcel_phase2b_browser import launch_semantic_browser

class Report(Results):
    def __init__(self, root, suite, tag=None):
        self.run_id=tag or secrets.token_hex(12)
        self.path=root/'runtime'/'reports'/'mcel_email_rfc_functional'/self.run_id/'report.json'
        self.data={'schema':'mcel.email.rfc-functional.v1','run_id':self.run_id,'suite':suite,'status':'RUNNING','checks':{},'mutations':{},'manual_sync':False,'manual_prefetch':False,'scope':'RFC SMTP/IMAP only; no Atomic interoperability','coverage_limits':{'managed-deploy-native-ui-live':'NOT_CERTIFIED','external-password-replacement-enrolled-account':'NOT_CERTIFIED','network-interruption-recovery':'NOT_CERTIFIED','invalid-tls-gofer-rejection':'NOT_CERTIFIED','authority-withdrawal-live':'NOT_CERTIFIED','rfc-cli-restart-persistence':'NOT_REQUESTED','rfc-gofer-restart-persistence':'NOT_REQUESTED','rfc-folder-provider-and-local':'NOT_CERTIFIED','move-delete-native-mcel':'NOT_CERTIFIED','read-unread-flag-independent-witness':'NOT_CERTIFIED','attachment-roundtrip':'NOT_CERTIFIED'}}
        self.save()

class Journal:
    def __init__(self,root,tag,initial=None):
        require(bool(re.fullmatch(r'[a-f0-9]{24}',tag)),'RFC_RUN_ID_INVALID')
        self.path=_private_folder(g.private_state(root).parent/'rfc-acceptance'/tag)/'journal.json'
        self.data=initial if initial is not None else _load_json(self.path)
        require(self.data.get('tag')==tag and self.data.get('marker')=='mc-rfc-'+tag,'RFC_JOURNAL_INVALID')
        if initial is not None: self.save()
    def save(self): _replace_private(self.path,json.dumps(self.data).encode())
    def set(self,**kw): self.data.update(kw); self.save()

class Witness:
    def __init__(self,imap_host,smtp_host,ip,ports,context=None):
        self.ih,self.sh,self.ip,self.ports=imap_host,smtp_host,ip,ports
        self.context=context or ssl.create_default_context()
    @contextmanager
    def imap(self,email,pw):
        with imaplib.IMAP4_SSL(self.ih,self.ip,ssl_context=self.context,timeout=15) as c:
            c.login(email,pw); yield c
    @contextmanager
    def smtp(self,email,pw,mode):
        if mode=='tls': c=smtplib.SMTP_SSL(self.sh,self.ports[mode],timeout=15,context=self.context)
        else: c=smtplib.SMTP(self.sh,self.ports[mode],timeout=15)
        with c:
            if mode=='starttls': c.ehlo(); c.starttls(context=self.context); c.ehlo()
            c.login(email,pw); yield c
    def accepted(self,email,pw):
        with self.imap(email,pw) as c: require(c.noop()[0]=='OK','RFC_IMAP_NOOP_FAILED')
        for mode in self.ports:
            with self.smtp(email,pw,mode) as c: require(c.noop()[0]==250,'RFC_SMTP_NOOP_FAILED')
    def rejected(self,email,pw):
        try:
            with self.imap(email,pw): pass
        except imaplib.IMAP4.error: pass
        else: return False
        for mode in self.ports:
            try:
                with self.smtp(email,pw,mode): pass
            except smtplib.SMTPAuthenticationError as exc:
                if exc.smtp_code not in (534,535): return False
            else: return False
        return True
    def folders(self,c):
        typ,rows=c.list(); require(typ=='OK' and isinstance(rows,list),'RFC_IMAP_FOLDER_LIST_FAILED')
        result=[]
        for line in rows:
            if not isinstance(line,bytes): raise r.RFCError('RFC_IMAP_FOLDER_LIST_UNSUPPORTED')
            m=re.fullmatch(rb'\(([^)]*)\)\s+(?:"(?:[^"\\]|\\.)*"|NIL)\s+(.+)',line)
            require(m is not None,'RFC_IMAP_FOLDER_LIST_UNSUPPORTED')
            flags,name=m.groups()
            if b'\\noselect' in flags.lower().split(): continue
            # Preserve the server's quoted mailbox encoding for SELECT.
            role='inbox' if name.strip(b'"').lower()==b'inbox' else next((x for x in ('sent','junk','trash','drafts','all') if ('\\'+x).encode() in flags.lower().split()),'other')
            if role=='other': role={b'sent':'sent',b'spam':'junk',b'junk':'junk',b'trash':'trash'}.get(name.strip(b'"').lower(),'other')
            result.append((role,name))
        require(result,'RFC_IMAP_NO_SELECTABLE_FOLDERS'); return result
    def matches(self,email,pw,tag,*,subject=None):
        require(bool(re.fullmatch('[a-f0-9]{24}',tag)),'RFC_MESSAGE_TAG_INVALID')
        out=[]
        with self.imap(email,pw) as c:
            for role,name in self.folders(c):
                require(c.select(name,readonly=True)[0]=='OK','RFC_IMAP_SELECT_FAILED')
                typ,rows=c.uid('SEARCH',None,'HEADER','Subject',tag); require(typ=='OK','RFC_IMAP_SEARCH_FAILED')
                for uid in rows[0].split():
                    typ,parts=c.uid('FETCH',uid,'(BODY.PEEK[] FLAGS)'); require(typ=='OK','RFC_IMAP_FETCH_FAILED')
                    blobs=[x for x in parts if isinstance(x,tuple)]
                    require(len(blobs)==1,'RFC_IMAP_FETCH_AMBIGUOUS')
                    meta,raw=blobs[0]; msg=BytesParser(policy=default).parsebytes(raw)
                    if tag in str(msg.get('Subject','')) and (subject is None or str(msg.get('Subject'))==subject):
                        out.append((role,name,uid,msg,b'\\Seen' in b' '.join([meta]+[x for x in parts if isinstance(x,bytes)])))
        return out
    def cleanup(self,email,pw,tag,addresses):
        # Only exact test envelopes/subject/body prefixes. Never expunge an
        # entire folder, and never touch unrelated user messages.
        hits=self.matches(email,pw,tag)
        with self.imap(email,pw) as c:
            require('UIDPLUS' in c.capabilities,'RFC_UIDPLUS_REQUIRED_FOR_SAFE_CLEANUP')
            for role,name,uid,msg,_ in hits:
                require(run_message(msg,tag,addresses),'RFC_CLEANUP_MESSAGE_OWNERSHIP_UNVERIFIED')
                require(c.select(name)[0]=='OK','RFC_CLEANUP_SELECT_FAILED')
                # Re-read the UID after SELECT; do not trust stale UID state.
                typ,rows=c.uid('FETCH',uid,'(BODY.PEEK[])'); blobs=[x for x in rows if isinstance(x,tuple)]
                require(typ=='OK' and len(blobs)==1 and run_message(BytesParser(policy=default).parsebytes(blobs[0][1]),tag,addresses),'RFC_CLEANUP_UID_CHANGED')
                require(c.uid('STORE',uid,'+FLAGS.SILENT','(\\Deleted)')[0]=='OK','RFC_CLEANUP_STORE_FAILED')
                require(c.uid('EXPUNGE',uid)[0]=='OK','RFC_CLEANUP_EXPUNGE_FAILED')
        require(not self.matches(email,pw,tag),'RFC_CLEANUP_REMOTE_MESSAGES_REMAIN')

def run_message(msg,tag,addresses):
    sub=str(msg.get('Subject',''))
    # Fixed generated subjects, plus one reply prefix. No arbitrary user mail.
    if sub not in {p+tag for p in ('MCEL functional ','Re: MCEL functional ','MCEL live update ','MCEL attachment ','MCEL RFC folder ','MCEL RFC control ','MCEL RFC recovery ')}: return False
    parties={a.casefold() for _,a in getaddresses([str(msg.get('From','')),str(msg.get('To',''))])}
    if len(parties)!=2 or not parties<=set(addresses):return False
    body=msg.get_body(preferencelist=('plain',))
    lines=body.get_content().splitlines() if body is not None else []
    return bool(lines and lines[0].startswith('MCEL disposable ') and tag in lines[0])

def eventually(fn,timeout,code):
    deadline=time.monotonic()+timeout
    while True:
        try:
            value=fn()
            if value:return value
        except (OSError,imaplib.IMAP4.error,smtplib.SMTPException):pass
        require(time.monotonic()<deadline,code); time.sleep(3)

def certificate(folder,host,fixture_ip=None):
    from cryptography import x509
    from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    now=datetime.now(timezone.utc); ca=rsa.generate_private_key(public_exponent=65537,key_size=2048); key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    issuer=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'MC RFC disposable '+host)])
    base=lambda subject,pub: x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(pub).serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(days=2)).not_valid_after(now+timedelta(days=2))
    names=[x509.DNSName(host),x509.DNSName('localhost'),x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]
    constraints=[x509.DNSName(host),x509.DNSName('localhost'),x509.IPAddress(ipaddress.ip_network('127.0.0.1/32'))]
    if fixture_ip is not None:
        addr=private_bridge_ip(fixture_ip);names.append(x509.IPAddress(addr));constraints.append(x509.IPAddress(ipaddress.ip_network(str(addr)+'/32')))
    cacert=base(issuer,ca.public_key()).add_extension(x509.BasicConstraints(ca=True,path_length=0),True).add_extension(x509.NameConstraints(permitted_subtrees=constraints,excluded_subtrees=None),True).sign(ca,hashes.SHA256())
    cert=base(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,host)]),key.public_key()).add_extension(x509.SubjectAlternativeName(names),False).add_extension(x509.BasicConstraints(ca=False,path_length=None),True).add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),False).sign(ca,hashes.SHA256())
    pem=serialization.Encoding.PEM
    _replace_private(folder/'ca.crt',cacert.public_bytes(pem)); _replace_private(folder/'cert.pem',cert.public_bytes(pem)+cacert.public_bytes(pem)); _replace_private(folder/'key.pem',key.private_bytes(pem,serialization.PrivateFormat.TraditionalOpenSSL,serialization.NoEncryption()))

_SECURITY='/settings/security'
_PRIVATE=_SECURITY+'/mail/private-target'

class SecurityForms(HTMLParser):
    """Retain individual native forms and bounded enclosing row context."""
    _VOID={'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
    def __init__(self,raw):
        super().__init__(convert_charrefs=True);self.rows=[];self.stack=[];self.current=None
        self.feed(raw.decode('utf-8',errors='replace'))
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag not in self._VOID:self.stack.append({'tag':tag,'text':[],'forms':[]})
        if tag=='form':
            self.current={'action':a.get('action') or a.get('hx-post') or '',
                          'method':a.get('method','get' if not a.get('hx-post') else 'post').lower(),
                          'fields':{},'duplicate':False,'context':[]}
            self.rows.append(self.current)
            for node in self.stack:node['forms'].append(self.current)
        elif tag=='input' and self.current is not None and a.get('type','').lower()=='hidden' and a.get('name'):
            k=a['name'];fields=self.current['fields']
            if k in fields:self.current['duplicate']=True
            fields[k]=a.get('value','')
    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in self._VOID:self.handle_endtag(tag)
    def handle_data(self,data):
        if not data.strip():return
        for node in self.stack:
            if len(node['text'])<200:node['text'].append(data.strip()[:500])
    def handle_endtag(self,tag):
        if tag=='form':self.current=None
        for idx in range(len(self.stack)-1,-1,-1):
            if self.stack[idx]['tag']!=tag:continue
            for node in reversed(self.stack[idx:]):
                # A row enclosing several deletion forms cannot identify an
                # individual grant. Only single-form context is admissible.
                if len(node['forms'])==1:
                    node['forms'][0]['context'].append(' '.join(node['text']))
            del self.stack[idx:];break


def security_forms(c):
    code,_,raw=c.call(_SECURITY)
    require(code==200,'RFC_GOFER_SECURITY_PAGE_UNAVAILABLE')
    c.forms=g.Forms(raw)
    rows=SecurityForms(raw).rows
    require(any(x['action']==_PRIVATE and not x['duplicate'] for x in rows),'RFC_GOFER_PRIVATE_APPROVAL_UNAVAILABLE')
    return rows


def private_removal(row):
    # Upstream owner_mail_security.go registers this exact route. Never
    # submit a generic guessed delete action or another security operation.
    return (not row['duplicate'] and row['method']=='post' and
            bool(re.fullmatch(r'/settings/security/mail/exceptions/[A-Za-z0-9_-]{1,150}/delete',row['action'])))


def private_removals(rows):
    matches={}
    for row in rows:
        if not private_removal(row):continue
        key=row['action']
        require(key not in matches,'RFC_GOFER_PRIVATE_REMOVAL_AMBIGUOUS')
        matches[key]=row
    return matches


def matches_private_target(row,host,protocol,port):
    fields=row['fields']
    if fields.get('host')==host and fields.get('protocol','').lower()==protocol and fields.get('port')==str(port):return True
    # Upstream renders the exception description beside its ID-based delete
    # form. Bind the exact hostname and port to that individual row.
    for context in row['context']:
        if not re.search(r'(?<![A-Za-z0-9.-])'+re.escape(host)+r'(?![A-Za-z0-9.-])',context,re.I):continue
        context=re.sub(re.escape(host),'',context,flags=re.I)
        if not re.search(r'(?<![0-9])'+str(port)+r'(?![0-9])',context):continue
        if not re.search(r'\b'+protocol+r'\b',context,re.I):continue
        if any(re.search(r'(?<![0-9])'+str(other)+r'(?![0-9])',context) for other in (993,465,587) if other!=port):continue
        if re.search(r'private',context,re.I):return True
    return False


def verify_security_redirect(code,headers):
    loc=urlsplit(headers.get('Location',''))
    q=parse_qs(loc.query)
    require(code in (302,303) and not loc.scheme and not loc.netloc and loc.path==_SECURITY and 'mail_notice' in q and 'mail_error' not in q,'RFC_GOFER_PRIVATE_SECURITY_WRITE_UNVERIFIED')


def run_owned_private_host(j):
    tag=j.data['tag'];host=j.data['host']
    require(j.data['suite']=='docker' and re.fullmatch('[a-f0-9]{24}',tag) and host=='mail.rfc-'+tag+'.test' and j.data['marker']=='mc-rfc-'+tag,'RFC_GOFER_PRIVATE_TARGET_NOT_RUN_OWNED')
    if j.data.get('transport')=='existing-bridge-v1':
        require(j.data.get('fixture_id') and j.data.get('bridge_id') and j.data.get('gofer_id'),'RFC_GOFER_PRIVATE_FIXTURE_NOT_BOUND')
        return str(private_bridge_ip(j.data.get('fixture_ip')))
    return host


def private_write_evidence(code,headers):
    # Never log the Location value, response body, CSRF token or query values.
    loc=urlsplit(headers.get('Location',''))
    q=parse_qs(loc.query)
    local=not loc.scheme and not loc.netloc
    return {'http':code,'location_kind':('absent' if not headers.get('Location') else
            'external' if not local else 'security' if loc.path==_SECURITY else
            'authentication' if loc.path.startswith(('/auth/','/login')) else 'other'),
            'notice': 'mail_notice' in q,'error': 'mail_error' in q,
            'verification': bool(set(q)&{'verify','step_up','step-up','reauth'})}


def approve_private_targets(c,j,report=None,*,resume=False):
    host=run_owned_private_host(j)
    targets=(('imap',993),('smtp',465),('smtp',587))
    grants=list(j.data.get('private_grants',[]))
    require(not grants or resume,'RFC_GOFER_PRIVATE_APPROVAL_ALREADY_ATTEMPTED')
    require(len(grants)<=len(targets),'RFC_GOFER_PRIVATE_APPROVAL_JOURNAL_INVALID')
    for idx,(protocol,port) in enumerate(targets):
        current=private_removals(security_forms(c))
        if idx<len(grants):
            grant=grants[idx]
            require((grant.get('protocol'),grant.get('port'))==(protocol,port),'RFC_GOFER_PRIVATE_APPROVAL_JOURNAL_INVALID')
            baseline=set(grant['before'])
            require(baseline<=set(current),'RFC_GOFER_PRIVATE_BASELINE_CHANGED')
            matches=[k for k in set(current)-baseline if matches_private_target(current[k],host,protocol,port)]
            if grant.get('action'):
                require(matches==[grant['action']],'RFC_GOFER_PRIVATE_APPROVAL_TARGET_UNVERIFIED')
                continue
            # Only the last journal entry can be unfinished. An ambiguous
            # response may have committed: independently reconcile before retry.
            require(idx==len(grants)-1,'RFC_GOFER_PRIVATE_APPROVAL_JOURNAL_INVALID')
            if len(matches)==1 and set(current)==baseline|set(matches):
                grant['action']=matches[0];j.set(private_grants=grants)
                continue
            require(not matches and set(current)==baseline and not grant.get('acknowledged'),'RFC_GOFER_PRIVATE_APPROVAL_NOT_INDEPENDENTLY_OBSERVED')
            require(grant.get('retryable') is True,'RFC_GOFER_PRIVATE_SECURITY_WRITE_UNVERIFIED')
            grant['retryable']=False;j.set(private_grants=grants)
        else:
            require(not any(matches_private_target(row,host,protocol,port) for row in current.values()),'RFC_GOFER_PRIVATE_TARGET_ALREADY_PRESENT')
            grant={'protocol':protocol,'port':port,'before':sorted(current)}
            grants.append(grant);j.set(private_grants=grants)
        # Explicit full-page form submission, matching the redirect contract.
        code,headers,_=c.call(_PRIVATE,'POST',form={'protocol':protocol,'host':host,'port':port,'acknowledge':'yes'},page=_SECURITY)
        evidence=dict(private_write_evidence(code,headers),protocol=protocol,port=port,attempt=2 if resume else 1)
        print('MCEL_EMAIL_RFC_PRIVATE_WRITE '+json.dumps(evidence,sort_keys=True),flush=True)
        if report is not None:
            report.data.setdefault('gofer_private_target_writes',[]).append(evidence);report.save()
        try:
            verify_security_redirect(code,headers)
        except Exception:
            # A single renewed session may retry only after checking that the
            # original write did not commit. Never retry rate limits, foreign
            # redirects, unexpected server failures, or malformed requests.
            grant['retryable']=not resume and code in (200,302,303,401,403) and evidence['location_kind'] in ('absent','security','authentication')
            j.set(private_grants=grants)
            raise
        grant['acknowledged']=True;j.set(private_grants=grants)
        after=private_removals(security_forms(c));new=set(after)-set(current)
        require(set(current)<=set(after) and len(new)==1,'RFC_GOFER_PRIVATE_APPROVAL_NOT_INDEPENDENTLY_OBSERVED')
        key=next(iter(new))
        require(matches_private_target(after[key],host,protocol,port),'RFC_GOFER_PRIVATE_APPROVAL_TARGET_UNVERIFIED')
        grant['action']=key;j.set(private_grants=grants)


def approve_private_targets_fresh(root,j,report):
    try:
        with g.fresh_private_target_admin(root) as admin:
            approve_private_targets(admin,j,report)
    except Exception as exc:
        grants=j.data.get('private_grants',[])
        if safe_error(exc)!='RFC_GOFER_PRIVATE_SECURITY_WRITE_UNVERIFIED' or not grants or not grants[-1].get('retryable'):
            raise
        print('MCEL_EMAIL_RFC_PRIVATE_WRITE_RECONCILE fresh-session',flush=True)
        with g.fresh_private_target_admin(root) as admin:
            approve_private_targets(admin,j,report,resume=True)


def revoke_private_targets(c,j):
    if not j.data.get('private_grants'):return
    host=run_owned_private_host(j);grants=list(j.data['private_grants'])
    while grants:
        grant=grants[-1];before=set(grant['before']);current=private_removals(security_forms(c))
        require(before<=set(current),'RFC_GOFER_PRIVATE_BASELINE_CHANGED')
        matches=[k for k in set(current)-before if matches_private_target(current[k],host,grant['protocol'],grant['port'])]
        require(len(matches)<=1,'RFC_GOFER_PRIVATE_CLEANUP_AMBIGUOUS')
        key=grant.get('action')
        if key:
            require(key not in before and (key not in current or matches==[key]),'RFC_GOFER_PRIVATE_CLEANUP_NOT_RUN_OWNED')
        elif matches:key=matches[0]
        else:
            # A successful but unidentifiable write must not be certified as
            # cleaned. Preserve the journal for operator-assisted recovery.
            require(not grant.get('acknowledged') and set(current)==before,'RFC_GOFER_PRIVATE_CLEANUP_UNCERTAIN')
        if key in current:
            row=current[key]
            c.forms.forms[row['action']]=row['fields']
            code,headers,_=c.call(row['action'],'POST',form=row['fields'],page=_SECURITY)
            verify_security_redirect(code,headers)
            remaining=private_removals(security_forms(c))
            require(set(remaining)==set(current)-{key},'RFC_GOFER_PRIVATE_REVOCATION_NOT_VERIFIED')
        grants.pop();j.set(private_grants=grants)


def private_bridge_ip(value):
    require(isinstance(value,str),'RFC_BRIDGE_IP_INVALID')
    try: addr=ipaddress.IPv4Address(value)
    except (TypeError,ValueError):raise r.RFCError('RFC_BRIDGE_IP_INVALID') from None
    require(any(addr in ipaddress.IPv4Network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')),'RFC_BRIDGE_IP_NOT_PRIVATE')
    return addr


def network_membership(obj):
    rows=obj.get('NetworkSettings',{}).get('Networks') or {}
    return {name:net.get('NetworkID') for name,net in rows.items()}


def isolated_fixture_compose(spec):
    # Gofer remains on its original network. Compose owns only the fixture;
    # even a failed or interrupted compose down cannot delete the built-in bridge.
    svc=spec['services']['mailserver'];svc.pop('networks',None);svc['network_mode']='bridge'
    return spec


class Local:
    def __init__(self,j,record):self.j,self.record=j,record;self.marker=j.data['marker'];self.file=j.path.parent/'compose.json';self.cname=g.container_name(record)
    def command(self,*args): return g.docker('compose','-p',self.marker,'-f',str(self.file),*args,timeout=300)
    def gofer_bridge(self):
        obj=g.inspect(self.record,require_running=True);nets=network_membership(obj)
        require(set(nets)=={'bridge'} and bool(nets['bridge']),'RFC_GOFER_EXPECTED_STABLE_BRIDGE_REQUIRED')
        return obj,nets['bridge']
    def fixture_endpoint(self):
        ids=self.command('ps','-q','mailserver').splitlines();require(len(ids)==1,'RFC_FIXTURE_CONTAINER_AMBIGUOUS')
        obj=json.loads(g.docker('container','inspect',ids[0]))[0]
        require(obj.get('State',{}).get('Running') and obj.get('Config',{}).get('Labels',{}).get(r.LABEL)==self.marker,'RFC_FIXTURE_CONTAINER_NOT_RUN_OWNED')
        require(network_membership(obj)=={'bridge':self.j.data['bridge_id']},'RFC_FIXTURE_BRIDGE_MISMATCH')
        ip=str(private_bridge_ip(obj['NetworkSettings']['Networks']['bridge']['IPAddress']))
        return obj['Id'],ip
    def verify_binding(self):
        obj,bridge=self.gofer_bridge()
        require(obj['Id']==self.j.data.get('gofer_id') and bridge==self.j.data.get('bridge_id'),'RFC_GOFER_BRIDGE_CHANGED')
        require(self.fixture_endpoint()==(self.j.data.get('fixture_id'),self.j.data.get('fixture_ip')),'RFC_FIXTURE_ENDPOINT_CHANGED')
        require(obj['NetworkSettings']['Networks']['bridge']['IPAddress']!=self.j.data['fixture_ip'],'RFC_FIXTURE_ENDPOINT_IS_GOFER')
    def setup(self,target,email,pw):
        obj,bridge=self.gofer_bridge()
        self.j.set(transport='existing-bridge-v1',gofer_id=obj['Id'],bridge_id=bridge)
        folder=_private_folder(self.j.path.parent/'tls');certificate(folder,target.host)
        spec=isolated_fixture_compose(r.compose(target,self.marker,local=True,cert_dir=folder,initial_email=email,initial_hash=r.password_hash(pw)))
        _replace_private(self.file,json.dumps(spec).encode())
        self.j.set(local_attempted=True);self.command('up','-d')
        fid,ip=self.fixture_endpoint();self.j.set(fixture_id=fid,fixture_ip=ip)
        # DMS obtains a dynamic bridge address. Reissue only the disposable
        # certificate for that exact IP before any Gofer approval or enrollment.
        certificate(folder,target.host,ip)
        self.command('restart','mailserver')
        self.verify_binding()
        self.j.set(ca_attempted=True);g.docker('cp',str(folder/'ca.crt'),self.cname+':/usr/local/share/ca-certificates/'+self.marker+'.crt')
        g.docker('exec','-u','0',self.cname,'update-ca-certificates')
        restart_gofer(self.j.path_root,self.record,120)
        self.verify_binding()
        ports={p:int(self.command('port','mailserver',str(p)).strip().rsplit(':',1)[1]) for p in (465,587,993)}
        return Witness('127.0.0.1','127.0.0.1',ports[993],{'tls':ports[465],'starttls':ports[587]},ssl.create_default_context(cafile=str(folder/'ca.crt')))
    def admin(self,target):return r.MailAdmin(target,lambda args:self.command('exec','-T','mailserver',*args))
    def cleanup(self):
        # Fail closed, retaining the stack and journal until dependent Gofer
        # accounts, security records, CA and legacy network references are gone.
        if self.j.data.get('private_grants'):
            require(g.inspect(self.record,require_running=True)['Id']==self.j.data.get('gofer_id'),'RFC_CLEANUP_GOFER_CONTAINER_CHANGED')
            with g.fresh_private_target_admin(self.j.path_root) as admin_client:
                revoke_private_targets(admin_client,self.j)
            print('MCEL_EMAIL_RFC_PRIVATE_CLEANUP PASS',flush=True)
        if self.j.data.get('network_attempted'):
            # Backward-compatible recovery of pre-RFC12 journals. Inspect the
            # container itself, not only the network list (stale associations
            # survive removal of the Docker network object).
            name=self.marker+'_default';obj=g.inspect(self.record)
            require(obj and obj['Id']==self.j.data.get('gofer_id'),'RFC_CLEANUP_GOFER_CONTAINER_CHANGED')
            if name in network_membership(obj):
                nets=g.docker('network','ls','--filter','name=^'+name+'$','--format','{{.Name}}').splitlines()
                if name in nets:
                    info=json.loads(g.docker('network','inspect',name))[0]
                    require(info.get('Labels',{}).get(r.LABEL)==self.marker and info['Id']==network_membership(obj)[name],'RFC_CLEANUP_NETWORK_OWNERSHIP_UNVERIFIED')
                g.docker('network','disconnect','--force',name,self.cname)
            require(name not in network_membership(g.inspect(self.record)),'RFC_CLEANUP_NETWORK_STILL_ATTACHED')
            self.j.set(network_attempted=False)
        if self.j.data.get('ca_attempted'):
            require(g.inspect(self.record,require_running=True)['Id']==self.j.data.get('gofer_id'),'RFC_CLEANUP_GOFER_CONTAINER_CHANGED')
            cert='/usr/local/share/ca-certificates/'+self.marker+'.crt'
            g.docker('exec','-u','0',self.cname,'rm','-f',cert)
            g.docker('exec','-u','0',self.cname,'test','!','-e',cert)
            g.docker('exec','-u','0',self.cname,'update-ca-certificates')
            restart_gofer(self.j.path_root,self.record,120);self.j.set(ca_attempted=False)
        if self.j.data.get('local_attempted'):
            obj=g.inspect(self.record,require_running=True)
            require(self.marker+'_default' not in network_membership(obj),'RFC_CLEANUP_NETWORK_STILL_ATTACHED')
            if self.j.data.get('transport')=='existing-bridge-v1':
                require(network_membership(obj)=={'bridge':self.j.data.get('bridge_id')},'RFC_GOFER_BRIDGE_CHANGED')
            self.command('down','--volumes','--remove-orphans')
            for args in [('ps','-aq'),('volume','ls','-q'),('network','ls','-q')]:
                for label in (self.marker,self.marker+'-bootstrap'):
                    require(not g.docker(*args,'--filter','label='+r.LABEL+'='+label).strip(),'RFC_LOCAL_RESOURCE_REMAINS')
            after=g.inspect(self.record,require_running=True)
            require(after['Id']==obj['Id'] and network_membership(after)==network_membership(obj),'RFC_CLEANUP_GOFER_NETWORK_CHANGED')
            self.j.set(local_attempted=False)
        if not self.j.data.get('local_attempted'):
            for file in (self.file,*(self.j.path.parent/'tls'/x for x in ('ca.crt','cert.pem','key.pem'))): file.unlink(missing_ok=True)

class Remote:
    def __init__(self,j,token): self.j=j;d=j.data;self.c=r.Coolify(d['url'],token,d['server']);self.marker=d['marker']
    def setup(self,target,email,pw):
        d=self.j.data;self.c.probe();require(not any(x.get('name')==self.marker for x in self.c.services()),'RFC_REMOTE_PREEXISTING_RESOURCE')
        r.remote_deploy(self.c,target,self.marker,d['project'],d['environment'],email,pw,lambda rid:self.j.set(resource=rid),before_create=lambda:self.j.set(remote_attempted=True))
        return Witness(target.host,target.host,993,{'tls':465,'starttls':587})
    def admin(self,target):
        return r.bind_remote(self.c,{'resource':self.j.data['resource'],'marker':self.marker,'domain':target.domain,'host':target.host})
    def cleanup(self):
        if not self.j.data.get('remote_attempted'):return
        rows=[x for x in self.c.services() if x.get('name')==self.marker];require(len(rows)<=1,'RFC_REMOTE_CLEANUP_AMBIGUOUS')
        rid=self.j.data.get('resource')
        if rows:
            require(not rid or rid==rows[0].get('uuid'),'RFC_REMOTE_CLEANUP_UUID_MISMATCH');rid=r.validated(rows[0].get('uuid'),r.UUID,'RFC_REMOTE_CLEANUP_UUID_INVALID')
            item=self.c.request('GET','/services/'+rid);require(item.get('uuid')==rid and item.get('name')==self.marker and item.get('description')==self.marker,'RFC_REMOTE_CLEANUP_BINDING_UNVERIFIED');self.j.set(resource=rid)
            self.c.request('DELETE','/services/'+rid+'?delete_volumes=true&delete_connected_networks=true&delete_configurations=true&docker_cleanup=false')
        elif not rid:raise r.RFCError('RFC_REMOTE_CREATE_UNCERTAIN_MANUAL_RECONCILIATION')
        def absent():
            if self.c.request('GET','/services/'+rid,missing=True) is not None:return False
            for args in [('ps','-aq'),('volume','ls','-q'),('network','ls','-q')]:
                for marker in (self.marker,self.marker+'-bootstrap'):
                    if self.c.terminal(['docker',*args,'--filter','label='+r.LABEL+'='+marker]).strip():return False
            return True
        eventually(absent,180,'RFC_REMOTE_RESOURCES_REMAIN');self.j.set(remote_attempted=False)

def enrollment_payload(target,email,pw,j):
    payload=target.enrollment(email,pw)
    if j.data.get('transport')=='existing-bridge-v1':
        host=run_owned_private_host(j);payload.update(imap_host=host,smtp_host=host)
    return payload


def client(root):
    path,record=g.state(root);return g.authenticated(root,record,path)

def remove_accounts(root,j):
    c=client(root);base=j.data['baseline'];owned=set(j.data['enrollment_attempts'])
    before=c.sending_accounts()
    require(all(k in before and before[k]['email']==v for k,v in base.items()),'RFC_CLEANUP_BASELINE_CHANGED')
    for aid,row in before.items():
        if aid in base or row['email'] not in owned:continue
        require(list(x['email'] for x in before.values()).count(row['email'])==1,'RFC_CLEANUP_ACCOUNT_AMBIGUOUS')
        c.page('/settings/accounts');code,_,_=c.call('/api/accounts/'+aid,'DELETE',timeout=35);require(code in (200,202,204),'RFC_ACCOUNT_DELETE_UNVERIFIED')
    def absent():
        try: rows=client(root).sending_accounts()
        except g.GoferError:return False
        return all(k in rows and rows[k]['email']==v for k,v in base.items()) and not any(x['email'] in owned for x in rows.values())
    eventually(absent,180,'RFC_GOFER_ACCOUNT_CLEANUP_UNVERIFIED')

# Only fixed classifications are persisted. Provider HTML may echo credentials.
_ENROLL_ERRORS = frozenset(('INVALID_EMAIL_REQUEST','GOFER_SERVICE_UNAVAILABLE',
    'GOFER_PROVIDER_CONNECTION_REFUSED','GOFER_ENROLLMENT_UNCERTAIN_REFRESH',
    'GOFER_ACCOUNT_ALREADY_CONNECTED','GOFER_AUTH_RATE_LIMITED','GOFER_OWNER_LOGIN_FAILED',
    'GOFER_AUTH_SERVICE_UNAVAILABLE','GOFER_PAGE_UNAVAILABLE',
    'EMAIL_ORIGIN_DENIED','EMAIL_REQUIRES_AUTHENTICATED_HTTPS_GATEWAY'))


def enrollment_response(response, payload):
    if urlsplit(response.url).path != '/api/applications/email' or response.request.method != 'POST': return None
    q=response.request.post_data_json
    if not isinstance(q,dict) or q.get('action')!='enroll' or q.get('email')!=payload['email']:return None
    fields=g.enrollment_fields(payload)
    try: equivalent=g.enrollment_fields(q)==fields
    except (ValueError,TypeError):equivalent=False
    out={'http':response.status,'payload_matches':equivalent}
    try: data=response.json()
    except Exception: return {**out,'error':'NON_JSON_RESPONSE'}
    if not isinstance(data,dict):return {**out,'error':'INVALID_RESPONSE'}
    if data.get('ok') is True: return {**out,'ok':True}
    error=data.get('error')
    return {**out,'ok':False,'error':error if isinstance(error,str) and error in _ENROLL_ERRORS else 'OTHER_BACKEND_ERROR'}


def connection_failure_categories(raw):
    text=raw[:65536].decode('utf-8',errors='replace').lower()
    patterns={'TLS_TRUST':r'unknown authority|certificate verify failed|self.signed certificate|certificate signed by|unable to get local issuer',
              'TLS_HOSTNAME':r'certificate is valid for|hostname mismatch|not valid for|doesn.t contain any ip sans',
              'TLS_OTHER':r'tls handshake|x509:|certificate has expired|certificate is not yet valid',
              'DNS':r'no such host|name resolution|server misbehaving|name or service not known',
              'NETWORK':r'connection refused|network is unreachable|no route to host|connection reset',
              'TIMEOUT':r'timed out|timeout|deadline exceeded',
              'AUTHENTICATION':r'authentication failed|authenticationfailure|invalid credentials|auth failed|login failed|535[ -]',
              'STARTTLS':r'starttls.*(?:failed|not supported|unavailable|required)',
              'PRIVATE_TARGET':r'private (?:address|network|host|server|target)|private-target|not (?:permitted|allowed) by (?:the )?administrator|requires? (?:an? )?approval',
              'IMAP':r'imap (?:connection|login|authentication|error|test)|imap:',
              'SMTP':r'smtp (?:connection|login|authentication|error|test)|smtp:'}
    return [name for name,pattern in patterns.items() if re.search(pattern,text)]


def enrollment_preflight_diagnostic(root,payload):
    # Read-only Gofer provider connection test, never POST /api/accounts.
    try:
        c=client(root);c.page('/settings/accounts')
        start=time.monotonic()
        code,headers,raw=c.call('/api/accounts/test','POST',form=g.enrollment_fields(payload),timeout=90)
        verdict=headers.get('X-Gofer-Connection-Test')
        return {'http':code,'verdict':verdict if verdict in ('ok','failed') else 'missing_or_unknown',
                'elapsed_ms':round(1000*(time.monotonic()-start)),
                'categories':connection_failure_categories(raw)}
    except Exception as exc:
        return {'error':safe_error(exc)}


def wait_enrollment_projection(ui,email,aid,timeout=90,*,evidence=None):
    """Wait for the native status observer AND visible navigation to converge.

    Enrollment receipts settle before the post-enrollment inventory refresh.
    Do not treat a pre-enrollment snapshot as a failed account creation, and
    never substitute the backend inventory for the browser's own witness.
    """
    deadline=time.monotonic()+timeout
    facts=evidence if evidence is not None else {}
    nav=ui.nav('account:'+aid)
    while True:
        matches=[key for key,value in (ui.inventory or {}).items()
                 if value.casefold()==email.casefold()]
        facts.update(ui_exact_match_count=len(matches),
                     ui_expected_id_observed=aid in matches,
                     ui_expected_nav_visible=nav.is_visible())
        require(len(matches)<=1,'RFC_NATIVE_ACCOUNT_PROJECTION_AMBIGUOUS')
        require(not matches or matches[0]==aid,'RFC_NATIVE_ACCOUNT_PROJECTION_ID_MISMATCH')
        if facts['ui_expected_id_observed'] and facts['ui_expected_nav_visible']:
            return aid
        remaining=deadline-time.monotonic()
        require(remaining>0,'RFC_NATIVE_ACCOUNT_PROJECTION_TIMEOUT')
        # Playwright must pump browser response callbacks during the wait.
        ui.page.wait_for_timeout(min(250,max(1,int(remaining*1000))))


def enroll(browser,root,j,payload,report=None):
    email=payload['email'];before=client(root).sending_accounts();require(not any(x['email'].casefold()==email.casefold() for x in before.values()),'RFC_ACCOUNT_ALREADY_ENROLLED')
    j.data['enrollment_attempts'].append(email);j.save()
    ctx=new_context(browser,ORIGIN,viewport={'width':1400,'height':850})
    try:
        ui=NativeUI(ctx);ui.choose('add');ui.button('Advanced').click();ui.button('Other').click();form=ui.form('enroll-other')
        for k,v in payload.items():
            if k in ('action','provider'):continue
            field=form.locator('[name='+k+']')
            if k.endswith('_tls_mode'):field.select_option(str(v))
            else:field.fill(str(v))
        observed=[];requests=[]
        def observe_request(request):
            try:
                if urlsplit(request.url).path=='/api/applications/email' and request.method=='POST':
                    q=request.post_data_json
                    if isinstance(q,dict) and q.get('action')=='enroll' and q.get('email')==email:requests.append(request)
            except Exception:pass
        def observe(response):
            try:
                if urlsplit(response.url).path=='/api/applications/email' and response.request.method=='POST':observed.append(response)
            except Exception:pass
        ui.page.on('request',observe_request);ui.page.on('response',observe)
        try:
            ui.act('enroll-other',form.locator('button[type=submit]').click,timeout=90000)
        except Exception:
            # Do not retry enrollment: its create may already have committed.
            results=[];observer_errors=0
            for response in observed:
                try:
                    result=enrollment_response(response,payload)
                    if result is not None:results.append(result)
                except Exception:observer_errors+=1
            facts={'smtp_mode':payload['smtp_tls_mode'],'responses':results[-3:],
                   'enrollment_requests':len(requests),'observer_errors':observer_errors}
            facts['gofer_connection_test']=enrollment_preflight_diagnostic(root,payload)
            try:
                current=client(root).sending_accounts()
                facts['new_exact_account_count']=sum(aid not in before and row['email'].casefold()==email.casefold() for aid,row in current.items())
            except Exception as exc: facts['inventory_error']=safe_error(exc)
            if report is not None:
                report.data.setdefault('enrollment_diagnostics',[]).append(facts);report.save()
            print('MCEL_EMAIL_RFC_ENROLLMENT_DIAGNOSTIC '+json.dumps(facts,sort_keys=True),flush=True)
            raise
        finally:
            ui.page.remove_listener('request',observe_request);ui.page.remove_listener('response',observe)
        def enrolled():
            rows=client(root).sending_accounts();matches=[aid for aid,x in rows.items() if x['email']==email and aid not in before];require(len(matches)<=1,'RFC_ENROLLMENT_AMBIGUOUS');return matches[0] if matches else None
        facts={'smtp_mode':payload['smtp_tls_mode'],'backend_account_observed':False,'projection':'pending'}
        try:
            aid=eventually(enrolled,90,'RFC_NATIVE_ENROLLMENT_NOT_OBSERVED')
            facts['backend_account_observed']=True
            wait_enrollment_projection(ui,email,aid,evidence=facts)
            facts['projection']='verified'
            return aid,email,{}
        except Exception as exc:
            facts.update(projection='failed',error=safe_error(exc))
            raise
        finally:
            if report is not None:
                report.data.setdefault('enrollment_projection',[]).append(facts);report.save()
            print('MCEL_EMAIL_RFC_ENROLLMENT_PROJECTION '+json.dumps(facts,sort_keys=True),flush=True)
    finally:ctx.close()

def independent(w,email,pw,tag,subject,role,sender,recipient,timeout,attachments_expected=False):
    def check():
        hits=[x for x in w.matches(email,pw,tag,subject=subject) if x[0]==role and {a.casefold() for _,a in getaddresses([str(x[3].get('From','')),str(x[3].get('To',''))])}=={sender,recipient}]
        require(len(hits)<=1,'RFC_DUPLICATE_PROVIDER_MESSAGE')
        if hits and attachments_expected:verify_attachment_parts(hits[0][3],attachment_fixtures(tag))
        return hits[0] if hits else None
    return eventually(check,timeout,'RFC_PROVIDER_MESSAGE_NOT_OBSERVED')

def record_forward_delivery_on_failure(report,w,pws,sender,recipient):
    """Independent read-only witness before fixture cleanup, even when local
    hydration failed. Do not change the original failure or expose message data."""
    if report.data['mutations'].get('forward')!='UI_ACKNOWLEDGED': return
    tag=report.run_id;subject='MCEL functional '+tag;body='MCEL disposable '+tag+' forward'
    record_exact_delivery_witness(report,w,pws,sender,recipient,subject,body,'forward_delivery_failure_witness','MCEL_EMAIL_RFC_FORWARD_WITNESS')

def record_live_update_delivery_witness(report,w,pws,sender,recipient):
    # Even an unacknowledged attempted send may already have committed.
    # Only inspect the exact disposable message, never resend it.
    if 'live-update' not in report.data['mutations']: return
    tag=report.run_id
    record_exact_delivery_witness(report,w,pws,sender,recipient,'MCEL live update '+tag,'MCEL disposable '+tag+' update','live_update_delivery_witness','MCEL_EMAIL_RFC_LIVE_UPDATE_WITNESS')

def record_exact_delivery_witness(report,w,pws,sender,recipient,subject,body,field,prefix):
    tag=report.run_id
    facts={'status':'UNAVAILABLE','scope':'independent recipient IMAP BODY.PEEK'}
    try:
        hits=[x for x in w.matches(recipient,pws[recipient],tag,subject=subject) if x[0]=='inbox']
        facts['exact_subject_count']=len(hits)
        matches=[x for x in hits if message_matches({'subject':str(x[3].get('Subject','')),'from':str(x[3].get('From','')),'to':str(x[3].get('To','')),'body':g.body_text(x[3])},sender,recipient,subject,body)]
        facts['exact_envelope_body_count']=len(matches)
        facts['status']='VERIFIED' if len(hits)==len(matches)==1 else ('ABSENT' if not hits else 'AMBIGUOUS_OR_MISMATCH')
    except Exception as exc:
        facts['error']=safe_error(exc)
    report.data[field]=facts;report.save()
    print(prefix+' '+json.dumps(facts,sort_keys=True),flush=True)

def folder_snapshot_ids(request, result, account, source, tag, subject, old_id):
    """Complete scoped response proving absence, not an optimistic empty UI.

    A normal autonomous reload may be unfiltered. Only accept that alternative
    if the entire folder is represented, not merely its first page.
    """
    if (request.get('account') != account or request.get('folder') != source
            or request.get('query') not in (tag, '') or request.get('offset', 0) != 0):
        return None
    rows=result.get('messages')
    if (not isinstance(rows,list) or result.get('truncated') is not False
            or result.get('total') != len(rows) or result.get('available') != len(rows)):
        return None
    if any(not isinstance(x,dict) or str(x.get('account'))!=account
           or not x.get('id') or x.get('unavailable') or not isinstance(x.get('subject'),str)
           or str(x['id'])==str(old_id) or x['subject']==subject for x in rows):
        return None
    ids=[str(x['id']) for x in rows]
    if len(set(ids))!=len(ids):return None
    # The run tag may also match other legitimate run-owned messages.
    # The exact ID and exact subject checks above prove fixture absence.
    return ids


def record_folder_ui(report,lane,facts):
    report.data.setdefault('folder_ui_observations',{})[lane]=facts;report.save()
    print('MCEL_EMAIL_RFC_FOLDER_UI '+json.dumps({'stage':lane,**facts},sort_keys=True),flush=True)


def observe_folder_ui(report,lane,ui,account,source,subject,tag,old_id,after,timeout=90):
    """Witness the autonomous response and rendered source without navigation,
    Search, sync, prefetch, or another mutation. Record sanitized failure facts.
    """
    key='folder:'+json.dumps([account,source],separators=(',',':'))
    deadline=time.monotonic()+timeout
    facts={'scope':'autonomous source projection','completed_scoped_snapshots':0,
           'complete_absence_snapshot':False,'browser':{}}
    try:
        while True:
            snapshots=[(q,r) for q,r in ui.completed_searches
                       if q.get('account')==account and q.get('folder')==source]
            facts['completed_scoped_snapshots']=len(snapshots)
            facts['queries']={'fixture':sum(q.get('query')==tag for q,_ in snapshots),
                              'unfiltered':sum(q.get('query')=='' for q,_ in snapshots),
                              'other':sum(q.get('query') not in (tag,'') for q,_ in snapshots)}
            # Only the newest completed scoped snapshot may witness the UI.
            # Never select an earlier empty result after a newer stale result.
            ids=None
            if snapshots:
                q,r=snapshots[-1];ids=folder_snapshot_ids(q,r,account,source,tag,subject,old_id)
                facts['latest_snapshot']={'total':r.get('total'),'available':r.get('available'),
                    'truncated':r.get('truncated'),'rows':len(r.get('messages',[])),
                    'fixture_present':any(str(x.get('id'))==str(old_id) or x.get('subject')==subject for x in r.get('messages',[]))}
            facts['complete_absence_snapshot']=ids is not None
            facts['browser']=ui.frame.evaluate('''([account,folder,oldId,subject,ids,after])=>{
                const a=window.__mcelEmail.app,rows=a.readState('state:messages');
                const holder=document.querySelector('[data-collection="surface-node:email.message-list"]');
                const keys=holder?[...holder.querySelectorAll('[data-record-key]')].map(x=>x.getAttribute('data-record-key')):[];
                const rowIds=Array.isArray(rows)?rows.map(x=>String(x.id)):null;
                const refresh=a.receipts().filter(x=>x.sequence>after&&x.intentId==='intent:refresh');
                return {visible_document:!document.hidden,mail_view:a.readState('state:mail-view')==='mail',
                    expected_account:a.readState('state:selected-account')===account,
                    expected_folder:a.readState('state:selected-folder')===folder,
                    list_visible:!!holder?.getClientRects().length&&(holder?.checkVisibility?.()??true),
                    list_box:holder?{width:Math.round(holder.getBoundingClientRect().width),height:Math.round(holder.getBoundingClientRect().height),display:getComputedStyle(holder).display,visibility:getComputedStyle(holder).visibility,hidden_ancestor:!!holder.closest('[hidden]')}:null,
                    state_fixture_present:Array.isArray(rows)?rows.some(x=>String(x.id)===oldId||x.subject===subject):null,
                    dom_fixture_present:keys.includes(oldId),state_rows:rowIds?.length??null,dom_rows:keys.length,
                    refresh_receipts:refresh.length,completed_refresh_receipts:refresh.filter(x=>x.disposition==='completed').length,
                    state_matches_snapshot:ids!==null&&JSON.stringify(rowIds)===JSON.stringify(ids),
                    dom_matches_snapshot:ids!==null&&JSON.stringify(keys)===JSON.stringify(ids)};
            }''',["account:"+account,key,str(old_id),subject,ids,after])
            b=facts['browser']
            if (ids is not None and all(b.get(k) is True for k in ('visible_document','mail_view','expected_account','expected_folder','list_visible','state_matches_snapshot','dom_matches_snapshot'))
                    and b.get('state_fixture_present') is False and b.get('dom_fixture_present') is False
                    and b.get('completed_refresh_receipts',0)>0):
                facts['status']='VERIFIED';return
            require(time.monotonic()<deadline,'FOLDER_AUTONOMOUS_UI_REFRESH_NOT_OBSERVED')
            ui.page.wait_for_timeout(250)
    except Exception as exc:
        facts['status']='UNVERIFIED';facts['error']=safe_error(exc);raise
    finally:
        record_folder_ui(report,lane,facts)


def rfc_local_membership(c,account,ae,be,subject,body,tag,mid,expected,source):
    from tools.mcel_email_gofer_functional import local_observation
    # local_observation examines all matching cached originals, and rejects a
    # content mismatch or duplicate exact subject. A different message with
    # the same campaign tag is not the fixture. An uncached candidate cannot
    # prove absence, so wait for autonomous hydration rather than fetching it.
    if source:
        obs=local_observation(c,account,source,ae,be,subject,body,tag)
        if obs['uncached'] or obs['match']:return None
    obs=local_observation(c,account,expected or 'all',ae,be,subject,body,tag)
    if expected is None:
        return True if not obs['uncached'] and not obs['match'] else None
    if obs['match']:
        require(obs['match'][1]==mid,'FOLDER_LOCAL_MESSAGE_ID_CHANGED')
        return obs['match'][0]
    return None


def wait_local(c,*args,timeout):
    deadline=time.monotonic()+timeout
    while True:
        result=rfc_local_membership(c,*args)
        if result:return result
        require(time.monotonic()<deadline,'LOCAL_FOLDER_MEMBERSHIP_NOT_OBSERVED')
        time.sleep(min(2,max(0,deadline-time.monotonic())))


def observe_membership_with_recovery(report,lane,c,args,timeout,root):
    # Never replay a mutation. Reconnect at most once, and only on a read
    # transport exception using the existing identity-checked recovery gate.
    deadline=time.monotonic()+timeout
    try:return c,wait_local(c,*args,timeout=timeout)
    except OSError:
        if root is None:raise
        recovery=recover_gofer(root)
        report.data.setdefault('folder_read_recovery',{})[lane]=recovery;report.save()
        c=client(root)
        require(time.monotonic()<deadline,'LOCAL_FOLDER_MEMBERSHIP_NOT_OBSERVED')
        return c,wait_local(c,*args,timeout=max(0,deadline-time.monotonic()))


def folder_flags(report,browser,c,pair,w,pws,timeout,*,root=None):
    from playwright.sync_api import Error as BrowserError
    (a,ae,_),(b,be,_)=pair;tag=report.run_id;subject='MCEL RFC folder '+tag;body='MCEL disposable '+tag+' folders'
    with report.stage('rfc-folder-fixture-send'):
        baseline=outgoing_snapshot(c,a)
        with native(browser,pair) as ui:ui.send(report,'folder-fixture',a,ae,be,subject,body)
    lid,mid=observe_delivery(report,'rfc-folder-fixture-receive',c,b,'inbox',ae,be,subject,body,tag,timeout,outgoing=outgoing_observer(report,'folder-fixture',c,a,subject,baseline))
    def rolecheck(role,seen=None):
        def witness():
            hits=w.matches(be,pws[be],tag,subject=subject)
            if role is None:return not hits
            rows=[x for x in hits if x[0]!='all']
            return len(rows)==1 and rows[0][0]==role and str(rows[0][3].get('Message-ID','')).strip('<>')==mid and (seen is None or rows[0][4]==seen)
        eventually(witness,timeout,'RFC_PROVIDER_FOLDER_OR_FLAG_NOT_OBSERVED')
    with report.stage('rfc-independent-read-unread'):
        rolecheck('inbox',False)
        with native(browser,pair) as ui:
            row=ui.find(b,'inbox',ae,be,subject,body,tag,timeout);require(row and str(row['id'])==str(lid),'RFC_WRONG_LOCAL_MESSAGE');rolecheck('inbox',True)
            form=ui.form('flag');form.locator('[name=kind]').select_option('read');ui.act('flag',form.locator('button[type=submit]').click);rolecheck('inbox',False)
    report.data['coverage_limits']['read-unread-flag-independent-witness']='PASS_TESTED_FIXTURE';report.save()
    operations=[('inbox','spam','junk','move-message'),('spam','inbox','inbox','move-message'),('inbox','trash','trash','trash-message'),('trash','inbox','inbox','restore-message'),('inbox','trash','trash','trash-message'),('trash',None,None,'permanent-delete')]
    for step,(source,dest,role,intent) in enumerate(operations):
        lane='rfc-folder-'+str(step)+'-'+source+'-'+str(dest)
        # One mutation attempt only. If UI admission fails, don't guess its
        # result or repeat the operation. Cleanup still runs on failure.
        with native(browser,pair) as ui:
            with report.stage(lane+'-submission'):
                row=ui.find(b,source,ae,be,subject,body,tag,timeout);require(row and str(row['id'])==str(lid),'RFC_WRONG_LOCAL_MESSAGE')
                if intent=='move-message':
                    form=ui.form(intent);form.locator('[name=target]').select_option(dest);click=form.locator('button[type=submit]').click
                elif intent=='permanent-delete':
                    form=ui.form(intent);form.locator('[name=confirmation]').fill('DELETE');click=form.locator('button[type=submit]').click
                else:click=ui.frame.locator('button[data-intent="intent:'+intent+'"]:visible').click
                ui.page.bring_to_front();after=ui.sequence();ui.completed_searches=[];ui.search_jobs.clear()
                report.attempt(lane);ui.act(intent,click,confirm=intent=='permanent-delete');report.confirmed(lane)
            old_id=lid
            with report.stage(lane+'-independent-provider'):
                rolecheck(role)
            with report.stage(lane+'-local-membership'):
                c,lid=observe_membership_with_recovery(report,lane,c,(b,ae,be,subject,body,tag,mid,dest,source),timeout,root)
            try:
                with report.stage(lane+'-autonomous-ui'):
                    observe_folder_ui(report,lane,ui,b,source,subject,tag,old_id,after)
            except (Blocked,BrowserError) as exc:
                if isinstance(exc,Blocked) and str(exc)!='FOLDER_AUTONOMOUS_UI_REFRESH_NOT_OBSERVED':raise
                # Keep the failed stage. Only local + remote verification can
                # authorize moving to the next operation on this identity.
                pass
    with report.stage('rfc-folder-final-deletion-and-sender-copy'):
        from tools.mcel_email_gofer_functional import local_observation
        rolecheck(None)
        require(local_observation(c,a,'sent',ae,be,subject,body,tag)['match'],'RFC_FOLDER_SENDER_COPY_MISSING')
        with native(browser,pair) as ui:
            require(ui.search(b,'trash',subject,tag)==[],'RFC_DELETED_MESSAGE_RENDERED_IN_TRASH')
    # Keep transport and UI coverage distinct. A UI failure is never a PASS.
    report.data['coverage_limits']['rfc-folder-provider-and-local']='PASS_TESTED_FIXTURE'
    report.data['coverage_limits']['move-delete-native-mcel']=('PASS_TESTED_FIXTURE' if all(report.data['checks']['rfc-folder-'+str(i)+'-'+src+'-'+str(dst)+'-autonomous-ui']['status']=='PASS' for i,(src,dst,_,_) in enumerate(operations)) else 'INCOMPLETE_UI_PROJECTION');report.save()


def persistence_checks(args,root,report,browser,record,pair,emails):
    """Authorization is not a request to interrupt the user's workspace."""
    from tools.mcel_email_gofer_functional import local_observation
    def witness():
        with native(browser,pair):pass
        tag=report.run_id
        require(local_observation(client(root),pair[1][0],'inbox',emails[0],emails[1],'MCEL attachment '+tag,'MCEL disposable attachment '+tag,tag)['match'],'RFC_PERSISTENCE_ATTACHMENT_MISSING')
    with report.stage('rfc-fresh-browser-persistence'):
        witness()
    for name,requested,authorized,operation in (
        ('cli',args.test_cli_restart_persistence,args.authorize_cli_restart,lambda:restart_cli(root,args.timeout)),
        ('gofer',args.test_gofer_restart_persistence,args.authorize_gofer_restart,lambda:restart_gofer(root,record,args.timeout)),
    ):
        key='rfc-'+name+'-restart-persistence'
        if not requested: continue
        require(authorized,'RFC_RESTART_NOT_AUTHORIZED')
        with report.stage(key):
            operation();witness()
        report.data['coverage_limits'][key]='PASS_TESTED_FIXTURE';report.save()


def recover_gofer(root):
    # Detect a partial patch installation before any fixture mutation. Do not
    # silently skip the authorized recovery or restart through a fallback.
    recovery = getattr(g, 'recover_published_endpoint', None)
    require(callable(recovery), 'RFC_GOFER_RECOVERY_PATCH_REQUIRED')
    return recovery(root)


def preflight(root,report):
    with report.stage('rfc-preflight-installed-cutover'):
        require(g.local_store_mode(root),'RFC_INSTALLED_GOFER_CUTOVER_REQUIRED')
    with report.stage('rfc-preflight-published-endpoint'):
        report.data['gofer_preflight_recovery']=recover_gofer(root);report.save()
    with report.stage('rfc-preflight-container-health'):
        _,record=g.state(root);gofer_witness(root)
    with report.stage('rfc-preflight-owner-session'):
        c=client(root)
    return record,c


def run(args,root,report):
    if getattr(args,'only_folders',False):
        report.data['scope']='RFC SMTP/IMAP folder and flag phase only; no Atomic interoperability';report.save()
    record,c=preflight(root,report)
    tag=report.run_id;marker='mc-rfc-'+tag;token=None;adapter=None;w=None;pws={};j=None
    try:
        if args.suite=='yahoo':
            emails=[input('Dedicated Yahoo test mailbox '+x+': ').strip().lower() for x in ('A','B')]
            require(len(set(emails))==2 and all(r.ADDRESS.fullmatch(x) for x in emails),'RFC_DISTINCT_MAILBOXES_REQUIRED')
            pws={x:getpass('Application password for '+x+': ').replace(' ','') for x in emails};w=Witness('imap.mail.yahoo.com','smtp.mail.yahoo.com',993,{'tls':465,'starttls':587})
            d={}
        else:
            domain=('rfc-'+tag+'.test') if args.suite=='docker' else input('Dedicated test mail domain: ').strip().lower()
            host='mail.'+domain if args.suite=='docker' else input('Dedicated mail hostname (DNS and TLS ready): ').strip().lower();target=r.Target(domain,host)
            emails=[x+'-'+tag+'@'+domain for x in ('a','b','c')];pws={x:r.new_password() for x in emails};d={'domain':domain,'host':host}
            if args.suite=='coolify':
                d.update(url=input('Coolify HTTPS URL: ').strip(),server=input('Server UUID: ').strip(),project=input('Project UUID: ').strip(),environment=input('Environment UUID: ').strip());token=getpass('Coolify API token: ')
        baseline={k:v['email'] for k,v in c.sending_accounts().items()};require(not set(emails)&set(baseline.values()),'RFC_PREEXISTING_ACCOUNT')
        j=Journal(root,tag,{'tag':tag,'marker':marker,'suite':args.suite,'emails':emails,'baseline':baseline,'enrollment_attempts':[],**d});j.path_root=root
        if args.suite!='yahoo':
            with report.stage('rfc-run-owned-server-provision'):
                adapter=Local(j,record) if args.suite=='docker' else Remote(j,token);w=adapter.setup(target,emails[0],pws[emails[0]])
                eventually(lambda:(w.accepted(emails[0],pws[emails[0]]),True)[1],args.timeout,'RFC_MAIL_SERVER_NOT_READY')
            with report.stage('rfc-administrative-reset-external-identity'):
                # Independent fixture operator provisions B and C. The reset API
                # is given only B's address and replacement credential, never P1.
                admin=adapter.admin(target);admin.add(emails[1],pws[emails[1]]);admin.add(emails[2],pws[emails[2]])
                eventually(lambda:(w.accepted(emails[1],pws[emails[1]]),w.accepted(emails[2],pws[emails[2]]),True)[2],args.timeout,'RFC_EXTERNAL_IDENTITIES_NOT_READY')
                msg=EmailMessage();msg['From']=emails[2];msg['To']=emails[1];msg['Subject']='MCEL RFC control '+tag;msg.set_content('MCEL disposable '+tag+' control')
                with w.smtp(emails[2],pws[emails[2]],'tls') as s: require(not s.send_message(msg),'RFC_CONTROL_SEND_FAILED')
                independent(w,emails[1],pws[emails[1]],tag,str(msg['Subject']),'inbox',emails[2],emails[1],args.timeout)
                old=pws[emails[1]];new=r.new_password();admin.reset(emails[1],new)
                eventually(lambda:(w.accepted(emails[1],new),w.rejected(emails[1],old))[1],args.timeout,'RFC_PASSWORD_REPLACEMENT_NOT_OBSERVED')
                pws[emails[1]]=new;w.accepted(emails[2],pws[emails[2]])
                independent(w,emails[1],new,tag,str(msg['Subject']),'inbox',emails[2],emails[1],args.timeout)
                require(admin.identities()==set(emails),'RFC_UNRELATED_IDENTITY_CHANGED')
        with report.stage('rfc-independent-protocol-authentication'):
            for email in emails[:2]:w.accepted(email,pws[email])
        if args.suite=='docker':
            with report.stage('rfc-gofer-private-target-approval'):
                # Host witness is not a Gofer policy witness. Exercise the
                # same native security workflow used by the earlier bakeoff.
                require(j.data.get('ca_attempted'),'RFC_GOFER_PRIVATE_FIXTURE_NOT_BOUND');adapter.verify_binding()
                probe_payloads=[enrollment_payload(r.Target(domain,host,smtp_port=port,smtp_mode=mode),email,pws[email],j) for email,port,mode in zip(emails,(465,587),('tls','starttls'))]
                before=[enrollment_preflight_diagnostic(root,payload) for payload in probe_payloads]
                report.data['gofer_private_target_preflight_before']=before;report.save()
                if not all(x.get('verdict')=='ok' for x in before):
                    require(all(x.get('http')==200 and x.get('verdict') in ('ok','failed') for x in before),'RFC_GOFER_NATIVE_TEST_UNAVAILABLE')
                    approve_private_targets_fresh(root,j,report)
                adapter.verify_binding()
                after=[enrollment_preflight_diagnostic(root,payload) for payload in probe_payloads]
                report.data['gofer_private_target_preflight_after']=after;report.save()
                print('MCEL_EMAIL_RFC_PRIVATE_TARGET '+json.dumps({'before':before,'after':after},sort_keys=True),flush=True)
                require(all(x.get('http')==200 and x.get('verdict')=='ok' for x in after),'RFC_GOFER_NATIVE_PROTOCOL_PREFLIGHT_FAILED')
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser,_=launch_semantic_browser(p)
            try:
                with report.stage('rfc-native-enrollment-two-smtp-modes'):
                    pair=[]
                    for idx,email in enumerate(emails[:2]):
                        if args.suite=='docker':adapter.verify_binding()
                        mode=('tls','starttls')[idx];port=(465,587)[idx]
                        if args.suite=='yahoo':payload=dict(action='enroll',provider='other',email=email,password=pws[email],username=email,imap_host=w.ih,imap_port=993,imap_tls_mode='tls',smtp_host=w.sh,smtp_port=port,smtp_tls_mode=mode)
                        else:payload=enrollment_payload(r.Target(domain,host,smtp_port=port,smtp_mode=mode),email,pws[email],j)
                        pair.append(enroll(browser,root,j,payload,report))
                c=client(root)
                if getattr(args,'only_folders',False):
                    folder_flags(report,browser,c,pair,w,pws,args.timeout,root=root)
                else:
                    try:
                        core(report,browser,c,pair,args.timeout,90,continue_after_live_update_failure=True)
                    except Exception:
                        record_forward_delivery_on_failure(report,w,pws,emails[0],emails[1])
                        raise
                    finally:
                        record_live_update_delivery_witness(report,w,pws,emails[0],emails[1])
                    attachments(report,browser,c,pair,args.timeout)
                    with report.stage('rfc-independent-delivery-and-attachment-witnesses'):
                        for subject,sender,recipient in [('MCEL functional '+tag,emails[0],emails[1]),('Re: MCEL functional '+tag,emails[1],emails[0]),('MCEL attachment '+tag,emails[0],emails[1])]:
                            independent(w,recipient,pws[recipient],tag,subject,'inbox',sender,recipient,args.timeout,subject.startswith('MCEL attachment'))
                    folder_flags(report,browser,c,pair,w,pws,args.timeout,root=root)
                    persistence_checks(args,root,report,browser,record,pair,emails)
            finally:browser.close()
    except BaseException as exc:report.check('campaign','FAIL',error=safe_error(exc))
    finally:
        if j:
            cleanup(root,report,j,adapter,w,pws)
    return report.finish()

def cleanup(root,report,j,adapter,w,pws):
    ok=True
    try:
        with report.stage('cleanup-gofer-enrollments'):
            report.data['gofer_cleanup_recovery']=recover_gofer(root);report.save()
            remove_accounts(root,j)
    except BaseException:ok=False
    try:
        with report.stage('cleanup-provider-resources'):
            require(ok,'RFC_PROVIDER_CLEANUP_DEFERRED_GOFER_ENROLLMENTS_UNVERIFIED')
            if j.data['suite']=='yahoo':
                for email in j.data['emails']:w.cleanup(email,pws[email],j.data['tag'],j.data['emails'])
            elif adapter:adapter.cleanup()
            else:require(not j.data.get('local_attempted') and not j.data.get('remote_attempted'),'RFC_CLEANUP_ADAPTER_MISSING')
    except BaseException:ok=False
    j.set(cleanup_verified=ok)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--suite',choices=('docker','coolify','yahoo'),default='docker');p.add_argument('--authorize-disposable-writes',action='store_true');p.add_argument('--authorize-cli-restart',action='store_true');p.add_argument('--authorize-gofer-restart',action='store_true');p.add_argument('--test-cli-restart-persistence',action='store_true',help='Explicitly request a disruptive Main Computer restart test');p.add_argument('--test-gofer-restart-persistence',action='store_true',help='Explicitly request a deliberate Gofer restart test');p.add_argument('--only-folders',action='store_true',help='Provision/enroll fresh identities and run only the RFC flag/folder phase');p.add_argument('--cleanup');p.add_argument('--timeout',type=int,default=300);a=p.parse_args(argv)
    if not (a.authorize_disposable_writes and a.authorize_gofer_restart):p.error('explicit disposable writes and Gofer restart authorization required for fixture setup, cleanup and bounded recovery')
    if a.test_cli_restart_persistence and not a.authorize_cli_restart:p.error('CLI restart test requires explicit CLI restart authorization')
    if a.cleanup and (a.test_cli_restart_persistence or a.test_gofer_restart_persistence or a.only_folders):p.error('cleanup does not execute functional tests')
    if a.only_folders and (a.test_cli_restart_persistence or a.test_gofer_restart_persistence):p.error('folder-only phase does not execute restart persistence tests')
    root=Path.cwd().resolve()
    with g._auth_lock(_private_folder(g.private_state(root).parent/'functional-acceptance-lock')/'lock'):
        if a.cleanup:
            j=Journal(root,a.cleanup);j.path_root=root;report=Report(root,'cleanup-'+j.data['suite'],secrets.token_hex(12));report.data['source_run']=a.cleanup;report.save();_,record=g.state(root);adapter=w=None;pws={}
            if j.data['suite']=='docker':adapter=Local(j,record)
            elif j.data['suite']=='coolify':adapter=Remote(j,getpass('Coolify API token: '))
            else:
                w=Witness('imap.mail.yahoo.com','smtp.mail.yahoo.com',993,{'tls':465,'starttls':587});pws={x:getpass('Application password for '+x+': ').replace(' ','') for x in j.data['emails']}
            cleanup(root,report,j,adapter,w,pws);return report.finish()
        report=Report(root,a.suite)
        try:return run(a,root,report)
        except BaseException as exc:report.check('preflight','FAIL',error=safe_error(exc));return report.finish()
if __name__=='__main__':raise SystemExit(main())
