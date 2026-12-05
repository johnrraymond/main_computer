"""Durable scheduler. Plans/executes only through the admitted revision authority.
A group job has one immutable batch and distinct deterministic execution keys.
There is no automatic resubmission after a terminal/ambiguous operation failure.
"""
from __future__ import annotations
from contextlib import contextmanager
import os
import time
from .revision_group_store import GroupError, fail, sha, canonical, TERMINAL

ACTIVE={'queued','running','prepared'}
RETRYABLE={'REPOSITORY_BUSY','OPERATION_BUSY','REMOTE_TIMEOUT','GITEA_UNAVAILABLE','GIT_UNAVAILABLE','GROUP_SOURCE_BUSY','OPERATION_CAPACITY','REVISION_BUSY','DATABASE_BUSY'}
MAX_RETRIES=5

@contextmanager
def scheduler_lock(root):
    """One runner per state root across process restarts. OS releases on death."""
    path=root/'revision-groups.scheduler.lock'
    with path.open('a+b') as f:
        f.seek(0,os.SEEK_END)
        if f.tell()==0:f.write(b'\0');f.flush()
        f.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            yield False;return
        try:yield True
        finally:
            f.seek(0)
            if os.name=='nt':msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(f.fileno(),fcntl.LOCK_UN)

class GroupRunner:
    def __init__(self,store,backend,*,stopping=lambda:False):self.store=store;self.backend=backend;self.stopping=stopping
    def key(self,j):return sha(f"revision-group:{j['id']}:{j['phase']}:{j['attempt']}".encode())[:32]
    def set(self,j,**values):
        j.update(values,updated_at=self.store.clock())
        with self.store.db(True) as db:self.store.save_job(db,j)
        return j
    def block(self,j,code,detail=None):
        return self.set(j,state='blocked',error={'code':code,'detail':detail,'operation_id':j.get('operation_id'),'phase':j['phase']})
    def retry(self,gid,jid,version):
        with scheduler_lock(self.store.root) as locked:
            if not locked:fail('GROUP_SCHEDULER_BUSY','Retry when scheduler is idle.',409)
            with self.store.db(True) as db:
                g=self.store.group(db,gid);self.store.check_version(g,version);j=self.store.job(db,jid)
                if j['group_id']!=gid or j['state']!='blocked':fail('GROUP_JOB_NOT_BLOCKED','Expected blocked job.',409)
                if j['plan']:
                    op=self.backend.lookup(j['project_id'],self.key(j))
                    if j['operation_id'] and not op:fail('GROUP_OPERATION_LOST','Recorded operation missing; no retry.',409)
                    if op:
                        if op['state'] in ACTIVE or op['state']=='recovery_required':fail('GROUP_RECONCILIATION_REQUIRED','Use the existing revision operation reconcile route first.',409)
                        if op['state']=='succeeded':
                            j.update(state='waiting',error=None,not_before=self.store.clock());self.store.save_job(db,j);return j
                        if op['state'] not in ('failed','cancelled') or op.get('receipt'):fail('GROUP_RECONCILIATION_REQUIRED','Cannot safely replay an operation with prepared effects.',409)
                # No released/prepared effect. Preserve exact snapshot and original head;
                # subsequent planning verifies head and content before new submission.
                j.update(state='waiting',error=None,plan=None,operation_id=None,attempt=j['attempt']+1,retry_count=0,not_before=self.store.clock(),updated_at=self.store.clock());self.store.save_job(db,j);return j
    def finish_local_only(self,gid,jid,version):
        with scheduler_lock(self.store.root) as locked:
            if not locked:fail('GROUP_SCHEDULER_BUSY','Finish when scheduler is idle.',409)
            with self.store.db(True) as db:
                g=self.store.group(db,gid);self.store.check_version(g,version);j=self.store.job(db,jid)
                if j['group_id']!=gid or j['phase']!='publish' or j['state'] in TERMINAL or not j['commit_revision']:fail('GROUP_NO_LOCAL_COMMIT','Expected unfinished publication after a verified local commit.',409)
                if j['plan']:
                    op=self.backend.lookup(j['project_id'],self.key(j))
                    if op and (op['state'] not in ('failed','cancelled') or op.get('receipt')):fail('GROUP_RECONCILIATION_REQUIRED','Resolve the existing remote operation before abandoning publication.',409)
                    if j['operation_id'] and not op:fail('GROUP_OPERATION_LOST','Recorded remote operation missing.',409)
                j['publication_disposition']='explicitly_skipped';self.store.finish(db,j);return j
    def tick(self):
        summary={'advanced':0,'blocked':0,'busy':False,'errors':[]}
        with scheduler_lock(self.store.root) as locked:
            if not locked:summary['busy']=True;return summary
            for g in self.store.list():
                if self.stopping():break
                if g.get('archived'):continue
                j=None
                try:
                    with self.store.db() as db:j=self.store.active(db,g['id'])
                    if j is None:j=self.store.enqueue(g['id'])
                    if j is None:continue
                    if j['state']=='blocked':
                        if j['plan']:
                            op=self.backend.lookup(j['project_id'],self.key(j))
                            if op and op['state']=='succeeded':self.set(j,state='waiting',error=None)
                            else:continue
                        else:continue
                    if self.store.clock()<j['not_before']:continue
                    self.advance(g,j);summary['advanced']+=1
                except Exception as exc:
                    code=getattr(exc,'code',None) or ('DATABASE_BUSY' if type(exc).__name__=='OperationalError' else 'GROUP_RUNNER_ERROR')
                    detail=str(exc)[:300] if isinstance(exc,GroupError) else type(exc).__name__
                    if j is not None:
                        # Never silently retry an already planned or submitted effect.
                        if j['plan'] is None and code in RETRYABLE and j['retry_count']<MAX_RETRIES:
                            self.set(j,retry_count=j['retry_count']+1,not_before=self.store.clock()+min(300,2**(j['retry_count']+1)),error={'code':code,'detail':detail,'phase':j['phase']})
                        else:self.block(j,code,detail);summary['blocked']+=1
                    else:self.store.note_error(g['id'],code)
                    summary['errors'].append({'group_id':g['id'],'job_id':j['id'] if j else None,'code':code,'detail':detail})
        return summary
    def advance(self,g,j):
        # Observe any existing execution first, even while paused. Never start
        # another mutation while the policy's pause flag is set.
        if j['plan'] is not None:
            op=self.backend.lookup(j['project_id'],self.key(j))
            if op:
                if op.get('plan_id')!=j['plan']['id']:fail('GROUP_OPERATION_MISMATCH','Execution key resolved to another plan.',409)
                if j['operation_id']!=op['id']:self.set(j,operation_id=op['id'])
                if op['state'] in ACTIVE:return
                if op['state']!='succeeded':self.block(j,op.get('code') or 'REVISION_OPERATION_'+op['state'].upper());return
                if not op.get('receipt',{}).get('verified'):fail('GROUP_RECEIPT_UNVERIFIED','Operation succeeded without verified receipt.',409)
                if j['phase']=='commit':
                    revision=self.backend.verify_commit(g,j,op,self.store.snapshots(j))
                    j.update(commit_revision=revision,commit_operation_id=op['id'],committed_at=self.store.clock(),phase='publish' if j['policy']['publication'] else 'done',plan=None,operation_id=None,attempt=0,retry_count=0,error=None,updated_at=self.store.clock())
                    with self.store.db(True) as db:
                        if j['phase']=='done':self.store.finish(db,j)
                        else:self.store.save_job(db,j)
                    return
                self.backend.verify_publication(g,j,op)
                j['publication_operation_id']=op['id']
                with self.store.db(True) as db:self.store.finish(db,j)
                return
            if j['operation_id']:fail('GROUP_OPERATION_LOST','Previously recorded operation missing; no replay.',409)
            if g['paused'] or self.stopping():return
            # A lost response is resolved by deterministic lookup and exact same
            # plan/key. Expired never-submitted plans require explicit retry.
            if self.store.clock()>j['plan']['expires_at']:fail('GROUP_PLAN_EXPIRED','Approved group plan expired before verified submission.',409)
            with self.store.db(True) as db:
                current=self.store.group(db,g['id'])
                if current['paused'] or self.stopping():return
                if current['policy']!=j['policy']:fail('GROUP_POLICY_CHANGED','Pinned group policy changed.',409)
                self.backend.validate_group(current)
                if j['phase']=='publish':self.backend.validate_policy(current,j['policy'])
                op=self.backend.submit(j['plan'],self.key(j))
                if op.get('plan_id')!=j['plan']['id']:fail('GROUP_OPERATION_MISMATCH','Submitted execution returned another plan.',409)
                j.update(operation_id=op['id'],updated_at=self.store.clock());self.store.save_job(db,j)
            return
        if g['paused'] or self.stopping():return
        if g['policy']!=j['policy']:fail('GROUP_POLICY_CHANGED','Pinned group policy changed.',409)
        self.backend.validate_group(g)
        if j['phase']=='commit':
            if not j['base_recorded']:
                head=self.backend.base(g)
                if head!=j['expected_base']:fail('GROUP_HEAD_CHANGED','Dedicated group HEAD differs from the latest verified group commit.',409)
                self.set(j,base_head=head,base_recorded=True)
            data=self.store.snapshots(j)
            p=self.backend.commit_plan(g,j,data)
            if p is None:
                # Same bytes already committed; never auto-publish unrelated history.
                j['commit_disposition']='no_change'
                with self.store.db(True) as db:self.store.finish(db,j)
                return
        elif j['phase']=='publish':
            prior={p['commit_revision'] for p in self.store.completed_revisions(g['id'])}
            p=self.backend.publication_plan(g,j,prior)
            if p is None:
                j['publication_disposition']='already_present_verified'
                with self.store.db(True) as db:self.store.finish(db,j)
                return
        else:raise AssertionError(j['phase'])
        self.set(j,plan=p,retry_count=0,error=None,not_before=self.store.clock())
