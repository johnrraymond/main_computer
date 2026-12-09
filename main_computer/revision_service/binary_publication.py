"""BIN03B: exact prepared-pair publication; no compiler or ordinary Git writes.

Only the operator commits/pushes metadata. Remote mutation is confined to the
coded binary repository and to one reviewed release. A durable local
journal plus remote release/asset inventory reconciliation makes an interrupted upload safe
to retry; no force, clobber, delete or automatic release rollback.
"""
from __future__ import annotations

import json
import http.client
from http.client import HTTPSConnection
from pathlib import Path
import stat
import tempfile
import time
import uuid
from urllib.parse import urlencode
from contextlib import contextmanager

from . import official_binaries as o
from . import native_preparation as p
from .binaries import atomic_write, fingerprint, raw_manifest, sha, verify_blob
from .service import RevisionError, fail

SOURCE_REPO = 'johnrraymond/main_computer'
META = ('.gitattributes', 'manifest.json', 'seh-verification.json', 'slh-verification.json', 'preparation.json')
ROW = ('source_revision', 'blob_sha256', 'size', 'platform', 'evidence_sha256', 'evidence_size', 'admission')
SCHEMA = 'mc.revision.binary-publication.v2'


def refuse(code, message, status=409):
    fail(code, message, status)


def direct(path, *, directory=False):
    path = Path(path)
    try:
        st = path.lstat()
        if (path.resolve() != path or getattr(st, 'st_file_attributes', 0) & 0x400
                or not (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode))):
            raise ValueError()
    except (OSError, ValueError, RuntimeError):
        refuse('BINARY_PUBLICATION_PATH_REFUSED', 'Expected an ordinary file/directory at the fixed publication path.')
    return path


def read_small(path, maximum=o.MAX_META):
    with direct(path).open('rb') as f:
        raw = f.read(maximum + 1)
    if len(raw) > maximum:
        refuse('BINARY_PUBLICATION_SIZE_REFUSED', 'Publication metadata exceeds its bound.')
    return raw


def committed(root, rel, expected):
    # Exact blob and ordinary Git mode; no symlink, smudge filter or line-ending
    # approximation may stand in for the reviewed bytes.
    tree = p.git(root, '--no-replace-objects', 'ls-tree', 'HEAD', '--', rel).split(b'\t', 1)[0].split()
    if len(tree) != 3 or tree[0] not in (b'100644', b'100755') or tree[1] != b'blob':
        return False
    return p.git(root, '--no-replace-objects', 'show', 'HEAD:' + rel) == expected


def command_for(repo, paths, message):
    from tools.hub_control.common.deployment import _render_git_commit_push_command, _powershell_single_quote
    prefix='Set-Location -LiteralPath ' + _powershell_single_quote(str(repo)) + ' -ErrorAction Stop; '
    return prefix + (_render_git_commit_push_command([{'path': x} for x in paths], commit_message=message) if paths else 'git push origin HEAD')


def verify_source_origin(root, plan):
    """Use the incumbent source checkout read authority, not the binaries PAT.

    Observe the remote default HEAD using the existing isolated Git transport.
    Require the actual remote commit to be available locally and to contain
    all prepared source revisions in its ancestry.
    Nothing is fetched, committed or pushed here.
    """
    from .publication_preflight import CheckoutGit, origin_target
    from .origin_publication import OriginTransport
    destination='github.com/'+SOURCE_REPO
    if origin_target(CheckoutGit(),root)!=destination:
        refuse('BINARY_SOURCE_ROOT_REFUSED','Expected the incumbent HTTPS Main Computer origin.',403)
    target={'alias':'origin','kind':'github-origin','url':o.SOURCE_REMOTE+'.git','destination':destination}
    transport=OriginTransport(root,target)
    state=root/'runtime/reports/native-distribution/publication';state.mkdir(parents=True,exist_ok=True)
    from .remote_ops import translated
    with translated(), transport.scratch(root,state) as (repo,fmt):
        _,raw=transport.run(repo,'ls-remote','--exit-code',target['url'],'HEAD',target=target,timeout=60)
        lines=raw.splitlines()
        fields=lines[0].decode('ascii').split('\t') if len(lines)==1 else []
        if len(fields)!=2 or fields[1]!='HEAD' or not p.OID.fullmatch(fields[0]):
            refuse('BINARY_SOURCE_NOT_PUSHED','Cannot verify the official source default HEAD.',403)
        head=fields[0]
        if transport.run(repo,'cat-file','-t',head,allow=(0,1,128))[1].strip()!=b'commit':
            refuse('BINARY_SOURCE_FETCH_REQUIRED','Official source HEAD is not available locally; fetch the current source revision first.',403)
        for revision in plan['source_revisions']:
            if (transport.run(repo,'cat-file','-t',revision,allow=(0,1,128))[1].strip()!=b'commit'
                    or transport.run(repo,'merge-base','--is-ancestor',revision,head,allow=(0,1,128))[0]):
                refuse('BINARY_SOURCE_NOT_PUSHED','Prepared source revision is not in official source default-branch history.',403)


class GitHubPublisher:
    """Reuse the admitted sibling's incumbent Git credential over direct HTTPS.

    No extra PAT store, gh executable, redirect, proxy, or arbitrary endpoint.
    GitHub authorization remains authoritative; no independent checksum yet.
    """
    def __init__(self, root):
        self.root=Path(root).resolve()
        self._token=None

    @contextmanager
    def session(self):
        from .origin_publication import github_credential
        repo=p.Preparation(self.root).check_repo()
        target={'alias':'origin','kind':'github-origin','url':o.REMOTE+'.git','destination':'github.com/'+o.REPOSITORY}
        from .remote_ops import translated
        with translated():_,password=github_credential(repo,target)
        try:
            token=password.decode('ascii')
            if not token or any(ord(c)<33 or ord(c)>126 for c in token):raise ValueError()
        except (UnicodeError,ValueError):
            refuse('CREDENTIAL_REQUIRED','Existing GitHub helper did not return a usable API credential.',403)
        self._token=token
        try:yield self
        finally:self._token=None

    def request(self, host, endpoint, method='GET', body=None, *, size=None, timeout=120):
        if host not in ('api.github.com','uploads.github.com') or not endpoint.startswith('/'+self.base+'/') and endpoint!='/'+self.base:
            refuse('BINARY_PUBLICATION_REMOTE_REFUSED','Unadmitted GitHub endpoint.',403)
        if self._token is None:refuse('CREDENTIAL_REQUIRED','Existing GitHub credential session required.',403)
        headers={'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28',
                 'User-Agent':'Main-Computer-Binary-Publisher','Authorization':'Bearer '+self._token}
        if body is not None:
            headers['Content-Type']='application/octet-stream' if size is not None else 'application/json'
            headers['Content-Length']=str(size if size is not None else len(body))
        conn=None
        try:
            conn=HTTPSConnection(host,timeout=timeout)
            conn.request(method,endpoint,body=body,headers=headers)
            response=conn.getresponse()
            status=response.status
            if status in (401,403):
                refuse('BINARY_PUBLICATION_API_AUTH_REFUSED',f'GitHub API refused the incumbent credential (HTTP {status}); check existing repository/API permissions.',403)
            if not 200<=status<300:
                refuse('BINARY_PUBLICATION_REMOTE_REFUSED',f'GitHub API returned HTTP {status}; no automatic mutation retry. Inspect the journal and retry the exact approval.',503)
            raw=response.read(32*1024*1024+1)
            if len(raw)>32*1024*1024:raise ValueError()
            result=json.loads(raw)
            return result
        except (OSError,http.client.HTTPException):
            refuse('BINARY_PUBLICATION_REMOTE_UNCERTAIN','GitHub operation did not return a confirmed result; inspect the journal and retry the exact approval.',503)
        except (ValueError,TypeError):
            refuse('BINARY_PUBLICATION_REMOTE_INVALID','GitHub returned an unexpected response.',503)
        finally:
            if conn is not None:conn.close()

    def api(self, endpoint, method='GET', data=None, *, pages=False):
        if not pages:return self.request('api.github.com','/'+endpoint,method,raw_manifest(data) if data is not None else None)
        # Explicit same-repository page numbers; never follow an untrusted Link URL.
        result=[]
        for page in range(1,101):
            rows=self.request('api.github.com','/'+endpoint+'&page='+str(page))
            if not isinstance(rows,list) or len(rows)>100:
                refuse('BINARY_PUBLICATION_REMOTE_INVALID','Invalid GitHub page.',503)
            result.extend(rows)
            if len(rows)<100:return result
        refuse('BINARY_PUBLICATION_REMOTE_INVALID','GitHub pagination exceeds the inspection bound.',503)

    @property
    def base(self): return 'repos/' + o.REPOSITORY

    def preflight(self, plan):
        repo = self.api(self.base)
        if repo.get('full_name') != o.REPOSITORY or repo.get('private') is not False or repo.get('default_branch') != 'main' or repo.get('permissions', {}).get('push') is not True:
            refuse('BINARY_PUBLICATION_REPO_REFUSED', 'Expected public mc_binaries, main branch, and authorized publisher write access.', 403)
        verify_source_origin(self.root,plan)
        head = self.api(self.base + '/git/ref/heads/main')
        if head.get('ref') != 'refs/heads/main' or head.get('object', {}).get('sha') != plan['metadata_commit']:
            refuse('BINARY_METADATA_NOT_PUSHED', 'Push the reviewed mc_binaries metadata commit to main before publication.')

    def releases(self): return self.api(self.base+'/releases?per_page=100', pages=True)
    def tags(self): return self.api(self.base+'/git/matching-refs/tags/safe-')
    def claim(self, tag, commit): return self.api(self.base+'/git/refs', 'POST', {'ref':'refs/tags/'+tag,'sha':commit})
    def create(self, tag, commit, body):
        return self.api(self.base+'/releases','POST',{'tag_name':tag,'target_commitish':commit,'name':tag,'body':body,'draft':True,'prerelease':False,'make_latest':'false'})
    def assets(self, release_id): return self.api(self.base+f'/releases/{release_id}/assets?per_page=100', pages=True)
    def upload(self, release_id, path):
        if type(release_id) is not int or release_id<=0 or path.name not in o.FILES:
            refuse('BINARY_PUBLICATION_ASSET_CONFLICT','Invalid reviewed asset destination.')
        with direct(path).open('rb') as stream:
            size=path.stat().st_size
            if not 0<size<=o.MAX_ASSET:refuse('BINARY_PUBLICATION_SIZE_REFUSED','Invalid release asset size.')
            return self.request('uploads.github.com','/'+self.base+f'/releases/{release_id}/assets?'+urlencode({'name':path.name}),'POST',stream,size=size,timeout=1800)
    def finish(self, release_id): return self.api(self.base+f'/releases/{release_id}', 'PATCH', {'draft':False,'prerelease':False,'make_latest':'true'})
    def latest(self): return self.api(self.base+'/releases/latest')


class Publication:
    def __init__(self, root, policy=None, remote=None):
        self.root = Path(root).resolve()
        self.prep = p.Preparation(self.root, policy=policy)
        self.policy = self.prep.policy
        self.repo = self.prep.repo
        self.home = self.prep.reports / 'publication'
        self.pointer = self.home / 'staged.json'
        self.remote = remote

    def manual(self): self.prep.manual()

    def stage(self, sequence):
        if type(sequence) is not int or not 0 < sequence < 10**12:
            refuse('INVALID_BINARY_SEQUENCE', 'Expected positive Safe Mode release sequence.')
        self.manual()
        with p.preparation_lock(self.root):
            self.manual()
            verified = self.prep.verify()
            if p.git(self.repo,'symbolic-ref','--short','HEAD').strip()!=b'main':
                refuse('BINARY_PUBLICATION_BRANCH_REFUSED','Stage and commit binary metadata on main.')
            draft = verified['manifest']; digest = verified['digest']
            folder = Path(verified['directory']); tag = 'safe-'+str(sequence)
            with self.policy.transaction() as db:
                self.policy.manual(db)
                if sequence < self.policy.policy(db)[2]: refuse('BINARY_PUBLICATION_ROLLBACK', 'Release sequence is below the local receiver high-water mark.')
            m = {'schema':o.SCHEMA,'repository':o.REPOSITORY,'channel':'safe-mode','sequence':sequence,'tag':tag,
                 'artifacts':{n:{k:draft['artifacts'][n][k] for k in ROW} for n in o.NAMES}}
            raw = raw_manifest(m); o.manifest(raw, tag)
            with self.policy.transaction() as db:
                self.policy.manual(db); _,_,high,high_digest=self.policy.policy(db)
                if sequence==high and sha(raw)!=high_digest:
                    refuse('BINARY_PUBLICATION_ROLLBACK','Sequence conflicts with the local receiver high-water release.')
            parent = self.repo / 'releases'; dest = parent / tag
            if not parent.exists(): parent.mkdir()
            direct(parent, directory=True)
            files = {'.gitattributes':b'* -text -filter -ident\n','manifest.json':raw,'preparation.json':raw_manifest(draft)}
            for n in o.NAMES: files[n+'-verification.json'] = read_small(folder/(n+'-verification.json'),o.MAX_EVIDENCE)
            if not dest.exists():
                with tempfile.TemporaryDirectory(dir=parent, prefix='.stage-') as temp:
                    staged=Path(temp)/'release';staged.mkdir()
                    for name,data in files.items(): atomic_write(staged/name,data)
                    staged.rename(dest)
            direct(dest,directory=True)
            if set(x.name for x in dest.iterdir()) != set(META) or any(read_small(dest/name,o.MAX_EVIDENCE)!=data for name,data in files.items()):
                refuse('BINARY_PUBLICATION_SEQUENCE_CONFLICT','Sequence already has different staged metadata; never overwrite it.')
            self.manual()
            pointer={'schema':SCHEMA,'tag':tag,'preparation_digest':digest,'manifest_digest':sha(raw)}
            unborn=p.git(self.repo,'rev-parse','--verify','HEAD',check=False).returncode!=0
            paths=[f'releases/{tag}/{name}' for name in META if unborn or not committed(self.repo,f'releases/{tag}/{name}',files[name])]
            # Commit the existing Preparation-owned nested ignore file. An
            # already-cloned sibling need not have a root .gitignore at all.
            ignore_rel='prepared/.gitignore';ignore_raw=read_small(self.repo/ignore_rel)
            required={b'/*/seh-linux-x86_64',b'/*/slh-linux-x86_64'}
            prior=p.git(self.repo,'--no-replace-objects','show','HEAD:'+ignore_rel,check=False)
            if prior.returncode or not required<=set(prior.stdout.splitlines()):
                if not required<=set(ignore_raw.splitlines()):refuse('BINARY_PUBLICATION_PAYLOAD_NOT_IGNORED','Expected the prepared payload ignore rules.')
                paths.insert(0,ignore_rel)
            # Also include the exact generated root file, if present and new.
            # Never pull arbitrary edits in an existing root ignore file into
            # the scoped commit; nested rules independently protect payloads.
            ignore=self.repo/'.gitignore'
            generated={b'/prepared/*/seh-linux-x86_64',b'/prepared/*/slh-linux-x86_64',b'/.prepare-*'}
            if ignore.is_file() and set(read_small(ignore).splitlines())==generated:
                prior=p.git(self.repo,'--no-replace-objects','show','HEAD:.gitignore',check=False)
                if prior.returncode or not generated<=set(prior.stdout.splitlines()):paths.insert(0,'.gitignore')
            for n in o.NAMES:
                rel=f'prepared/{digest}/{n}-linux-x86_64'
                if p.git(self.repo,'check-ignore','--',rel,check=False).returncode:
                    refuse('BINARY_PUBLICATION_PAYLOAD_NOT_IGNORED','Prepared executables must be ignored by Git.')
            self.manual();atomic_write(self.pointer,raw_manifest(pointer))
            return {'status':'METADATA_STAGED','production_promotion':False,**pointer,'metadata_paths':paths,
                    'commit_push_command':command_for(self.repo,paths,'Publish binary metadata '+tag)}

    def local(self):
        self.manual(); self.prep.check_repo()
        try: pointer=json.loads(read_small(self.pointer))
        except (ValueError,TypeError): refuse('BINARY_PUBLICATION_NOT_STAGED','Stage verified preparation metadata first.')
        if not isinstance(pointer,dict) or set(pointer)!={'schema','tag','preparation_digest','manifest_digest'} or pointer['schema']!=SCHEMA or not isinstance(pointer['tag'],str) or not o.TAG.fullmatch(pointer['tag']) or any(not isinstance(pointer[k],str) or not o.SHA.fullmatch(pointer[k]) for k in ('preparation_digest','manifest_digest')):
            refuse('BINARY_PUBLICATION_POINTER_REFUSED','Invalid staged publication pointer.')
        verified=self.prep.verify()
        if verified['digest']!=pointer['preparation_digest']:
            refuse('BINARY_PUBLICATION_STALE','Current verified prepared digest differs from the staged review.')
        folder=Path(verified['directory']);dest=direct(self.repo/'releases'/pointer['tag'],directory=True)
        if set(x.name for x in dest.iterdir())!=set(META):refuse('BINARY_PUBLICATION_METADATA_REFUSED','Unexpected staged metadata members.')
        raw=read_small(dest/'manifest.json');m=o.manifest(raw,pointer['tag'])
        with self.policy.transaction() as db:
            self.policy.manual(db);_,_,high,high_digest=self.policy.policy(db)
            if m['sequence']<high or (m['sequence']==high and sha(raw)!=high_digest):
                refuse('BINARY_PUBLICATION_ROLLBACK','Staged metadata is below or conflicts with the local receiver high-water mark.')
        if sha(raw)!=pointer['manifest_digest'] or read_small(dest/'preparation.json')!=raw_manifest(verified['manifest']) or m['artifacts']!={n:{k:verified['manifest']['artifacts'][n][k] for k in ROW} for n in o.NAMES}:
            refuse('BINARY_PUBLICATION_STALE','Staged manifest does not bind the verified prepared pair.')
        if p.git(self.repo,'symbolic-ref','--short','HEAD').strip()!=b'main':
            refuse('BINARY_PUBLICATION_BRANCH_REFUSED','Commit binary metadata on main.')
        if p.git(self.repo,'rev-parse','--verify','HEAD',check=False).returncode:
            refuse('BINARY_METADATA_NOT_COMMITTED','Commit exact staged metadata before publication.')
        head=p.git(self.repo,'rev-parse','HEAD').decode().strip()
        if not p.OID.fullmatch(head):refuse('BINARY_METADATA_NOT_COMMITTED','Commit the staged metadata first.')
        for name in META:
            data=read_small(dest/name,o.MAX_EVIDENCE)
            if not committed(self.repo,f'releases/{m["tag"]}/{name}',data):
                refuse('BINARY_METADATA_NOT_COMMITTED','Commit exact staged metadata before publication.')
        paths={'manifest.json':dest/'manifest.json'}
        expected={name:fingerprint(path) for name,path in paths.items()}
        for n,row in m['artifacts'].items():
            b=n+'-linux-x86_64';e=n+'-verification.json'
            paths[b]=direct(folder/b);paths[e]=direct(dest/e)
            verify_blob(paths[b],row)
            if fingerprint(paths[e])!=(row['evidence_size'],row['evidence_sha256']):refuse('BINARY_PUBLICATION_METADATA_REFUSED','Evidence differs from staged manifest.')
            expected[b]=(row['size'],row['blob_sha256']);expected[e]=(row['evidence_size'],row['evidence_sha256'])
            # A binary must never be committed as a regular Git object.
            tracked=p.git(self.repo,'ls-files','--',paths[b].relative_to(self.repo).as_posix()).strip()
            if tracked or p.git(self.repo,'--no-replace-objects','ls-tree','HEAD','--',paths[b].relative_to(self.repo).as_posix()).strip():
                refuse('BINARY_PUBLICATION_PAYLOAD_TRACKED','Executable is tracked in Git; release assets only.')
        plan={**pointer,'repository':o.REPOSITORY,'metadata_commit':head,
              'source_revisions':sorted({verified['manifest']['source_revision'],*(row['source_revision'] for row in m['artifacts'].values())}),
              'assets':{n:{'size':size,'sha256':h} for n,(size,h) in sorted(expected.items())},'production_promotion':False}
        return plan,paths,m

    def review(self):
        with p.preparation_lock(self.root):
            plan,_,_=self.local()
            return {'status':'REVIEWED','approval':sha(raw_manifest(plan)),'plan':plan}

    def publisher_check(self):
        """Explicit read-only remote authorization/preflight, never an upload."""
        with p.preparation_lock(self.root):
            plan,_,_=self.local()
            remote=self.remote or GitHubPublisher(self.root)
            with remote.session():remote.preflight(plan)
            return {'status':'PUBLISHER_PREFLIGHT_PASS','approval':sha(raw_manifest(plan)),
                    'repository':o.REPOSITORY,'credential_source':'INCUMBENT_GIT_HELPER',
                    'release_write_tested':False,'production_promotion':False}

    def journal(self, approval, state, **fields):
        record={'schema':SCHEMA,'approval':approval,'status':state,'production_promotion':False,'updated_at':time.time(),**fields}
        path=self.home/'operations'/approval/'report.json'
        atomic_write(path.parent/'events'/(str(time.time_ns())+'-'+uuid.uuid4().hex+'.json'),raw_manifest(record))
        atomic_write(path,raw_manifest(record))
        atomic_write(self.home/'latest.json',raw_manifest(record))
        return {**record,'report':str(path)}

    @staticmethod
    def remote_state(remote, plan):
        tag=plan['tag'];seq=int(tag[5:]);releases=remote.releases();refs=remote.tags()
        if not isinstance(releases,list) or not isinstance(refs,list) or not all(isinstance(row,dict) for row in releases+refs):
            refuse('BINARY_PUBLICATION_REMOTE_INVALID','Invalid release or tag inventory.')
        matches=[];found=[]
        for row in releases:
            t=row.get('tag_name','')
            if isinstance(t,str) and o.TAG.fullmatch(t):
                if int(t[5:])>seq:refuse('BINARY_PUBLICATION_ROLLBACK','A higher Safe Mode release already exists.')
                if t==tag:matches.append(row)
        for row in refs:
            ref=row.get('ref','');t=ref.removeprefix('refs/tags/') if isinstance(ref,str) else ''
            if isinstance(t,str) and o.TAG.fullmatch(t):
                if int(t[5:])>seq:refuse('BINARY_PUBLICATION_ROLLBACK','A higher Safe Mode tag already exists.')
                if t==tag:found.append(row)
        if len(matches)>1 or len(found)>1:refuse('BINARY_PUBLICATION_REMOTE_CONFLICT','Ambiguous remote tag/release.')
        if found and (found[0].get('object',{}).get('type')!='commit' or found[0].get('object',{}).get('sha')!=plan['metadata_commit']):
            refuse('BINARY_PUBLICATION_REMOTE_CONFLICT','Remote tag points to a different commit.')
        if matches and not found:refuse('BINARY_PUBLICATION_REMOTE_CONFLICT','Existing release has no exact reserved tag.')
        return (matches[0] if matches else None),bool(found)

    @staticmethod
    def assets(remote, release, plan, *, complete=False):
        if (type(release.get('id')) is not int or release['id']<=0 or release.get('tag_name')!=plan['tag'] or release.get('prerelease') is not False or type(release.get('draft')) is not bool or release.get('body')!='MC binary publication '+sha(raw_manifest(plan))):
            refuse('BINARY_PUBLICATION_REMOTE_CONFLICT','Remote release is not the reviewed publication.')
        rows=remote.assets(release['id']);seen=set()
        if not isinstance(rows,list) or not all(isinstance(row,dict) for row in rows):refuse('BINARY_PUBLICATION_REMOTE_INVALID','Invalid remote asset inventory.')
        for row in rows:
            name=row.get('name');expected=plan['assets'].get(name)
            if name in seen or not expected or row.get('state')!='uploaded' or row.get('size')!=expected['size']:
                refuse('BINARY_PUBLICATION_ASSET_CONFLICT','Remote asset is unexpected, incomplete, or has a different size; no overwrite.')
            seen.add(name)
        if complete and seen!=set(plan['assets']):refuse('BINARY_PUBLICATION_INCOMPLETE','Not every expected asset is uploaded.')
        return seen

    def publish(self, approval):
        if not isinstance(approval,str) or not o.SHA.fullmatch(approval):refuse('BINARY_PUBLICATION_APPROVAL_REQUIRED','Supply the exact reviewed publication digest.')
        self.manual()
        with p.preparation_lock(self.root):
            plan,paths,m=self.local()
            if sha(raw_manifest(plan))!=approval:refuse('BINARY_PUBLICATION_STALE','Approval no longer matches the prepared bytes and metadata commit.')
            remote=self.remote or GitHubPublisher(self.root)
            step='PREFLIGHT';release_id=None;uploaded=[]
            self.journal(approval,'RUNNING',step=step,plan=plan)
            try:
                with remote.session():
                    remote.preflight(plan)
                    release,tag_exists=self.remote_state(remote,plan)
                    if not tag_exists:
                        step='RESERVE_TAG';self.manual();self.journal(approval,'RUNNING',step=step,plan=plan)
                        remote.claim(m['tag'],plan['metadata_commit'])
                        release,tag_exists=self.remote_state(remote,plan)
                        if not tag_exists:refuse('BINARY_PUBLICATION_REMOTE_UNCERTAIN','Tag reservation not verified.')
                    if release is None:
                        step='CREATE_DRAFT';self.manual();self.journal(approval,'RUNNING',step=step,plan=plan)
                        remote.create(m['tag'],plan['metadata_commit'],'MC binary publication '+approval)
                        release,_=self.remote_state(remote,plan)
                        if release is None:refuse('BINARY_PUBLICATION_REMOTE_UNCERTAIN','Draft creation not verified.')
                    release_id=release['id']
                    seen=self.assets(remote,release,plan,complete=not release['draft'])
                    if release['draft']:
                        for name in o.FILES:
                            if name in seen:continue
                            step='UPLOAD:'+name;self.manual();self.journal(approval,'RUNNING',step=step,plan=plan,release_id=release_id,uploaded=uploaded)
                            expected=plan['assets'][name]
                            if fingerprint(direct(paths[name]))!=(expected['size'],expected['sha256']):refuse('BINARY_PUBLICATION_STALE','Local asset changed before upload.')
                            remote.upload(release_id,paths[name])
                            release,_=self.remote_state(remote,plan)
                            if release is None or release['id']!=release_id or not release['draft']:refuse('BINARY_PUBLICATION_REMOTE_CONFLICT','Draft changed during upload.')
                            seen=self.assets(remote,release,plan)
                            if name not in seen:refuse('BINARY_PUBLICATION_REMOTE_UNCERTAIN','Uploaded asset not present.')
                            uploaded.append(name)
                        step='FINAL_REVIEW';self.manual()
                        # Recheck the actual prepared source/ELF/evidence, all
                        # metadata, remote refs and asset inventory before exposing it.
                        if self.local()[0]!=plan:refuse('BINARY_PUBLICATION_STALE','Prepared inputs changed during upload.')
                        remote.preflight(plan);release,_=self.remote_state(remote,plan)
                        if release is None or release['id']!=release_id or not release['draft']:refuse('BINARY_PUBLICATION_REMOTE_CONFLICT','Draft changed before finalization.')
                        self.assets(remote,release,plan,complete=True)
                        step='PUBLISH';self.journal(approval,'RUNNING',step=step,plan=plan,release_id=release_id,uploaded=uploaded)
                        with self.policy.transaction() as db:
                            self.policy.manual(db)
                            remote.finish(release_id)
                    step='RECONCILE';release,_=self.remote_state(remote,plan)
                    if release is None or release['id']!=release_id or release['draft']:refuse('BINARY_PUBLICATION_REMOTE_UNCERTAIN','Published release not verified.')
                    self.assets(remote,release,plan,complete=True)
                    latest=remote.latest()
                    if latest.get('id')!=release_id or latest.get('tag_name')!=m['tag'] or latest.get('draft') is not False:
                        refuse('BINARY_PUBLICATION_NOT_LATEST','Exact release exists but is not confirmed as latest.')
                return self.journal(approval,'PUBLISHED_SCOPED_TESTING_ONLY',step='COMPLETE',plan=plan,release_id=release_id,uploaded=uploaded,independent_checksum=o.checksum_authority.observe(plan['tag'],plan['manifest_digest']))
            except BaseException as exc:
                self.journal(approval,'RECONCILIATION_REQUIRED',step=step,plan=plan,release_id=release_id,uploaded=uploaded,code=getattr(exc,'code',type(exc).__name__))
                raise


def publication_root(service):
    from .publication_preflight import trusted
    root=service.checkout_root
    return root if root is not None and trusted(service,root) else None


def observation(root, svc, state=None):
    state=state if state is not None else svc.status()
    result={**state,'publication_phase':'BIN03B','publisher_available':False,'preparation_available':False}
    if root is None:return result
    pub=Publication(root,policy=svc)
    result['preparation_available']=bool(state['manual'])
    result['preparation']={**p.preparation_observation(root),'publication':'BIN03B'}
    for path,name in ((pub.pointer,'staged_publication'),(pub.home/'latest.json','publication_operation')):
        try:
            row=json.loads(read_small(path))
            if isinstance(row,dict) and row.get('schema')==SCHEMA:
                # These files contain generated, bounded metadata only.
                result[name]=row
        except (RevisionError,ValueError,TypeError):pass
    # This is local UI eligibility, not a claim of remote API authorization.
    result['publisher_available']=bool(state['manual'] and result.get('staged_publication'))
    result['publisher_authorization']='CHECK_ON_PUBLISH' if result['publisher_available'] else 'NOT_ELIGIBLE'
    return result
