"""Resume a failed-start rollback using real production storage and journal."""
from pathlib import Path
from uuid import uuid4
import pytest
from main_computer.bootstrap import software_rollback as S, upgrade as U, data_recovery as R
from tools import verify_debug_setup as F
from test_install_software_rollback import fixture, metadata_env
from test_install_data_recovery import Offline


@pytest.mark.parametrize('defect', [None, 'changed-sheet', 'changed-displaced', 'uncommitted',
                                  'pending', 'wrong-source', 'native-fail', 'changed-backup', 'wrong-preview'])
def test_resume_revert(tmp_path, monkeypatch, defect):
    metadata_env(tmp_path, monkeypatch)
    root, previous, source = fixture(tmp_path)
    a = R.read_json(previous / S.BUILD)['build_id']
    b = R.read_json(root / S.BUILD)['build_id']
    monkeypatch.setattr(F, 'REPO', tmp_path)
    exe = tmp_path / 'Setup.exe'; exe.write_bytes(b'executable')
    reports = tmp_path / 'runtime/reports/setup-functional'
    paths = tmp_path / 'runtime/reports/setup-path-verification'
    c = F.Campaign(exe, root, reports, tmp_path / 'backups')
    c.record.update(initial_build=a, install_path_exercised=False, distinct_builds_exercised=True)
    original, modified, latest = (c.contents(v) for v in ('original','modified','post-upgrade'))
    hashes = c.stage('create-fixtures', lambda: c.create(original))
    def path_report(op, **kw):
        ident = uuid4().hex
        p = paths / (ident + '.json')
        U.atomic_json(p, {'schema':'mc.setup-path-verification.v1', 'mode':'debug', 'operation':op,
                         'setup':str(exe), 'setup_sha256':R.sha(exe), 'run_id':ident,
                         'financial_replay':False, 'release_approval':False,
                         'started_at':c.record['stages'][-1]['started_at'], 'finished_at':F.now(), **kw})
        c.record['stages'][-1]['path_report'] = str(p)
    def backup_stage():
        # Real backup payload, prior Setup dispatch represented by its receipt.
        backup = R.backup_create(root, c.backup_dest, Offline())['backup']
        c.record['verified_backup'] = backup
        path_report('backup', status='PASS', setup_exit_code=0, before_build=a, after_build=a, verified_backup=backup)
        return backup
    backup = c.stage('backup', backup_stage)
    c.stage('modify-and-delete', lambda: c.change(original, modified, delete_sheet=True))
    def restore_stage():
        R.restore_apply(root, Path(backup), Offline())
        path_report('restore', status='FAIL', setup_exit_code=1, before_build=a, backup_path=backup)
        raise RuntimeError('failed native verifier')
    with pytest.raises(RuntimeError, match='failed native verifier'):
        c.stage('restore', restore_stage)
    c.stage('restore-verification', lambda: {'data_committed':True,'startup_verified':True,'build':a,'restored':hashes})
    def upgrade_stage():
        path_report('upgrade', status='PASS', setup_exit_code=0, before_build=a, after_build=b,
                    upgrade_state_verified=True, migration_verified=True, upgrade_journal=str(source))
        return {'build':b, 'before_build':a, 'fixtures':hashes}
    c.stage('upgrade', upgrade_stage)
    c.stage('edit-after-upgrade', lambda: c.change(original, latest))
    # Exercise compatibility with the original I4A report, which omitted sheet hash.
    for row in c.record['stages']:
        if row['name'] in ('modify-and-delete','edit-after-upgrade'):
            row['result'].pop('spreadsheet_sha256')
    recovery_base = tmp_path / '.main-computer-tools/setup-recovery'
    def recovery_report(status, **kw):
        p = recovery_base / uuid4().hex / 'runtime/reports/install-recovery' / ('rollback-' + uuid4().hex + '.json')
        U.atomic_json(p, {'schema':'mc.install-recovery-command.v1','action':'ROLLBACK','status':status,
                         'financial_replay':False, 'started_at':c.record['stages'][-1]['started_at'],
                         'finished_at':F.now(), **kw})
        return str(p)
    class Failing(Offline):
        def start(self): raise RuntimeError('Command failed: verify-main-computer-installation.ps1')
    def revert_stage():
        preview = S.summary(S.plan(root))
        if defect == 'wrong-preview': preview['target_build'] = 'wrong'
        p = recovery_report('PASS',result=preview)
        try:
            S.apply(root, Failing(), S.WindowsMetadata(root))
        except RuntimeError as exc:
            assert 'verify-main-computer-installation.ps1' in str(exc)
            q = recovery_report('FAIL',error=str(exc))
            path_report('revert', status='FAIL', setup_exit_code=1, before_build=b, recovery_reports=[p,q])
            raise
    with pytest.raises(RuntimeError, match='verify-main-computer-installation.ps1'):
        c.stage('revert', revert_stage)
    c.record.update(status='FAIL',error='SETUP_PATH_FAILED'); c.save()
    journal = next(R.install_archive_root(root).glob('software-rollback-*/journal.json'))
    j = R.read_json(journal)
    assert j['status']=='COMMITTED' and j['startup_verified'] is False
    if defect == 'changed-sheet': (root/c.paths['spreadsheets']).write_bytes(b'changed')
    if defect == 'changed-displaced': (journal.parent/'displaced'/c.paths['spreadsheets']).write_bytes(b'changed')
    if defect in ('uncommitted','wrong-source'):
        # Keep timestamp in the original operation interval to test semantic checks.
        import os
        st = journal.stat()
        U.atomic_json(journal,{**j, **({'status':'ABORTED'} if defect=='uncommitted' else {'source_journal':str(tmp_path/'foreign')})})
        os.utime(journal, ns=(st.st_atime_ns, st.st_mtime_ns))
    if defect == 'pending': (root/R.PENDING).write_text('{}')
    if defect == 'changed-backup': (Path(backup)/'data/documents'/c.paths['documents'].name).write_bytes(b'changed')
    calls = []
    def native(self, build):
        calls.append('native'); assert build == a
        if defect == 'native-fail': raise RuntimeError('RESUME_NATIVE_VERIFICATION_FAILED')
        return 'native-fixture'
    def invoke(self, op, **kw):
        calls.append(op)
        assert op == 'Upgrade'
        U.atomic_json(root/S.BUILD, {'build_id':b})
        return {'before_build':a}
    monkeypatch.setattr(F.Campaign,'verify_native',native)
    monkeypatch.setattr(F.Campaign,'invoke',invoke)
    if defect:
        with pytest.raises(RuntimeError): F.Campaign.resume(exe,root,reports,c.report).run_resume()
        assert 'Upgrade' not in calls and R.read_json(c.report)['status']=='FAIL'
    else:
        F.Campaign.resume(exe,root,reports,c.report).run_resume()
        assert calls == ['native','Upgrade']
        rec = R.read_json(c.report)
        assert rec['status']=='PASS' and rec['recovered_revert_failure'] and rec['recovered_restore_failure']
        assert rec['all_executable_paths_passed'] is False and rec['final_build']==b
        assert [r['name'] for r in rec['stages'][-3:]] == ['revert-verification','reupgrade','remove-test-fixtures']
        assert not (root/c.paths['spreadsheets']).exists()
        assert R.read_json(journal)==j
    assert (tmp_path/'dev/documents/untouched.txt').read_bytes()==b'dev'
