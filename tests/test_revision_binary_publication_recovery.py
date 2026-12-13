"""Publication recovery advice is executable, conditional and non-mutating."""
import json
import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service import binary_publication as b
from test_revision_binary_publication_bin03b import publisher, stage_commit
from test_native_distribution_bin03a import env, git


def commands(exc):
    return [c for option in exc.payload()['next_actions'] for c in option['commands']]


def remote_inventory(pub, remote, monkeypatch):
    monkeypatch.setattr(remote,'sequence_inventory',lambda:(git(pub.repo,'rev-parse','HEAD'),remote.releases(),remote.tags()),raising=False)


def obsolete(pub):
    pointer=json.loads(pub.pointer.read_bytes())
    pointer['schema']='mc.revision.binary-publication.v2'
    pub.pointer.write_text(json.dumps(pointer),encoding='utf-8')


def test_obsolete_pointer_gives_choices_then_restage(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key,2)
    pub.publisher_check();pub.publish();obsolete(pub)
    previous=list(remote.effects)
    original=(pub.repo/'releases/safe-2/manifest.json').read_bytes()
    with monkeypatch.context() as ctx:
        ctx.setattr(b.o,'UNIMPLEMENTED',('slh',))
        with pytest.raises(RevisionError) as err:pub.publish()
    assert err.value.code=='BINARY_PUBLICATION_POINTER_REFUSED'
    assert {b.PREP_CLI+'inventory',b.PREP_CLI+'verify',b.PREP_CLI+'prepare --no-build',b.PREP_CLI+'prepare',b.STAGE_COMMAND}<=set(commands(err.value))
    assert err.value.payload()['missing_native_targets']==['slh']
    remote_inventory(pub,remote,monkeypatch)
    assert pub.stage()['tag']=='safe-3'
    assert (pub.repo/'releases/safe-2/manifest.json').read_bytes()==original
    assert remote.effects==previous and not calls


def test_obsolete_unpublished_pointer_cannot_be_replaced(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key,2);obsolete(pub)
    raw=pub.pointer.read_bytes();remote_inventory(pub,remote,monkeypatch)
    with pytest.raises(RevisionError) as err:pub.stage()
    assert err.value.code=='BINARY_PUBLICATION_PENDING'
    assert b.STAGE_COMMAND not in commands(err.value)
    assert pub.pointer.read_bytes()==raw and not remote.effects and not calls


def test_obsolete_draft_cannot_be_replaced(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key,2)
    pub.publisher_check();remote.fail_after='create'
    with pytest.raises(RevisionError):pub.publish()
    obsolete(pub);raw=pub.pointer.read_bytes();before=list(remote.effects)
    remote_inventory(pub,remote,monkeypatch)
    with pytest.raises(RevisionError) as err:pub.stage()
    assert err.value.code=='BINARY_PUBLICATION_PENDING'
    assert pub.pointer.read_bytes()==raw and remote.effects==before and not calls


@pytest.mark.parametrize('raw',[b'{bad',b'{}',b'null'])
def test_corrupt_pointer_only_read_only_recovery(publisher,monkeypatch,raw):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key,2)
    pub.pointer.write_bytes(raw);remote_inventory(pub,remote,monkeypatch)
    for fn in (pub.publisher_check,pub.stage):
        with pytest.raises(RevisionError) as err:fn()
        assert err.value.code=='BINARY_PUBLICATION_POINTER_REFUSED'
        assert set(commands(err.value))=={b.PREP_CLI+'inventory',b.PUB_CLI+'status'}
    assert pub.pointer.read_bytes()==raw and not calls and not remote.effects


def test_future_schema_not_superseded(publisher,monkeypatch):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key,2)
    pub.publisher_check();pub.publish()
    marker=json.loads(pub.pointer.read_bytes());marker['schema']='mc.revision.binary-publication.v999';pub.pointer.write_text(json.dumps(marker))
    raw=pub.pointer.read_bytes();before=list(remote.effects);remote_inventory(pub,remote,monkeypatch)
    with pytest.raises(RevisionError) as err:pub.stage()
    assert err.value.code=='BINARY_PUBLICATION_POINTER_REFUSED'
    assert pub.pointer.read_bytes()==raw and remote.effects==before


def test_missing_pointer_and_missing_preparation(publisher):
    pub,remote,key,calls,_=publisher
    with pytest.raises(RevisionError) as err:pub.publish()
    assert err.value.code=='BINARY_PUBLICATION_NOT_STAGED' and b.STAGE_COMMAND in commands(err.value)
    (pub.repo/'prepared.json').unlink()
    with pytest.raises(RevisionError) as err:pub.stage(1)
    assert err.value.code=='PREPARATION_NOT_READY' and b.PREP_CLI+'prepare --no-build' in commands(err.value)
    assert not remote.effects and not calls


def test_approval_recovery_has_no_manual_digest(publisher):
    pub,remote,key,calls,_=publisher;stage_commit(pub,key)
    with pytest.raises(RevisionError) as err:pub.publish()
    assert commands(err.value)==[b.PUB_CLI+'publisher-check',b.PUB_CLI+'publish']
    assert not remote.effects


def test_metadata_recovery_uses_existing_stage(publisher):
    pub,remote,key,calls,_=publisher;pub.stage(1)
    with pytest.raises(RevisionError) as err:pub.publisher_check()
    assert err.value.code=='BINARY_METADATA_NOT_COMMITTED' and commands(err.value)==[b.STAGE_COMMAND]
    assert not remote.effects


def test_cli_prints_copyable_recovery_choices(publisher,monkeypatch,capsys):
    from tools import revision_official_binaries as cli
    pub,remote,key,calls,_=publisher;stage_commit(pub,key,2);obsolete(pub)
    monkeypatch.setattr(cli,'ROOT',pub.root)
    capsys.readouterr()
    assert cli.main(['publish'])==2
    output=capsys.readouterr().out
    assert 'BINARY_PUBLICATION_POINTER_REFUSED' in output
    assert 'BIN03B_RECOVERY_OPTIONS' in output
    assert b.PREP_CLI+'prepare --no-build' in output.splitlines()
    assert b.PREP_CLI+'prepare' in output.splitlines()
    assert b.STAGE_COMMAND in output.splitlines()
    assert not remote.effects and not calls
