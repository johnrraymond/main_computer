"""Disposable workflow witnesses: one edit through the canonical transaction
service, then the actual Revision Service dispatcher and observed website state.
No user checkout, user credentials, Docker or external remote is used.
"""
import hashlib
from pathlib import Path
import uuid

from main_computer.editor_repository import resolve_editor_target
from main_computer.mcel_project_edit_transaction import (
    prepare_project_edit_transaction, apply_project_edit_transaction, SINGLE_MODIFY_SCOPE,
)
from main_computer.website_project_manifest import read_website_project_files
from test_mcel_web_studio_ws07 import websites, setup, ALPHA, BETA, call, refuse, git
from test_revision_service_website_origin import website, workspace, plan, preflight, DEST
from test_revision_service_revctrl02b2 import start, wait

ROOT = Path(__file__).resolve().parents[1]


def observe(s, root, name):
    revision = read_website_project_files(root, name)['revision']
    return call(s, 'GET', 'website-observation', {'site': name, 'revision': revision})


def edit(root, target, output, text):
    editor, relative = resolve_editor_target(root, target)
    old = target.read_bytes()
    report = prepare_project_edit_transaction(
        repo_root=editor.path, project_root='.',
        changes=[{'operation': 'modify', 'path': relative,
                  'expected_before_sha256': hashlib.sha256(old).hexdigest(),
                  'replacement_text': text}], output_dir=output,
        project_manifest_scope=SINGLE_MODIFY_SCOPE, patch_tool=ROOT/'new_patch.py',
    )
    assert target.read_bytes() == old
    receipt = apply_project_edit_transaction(repo_root=editor.path,
        transaction=Path(report['report_path']), reviewed=True)
    assert target.read_bytes() == text.encode()
    assert receipt['files'][0]['path'] == relative
    return editor, relative


def preserve(s, project, site, relative):
    scope = {'site': site}
    payload = {'kind': 'preserve_selected_work', 'project_id': project['id'],
               'expected_version': project['version'], 'paths': [relative],
               'source': 'worktree', 'message': 'GLR10B6 selected edit'}
    pl = call(s, 'POST', 'intents', scope, payload)['plan']
    op = call(s, 'POST', 'plans/'+pl['id']+'/execute', scope,
              {'digest': pl['digest'], 'idempotency_key': uuid.uuid4().hex,
               'confirm': True})['operation']
    result = wait(s, op['id'], timeout=120)
    assert result['state'] == 'succeeded', result


def test_native_editor_to_scoped_revision(websites, tmp_path):
    s, parent, other, pid, qid = websites
    git(parent, 'add', '--', 'runtime/websites/alpha-site', 'runtime/websites/beta-site')
    git(parent, 'commit', '-m', 'complete fixture baseline')
    assert observe(s, parent, 'alpha-site')['ownership'] == 'native'
    (parent/BETA).write_bytes(b'neighbor staged\n'); git(parent, 'add', '--', BETA)
    other_head = git(other, 'rev-parse', 'HEAD')
    editor, relative = edit(parent, parent/ALPHA, tmp_path/'native-edit', 'GLR10B6 native\n')
    assert editor.path == parent and relative == ALPHA
    state = observe(s, parent, 'alpha-site')
    assert state['counts']['total'] == 1 and state['counts']['unstaged'] == 1
    scope = call(s, 'GET', 'website-scope', {'site':'alpha-site', 'revision':state['revision']})
    assert scope['project_id'] == pid
    preserve(s, s.get(pid), 'alpha-site', relative)
    assert git(parent, 'diff', '--name-only', 'HEAD^', 'HEAD').splitlines() == [ALPHA.encode()]
    assert git(parent, 'diff', '--cached', '--name-only').splitlines() == [BETA.encode()]
    assert (parent/BETA).read_bytes() == b'neighbor staged\n'
    assert git(other, 'rev-parse', 'HEAD') == other_head
    assert observe(s, parent, 'alpha-site')['change_state'] == 'clean'


def test_independent_editor_commit_publish_and_refresh(website, tmp_path):
    s, parent, site, other, p, q, remote, calls = website
    before = observe(s, parent, 'great-library')
    assert before['ownership'] == 'independent' and before['registration'] == 'locked'
    untouched = [parent/'.git/index', parent/'both.txt', other/'.git/index', other/'both.txt', site/'site.json']
    contents = [f.read_bytes() for f in untouched]
    parent_head, other_head = (git(r, 'rev-parse', 'HEAD') for r in (parent, other))
    editor, relative = edit(parent, site/'both.txt', tmp_path/'independent-edit', 'GLR10B6 independent\n')
    assert editor.path == site and relative == 'both.txt'
    state = observe(s, parent, 'great-library')
    assert state['counts']['total'] == 1 and state['counts']['unstaged'] == 1
    scope = call(s, 'GET', 'website-scope', {'site':'great-library', 'revision':state['revision']})
    assert scope['project_id'] == p['id'] and scope['path_prefix'] == ''
    refuse('WRITE_SCOPE_DENIED', lambda: preserve(s, p, 'great-library', relative))
    p = s.transition(p['id'], 'unlock', p['version'])
    preserve(s, p, 'great-library', relative)
    assert git(site, 'show', 'HEAD:both.txt') == b'GLR10B6 independent\n'
    assert observe(s, parent, 'great-library')['change_state'] == 'clean'
    old_remote = git(remote, 'rev-parse', 'HEAD')
    assert preflight(s,p)['passed'] and git(remote,'rev-parse','HEAD') == old_remote
    # Publication is repository-wide, so leave the website scope intentionally.
    pl = plan(s,p); assert pl['evidence']['target']['destination'] == DEST
    op, _ = start(s,pl); result = wait(s,op,timeout=120)
    assert result['state'] == 'succeeded' and result['receipt']['verified'], result
    assert git(remote,'rev-parse','HEAD') == git(site,'rev-parse','HEAD')
    final = observe(s,parent,'great-library')
    assert final['head_oid'] == git(site,'rev-parse','HEAD').decode().strip()
    assert final['change_state'] == 'clean' and final['registration'] == 'registered'
    assert [f.read_bytes() for f in untouched] == contents
    assert git(parent,'rev-parse','HEAD') == parent_head and git(other,'rev-parse','HEAD') == other_head
    assert calls and all(c == (site, DEST) for c in calls)
