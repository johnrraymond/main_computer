"""CLI convenience uses existing exact-plan publication authority."""
import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service import binary_publication as b
from test_revision_binary_publication_bin03b import publisher, stage_commit
from test_native_distribution_bin03a import env, git


def inventory(pub,remote,monkeypatch):
    monkeypatch.setattr(remote,'sequence_inventory',lambda:(git(pub.repo,'rev-parse','HEAD'),remote.releases(),remote.tags()),raising=False)


def test_automatic_stage_uses_remote_and_local_sequences(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key,1);pub.pointer.unlink()
    remote.refs=[{'ref':'refs/tags/safe-4','object':{'type':'commit','sha':'a'*40}}]
    inventory(pub,remote,monkeypatch)
    assert pub.stage()['tag']=='safe-5'
    assert pub.stage()['tag']=='safe-5' and not remote.effects and not calls


def test_auto_stage_reuses_committed_current_release(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;review=stage_commit(pub,key,2)
    inventory(pub,remote,monkeypatch)
    assert pub.stage()['tag']=='safe-2' and pub.review()==review and not remote.effects


def test_auto_stage_refuses_stale_metadata_checkout(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key)
    monkeypatch.setattr(remote,'sequence_inventory',lambda:('a'*40,[],[]),raising=False)
    with pytest.raises(RevisionError) as err:pub.stage()
    assert err.value.code=='BINARY_METADATA_HISTORY_REQUIRED' and not remote.effects


def test_implicit_requires_preflight_and_survives_process_restart(publisher):
    pub,remote,key,calls,_=publisher;review=stage_commit(pub,key)
    with pytest.raises(RevisionError) as err:pub.publish()
    assert err.value.code=='BINARY_PUBLICATION_APPROVAL_REQUIRED' and not remote.effects
    assert pub.publisher_check()['approval']==review['approval']
    fresh=b.Publication(pub.root,policy=pub.policy,remote=remote)
    assert fresh.publish()['status']=='PUBLISHED_SCOPED_TESTING_ONLY'
    before=list(remote.effects);fresh.publish();assert remote.effects==before


def test_saved_approval_stale_commit_refused(publisher):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key);pub.publisher_check()
    git(pub.repo,'commit','--allow-empty','-m','changed metadata HEAD')
    with pytest.raises(RevisionError) as err:pub.publish()
    assert err.value.code=='BINARY_PUBLICATION_STALE' and not remote.effects


def test_failed_preflight_invalidates_saved_receipt(publisher):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key);pub.publisher_check()
    remote.preflight_error='FIXTURE_REFUSAL'
    with pytest.raises(RevisionError):pub.publisher_check()
    assert not pub.approval_receipt.exists()
    remote.preflight_error=None
    with pytest.raises(RevisionError):pub.publish()
    assert not remote.effects


def test_conflicting_remote_release_does_not_save_preflight(publisher):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key)
    remote.refs=[{'ref':'refs/tags/safe-1','object':{'type':'commit','sha':'a'*40}}]
    with pytest.raises(RevisionError):pub.publisher_check()
    assert not pub.approval_receipt.exists() and not remote.effects


def test_implicit_retry_keeps_same_plan_without_hash(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key);pub.publisher_check()
    def blocked(plan):raise b.SourceOriginBlocked('BINARY_SOURCE_FETCH_REQUIRED','fetch required',pub.root,action='FETCH',command='git fetch origin main')
    monkeypatch.setattr(remote,'preflight',blocked)
    with pytest.raises(RevisionError) as err:pub.publish()
    assert err.value.payload()['retry_command']=='python -m tools.revision_official_binaries publish' and not remote.effects


def test_interrupted_implicit_publish_resumes(publisher):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key);pub.publisher_check()
    remote.fail_after='upload:stable-hub-linux-x86_64'
    with pytest.raises(RevisionError):pub.publish()
    assert pub.publish()['status']=='PUBLISHED_SCOPED_TESTING_ONLY'
    assert len(remote.effects)==8 and len(set(remote.effects))==8


def test_cli_without_sequence_or_digest(publisher,monkeypatch,capsys):
    from tools import revision_official_binaries as cli
    pub,remote,key,calls,_=publisher;stage_commit(pub,key)
    inventory(pub,remote,monkeypatch)
    monkeypatch.setattr(cli,'ROOT',pub.root)
    monkeypatch.setattr(b,'GitHubPublisher',lambda root:remote)
    assert cli.main(['stage-prepared','--admit-scoped-testing'])==0
    assert 'safe-1' in capsys.readouterr().out
    assert cli.main(['publisher-check'])==0
    assert 'PUBLISHER_PREFLIGHT_PASS' in capsys.readouterr().out
    assert cli.main(['publish'])==0
    assert 'PUBLISHED_SCOPED_TESTING_ONLY' in capsys.readouterr().out


def test_auto_stage_refuses_higher_sequence_for_same_preparation(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key,2)
    remote.refs=[{'ref':'refs/tags/safe-3','object':{'type':'commit','sha':'a'*40}}]
    inventory(pub,remote,monkeypatch)
    with pytest.raises(RevisionError) as err:pub.stage()
    assert err.value.code=='BINARY_PUBLICATION_ROLLBACK' and not remote.effects


def test_auto_sequence_pending_different_preparation(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key,2)
    inventory(pub,remote,monkeypatch)
    with pytest.raises(RevisionError) as err:pub.next_sequence('a'*64)
    assert err.value.code=='BINARY_PUBLICATION_PENDING' and not remote.effects


def test_corrupt_saved_approval_refused(publisher):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key);pub.publisher_check()
    pub.approval_receipt.write_bytes(b'{bad')
    with pytest.raises(RevisionError) as err:pub.publish()
    assert err.value.code=='BINARY_PUBLICATION_APPROVAL_REQUIRED' and not remote.effects


def test_created_draft_id_recovers_when_listing_lags(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key);pub.publisher_check()
    original=remote.releases
    monkeypatch.setattr(remote,'releases',lambda:[r for r in original() if not r['draft']])
    assert pub.publish()['status']=='PUBLISHED_SCOPED_TESTING_ONLY'
    assert sum(x[0]=='create' for x in remote.effects)==1


def test_old_unconfirmed_creation_blocks_duplicate_until_visible(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key);pub.publisher_check()
    remote.fail_after='create'
    with pytest.raises(RevisionError):pub.publish()
    original=remote.releases;monkeypatch.setattr(remote,'releases',lambda:[])
    before=list(remote.effects)
    for _ in range(2):
        with pytest.raises(RevisionError) as err:pub.publish()
        assert err.value.code=='BINARY_PUBLICATION_DRAFT_UNRESOLVED'
    with pytest.raises(RevisionError) as err:pub.publisher_check()
    assert err.value.code=='BINARY_PUBLICATION_DRAFT_UNRESOLVED' and remote.effects==before
    monkeypatch.setattr(remote,'releases',original)
    check=pub.publisher_check();assert check['remote_release']=='DRAFT' and check['tag_reserved'] and check['assets_present']==0
    assert pub.publish()['status']=='PUBLISHED_SCOPED_TESTING_ONLY'
    assert sum(x[0]=='create' for x in remote.effects)==1


def test_draft_marker_under_wrong_tag_refused(publisher):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key);pub.publisher_check()
    remote.fail_after='create'
    with pytest.raises(RevisionError):pub.publish()
    remote.rows[0]['tag_name']='untagged-fixture'
    before=list(remote.effects)
    with pytest.raises(RevisionError) as err:pub.publisher_check()
    assert err.value.code=='BINARY_PUBLICATION_REMOTE_CONFLICT' and remote.effects==before


def test_created_release_id_conflict_refused(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key);pub.publisher_check()
    original=remote.create
    def create(*args):return {**original(*args),'id':999}
    monkeypatch.setattr(remote,'create',create)
    with pytest.raises(RevisionError) as err:pub.publish()
    assert err.value.code=='BINARY_PUBLICATION_REMOTE_CONFLICT'
    assert [x[0] for x in remote.effects]==['claim','create']
