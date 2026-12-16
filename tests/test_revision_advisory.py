"""Synthetic pockets are witnesses, not production-time execution strategy."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from main_computer.revision_service.advisory import advise,content_relation
from main_computer.revision_service.advisory_cli import main
from main_computer.viewport_routes_revision_service import dispatch,ROOT
from test_revision_service_revctrl02b1 import setup,git,commit_fixture,enroll


def inventory(root):
    return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file()}


def commit(root,data,message='edit'):
    (root/'old.txt').write_bytes(data);git(root,'add','old.txt');git(root,'commit','-m',message)
    return git(root,'rev-parse','HEAD').strip().decode()


def upstream(root,oid):
    git(root,'config','remote.origin.url','https://example.invalid/repo.git')
    git(root,'config','remote.origin.fetch','+refs/heads/*:refs/remotes/origin/*')
    git(root,'update-ref','refs/remotes/origin/main',oid)
    git(root,'branch','--set-upstream-to=origin/main','main')


@pytest.mark.parametrize('kind,expected', [('compatible','disjoint_text_edits_candidate'),('conflicting','competing_edits'),('identical','identical')])
def test_incoming_analysis_matches_native_merge_witness(setup,kind,expected):
    s,a,b=setup;commit_fixture(a);base=commit(a,b'a\nb\nc\nd\ne\n')
    git(a,'checkout','-b','incoming');incoming=commit(a,b'A\nb\nc\nd\ne\n')
    git(a,'checkout','main');local=commit(a,{'compatible':b'a\nb\nc\nd\nE\n','conflicting':b'X\nb\nc\nd\ne\n','identical':b'A\nb\nc\nd\ne\n'}[kind],message='local edit');upstream(a,incoming)
    pid=enroll(s,a)['id'];before=inventory(a)
    r=advise(a,intent='incorporate_incoming',git=s.git)
    assert r['incoming']['relationship']=='diverged'
    assert r['incoming']['overlaps']==[{'path':'old.txt','path_hex':b'old.txt'.hex(),'finding':expected}]
    assert r['incoming']['remote_freshness']=='cached_only_not_contacted'
    status,response=dispatch(s,'GET',ROOT+f'/repositories/{pid}/incoming-advice','',None)
    assert status==200 and response['incoming']==r['incoming'] and response['actions']==r['actions']
    assert inventory(a)==before and not r['pocket_created']
    # Native witness only in this synthetic fixture, after read-only evidence.
    native=subprocess.run(['git','-C',str(a),'merge','--no-commit','--no-ff',incoming],capture_output=True)
    assert (native.returncode!=0)==(kind=='conflicting')


def test_worktree_and_editor_metadata_bare_review(setup,tmp_path,capsys):
    s,a,b=setup;commit_fixture(a);peer=tmp_path/'linked'
    git(a,'worktree','add','-b','linked',str(peer));git(a,'config','branch.main.vscode-merge-base','origin/main')
    (a/'new [literal].txt').write_text('unfinished');(a/'ignored.txt').write_text('private');(a/'both.txt').write_text('changed')
    before=inventory(a),inventory(peer);pid=enroll(s,a)['id']
    r=advise(a);assert [x['path'] for x in r['untracked']]==['new [literal].txt']
    assert r['unstaged']==['both.txt'];assert 'review_untracked_for_preservation' in r['actions']
    assert main(['--source',str(a),'--json'],'inspect')==1
    assert json.loads(capsys.readouterr().out)==r
    status,response=dispatch(s,'GET',ROOT+f'/repositories/{pid}/advice','',None)
    assert status==200 and response['untracked']==r['untracked']
    assert (inventory(a),inventory(peer))==before


def test_fast_forward_dirty_untracked_collision(setup):
    s,a,b=setup;commit_fixture(a);git(a,'checkout','-b','incoming')
    (a/'new.txt').write_bytes(b'upstream');git(a,'add','new.txt');git(a,'commit','-m','new');incoming=git(a,'rev-parse','HEAD').strip().decode()
    git(a,'checkout','main');upstream(a,incoming);(a/'new.txt').write_bytes(b'local');before=inventory(a)
    r=advise(a,intent='incorporate_incoming');assert r['incoming']['relationship']=='behind';assert r['incoming']['working_collision_candidates']==['new.txt'];assert r['incoming']['recommendation']=='preserve_local_work_before_integration';assert inventory(a)==before


def test_bounded_alignment():
    assert content_relation(b'a\na\nb\n',b'A\na\nb\n',b'a\na\nB\n')=='unqualified_alignment'
    assert content_relation(b'a\nb\nc\n',b'A\nb\nc\n',b'a\nB\nc\n')=='overlapping_or_adjacent_edits'
    assert content_relation(b'a\0',b'b\0',b'c\0')=='unqualified_binary'


def test_unborn_and_no_remote(setup):
    s,a,b=setup;git(a,'init','--template=','--initial-branch=main');(a/'new').write_bytes(b'work');before=inventory(a)
    r=advise(a);assert r['head']['head_state']=='unborn' and r['untracked'][0]['path']=='new'
    assert advise(a,intent='incorporate_incoming')['incoming']['relationship']=='unknown';assert inventory(a)==before
