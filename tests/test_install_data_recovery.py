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
    assert 'installation-state' not in R.verify_backup(b)['owners']
    assert not (b/'data/installation-state').exists()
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


def test_targeted_backup_excludes_nonrecoverable_and_arbitrary_install_files(setup):
    root, _, dest = setup
    put(root, 'documents/user-script.py', b'user code')
    put(root, 'revision_control/random-code.py', b'repository code')
    put(root, 'runtime/revision-service/random-code.py', b'service state')
    put(root, 'runtime/reports/report.txt', b'diagnostic')
    put(root, 'random-code.py', b'not a user-data owner')
    b = create(root, dest)
    manifest = R.verify_backup(b)
    assert manifest['schema'] == R.SCHEMA
    assert set(manifest['owners']) == R.BACKUP_NAMES
    assert (b/'data/documents/user-script.py').read_bytes() == b'user code'
    assert not any(p.name == 'random-code.py' for p in b.rglob('*'))
    assert not (b/'data/installation-state').exists()
    assert not (b/'data/revision-service').exists()


def test_legacy_full_backup_remains_readable(setup):
    root, _, dest = setup
    b = create(root, dest)
    manifest = R.verify_backup(b)
    manifest['schema'] = R.LEGACY_SCHEMA
    for owner in R.OWNERS:
        if owner.name not in manifest['owners']:
            expected = R.inventory(root/owner.path, validate_db=True)
            R.snapshot(root/owner.path, b/'data'/owner.name, expected)
            manifest['owners'][owner.name] = expected
            manifest['policies'][owner.name] = owner.policy
    manifest['bytes'] = sum(v['bytes'] for row in manifest['owners'].values() for v in row['files'].values())
    R.atomic_json(b/'manifest.json', manifest)
    assert R.verify_backup(b)['schema'] == R.LEGACY_SCHEMA
    R.restore_apply(root, b, Offline())


def test_backup_refuses_package_owned_files_before_stop(setup):
    root, _, dest = setup
    U.write_inventory(root, {'documents/shipped.py':'a'*64})
    life = Offline()
    with pytest.raises(RuntimeError, match='PACKAGE_PATH_COLLISION'):
        R.backup_create(root, dest, life)
    assert life.stops == 0 and not dest.exists()


@pytest.mark.parametrize('defect', [None, 'changed-fixture', 'changed-backup', 'wrong-journal', 'pending', 'wrong-exe', 'native-fail'])
def test_resume_failed_setup_restore_from_real_committed_journal(setup, monkeypatch, tmp_path, defect):
    from tools import verify_debug_setup as F
    root, dev, dest = setup
    monkeypatch.setattr(F, 'REPO', tmp_path)
    exe = put(tmp_path, 'Setup.exe', b'setup')
    reports = tmp_path / 'runtime/reports/setup-functional'
    path_reports = tmp_path / 'runtime/reports/setup-path-verification'
    U.atomic_json(root / 'scripts/windows/post-install-manifest.json', {'build_id':'A'})
    c = F.Campaign(exe, root, reports, dest)
    c.record.update(initial_build='A', install_path_exercised=False)
    original, modified, latest = (c.contents(v) for v in ('original','modified','post-upgrade'))
    c.stage('create-fixtures', lambda: c.create(original))
    def path_report(op, **kw):
        from uuid import uuid4
        ident = uuid4().hex
        p = path_reports / (ident + '.json')
        U.atomic_json(p, {'schema':'mc.setup-path-verification.v1', 'mode':'debug', 'operation':op,
                         'setup':str(exe), 'setup_sha256':R.sha(exe), 'run_id':ident,
                         'financial_replay':False, 'release_approval':False, 'before_build':'A',
                         'started_at':c.record['stages'][-1]['started_at'], 'finished_at':F.now(), **kw})
        c.record['stages'][-1]['path_report'] = str(p)
    def backup_stage():
        b = R.backup_create(root, c.backup_dest, Offline())['backup']
        c.record['verified_backup'] = b
        path_report('backup', status='PASS', setup_exit_code=0, after_build='A', verified_backup=b)
        return b
    backup = c.stage('backup', backup_stage)
    c.stage('modify-and-delete', lambda: c.change(original, modified, delete_sheet=True))
    class Failing(Offline):
        def start(self): raise RuntimeError('Command failed: verify-main-computer-installation.ps1')
    def restore_stage():
        try:
            R.restore_apply(root, Path(backup), Failing())
        except R.CommittedRestoreError as exc:
            assert exc.committed_result['data_committed'] and not exc.committed_result['startup_verified']
            path_report('restore', status='FAIL', setup_exit_code=1, backup_path=backup)
            raise
    with pytest.raises(R.CommittedRestoreError):
        c.stage('restore', restore_stage)
    c.record.update(status='FAIL', error='SETUP_PATH_FAILED')
    c.save()
    j = next(p for p in R.install_archive_root(root).glob('data-recovery-*/journal.json') if R.read_json(p)['action']=='restore')
    if defect == 'changed-fixture': (root / c.paths['documents']).write_bytes(b'changed')
    if defect == 'changed-backup': (Path(backup) / 'data/documents' / c.paths['documents'].name).write_bytes(b'changed')
    if defect == 'wrong-journal': U.atomic_json(j, {**R.read_json(j), 'status':'RESTORE_ABORTED'})
    if defect == 'pending': (root / R.PENDING).write_text('{}')
    if defect == 'wrong-exe': exe.write_bytes(b'other')
    calls = []
    def native(self, build):
        calls.append('native')
        if defect == 'native-fail': raise RuntimeError('RESUME_NATIVE_VERIFICATION_FAILED')
        return 'fixture-native-report'
    monkeypatch.setattr(F.Campaign, 'verify_native', native)
    def invoke(self, op, **kw):
        calls.append(op)
        before = self.build()
        U.atomic_json(root / 'scripts/windows/post-install-manifest.json', {'build_id':'A' if op=='Revert' else 'B'})
        return {'before_build':before}
    monkeypatch.setattr(F.Campaign, 'invoke', invoke)
    if defect:
        with pytest.raises(RuntimeError):
            F.Campaign.resume(exe, root, reports, c.report).run_resume()
        assert not any(v in calls for v in ('Backup','Restore','Upgrade','Revert'))
        assert R.read_json(c.report)['status'] == 'FAIL'
    else:
        F.Campaign.resume(exe, root, reports, c.report).run_resume()
        assert calls == ['native','Upgrade','Revert','Upgrade']
        rec = R.read_json(c.report)
        assert rec['status'] == 'PASS' and rec['recovered_restore_failure']
        assert rec['stages'][3]['status'] == 'FAIL'
        assert rec['stages'][4]['result']['data_committed']
        assert rec['all_executable_paths_passed'] is False
        assert rec['final_build']=='B'
        assert not (root / c.paths['documents']).exists()
    assert (dev / 'documents/protected.txt').read_bytes()==b'DEV MUST NOT CHANGE'


def test_cli_reports_committed_restore_separately_from_failed_startup(setup, monkeypatch, tmp_path):
    root, _, dest = setup
    b = create(root, dest)
    monkeypatch.chdir(tmp_path)
    class Failing(Offline):
        def start(self): raise RuntimeError('verification failed')
    assert install_restore.main(['--mode','debug','--backup',str(b),'--apply'], lifecycle_factory=lambda *_:Failing())==1
    report = R.read_json(next((tmp_path/'runtime/reports/install-recovery').glob('restore-*.json')))
    assert report['status']=='FAIL' and report['data_committed'] and not report['startup_verified']
    assert report['result']['writes'] and Path(report['result']['journal']).exists()
