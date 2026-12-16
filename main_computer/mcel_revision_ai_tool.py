"""Headless, bounded observation of the existing Revision Control authority.

The caller binds a single operator-selected project. No model-supplied path,
Git arguments, remote request, plan approval, or filesystem mutation is admitted.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import re
import time

from main_computer.revision_service.service import Git

ACTION = 'revision.observe'


def summarize(head, changes, project=None):
    rows = changes['changes']
    counts = Counter(row['kind'] for row in rows)
    headers = changes['headers']
    # These are cached tracking-ref comparisons, never a remote probe.
    ab = re.fullmatch(r'\+(\d+) -(\d+)', headers.get('branch.ab', ''))
    ahead, behind = (int(ab[1]), int(ab[2])) if ab else (None, None)
    if counts['unmerged']:
        recommendation = 'review_conflicts'
    elif head['head_state'] == 'unborn':
        recommendation = 'review_initial_commit' if rows else 'unborn_empty'
    elif head['head_state'] == 'detached':
        recommendation = 'review_detached_head'
    elif rows:
        recommendation = 'review_preserve_changes'
    elif ahead and behind:
        recommendation = 'review_divergence'
    elif behind:
        recommendation = 'review_integration'
    elif ahead:
        recommendation = 'review_publication'
    elif ab is None:
        recommendation = 'review_tracking_configuration'
    else:
        recommendation = 'no_local_action'
    if project and project['archived']:
        recommendation = 'review_archived_project'
    # Registry state and recommendation are separate; neither is approval.
    return {'schema': 'mcel.revision.observation.v1', 'observed_at': time.time(),
            'authority': 'revision-service', 'project': project,
            'head': head, 'changed_files': len(rows),
            'staged_files': sum(r['index_status'] not in ('.', '?', '!') for r in rows),
            'unstaged_files': sum(r['worktree_status'] not in ('.', '?', '!') for r in rows),
            'untracked_files': counts['untracked'], 'conflicts': counts['unmerged'],
            'ahead': ahead, 'behind': behind, 'tracking_ref': headers.get('branch.upstream'),
            'remote_observed': False, 'atomic_snapshot': False,
            'recommendation': recommendation, 'execution_authorized': False}


def observe_checkout(root: Path):
    """Trusted local CLI caller, sharing the app's typed Git observer."""
    root = root.resolve()
    git = Git()
    probe = git.probe(root)
    if not probe.get('supported'):
        return {'schema': 'mcel.revision.observation.v1', 'authority': 'revision-service',
                'repository_kind': probe['kind'], 'recommendation': 'review_repository_boundary',
                'execution_authorized': False, 'remote_observed': False}
    return summarize(git.state(root), git.changes(root))


def observe_registered(service, project_id):
    """Same registered project and observations used by the application."""
    if not isinstance(project_id, str) or not re.fullmatch(r'[0-9a-f]{32}', project_id):
        raise ValueError('An operator-selected registered project is required.')
    status = service.observe(project_id, 'status')
    changes = service.observe(project_id, 'changes')
    project = status['project']
    if project != changes['project']:
        raise ValueError('Repository registration changed during observation; refresh.')
    head = {k: status[k] for k in ('head_oid', 'branch', 'head_state')}
    # Do not transfer local paths, file names, content, config, or credentials to AI.
    public = {k: project[k] for k in ('id', 'version', 'locked', 'archived', 'write_scope_admitted')}
    return summarize(head, changes, public)


def execute_revision_ai_tool(request, *, service, project_id, repo_root=None):
    if request != {'action': ACTION}:
        raise ValueError('revision.observe accepts no model-selected arguments.')
    from main_computer.mcel_revision_control_application import compile_revision_control
    root = Path(repo_root or Path(__file__).resolve().parents[1])
    ir = compile_revision_control(root)
    for name in ('read-context', 'load-changes'):
        matches = [i for i in ir['intents'] if i['id'] == 'intent:' + name]
        if len(matches) != 1 or matches[0]['risk'] != 'external-read':
            raise ValueError('Revision Control observation intent is not admitted.')
    return observe_registered(service, project_id)
