"""Conservative managed recovery inventory and verified duplicate archive retirement.

The moved tree is authoritative for rollback. A safety zip is expendable only
when its entire payload is still present byte-for-byte in its paired tree,
and it is not the immediate predecessor. Never retire historical user data,
external backups, or Python environments based only on age.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import stat
import threading
import time
from uuid import uuid4
import zipfile

from . import data_recovery as R, upgrade as U, software_rollback as S
from .install_root import install_archive_root, managed_installs_root, windows_long_path

SCHEMA = 'mc.install-recovery-cleanup.v1'
COMPLETE = 'INSTALLED_AWAITING_VERIFICATION'
HEX = r'[0-9a-f]{32}'


class Progress:
    def __init__(self, action):
        self.action, self.current, self.count = action, 'initializing', 0
        self.start = time.monotonic()
        self.done = threading.Event()
    def emit(self, kind):
        print(f'MC {self.action} {kind} elapsed={time.monotonic()-self.start:.1f}s '
              f'completed={self.count} current={self.current}', flush=True)
    def update(self, current):
        self.current = str(current); self.count += 1
        if self.count == 1 or self.count % 250 == 0:
            self.emit('PROGRESS')
    def phase(self, current):
        self.current = str(current); self.emit('BEGIN')
    def __enter__(self):
        def beat():
            while not self.done.wait(10): self.emit('RUNNING')
        self.thread = threading.Thread(target=beat, daemon=True)
        self.thread.start(); self.emit('BEGIN'); return self
    def __exit__(self, typ, value, tb):
        self.done.set(); self.thread.join(); self.emit('FAILED' if typ else 'PASS')


def checked(path):
    path = Path(path).absolute()
    if '..' in path.parts: raise RuntimeError(f'CLEANUP_UNSAFE_PATH: {path}')
    U.check_ancestry(path)
    return path


def status(path):
    try:
        s = os.lstat(windows_long_path(path))
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(s.st_mode) or getattr(s, 'st_file_attributes', 0) & 0x400:
        raise RuntimeError(f'CLEANUP_UNSAFE_PATH: {path}')
    if not (stat.S_ISDIR(s.st_mode) or stat.S_ISREG(s.st_mode)):
        raise RuntimeError(f'CLEANUP_UNSAFE_PATH: {path}')
    return s


def regular(path):
    checked(path); s = status(path)
    if s is None or not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
        raise RuntimeError(f'CLEANUP_REGULAR_SINGLE_LINK_FILE_REQUIRED: {path}')
    return s


def sig(s):
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink)


def read_record(path):
    regular(path)
    value = U.read_json(path)
    if not isinstance(value, dict): raise RuntimeError(f'CLEANUP_INVALID_RECORD: {path}')
    return value


def measure(path, progress):
    """Logical bytes only. Never follow reparse points, links or special files."""
    stack = [path]; total = count = 0; issues = []
    while stack:
        item = stack.pop(); progress.update(item)
        try:
            s = status(item)
            if s is None: raise FileNotFoundError(str(item))
            if stat.S_ISDIR(s.st_mode):
                with os.scandir(windows_long_path(item)) as entries:
                    stack.extend(item / entry.name for entry in entries)
            else:
                total += s.st_size; count += 1
        except (OSError, RuntimeError) as exc:
            issues.append(str(exc))
    return {'logical_bytes':total,'files':count,'complete':not issues,'issues':issues}


def root_context(root):
    root = checked(root)
    if root.parent.resolve() != managed_installs_root().resolve():
        raise RuntimeError('CLEANUP_MANAGED_SLOT_REQUIRED')
    identity = R.identity(root)
    archive = checked(install_archive_root(root))
    current = read_record(root/S.MANIFEST)
    return root, archive, identity, current


def pending(root, archive, *, owned_lock=None):
    paths = [archive/'upgrade.active',root/U.PENDING,root/S.M.PENDING]
    return [str(p) for p in paths if status(checked(p)) is not None and p != owned_lock]


def child_ref(value, archive, suffix):
    if not isinstance(value,str) or not value: return None
    p=Path(value)
    if not p.is_absolute() or p.parent != archive or p.suffix != suffix: return None
    return p


def upgrade_records(root, archive):
    rows={}; issues=[]
    if not archive.is_dir(): return rows,issues
    for p in sorted(archive.glob('upgrade-*.json')):
        try:
            if not re.fullmatch('upgrade-'+HEX+r'\.json',p.name): raise RuntimeError('invalid journal name')
            regular(p)
            _, row=U.journal_for_root(root,p)
            if row.get('financial_replay') is not False: raise RuntimeError('unknown replay policy')
            rows[p]=row
        except (OSError, ValueError, RuntimeError) as exc:
            issues.append(f'{p}: {exc}')
    return rows,issues


def predecessor_protection(current, journals):
    """Retain every package referred to by the current record or its ancestor chain.

    Only the *immediate* pair is protected as a pair; older full trees and
    environments remain protected independently. Other journals remain intact.
    """
    ref=current.get('upgrade_journal')
    if not ref:
        return set(), [] if current.get('install_action')!='upgrade' else ['current upgrade journal missing']
    if not isinstance(ref,str): return set(),['invalid current upgrade journal']
    p=Path(ref)
    if p not in journals: return set(),['current upgrade journal not recognized']
    row=journals[p]
    paths={str(row.get(k)) for k in ('previous','archive') if row.get(k)}
    if row.get('previous'): paths.add(str(Path(row['previous']).with_suffix('.zip')))
    return paths, []


def inventory(root, progress, *, backup_dirs=()):
    root, archive, identity, current = root_context(root)
    progress.phase('read installation and recovery journals')
    journals, issues = upgrade_records(root,archive)
    protected, problems = predecessor_protection(current,journals); issues.extend(problems)
    blockers = pending(root,archive)
    artifacts={}; envs={}; backups={}; pairs={}
    def add(path, kind, reason, **extra):
        path=Path(path).absolute()
        if path in artifacts: return artifacts[path]
        progress.phase(path)
        try:
            checked(path); data=measure(path,progress)
        except (OSError,RuntimeError) as exc:
            data={'logical_bytes':0,'files':0,'complete':False,'issues':[str(exc)]}
        row={'path':str(path),'kind':kind,'disposition':'protected','reason':reason,**data,**extra}
        artifacts[path]=row; return row
    def environment(value, reference):
        if isinstance(value,str) and Path(value).is_absolute():
            envs.setdefault(Path(value),set()).add(str(reference))
    environment(current.get('venv_root'),root/S.MANIFEST)
    def backup_ref(value, reference):
        if isinstance(value,str) and Path(value).is_absolute():
            p=Path(value)
            if re.fullmatch(r'(backup-|\.incomplete-)'+HEX,p.name):
                backups.setdefault(p,set()).add(str(reference))
    for j,row in journals.items():
        for k in ('previous_venv','new_venv'): environment(row.get(k),j)
        z=child_ref(row.get('archive'),archive,'.zip'); moved=child_ref(row.get('previous'),archive,'.moved')
        if z and moved and z.stem==moved.stem:
            pairs.setdefault(z,[]).append((j,row,moved))
    if archive.is_dir():
        for p in sorted(archive.iterdir()):
            if p.suffix=='.moved':
                add(p,'moved-installation','historical software and potentially unique user data')
                try: environment(read_record(p/S.MANIFEST).get('venv_root'),p/S.MANIFEST)
                except (OSError,ValueError,RuntimeError) as exc: issues.append(f'{p}: {exc}')
            elif p.suffix=='.zip':
                row=add(p,'safety-zip','unproven redundancy or immediate predecessor')
                if len(pairs.get(p,[]))==1:
                    j,record,moved=pairs[p][0]
                    row.update(journal=str(j),paired_tree=str(moved))
                    if (record.get('status')==COMPLETE and p not in {Path(x) for x in protected} and moved.is_dir()
                            and row['complete'] and not blockers and not issues):
                        row.update(disposition='candidate-needs-verification',reason='superseded completed upgrade; verify every ZIP entry against retained moved tree')
            elif re.fullmatch(r'(data-recovery-|software-rollback-)'+HEX,p.name):
                row=add(p,'recovery-operation','retained journal, staged or displaced data')
                try:
                    rec=read_record(p/'journal.json'); row['journal_status']=rec.get('status')
                    expected_schema=R.JOURNAL if p.name.startswith('data-recovery-') else S.SCHEMA
                    if (rec.get('schema')!=expected_schema or rec.get('id')!=p.name.rsplit('-',1)[-1]
                            or (rec.get('identity',{}).get('root') if expected_schema==R.JOURNAL else rec.get('root'))!=str(root)):
                        raise RuntimeError('CLEANUP_OPERATION_JOURNAL_IDENTITY_MISMATCH')
                    for k in ('current','target'):
                        if isinstance(rec.get(k),dict): environment(rec[k].get('venv_root'),p/'journal.json')
                    for k in ('backup','partial'): backup_ref(rec.get(k),p/'journal.json')
                except (OSError,ValueError,RuntimeError) as exc: issues.append(f'{p}: {exc}')
            else:
                add(p,'journal-or-unclassified','journal or unknown recovery artifact; never delete automatically')
    for directory in backup_dirs:
        directory=checked(directory)
        if not directory.is_dir(): raise RuntimeError(f'CLEANUP_BACKUP_DIRECTORY_REQUIRED: {directory}')
        for p in directory.iterdir(): backup_ref(str(p),directory)
    for p,refs in sorted(backups.items()):
        # External paths are never deletion targets. Reject overlap with managed
        # storage to avoid double-counting or traversing unrelated state.
        if (p==root or root in p.parents or archive in p.parents or p in root.parents
                or managed_installs_root().parent in p.parents
                or any(p==a or a in p.parents or p in a.parents for a in artifacts)):
            issues.append(f'overlapping backup reference: {p}'); continue
        if p.name.startswith('.incomplete-') and not p.exists() and not p.is_symlink():
            continue  # successfully published backup no longer has a partial directory
        row=add(p,'external-backup' if p.name.startswith('backup-') else 'incomplete-backup',
            'external recovery data; never retire through this command',references=sorted(refs))
        if p.name.startswith('backup-') and p.is_dir():
            try:
                manifest=read_record(p/'manifest.json')
                row['backup_identity']=manifest.get('identity')
                row['manifest_status']=manifest.get('status')
                row['integrity_verified']=False  # inventory is not restore verification
            except (OSError,ValueError,RuntimeError) as exc:
                row['manifest_issue']=str(exc)
    state=Path(current.get('state_root',''))
    if state.is_absolute():
        try:
            checked(state)
            if state.is_dir():
                for p in state.iterdir():
                    if p.name=='venv' or p.name.startswith('venv-'): envs.setdefault(p,set())
        except (OSError,RuntimeError) as exc: issues.append(str(exc))
    for p,refs in sorted(envs.items()):
        if not state.is_absolute() or p.parent!=state:
            issues.append(f'environment outside selected state root (not measured): {p}'); continue
        if p==root or root in p.parents or archive in p.parents:
            issues.append(f'overlapping environment reference: {p}'); continue
        add(p,'python-environment','referenced or unproven environment; never retire by age',references=sorted(refs),active=str(p)==current.get('venv_root'))
    # A partial inventory cannot advertise candidates. Re-evaluate after reading
    # every journal, not just the ones encountered before a candidate.
    if issues or blockers or any(not row['complete'] for row in artifacts.values()):
        for row in artifacts.values():
            if row['disposition']=='candidate-needs-verification':
                row.update(disposition='protected',reason='inventory incomplete or lifecycle operation pending')
    for path,row in artifacts.items():
        if row['disposition']=='candidate-needs-verification':
            try: candidate(root,path)
            except (OSError,ValueError,RuntimeError) as exc:
                row.update(disposition='protected',reason=str(exc))
    rows=list(artifacts.values())
    totals={}
    for row in rows: totals[row['kind']]=totals.get(row['kind'],0)+row['logical_bytes']
    return {'identity':identity,'archive_root':str(archive),'writes':False,'issues':issues,'pending':blockers,
            'inventory_status':'COMPLETE' if not issues and all(r['complete'] for r in rows) else 'INCOMPLETE',
            'complete':not issues and all(r['complete'] for r in rows),'artifacts':rows,'logical_bytes_by_kind':totals,
            'logical_bytes':sum(totals.values()),'potential_duplicate_zip_bytes':sum(r['logical_bytes'] for r in rows if r['disposition']=='candidate-needs-verification'),
            'size_note':'Logical bytes, not allocated disk blocks; hard-linked files may be counted more than once. External backup discovery is limited to journals and explicit directories.'}


def candidate(root, path, *, lock=None):
    root,archive,identity,current=root_context(root)
    path=checked(path)
    if path.parent!=archive or path.suffix!='.zip': raise RuntimeError('CLEANUP_DIRECT_SAFETY_ZIP_REQUIRED')
    if pending(root,archive,owned_lock=lock): raise RuntimeError('CLEANUP_LIFECYCLE_PENDING')
    journals,issues=upgrade_records(root,archive)
    protected,problems=predecessor_protection(current,journals)
    if any(r.get('status') not in {COMPLETE,'RESTORED_PRESTART','FAILED_BEFORE_REPLACEMENT'} for r in journals.values()):
        raise RuntimeError('CLEANUP_UNFINISHED_UPGRADE_JOURNAL')
    if issues or problems: raise RuntimeError(f'CLEANUP_JOURNAL_INVENTORY_UNPROVEN: {issues+problems}')
    for work in archive.iterdir():
        if not re.fullmatch(r'(data-recovery-|software-rollback-)'+HEX,work.name): continue
        rec=read_record(work/'journal.json')
        expected=R.JOURNAL if work.name.startswith('data-recovery-') else S.SCHEMA
        terminal=({'BACKUP_COMMITTED','RESTORE_COMMITTED','RESTORE_ABORTED','FAILED_BEFORE_REPLACEMENT'}
                  if expected==R.JOURNAL else {'COMMITTED','ABORTED'})
        if (rec.get('schema')!=expected or rec.get('id')!=work.name.rsplit('-',1)[-1]
                or (rec.get('identity',{}).get('root') if expected==R.JOURNAL else rec.get('root'))!=str(root)
                or rec.get('status') not in terminal):
            raise RuntimeError(f'CLEANUP_UNFINISHED_OR_UNKNOWN_RECOVERY_OPERATION: {work}')
    if path in {Path(x) for x in protected}: raise RuntimeError('CLEANUP_IMMEDIATE_PREDECESSOR_PROTECTED')
    matches=[(j,r) for j,r in journals.items() if child_ref(r.get('archive'),archive,'.zip')==path]
    if len(matches)!=1: raise RuntimeError('CLEANUP_UNIQUE_COMPLETED_UPGRADE_REQUIRED')
    j,r=matches[0]
    moved=child_ref(r.get('previous'),archive,'.moved')
    if (r.get('status')!=COMPLETE or not moved or moved.stem!=path.stem or r.get('mode')!=identity['mode']):
        raise RuntimeError('CLEANUP_UNIQUE_COMPLETED_UPGRADE_REQUIRED')
    checked(moved)
    if not moved.is_dir(): raise RuntimeError('CLEANUP_RETAINED_TREE_MISSING')
    # Never accept a fabricated pair with no actual historical install record.
    old=read_record(moved/S.MANIFEST)
    if (old.get('install_root')!=str(root) or old.get('mode')!=identity['mode'] or
            old.get('instance_name')!=identity['instance']):
        raise RuntimeError('CLEANUP_RETAINED_TREE_IDENTITY_MISMATCH')
    return path,moved,j


def verify_duplicate(path,moved,progress):
    progress.phase('verify every safety ZIP entry against '+str(moved))
    initial=sig(regular(path)); seen=set(); witnesses={}
    with zipfile.ZipFile(windows_long_path(path)) as z:
        for entry in z.infolist():
            name=R.safe_relative(entry.filename)
            if entry.is_dir() or name.casefold() in seen or stat.S_ISLNK(entry.external_attr >> 16):
                raise RuntimeError(f'CLEANUP_UNSAFE_OR_DUPLICATE_ZIP_ENTRY: {name}')
            seen.add(name.casefold()); source=moved/name; progress.update(source)
            before=sig(regular(source))
            if before[2]!=entry.file_size: raise RuntimeError(f'CLEANUP_ZIP_PAYLOAD_DIFFERS: {name}')
            with z.open(entry) as a, open(windows_long_path(source),'rb') as b:
                if hashlib.file_digest(a,'sha256').digest()!=hashlib.file_digest(b,'sha256').digest():
                    raise RuntimeError(f'CLEANUP_ZIP_PAYLOAD_DIFFERS: {name}')
            if sig(regular(source))!=before: raise RuntimeError(f'CLEANUP_RETAINED_FILE_CHANGED: {name}')
            witnesses[source]=before
    if not seen or sig(regular(path))!=initial: raise RuntimeError('CLEANUP_EMPTY_OR_CHANGED_ZIP')
    # Recheck all filesystem identities after the complete stream comparison.
    for source,before in witnesses.items():
        if sig(regular(source))!=before: raise RuntimeError(f'CLEANUP_RETAINED_FILE_CHANGED: {source}')
    return {'entries_verified':len(seen),'logical_bytes':initial[2],'signature':initial}


def cleanup(root,path,progress,*,apply=False):
    path,moved,j=candidate(root,path)
    result={'path':str(path),'retained_tree':str(moved),'upgrade_journal':str(j),'writes':False}
    if not apply:
        verified=verify_duplicate(path,moved,progress)
        return {**result,'entries_verified':verified['entries_verified'],'logical_bytes':verified['logical_bytes'],'status':'ELIGIBLE'}
    archive=j.parent; lock=archive/'upgrade.active'; journal=archive/('cleanup-'+uuid4().hex+'.json')
    record={'schema':SCHEMA,'root':str(root),'pid':os.getpid(),'path':str(path),'retained_tree':str(moved),
            'upgrade_journal':str(j),'status':'PREPARING','started_at':R.now()}
    U.atomic_json(journal,record)
    with lock.open('x',encoding='utf-8') as f:
        f.write(str(journal)); f.flush(); os.fsync(f.fileno())
    progress.phase('exclusive lifecycle claim '+str(journal))
    print(f'MC RECOVERY CLEANUP journal={journal}',flush=True)
    try:
        if candidate(root,path,lock=lock)!=(path,moved,j): raise RuntimeError('CLEANUP_PLAN_CHANGED')
        verified=verify_duplicate(path,moved,progress)
        if candidate(root,path,lock=lock)!=(path,moved,j): raise RuntimeError('CLEANUP_PLAN_CHANGED')
        record.update(status='VERIFIED',entries_verified=verified['entries_verified'],logical_bytes=verified['logical_bytes'])
        U.atomic_json(journal,record)
        if sig(regular(path))!=verified['signature']: raise RuntimeError('CLEANUP_ZIP_CHANGED_BEFORE_DELETE')
        progress.phase('remove verified redundant ZIP '+str(path))
        os.unlink(windows_long_path(path))
        record.update(status='COMMITTED',finished_at=R.now()); U.atomic_json(journal,record)
    except Exception as exc:
        record.update(status='ABORTED' if path.exists() else 'DELETE_OUTCOME_REQUIRES_REVIEW',error=str(exc),finished_at=R.now())
        U.atomic_json(journal,record)
        if record['status']!='ABORTED': raise
        if lock.read_text(encoding='utf-8')==str(journal): lock.unlink()
        raise
    if lock.read_text(encoding='utf-8')!=str(journal): raise RuntimeError('CLEANUP_LOCK_CHANGED')
    lock.unlink()
    return {**result,'writes':True,'status':'COMMITTED','cleanup_journal':str(journal),'entries_verified':verified['entries_verified'],'logical_bytes_removed':verified['logical_bytes']}


def recover(root,progress,*,apply=False,pid_alive=U.installer_pid_alive):
    root,archive,_,_=root_context(root); lock=archive/'upgrade.active'; regular(lock)
    j=Path(lock.read_text(encoding='utf-8'))
    if j.parent!=archive or not re.fullmatch('cleanup-'+HEX+r'\.json',j.name): raise RuntimeError('CLEANUP_NOT_OWNED_LOCK')
    r=read_record(j)
    if r.get('schema')!=SCHEMA or r.get('root')!=str(root) or not isinstance(r.get('pid'),int) or r['pid']<=0:
        raise RuntimeError('CLEANUP_INVALID_RECOVERY_JOURNAL')
    if pid_alive(r['pid']): raise RuntimeError('CLEANUP_OWNER_STILL_RUNNING')
    p=child_ref(r.get('path'),archive,'.zip')
    if not p: raise RuntimeError('CLEANUP_INVALID_RECOVERY_JOURNAL')
    if pending(root,archive,owned_lock=lock): raise RuntimeError('CLEANUP_OTHER_LIFECYCLE_PENDING')
    result={'journal':str(j),'zip_present':status(p) is not None,'previous_status':r.get('status'),'writes':False}
    if apply:
        # No retry or further deletion. The only possible destructive operation
        # was a single file unlink; report the observed outcome and release lock.
        with R.recovery_claim(archive/'cleanup-recover.active'):
            if lock.read_text(encoding='utf-8')!=str(j) or read_record(j)!=r:
                raise RuntimeError('CLEANUP_LOCK_CHANGED')
            if pid_alive(r['pid']) or pending(root,archive,owned_lock=lock):
                raise RuntimeError('CLEANUP_OTHER_LIFECYCLE_PENDING')
            result['zip_present']=status(p) is not None
            r.update(status='RECOVERED',zip_present=result['zip_present'],recovered_at=R.now())
            U.atomic_json(j,r); lock.unlink(); result['writes']=True
    return result
