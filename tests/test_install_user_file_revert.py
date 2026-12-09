"""Exercise the actual production upgrade/revert staging paths with a test-only format."""
import json
from dataclasses import replace
from pathlib import Path
import pytest
from main_computer.bootstrap import user_file_lifecycle as F, upgrade as U, software_rollback as S
from test_install_software_rollback import setup, update_contract, put, N
from test_managed_install_upgrade import fixture as upgrade_fixture


def encoded(rev, text):
    return json.dumps({'revision':rev,'text':text},sort_keys=True).encode()


def inspect(raw):
    obj=json.loads(raw)
    if set(obj)!={'revision','text'} or type(obj['revision']) is not int or not isinstance(obj['text'],str):
        raise ValueError('invalid test document')
    return obj['revision']


@pytest.fixture
def owner(monkeypatch):
    o=F.Owner('test-document','.testdoc',2,(1,2),(1,2,3),inspect,
              lambda raw, target:encoded(target,json.loads(raw)['text']),lambda raw:json.loads(raw)['text'])
    monkeypatch.setattr(F,'OWNERS',(o,))
    return o


def bind(tree, o, revision, readable):
    decl={'schema':F.SCHEMA,'owners':{o.name:{'suffix':o.suffix,'write_revision':revision,'readable':list(readable),'prefixes':list(o.prefixes)}}}
    update_contract(tree,F.CONTRACT,json.dumps(decl).encode())


def prepare(setup,owner):
    root,old,journal,meta,life=setup
    bind(old,owner,1,(1,));bind(root,owner,2,(1,2))
    oldfile=put(old,'documents/story.testdoc',encoded(1,'original'))
    put(root,'documents/story.testdoc',encoded(2,'new work'))
    put(root,'documents/new.testdoc',encoded(2,'created after upgrade'))
    put(root,'documents/compatible.testdoc',encoded(1,'compatible update'))
    put(old,'documents/deleted.testdoc',encoded(1,'deleted later'))
    rec=U.read_json(journal);rec['carried_files']={'documents/story.testdoc':U.sha(oldfile)};U.atomic_json(journal,rec)
    # Package source contains only actual package bytes; use the production
    # Upgrade.prepare path for the following re-upgrade.
    payload=root.parent.parent.parent/'payload'
    for rel in U.old_inventory(root): put(payload,rel,(root/rel).read_bytes())
    return root,old,journal,meta,life,payload


def test_installer_migrates_user_file_and_retains_original(tmp_path,owner):
    source,root=upgrade_fixture(tmp_path)
    U.atomic_json(source/F.CONTRACT,F.declaration())
    U.atomic_json(source/S.BUILD,{'schema':'mc.post-install-manifest.v1','build_id':'2'*32,'files':{rel:U.sha(p) for rel,p in U.files(source) if rel not in (S.BUILD,*U.MUTABLE_DEFAULTS)}})
    put(root,'documents/migrate.testdoc',encoded(1,'original text'))
    tx=U.Upgrade(source,root);tx.prepare();tx.complete()
    assert (root/'documents/migrate.testdoc').read_bytes()==encoded(2,'original text')
    previous=Path(tx.record['previous'])
    assert (previous/'documents/migrate.testdoc').read_bytes()==encoded(1,'original text')
    assert 'documents/migrate.testdoc' in tx.record['user_file_receipt']['changes']


@pytest.mark.parametrize('edited',[False,True])
def test_revert_and_reupgrade_preserve_incompatible_user_work(setup,owner,edited):
    root,old,journal,meta,life,payload=prepare(setup,owner)
    db=next((root/N.BASE).glob('*/'+N.DB_NAME)); digest=N.logical_digest(db)
    result=S.apply(root,life,meta)
    assert (root/'documents/story.testdoc').read_bytes()==encoded(1,'original')
    assert not (root/'documents/new.testdoc').exists()
    assert (root/'documents/compatible.testdoc').read_bytes()==encoded(1,'compatible update')
    assert not (root/'documents/deleted.testdoc').exists()
    assert len(result['deferred_user_files'])==2 and len(F.pending(root,root))==2
    displaced=Path(result['displaced'])
    assert (displaced/'documents/story.testdoc').read_bytes()==encoded(2,'new work')
    if edited: put(root,'documents/story.testdoc',encoded(1,'edited while reverted'))
    tx=U.Upgrade(payload,root);tx.prepare();tx.complete()
    assert (root/'documents/new.testdoc').read_bytes()==encoded(2,'created after upgrade')
    if edited:
        assert (root/'documents/story.testdoc').read_bytes()==encoded(2,'edited while reverted')
        assert [p.read_bytes() for p in (root/'documents').glob('story.recovered-*.testdoc')]==[encoded(2,'new work')]
    else:
        assert (root/'documents/story.testdoc').read_bytes()==encoded(2,'new work')
    assert F.pending(root,root)==[] and N.logical_digest(db)==digest
    assert (displaced/'documents/story.testdoc').read_bytes()==encoded(2,'new work')


def test_tampered_original_refuses_without_losing_current(setup,owner):
    root,old,journal,meta,life,payload=prepare(setup,owner)
    put(old,'documents/story.testdoc',encoded(1,'tampered'))
    with pytest.raises(RuntimeError,match='PREUPGRADE_BACKUP_CHANGED'): S.apply(root,life,meta)
    assert (root/'documents/story.testdoc').read_bytes()==encoded(2,'new work')
    assert not (root/F.PENDING).exists()


def test_deferred_payload_tamper_refuses_reupgrade(setup,owner):
    root,old,journal,meta,life,payload=prepare(setup,owner)
    result=S.apply(root,life,meta)
    put(Path(result['displaced']),'documents/story.testdoc',encoded(2,'tamper'))
    tx=U.Upgrade(payload,root)
    with pytest.raises(RuntimeError,match='DEFERRED_BYTES_CHANGED'): tx.prepare()
    assert (root/'documents/story.testdoc').read_bytes()==encoded(1,'original')
    assert (root/F.PENDING).exists()


def test_precommit_crash_restores_active_file_and_marker(setup,owner):
    root,old,journal,meta,life,payload=prepare(setup,owner)
    def crash(phase):
        if phase=='after-publish': raise KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt): S.apply(root,life,meta,checkpoint=crash)
    assert (root/'documents/story.testdoc').read_bytes()==encoded(1,'original')
    assert (root/F.PENDING).exists()
    S.recover(root,life,meta,execute=True,pid_alive=lambda _:False)
    assert (root/'documents/story.testdoc').read_bytes()==encoded(2,'new work')
    assert not (root/F.PENDING).exists()


def test_authority_scopes_not_eligible(owner):
    for rel in ('runtime/state/identity.testdoc','runtime/mcel_navigation_receipts/a.testdoc','runtime/onlyoffice/workbooks/.shadow-document-locks/a.testdoc'):
        assert F.owner_for(rel) is None


def test_deferred_survives_intermediate_incompatible_upgrade(setup,owner,monkeypatch):
    root,old,journal,meta,life,payload=prepare(setup,owner)
    S.apply(root,life,meta)
    intermediate=payload.with_name('intermediate')
    for rel in U.old_inventory(old): put(intermediate,rel,(old/rel).read_bytes())
    monkeypatch.setattr(F,'OWNERS',(replace(owner,write_revision=1,readable=(1,)),))
    tx=U.Upgrade(intermediate,root);tx.prepare();tx.complete()
    assert len(F.pending(root,root))==2
    assert (root/'documents/story.testdoc').read_bytes()==encoded(1,'original')
    monkeypatch.setattr(F,'OWNERS',(owner,))
    tx=U.Upgrade(payload,root);tx.prepare();tx.complete()
    assert not F.pending(root,root)
    assert (root/'documents/story.testdoc').read_bytes()==encoded(2,'new work')


def test_deleted_fallback_does_not_resurrect_at_same_path(setup,owner):
    root,old,journal,meta,life,payload=prepare(setup,owner)
    S.apply(root,life,meta)
    (root/'documents/story.testdoc').unlink()
    tx=U.Upgrade(payload,root);tx.prepare();tx.complete()
    assert not (root/'documents/story.testdoc').exists()
    assert [p.read_bytes() for p in (root/'documents').glob('story.recovered-*.testdoc')]==[encoded(2,'new work')]


def test_workbook_authority_cannot_be_invalidated(tmp_path,owner):
    from hashlib import sha256
    rel='runtime/onlyoffice/workbooks/work.testdoc'
    put(tmp_path,rel,encoded(2,'work'))
    put(tmp_path,'runtime/onlyoffice/workbooks/.shadow-document-locks/'+sha256(b'work.testdoc').hexdigest()+'.sequence.json',b'{}')
    with pytest.raises(RuntimeError,match='WORKBOOK_AUTHORITY_BOUND'): F.guard_authority(tmp_path,rel)


def test_failed_forward_migration_leaves_original_untouched(tmp_path,owner,monkeypatch):
    source,root=upgrade_fixture(tmp_path)
    U.atomic_json(source/F.CONTRACT,F.declaration())
    U.atomic_json(source/S.BUILD,{'schema':'mc.post-install-manifest.v1','build_id':'2'*32,'files':{rel:U.sha(p) for rel,p in U.files(source) if rel not in (S.BUILD,*U.MUTABLE_DEFAULTS)}})
    put(root,'documents/migrate.testdoc',encoded(1,'original text'))
    monkeypatch.setattr(F,'OWNERS',(replace(owner,forward=lambda raw,target:encoded(target,'lost text')),))
    tx=U.Upgrade(source,root)
    with pytest.raises(RuntimeError,match='FORWARD_PRESERVATION_FAILED'): tx.prepare()
    assert (root/'documents/migrate.testdoc').read_bytes()==encoded(1,'original text')
    assert not tx.lock.exists()


def test_migration_enabled_target_without_user_contract_gets_exact_original(setup,owner):
    root,old,journal,meta,life,payload=prepare(setup,owner)
    update_contract(old,F.CONTRACT,None)
    result=S.apply(root,life,meta)
    # Without an old portable-file declaration, no newer file of that
    # registered owner is assumed readable. Restore only a proven original.
    assert (root/'documents/story.testdoc').read_bytes()==encoded(1,'original')
    assert not (root/'documents/new.testdoc').exists()
    assert not (root/'documents/compatible.testdoc').exists()
    assert len(result['deferred_user_files'])==3
    tx=U.Upgrade(payload,root);tx.prepare();tx.complete()
    assert (root/'documents/story.testdoc').read_bytes()==encoded(2,'new work')
    assert (root/'documents/compatible.testdoc').read_bytes()==encoded(2,'compatible update')
