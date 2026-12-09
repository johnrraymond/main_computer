"""Real HTTP and independent native-file/SQLite observations for BC02D2."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime,timedelta,timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import uuid
from tools import backend_completeness_bc02b as b
from tools import backend_completeness_bc02c as bc
from tools import backend_completeness_bc02d_driver as prior
from tools import backend_completeness_bc02d2 as e2

ROOT=b.ROOT

def data(x):return prior.data(x)
def need(x,code):bc.require(x,code)
def due_in(seconds=60):return e2.stamp(datetime.now(timezone.utc)+timedelta(seconds=seconds))
def native(root,id):
    # Observe the actual incumbent state file and output bytes, not adapter
    # methods or expected values from the acceptance ledger.
    from main_computer.conductor import ConductorPaths
    r=Path(root)/'execution'/id;state=json.loads(ConductorPaths.from_repo_root(r).state_path.read_text(encoding='utf-8'))
    need(len(state['jobs'])==1,'NATIVE_JOB_COUNT')
    job=next(iter(state['jobs'].values()));effect=r/'effect.log';output=r/'output.bin'
    return {'job':job,'events':state['events'],'effects':effect.read_bytes().splitlines() if effect.exists() else [],'output':output.read_bytes() if output.exists() else None}
def db_receipt(root,id):
    with closing(sqlite3.connect(Path(root)/'execution'/'intentions.sqlite3')) as c:return c.execute('SELECT receipt FROM jobs WHERE id=?',(id,)).fetchone()[0]
def inventory(root):return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(root).rglob('*') if p.is_file()}
def effect_count(root,id):return len(native(root,id)['effects'])
def verify_native(root,id):
    n=native(root,id);need(n['job']['status']=='completed' and n['job']['attempts']==1 and n['effects']==[b'increment'] and n['output']==b'abc','NATIVE_EFFECT_MISMATCH');return n

def path(r,eid,id):return r.endpoints[eid]['path'].format(job_id=id)
def get(c,eid,id):return data(c.invoke(eid,path=path(c.surface.registry,eid,id)))
def finish(root,when,crash=False):return e2.worker(Path(root)/'execution',e2.parse(when),crash=crash)
def submit(c,eid='E01',req=None,key='same-intention'):
    x=c.invoke(eid,req or {'spec':e2.job_spec()},key=key);return x,data(x)

class Driver:
    def __init__(self):self.registry=b.Registry();self.run_id=uuid.uuid4().hex;self.supported=set(e2.NEW)|prior.SUPPORTED;self.prior=prior.Driver()
    def run_case(self,e,case,mode):
        eid=e['id']
        if eid not in e2.NEW:return self.prior.run_case(e,case,mode)
        if mode!='live':return {'driver_status':'BLOCKED','reason':'LIVE_ONLY'}
        r=self.registry
        with tempfile.TemporaryDirectory(prefix='bc02d2-') as td:
            root=Path(td);when=due_in();detail={};values={}
            # Each scenario first submits on a disposable surface, then can
            # replace it or use a separate dispatcher subprocess.
            with e2.surface(root,r) as (a,s,url):
                c=b.Client(s,url)
                if eid=='E16':
                    req={'spec':e2.job_spec(),'due_at':when}
                    with e2.surface(root,r) as (_,s2,u2):
                        c2=b.Client(s2,u2)
                        with ThreadPoolExecutor(max_workers=2) as pool:
                            futures=[pool.submit(client.invoke,'E02',req,key='same-intention') for client in (c,c2)]
                            exchanges=[f.result() for f in futures]
                        ids=[data(x)['schedule']['job_id'] for x in exchanges];x=exchanges[0];body=data(x);id=ids[0];positive=x
                        conflict=c2.invoke('E02',req|{'due_at':due_in(120)},key='same-intention')
                    need(ids==[id,id],'REPLAY_IDENTITY')
                elif eid in {'E02','S02','P07'}:
                    req={'spec':e2.job_spec(),'due_at':when};x,body=submit(c,'E02',req);id=body['schedule']['job_id'];positive=x
                elif eid=='E17':
                    req={'program':e2.pinned('program'),'inputs':[],'limits':b.limits()};x,body=submit(c,'E17',req);id=body['job']['job_id'];positive=x
                elif eid=='P06':
                    req={'script':e2.pinned(),'args':[],'approval':e2.approval()};x,body=submit(c,'P06',req);id=body['job']['job_id'];positive=x
                else:
                    x,body=submit(c);id=body['job']['job_id'];positive=x
                initial=get(c,'E13',id)['job'];need(initial['state']=='queued','NOT_QUEUED')
                if eid=='P06':
                    bad=c.invoke('P06',req|{'script':req['script']|{'version':'altered'}},key='altered');need(bad['status']==403,'ALTERED_SCRIPT_ADMITTED')
                if eid=='E17':
                    bad=c.invoke('E17',req|{'program':req['program']|{'sha256':'0'*64}},key='altered');need(bad['status']==403,'ALTERED_PROGRAM_ADMITTED')
            # First initiating HTTP service is gone; native work proceeds in an
            # independent process. Explicit test clock, no public override.
            if eid in {'E02','S02','P07'}:
                finish(root,e2.stamp(e2.parse(when)-timedelta(seconds=2)));before_due=effect_count(root,id)
                need(before_due==0,'EARLY_EFFECT')
            if eid in {'E12','E16'}:
                finish(root,when,crash=True);verify_native(root,id);need(db_receipt(root,id) is None,'ADAPTER_RECEIPT_ALREADY_COMMITTED')
                detail['dispatcher_exit']=91;detail['native_completed_before_receipt']=True
            elif eid not in {'S01','S02','P07'}:finish(root,when)
            with e2.surface(root,r,clock=e2.parse(when)) as (a,s,url):
                c=b.Client(s,url);other=b.Client(s,url,'bob')
                if eid in {'E12','E16'}:
                    pending=get(c,'E13',id)['job'];need(pending['state']=='reconciling','MISSING_RECONCILING_STATE')
                    recover=c.invoke('E12',{'expected_version':pending['version']},path(r,'E12',id));need(data(recover)['job']['state']=='succeeded','RECOVERY_NOT_TERMINAL')
                    rec0=db_receipt(root,id);finish(root,when);rec1=db_receipt(root,id)
                    need(rec0==rec1 and rec0 is not None,'RECEIPT_REWRITE')
                    if eid=='E12':positive=recover;values={'effect_count':effect_count(root,id),'terminal_state':get(c,'E13',id)['job']['state'],'receipt_immutable':rec0==rec1}
                    else:
                        positive=c.invoke('E16',path=path(r,'E16',id));receipt=data(positive)['receipt'];replay=get(c,'E16',id)['receipt'];values={'effect_count':effect_count(root,id),'distinct_terminal_receipts':len({receipt['receipt_id'],replay['receipt_id']}),'receipt_rewrite_count':int(rec0!=rec1),'conflicting_payload_status':conflict['status']};detail['replay_ids']=ids
                elif eid=='E01':
                    final=get(c,'E13',id)['job'];values={'same_intention':initial['intention_id']==final['intention_id'] and initial['job_id']==final['job_id'],'effect_count':effect_count(root,id),'terminal_state':final['state']}
                elif eid=='E02':values={'before_due_count':before_due,'after_due_count':effect_count(root,id)}
                elif eid=='E13':
                    positive=c.invoke('E13',path=path(r,'E13',id));final=data(positive)['job'];n=verify_native(root,id)
                    ids=[x['event_id'] for x in final['attempt_history']];observed=[ev['id'] for ev in reversed(n['events']) if ev.get('payload',{}).get('job_id')==n['job']['id']]
                    values={'versions_monotonic':final['version']>initial['version'],'attempt_history_preserved':ids==observed and ids[:len(initial['attempt_history'])]==[x['event_id'] for x in initial['attempt_history']] and n['job']['attempts']==1,'other_principal_visible':other.invoke('E13',path=path(r,'E13',id))['status']==200}
                elif eid=='E17':
                    n=verify_native(root,id);values={'stdout':n['job']['result']['stdout_preview'],'exit_code':n['job']['result']['returncode'],'artifact_sha256':hashlib.sha256(n['output']).hexdigest()}
                elif eid=='P06':
                    n=verify_native(root,id);values={'result':int(n['job']['result']['stdout_preview']),'altered_script_executions':sum(effect_count(root,j['job_id']) for j in a.engine.rows('alice') if j['job_id']!=id)}
                elif eid=='S01':
                    before=inventory(root);positive=c.invoke('S01',{'limit':100});own=data(positive)['jobs'];foreign=data(other.invoke('S01',{'limit':100}))['jobs'];after=inventory(root)
                    values={'own_job_visible':id in [j['job_id'] for j in own],'other_principal_visible':id in [j['job_id'] for j in foreign],'list_mutations':int(before!=after)}
                elif eid=='S02':
                    positive=c.invoke('S02',{'limit':100});rows=data(positive)['schedules'];found=next(j for j in rows if j['schedule_id']==id);values={'same_schedule':found['schedule_id']==body['schedule']['schedule_id'],'next_due_matches':found['next_due']==body['schedule']['next_due'] and e2.parse(found['next_due'])==e2.parse(when)}
                elif eid=='P07':
                    bad=c.invoke('P07',{'limit':1});need(bad['status']==403,'PUBLIC_TICK_ADMITTED');before=effect_count(root,id)
                    positive=c.invoke('P07',{'limit':1},principal='internal');need(len(data(positive)['jobs'])==1,'OWNER_TICK_DID_NOT_EXECUTE');values={'owner_due_executions':effect_count(root,id)-before,'client_due_executions':before-before_due}
                if eid not in {'S01','S02'}:n=verify_native(root,id);detail.update(native_job_id=n['job']['id'],native_status=n['job']['status'],native_attempts=n['job']['attempts'],effect_count=len(n['effects']),output_sha256=hashlib.sha256(n['output']).hexdigest())
                else:detail['native_state']=native(root,id)['job']['status']
                bc.validate_success(e,positive,'live');before=inventory(root)
                kw={'principal':'internal'} if e['internal'] else {}
                negatives={'malformed':c.invoke(eid,positive['request'],positive['actual_path'],malformed=True,**kw),'unauthenticated':c.invoke(eid,positive['request'],positive['actual_path'],principal='anonymous'),'forbidden':c.invoke(eid,positive['request'],positive['actual_path'],principal='alice' if e['internal'] else 'denied')}
                after=inventory(root);need(before==after,'DENIAL_MUTATED_STATE');values['negative_request_effect_count']=int(before!=after)
                protocol={'valid':positive,**negatives}
            evidence={'scope':'isolated_disposable','endpoint_id':eid,'protocol':protocol,'observations':values,'native_observation':detail,'limitations':'Controlled scheduler clock; fixed trusted script; no production or paid execution.'}
        need(not root.exists(),'DISPOSABLE_CLEANUP_FAILED')
        out=ROOT/'runtime/reports/backend-discovery/BC02D2'/self.run_id/(eid+'.json');out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(evidence,indent=2),encoding='utf-8')
        return {'endpoint_id':eid,'mode':'live','scope':'isolated_disposable','production_changes':False,'cleanup_verified':True,'protocol':protocol,'observations':{k:{'value':v,'source':'effect_owner','evidence':out.relative_to(ROOT).as_posix()} for k,v in values.items()}}

def create_driver():return Driver()
