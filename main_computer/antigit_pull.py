"""Exact-content, isolated Git rehearsals; never mutate production."""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
from urllib.parse import urlsplit, unquote
from urllib.request import url2pathname
import json

from main_computer.antigit_pocket import Pocket
from main_computer.revision_service.service import Git


# Only data-only settings needed by the built-in integration implementation.
POLICY = {'pull.ff', 'pull.rebase', 'merge.ff', 'merge.autostash',
          'merge.conflictstyle', 'rebase.autostash', 'rebase.updaterefs',
          'rebase.backend', 'core.autocrlf', 'core.eol', 'core.safecrlf',
          'core.filemode', 'core.ignorecase', 'core.symlinks', 'core.precomposeunicode',
          'fetch.prune', 'fetch.prunetags', 'remote.origin.tagopt',
          'core.logallrefupdates', 'user.name', 'user.email', 'push.default',
          'push.followtags', 'push.autosetupremote', 'push.useforceifincludes'}


def _config(source):
    # git config is a read-only parse, not an operation on the working tree.
    git = Git()
    _, raw = git.run(source, 'config', '--null', '--list', global_config=True)
    rows = {}
    for item in raw.split(b'\0'):
        if not item:
            continue
        key, _, value = item.partition(b'\n')
        rows.setdefault(key.decode('utf-8').lower(), []).append(value.decode('utf-8'))
    return rows


def _single(rows, key, default=None):
    values = rows.get(key, [])
    if len(values) > 1:
        raise ValueError('Ambiguous configuration: ' + key)
    return values[0] if values else default


def _copy(source, target, *, top=True):
    # No symlinks, junctions, special files or nested Git metadata may create
    # a path from pocket execution into production. No hardlink copies.
    target.mkdir()
    for item in source.iterdir():
        mode = item.lstat().st_mode
        if item.is_symlink() or getattr(item.lstat(), 'st_file_attributes', 0) & 0x400:
            raise ValueError('Indirect filesystem entry; exact rehearsal refused: ' + str(item.relative_to(source)))
        dst = target / item.name
        if item.name.lower() == '.git' and not top:
            raise ValueError('Nested Git repository; exact rehearsal refused.')
        if stat.S_ISDIR(mode):
            _copy(item, dst, top=False)
        elif stat.S_ISREG(mode):
            shutil.copy2(item, dst)
        else:
            raise ValueError('Unsupported filesystem entry.')


class PullPocket(Pocket):
    def execute(self, root, *args, input=None):
        root = root.resolve()
        if root != self.root and self.root not in root.parents:
            raise ValueError('Pocket command outside isolated root.')
        result = subprocess.run([self.git, '-c', 'core.hooksPath='+os.devnull,
                                 '-c', 'credential.helper=', '-c', 'commit.gpgSign=false',
                                 '-c', 'core.fsmonitor=false', '-c', 'core.untrackedCache=false',
                                 '-C', str(root), *args], env=self.env, input=input, stdin=subprocess.DEVNULL if input is None else None,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=120, check=False)
        return result

    def run(self, root, *args, input=None):
        result = self.execute(root, *args, input=input)
        if result.returncode:
            raise ValueError('Pocket Git operation failed: '+args[0]+': '+result.stderr.decode('utf-8','replace')[:500])
        return result.stdout if "-z" in args else result.stdout.strip()


def _remote(url, source, parent):
    parsed = urlsplit(url)
    if parsed.scheme == 'https' and parsed.netloc.lower() == 'github.com' and not parsed.query and not parsed.fragment and re.fullmatch(r'/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/?', parsed.path):
        return url, 'github_https'
    if parsed.scheme == 'file' and not parsed.netloc:
        path = Path(url2pathname(unquote(parsed.path))).resolve()
    elif not parsed.scheme and Path(url).is_absolute():
        path = Path(url).resolve()
    else:
        raise ValueError('Only direct GitHub HTTPS or an absolute local bare fixture remote is supported.')
    if path == source or source in path.parents or path in source.parents or path == parent or parent in path.parents or path in parent.parents:
        raise ValueError('Remote fixture must be disjoint from source and pocket.')
    if not (path/'HEAD').is_file() or not (path/'objects').is_dir() or (path/'.git').exists():
        raise ValueError('Local remote must be a bare Git fixture.')
    return path.as_uri(), 'local_bare_fixture'


OPERATIONS = {'pull', 'push', 'merge', 'rebase', 'cherry-pick', 'reset', 'revert'}
OPTIONS = {
    'pull': {'--ff-only','--ff','--no-ff','--rebase','--no-rebase','--autostash','--no-autostash'},
    'push': {'--force','--force-with-lease','--atomic','--follow-tags','--no-follow-tags'},
    'merge': {'--ff-only','--ff','--no-ff','--squash','--no-commit','--autostash','--no-autostash'},
    'rebase': {'--rebase-merges','--autostash','--no-autostash','--keep-base','--no-fork-point','--fork-point'},
    'cherry-pick': {'--no-commit','-n','-x'},
    'reset': {'--soft','--mixed','--hard','--merge','--keep'},
    'revert': {'--no-commit','-n'},
}


def operation_args(command, args):
    """Bounded native Git syntax; no arbitrary execution, paths or remote URLs."""
    if command not in OPERATIONS:
        raise ValueError('Unsupported operation.')
    options, targets = [], []
    for arg in args:
        if arg in OPTIONS[command]:
            options.append(arg)
        elif arg.startswith('-') or not re.fullmatch(r'[A-Za-z0-9_@][A-Za-z0-9_./@{}^~+\-]*', arg) or '..' in arg or arg.endswith('/'):
            raise ValueError('Unsupported Git argument: '+arg)
        else:
            targets.append(arg)
    if command in ('pull','push'):
        if targets and (targets[0]!='origin' or len(targets)>2):
            raise ValueError('Only the configured origin/upstream is supported for '+command+'.')
    elif len(targets) > 1 or (command in ('cherry-pick','revert') and not targets):
        raise ValueError('Supply exactly one commit or branch for '+command+'.')
    if command == 'reset' and sum(x in OPTIONS['reset'] for x in options)>1:
        raise ValueError('Choose one reset mode.')
    return options, targets


def paths(p, local, *args):
    return [x for x in p.run(local,*args,'-z').decode('utf-8','surrogateescape').split('\0') if x]


def worktree(inventory):
    return {k:v for k,v in inventory.items() if k!='.git' and not k.startswith('.git/') and v[0]!='directory'}


def rehearse_pull(source, parent):
    return rehearse(source, parent, 'pull')


def rehearse(source, parent, command, args=()):
    from main_computer.antigit_cli import inventory
    options, targets = operation_args(command,args) if command != "inspect" else ([], [])
    source, parent = Path(source).resolve(), Path(parent).resolve()
    if source == parent or source in parent.parents or parent in source.parents:
        raise ValueError('Pocket root must be disjoint from source.')
    metadata = source / '.git'
    if not metadata.is_dir() or metadata.is_symlink():
        raise ValueError('Only ordinary direct Git checkouts are supported.')
    for name in ('commondir','gitdir','objects/info/alternates','objects/info/http-alternates','shallow','worktrees','modules','config.worktree','info/sparse-checkout','refs/replace','index.lock','MERGE_HEAD','CHERRY_PICK_HEAD','REVERT_HEAD','rebase-merge','rebase-apply','sequencer'):
        if (metadata/name).exists() and not (command == 'inspect' and name == 'worktrees'):
            raise ValueError('Unsupported checkout state: '+name)
    if any((metadata/'objects/pack').glob('*.promisor')):
        raise ValueError('Partial clone is unsupported.')
    if any(metadata.glob('sharedindex.*')):
        raise ValueError('Split index is unsupported.')
    rows = _config(source)
    for key in rows:
        # ANTIGIT04C: editor metadata is not Git integration policy.
        if key.startswith('branch.') and key.endswith('.vscode-merge-base') and key[len('branch.'):-len('.vscode-merge-base')]:
            continue
        if (key.startswith(('filter.', 'url.', 'submodule.', 'extensions.', 'include.', 'includeif.', 'merge.', 'rebase.', 'pull.', 'push.', 'branch.')) and key not in POLICY and not re.fullmatch(r'branch\..+\.(remote|merge|rebase|description)',key)) or key in {'core.worktree','core.sparsecheckout','core.sparsecheckoutcone','core.attributesfile','core.excludesfile','core.splitindex','remote.origin.promisor','remote.origin.uploadpack','remote.origin.proxy','remote.origin.partialclonefilter','remote.origin.mirror','remote.origin.receivepack','remote.origin.prune','remote.origin.prunetags','remote.origin.pushurl','remote.origin.push','remote.pushdefault','push.recursesubmodules','push.pushoption','push.gpgsign'}:
            raise ValueError('Unsupported effective configuration: '+key)
    if _single(rows,'core.repositoryformatversion','0') != '0':
        raise ValueError('Only ordinary SHA-1 repository format is currently supported.')
    head = (metadata/'HEAD').read_text(encoding='utf-8').strip()
    if not head.startswith('ref: refs/heads/'):
        raise ValueError('An attached branch is required.')
    branch = head[len('ref: refs/heads/'):]
    prefix = 'branch.'+branch.lower()+'.'
    upstream = _single(rows,prefix+'merge','')
    url, basis = None, 'not_required'
    has_origin = bool(_single(rows,'remote.origin.url',''))
    if command != 'inspect' and (has_origin or command in ('pull','push')):
        if _single(rows,prefix+'remote') != 'origin' or not upstream.startswith('refs/heads/'):
            raise ValueError('An origin upstream is required.')
        if _single(rows,'remote.origin.fetch') != '+refs/heads/*:refs/remotes/origin/*':
            raise ValueError('Only the standard origin fetch mapping is supported.')
        url, basis = _remote(_single(rows,'remote.origin.url',''), source, parent)
    elif command == 'inspect':
        # Local-only inspection must work offline, including repositories without upstreams.
        upstream = ''
    if command in ('pull','push') and len(targets)==2 and targets[1] not in (upstream.removeprefix('refs/heads/'), upstream):
        raise ValueError('Only the configured upstream branch can be specified explicitly.')
    if command == 'push' and len(targets)==2 and upstream != 'refs/heads/'+branch:
        raise ValueError('Explicit push requires matching attached and upstream branches.')
    if command == 'push' and _single(rows,'push.default','simple') not in ('simple','current','upstream'):
        raise ValueError('Unsupported push.default; refusing misleading rehearsal.')
    if command == 'push' and _single(rows,'push.default','simple') in ('simple','current') and upstream != 'refs/heads/'+branch:
        raise ValueError('Push target differs from the attached branch; explicit support required.')
    parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix=command+'-', dir=parent)).resolve()
    try:
        before = inventory(source)
        p = PullPocket(root)
        local, remote, peer = (root/name for name in ('local','github.git','peer'))
        _copy(source,local)
        if inventory(local) != before or inventory(source) != before:
            raise ValueError('Source changed during copying; retry from a stable checkout.')
        # No production Git command beyond read-only config parsing above.
        # All following commands run against independent copied metadata.
        # ANTIGIT04B: only the copied primary checkout is being inspected.
        # Strip copied registration metadata before any Git command can
        # interpret pointers to the original linked worktrees.
        if command == 'inspect':
            copied_worktrees = local / '.git' / 'worktrees'
            if copied_worktrees.exists() or copied_worktrees.is_symlink():
                if copied_worktrees.is_symlink() or not copied_worktrees.is_dir() or getattr(copied_worktrees.lstat(), 'st_file_attributes', 0) & 0x400:
                    raise ValueError('Unsafe copied worktree registry; inspection refused.')
                shutil.rmtree(copied_worktrees)
        cfg = local/'.git/config'
        cfg.unlink()
        (local/'.git/config').write_text('[core]\nrepositoryformatversion = 0\n',encoding='utf-8')
        shutil.rmtree(local/'.git/hooks', ignore_errors=True)
        # Disallow replacement refs even if packed; no external object lookup.
        p.env.update(GIT_NO_REPLACE_OBJECTS='1',GIT_NO_LAZY_FETCH='1',GIT_ATTR_NOSYSTEM='1',GIT_EDITOR='true',GIT_SEQUENCE_EDITOR='true',GIT_MERGE_AUTOEDIT='no')
        p.run(local,'config','core.bare','false')
        p.identity(local)
        for key in sorted(POLICY):
            val = _single(rows,key)
            if val is not None:
                p.run(local,'config',key,val)
        # Restore current branch's original case for Git's subsection matching.
        if url or (command == 'inspect' and _single(rows,prefix+'remote') == 'origin' and _single(rows,prefix+'merge','').startswith('refs/heads/')):
            p.run(local,'config','branch.'+branch+'.remote','origin')
            p.run(local,'config','branch.'+branch+'.merge',_single(rows,prefix+'merge'))
        val = _single(rows,prefix+'rebase')
        if val is not None: p.run(local,'config','branch.'+branch+'.rebase',val)
        if url or (command == 'inspect' and has_origin): p.run(local,'remote','add','origin',remote.as_uri())
        # Gitlinks require a separate submodule sandbox; don't pretend to model them.
        if any(line.startswith(b'160000 ') for line in p.run(local,'ls-files','--stage').splitlines()):
            raise ValueError('Submodules are not supported.')
        initial = p.run(local,'rev-parse','HEAD').decode()
        tracked = set(p.run(local,'ls-files','-z').decode('utf-8','surrogateescape').split('\0'))
        initial_stash = p.run(local,'stash','list','--format=%H').decode()
        dirty = set(paths(p,local,'diff','--name-only')) | set(paths(p,local,'diff','--cached','--name-only'))
        initial_status = p.run(local,'status','--porcelain=v2','--untracked-files=all').decode('utf-8','replace')
        observation = __import__('main_computer.mcel_revision_ai_tool',fromlist=['observe_checkout']).observe_checkout(local)
        if command == 'inspect':
            return inspect_untracked(p, local, source, before, observation)
        remote_oid = None
        remote_refs_before = {}
        if url:
            remote.mkdir()
            p.run(remote,'init','--bare','--template=')
        if url:
            # Only read from the real remote; all mutations target the local bare replica.
            p.env['GIT_ALLOW_PROTOCOL'] = 'https' if basis == 'github_https' else 'file'
            try:
                p.run(remote,'-c','http.followRedirects=false','fetch','--no-recurse-submodules','--no-tags',url,'+refs/heads/*:refs/heads/*','+refs/tags/*:refs/tags/*')
            except ValueError as exc:
                raise ValueError('Fresh remote read failed (private authentication is not configured for this isolated reader).') from exc
            finally:
                p.env['GIT_ALLOW_PROTOCOL']='file'
            remote_oid = p.run(remote,'rev-parse','--verify',upstream).decode()
            p.run(remote,'symbolic-ref','HEAD',upstream)
            p.run(root,'clone','--no-local',remote.as_uri(),str(peer))
            remote_refs_before = refs(p, remote)
        if command in ('pull','push'):
            native = [command, *options]
            if command == 'pull': native += ['--no-recurse-submodules']
            # Native default selection, with origin pointing only at the pocket.
            if targets: native += targets
        else:
            # Resolve an explicit commit/branch before passing to mutating Git;
            # reject pathspecs, ranges, external operands and options not admitted above.
            if targets:
                oid = p.run(local,'rev-parse','--verify','--end-of-options',targets[0]+'^{commit}').decode()
                # Preserve local branch-name semantics for rebase upstream only;
                # a single upstream operand does not switch branches.
                native = [command,*options,targets[0]]
            elif command == 'reset': native = [command,*options,'HEAD']
            elif command in ('merge','rebase') and url: native = [command,*options]
            else: raise ValueError('Supply a target commit or branch for '+command+'.')
        if command in ('merge','revert'): native.insert(1,'--no-edit')
        result = p.execute(local,*native)
        final = p.run(local,'rev-parse','HEAD').decode()
        after_status = p.run(local,'status','--porcelain=v2','--untracked-files=all').decode('utf-8','replace')
        final_stash = p.run(local,'stash','list','--format=%H').decode()
        local_after = inventory(local)
        untracked_overwrites = sorted(name for name, entry in before.items() if name != '.git' and not name.startswith('.git/') and name not in tracked and entry[0] != 'directory' and local_after.get(name) != entry)
        conflicts = p.run(local,'diff','--name-only','--diff-filter=U','-z').decode('utf-8','replace').strip('\0').split('\0')
        conflicts = [x for x in conflicts if x]
        changed = p.run(local,'diff','--name-status',initial,final).decode('utf-8','replace')
        parents = p.run(local,'rev-list','--parents','-n','1',final).split()
        remote_refs_after = refs(p,remote) if url else {}
        if command != 'pull':
            outcome = ('conflict' if conflicts else 'operation_refused') if result.returncode else (
                'remote_changed' if remote_refs_before != remote_refs_after else
                'history_changed' if final != initial else
                'working_state_changed' if initial_status != after_status or worktree(before)!=worktree(local_after) else 'no_change')
        elif result.returncode:
            outcome = 'conflict' if conflicts else 'pull_refused'
        elif final == initial:
            outcome = 'no_head_change'
        elif len(parents)>2 and final != remote_oid:
            outcome = 'merge_commit'
        elif final == remote_oid:
            outcome = 'fast_forward'
        else:
            outcome = 'history_changed'
        if inventory(source) != before:
            raise ValueError('Production changed concurrently; rehearsal no longer represents its state.')
        limitations = ['hooks_disabled','credentials_isolated','system_git_configuration_not_inherited','remote_state_can_change_after_fetch','no_github_server_policy_emulation']
        receipt = {'event':'antigit.'+command+'.rehearsed','command':command,'arguments':list(args),'outcome':outcome,'pocket_path':str(root),'github_replica':str(remote) if url else None,'local':str(local),'peer':str(peer) if url else None,'remote_basis':basis,'remote_observed':bool(url),'remote_oid':remote_oid,'before_head':initial,'after_head':final,'git_exit_code':result.returncode,'conflicts':conflicts,'untracked_or_ignored_overwrites':untracked_overwrites,'stash_changed':initial_stash != final_stash,'committed_changes':changed,'before_status':initial_status,'after_status':after_status,'git_output':(result.stdout+result.stderr).decode('utf-8','replace'),'revision_observation':observation,'production_write_requested':False,'production_bytes_unchanged':True,'limitations':limitations,'recommendation':'review_before_real_pull' if outcome not in ('fast_forward','no_head_change') or initial_status != after_status or untracked_overwrites or initial_stash != final_stash else 'ordinary_pull_candidate'}
        wt_before, wt_after = worktree(before), worktree(local_after)
        receipt.update(remote_refs_before=remote_refs_before,remote_refs_after=remote_refs_after,
                       changed_worktree_files=sorted(k for k in wt_before.keys() | wt_after.keys() if wt_before.get(k)!=wt_after.get(k)))
        receipt['dirty_tracked_files_changed'] = sorted(dirty & set(receipt['changed_worktree_files']))
        receipt['remote_history_rewritten'] = sorted(ref for ref, old in remote_refs_before.items() if ref.startswith('refs/heads/') and (ref not in remote_refs_after or (old != remote_refs_after[ref] and p.execute(remote,'merge-base','--is-ancestor',old,remote_refs_after[ref]).returncode != 0)))
        receipt['history_rewritten'] = initial != final and p.execute(local,'merge-base','--is-ancestor',initial,final).returncode != 0
        if command == 'pull' and receipt['dirty_tracked_files_changed']:
            receipt['recommendation'] = 'review_before_real_pull'
        if command != 'pull':
            receipt['recommendation'] = 'review_before_real_'+command if outcome != 'no_change' or untracked_overwrites or receipt['stash_changed'] else 'no_change_observed'
        (root/'receipt.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
        return receipt
    except BaseException:
        shutil.rmtree(root)
        raise


def refs(p, root):
    return dict(line.split(' ',1) for line in p.run(root,'for-each-ref','--format=%(refname) %(objectname)').decode().splitlines())


def inspect_untracked(p, local, source, before, observation):
    from main_computer.antigit_cli import inventory
    names = paths(p,local,'ls-files','--others','--exclude-standard')
    ignored = paths(p,local,'ls-files','--others','--ignored','--exclude-standard')
    results = []
    if names:
        # Separate experimental replicas: staging must not influence stash verification.
        stage = p.root/'stage'; _copy(local,stage)
        for name in names:
            # Git's literal pathspec mode avoids glob/magic interpretation.
            result = p.execute(stage,'--literal-pathspecs','add','--',name)
            staged = result.returncode == 0 and name in paths(p,stage,'diff','--cached','--name-only')
            results.append({'path':name,'stage_verified':staged,'disposition':'operator_review_add_or_stash'})
        saved = p.root/'stash'; _copy(local,saved)
        baseline = worktree(inventory(saved))
        status = p.run(saved,'status','--porcelain=v2','--untracked-files=all','-z')
        stash = p.execute(saved,'stash','push','--include-untracked','-m','AntiGit preservation rehearsal')
        removed = stash.returncode == 0 and all(not (saved/name).exists() for name in names)
        applied = p.execute(saved,'stash','apply','--index','stash@{0}') if removed else None
        verified = bool(applied and applied.returncode==0 and baseline==worktree(inventory(saved)) and status==p.run(saved,'status','--porcelain=v2','--untracked-files=all','-z'))
        for item in results: item['stash_roundtrip_verified'] = verified
    if inventory(source)!=before: raise ValueError('Production changed concurrently; retry.')
    receipt = {'event':'antigit.untracked.inspected','command':'inspect','pocket_path':str(p.root),
               'untracked_files':results,'ignored_files':ignored,'revision_observation':observation,
               'production_write_requested':False,'production_bytes_unchanged':True,
               'recommendation':'review_add_or_stash' if names else 'no_untracked_files',
               'limitations':['ignored_files_not_staged_or_stashed','operator_must_decide_what_belongs_in_version_control','hooks_disabled','no_remote_needed_for_local_inspection','stash_include_untracked_also_captures_tracked_changes']}
    (p.root/'receipt.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
    return receipt
