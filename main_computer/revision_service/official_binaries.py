"""Official paired binary releases. Revision Control is the sole selection authority.
No browser-supplied URLs, file paths, signing keys or publication credentials.
"""
from __future__ import annotations
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey, Ed25519PrivateKey
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from .binaries import atomic_write, temporary, fingerprint, verify_blob, sha, raw_manifest, SHA, exact
from .service import RevisionError, fail

SOURCE_REMOTE = 'https://github.com/johnrraymond/main_computer'
REPOSITORY = 'johnrraymond/main_computer_executables'
API = 'https://api.github.com/repos/' + REPOSITORY
REMOTE = 'https://github.com/' + REPOSITORY
TRUST = Path(__file__).with_name('official_binary_trust.json')
SCHEMA = 'mc.revision.official-binaries.v1'
PLATFORM = 'linux-x86_64'
NAMES = ('seh', 'slh')
MAX_ASSET = 2 * 1024**3 - 1
MAX_META = 65536
MAX_EVIDENCE = 64 * 1024**2
TAG = re.compile(r'safe-[1-9][0-9]{0,11}\Z')
FILES = ('manifest.json', 'manifest.sig', 'seh-linux-x86_64', 'slh-linux-x86_64', 'seh-verification.json', 'slh-verification.json')


def trust_key():
    try:
        key = json.loads(TRUST.read_text(encoding='utf8'))['ed25519_public_key']
        if not isinstance(key, str) or not SHA.fullmatch(key): raise ValueError('missing key')
        return Ed25519PublicKey.from_public_bytes(bytes.fromhex(key))
    except (OSError, ValueError, TypeError, KeyError):
        fail('OFFICIAL_TRUST_NOT_PROVISIONED', 'Official publisher public key must be enrolled in source before distribution.', 503)


class PublicRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urlsplit(newurl)
        if u.scheme != 'https' or u.hostname not in ('github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com') or u.username or u.password or u.port not in (None,443):
            fail('OFFICIAL_REMOTE_REDIRECT_REFUSED','Untrusted release redirect.',409)
        return super().redirect_request(req,fp,code,msg,headers,newurl)


class GitHubReleases:
    """Public reads only: never attach the local Gitea or publisher credentials."""
    def __init__(self):
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),PublicRedirect())
    @contextlib.contextmanager
    def open(self,url):
        try:
            with self.opener.open(urllib.request.Request(url,headers={'User-Agent':'MainComputer-RevisionControl','Accept':'application/vnd.github+json' if url.startswith(API) else 'application/octet-stream'}), timeout=30) as r:
                yield r
        except urllib.error.HTTPError as e:
            code=e.code;e.close()
            fail('OFFICIAL_REMOTE_UNAVAILABLE' if code in (429,500,502,503,504) else 'OFFICIAL_REMOTE_REFUSED',f'Official repository HTTP {code}.',503 if code in (429,500,502,503,504) else 409)
        except (OSError, TimeoutError) as e:
            fail('OFFICIAL_REMOTE_UNAVAILABLE',f'Official repository connection failed ({type(e).__name__}).',503)
    def latest(self):
        with self.open(API+'/releases/latest') as r: raw=r.read(MAX_META+1)
        try:
            if len(raw)>MAX_META:raise ValueError()
            m=json.loads(raw); tag=m['tag_name']
            if m['draft'] or m['prerelease'] or not TAG.fullmatch(tag):raise ValueError()
            if not set(FILES)<= {x['name'] for x in m['assets'] if x['state']=='uploaded'}:raise ValueError()
        except (ValueError,TypeError,KeyError,AttributeError):fail('OFFICIAL_RELEASE_INVALID','Expected a complete published Safe Mode release.',409)
        return tag
    def get(self,tag,name,path,maximum):
        if not TAG.fullmatch(tag) or name not in FILES:fail('OFFICIAL_RELEASE_INVALID','Unadmitted release asset.',409)
        with self.open(f'{REMOTE}/releases/download/{tag}/{name}') as r, Path(path).open('wb') as f:
            total=0
            while True:
                b=r.read(1024*1024)
                if not b:break
                total+=len(b)
                if total>maximum:fail('OFFICIAL_RELEASE_INVALID','Release asset exceeds size bound.',409)
                f.write(b)
            f.flush();os.fsync(f.fileno())


def manifest(raw,sig,key,tag=None):
    try:
        if len(raw)>MAX_META or len(sig)!=64:raise ValueError()
        key.verify(sig,raw)
        m=json.loads(raw)
        if set(m)!={'schema','repository','channel','sequence','tag','artifacts'} or raw_manifest(m)!=raw:raise ValueError()
        if m['schema']!=SCHEMA or m['repository']!=REPOSITORY or m['channel']!='safe-mode' or type(m['sequence']) is not int or not 0<m['sequence']<10**12 or m['tag']!='safe-'+str(m['sequence']) or (tag is not None and m['tag']!=tag) or set(m['artifacts'])!=set(NAMES):raise ValueError()
        for name,row in m['artifacts'].items():
            if set(row)!={'source_revision','blob_sha256','size','platform','evidence_sha256','evidence_size','admission'}:raise ValueError()
            if not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}',row['source_revision']) or not SHA.fullmatch(row['blob_sha256']) or not SHA.fullmatch(row['evidence_sha256']):raise ValueError()
            if row['platform']!=PLATFORM or row['admission']!='scoped-native-testing-only' or type(row['size']) is not int or not 0<row['size']<=MAX_ASSET or type(row['evidence_size']) is not int or not 0<row['evidence_size']<=MAX_EVIDENCE:raise ValueError()
        return m
    except (InvalidSignature,ValueError,TypeError,AttributeError,KeyError):fail('OFFICIAL_MANIFEST_REJECTED','Signature, identity, schema or compatibility invalid.',409)


class OfficialBinaries:
    def __init__(self,state_root,remote=None,key=None):
        self.root=Path(state_root)/'binary-revisions'/'official'
        self.remote=remote or GitHubReleases();self.key=key
    def public_key(self):return self.key if self.key is not None else trust_key()
    @contextlib.contextmanager
    def transaction(self):
        self.root.mkdir(parents=True,exist_ok=True)
        db=sqlite3.connect(self.root/'policy.sqlite3',timeout=10,isolation_level=None)
        try:
            db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS policy (id INTEGER PRIMARY KEY CHECK(id=1), auto INTEGER NOT NULL, active TEXT, high INTEGER NOT NULL, high_digest TEXT)')
            db.execute('INSERT OR IGNORE INTO policy VALUES (1,1,NULL,0,NULL)')
            yield db
            db.commit()
        except sqlite3.Error:
            db.rollback();fail('BINARY_POLICY_BUSY_OR_UNAVAILABLE','Binary revision policy database unavailable; retry the operation.',503)
        except BaseException:db.rollback();raise
        finally:db.close()
    @staticmethod
    def policy(db):
        auto,active,high,digest=db.execute('SELECT auto,active,high,high_digest FROM policy WHERE id=1').fetchone()
        return bool(auto),active,high,digest
    def manual(self,db):
        if self.policy(db)[0]:fail('BINARY_RECEIVER_MODE','Disable Auto Update before manual binary modifications.',409)
    def directory(self,digest):return self.root/'releases'/exact(digest,SHA,'release digest')
    def inspect(self,digest):
        folder=self.directory(digest)
        try:
            with (folder/'manifest.json').open('rb') as f:raw=f.read(MAX_META+1)
            with (folder/'manifest.sig').open('rb') as f:sig=f.read(65)
            if sha(raw)!=digest:fail('OFFICIAL_MANIFEST_REJECTED','Cached release digest differs.',409)
            m=manifest(raw,sig,self.public_key())
            for name,row in m['artifacts'].items():
                verify_blob(folder/(name+'-linux-x86_64'),row)
                if fingerprint(folder/(name+'-verification.json'))!=(row['evidence_size'],row['evidence_sha256']):fail('OFFICIAL_EVIDENCE_MISMATCH','Verification evidence differs.',409)
        except FileNotFoundError:fail('OFFICIAL_BINARY_MISSING','No complete cached official release.',404)
        return m
    def snapshot(self,db):
        auto,active,high,_=self.policy(db)
        return {'autoUpdate':auto,'manual':not auto,'active':active or '', 'highest_sequence':high,'remote':REMOTE,'source_remote':SOURCE_REMOTE,'status':'RECEIVER' if auto else 'MANUAL','native_service':'NOT_SERVICE_CERTIFIED','publisher_available':not auto and publisher_available()}
    def status(self):
        with self.transaction() as db: state=self.snapshot(db)
        if state['active']:
            try:state['release']=self.inspect(state['active']);state['cache']='VERIFIED_SCOPED_BUILD'
            except RevisionError as exc:state['cache']=exc.code
        else:state['cache']='NOT_INSTALLED'
        try:self.public_key();state['trust']='ENROLLED'
        except RevisionError as exc:state['trust']=exc.code
        return state
    def set_auto(self,enabled):
        if type(enabled) is not bool:fail('INVALID_BINARY_POLICY','Auto Update must be boolean.')
        with self.transaction() as db:
            db.execute('UPDATE policy SET auto=? WHERE id=1',(int(enabled),))
        return self.status()
    def pull_latest(self, *, automatic=False, cancelled=lambda:False):
        if automatic:
            with self.transaction() as db:
                if not self.policy(db)[0]:fail('AUTO_UPDATE_DISABLED','Auto Update disabled.',409)
        key=self.public_key();tag=self.remote.latest()
        self.root.mkdir(parents=True,exist_ok=True)
        with temporary(self.root) as mf, temporary(self.root) as sf:
            self.remote.get(tag,'manifest.json',mf,MAX_META);self.remote.get(tag,'manifest.sig',sf,64)
            raw=mf.read_bytes();sig=sf.read_bytes();m=manifest(raw,sig,key,tag);digest=sha(raw)
            with self.transaction() as db:
                _,prior,high,highest=self.policy(db)
                if m['sequence']<high or (m['sequence']==high and digest!=highest):fail('OFFICIAL_RELEASE_ROLLBACK','Remote revision is older or equivocated.',409)
            folder=self.directory(digest);folder.mkdir(parents=True,exist_ok=True)
            for name,row in m['artifacts'].items():
                if cancelled():fail('BINARY_RETRIEVAL_CANCELLED','Receiver shutting down.',409)
                for filename,maximum,is_blob in ((name+'-linux-x86_64',row['size'],True),(name+'-verification.json',row['evidence_size'],False)):
                    def check(path):
                        if is_blob:verify_blob(path,row)
                        elif fingerprint(path)!=(row['evidence_size'],row['evidence_sha256']):fail('OFFICIAL_EVIDENCE_MISMATCH','Verification evidence differs.',409)
                    dest=folder/filename
                    try:check(dest);continue
                    except (FileNotFoundError,RevisionError):pass
                    with temporary(folder) as tmp:
                        reused=False
                        if prior and prior!=digest:
                            candidate=self.directory(prior)/filename
                            try:
                                check(candidate);shutil.copyfile(candidate,tmp);check(tmp);reused=True
                            except (FileNotFoundError,RevisionError):pass
                        if not reused:self.remote.get(tag,filename,tmp,maximum);check(tmp)
                        os.replace(tmp,dest)
            atomic_write(folder/'manifest.sig',sig);atomic_write(folder/'manifest.json',raw);self.inspect(digest)
            with self.transaction() as db:
                auto,_,high,highest=self.policy(db)
                if cancelled():fail('BINARY_RETRIEVAL_CANCELLED','Receiver shutting down.',409)
                if automatic and not auto:fail('AUTO_UPDATE_DISABLED','Auto Update was disabled during retrieval.',409)
                if m['sequence']<high or (m['sequence']==high and digest!=highest):fail('OFFICIAL_RELEASE_ROLLBACK','Remote revision is older or equivocated.',409)
                db.execute('UPDATE policy SET active=?,high=?,high_digest=? WHERE id=1',(digest,m['sequence'],digest))
        return self.status()
    def select(self,digest):
        with self.transaction() as db:
            self.manual(db);m=self.inspect(digest);_,_,high,old=self.policy(db)
            if m['sequence']>high or (m['sequence']==high and digest!=old):fail('OFFICIAL_RELEASE_NOT_ADMITTED','Pull the official release before selecting it.',409)
            db.execute('UPDATE policy SET active=? WHERE id=1',(digest,))
        return self.status()
    def history(self):
        out=[]
        for folder in sorted((self.root/'releases').glob('*'),key=lambda p:p.stat().st_mtime,reverse=True)[:100]:
            if not SHA.fullmatch(folder.name):continue
            try:m=self.inspect(folder.name);out.append({'revision':folder.name,'tag':m['tag'],'sequence':m['sequence']})
            except RevisionError:continue
        return sorted(out,key=lambda x:x['sequence'],reverse=True)[:100]
    def safe_mode(self, *, cancelled=lambda:False):
        state=self.status()
        if state['autoUpdate']:
            try:state=self.pull_latest(automatic=True,cancelled=cancelled)
            except RevisionError as exc:
                if exc.code!='OFFICIAL_REMOTE_UNAVAILABLE' or state['cache']!='VERIFIED_SCOPED_BUILD':raise
                # Never hide signature, rollback, compatibility or HTTP 404 failures.
                if state['release']['sequence']!=state['highest_sequence']:raise
                state['offline']=True
        if state['cache']!='VERIFIED_SCOPED_BUILD':fail('SAFE_MODE_BINARY_UNAVAILABLE','Safe Mode native binary pair not available.',503)
        if state['autoUpdate'] and state['release']['sequence']!=state['highest_sequence']:fail('OFFICIAL_RELEASE_ROLLBACK','Receiver mode cannot use a manually rolled back revision.',409)
        return state


def publisher_available():
    return bool(os.environ.get('MAIN_COMPUTER_OFFICIAL_BINARY_GITHUB_TOKEN') and shutil.which('gh'))


def publish_staged(svc):
    """Explicit publish of a pre-signed fixed staging directory; never called by pull."""
    with svc.transaction() as db:
        svc.manual(db)
        if not publisher_available():fail('OFFICIAL_PUBLISHER_REQUIRED','Publisher token and GitHub CLI required.',403)
        stage=svc.root/'publish-staging'
        raw=(stage/'manifest.json').read_bytes();sig=(stage/'manifest.sig').read_bytes();m=manifest(raw,sig,svc.public_key())
        for name,row in m['artifacts'].items():
            verify_blob(stage/(name+'-linux-x86_64'),row)
            if fingerprint(stage/(name+'-verification.json'))!=(row['evidence_size'],row['evidence_sha256']):fail('OFFICIAL_EVIDENCE_MISMATCH','Staged evidence differs.',409)
        env={k:v for k,v in os.environ.items() if k not in ('GH_TOKEN','GITHUB_TOKEN','GH_ENTERPRISE_TOKEN','GITHUB_ENTERPRISE_TOKEN','GH_REPO','GH_HOST')}
        env.update(GH_TOKEN=os.environ['MAIN_COMPUTER_OFFICIAL_BINARY_GITHUB_TOKEN'],GH_PROMPT_DISABLED='1',GH_HOST='github.com')
        def gh(*args):
            result=subprocess.run([shutil.which('gh'), 'release',*args,'--repo',REPOSITORY],env=env,capture_output=True,timeout=1800,check=False)
            if result.returncode:fail('OFFICIAL_PUBLICATION_FAILED',f'GitHub release operation {args[0]} exited {result.returncode}; inspect draft before retry.',503)
        # New tag only. Draft until all assets upload; never overwrite an existing release.
        gh('create',m['tag'],'--draft','--title',m['tag'],'--notes','Signed Main Computer Safe Mode testing release')
        gh('upload',m['tag'],*(str(stage/f) for f in FILES))
        gh('edit',m['tag'],'--draft=false','--latest')
    state=svc.pull_latest()
    if state['active']!=sha(raw):fail('OFFICIAL_PUBLICATION_UNCONFIRMED','Published release is not the observed latest signed revision.',409)
    return state
