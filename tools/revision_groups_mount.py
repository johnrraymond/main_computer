"""Preflight and atomically mount 02E against installed accepted D source.
No editor callback, Gitea, application chrome, or navigation edits.
"""
from __future__ import annotations
import argparse
import ast
import os
from pathlib import Path
import tempfile
ROOT=Path(__file__).resolve().parents[1]

def function(text,name,klass=None):
    tree=ast.parse(text);body=tree.body
    if klass:
        cls=[n for n in body if isinstance(n,ast.ClassDef) and n.name==klass]
        if len(cls)!=1:raise RuntimeError('MOUNT_REFUSED_CLASS:'+klass)
        body=cls[0].body
    nodes=[n for n in body if isinstance(n,ast.FunctionDef) and n.name==name]
    if len(nodes)!=1:raise RuntimeError('MOUNT_REFUSED_FUNCTION:'+name)
    return nodes[0]

def inside(text,node,old,new,label):
    lines=text.splitlines(keepends=True);a,b=node.lineno-1,node.end_lineno;region=''.join(lines[a:b])
    if region.count(new)==1:return text
    if region.count(old)!=1:raise RuntimeError('MOUNT_REFUSED_ANCHOR:'+label)
    return ''.join(lines[:a])+region.replace(old,new,1)+''.join(lines[b:])

def route(text):
    node=function(text,'dispatch_remote')
    if [p.arg for p in node.args.args]!=['service','method','parts','query','body'] or 'REVCTRL-02D' not in text:raise RuntimeError('MOUNT_REFUSED_D_ROUTE_CONTRACT')
    old='    with translated():\n';new=old+'''        from .group_routes import dispatch_groups
        group_result=dispatch_groups(service,method,parts,query,body)
        if group_result is not None:return group_result
'''
    return inside(text,node,old,new,'group-dispatch')

def lifecycle(text):
    node=function(text,'serve');old='    server.worker_runtime_supervisor.start(wait_for_initial_reconcile=True)\n';new=old+'''    from main_computer.revision_service.group_runtime import start_for_viewport, stop_for_viewport
    start_for_viewport(server)
'''
    text=inside(text,node,old,new,'scheduler-start');node=function(text,'serve')
    old='        server.server_close()';new='        stop_for_viewport(server)\n'+old
    return inside(text,node,old,new,'scheduler-stop')

def security(text):
    node=function(text,'scan','GitRemote');old="                raw=self.run(repo,'cat-file','blob',blob,limit=MAX_BLOB)[1]\n"
    new=old+'''                from main_computer.revision_office_security import inspect_saved_content, OfficeScanError
                try:
                    expanded,office_findings=inspect_saved_content(path.decode('utf-8','replace'),raw,patterns,DEFAULT_PATTERNS)
                except OfficeScanError:
                    refuse('OFFICE_SECURITY_UNVERIFIED','Compressed or embedded publication content cannot be safely inspected.',409)
                size+=expanded
                if size>MAX_SCAN:refuse('SECURITY_SCAN_LIMIT','Expanded Office content exceeds publication scan budget.')
                for finding in office_findings:
                    findings.append({'rule':finding['rule'],'commit':commit,'path':p,'entry_id':finding['entry_id']})
'''
    return inside(text,node,old,new,'office-publication-security')

def prepare(root):
    changes=[]
    if not (root/'main_computer/revision_service/selected.py').is_file() or not (root/'main_computer/revision_service/remote_ops.py').is_file():raise RuntimeError('MOUNT_REFUSED_MISSING_ACCEPTED_D_SOURCE')
    for relative,fn in [('main_computer/revision_service/remote_routes.py',route),('main_computer/viewport_server.py',lifecycle),('main_computer/revision_remote.py',security)]:
        path=root/relative
        if not path.is_file():raise RuntimeError('MOUNT_REFUSED_MISSING_SOURCE:'+relative)
        original=path.read_bytes();text=original.decode('utf-8');newline='\r\n' if '\r\n' in text else '\n'
        if newline=='\r\n' and '\n' in text.replace('\r\n',''):raise RuntimeError('MOUNT_REFUSED_MIXED_LINE_ENDINGS:'+relative)
        result=fn(text.replace('\r\n','\n'));ast.parse(result);changes.append((path,original,result.replace('\n',newline).encode()))
    # Existing D dispatcher must actually be wired; no new unauthenticated path.
    existing=(root/'main_computer/viewport_routes_revision_service.py').read_text(encoding='utf-8')
    if 'dispatch_remote(service, method, parts, query, body)' not in existing:raise RuntimeError('MOUNT_REFUSED_D_NOT_MOUNTED')
    return changes

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--check',action='store_true');args=p.parse_args()
    try:changes=prepare(ROOT)
    except (RuntimeError,OSError,ValueError,SyntaxError) as exc:print('REVCTRL-02E MOUNT BLOCKED',str(exc));return 2
    for path,old,new in changes:print('REVCTRL-02E',('UNCHANGED' if old==new else 'CHANGE'),path.relative_to(ROOT))
    if args.check:print('REVCTRL-02E MOUNT PREFLIGHT PASS');return 0
    for path,old,new in changes:
        if old==new:continue
        if path.read_bytes()!=old:raise RuntimeError('MOUNT_REFUSED_CONCURRENT_EDIT:'+str(path))
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:tmp=Path(f.name);f.write(new);f.flush();os.fsync(f.fileno())
        try:os.chmod(tmp,path.stat().st_mode);os.replace(tmp,path)
        finally:tmp.unlink(missing_ok=True)
    print('REVCTRL-02E MOUNT APPLIED');return 0
if __name__=='__main__':raise SystemExit(main())
