"""Adapter to the installed B2/C/D authority. All Git mutations are its
existing approved operations. Dedicated group worktrees hold saved copies,
never live editor files. No new Git writer, remote client, or credential store.
"""
from __future__ import annotations
import base64
from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import urlencode
from main_computer.revision_group_store import GroupError, fail, sha, direct, read_bytes, canonical, OID
from .service import RevisionError
from .selected import SelectedRevisions, parse_entries, safe_path, ACTIVE

@contextmanager
def translated():
    try:yield
    except RevisionError as exc:raise GroupError(exc.code,str(exc),getattr(exc,'status',422)) from None

def source_roots(env=None):
    env=os.environ if env is None else env;roots={}
    for kind,key in [('document','MAIN_COMPUTER_REVISION_GROUP_DOCUMENT_ROOT'),('spreadsheet','MAIN_COMPUTER_REVISION_GROUP_WORKBOOK_ROOT')]:
        raw=env.get(key,'')
        if not raw:continue
        p=Path(raw)
        if not p.is_absolute() or not p.is_dir() or p.is_symlink() or getattr(p.lstat(),'st_file_attributes',0)&0x400 or p.resolve()!=p:
            fail('GROUP_SOURCE_ROOT_UNVERIFIED','Configured editor source root must be a direct existing absolute directory.',503)
        roots[kind]=p.resolve()
    if len(roots)==2 and (roots['document']==roots['spreadsheet'] or roots['document'] in roots['spreadsheet'].parents or roots['spreadsheet'] in roots['document'].parents):fail('GROUP_SOURCE_ROOT_UNVERIFIED','Editor source roots must not overlap.',503)
    return roots

class RevisionGroupBackend:
    def __init__(self,service):self.s=service;self.a=SelectedRevisions(service)
    def request(self,method,path,query=None,body=None):
        from main_computer.viewport_routes_revision_service import dispatch,ROOT
        with translated():
            status,result=dispatch(self.s,method,ROOT+path,urlencode(query or {}),body)
            if status>=400 or not result.get('ok',False):fail(result.get('code','REVISION_REQUEST_REFUSED'),'Existing revision request refused.',status)
            return result
    def root(self,pid,version):
        with translated(),self.a.db() as db:return Path(self.a.project(db,pid,version)).resolve()
    def git(self,root,*args,**kw):
        with translated():return self.a.git(root,*args,**kw)
    def state(self,root):
        with translated():return self.a.check_repo(root)
    def tree(self,root,head):return parse_entries(self.git(root,'ls-tree','-r','-z',head),tree=True) if head else {}
    def blob(self,root,entry):
        if not entry:return None
        if entry[0] not in ('100644','100755'):fail('GROUP_UNSUPPORTED_ENTRY','Group repository contains nonregular content.',409)
        data=self.git(root,'cat-file','blob',entry[1],output_limit=16*1024*1024)
        return data
    def validate_new(self,pid,version,ms):
        root=self.root(pid,version);state=self.state(root);roots=source_roots()
        if state['head_oid'] is not None or self.git(root,'ls-files','-z') or self.git(root,'status','--porcelain=v2','-z','--untracked-files=all','--ignored=matching'):
            fail('GROUP_REPOSITORY_NOT_EMPTY','Use a dedicated newly initialized empty repository; no development history or files.',409)
        for m in ms:
            source=roots.get(m['kind'])
            if source is None:fail('GROUP_SOURCE_ROOT_REQUIRED','Operator must configure the editor storage root.',403)
            if source==root or source in root.parents or root in source.parents:fail('GROUP_SOURCE_OVERLAP','Live editor storage must be separate from the group repository.',403)
            direct(source,m['source'],allow_missing=True);safe_path(root,m['path']);m['source_root']=str(source)
        return root
    def validate_add(self,g,ms):
        root=self.validate_group(g);self.check_workspace(root,g,self.state(root)['head_oid'],{})
        roots=source_roots()
        for m in ms:
            source=roots.get(m['kind'])
            if not source or source==root or source in root.parents or root in source.parents:fail('GROUP_SOURCE_ROOT_REQUIRED','Configure a separate editor storage root.',403)
            direct(source,m['source'],allow_missing=True);p=safe_path(root,m['path'])
            if p.exists():fail('GROUP_DESTINATION_EXISTS','New member destination already exists.',409)
            m['source_root']=str(source)
    def validate_group(self,g):
        root=self.root(g['project_id'],g['project_version']);roots=source_roots()
        if root!=Path(g['root_identity']):fail('GROUP_REPOSITORY_IDENTITY_CHANGED','Group repository identity changed.',409)
        for m in g['members']:
            if roots.get(m['kind'])!=Path(m['source_root']):fail('GROUP_SOURCE_ROOT_CHANGED','Pinned source storage root changed.',409)
        return root
    def validate_policy(self,g,p):
        self.validate_group(g)
        if p['publication'] is not None:self.verify_remote_policy(g,p['publication'])
    def verify_remote_policy(self,g,p):
        path='/repositories/'+g['project_id'];b=self.request('GET',path+'/remote-binding')['binding'];policy=self.request('GET',path+'/publication-policy')['policy']
        if not b or b['version']!=p['binding_version'] or b['target']!=p['target'] or policy['version']!=p['policy_version']:
            fail('GROUP_PUBLICATION_POLICY_CHANGED','Remote binding or security policy version changed; explicit policy revision required.',409)
        return b,policy
    def base(self,g):
        root=self.validate_group(g);state=self.state(root);head=state['head_oid']
        self.check_workspace(root,g,head,{})
        return head
    def check_workspace(self,root,g,head,snapshots):
        state=self.state(root)
        if state['head_oid']!=head:fail('GROUP_HEAD_CHANGED','Dedicated group HEAD moved outside the approved job.',409)
        tree=self.tree(root,head);index=parse_entries(self.git(root,'ls-files','--stage','-z'))
        if tree!=index:fail('GROUP_FOREIGN_INDEX','Group repository contains staged changes outside its revision executor.',409)
        allowed={m['path'].encode():m for m in g['members']}
        if set(tree)-set(allowed):fail('GROUP_FOREIGN_HISTORY','Repository contains paths outside the dedicated group.',409)
        other=self.git(root,'ls-files','--others','--exclude-standard','-z').split(b'\0')
        ignored=self.git(root,'ls-files','--others','--ignored','--exclude-standard','-z').split(b'\0')
        if set(other+ignored)-set(allowed)-{b''}:fail('GROUP_FOREIGN_WORKTREE','Group repository contains unrelated untracked/ignored files.',409)
        observed={}
        for key,m in allowed.items():
            p=safe_path(root,m['path']);direct(root,m['path'],allow_missing=True);current=read_bytes(p) if p.exists() else None
            before=self.blob(root,tree.get(key));target=snapshots.get(m['id'],before)
            if current!=before and current!=target:fail('GROUP_FOREIGN_WORKTREE','Working bytes differ from committed or approved group snapshot.',409)
            if key in tree and tree[key][0]!='100644':fail('GROUP_UNSUPPORTED_ENTRY','Group documents must be non-executable regular files.',409)
            observed[m['id']]=(p,before,current,target)
        return tree,observed
    def materialize(self,root,g,j,snapshots):
        tree,observed=self.check_workspace(root,g,j['base_head'],snapshots)
        changed=[]
        for m in g['members']:
            mid=m['id'];p,before,current,target=observed[mid]
            if mid not in snapshots or target==before:continue
            changed.append(m['path'])
            if current==target:continue
            p.parent.mkdir(parents=True,exist_ok=True);direct(root,m['path'],allow_missing=True)
            temp=None
            try:
                # Crash recovery retains the exact intended bytes in SQLite and
                # the original bytes in the pinned base tree. Use a temp in .git
                # so an interrupted candidate is not an unrelated worktree file.
                temp_dir=root/'.git'/'revision-group-candidates';temp_dir.mkdir(exist_ok=True)
                if temp_dir.is_symlink() or getattr(temp_dir.lstat(),'st_file_attributes',0)&0x400:fail('INDIRECT_MEMBER_PATH','Unsafe group candidate directory.')
                fd,tempname=tempfile.mkstemp(prefix=j['id']+'-',dir=temp_dir);temp=Path(tempname)
                with os.fdopen(fd,'wb') as f:f.write(target);f.flush();os.fsync(f.fileno())
                if os.name!='nt':temp.chmod(0o644)
                actual=read_bytes(p) if p.exists() else None
                if actual!=before:fail('GROUP_FOREIGN_WORKTREE','Destination changed during snapshot materialization.',409)
                if actual is None:os.link(temp,p)
                else:os.replace(temp,p)
                if read_bytes(p)!=target:fail('GROUP_SNAPSHOT_UNVERIFIED','Snapshot materialization did not preserve approved bytes.',409)
            finally:
                if temp is not None:temp.unlink(missing_ok=True)
        self.check_workspace(root,g,j['base_head'],snapshots)
        return changed
    def commit_plan(self,g,j,data):
        root=self.validate_group(g)
        # Share the local executor's admission transaction while materializing
        # managed copies. No new operation can be admitted mid-copy; any
        # subsequent change invalidates the existing selected-work plan.
        with translated(),self.a.db(write=True) as db:
            if Path(self.a.project(db,g['project_id'],g['project_version'])).resolve()!=root:fail('GROUP_REPOSITORY_IDENTITY_CHANGED','Group repository identity changed.',409)
            if db.execute('SELECT 1 FROM revision_operations WHERE pid=? AND state IN (?,?,?,?)',(g['project_id'],*ACTIVE)).fetchone():fail('REPOSITORY_BUSY','Finish existing revision operation before materializing group snapshots.',409)
            paths=self.materialize(root,g,j,data)
        if not paths:return None
        p=self.request('POST','/intents',body={'kind':'preserve_selected_work','project_id':g['project_id'],'expected_version':g['project_version'],'paths':paths,'source':'worktree','message':'Editor revision group '+g['id'][:12]+' / '+j['id']})['plan']
        expected={m['path']:sha(data[m['id']]) for m in g['members'] if m['path'] in paths}
        actual={r['path']:r['content_sha256'] for r in p['evidence']['selected']}
        if actual!=expected or p['evidence']['state']['head_oid']!=j['base_head']:fail('GROUP_PLAN_MISMATCH','Existing selected-work plan did not bind exact saved bytes and original HEAD.',409)
        return p
    def lookup(self,pid,key):
        try:return self.request('GET','/operations',{'project_id':pid,'idempotency_key':key}).get('operation')
        except GroupError as exc:
            if exc.status==404 or exc.code in ('NOT_FOUND','OPERATION_NOT_FOUND'):return None
            raise
    def submit(self,plan,key):return self.request('POST','/plans/'+plan['id']+'/execute',body={'digest':plan['digest'],'idempotency_key':key,'confirm':True})['operation']
    def verify_commit(self,g,j,op,data):
        root=self.validate_group(g);head=self.state(root)['head_oid']
        if not head or head==j['base_head']:fail('GROUP_COMMIT_UNVERIFIED','No new committed revision at HEAD.',409)
        parents=self.git(root,'rev-list','--parents','-n','1',head).decode().split()
        if parents!=[head]+([j['base_head']] if j['base_head'] else []):fail('GROUP_COMMIT_UNVERIFIED','Commit parent differs from approved base.',409)
        before=self.tree(root,j['base_head']);actual=self.tree(root,head);changed={k for k in set(before)|set(actual) if before.get(k)!=actual.get(k)}
        expected={m['path'].encode() for m in g['members'] if m['id'] in data and self.blob(root,before.get(m['path'].encode()))!=data[m['id']]}
        if changed!=expected:fail('GROUP_COMMIT_UNVERIFIED','Committed path set differs from approved batch.',409)
        for m in g['members']:
            if m['id'] in data and self.blob(root,actual.get(m['path'].encode()))!=data[m['id']]:fail('GROUP_COMMIT_UNVERIFIED','Committed bytes differ from saved snapshot.',409)
        # Bind result to the receipt's new object whenever exposed by the installed
        # executor; independently verify parent, tree and every selected byte.
        r=op['receipt']
        for k in ('commit_oid','new_head','new_oid','revision'):
            v=r.get(k)
            if isinstance(v,str) and OID.fullmatch(v) and v!=head:fail('GROUP_COMMIT_UNVERIFIED','Receipt revision differs from verified HEAD.',409)
        self.check_workspace(root,g,head,{})
        return head
    def publication_plan(self,g,j,prior):
        root=self.validate_group(g);p=j['policy']['publication'];self.verify_remote_policy(g,p)
        if self.state(root)['head_oid']!=j['commit_revision']:fail('GROUP_HEAD_CHANGED','Do not publish unrelated local history.',409)
        try:plan=self.request('POST','/intents',body={'kind':'publish_revision','project_id':g['project_id'],'expected_version':g['project_version'],'branch':p['branch'],'revision':j['commit_revision']})['plan']
        except GroupError as exc:
            if exc.code!='ALREADY_PUBLISHED':raise
            r=self.request('GET','/repositories/'+g['project_id']+'/remote-status',{'branch':p['branch']})
            if r.get('target')==p['target'] and r.get('remote_oid')==j['commit_revision']:return None
            raise
        e=plan['evidence'];binding=e['binding']
        if e['target']['alias']!=p['target'] or binding['version']!=p['binding_version'] or e['ref']!='refs/heads/'+p['branch'] or e['new_oid']!=j['commit_revision'] or not set(e['outgoing_commits'])<=prior:
            fail('GROUP_PUBLICATION_SCOPE_MISMATCH','Outgoing commits contain work not owned by this group or destination changed.',409)
        if e['security']['status']!='passed':fail('SECURITY_SCAN_BLOCKED','Existing publication scanner refused outgoing group content.',409)
        self.verify_remote_policy(g,p);return plan
    def verify_publication(self,g,j,op):
        r=op['receipt'];p=j['policy']['publication']
        if r.get('new_oid')!=j['commit_revision'] or r.get('ref')!='refs/heads/'+p['branch'] or r.get('target',{}).get('alias')!=p['target']:
            fail('GROUP_PUBLICATION_UNVERIFIED','Remote receipt does not prove the pinned group revision and destination.',409)
    def member_content(self,g,member,revision,offset):
        root=self.validate_group(g)
        if not isinstance(revision,str) or not OID.fullmatch(revision) or type(offset) is not int or offset<0:fail('INVALID_HISTORY_QUERY','Exact revision and nonnegative offset required.',400)
        tree=self.tree(root,revision);data=self.blob(root,tree.get(member['path'].encode()))
        if data is None:fail('GROUP_MEMBER_NOT_PRESENT','Document did not yet exist in that revision.',404)
        if offset>len(data):fail('INVALID_HISTORY_QUERY','Offset beyond content.',400)
        end=min(len(data),offset+64*1024)
        return {'revision':revision,'member_id':member['id'],'sha256':sha(data),'size':len(data),'offset':offset,'content_base64':base64.b64encode(data[offset:end]).decode(),'next_offset':end if end<len(data) else None}
