import json
import sys
import subprocess
from pathlib import Path
import pytest
from antigit import inventory
from test_antigit_pocket import production,git
from main_computer.antigit_pull import rehearse

@pytest.fixture(autouse=True)
def git_environment(tmp_path,monkeypatch):
    for k in ('HOME','USERPROFILE','XDG_CONFIG_HOME'): monkeypatch.setenv(k,str(tmp_path))


def commit(repo,name,content):
    (repo/name).write_text(content)
    git(repo,'add','--',name);git(repo,'commit','-m',name)
    return git(repo,'rev-parse','HEAD').decode()


@pytest.mark.parametrize('command,expected', [('push','remote_changed'),('merge','history_changed'),('rebase','history_changed'),('cherry-pick','history_changed'),('reset','history_changed'),('revert','history_changed')])
def test_operations(production,tmp_path,command,expected):
    root,remote,peer=production
    base=git(root,'rev-parse','HEAD').decode()
    local=commit(root,'local','local\n')
    args=[]
    if command in ('merge','rebase','cherry-pick'):
        incoming=commit(peer,'incoming','incoming\n');git(peer,'push','origin','main');git(root,'fetch','origin')
        args=['origin/main']
    elif command=='reset': args=['--hard','HEAD~1'];(root/'local').write_text('dirty\n')
    elif command=='revert': args=['HEAD']
    before=[inventory(x) for x in production]
    r=rehearse(root,tmp_path/'pockets',command,args)
    assert r['outcome']==expected,r
    assert r['git_exit_code']==0
    assert r['github_replica'] and Path(r['github_replica']).is_dir()
    assert [inventory(x) for x in production]==before
    if command=='push': assert r['remote_refs_after']['refs/heads/main']==local and r['remote_refs_before']['refs/heads/main']==base
    if command=='reset': assert r['history_rewritten'] and r['dirty_tracked_files_changed']==['local']
    if command=='rebase': assert r['history_rewritten']
    if command=='revert': assert 'local' in r['changed_worktree_files']


def test_push_rejection_and_lease(production,tmp_path):
    root,remote,peer=production
    commit(root,'local','local\n');commit(peer,'remote','remote\n');git(peer,'push','origin','main')
    before=[inventory(x) for x in production]
    for args in ([],['--force-with-lease']):
        r=rehearse(root,tmp_path/'pockets','push',args)
        assert r['outcome']=='operation_refused' and r['remote_refs_before']==r['remote_refs_after']
    assert [inventory(x) for x in production]==before


def test_merge_conflict(production,tmp_path):
    root,remote,peer=production
    commit(root,'file','local\n');commit(peer,'file','remote\n');git(peer,'push','origin','main');git(root,'fetch','origin')
    before=[inventory(x) for x in production]
    r=rehearse(root,tmp_path/'pockets','merge',['origin/main'])
    assert r['outcome']=='conflict' and r['conflicts']==['file']
    assert [inventory(x) for x in production]==before


def test_bare_preservation(production,tmp_path):
    root,remote,peer=production
    (root/'.git/info').mkdir(exist_ok=True)
    (root/'.git/info/exclude').write_text('secret.env\n')
    (root/'secret.env').write_text('ignored secret')
    (root/'new [literal].txt').write_text('untracked')
    (root/'file').write_text('staged\n');git(root,'add','file');(root/'file').write_text('unstaged\n')
    before=[inventory(x) for x in production]
    script=Path(__file__).resolve().parents[1]/'antigit.py'
    run=subprocess.run([sys.executable,str(script),'--json'],cwd=root,capture_output=True,text=True)
    assert run.returncode==1,run.stderr
    r=json.loads(run.stdout)
    assert r['untracked_files']==[{'path':'new [literal].txt','stage_verified':True,'stash_roundtrip_verified':True,'disposition':'operator_review_add_or_stash'}]
    assert r['ignored_files']==['secret.env']
    assert [inventory(x) for x in production]==before


def test_bare_offline_clean(production,tmp_path):
    root,remote,peer=production
    git(root,'remote','remove','origin')
    before=inventory(root)
    r=rehearse(root,tmp_path/'pockets','inspect')
    assert r['recommendation']=='no_untracked_files' and inventory(root)==before


@pytest.mark.parametrize('command,args',[('push',['https://elsewhere.invalid/a/b']),('merge',['--strategy=evil','HEAD']),('reset',['--hard','--','file']),('rebase',['--exec=bad','HEAD']),('revert',[])])
def test_refused_options(production,tmp_path,command,args):
    root,remote,peer=production
    before=inventory(root)
    with pytest.raises(ValueError):rehearse(root,tmp_path/'pockets',command,args)
    assert inventory(root)==before


def test_force_push_replacement_is_reported(production,tmp_path):
    root,remote,peer=production
    local=commit(root,'local','local\n');incoming=commit(peer,'remote','remote\n');git(peer,'push','origin','main')
    before=[inventory(x) for x in production]
    r=rehearse(root,tmp_path/'pockets','push',['--force','origin','main'])
    assert r['remote_refs_before']['refs/heads/main']==incoming
    assert r['remote_refs_after']['refs/heads/main']==local
    assert r['remote_history_rewritten']==['refs/heads/main']
    assert [inventory(x) for x in production]==before


def test_cli_reset_options_and_no_change(production,tmp_path):
    root,remote,peer=production
    (root/'file').write_text('valuable dirty data\n')
    before=inventory(root)
    script=Path(__file__).resolve().parents[1]/'antigit.py'
    run=subprocess.run([sys.executable,str(script),'reset','--hard','HEAD','--json'],cwd=root,capture_output=True,text=True)
    assert run.returncode==1,run.stderr
    r=json.loads(run.stdout)
    assert r['outcome']=='working_state_changed' and r['dirty_tracked_files_changed']==['file']
    assert inventory(root)==before
