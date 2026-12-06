"""Exercise the production recovery core and CLI against disposable managed slots."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import pytest

from main_computer.bootstrap import data_recovery as R, upgrade as U
from main_computer.bootstrap.install_migrations import Migration
from main_computer import navigation_receipt_migrations as N
from tools import install_backup, install_restore


class Offline:
    """Only the process lifecycle is substituted; all storage operations are real."""
    def __init__(self, running=True):
        self.active = running
        self.stops = self.starts = 0
    def running(self): return self.active
    def stop(self): self.stops += 1; self.active = False
    def stopped(self): assert not self.active
    def start(self): self.starts += 1; self.active = True


def put(root, rel, data):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def slot(home, name, mode='debug'):
    root = home / '.main-computer-tools/installs' / name
    root.mkdir(parents=True)
    code = put(root, 'code.py', b'installed software')
    U.write_inventory(root, {'code.py':U.sha(code)})
    launcher = root / 'runtime/start_stop/main-computer-launcher.json'
    U.atomic_json(launcher, {'schema_version':1,'tree_kind':'installed','install_root':str(root),'mode':mode})
    U.atomic_json(root/'runtime/main-computer-install.json', {'install_root':str(root),'mode':mode,
        'instance_name':'test-instance','launcher_context':str(launcher)})
    return root


def seed_receipts(root, *, legacy=False, rows=True):
    db = N.database_path(root, root/'runtime/onlyoffice/workbooks')
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as c, c:
        c.execute(N.V1_DDL)
        if rows:
            c.executemany('INSERT INTO exports_v1 VALUES(?,?,?,?,?,?,?,?)', [
                ('a'*32,'owner','hash-a','pending.xlsx',b'pending',b'{}',1,'reserved'),
                ('b'*32,'owner','hash-b','complete.xlsx',None,None,1,'completed')])
    if not legacy:
        N.migrate_store(db)
    return db


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    monkeypatch.delenv('MAIN_COMPUTER_ONLYOFFICE_STORAGE_ROOT', raising=False)
    root = slot(tmp_path, 'debug')
    dev = slot(tmp_path, 'dev', 'unleashed')
    put(dev, 'documents/protected.txt', b'DEV MUST NOT CHANGE')
    put(root,'runtime/mcel_document_candidate_drafts/report.docx', b'original document')
    put(root,'runtime/onlyoffice/workbooks/complete.xlsx', b'original spreadsheet')
    put(root,'runtime/main-computer-runtime.json', b'{"theme":"vulcan"}')
    put(root,'runtime/state/slh/bootstrap.secret', b'private identity')
    put(root,'runtime/revision-service/marker.json', b'pending revision')
    put(root,'runtime/state/worker/key.json', b'worker credential')
    return root, dev, tmp_path/'backups'


def create(root,dest,life=None):
    result = R.backup_create(root,dest,life or Offline())
    return Path(result['backup'])


def test_backup_restore_real_owners_and_no_authority_rewind(setup):
    root,dev,dest=setup
    db=seed_receipts(root)
    life=Offline()
    b=create(root,dest,life)
    assert life.stops == life.starts == 1
    assert R.verify_backup(b)['owners']['installation-state']['files']['slh/bootstrap.secret']['bytes'] == 16
    put(root,'runtime/mcel_document_candidate_drafts/report.docx',b'changed document')
    put(root,'runtime/onlyoffice/workbooks/extra.xlsx',b'new')
    put(root,'runtime/state/slh/bootstrap.secret',b'new identity')
    put(root,'runtime/revision-service/marker.json',b'new pending revision')
    result=R.restore_apply(root,b,life)
    assert (root/'runtime/mcel_document_candidate_drafts/report.docx').read_bytes()==b'original document'
    assert not (root/'runtime/onlyoffice/workbooks/extra.xlsx').exists()
    assert (Path(result['prior'])/'workbooks/extra.xlsx').read_bytes()==b'new'
    assert (root/'runtime/state/slh/bootstrap.secret').read_bytes()==b'new identity'
    assert (root/'runtime/revision-service/marker.json').read_bytes()==b'new pending revision'
    assert N.logical_digest(db)['rows']==2
    assert (dev/'documents/protected.txt').read_bytes()==b'DEV MUST NOT CHANGE'
    assert (root/'code.py').read_bytes()==b'installed software'
    R.restore_apply(root,b,life)
    assert N.logical_digest(db)['rows']==2
    assert life.stops==life.starts==3


def test_older_backup_migrates_on_restore(setup,monkeypatch):
    root,_,dest=setup
    db=seed_receipts(root)
    old=N.logical_digest(db)
    b=create(root,dest)
    # Append a real later revision without changing the old history.
    monkeypatch.setattr(N,'REGISTRY',N.REGISTRY+(Migration(2,'future-index',('CREATE INDEX exports_owner ON exports_v1(owner)',),(("SELECT count(*) FROM sqlite_master WHERE name='exports_owner'",1),)),))
    N.migrate_store(db)
    result=R.restore_apply(root,b,Offline())
    assert result['migrations'][0]['migration']['applied']==[2]
    assert N.validate(db)['revision']==2 and N.logical_digest(db)==old
    assert R.verify_backup(b)['status']=='PASS'


def test_legacy_backup_adoption(setup):
    root,_,dest=setup
    db=seed_receipts(root,legacy=True)
    b=create(root,dest)
    N.migrate_store(db)
    result=R.restore_apply(root,b,Offline())
    assert result['migrations'][0]['migration']['adopted_revision']==1
    assert N.validate(db)['tracked']


def test_refuses_rewind_of_receipt_history(setup):
    root,_,dest=setup
    db=seed_receipts(root); b=create(root,dest)
    with closing(sqlite3.connect(db)) as c,c:
        c.execute("UPDATE exports_v1 SET state='completed' WHERE state='reserved'")
    p=put(root,'runtime/mcel_document_candidate_drafts/report.docx',b'new')
    with pytest.raises(RuntimeError,match='RECEIPT_HISTORY_CHANGED'):
        R.restore_apply(root,b,Offline())
    assert p.read_bytes()==b'new'
    assert not (root/U.PENDING).exists()


def test_corrupt_backup_before_stop(setup):
    root,_,dest=setup
    b=create(root,dest)
    put(b,'data/candidate-documents/report.docx',b'corrupt')
    life=Offline()
    with pytest.raises(RuntimeError,match='BACKUP_HASH_OR_INVENTORY_MISMATCH'):
        R.restore_apply(root,b,life)
    assert life.stops==0


def test_failed_copy_never_publishes_backup(setup,monkeypatch):
    root,_,dest=setup
    def fail(*a): raise OSError('injected copy failure')
    monkeypatch.setattr(R,'snapshot',fail)
    life=Offline()
    with pytest.raises(OSError,match='injected'):
        create(root,dest,life)
    assert not list(dest.glob('backup-*'))
    partial=next(dest.glob('.incomplete-*'))
    with pytest.raises((OSError,RuntimeError)):
        R.verify_backup(partial)
    assert life.starts==1


def test_swap_failure_restores_original(setup):
    root,_,dest=setup
    b=create(root,dest)
    p=put(root,'runtime/mcel_document_candidate_drafts/report.docx',b'new document')
    def fail(name):
        if name=='candidate-documents': raise RuntimeError('injected restore failure')
    life=Offline()
    with pytest.raises(RuntimeError,match='injected'):
        R.restore_apply(root,b,life,after_swap=fail)
    assert p.read_bytes()==b'new document' and life.starts==1
    assert not (root/U.PENDING).exists()


def test_abrupt_process_exit_and_actual_recovery(setup):
    root,_,dest=setup
    b=create(root,dest)
    p=put(root,'runtime/mcel_document_candidate_drafts/report.docx',b'new document')
    source=Path(__file__).resolve().parents[1]
    code="""import os,sys
from pathlib import Path
from main_computer.bootstrap import data_recovery as R
class Life:
 def running(self): return True
 def stop(self): pass
 def stopped(self): pass
 def start(self): raise AssertionError('must not start')
R.restore_apply(Path(sys.argv[1]),Path(sys.argv[2]),Life(),after_swap=lambda name: os._exit(73) if name=='candidate-documents' else None)
"""
    result=subprocess.run([sys.executable,'-c',code,str(root),str(b)],cwd=source,capture_output=True,text=True)
    assert result.returncode==73, (result.stdout,result.stderr)
    assert p.read_bytes()==b'original document' and (root/U.PENDING).exists()
    life=Offline(False)
    plan=R.recover_interrupted(root,life)
    assert plan['status']=='COMMITTING' and not plan['writes']
    R.recover_interrupted(root,life,apply=True)
    assert p.read_bytes()==b'new document' and life.starts==1
    assert not (root/U.PENDING).exists()


def test_portable_to_clean_installation(setup):
    root,dev,dest=setup
    seed_receipts(root,rows=False)
    b=create(root,dest)
    new=slot(root.parents[2],'replacement','safe')
    db=seed_receipts(new,rows=False)
    before=U.sha(db)
    with pytest.raises(RuntimeError,match='BACKUP_IDENTITY_MISMATCH'):
        R.restore_apply(new,b,Offline())
    R.restore_apply(new,b,Offline(),portable=True)
    assert (new/'runtime/mcel_document_candidate_drafts/report.docx').read_bytes()==b'original document'
    assert U.sha(db)==before
    assert not (new/'runtime/state/slh/bootstrap.secret').exists()
    assert not (new/'runtime/main-computer-runtime.json').exists()
    assert (dev/'documents/protected.txt').read_bytes()==b'DEV MUST NOT CHANGE'


def test_portable_nonempty_receipts_refused(setup):
    root,_,dest=setup
    seed_receipts(root); b=create(root,dest)
    new=slot(root.parents[2],'replacement','safe')
    with pytest.raises(RuntimeError,match='PORTABLE_RECEIPT_RECONCILIATION_REQUIRED'):
        R.restore_apply(new,b,Offline(),portable=True)


def test_busy_sqlite_sidecar_refused(setup):
    root,_,dest=setup
    db=seed_receipts(root)
    put(root,db.relative_to(root).as_posix()+'-wal',b'not checkpointed')
    with pytest.raises(RuntimeError,match='SQLITE_(SIDECAR_PRESENT|NOT_QUIESCENT)'):
        create(root,dest)
    assert not list(dest.glob('backup-*'))


def test_cli_entrypoints_and_reports(setup,monkeypatch,tmp_path,capsys):
    root,_,dest=setup
    monkeypatch.chdir(tmp_path)
    life=Offline()
    factory=lambda r,m: life
    assert install_backup.main(['--mode','debug','--destination',str(dest),'--check'],lifecycle_factory=factory)==0
    assert life.stops==0
    assert install_backup.main(['--mode','debug','--destination',str(dest)],lifecycle_factory=factory)==0
    b=next(dest.glob('backup-*'))
    assert install_restore.main(['--root',str(root),'--backup',str(b)],lifecycle_factory=factory)==0
    assert life.stops==1
    assert install_restore.main(['--mode','debug','--backup',str(b),'--apply'],lifecycle_factory=factory)==0
    reports=list((tmp_path/'runtime/reports/install-recovery').glob('*.json'))
    assert len(reports)==4 and all(json.loads(p.read_text())['status']=='PASS' for p in reports)
    assert 'MC RESTORE PASS' in capsys.readouterr().out


def test_post_start_failure_does_not_undo_committed_data(setup):
    root,_,dest=setup
    b=create(root,dest)
    p=put(root,'runtime/mcel_document_candidate_drafts/report.docx',b'new')
    class Failing(Offline):
        def start(self): raise RuntimeError('failed live verification')
    with pytest.raises(RuntimeError,match='failed live verification'):
        R.restore_apply(root,b,Failing())
    assert p.read_bytes()==b'original document'
    assert not (root/U.PENDING).exists()
    assert any(json.loads(j.read_text()).get('startup_verified') is False for j in R.install_archive_root(root).glob('data-recovery-*/journal.json'))


def test_portable_nonempty_target_refused(setup):
    root,_,dest=setup
    b=create(root,dest)
    new=slot(root.parents[2],'replacement','safe')
    p=put(new,'documents/other.txt',b'other user data')
    with pytest.raises(RuntimeError,match='PORTABLE_TARGET_NOT_CLEAN'):
        R.restore_apply(new,b,Offline(),portable=True)
    assert p.read_bytes()==b'other user data'


def test_pending_upgrade_blocks_backup_without_stopping(setup):
    root,_,dest=setup
    lock=R.install_archive_root(root)/'upgrade.active'
    lock.parent.mkdir(parents=True)
    lock.write_text('another operation')
    life=Offline()
    with pytest.raises(RuntimeError,match='OTHER_OPERATION_PENDING'):
        create(root,dest,life)
    assert life.stops==0 and lock.read_text()=='another operation'


def test_abrupt_backup_exit_never_admitted(setup):
    root,_,dest=setup
    source=Path(__file__).resolve().parents[1]
    code="""import os,sys
from pathlib import Path
from main_computer.bootstrap import data_recovery as R
class Life:
 def running(self): return True
 def stop(self): pass
 def stopped(self): pass
 def start(self): raise AssertionError('must not start')
R.snapshot=lambda *args: os._exit(74)
R.backup_create(Path(sys.argv[1]),Path(sys.argv[2]),Life())
"""
    result=subprocess.run([sys.executable,'-c',code,str(root),str(dest)],cwd=source,capture_output=True,text=True)
    assert result.returncode==74, (result.stdout,result.stderr)
    assert not list(dest.glob('backup-*')) and (root/U.PENDING).exists()
    partial=next(dest.glob('.incomplete-*'))
    with pytest.raises((OSError,RuntimeError)):
        R.verify_backup(partial)
    life=Offline(False)
    R.recover_interrupted(root,life,apply=True)
    assert life.starts==1 and not (root/U.PENDING).exists()


def test_backup_package_path_collision(setup):
    root,_,dest=setup
    b=create(root,dest)
    U.write_inventory(root,{'runtime/mcel_document_candidate_drafts/report.docx':'a'*64})
    with pytest.raises(RuntimeError,match='PACKAGE_PATH_COLLISION'):
        R.restore_plan(root,b)


def test_unregistered_external_workbook_library_refused(setup,monkeypatch,tmp_path):
    root,_,dest=setup
    monkeypatch.setenv('MAIN_COMPUTER_ONLYOFFICE_STORAGE_ROOT',str(tmp_path/'external'))
    with pytest.raises(RuntimeError,match='EXTERNAL_WORKBOOK_LIBRARY_UNSUPPORTED'):
        create(root,dest)


def test_ordered_save_history_cannot_rewind(setup):
    root,_,dest=setup
    from main_computer.onlyoffice_durable_journal import DurableSaveJournal
    library=root/'runtime/onlyoffice/workbooks'
    book=library/'complete.xlsx'
    j=DurableSaveJournal(library,b'x'*32)
    j.register(book,mode='debug',key='key')
    b=create(root,dest)
    state=j._load('complete.xlsx'); state['next']+=1
    j._write('complete.xlsx',state)
    with pytest.raises(RuntimeError,match='ORDERED_SAVE_HISTORY_CHANGED'):
        R.restore_apply(root,b,Offline())
    assert j._load('complete.xlsx')['next']==state['next']


def test_portable_restores_workbook_not_old_callback_authority(setup):
    root,_,dest=setup
    from main_computer.onlyoffice_durable_journal import DurableSaveJournal
    library=root/'runtime/onlyoffice/workbooks'
    j=DurableSaveJournal(library,b'x'*32)
    j.register(library/'complete.xlsx',mode='debug',key='key')
    b=create(root,dest)
    new=slot(root.parents[2],'replacement','safe')
    R.restore_apply(new,b,Offline(),portable=True)
    assert (new/'runtime/onlyoffice/workbooks/complete.xlsx').is_file()
    assert not (new/'runtime/onlyoffice/workbooks/.shadow-document-locks').exists()
    assert j._load('complete.xlsx')['document_key']=='key'


def test_recovery_private_descriptor_exact_and_inheritable():
    from main_computer import auth_windows_acl as A
    sid = 'S-1-5-21-1-2-3-1001'
    for directory, flags in ((True, 'OICI'), (False, '')):
        expected = 'D:P' + ''.join(f'(A;{flags};0x1f01ff;;;{principal})' for principal in
                                 (sid, 'S-1-5-18', 'S-1-5-32-544'))
        assert A._private_sddl(sid, directory=directory) == expected
    for bad in ('Everyone', 'S-1-5-18', 'S-1-5-32-544', sid + ')(A;;FA;;;WD'):
        with pytest.raises(PermissionError, match='INVALID_WINDOWS_OWNER_SID'):
            A._private_sddl(bad, directory=True)


@pytest.mark.skipif(os.name != 'nt', reason='requires native Windows DACL APIs')
def test_native_recovery_acl_and_real_roundtrip_without_acl_subprocesses(setup, monkeypatch):
    from main_computer import auth_bootstrap as auth, auth_windows_acl as A
    root, dev, dest = setup
    sid = auth._sid()  # OS-token identity resolved once, before prohibiting subprocesses.
    # No shell invocation may occur in the recovery storage/ACL path. Lifecycle
    # already uses the same offline test double as the existing roundtrip.
    def forbidden(*args, **kwargs):
        pytest.fail('Unexpected subprocess during native recovery ACL path: ' + repr(args))
    monkeypatch.setattr(subprocess, 'run', forbidden)
    monkeypatch.setattr(auth, '_protect', forbidden)
    private = R.private_dir(root.parent / 'native-acl-probe')
    assert A.already_private(private, sid, directory=True)
    with pytest.raises(FileExistsError):
        R.private_dir(private)
    file = private / 'key'
    file.write_bytes(b'disposable')
    R.private_file(file)
    assert A.already_private(file, sid, directory=False)
    seed_receipts(root)
    b = create(root, dest)
    assert A.already_private(b, sid, directory=True)
    assert A.already_private(b/'data', sid, directory=True)
    assert A.already_private(b/'data/runtime-config', sid, directory=False)
    p = put(root, 'runtime/mcel_document_candidate_drafts/report.docx', b'changed')
    result = R.restore_apply(root, b, Offline())
    assert p.read_bytes() == b'original document'
    work = Path(result['journal']).parent
    assert A.already_private(work, sid, directory=True)
    assert A.already_private(work/'stage', sid, directory=True)
    assert A.already_private(work/'previous', sid, directory=True)
    assert A.already_private(work/'failed', sid, directory=True)
    assert A.already_private(root/'runtime/main-computer-runtime.json', sid, directory=False)
    assert (dev/'documents/protected.txt').read_bytes() == b'DEV MUST NOT CHANGE'
