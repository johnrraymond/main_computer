"""Scoped repository observations and durable project registry.

No legacy Git Tools imports, implicit scans, network operations or background work.
Registry transactions are not repository write authorization.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import threading
import tempfile
import time
import uuid
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass


class RevisionError(Exception):
    def __init__(self, code, message, status=400, *, retryable=False):
        super().__init__(message)
        self.code, self.status, self.retryable = code, status, retryable

    def payload(self):
        return {'ok': False, 'code': self.code, 'message': str(self), 'retryable': self.retryable}


def fail(code, message, status=400):
    raise RevisionError(code, message, status)


def within(path, roots):
    return any(path == root or root in path.parents for root in roots)


def clean_text(value, field, limit=512):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or any(ord(c) < 32 or ord(c) == 127 for c in value):
        fail('INVALID_INPUT', f'Invalid {field}.')
    return value


def decode(raw):
    # JSON-serializable display; preserve invalid filesystem bytes separately.
    return raw.decode('utf-8', errors='replace')


def path_fields(raw):
    return {'path': decode(raw), 'path_hex': raw.hex()}


def _entry_present(path):
    # A broken link or malformed marker is a boundary, not permission to
    # continue into the parent checkout. Permission errors propagate.
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _indirect(path):
    try:
        return path.is_symlink() or bool(getattr(path.lstat(), 'st_file_attributes', 0) & 0x400)
    except FileNotFoundError:
        return False


def _nearest_boundary(directory, ceiling=None):
    for candidate in (directory, *directory.parents):
        if ceiling is not None and not within(candidate, (ceiling,)):
            break
        if _entry_present(candidate / '.git') or ((candidate / 'HEAD').is_file() and (candidate / 'objects').is_dir()):
            return candidate
    return None


@dataclass(frozen=True)
class RepositoryOwnership:
    boundary: Path | None
    relative_path: str | None
    kind: str
    supported: bool

    @property
    def repository(self):
        return self.boundary if self.supported else None

    def public(self):
        return {'boundary': str(self.boundary) if self.boundary is not None else None,
                'repository': str(self.repository) if self.repository is not None else None,
                'relative_path': self.relative_path, 'kind': self.kind,
                'supported': self.supported}


class Git:
    LIMIT = 512 * 1024
    TIMEOUT = 5

    def __init__(self):
        self.executable = shutil.which('git')

    def command(self, root, args, *, global_config=False, index_path=None, hooks_path=None, commit_identity=None):
        if not self.executable:
            fail('GIT_UNAVAILABLE', 'Git executable not available.', 503)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}
        env.update(GIT_CONFIG_NOSYSTEM='1', GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0',
                   GIT_NO_REPLACE_OBJECTS='1', GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='',
                   GIT_PAGER='cat', GIT_ATTR_NOSYSTEM='1', LC_ALL='C')
        if not global_config:
            env['GIT_CONFIG_GLOBAL'] = os.devnull
        # Only typed module methods supply argv. Never run shell, hooks, fsmonitor,
        # remote helpers, diffs or filters from a user command.
        argv = [self.executable, '--no-optional-locks', '-c', 'core.fsmonitor=false',
                '-c', 'core.untrackedCache=false', '-C', str(root), *args]
        if commit_identity is not None:
            for role in ('AUTHOR','COMMITTER'):
                env['GIT_'+role+'_NAME']=commit_identity['name']; env['GIT_'+role+'_EMAIL']=commit_identity['email']
        if index_path is not None:
            env['GIT_INDEX_FILE'] = str(index_path)
        if hooks_path is not None:
            argv[1:1] = ['-c', 'core.hooksPath=' + str(hooks_path), '-c', 'commit.gpgSign=false']
        return argv, env

    def run(self, root, *args, allow=(0,), global_config=False, index_path=None, stdin_data=None, hooks_path=None, output_limit=None, commit_identity=None):
        argv, env = self.command(root,args,global_config=global_config,index_path=index_path,hooks_path=hooks_path,commit_identity=commit_identity)
        with (tempfile.TemporaryFile() if stdin_data is not None else nullcontext()) as input_file:
            if stdin_data is not None:
                input_file.write(stdin_data)
                input_file.seek(0)
            try:
                proc = subprocess.Popen(argv, env=env, stdin=input_file if stdin_data is not None else subprocess.DEVNULL,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, shell=False)
            except OSError:
                fail('GIT_UNAVAILABLE', 'Git could not start.', 503)
        output = bytearray()
        overflow = False
        def read():
            nonlocal overflow
            with proc.stdout:
                while True:
                    chunk = proc.stdout.read(16384)
                    if not chunk:
                        return
                    if len(output) + len(chunk) > (self.LIMIT if output_limit is None else output_limit):
                        overflow = True
                        try:
                            proc.kill()
                        except ProcessLookupError:
                            pass
                        return
                    output.extend(chunk)
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        try:
            proc.wait(timeout=self.TIMEOUT)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            reader.join(timeout=1)
            raise RevisionError('GIT_READ_TIMEOUT', f'Git operation {args[0] if args else "unknown"} exceeded the bounded execution window.', 503, retryable=True)
        reader.join(timeout=1)
        if reader.is_alive() or overflow:
            fail('OBSERVATION_TOO_LARGE', 'Observation exceeds the bounded snapshot size.', 422)
        if proc.returncode not in allow:
            fail('GIT_REFUSED', 'Git refused the requested operation.', 422)
        return proc.returncode, bytes(output)

    @contextmanager
    def ref_writer(self, root, hooks_path):
        # An empty input pipe cannot mutate a ref. The caller durably records
        # the child PID before releasing the typed CAS command to this pipe.
        argv, env = self.command(root,('update-ref','--stdin','-m','revision service: preserve selected work'),hooks_path=hooks_path)
        try:
            proc = subprocess.Popen(argv,env=env,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,shell=False)
        except OSError:
            fail('GIT_UNAVAILABLE','Git ref writer could not start.',503)
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.communicate()

    def finish_ref_writer(self, proc, ref, new_oid, old_oid, *, allow_tag=False):
        if not (ref.startswith('refs/heads/') or (allow_tag and ref.startswith('refs/tags/'))) or any(c.isspace() for c in ref):
            fail('INVALID_REF','Invalid approved revision ref.',422)
        try:
            proc.communicate(f'update {ref} {new_oid} {old_oid}\n'.encode('utf-8'),timeout=self.TIMEOUT)
        except subprocess.TimeoutExpired:
            proc.kill(); proc.communicate()
            fail('REF_UPDATE_TIMEOUT','Ref publication timed out; reconcile the actual effect.',503)
        if proc.returncode:
            fail('REF_UPDATE_REFUSED','Git refused the compare-and-swap ref update.',409)

    def finish_ref_transaction(self, proc, updates):
        # update-ref --stdin applies the complete batch atomically. Explicit
        # old OIDs prevent stale updates; no dereferencing symbolic refs.
        lines=['start']
        for u in updates:
            ref,old,new=u['ref'],u['old'],u['new']
            if not ref.startswith(('refs/heads/','refs/revision-service/shelves/')) or any(c.isspace() for c in ref):
                fail('INVALID_REF','Invalid approved local ref.',422)
            lines.append('option no-deref')
            if new is None: lines.append(f'delete {ref} {old}')
            else: lines.append(f'update {ref} {new} {old or "0"*len(new)}')
        lines.extend(('prepare','commit'))
        try:
            proc.communicate(('\n'.join(lines)+'\n').encode(),timeout=self.TIMEOUT)
        except subprocess.TimeoutExpired:
            proc.kill();proc.communicate();fail('REF_UPDATE_TIMEOUT','Ref transaction timed out; reconcile actual effects.',503)
        if proc.returncode: fail('REF_UPDATE_REFUSED','Git refused atomic ref transaction.',409)

    def probe(self, root):
        return self._probe(root)

    def _probe(self, root, *, config_names=None):
        result = {'path': str(root), 'kind': 'not_repository', 'git_available': bool(self.executable)}
        if not root.is_dir():
            return {**result, 'kind': 'missing_directory'}
        marker = root / '.git'
        if _indirect(marker) or marker.is_file():
            return {**result, 'kind': 'linked_or_indirect_metadata', 'supported': False}
        if not marker.is_dir():
            if (root / 'HEAD').is_file() and (root / 'objects').is_dir():
                return {**result, 'kind': 'bare_repository', 'supported': False}
            if _entry_present(marker):
                return {**result, 'kind': 'broken_or_untrusted_metadata', 'supported': False}
            if root.parent != root and _nearest_boundary(root.parent) is not None:
                return {**result, 'kind': 'inside_parent_repository', 'supported': False}
            return result
        if not self.executable:
            return {**result, 'kind': 'git_unavailable'}
        # A normal local .git directory is the only executable boundary in B1.
        # Indirect common directories, alternate object stores and symlinked
        # metadata are not silently treated as an independent repository.
        for name in ('config', 'HEAD', 'index', 'objects', 'refs', 'commondir', 'objects/info/alternates'):
            candidate = marker / name
            if _indirect(candidate) or (name in ('commondir', 'objects/info/alternates') and _entry_present(candidate)):
                return {**result, 'kind': 'indirect_metadata', 'supported': False}
        try:
            _, keys = self.run(root, 'config', '--local', '--no-includes', '--name-only', '--null', '--list')
            names = [k.lower() for k in keys.split(b'\0') if k]
            if any(k.startswith((b'include.', b'includeif.', b'filter.')) or k.endswith(b'.promisor') or k in (b'core.worktree', b'extensions.worktreeconfig', b'extensions.partialclone') for k in names):
                return {**result, 'kind': 'unsupported_repository_config', 'supported': False}
            _, top = self.run(root, 'rev-parse', '--show-toplevel')
            if Path(os.fsdecode(top.rstrip(b'\r\n'))).resolve() != root:
                return {**result, 'kind': 'boundary_mismatch', 'supported': False}
        except RevisionError as exc:
            if exc.code in ('GIT_REFUSED',):
                return {**result, 'kind': 'broken_or_untrusted_metadata', 'supported': False}
            raise
        if config_names is not None:
            config_names.extend(names)
        return {**result, 'kind': 'repository', 'supported': True, 'git_dir': str(marker)}

    def discover_owner(self, target, *, ceiling):
        """Read-only ownership of an existing local file or directory.

        Stop at the nearest marker even if it is unsupported. The caller
        supplies its existing allowed workspace boundary; no registry, write
        grant or remote is consulted. A marker alone is not proven ownership.
        """
        target, ceiling = Path(target), Path(ceiling)
        if (not target.is_absolute() or not ceiling.is_absolute()
                or str(target).startswith(('\\', '//')) or str(ceiling).startswith(('\\', '//'))):
            fail('INVALID_PATH', 'Absolute local ownership paths required.')
        try:
            target = target.resolve(strict=True)
            ceiling = ceiling.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            fail('INVALID_PATH', 'Ownership path could not be resolved.')
        if not ceiling.is_dir() or not within(target, (ceiling,)):
            fail('SCOPE_DENIED', 'Target is outside the ownership workspace.', 403)
        if not (target.is_file() or target.is_dir()):
            fail('INVALID_PATH', 'Ownership target must be a file or directory.')
        directory = target if target.is_dir() else target.parent
        boundary = _nearest_boundary(directory, ceiling)
        if boundary is None:
            return RepositoryOwnership(None, None, 'not_repository', False)
        evidence = self.probe(boundary)
        prefix = '' if target == boundary else target.relative_to(boundary).as_posix()
        return RepositoryOwnership(boundary, prefix, evidence['kind'], bool(evidence.get('supported')))

    def contained_boundary(self, target):
        """Find any repository boundary that a directory move would carry.

        Unlike ownership discovery this is a conservative filesystem-only
        observation: even malformed, bare or unsupported Git metadata blocks
        relocation. Do not probe or execute Git in each descendant. Refuse
        indirect directories and incomplete scans rather than follow them.
        """
        target = Path(target)
        if (not target.is_absolute() or str(target).startswith(('\\', '//'))
                or not target.is_dir() or target.resolve() != target
                or any(_indirect(p) for p in (target, *target.parents))):
            fail('INVALID_PATH', 'Direct local relocation directory required.')
        def scan_error(exc):
            raise exc
        try:
            for directory, dirs, _ in os.walk(target, topdown=True, followlinks=False, onerror=scan_error):
                directory = Path(directory)
                if _indirect(directory):
                    fail('INDIRECT_RELOCATION_PATH', 'Indirect directory in relocation tree.', 403)
                boundary = _nearest_boundary(directory, directory)
                if boundary is not None:
                    return boundary
                if any(_indirect(directory / name) for name in dirs):
                    fail('INDIRECT_RELOCATION_PATH', 'Indirect directory in relocation tree.', 403)
        except OSError as exc:
            fail('RELOCATION_SCAN_FAILED', 'Cannot establish complete repository boundaries.', 403)
        return None

    def require(self, root):
        probe = self.probe(root)
        if not probe.get('supported'):
            fail('REPOSITORY_NOT_PROVEN', f"Repository boundary: {probe['kind']}.", 422)
        return probe

    def _require_config_names(self, root):
        # One boundary admission and one local configuration inventory, for
        # callers applying additional restrictions in this observation only.
        names = []
        probe = self._probe(root, config_names=names)
        if not probe.get('supported'):
            fail('REPOSITORY_NOT_PROVEN', f"Repository boundary: {probe['kind']}.", 422)
        return names

    def state(self, root):
        self.require(root)
        return self._state_after_require(root)

    def _state_after_require(self, root):
        # Internal to a single already-admitted observation. Never reuse HEAD
        # or branch values; every invocation reads them independently.
        rc, head = self.run(root, 'rev-parse', '--verify', 'HEAD', allow=(0, 128))
        branch_rc, branch = self.run(root, 'symbolic-ref', '--quiet', 'HEAD', allow=(0, 1))
        if rc and branch_rc:
            fail('HEAD_UNRESOLVED', 'HEAD cannot be resolved.', 422)
        # A symbolic ref that exists but points to an invalid object is not an unborn branch.
        if rc:
            exists_rc, _ = self.run(root, 'show-ref', '--verify', '--quiet', decode(branch.strip()), allow=(0, 1))
            if exists_rc == 0:
                fail('HEAD_UNRESOLVED', 'HEAD refers to an invalid object.', 422)
        return {'head_oid': decode(head.strip()) if rc == 0 else None,
                'branch': decode(branch.strip()).removeprefix('refs/heads/') if branch_rc == 0 else None,
                'head_state': 'unborn' if rc else 'detached' if branch_rc else 'attached'}

    def changes(self, root, *, ignored=False, summaries=True):
        self.require(root)
        args = ['status', '--porcelain=v2', '-z', '--branch', '--untracked-files=all', '--ignore-submodules=all']
        if ignored:
            args.append('--ignored=matching')
        _, raw = self.run(root, *args)
        records = iter(raw.split(b'\0'))
        rows, headers = [], {}
        for record in records:
            if not record:
                continue
            kind = record[:1]
            if kind == b'#':
                key, _, value = record[2:].partition(b' ')
                headers[decode(key)] = decode(value)
                continue
            if kind in (b'1', b'2', b'u'):
                fields = record.split(b' ', {b'1': 8, b'2': 9, b'u': 10}[kind])
                xy, path = fields[1], fields[-1]
                item = {**path_fields(path), 'kind': {b'1': 'ordinary', b'2': 'rename_or_copy', b'u': 'unmerged'}[kind],
                        'index_status': chr(xy[0]), 'worktree_status': chr(xy[1]), 'submodule': decode(fields[2])}
                if kind == b'2':
                    original = next(records)
                    item.update(original_path=decode(original), original_path_hex=original.hex(), similarity=decode(fields[8]))
                rows.append(item)
            elif kind in (b'?', b'!'):
                rows.append({**path_fields(record[2:]), 'kind': 'untracked' if kind == b'?' else 'ignored',
                             'index_status': '.', 'worktree_status': '?' if kind == b'?' else '!'})
            else:
                fail('UNKNOWN_STATUS_RECORD', 'Git returned an unsupported status record.', 422)
        if not summaries:
            # Readout consumers need only the same parsed Git status records.
            # Avoid scanning unrelated tracked diffs merely to count entries.
            return {'state_token': hashlib.sha256(raw).hexdigest(), 'headers': headers,
                    'changes': rows, 'submodule_worktrees_inspected': False,
                    'binary_classification': 'not_observed', 'atomic_snapshot': False,
                    'diff_summary_rename_detection': False, 'diff_summaries_included': False}
        # Diff summaries use typed, non-executable Git machinery. Untracked
        # file bytes are deliberately not read; classify tracked diffs only.
        summaries = {}
        digest = hashlib.sha256(raw)
        for mode, extra in (('staged', ('--cached',)), ('unstaged', ())):
            _, stats = self.run(root, 'diff', *extra, '--numstat', '-z', '--no-ext-diff',
                                '--no-textconv', '--no-renames', '--ignore-submodules=all', '--')
            digest.update(mode.encode()); digest.update(stats)
            result = {}
            for entry in stats.split(b'\0'):
                if not entry:
                    continue
                add, delete, path = entry.split(b'\t', 2)
                result[path.hex()] = {'binary': add == b'-' or delete == b'-',
                                      'added': int(add) if add.isdigit() else None,
                                      'deleted': int(delete) if delete.isdigit() else None}
            summaries[mode] = result
        for row in rows:
            for mode, result in summaries.items():
                row[mode + '_summary'] = result.get(row['path_hex'])
        return {'state_token': digest.hexdigest(), 'headers': headers, 'changes': rows,
                'submodule_worktrees_inspected': False, 'binary_classification': 'tracked_diff_only',
                'atomic_snapshot': False, 'diff_summary_rename_detection': False}

    def identity(self, root):
        self.require(root)
        result = {}
        for key in ('user.name', 'user.email'):
            sources = {}
            for scope in ('local', 'global'):
                rc, value = self.run(root, 'config', '--' + scope, '--no-includes', '--get', key, allow=(0, 1), global_config=scope == 'global')
                sources[scope] = decode(value.rstrip(b'\r\n')) if not rc else None
            result[key] = {**sources, 'configured': sources['local'] if sources['local'] is not None else sources['global']}
        name = result['user.name']['configured']
        email = result['user.email']['configured']
        return {'identity': result, 'scope': 'local_and_direct_global_config',
                'configured_name_present': bool(name and name.strip()),
                'configured_email_plausible': bool(email and '@' in email and not any(c.isspace() for c in email)),
                'effective_commit_identity_verified': False}

    def set_local_identity(self, root, field, value, expected):
        if field not in ('user.name', 'user.email'):
            fail('INVALID_IDENTITY_FIELD', 'Only user.name or user.email may be set.')
        value = clean_text(value, 'identity value', 256)
        if value != value.strip() or value.startswith('-'):
            fail('INVALID_IDENTITY_VALUE', 'Identity value must be explicit and nonempty.')
        if field == 'user.email' and ('@' not in value or any(c.isspace() for c in value)):
            fail('INVALID_IDENTITY_VALUE', 'An email address is required.')
        if expected is not None and not isinstance(expected, str):
            fail('INVALID_IDENTITY_VALUE', 'Expected local identity must be text or null.')
        current = self.identity(root)['identity'][field]['local']
        if current != expected:
            fail('STALE_IDENTITY', 'Repository-local identity has changed.', 412)
        if current == value:
            return {'field': field, 'local': current, 'changed': False}
        self.run(root, 'config', '--local', '--replace-all', '--', field, value)
        observed = self.identity(root)['identity'][field]['local']
        if observed != value:
            fail('IDENTITY_UNVERIFIED', 'Local configuration change could not be verified.', 409)
        return {'field': field, 'local': observed, 'changed': True}


class RevisionService:
    def __init__(self, state_root, roots, *, write_roots=(), main_root=None, production_paths=(), checkout_root=None):
        self.state_root = Path(state_root).resolve()
        self.roots = tuple(Path(p).resolve() for p in roots)
        self.write_roots = tuple(Path(p).resolve() for p in write_roots)
        if not self.roots or any(not within(p, self.roots) for p in self.write_roots):
            fail('INVALID_SERVER_SCOPE', 'Invalid server-configured revision roots.', 503)
        self.git = Git()
        self.main_root = Path(main_root).resolve() if main_root is not None else None
        # The running installation is not necessarily the user source checkout.
        self.checkout_root = Path(checkout_root).resolve() if checkout_root is not None else self.main_root
        production_paths = tuple(production_paths)
        self.production_paths = tuple(Path(p).resolve() for p in production_paths)
        from .cutover import installation_descendant, independent_website
        for raw, p in zip(production_paths,self.production_paths):
            if installation_descendant(self.main_root,p):
                if Path(raw)!=p: fail('INVALID_PRODUCTION_SCOPE','Exact direct website path required.',503)
                independent_website(self.main_root,p,self.git)
        if any(not within(p,self.roots) or within(p,(self.state_root,)) for p in self.production_paths):
            fail('INVALID_PRODUCTION_SCOPE','Production project outside authorized roots.',503)

    def ensure_main_project(self):
        """Enroll only the configured, proven checkout; never initialize Git or grant writes."""
        if self.checkout_root is None:
            return {'state': 'skipped', 'reason': 'main_root_unconfigured'}
        root = self.boundary(str(self.checkout_root))
        key = os.path.normcase(str(root))
        with self.db() as db:
            existing = db.execute('SELECT * FROM projects WHERE path_key=?', (key,)).fetchone()
            if existing:
                row, _ = self.record(db, existing['id'])
                return {'state': 'existing', 'project': self.public(row)}
        evidence = self.git.probe(root)
        if not evidence.get('supported'):
            return {'state': 'skipped', 'reason': evidence['kind']}
        with self.db(write=True) as db:
            existing = db.execute('SELECT * FROM projects WHERE path_key=?', (key,)).fetchone()
            if existing:
                row, _ = self.record(db, existing['id'])
                return {'state': 'existing', 'project': self.public(row)}
            pid = uuid.uuid4().hex
            # Enrollment never unlocks an existing project or publishes work.
            # The user explicitly unlocks the exact admitted source checkout.
            db.execute('INSERT INTO projects VALUES (?,?,?,?,?,?,?,?)',
                       (pid, str(root), key, 'Main Computer', 1, 1, 0, time.time()))
            return {'state': 'registered', 'project': self.public(self.record(db, pid)[0])}

    def writable(self,root):
        from .cutover import installation_descendant, independent_website
        if root in self.production_paths and installation_descendant(self.main_root,root):
            try:
                return independent_website(self.main_root,root,self.git)
            except RevisionError:
                return False
        return root in self.production_paths or (within(root,self.write_roots) and root not in self.write_roots)

    def boundary(self, value):
        raw = Path(clean_text(value, 'path', 4096))
        if not raw.is_absolute() or str(raw).startswith(('\\\\', '//')) or '..' in raw.parts:
            fail('INVALID_PATH', 'An absolute local path without traversal is required.')
        try:
            path = raw.resolve()
        except (OSError, RuntimeError):
            fail('INVALID_PATH', 'Path could not be resolved.')
        if not within(path, self.roots) or within(path, (self.state_root,)):
            fail('SCOPE_DENIED', 'Path is outside authorized repository roots.', 403)
        return path

    def resolve_owner(self, value):
        """Apply the service's read scope to canonical Git ownership."""
        target = self.boundary(value)
        ceiling = min((root for root in self.roots if within(target, (root,))),
                      key=lambda root: len(root.parts))
        owner = self.git.discover_owner(target, ceiling=ceiling)
        if owner.boundary is not None:
            if self.boundary(str(owner.boundary)) != owner.boundary:
                fail('BOUNDARY_CHANGED', 'Repository boundary changed.', 409)
        return owner

    @contextmanager
    def db(self, *, write=False):
        self.state_root.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.state_root / 'registry.sqlite3', timeout=3)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute('''CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY, path TEXT NOT NULL, path_key TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL, version INTEGER NOT NULL, locked INTEGER NOT NULL,
                archived INTEGER NOT NULL, created_at REAL NOT NULL)''')
            if write:
                conn.execute('BEGIN IMMEDIATE')
            yield conn
            conn.commit()
        except sqlite3.OperationalError as exc:
            conn.rollback()
            raise RevisionError('REGISTRY_UNAVAILABLE', 'Registry is unavailable or busy.', 503, retryable=True) from exc
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def public(self, row):
        result = {k: (bool(row[k]) if k in ('locked', 'archived') else row[k]) for k in ('id','path','name','version','locked','archived','created_at')}
        result['is_main_computer'] = self.checkout_root is not None and Path(row['path']) == self.checkout_root
        result['write_scope_admitted'] = self.writable(Path(row['path']))
        return result

    def record(self, db, project_id):
        row = db.execute('SELECT * FROM projects WHERE id=?', (project_id,)).fetchone()
        if row is None:
            fail('NOT_FOUND', 'Unknown registered project.', 404)
        root = self.boundary(row['path'])
        if str(root) != row['path']:
            fail('BOUNDARY_CHANGED', 'Registered path now resolves elsewhere.', 409)
        return row, root

    def list(self, *, after='', limit=100):
        with self.db() as db:
            rows = db.execute('SELECT * FROM projects WHERE id>? ORDER BY id LIMIT ?', (after, limit+1)).fetchall()
            # A scope change must not leak previously registered paths.
            visible = []
            for row in rows[:limit]:
                try:
                    self.record(db, row['id'])
                except RevisionError:
                    continue
                visible.append(self.public(row))
            result = {'projects': visible, 'next_cursor': rows[limit-1]['id'] if len(rows)>limit else None}
            # Supply the main project separately on the first page, without
            # changing the existing ID cursor or dropping another repository.
            if not after and self.checkout_root is not None:
                main = db.execute('SELECT * FROM projects WHERE path_key=?',
                                  (os.path.normcase(str(self.checkout_root)),)).fetchone()
                if main:
                    try:
                        row, _ = self.record(db, main['id'])
                        result['main_project'] = self.public(row)
                    except RevisionError:
                        pass
            return result

    def register(self, path, name):
        root = self.boundary(path)
        name = clean_text(name, 'name', 128)
        if not root.is_dir():
            fail('DIRECTORY_MISSING', 'Project directory does not exist.', 422)
        key = os.path.normcase(str(root))
        with self.db(write=True) as db:
            row = db.execute('SELECT * FROM projects WHERE path_key=?', (key,)).fetchone()
            if row:
                if row['name'] != name:
                    fail('PROJECT_ALREADY_REGISTERED', 'Path is already registered under another name.', 409)
                return self.public(row), False
            pid = uuid.uuid4().hex
            from .cutover import installation_descendant
            locked = int(root in self.production_paths and installation_descendant(self.main_root,root))
            db.execute('INSERT INTO projects VALUES (?,?,?,?,?,?,?,?)', (pid,str(root),key,name,1,locked,0,time.time()))
            return self.public(self.record(db,pid)[0]), True

    def get(self, pid):
        with self.db() as db:
            return self.public(self.record(db,pid)[0])

    def transition(self, pid, action, expected):
        if type(expected) is not int or expected < 1:
            fail('INVALID_VERSION', 'An expected registry version is required.')
        column, value = {'archive': ('archived',1), 'restore': ('archived',0), 'lock': ('locked',1), 'unlock': ('locked',0)}[action]
        with self.db(write=True) as db:
            row, _ = self.record(db,pid)
            if row['version'] != expected:
                fail('STALE_VERSION', 'Project registry changed; refresh before retry.', 412)
            if row[column] != value:
                db.execute(f'UPDATE projects SET {column}=?, version=version+1 WHERE id=?', (value,pid))
            return self.public(self.record(db,pid)[0])

    def observe(self, pid, kind, *, ignored=False):
        with self.db() as db:
            row, root = self.record(db,pid)
            project = self.public(row)
        if kind == 'evidence':
            result = self.git.probe(root)
            if result.get('supported'):
                result.update(self.git.state(root))
        elif kind == 'status':
            result = self.git.state(root)
        elif kind == 'changes':
            result = self.git.changes(root, ignored=ignored)
        elif kind == 'identity':
            result = self.git.identity(root)
        elif kind in ('advice','incoming-advice'):
            from .advisory import advise
            result = advise(root, intent='review' if kind=='advice' else 'incorporate_incoming', git=self.git)
        else:
            raise AssertionError(kind)
        return {'project': project, 'observed_at': time.time(), **result}

    def set_identity(self, pid, expected, *, field, value, expected_local, confirm):
        if confirm is not True or type(expected) is not int or expected < 1:
            fail('APPROVAL_REQUIRED', 'Explicit identity confirmation and registry version required.')
        with self.db(write=True) as db:
            row, root = self.record(db,pid)
            if row['version'] != expected:
                fail('STALE_VERSION', 'Project registry changed.', 412)
            if row['locked'] or row['archived'] or not self.writable(root):
                fail('WRITE_SCOPE_DENIED', 'Identity change requires an unlocked active project in an isolated write root.', 403)
            result = self.git.set_local_identity(root, field, value, expected_local)
            return {'project': self.public(row), **result}

    def initialize(self, pid, expected, *, confirm):
        # B1 mutation is deliberately limited to explicitly configured isolated roots.
        if confirm is not True or type(expected) is not int or expected < 1:
            fail('APPROVAL_REQUIRED', 'Explicit initialization confirmation and registry version required.')
        with self.db(write=True) as db:
            row, root = self.record(db,pid)
            if row['version'] != expected:
                fail('STALE_VERSION', 'Project registry changed.', 412)
            if row['locked'] or row['archived'] or not within(root,self.write_roots) or root in self.write_roots:
                fail('WRITE_SCOPE_DENIED', 'Initialization requires an unlocked active project in an isolated write root.', 403)
            probe = self.git.probe(root)
            if probe.get('supported'):
                # A retry never rewrites an existing repository.
                return {'project': self.public(row), 'evidence': self.git.state(root), 'created': False}
            if probe['kind'] != 'not_repository' or not root.is_dir() or any(root.iterdir()):
                fail('INITIALIZATION_BLOCKED', 'Only an empty, independent directory may be initialized.', 422)
            self.git.run(root, 'init', '--template=', '--initial-branch=main')
            evidence = self.git.state(root)
            if evidence['head_state'] != 'unborn':
                fail('INITIALIZATION_UNVERIFIED', 'Initialization did not produce the expected state.', 409)
            return {'project': self.public(row), 'evidence': evidence, 'created': True}
