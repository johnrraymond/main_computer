"""I03: bounded, explicitly authorized whole-file revisions in isolated repositories.

No network, editor automation, shell commands or legacy service dependency.
The ref and index cannot be one Git transaction; journal the gap before CAS.
"""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import threading
import time
import uuid

from .service import RevisionError, clean_text, fail, within
from . import incumbent_hook

MAX_FILES = 64
MAX_FILE = 16 * 1024 * 1024
MAX_TOTAL = 32 * 1024 * 1024
MAX_INDEX = 16 * 1024 * 1024
TTL = 900
WORKERS = threading.BoundedSemaphore(2)
ACTIVE = ('queued', 'running', 'prepared', 'recovery_required')
KEY = re.compile(r'[A-Za-z0-9_-]{16,96}\Z')


def process_may_be_alive(pid):
    # Conservative on permission failure / PID reuse. Never signal a Windows
    # process with os.kill(pid, 0): Windows implements different semantics.
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=(wintypes.DWORD,wintypes.BOOL,wintypes.DWORD)
        kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes=(wintypes.HANDLE,wintypes.DWORD)
        kernel.WaitForSingleObject.restype=wintypes.DWORD
        kernel.CloseHandle.argtypes=(wintypes.HANDLE,)
        kernel.CloseHandle.restype=wintypes.BOOL
        handle=kernel.OpenProcess(0x00100000,False,pid) # SYNCHRONIZE
        if not handle:
            return ctypes.get_last_error()!=87 # invalid PID is the only proof of absence
        try:
            return kernel.WaitForSingleObject(handle,0)!=0 # WAIT_OBJECT_0 means exited
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid,0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_bytes(path, limit):
    try:
        with path.open('rb') as stream:
            data = stream.read(limit + 1)
    except FileNotFoundError:
        return None
    if len(data) > limit:
        fail('CONTENT_TOO_LARGE', 'Selected content or index exceeds this tranche limit.', 422)
    return data


def signature(data):
    return None if data is None else sha(data)


def safe_path(root, value):
    value = clean_text(value, 'selected path', 1024)
    # Portable UTF-8 paths, no alternate streams, device names, traversal or .git aliases.
    parts = value.split('/')
    if any(not p or p in ('.', '..') or p.endswith((' ', '.')) or
           p.casefold() == '.git' or '~' in p or any(c in p for c in '\\:<>|?*"') or
           re.fullmatch(r'(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?', p)
           for p in parts):
        fail('INVALID_SELECTION', 'Only exact portable repository-relative file paths are supported.')
    try:
        value.encode('utf-8')
    except UnicodeError:
        fail('INVALID_SELECTION', 'Path must be valid UTF-8.')
    path = root
    for i, part in enumerate(parts):
        path = path / part
        try:
            st = path.lstat()
        except FileNotFoundError:
            continue
        if os.name == 'nt' and not any(x.name == part for x in path.parent.iterdir()):
            fail('INVALID_SELECTION', 'Path spelling must match the actual filesystem entry.', 422)
        if stat.S_ISLNK(st.st_mode) or getattr(st, 'st_file_attributes', 0) & 0x400:
            fail('UNSUPPORTED_PATH', 'Symlinks and reparse points are not supported.', 422)
        if i < len(parts) - 1:
            if not stat.S_ISDIR(st.st_mode) or (path / '.git').exists() or (path / '.git').is_symlink():
                fail('UNSUPPORTED_PATH', 'Nested repository or non-directory boundary.', 422)
        elif not stat.S_ISREG(st.st_mode):
            fail('UNSUPPORTED_PATH', 'Selection is not a regular file.', 422)
    if path.resolve() != path:
        fail('UNSUPPORTED_PATH', 'Selection resolves outside its literal path.', 422)
    return path


def parse_entries(raw, *, tree=False):
    result = {}
    for row in raw.split(b'\0'):
        if not row:
            continue
        meta, path = row.split(b'\t', 1)
        fields = meta.split(b' ')
        if tree:
            mode, kind, oid = fields
        else:
            mode, oid, stage = fields
            if stage != b'0':
                fail('UNMERGED_INDEX', 'Resolve outstanding conflicts before creating a revision.', 409)
        result[path] = (mode.decode('ascii'), oid.decode('ascii'))
    return result


def verify_direct_metadata(root):
    gd=root/'.git'
    if not gd.is_dir() or gd.is_symlink() or getattr(gd.lstat(),'st_file_attributes',0)&0x400:
        fail('REPOSITORY_NOT_PROVEN','Only direct local repository metadata is supported.',422)
    def unreadable(exc):
        fail('INDIRECT_METADATA','Repository metadata could not be inspected.',422)
    count=0
    for directory,subdirs,files in os.walk(gd,followlinks=False,onerror=unreadable):
        for name in subdirs+files:
            count+=1
            if count>20000:
                fail('METADATA_TOO_LARGE','Repository metadata exceeds the bounded inspection scope.',422)
            st=(Path(directory)/name).lstat()
            if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400 or not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode)):
                fail('INDIRECT_METADATA','Indirect repository metadata is not supported.',422)


class SelectedRevisions:
    def __init__(self, service):
        self.s = service

    @contextmanager
    def db(self, *, write=False):
        # Schema initialization is committed before any business transaction.
        with self.s.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS revision_plans (id TEXT PRIMARY KEY, pid TEXT NOT NULL, digest TEXT NOT NULL, payload TEXT NOT NULL)')
            db.execute('''CREATE TABLE IF NOT EXISTS revision_operations (
                id TEXT PRIMARY KEY, plan_id TEXT NOT NULL UNIQUE, pid TEXT NOT NULL,
                request_key TEXT NOT NULL UNIQUE, state TEXT NOT NULL, payload TEXT NOT NULL)''')
            db.execute('''CREATE TABLE IF NOT EXISTS revision_events (
                op TEXT NOT NULL, seq INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(op,seq))''')
        with self.s.db(write=write) as db:
            yield db

    def project(self, db, pid, version):
        row, root = self.s.record(db, pid)
        if type(version) is not int or version != row['version']:
            fail('STALE_VERSION', 'Project version has changed.', 412)
        if row['locked'] or row['archived'] or not self.s.writable(root):
            fail('WRITE_SCOPE_DENIED', 'Revision requires an active unlocked isolated repository.', 403)
        return root

    def git(self, root, *args, **kw):
        return self.s.git.run(root, *args, **kw)[1]

    def check_repo(self, root, *, incumbent_hooks=False, inventory_limit=None):
        state, _, _ = self._inspect_repo(root, incumbent_hooks=incumbent_hooks, inventory_limit=inventory_limit)
        return state

    def _inspect_repo(self, root, *, incumbent_hooks=False, inventory_limit=None):
        gd=root/'.git'
        verify_direct_metadata(root)
        # Bind the shared configuration observation to actual bytes. Reject
        # drift while the admission, hook and index checks are in progress.
        before_config = file_bytes(gd / 'config', MAX_INDEX)
        keys = self.s.git._require_config_names(root)
        for name in ('MERGE_HEAD','CHERRY_PICK_HEAD','REVERT_HEAD','rebase-merge','rebase-apply','sequencer','BISECT_START','index.lock','shallow'):
            if (gd / name).exists():
                fail('REPOSITORY_BUSY', 'Repository has an unfinished operation or unsupported history.', 409)
        # Selected commits execute the incumbent hook; publication only admits
        # that known pre-commit hook (it does not create a commit).
        hook_policy = incumbent_hook.discover(self.s,root,admit=incumbent_hooks)
        if any(k in (b'core.splitindex', b'core.sparsecheckout', b'index.sparse', b'commit.gpgsign', b'core.attributesfile') or k.startswith((b'author.',b'committer.')) or k.startswith(b'extensions.') and k != b'extensions.objectformat' for k in keys):
            fail('UNSUPPORTED_COMMIT_CONFIG', 'Repository requires configuration support not available in B2.', 422)
        rc, auto = self.s.git.run(root, 'config', '--local', '--bool', '--get', 'core.autocrlf', allow=(0,1))
        if not rc and auto.strip() != b'false':
            fail('UNSUPPORTED_CONTENT_CONVERSION', 'Automatic line-ending conversion is not supported in B2.', 422)
        if any(gd.glob('sharedindex.*')):
            fail('UNSUPPORTED_INDEX', 'Split indexes are not supported.', 422)
        flags = self.git(root, 'ls-files', '-v', '-z', output_limit=inventory_limit)
        if any(x[:1] != b'H' for x in flags.split(b'\0') if x):
            fail('UNSUPPORTED_INDEX', 'Special or conflicted index entries are not supported.', 422)
        state = self.s.git._state_after_require(root)
        if state['head_state'] not in ('attached','unborn'):
            fail('DETACHED_HEAD', 'Select an attached branch before preserving work.', 409)
        if file_bytes(gd / 'config', MAX_INDEX) != before_config:
            fail('STALE_PLAN', 'Repository configuration changed during admission.', 412)
        return state, hook_policy, before_config

    def snapshot(self, root, paths, source, revision=None, *, allow_unchanged=False):
        deadline=time.monotonic()+20
        state, hook_policy, before_config = self._inspect_repo(root,incumbent_hooks=True)
        gd = root / '.git'
        before_index = file_bytes(gd / 'index', MAX_INDEX)
        objfmt = self.git(root, 'rev-parse', '--show-object-format').strip().decode('ascii')
        if objfmt not in ('sha1','sha256'):
            fail('UNSUPPORTED_OBJECT_FORMAT', 'Unsupported Git object format.', 422)
        index = parse_entries(self.git(root, 'ls-files','--stage','-z'))
        tree = parse_entries(self.git(root, 'ls-tree','-r','-z',state['head_oid']), tree=True) if state['head_oid'] else {}
        from .origin_publication import commit_identity
        name,email=commit_identity(self.s,root)
        if source=='historical':
            from .historical_ops import reverse_entries
            from .history import blob
            parent, previous, reversed_tree = reverse_entries(self.s,root,revision)
            if not state['head_oid'] or self.s.git.run(root,'merge-base','--is-ancestor',revision,state['head_oid'],allow=(0,1))[0]:
                fail('REVERSE_CONFLICT','Selected revision is not an ancestor of the current branch.',409)
        selected, content = [], {}
        filemode = None  # local to this snapshot, never shared across phases
        total = 0
        staged_changes = set(self.git(root,'diff','--cached','--name-only','--ita-invisible-in-index','--no-renames','--no-ext-diff','--no-textconv','--ignore-submodules=all','-z','--').split(b'\0')) if source=='index' else set()
        existing_keys = {k.decode('utf-8',errors='replace').casefold():k for k in set(index)|set(tree)}
        for value in paths:
            if time.monotonic()>deadline:
                fail('OBSERVATION_TIMEOUT','Selected revision observation exceeded its bounded window.',503)
            # Check index/tree spelling before the filesystem spelling check
            # so the same conflict has the same code on Windows and Unix.
            try:
                key = value.encode('utf-8')
            except UnicodeError:
                fail('INVALID_SELECTION','Path must be valid UTF-8.')
            if existing_keys.get(value.casefold(),key) != key:
                fail('CASE_COLLISION','Selection conflicts with an existing path spelling.',422)
            path = safe_path(root, value)
            base, staged = tree.get(key), index.get(key)
            data = None
            if any(e and e[0] not in ('100644','100755') for e in (base,staged)):
                fail('UNSUPPORTED_ENTRY', 'Only ordinary file entries are supported.', 422)
            if source == 'historical':
                old, new = previous.get(key), reversed_tree.get(key)
                if old==new or base!=new:
                    fail('REVERSE_CONFLICT','Selected path is unchanged in the target revision or current content has advanced.',409)
                if staged!=base:
                    fail('REVERSE_CONFLICT','Selected path contains staged changes; preserve them separately.',409)
                entry=old
                data=blob(self.s,root,entry)
                if data is not None: total+=len(data)
            elif source == 'index':
                if key not in staged_changes and not (allow_unchanged and staged is not None and staged==base):
                    fail('NO_SELECTED_CHANGE','Path has no actual staged revision; intent-to-add is not staged content.',422)
                entry = staged
                if entry:
                    size = int(self.git(root,'cat-file','-s',entry[1]))
                    if size > MAX_FILE:
                        fail('CONTENT_TOO_LARGE', 'Staged file exceeds this tranche limit.', 422)
                    total += size
                    data = self.git(root,'cat-file','blob',entry[1],output_limit=MAX_FILE)
                    if len(data)!=size:
                        fail('CONTENT_UNVERIFIED','Staged blob size changed.',409)
            else:
                # No external filters or silent line-ending transformations.
                attrs = self.git(root,'check-attr','-z','filter','text','eol','working-tree-encoding','ident','crlf','--',value).split(b'\0')
                if any(x not in (b'unspecified',b'unset') for x in attrs[2::3]):
                    fail('UNSUPPORTED_CONTENT_CONVERSION', 'Selected path uses Git content conversion.', 422)
                if base is None and staged is None:
                    rc, _ = self.s.git.run(root,'check-ignore','--no-index','-q','--',value,allow=(0,1))
                    if rc == 0:
                        fail('IGNORED_SELECTION', 'Ignored untracked files cannot be committed.', 422)
                data = file_bytes(path, MAX_FILE)
                if data is None:
                    entry = None
                else:
                    total += len(data)
                    mode = (staged or base or ('100644',''))[0]
                    if os.name != 'nt':
                        if filemode is None:
                            rc, setting = self.s.git.run(root,'config','--local','--bool','--get','core.filemode',allow=(0,1))
                            filemode = bool(rc or setting.strip() == b'true')
                        if filemode:
                            mode = '100755' if path.stat().st_mode & stat.S_IXUSR else '100644'
                    oid = hashlib.new(objfmt, b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
                    entry = (mode,oid)
                    content[value] = data
            if total > MAX_TOTAL:
                fail('CONTENT_TOO_LARGE', 'Selection exceeds this tranche limit.', 422)
            if entry == base and not (allow_unchanged and entry is not None):
                fail('NO_SELECTED_CHANGE', 'Every selected file must differ from the parent revision.', 422)
            item={'path':value,'base':list(base) if base else None,'index':list(staged) if staged else None,'target':list(entry) if entry else None,'content_sha256':signature(data)}
            if source=='historical':
                item['preserved_worktree_sha256']=signature(file_bytes(path,MAX_FILE))
            selected.append(item)
        if signature(file_bytes(gd/'index', MAX_INDEX)) != signature(before_index) or signature(file_bytes(gd/'config', MAX_INDEX)) != signature(before_config) or self.s.git.state(root) != state:
            fail('STALE_PLAN', 'Repository changed during observation.', 412)
        evidence = {'state':state,'index_sha256':signature(before_index),'config_sha256':signature(before_config),'object_format':objfmt,'identity':{'name':name,'email':email},'selected':selected,'pre_commit_hook':hook_policy}
        return evidence, content, before_index, index, tree

    def plan(self, pid, expected_version, paths, source, message, *, revision=None, changeset=None):
        if not isinstance(paths,list) or not 1 <= len(paths) <= MAX_FILES or any(not isinstance(p,str) for p in paths):
            fail('INVALID_SELECTION', 'Select 1 to 64 exact paths.')
        if len({p.casefold() for p in paths}) != len(paths) or source not in ('worktree','index','historical'):
            fail('INVALID_SELECTION', 'Selection must be unique and specify worktree or index.')
        message = clean_text(message, 'commit message', 1024)
        with self.db() as db:
            root = self.project(db,pid,expected_version)
        evidence, *_ = self.snapshot(root, sorted(paths),source,revision)
        payload = {'id':uuid.uuid4().hex,'kind':'reverse_revision' if source=='historical' else 'preserve_selected_work','project_id':pid,'expected_version':expected_version,'source':source,'message':message,'evidence':evidence,'expires_at':time.time()+TTL,'security_scan':'incumbent_pre_commit_hook' if evidence['pre_commit_hook'] else 'no_pre_commit_hook_configured','push':False}
        if source=='historical':
            payload.update(revision=revision,effects={'working_files_unchanged':True,'new_compensating_commit':True,'selected_index_updated':True})
        if changeset is not None:
            payload['changeset']={'id':changeset['id'],'version':changeset['version']}
        digest = sha(canonical(payload).encode())
        with self.db(write=True) as db:
            root=self.project(db,pid,expected_version)
            from .cutover import authorize_plan, installation_descendant
            if root in self.s.production_paths and installation_descendant(self.s.main_root,root):
                authorize_plan(self.s,root,payload)
            self.check_changeset(db,payload)
            db.execute('INSERT INTO revision_plans VALUES (?,?,?,?)',(payload['id'],pid,digest,canonical(payload)))
        return {**payload,'digest':digest}

    def check_changeset(self, db, plan):
        c=plan.get('changeset')
        if c is None: return
        row=db.execute('SELECT version,payload FROM revision_changesets WHERE id=? AND pid=?',(c['id'],plan['project_id'])).fetchone()
        if row is None or row['version']!=c['version'] or json.loads(row['payload'])['closed']:
            fail('STALE_VERSION','Approved change set changed or closed.',412)

    def get_plan(self, db, plan_id):
        row = db.execute('SELECT * FROM revision_plans WHERE id=?',(plan_id,)).fetchone()
        if row is None:
            fail('NOT_FOUND','Unknown revision plan.',404)
        self.s.record(db,row['pid'])
        return {**json.loads(row['payload']),'digest':row['digest']}

    def get_op(self, db, op):
        row = db.execute('SELECT * FROM revision_operations WHERE id=?',(op,)).fetchone()
        if row is None:
            fail('NOT_FOUND','Unknown revision operation.',404)
        self.s.record(db,row['pid'])
        return json.loads(row['payload'])

    def change(self, db, op, state, **extra):
        value = self.get_op(db,op)
        value.update(state=state,updated_at=time.time(),**extra)
        db.execute('UPDATE revision_operations SET state=?, payload=? WHERE id=?',(state,canonical(value),op))
        seq = db.execute('SELECT COALESCE(MAX(seq),0)+1 FROM revision_events WHERE op=?',(op,)).fetchone()[0]
        event = {'seq':seq,'state':state,'at':value['updated_at']}
        if 'code' in extra:
            event['code']=extra['code']
        db.execute('INSERT INTO revision_events VALUES (?,?,?)',(op,seq,canonical(event)))
        return value

    def execute(self, plan_id, digest, request_key, confirm):
        if confirm is not True or not isinstance(request_key,str) or not KEY.fullmatch(request_key):
            fail('APPROVAL_REQUIRED','Explicit approval and a 16–96 character idempotency key are required.')
        reserved = False
        try:
            with self.db(write=True) as db:
                plan = self.get_plan(db,plan_id)
                if digest != plan['digest']:
                    fail('APPROVAL_MISMATCH','Approval must bind the exact plan digest.',412)
                prior = db.execute('SELECT id,plan_id FROM revision_operations WHERE request_key=? OR plan_id=?',(request_key,plan_id)).fetchall()
                if prior:
                    row = db.execute('SELECT id FROM revision_operations WHERE request_key=? AND plan_id=?',(request_key,plan_id)).fetchone()
                    if row is None:
                        fail('IDEMPOTENCY_CONFLICT','Plan or idempotency key already used.',409)
                    return self.get_op(db,row['id']), False
                from .cutover import authorize_plan
                root=self.project(db,plan['project_id'],plan['expected_version'])
                authorize_plan(self.s,root,plan)
                self.check_changeset(db,plan)
                if time.time()>plan['expires_at']:
                    fail('PLAN_EXPIRED','Create a fresh revision plan.',412)
                if db.execute('SELECT 1 FROM revision_operations WHERE pid=? AND state IN (?,?,?,?)',(plan['project_id'],*ACTIVE)).fetchone():
                    fail('REPOSITORY_BUSY','Reconcile or finish the existing revision operation.',409)
                if not WORKERS.acquire(blocking=False):
                    fail('EXECUTOR_BUSY','Revision executor is at capacity.',503)
                reserved = True
                op = uuid.uuid4().hex
                value = {'id':op,'plan_id':plan_id,'project_id':plan['project_id'],'state':'queued','created_at':time.time()}
                db.execute('INSERT INTO revision_operations VALUES (?,?,?,?,?,?)',(op,plan_id,plan['project_id'],request_key,'queued',canonical(value)))
                value = self.change(db,op,'queued')
        except BaseException:
            if reserved:
                WORKERS.release()
            raise
        try:
            threading.Thread(target=self.worker,args=(op,),daemon=True,name='revision-'+op).start()
        except BaseException:
            WORKERS.release()
            with self.db(write=True) as db:
                self.change(db,op,'failed',code='EXECUTOR_START_FAILED')
            raise
        return value, True

    @contextmanager
    def operation_lock(self, op):
        # OS-released lock: after process exit an explicit recovery can acquire it.
        # Persistent lock file is never unlinked (avoids split-lock identity).
        folder = self.s.state_root/'operation-locks'
        folder.mkdir(parents=True,exist_ok=True)
        with (folder/op).open('a+b') as f:
            f.seek(0,os.SEEK_END)
            if f.tell()==0:
                f.write(b'0');f.flush()
            f.seek(0)
            try:
                if os.name=='nt':
                    import msvcrt
                    msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                else:
                    import fcntl
                    fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            except OSError:
                fail('OPERATION_ACTIVE','Operation is still active.',409)
            try:
                yield
            finally:
                f.seek(0)
                if os.name=='nt':
                    msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
                else:
                    fcntl.flock(f.fileno(),fcntl.LOCK_UN)

    def website_authority(self, root):
        # A containing repository or nested website repository can change the
        # same live source. Unrelated repositories retain independent execution.
        main = self.s.main_root
        if main is not None:
            sites = main / 'runtime' / 'websites'
            if sites.is_dir() and (root == sites or root in sites.parents or sites in root.parents):
                from main_computer.website_mutation_authority import authority
                return authority(main)
        return nullcontext()

    def worker(self, op):
        try:
            with self.operation_lock(op):
                try:
                    with self.db(write=True) as db:
                        value = self.get_op(db,op)
                        if value['state']!='queued':
                            return
                        plan = self.get_plan(db,value['plan_id'])
                        root = self.project(db,plan['project_id'],plan['expected_version'])
                        from .cutover import authorize_plan
                        authorize_plan(self.s,root,plan)
                        self.change(db,op,'running')
                    with self.website_authority(root):
                        from .advanced import Advanced, REF_INTENTS, COMPOSE_INTENTS
                        from .remote_ops import RemoteOperations, INTENTS as REMOTE_INTENTS
                        if plan['kind'] in REMOTE_INTENTS:
                            RemoteOperations(self).execute(op,plan,root)
                        elif plan['kind']=='switch_branch':
                            from .checkout import Checkout
                            Checkout(self).execute(op,plan,root)
                        elif plan['kind'] in REF_INTENTS:
                            Advanced(self).execute_ref(op,plan,root)
                        elif plan['kind'] in ('preserve_selected_work','reverse_revision',*COMPOSE_INTENTS):
                            self.commit(op,plan,root)
                        else:
                            from .historical_ops import HistoricalOperations
                            HistoricalOperations(self).execute(op,plan,root)
                except Exception as exc:
                    with self.db(write=True) as db:
                        value = self.get_op(db,op)
                        if value['state'] in ('queued','running','prepared'):
                            self.change(db,op,'recovery_required' if value['state']=='prepared' else 'failed',code=exc.code if isinstance(exc,RevisionError) else 'EXECUTION_ERROR')
        finally:
            WORKERS.release()

    def commit(self, op, plan, root):
        expected = plan['evidence']
        paths = [r['path'] for r in expected['selected']]
        def observe():
            if plan['source']=='composition':
                from .advanced import Advanced
                return Advanced(self).composition(root,plan['kind'],plan)
            return self.snapshot(root,paths,plan['source'],plan.get('revision'))
        try:
            observed, content, original, index, tree = observe()
        except RevisionError as exc:
            if exc.code in ('NO_SELECTED_CHANGE','REVERSE_CONFLICT'):
                fail('STALE_PLAN','Selected change no longer exists.',412)
            raise
        if observed != expected:
            fail('STALE_PLAN','Approved content, index, identity or branch changed.',412)
        with self.db() as db:
            if self.get_op(db,op)['state']!='running':
                fail('OPERATION_CANCELLED','Operation no longer approved.',409)
        gd = root/'.git'
        lock = gd/'index.lock'
        # Git's native index lock excludes cooperating external index writers.
        # Prepare in temp indexes, then acquire lock for the final CAS.
        with tempfile.TemporaryDirectory(prefix='revision-'+op+'-',dir=self.s.state_root) as td:
            temp = Path(td); hooks = temp/'hooks'; hooks.mkdir()
            commit_index = temp/'commit.index'; next_index = temp/'next.index'
            def run(*args, **kw):
                return self.git(root,*args,hooks_path=hooks,**kw)
            head = expected['state']['head_oid']
            run('read-tree',head if head else '--empty',index_path=commit_index)
            if original is None:
                run('read-tree','--empty',index_path=next_index)
            else:
                next_index.write_bytes(original)
            updates = bytearray()
            next_tree = dict(tree); next_entries = dict(index)
            zero = '0'*(40 if expected['object_format']=='sha1' else 64)
            for entry in expected['selected']:
                path = entry['path']; key = path.encode('utf-8'); target = entry['target']
                if target:
                    mode, oid = target
                    if plan['source'] in ('worktree','composition'):
                        actual = run('hash-object','-w','--stdin',stdin_data=content[path]).strip().decode('ascii')
                        if actual!=oid:
                            fail('CONTENT_UNVERIFIED','Stored object differs from approved bytes.',409)
                    updates.extend(f'{mode} {oid}\t'.encode()+key+b'\0')
                    next_tree[key]=next_entries[key]=(mode,oid)
                else:
                    updates.extend(f'0 {zero}\t'.encode()+key+b'\0')
                    next_tree.pop(key,None);next_entries.pop(key,None)
            for idx in (commit_index,next_index):
                run('update-index','-z','--index-info',index_path=idx,stdin_data=bytes(updates))
            tree_oid = run('write-tree',index_path=commit_index).strip().decode('ascii')
            if parse_entries(run('ls-tree','-r','-z',tree_oid),tree=True)!=next_tree or parse_entries(run('ls-files','--stage','-z',index_path=next_index))!=next_entries:
                fail('TREE_UNVERIFIED','Prepared tree or index differs from intended effects.',409)
            # commit-tree itself never invokes pre-commit. Execute the known
            # incumbent against the same private index used for the exact tree.
            hook_result = incumbent_hook.run(self.s,root,expected.get('pre_commit_hook'),commit_index,hooks)
            if run('write-tree',index_path=commit_index).strip().decode('ascii') != tree_oid:
                fail('TREE_UNVERIFIED','Pre-commit hook changed the approved tree.',409)
            args = ['commit-tree',tree_oid]
            if head: args += ['-p',head]
            if expected.get('additional_parent'): args += ['-p',expected['additional_parent']]
            commit_oid = run(*args,stdin_data=(plan['message']+'\n').encode(),commit_identity=expected['identity']).strip().decode('ascii')
            # Verify selected blob bytes and exact commit structure before ref mutation.
            for entry in expected['selected']:
                if entry['target'] and sha(run('cat-file','blob',entry['target'][1],output_limit=MAX_FILE)) != entry['content_sha256']:
                    fail('CONTENT_UNVERIFIED','Stored blob differs from approved bytes.',409)
            # Confirm parent and tree independently before any ref mutation.
            raw = run('cat-file','commit',commit_oid).split(b'\n\n',1)[0].splitlines()
            if raw[0]!=b'tree '+tree_oid.encode() or [x for x in raw if x.startswith(b'parent ')]!=([b'parent '+head.encode()] if head else [])+([b'parent '+expected['additional_parent'].encode()] if expected.get('additional_parent') else []):
                fail('COMMIT_UNVERIFIED','Prepared commit does not match approved parent/tree.',409)
            ident = (expected['identity']['name']+' <'+expected['identity']['email']+'> ').encode('utf-8')
            if any(not any(line.startswith(prefix+ident) for line in raw) for prefix in (b'author ',b'committer ')):
                fail('IDENTITY_UNVERIFIED','Commit identity differs from approved identity.',409)
            new_index = file_bytes(next_index,MAX_INDEX)
            # Recheck exact approved content and index after preparation. Objects
            # may be unreachable on refusal, but no working files or refs change.
            observed2,*_ = observe()
            if observed2!=expected:
                fail('STALE_PLAN','Approved state changed during preparation.',412)
            # A durable candidate on the repository volume enables atomic,
            # ownership-verifiable acquisition of Git's native index lock.
            # Never write into, rename or delete an existing foreign lock.
            candidate = gd / ('revision-service-'+op+'.index')
            prepared = False
            created = False
            try:
                with candidate.open('xb') as f:
                    created = True
                    f.write(new_index); f.flush(); os.fsync(f.fileno())
                ref='refs/heads/'+expected['state']['branch']
                receipt={'old_head':head,'new_head':commit_oid,'tree':tree_oid,'ref':ref,'old_index_sha256':signature(original),'new_index_sha256':sha(new_index),'selected_count':len(paths),'pre_commit_hook':hook_result}
                if plan['source']=='composition':
                    receipt.update(kind=plan['kind'],working_files_written=False,**{k:expected[k] for k in ('integrated_revision','additional_parent','merge_base') if k in expected})
                if plan['kind']=='reverse_revision':
                    receipt.update(kind='compensating_revision',reversed_revision=plan['revision'],working_files_written=False)
                with self.db(write=True) as db:
                    self.project(db,plan['project_id'],plan['expected_version'])
                    if self.get_op(db,op)['state']!='running':
                        fail('OPERATION_CANCELLED','Operation no longer approved.',409)
                    if self.s.git.state(root)!=expected['state'] or signature(file_bytes(gd/'index',MAX_INDEX))!=signature(original) or signature(file_bytes(gd/'config',MAX_INDEX))!=expected['config_sha256']:
                        fail('STALE_PLAN','Branch, index or config changed before commit.',412)
                    self.change(db,op,'prepared',receipt=receipt)
                prepared=True
                with self.s.git.ref_writer(root,hooks) as writer:
                    with self.db(write=True) as db:
                        self.project(db,plan['project_id'],plan['expected_version'])
                        # No command can reach the child before this PID is
                        # durable. A restarted service will not reconcile while
                        # the orphaned ref writer can still publish.
                        value=self.get_op(db,op)
                        value['ref_writer_pid']=writer.pid
                        db.execute('UPDATE revision_operations SET payload=? WHERE id=?',(canonical(value),op))
                    with self.db(write=True) as db:
                        self.project(db,plan['project_id'],plan['expected_version'])
                        try:
                            os.link(candidate,lock)
                        except FileExistsError:
                            fail('REPOSITORY_BUSY','Git index is locked by another writer.',409)
                        except OSError:
                            fail('INDEX_LOCK_UNAVAILABLE','Filesystem must support atomic hardlink acquisition of the Git index lock.',422)
                        if self.s.git.state(root)!=expected['state'] or signature(file_bytes(gd/'index',MAX_INDEX))!=signature(original) or signature(file_bytes(gd/'config',MAX_INDEX))!=expected['config_sha256'] or signature(file_bytes(lock,MAX_INDEX))!=receipt['new_index_sha256']:
                            fail('STALE_PLAN','Repository changed before ref update.',412)
                        self.s.git.finish_ref_writer(writer,ref,commit_oid,head or zero)
                        os.replace(lock,gd/'index')
                        state=self.s.git.state(root)
                        if state['head_oid']!=commit_oid or state['branch']!=expected['state']['branch'] or signature(file_bytes(gd/'index',MAX_INDEX))!=sha(new_index):
                            fail('COMMIT_UNVERIFIED','Ref/index outcome requires reconciliation.',409)
                        self.change(db,op,'succeeded',receipt={**receipt,'verified':True,'pushed':False},ref_writer_finished=True)
                # DB success is durable before removing the recovery candidate.
                candidate.unlink(missing_ok=True)
            finally:
                if not prepared and created:
                    candidate.unlink(missing_ok=True)

    def read(self, op):
        with self.db() as db:
            return self.get_op(db,op)

    def events(self, op, after, limit):
        with self.db() as db:
            self.get_op(db,op)
            events=[json.loads(r[0]) for r in db.execute('SELECT payload FROM revision_events WHERE op=? AND seq>? ORDER BY seq LIMIT ?',(op,after,limit))]
            return {'events':events,'next_after':events[-1]['seq'] if events else after}

    def cancel(self, op):
        with self.db(write=True) as db:
            value=self.get_op(db,op)
            if value['state'] in ('queued','running'):
                return self.change(db,op,'cancelled',code='CANCELLED_BEFORE_REF_UPDATE')
            if value['state']=='cancelled': return value
            fail('CANCEL_TOO_LATE','Operation is beyond the cancellable boundary.',409)

    def reconcile(self, op, confirm):
        if confirm is not True:
            fail('APPROVAL_REQUIRED','Explicit recovery approval required.')
        with self.db() as db:
            plan = self.get_plan(db, self.get_op(db, op)['plan_id'])
            _, root = self.s.record(db, plan['project_id'])
        with self.website_authority(root):
            return self._reconcile_with_authority(op, confirm)

    def _reconcile_with_authority(self, op, confirm):
        if confirm is not True:
            fail('APPROVAL_REQUIRED','Explicit recovery approval required.')
        from .cutover import authorize_plan
        with self.db() as db:
            plan=self.get_plan(db,self.get_op(db,op)['plan_id'])
            _,root=self.s.record(db,plan['project_id'])
        authorize_plan(self.s,root,plan)
        from .advanced import Advanced, REF_INTENTS
        from .remote_ops import RemoteOperations, INTENTS as REMOTE_INTENTS
        if plan['kind'] in REMOTE_INTENTS:
            return RemoteOperations(self).reconcile(op,confirm)
        if plan['kind']=='switch_branch':
            from .checkout import Checkout
            return Checkout(self).reconcile(op,confirm)
        if plan['kind'] in REF_INTENTS:
            return Advanced(self).reconcile_ref(op,confirm)
        if plan['kind'] in ('restore_historical_file','establish_checkpoint','materialize_revision_file','edit_ignore_rules','remove_archived_file','materialize_revision_absence'):
            from .historical_ops import HistoricalOperations
            return HistoricalOperations(self).reconcile(op,confirm)
        candidate = None
        cleanup = False
        with self.operation_lock(op), self.db(write=True) as db:
            value=self.get_op(db,op)
            plan=self.get_plan(db,value['plan_id'])
            row,_=self.s.record(db,plan['project_id'])
            root=self.project(db,plan['project_id'],row['version'])
            gd=root/'.git'; lock=gd/'index.lock'; candidate=gd/('revision-service-'+op+'.index')
            receipt=value.get('receipt')
            if value['state'] not in ACTIVE:
                # A process may have died after the success journal was committed.
                cleanup = bool(receipt and signature(file_bytes(candidate,MAX_INDEX))==receipt['new_index_sha256'])
                result = value
            elif not receipt:
                # No lock or ref publication was authorized before prepare. A
                # candidate alone is harmless; never touch a foreign index lock.
                result=self.change(db,op,'failed',code='INTERRUPTED_BEFORE_PREPARE')
                cleanup=True
            else:
                if value.get('ref_writer_pid') and not value.get('ref_writer_finished') and process_may_be_alive(value['ref_writer_pid']):
                    fail('OPERATION_ACTIVE','Recorded Git ref writer may still be active.',409)
                for path in (candidate,lock):
                    if path.exists() or path.is_symlink():
                        st=path.lstat()
                        if not stat.S_ISREG(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400:
                            fail('RECOVERY_BLOCKED','Indirect recovery index or lock.',409)
                state=self.s.git.state(root); current=signature(file_bytes(gd/'index',MAX_INDEX))
                if 'refs/heads/'+str(state['branch'])!=receipt['ref']:
                    fail('RECOVERY_BLOCKED','Approved branch no longer checked out.',409)
                candidate_sig=signature(file_bytes(candidate,MAX_INDEX))
                own_lock=lock.exists() and candidate.exists() and os.path.samefile(lock,candidate)
                if own_lock and candidate_sig!=receipt['new_index_sha256']:
                    fail('RECOVERY_BLOCKED','Owned index candidate no longer matches durable evidence.',409)
                if state['head_oid']==receipt['new_head'] and current==receipt['new_index_sha256'] and not own_lock:
                    result=self.change(db,op,'succeeded',receipt={**receipt,'verified':True,'pushed':False,'reconciled':True},code='RECONCILED')
                elif state['head_oid']==receipt['new_head'] and current==receipt['old_index_sha256'] and own_lock:
                    os.replace(lock,gd/'index')
                    if signature(file_bytes(gd/'index',MAX_INDEX))!=receipt['new_index_sha256']:
                        fail('RECOVERY_BLOCKED','Recovered index could not be verified.',409)
                    result=self.change(db,op,'succeeded',receipt={**receipt,'verified':True,'pushed':False,'reconciled':True},code='RECONCILED')
                elif state['head_oid']==receipt['old_head'] and current==receipt['old_index_sha256']:
                    if own_lock:
                        lock.unlink()
                    result=self.change(db,op,'failed',code='INTERRUPTED_BEFORE_REF_UPDATE')
                else:
                    fail('RECOVERY_BLOCKED','Branch or index advanced outside the approved operation.',409)
                cleanup=candidate_sig==receipt['new_index_sha256']
        # The reconciliation journal is committed before candidate cleanup.
        if cleanup and candidate is not None:
            candidate.unlink(missing_ok=True)
        # Only an explicitly reconciled, non-active operation may retire its own
        # process-crash scratch directory. No startup sweep.
        if result['state'] not in ACTIVE:
            for scratch in self.s.state_root.glob('revision-'+op+'-*'):
                if scratch.is_dir() and not scratch.is_symlink():
                    shutil.rmtree(scratch)
        return result
