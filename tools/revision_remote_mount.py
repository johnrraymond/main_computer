"""Guarded 02D integration. Move existing Gitea lifecycle out of Git Tools and
insert narrow dispatcher/worker/reconciler extensions without replacing 02C.
No service start, remote calls, credential changes, or repository mutation.
"""
from __future__ import annotations
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import tempfile

ROOT=Path(__file__).resolve().parents[1]

def digest(n):return hashlib.sha256(ast.dump(n,include_attributes=False).encode()).hexdigest()
def get_class(tree,name):
    matches=[n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==name]
    if len(matches)!=1:raise RuntimeError('MOUNT_REFUSED_CLASS:'+name)
    return matches[0]
def member_name(n):
    if isinstance(n,ast.FunctionDef):return n.name
    if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):return n.targets[0].id
    return None

def extract_lifecycle(root,text):
    path=root/'main_computer/revision_service/gitea_extraction.json';manifest=json.loads(path.read_text())
    shared=get_class(ast.parse((root/'main_computer/gitea_lifecycle.py').read_text()),'GiteaLifecycle')
    shared_members={member_name(n):n for n in shared.body if member_name(n) in manifest}
    if set(shared_members)!=set(manifest):raise RuntimeError('MOUNT_REFUSED_EXTRACTION_MANIFEST')
    klass=get_class(ast.parse(text),'GitToolsService');found={member_name(n):n for n in klass.body if member_name(n) in manifest}
    already=len(klass.bases)==1 and isinstance(klass.bases[0],ast.Name) and klass.bases[0].id=='GiteaLifecycle'
    imp='from main_computer.gitea_lifecycle import GiteaLifecycle'
    if already and not found and imp in text:return text
    if klass.bases or set(found)!=set(manifest):raise RuntimeError('MOUNT_REFUSED_GITEA_STRUCTURE')
    for key,node in found.items():
        if digest(node)!=digest(shared_members[key]):raise RuntimeError('MOUNT_REFUSED_GITEA_SOURCE_DRIFT:'+key)
    lines=text.splitlines(keepends=True)
    for n in sorted(found.values(),key=lambda n:n.lineno,reverse=True):del lines[n.lineno-1:n.end_lineno]
    text=''.join(lines)
    anchor='class GitToolsService:'
    if text.count(anchor)!=1 or imp in text:raise RuntimeError('MOUNT_REFUSED_GITEA_CLASS_ANCHOR')
    return text.replace(anchor,imp+'\n\n\nclass GitToolsService(GiteaLifecycle):',1)

def function(text,name,klass=None):
    tree=ast.parse(text);body=get_class(tree,klass).body if klass else tree.body
    nodes=[n for n in body if isinstance(n,ast.FunctionDef) and n.name==name]
    if len(nodes)!=1:raise RuntimeError('MOUNT_REFUSED_FUNCTION:'+name)
    return nodes[0]

def replace_inside(text,node,old,new,label):
    lines=text.splitlines(keepends=True);a,b=node.lineno-1,node.end_lineno
    region=''.join(lines[a:b]);
    if new in region and region.count(new)==1:return text
    if region.count(old)!=1:raise RuntimeError('MOUNT_REFUSED_ANCHOR:'+label)
    return ''.join(lines[:a])+region.replace(old,new,1)+''.join(lines[b:])

def route_extension(text):
    node=function(text,'dispatch')
    if [a.arg for a in node.args.args]!=['service','method','path','query','body']:raise RuntimeError('MOUNT_REFUSED_DISPATCH_SIGNATURE')
    if "'REVCTRL-02C'" not in text and '"REVCTRL-02C"' not in text:raise RuntimeError('MOUNT_REFUSED_02C_BASELINE')
    old="    if method == 'GET':\n"
    new="    from main_computer.revision_service.remote_routes import dispatch_remote\n    remote_result = dispatch_remote(service, method, parts, query, body)\n    if remote_result is not None:\n        return remote_result\n"+old
    # Enforce position after canonical parts validation, not before it.
    prefix='\n'.join(text.splitlines()[node.lineno-1:node.end_lineno]).split(old.strip(),1)[0]
    if 'parts =' not in prefix or 'SEGMENT.fullmatch' not in prefix:raise RuntimeError('MOUNT_REFUSED_CANONICAL_BOUNDARY')
    return replace_inside(text,node,old,new,'revision-dispatch')

def executor_extension(text):
    node=function(text,'worker','SelectedRevisions');old="                    if plan['kind']=='switch_branch':\n"
    new="                    from .remote_ops import RemoteOperations, INTENTS as REMOTE_INTENTS\n                    if plan['kind'] in REMOTE_INTENTS:\n                        RemoteOperations(self).execute(op,plan,root)\n                    elif plan['kind']=='switch_branch':\n"
    text=replace_inside(text,node,old,new,'revision-worker')
    node=function(text,'reconcile','SelectedRevisions');old="        if plan['kind']=='switch_branch':\n"
    new="        from .remote_ops import RemoteOperations, INTENTS as REMOTE_INTENTS\n        if plan['kind'] in REMOTE_INTENTS:\n            return RemoteOperations(self).reconcile(op,confirm)\n"+old
    return replace_inside(text,node,old,new,'revision-reconcile')

def prepare(root):
    result=[]
    paths=[('main_computer/git_tools.py',lambda t:extract_lifecycle(root,t)),('main_computer/revision_service/selected.py',executor_extension),('main_computer/viewport_routes_revision_service.py',route_extension)]
    for relative,fn in paths:
        path=root/relative
        if not path.is_file():raise RuntimeError('MOUNT_REFUSED_MISSING_02C_SOURCE:'+relative)
        original=path.read_bytes();text=original.decode('utf-8');newline='\r\n' if '\r\n' in text else '\n'
        if newline=='\r\n' and '\n' in text.replace('\r\n',''):raise RuntimeError('MOUNT_REFUSED_MIXED_LINE_ENDINGS:'+relative)
        normalized=text.replace('\r\n','\n');new=fn(normalized);ast.parse(new)
        result.append((path,original,new.replace('\n',newline).encode()))
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    try: changes=prepare(ROOT)
    except (RuntimeError,OSError,ValueError,SyntaxError) as exc:
        print('REVCTRL-02D MOUNT BLOCKED',str(exc));return 2
    for path,old,new in changes:print('REVCTRL-02D',('UNCHANGED' if old==new else 'CHANGE'),path.relative_to(ROOT))
    if args.check:print('REVCTRL-02D MOUNT PREFLIGHT PASS');return 0
    # Validate all anchors before any mutation. Atomic per-file replacement;
    # if interrupted, rerunning recognizes already migrated files.
    for path,old,new in changes:
        if old==new:continue
        if path.read_bytes()!=old:raise RuntimeError('MOUNT_REFUSED_CONCURRENT_EDIT:'+str(path))
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as stream:
            temp=Path(stream.name);stream.write(new);stream.flush();os.fsync(stream.fileno())
        try:os.chmod(temp,path.stat().st_mode);os.replace(temp,path)
        finally:temp.unlink(missing_ok=True)
    print('REVCTRL-02D MOUNT APPLIED');return 0

if __name__=='__main__':raise SystemExit(main())
