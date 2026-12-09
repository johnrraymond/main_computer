"""BC02D2: disposable execution adapter over the native Conductor scheduler.

No production routes, arbitrary scripts, real credentials, economic settlement or
new production scheduler. A SQLite reservation fences dispatch and maps public
intentions to native jobs; the native worker owns execution and its result.
"""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import re
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from tools import backend_completeness_bc02b as b
from tools import backend_completeness_bc02d as d
from tools import backend_completeness_bc02c as bc

ROOT=b.ROOT
# Fixed, trusted script; no client-provided code/arguments/environment/paths.
SCRIPT=b'''from pathlib import Path\ndef main():\n    with Path("effect.log").open("ab") as f:\n        f.write(b"increment\\n")\n    Path("output.bin").write_bytes(b"abc")\n    print(42)\nif __name__ == "__main__":\n    main()\n'''
PIN=hashlib.sha256(SCRIPT).hexdigest()
NEW={
 'E01':'Submit bounded detached native script job; durable scoped intention reservation.',
 'E02':'Persist a one-shot native scheduled script.',
 'E12':'Reconcile completed native work after isolated dispatch-process loss; never replay uncertain work.',
 'E13':'Inspect native job state, version and native attempt history.',
 'E16':'Read immutable receipt after independently verified native terminal effect.',
 'E17':'Execute fixed pinned Python script through native Conductor subprocess.',
 'S01':'List scoped native jobs through durable intention mapping.',
 'S02':'List persisted one-shot schedules after API replacement.',
 'P06':'Run pinned, explicitly fixture-approved native script; no arbitrary arguments.',
 'P07':'Owner-only tick through native Conductor.run_due; no client clock override.',
}

def stamp(t=None): return (t or datetime.now(timezone.utc)).isoformat()
def parse(t):
    x=datetime.fromisoformat(t.replace('Z','+00:00'));b.check(x.utcoffset() is not None);return x.astimezone(timezone.utc)
def sha(x):return hashlib.sha256(x).hexdigest()
def pinned(kind='script'):return d.ref('fixture.py',kind,'conductor-disposable',PIN,sha256=PIN)
def approval():return d.ref('fixture-approval','approval','bc02d2-fixture',PIN)
def job_spec():return b.job_spec()
def valid_spec(spec):
    b.check(spec==job_spec(),403,'FORBIDDEN')
def valid_limits(limits):b.check(limits==b.limits(),403,'FORBIDDEN')

class Engine:
    def __init__(self,root):
        self.root=Path(root).absolute();b.check(self.root.resolve()==self.root and self.root.name=='execution',409,'CONFLICT');self.root.mkdir(parents=True,exist_ok=True)
        marker=self.root/'disposable.marker'
        if not marker.exists():
            with marker.open('xb') as f:f.write(b'BC02D2 disposable execution v1\n')
        b.check(marker.resolve()==marker and marker.read_bytes()==b'BC02D2 disposable execution v1\n',409,'CONFLICT')
        self.db=self.root/'intentions.sqlite3'
        b.check(self.db.resolve()==self.db,409,'CONFLICT')
        with closing(self.connect()) as c:
            c.execute('''CREATE TABLE IF NOT EXISTS jobs(
              id TEXT PRIMARY KEY, owner TEXT NOT NULL, intention TEXT NOT NULL,
              fingerprint TEXT NOT NULL, due TEXT NOT NULL, scheduled INTEGER NOT NULL,
              native_id TEXT, receipt TEXT, claimed INTEGER NOT NULL DEFAULT 0, UNIQUE(owner,intention))''')
    def connect(self):
        c=sqlite3.connect(self.db,timeout=8,isolation_level=None);c.row_factory=sqlite3.Row
        c.execute('PRAGMA synchronous=FULL');return c
    @contextmanager
    def transaction(self):
        with closing(self.connect()) as c:
            c.execute('BEGIN IMMEDIATE')
            try:yield c;c.commit()
            except BaseException:c.rollback();raise
    def row(self,c,owner,id):
        row=c.execute('SELECT * FROM jobs WHERE id=? AND owner=?',(id,owner)).fetchone()
        b.check(row is not None,404,'NOT_FOUND');return row
    def service(self,row):
        from main_computer.conductor import ConductorService
        b.check(re.fullmatch(r'[a-f0-9]{32}',row['id']) is not None,409,'CONFLICT')
        root=self.root/row['id'];b.check(root.resolve()==root and root.parent==self.root,409,'CONFLICT')
        return ConductorService(root,python_executable=sys.executable)
    def script(self,service,create=False):
        path=service.repo_root/'fixture.py';b.check(path.resolve()==path,409,'CONFLICT')
        if create and not path.exists():
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open('xb') as f:f.write(SCRIPT);f.flush();os.fsync(f.fileno())
        b.check(path.is_file() and sha(path.read_bytes())==PIN,409,'CONFLICT')
    def native(self,row,allow_missing=False):
        service=self.service(row);path=service.paths.state_path
        b.check(path.resolve()==path,409,'CONFLICT')
        if not path.exists():
            b.check(allow_missing and row['native_id'] is None,409,'RECONCILIATION_REQUIRED');return None,None
        try:state=json.loads(path.read_text(encoding='utf-8'));jobs=state['jobs']
        except (OSError,ValueError,KeyError,TypeError):raise b.Problem(409,'RECONCILIATION_REQUIRED')
        matches=[j for j in jobs.values() if j.get('note')=='bc02d2:'+row['fingerprint']]
        b.check(len(jobs)==len(matches)==1,409,'RECONCILIATION_REQUIRED')
        j=matches[0];b.check(row['native_id'] in (None,j['id']),409,'RECONCILIATION_REQUIRED')
        b.check(j.get('action')=='script.run' and j.get('confirm') is True and j.get('payload')=={'script':'fixture.py','args':[],'timeout_s':5},409,'RECONCILIATION_REQUIRED')
        b.check(parse(j['run_at'])==parse(row['due']),409,'RECONCILIATION_REQUIRED')
        return j,state
    def submit(self,p,key,request,due=None):
        b.check(p in ('alice','bob'),403,'FORBIDDEN');b.check(isinstance(key,str) and b.OPAQUE.fullmatch(key),400,'INVALID_REQUEST')
        signature=b.digest(request)
        with self.transaction() as c:
            old=c.execute('SELECT * FROM jobs WHERE owner=? AND intention=?',(p,key)).fetchone()
            if old:
                b.check(old['fingerprint']==signature,409,'IDEMPOTENCY_CONFLICT');id=old['id']
            else:
                b.check(c.execute('SELECT count(*) FROM jobs').fetchone()[0]<32,429,'RESOURCE_LIMIT')
                now=datetime.now(timezone.utc);when=parse(due) if due else now+timedelta(seconds=15)
                b.check(now+timedelta(seconds=2)<when<=now+timedelta(days=1),422,'INVALID_SCHEMA')
                id=uuid.uuid4().hex
                c.execute('INSERT INTO jobs(id,owner,intention,fingerprint,due,scheduled,native_id,receipt) VALUES(?,?,?,?,?,?,NULL,NULL)',(id,p,key,signature,stamp(when),int(due is not None)))
        # A durable reservation exists before creating the native job. If an
        # API process dies after native schedule creation, attach by fingerprint
        # and unique private job root, never call submit twice.
        with self.transaction() as c:
            row=self.row(c,p,id);service=self.service(row)
            native,_=self.native(row,allow_missing=True)
            if native is None:
                b.check(parse(row['due'])>datetime.now(timezone.utc)+timedelta(seconds=1.5),409,'RECONCILIATION_REQUIRED')
                self.script(service,True)
                result=service.submit(action='script.run',payload={'script':'fixture.py','args':[],'timeout_s':5},run_at=row['due'],confirm=True,note='bc02d2:'+signature)
                b.check(result['scheduled'] is True,409,'RECONCILIATION_REQUIRED')
                native,_=self.native(row)
            if row['native_id'] is None:c.execute('UPDATE jobs SET native_id=? WHERE id=?',(native['id'],id))
            return self.view(self.row(c,p,id))
    def effects(self,row):
        root=self.service(row).repo_root;f=root/'effect.log';out=root/'output.bin'
        b.check(f.resolve()==f and out.resolve()==out,409,'CONFLICT')
        return (f.read_bytes().splitlines() if f.exists() else []),(out.read_bytes() if out.exists() else None)
    def make_receipt(self,row,j):
        effects,out=self.effects(row);r=j.get('result') or {}
        b.check(j['status']=='completed' and j['attempts']==1 and r.get('returncode')==0 and r.get('stdout_preview')=='42\n' and effects==[b'increment'] and out==b'abc',409,'RECONCILIATION_REQUIRED')
        return {'receipt_id':'receipt-'+row['id'],'intention_id':row['intention'],'effect_key':'fixture.increment','authority':'conductor-disposable','state':'committed','committed_at':j['updated_at'],'inputs':[pinned('program')],'outputs':[d.ref(row['id']+'-output','artifact','conductor-disposable',sha(out),sha256=sha(out),size=len(out))],'admissible':False,'mode':'live','native_job_id':j['id'],'native_result_sha256':b.digest(r),'exit_code':r['returncode'],'stdout':r['stdout_preview']}
    def receipt(self,row):
        b.check(row['receipt'] is not None,409,'RECONCILIATION_REQUIRED');j,_=self.native(row)
        recorded=json.loads(row['receipt']);b.check(recorded==self.make_receipt(row,j),409,'RECONCILIATION_REQUIRED');return recorded
    def view(self,row):
        j,state=self.native(row);status={'scheduled':'queued','running':'reconciling','completed':'reconciling','failed':'failed'}.get(j['status'],'reconciling')
        r=self.receipt(row) if row['receipt'] is not None else None
        if row['claimed'] and j['status']=='scheduled':status='reconciling'
        if r:status='succeeded'
        # Native append-only event sequence for this single-job directory, plus
        # the immutable adapter receipt publication. No invented attempt history.
        history=[{'event_id':e['id'],'kind':e['kind'],'status':e['status'],'created_at':e['created_at']} for e in reversed(state['events']) if e.get('payload',{}).get('job_id')==j['id']]
        return {'job_id':row['id'],'intention_id':row['intention'],'attempt_id':j['id']+'-'+str(j['attempts']) if j['attempts'] else None,'owner':row['owner'],'state':status,'version':state['sequence']+int(row['claimed'])+int(r is not None),'created_at':j['created_at'],'updated_at':j['updated_at'],'progress':100 if r else 0,'outputs':r['outputs'] if r else [],'receipt':d.ref(r['receipt_id'],'receipt','conductor-disposable',b.digest(r)) if r else None,'checkpoint':None,'error':'native execution failed' if status=='failed' else None,'native_job_id':j['id'],'attempt_count':j['attempts'],'attempt_history':history}
    def schedule(self,row):
        j=self.view(row);return {'schedule_id':row['id'],'version':j['version'],'enabled':j['state']=='queued','spec':job_spec(),'next_due':row['due'] if j['state']=='queued' else None,'job_id':row['id']}
    def recover(self,p,id,expected_version):
        with self.transaction() as c:
            row=self.row(c,p,id);view=self.view(row)
            b.check(view['version']==expected_version,409,'STALE_VERSION')
            if row['receipt'] is None:
                j,_=self.native(row)
                b.check(j['status']=='completed',409,'RECONCILIATION_REQUIRED')
                receipt=self.make_receipt(row,j)
                c.execute('UPDATE jobs SET receipt=? WHERE id=? AND receipt IS NULL',(json.dumps(receipt,sort_keys=True),id))
            return self.view(self.row(c,p,id))
    def get(self,p,id,kind='job'):
        with closing(self.connect()) as c:
            row=self.row(c,p,id);return {'job':self.view,'receipt':self.receipt,'schedule':self.schedule}[kind](row)
    def rows(self,p,scheduled=False):
        with closing(self.connect()) as c:
            return [self.schedule(r) if scheduled else self.view(r) for r in c.execute('SELECT * FROM jobs WHERE owner=? AND native_id IS NOT NULL ORDER BY id',(p,)) if not scheduled or r['scheduled']]
    def tick(self,now=None,limit=10,crash_after_native=False):
        """Trusted test owner calls existing scheduler, not a new production clock.

        Transaction serializes independent adapter dispatchers. On process death
        a native running/unknown job is never automatically retried. A completed
        native job can be reconciled without re-execution. No guarantee of
        exactly-once external effects for arbitrary workloads.
        """
        now=now or datetime.now(timezone.utc);out=[]
        with closing(self.connect()) as c: ids=[r['id'] for r in c.execute('SELECT id FROM jobs WHERE native_id IS NOT NULL AND receipt IS NULL ORDER BY due,id')]
        for id in ids:
            if len(out)>=limit:break
            dispatch=False
            with self.transaction() as c:
                row=c.execute('SELECT * FROM jobs WHERE id=?',(id,)).fetchone()
                if row['receipt'] is not None or parse(row['due'])>now:continue
                j,_=self.native(row);service=self.service(row)
                if j['status']=='scheduled' and not row['claimed']:
                    self.script(service)
                    b.check(self.effects(row)==([],None),409,'RECONCILIATION_REQUIRED')
                    c.execute('UPDATE jobs SET claimed=1 WHERE id=? AND claimed=0',(id,))
                    dispatch=True
                elif j['status']!='completed':continue
            # Claim is committed before launching the native worker. A crash
            # even before the native worker writes "running" cannot cause a
            # second launch; this loses liveness in uncertain cases on purpose.
            if dispatch:
                service.run_due(now=stamp(now),limit=1)
                if crash_after_native:
                    j,_=self.native(row);self.make_receipt(row,j)
                    os._exit(91)
            with self.transaction() as c:
                row=self.row(c,row['owner'],id);j,_=self.native(row)
                if row['receipt'] is None and j['status']=='completed':
                    r=self.make_receipt(row,j)
                    c.execute('UPDATE jobs SET receipt=? WHERE id=? AND receipt IS NULL',(json.dumps(r,sort_keys=True),id))
                out.append(self.view(self.row(c,row['owner'],id)))
        return out

class ExecutionIncumbents(d.Incumbents):
    def __init__(self,root,registry,*,clock=None):
        super().__init__(root,registry);self.engine=Engine(self.root/'execution');self.clock=clock
    def invoke(self,e,p,params,req,raw,key):
        eid=e['id']
        if eid=='E114':
            self.scope(p);b.check(req['scope'] in ('backend','all'))
            return {'capabilities':[{'operation_id':x['endpoint_id'],'contract_version':'1','binding_status':x['status'],'admission_status':'NOT_ADMITTED','owner':x['owner'],'reason':x['next_requirement'],'availability':'unverified' if x['native_binding'] else 'unavailable'} for x in catalog_rows(self.registry)]}
        if eid not in NEW:return super().invoke(e,p,params,req,raw,key)
        if eid=='P07':
            b.check(p=='internal',403,'FORBIDDEN');b.check(req['limit']<=32);return {'jobs':self.engine.tick(self.clock,req['limit'])}
        self.scope(p)
        if eid in {'E01','E02','E17','P06'}:
            if eid in {'E01','E02'}:valid_spec(req['spec'])
            if eid=='E17':b.check(req['program']==pinned('program') and req['inputs']==[],403,'FORBIDDEN');valid_limits(req['limits'])
            if eid=='P06':b.check(req['script']==pinned() and req['approval']==approval() and req['args']==[],403,'FORBIDDEN')
            j=self.engine.submit(p,key,{'endpoint':eid,'request':req},req.get('due_at'))
            return {'schedule':self.engine.get(p,j['job_id'],'schedule')} if eid=='E02' else {'job':j}
        if eid=='E12':return {'job':self.engine.recover(p,params['job_id'],req['expected_version'])}
        if eid in {'E13','E16'}:
            field='job' if eid=='E13' else 'receipt';return {field:self.engine.get(p,params['job_id'],field)}
        if eid in {'S01','S02'}:
            field='jobs' if eid=='S01' else 'schedules';rows=self.engine.rows(p,eid=='S02')
            if eid=='S01' and req.get('state'):rows=[j for j in rows if j['state']==req['state']]
            try:offset=int(req.get('cursor') or 0)
            except ValueError:raise b.Problem(422,'INVALID_SCHEMA')
            b.check(0<=offset<=len(rows));end=offset+req['limit'];return {field:rows[offset:end],'cursor':str(end) if end<len(rows) else None}
        raise b.Problem(501,'CAPABILITY_NOT_IMPLEMENTED')

@contextmanager
def surface(root,registry=None,clock=None):
    r=registry or b.Registry();a=ExecutionIncumbents(root,r,clock=clock)
    try:
        with b.isolated_server('incumbent',r,incumbent=a) as (s,url):yield a,s,url
    finally:a.close()

def worker(root,now,*,crash=False):
    # Separate process from HTTP server. Only callable by the disposable test
    # harness; no API can specify the root, fault injection or clock.
    args=[sys.executable,'-m','tools.backend_completeness_bc02d2','worker','--root',str(root),'--now',stamp(now)]
    if crash:args.append('--crash-after-native')
    result=subprocess.run(args,cwd=ROOT,capture_output=True,text=True,timeout=45)
    if result.returncode!=(91 if crash else 0):raise RuntimeError('NATIVE_WORKER_EXIT:'+str(result.returncode)+':'+result.stderr[-1000:])
    return result.returncode

def catalog_rows(registry=None):
    rows=d.catalog(registry)
    for row in rows:
        eid=row['endpoint_id']
        if eid in NEW:
            row.update(status='BOUND_UNVERIFIED',next_requirement=NEW[eid]+' Disposable only; production authorization and resource enforcement pending.',native_binding={'file':'main_computer/conductor.py','symbol':'ConductorService.submit / run_due / native state','source_sha256':sha((ROOT/'main_computer/conductor.py').read_bytes())})
        row['acceptance_status']='DEFERRED_CONDITIONAL' if row['conditional'] else 'BLOCKED'
    return rows

def catalog(qualify=False):
    from tools.backend_completeness_bc02d2_driver import Driver
    rows=catalog_rows();driver=Driver()
    for row in rows:
        eid=row['endpoint_id']
        if qualify and eid in driver.supported:
            try:
                result=driver.run_case(driver.registry.endpoints[eid],driver.registry.cases[eid],'live')
                if result.get('driver_status')=='BLOCKED':row['acceptance_reason']=result.get('reason');continue
                bc.evaluate(driver.registry.endpoints[eid],driver.registry.cases[eid],result,'live')
                row['evidence_refs']=bc.retained_evidence(result,ROOT);row['status']='BOUND_ACCEPTED_ISOLATED';row['acceptance_status']='LIVE_PASS'
            except Exception as exc:row['acceptance_status']='FAIL';row['acceptance_reason']=type(exc).__name__+':'+str(exc)[:200]
            print('BC02D2',eid,row['acceptance_status'],row.get('acceptance_reason',''),flush=True)
    summary={'endpoints':len(rows),'bindings_defined':len(d.BINDINGS)+len(NEW),'production_bound':0,'statuses':{},'acceptance':{}}
    for field,key in [('status','statuses'),('acceptance_status','acceptance')]:
        summary[key]={v:sum(r[field]==v for r in rows) for v in sorted({r[field] for r in rows})}
    summary['all_mandatory_accepted']=False;summary['isolated_live_accepted']=summary['acceptance'].get('LIVE_PASS',0)
    output=ROOT/'runtime/reports/backend-discovery/BC02D2'/uuid.uuid4().hex/'catalog.json';output.parent.mkdir(parents=True);output.write_text(json.dumps({'schema':'mc.backend-completeness.bc02d2.v1','summary':summary,'endpoints':rows,'production_admission_authorized':False},indent=2),encoding='utf-8');print('BC02D2 CATALOG',output);print(json.dumps(summary,indent=2));return int(summary['acceptance'].get('FAIL',0)>0)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['catalog','qualify','worker']);parser.add_argument('--admit-disposable',action='store_true');parser.add_argument('--root');parser.add_argument('--now');parser.add_argument('--crash-after-native',action='store_true');args=parser.parse_args()
    if args.command=='worker':
        # Worker only accepts already-provisioned private harness directory.
        if not args.root or not args.now or not (Path(args.root)/'intentions.sqlite3').is_file() or not (Path(args.root)/'disposable.marker').is_file():parser.error('existing disposable execution root required')
        Engine(args.root).tick(parse(args.now),crash_after_native=args.crash_after_native)
    else:
        if args.command=='qualify' and not args.admit_disposable:parser.error('explicit disposable admission required')
        raise SystemExit(catalog(args.command=='qualify'))
