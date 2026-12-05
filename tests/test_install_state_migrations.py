"""Production owner, installation staging, and actual application ledger tests.

Never point these tests at an installed root: all stores use tmp_path.
"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import pytest

from main_computer.bootstrap import install_migrations as M, install_state_migrations as S, upgrade as U
from main_computer import navigation_receipt_migrations as N
from main_computer.mcel_navigation_receipts import ExportLedger, for_handler
from main_computer.onlyoffice_programs import program_path, validate_program, variables_xlsx

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LIBRARY = Path('runtime/onlyoffice/workbooks')
LEGACY_DDL = '''CREATE TABLE IF NOT EXISTS exports_v1(
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, request_hash TEXT NOT NULL,
                path TEXT NOT NULL UNIQUE, workbook BLOB, metadata BLOB,
                count INTEGER NOT NULL, state TEXT NOT NULL CHECK(state IN ('reserved','completed')))'''


@pytest.fixture(autouse=True)
def normal_config(monkeypatch):
    monkeypatch.delenv('MAIN_COMPUTER_ONLYOFFICE_STORAGE_ROOT', raising=False)


def default_db(root):
    return N.database_path(root, root / DEFAULT_LIBRARY)


def seed_legacy(root, library=None):
    library = library or root / DEFAULT_LIBRARY
    db = N.database_path(root, library)
    db.parent.mkdir(parents=True, exist_ok=True)
    # Exact old release DDL and real workbook/metadata bytes, not a mock owner.
    workbook = variables_xlsx({'total': 42})
    metadata = json.dumps(validate_program({'thread': 'prior', 'cells': {}}), separators=(',', ':')).encode()
    reserved_name = 'Chat variables-' + 'b'*32 + '.xlsx'
    completed_name = 'Chat variables-' + 'd'*32 + '.xlsx'
    with closing(sqlite3.connect(db)) as c, c:
        c.execute(LEGACY_DDL)
        c.executemany('INSERT INTO exports_v1 VALUES(?,?,?,?,?,?,?,?)', [
            ('a'*32, 'owner', 'request-a', reserved_name, workbook, metadata, 1, 'reserved'),
            ('c'*32, 'owner', 'request-c', completed_name, None, None, 1, 'completed')])
    library.mkdir(parents=True, exist_ok=True)
    (library / completed_name).write_bytes(workbook)
    meta = program_path(library, library / completed_name)
    meta.parent.mkdir(parents=True, exist_ok=True); meta.write_bytes(metadata)
    return db, library


def row_snapshot(db):
    with closing(sqlite3.connect(db)) as c:
        return c.execute('SELECT * FROM exports_v1 ORDER BY id').fetchall()


def bind_record(root, action):
    U.atomic_json(root/'runtime/main-computer-install.json', {
        'install_action': action, 'install_root': str(root), 'install_migration_receipt': S.RECEIPT,
        'install_migration_receipt_sha256': U.sha(root/S.RECEIPT)})


def payload(tmp_path):
    p = tmp_path/'payload'; p.mkdir(); (p/'new.py').write_text('new')
    return p


def test_fresh_install_initializes_real_scope_and_runtime_does_not_reinitialize(tmp_path):
    root = tmp_path/'slot'; root.mkdir()
    report = S.run(root, root, carried={})
    db = default_db(root)
    assert report['stores'][0]['path'] == db.relative_to(root).as_posix()
    assert report['stores'][0]['migration']['applied'] == [1]
    assert report['stores'][0]['before_sha256'] is None
    bind_record(root, 'new'); assert S.validate_installed(root, prestart=True) == report
    old = U.sha(db)
    h = SimpleNamespace(mc_navigation_owner='a'*64, server=SimpleNamespace(debug_root=root),
                        _onlyoffice_root=lambda: root/DEFAULT_LIBRARY)
    ledger, owner = for_handler(h)
    assert ledger.database == db and owner == 'a'*64
    assert U.sha(db) == old
    ledger.reserve(owner, '1'*32, {'x': 3}, {})
    # Normal post-start verification permits user operations, but not schema drift.
    assert S.validate_installed(root)['status'] == 'PASS'
    with pytest.raises(RuntimeError, match='INSTALL_MIGRATION_RESULT_CHANGED'):
        S.validate_installed(root, prestart=True)


def test_upgrade_migrates_real_legacy_rows_before_publish_and_preserves_archive(tmp_path):
    root = tmp_path/'slot'; root.mkdir()
    U.write_inventory(root, U.package_inventory(root) or {})  # real old inventory below
    # Empty inventories aren't accepted by RC04; give this fixture a shipped file.
    (root/'old.py').write_text('old'); U.write_inventory(root, U.package_inventory(root))
    db, library = seed_legacy(root)
    rows = row_snapshot(db); original = U.sha(db)
    external_db, external_lib = seed_legacy(root, tmp_path/'other-library')
    external_original = U.sha(external_db)
    tx = U.Upgrade(payload(tmp_path), root)
    tx.prepare()
    before = Path(tx.record['previous'])
    report = tx.record['migration_receipt']
    assert len(report['stores']) == 2
    assert row_snapshot(db) == rows and U.sha(db) != original
    assert U.sha(before/db.relative_to(root)) == original
    assert U.sha(before/external_db.relative_to(root)) == external_original
    assert all(x['migration']['adopted_revision'] == 1 for x in report['stores'])
    assert all(x['before_rows'] == x['after_rows'] for x in report['stores'])
    assert len(list(library.glob('*.xlsx'))) == 1  # no pending work replayed
    tx.complete(); U.verify_carried_state(root, tx.journal)
    bind_record(root, 'upgrade'); S.validate_installed(root, prestart=True)
    ledger = ExportLedger(db, library)
    assert ledger.lookup('owner', 'c'*32)['status'] == 'completed'
    assert ledger.complete('owner', 'a'*32)['status'] == 'completed'
    assert ledger.complete('owner', 'a'*32)['status'] == 'completed'
    assert len(list(library.glob('*.xlsx'))) == 2
    assert S.validate_installed(root)['status'] == 'PASS'


def test_failed_adoption_does_not_replace_any_old_store(tmp_path):
    root = tmp_path/'slot'; root.mkdir(); (root/'old.py').write_text('old')
    U.write_inventory(root, U.package_inventory(root))
    db, _ = seed_legacy(root)
    other = N.database_path(root, tmp_path/'unexpected')
    other.parent.mkdir(parents=True)
    with closing(sqlite3.connect(other)) as c, c:
        c.execute(LEGACY_DDL)
        c.execute('CREATE TABLE unexpected(value TEXT)')
    before = {p: U.sha(p) for p in (db, other)}
    tx = U.Upgrade(payload(tmp_path), root)
    with pytest.raises(M.MigrationError, match='VALIDATION_FAILED'):
        tx.prepare()
    assert tx.record['status'] == 'FAILED_BEFORE_REPLACEMENT'
    assert (root/'old.py').read_text() == 'old' and not (root/'new.py').exists()
    assert all(U.sha(p) == digest for p,digest in before.items())
    assert U.read_json(tx.stage/S.RECEIPT)['status'] == 'FAIL'
    assert (tx.stage/S.PENDING).is_file()


def test_first_install_failure_leaves_pending_and_does_not_touch_unowned_data(tmp_path):
    root = tmp_path/'slot'; root.mkdir()
    db = default_db(root); db.parent.mkdir(parents=True)
    with closing(sqlite3.connect(db)) as c, c:
        c.execute(LEGACY_DDL); c.execute('CREATE TABLE unexpected(value TEXT)')
    before = U.sha(db)
    with pytest.raises(M.MigrationError, match='VALIDATION_FAILED'):
        S.run(root, root)
    assert U.sha(db) == before and (root/S.PENDING).is_file()
    assert U.read_json(root/S.RECEIPT)['status'] == 'FAIL'


def test_interrupted_sqlite_sidecar_refused_before_original_moves(tmp_path):
    root = tmp_path/'slot'; root.mkdir(); (root/'old.py').write_text('old')
    db, _ = seed_legacy(root)
    side = db.with_name(db.name+'-journal'); side.write_bytes(b'disposable sidecar')
    old = U.sha(db)
    tx = U.Upgrade(payload(tmp_path), root)
    with pytest.raises(RuntimeError, match='MIGRATION_SQLITE_SIDECAR_PRESENT'):
        tx.prepare()
    assert U.sha(db) == old and side.read_bytes() == b'disposable sidecar'
    assert tx.record['status'] == 'FAILED_BEFORE_REPLACEMENT'


def test_tampered_staged_database_or_receipt_refused_before_start(tmp_path):
    root = tmp_path/'slot'; root.mkdir()
    db, _ = seed_legacy(root)
    tx = U.Upgrade(payload(tmp_path), root); tx.prepare()
    with closing(sqlite3.connect(db)) as c, c:
        c.execute("UPDATE exports_v1 SET request_hash='different'")
    with pytest.raises(RuntimeError, match='INSTALL_MIGRATION_RESULT_CHANGED'):
        tx.complete()
    assert (root/U.PENDING).is_file() and tx.lock.exists()
    assert row_snapshot(Path(tx.record['previous'])/db.relative_to(root))[0][2] == 'request-a'


def test_installed_receipt_binding_rejects_tamper(tmp_path):
    root = tmp_path/'slot'; root.mkdir(); S.run(root, root, carried={}); bind_record(root, 'new')
    r = U.read_json(root/S.RECEIPT); r['finished_at']='changed'; U.atomic_json(root/S.RECEIPT,r)
    with pytest.raises(RuntimeError, match='INSTALL_MIGRATION_RECEIPT_HASH_MISMATCH'):
        S.validate_installed(root)


def test_runtime_readonly_legacy_lookup_does_not_adopt(tmp_path):
    db, library = seed_legacy(tmp_path); before = U.sha(db)
    assert ExportLedger(db, library, initialize=False).lookup('owner','c'*32)['status'] == 'completed'
    assert U.sha(db) == before and N.validate(db, legacy=True)['tracked'] is False
    ExportLedger(db, library)
    assert N.validate(db)['tracked'] is True


def test_real_owner_future_revision_and_fresh_latest_converge(tmp_path, monkeypatch):
    db, _ = seed_legacy(tmp_path/'legacy')
    N.migrate_store(db); witness = N.logical_digest(db)
    v1 = N.REGISTRY[0]
    v2 = M.Migration(2,'fixture-index',('CREATE INDEX exports_owner ON exports_v1(owner)',),
        (*v1.checks, ("SELECT count(*) FROM sqlite_master WHERE type='index' AND name='exports_owner'",1)))
    future = (*N.REGISTRY, v2)
    monkeypatch.setattr(N,'REGISTRY',future)
    assert N.migrate_store(db)['applied'] == [2]
    fresh = tmp_path/'fresh.sqlite3'; assert N.migrate_store(fresh)['applied'] == [1,2]
    assert N.logical_digest(db) == witness
    with closing(sqlite3.connect(db)) as c, closing(sqlite3.connect(fresh)) as f:
        select = "SELECT type,name,sql FROM sqlite_master ORDER BY name"
        assert c.execute(select).fetchall() == f.execute(select).fetchall()
        assert c.execute('SELECT checksum FROM mc_schema_migrations WHERE revision=1').fetchone() == (v1.checksum,)
    with pytest.raises(M.MigrationError, match='FUTURE_STORE_REVISION'):
        M.migrate(db,(v1,),legacy_v1=N.LEGACY_V1)


def test_custom_library_scope_uses_final_path_and_no_external_write(tmp_path, monkeypatch):
    root = tmp_path/'slot'; root.mkdir()
    library = tmp_path/'external-library'
    monkeypatch.setenv('MAIN_COMPUTER_ONLYOFFICE_STORAGE_ROOT',str(library))
    tx = U.Upgrade(payload(tmp_path), root); tx.prepare(); tx.complete()
    assert N.database_path(root,library).is_file()
    assert not library.exists() and not default_db(root).exists()
    assert U.verify_carried_state(root,tx.journal)['status']=='INSTALLED_AWAITING_VERIFICATION'


def test_actual_bootstrap_and_launcher_call_same_authority():
    cli=(ROOT/'main_computer/bootstrap/cli.py').read_text()
    upgrade=(ROOT/'main_computer/bootstrap/upgrade.py').read_text()
    builder=(ROOT/'scripts/windows/installer-post-verification.ps1').read_text()
    launcher=(ROOT/'scripts/main-computer-start-stop.ps1').read_text()
    verify=(ROOT/'scripts/windows/post-install-verify.py').read_text()
    body=cli.split('def _perform_install(',1)[1]
    assert body.index('migrate_state(install_root, install_root, carried={})') < body.index('create_venv_without_pip(')
    assert upgrade.index('migrate_state(self.stage, self.root, carried=') < upgrade.index('protect_existing_install_root(self.root, before_move=')
    assert 'validate_installed(install_root, prestart=True)' in body
    assert builder.index('-m main_computer.bootstrap.install_state_migrations --root $installed --prestart') < builder.index("-ArgumentList '/d /c start_v2.bat -OpenBrowser'")
    assert 'INSTALL_MIGRATION_RECOVERY_REQUIRED' in launcher
    assert "stage = 'install-migrations'" in verify
