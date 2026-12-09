"""Disposable recovery inventory, exact duplicate retirement, refusal and lock recovery."""
from pathlib import Path
import os
import subprocess
import zipfile
import pytest
from main_computer.bootstrap import recovery_inventory as I, upgrade as U, software_rollback as S
from tools import install_recovery_inventory, install_recovery_cleanup
from test_install_software_rollback import fixture, metadata_env


class Quiet:
    def phase(self, current): pass
    def update(self, current): pass


@pytest.fixture
def history(tmp_path,monkeypatch):
    metadata_env(tmp_path,monkeypatch)
    root,old,j=fixture(tmp_path)
    archive=j.parent
    import shutil
    older=archive/'older.moved'; shutil.copytree(old,older)
    # Real safety ZIP writer. Keep a unique historical document in the full tree.
    (older/'documents/unique.txt').write_text('historical user data',encoding='utf-8')
    z=older.with_suffix('.zip')
    from main_computer.bootstrap.install_root import write_install_root_archive
    write_install_root_archive(older,z)
    immediate=old.with_suffix('.zip'); write_install_root_archive(old,immediate)
    current=U.read_json(j); current['archive']=str(immediate); U.atomic_json(j,current)
    earlier=archive/('upgrade-'+'b'*32+'.json')
    U.atomic_json(earlier,{**current,'id':'b'*32,'archive':str(z),'previous':str(older)})
    return root,old,immediate,older,z,earlier


def test_inventory_counts_and_protects_dependencies(history,tmp_path):
    root,old,immediate,older,z,j=history
    backup=tmp_path/'backups'/('backup-'+'c'*32); backup.mkdir(parents=True)
    (backup/'manifest.json').write_text('{}',encoding='utf-8')
    op=j.parent/('data-recovery-'+'c'*32); op.mkdir()
    U.atomic_json(op/'journal.json',{'schema':I.R.JOURNAL,'id':'c'*32,'identity':I.R.identity(root),'status':'BACKUP_COMMITTED','backup':str(backup),'partial':str(backup.with_name('.incomplete-'+'c'*32))})
    result=I.inventory(root,Quiet(),backup_dirs=[backup.parent]); rows={r['path']:r for r in result['artifacts']}
    assert result['complete'] and not result['writes']
    assert rows[str(z)]['disposition']=='candidate-needs-verification'
    assert rows[str(immediate)]['disposition']=='protected'
    assert rows[str(older)]['disposition']=='protected'
    assert rows[str(backup)]['kind']=='external-backup'
    env=[r for r in rows.values() if r['kind']=='python-environment']
    assert len(env)==2 and sum(r['active'] for r in env)==1 and all(r['references'] for r in env)
    assert result['potential_duplicate_zip_bytes']==z.stat().st_size
    assert result['logical_bytes']==sum(r['logical_bytes'] for r in rows.values())


def test_preview_and_actual_retirement_preserve_tree_and_journal(history):
    root,old,immediate,older,z,j=history
    original=U.sha(z); retained=U.sha(older/'documents/unique.txt'); journal_hash=U.sha(j)
    preview=I.cleanup(root,z,Quiet()); assert preview['status']=='ELIGIBLE' and not preview['writes'] and U.sha(z)==original
    out=I.cleanup(root,z,Quiet(),apply=True)
    assert out['status']=='COMMITTED' and out['writes'] and not z.exists()
    assert U.sha(older/'documents/unique.txt')==retained and U.sha(j)==journal_hash
    assert old.exists() and immediate.exists() and not (j.parent/'upgrade.active').exists()
    assert U.read_json(Path(out['cleanup_journal']))['status']=='COMMITTED'


@pytest.mark.parametrize('which',['immediate','tree','foreign','unregistered'])
def test_refuse_non_candidates(history,tmp_path,which):
    root,old,immediate,older,z,j=history
    other=tmp_path/'foreign.zip'; other.write_bytes(b'foreign')
    unknown=z.with_name('unknown.zip'); unknown.write_bytes(b'unknown')
    p={'immediate':immediate,'tree':older,'foreign':other,'unregistered':unknown}[which]
    with pytest.raises(RuntimeError): I.cleanup(root,p,Quiet(),apply=True)
    assert p.exists() and z.exists()


def test_changed_payload_refused(history):
    root,old,immediate,older,z,j=history
    (older/'documents/unique.txt').write_text('different',encoding='utf-8')
    with pytest.raises(RuntimeError,match='PAYLOAD_DIFFERS'): I.cleanup(root,z,Quiet(),apply=True)
    assert z.exists() and not (j.parent/'upgrade.active').exists()


def test_path_traversal_entry_refused(history):
    root,old,immediate,older,z,j=history
    with zipfile.ZipFile(z,'a') as zip: zip.writestr('../foreign.txt','not allowed')
    with pytest.raises(RuntimeError,match='INVALID_PATH_COMPONENT'): I.cleanup(root,z,Quiet(),apply=True)
    assert z.exists()


def test_pending_lock_refuses_cleanup_and_marks_inventory(history):
    root,old,immediate,older,z,j=history
    lock=j.parent/'upgrade.active'; lock.write_text(str(j),encoding='utf-8')
    result=I.inventory(root,Quiet()); assert result['pending'] and result['potential_duplicate_zip_bytes']==0
    with pytest.raises(RuntimeError,match='LIFECYCLE_PENDING'): I.cleanup(root,z,Quiet(),apply=True)
    assert z.exists() and lock.read_text(encoding='utf-8')==str(j)


def test_interrupted_cleanup_lock_recovery_does_not_delete(history,monkeypatch):
    root,old,immediate,older,z,j=history
    lock=j.parent/'upgrade.active'; journal=j.parent/('cleanup-'+'d'*32+'.json')
    U.atomic_json(journal,{'schema':I.SCHEMA,'root':str(root),'pid':123,'status':'VERIFIED','path':str(z)})
    lock.write_text(str(journal),encoding='utf-8')
    with pytest.raises(RuntimeError,match='OWNER_STILL_RUNNING'): I.recover(root,Quiet(),apply=True,pid_alive=lambda _:True)
    assert I.recover(root,Quiet(),pid_alive=lambda _:False)['zip_present'] and lock.exists()
    assert I.recover(root,Quiet(),apply=True,pid_alive=lambda _:False)['writes']
    assert z.exists() and not lock.exists()


def test_reparse_or_symlink_never_followed(history,tmp_path):
    root,old,immediate,older,z,j=history
    target=tmp_path/'outside'; target.mkdir(); (target/'secret').write_bytes(b'x'*1000)
    link=older/'link'
    if os.name=='nt':
        subprocess.run(['cmd.exe','/d','/c','mklink','/J',str(link),str(target)],check=True,capture_output=True)
    else:
        link.symlink_to(target,target_is_directory=True)
    result=I.inventory(root,Quiet()); assert not result['complete']
    row=next(r for r in result['artifacts'] if r['path']==str(older)); assert any('UNSAFE_PATH' in issue for issue in row['issues'])
    assert result['potential_duplicate_zip_bytes']==0


def test_cli_report_and_progress(history,tmp_path,monkeypatch,capsys):
    root,old,immediate,older,z,j=history
    monkeypatch.chdir(tmp_path)
    assert install_recovery_inventory.main(['--mode','debug'])==0
    assert 'MC RECOVERY INVENTORY BEGIN' in capsys.readouterr().out
    assert install_recovery_cleanup.main(['--root',str(root),'--candidate',str(z)])==0
    assert 'verify every safety ZIP entry' in capsys.readouterr().out
    assert z.exists()
    reports=list((tmp_path/'runtime/reports/install-recovery').glob('*.json')); assert len(reports)==2


def test_unfinished_recovery_without_lock_blocks_retirement(history):
    root,old,immediate,older,z,j=history
    op=j.parent/('software-rollback-'+'e'*32); op.mkdir()
    U.atomic_json(op/'journal.json',{'schema':S.SCHEMA,'id':'e'*32,'root':str(root),'status':'COMMITTING'})
    assert I.inventory(root,Quiet())['potential_duplicate_zip_bytes']==0
    with pytest.raises(RuntimeError,match='UNFINISHED_OR_UNKNOWN_RECOVERY_OPERATION'):
        I.cleanup(root,z,Quiet(),apply=True)
    assert z.exists()


def test_hardlinked_zip_refused(history):
    root,old,immediate,older,z,j=history
    alias=z.with_name('alias.zip'); os.link(z,alias)
    with pytest.raises(RuntimeError,match='SINGLE_LINK_FILE_REQUIRED'):
        I.cleanup(root,z,Quiet(),apply=True)
    assert z.exists() and alias.exists()


def test_real_process_exit_after_unlink_releases_only_owned_lock(history):
    import sys
    root,old,immediate,older,z,j=history
    home=Path.home(); checkout=Path(I.__file__).resolve().parents[2]
    code = r"""
import os,sys
from pathlib import Path
from pytest import MonkeyPatch
sys.path.insert(0,str(Path.cwd()/'tests'))
from test_install_software_rollback import metadata_env
from test_install_recovery_inventory import Quiet
from main_computer.bootstrap import recovery_inventory as I
from main_computer.bootstrap.install_root import windows_long_path
home,root,z=map(Path,sys.argv[1:]); mp=MonkeyPatch(); metadata_env(home,mp)
original=os.unlink
# Terminate immediately after the actual destructive operation, before the
# journal can be committed. Nothing else is removed by this hook.
def unlink(path,*args,**kwargs):
    result=original(path,*args,**kwargs)
    if os.fspath(path)==windows_long_path(z): os._exit(74)
    return result
os.unlink=unlink
I.cleanup(root,z,Quiet(),apply=True)
"""
    result=subprocess.run([sys.executable,'-c',code,str(home),str(root),str(z)],cwd=checkout,capture_output=True,text=True)
    assert result.returncode==74, result.stdout+'\n'+result.stderr
    assert not z.exists() and older.is_dir() and immediate.is_file()
    lock=j.parent/'upgrade.active'; assert lock.exists()
    preview=I.recover(root,Quiet()); assert not preview['zip_present'] and not preview['writes']
    result=I.recover(root,Quiet(),apply=True)
    assert result['writes'] and not lock.exists() and older.is_dir() and immediate.is_file()
