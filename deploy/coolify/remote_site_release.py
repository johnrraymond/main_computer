"""Bounded remote release protocol. Stdlib-only worker executed on the SSH host.
No Docker commands, volume adoption, recursive deletion or arbitrary file writes.
"""
from __future__ import annotations
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import zipfile

MAX_BYTES = 32 * 1024 * 1024
MAX_FILES = 1000
ID = re.compile(r'[a-z0-9][a-z0-9-]{1,62}[a-z0-9]\Z')
HEX = re.compile(r'[a-f0-9]{64}\Z')
TOKEN = re.compile(r'[a-f0-9]{32}\Z')
SEGMENT = re.compile(r'[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}\Z')
PRIVATE = re.compile(r'(?:^|[-_.])(secret|credentials?|private|password|token|backup|config)(?:[-_.]|$)', re.I)
ROOT_FILES = {'index.html','style.css','script.js','runtime.js','favicon.ico'}
PUBLIC_EXT = {'.html','.htm','.css','.js','.mjs','.json','.png','.jpg','.jpeg','.gif','.webp','.avif','.svg','.ico','.woff','.woff2','.ttf','.otf','.mp4','.webm','.mp3','.ogg','.wav'}
RUNTIME = '.main-computer/runtime/app.py'
MARKER = '.main-computer/remote-release.json'
MANAGED = {RUNTIME, 'site.json'}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def public_path(name):
    parts = name.split('/')
    if not all(SEGMENT.fullmatch(p) and not p.endswith('.') and p.lower() not in {'site.json','builder.json','publish-manifest.json','publish-manifest.staged.json'} and not re.search(r'\.(?:sqlite3?|db)(?:$|[-.])',p,re.I) for p in parts):
        return False
    if len(parts)==1:
        return name in ROOT_FILES
    return (parts[0] in {'assets','blog','src','data'} and Path(name).suffix.lower() in PUBLIC_EXT
            and (parts[0]!='data' or len(parts)>=3 and parts[1]=='public')
            and (name=='src/content/runtime-config.js' or not any(PRIVATE.search(p) for p in parts)))


def admitted(name):
    return name in MANAGED or public_path(name)


def hashes(files):
    return {name:sha(data) for name,data in sorted(files.items())}


def digest(rows):
    return sha(json.dumps(rows,sort_keys=True,separators=(',',':')).encode())


def validated_hashes(rows):
    check(isinstance(rows,dict) and 0<len(rows)<=MAX_FILES and {'index.html',*MANAGED}<=rows.keys(), 'Invalid release inventory')
    check(all(isinstance(k,str) and admitted(k) and isinstance(v,str) and HEX.fullmatch(v) for k,v in rows.items()),'Invalid release member')
    check(len({k.casefold() for k in rows})==len(rows),'Ambiguous release paths')
    return rows


def zip_bytes(files):
    validated_hashes(hashes(files))
    check(sum(map(len,files.values()))<=MAX_BYTES,'Release exceeds byte budget')
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for name,data in sorted(files.items()):z.writestr(name,data)
    return out.getvalue()


def unpack(data, expected):
    check(len(data)<=MAX_BYTES+1024*1024,'Archive exceeds byte budget')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos=z.infolist()
        check(0<len(infos)<=MAX_FILES and sum(i.file_size for i in infos)<=MAX_BYTES,'Archive exceeds resource budget')
        check(all(admitted(i.filename) and not i.is_dir() and ((i.external_attr>>16)&0o170000) in (0,stat.S_IFREG) for i in infos),'Unadmitted archive member')
        check(len({i.filename.casefold() for i in infos})==len(infos),'Duplicate archive path')
        files={i.filename:z.read(i) for i in infos}
    rows=validated_hashes(hashes(files));check(digest(rows)==expected,'Archive digest mismatch')
    return files


_MOUNTS = None


def mount_paths():
    # Same-device bind mounts are not reliably detectable with ismount().
    # Linux mountinfo provides authoritative mountpoint paths in this namespace.
    path=Path('/proc/self/mountinfo')
    check(path.is_file(),'Remote mount ownership evidence unavailable')
    result=set()
    for line in path.read_text(encoding='utf-8').splitlines():
        field=line.split(' ')[4]
        result.add(re.sub(r'\\([0-7]{3})',lambda m:chr(int(m[1],8)),field))
    return result


def checked_path(base, name, *, directory=False):
    """Reject symlinks, junctions, hardlinks and nested mount paths."""
    p=base/name
    for part in reversed((p,*p.parents)):
        if part==base or not part.is_relative_to(base):continue
        check(not part.is_symlink() and not getattr(part,'is_junction',lambda:False)(),'Linked release path refused')
        if part.exists():
            check(part.stat().st_dev==base.stat().st_dev and not os.path.ismount(part) and (_MOUNTS is None or str(part) not in _MOUNTS),'Mounted release path refused')
            if part!=p or directory:check(part.is_dir(),'Release directory collision')
            else:check(part.is_file() and part.stat().st_nlink==1,'Nonregular or shared release file refused')
    check(p.resolve()==p.absolute(),'Indirect release path refused')
    return p


def atomic(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.ws-release-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data);f.flush();os.fsync(f.fileno())
        os.chmod(tmp,0o644)
        os.replace(tmp,path)
        if os.name!='nt':
            fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(fd)
            finally:os.close(fd)
    finally:
        Path(tmp).unlink(missing_ok=True)


def file_hash(path):
    if not path.exists():return None
    check(path.stat().st_size<=MAX_BYTES,'Managed file exceeds budget')
    return sha(path.read_bytes())


def read_marker(target):
    p=checked_path(target,MARKER)
    if not p.exists():return None
    check(p.stat().st_size<=512*1024,'Invalid release marker size')
    row=json.loads(p.read_text(encoding='utf-8'))
    check(isinstance(row,dict) and set(row)=={'site','owner','receipt','digest','files','state'} and ID.fullmatch(row['site']) and TOKEN.fullmatch(row['owner']) and TOKEN.fullmatch(row['receipt']) and HEX.fullmatch(row['digest']) and row['state'] in ('pending','complete'),'Invalid release marker')
    check(digest(validated_hashes(row['files']))==row['digest'],'Invalid marker inventory')
    return row


def observe(target, site, owner, receipt, expected):
    if not target.exists():return {'state':'absent'}
    row=read_marker(target)
    if not row or row['site']!=site or row['owner']!=owner:return {'state':'foreign'}
    if row['receipt']!=receipt or row['digest']!=expected:return {'state':'different-release'}
    matches=all(file_hash(checked_path(target,n))==h for n,h in row['files'].items())
    return {'state':'complete' if matches and row['state']=='complete' else 'partial'}


def prepare_install(target, site, owner, receipt, expected, files):
    rows=hashes(files);check(digest(validated_hashes(rows))==expected,'Release digest mismatch')
    old=None
    if target.exists():
        old=read_marker(target)
        check(old and old['site']==site and old['owner']==owner and old['state']=='complete','Existing remote directory is not a completed owned release; review required')
        check(old['receipt']!=receipt,'Receipt already executed; inspect instead')
        for name,h in old['files'].items():check(file_hash(checked_path(target,name))==h,'Existing managed file drift; review required')
    # Preflight every path before touching the remote target. Unknown files and
    # directories are not removed, adopted or overwritten, even under assets/.
    for name in rows:
        p=checked_path(target,name) if target.exists() else target/name
        check(not p.exists() or old and name in old['files'],'Unowned remote file collision')
    return old,rows


def install(target, site, owner, receipt, expected, files, prepared=None):
    old,rows=prepare_install(target,site,owner,receipt,expected,files) if prepared is None else prepared
    if not target.exists():target.mkdir(mode=0o755)
    marker=checked_path(target,MARKER)
    row={'site':site,'owner':owner,'receipt':receipt,'digest':expected,'files':rows,'state':'pending'}
    atomic(marker,json.dumps(row,sort_keys=True).encode())
    for name,data in sorted(files.items()):
        p=checked_path(target,name)
        prior=old['files'].get(name) if old else None
        check(file_hash(p)==prior,'Remote managed file changed during installation')
        atomic(p,data)
    if old:
        for name in sorted(old['files'].keys()-rows.keys()):
            p=checked_path(target,name)
            check(file_hash(p)==old['files'][name],'Removed artifact changed during installation')
            p.unlink()
    check(all(file_hash(checked_path(target,n))==h for n,h in rows.items()),'Installed release mismatch')
    row['state']='complete';atomic(marker,json.dumps(row,sort_keys=True).encode())
    return {'state':'complete'}


def worker(root,site,owner,receipt,expected,mode,data=b''):
    # Linux SSH worker only. Lock the existing parent directory without writing
    # a lock file or creating remote storage during read-only reconciliation.
    import fcntl
    global _MOUNTS
    fd=None
    try:
        try:
            _MOUNTS=mount_paths()
            check(ID.fullmatch(site) and TOKEN.fullmatch(owner) and TOKEN.fullmatch(receipt) and HEX.fullmatch(expected),'Invalid release identity')
            check(mode in ('publish','inspect'),'Invalid release operation')
            check(re.fullmatch(r'/[A-Za-z0-9_-][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_-][A-Za-z0-9_.-]*)*',root),'Unsafe remote root')
            base=Path(root);check(base.is_dir() and base.resolve()==base and not base.is_symlink(),'Remote root must be pre-provisioned and direct')
            fd=os.open(base,os.O_RDONLY|os.O_DIRECTORY)
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            target=checked_path(base,site,directory=True)
            if mode=='inspect':return observe(target,site,owner,receipt,expected)
            files=unpack(data,expected)
            prepared=prepare_install(target,site,owner,receipt,expected,files)
        except Exception:
            # A response from this branch certifies no mutation was attempted.
            # Never use it for errors from the installation stage below.
            if mode=='publish':return {'state':'refused-before-write'}
            raise
        return install(target,site,owner,receipt,expected,files,prepared=prepared)
    finally:
        if fd is not None:os.close(fd)


if __name__=='__main__':
    try:
        args=sys.argv[1:];check(len(args)==6,'Exact worker arguments required')
        data=sys.stdin.buffer.read(MAX_BYTES+1024*1024+1) if args[-1]=='publish' else b''
        print(json.dumps(worker(*args,data=data)),flush=True)
    except Exception as exc:
        # Do not include arbitrary filesystem contents or credentials in logs.
        print(json.dumps({'state':'refused','reason':str(exc) if isinstance(exc,ValueError) else type(exc).__name__}),flush=True)
        sys.exit(1)
