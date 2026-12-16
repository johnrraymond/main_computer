"""Trusted checkout origin publication using isolated transport and incumbent Git credentials."""
from __future__ import annotations
import base64
from main_computer.revision_remote import GitRemote, refuse
from .publication_preflight import CheckoutGit, origin_target, trusted, effective_identity, admitted_origin
from .service import decode, fail


def resolve_origin(service, root, destination):
    actual = admitted_origin(service,root,CheckoutGit())
    if destination != actual:
        fail('STALE_DESTINATION', 'Configured origin differs from the approved destination.', 412)
    return {'alias':'origin','kind':'github-origin','url':'https://'+actual+'.git','destination':actual}


def github_credential(root, target, *, repository_scope=False):
    """Resolve an incumbent HTTPS credential for an already admitted checkout.

    Callers must enforce checkout scope before calling. Never return helper
    diagnostics to the UI. No interactive prompt or credential provisioning.
    """
    git=CheckoutGit(); git.TIMEOUT=60
    destination=origin_target(git,root)
    if (target['destination']!=destination or target['url']!='https://'+destination+'.git'):
        fail('STALE_DESTINATION','Origin changed before credential acquisition.',412)
    args=('-c','credential.useHttpPath=true','credential','fill') if repository_scope else ('credential','fill')
    rc,raw=git.run(root,*args,stdin_data=('url='+target['url']+'\n\n').encode(),allow=tuple(range(256)),output_limit=16384)
    if rc: refuse('CREDENTIAL_REQUIRED','Existing GitHub credential helper did not return a credential.',403)
    fields={}
    for line in raw.splitlines():
        key,sep,value=line.partition(b'=')
        if sep: fields[key]=value
    if (fields.get(b'protocol')!=b'https' or fields.get(b'host')!=b'github.com'
            or not fields.get(b'username') or not fields.get(b'password')):
        refuse('CREDENTIAL_REQUIRED','Expected an existing HTTPS GitHub credential.',403)
    if fields.get(b'path') not in (None,b'',destination.split('/',1)[1].encode(),(destination.split('/',1)[1]+'.git').encode()):
        refuse('CREDENTIAL_REQUIRED','Credential helper returned a different repository scope.',403)
    return fields[b'username'],fields[b'password']


class OriginTransport(GitRemote):
    def __init__(self, root, target, *, service=None):
        super().__init__(); self.root=root; self.target=target; self._authorization=None; self.service=service

    def authorization(self):
        # Existing binary/incumbent callers remain unchanged. Website transport
        # revalidates its grant before each authenticated request.
        if self.service is not None and resolve_origin(self.service,self.root,self.target['destination'])!=self.target:
            refuse('REMOTE_NOT_AUTHORIZED','Origin authorization changed.',403)
        if self._authorization is None:
            if self.service is not None:
                username,password=github_credential(self.root,self.target,repository_scope=True)
                if resolve_origin(self.service,self.root,self.target['destination'])!=self.target:
                    refuse('REMOTE_NOT_AUTHORIZED','Origin authorization changed during credential lookup.',403)
            else:
                username,password=github_credential(self.root,self.target)
            self._authorization='Basic '+base64.b64encode(username+b':'+password).decode('ascii')
        return self._authorization

    def env(self,target=None,*,objects=None):
        if target is None: return super().env(objects=objects)
        if target!=self.target: refuse('REMOTE_NOT_AUTHORIZED','Origin transport target changed.',403)
        env=super().env({'kind':'https'},objects=objects)
        n=int(env['GIT_CONFIG_COUNT']); env['GIT_CONFIG_COUNT']=str(n+1)
        env['GIT_CONFIG_KEY_'+str(n)]='http.extraHeader'
        env['GIT_CONFIG_VALUE_'+str(n)]='Authorization: '+self.authorization()
        return env

    def push_args(self,repo,e):
        # The existing publication planner proves ancestry and binds the exact
        # outgoing commits. Lease enforces the approved old ref; never rewrite.
        return super().push_args(repo,e)


def commit_identity(service,root):
    if trusted(service,root):
        identities=effective_identity(CheckoutGit(),root)
        a,c=identities['author'],identities['committer']
        if a['available'] and c['available'] and (a['name'],a['email'])==(c['name'],c['email']):
            name,email=a['name'],a['email']
        else: fail('IDENTITY_REQUIRED','Configure matching effective author and committer identities.',422)
    else:
        # Isolated commits deliberately require local identity. Do not read
        # global identity values that this policy cannot use.
        service.git.require(root)
        values=[]
        for key in ('user.name','user.email'):
            rc, raw=service.git.run(root,'config','--local','--no-includes','--get',key,allow=(0,1))
            values.append(decode(raw.rstrip(b'\r\n')) if not rc else None)
        name,email=values
    if not name or not email or '@' not in email or any(c in name+email for c in '\r\n<>') or any(c.isspace() for c in email):
        fail('IDENTITY_REQUIRED','Configure a valid commit identity.',422)
    return name,email
