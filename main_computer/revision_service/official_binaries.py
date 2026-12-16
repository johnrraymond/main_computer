"""Official native service binary releases. Revision Control is the sole selection authority.
No browser-supplied URLs, file paths, publication credentials.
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
from .binaries import atomic_write, temporary, fingerprint, verify_blob, sha, raw_manifest, SHA, exact
from .service import RevisionError, fail
from . import checksum_authority

SOURCE_REMOTE = 'https://github.com/johnrraymond/main_computer'
REPOSITORY = 'johnrraymond/mc_binaries'
API = 'https://api.github.com/repos/' + REPOSITORY
REMOTE = 'https://github.com/' + REPOSITORY
SCHEMA = 'mc.revision.official-binaries.v3'
PLATFORM = 'linux-x86_64'
# Service identities are not synonyms. SLH is the local organization server.
SERVICE_ENTRIES = {
    'slh': 'main_computer/slh/organization_service.py',
    'stable-hub': 'main_computer/stable_hub.py',
    'seh': 'main_computer/seh/relay.py',
}
SERVICE_DEPLOYMENTS = {'slh': 'local-organization', 'stable-hub': 'remote-coolify', 'seh': 'external-relay'}
# Only these targets have an implemented native build/qualification pipeline.
# Do not invent a native local SLH or infer its platform from the remote services.
NAMES = ('seh', 'stable-hub')
UNIMPLEMENTED = tuple(name for name in SERVICE_ENTRIES if name not in NAMES)
MAX_ASSET = 2 * 1024**3 - 1
MAX_META = 65536
MAX_EVIDENCE = 64 * 1024**2
TAG = re.compile(r'safe-[1-9][0-9]{0,11}\Z')
FILES = ('manifest.json', *(name+'-linux-x86_64' for name in NAMES), *(name+'-verification.json' for name in NAMES))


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
            if code==404 and url==API+'/releases/latest':
                fail('OFFICIAL_RELEASE_NOT_FOUND','No latest official release is available.',409)
            fail('OFFICIAL_REMOTE_UNAVAILABLE' if code in (429,500,502,503,504) else 'OFFICIAL_REMOTE_REFUSED',f'Official repository HTTP {code}.',503 if code in (429,500,502,503,504) else 409)
        except (OSError, TimeoutError) as e:
            fail('OFFICIAL_REMOTE_UNAVAILABLE',f'Official repository connection failed ({type(e).__name__}).',503)
    def _latest_metadata(self):
        with self.open(API+'/releases/latest') as r: raw=r.read(MAX_META+1)
        try:
            if len(raw)>MAX_META:raise ValueError()
            m=json.loads(raw);tag=m['tag_name']
            if m['draft'] is not False or m['prerelease'] is not False or not TAG.fullmatch(tag):raise ValueError()
            assets=m['assets']
            if not isinstance(assets,list) or any(not isinstance(x,dict) or not isinstance(x.get('name'),str) or not isinstance(x.get('state'),str) for x in assets):raise ValueError()
            return tag,{x['name'] for x in assets if x['state']=='uploaded'}
        except (ValueError,TypeError,KeyError,AttributeError):fail('OFFICIAL_RELEASE_INVALID','Expected valid published Safe Mode release metadata.',409)

    def latest(self):
        tag,assets=self._latest_metadata()
        if not set(FILES)<=assets:fail('OFFICIAL_RELEASE_INVALID','Expected a complete published Safe Mode release.',409)
        return tag

    def latest_for_preparation(self):
        # A readable published Safe Mode release lacking current assets is not
        # a reuse candidate. This does not relax receiver admission or allow
        # connection errors to masquerade as missing binaries.
        try:
            tag,assets=self._latest_metadata()
            if not set(FILES)<=assets:
                fail('OFFICIAL_RELEASE_INCOMPATIBLE',f'{tag} lacks current service assets; no automatic reuse.',409)
            return tag
        except RevisionError as exc:
            if exc.code!='OFFICIAL_RELEASE_NOT_FOUND':raise
        with self.open(API+'/releases?per_page=1') as r:raw=r.read(MAX_META+1)
        try:
            if len(raw)<=MAX_META and json.loads(raw)==[]:return None
        except (ValueError,UnicodeError):pass
        fail('OFFICIAL_RELEASE_INVALID','No latest complete release; official release listing is not empty or valid.',409)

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


def manifest(raw,tag=None):
    try:
        if len(raw)>MAX_META:raise ValueError()
        m=json.loads(raw)
        if set(m)!={'schema','repository','channel','sequence','tag','artifacts'} or raw_manifest(m)!=raw:raise ValueError()
        if m['schema']!=SCHEMA or m['repository']!=REPOSITORY or m['channel']!='safe-mode' or type(m['sequence']) is not int or not 0<m['sequence']<10**12 or m['tag']!='safe-'+str(m['sequence']) or (tag is not None and m['tag']!=tag) or set(m['artifacts'])!=set(NAMES):raise ValueError()
        for name,row in m['artifacts'].items():
            if set(row)!={'entry','source_revision','blob_sha256','size','platform','evidence_sha256','evidence_size','admission'}:raise ValueError()
            if not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}',row['source_revision']) or not SHA.fullmatch(row['blob_sha256']) or not SHA.fullmatch(row['evidence_sha256']):raise ValueError()
            if row['entry']!=SERVICE_ENTRIES[name] or row['platform']!=PLATFORM or row['admission']!='scoped-native-testing-only' or type(row['size']) is not int or not 0<row['size']<=MAX_ASSET or type(row['evidence_size']) is not int or not 0<row['evidence_size']<=MAX_EVIDENCE:raise ValueError()
        if len({row['blob_sha256'] for row in m['artifacts'].values()})!=len(NAMES):raise ValueError()
        return m
    except (ValueError,TypeError,AttributeError,KeyError):fail('OFFICIAL_MANIFEST_REJECTED','Manifest identity, schema or compatibility invalid.',409)


def verify_evidence_identity(name, row, path):
    """The published evidence must describe the actual named service, not only bytes."""
    if name not in NAMES or row.get('entry') != SERVICE_ENTRIES[name]:
        fail('OFFICIAL_SERVICE_IDENTITY_MISMATCH','Service entry differs from canonical role.',409)
    with Path(path).open('rb') as stream:
        raw = stream.read(MAX_EVIDENCE+1)
    if (len(raw),sha(raw)) != (row['evidence_size'],row['evidence_sha256']):
        fail('OFFICIAL_EVIDENCE_MISMATCH','Verification evidence differs.',409)
    try:
        evidence=json.loads(raw)
        if (not isinstance(evidence,dict) or evidence.get('name')!=name
                or evidence.get('entry')!=row['entry']
                or any(evidence.get(k)!=row[k] for k in ('size','blob_sha256','source_revision','admission'))
                or evidence.get('production_promotion') is not False):raise ValueError()
    except (ValueError,TypeError,UnicodeError,KeyError):
        fail('OFFICIAL_SERVICE_IDENTITY_MISMATCH','Verification evidence does not bind the exact service entry and artifact.',409)
    return raw


class OfficialBinaries:
    def __init__(self,state_root,remote=None):
        self.root=Path(state_root)/'binary-revisions'/'official'
        self.remote=remote or GitHubReleases()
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
            if sha(raw)!=digest:fail('OFFICIAL_MANIFEST_REJECTED','Cached release digest differs.',409)
            m=manifest(raw)
            for name,row in m['artifacts'].items():
                verify_blob(folder/(name+'-linux-x86_64'),row)
                verify_evidence_identity(name,row,folder/(name+'-verification.json'))
        except FileNotFoundError:fail('OFFICIAL_BINARY_MISSING','No complete cached official release.',404)
        return m
    def release_manifest(self, tag, *, expected_digest=None):
        """Read the official manifest without downloading or activating assets."""
        if not isinstance(tag,str) or not TAG.fullmatch(tag):
            fail('OFFICIAL_RELEASE_INVALID','Invalid historical release selection.',409)
        if expected_digest is not None:exact(expected_digest,SHA,'release digest')
        self.root.mkdir(parents=True,exist_ok=True)
        with temporary(self.root) as tmp:
            self.remote.get(tag,'manifest.json',tmp,MAX_META)
            with tmp.open('rb') as f:raw=f.read(MAX_META+1)
            m=manifest(raw,tag);digest=sha(raw)
        if expected_digest is not None and digest!=expected_digest:
            fail('OFFICIAL_MANIFEST_REJECTED','Selected release manifest digest differs.',409)
        return digest,m,raw

    def verified_artifact(self, tag, name, *, expected_digest=None):
        """Read one official historical asset without selecting a receiver release."""
        if name not in NAMES:fail('OFFICIAL_RELEASE_INVALID','Invalid historical asset selection.',409)
        digest,m,raw=self.release_manifest(tag,expected_digest=expected_digest)
        folder=self.directory(digest)
        if folder.resolve()!=folder.absolute():fail('OFFICIAL_RELEASE_INVALID','Redirected release cache.',409)
        folder.mkdir(parents=True,exist_ok=True)
        row=m['artifacts'][name]
        def obtain(filename,maximum,is_blob):
            dest=folder/filename
            if dest.is_symlink():fail('OFFICIAL_RELEASE_INVALID','Redirected release asset.',409)
            def check(path):
                if is_blob:verify_blob(path,row)
                else:verify_evidence_identity(name,row,path)
            try:check(dest)
            except (FileNotFoundError,RevisionError):
                with temporary(folder) as tmp:
                    self.remote.get(tag,filename,tmp,maximum);check(tmp);os.replace(tmp,dest)
            return dest
        binary=obtain(name+'-linux-x86_64',row['size'],True)
        evidence=obtain(name+'-verification.json',row['evidence_size'],False)
        meta=folder/'manifest.json'
        if meta.is_symlink():fail('OFFICIAL_RELEASE_INVALID','Redirected release manifest.',409)
        if meta.exists() and fingerprint(meta)!=(len(raw),digest):fail('OFFICIAL_MANIFEST_REJECTED','Cached manifest differs.',409)
        if not meta.exists():atomic_write(meta,raw)
        evidence_raw=verify_evidence_identity(name,row,evidence)
        return digest,row,binary,evidence_raw

    def snapshot(self,db):
        auto,active,high,_=self.policy(db)
        return {'autoUpdate':auto,'manual':not auto,'active':active or '', 'highest_sequence':high,'remote':REMOTE,'source_remote':SOURCE_REMOTE,'status':'RECEIVER' if auto else 'MANUAL','native_service':'NOT_SERVICE_CERTIFIED','publisher_available':False, 'publication_phase':'BIN03B','native_targets_unimplemented':list(UNIMPLEMENTED)}
    def status(self):
        with self.transaction() as db: state=self.snapshot(db)
        if state['active']:
            try:state['release']=self.inspect(state['active']);state['cache']='VERIFIED_SCOPED_BUILD'
            except RevisionError as exc:state['cache']=exc.code
        else:state['cache']='NOT_INSTALLED'
        state['trust']='GITHUB_REPOSITORY_AUTHORITY'
        state['independent_checksum']=checksum_authority.status()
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
        tag=self.remote.latest()
        self.root.mkdir(parents=True,exist_ok=True)
        with temporary(self.root) as mf:
            self.remote.get(tag,'manifest.json',mf,MAX_META)
            raw=mf.read_bytes();m=manifest(raw,tag);digest=sha(raw)
            checksum_authority.observe(tag,digest)
            with self.transaction() as db:
                _,prior,high,highest=self.policy(db)
                if m['sequence']<high or (m['sequence']==high and digest!=highest):fail('OFFICIAL_RELEASE_ROLLBACK','Remote revision is older or equivocated.',409)
            folder=self.directory(digest);folder.mkdir(parents=True,exist_ok=True)
            for name,row in m['artifacts'].items():
                if cancelled():fail('BINARY_RETRIEVAL_CANCELLED','Receiver shutting down.',409)
                for filename,maximum,is_blob in ((name+'-linux-x86_64',row['size'],True),(name+'-verification.json',row['evidence_size'],False)):
                    def check(path):
                        if is_blob:verify_blob(path,row)
                        else:verify_evidence_identity(name,row,path)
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
            atomic_write(folder/'manifest.json',raw);self.inspect(digest)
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
                # Never hide manifest, rollback, compatibility or HTTP 404 failures.
                if state['release']['sequence']!=state['highest_sequence']:raise
                state['offline']=True
        if state['cache']!='VERIFIED_SCOPED_BUILD':fail('SAFE_MODE_BINARY_UNAVAILABLE','Verified native service release not available.',503)
        if state['autoUpdate'] and state['release']['sequence']!=state['highest_sequence']:fail('OFFICIAL_RELEASE_ROLLBACK','Receiver mode cannot use a manually rolled back revision.',409)
        return state


def publish_staged(svc, *, root=None, approval=None):
    """Only BIN03B verified preparation and exact explicit approval may publish."""
    with svc.transaction() as db:
        svc.manual(db)
    if root is None or approval is None:
        fail('BINARY_PUBLICATION_APPROVAL_REQUIRED','BIN03B requires verified preparation and an exact reviewed approval; legacy staging cannot publish.',409)
    from .binary_publication import Publication
    return Publication(root,policy=svc).publish(approval)
