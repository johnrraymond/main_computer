"""Disposable Git topology replicas for AntiGit. No production URLs or bytes copied."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from main_computer.mcel_revision_ai_tool import summarize, observe_checkout
from main_computer.revision_service.service import Git
from main_computer.revision_remote import GitRemote, Targets, RemoteError


class Pocket:
    def __init__(self, root):
        self.root = root.resolve()
        self.home = self.root / 'home'
        self.home.mkdir()
        # Do not inherit Git configuration, credential helpers, hooks or remotes.
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}
        self.env.update(HOME=str(self.home), USERPROFILE=str(self.home),
                        XDG_CONFIG_HOME=str(self.home), GIT_CONFIG_NOSYSTEM='1',
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT='0',
                        GIT_ALLOW_PROTOCOL='file', GIT_OPTIONAL_LOCKS='0', LC_ALL='C')
        self.git = shutil.which('git')
        if not self.git:
            raise ValueError('Git is required for a pocket.')

    def run(self, root, *args, input=None):
        root = root.resolve()
        if root != self.root and self.root not in root.parents:
            raise ValueError('Pocket command outside isolated root.')
        result = subprocess.run([self.git, '-c', 'core.hooksPath='+os.devnull,
                                 '-c', 'credential.helper=', '-c', 'commit.gpgSign=false',
                                 '-c', 'core.autocrlf=false', '-C', str(root), *args],
                                env=self.env, input=input, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=30, check=False)
        if result.returncode:
            raise ValueError('Pocket Git operation failed: '+args[0]+': '+result.stderr.decode('utf-8','replace')[:500])
        return result.stdout.strip()

    def identity(self, repo):
        self.run(repo, 'config', 'user.name', 'Pocket Fixture')
        self.run(repo, 'config', 'user.email', 'pocket@example.invalid')
        self.run(repo, 'config', 'core.autocrlf', 'false')

    def commit(self, repo, message):
        self.run(repo, 'commit', '--allow-empty', '-m', message)


def capture(source):
    git = Git()
    head, changes = git.state(source), git.changes(source)
    if head != git.state(source) or changes['state_token'] != git.changes(source)['state_token']:
        raise ValueError('Source changed during observation; retry.')
    return head, changes


def shape(receipt):
    keys = ('changed_files', 'staged_files', 'unstaged_files', 'untracked_files', 'conflicts',
            'ahead', 'behind', 'recommendation')
    return {k: receipt[k] for k in keys}


def build_pocket(source: Path, parent: Path):
    source, parent = source.resolve(), parent.resolve()
    if parent == source or source in parent.parents or parent in source.parents:
        raise ValueError('Pocket root must be disjoint from source.')
    head, changes = capture(source)
    observed = summarize(head, changes)
    a, b = observed['ahead'], observed['behind']
    if head['head_state'] != 'attached' or a is None or b is None:
        raise ValueError('Pocket topology requires an attached branch with a known cached upstream comparison.')
    if a+b > 200 or len(changes['changes']) > 500:
        raise ValueError('Pocket exceeds bounded fixture size (200 commits or 500 changes).')
    branch = 'main'  # synthetic branch name, not production configuration
    rows = changes['changes']
    supported = {'.M','M.','MM','A.','AM','.D','D.','MD','AD','UU','??'}
    def code(row):
        return '??' if row['kind']=='untracked' else row['index_status']+row['worktree_status']
    if any(code(r) not in supported or r['kind'] not in ('ordinary','unmerged','untracked') for r in rows):
        raise ValueError('Unsupported change pattern; refusing a misleading pocket replica.')
    parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix='pocket-', dir=parent)).resolve()
    try:
        p = Pocket(root)
        local, remote, peer, state = (root / name for name in ('local', 'github.git', 'peer', 'revision-state'))
        for path in (local, remote, state): path.mkdir()
        p.run(remote,'init','--bare','--initial-branch=main','--template=')
        p.run(local,'init','--initial-branch=main','--template=')
        p.identity(local)
        for i,row in enumerate(rows):
            xy=code(row)
            if xy not in ('??','A.','AM','AD'):
                (local/f'file-{i}.txt').write_bytes(b'base\n')
        p.run(local,'add','--all');p.commit(local,'common base')
        p.run(local,'remote','add','origin',remote.as_uri())
        p.run(local,'push','-u','origin',branch)
        p.run(root,'clone','--no-local','--template=',remote.as_uri(),str(peer))
        p.identity(peer)
        for i in range(a): p.commit(local,f'local {i+1}')
        for i in range(b): p.commit(peer,f'remote {i+1}')
        if b: p.run(peer,'push','origin',branch)
        p.run(local,'fetch','--no-tags','origin')
        for i,row in enumerate(rows):
            xy=code(row); name=f'file-{i}.txt'; path=local/name
            if xy=='UU':
                oids=[p.run(local,'hash-object','-w','--stdin',input=value).decode() for value in (b'base\n',b'ours\n',b'theirs\n')]
                p.run(local,'update-index','--force-remove','--',name)
                data=''.join(f'100644 {oid} {stage}\t{name}\n' for stage,oid in enumerate(oids,1))
                p.run(local,'update-index','--index-info',input=data.encode())
                path.write_bytes(b'conflicted\n')
                continue
            if xy=='??': path.write_bytes(b'untracked\n');continue
            if xy[0] in ('M','A'):
                path.write_bytes(b'staged\n');p.run(local,'add','--',name)
            elif xy[0]=='D': p.run(local,'rm','--',name)
            if xy[1]=='M': path.write_bytes(b'unstaged\n')
            elif xy[1]=='D': path.unlink()
        actual=observe_checkout(local)
        if shape(actual)!=shape(observed):
            raise ValueError(f'Pocket observation mismatch: {shape(actual)} != {shape(observed)}')
        # Use the application transport, restricted to the actual bare pocket remote.
        target_env={'MAIN_COMPUTER_REVISION_REMOTE_TEST_ROOT':str(root),
                    'MAIN_COMPUTER_REVISION_REMOTE_TARGETS':json.dumps({'github':{'kind':'test-bare','path':str(remote)}})}
        transport=GitRemote(Targets(target_env));target=transport.targets.get('github')
        comparison=transport.compare(local,state,target,branch)
        expected='diverged' if a and b else 'ahead' if a else 'behind' if b else 'equal'
        if comparison['state'] != expected:
            raise ValueError('Pocket remote comparison mismatch.')
        try:
            plan=transport.publication(local,state,target,branch,actual['head']['head_oid'],{})
            publication={'state':'plan_accepted','outgoing_commits':len(plan['outgoing_commits'])}
        except RemoteError as exc:
            publication={'state':'plan_refused','code':exc.code}
        expected_publication = ({'state':'plan_refused','code':'NON_FAST_FORWARD'} if b else
                                {'state':'plan_accepted','outgoing_commits':a} if a else
                                {'state':'plan_refused','code':'ALREADY_PUBLISHED'})
        if publication!=expected_publication:
            raise ValueError('Pocket publication behavior mismatch: '+str(publication))
        receipt={'event':'antigit.pocket.verified','pocket_path':str(root),
                 'local':str(local),'github_replica':str(remote),'peer':str(peer),
                 'revision_state':str(state),'source_observation':shape(observed),
                 'pocket_observation':shape(actual),'remote_comparison':comparison['state'],
                 'publication':publication,'remote_basis':'cached_tracking_topology_only',
                 'production_remote_contacted':False,'production_write_requested':False,
                 'synthetic_history':True,'github_api_emulated':False}
        (root/'receipt.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
        return receipt
    except BaseException:
        shutil.rmtree(root)
        raise
