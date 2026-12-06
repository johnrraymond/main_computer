"""Editor-scoped view of group authority; no second history or save authority."""
from __future__ import annotations
import hashlib
from pathlib import Path
import re
from main_computer.revision_group_store import GroupStore, GroupError, fields, relative, direct, read_bytes, sha, fail
from main_computer.revision_group_sources import document_record
from main_computer.revision_group_runner import scheduler_lock
from .group_adapter import RevisionGroupBackend
from .service import RevisionError


def editor_source(kind, path):
    if not isinstance(path,str) or len(path)>512 or '\\' in path or '\0' in path:fail('INVALID_EDITOR_IDENTITY','Canonical editor identity required.',400)
    if kind=='spreadsheet':
        if not relative(path).lower().endswith('.xlsx'):fail('INVALID_EDITOR_IDENTITY','Expected native XLSX identity.',400)
        return path
    if kind!='document':fail('INVALID_EDITOR_KIND','Unknown editor kind.',400)
    if path=='':return 'scratchpad.json'
    if re.fullmatch(r'new:[0-9a-f]{32}',path):return 'created/'+path[4:]+'.json'
    if path.startswith('/') or ':' in path or any(p in ('','.','..') for p in path.split('/')):fail('INVALID_EDITOR_IDENTITY','Canonical document identity required.',400)
    return 'pretty_docs/'+hashlib.sha256(path.encode()).hexdigest()+'.json'


def context(service,store,kind,path):
    source=editor_source(kind,path); match=store.source_member(kind,source)
    if not match:return {'kind':kind,'path':path,'source':source,'group':None,'member_id':None,'saved':None,'history':[]}
    g,m=match;RevisionGroupBackend(service).validate_group(g)
    p=direct(Path(m['source_root']),source,allow_missing=True)
    current=None
    if p.exists():
        data=read_bytes(p)
        if kind=='document':document_record(source,data)
        current=sha(data)
    with store.db() as db:
        last=db.execute('SELECT seq,sha,state FROM saves WHERE gid=? AND mid=? ORDER BY seq DESC LIMIT 1',(g['id'],m['id'])).fetchone()
    history=[]
    for j in store.completed_revisions(g['id']):
        snap=next((s for s in j['snapshots'] if s['member_id']==m['id']),None)
        if snap:history.append({'revision':j['commit_revision'],'sha256':snap['sha256'],'size':snap['size'],'at':j.get('committed_at',j['updated_at'])})
        if len(history)>=50:break
    return {'kind':kind,'path':path,'source':source,'group':{k:g[k] for k in ('id','name','version','paused','policy')},'member_id':m['id'],'saved':dict(last) if last else None,'persisted_sha256':current,'observed_current':bool(last and current==last['sha']),'history':history}


def dispatch_editor(service,method,parts,query,body):
    if not parts or parts[0]!='editor-revisions':return None
    from main_computer.viewport_routes_revision_service import query_fields
    try:
        store=GroupStore(service.state_root)
        if method=='GET' and parts==['editor-revisions']:
            q=query_fields(query,('kind','path'))
            if set(q)!= {'kind','path'}:fail('INVALID_EDITOR_IDENTITY','Kind and path required.',400)
            return 200,{'ok':True,**context(service,store,q['kind'],q['path'])}
        if method=='POST' and parts==['editor-revisions','checkpoint']:
            query_fields(query);b=fields(body,('kind','path','group_id','expected_version','expected_sha256','confirm'))
            if b['confirm'] is not True:fail('APPROVAL_REQUIRED','Confirm group checkpoint.',400)
            with scheduler_lock(store.root) as locked:
                if not locked:fail('GROUP_SCHEDULER_BUSY','Retry after current scheduler tick.',409)
                x=context(service,store,b['kind'],b['path']);g=x['group']
                if not g or g['id']!=b['group_id'] or g['version']!=b['expected_version']:fail('STALE_GROUP_CONTEXT','Refresh editor revision membership.',412)
                if g['paused']:fail('GROUP_PAUSED','Resume group before requesting checkpoint.',409)
                if not x['observed_current'] or x['persisted_sha256']!=b['expected_sha256']:fail('SAVE_NOT_OBSERVED','Save is not yet verified by the group scheduler; refresh after it observes the persisted save.',409)
                j=store.enqueue(g['id'],manual=True,version=g['version'])
                return (202 if j else 200),{'ok':True,'job':j,'disposition':'queued' if j else 'nothing_queued'}
        fail('INVALID_EDITOR_ROUTE','Unknown editor revision operation.',404)
    except GroupError as exc:raise RevisionError(exc.code,str(exc),exc.status) from None
