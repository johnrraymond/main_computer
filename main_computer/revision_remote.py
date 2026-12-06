"""Independent remote transport and publication evidence for Revision Control.
Only server-configured destinations, no caller URL, credentials or Git argv.
No Docker lifecycle, no Git Tools dependency, no implicit network operations.
"""
from __future__ import annotations
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import stat
import time
import tempfile
from contextlib import contextmanager
from urllib.parse import urlsplit, quote
import urllib.error
import urllib.request

NAME=re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}\Z')
BRANCH=re.compile(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,127}\Z')
OID=re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})\Z')
MAX_OUTPUT=2*1024*1024
MAX_COMMITS=128
MAX_OBJECTS=4000
MAX_BLOB=16*1024*1024
MAX_SCAN=64*1024*1024
DEFAULT_PATTERNS={
    'private_key':rb'-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----',
    'aws_access_key':rb'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b',
    'github_token':rb'\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,})\b',
    'credential_assignment':rb'(?i)\b(?:api[_-]?key|access[_-]?token|password|secret[_-]?key)\s*[:=]\s*["\'][^"\'\r\n]{12,}["\']',
}
# An intentionally conservative baseline. Not a replacement for detect-secrets.
BLOCKED_NAMES=('.env','local.secrets','id_rsa','id_ed25519','credentials.json')

class RemoteError(Exception):
    def __init__(self,code,message,status=422):
        super().__init__(message); self.code=code;self.status=status

def refuse(code,msg,status=422): raise RemoteError(code,msg,status)
def canonical(v): return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True)
def digest(v): return hashlib.sha256(canonical(v).encode()).hexdigest()

def name(v):
    if not isinstance(v,str) or not NAME.fullmatch(v) or v in ('.','..'): refuse('INVALID_REMOTE_NAME','Expected an exact configured name.',400)
    return v

def oid(v):
    if not isinstance(v,str) or not OID.fullmatch(v): refuse('INVALID_REVISION','Expected full object ID.',400)
    return v

def safe_root(root):
    p=Path(root).resolve();gd=p/'.git'
    if not gd.is_dir() or gd.is_symlink() or getattr(gd.lstat(),'st_file_attributes',0)&0x400: refuse('REPOSITORY_NOT_PROVEN','Expected ordinary direct local Git repository.')
    count=0
    for folder,dirs,files in os.walk(gd,followlinks=False):
        for n in dirs+files:
            count+=1; q=Path(folder)/n; st=q.lstat()
            if count>20000: refuse('METADATA_TOO_LARGE','Repository metadata exceeds inspection budget.')
            if q.is_symlink() or getattr(st,'st_file_attributes',0)&0x400 or not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode)): refuse('INDIRECT_METADATA','Indirect Git metadata refused.')
    if any((gd/x).exists() for x in ('commondir','objects/info/alternates','shallow','worktrees')): refuse('UNSUPPORTED_REPOSITORY','Alternate, shallow or linked repositories are not supported.')
    return p

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

class Gitea:
    """Incumbent loopback account; never changes or mints credentials.

    Only the independently admitted live-fixture workflow may reuse the
    existing legacy default. Ordinary and production targets still require
    explicit non-default credentials. Never try a second credential after a
    refusal, and never expose a credential in evidence.
    """
    def __init__(self,env=None,*,incumbent_fixture=False):
        self.env=os.environ if env is None else env
        self._incumbent_fixture=incumbent_fixture
        port=self.env.get('MAIN_COMPUTER_GITEA_HTTP_PORT','3000')
        if not port.isdigit() or not 1<=int(port)<=65535: refuse('INVALID_GITEA_CONFIG','Invalid existing Gitea port.',503)
        self.base='http://localhost:'+str(int(port))
        self.user='local'  # existing GitToolsService account
    def _credential(self,*,required=True):
        from main_computer.gitea_lifecycle import GiteaLifecycle
        token=self.env.get('MAIN_COMPUTER_GITEA_TOKEN','')
        password=self.env.get(GiteaLifecycle.GIT_SERVER_LOCAL_PASSWORD_ENV,'')
        default=GiteaLifecycle.GIT_SERVER_LOCAL_PASSWORD_DEFAULT
        if token:
            if not re.fullmatch(r'[A-Za-z0-9_-]{16,256}',token): refuse('INVALID_CREDENTIAL','Configured token invalid.',503)
            return 'configured-token',token
        if password and password!=default:
            return 'configured-password',password
        if self._incumbent_fixture:
            # Legacy provisioner uses this exact value for the incumbent local
            # account when no override is configured. Reuse, not reprovision.
            return 'incumbent-local-default',default
        if required: refuse('CREDENTIAL_REQUIRED','Configure the existing Gitea account password or an existing scoped token; no password reset or token minting.',403)
        return None,None
    def credential_source(self):
        return self._credential()[0]
    def auth(self,*,required=True):
        source,secret=self._credential(required=required)
        if source is None:return None
        if source=='configured-token':return 'token '+secret
        return 'Basic '+base64.b64encode((self.user+':'+secret).encode()).decode()
    def git_auth(self):
        _,secret=self._credential()
        return 'Basic '+base64.b64encode((self.user+':'+secret).encode()).decode()
    def request(self,method,path,body=None,*,auth=True,allowed=(200,)):
        if not path.startswith('/api/v1/') or '..' in path or any(c in path for c in '\r\n'): refuse('INVALID_GITEA_ROUTE','Invalid typed API path.',400)
        headers={'Accept':'application/json'}
        if auth: headers['Authorization']=self.auth()
        raw=None if body is None else canonical(body).encode()
        if raw is not None: headers['Content-Type']='application/json'
        request=urllib.request.Request(self.base+path,data=raw,headers=headers,method=method)
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        try:
            with opener.open(request,timeout=10) as response:
                status=response.status;data=response.read(MAX_OUTPUT+1)
        except urllib.error.HTTPError as exc:
            status=exc.code;data=exc.read(MAX_OUTPUT+1)
        except (OSError,ValueError): refuse('GITEA_UNAVAILABLE','Existing Gitea request unavailable or timed out.',503)
        if status not in allowed:
            if auth and status in (401,403):
                refuse('GITEA_AUTHENTICATION_REFUSED',f'Existing Gitea returned HTTP {status} for {self.credential_source()}; existing credential or permission was refused. No credential reset, fallback retry or token minting was performed.',403)
            refuse('GITEA_REFUSED',f'Existing Gitea returned HTTP {status}.',409 if status in (409,422) else 503)
        if len(data)>MAX_OUTPUT: refuse('OBSERVATION_TOO_LARGE','Gitea response exceeds budget.',422)
        try: value=json.loads(data) if data else None
        except (ValueError,UnicodeError): refuse('GITEA_INVALID_RESPONSE','Gitea returned non-JSON data.',503)
        return status,value
    def health(self):
        _,value=self.request('GET','/api/v1/version',auth=False)
        return {'reachable':True,'version':value.get('version') if isinstance(value,dict) else None,'base':self.base}
    def repo_path(self,owner,repo): return '/api/v1/repos/'+quote(name(owner),safe='')+'/'+quote(name(repo),safe='')
    def repository(self,owner,repo):
        status,v=self.request('GET',self.repo_path(owner,repo),allowed=(200,404))
        if status==404:return None
        return self.repo_summary(v)
    @staticmethod
    def repo_summary(v):
        if not isinstance(v,dict) or not isinstance(v.get('id'),int): refuse('GITEA_INVALID_RESPONSE','Missing repository identity.',503)
        return {k:v.get(k) for k in ('id','name','full_name','private','empty','mirror','archived','default_branch')}
    def identity(self):
        _,value=self.request('GET','/api/v1/user')
        if not isinstance(value,dict) or value.get('login')!=self.user or type(value.get('id')) is not int:refuse('GITEA_IDENTITY_MISMATCH','Existing credential does not authenticate the incumbent local account.',403)
        return {'id':value['id'],'login':value['login']}
    def provision(self,owner,repo):
        self.identity()
        if owner!=self.user: refuse('PROVISION_SCOPE_DENIED','Only the incumbent local account may provision repositories.',403)
        if self.repository(owner,repo) is not None: refuse('REMOTE_EXISTS','Existing repository will not be changed.',409)
        _,created=self.request('POST','/api/v1/user/repos',{'name':name(repo),'private':True,'auto_init':False,'default_branch':'main'},allowed=(201,))
        created=self.repo_summary(created);result=self.repository(owner,repo)
        if result is None or result['id']!=created['id'] or result.get('private') is not True: refuse('REMOTE_UNVERIFIED','Provisioned repository could not be verified.',409)
        return result
    def release(self,owner,repo,tag):
        path=self.repo_path(owner,repo)+'/releases/tags/'+quote(name(tag),safe='')
        status,v=self.request('GET',path,allowed=(200,404))
        if status==404:return None
        return self.release_summary(v)
    @staticmethod
    def release_summary(v):
        if not isinstance(v,dict) or type(v.get('id')) is not int:refuse('GITEA_INVALID_RESPONSE','Missing release identity.',503)
        return {k:v.get(k) for k in ('id','tag_name','name','draft','prerelease')}
    def create_release(self,owner,repo,tag,revision,title,draft):
        if self.release(owner,repo,tag) is not None:refuse('RELEASE_EXISTS','Existing release will not be changed.',409)
        _,created=self.request('POST',self.repo_path(owner,repo)+'/releases',{'tag_name':name(tag),'target_commitish':oid(revision),'name':title,'body':'','draft':draft,'prerelease':False},allowed=(201,))
        created=self.release_summary(created);actual=self.release(owner,repo,tag)
        if actual!=created or created['tag_name']!=tag or created['name']!=title or created['draft'] is not draft:refuse('REMOTE_UNVERIFIED','Gitea release readback did not match approval.',409)
        return actual
    def inventory(self,owner,repo,kind,page=1):
        if kind not in ('branches','tags','releases','push_mirrors','branch_protections','hooks'): refuse('INVALID_REMOTE_QUERY','Unsupported inventory type.',400)
        if type(page) is not int or not 1<=page<=1000: refuse('INVALID_REMOTE_QUERY','Invalid page.',400)
        _,rows=self.request('GET',self.repo_path(owner,repo)+'/'+kind+'?page='+str(page)+'&limit=30')
        if not isinstance(rows,list) or len(rows)>30: refuse('GITEA_INVALID_RESPONSE','Unexpected inventory response.',503)
        # Do not return arbitrary Gitea response fields, URLs or mirror credentials.
        keys={'branches':('name','protected','required_approvals'),'tags':('name','id'),'releases':('id','tag_name','name','draft','prerelease','published_at'),'push_mirrors':('remote_name','interval','sync_on_commit','last_update','last_error'),'branch_protections':('branch_name','enable_push','enable_force_push','required_approvals'),'hooks':('id','active','type')}[kind]
        if kind=='push_mirrors': keys=tuple(k for k in keys if k!='last_error') # upstream errors can include credentials
        return [{k:r.get(k) for k in keys} for r in rows if isinstance(r,dict)]

class Targets:
    """Explicit operator allowlist, not a second credential database.
    Gitea bindings resolve to the existing loopback service. Local bare repos
    are disposable test transport only, confined to an explicit test root.
    """
    def __init__(self,env=None):
        self.env=os.environ if env is None else env; self.gitea=Gitea(self.env)
        try:self.targets=json.loads(self.env.get('MAIN_COMPUTER_REVISION_REMOTE_TARGETS','{}'))
        except ValueError: refuse('INVALID_REMOTE_CONFIG','Malformed operator remote target configuration.',503)
        if not isinstance(self.targets,dict) or len(self.targets)>100: refuse('INVALID_REMOTE_CONFIG','Expected bounded named target map.',503)
    def get(self,alias):
        alias=name(alias);t=self.targets.get(alias)
        if not isinstance(t,dict): refuse('REMOTE_NOT_AUTHORIZED','Target is not in operator allowlist.',403)
        if t.get('kind')=='gitea' and set(t)=={'kind','owner','repo'}:
            owner,repo=name(t['owner']),name(t['repo'])
            return {'alias':alias,'kind':'gitea','owner':owner,'repo':repo,'url':self.gitea.base+'/'+owner+'/'+repo+'.git'}
        if t.get('kind')=='https' and set(t) in ({'kind','url'},{'kind','url','username','credential_env'}):
            url=t['url']
            if not isinstance(url,str) or len(url)>512 or any(ord(c)<33 or ord(c)>126 for c in url): refuse('INVALID_REMOTE_CONFIG','External HTTPS URL invalid.',503)
            parsed=urlsplit(url)
            if parsed.scheme!='https' or not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment or not re.fullmatch(r'/(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+\.git',parsed.path) or any(x in ('.','..') for x in parsed.path.split('/')): refuse('INVALID_REMOTE_CONFIG','Expected credential-free exact HTTPS Git URL.',503)
            if 'credential_env' in t and (not isinstance(t['credential_env'],str) or not re.fullmatch(r'[A-Z][A-Z0-9_]{1,127}',t['credential_env']) or not isinstance(t['username'],str) or not NAME.fullmatch(t['username'])): refuse('INVALID_REMOTE_CONFIG','External credential reference invalid.',503)
            return {'alias':alias,**t}
        if t.get('kind')=='test-bare' and set(t)=={'kind','path'}:
            root=self.env.get('MAIN_COMPUTER_REVISION_REMOTE_TEST_ROOT','')
            if not root or not isinstance(t['path'],str): refuse('REMOTE_NOT_AUTHORIZED','No disposable bare-remote scope configured.',403)
            base=Path(root).resolve();p=Path(t['path']).resolve()
            if (Path(t['path']).is_symlink() or getattr(p.lstat(),'st_file_attributes',0)&0x400) if p.exists() else True: refuse('REMOTE_NOT_AUTHORIZED','Indirect or missing bare remote.',403)
            if not Path(root).is_absolute() or not Path(t['path']).is_absolute() or p==base or base not in p.parents or not (p/'HEAD').is_file() or not (p/'objects').is_dir() or not (p/'config').is_file(): refuse('REMOTE_NOT_AUTHORIZED','Bare test remote outside allowed scope.',403)
            return {'alias':alias,'kind':'test-bare','url':p.as_uri()}
        refuse('INVALID_REMOTE_CONFIG','Unsupported target configuration.',503)
    def inventory(self): return [self.get(a) for a in sorted(self.targets)]

class GitRemote:
    def __init__(self,targets=None): self.targets=targets or Targets(); self.executable=shutil.which('git')
    def env(self,target=None,*,objects=None):
        env={k:v for k,v in os.environ.items() if not k.upper().startswith('GIT_') and k.lower() not in ('http_proxy','https_proxy','all_proxy','no_proxy')}
        env.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT='0',GIT_OPTIONAL_LOCKS='0',GIT_NO_REPLACE_OBJECTS='1',GIT_NO_LAZY_FETCH='1',GIT_ALLOW_PROTOCOL='file' if target and target['kind']=='test-bare' else ('https' if target['kind']=='https' else 'http') if target else '',LC_ALL='C')
        options={'core.hooksPath':os.devnull,'core.fsmonitor':'false','http.followRedirects':'false','http.sslVerify':'true','http.proxy':'','credential.helper':'','fetch.recurseSubmodules':'false','push.recurseSubmodules':'no','push.followTags':'false','gc.auto':'0','maintenance.auto':'false'}
        if target and target['kind']=='gitea': options['http.extraHeader']='Authorization: '+self.targets.gitea.git_auth()
        if target and target['kind']=='https' and 'credential_env' in target:
            secret=self.targets.env.get(target['credential_env'],'')
            if not secret:refuse('CREDENTIAL_REQUIRED','Configured external credential unavailable.',403)
            options['http.extraHeader']='Authorization: Basic '+base64.b64encode((target['username']+':'+secret).encode()).decode()
        env['GIT_CONFIG_COUNT']=str(len(options))
        for i,(k,v) in enumerate(options.items()):env['GIT_CONFIG_KEY_'+str(i)]=k;env['GIT_CONFIG_VALUE_'+str(i)]=v
        if objects is not None: env['GIT_OBJECT_DIRECTORY']=str(objects)
        return env
    def argv(self,repo,args):
        if not self.executable: refuse('GIT_UNAVAILABLE','Git executable not available.',503)
        return [self.executable,'--no-optional-locks','-C',str(repo),*args]
    def run(self,repo,*args,target=None,objects=None,allow=(0,),limit=MAX_OUTPUT,timeout=15,stdin=None):
        # Spool output to disk, not unbounded memory. No credentials or raw
        # remote stdout/stderr enter public error or operation receipts.
        with tempfile.TemporaryFile() as out:
            try:r=subprocess.run(self.argv(repo,args),env=self.env(target,objects=objects),input=stdin,stdout=out,stderr=subprocess.DEVNULL,timeout=timeout,check=False)
            except subprocess.TimeoutExpired: refuse('REMOTE_TIMEOUT','Git operation timed out.',503)
            except OSError: refuse('GIT_UNAVAILABLE','Git operation unavailable.',503)
            if r.returncode not in allow: refuse('GIT_REMOTE_REFUSED',f'Git exited with status {r.returncode}.',409)
            out.seek(0);data=out.read(limit+1)
        if len(data)>limit: refuse('OBSERVATION_TOO_LARGE','Git result exceeds bounded inspection size.')
        return r.returncode,data
    @contextmanager
    def scratch(self,root,state,*,write_objects=False):
        root=safe_root(root);fmt=self.run(root,'rev-parse','--show-object-format')[1].strip().decode()
        if fmt not in ('sha1','sha256'): refuse('UNSUPPORTED_OBJECT_FORMAT','Unsupported object format.')
        Path(state).mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='revision-remote-',dir=state) as t:
            repo=Path(t);self.run(repo,'init','--bare','--template=','--object-format='+fmt)
            if not write_objects:
                (repo/'objects/info/alternates').write_bytes((root/'.git/objects').as_posix().encode('utf-8')+b'\n')
            yield repo,fmt
    def branch(self,repo,value):
        if not isinstance(value,str) or not BRANCH.fullmatch(value): refuse('INVALID_REMOTE_BRANCH','Invalid branch name.',400)
        ref='refs/heads/'+value
        self.run(repo,'check-ref-format',ref);return ref
    def exact(self,repo,value,fmt):
        oid(value)
        if len(value)!=(40 if fmt=='sha1' else 64) or self.run(repo,'cat-file','-t',value)[1].strip()!=b'commit': refuse('INVALID_REVISION','Expected exact local commit object.',400)
        return value
    def remote_ref(self,repo,target,ref):
        rc,raw=self.run(repo,'ls-remote','--exit-code','--refs',target['url'],ref,target=target,allow=(0,2))
        if rc==2:return None
        lines=raw.splitlines()
        if len(lines)!=1: refuse('REMOTE_UNVERIFIED','Remote did not return exactly one requested ref.',409)
        value,actual=lines[0].decode('ascii').split('\t')
        if actual!=ref: refuse('REMOTE_UNVERIFIED','Remote ref mismatch.',409)
        return oid(value)
    def head(self,repo):
        rc,data=self.run(repo,'rev-parse','--verify','HEAD',allow=(0,128));return data.strip().decode() if rc==0 else None
    def compare(self,root,state,target,branch):
        local=self.head(root)
        with self.scratch(root,state) as (repo,fmt):
            ref=self.branch(repo,branch);remote=self.remote_ref(repo,target,ref)
            if remote is None: status='remote_absent'
            elif local is None:status='local_unborn'
            elif local==remote:status='equal'
            elif self.run(repo,'cat-file','-e',remote,allow=(0,1,128))[0]:status='fetch_required'
            elif self.run(repo,'merge-base','--is-ancestor',remote,local,allow=(0,1))[0]==0:status='ahead'
            elif self.run(repo,'merge-base','--is-ancestor',local,remote,allow=(0,1))[0]==0:status='behind'
            else:status='diverged'
            return {'local_oid':local,'remote_oid':remote,'ref':ref,'state':status,'target':target['alias']}
    def publication(self,root,state,target,branch,revision,policy,*,tag=False):
        with self.scratch(root,state) as (repo,fmt):
            new=self.exact(repo,revision,fmt);ref=self.branch(repo,branch) if not tag else 'refs/tags/'+branch
            if tag:
                self.branch(repo,branch)
                local=self.run(root,'rev-parse','--verify',ref,allow=(0,128))
                if local[0] or local[1].strip().decode()!=new: refuse('TAG_NOT_PROVEN','Only an exact local lightweight checkpoint may be published.',409)
            old=self.remote_ref(repo,target,ref)
            if tag and old is not None: refuse('REMOTE_TAG_EXISTS','Never overwrite a published tag.',409)
            if old==new: refuse('ALREADY_PUBLISHED','Remote already points to approved revision.',409)
            if old is not None:
                if len(old)!=len(new) or self.run(repo,'cat-file','-e',old,allow=(0,1,128))[0]: refuse('FETCH_REQUIRED','Remote revision is not present locally; fetch first.',409)
                if self.run(repo,'merge-base','--is-ancestor',old,new,allow=(0,1))[0]: refuse('NON_FAST_FORWARD','Publication would rewrite or diverge from remote history.',409)
            args=[new]+(['^'+old] if old else [])
            commits=self.run(repo,'rev-list','--max-count='+str(MAX_COMMITS+1),*args)[1].decode().splitlines()
            if not commits or len(commits)>MAX_COMMITS: refuse('OUTGOING_LIMIT','Outgoing history exceeds bounded publication plan.',422)
            result=self.scan(repo,commits,policy)
            return {'target':target,'ref':ref,'old_oid':old,'new_oid':new,'outgoing_commits':commits,'security':result,'policy_digest':digest(policy)}
    def scan(self,repo,commits,policy):
        # Scan every complete tree of each outgoing commit; this is conservative
        # about older content, including secrets added then removed. Dedupe
        # blob reads but always inspect each path. No raw matches returned.
        if not isinstance(policy,dict) or set(policy)!= {'version','blocked_names','deny_patterns'}: refuse('INVALID_SECURITY_POLICY','Invalid persisted publication policy.',503)
        patterns=dict(DEFAULT_PATTERNS)
        for n,pattern in policy['deny_patterns'].items():patterns[n]=pattern.encode()
        blocked=set(BLOCKED_NAMES)|set(policy['blocked_names']);seen=set();size=0;findings=[];entries=0;deadline=time.monotonic()+25
        for commit in commits:
            commit_data=self.run(repo,'cat-file','commit',commit)[1]
            for rule,pattern in patterns.items():
                if (re.search(pattern,commit_data) if rule in DEFAULT_PATTERNS else pattern in commit_data): findings.append({'rule':rule,'commit':commit,'path':'<commit metadata>'})
            for row in self.run(repo,'ls-tree','-r','-z',commit)[1].split(b'\0'):
                if not row:continue
                entries+=1
                if entries>20000 or time.monotonic()>deadline:refuse('SECURITY_SCAN_LIMIT','Publication scan exceeds bounded time or tree-entry budget.')
                meta,path=row.split(b'\t',1);mode,kind,blob=meta.split(b' ');blob=blob.decode();p=path.decode('utf-8','replace')
                if mode not in (b'100644',b'100755') or kind!=b'blob': refuse('UNSUPPORTED_PUBLICATION_ENTRY','Publication includes a symlink or submodule; explicit governance required.')
                basename=p.rsplit('/',1)[-1].casefold()
                if any((re.search(pat,path) if key in DEFAULT_PATTERNS else pat in path) for key,pat in patterns.items()):
                    findings.append({'rule':'credential_in_path','commit':commit,'path':'<redacted path '+hashlib.sha256(path).hexdigest()[:16]+'>'});p='<redacted path '+hashlib.sha256(path).hexdigest()[:16]+'>'
                if p.startswith(('.gitea/workflows/','.github/workflows/')):findings.append({'rule':'unreviewed_remote_workflow','commit':commit,'path':p})
                if basename in blocked or basename.endswith(('.pem','.key','.p12','.pfx')):findings.append({'rule':'blocked_path','commit':commit,'path':p})
                if blob in seen:continue
                seen.add(blob)
                if len(seen)>MAX_OBJECTS:refuse('SECURITY_SCAN_LIMIT','Publication object count exceeds scanner budget.')
                length=int(self.run(repo,'cat-file','-s',blob)[1]);size+=length
                if length>MAX_BLOB or size>MAX_SCAN:refuse('SECURITY_SCAN_LIMIT','Publication content exceeds scanner budget.')
                raw=self.run(repo,'cat-file','blob',blob,limit=MAX_BLOB)[1]
                from main_computer.revision_office_security import inspect_saved_content, OfficeScanError
                try:
                    expanded,office_findings=inspect_saved_content(path.decode('utf-8','replace'),raw,patterns,DEFAULT_PATTERNS)
                except OfficeScanError:
                    refuse('OFFICE_SECURITY_UNVERIFIED','Compressed or embedded publication content cannot be safely inspected.',409)
                size+=expanded
                if size>MAX_SCAN:refuse('SECURITY_SCAN_LIMIT','Expanded Office content exceeds publication scan budget.')
                for finding in office_findings:
                    findings.append({'rule':finding['rule'],'commit':commit,'path':p,'entry_id':finding['entry_id']})
                for rule,pattern in patterns.items():
                    # Custom policy patterns are literal byte sequences, not
                    # untrusted executable regexes; builtin patterns only regex.
                    match=re.search(pattern,raw) if rule in DEFAULT_PATTERNS else pattern in raw
                    if match:findings.append({'rule':rule,'commit':commit,'path':p})
                if len(findings)>=64:refuse('SECURITY_SCAN_BLOCKED','Publication blocked by security policy (finding limit).',409)
        return {'status':'blocked' if findings else 'passed','findings':findings,'unique_blobs':len(seen),'bytes_scanned':size,'scanner':'bounded_builtin_and_literal_policy','full_production_security_certified':False}
    def push_args(self,repo,e):
        # Lease pins exact destination state; independent ancestry verification
        # forbids an actual non-fast-forward. No force, matching or implicit tags.
        ref=e['ref'];old=e['old_oid'] or ''
        return self.argv(repo,('push','--porcelain','--no-follow-tags','--recurse-submodules=no','--force-with-lease='+ref+':'+old,e['target']['url'],e['new_oid']+':'+ref))
