"""Typed local operations, composed over the existing approval and recovery authority.
No checkout, external drivers, network, shell, or implicit working-tree writes.
"""
from __future__ import annotations
import base64
import binascii
import difflib
import hashlib
import json
from pathlib import Path
import tempfile
import time
import uuid

from .service import clean_text, fail
from .selected import (ACTIVE, MAX_FILE, MAX_FILES, MAX_INDEX, MAX_TOTAL, TTL,
                       canonical, file_bytes, parse_entries, process_may_be_alive,
                       safe_path, sha, signature, verify_direct_metadata)
from .history import exact_commit, tree_entry, blob, historical_path, REF_NAME
from .historical_ops import HistoricalOperations, reverse_entries

REF_INTENTS = ('create_branch','rename_branch','retire_branch','preserve_shelf','retire_shelf','recover_revision','archive_selected_work')
COMPOSE_INTENTS = ('preserve_precise_work','apply_revision_patch','apply_git_patch','integrate_revision','integrate_branch','stop_tracking_selected')
PATCH_LIMIT = 100_000


def selection(paths):
    if not isinstance(paths,list) or not 1<=len(paths)<=MAX_FILES:
        fail('INVALID_SELECTION','Select 1 to 64 paths.')
    paths=[historical_path(p) for p in paths]
    if len(set(p.casefold() for p in paths))!=len(paths): fail('INVALID_SELECTION','Duplicate path.')
    return sorted(paths)


def b64(data): return base64.b64encode(data).decode('ascii') if data is not None else None


def unb64(value):
    if value is None: return None
    if not isinstance(value,str) or len(value)>PATCH_LIMIT: fail('INVALID_PATCH','Patch content exceeds budget.')
    try: data=base64.b64decode(value,validate=True)
    except (ValueError,binascii.Error): fail('INVALID_PATCH','Invalid patch content encoding.')
    if b64(data)!=value: fail('INVALID_PATCH','Noncanonical patch encoding.')
    return data


def edits(before,after):
    try:
        if b'\0' in before or b'\0' in after: raise ValueError()
        a=before.decode('utf-8').splitlines(keepends=True);b=after.decode('utf-8').splitlines(keepends=True)
    except (UnicodeError,ValueError): fail('BINARY_SELECTION','Precise selection requires UTF-8 text.')
    if len(before)+len(after)>128*1024 or len(a)+len(b)>4000:
        fail('OBSERVATION_TOO_LARGE','Precise text selection exceeds bounded diff size.',422)
    rows=[]
    for tag,i,j,k,l in difflib.SequenceMatcher(None,a,b,autojunk=False).get_opcodes():
        if tag=='equal': continue
        # Each edit block is an atomic hunk. Equal-length replacements and
        # pure inserts/deletes can additionally be split into individual lines.
        units=[]
        if tag=='replace' and j-i==l-k:
            units=[(i+n,i+n+1,[b[k+n]]) for n in range(j-i)]
        elif tag=='insert': units=[(i,i,[x]) for x in b[k:l]]
        elif tag=='delete': units=[(n,n+1,[]) for n in range(i,j)]
        else: units=[(i,j,b[k:l])]
        rows.append({'id':len(rows),'start':i,'end':j,'before':a[i:j],'after':b[k:l],
                     'units':[{'id':n,'start':x,'end':y,'after':z} for n,(x,y,z) in enumerate(units)]})
    return a,rows


class Advanced:
    def __init__(self,a): self.a=a;self.s=a.s;self.h=HistoricalOperations(a)
    def git(self,root,*args,**kw): return self.a.git(root,*args,**kw)
    def write_root(self,pid,version):
        with self.a.db() as db: return self.a.project(db,pid,version)
    def read_root(self,pid):
        with self.s.db() as db: _,root=self.s.record(db,pid)
        verify_direct_metadata(root);self.s.git.require(root)
        return root
    def ref(self,root,prefix,name):
        if not isinstance(name,str) or not REF_NAME.fullmatch(name): fail('INVALID_REF','Invalid ref name.')
        ref=prefix+name
        # Symbolic refs are not ordinary branch tips and must not be dereferenced.
        if self.s.git.run(root,'symbolic-ref','-q',ref,allow=(0,1,128))[0]==0: fail('INDIRECT_REF','Symbolic ref is not supported.',422)
        if self.s.git.run(root,'check-ref-format',ref,allow=(0,1))[0]: fail('INVALID_REF','Invalid Git ref.')
        return ref
    def ref_oid(self,root,ref): return self.h.tag_oid(root,ref)
    def tree(self,root,oid):
        return parse_entries(self.git(root,'ls-tree','-r','-z',oid),tree=True) if oid else {}
    def plan_ref(self,pid,version,kind,**params):
        root=self.write_root(pid,version);evidence=self.ref_evidence(root,kind,params)
        return self.h.save_plan(pid,version,kind,evidence,**params,effects={'working_files_written':False,'index_changed':False,'push':False})
    def ref_evidence(self,root,kind,p):
        state=self.a.check_repo(root);prefix='refs/revision-service/shelves/' if kind in ('preserve_shelf','retire_shelf') else 'refs/heads/revision-archive/' if kind=='archive_selected_work' else 'refs/heads/'
        ref=self.ref(root,prefix,p['name']);old=self.ref_oid(root,ref);updates=[]
        if kind in ('create_branch','recover_revision'):
            target=exact_commit(self.s,root,p['revision']);updates=[{'ref':ref,'old':None,'new':target}]
            if old is not None: fail('REF_EXISTS','Destination ref already exists.',409)
        elif kind in ('preserve_shelf','archive_selected_work'):
            archive=kind=='archive_selected_work'
            if not archive and old is not None: fail('REF_EXISTS','Shelf already exists.',409)
            if archive and ref=='refs/heads/'+str(state['branch']): fail('ACTIVE_BRANCH','Archive target must not be checked out.',409)
            if archive and (root/'.git/worktrees').exists(): fail('UNSUPPORTED_WORKTREE','Linked worktrees require separate governance.',422)
            if archive and old is not None: exact_commit(self.s,root,old)
            e,*_=self.a.snapshot(root,selection(p['paths']),p['source'],allow_unchanged=archive)
            if archive and any(r['target'] is None for r in e['selected']): fail('ARCHIVE_CONTENT_ABSENT','Archive only preserves existing selected content.',422)
            return {'state':state,'ref':ref,'selection':e,'archive_previous':old if archive else None}
        else:
            target=exact_commit(self.s,root,p['revision'])
            if old!=target: fail('STALE_PLAN','Ref does not match expected object.',412)
            if prefix=='refs/heads/' and ref=='refs/heads/'+str(state['branch']): fail('ACTIVE_BRANCH','Cannot rename or retire the active branch.',409)
            # Linked worktrees are not supported; never delete a branch used elsewhere.
            if prefix=='refs/heads/':
                _,config=self.s.git.run(root,'config','--local','--no-includes','--name-only','--null','--list')
                if any(k.startswith(('branch.'+p['name']+'.').encode()) for k in config.split(b'\0')): fail('BRANCH_CONFIG_PRESENT','Branch has tracking/configuration metadata; governed migration required.',409)
            if (root/'.git/worktrees').exists(): fail('UNSUPPORTED_WORKTREE','Linked worktrees require separate governance.',422)
            if kind=='rename_branch':
                dst=self.ref(root,prefix,p['new_name'])
                if self.ref_oid(root,dst) is not None: fail('REF_EXISTS','Destination branch exists.',409)
                updates.append({'ref':dst,'old':None,'new':target})
            elif kind=='retire_branch':
                if not state['head_oid'] or self.s.git.run(root,'merge-base','--is-ancestor',target,state['head_oid'],allow=(0,1))[0]: fail('UNMERGED_BRANCH','Branch is not incorporated into current history.',409)
            elif kind=='retire_shelf':
                if not state['head_oid'] or self.s.git.run(root,'merge-base','--is-ancestor',target,state['head_oid'],allow=(0,1))[0]: fail('UNMERGED_SHELF','Retain unincorporated shelf; recovery must remain available.',409)
            updates.append({'ref':ref,'old':old,'new':None})
        return {'state':state,'updates':updates}
    def shelf_commit(self,root,plan,hooks,temp):
        archive=plan['kind']=='archive_selected_work'
        e,data,_,_,tree=self.a.snapshot(root,selection(plan['paths']),plan['source'],allow_unchanged=archive)
        if e!=plan['evidence']['selection']: fail('STALE_PLAN','Shelf content changed.',412)
        idx=temp/'shelf.index';head=plan['evidence']['archive_previous'] if archive else e['state']['head_oid']
        if archive: tree=self.tree(root,head)
        self.git(root,'read-tree',head or '--empty',index_path=idx,hooks_path=hooks)
        updates=bytearray();zero='0'*(40 if e['object_format']=='sha1' else 64)
        for row in e['selected']:
            key=row['path'].encode();target=row['target']
            if target:
                mode,oid=target
                if plan['source']=='worktree' and self.git(root,'hash-object','-w','--stdin',stdin_data=data[row['path']]).strip().decode()!=oid: fail('CONTENT_UNVERIFIED','Shelf object differs.',409)
                if sha(self.git(root,'cat-file','blob',oid,output_limit=MAX_FILE))!=row['content_sha256']: fail('CONTENT_UNVERIFIED','Shelf object differs.',409)
                updates.extend(f'{mode} {oid}\t'.encode()+key+b'\0');tree[key]=(mode,oid)
            else:
                updates.extend(f'0 {zero}\t'.encode()+key+b'\0');tree.pop(key,None)
        self.git(root,'update-index','-z','--index-info',index_path=idx,stdin_data=bytes(updates),hooks_path=hooks)
        tree_oid=self.git(root,'write-tree',index_path=idx,hooks_path=hooks).strip().decode()
        if self.tree(root,tree_oid)!=tree: fail('TREE_UNVERIFIED','Shelf tree differs.',409)
        args=['commit-tree',tree_oid]+(['-p',head] if head else [])
        oid=self.git(root,*args,stdin_data=(plan['message']+'\n').encode(),hooks_path=hooks).strip().decode()
        exact_commit(self.s,root,oid)
        return [{'ref':plan['evidence']['ref'],'old':plan['evidence']['archive_previous'],'new':oid}]
    def execute_ref(self,op,plan,root):
        kind=plan['kind'];e=plan['evidence']
        if self.ref_evidence(root,kind,plan)!=e: fail('STALE_PLAN','Ref or approved state changed.',412)
        with tempfile.TemporaryDirectory(prefix='revision-'+op+'-',dir=self.s.state_root) as td:
            temp=Path(td);hooks=temp/'hooks';hooks.mkdir()
            updates=self.shelf_commit(root,plan,hooks,temp) if kind in ('preserve_shelf','archive_selected_work') else e['updates']
            receipt={'kind':kind,'updates':updates,'working_files_written':False,'index_changed':False,'pushed':False}
            with self.a.db(write=True) as db:
                self.a.project(db,plan['project_id'],plan['expected_version'])
                if self.a.get_op(db,op)['state']!='running': fail('OPERATION_CANCELLED','Operation cancelled.',409)
                self.a.change(db,op,'prepared',receipt=receipt)
            with self.s.git.ref_writer(root,hooks) as writer:
                with self.a.db(write=True) as db:
                    self.a.project(db,plan['project_id'],plan['expected_version']);value=self.a.get_op(db,op);value['ref_writer_pid']=writer.pid
                    db.execute('UPDATE revision_operations SET payload=? WHERE id=?',(canonical(value),op))
                with self.a.db(write=True) as db:
                    self.a.project(db,plan['project_id'],plan['expected_version'])
                    if self.ref_evidence(root,kind,plan)!=e: fail('STALE_PLAN','Approved ref context changed.',412)
                    self.s.git.finish_ref_transaction(writer,updates)
                    if not all(self.ref_oid(root,u['ref'])==u['new'] for u in updates): fail('REF_UNVERIFIED','Ref transaction requires reconciliation.',409)
                    self.a.change(db,op,'succeeded',receipt={**receipt,'verified':True},ref_writer_finished=True)
    def reconcile_ref(self,op,confirm):
        if confirm is not True: fail('APPROVAL_REQUIRED','Explicit recovery approval required.')
        with self.a.operation_lock(op),self.a.db(write=True) as db:
            value=self.a.get_op(db,op);plan=self.a.get_plan(db,value['plan_id']);row,_=self.s.record(db,plan['project_id']);root=self.a.project(db,plan['project_id'],row['version'])
            if value['state'] not in ACTIVE: return value
            receipt=value.get('receipt')
            if not receipt: return self.a.change(db,op,'failed',code='INTERRUPTED_BEFORE_PREPARE')
            if value.get('ref_writer_pid') and not value.get('ref_writer_finished') and process_may_be_alive(value['ref_writer_pid']): fail('OPERATION_ACTIVE','Ref writer may still be active.',409)
            self.a.check_repo(root);updates=receipt['updates'];actual=[self.ref_oid(root,u['ref']) for u in updates]
            if actual==[u['new'] for u in updates]: return self.a.change(db,op,'succeeded',receipt={**receipt,'verified':True,'reconciled':True},code='RECONCILED')
            if actual==[u['old'] for u in updates]: return self.a.change(db,op,'failed',code='INTERRUPTED_BEFORE_REF_UPDATE')
            fail('RECOVERY_BLOCKED','Ref transaction differs from both recorded states.',409)
    def list_refs(self,pid,kind):
        root=self.read_root(pid);prefix='refs/revision-service/shelves/' if kind=='shelves' else 'refs/heads/revision-archive/' if kind=='archives' else 'refs/heads/'
        rows=self.git(root,'for-each-ref','--format=%(refname)%00%(objectname)',prefix).splitlines()
        if len(rows)>200: fail('OBSERVATION_TOO_LARGE','Ref inventory exceeds limit.',422)
        return [{'ref':r.split(b'\0')[0].decode(),'oid':r.split(b'\0')[1].decode()} for r in rows]
    def recovery(self,pid):
        root=self.read_root(pid)
        rows=self.git(root,'reflog','show','--all','-n','100','--format=%H%x00%gd%x00%gs').splitlines()
        return [{'oid':p[0].decode(),'selector':p[1].decode('utf-8','replace'),'subject':p[2].decode('utf-8','replace')} for r in rows if len(p:=r.split(b'\0',2))==3]
    def exclusions(self,pid,paths):
        root=self.read_root(pid);out=[]
        for p in selection(paths):
            safe_path(root,p);rc,raw=self.s.git.run(root,'check-ignore','--no-index','-v','-z','--stdin',stdin_data=p.encode()+b'\0',allow=(0,1));parts=raw.split(b'\0')
            matched=len(parts)==5 and bool(parts[0]);pattern=parts[2].decode('utf-8','replace') if matched else None
            ignored=self.s.git.run(root,'check-ignore','--no-index','-q','--',p,allow=(0,1))[0]==0
            out.append({'path':p,'ignored':ignored,'source':parts[0].decode('utf-8','replace') if matched else None,'pattern':pattern})
        return out
    def precise(self,pid,path):
        root=self.read_root(pid);path=historical_path(path);self.a.check_repo(root)
        state=self.s.git.state(root);base=tree_entry(self.s,root,state['head_oid'],path) if state['head_oid'] else None
        before=blob(self.s,root,base);after=file_bytes(safe_path(root,path),MAX_FILE)
        if before is None or after is None: fail('UNSUPPORTED_SELECTION','Precise selection currently requires an existing tracked text file.')
        _,rows=edits(before,after)
        return {'path':path,'before_sha256':sha(before),'after_sha256':sha(after),'edits':rows,'head':state['head_oid']}
    def patch_export(self,pid,before,after,paths):
        root=self.read_root(pid);exact_commit(self.s,root,before);exact_commit(self.s,root,after)
        records=[]
        for p in selection(paths):
            a=tree_entry(self.s,root,before,p);b=tree_entry(self.s,root,after,p)
            if a==b: fail('NO_SELECTED_CHANGE','Patch path is unchanged.')
            records.append({'path':p,'before':list(a) if a else None,'after_mode':b[0] if b else None,'after':b64(blob(self.s,root,b))})
        patch={'format':'revision-content-patch-v1','entries':records}
        if len(canonical(patch))>PATCH_LIMIT: fail('CONTENT_TOO_LARGE','Portable patch exceeds bounded payload.',422)
        return patch
    def changeset(self,pid,action,body):
        with self.a.db(write=True) as db:
            row,_=self.s.record(db,pid)
            if action not in ('list','get'):
                if row['locked'] or row['archived']: fail('WRITE_SCOPE_DENIED','Project is locked or archived.',403)
                if db.execute('SELECT 1 FROM revision_operations WHERE pid=? AND state IN (?,?,?,?)',(pid,*ACTIVE)).fetchone(): fail('REPOSITORY_BUSY','Finish or reconcile the active operation.',409)
            db.execute('CREATE TABLE IF NOT EXISTS revision_changesets (id TEXT PRIMARY KEY,pid TEXT NOT NULL,version INTEGER NOT NULL,payload TEXT NOT NULL)')
            if action=='list':
                rows=db.execute('SELECT payload FROM revision_changesets WHERE pid=? ORDER BY id LIMIT 101',(pid,)).fetchall()
                if len(rows)>100: fail('OBSERVATION_TOO_LARGE','Changeset inventory exceeds limit.',422)
                return [json.loads(r[0]) for r in rows]
            if action=='create':
                value={'id':uuid.uuid4().hex,'project_id':pid,'version':1,'name':clean_text(body['name'],'changeset name',128),'paths':selection(body['paths']),'closed':False}
                db.execute('INSERT INTO revision_changesets VALUES (?,?,?,?)',(value['id'],pid,1,canonical(value)));return value
            row=db.execute('SELECT payload FROM revision_changesets WHERE id=? AND pid=?',(body['id'],pid)).fetchone()
            if not row: fail('NOT_FOUND','Unknown change set.',404)
            value=json.loads(row[0])
            if action=='get': return value
            if type(body['expected_version']) is not int or value['version']!=body['expected_version']: fail('STALE_VERSION','Change set version changed.',412)
            if value['closed']: fail('CHANGESET_CLOSED','Change set is closed.',409)
            if action=='update': value.update(name=clean_text(body['name'],'changeset name',128),paths=selection(body['paths']))
            elif action=='close': value['closed']=True
            else: raise AssertionError(action)
            value['version']+=1;db.execute('UPDATE revision_changesets SET version=?,payload=? WHERE id=?',(value['version'],canonical(value),value['id']));return value
    def composition(self,root,kind,p):
        if kind=='preserve_precise_work':
            path=historical_path(p['path']);e,content,original,index,tree=self.a.snapshot(root,[path],'worktree')
            row=e['selected'][0];key=path.encode();base=tree.get(key)
            if not base or row['target'] is None or index.get(key)!=base or row['target'][0]!=base[0]:
                fail('PRECISE_SELECTION_CONFLICT','Require existing tracked text, unchanged mode and no staged changes on selected path.',409)
            before=blob(self.s,root,base);after=content[path];lines,rows=edits(before,after)
            if p['before_sha256']!=sha(before) or p['after_sha256']!=sha(after): fail('STALE_PLAN','Precise selection evidence changed.',412)
            choices=p['choices']
            if not isinstance(choices,list) or not choices or len(choices)>4000: fail('INVALID_SELECTION','Choose edit blocks or lines.')
            picked={}
            for c in choices:
                if not isinstance(c,dict) or set(c) not in ({'edit'},{'edit','units'}) or type(c['edit']) is not int or not 0<=c['edit']<len(rows) or c['edit'] in picked:
                    fail('INVALID_SELECTION','Invalid or duplicate edit selection.')
                units=c.get('units',list(range(len(rows[c['edit']]['units']))))
                if not isinstance(units,list) or not units or any(type(x) is not int or not 0<=x<len(rows[c['edit']]['units']) for x in units) or len(set(units))!=len(units): fail('INVALID_SELECTION','Invalid line selection.')
                picked[c['edit']]=set(units)
            result=[];cursor=0
            for r in rows:
                for u in r['units']:
                    if u['id'] not in picked.get(r['id'],set()): continue
                    result+=lines[cursor:u['start']]+u['after'];cursor=u['end']
            result+=lines[cursor:];data=''.join(result).encode('utf-8')
            if data==before: fail('NO_SELECTED_CHANGE','Selection does not change revision.')
            oid=hashlib.new(e['object_format'],b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
            row['worktree_sha256']=sha(after);row['target']=[base[0],oid];row['content_sha256']=sha(data)
            return e,{path:data},original,index,tree
        # Historical composition: use exact parent/target blobs and preserve
        # working files; never invoke merge drivers or checkout machinery.
        state=self.a.check_repo(root);head=state['head_oid']
        if not head: fail('UNBORN_HEAD','Historical integration requires a parent revision.',409)
        gd=root/'.git';original=file_bytes(gd/'index',MAX_INDEX);config=signature(file_bytes(gd/'config',MAX_INDEX))
        objfmt=self.git(root,'rev-parse','--show-object-format').strip().decode()
        index=parse_entries(self.git(root,'ls-files','--stage','-z'));tree=self.tree(root,head)
        identity=self.s.git.identity(root)['identity'];name,email=identity['user.name']['local'],identity['user.email']['local']
        if not name or not email or '@' not in email or any(c in name+email for c in '\r\n<>') or any(c.isspace() for c in email): fail('IDENTITY_REQUIRED','Configure repository-local identity.',422)
        changes={};extra={}
        if kind=='apply_revision_patch':
            patch=p['patch'];reverse=p.get('reverse',False)
            if reverse is not False: fail('INVALID_PATCH','Generate a reversed patch by exchanging the source revisions.')
            if not isinstance(patch,dict) or set(patch)!= {'format','entries'} or patch['format']!='revision-content-patch-v1' or len(canonical(patch))>PATCH_LIMIT or not isinstance(patch['entries'],list): fail('INVALID_PATCH','Expected bounded revision-content-patch-v1.')
            rows=patch['entries']
            if not rows or any(not isinstance(r,dict) or set(r)!= {'path','before','after_mode','after'} for r in rows): fail('INVALID_PATCH','Malformed patch entry.')
            selection([r['path'] for r in rows])
            for r in rows:
                key=r['path'].encode();current=tree.get(key)
                if r['before']!=(list(current) if current else None): fail('PATCH_CONFLICT','Patch preimage does not match HEAD.',409)
                data=unb64(r['after']);mode=r['after_mode']
                if (data is None and mode is not None) or (data is not None and mode not in ('100644','100755')): fail('INVALID_PATCH','Invalid patch target mode.')
                changes[key]=(mode,data)
        elif kind=='stop_tracking_selected':
            for path in selection(p['paths']):
                key=path.encode()
                if key not in tree or file_bytes(safe_path(root,path),MAX_FILE) is None: fail('UNTRACK_CONFLICT','Stop-tracking requires a tracked file with preserved working content.',409)
                changes[key]=(None,None)
        elif kind=='apply_git_patch':
            changes=self.git_patch_changes(root,head,objfmt,tree,p)
        elif kind in ('integrate_revision','integrate_branch'):
            target=exact_commit(self.s,root,p['revision'])
            if kind=='integrate_revision':
                parent,previous,incoming=reverse_entries(self.s,root,target)
                extra={'integrated_revision':target}
            else:
                if self.s.git.run(root,'merge-base','--is-ancestor',target,head,allow=(0,1))[0]==0: fail('NO_SELECTED_CHANGE','Target already incorporated.')
                rc,raw=self.s.git.run(root,'merge-base','--all',head,target,allow=(0,1))
                bases=raw.splitlines()
                if rc or len(bases)!=1: fail('INTEGRATION_CONFLICT','Exactly one merge base required.',409)
                parent=bases[0].decode();previous=self.tree(root,parent);incoming=self.tree(root,target)
                extra={'integrated_revision':target,'merge_base':parent,'additional_parent':target}
            conflicts=[]
            for key in sorted(set(previous)|set(incoming)):
                old,new=previous.get(key),incoming.get(key);current=tree.get(key)
                if old==new or current==new: continue
                if current!=old: conflicts.append(key.decode('utf-8','replace'));continue
                changes[key]=(new[0],blob(self.s,root,new)) if new else (None,None)
            if conflicts: fail('INTEGRATION_CONFLICT','Overlapping paths require explicit resolution: '+', '.join(conflicts[:8]),409)
        else: raise AssertionError(kind)
        paths=selection([k.decode('utf-8') for k in changes]);selected=[];content={};total=0
        keys={k.decode('utf-8','replace').casefold():k for k in set(index)|set(tree)}
        for path in paths:
            key=path.encode();base=tree.get(key);staged=index.get(key);mode,data=changes[key]
            if keys.get(path.casefold(),key)!=key: fail('CASE_COLLISION','Path spelling collision.',422)
            dest=safe_path(root,path)
            if staged!=base: fail('INTEGRATION_CONFLICT','Selected path contains unrelated staged changes.',409)
            if base and base[0] not in ('100644','100755'): fail('UNSUPPORTED_ENTRY','Only regular files supported.',422)
            # Bind the current worktree bytes as evidence but never replace them.
            current=file_bytes(dest,MAX_FILE)
            if data is not None:
                if len(data)>MAX_FILE: fail('CONTENT_TOO_LARGE','Patch file exceeds limit.',422)
                total+=len(data);content[path]=data
                oid=hashlib.new(objfmt,b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest();entry=(mode,oid)
            else: entry=None
            if entry==base: fail('NO_SELECTED_CHANGE','Patch target equals current revision.')
            if total>MAX_TOTAL: fail('CONTENT_TOO_LARGE','Composition exceeds selected content budget.',422)
            selected.append({'path':path,'base':list(base) if base else None,'index':list(staged) if staged else None,'target':list(entry) if entry else None,'content_sha256':signature(data),'preserved_worktree_sha256':signature(current)})
        if self.s.git.state(root)!=state or signature(file_bytes(gd/'index',MAX_INDEX))!=signature(original) or signature(file_bytes(gd/'config',MAX_INDEX))!=config: fail('STALE_PLAN','Repository changed during observation.',412)
        return {'state':state,'index_sha256':signature(original),'config_sha256':config,'object_format':objfmt,'identity':{'name':name,'email':email},'selected':selected,**extra},content,original,index,tree
    def plan_composition(self,pid,version,kind,**params):
        root=self.write_root(pid,version);params['message']=clean_text(params['message'],'commit message',1024)
        e,*_=self.composition(root,kind,params)
        return self.h.save_plan(pid,version,kind,e,source='composition',**params,effects={'working_files_written':False,'new_commit':True,'selected_index_updated':True,'push':False})

    def git_patch_export(self,pid,before,after,paths):
        root=self.read_root(pid);exact_commit(self.s,root,before);exact_commit(self.s,root,after);paths=selection(paths)
        raw=self.git(root,'--literal-pathspecs','diff','--binary','--full-index','--no-ext-diff','--no-textconv','--no-renames','--no-color',before,after,'--',*paths,output_limit=PATCH_LIMIT//2)
        if not raw: fail('NO_SELECTED_CHANGE','Patch is empty.')
        return {'format':'git-diff','data':b64(raw),'sha256':sha(raw),'paths':paths,'before':before,'after':after}

    def git_patch_changes(self,root,head,objfmt,tree,p):
        # Apply only to a private index/object store. The original repository
        # is an alternate read source; planning cannot write its objects/refs.
        paths=selection(p['paths']);raw=unb64(p['data'])
        if not raw or type(p['reverse']) is not bool: fail('INVALID_PATCH','Require patch bytes and explicit reverse boolean.')
        with tempfile.TemporaryDirectory(prefix='revision-patch-',dir=self.s.state_root) as td:
            tmp=Path(td);hooks=tmp/'empty-hooks';hooks.mkdir();repo=tmp/'scratch.git';repo.mkdir()
            self.git(repo,'init','--bare','--template=','--object-format='+objfmt)
            (repo/'objects/info/alternates').write_bytes((root/'.git/objects').as_posix().encode('utf-8')+b'\n')
            self.git(repo,'read-tree',head,hooks_path=hooks)
            args=['apply','--cached','--binary','--whitespace=nowarn']+(['--reverse'] if p['reverse'] else [])+['-']
            try: self.git(repo,*args,stdin_data=raw,hooks_path=hooks)
            except Exception as exc:
                if getattr(exc,'code',None)=='GIT_REFUSED': fail('PATCH_CONFLICT','Git patch cannot be applied to the pinned current tree.',409)
                raise
            result=parse_entries(self.git(repo,'ls-files','--stage','-z'))
            changed={k for k in set(tree)|set(result) if tree.get(k)!=result.get(k)}
            if changed!={v.encode() for v in paths}: fail('PATCH_SCOPE_MISMATCH','Actual patch effects must exactly match approved paths.',409)
            return {k:(result[k][0],blob(self.s,repo,result[k])) if k in result else (None,None) for k in changed}

    def ignore_rules(self,pid,path):
        root=self.read_root(pid);path=historical_path(path)
        if path.split('/')[-1]!='.gitignore': fail('INVALID_SELECTION','Only literal .gitignore files are supported.')
        dest=safe_path(root,path);data=file_bytes(dest,64*1024)
        try: text=data.decode('utf-8') if data is not None else ''
        except UnicodeError: fail('UNSUPPORTED_CONTENT','Ignore rules must be UTF-8.',422)
        newline='crlf' if '\r\n' in text and '\n' not in text.replace('\r\n','') else 'lf' if '\r' not in text else 'mixed'
        return {'path':path,'exists':data is not None,'sha256':signature(data),'lines':text.splitlines(),'newline':newline,'terminal_newline':text.endswith('\n')}

    def file_replacement(self,root,plan):
        """Explicit replacement of approved current bytes, including dirty files.
        Uses B3's same-volume preserved-original journal, not a direct write.
        """
        import os
        from .historical_ops import regular_evidence
        path=historical_path(plan['path']);dest=safe_path(root,path)
        if not dest.parent.is_dir(): fail('UNSUPPORTED_PATH','Destination parent must exist.',422)
        state=self.a.check_repo(root);gd=root/'.git';idx=signature(file_bytes(gd/'index',MAX_INDEX));cfg=signature(file_bytes(gd/'config',MAX_INDEX))
        tree=self.tree(root,state['head_oid']);index=parse_entries(self.git(root,'ls-files','--stage','-z'));key=path.encode()
        if any(k.decode('utf-8','replace').casefold()==path.casefold() and k!=key for k in set(index)|set(tree)): fail('CASE_COLLISION','Destination spelling differs.',422)
        if any(e and e[0] not in ('100644','100755') for e in (tree.get(key),index.get(key))): fail('UNSUPPORTED_ENTRY','Only regular files supported.',422)
        current=regular_evidence(dest)
        if (current['sha256'] if current else None)!=plan['expected_sha256']: fail('STALE_PLAN','Approved destination bytes changed.',412)
        attrs=self.git(root,'check-attr','-z','filter','text','eol','working-tree-encoding','ident','crlf','--',path).split(b'\0')
        if any(x not in (b'unspecified',b'unset') for x in attrs[2::3]): fail('UNSUPPORTED_CONTENT_CONVERSION','Destination has content conversion.',422)
        if plan['kind']=='materialize_revision_absence':
            revision=exact_commit(self.s,root,plan['revision'])
            if tree_entry(self.s,root,revision,path) is not None or current is None: fail('HISTORICAL_ABSENCE_REQUIRED','Approved historical path must be absent and current path must exist.',409)
            target=None;data=None
        elif plan['kind']=='remove_archived_file':
            ref=self.ref(root,'refs/heads/revision-archive/',plan['name']);archive=exact_commit(self.s,root,plan['revision'])
            tip=self.ref_oid(root,ref)
            if not tip or self.s.git.run(root,'merge-base','--is-ancestor',archive,tip,allow=(0,1))[0]: fail('ARCHIVE_NOT_REACHABLE','Approved archive revision is not retained by its archive branch.',409)
            entry=tree_entry(self.s,root,archive,path);data=blob(self.s,root,entry)
            if data is None or current is None or current['sha256']!=sha(data) or (os.name!='nt' and current['executable']!=(entry[0]=='100755')): fail('ARCHIVE_CONTENT_MISMATCH','Current working file must exactly match archived bytes and mode.',409)
            target=None;data=None
        elif plan['kind']=='edit_ignore_rules':
            if path.split('/')[-1]!='.gitignore': fail('INVALID_SELECTION','Only literal .gitignore files are supported.')
            lines=plan['lines'];newline=plan['newline'];terminal=plan['terminal_newline']
            if not isinstance(lines,list) or len(lines)>2000 or any(not isinstance(x,str) or any(c in x for c in '\r\n\0') for x in lines) or newline not in ('lf','crlf') or type(terminal) is not bool: fail('INVALID_RULES','Supply ordered single-line rules and explicit newline format.')
            sep='\r\n' if newline=='crlf' else '\n';data=(sep.join(lines)+(sep if terminal and lines else '')).encode('utf-8')
            if len(data)>64*1024: fail('CONTENT_TOO_LARGE','Ignore rules exceed budget.',422)
            executable=current['executable'] if current else False if os.name!='nt' else None
        else:
            exact_commit(self.s,root,plan['revision']);entry=tree_entry(self.s,root,plan['revision'],plan.get('historical_path') or path)
            if entry is None: fail('HISTORICAL_FILE_NOT_FOUND','Historical source is absent.',404)
            data=blob(self.s,root,entry);executable=entry[0]=='100755' if os.name!='nt' else None
        target={'sha256':sha(data),'size':len(data),'executable':executable} if data is not None else None
        if current==target: fail('NO_SELECTED_CHANGE','Destination already contains approved bytes.',422)
        if self.s.git.state(root)!=state or signature(file_bytes(gd/'index',MAX_INDEX))!=idx or signature(file_bytes(gd/'config',MAX_INDEX))!=cfg or regular_evidence(dest)!=current: fail('STALE_PLAN','Destination or repository changed during observation.',412)
        return {'state':state,'index_sha256':idx,'config_sha256':cfg,'before':current,'target':target},data

    def plan_file_replacement(self,pid,version,kind,**params):
        root=self.write_root(pid,version);e,_=self.file_replacement(root,{'kind':kind,**params})
        return self.h.save_plan(pid,version,kind,e,**params,effects={'working_file':params['path'],'commit':False,'index_changed':False,'preserve_original':True})
