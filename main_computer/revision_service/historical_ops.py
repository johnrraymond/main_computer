"""Historical mutations composed over the B2 approval/operation authority.
Working restore deliberately does not commit. Reversal deliberately does not
write working files. Installation restoration is restricted to a digest-bound
website scope; all other existing admission laws remain in force.
"""
from __future__ import annotations

import os
from pathlib import Path
import stat
import tempfile
import time
import uuid

from .service import clean_text, fail
from .selected import (ACTIVE, MAX_FILE, MAX_INDEX, TTL, canonical, file_bytes,
                       parse_entries, process_may_be_alive, safe_path, sha, signature)
from .history import exact_commit, tree_entry, blob, historical_path, REF_NAME


def reverse_entries(service,root,revision):
    exact_commit(service,root,revision)
    raw=service.git.run(root,'cat-file','commit',revision)[1].split(b'\n\n',1)[0]
    parents=[x[7:].decode('ascii') for x in raw.splitlines() if x.startswith(b'parent ')]
    if len(parents)>1:
        fail('MERGE_PARENT_REQUIRED','Reversing a merge requires an explicitly governed parent selection.',422)
    parent=parents[0] if parents else None
    def entries(oid):
        return parse_entries(service.git.run(root,'ls-tree','-r','-z',oid)[1],tree=True) if oid else {}
    return parent,entries(parent),entries(revision)


def regular_evidence(path):
    try: st=path.lstat()
    except FileNotFoundError: return None
    if not stat.S_ISREG(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400:
        fail('UNSUPPORTED_PATH','Recovery file is not a regular local file.',422)
    data=file_bytes(path,MAX_FILE)
    if data is None: fail('STALE_PLAN','File disappeared during observation.',412)
    return {'sha256':sha(data),'size':len(data),'executable':bool(st.st_mode&stat.S_IXUSR) if os.name!='nt' else None}


def restore_folder(root,op):
    path=root/'.git'/('revision-service-restore-'+op)
    if path.exists() or path.is_symlink():
        st=path.lstat()
        if not stat.S_ISDIR(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400 or path.is_symlink():
            fail('RECOVERY_BLOCKED','Invalid private recovery directory.',409)
    return path


class HistoricalOperations:
    def __init__(self,selected):
        self.a=selected; self.s=selected.s

    def save_plan(self,pid,version,kind,evidence,**params):
        payload={'id':uuid.uuid4().hex,'kind':kind,'project_id':pid,'expected_version':version,
                 'evidence':evidence,'expires_at':time.time()+TTL,'push':False,**params}
        digest=sha(canonical(payload).encode())
        with self.a.db(write=True) as db:
            root=self.a.project(db,pid,version)
            from .cutover import authorize_plan, installation_descendant
            if root in self.s.production_paths and installation_descendant(self.s.main_root,root):
                authorize_plan(self.s,root,payload)
            db.execute('INSERT INTO revision_plans VALUES (?,?,?,?)',(payload['id'],pid,digest,canonical(payload)))
        return {**payload,'digest':digest}

    def plan_restore(self,pid,version,revision,path,historical,*,website_site=None):
        from .cutover import authorize_plan, protected_installation
        path=historical_path(path);historical=historical_path(path if historical is None else historical)
        with self.a.db() as db: root=self.a.project(db,pid,version)
        binding={}
        if website_site is not None:
            from .website_scope import resolve, admit_intent
            scope=resolve(self.s,website_site,pid)
            admit_intent(scope,{'kind':'restore_historical_file','path':path,'historical_path':historical})
            if protected_installation(self.s,root):
                binding={'website_site':scope['site_id']}
        authorize_plan(self.s,root,{'kind':'restore_historical_file','path':path,'historical_path':historical,**binding})
        evidence,_=self.restore_snapshot(root,revision,path,historical,website_bound=bool(binding))
        return self.save_plan(pid,version,'restore_historical_file',evidence,revision=revision,path=path,historical_path=historical,**binding,
                              effects={'working_file':path,'commit':False,'index_changed':False,'dirty_file_policy':'refuse'})

    def restore_line_policy(self,root,path,*,website_bound):
        # Git's read wrapper excludes system/global config and attributes.
        # No Git filter, checkout, encoding, or external process is invoked.
        names=('filter','text','eol','working-tree-encoding','ident','crlf')
        parts=self.a.git(root,'check-attr','-z',*names,'--',path).split(b'\0')
        if len(parts)!=3*len(names)+1 or parts[-1]!=b'' or any(
                parts[i*3]!=path.encode() or parts[i*3+1]!=name.encode()
                for i,name in enumerate(names)):
            fail('CONTENT_UNVERIFIED','Malformed destination attribute observation.',422)
        attrs=dict(zip(names,parts[2::3]))
        inactive=(b'unspecified',b'unset')
        if all(v in inactive for v in attrs.values()): return None
        if (website_bound and attrs['text']==b'set' and attrs['eol'] in (b'lf',b'crlf')
                and all(attrs[n] in inactive for n in ('filter','working-tree-encoding','ident','crlf'))):
            return attrs['eol'].decode('ascii')
        fail('UNSUPPORTED_CONTENT_CONVERSION','Restore destination uses unsupported Git content conversion.',422)

    @staticmethod
    def restore_worktree_bytes(data,policy):
        if policy is None: return data
        # Explicit normalized text only. Refuse noncanonical historical blobs
        # instead of guessing how an old or binary blob should be normalized.
        if b'\r' in data or b'\0' in data:
            fail('UNSUPPORTED_CONTENT_CONVERSION','Historical text blob is not canonical LF text.',422)
        if policy=='crlf':
            if len(data)+data.count(b'\n')>MAX_FILE:
                fail('CONTENT_TOO_LARGE','Restored working file exceeds 16 MiB.',422)
            return data.replace(b'\n',b'\r\n')
        return data

    def restore_snapshot(self,root,revision,path,historical,*,website_bound=False):
        # A scoped installation restore still validates the entire index and
        # HEAD inventory for conflicts. Use the existing index-size budget for
        # these three metadata observations, not the ordinary 512 KiB read cap.
        inventory_limit=MAX_INDEX if website_bound else None
        state=self.a.check_repo(root,incumbent_hooks=website_bound,inventory_limit=inventory_limit)
        if not state['head_oid']: fail('HEAD_UNRESOLVED','Historical restoration requires a current revision.',422)
        gd=root/'.git'; idx=signature(file_bytes(gd/'index',MAX_INDEX)); cfg=signature(file_bytes(gd/'config',MAX_INDEX))
        exact_commit(self.s,root,revision)
        target=tree_entry(self.s,root,revision,historical)
        if target is None: fail('HISTORICAL_FILE_NOT_FOUND','Historical source path is absent.',404)
        policy=self.restore_line_policy(root,path,website_bound=website_bound)
        data=self.restore_worktree_bytes(blob(self.s,root,target),policy)
        destination=safe_path(root,path)
        if not destination.parent.is_dir(): fail('UNSUPPORTED_PATH','Restore destination parent must already exist.',422)
        key=path.encode(); index=parse_entries(self.a.git(root,'ls-files','--stage','-z',output_limit=inventory_limit))
        tree=parse_entries(self.a.git(root,'ls-tree','-r','-z',state['head_oid'],output_limit=inventory_limit),tree=True)
        if any(k.decode('utf-8',errors='replace').casefold()==path.casefold() and k!=key for k in set(index)|set(tree)):
            fail('CASE_COLLISION','Destination spelling conflicts with existing tracked path.',422)
        base=tree.get(key); staged=index.get(key)
        if staged!=base: fail('DIRTY_RESTORE_DESTINATION','Commit or otherwise preserve staged destination changes first.',409)
        current=regular_evidence(destination)
        if base is None:
            if current is not None: fail('DIRTY_RESTORE_DESTINATION','Untracked destination would be overwritten.',409)
            rc,_=self.s.git.run(root,'check-ignore','--no-index','-q','--',path,allow=(0,1))
            if rc==0: fail('IGNORED_SELECTION','Restore destination is ignored.',422)
        else:
            base_bytes=self.restore_worktree_bytes(blob(self.s,root,base),policy)
            if current is None or current['sha256']!=sha(base_bytes) or (os.name!='nt' and current['executable']!=(base[0]=='100755')):
                fail('DIRTY_RESTORE_DESTINATION','Preserve working destination changes before restoration.',409)
        target_file={'sha256':sha(data),'size':len(data),'executable':target[0]=='100755' if os.name!='nt' else None}
        if current==target_file: fail('NO_SELECTED_CHANGE','Destination already contains this historical content.',422)
        if self.s.git.state(root)!=state or signature(file_bytes(gd/'index',MAX_INDEX))!=idx or signature(file_bytes(gd/'config',MAX_INDEX))!=cfg or regular_evidence(destination)!=current:
            fail('STALE_PLAN','Repository changed while observing restoration.',412)
        if self.restore_line_policy(root,path,website_bound=website_bound)!=policy:
            fail('STALE_PLAN','Destination line-ending policy changed during observation.',412)
        return {'state':state,'index_sha256':idx,'config_sha256':cfg,'before':current,'target':target_file,'blob_oid':target[1],
                **({'line_ending_policy':policy} if policy is not None else {})},data

    def plan_checkpoint(self,pid,version,revision,name):
        if not isinstance(name,str) or not REF_NAME.fullmatch(name): fail('INVALID_REF','Invalid checkpoint name.')
        with self.a.db() as db: root=self.a.project(db,pid,version)
        self.a.check_repo(root); exact_commit(self.s,root,revision)
        ref='refs/tags/'+name
        rc,_=self.s.git.run(root,'check-ref-format',ref,allow=(0,1))
        if rc: fail('INVALID_REF','Invalid Git checkpoint ref.')
        if self.tag_oid(root,ref) is not None: fail('CHECKPOINT_EXISTS','Checkpoint name already exists.',409)
        return self.save_plan(pid,version,'establish_checkpoint',{'ref':ref,'target_oid':revision,'previous_oid':None},
                              revision=revision,name=name,effects={'tag':ref,'overwrite':False,'push':False})

    def tag_oid(self,root,ref):
        rc,raw=self.s.git.run(root,'rev-parse','--verify',ref,allow=(0,128))
        return raw.strip().decode('ascii') if rc==0 else None

    def execute(self,op,plan,root):
        if plan['kind'] in ('restore_historical_file','materialize_revision_file','edit_ignore_rules','remove_archived_file','materialize_revision_absence'): return self.restore(op,plan,root)
        if plan['kind']=='establish_checkpoint': return self.checkpoint(op,plan,root)
        raise AssertionError(plan['kind'])

    def restore(self,op,plan,root):
        if plan.get('website_site') is not None:
            from .website_scope import resolve, admit_intent
            admit_intent(resolve(self.s,plan['website_site'],plan['project_id']),plan)
        expected=plan['evidence'];gd=root/'.git';dest=safe_path(root,plan['path'])
        try:
            if plan['kind']=='restore_historical_file':
                observed,data=self.restore_snapshot(root,plan['revision'],plan['path'],plan['historical_path'],website_bound=bool(plan.get('website_site')))
            else:
                from .advanced import Advanced
                observed,data=Advanced(self.a).file_replacement(root,plan)
        except Exception as exc:
            if getattr(exc,'code',None) in ('NO_SELECTED_CHANGE','DIRTY_RESTORE_DESTINATION'): fail('STALE_PLAN','Restore destination changed after approval.',412)
            raise
        if observed!=expected: fail('STALE_PLAN','Restore state changed after approval.',412)
        folder=restore_folder(root,op);folder.mkdir(mode=0o700)
        candidate=folder/'candidate'; backup=folder/'previous'
        if data is not None:
            with candidate.open('xb') as f:
                f.write(data);f.flush();os.fsync(f.fileno())
            if os.name!='nt': candidate.chmod(0o755 if expected['target']['executable'] else 0o644)
        if regular_evidence(candidate)!=expected['target']: fail('CONTENT_UNVERIFIED','Prepared restore bytes differ.',409)
        # Validate same-volume hardlink support before displacing the old file.
        if folder.stat().st_dev!=dest.parent.stat().st_dev:
            fail('UNSUPPORTED_PATH','Restore must remain on the repository metadata volume.',422)
        probe=folder/'link-probe'
        if data is not None:
            try:
                os.link(candidate,probe);probe.unlink()
            except OSError:
                fail('INDEX_LOCK_UNAVAILABLE','Restore requires same-volume hardlink support.',422)
        receipt={'kind':'working_restore' if plan['kind']=='restore_historical_file' else plan['kind'],'path':plan['path'],'revision':plan.get('revision'),'historical_path':plan.get('historical_path'),
                 'before':expected['before'],'target':expected['target'],'backup_retained':expected['before'] is not None,
                 'index_changed':False,'committed':False,'pushed':False}
        # Commit journal before relocating any existing file. No overwrite of a
        # destination that appears between relocation and publication.
        with self.a.db(write=True) as db:
            self.a.project(db,plan['project_id'],plan['expected_version'])
            if self.a.get_op(db,op)['state']!='running': fail('OPERATION_CANCELLED','Restore cancelled.',409)
            self.a.change(db,op,'prepared',receipt=receipt)
        with self.a.db(write=True) as db:
            self.a.project(db,plan['project_id'],plan['expected_version'])
            self.assert_restore_context(root,plan)
            dest=safe_path(root,plan['path'])
            if plan['kind']=='remove_archived_file':
                from .advanced import Advanced
                rechecked,_=Advanced(self.a).file_replacement(root,plan)
                if rechecked!=expected: fail('STALE_PLAN','Archive reachability or destination changed.',412)
            if regular_evidence(dest)!=expected['before'] or regular_evidence(candidate)!=expected['target']:
                fail('STALE_PLAN','Restore destination changed before publication.',412)
            if expected['before'] is not None:
                if backup.exists(): fail('RECOVERY_BLOCKED','Recovery backup already exists.',409)
                os.rename(dest,backup)
                if regular_evidence(backup)!=expected['before']:
                    fail('RECOVERY_BLOCKED','Relocated original differs from approved evidence; preserved in recovery directory.',409)
            if data is not None:
                os.link(candidate,dest) # exclusive publication, never clobber a concurrent file
            if (data is not None and not os.path.samefile(candidate,dest)) or regular_evidence(dest)!=expected['target']:
                fail('CONTENT_UNVERIFIED','Restored content could not be verified.',409)
            self.assert_restore_context(root,plan)
            self.a.change(db,op,'succeeded',receipt={**receipt,'verified':True})
        # Never discard the original file. It is intentionally retained in
        # private metadata; cleanup policy is a future explicit operation.
        candidate.unlink(missing_ok=True)

    def assert_restore_context(self,root,plan):
        from .cutover import authorize_plan
        authorize_plan(self.s,root,plan)
        expected=plan['evidence'];gd=root/'.git'
        if self.s.git.state(root)!=expected['state'] or signature(file_bytes(gd/'index',MAX_INDEX))!=expected['index_sha256'] or signature(file_bytes(gd/'config',MAX_INDEX))!=expected['config_sha256']:
            fail('RECOVERY_BLOCKED','Repository branch, index or config differs from approved restoration.',409)
        if plan['kind']=='restore_historical_file' and plan.get('website_site') is not None:
            if self.restore_line_policy(root,plan['path'],website_bound=True)!=expected.get('line_ending_policy'):
                fail('RECOVERY_BLOCKED','Destination line-ending policy differs from approved restoration.',409)

    def checkpoint(self,op,plan,root):
        expected=plan['evidence'];ref=expected['ref'];target=expected['target_oid']
        self.a.check_repo(root);exact_commit(self.s,root,target)
        if self.tag_oid(root,ref) is not None: fail('CHECKPOINT_EXISTS','Checkpoint name is no longer available.',409)
        receipt={'kind':'checkpoint','ref':ref,'target_oid':target,'pushed':False}
        with tempfile.TemporaryDirectory(prefix='revision-'+op+'-',dir=self.s.state_root) as tmp:
            hooks=Path(tmp)/'hooks';hooks.mkdir()
            with self.a.db(write=True) as db:
                self.a.project(db,plan['project_id'],plan['expected_version'])
                if self.a.get_op(db,op)['state']!='running': fail('OPERATION_CANCELLED','Checkpoint cancelled.',409)
                self.a.change(db,op,'prepared',receipt=receipt)
            with self.s.git.ref_writer(root,hooks) as writer:
                with self.a.db(write=True) as db:
                    self.a.project(db,plan['project_id'],plan['expected_version'])
                    value=self.a.get_op(db,op);value['ref_writer_pid']=writer.pid
                    db.execute('UPDATE revision_operations SET payload=? WHERE id=?',(canonical(value),op))
                with self.a.db(write=True) as db:
                    self.a.project(db,plan['project_id'],plan['expected_version'])
                    self.s.git.finish_ref_writer(writer,ref,target,'0'*len(target),allow_tag=True)
                    if self.tag_oid(root,ref)!=target: fail('CHECKPOINT_UNVERIFIED','Checkpoint ref could not be verified.',409)
                    self.a.change(db,op,'succeeded',receipt={**receipt,'verified':True},ref_writer_finished=True)

    def reconcile(self,op,confirm):
        if confirm is not True: fail('APPROVAL_REQUIRED','Explicit recovery approval required.')
        cleanup=None
        with self.a.operation_lock(op),self.a.db(write=True) as db:
            value=self.a.get_op(db,op);plan=self.a.get_plan(db,value['plan_id']);row,_=self.s.record(db,plan['project_id'])
            root=self.a.project(db,plan['project_id'],row['version']);receipt=value.get('receipt')
            if value['state'] not in ACTIVE:
                if value['state']=='succeeded' and plan['kind'] in ('restore_historical_file','materialize_revision_file','edit_ignore_rules','remove_archived_file','materialize_revision_absence'):
                    folder=restore_folder(root,op);candidate=folder/'candidate';dest=safe_path(root,plan['path'])
                    if regular_evidence(candidate) is not None and regular_evidence(dest) is not None and os.path.samefile(candidate,dest):
                        candidate.unlink()
                return value
            if not receipt:
                return self.a.change(db,op,'failed',code='INTERRUPTED_BEFORE_PREPARE')
            if plan['kind']=='establish_checkpoint':
                if value.get('ref_writer_pid') and not value.get('ref_writer_finished') and process_may_be_alive(value['ref_writer_pid']):
                    fail('OPERATION_ACTIVE','Recorded Git ref writer may still be active.',409)
                observed=self.tag_oid(root,receipt['ref'])
                if observed==receipt['target_oid']:
                    return self.a.change(db,op,'succeeded',receipt={**receipt,'verified':True,'reconciled':True},code='RECONCILED')
                if observed is None: return self.a.change(db,op,'failed',code='INTERRUPTED_BEFORE_REF_UPDATE')
                fail('RECOVERY_BLOCKED','Checkpoint name now refers to another object.',409)
            self.assert_restore_context(root,plan)
            folder=restore_folder(root,op);candidate=folder/'candidate';backup=folder/'previous';dest=safe_path(root,plan['path'])
            before,target=receipt['before'],receipt['target'];current=regular_evidence(dest);saved=regular_evidence(backup)
            if regular_evidence(candidate)!=target: fail('RECOVERY_BLOCKED','Prepared restoration candidate is missing or changed.',409)
            if current==before and saved is None and before is not None:
                result=self.a.change(db,op,'failed',code='INTERRUPTED_BEFORE_FILE_RELOCATION');cleanup=candidate
            elif target is None and saved==before and current is None:
                result=self.a.change(db,op,'succeeded',receipt={**receipt,'verified':True,'reconciled':True},code='RECONCILED')
            elif saved==before and current is None:
                # Original was either absent or was durably preserved. Complete
                # only with exclusive publication, never overwrite a foreign file.
                os.link(candidate,dest)
                if regular_evidence(dest)!=target or not os.path.samefile(candidate,dest): fail('RECOVERY_BLOCKED','Restored content could not be verified.',409)
                result=self.a.change(db,op,'succeeded',receipt={**receipt,'verified':True,'reconciled':True},code='RECONCILED');cleanup=candidate
            elif saved==before and current==target and os.path.samefile(candidate,dest):
                result=self.a.change(db,op,'succeeded',receipt={**receipt,'verified':True,'reconciled':True},code='RECONCILED');cleanup=candidate
            else: fail('RECOVERY_BLOCKED','Working file or preserved original changed; no file overwritten.',409)
        if cleanup is not None: cleanup.unlink(missing_ok=True)
        return result
