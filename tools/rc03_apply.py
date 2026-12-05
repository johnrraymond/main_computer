"""Apply the RC03 source transformation, refusing concurrent edits to changed hunks.
No live deployment state is touched. All paths and edits are preflighted first.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import tempfile
import uuid

ROOT=Path(__file__).resolve().parents[1]


def normalized(raw):
    return raw.decode('utf-8-sig').replace('\r\n','\n')


def resolve(root, rel):
    path=root/rel
    if Path(rel).is_absolute() or '..' in Path(rel).parts or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('UNSAFE_PATCH_PATH '+rel)
    if path.is_symlink():raise ValueError('SYMLINK_PATCH_TARGET '+rel)
    return path


def plan(root, entries):
    staged=[]; conflicts=[]
    for entry in entries:
        rel=entry['path'];path=resolve(root,rel);raw=path.read_bytes() if path.is_file() else None
        if 'new' in entry:
            output=entry['new'].encode('utf-8')
            if raw is not None:
                if normalized(raw)==entry['new']:continue
                conflicts.append(rel+' existing new-file target');continue
        else:
            if raw is None:conflicts.append(rel+' missing target');continue
            text=normalized(raw)
            for i,h in enumerate(entry['hunks']):
                old,new=h['old'],h['new']
                if text.count(old)==1:
                    text=text.replace(old,new,1)
                elif text.count(new)==1:continue
                else:conflicts.append(rel+' hunk '+str(i+1));break
            else:
                if text==normalized(raw):continue
                if b'\r\n' in raw and raw.count(b'\r\n')==raw.count(b'\n'):text=text.replace('\n','\r\n')
                output=(b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b'')+text.encode('utf-8')
                staged.append((path,raw,output));continue
            continue
        staged.append((path,raw,output))
    if conflicts:raise ValueError('SOURCE_CONFLICTS (no writes):\n'+'\n'.join(conflicts))
    return staged


def atomic(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.rc03-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:stream.write(data)
        os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)


def apply(root,staged):
    backup=root/'runtime/reports/rc03-source-apply'/uuid.uuid4().hex
    # Guard against an editor changing any source after preflight.
    for path,raw,_ in staged:
        if (path.read_bytes() if path.is_file() else None)!=raw:raise ValueError('SOURCE_CHANGED_AFTER_PREFLIGHT '+str(path))
    backup.mkdir(parents=True)
    for path,raw,_ in staged:
        if raw is not None:atomic(backup/path.relative_to(root),raw)
    (backup/'changes.json').write_text(json.dumps([str(p.relative_to(root)) for p,_,_ in staged],indent=2))
    done=[]
    try:
        for path,raw,output in staged:
            if (path.read_bytes() if path.is_file() else None)!=raw:raise ValueError('SOURCE_CHANGED_DURING_APPLY '+str(path))
            atomic(path,output);done.append((path,raw,output))
    except BaseException:
        for path,raw,output in reversed(done):
            if path.is_file() and path.read_bytes()==output:
                if raw is None:path.unlink()
                else:atomic(path,raw)
        raise
    return backup


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--apply',action='store_true');p.add_argument('--root',type=Path,default=ROOT);a=p.parse_args()
    try:
        root=a.root.resolve(); entries=json.loads((ROOT/'tools/rc03/source-changes.json').read_text(encoding='utf-8'))
        staged=plan(root,entries)
        print('RC03 SOURCE PREFLIGHT PASS files='+str(len(staged)),flush=True)
        for path,_,_ in staged:print('  '+str(path.relative_to(root)),flush=True)
        if a.apply and staged:print('RC03 SOURCE APPLIED backup='+str(apply(root,staged)),flush=True)
        elif a.apply:print('RC03 SOURCE ALREADY APPLIED',flush=True)
        else:print('RC03 SOURCE NO WRITES; use --apply',flush=True)
        return 0
    except (OSError,ValueError) as exc:print('RC03 SOURCE BLOCKED '+str(exc),flush=True);return 1

if __name__=='__main__':raise SystemExit(main())
