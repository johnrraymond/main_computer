from pathlib import Path
import pytest
from test_antigit_pocket import production, git
from antigit import inventory
from main_computer.antigit_pull import rehearse_pull

@pytest.mark.parametrize('scenario,expected', [('ff','fast_forward'),('conflict','conflict'),('merge','merge_commit'),('dirty','pull_refused'),('ffonly','pull_refused'),('rebase','history_changed'),('equal','no_head_change')])
def test_actual_pull_rehearsal(production,tmp_path,scenario,expected,monkeypatch):
    # Isolate global Git policy for the fixture; production tracking is stale.
    monkeypatch.setenv('HOME',str(tmp_path)); monkeypatch.setenv('USERPROFILE',str(tmp_path)); monkeypatch.setenv('XDG_CONFIG_HOME',str(tmp_path))
    root,remote,peer=production
    if scenario in ('conflict','merge','ffonly','rebase'):
        path=root/('file' if scenario=='conflict' else 'local-file')
        path.write_text('local\n');git(root,'add','.');git(root,'commit','-m','local')
        git(root,'config','pull.rebase','true' if scenario=='rebase' else 'false')
    if scenario=='ffonly': git(root,'config','pull.ff','only')
    if scenario=='dirty': (root/'file').write_text('uncommitted\n')
    if scenario!='equal':
        (peer/'file').write_text('remote\n');git(peer,'add','.');git(peer,'commit','-m','remote');git(peer,'push','origin','main')
    before=[inventory(x) for x in production]
    r=rehearse_pull(root,tmp_path/'pockets')
    assert r['outcome']==expected, r
    assert r['remote_oid']==git(remote,'rev-parse','main').decode()
    assert git(Path(r['github_replica']),'rev-parse','main').decode()==r['remote_oid']
    assert git(Path(r['local']),'remote','get-url','origin').decode()==Path(r['github_replica']).as_uri()
    assert [inventory(x) for x in production]==before
    if scenario=='conflict': assert r['conflicts']==['file']
    if scenario=='dirty': assert 'overwritten' in r['git_output']
    if scenario=='ff': assert (Path(r['local'])/'file').read_text()=='remote\n'


def test_refuse_external_filter(production,tmp_path):
    root,remote,peer=production
    git(root,'config','filter.external.clean','nonexistent')
    before=inventory(root)
    with pytest.raises(ValueError,match='Unsupported effective configuration'):
        rehearse_pull(root,tmp_path/'pockets')
    assert inventory(root)==before


def test_ignored_overwrite_warns(production,tmp_path,monkeypatch):
    monkeypatch.setenv('HOME',str(tmp_path)); monkeypatch.setenv('USERPROFILE',str(tmp_path)); monkeypatch.setenv('XDG_CONFIG_HOME',str(tmp_path))
    root,remote,peer=production
    (root/'.git/info').mkdir(exist_ok=True)
    (root/'.git/info/exclude').write_text('ignored.txt\n')
    (root/'ignored.txt').write_text('irreplaceable local data\n')
    (peer/'ignored.txt').write_text('incoming\n');git(peer,'add','.');git(peer,'commit','-m','incoming');git(peer,'push','origin','main')
    before=[inventory(x) for x in production]
    r=rehearse_pull(root,tmp_path/'pockets')
    assert r['outcome']=='fast_forward'
    assert r['untracked_or_ignored_overwrites']==['ignored.txt']
    assert r['recommendation']=='review_before_real_pull'
    assert [inventory(x) for x in production]==before
