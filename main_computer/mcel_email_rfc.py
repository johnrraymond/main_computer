"""RFC mailbox administration. Infrastructure authority is never a mail credential.

Only explicit operations on a server deployed/registered by this installation.
No generic remote terminal exposed by the email API. Never echo API responses.
"""
from __future__ import annotations
import base64
import hashlib
import json
import re
import secrets
import shlex
import ssl
import time
import threading
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlencode
from urllib.request import Request, build_opener, ProxyHandler, HTTPSHandler
from urllib.error import HTTPError
from main_computer import gofer_service as g
from main_computer.auth_bootstrap import _private_folder, _replace_private, _load_json, _protect

IMAGE = 'ghcr.io/docker-mailserver/docker-mailserver:15.1.0'
LABEL = 'com.main-computer.rfc-mail'
IDENT = re.compile(r'[a-z0-9][a-z0-9-]{0,62}\Z')
UUID = re.compile(r'[A-Za-z0-9-]{8,80}\Z')
HOST = re.compile(r'(?=.{1,253}\Z)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}\Z')
ADDRESS = re.compile(r'[a-z0-9][a-z0-9._+-]{0,63}@[a-z0-9.-]{1,253}\Z')

class RFCError(g.GoferError): pass

def require(ok, code):
    if not ok: raise RFCError(code)

def validated(value, pattern, code):
    require(isinstance(value,str) and pattern.fullmatch(value),code)
    return value

def address(value, domain):
    validated(value, ADDRESS, 'EMAIL_RFC_ADDRESS_INVALID')
    require(value.rsplit('@',1)[1]==domain,'EMAIL_RFC_DOMAIN_MISMATCH')
    return value

@dataclass(frozen=True)
class Target:
    domain: str
    host: str
    imap_port: int = 993
    smtp_port: int = 465
    smtp_mode: str = 'tls'
    def __post_init__(self):
        validated(self.domain, HOST,'EMAIL_RFC_DOMAIN_INVALID')
        validated(self.host, HOST,'EMAIL_RFC_HOST_INVALID')
        require(type(self.imap_port) is int and 1<=self.imap_port<=65535 and type(self.smtp_port) is int and 1<=self.smtp_port<=65535 and self.smtp_mode in ('tls','starttls'),'EMAIL_RFC_PORT_INVALID')
    def enrollment(self, email, password):
        address(email,self.domain)
        return dict(action='enroll',provider='other',email=email,password=password,username=email,
                    imap_host=self.host,imap_port=self.imap_port,imap_tls_mode='tls',smtp_host=self.host,smtp_port=self.smtp_port,smtp_tls_mode=self.smtp_mode)

# Dovecot/DMS file provisioner uses SHA512-CRYPT. Generate locally so a remote
# terminal request/audit log never contains the plaintext mailbox password.
_C64='./0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
def password_hash(password, salt=None, rounds=10000):
    p=password.encode('utf-8'); salt=salt or secrets.token_hex(8)
    require(0<len(p)<=256 and re.fullmatch(r'[./0-9A-Za-z]{1,16}',salt) and 5000<=rounds<=100000,'EMAIL_RFC_HASH_INPUT_INVALID')
    s=salt.encode(); H=lambda x:hashlib.sha512(x).digest()
    alt=H(p+s+p); a=hashlib.sha512(p+s)
    a.update((alt*((len(p)+63)//64))[:len(p)])
    n=len(p)
    while n:
        a.update(alt if n&1 else p); n>>=1
    digest=a.digest(); pd=H(p*len(p)); pp=(pd*((len(p)+63)//64))[:len(p)]
    sd=H(s*(16+digest[0])); ss=(sd*((len(s)+63)//64))[:len(s)]
    for i in range(rounds):
        h=hashlib.sha512(); h.update(pp if i&1 else digest)
        if i%3: h.update(ss)
        if i%7: h.update(pp)
        h.update(digest if i&1 else pp); digest=h.digest()
    def encode(a,b,c,n):
        w=(a<<16)|(b<<8)|c; out=''
        for _ in range(n): out+=_C64[w&63]; w>>=6
        return out
    order=[(0,21,42),(22,43,1),(44,2,23),(3,24,45),(25,46,4),(47,5,26),(6,27,48),(28,49,7),(50,8,29),(9,30,51),(31,52,10),(53,11,32),(12,33,54),(34,55,13),(56,14,35),(15,36,57),(37,58,16),(59,17,38),(18,39,60),(40,61,19),(62,20,41)]
    return '{SHA512-CRYPT}$6$rounds='+str(rounds)+'$'+salt+'$'+''.join(encode(digest[a],digest[b],digest[c],4) for a,b,c in order)+encode(0,0,digest[63],2)

def new_password(): return secrets.token_urlsafe(36)

# Use DMS's documented file provisioner, modifying exactly one account, preserving
# any additional userdb fields and all unrelated records. A generated password
# hash is the only credential sent to the administrative terminal API.
_MUTATE = r'''
set -eu
op="$1"; addr="$2"; hash="$3"
f=/tmp/docker-mailserver/postfix-accounts.cf
umask 077
exec 9>/tmp/docker-mailserver/.mc-rfc-account.lock
flock -x 9
[ -f "$f" ] || touch "$f"
[ ! -L "$f" ]
count=$(awk -F'|' -v a="$addr" '$1==a {n++} END {print n+0}' "$f")
case "$op:$count" in
 add:0) if [ -f /tmp/docker-mailserver/postfix-virtual.cf ]; then
   awk -v a="$addr" '$1==a {found=1} END {exit found?1:0}' /tmp/docker-mailserver/postfix-virtual.cf
 fi;;
 reset:1) ;; *) exit 41;;
esac
out=$(mktemp "${f}.mc.XXXXXX"); trap 'rm -f "$out"' EXIT
awk -F'|' -v OFS='|' -v a="$addr" -v h="$hash" '$1==a {$2=h} {print}' "$f" > "$out"
if [ "$op" = add ]; then printf '%s|%s\n' "$addr" "$hash" >> "$out"; fi
chmod --reference="$f" "$out"; chown --reference="$f" "$out"
mv -f "$out" "$f"
printf 'MC_RFC_MUTATED\n'
'''
_LIST = r'''set -eu; f=/tmp/docker-mailserver/postfix-accounts.cf; if [ -f "$f" ]; then awk -F'|' 'NF>=2 {print $1}' "$f"; fi'''

class MailAdmin:
    """Adapter supplies a verified command target; no caller-supplied shell."""
    def __init__(self, target, execute): self.target,self._execute=target,execute
    def identities(self):
        rows=[x.strip() for x in self._execute(['bash','-c',_LIST]).splitlines() if x.strip()]
        require(len(rows)==len(set(rows)) and all(ADDRESS.fullmatch(x) for x in rows),'EMAIL_RFC_IDENTITY_INVENTORY_INVALID')
        return {x for x in rows if x.endswith('@'+self.target.domain)}
    def change(self, op, email, password):
        address(email,self.target.domain); require(op in ('add','reset'),'EMAIL_RFC_OPERATION_INVALID')
        before=self.identities(); require((email in before)==(op=='reset'),'EMAIL_RFC_IDENTITY_STATE_MISMATCH')
        result=self._execute(['bash','-c',_MUTATE,'mc-rfc',op,email,password_hash(password)])
        require(result.strip()=='MC_RFC_MUTATED','EMAIL_RFC_MUTATION_UNVERIFIED')
        require(self.identities()==before|{email},'EMAIL_RFC_IDENTITY_POSTCONDITION_FAILED')
    def add(self,email,password): self.change('add',email,password)
    def reset(self,email,password): self.change('reset',email,password)

class Coolify:
    def __init__(self,url,token,server=None,*,registered_controller=False):
        # Match the SEH harness's operator-selected Coolify management origin.
        # Only the verified registry path may opt into cleartext HTTP; a raw
        # URL/password submitted to the existing Email forms stays HTTPS-only.
        # Do not derive this flag from an untrusted request body.
        schemes = ('https', 'http') if registered_controller else ('https',)
        origin_error = ('EMAIL_RFC_COOLIFY_ORIGIN_INVALID' if registered_controller
                        else 'EMAIL_RFC_COOLIFY_HTTPS_REQUIRED')
        require(isinstance(url,str) and not any(ch.isspace() or ord(ch)<32 or ord(ch)==127 for ch in url),
                origin_error)
        try: parts=urlsplit(url); parts.port
        except ValueError: raise RFCError(origin_error) from None
        require(parts.scheme in schemes and parts.hostname and not parts.username and not parts.password and not parts.query and not parts.fragment and parts.path in ('','/'),origin_error)
        self.management_transport = 'OPERATOR_ACCEPTED_HTTP' if parts.scheme == 'http' else 'HTTPS'
        require(isinstance(token,str) and 10<=len(token)<=4096 and not any(c.isspace() for c in token),'EMAIL_RFC_COOLIFY_TOKEN_INVALID')
        self.url=url.rstrip('/'); self.token=token; self.server=None if server is None else validated(server,UUID,'EMAIL_RFC_COOLIFY_SERVER_INVALID')
        self.opener=build_opener(ProxyHandler({}),g.NoRedirect(),HTTPSHandler(context=ssl.create_default_context()))
    def request(self,method,path,body=None,*,missing=False):
        req=Request(self.url+'/api/v1'+path,method=method,headers={'Authorization':'Bearer '+self.token,'Accept':'application/json','Content-Type':'application/json'},data=None if body is None else json.dumps(body).encode())
        try:
            with self.opener.open(req,timeout=35) as resp:
                raw=resp.read(2_000_001); require(len(raw)<=2_000_000,'EMAIL_RFC_COOLIFY_RESPONSE_TOO_LARGE')
                return json.loads(raw) if raw else {}
        except HTTPError as exc:
            if missing and exc.code==404: return None
            raise RFCError('EMAIL_RFC_COOLIFY_HTTP_'+str(exc.code)) from None
        except (OSError,ValueError): raise RFCError('EMAIL_RFC_COOLIFY_UNAVAILABLE') from None
    def terminal(self,argv):
        # Server terminal API is version/permission dependent. Require both a
        # synchronous successful result and its output; never guess success.
        require(self.server is not None,'EMAIL_RFC_COOLIFY_SERVER_REQUIRED')
        data=self.request('POST','/servers/'+self.server+'/exec',{'command':shlex.join(argv)})
        if isinstance(data,dict) and isinstance(data.get('data'),dict): data=data['data']
        require(isinstance(data,dict) and data.get('exit_code')==0 and isinstance(data.get('output',data.get('stdout')),str),'EMAIL_RFC_COOLIFY_TERMINAL_UNVERIFIED')
        return data.get('output',data.get('stdout'))
    def probe(self):
        nonce=secrets.token_hex(12)
        require(self.terminal(['printf','%s',nonce]).strip()==nonce,'EMAIL_RFC_COOLIFY_AUTHORITY_UNVERIFIED')
    def services(self):
        data=self.request('GET','/services')
        if isinstance(data,dict): data=data.get('data')
        require(isinstance(data,list) and all(isinstance(x,dict) for x in data),'EMAIL_RFC_COOLIFY_INVENTORY_INVALID')
        return data
    def container(self, marker):
        validated(marker,IDENT,'EMAIL_RFC_MARKER_INVALID')
        rows=self.terminal(['docker','ps','--no-trunc','--filter','label='+LABEL+'='+marker,'--format','{{.ID}}']).split()
        require(len(rows)==1 and re.fullmatch(r'[a-f0-9]{64}',rows[0]),'EMAIL_RFC_REMOTE_CONTAINER_UNVERIFIED')
        return rows[0]
    def admin(self,target,marker):
        return MailAdmin(target,lambda args:self.terminal(['docker','exec',self.container(marker),*args]))

# Same mail-server image and named persistent volumes in local and remote modes.
def compose(target,marker,*,local=False,cert_dir=None,initial_email=None,initial_hash=None):
    validated(marker,IDENT,'EMAIL_RFC_MARKER_INVALID')
    env={'OVERRIDE_HOSTNAME':target.host,'POSTMASTER_ADDRESS':'postmaster@'+target.domain,'ENABLE_IMAP':'1','ENABLE_POP3':'0','ENABLE_CLAMAV':'0','ENABLE_AMAVIS':'0','ENABLE_RSPAMD':'0','ENABLE_SPAMASSASSIN':'0','ENABLE_FAIL2BAN':'0','PERMIT_DOCKER':'none','SPOOF_PROTECTION':'1','DMS_CONFIG_POLL':'2','SSL_TYPE':'manual' if local else 'letsencrypt','SSL_DOMAIN':target.host}
    paths={'data':'/var/mail','state':'/var/mail-state','logs':'/var/log/mail','config':'/tmp/docker-mailserver'}
    volumes={k:{'labels':{LABEL:marker}} for k in paths}
    mounts=[k+':'+v for k,v in paths.items()]
    if local:
        require(cert_dir is not None,'EMAIL_RFC_TEST_CERT_REQUIRED'); env.update(SSL_CERT_PATH='/mc-tls/cert.pem',SSL_KEY_PATH='/mc-tls/key.pem')
        mounts.append({'type':'bind','source':str(cert_dir),'target':'/mc-tls','read_only':True})
    else: mounts.append('/etc/letsencrypt:/etc/letsencrypt:ro')
    service={'image':IMAGE,'hostname':target.host,'labels':{LABEL:marker},'environment':env,'volumes':mounts,'ports':(['127.0.0.1::465','127.0.0.1::587','127.0.0.1::993'] if local else ['25:25','465:465','587:587','993:993']),'restart':'unless-stopped','networks':{'default':{'aliases':[target.host]}}}
    # DMS waits for a mailbox during first start. Bootstrap using only a hash;
    # no plaintext password enters the compose resource or its logs. The init
    # service is run only on a new stack and does not overwrite existing config.
    services={'mailserver':service}
    if initial_email is not None:
        address(initial_email,target.domain)
        require(isinstance(initial_hash,str) and initial_hash.startswith('{SHA512-CRYPT}$6$'),'EMAIL_RFC_HASH_INVALID')
        script='set -eu; umask 077; f=/tmp/docker-mailserver/postfix-accounts.cf; if [ ! -s "$f" ]; then printf "%s\\n" "$1" > "$f"; fi'
        # Compose interpolates dollar signs even inside JSON string values.
        services['bootstrap']={'image':IMAGE,'entrypoint':['/bin/bash','-c',script.replace('$','$$'),'mc-rfc',(initial_email+'|'+initial_hash).replace('$','$$')],'volumes':['config:/tmp/docker-mailserver'],'labels':{LABEL:marker+'-bootstrap'},'restart':'no'}
        service['depends_on']={'bootstrap':{'condition':'service_completed_successfully'}}
    return {'name':marker,'services':services,'volumes':volumes,'networks':{'default':{'labels':{LABEL:marker}}}}


def registry_path(root,owner):
    # Owner is taken from the authenticated gateway, never from the request.
    require(isinstance(owner,str) and bool(owner),'EMAIL_RFC_OWNER_REQUIRED')
    key=g.installation(root)
    return _private_folder(g.private_state(root).parent/'rfc-mail')/(key+'.json')

def registry(root,owner):
    p=registry_path(root,owner)
    if not p.exists(): return p,{}
    _protect(p,directory=False); data=_load_json(p)
    require(data.get('schema')==1 and isinstance(data.get('servers'),dict),'EMAIL_RFC_REGISTRY_INVALID')
    return p,data['servers']

def save_registry(path,servers): _replace_private(path,json.dumps({'schema':1,'servers':servers}).encode())

def remote_deploy(c,target,marker,project,environment,email,password,record_uuid,before_create=None):
    for val in (project,environment): validated(val,UUID,'EMAIL_RFC_COOLIFY_CONTEXT_INVALID')
    c.probe(); require(not any(x.get('name')==marker for x in c.services()),'EMAIL_RFC_DEPLOYMENT_EXISTS')
    # Mail ports are host-wide; never replace or stop an existing service.
    occupied=c.terminal(['ss','-H','-ltn','( sport = :25 or sport = :465 or sport = :587 or sport = :993 )'])
    require(not occupied.strip(),'EMAIL_RFC_MAIL_PORTS_ALREADY_IN_USE')
    spec=compose(target,marker,initial_email=email,initial_hash=password_hash(password))
    body={'project_uuid':project,'server_uuid':c.server,'environment_uuid':environment,'name':marker,'description':marker,'docker_compose_raw':base64.b64encode(json.dumps(spec).encode()).decode(),'instant_deploy':False,'connect_to_docker_network':False}
    if before_create is not None: before_create()
    data=c.request('POST','/services',body)
    rid=validated(data.get('uuid') if isinstance(data,dict) else None,UUID,'EMAIL_RFC_COOLIFY_CREATE_UNVERIFIED')
    record_uuid(rid)
    c.request('POST','/services/'+rid+'/start')
    return rid


def bind_remote(c,entry):
    row=c.request('GET','/services/'+validated(entry['resource'],UUID,'EMAIL_RFC_RESOURCE_INVALID'))
    require(isinstance(row,dict) and row.get('uuid')==entry['resource'] and row.get('name')==entry['marker'],'EMAIL_RFC_RESOURCE_BINDING_INVALID')
    c.probe()
    return c.admin(Target(entry['domain'],entry['host']),entry['marker'])

def _remote(entry): return Coolify(entry['url'],entry['token'],entry['server'])

_LOCK = threading.RLock()

def operation(root,p,owner):
    if p.get('action')=='rfc-coolify-discover':
        # Discovery is independent of the managed registry and does not hold
        # the mailbox mutation lock during remote read-only inventory requests.
        require(isinstance(owner,str) and bool(owner),'EMAIL_RFC_OWNER_REQUIRED')
        from main_computer.mcel_email_coolify import discover
        c=Coolify(p.get('coolify_url',''),p.get('password',''),p.get('server_uuid') or None)
        return discover(c,project_uuid=p.get('project_uuid') or None,
                        environment_uuid=p.get('environment_uuid') or None)
    with _LOCK:
        return _operation(root,p,owner)

def _operation(root,p,owner):
    """Authenticated email gateway entry; all authority is server-side."""
    action=p.get('action'); path,servers=registry(root,owner)
    if action=='rfc-managed-list':
        return {'ok':True,'servers':[{'id':k,'domain':v['domain'],'host':v['host'],'state':v['state'],'initial_email':v.get('initial_email',''),'pending_email':v.get('pending',{}).get('email','')} for k,v in servers.items()]}
    if action=='rfc-managed-deploy':
        target=Target(p.get('domain',''),p.get('mail_host','')); email=address(p.get('email',''),target.domain)
        require(not any(v['domain']==target.domain or v['host']==target.host for v in servers.values()),'EMAIL_RFC_MANAGED_SERVER_EXISTS')
        c=Coolify(p.get('coolify_url',''),p.get('password',''),p.get('server_uuid','')); c.probe()
        marker='mc-rfc-'+secrets.token_hex(10); pw=new_password()
        entry={'url':c.url,'token':c.token,'server':c.server,'domain':target.domain,'host':target.host,'marker':marker,'state':'provisioning','resource':'','initial_email':email,'initial_password':pw}
        servers[marker]=entry; save_registry(path,servers) # intent before external write
        def record(rid): entry['resource']=rid; save_registry(path,servers)
        remote_deploy(c,target,marker,p.get('project_uuid'),p.get('environment_uuid'),email,pw,record)
        entry['state']='deployed'; save_registry(path,servers)
        return {'ok':True,'server_id':marker,'state':'deployed'}
    marker=p.get('server_id',''); require(marker in servers,'EMAIL_RFC_MANAGED_SERVER_NOT_FOUND')
    entry=servers[marker]
    if action=='rfc-managed-forget-authority':
        require(p.get('confirmation')==marker,'EMAIL_RFC_EXACT_SERVER_CONFIRMATION_REQUIRED')
        entry.pop('token',None); entry['state']='authority-withdrawn'; save_registry(path,servers)
        return {'ok':True}
    if action=='rfc-managed-restore-authority':
        candidate={**entry,'token':p.get('password','')}; bind_remote(_remote(candidate),candidate)
        entry['token']=candidate['token']; entry['state']='deployed'; save_registry(path,servers); return {'ok':True}
    require(bool(entry.get('token')),'EMAIL_RFC_SERVER_AUTHORITY_REQUIRED')
    c=_remote(entry); admin=bind_remote(c,entry)
    if action=='rfc-managed-identities': return {'ok':True,'identities':sorted(admin.identities())}
    email=address(p.get('email',''),entry['domain']); target=admin.target
    if action=='rfc-managed-enroll-initial':
        require(email==entry.get('initial_email') and bool(entry.get('initial_password')),'EMAIL_RFC_INITIAL_IDENTITY_UNAVAILABLE')
        pw=entry['initial_password']
    elif action in ('rfc-managed-create','rfc-managed-reset'):
        # No reset of an already enrolled identity until Gofer credential update
        # is certified: do not leave an incumbent account with stale credentials.
        before=g.operation(root,{'action':'status'},local_only=True)['senders']
        require(not any(x.get('email','').casefold()==email for x in before.values()),'EMAIL_RFC_EXISTING_ENROLLMENT_UPDATE_REQUIRED')
        require(p.get('confirmation')==email,'EMAIL_RFC_EXACT_IDENTITY_CONFIRMATION_REQUIRED')
        require(not entry.get('pending'),'EMAIL_RFC_PENDING_IDENTITY_REQUIRES_RECOVERY')
        pw=new_password(); entry['pending']={'email':email,'password':pw,'action':action}; save_registry(path,servers)
        admin.change('add' if action=='rfc-managed-create' else 'reset',email,pw)
    elif action=='rfc-managed-enroll-pending':
        pending=entry.get('pending',{}); require(pending.get('email')==email and pending.get('password'),'EMAIL_RFC_PENDING_IDENTITY_UNAVAILABLE'); pw=pending['password']
    else: raise RFCError('EMAIL_RFC_ACTION_INVALID')
    # A connection-test failure is not a completed enrollment; retain the
    # pending credential for explicit recovery. Never repeat a password reset.
    result=g.operation(root,target.enrollment(email,pw),local_only=True)
    require(result.get('ok') is True and bool(result.get('account')),'EMAIL_RFC_ENROLLMENT_UNVERIFIED')
    if email==entry.get('initial_email'): entry.pop('initial_password',None)
    if entry.get('pending',{}).get('email')==email: entry.pop('pending',None)
    entry['state']='connected'; save_registry(path,servers)
    return result
