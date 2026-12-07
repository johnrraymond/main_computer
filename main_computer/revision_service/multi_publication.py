"""One approved immutable publication plan, two independent remote outcomes.

Uses the existing operation lock, worker, approval and RemoteOperations executor.
Destination subjournals are durable within the parent payload. No second queue,
no replay on restart, and no remote or credential configuration changes.
"""
from contextlib import nullcontext
import time
import uuid

from main_computer.revision_remote import canonical, digest
from .service import RevisionError, fail
from .selected import ACTIVE, TTL
from .remote_ops import RemoteOperations, translated

REMOTES = ('origin', 'local-gitea')


class DestinationJournal:
    """Adapt the existing remote executor's journal to a single named leg."""
    def __init__(self, parent, remote, plan):
        self.parent, self.remote, self.plan = parent, remote, plan
        self.s = parent.s

    def __getattr__(self, name):
        return getattr(self.parent, name)

    def marker_name(self, op):
        return op + '-' + self.remote

    def get_op(self, db, op):
        value = self.parent.get_op(db, op)
        return dict(value['destinations'][self.remote])

    def get_plan(self, db, plan_id):
        return self.plan

    def operation_lock(self, op):
        # The parent worker/reconciler owns the OS operation lock throughout.
        return nullcontext()

    def update_remote_progress(self, db, op, value):
        self._store(db, op, value)

    def _store(self, db, op, leg):
        value = self.parent.get_op(db, op)
        if value['state'] == 'cancelled':
            fail('OPERATION_CANCELLED', 'Publication cancelled before remote release.', 409)
        destinations = dict(value['destinations']); destinations[self.remote] = leg
        state = value['state']
        # Once any remote reaches its irreversible boundary, never reopen
        # the parent's cancel boundary, even when the next leg starts.
        if state == 'running' and leg['state'] == 'prepared':
            state = 'prepared'
        self.parent.change(db, op, state, destinations=destinations)
        return leg

    def change(self, db, op, state, **extra):
        leg = self.get_op(db, op)
        leg.update(state=state, updated_at=time.time(), **extra)
        return self._store(db, op, leg)


class MultiPublication:
    def __init__(self, selected):
        self.a, self.s = selected, selected.s
        self.remote = RemoteOperations(selected)

    def plan(self, pid, version, params):
        destinations = params['destinations']
        if not isinstance(destinations, dict) or set(destinations) != set(REMOTES) or any(not isinstance(x, str) or not x or len(x)>1024 for x in destinations.values()):
            fail('INVALID_DESTINATIONS', 'Provide exactly origin and local-gitea destinations.', 422)
        # Global admission and branch/HEAD validation precede all remote work.
        root, binding, policy = self.remote.context(pid, version, write=True)
        self.a.check_repo(root,incumbent_hooks=True)
        head = self.s.git.state(root)
        if head['head_state'] != 'attached' or head['head_oid'] != params['revision'] or head['branch'] != params['branch']:
            fail('STALE_REVISION', 'Publication requires exact current branch and HEAD.', 412)
        legs = {}
        with translated():
            for remote in REMOTES:
                body = {'remote':remote, 'destination':destinations[remote], 'branch':params['branch'], 'revision':params['revision']}
                # Validate configured identity before admitting either remote.
                self.remote.configured_target(root, body)
                try:
                    with translated():
                        _, evidence = self.remote.evidence(pid,version,'publish_revision',body,allow_current=True)
                    legs[remote] = {'state':'ready','evidence':evidence}
                except RevisionError as exc:
                    # A remote that cannot be verified is explicitly blocked,
                    # never silently authorized or retried by this approval.
                    if exc.code in ('STALE_VERSION','STALE_REVISION','STALE_DESTINATION','WRITE_SCOPE_DENIED'):
                        raise
                    legs[remote] = {'state':'blocked','code':exc.code}
            if not any(v['state']=='ready' for v in legs.values()):
                fail('NO_PUBLICATION_TARGET_READY', 'Neither configured destination can be planned.', 409)
            payload = {'id':uuid.uuid4().hex,'kind':'publish_all','project_id':pid,'expected_version':version,
                       'evidence':{'destinations':legs},'expires_at':time.time()+TTL,'source':'remote',**params,
                       'effects':{'working_files_written':False,'index_changed':False,'remote_mutation':any(v['state']=='ready' and v['evidence']['old_oid']!=v['evidence']['new_oid'] for v in legs.values()),'automatic_integration':False}}
            d = digest(payload)
            with self.a.db(write=True) as db:
                self.a.project(db,pid,version); current_binding,current_policy=self.remote.config(db,pid)
                if current_binding!=binding or current_policy!=policy or self.s.git.state(root)!=head:
                    fail('STALE_PLAN','Repository or publication configuration changed.',412)
                for remote in REMOTES:
                    leg=legs[remote]
                    if leg['state']=='ready':
                        evidence=leg['evidence']
                        if evidence['binding']!=binding or evidence['policy_digest']!=digest(policy) or self.remote.configured_target(root,{'remote':remote,'destination':destinations[remote]})!=evidence['target']:
                            fail('STALE_PLAN','Publication destination or policy changed.',412)
                db.execute('INSERT INTO revision_plans VALUES(?,?,?,?)',(payload['id'],pid,d,canonical(payload)))
            return {**payload,'digest':d}

    def child_plan(self, plan, remote):
        return {'id':plan['id'],'kind':'publish_revision','project_id':plan['project_id'],'expected_version':plan['expected_version'],
                'remote':remote,'destination':plan['destinations'][remote],'branch':plan['branch'],'revision':plan['revision'],
                'evidence':plan['evidence']['destinations'][remote]['evidence'],'allow_current':True}

    def finish(self, db, op, plan):
        value = self.a.get_op(db,op)
        if value['state']=='cancelled': return value
        legs = value['destinations']
        successful = all(v['state']=='succeeded' for v in legs.values())
        unresolved = any(v['state'] in ACTIVE for v in legs.values())
        outcome = 'succeeded' if successful else 'recovery_required' if unresolved else 'failed'
        receipt = {'kind':'publish_all','revision':plan['revision'],'ref':'refs/heads/'+plan['branch'],
                   'verified':successful,'working_files_written':False,'index_changed':False,
                   'destinations':{k:{'state':v['state'],**({'code':v['code']} if v.get('code') else {}),**({'receipt':v['receipt']} if v.get('receipt') else {})} for k,v in legs.items()}}
        extra = {'receipt':receipt}
        if successful and value.get('code'): extra['code']='RECONCILED'
        if not successful: extra['code']='PUBLICATION_OUTCOME_UNRESOLVED' if unresolved else 'PARTIAL_PUBLICATION' if any(v['state']=='succeeded' for v in legs.values()) else 'PUBLICATION_FAILED'
        return self.a.change(db,op,outcome,**extra)

    def execute(self, op, plan, root):
        with self.a.db(write=True) as db:
            parent=self.a.get_op(db,op)
            if parent['state']!='running': return
            legs={}
            for remote,leg in plan['evidence']['destinations'].items():
                legs[remote]={'id':op,'plan_id':plan['id'],'project_id':plan['project_id'],'destination':plan['destinations'][remote],
                              'state':'queued' if leg['state']=='ready' else 'failed',**({'code':leg['code']} if leg['state']=='blocked' else {})}
            self.a.change(db,op,'running',destinations=legs)
        for remote in REMOTES:
            if plan['evidence']['destinations'][remote]['state']!='ready': continue
            child=self.child_plan(plan,remote);journal=DestinationJournal(self.a,remote,child)
            with self.a.db(write=True) as db:
                if self.a.get_op(db,op)['state']=='cancelled': return
                journal.change(db,op,'running')
            try:
                RemoteOperations(journal).execute(op,child,root)
            except Exception as exc:
                with self.a.db(write=True) as db:
                    if self.a.get_op(db,op)['state']=='cancelled': return
                    leg=journal.get_op(db,op)
                    journal.change(db,op,'recovery_required' if leg['state']=='prepared' else 'failed',code=exc.code if isinstance(exc,RevisionError) else 'EXECUTION_ERROR')
        with self.a.db(write=True) as db: self.finish(db,op,plan)

    def reconcile(self, op, plan):
        # Never repeat a remote write during recovery. Reuse the individual
        # remote reconciliation logic, with its own durable child markers.
        with self.a.operation_lock(op):
            with self.a.db(write=True) as db:
                value=self.a.get_op(db,op)
                if value['state'] not in ACTIVE: return value
                if 'destinations' not in value: return self.a.change(db,op,'failed',code='INTERRUPTED_BEFORE_PREPARE')
            for remote in REMOTES:
                with self.a.db() as db: leg=self.a.get_op(db,op)['destinations'][remote]
                if leg['state'] not in ACTIVE: continue
                child=self.child_plan(plan,remote);journal=DestinationJournal(self.a,remote,child)
                try:
                    RemoteOperations(journal).reconcile(op,True)
                except RevisionError as exc:
                    with self.a.db(write=True) as db: journal.change(db,op,'recovery_required',code=exc.code)
            with self.a.db(write=True) as db: return self.finish(db,op,plan)
