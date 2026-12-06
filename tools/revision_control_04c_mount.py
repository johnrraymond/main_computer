"""Guarded surgical enrollment of REVCTRL-04C in shared MCEL authorities."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

ROOT=Path(__file__).resolve().parents[1]
MANIFEST=Path('tools/fixtures/revision_control_04c_mount/edits.json')


def prepare(root):
    root=Path(root).resolve()
    spec=json.loads((root/MANIFEST).read_text(encoding='utf-8'))
    if spec.get('schema')!='revctrl04c.mount.v1':raise RuntimeError('Invalid mount schema')
    changes=[]
    for item in spec['files']:
        path=root/item['path'];original=path.read_bytes();text=original.decode('utf-8');newline='\r\n' if '\r\n' in text else '\n'
        if newline=='\r\n' and '\n' in text.replace('\r\n',''):raise RuntimeError(f'MOUNT_REFUSED_MIXED_LINE_ENDINGS {item["path"]}')
        normalized=text.replace('\r\n','\n');updated=normalized
        for n,edit in enumerate(item['edits'],1):
            before,after=edit['before'],edit['after']
            if updated.count(after)==1:continue
            count=updated.count(before)
            if count!=1:raise RuntimeError(f'MOUNT_REFUSED_SOURCE_DRIFT {item["path"]} hunk={n} expected=one observed={count} expected_sha256={hashlib.sha256(before.encode()).hexdigest()} expected_anchor={before[:220]!r}')
            updated=updated.replace(before,after,1)
        if path.suffix=='.py':compile(updated,str(path),'exec')
        if path.suffix=='.json':json.loads(updated)
        changes.append((path,original,updated.replace('\n',newline).encode('utf-8')))
    return changes


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--check',action='store_true');args=p.parse_args(argv)
    try:
        changes=prepare(ROOT)
        for path,old,new in changes:print('REVCTRL-04C', 'CHANGE' if old!=new else 'UNCHANGED',path.relative_to(ROOT))
        if args.check:print('REVCTRL-04C MOUNT PREFLIGHT PASS');return 0
        # No mutation before every shared anchor was checked. Verify no concurrent edit before publication.
        if any(path.read_bytes()!=old for path,old,_ in changes):raise RuntimeError('MOUNT_REFUSED_CONCURRENT_EDIT')
        for path,old,new in changes:
            if new==old:continue
            if path.read_bytes()!=old:raise RuntimeError(f'MOUNT_REFUSED_CONCURRENT_EDIT {path}')
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
                temp=Path(f.name);f.write(new);f.flush();os.fsync(f.fileno())
            try:os.chmod(temp,path.stat().st_mode);os.replace(temp,path)
            finally:temp.unlink(missing_ok=True)
        print('REVCTRL-04C MOUNT APPLIED');return 0
    except (RuntimeError,OSError,ValueError,SyntaxError) as exc:
        print('REVCTRL-04C MOUNT BLOCKED',exc);return 2

if __name__=='__main__':raise SystemExit(main())
