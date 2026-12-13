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
META = ('.gitattributes', 'manifest.json', *(name+'-verification.json' for name in o.NAMES), 'preparation.json')
ROW = ('entry', 'source_revision', 'blob_sha256', 'size', 'platform', 'evidence_sha256', 'evidence_size', 'admission')
SCHEMA = 'mc.revision.binary-publication.v3'


def refuse(code, message, status=409):
    fail(code, message, status)



# Recovery commands describe operator intent. They do not run a build, stage,
# commit, push, or upload on behalf of a failed publication.
PUB_CLI = 'python -m tools.revision_official_binaries '
PREP_CLI = 'python -m tools.native_distribution '
STAGE_COMMAND = PUB_CLI + 'stage-prepared --admit-scoped-testing'


def action(label, *commands):
    return {'label': label, 'commands': list(commands)}


def preparation_options():
    return [action('Inspect available executables and planned builds', PREP_CLI+'inventory'),
            action('Attempt the actual local organization SLH compiler', PREP_CLI+'compile slh'),
            action('Check the existing preparation without changing it', PREP_CLI+'verify'),
            action('Prepare using qualified executables only; never compile', PREP_CLI+'prepare --no-build'),
            action('Prepare and allow required compilation', PREP_CLI+'prepare'),
            action('After successful preparation, stage current metadata', STAGE_COMMAND)]


class PublicationRecovery(RevisionError):
    def __init__(self, code, message, options, *, note=None, status=409):
        super().__init__(code, message, status)
        self.details = {'next_actions': options}
        if note: self.details['recovery_note'] = note
        if o.UNIMPLEMENTED:
            self.details['missing_native_targets'] = list(o.UNIMPLEMENTED)
            self.details['native_target_note'] = ('The commands operate on currently registered targets only. '
                'A complete three-service release requires the missing native targets to be qualified; '
                'compile slh attempts the real entry but does not admit unqualified output.')

    def payload(self):
        return {**super().payload(), **self.details}


def blocked(code, message, options, *, note=None):
    raise PublicationRecovery(code, message, options, note=note)


def pointer_shape(pointer):
    return (isinstance(pointer, dict)
            and set(pointer)=={'schema','tag','preparation_digest','manifest_digest'}
            and isinstance(pointer['schema'],str)
            and isinstance(pointer['tag'],str) and o.TAG.fullmatch(pointer['tag'])
            and all(isinstance(pointer[k],str) and o.SHA.fullmatch(pointer[k])
                    for k in ('preparation_digest','manifest_digest')))


def obsolete_pointer(pointer):
    if not pointer_shape(pointer): return False
    prefix, _, version = SCHEMA.rpartition('.v')
    old_prefix, _, old_version = pointer['schema'].rpartition('.v')
    return (old_prefix==prefix and old_version.isascii() and old_version.isdecimal()
            and len(old_version)<=6 and 0<int(old_version)<int(version))


def pointer_refused(pointer=None):
    if obsolete_pointer(pointer):
        blocked('BINARY_PUBLICATION_POINTER_REFUSED',
                'Staged publication uses an obsolete schema; prepare and stage under the current contract.',
                preparation_options(),
                note='Fresh automatic staging can supersede an obsolete pointer only after its historical release is confirmed published. Existing releases are not modified.')
    blocked('BINARY_PUBLICATION_POINTER_REFUSED','Invalid staged publication pointer.',
            [action('Inspect distribution state', PREP_CLI+'inventory', PUB_CLI+'status')],
            note='The staged identity cannot be trusted. No automatic replacement or publication is authorized.')


def not_staged():
    blocked('BINARY_PUBLICATION_NOT_STAGED','Stage verified preparation metadata first.',
            preparation_options(), note='Choose a preparation path only if verification fails. Run the metadata commit/push command emitted by staging.')


def approval_required(code, message):
    blocked(code, message, [action('Review the current publication plan and save fresh approval', PUB_CLI+'publisher-check'),
                            action('After successful preflight, explicitly publish', PUB_CLI+'publish')])


def restage_required(code, message):
    blocked(code, message, preparation_options(),
            note='Verify preparation first. Restaging must not replace an unfinished different publication.')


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


class SourceOriginBlocked(RevisionError):
    """Operator-only remediation, using the existing command/payload convention."""
    def __init__(self, code, message, root, *, action=None, command=None, **details):
        super().__init__(code, message, 403, retryable=bool(command))
        self.details = {'repo_root':str(root), 'recovery_action':action,
                        **details}
        if command:
            self.details['corrective_command'] = command
            self.details['retry_command'] = 'python -m tools.revision_official_binaries publisher-check'

    def payload(self):
        return {**super().payload(), **self.details}


def source_command_prefix(root, fetch_url, push_url=None):
    from tools.hub_control.common.deployment import _powershell_single_quote as quote
    prefix = 'Set-Location -LiteralPath '+quote(str(root))+' -ErrorAction Stop; '
    for name, flag, url in (('sourceFetch','',fetch_url),('sourcePush',' --push',push_url)):
        if url is None:continue
        prefix += ('$'+name+' = @(git remote get-url'+flag+' --all origin); '
                   'if ($LASTEXITCODE -ne 0 -or $'+name+'.Count -ne 1 -or $'+name+'[0] -cne '+quote(url)
                   +') { throw "Source origin changed; rerun publisher-check" }; ')
    return prefix


def source_command(root, fetch_url, *args):
    return (source_command_prefix(root,fetch_url)+'git '+' '.join(args)
            +'; if ($LASTEXITCODE -ne 0) { throw "Git recovery failed" }')


def verify_source_origin(root, plan):
    """Observe the official default branch; suggest, never execute, recovery.

    Only a fast-forward to an exact required source commit is eligible for a
    push suggestion. Every outgoing commit must itself be required by the
    reviewed plan, and all its changed paths must belong to the incumbent
    native input envelope. Unrelated working-tree edits are never staged.
    """
    from .publication_preflight import CheckoutGit, origin_target, urls, github_destination
    from .origin_publication import OriginTransport
    from .remote_ops import translated
    from tools.hub_control.common.deployment import _powershell_single_quote as quote
    root=Path(root).resolve()
    destination='github.com/'+SOURCE_REPO
    git=CheckoutGit()
    if origin_target(git,root)!=destination:
        refuse('BINARY_SOURCE_ROOT_REFUSED','Expected the incumbent HTTPS Main Computer origin.',403)
    # The push destination is already admitted by origin_target. Also admit
    # the fetch destination before emitting any operator command using origin.
    fetch_urls=urls(git,root,'origin')
    if len(fetch_urls)!=1 or github_destination(fetch_urls[0])!=destination:
        refuse('BINARY_SOURCE_ROOT_REFUSED','Expected the official Main Computer fetch origin.',403)
    push_urls=urls(git,root,'origin',True)
    if len(push_urls)!=1 or github_destination(push_urls[0])!=destination:
        refuse('BINARY_SOURCE_ROOT_REFUSED','Expected the official Main Computer push origin.',403)
    target={'alias':'origin','kind':'github-origin','url':o.SOURCE_REMOTE+'.git','destination':destination}
    transport=OriginTransport(root,target)
    state=root/'runtime/reports/native-distribution/publication';state.mkdir(parents=True,exist_ok=True)
    with translated(), transport.scratch(root,state) as (repo,fmt):
        _,raw=transport.run(repo,'ls-remote','--symref','--exit-code',target['url'],'HEAD',target=target,timeout=60)
        try:
            lines=[line.split('\t') for line in raw.decode('ascii').splitlines()]
            sym,oid=lines
            ref=sym[0].removeprefix('ref: ');head=oid[0]
            if (len(sym)!=2 or len(oid)!=2 or sym[1]!='HEAD' or oid[1]!='HEAD'
                    or not sym[0].startswith('ref: refs/heads/') or not p.OID.fullmatch(head)
                    or len(head)!=(40 if fmt=='sha1' else 64)):
                raise ValueError()
            if transport.branch(repo,ref.removeprefix('refs/heads/'))!=ref:
                raise ValueError()
        except (ValueError,UnicodeError):
            refuse('BINARY_SOURCE_NOT_PUSHED','Cannot verify the official source default HEAD and branch; no recovery command generated.',403)
        required=set(plan['source_revisions'])
        if not required or any(not isinstance(r,str) or not p.OID.fullmatch(r) or len(r)!=len(head) for r in required):
            refuse('BINARY_SOURCE_NOT_PUSHED','Invalid prepared source revision identity.',403)
        details={'remote_head':head,'remote_ref':ref,'required_revisions':sorted(required)}
        def has_commit(rev):
            return transport.run(repo,'cat-file','-t',rev,allow=(0,1,128))[1].strip()==b'commit'
        def fetch_needed(message):
            raise SourceOriginBlocked('BINARY_SOURCE_FETCH_REQUIRED',message,root,action='FETCH',
                command=source_command(root,fetch_urls[0],'fetch','--no-tags','--no-recurse-submodules','origin',quote(ref)),**details)
        def blocked(message, **more):
            raise SourceOriginBlocked('BINARY_SOURCE_NOT_PUSHED',message,root,action='MANUAL_REVIEW',**details,**more)
        if not has_commit(head):
            fetch_needed('Official source HEAD is not available locally; fetch the current source revision first.')
        if any(not has_commit(rev) for rev in required):
            fetch_needed('A required source commit is not available locally; fetch the official default branch and retry.')
        def ancestor(old,new):
            rc,_=transport.run(repo,'merge-base','--is-ancestor',old,new,allow=(0,1,128))
            if rc==128:
                fetch_needed('Source ancestry is incomplete locally; fetch the official default branch and retry.')
            return rc==0
        missing=sorted(r for r in required if not ancestor(r,head))
        if not missing:return
        details['unpublished_revisions']=missing
        candidates=[r for r in missing if all(ancestor(other,r) for other in missing)]
        if len(candidates)!=1 or not ancestor(head,candidates[0]):
            blocked('Prepared source history is divergent or cannot be pushed as one fast-forward; no push command generated.')
        candidate=candidates[0]
        _,out=transport.run(repo,'rev-list','--parents','--max-count=101',head+'..'+candidate)
        rows=[line.split() for line in out.decode('ascii').splitlines()]
        if (not rows or len(rows)>100 or any(not row or any(not p.OID.fullmatch(r) for r in row) for row in rows)):
            blocked('Outgoing source history cannot be safely bounded; no push command generated.')
        outgoing={row[0] for row in rows}
        if outgoing!=set(missing):
            blocked('The exact required revision would also push other commits; no push command generated.',
                    unrelated_commits=sorted(outgoing-required),outgoing_commits=sorted(outgoing))
        if any(len(row)!=2 for row in rows):
            blocked('Outgoing history contains a merge or root commit; no push command generated.',outgoing_commits=sorted(outgoing))
        scope,required_paths=p.native_source_scope(root)
        unrelated=set()
        for rev,parent in rows:
            _,paths=transport.run(repo,'diff-tree','--no-commit-id','--name-only','-r','-z','--no-renames',parent,rev)
            import os
            for path in (os.fsdecode(item) for item in paths.split(b'\0') if item):
                if ((path in p.INERT_DOCUMENTS and path not in required_paths)
                        or not any(path==base or path.startswith(base+'/') for base in scope)):
                    unrelated.add(path)
        if unrelated:
            blocked('A required commit contains changes outside the native source envelope; no push command generated.',
                    unrelated_paths=sorted(unrelated),outgoing_commits=sorted(outgoing))
        # Recheck the observed branch and HEAD in the suggested PowerShell
        # command immediately before a normal non-forced exact-ref push.
        # Git still enforces fast-forward semantics if the remote moves.
        command=(source_command_prefix(root,fetch_urls[0],push_urls[0])+
                 '$sourceHead = @(git ls-remote --symref --exit-code origin HEAD); '
                 'if ($LASTEXITCODE -ne 0 -or $sourceHead.Count -ne 2 -or '
                 '$sourceHead[0] -cne '+quote('ref: '+ref+'\tHEAD')+' -or '
                 '$sourceHead[1] -cne '+quote(head+'\tHEAD')+') { throw "Source remote changed; rerun publisher-check" }; '
                 'git -c remote.origin.mirror=false push --no-follow-tags --recurse-submodules=no origin '+quote(candidate+':'+ref)
                 +'; if ($LASTEXITCODE -ne 0) { throw "Git recovery failed" }')
        raise SourceOriginBlocked('BINARY_SOURCE_NOT_PUSHED',
            'The exact required source commit is not pushed; review the generated fast-forward command.',root,
            action='PUSH',command=command,outgoing_commits=sorted(outgoing),**details)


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
                 'User-Agent':'Main-Computer-Binary-Publisher','Authorization':'Bearer '+self._token,'Cache-Control':'no-cache'}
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
            blocked('BINARY_METADATA_NOT_PUSHED', 'Push the reviewed mc_binaries metadata commit to main before publication.', [action('Regenerate the metadata commit/push command', STAGE_COMMAND)], note='Review the generated command and its outgoing commits before pushing; then rerun publisher-check.')

    def sequence_inventory(self):
        repo=self.api(self.base)
        if repo.get('full_name')!=o.REPOSITORY or repo.get('private') is not False or repo.get('default_branch')!='main':
            refuse('BINARY_PUBLICATION_REPO_REFUSED','Expected official public mc_binaries main.')
        head=self.api(self.base+'/git/ref/heads/main')
        oid=head.get('object',{}).get('sha')
        if head.get('ref')!='refs/heads/main' or not isinstance(oid,str) or not p.OID.fullmatch(oid):
            refuse('BINARY_PUBLICATION_REMOTE_INVALID','Invalid official metadata branch.')
        return oid,self.releases(),self.tags()

    def releases(self): return self.api(self.base+'/releases?per_page=100', pages=True)
    def tags(self): return self.api(self.base+'/git/matching-refs/tags/safe-')
    def release(self, release_id):
        if type(release_id) is not int or release_id<=0:
            refuse('BINARY_PUBLICATION_REMOTE_INVALID','Invalid release identifier.')
        return self.api(self.base+f'/releases/{release_id}')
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
        self.approval_receipt = self.home / 'preflight-approval.json'
        self.remote = remote

    def manual(self): self.prep.manual()

    def verify_preparation(self):
        if o.UNIMPLEMENTED:
            blocked('BINARY_PUBLICATION_NATIVE_TARGET_REQUIRED','Complete release requires qualified native targets: '+', '.join(o.UNIMPLEMENTED),preparation_options())
        try:
            return self.prep.verify()
        except FileNotFoundError:
            restage_required('PREPARATION_NOT_READY','Required preparation files are missing.')
        except RevisionError as exc:
            if exc.code in ('PREPARATION_STALE','PREPARATION_MANIFEST_REFUSED'):
                restage_required(exc.code,str(exc))
            if exc.code=='PREPARATION_POINTER_REFUSED':
                # A redirected pointer is never repaired by staging.
                if (self.repo/'prepared.json').is_symlink():raise
                restage_required(exc.code,str(exc))
            raise


    def next_sequence(self, digest):
        remote=self.remote or GitHubPublisher(self.root)
        with remote.session(): head,releases,refs=remote.sequence_inventory()
        if not isinstance(head,str) or not p.OID.fullmatch(head):
            refuse('BINARY_PUBLICATION_REMOTE_INVALID','Invalid official metadata branch.')
        if p.git(self.repo,'--no-replace-objects','merge-base','--is-ancestor',head,'HEAD',check=False).returncode:
            refuse('BINARY_METADATA_HISTORY_REQUIRED','Local mc_binaries main must include official main; synchronize the metadata checkout before automatic staging.')
        if not isinstance(releases,list) or not isinstance(refs,list) or not all(isinstance(row,dict) for row in releases+refs):
            refuse('BINARY_PUBLICATION_REMOTE_INVALID','Invalid release or tag inventory.')
        def number(tag):
            return int(tag[5:]) if isinstance(tag,str) and o.TAG.fullmatch(tag) else 0
        remote_numbers=[number(row.get('tag_name')) for row in releases]
        remote_numbers += [number(str(row.get('ref','')).removeprefix('refs/tags/')) for row in refs]
        local_numbers=[number(tag) for tag in p.git(self.repo,'tag','--list','safe-*').decode().splitlines()]
        parent=self.repo/'releases'
        if parent.exists():local_numbers += [number(path.name) for path in direct(parent,directory=True).iterdir()]
        with self.policy.transaction() as db:
            self.policy.manual(db);high=self.policy.policy(db)[2]
        ceiling=max([high,*remote_numbers,*local_numbers])
        if self.pointer.exists() or self.pointer.is_symlink():
            try: pointer=json.loads(read_small(self.pointer))
            except (ValueError,TypeError):pointer_refused()
            if not pointer_shape(pointer):pointer_refused(pointer)
            if pointer['schema']!=SCHEMA:
                if not obsolete_pointer(pointer):pointer_refused(pointer)
                # The old tag is only a collision/reconciliation hint. Do not
                # accept its schema, manifest or digest as current evidence.
                rows=[row for row in releases if row.get('tag_name')==pointer['tag']]
                tags=[row for row in refs if row.get('ref')=='refs/tags/'+pointer['tag']]
                if (len(rows)!=1 or rows[0].get('draft') is not False or len(tags)!=1):
                    blocked('BINARY_PUBLICATION_PENDING',
                            'Obsolete staged release is not confirmed published; no fresh sequence allocated.',
                            [action('Inspect local release state', PUB_CLI+'status', PREP_CLI+'inventory')],
                            note='Resolve the historical remote release before restaging. No old draft or tag will be changed.')
                return max(ceiling,number(pointer['tag']))+1
            previous=number(pointer['tag'])
            if pointer['preparation_digest']==digest:
                if previous<ceiling:refuse('BINARY_PUBLICATION_ROLLBACK','A higher sequence exists; do not automatically restage an older release.')
                return previous
            if not any(row.get('tag_name')==pointer['tag'] and row.get('draft') is False for row in releases):
                refuse('BINARY_PUBLICATION_PENDING','A different prepared release is already staged and not published; resolve it before automatic allocation.')
        return ceiling+1

    def stage(self, sequence=None):
        if sequence is not None and (type(sequence) is not int or not 0 < sequence < 10**12):
            refuse('INVALID_BINARY_SEQUENCE', 'Expected positive Safe Mode release sequence.')
        self.manual()
        with p.preparation_lock(self.root):
            self.manual()
            verified = self.verify_preparation()
            if p.git(self.repo,'symbolic-ref','--short','HEAD').strip()!=b'main':
                refuse('BINARY_PUBLICATION_BRANCH_REFUSED','Stage and commit binary metadata on main.')
            draft = verified['manifest']; digest = verified['digest']
            if sequence is None:sequence=self.next_sequence(digest)
            if not 0 < sequence < 10**12:refuse('INVALID_BINARY_SEQUENCE','Safe Mode sequence exhausted.')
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
            required={b'/*/seh-linux-x86_64',b'/*/stable-hub-linux-x86_64'}
            prior=p.git(self.repo,'--no-replace-objects','show','HEAD:'+ignore_rel,check=False)
            if prior.returncode or not required<=set(prior.stdout.splitlines()):
                if not required<=set(ignore_raw.splitlines()):refuse('BINARY_PUBLICATION_PAYLOAD_NOT_IGNORED','Expected the prepared payload ignore rules.')
                paths.insert(0,ignore_rel)
            # Also include the exact generated root file, if present and new.
            # Never pull arbitrary edits in an existing root ignore file into
            # the scoped commit; nested rules independently protect payloads.
            ignore=self.repo/'.gitignore'
            generated={b'/prepared/*/seh-linux-x86_64',b'/prepared/*/stable-hub-linux-x86_64',b'/.prepare-*'}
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
        if not self.pointer.exists() and not self.pointer.is_symlink():not_staged()
        try: pointer=json.loads(read_small(self.pointer))
        except (ValueError,TypeError):pointer_refused()
        if not pointer_shape(pointer) or pointer['schema']!=SCHEMA:pointer_refused(pointer)
        verified=self.verify_preparation()
        if verified['digest']!=pointer['preparation_digest']:
            restage_required('BINARY_PUBLICATION_STALE','Current verified prepared digest differs from the staged review.')
        folder=Path(verified['directory']);dest=direct(self.repo/'releases'/pointer['tag'],directory=True)
        if set(x.name for x in dest.iterdir())!=set(META):refuse('BINARY_PUBLICATION_METADATA_REFUSED','Unexpected staged metadata members.')
        raw=read_small(dest/'manifest.json');m=o.manifest(raw,pointer['tag'])
        with self.policy.transaction() as db:
            self.policy.manual(db);_,_,high,high_digest=self.policy.policy(db)
            if m['sequence']<high or (m['sequence']==high and sha(raw)!=high_digest):
                refuse('BINARY_PUBLICATION_ROLLBACK','Staged metadata is below or conflicts with the local receiver high-water mark.')
        if sha(raw)!=pointer['manifest_digest'] or read_small(dest/'preparation.json')!=raw_manifest(verified['manifest']) or m['artifacts']!={n:{k:verified['manifest']['artifacts'][n][k] for k in ROW} for n in o.NAMES}:
            restage_required('BINARY_PUBLICATION_STALE','Staged manifest does not bind the verified prepared artifacts.')
        if p.git(self.repo,'symbolic-ref','--short','HEAD').strip()!=b'main':
            refuse('BINARY_PUBLICATION_BRANCH_REFUSED','Commit binary metadata on main.')
        if p.git(self.repo,'rev-parse','--verify','HEAD',check=False).returncode:
            blocked('BINARY_METADATA_NOT_COMMITTED','Commit exact staged metadata before publication.', [action('Regenerate the scoped metadata commit/push command', STAGE_COMMAND)], note='Review and run the generated command, then run publisher-check.')
        head=p.git(self.repo,'rev-parse','HEAD').decode().strip()
        if not p.OID.fullmatch(head):blocked('BINARY_METADATA_NOT_COMMITTED','Commit the staged metadata first.', [action('Regenerate the scoped metadata commit/push command', STAGE_COMMAND)], note='Review and run the generated command, then run publisher-check.')
        for name in META:
            data=read_small(dest/name,o.MAX_EVIDENCE)
            if not committed(self.repo,f'releases/{m["tag"]}/{name}',data):
                blocked('BINARY_METADATA_NOT_COMMITTED','Commit exact staged metadata before publication.', [action('Regenerate the scoped metadata commit/push command', STAGE_COMMAND)], note='Review and run the generated command, then run publisher-check.')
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
        """Read-only remote preflight; retain exact plan for explicit CLI publish."""
        with p.preparation_lock(self.root):
            self.manual()
            self.approval_receipt.unlink(missing_ok=True)
            plan,_,_=self.local()
            remote=self.remote or GitHubPublisher(self.root)
            with remote.session():
                remote.preflight(plan)
                approval=sha(raw_manifest(plan))
                prior_id,uncertain=self.prior_draft(plan,approval)
                release,tag_exists=self.remote_state(remote,plan,prior_id)
                self.require_reconciled(release,uncertain)
                seen=self.assets(remote,release,plan,complete=not release['draft']) if release is not None else set()
            atomic_write(self.approval_receipt,raw_manifest({'schema':SCHEMA,'status':'PUBLISHER_PREFLIGHT_PASS','approval':approval,'plan':plan}))
            return {'status':'PUBLISHER_PREFLIGHT_PASS','approval':approval,'tag':plan['tag'],
                    'approval_saved':True,'repository':o.REPOSITORY,'credential_source':'INCUMBENT_GIT_HELPER',
                    'remote_release':('ABSENT' if release is None else 'DRAFT' if release['draft'] else 'PUBLISHED'),
                    'tag_reserved':tag_exists,'release_id':release['id'] if release is not None else None,
                    'assets_present':len(seen),
                    'release_write_tested':False,'production_promotion':False}

    def saved_approval(self, plan):
        try: receipt=json.loads(read_small(self.approval_receipt))
        except (RevisionError,ValueError,TypeError):
            approval_required('BINARY_PUBLICATION_APPROVAL_REQUIRED','Run publisher-check successfully before publish.')
        if (not isinstance(receipt,dict) or set(receipt)!={'schema','status','approval','plan'}
                or receipt['schema']!=SCHEMA or receipt['status']!='PUBLISHER_PREFLIGHT_PASS'
                or receipt['plan']!=plan or receipt['approval']!=sha(raw_manifest(plan))):
            approval_required('BINARY_PUBLICATION_STALE','Saved preflight does not match current plan; run publisher-check again.')
        return receipt['approval']

    def journal(self, approval, state, **fields):
        record={'schema':SCHEMA,'approval':approval,'status':state,'production_promotion':False,'updated_at':time.time(),**fields}
        path=self.home/'operations'/approval/'report.json'
        atomic_write(path.parent/'events'/(str(time.time_ns())+'-'+uuid.uuid4().hex+'.json'),raw_manifest(record))
        atomic_write(path,raw_manifest(record))
        atomic_write(self.home/'latest.json',raw_manifest(record))
        return {**record,'report':str(path)}

    def prior_draft(self, plan, approval):
        path=self.home/'operations'/approval/'report.json'
        if not path.exists():return None,False
        try: row=json.loads(read_small(path))
        except (ValueError,TypeError):refuse('BINARY_PUBLICATION_JOURNAL_INVALID','Cannot reconcile prior publication journal.')
        if (not isinstance(row,dict) or row.get('schema')!=SCHEMA or row.get('approval')!=approval
                or row.get('plan')!=plan):
            refuse('BINARY_PUBLICATION_JOURNAL_INVALID','Prior journal does not match the reviewed publication.')
        rid=row.get('release_id')
        if rid is not None and (type(rid) is not int or rid<=0):
            refuse('BINARY_PUBLICATION_JOURNAL_INVALID','Invalid prior release identifier.')
        return rid,row.get('step')=='CREATE_DRAFT' and row.get('status') in ('RUNNING','RECONCILIATION_REQUIRED')

    @staticmethod
    def require_reconciled(release, uncertain):
        if release is None and uncertain:
            refuse('BINARY_PUBLICATION_DRAFT_UNRESOLVED',
                   'Previous draft creation was not reconciled and the reviewed draft is still absent from authenticated release inspection. No new draft will be created. Inspect the official repository releases; rerun publisher-check when the draft is visible.')

    @staticmethod
    def release_identity(release, plan):
        if (not isinstance(release,dict) or type(release.get('id')) is not int or release['id']<=0
                or release.get('tag_name')!=plan['tag'] or release.get('prerelease') is not False
                or type(release.get('draft')) is not bool or release.get('body')!='MC binary publication '+sha(raw_manifest(plan))):
            refuse('BINARY_PUBLICATION_REMOTE_CONFLICT','Remote release is not the reviewed publication.')

    @staticmethod
    def remote_state(remote, plan, release_id=None):
        tag=plan['tag'];seq=int(tag[5:]);releases=remote.releases();refs=remote.tags()
        if not isinstance(releases,list) or not isinstance(refs,list) or not all(isinstance(row,dict) for row in releases+refs):
            refuse('BINARY_PUBLICATION_REMOTE_INVALID','Invalid release or tag inventory.')
        matches=[];found=[]
        for row in releases:
            t=row.get('tag_name','')
            if row.get('body')=='MC binary publication '+sha(raw_manifest(plan)) and t!=tag:
                refuse('BINARY_PUBLICATION_REMOTE_CONFLICT','Reviewed publication marker exists under a different remote tag; no automatic retag or recreation.')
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
        if release_id is not None:
            if matches and matches[0].get('id')!=release_id:
                refuse('BINARY_PUBLICATION_REMOTE_CONFLICT','Release ID changed for reviewed tag.')
            if not matches:
                row=remote.release(release_id)
                Publication.release_identity(row,plan)
                if row['id']!=release_id:refuse('BINARY_PUBLICATION_REMOTE_CONFLICT','Direct release ID does not match prior response.')
                matches=[row]
        if matches and not found:refuse('BINARY_PUBLICATION_REMOTE_CONFLICT','Existing release has no exact reserved tag.')
        return (matches[0] if matches else None),bool(found)

    @staticmethod
    def assets(remote, release, plan, *, complete=False):
        Publication.release_identity(release,plan)
        rows=remote.assets(release['id']);seen=set()
        if not isinstance(rows,list) or not all(isinstance(row,dict) for row in rows):refuse('BINARY_PUBLICATION_REMOTE_INVALID','Invalid remote asset inventory.')
        for row in rows:
            name=row.get('name');expected=plan['assets'].get(name)
            if name in seen or not expected or row.get('state')!='uploaded' or row.get('size')!=expected['size']:
                refuse('BINARY_PUBLICATION_ASSET_CONFLICT','Remote asset is unexpected, incomplete, or has a different size; no overwrite.')
            seen.add(name)
        if complete and seen!=set(plan['assets']):refuse('BINARY_PUBLICATION_INCOMPLETE','Not every expected asset is uploaded.')
        return seen

    def publish(self, approval=None):
        implicit=approval is None
        if not implicit and (not isinstance(approval,str) or not o.SHA.fullmatch(approval)):refuse('BINARY_PUBLICATION_APPROVAL_REQUIRED','Supply the exact reviewed publication digest.')
        self.manual()
        with p.preparation_lock(self.root):
            plan,paths,m=self.local()
            if implicit:approval=self.saved_approval(plan)
            if sha(raw_manifest(plan))!=approval:approval_required('BINARY_PUBLICATION_STALE','Approval no longer matches the prepared bytes and metadata commit.')
            remote=self.remote or GitHubPublisher(self.root)
            prior_id,uncertain=self.prior_draft(plan,approval)
            step='PREFLIGHT';release_id=prior_id;uploaded=[];reconciled=False
            try:
                with remote.session():
                    remote.preflight(plan)
                    release,tag_exists=self.remote_state(remote,plan,prior_id)
                    self.require_reconciled(release,uncertain)
                    if release is not None:
                        self.release_identity(release,plan);release_id=release['id']
                    reconciled=True
                    self.journal(approval,'RUNNING',step=step,plan=plan,release_id=release_id)
                    if not tag_exists:
                        step='RESERVE_TAG';self.manual();self.journal(approval,'RUNNING',step=step,plan=plan)
                        remote.claim(m['tag'],plan['metadata_commit'])
                        release,tag_exists=self.remote_state(remote,plan)
                        if not tag_exists:refuse('BINARY_PUBLICATION_REMOTE_UNCERTAIN','Tag reservation not verified.')
                    if release is None:
                        step='CREATE_DRAFT';self.manual();self.journal(approval,'RUNNING',step=step,plan=plan)
                        created=remote.create(m['tag'],plan['metadata_commit'],'MC binary publication '+approval)
                        self.release_identity(created,plan)
                        release_id=created['id']
                        self.journal(approval,'RUNNING',step=step,plan=plan,release_id=release_id)
                        if not created['draft']:refuse('BINARY_PUBLICATION_REMOTE_CONFLICT','Creation did not return a draft.')
                        release,_=self.remote_state(remote,plan,release_id)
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
                            release,_=self.remote_state(remote,plan,release_id)
                            if release is None or release['id']!=release_id or not release['draft']:refuse('BINARY_PUBLICATION_REMOTE_CONFLICT','Draft changed during upload.')
                            seen=self.assets(remote,release,plan)
                            if name not in seen:refuse('BINARY_PUBLICATION_REMOTE_UNCERTAIN','Uploaded asset not present.')
                            uploaded.append(name)
                        step='FINAL_REVIEW';self.manual()
                        # Recheck the actual prepared source/ELF/evidence, all
                        # metadata, remote refs and asset inventory before exposing it.
                        if self.local()[0]!=plan:refuse('BINARY_PUBLICATION_STALE','Prepared inputs changed during upload.')
                        remote.preflight(plan);release,_=self.remote_state(remote,plan,release_id)
                        if release is None or release['id']!=release_id or not release['draft']:refuse('BINARY_PUBLICATION_REMOTE_CONFLICT','Draft changed before finalization.')
                        self.assets(remote,release,plan,complete=True)
                        step='PUBLISH';self.journal(approval,'RUNNING',step=step,plan=plan,release_id=release_id,uploaded=uploaded)
                        with self.policy.transaction() as db:
                            self.policy.manual(db)
                            remote.finish(release_id)
                    step='RECONCILE';release,_=self.remote_state(remote,plan,release_id)
                    if release is None or release['id']!=release_id or release['draft']:refuse('BINARY_PUBLICATION_REMOTE_UNCERTAIN','Published release not verified.')
                    self.assets(remote,release,plan,complete=True)
                    latest=remote.latest()
                    if latest.get('id')!=release_id or latest.get('tag_name')!=m['tag'] or latest.get('draft') is not False:
                        refuse('BINARY_PUBLICATION_NOT_LATEST','Exact release exists but is not confirmed as latest.')
                return self.journal(approval,'PUBLISHED_SCOPED_TESTING_ONLY',step='COMPLETE',plan=plan,release_id=release_id,uploaded=uploaded,independent_checksum=o.checksum_authority.observe(plan['tag'],plan['manifest_digest']))
            except BaseException as exc:
                if isinstance(exc,SourceOriginBlocked) and 'retry_command' in exc.details:
                    exc.details['retry_command']='python -m tools.revision_official_binaries publish'+('' if implicit else ' --approval '+approval)
                # Do not erase earlier ambiguous mutation evidence on read-only failure.
                if reconciled or (prior_id is None and not uncertain):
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
