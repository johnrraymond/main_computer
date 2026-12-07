"""Real package swaps, SQLite data and recovery journals; no resident services."""
from contextlib import contextmanager, closing
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import pytest
from main_computer.bootstrap import software_rollback as S, upgrade as U, data_recovery as R, install_state_migrations as M
from main_computer import navigation_receipt_migrations as N, onlyoffice_deployment as D
from main_computer.bootstrap.install_migrations import Migration, ReverseMigration, migrate
from tools import install_rollback, mcel_onlyoffice_deployment as T
from test_install_data_recovery import Offline, put, seed_receipts


def jsonfile(root, rel, value):
    U.atomic_json(root/rel,value)
    return root/rel


def fixture(home, *, configure=True):
    root = home/'.main-computer-tools/installs/debug'
    root.mkdir(parents=True)
    archive=U.install_archive_root(root); archive.mkdir(parents=True)
    previous=archive/'historical.moved'; previous.mkdir()
    journal=archive/('upgrade-'+'a'*32+'.json')
    instance=home/'instance'; state=instance/'debug'; state.mkdir(parents=True)
    checkout=Path(S.__file__).resolve().parents[2]
    for tree, name, build in ((previous,'old','1'*32),(root,'new','2'*32)):
        # Include the exact executable migration code from the working source.
        for rel in (*S.CONTRACT,'main_computer/bootstrap/install_data_contract.py'):
            put(tree,rel,(checkout/rel).read_bytes())
        put(tree,'mcel_apps/example/application.js',name.encode())
        put(tree,'scripts/main-computer-start-stop.ps1',U.PENDING.encode())
        put(tree,'start_v2.bat',b'start'); put(tree,'stop_v2.bat',b'stop')
        jsonfile(tree,S.C.PATH,S.C.declaration())
        package=U.package_inventory(tree)
        jsonfile(tree,S.BUILD,{'schema':'mc.post-install-manifest.v1','build_id':build,'version':'0.1.0','files':package})
        U.write_inventory(tree,U.package_inventory(tree))
        python=put(state,f'venv-{name}/Scripts/python.exe',b'venv executable')
        manifest={'mode':'debug','instance_name':'example','runtime_profile':'test','container_runtime':'docker',
                  'install_root':str(root),'instance_root':str(instance),'state_root':str(state),'control_root':str(state/'control'),
                  'workspace':str(root),'venv_root':str(python.parent.parent),'venv_python':str(python),
                  'launcher_context':str(root/S.LAUNCHER),'onlyoffice_mode':'docker','effective_onlyoffice_mode':'docker',
                  'wsl_command':'wsl','modes':{'debug':{'python':str(python),'port':28865}},
                  'install_action':'upgrade' if name=='new' else 'new','upgrade_journal':str(journal) if name=='new' else None}
        jsonfile(tree,S.LAUNCHER,{**{k:manifest[k] for k in ('mode','instance_name','runtime_profile','container_runtime','install_root','venv_python')},'schema_version':1,'tree_kind':'installed'})
        for rel in S.LAUNCH_FILES[:-1]: put(tree,rel,name.encode())
        # The receipt path is keyed by logical installation root, not archive.
        M.run(tree,root)
        manifest.update(install_migration_receipt=M.RECEIPT,install_migration_receipt_sha256=U.sha(tree/M.RECEIPT))
        jsonfile(tree,S.MANIFEST,manifest); jsonfile(tree,'main-computer-install.json',manifest)
        put(tree,'documents/report.txt',name.encode())
        put(tree,'runtime/state/identity.secret',name.encode())
        put(tree,'runtime/onlyoffice/workbooks/changed.xlsx',name.encode())
        db=next((tree/N.BASE).glob('*/'+N.DB_NAME))
        with closing(sqlite3.connect(db)) as c,c:
            c.execute('INSERT INTO exports_v1 VALUES(?,?,?,?,?,?,?,?)',('a'*32,'owner','hash','a.xlsx',None,None,1,'completed'))
            if name=='new': c.execute('INSERT INTO exports_v1 VALUES(?,?,?,?,?,?,?,?)',('b'*32,'owner','hash2','b.xlsx',b'pending',b'{}',1,'reserved'))
        if name=='old': put(tree,'documents/deleted.txt',b'do not resurrect')
        else: put(tree,'documents/after-upgrade.txt',b'new document')
        db=tree/'runtime/state/other.sqlite3'
        with closing(sqlite3.connect(db)) as c,c:
            c.execute('CREATE TABLE items (id INTEGER PRIMARY KEY, value TEXT)');c.execute('INSERT INTO items VALUES (1,?)',(name,))
    old=U.read_json(previous/S.MANIFEST); new=U.read_json(root/S.MANIFEST)
    def policy(tree):
        return {'schema':1,'mode':'hardened','primary':'debug','gateway_domain':'debug','roots':{'debug':str(root)},'fingerprint':{'mcel_apps/example/application.js':U.sha(tree/'mcel_apps/example/application.js')}}
    jsonfile(home,'policy.json',policy(root))
    for path in (instance/'manifests/main-computer-install.json',home/'.main-computer-tools/manifests/example-debug.json'):
        U.atomic_json(path,new)
    jsonfile(archive,journal.name,{'schema':'mc.install-upgrade.v1','id':'a'*32,'root':str(root),'status':'INSTALLED_AWAITING_VERIFICATION','financial_replay':False,'previous':str(previous),'mode':'debug','previous_venv':old['venv_root'],'new_venv':new['venv_root'],'previous_gateway_policy':policy(previous),'previous_external_manifests':{str(instance/'manifests/main-computer-install.json'):old}})
    put(home,'dev/documents/untouched.txt',b'dev')
    return root,previous,journal


def metadata_env(home,monkeypatch):
    monkeypatch.setattr(Path,'home',lambda:home)
    monkeypatch.delenv('MAIN_COMPUTER_ONLYOFFICE_STORAGE_ROOT',raising=False)
    monkeypatch.setattr(D,'state_path',lambda *a:home/'gateway')
    monkeypatch.setattr(D,'read_policy',lambda *a:U.read_json(home/'policy.json'))
    @contextmanager
    def lock(state): yield
    monkeypatch.setattr(T,'transition_lock',lock)
    monkeypatch.setattr(T,'private_write',lambda state,name,value:U.atomic_json(home/'policy.json',value))


@pytest.fixture
def setup(tmp_path,monkeypatch):
    metadata_env(tmp_path,monkeypatch)
    root,old,journal=fixture(tmp_path)
    return root,old,journal,S.WindowsMetadata(root),Offline()


def test_preview_is_readonly_and_uses_immediate_previous(setup):
    root,old,journal,meta,life=setup
    p=S.plan(root); meta.capture(p)
    assert S.summary(p)['writes'] is False
    assert p['target_build']=='1'*32 and p['current_build']=='2'*32
    assert life.stops==0 and not (root/U.PENDING).exists()
    assert not (U.install_archive_root(root)/'upgrade.active').exists()


def test_rollback_preserves_latest_data_and_registered_authorities(setup):
    root,old,journal,meta,life=setup
    db=next((root/N.BASE).glob('*/'+N.DB_NAME)); before=N.logical_digest(db)
    result=S.apply(root,life,meta)
    assert result['startup_verified'] and life.stops==life.starts==1
    assert (root/'mcel_apps/example/application.js').read_bytes()==b'old'
    assert (root/'documents/report.txt').read_bytes()==b'new'
    assert (root/'documents/after-upgrade.txt').read_bytes()==b'new document'
    assert not (root/'documents/deleted.txt').exists()
    assert (root/'runtime/state/identity.secret').read_bytes()==b'new'
    assert N.logical_digest(db)==before and before['rows']==2
    with closing(sqlite3.connect(root/'runtime/state/other.sqlite3')) as c:
        assert c.execute('SELECT value FROM items').fetchall()==[('new',)]
    assert M.validate_installed(root)['status']=='PASS'
    assert U.read_json(root/S.MANIFEST)['venv_root'].endswith('venv-old')
    assert (Path(result['displaced'])/'mcel_apps/example/application.js').read_bytes()==b'new'
    assert (old/'documents/deleted.txt').read_bytes()==b'do not resurrect'
    assert (Path.home()/'dev/documents/untouched.txt').read_bytes()==b'dev'
    assert D.read_policy(None)['fingerprint']['mcel_apps/example/application.js']==U.sha(root/'mcel_apps/example/application.js')
    assert not (root/U.PENDING).exists()


def test_tampered_historical_package_refused_before_stop(setup):
    root,old,journal,meta,life=setup
    put(old,'mcel_apps/example/application.js',b'tamper')
    with pytest.raises(RuntimeError,match='PACKAGE_HASH_MISMATCH'): S.apply(root,life,meta)
    assert life.stops==0


def test_changed_migration_implementation_with_same_declared_contract_admitted(setup):
    root,old,journal,meta,life=setup
    rel=S.CONTRACT[0]
    update_contract(old,rel,(old/rel).read_bytes()+b'\n# diagnostic-only change\n')
    assert S.plan(root)['target_contract']==S.C.declaration()
    assert life.stops==0


def test_future_revision_receipt_refused_before_stop(setup):
    root,old,journal,meta,life=setup
    receipt=U.read_json(root/M.RECEIPT);receipt['stores'][0]['migration']['to_revision']=99;U.atomic_json(root/M.RECEIPT,receipt)
    record=U.read_json(root/S.MANIFEST);record['install_migration_receipt_sha256']=U.sha(root/M.RECEIPT)
    U.atomic_json(root/S.MANIFEST,record);U.atomic_json(root/'main-computer-install.json',record)
    with pytest.raises(RuntimeError,match='REVISION_INCOMPATIBLE'): S.apply(root,life,meta)
    assert life.stops==0


def test_actual_future_database_refused_without_rewind(setup,monkeypatch):
    root,old,journal,meta,life=setup
    db=next((root/N.BASE).glob('*/'+N.DB_NAME))
    registry=N.REGISTRY+(Migration(2,'future-index',('CREATE INDEX exports_owner ON exports_v1(owner)',),(("SELECT count(*) FROM sqlite_master WHERE name='exports_owner'",1),)),)
    from main_computer.bootstrap.install_migrations import migrate
    migrate(db,registry)
    digest=U.sha(db)
    with pytest.raises(RuntimeError,match='FUTURE_STORE_REVISION'): S.apply(root,life,meta)
    assert U.sha(db)==digest and life.stops==life.starts==1


def test_unregistered_database_schema_change_refused(setup):
    root,old,journal,meta,life=setup
    db=root/'runtime/state/other.sqlite3'
    with closing(sqlite3.connect(db)) as c,c: c.execute('ALTER TABLE items ADD COLUMN revision INTEGER')
    with pytest.raises(RuntimeError,match='UNREGISTERED_DATABASE_SCHEMA_CHANGED'): S.apply(root,life,meta)
    assert (root/'mcel_apps/example/application.js').read_bytes()==b'new'
    assert life.starts==1


def test_missing_old_environment_refused_before_stop(setup):
    root,old,journal,meta,life=setup
    Path(U.read_json(old/S.MANIFEST)['venv_python']).unlink()
    with pytest.raises(RuntimeError,match='ENVIRONMENT_UNAVAILABLE'): S.apply(root,life,meta)
    assert life.stops==0


def test_pending_recovery_blocks_before_stop(setup):
    root,old,journal,meta,life=setup
    (U.install_archive_root(root)/'upgrade.active').write_text('another transaction')
    with pytest.raises(RuntimeError,match='OTHER_OPERATION_PENDING'): S.apply(root,life,meta)
    assert life.stops==0


@pytest.mark.parametrize('phase',['after-displace','after-publish','after-metadata'])
def test_interrupted_swaps_recover_original_current_tree(setup,phase):
    root,old,journal,meta,life=setup
    # BaseException deliberately bypasses the normal exception rollback path.
    def crash(p):
        if p==phase: raise KeyboardInterrupt('interruption')
    with pytest.raises(KeyboardInterrupt): S.apply(root,life,meta,checkpoint=crash)
    assert not life.active
    assert S.recover(root,None,None,pid_alive=lambda _:False)['status']=='COMMITTING'
    S.recover(root,life,meta,execute=True,pid_alive=lambda _:False)
    assert (root/'mcel_apps/example/application.js').read_bytes()==b'new'
    assert (root/'documents/after-upgrade.txt').read_bytes()==b'new document'
    assert D.read_policy(None)['fingerprint']['mcel_apps/example/application.js']==U.sha(root/'mcel_apps/example/application.js')
    assert not (U.install_archive_root(root)/'upgrade.active').exists()
    assert life.active


def test_committed_rollback_recovery_does_not_reverse_published_tree(setup):
    root,old,journal,meta,life=setup
    def crash(p):
        if p=='after-commit': raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt): S.apply(root,life,meta,checkpoint=crash)
    S.recover(root,life,meta,execute=True,pid_alive=lambda _:False)
    assert (root/'mcel_apps/example/application.js').read_bytes()==b'old'
    assert life.active


def test_failed_start_after_commit_preserves_selected_data(setup):
    root,old,journal,meta,life=setup
    def fail(): raise RuntimeError('startup failed')
    life.start=fail
    with pytest.raises(RuntimeError,match='startup failed'): S.apply(root,life,meta)
    assert (root/'mcel_apps/example/application.js').read_bytes()==b'old'
    assert (root/'documents/after-upgrade.txt').read_bytes()==b'new document'
    assert not (U.install_archive_root(root)/'upgrade.active').exists()


def test_cli_preview_and_apply(setup,monkeypatch,tmp_path,capsys):
    root,old,journal,meta,life=setup
    monkeypatch.chdir(tmp_path)
    kwargs={'lifecycle_factory':lambda *a:life,'metadata_factory':lambda *a:meta}
    assert install_rollback.main(['--mode','debug'],**kwargs)==0
    preview=capsys.readouterr().out
    for phase in ('preview','resolve-installation','rollback-preflight','verify-current-package',
                  'verify-predecessor-package','verify-package-hashes','compare-migration-contracts',
                  'validate-gateway-registration'):
        assert f'BEGIN stage={phase}' in preview and f'PASS stage={phase}' in preview
    assert f'root={root}' in preview and f'root={old}' in preview
    assert 'PROGRESS stage=verify-package-hashes' in preview
    assert 'BEGIN stage=stop-selected-installation' not in preview
    assert life.stops==0
    assert install_rollback.main(['--root',str(root),'--apply'],**kwargs)==0
    applied=capsys.readouterr().out
    for phase in ('stop-selected-installation','inventory-current-data','validate-data-compatibility',
                  'copy-predecessor-software','carry-current-data-and-acls','retain-displaced-software',
                  'publish-rollback-tree','publish-gateway-registration','start-and-verify-rolled-back-installation'):
        assert f'BEGIN stage={phase}' in applied and f'PASS stage={phase}' in applied
    assert life.starts==1
    assert len(list((tmp_path/'runtime/reports/install-recovery').glob('rollback-*.json')))==2


def test_real_process_exit_after_displace_recovers(setup):
    root,old,journal,meta,life=setup
    checkout=Path(S.__file__).resolve().parents[2]
    code = '''import os, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()/'tests'))
from pytest import MonkeyPatch
from test_install_software_rollback import metadata_env, Offline, S
home = Path(sys.argv[1]); root=Path(sys.argv[2]); mp=MonkeyPatch()
metadata_env(home,mp)
def checkpoint(phase):
    if phase=='after-displace': os._exit(73)
S.apply(root,Offline(),S.WindowsMetadata(root),checkpoint=checkpoint)
'''
    child=subprocess.run([sys.executable,'-c',code,str(Path.home()),str(root)],cwd=checkout,capture_output=True,text=True)
    assert child.returncode==73, f'exit={child.returncode}\nstdout={child.stdout}\nstderr={child.stderr}'
    assert not root.exists()
    life.active=False
    assert S.recover(root,None,None)['status']=='COMMITTING'
    S.recover(root,life,meta,execute=True)
    assert (root/'documents/after-upgrade.txt').read_bytes()==b'new document'
    assert (root/'mcel_apps/example/application.js').read_bytes()==b'new'
    assert life.starts==1


def test_foreign_manifest_not_modified(setup):
    root,old,journal,meta,life=setup
    shared=Path.home()/'instance/manifests/main-computer-install.json'
    foreign={'mode':'unleashed','install_root':str(Path.home()/'dev'),'sentinel':'preserve'}
    U.atomic_json(shared,foreign)
    S.apply(root,life,meta)
    assert U.read_json(shared)==foreign


def test_rollback_refuses_live_sidecar(setup):
    root,old,journal,meta,life=setup
    db=next((root/N.BASE).glob('*/'+N.DB_NAME))
    put(db.parent,db.name+'-wal',b'not safe to discard')
    with pytest.raises(RuntimeError,match='SIDECAR_PRESENT'): S.apply(root,life,meta)
    assert (db.parent/(db.name+'-wal')).read_bytes()==b'not safe to discard'
    assert (root/'mcel_apps/example/application.js').read_bytes()==b'new'


def test_progress_heartbeat_names_blocked_file_and_stops(monkeypatch):
    import threading
    events = []
    beat = threading.Event()
    def emit(self, event, frame):
        events.append((event, frame.copy()))
        if event == 'RUNNING' and frame['current'] == 'example.py':
            beat.set()
    monkeypatch.setattr(S._Progress, 'emit', emit)
    with S.progress_session(interval=0.01), S.step('preview'):
        with S.step('verify-package-hashes', total=2):
            S.item_begin('example.py')
            assert beat.wait(3), 'heartbeat did not identify blocked file'
            S.item_done()
        with pytest.raises(RuntimeError, match='fixture'):
            with S.step('failure'):
                raise RuntimeError('fixture')
    matching = [frame for event,frame in events if event=='RUNNING' and frame['current']=='example.py']
    assert matching and matching[0]['name']=='verify-package-hashes'
    assert matching[0]['completed']==0 and matching[0]['total']==2
    assert any(event=='FAILED' and frame['name']=='failure' for event,frame in events)
    assert not any(t.name=='rollback-progress' for t in threading.enumerate())



def update_contract(tree, rel, content):
    # Model a legitimate retained package with a different source encoding
    # or a pre-migration build, not tampering with an existing manifest.
    inv = U.old_inventory(tree)
    build = U.read_json(tree/S.BUILD)
    if content is None:
        (tree/rel).unlink()
        del inv[rel]
        del build['files'][rel]
    else:
        put(tree,rel,content)
        inv[rel] = build['files'][rel] = U.sha(tree/rel)
    U.atomic_json(tree/S.BUILD,build)
    inv[S.BUILD] = U.sha(tree/S.BUILD)
    U.write_inventory(tree,inv)


def test_pre_migration_predecessor_refused_without_full_scan(setup,monkeypatch):
    root,old,journal,meta,life=setup
    update_contract(old,S.C.PATH,None)
    update_contract(old,S.CONTRACT[0],None)
    def forbidden(*a,**k):
        pytest.fail('expensive package verification reached for unsupported predecessor')
    monkeypatch.setattr(S,'package',forbidden)
    with pytest.raises(RuntimeError,match='PREDECESSOR_MIGRATION_CONTRACT_ABSENT.*not-in-package-inventory'):
        S.apply(root,life,meta)
    assert life.stops==0


def test_changed_contract_refused_without_full_scan(setup,monkeypatch):
    import json
    root,old,journal,meta,life=setup
    value=S.C.declaration();value['owners'][S.C.OWNER]['history'][0]['checksum']='0'*64
    update_contract(old,S.C.PATH,json.dumps(value).encode())
    monkeypatch.setattr(S,'package',lambda *a:pytest.fail('full scan should not run'))
    with pytest.raises(RuntimeError,match='DATA_CONTRACT_INCOMPATIBLE'):
        S.plan(root)
    assert life.stops==0


def test_equivalent_windows_source_encoding_admitted(setup):
    root,old,journal,meta,life=setup
    rel=S.CONTRACT[0]
    raw=S.normalized_source((old/rel).read_bytes())
    update_contract(old,rel,b'\xef\xbb\xbf'+raw.replace(b'\n',b'\r\n'))
    p=S.plan(root)
    assert p['target_package'][rel]==U.sha(old/rel)
    assert p['target_package'][rel]!=p['current_package'][rel]
    assert life.stops==0


def test_contract_raw_tamper_refused_even_when_encoding_equivalent(setup):
    root,old,journal,meta,life=setup
    rel=S.CONTRACT[0]
    raw=S.normalized_source((old/rel).read_bytes())
    put(old,rel,b'\xef\xbb\xbf'+raw.replace(b'\n',b'\r\n'))
    with pytest.raises(RuntimeError,match='PACKAGE_HASH_MISMATCH'):
        S.plan(root)
    assert life.stops==0


def advance_receipts(setup, monkeypatch, *, reverse='index'):
    """Exercise the real owner and ledger with a disposable revision-two schema.

    No artificial revision is shipped in the production registry. The index
    is regenerable, so its removal has no effect on receipt semantics.
    """
    import json
    root,old,journal,meta,life=setup
    first=N.REGISTRY[0]
    check=(("SELECT count(*) FROM sqlite_master WHERE name='exports_owner' AND type='index'",1),)
    absent=((check[0][0],0),)
    second=Migration(2,'disposable-owner-index',('CREATE INDEX exports_owner ON exports_v1(owner)',),check)
    registry=(first,second)
    if reverse=='index':
        reverses=(ReverseMigration(2,second.checksum,('DROP INDEX exports_owner',),check,absent),)
    elif reverse=='destructive':
        reverses=(ReverseMigration(2,second.checksum,('DROP INDEX exports_owner','DELETE FROM exports_v1'),check,absent),)
    elif reverse=='precondition':
        reverses=(ReverseMigration(2,second.checksum,('DROP INDEX exports_owner',),(("SELECT count(*) FROM exports_v1",0),),absent),)
    else:
        reverses=()
    monkeypatch.setattr(N,'REGISTRY',registry)
    monkeypatch.setattr(N,'REVERSE_REGISTRY',reverses)
    update_contract(root,S.C.PATH,json.dumps(S.C.declaration()).encode())
    receipt=U.read_json(root/M.RECEIPT)
    for row in receipt['stores']:
        db=root/row['path']
        before=N.logical_digest(db); digest=U.sha(db)
        result=migrate(db,registry)
        row.update(before_sha256=digest,after_sha256=U.sha(db),migration=result,before_rows=before,after_rows=N.logical_digest(db))
    U.atomic_json(root/M.RECEIPT,receipt)
    current=U.read_json(root/S.MANIFEST)
    current['install_migration_receipt_sha256']=U.sha(root/M.RECEIPT)
    for path in (root/S.MANIFEST,root/'main-computer-install.json',*meta.paths(current)):
        U.atomic_json(path,current)
    return root/receipt['stores'][0]['path'],first


def test_registered_reverse_migration_rolls_back_software_and_current_rows(setup,monkeypatch):
    root,old,journal,meta,life=setup
    db,first=advance_receipts(setup,monkeypatch)
    before=N.logical_digest(db); original=U.sha(db)
    assert S.summary(S.plan(root))['migration_compatibility']=={'owner':S.C.OWNER,'current_revision':2,'target_revision':1,'cold_store_validation_required':True}
    result=S.apply(root,life,meta)
    assert result['startup_verified'] and life.starts==life.stops==1
    assert U.sha(Path(result['displaced'])/db.relative_to(root))==original
    assert N.logical_digest(db)==before and before['rows']==2
    assert (root/'documents/after-upgrade.txt').read_bytes()==b'new document'
    receipt=U.read_json(root/M.RECEIPT)
    assert receipt['stores'][0]['migration']['reverted']==[2]
    assert receipt['stores'][0]['before_rows']==receipt['stores'][0]['after_rows']==before
    with closing(sqlite3.connect(db)) as c:
        assert c.execute('SELECT revision FROM mc_schema_migrations').fetchall()==[(1,)]
        assert c.execute("SELECT count(*) FROM sqlite_master WHERE name='exports_owner'").fetchone()==(0,)
        assert c.execute("SELECT workbook,state FROM exports_v1 WHERE state='reserved'").fetchone()==(b'pending','reserved')
    # Run the old owner's validation at its own declared revision.
    monkeypatch.setattr(N,'REGISTRY',(first,)); monkeypatch.setattr(N,'REVERSE_REGISTRY',())
    assert M.validate_installed(root,prestart=True)['status']=='PASS'
    assert all(U.read_json(path)==U.read_json(root/S.MANIFEST) for path in meta.paths(U.read_json(root/S.MANIFEST)))
    # A subsequent forward migration must converge without replay.
    monkeypatch.setattr(N,'REGISTRY',(first,Migration(2,'disposable-owner-index',('CREATE INDEX exports_owner ON exports_v1(owner)',),(("SELECT count(*) FROM sqlite_master WHERE name='exports_owner' AND type='index'",1),))))
    assert migrate(db,N.REGISTRY)['applied']==[2]
    assert N.logical_digest(db)==before


def test_unregistered_reverse_refused_before_scan_or_stop(setup,monkeypatch):
    root,old,journal,meta,life=setup
    db,_=advance_receipts(setup,monkeypatch,reverse='none')
    original=U.sha(db)
    monkeypatch.setattr(S,'package',lambda *a:pytest.fail('full scan must not run'))
    with pytest.raises(RuntimeError,match='REVERSE_MIGRATION_NOT_REGISTERED.*revisions=\\[2\\]'):
        S.apply(root,life,meta)
    assert life.stops==0 and U.sha(db)==original


@pytest.mark.parametrize('reverse,error',[('destructive','REVERSE_DATA_PRESERVATION_FAILED'),('precondition','VALIDATION_FAILED')])
def test_unsafe_registered_reverse_never_publishes(setup,monkeypatch,reverse,error):
    root,old,journal,meta,life=setup
    db,_=advance_receipts(setup,monkeypatch,reverse=reverse)
    original=U.sha(db); witness=N.logical_digest(db)
    with pytest.raises(RuntimeError,match=error): S.apply(root,life,meta)
    assert U.sha(db)==original and N.logical_digest(db)==witness
    assert (root/'mcel_apps/example/application.js').read_bytes()==b'new'
    assert not (root/U.PENDING).exists() and life.stops==life.starts==1
    work=next(U.install_archive_root(root).glob('software-rollback-*'))
    assert U.read_json(work/'journal.json')['status']=='ABORTED'
    # Even the staged database rolled back its failed transaction.
    assert N.logical_digest(work/'stage'/db.relative_to(root))==witness
    with closing(sqlite3.connect(work/'stage'/db.relative_to(root))) as c:
        assert c.execute('SELECT revision FROM mc_schema_migrations ORDER BY revision').fetchall()==[(1,),(2,)]


@pytest.mark.parametrize('phase',['after-displace','after-publish','after-metadata','after-commit'])
def test_reverse_migration_interrupted_swap_recovers_correct_revision(setup,monkeypatch,phase):
    root,old,journal,meta,life=setup
    db,_=advance_receipts(setup,monkeypatch); original=U.sha(db); witness=N.logical_digest(db)
    def crash(p):
        if p==phase: raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt): S.apply(root,life,meta,checkpoint=crash)
    S.recover(root,life,meta,execute=True,pid_alive=lambda _:False)
    committed=phase=='after-commit'
    assert N.logical_digest(db)==witness
    assert (root/'mcel_apps/example/application.js').read_bytes()==(b'old' if committed else b'new')
    with closing(sqlite3.connect(db)) as c:
        assert c.execute('SELECT max(revision) FROM mc_schema_migrations').fetchone()==(1 if committed else 2,)
    if not committed: assert U.sha(db)==original
    assert not (root/U.PENDING).exists() and life.active


def test_certified_legacy_v1_bridge_and_unknown_legacy_refusal(setup,monkeypatch):
    import hashlib
    root,old,journal,meta,life=setup
    # Model the exact allowlisted historical bytes in a portable fixture. The
    # actual shipped fingerprints are independently fixed in the source.
    pins={rel:hashlib.sha256(S.C.normalized((old/rel).read_bytes())).hexdigest() for rel in S.CONTRACT}
    monkeypatch.setattr(S.C,'LEGACY_SOURCES',pins)
    update_contract(old,S.C.PATH,None)
    assert S.plan(root)['target_contract']==S.C.declaration()
    update_contract(old,S.CONTRACT[0],b'unknown historical code')
    monkeypatch.setattr(S,'package',lambda *a:pytest.fail('full scan must not run'))
    with pytest.raises(RuntimeError,match='UNCERTIFIED_LEGACY_CONTRACT'):
        S.plan(root)


def test_shipped_contract_must_match_registry(tmp_path):
    root=tmp_path/'payload';root.mkdir()
    value=S.C.declaration();value['owners'][S.C.OWNER]['revision']=99
    jsonfile(root,S.C.PATH,value)
    with pytest.raises(RuntimeError,match='CONTRACT_REGISTRY_DRIFT'):
        M.run(root,root)
    assert not (root/M.PENDING).exists()


@pytest.mark.skipif(os.name != 'nt', reason='requires native Windows DACL APIs')
def test_rollback_carry_directory_acls_native_long_paths(setup, monkeypatch):
    from main_computer import auth_windows_acl as A, auth_bootstrap as auth
    root, old, journal, meta, life = setup
    secret = root/'runtime/state/private'
    A.create_private_directory(secret, auth._sid())
    nested = secret/('x'*60)/('y'*60)
    os.makedirs(U.windows_long_path(nested), exist_ok=True)
    with open(U.windows_long_path(nested/'credential.bin'), 'wb') as f:
        f.write(b'keep')
    witnesses = {str(p.relative_to(root)): A.directory_security_signature(p)
                 for p in (root, root/'runtime', secret, nested.parent, nested)}
    original = subprocess.run
    def guarded(args, *a, **kw):
        if isinstance(args, (list,tuple)) and Path(args[0]).name.lower() in ('powershell.exe','pwsh.exe'):
            pytest.fail(f'Unexpected PowerShell ACL copy: {args}')
        return original(args,*a,**kw)
    original_copy = U.copy_directory_acls
    def native_only(*a, **kw):
        with monkeypatch.context() as m:
            m.setattr(subprocess,'run',guarded)
            return original_copy(*a,**kw)
    monkeypatch.setattr(U,'copy_directory_acls',native_only)
    result = S.apply(root,life,meta)
    assert result['startup_verified']
    assert all(A.directory_security_signature(root/rel)==sig for rel,sig in witnesses.items())
    with open(U.windows_long_path(nested/'credential.bin'),'rb') as f:
        assert f.read()==b'keep'
