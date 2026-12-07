"""BIN03B: exact prepared-pair publication; no compiler or ordinary Git writes.

Only the operator commits/pushes metadata. Remote mutation is confined to the
coded binary repository and to one reviewed signed release. A durable local
journal plus remote exact-byte reconciliation makes an interrupted upload safe
to retry; no force, clobber, delete or automatic release rollback.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import time
import uuid
from contextlib import contextmanager

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from . import official_binaries as o
from . import native_preparation as p
from .binaries import atomic_write, fingerprint, raw_manifest, sha, verify_blob
from .service import RevisionError, fail

TOKEN = 'MAIN_COMPUTER_OFFICIAL_BINARY_GITHUB_TOKEN'
TRUST_REL = 'main_computer/revision_service/official_binary_trust.json'
SOURCE_REPO = 'johnrraymond/main_computer'
META = ('.gitattributes', 'manifest.json', 'manifest.sig', 'seh-verification.json', 'slh-verification.json', 'preparation.json')
ROW = ('source_revision', 'blob_sha256', 'size', 'platform', 'evidence_sha256', 'evidence_size', 'admission')
SCHEMA = 'mc.revision.binary-publication.v1'


def refuse(code, message, status=409):
    fail(code, message, status)


def pubhex(key):
    return key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()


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


def private_key(root, path):
    path = Path(path).expanduser().absolute()
    direct(path)
    for parent in (root, root.parent / 'mc_binaries'):
        if path == parent or parent in path.parents:
            refuse('PUBLISHER_KEY_LOCATION_REFUSED', 'Keep the private key outside both repositories.', 403)
    if os.name != 'nt' and path.stat().st_mode & 0o077:
        refuse('PUBLISHER_KEY_PERMISSIONS_REFUSED', 'Private key must be readable only by its owner.', 403)
    try:
        key = serialization.load_pem_private_key(read_small(path, 16384), password=None)
    except (ValueError, TypeError):
        refuse('INVALID_PUBLISHER_KEY', 'Expected an unencrypted, protected Ed25519 PEM key.', 403)
    if not isinstance(key, Ed25519PrivateKey):
        refuse('INVALID_PUBLISHER_KEY', 'Expected Ed25519 private key.', 403)
    return key


def committed(root, rel, expected):
    # Exact blob and ordinary Git mode; no symlink, smudge filter or line-ending
    # approximation may stand in for the reviewed bytes.
    tree = p.git(root, '--no-replace-objects', 'ls-tree', 'HEAD', '--', rel).split(b'\t', 1)[0].split()
    if len(tree) != 3 or tree[0] not in (b'100644', b'100755') or tree[1] != b'blob':
        return False
    return p.git(root, '--no-replace-objects', 'show', 'HEAD:' + rel) == expected


def source_trust(root, key):
    raw = read_small(root / TRUST_REL)
    try:
        enrolled = json.loads(raw)
    except ValueError:
        refuse('OFFICIAL_TRUST_NOT_PROVISIONED', 'Invalid enrolled source key.')
    if enrolled != {'ed25519_public_key': pubhex(key)} or not committed(root, TRUST_REL, raw):
        refuse('PUBLISHER_TRUST_NOT_COMMITTED', 'Enroll and commit the same public key in Main Computer source before signing.', 403)
    if Path(os.fsdecode(p.git(root, 'rev-parse', '--show-toplevel').strip())).resolve() != root:
        refuse('BINARY_SOURCE_ROOT_REFUSED', 'Expected the source Git checkout.', 403)
    for args in (('remote', 'get-url', '--all', 'origin'), ('remote', 'get-url', '--push', '--all', 'origin')):
        urls = p.git(root, *args).decode().splitlines()
        if len(urls) != 1 or urls[0] not in {o.SOURCE_REMOTE, o.SOURCE_REMOTE+'.git', 'git@github.com:'+SOURCE_REPO+'.git', 'ssh://git@github.com/'+SOURCE_REPO+'.git'}:
            refuse('BINARY_SOURCE_ROOT_REFUSED', 'Source origin is not the coded Main Computer repository.', 403)


def command_for(repo, paths, message):
    from tools.hub_control.common.deployment import _render_git_commit_push_command, _powershell_single_quote
    prefix='Set-Location -LiteralPath ' + _powershell_single_quote(str(repo)) + ' -ErrorAction Stop; '
    return prefix + (_render_git_commit_push_command([{'path': x} for x in paths], commit_message=message) if paths else 'git push origin HEAD')


def verify_source_origin(root, plan):
    """Use the incumbent source checkout read authority, not the binaries PAT.

    Observe the remote default HEAD using the existing isolated Git transport.
    Require the actual remote commit to be available locally and to contain
    the enrolled public key and all prepared source revisions in its ancestry.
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
        rc,raw=transport.run(repo,'show',head+':'+TRUST_REL,allow=(0,1,128),limit=o.MAX_META)
        try: enrolled=json.loads(raw) if rc==0 else None
        except (ValueError,TypeError):enrolled=None
        if enrolled!={'ed25519_public_key':plan['public_key']}:
            refuse('PUBLISHER_TRUST_NOT_PUSHED','Push the enrolled public key to the official source default branch first.',403)
        for revision in plan['source_revisions']:
            if (transport.run(repo,'cat-file','-t',revision,allow=(0,1,128))[1].strip()!=b'commit'
                    or transport.run(repo,'merge-base','--is-ancestor',revision,head,allow=(0,1,128))[0]):
                refuse('BINARY_SOURCE_NOT_PUSHED','Prepared source revision is not in official source default-branch history.',403)


class GitHubPublisher:
    """Only the dedicated credential. No shell, inherited gh login, or custom host.

    GitHub reports uploaded asset SHA-256 digests; absence is a refusal, not
    an excuse to trust filenames or sizes. All API paths are generated here.
    """
    def __init__(self, root):
        self.root=Path(root).resolve()
        self.token = os.environ.get(TOKEN)
        self.exe = shutil.which('gh')
        if not self.token or not self.exe:
            refuse('OFFICIAL_PUBLISHER_REQUIRED', 'Publisher token and GitHub CLI required.', 403)

    @contextmanager
    def session(self):
        with tempfile.TemporaryDirectory(prefix='mc-binary-gh-') as folder:
            self.config = folder
            yield self

    def run(self, args, data=None, *, timeout=120):
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('GH_', 'GITHUB_', 'GIT_')) and k.upper() not in (TOKEN,'HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','SSL_CERT_FILE','SSL_CERT_DIR')}
        env.update(GH_TOKEN=self.token, GH_HOST='github.com', GH_CONFIG_DIR=self.config,
                   GH_PROMPT_DISABLED='1', GH_NO_UPDATE_NOTIFIER='1', GIT_TERMINAL_PROMPT='0', NO_COLOR='1')
        try:
            with tempfile.TemporaryFile() as stdout:
                result = subprocess.run([self.exe, *args], input=data, stdout=stdout,
                                        stderr=subprocess.DEVNULL, env=env, cwd=self.config,
                                        timeout=timeout, shell=False)
                stdout.seek(0);output=stdout.read(32*1024*1024+1)
            if len(output)>32*1024*1024:
                refuse('BINARY_PUBLICATION_REMOTE_INVALID','GitHub response exceeds the inspection bound.',503)
        except (OSError, subprocess.SubprocessError):
            refuse('BINARY_PUBLICATION_REMOTE_UNCERTAIN', 'GitHub operation did not return a verified result; review the journal and retry the exact approval.', 503)
        if result.returncode:
            # gh error output can contain request or credential material. Never
            # persist or display it. An uncertain mutation is reconciled next run.
            refuse('BINARY_PUBLICATION_REMOTE_REFUSED', 'GitHub rejected the operation or its outcome is uncertain; inspect the exact draft before retrying.', 503)
        return output

    def api(self, endpoint, method='GET', data=None, *, pages=False):
        args = ['api', '--hostname', 'github.com', '--method', method, '-H', 'Accept: application/vnd.github+json', '-H', 'X-GitHub-Api-Version: 2022-11-28', endpoint]
        if pages: args += ['--paginate', '--slurp']
        if data is not None: args += ['--input', '-']
        raw = self.run(args, raw_manifest(data) if data is not None else None)
        try:
            result = json.loads(raw)
            if pages:
                if not isinstance(result, list) or not all(isinstance(x, list) for x in result): raise ValueError()
                return [item for page in result for item in page]
            return result
        except (ValueError, TypeError):
            refuse('BINARY_PUBLICATION_REMOTE_INVALID', 'GitHub returned an unexpected response.', 503)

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
    def upload(self, tag, path):
        self.run(['release','upload',tag,str(path),'--repo', 'github.com/'+o.REPOSITORY], timeout=1800)
    def finish(self, release_id): return self.api(self.base+f'/releases/{release_id}', 'PATCH', {'draft':False,'prerelease':False,'make_latest':'true'})
    def latest(self): return self.api(self.base+'/releases/latest')


class Publication:
    def __init__(self, root, policy=None, remote=None):
        self.root = Path(root).resolve()
        self.prep = p.Preparation(self.root, policy=policy)
        self.policy = self.prep.policy
        self.repo = self.prep.repo
        self.home = self.prep.reports / 'publication'
        self.pointer = self.home / 'signed.json'
        self.remote = remote

    def manual(self): self.prep.manual()

    def stage(self, sequence, signing_key):
        if type(sequence) is not int or not 0 < sequence < 10**12:
            refuse('INVALID_BINARY_SEQUENCE', 'Expected positive Safe Mode release sequence.')
        self.manual()
        with p.preparation_lock(self.root):
            self.manual()
            key = private_key(self.root, signing_key)
            pub = self.policy.public_key()
            if pubhex(pub) != pubhex(key.public_key()):
                refuse('PUBLISHER_KEY_MISMATCH', 'Private key does not match the source-enrolled public key.', 403)
            source_trust(self.root, pub)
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
            raw = raw_manifest(m); sig = key.sign(raw); o.manifest(raw, sig, pub, tag)
            with self.policy.transaction() as db:
                self.policy.manual(db); _,_,high,high_digest=self.policy.policy(db)
                if sequence==high and sha(raw)!=high_digest:
                    refuse('BINARY_PUBLICATION_ROLLBACK','Sequence conflicts with the local receiver high-water release.')
            parent = self.repo / 'releases'; dest = parent / tag
            if not parent.exists(): parent.mkdir()
            direct(parent, directory=True)
            files = {'.gitattributes':b'* -text -filter -ident\n','manifest.json':raw,'manifest.sig':sig,'preparation.json':raw_manifest(draft)}
            for n in o.NAMES: files[n+'-verification.json'] = read_small(folder/(n+'-verification.json'),o.MAX_EVIDENCE)
            if not dest.exists():
                with tempfile.TemporaryDirectory(dir=parent, prefix='.sign-') as temp:
                    staged=Path(temp)/'release';staged.mkdir()
                    for name,data in files.items(): atomic_write(staged/name,data)
                    staged.rename(dest)
            direct(dest,directory=True)
            if set(x.name for x in dest.iterdir()) != set(META) or any(read_small(dest/name,o.MAX_EVIDENCE)!=data for name,data in files.items()):
                refuse('BINARY_PUBLICATION_SEQUENCE_CONFLICT','Sequence already has different signed metadata; never overwrite it.')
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
            return {'status':'SIGNED_METADATA_STAGED','production_promotion':False,**pointer,'metadata_paths':paths,
                    'commit_push_command':command_for(self.repo,paths,'Publish binary metadata '+tag)}

    def local(self):
        self.manual(); self.prep.check_repo()
        try: pointer=json.loads(read_small(self.pointer))
        except (ValueError,TypeError): refuse('BINARY_PUBLICATION_NOT_STAGED','Stage verified preparation metadata first.')
        if not isinstance(pointer,dict) or set(pointer)!={'schema','tag','preparation_digest','manifest_digest'} or pointer['schema']!=SCHEMA or not isinstance(pointer['tag'],str) or not o.TAG.fullmatch(pointer['tag']) or any(not isinstance(pointer[k],str) or not o.SHA.fullmatch(pointer[k]) for k in ('preparation_digest','manifest_digest')):
            refuse('BINARY_PUBLICATION_POINTER_REFUSED','Invalid signed publication pointer.')
        pub=self.policy.public_key();source_trust(self.root,pub)
        verified=self.prep.verify()
        if verified['digest']!=pointer['preparation_digest']:
            refuse('BINARY_PUBLICATION_STALE','Current verified prepared digest differs from the signed review.')
        folder=Path(verified['directory']);dest=direct(self.repo/'releases'/pointer['tag'],directory=True)
        if set(x.name for x in dest.iterdir())!=set(META):refuse('BINARY_PUBLICATION_METADATA_REFUSED','Unexpected signed metadata members.')
        raw=read_small(dest/'manifest.json');sig=read_small(dest/'manifest.sig',64);m=o.manifest(raw,sig,pub,pointer['tag'])
        with self.policy.transaction() as db:
            self.policy.manual(db);_,_,high,high_digest=self.policy.policy(db)
            if m['sequence']<high or (m['sequence']==high and sha(raw)!=high_digest):
                refuse('BINARY_PUBLICATION_ROLLBACK','Signed metadata is below or conflicts with the local receiver high-water mark.')
        if sha(raw)!=pointer['manifest_digest'] or read_small(dest/'preparation.json')!=raw_manifest(verified['manifest']) or m['artifacts']!={n:{k:verified['manifest']['artifacts'][n][k] for k in ROW} for n in o.NAMES}:
            refuse('BINARY_PUBLICATION_STALE','Signed manifest does not bind the verified prepared pair.')
        if p.git(self.repo,'symbolic-ref','--short','HEAD').strip()!=b'main':
            refuse('BINARY_PUBLICATION_BRANCH_REFUSED','Commit binary metadata on main.')
        if p.git(self.repo,'rev-parse','--verify','HEAD',check=False).returncode:
            refuse('BINARY_METADATA_NOT_COMMITTED','Commit exact signed metadata before publication.')
        head=p.git(self.repo,'rev-parse','HEAD').decode().strip()
        if not p.OID.fullmatch(head):refuse('BINARY_METADATA_NOT_COMMITTED','Commit the signed metadata first.')
        for name in META:
            data=read_small(dest/name,o.MAX_EVIDENCE)
            if not committed(self.repo,f'releases/{m["tag"]}/{name}',data):
                refuse('BINARY_METADATA_NOT_COMMITTED','Commit exact signed metadata before publication.')
        paths={'manifest.json':dest/'manifest.json','manifest.sig':dest/'manifest.sig'}
        expected={name:fingerprint(path) for name,path in paths.items()}
        for n,row in m['artifacts'].items():
            b=n+'-linux-x86_64';e=n+'-verification.json'
            paths[b]=direct(folder/b);paths[e]=direct(dest/e)
            verify_blob(paths[b],row)
            if fingerprint(paths[e])!=(row['evidence_size'],row['evidence_sha256']):refuse('BINARY_PUBLICATION_METADATA_REFUSED','Evidence differs from signed manifest.')
            expected[b]=(row['size'],row['blob_sha256']);expected[e]=(row['evidence_size'],row['evidence_sha256'])
            # A binary must never be committed as a regular Git object.
            tracked=p.git(self.repo,'ls-files','--',paths[b].relative_to(self.repo).as_posix()).strip()
            if tracked or p.git(self.repo,'--no-replace-objects','ls-tree','HEAD','--',paths[b].relative_to(self.repo).as_posix()).strip():
                refuse('BINARY_PUBLICATION_PAYLOAD_TRACKED','Executable is tracked in Git; release assets only.')
        plan={**pointer,'repository':o.REPOSITORY,'metadata_commit':head,'public_key':pubhex(pub),
              'source_revisions':sorted({verified['manifest']['source_revision'],*(row['source_revision'] for row in m['artifacts'].values())}),
              'assets':{n:{'size':size,'sha256':h} for n,(size,h) in sorted(expected.items())},'production_promotion':False}
        return plan,paths,m

    def review(self):
        with p.preparation_lock(self.root):
            plan,_,_=self.local()
            return {'status':'REVIEWED','approval':sha(raw_manifest(plan)),'plan':plan}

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
        if (type(release.get('id')) is not int or release['id']<=0 or release.get('tag_name')!=plan['tag'] or release.get('prerelease') is not False or type(release.get('draft')) is not bool or release.get('body')!='MC signed binary publication '+sha(raw_manifest(plan))):
            refuse('BINARY_PUBLICATION_REMOTE_CONFLICT','Remote release is not the reviewed publication.')
        rows=remote.assets(release['id']);seen=set()
        if not isinstance(rows,list) or not all(isinstance(row,dict) for row in rows):refuse('BINARY_PUBLICATION_REMOTE_INVALID','Invalid remote asset inventory.')
        for row in rows:
            name=row.get('name');expected=plan['assets'].get(name)
            if name in seen or not expected or row.get('state')!='uploaded' or row.get('size')!=expected['size'] or row.get('digest')!='sha256:'+expected['sha256']:
                refuse('BINARY_PUBLICATION_ASSET_CONFLICT','Remote asset is unexpected, incomplete, or has a different SHA-256; no overwrite.')
            seen.add(name)
        if complete and seen!=set(plan['assets']):refuse('BINARY_PUBLICATION_INCOMPLETE','Not every signed asset is verified remotely.')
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
                        remote.create(m['tag'],plan['metadata_commit'],'MC signed binary publication '+approval)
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
                            remote.upload(m['tag'],paths[name])
                            release,_=self.remote_state(remote,plan)
                            if release is None or release['id']!=release_id or not release['draft']:refuse('BINARY_PUBLICATION_REMOTE_CONFLICT','Draft changed during upload.')
                            seen=self.assets(remote,release,plan)
                            if name not in seen:refuse('BINARY_PUBLICATION_REMOTE_UNCERTAIN','Uploaded asset not verified.')
                            uploaded.append(name)
                        step='FINAL_REVIEW';self.manual()
                        # Recheck the actual prepared source/ELF/evidence, all
                        # metadata, remote refs and assets before exposing it.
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
                return self.journal(approval,'PUBLISHED_SCOPED_TESTING_ONLY',step='COMPLETE',plan=plan,release_id=release_id,uploaded=uploaded)
            except BaseException as exc:
                self.journal(approval,'RECONCILIATION_REQUIRED',step=step,plan=plan,release_id=release_id,uploaded=uploaded,code=getattr(exc,'code',type(exc).__name__))
                raise


    def accept_receiver(self, approval, *, remote=None):
        """Independent public receiver, with a separate durable cache/policy.

        This cannot change the operator's active binary selection or run a
        service. A repeat can reuse the isolated cache. No publisher token is
        consumed by the public read transport.
        """
        if not isinstance(approval,str) or not o.SHA.fullmatch(approval):
            refuse('BINARY_PUBLICATION_APPROVAL_REQUIRED','Supply the exact published approval digest.')
        journal=json.loads(read_small(self.home/'operations'/approval/'report.json'))
        plan=journal.get('plan',{})
        if journal.get('status')!='PUBLISHED_SCOPED_TESTING_ONLY' or journal.get('approval')!=approval or sha(raw_manifest(plan))!=approval:
            refuse('BINARY_PUBLICATION_NOT_VERIFIED','Require a complete verified publication receipt.')
        state_root=self.home/'receiver-acceptance'/'cache'
        receiver=o.OfficialBinaries(state_root,remote=remote,key=self.policy.public_key())
        if receiver.remote.latest()!=plan['tag']:
            refuse('BINARY_RECEIVER_RELEASE_CHANGED','Public latest tag differs from the published approval.')
        state=receiver.pull_latest(automatic=True)
        if (state.get('active')!=plan['manifest_digest'] or state.get('cache')!='VERIFIED_SCOPED_BUILD'
                or state.get('release',{}).get('tag')!=plan['tag'] or not state.get('autoUpdate')):
            refuse('BINARY_RECEIVER_ACCEPTANCE_REFUSED','Public receiver did not admit the exact published pair.')
        report=self.home/'receiver-acceptance'/approval/'report.json'
        result={'status':'PUBLIC_RECEIVER_ACCEPTANCE_PASS','production_promotion':False,'approval':approval,
                'manifest_digest':state['active'],'tag':plan['tag'],'cache':state['cache'],'autoUpdate':state['autoUpdate'],
                'native_service':state['native_service'],'report':str(report)}
        atomic_write(report,raw_manifest(result))
        return result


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
    for path,name in ((pub.pointer,'signed_publication'),(pub.home/'latest.json','publication_operation')):
        try:
            row=json.loads(read_small(path))
            if isinstance(row,dict) and row.get('schema')==SCHEMA:
                # These files contain generated, bounded metadata only.
                result[name]=row
        except (RevisionError,ValueError,TypeError):pass
    result['publisher_available']=bool(state['manual'] and state.get('trust')=='ENROLLED' and o.publisher_available() and result.get('signed_publication'))
    return result
