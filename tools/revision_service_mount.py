"""Install the narrow REVCTRL-02B1 ingress hook without replacing shared files.

Run from the repository root after applying the source patch. Refuses unknown
handler structure and conflicting literal route ownership; never fuzzes.
"""
from __future__ import annotations

import argparse
import ast
import os
from pathlib import Path
import re
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TARGET = Path('main_computer/viewport_server.py')


def prepare(root):
    path = root / TARGET
    original = path.read_bytes()
    text = original.decode('utf-8')
    newline = '\r\n' if '\r\n' in text else '\n'
    if newline == '\r\n' and '\n' in text.replace('\r\n',''):
        raise RuntimeError('MOUNT_REFUSED_MIXED_LINE_ENDINGS')
    normalized = text.replace('\r\n','\n')
    for other in (root/'main_computer').rglob('*.py'):
        if other.name == 'viewport_routes_revision_service.py' or 'revision_service' in other.parts:
            continue
        # Literal exact singular route claims; plural snapshot routes are not matches.
        if re.search(r'''["']/api/revision(?:/|["'])''', other.read_text(encoding='utf-8',errors='replace')):
            raise RuntimeError(f'MOUNT_REFUSED_ROUTE_COLLISION: {other.relative_to(root)}')
    parsed = ast.parse(normalized)
    classes = [n for n in parsed.body if isinstance(n,ast.ClassDef) and n.name=='ViewportHandler']
    if len(classes)!=1:
        raise RuntimeError('MOUNT_REFUSED_HANDLER')
    klass=classes[0]
    for method in ('GET','POST'):
        lower=method.lower()
        old=(f'    def do_{method}(self) -> None:\n'
             '        from main_computer.hardened_ingress import admit\n'
             f"        if admit(self, '{method}'):\n"
             f'            dispatch_{lower}(self)')
        new=(f'    def do_{method}(self) -> None:\n'
             '        from main_computer.hardened_ingress import admit\n'
             f"        if admit(self, '{method}'):\n"
             '            from main_computer.viewport_routes_revision_service import handle_if_revision\n'
             f"            if not handle_if_revision(self, '{method}'):\n"
             f'                dispatch_{lower}(self)')
        nodes=[n for n in klass.body if isinstance(n,ast.FunctionDef) and n.name==f'do_{method}']
        if len(nodes)!=1:
            raise RuntimeError(f'MOUNT_REFUSED_{method}_HANDLER')
        segment=ast.get_source_segment(normalized,nodes[0])
        if normalized.count(new)==1 and segment==new[4:]:
            continue
        if normalized.count(old)!=1 or segment!=old[4:]:
            raise RuntimeError(f'MOUNT_REFUSED_{method}_ANCHOR')
        normalized=normalized.replace(old,new,1)
        parsed=ast.parse(normalized)
        klass=next(n for n in parsed.body if isinstance(n,ast.ClassDef) and n.name=='ViewportHandler')
    ast.parse(normalized)
    return path,original,normalized.replace('\n',newline).encode('utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    path,old,new=prepare(ROOT)
    if old==new:
        print('REVCTRL-02B1 MOUNT ALREADY_APPLIED'); return
    if args.check:
        print('REVCTRL-02B1 MOUNT PREFLIGHT PASS'); return
    # Same-directory atomic replacement, refuse intervening edits.
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as file:
        temp=Path(file.name); file.write(new); file.flush(); os.fsync(file.fileno())
    try:
        if path.read_bytes()!=old:
            raise RuntimeError('MOUNT_REFUSED_CONCURRENT_EDIT')
        os.chmod(temp,path.stat().st_mode)
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)
    print('REVCTRL-02B1 MOUNT APPLIED')


if __name__=='__main__':
    main()
