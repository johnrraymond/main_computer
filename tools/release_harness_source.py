"""Bounded working-source witness for instrumentation regression only.

Not a release package manifest. Independent research components and known
local/generated trees are not inputs to the Main Computer harness suite.
Unexpected large inputs, links and I/O errors block the witness, not skip it.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import stat
import time
from tools.release_diagnosis import (MANIFEST_EXCLUDED_DIR_NAMES,
    MANIFEST_EXCLUDED_FILE_NAMES, MANIFEST_EXCLUDED_FILE_SUFFIXES,
    is_manifest_excluded_path, source_manifest_digest)

POLICY='mcel.release-harness-working-source.v4'
WINDOWS=os.name=='nt'
# Instrumentation source roots, derived from the Main Computer export layout.
# Do not traverse arbitrary sibling projects, local environments or reports.
ROOT_EXCLUSIONS=frozenset({'nanojev','game_projects','py2bend'})
SOURCE_ROOTS=frozenset({'.githooks','main_computer','mcel_apps','tools','tests',
                        'scripts','contracts','deploy','docker','pretty_docs'})
ROOT_SOURCE_NAMES=frozenset({'.gitignore','.dockerignore','.gitattributes',
    '.editorconfig','makefile','dockerfile','package.json','package-lock.json',
    'pnpm-lock.yaml','yarn.lock','tsconfig.json','pytest.ini','tox.ini',
    'pipfile','pipfile.lock','uv.lock','poetry.lock','requirements.txt'})
ROOT_SOURCE_SUFFIXES=frozenset({'.py','.pyi','.ps1','.sh','.bat','.cmd',
    '.toml','.yaml','.yml','.ini','.cfg','.md','.js','.mjs','.cjs','.ts',
    '.tsx','.jsx','.css','.html','.sol','.rs','.go','.c','.h','.cpp','.hpp'})


def _root_source_file(name):
    folded=name.casefold()
    return (folded in ROOT_SOURCE_NAMES or folded.startswith('dockerfile.')
            or (folded.startswith(('requirements','constraints')) and folded.endswith('.txt'))
            or Path(folded).suffix in ROOT_SOURCE_SUFFIXES)


def _generated_dir(name):
    folded=name.casefold()
    return (folded in DIR_EXCLUSIONS or folded.endswith('.egg-info')
            or folded.startswith(('.venv-','.venv_','venv-','venv_')))

DIR_EXCLUSIONS=frozenset(n.casefold() for n in MANIFEST_EXCLUDED_DIR_NAMES) | {'node_modules','.egg-info','chat_console_shared_variables','spreadsheets','.foundationdb','env','.eggs','htmlcov','.main-computer','.main_computer'}
PATH_EXCLUSIONS={('contracts','out'),('contracts','broadcast'),('deploy','local-platform','generated')}
MAX_BYTES=512*1024*1024
MAX_FILES=30000
MAX_DIRS=15000
TIME_LIMIT=120
PROCESS_TIMEOUT=150


def _fail_walk(exc):
    raise exc


def _safe_stat(path, *, directory=False):
    st=path.lstat()
    if (getattr(st,'st_file_attributes',0) & 0x400 or stat.S_ISLNK(st.st_mode)
            or not (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode))):
        raise ValueError('SOURCE_LINK_OR_SPECIAL_FILE: '+str(path.name))
    return st


def _identity(st):
    return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns


def _check_identity(before, after, relative, stage, *, cross_api=False):
    # Windows lstat and fstat can disagree on ctime (creation vs change
    # timestamp). Compare ctime within each API, not across the two APIs.
    fields=('device','inode','size','mtime_ns','ctime_ns')
    left, right=_identity(before), _identity(after)
    if cross_api and WINDOWS:
        fields, left, right=fields[:4], left[:4], right[:4]
    changed=[field for field,a,b in zip(fields,left,right) if a!=b]
    if changed:
        raise ValueError(f'SOURCE_CHANGED_DURING_SCAN: {relative.as_posix()} stage={stage} fields={",".join(changed)}')


def scan(root, *, progress=print, max_bytes=MAX_BYTES, max_files=MAX_FILES,
         max_dirs=MAX_DIRS, time_limit=TIME_LIMIT, progress_interval=2,
         include_file_digests=False, include_path=None, full_manifest=False):
    root=Path(root).resolve(strict=True)
    start=time.monotonic(); last=start; rows=[]; total=0; dirs=0; excluded=0; outside_root=[]
    def tick(path, *, force=False):
        nonlocal last
        now=time.monotonic()
        if now-start>time_limit:
            raise ValueError('SOURCE_SCAN_TIME_LIMIT: '+path)
        if force or now-last>=progress_interval:
            progress(f'RC01 SOURCE files={len(rows)} dirs={dirs} bytes={total} pruned={excluded} current={path!r}')
            last=now
    scope = "full-portable-manifest" if full_manifest else f"{POLICY} source_roots={sorted(SOURCE_ROOTS)} excluded_components={sorted(ROOT_EXCLUSIONS)}"
    progress(f'RC01 SOURCE scope={scope} max_bytes={max_bytes} max_files={max_files} deadline={time_limit}s')
    for cur, names, files in os.walk(root,topdown=True,onerror=_fail_walk,followlinks=False):
        base=Path(cur); rel=base.relative_to(root); dirs+=1
        if dirs>max_dirs: raise ValueError('SOURCE_DIRECTORY_LIMIT')
        tick(rel.as_posix())
        kept=[]
        for name in sorted(names):
            child=rel/name; parts=tuple(p.casefold() for p in child.parts)
            if (not full_manifest and len(parts)==1 and parts[0] not in SOURCE_ROOTS):
                outside_root.append(child.as_posix()+'/'); excluded+=1; continue
            if ((name in MANIFEST_EXCLUDED_DIR_NAMES if full_manifest else
                    (_generated_dir(name) or parts[:1] in {(x,) for x in ROOT_EXCLUSIONS}
                    or parts in PATH_EXCLUSIONS)) or is_manifest_excluded_path(child)):
                excluded+=1; continue
            _safe_stat(root/child,directory=True)
            kept.append(name)
        names[:]=kept
        for name in sorted(files):
            path=base/name; relative=path.relative_to(root)
            if not full_manifest and len(relative.parts)==1 and not _root_source_file(name):
                outside_root.append(relative.as_posix()); excluded+=1; continue
            if (name in MANIFEST_EXCLUDED_FILE_NAMES or path.suffix.lower() in MANIFEST_EXCLUDED_FILE_SUFFIXES
                    or is_manifest_excluded_path(relative)):
                excluded+=1; continue
            if include_path is not None and not include_path(relative):
                excluded+=1; continue
            if len(rows)>=max_files: raise ValueError('SOURCE_FILE_LIMIT')
            st=_safe_stat(path)
            if total+st.st_size>max_bytes:
                raise ValueError(f'SOURCE_BYTE_LIMIT: {relative.as_posix()} size={st.st_size} already_read={total}')
            tick(relative.as_posix(),force=st.st_size>=8*1024*1024)
            h=hashlib.sha256(); count=0
            with path.open('rb') as stream:
                opened=os.fstat(stream.fileno())
                _check_identity(st,opened,relative,'open',cross_api=True)
                for chunk in iter(lambda:stream.read(1024*1024),b''):
                    count+=len(chunk); total+=len(chunk)
                    if count>st.st_size or total>max_bytes:
                        raise ValueError(f'SOURCE_CHANGED_DURING_SCAN: {relative.as_posix()} stage=read-size')
                    h.update(chunk); tick(relative.as_posix())
                finished=os.fstat(stream.fileno())
                _check_identity(opened,finished,relative,'handle-after-read')
            if count!=st.st_size:
                raise ValueError(f'SOURCE_CHANGED_DURING_SCAN: {relative.as_posix()} stage=byte-count')
            _check_identity(st,_safe_stat(path),relative,'path-after-read')
            rows.append({'path':relative.as_posix(),'bytes':count,'sha256':h.hexdigest()})
    if not rows and not full_manifest: raise ValueError('EMPTY_HARNESS_SOURCE')
    rows.sort(key=lambda x:x['path'])
    tick('complete',force=True)
    manifest={'file_count':len(rows),'total_bytes':total,'files':rows}
    if full_manifest:
        return manifest
    return {'policy':POLICY,'digest':source_manifest_digest(manifest),'file_count':len(rows),'total_bytes':total,
            'directory_count':dirs,'pruned_count':excluded,'excluded_components':sorted(ROOT_EXCLUSIONS),
            'source_roots':sorted(SOURCE_ROOTS),'outside_root_entries':sorted(outside_root),
            **({'file_digests':{row['path']:row['sha256'] for row in rows}} if include_file_digests else {})}


def child(output):
    try:
        row=scan(Path.cwd(),progress=lambda x:print(x,flush=True))
        row['status']='PASS'
    except (OSError,ValueError) as exc:
        row={'policy':POLICY,'status':'BLOCKED','reason':str(exc)}
        print('RC01 SOURCE BLOCKED '+str(exc),flush=True)
    Path(output).write_text(json.dumps(row),encoding='utf-8')
    return 0 if row['status']=='PASS' else 2
