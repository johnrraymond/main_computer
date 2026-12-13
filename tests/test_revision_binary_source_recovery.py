"""Real local Git ancestry, simulated remote observations; no network writes."""
import json
import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service import binary_publication as b, official_binaries as o, origin_publication as origin
from test_native_distribution_bin03a import env, git, write, commit
from test_revision_binary_publication_bin03b import publisher, stage_commit

@pytest.fixture
def source(env, monkeypatch):
    root, _, _ = env
    git(root,'remote','add','origin',o.SOURCE_REMOTE+'.git')
    head=git(root,'rev-parse','HEAD')
    observed={'head':head,'ref':'refs/heads/main'}
    actual=origin.OriginTransport
    class Transport(actual):
        def run(self, repo, *args, **kw):
            assert args[0] not in ('push','fetch')
            if args[0]=='ls-remote':
                assert '--symref' in args and args[-1]=='HEAD'
                assert kw['target']['url']==o.SOURCE_REMOTE+'.git'
                return 0,('ref: '+observed['ref']+'\tHEAD\n'+observed['head']+'\tHEAD\n').encode()
            return super().run(repo,*args,**kw)
    monkeypatch.setattr(origin,'OriginTransport',Transport)
    return root,head,observed

def new_commit(root, path='main_computer/stable_hub.py', value=b'changed\n'):
    write(root/path,value);git(root,'add','--',path);git(root,'commit','-m','fixture change')
    return git(root,'rev-parse','HEAD')

def failure(root,*revisions):
    with pytest.raises(RevisionError) as exc:
        b.verify_source_origin(root,{'source_revisions':list(revisions)})
    return exc.value.payload()

def test_already_pushed(source):
    root,head,_=source
    assert b.verify_source_origin(root,{'source_revisions':[head]}) is None

def test_fetch_missing_remote_commit(source):
    root,head,observed=source;observed.update(head='a'*40,ref='refs/heads/release/main')
    result=failure(root,head)
    assert result['code']=='BINARY_SOURCE_FETCH_REQUIRED' and result['recovery_action']=='FETCH'
    assert "git fetch --no-tags --no-recurse-submodules origin 'refs/heads/release/main'" in result['corrective_command']
    assert result['retry_command']=='python -m tools.revision_official_binaries publisher-check'
    assert 'git push' not in result['corrective_command']

def test_exact_push_not_head_and_no_worktree_mutation(source):
    root,head,observed=source
    revision=new_commit(root);later=new_commit(root,'unrelated.txt')
    write(root/'local-only.txt',b'not committed')
    before=git(root,'status','--porcelain')
    result=failure(root,head,revision)
    assert result['code']=='BINARY_SOURCE_NOT_PUSHED' and result['recovery_action']=='PUSH'
    assert result['outgoing_commits']==[revision]
    cmd=result['corrective_command']
    assert f"origin '{revision}:refs/heads/main'" in cmd and later not in cmd
    assert head in cmd and 'ls-remote --symref' in cmd
    assert '--force' not in cmd and 'git add' not in cmd and 'git commit' not in cmd
    assert git(root,'rev-parse','HEAD')==later and git(root,'status','--porcelain')==before

def test_multiple_required_linear_commits(source):
    root,head,_=source
    one=new_commit(root);two=new_commit(root,value=b'# changed again\n')
    result=failure(root,head,one,two)
    assert result['recovery_action']=='PUSH' and result['outgoing_commits']==sorted([one,two])
    assert two+':refs/heads/main' in result['corrective_command']

def test_intermediate_commit_blocked(source):
    root,head,_=source
    other=new_commit(root,'unrelated.txt');revision=new_commit(root)
    result=failure(root,head,revision)
    assert result['unrelated_commits']==[other] and result['recovery_action']=='MANUAL_REVIEW'
    assert 'corrective_command' not in result and 'retry_command' not in result

def test_mixed_commit_blocked(source):
    root,head,_=source
    write(root/'unrelated.txt',b'unrelated');write(root/'main_computer/stable_hub.py',b'changed');commit(root)
    result=failure(root,head,git(root,'rev-parse','HEAD'))
    assert result['unrelated_paths']==['unrelated.txt'] and 'corrective_command' not in result

def test_divergence_blocked(source):
    root,head,observed=source
    candidate=new_commit(root);git(root,'checkout','--detach',head)
    observed['head']=new_commit(root,value=b'remote different')
    result=failure(root,candidate)
    assert result['recovery_action']=='MANUAL_REVIEW' and 'divergent' in result['message']
    assert 'corrective_command' not in result

def test_missing_required_commit_fetch_only(source):
    root,head,_=source
    result=failure(root,head,'b'*40)
    assert result['recovery_action']=='FETCH' and 'git push' not in result['corrective_command']

def test_wrong_fetch_destination_refused(source):
    root,head,_=source
    git(root,'remote','set-url','--push','origin',o.SOURCE_REMOTE+'.git')
    git(root,'remote','set-url','origin','https://github.com/example/other.git')
    result=failure(root,head)
    assert result['code']=='BINARY_SOURCE_ROOT_REFUSED' and 'corrective_command' not in result

def test_cli_prints_copyable_commands(monkeypatch,capsys,tmp_path):
    from tools import revision_official_binaries as cli
    monkeypatch.setattr(cli,'ROOT',tmp_path)
    def blocked(self):
        raise b.SourceOriginBlocked('BINARY_SOURCE_FETCH_REQUIRED','fetch required',tmp_path,action='FETCH',command='git fetch origin main')
    monkeypatch.setattr(b.Publication,'publisher_check',blocked)
    assert cli.main(['publisher-check'])==2
    text=capsys.readouterr().out
    assert 'BIN03B_GIT_CORRECTIVE_COMMAND:\ngit fetch origin main' in text
    assert 'BIN03B_RETRY_COMMAND:\npython -m tools.revision_official_binaries publisher-check' in text

def test_publish_retry_keeps_exact_approval(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;review=stage_commit(pub,key)
    def blocked(plan):
        raise b.SourceOriginBlocked('BINARY_SOURCE_FETCH_REQUIRED','fetch required',pub.root,action='FETCH',command='git fetch origin main')
    monkeypatch.setattr(remote,'preflight',blocked)
    with pytest.raises(RevisionError) as err:pub.publish(review['approval'])
    result=err.value.payload()
    assert result['retry_command']=='python -m tools.revision_official_binaries publish --approval '+review['approval']
    assert not remote.effects and not calls
    assert json.loads((pub.home/'latest.json').read_bytes())['status']=='RECONCILIATION_REQUIRED'
