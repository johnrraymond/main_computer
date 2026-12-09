"""Primary worktree admission: real linked checkout and actual disposable push."""
import pytest
from main_computer.revision_remote import RemoteError, safe_root
from test_revision_control_main02b import bare, change, intent, unlock, payload, git, start, wait
from test_revision_control_main02a import checkout


def test_primary_with_linked_worktree_publication(bare, tmp_path):
    s,root,p,remote=bare
    linked=tmp_path/'linked'
    git(root,'worktree','add','-b','linked-fixture',str(linked))
    # Another worktree may contain committed and uncommitted work. Neither
    # should be published or changed by publication of the primary HEAD.
    change(linked,'linked-only commit\n')
    (linked/'both.txt').write_text('uncommitted linked work\n')
    change(root,'primary-only commit\n')
    p=unlock(s,p); body=payload(s,p)
    def snapshot():
        return (git(root,'show-ref'), (root/'.git/config').read_bytes(),
                (root/'.git/index').read_bytes(), git(linked,'rev-parse','HEAD'),
                (linked/'both.txt').read_bytes(), (linked/'.git').read_bytes(),
                {f.relative_to(root/'.git/worktrees').as_posix(): f.read_bytes()
                 for f in (root/'.git/worktrees').rglob('*') if f.is_file()})
    before=snapshot()
    assert safe_root(root)==root.resolve()
    with pytest.raises(RemoteError) as e: safe_root(linked)
    assert e.value.code=='REPOSITORY_NOT_PROVEN'
    plan=intent(s,p,body)
    assert plan['evidence']['content_inspection']=='not_performed_by_revision_control'
    assert plan['evidence']['outgoing_commits']==[body['revision']]
    assert snapshot()==before
    op,_=start(s,plan); result=wait(s,op,timeout=120)
    assert result['state']=='succeeded',result
    assert result['receipt']['verified'] and result['receipt']['new_oid']==body['revision']
    assert git(remote,'rev-parse','refs/heads/main').decode().strip()==body['revision']
    assert snapshot()==before


@pytest.mark.parametrize('entry,reason',[
    ('commondir','Separate common Git directory'),
    ('objects/info/alternates','Alternate Git object store'),
    ('shallow','Shallow Git history'),
])
def test_other_metadata_refusals_preserved(checkout,entry,reason):
    s,root,p=checkout
    marker=root/'.git'/entry
    marker.parent.mkdir(parents=True,exist_ok=True); marker.write_text('fixture\n')
    with pytest.raises(RemoteError) as e: safe_root(root)
    assert e.value.code=='UNSUPPORTED_REPOSITORY' and reason in str(e.value)


def test_indirect_worktree_metadata_refused(checkout,tmp_path):
    s,root,p=checkout
    worktrees=root/'.git/worktrees';worktrees.mkdir()
    target=tmp_path/'outside';target.mkdir()
    try: (worktrees/'indirect').symlink_to(target,target_is_directory=True)
    except (OSError,NotImplementedError): pytest.skip('Symlink creation unavailable')
    with pytest.raises(RemoteError) as e: safe_root(root)
    assert e.value.code=='INDIRECT_METADATA'


def test_runner_metadata_diagnostics_are_bounded():
    from tools.revision_main02b_live_acceptance import Refused
    reason='Shallow Git history is not supported for remote operations.'
    assert reason in str(Refused('UNSUPPORTED_REPOSITORY',422,reason))
    assert 'private fixture text' not in str(Refused('UNSUPPORTED_REPOSITORY',422,'private fixture text'))
    assert reason not in str(Refused('GIT_REMOTE_REFUSED',409,reason))
