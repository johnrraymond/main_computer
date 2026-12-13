from pathlib import Path
import json
import os
import subprocess
import sys

import pytest

from antigit import inventory
from main_computer.antigit_pocket import build_pocket
from main_computer.revision_remote import GitRemote, Targets, RemoteError
from main_computer.revision_service import RevisionService

ROOT = Path(__file__).resolve().parents[1]


def git(root,*args):
    env={k:v for k,v in os.environ.items() if not k.upper().startswith('GIT_')}
    env.update(GIT_CONFIG_GLOBAL=os.devnull,GIT_CONFIG_NOSYSTEM='1',GIT_ALLOW_PROTOCOL='file')
    return subprocess.check_output(['git','-c','core.hooksPath='+os.devnull,'-c','commit.gpgSign=false','-C',str(root),*args],env=env,stderr=subprocess.PIPE).strip()


def identity(root):
    git(root,'config','user.name','Production Fixture');git(root,'config','user.email','fixture@example.invalid')


@pytest.fixture
def production(tmp_path):
    root=tmp_path/'production';root.mkdir();remote=tmp_path/'production-remote.git';remote.mkdir();peer=tmp_path/'production-peer'
    git(remote,'init','--bare','--initial-branch=main','--template=')
    git(root,'init','--initial-branch=main','--template=');identity(root)
    (root/'file').write_text('base\n');git(root,'add','.');git(root,'commit','-m','base')
    git(root,'remote','add','origin',remote.as_uri());git(root,'push','-u','origin','main')
    git(tmp_path,'clone','--no-local',remote.as_uri(),str(peer));identity(peer)
    return root,remote,peer


@pytest.mark.parametrize('a,b,dirty',[(0,0,False),(2,0,True),(0,2,False),(1,1,True)])
def test_pocket_full_remote_topology(production,tmp_path,a,b,dirty):
    root,remote,peer=production
    for i in range(a):git(root,'commit','--allow-empty','-m',f'local {i}')
    for i in range(b):git(peer,'commit','--allow-empty','-m',f'remote {i}')
    if b:git(peer,'push','origin','main');git(root,'fetch','origin')
    if dirty:
        (root/'file').write_text('staged\n');git(root,'add','file');(root/'file').write_text('unstaged\n');(root/'new').write_text('untracked')
    before=[inventory(x) for x in production]
    receipt=build_pocket(root,tmp_path/'pockets')
    pocket=Path(receipt['pocket_path']);local=Path(receipt['local']);replica=Path(receipt['github_replica']);state=Path(receipt['revision_state']);other=Path(receipt['peer'])
    assert all(pocket in p.parents for p in (local,replica,state,other))
    assert git(replica,'rev-parse','--is-bare-repository')==b'true'
    assert git(local,'remote','get-url','origin').decode()==replica.as_uri()
    assert git(other,'remote','get-url','origin').decode()==replica.as_uri()
    assert receipt['source_observation']==receipt['pocket_observation']
    assert receipt['remote_comparison']==('diverged' if a and b else 'ahead' if a else 'behind' if b else 'equal')
    # Actually exercise the existing Revision Control publication transport on the replica.
    t=GitRemote(Targets({'MAIN_COMPUTER_REVISION_REMOTE_TEST_ROOT':str(pocket),'MAIN_COMPUTER_REVISION_REMOTE_TARGETS':json.dumps({'github':{'kind':'test-bare','path':str(replica)}})}));target=t.targets.get('github')
    head=git(local,'rev-parse','HEAD').decode()
    if a and not b:
        index=(local/'.git/index').read_bytes()
        plan=t.publication(local,state,target,'main',head,{})
        with t.scratch(local,state) as (scratch,fmt):
            subprocess.run(t.push_args(scratch,plan),env=t.env(target),check=True,capture_output=True,timeout=30)
        assert git(replica,'rev-parse','main').decode()==head
        assert t.compare(local,state,target,'main')['state']=='equal'
        assert (local/'.git/index').read_bytes()==index
    elif b:
        with pytest.raises(RemoteError) as err:t.publication(local,state,target,'main',head,{})
        assert err.value.code=='NON_FAST_FORWARD'
    # A third party can advance the GitHub replica independently.
    git(other,'fetch','origin');git(other,'reset','--hard','origin/main');git(other,'commit','--allow-empty','-m','new remote state');git(other,'push','origin','main')
    assert t.compare(local,state,target,'main')['state']=='fetch_required'
    assert [inventory(x) for x in production]==before


def test_cli_read_only_registry_and_pocket(production,tmp_path):
    root,remote,peer=production
    state=root/'runtime'/'revision-service';service=RevisionService(state,[root],checkout_root=root);service.ensure_main_project()
    before=[inventory(x) for x in production]
    result=subprocess.run([sys.executable,str(ROOT/'antigit.py'),'status',str(root),'--revision-state-root',str(state),'--json'],check=True,capture_output=True,text=True)
    assert json.loads(result.stdout)['project']['locked']
    result=subprocess.run([sys.executable,str(ROOT/'antigit.py'),'pocket',str(root),'--pocket-root',str(tmp_path/'pockets'),'--json'],check=True,capture_output=True,text=True)
    assert json.loads(result.stdout)['event']=='antigit.pocket.verified'
    assert [inventory(x) for x in production]==before
    with pytest.raises(ValueError,match='disjoint'):build_pocket(root,root/'pockets')


def test_conflict_replica_and_unknown_upstream(production,tmp_path):
    root,remote,peer=production
    (root/'file').write_text('local\n');git(root,'add','file');git(root,'commit','-m','local')
    (peer/'file').write_text('remote\n');git(peer,'add','file');git(peer,'commit','-m','remote');git(peer,'push','origin','main');git(root,'fetch','origin')
    result=subprocess.run(['git','-C',str(root),'-c','core.hooksPath='+os.devnull,'merge','origin/main'],capture_output=True)
    assert result.returncode!=0
    before=[inventory(x) for x in production]
    receipt=build_pocket(root,tmp_path/'pockets')
    assert receipt['source_observation']['conflicts']==1
    assert receipt['pocket_observation']['recommendation']=='review_conflicts'
    assert [inventory(x) for x in production]==before
    git(root,'merge','--abort');git(root,'branch','--unset-upstream')
    before=[inventory(x) for x in production]
    with pytest.raises(ValueError,match='known cached upstream'):build_pocket(root,tmp_path/'pockets')
    assert [inventory(x) for x in production]==before
