"""BC02D3: bounded, disposable persistence and cold recovery composition.

The native Executor owns staging, SQLite provides an isolated transactional
fixture, and the existing recovery primitives own inventory/copy verification.
No production store, Git checkout, installation, financial or remote authority
is mounted. Restore always materializes a separately approved empty target.
"""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import uuid

from tools import backend_completeness_bc02b as b
from tools import backend_completeness_bc02c as bc
from tools import backend_completeness_bc02d as d
from tools import backend_completeness_bc02d2 as e2

ROOT=b.ROOT
AUTH='bc02d3-disposable'
NEW={
 'E85':('tools/backend_completeness_bc02d3.py','Store.record','New bounded SQLite fixture record authority; production collection owner not bound.'),
 'E86':('main_computer/docker_executor.py','DockerExecutor.save_upload + Store.finalize','Native upload bytes verified and committed with immutable receipt in SQLite.'),
 'E88':('tools/backend_completeness_bc02d3.py','Store.transaction_changes','Atomic fixture transaction with version fencing and crash rollback; not FDB binding.'),
 'E89':('tools/backend_completeness_bc02d3.py','Store.version','Append-only artifact versions from native staged bytes; not Git publication.'),
 'E94':('main_computer/mcel_navigation_receipts.py','publish_once','Materialize a pinned historical object separately; never rewind current head.'),
 'E95':('main_computer/bootstrap/data_recovery.py','inventory / snapshot / verify_sqlite','Consistent cold fixture export with native recovery inventory and verified copy.'),
 'E96':('main_computer/bootstrap/data_recovery.py','inventory / snapshot','Restore verified fixture into separately approved empty target; not installer restore.'),
 'E97':('main_computer/bootstrap/data_recovery.py','inventory / verify_sqlite','Independently compare restored inventory and database integrity to retained backup.'),
 'S16':('main_computer/bootstrap/data_recovery.py','inventory','Plan pinned fixture restore and detect occupied targets without mutating target.'),
}
STORE_ENDPOINTS=set(NEW)|{'S08','S09','S10','E87'}
ID=re.compile(r'(?:record|artifact|stage|changes|backup|target|plan|persistjob|historical)-[a-zA-Z0-9_-]{1,80}\Z')
NATIVE=re.compile(r'upload_[0-9a-f]{16}\Z')

def ref(id,kind,version,**extra):return d.ref(id,kind,AUTH,version,**extra)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False)
def uid(prefix):return prefix+'-'+uuid.uuid4().hex
def checked_id(value):
    b.check(isinstance(value,str) and ID.fullmatch(value),422,'INVALID_SCHEMA');return value

def collection():return ref('fixture-records','collection','1')
def scope_ref():return ref('fixture-dataset','backup-scope','1')

def json_read(raw):return json.loads(raw)
def safe_dir(path):
    b.check(path.resolve()==path.absolute(),409,'CONFLICT');return path

def exact(value,expected):b.check(value==expected,409,'CONFLICT')

def read_file(path,size,digest):
    safe_dir(path);b.check(path.is_file() and path.stat().st_size==size,409,'RECONCILIATION_REQUIRED')
    raw=path.read_bytes();b.check(sha(raw)==digest,409,'RECONCILIATION_REQUIRED');return raw

class Store:
    def __init__(self,root,executor=None):
        self.root=Path(root).absolute();safe_dir(self.root);b.check(self.root.name=='persistence',409,'CONFLICT')
        self.root.mkdir(parents=True,exist_ok=True)
        marker=self.root/'disposable.marker'
        if not marker.exists():b.check(not any(self.root.iterdir()),409,'CONFLICT')
        try:
            with marker.open('x',encoding='ascii') as f:f.write('BC02D3 disposable persistence v1\n')
        except FileExistsError:pass
        safe_dir(marker);b.check(marker.read_text(encoding='ascii')=='BC02D3 disposable persistence v1\n',409,'CONFLICT')
        self.db=self.root/'store.sqlite3';safe_dir(self.db);self.executor=executor
        with closing(self.connect()) as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS objects(id TEXT NOT NULL,version INTEGER NOT NULL,kind TEXT NOT NULL,media TEXT NOT NULL,content BLOB NOT NULL,sha256 TEXT NOT NULL,PRIMARY KEY(id,version));
CREATE TABLE IF NOT EXISTS uploads(id TEXT PRIMARY KEY,size INTEGER NOT NULL,sha256 TEXT NOT NULL,media TEXT NOT NULL,native_id TEXT);
CREATE TABLE IF NOT EXISTS replay(endpoint TEXT NOT NULL,intention TEXT NOT NULL,fingerprint TEXT NOT NULL,result TEXT NOT NULL,PRIMARY KEY(endpoint,intention));
CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY,body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS handles(id TEXT PRIMARY KEY,kind TEXT NOT NULL,body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,body TEXT NOT NULL,receipt_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value INTEGER NOT NULL);
INSERT OR IGNORE INTO metadata VALUES('transaction_version',0);''')
    def connect(self):
        safe_dir(self.db);c=sqlite3.connect(self.db,timeout=8,isolation_level=None);c.row_factory=sqlite3.Row
        c.execute('PRAGMA synchronous=FULL');return c
    @contextmanager
    def transaction(self):
        with closing(self.connect()) as c:
            c.execute('BEGIN IMMEDIATE')
            try:yield c;c.commit()
            except BaseException:c.rollback();raise
    def quota(self,c,add=0):
        n,total=c.execute('SELECT count(*),coalesce(sum(length(content)),0) FROM objects').fetchone()
        b.check(n<128 and total+add<=b.MAX_FIXTURE_BYTES,429,'RESOURCE_LIMIT')
    def object(self,c,id,version=None):
        checked_id(id)
        if version is None:r=c.execute('SELECT * FROM objects WHERE id=? ORDER BY version DESC LIMIT 1',(id,)).fetchone()
        else:
            b.check(isinstance(version,str) and re.fullmatch(r'v[1-9][0-9]{0,5}',version),422,'INVALID_SCHEMA')
            r=c.execute('SELECT * FROM objects WHERE id=? AND version=?',(id,int(version[1:]))).fetchone()
        b.check(r is not None,404,'NOT_FOUND');b.check(sha(r['content'])==r['sha256'],409,'RECONCILIATION_REQUIRED');return r
    def head(self,c,id):return c.execute('SELECT coalesce(max(version),0) FROM objects WHERE id=?',(id,)).fetchone()[0]
    def object_ref(self,r):
        extra={'sha256':r['sha256'],'size':len(r['content']),'media_type':r['media']}
        if r['kind']=='record':extra['record']=json_read(r['content'])
        return ref(r['id'],r['kind'],'v'+str(r['version']),**extra)
    def put(self,c,id,expected,kind,media,raw):
        checked_id(id);b.check(type(expected) is int and expected>=0);b.check(self.head(c,id)==expected,409,'STALE_VERSION')
        self.quota(c,len(raw));b.check(len(raw)<=b.MAX_BODY,413,'PAYLOAD_TOO_LARGE')
        c.execute('INSERT INTO objects VALUES(?,?,?,?,?,?)',(id,expected+1,kind,media,raw,sha(raw)))
        return self.object_ref(self.object(c,id))
    def receipt(self,c,key,eid,outputs):
        receipt={'receipt_id':uid('receipt'),'intention_id':key,'effect_key':eid,'authority':AUTH,'state':'committed','committed_at':e2.stamp(),'outputs':outputs,'admissible':False,'mode':'live'}
        c.execute('INSERT INTO receipts VALUES(?,?)',(receipt['receipt_id'],canonical(receipt)));return receipt
    def job(self,c,key,eid,outputs):
        receipt=self.receipt(c,key,eid,outputs);id=uid('persistjob');now=receipt['committed_at']
        j={'job_id':id,'intention_id':key,'state':'succeeded','version':1,'created_at':now,'updated_at':now,'progress':100,'outputs':outputs,'receipt':ref(receipt['receipt_id'],'receipt',b.digest(receipt)),'checkpoint':None,'error':None,'attempt_count':1}
        c.execute('INSERT INTO jobs VALUES(?,?,?)',(id,canonical(j),receipt['receipt_id']));return {'job':j}
    def handle(self,c,id,kind):
        checked_id(id);r=c.execute('SELECT body FROM handles WHERE id=? AND kind=?',(id,kind)).fetchone();b.check(r is not None,404,'NOT_FOUND');return json_read(r[0])
    def handle_ref(self,id,kind,body):return ref(id,kind,b.digest(body))
    def add_handle(self,c,kind,body):
        b.check(c.execute('SELECT count(*) FROM handles').fetchone()[0]<64,429,'RESOURCE_LIMIT');id=uid(kind)
        c.execute('INSERT INTO handles VALUES(?,?,?)',(id,kind,canonical(body)));return self.handle_ref(id,kind,body)
    def get_handle(self,c,r,kind):
        body=self.handle(c,r['id'],kind);exact(r,self.handle_ref(r['id'],kind,body));return body
    def provision_changes(self,changes):
        # Only a trusted fixture owner may issue this reference. The API never
        # accepts client-supplied authority paths or unbound change-set refs.
        b.check(isinstance(changes,list) and 1<=len(changes)<=8)
        for x in changes:
            b.check(set(x)=={'id','expected_version','record'} and x['id'].startswith('record-'));checked_id(x['id']);b.bounded(x['record'])
        with self.transaction() as c:return self.add_handle(c,'changes',changes)
    def provision_target(self):
        with self.transaction() as c:return self.add_handle(c,'target',{'purpose':'restore-empty-disposable-dataset'})
    def approval(self,plan):
        # Test-owner approval is persisted, scoped to exact plan and target;
        # an HTTP caller cannot mint approval by asserting a Ref.
        with self.transaction() as c:
            self.get_handle(c,plan,'plan');b.check(c.execute('SELECT count(*) FROM handles').fetchone()[0]<64,429,'RESOURCE_LIMIT');id=uid('target');body={'plan':plan}
            c.execute('INSERT INTO handles VALUES(?,?,?)',(id,'approval',canonical(body)));return self.handle_ref(id,'approval',body)
    def upload_ref(self,u):
        return ref(u['id'],'upload','stored' if u['native_id'] else 'declared',size=u['size'],sha256=u['sha256'],media_type=u['media'],**({'native_id':u['native_id']} if u['native_id'] else {}))
    def upload(self,c,id):
        checked_id(id);r=c.execute('SELECT * FROM uploads WHERE id=?',(id,)).fetchone();b.check(r is not None,404,'NOT_FOUND');return r
    def native_bytes(self,u):
        b.check(u['native_id'] and NATIVE.fullmatch(u['native_id']),409,'RECONCILIATION_REQUIRED')
        b.check(self.executor is not None,503,'DEPENDENCY_UNAVAILABLE')
        path=self.executor.inputs_root/u['native_id']/'payload.bin'
        return read_file(path,u['size'],u['sha256'])
    def stage_bytes(self,c,r):
        u=self.upload(c,r['id']);exact(r,self.upload_ref(u));return u,self.native_bytes(u)
    def record(self,c,req,key,eid):
        exact(req['collection'],collection());record=req['record'];b.check(isinstance(record,dict) and isinstance(record.get('id'),str) and record['id'].startswith('record-'))
        expected=req.get('expected_version',0);out=self.put(c,record['id'],expected,'record','application/json',canonical(record).encode())
        return {'record':out,'receipt':self.receipt(c,key,eid,[out])}
    def transaction_changes(self,c,req,key,eid,crash=False):
        exact(req['authority'],AUTH);changes=self.get_handle(c,req['changes'],'changes')
        version=c.execute("SELECT value FROM metadata WHERE key='transaction_version'").fetchone()[0]
        b.check(req['expected_version']==version,409,'STALE_VERSION')
        outputs=[]
        for i,x in enumerate(changes):
            b.check(isinstance(x['record'],dict) and x['record'].get('id')==x['id'])
            outputs.append(self.put(c,x['id'],x['expected_version'],'record','application/json',canonical(x['record']).encode()))
            if crash and i==0:os._exit(93) # trusted subprocess test only
        c.execute("UPDATE metadata SET value=value+1 WHERE key='transaction_version'")
        return {'receipt':self.receipt(c,key,eid,outputs)}
    def artifact(self,c,req,key,eid):
        u,raw=self.stage_bytes(c,req['upload']);exact((req['size'],req['sha256'],req['media_type']),(u['size'],u['sha256'],u['media']))
        id='artifact-'+u['id'].removeprefix('stage-')
        b.check(self.head(c,id)==0,409,'CONFLICT')
        out=self.put(c,id,0,'artifact',u['media'],raw);return {'artifact':out,'receipt':self.receipt(c,key,eid,[out])}
    def version(self,c,id,req,key,eid):
        r=self.object(c,id);b.check(r['kind']=='artifact');b.check(req['base']['version']=='v'+str(r['version']),409,'STALE_VERSION');exact(req['base'],self.object_ref(r));u,raw=self.stage_bytes(c,req['changes'])
        b.check(u['media']==r['media']);out=self.put(c,id,r['version'],'artifact',r['media'],raw)
        return {'version':out,'receipt':self.receipt(c,key,eid,[out])}
    def location(self,id):return safe_dir(self.root/checked_id(id))
    def copy_quota(self):
        # Bound filesystem materializations, including unreachable crash orphans.
        files=[f for f in self.root.iterdir() if ID.fullmatch(f.name)]
        b.check(len(files)<64,429,'RESOURCE_LIMIT')
        total=0
        for f in files:
            safe_dir(f)
            for item in ([f] if f.is_file() else f.rglob('*')):
                safe_dir(item)
                if item.is_file():total+=item.stat().st_size
        b.check(total<=32*b.MAX_BODY,429,'RESOURCE_LIMIT')
    def recovery_inventory(self,path):
        from main_computer.bootstrap.data_recovery import inventory
        return inventory(path,validate_db=True)
    def backup(self,c,req,key,eid):
        from main_computer.bootstrap.data_recovery import snapshot
        exact(req['scope'],scope_ref());exact(req['consistency'],'cold');e2.valid_limits(req['limits'])
        # A BEGIN IMMEDIATE transaction fences all admitted writers. Export
        # latest record/artifact heads, NOT intentions, receipts, auth or money.
        rows=c.execute('SELECT o.* FROM objects o JOIN (SELECT id,max(version) AS v FROM objects GROUP BY id) h ON h.id=o.id AND h.v=o.version ORDER BY o.id').fetchall()
        b.check(sum(len(r['content']) for r in rows)<=512*1024,429,'RESOURCE_LIMIT')
        b.check(rows,422,'INVALID_SCHEMA')
        for r in rows:b.check(sha(r['content'])==r['sha256'],409,'RECONCILIATION_REQUIRED')
        self.copy_quota();scratch=self.location(uid('historical'));scratch.mkdir();(scratch/'artifacts').mkdir()
        try:
            with closing(sqlite3.connect(scratch/'records.sqlite3')) as db:
                db.execute('CREATE TABLE records(id TEXT PRIMARY KEY,version TEXT NOT NULL,body TEXT NOT NULL,sha256 TEXT NOT NULL)')
                for r in rows:
                    if r['kind']=='record':db.execute('INSERT INTO records VALUES(?,?,?,?)',(r['id'],'v'+str(r['version']),r['content'].decode(),r['sha256']))
                    else:(scratch/'artifacts'/r['id']).write_bytes(r['content'])
                db.commit()
            inv=self.recovery_inventory(scratch)
            b.check(sum(x['bytes'] for x in inv['files'].values())<=req['limits']['disk_bytes'],429,'RESOURCE_LIMIT')
            body={'inventory':inv,'objects':[self.object_ref(r) for r in rows]};out=self.add_handle(c,'backup',body)
            dest=self.location(out['id']);snapshot(scratch,dest,inv)
            exact(self.recovery_inventory(dest),inv)
            return self.job(c,key,eid,[out])
        finally:
            import shutil
            shutil.rmtree(scratch)
    def verify_backup(self,c,r):
        body=self.get_handle(c,r,'backup');exact(self.recovery_inventory(self.location(r['id'])),body['inventory']);return body
    def plan(self,c,req):
        self.verify_backup(c,req['backup']);self.get_handle(c,req['target'],'target')
        target=self.location(req['target']['id']);conflicts=[{'kind':'target-exists','target':req['target']['id']}] if target.exists() else []
        body={'backup':req['backup'],'target':req['target'],'conflicts':conflicts};return {'plan':self.add_handle(c,'plan',body),'conflicts':conflicts}
    def restore(self,c,req,key,eid):
        from main_computer.bootstrap.data_recovery import snapshot
        body=self.verify_backup(c,req['backup']);self.get_handle(c,req['target'],'target')
        plan=self.get_handle(c,req['plan'],'plan');exact(plan,{'backup':req['backup'],'target':req['target'],'conflicts':[]})
        approval=self.get_handle(c,req['approval'],'approval');exact(approval,{'plan':req['plan']})
        self.copy_quota();target=self.location(req['target']['id']);b.check(not target.exists(),409,'CONFLICT')
        snapshot(self.location(req['backup']['id']),target,body['inventory']);exact(self.recovery_inventory(target),body['inventory'])
        return self.job(c,key,eid,[req['target']])
    def verify(self,c,req,key,eid):
        body=self.verify_backup(c,req['backup']);self.get_handle(c,req['restored'],'target')
        exact(self.recovery_inventory(self.location(req['restored']['id'])),body['inventory'])
        return self.job(c,key,eid,[req['restored']])
    def historical(self,c,req,key,eid):
        from main_computer.mcel_navigation_receipts import publish_once
        r=self.object(c,req['object']['id'],req['version']);exact(req['object'],self.object_ref(r))
        self.copy_quota();body={'object':self.object_ref(r)};out=self.add_handle(c,'historical',body)
        target=self.location(out['id']);publish_once(target,r['content']);read_file(target,len(r['content']),r['sha256'])
        return self.job(c,key,eid,[out|{'sha256':r['sha256'],'restored_version':req['version']}])
    def invoke(self,eid,params,req,raw,key,*,crash=False):
        # All visible DB effects and replay record commit together. External
        # copy/staging effects can leave an inaccessible orphan on abrupt loss;
        # no successful receipt is emitted for an uncommitted operation.
        if eid in {'E87','S10'}:
            with closing(self.connect()) as c:
                id=params['object_id']
                if id.startswith('historical-'):
                    body=self.handle(c,id,'historical');obj=body['object'];out=self.handle_ref(id,'historical',body)|{'sha256':obj['sha256'],'restored_version':obj['version']}
                    b.check(req['version']==out['version'],404,'NOT_FOUND');content=read_file(self.location(id),obj['size'],obj['sha256'])
                    return content if eid=='S10' else {'object':out}
                r=self.object(c,id,req['version']);b.check(eid!='S10' or r['kind']=='artifact',404,'NOT_FOUND')
                return r['content'] if eid=='S10' else {'object':self.object_ref(r)}
        if eid in {'E13','E16'}:
            with closing(self.connect()) as c:
                row=c.execute('SELECT * FROM jobs WHERE id=?',(params['job_id'],)).fetchone();b.check(row is not None,404,'NOT_FOUND')
                return {'job':json_read(row['body'])} if eid=='E13' else {'receipt':json_read(c.execute('SELECT body FROM receipts WHERE id=?',(row['receipt_id'],)).fetchone()[0])}
        sig=b.digest({'params':params,'request':req})
        with self.transaction() as c:
            old=c.execute('SELECT * FROM replay WHERE endpoint=? AND intention=?',(eid,key)).fetchone()
            if old:
                b.check(old['fingerprint']==sig,409,'IDEMPOTENCY_CONFLICT');return json_read(old['result'])
            b.check(c.execute('SELECT count(*) FROM replay').fetchone()[0]<256,429,'RESOURCE_LIMIT')
            if eid=='S08':
                n,total=c.execute('SELECT count(*),coalesce(sum(size),0) FROM uploads').fetchone();b.check(n<32 and total+req['size']<=b.MAX_FIXTURE_BYTES,429,'RESOURCE_LIMIT')
                id=uid('stage');c.execute('INSERT INTO uploads VALUES(?,?,?,?,NULL)',(id,req['size'],req['sha256'],req['media_type']));result={'upload':self.upload_ref(self.upload(c,id))}
            elif eid=='S09':
                u=self.upload(c,params['upload_id']);b.check((len(raw),sha(raw))==(u['size'],u['sha256']),422,'INVALID_SCHEMA')
                if u['native_id'] is None:
                    # Native staging may leave orphan bytes on crash. Bound the
                    # actual native directory as well as the logical ledger.
                    b.check(self.executor is not None,503,'DEPENDENCY_UNAVAILABLE')
                    files=list(self.executor.inputs_root.glob('upload_*'));b.check(len(files)<64 and sum(f.stat().st_size for f in self.executor.inputs_root.rglob('*') if f.is_file())+len(raw)<=2*b.MAX_FIXTURE_BYTES,429,'RESOURCE_LIMIT')
                    rec=self.executor.save_upload(filename='payload.bin',stream=io.BytesIO(raw),content_length=len(raw),mime_type=u['media']);exact((rec.size,rec.sha256),(u['size'],u['sha256']))
                    c.execute('UPDATE uploads SET native_id=? WHERE id=?',(rec.id,u['id']))
                u=self.upload(c,u['id']);exact(self.native_bytes(u),raw);result={'upload':self.upload_ref(u)}
            elif eid=='E85':result=self.record(c,req,key,eid)
            elif eid=='E86':result=self.artifact(c,req,key,eid)
            elif eid=='E88':result=self.transaction_changes(c,req,key,eid,crash=crash)
            elif eid=='E89':result=self.version(c,params['object_id'],req,key,eid)
            elif eid=='E94':result=self.historical(c,req,key,eid)
            elif eid=='E95':result=self.backup(c,req,key,eid)
            elif eid=='S16':result=self.plan(c,req)
            elif eid=='E96':result=self.restore(c,req,key,eid)
            elif eid=='E97':result=self.verify(c,req,key,eid)
            else:raise b.Problem(501,'CAPABILITY_NOT_IMPLEMENTED')
            c.execute('INSERT INTO replay VALUES(?,?,?,?)',(eid,key,sig,canonical(result)));return result

class PersistenceIncumbents(e2.ExecutionIncumbents):
    def __init__(self,root,registry,*,clock=None):
        super().__init__(root,registry,clock=clock);self.stores={}
        # Initialize both principals before first request; denied requests must
        # not create authority files as a side effect.
        for p in ('alice','bob'):self.stores[p]=Store(self.scope(p)/'persistence',self.executor(p))
    def invoke(self,e,p,params,req,raw,key):
        eid=e['id']
        if eid=='E114':
            self.scope(p);b.check(req['scope'] in ('backend','all'))
            return {'capabilities':[{'operation_id':x['endpoint_id'],'contract_version':'1','binding_status':x['status'],'admission_status':'NOT_ADMITTED','owner':x['owner'],'reason':x['next_requirement'],'availability':'unverified' if x['native_binding'] else 'unavailable'} for x in catalog_rows(self.registry)]}
        if eid in {'E87','S10'} and not params['object_id'].startswith(('artifact-','record-','historical-')):return super().invoke(e,p,params,req,raw,key)
        if eid=='S01':
            self.scope(p);rows=self.engine.rows(p)
            with closing(self.stores[p].connect()) as c:rows += [json_read(r[0]) for r in c.execute('SELECT body FROM jobs ORDER BY id')]
            rows.sort(key=lambda r:r['job_id'])
            if req.get('state'):rows=[r for r in rows if r['state']==req['state']]
            try:offset=int(req.get('cursor') or 0)
            except ValueError:raise b.Problem(422,'INVALID_SCHEMA')
            b.check(0<=offset<=len(rows));end=offset+req['limit'];return {'jobs':rows[offset:end],'cursor':str(end) if end<len(rows) else None}
        if eid in {'E13','E16'} and params['job_id'].startswith('persistjob-'):pass
        elif eid not in STORE_ENDPOINTS:return super().invoke(e,p,params,req,raw,key)
        self.scope(p)
        try:return self.stores[p].invoke(eid,params,req,raw,key)
        except b.Problem:raise
        except (ImportError,ModuleNotFoundError):raise b.Problem(503,'DEPENDENCY_UNAVAILABLE')
        except (OSError,sqlite3.Error,RuntimeError):raise b.Problem(409,'RECONCILIATION_REQUIRED')

@contextmanager
def surface(root,registry=None,clock=None):
    r=registry or b.Registry();a=PersistenceIncumbents(root,r,clock=clock)
    try:
        with b.isolated_server('incumbent',r,incumbent=a) as (s,url):yield a,s,url
    finally:a.close()

def catalog_rows(registry=None):
    rows=e2.catalog_rows(registry)
    for row in rows:
        eid=row['endpoint_id']
        if eid in NEW:
            file,symbol,reason=NEW[eid];row.update(status='BOUND_UNVERIFIED',next_requirement=reason+' Disposable only; production owner reconciliation outstanding.',native_binding={'file':file,'symbol':symbol,'source_sha256':sha((ROOT/file).read_bytes())})
    return rows

def catalog(qualify=False):
    from tools.backend_completeness_bc02d3_driver import Driver
    rows=catalog_rows();driver=Driver()
    for row in rows:
        eid=row['endpoint_id']
        if qualify and eid in driver.supported:
            try:
                result=driver.run_case(driver.registry.endpoints[eid],driver.registry.cases[eid],'live')
                if result.get('driver_status')=='BLOCKED':row['acceptance_reason']=result.get('reason');continue
                bc.evaluate(driver.registry.endpoints[eid],driver.registry.cases[eid],result,'live')
                row['evidence_refs']=bc.retained_evidence(result,ROOT);row['status']='BOUND_ACCEPTED_ISOLATED';row['acceptance_status']='LIVE_PASS'
            except Exception as exc:row['acceptance_status']='FAIL';row['acceptance_reason']=type(exc).__name__+':'+str(exc)[:240]
            print('BC02D3',eid,row['acceptance_status'],row.get('acceptance_reason',''),flush=True)
    summary={'endpoints':len(rows),'bindings_defined':len(d.BINDINGS)+len(e2.NEW)+len(NEW),'production_bound':0,'statuses':{},'acceptance':{}}
    for field,key in [('status','statuses'),('acceptance_status','acceptance')]:summary[key]={v:sum(r[field]==v for r in rows) for v in sorted({r[field] for r in rows})}
    summary['all_mandatory_accepted']=False;summary['isolated_live_accepted']=summary['acceptance'].get('LIVE_PASS',0)
    out=ROOT/'runtime/reports/backend-discovery/BC02D3'/uuid.uuid4().hex/'catalog.json';out.parent.mkdir(parents=True);out.write_text(json.dumps({'schema':'mc.backend-completeness.bc02d3.v1','summary':summary,'endpoints':rows,'production_admission_authorized':False},indent=2),encoding='utf-8');print('BC02D3 CATALOG',out);print(json.dumps(summary,indent=2));return int(summary['acceptance'].get('FAIL',0)>0)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['catalog','qualify']);parser.add_argument('--admit-disposable',action='store_true');args=parser.parse_args()
    if args.command=='qualify' and not args.admit_disposable:parser.error('explicit disposable admission required')
    raise SystemExit(catalog(args.command=='qualify'))
