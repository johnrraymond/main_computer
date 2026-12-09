"""Independent HTTP scenarios and disk/SQLite observations for BC02D3."""
from __future__ import annotations
from contextlib import closing
from pathlib import Path
import json
import sqlite3
import subprocess
import sys
import tempfile
import uuid

from tools import backend_completeness_bc02b as b
from tools import backend_completeness_bc02c as bc
from tools import backend_completeness_bc02d3 as p
from tools import backend_completeness_bc02d2_driver as prior
from tools.backend_completeness_bc02d_driver import data

ROOT=b.ROOT
MEDIA='application/octet-stream'

def need(ok,why):bc.require(ok,why)
def query(db,sql,args=()):
    with closing(sqlite3.connect(Path(db).resolve().as_uri()+'?mode=ro',uri=True)) as c:return c.execute(sql,args).fetchall()
def inventory(root):return prior.inventory(root)
def path(c,eid,**params):return c.surface.registry.endpoints[eid]['path'].format(**params)
def upload(c,raw):
    u=data(c.invoke('S08',{'size':len(raw),'sha256':p.sha(raw),'media_type':MEDIA}))['upload']
    return data(c.invoke('S09',path=path(c,'S09',upload_id=u['id']),binary=raw))['upload']
def finalize(c,u,key=None):return c.invoke('E86',{'size':u['size'],'sha256':u['sha256'],'media_type':u['media_type'],'upload':u},key=key)
def artifact(c,raw=b'abc'):return data(finalize(c,upload(c,raw)))['artifact']
def record(c,id='record-counter',count=42,version=0,key=None):return c.invoke('E85',{'collection':p.collection(),'record':{'id':id,'count':count},'expected_version':version},key=key)
def change(c,r,raw=b'def',key=None):
    return c.invoke('E89',{'base':r,'changes':upload(c,raw),'message':'new version'},path(c,'E89',object_id=r['id']),key=key)
def read(c,r):return c.invoke('S10',{'version':r['version']},path(c,'S10',object_id=r['id']))
def backup(c):return c.invoke('E95',{'scope':p.scope_ref(),'consistency':'cold','limits':b.limits()})
def output(x):return data(x)['job']['outputs'][0]
def restore_setup(c,st,bak):
    target=st.provision_target();plan=data(c.invoke('S16',{'backup':bak,'target':target}))['plan'];approval=st.approval(plan)
    return {'backup':bak,'target':target,'plan':plan,'approval':approval}
def restore(c,req):return c.invoke('E96',req)

def verify_job(c,x):
    job=data(x)['job'];id=job['job_id'];j=data(c.invoke('E13',{},path(c,'E13',job_id=id)))['job'];r=data(c.invoke('E16',{},path(c,'E16',job_id=id)))['receipt']
    need(j==job and j['state']=='succeeded' and r['outputs']==j['outputs'] and r['state']=='committed','PERSISTENCE_JOB_NOT_RETRIEVABLE')

class Driver:
    def __init__(self):self.registry=b.Registry();self.prior=prior.Driver();self.supported=set(p.NEW)|self.prior.supported;self.run_id=uuid.uuid4().hex
    def run_case(self,e,case,mode):
        eid=e['id']
        if eid not in p.NEW:return self.prior.run_case(e,case,mode)
        if mode!='live':return {'driver_status':'BLOCKED','reason':'LIVE_ONLY'}
        with tempfile.TemporaryDirectory(prefix='bc02d3-') as td:
            root=Path(td).resolve();detail={};r=self.registry
            with p.surface(root,r) as (a,s,url):
                c=b.Client(s,url);st=a.stores['alice'];db=st.db
                if eid=='E85':
                    x=record(c,key='record-intention');v=data(x);obj=v['record'];receipt=v['receipt']
                    with p.surface(root,r) as (_,s2,u2):
                        c2=b.Client(s2,u2);got=data(c2.invoke('E87',{'version':'v1'},path(c2,'E87',object_id=obj['id'])))['object'];stale=record(c2,count=99,version=0);replay=record(c2,key='record-intention')
                    rows=query(db,'SELECT version,content FROM objects WHERE id=?',(obj['id'],));stored=json.loads(rows[0][1]);ledger=json.loads(query(db,'SELECT body FROM receipts WHERE id=?',(receipt['receipt_id'],))[0][0]);need(len(rows)==1 and stored==got['record'] and data(replay)==v,'DURABLE_RECORD_MISMATCH')
                    values={'persisted_count':stored['count'],'stale_write_status':stale['status'],'receipt_matches':ledger==receipt and ledger['outputs']==[got]};detail={'rows':len(rows),'reopened_object':got,'receipt_id':receipt['receipt_id']}
                elif eid=='E86':
                    u=upload(c,b'abc');native=(a.executor('alice').inputs_root/u['native_id']/'payload.bin').read_bytes();need(native==b'abc','NATIVE_UPLOAD_BYTES');bad_u=upload(c,b'bad');bad=c.invoke('E86',{'size':3,'sha256':b.ABC_HASH,'media_type':MEDIA,'upload':bad_u});need(bad['status']==409,'WRONG_DIGEST_ACCEPTED')
                    with p.surface(root,r) as (_,s2,u2):
                        c2=b.Client(s2,u2);x=finalize(c2,u,key='artifact-intention');obj=data(x)['artifact'];again=finalize(c2,u,key='artifact-intention');got=read(c2,obj);foreign=b.Client(s2,u2,'bob').invoke('S10',{'version':obj['version']},path(c2,'S10',object_id=obj['id']))
                    rows=query(db,'SELECT id,content,sha256 FROM objects');need(len(rows)==1 and got['binary']==rows[0][1]==native and data(again)==data(x) and foreign['status']==404,'ARTIFACT_COMMIT_MISMATCH')
                    values={'sha256':p.sha(got['binary']),'size':len(got['binary']),'wrong_digest_registered':any(row[0]=='artifact-'+bad_u['id'].removeprefix('stage-') for row in rows)};detail={'native_sha256':p.sha(native),'wrong_digest_status':bad['status'],'foreign_status':foreign['status'],'stored_objects':len(rows)}
                elif eid=='E88':
                    changes=[{'id':'record-left','expected_version':0,'record':{'id':'record-left','count':20}},{'id':'record-right','expected_version':0,'record':{'id':'record-right','count':22}}];ref=st.provision_changes(changes);req={'authority':p.AUTH,'changes':ref,'expected_version':0}
                    # Exact same transaction implementation, deliberately lose
                    # process after the first SQL INSERT before commit.
                    code='import json,sys; from tools.backend_completeness_bc02d3 import Store; Store(sys.argv[1]).invoke("E88",{},json.loads(sys.argv[2]),b"","crash-intention",crash=True)'
                    crash=subprocess.run([sys.executable,'-c',code,str(st.root),json.dumps(req)],cwd=ROOT,capture_output=True,timeout=30);need(crash.returncode==93,'CRASH_NOT_INJECTED:'+str(crash.returncode)+':'+crash.stderr.decode(errors='replace')[-300:])
                    partial=query(db,'SELECT id FROM objects');need(not query(db,'SELECT id FROM receipts'),'CRASH_RECEIPT_PUBLISHED')
                    x=c.invoke('E88',req,key='valid-intention');receipt=data(x)['receipt'];conflict=c.invoke('E88',req,key='conflict-intention');again=c.invoke('E88',req,key='valid-intention')
                    rows=query(db,'SELECT id,content FROM objects ORDER BY id');need([json.loads(x[1])['count'] for x in rows]==[20,22] and data(again)['receipt']==receipt,'PAIRED_TRANSACTION_MISMATCH')
                    values={'partial_commits':len(partial),'conflicting_write_status':conflict['status'],'committed_transaction_count':len(query(db,'SELECT id FROM receipts'))};detail={'crash_exit':crash.returncode,'committed_rows':len(rows),'transaction_version':query(db,"SELECT value FROM metadata WHERE key='transaction_version'")[0][0]}
                elif eid in {'E89','E94'}:
                    v1=artifact(c);x=change(c,v1);v2=data(x)['version'];need(v2['id']==v1['id'],'VERSION_ID_CHANGED');stale=change(c,v1,b'ghi');old=read(c,v1);current=read(c,v2)
                    rows=query(db,'SELECT version,content FROM objects WHERE id=? ORDER BY version',(v1['id'],));need(rows==[(1,b'abc'),(2,b'def')] and old['binary']==b'abc' and current['binary']==b'def','VERSION_CONTENT_MISMATCH')
                    if eid=='E89':values={'version_count':len(rows),'historical_digest_matches':p.sha(old['binary'])==v1['sha256'],'stale_base_status':stale['status']}
                    else:
                        x=c.invoke('E94',{'object':v1,'version':'v1'});out=output(x);verify_job(c,x);raw=(st.root/out['id']).read_bytes();need(read(c,out)['binary']==raw and read(c,v2)['binary']==b'def','HEAD_REWOUND_OR_RECONSTRUCTION_UNREADABLE');values={'restored_version':out['restored_version'],'sha256':p.sha(raw)}
                    detail={'historical_bytes_sha256':p.sha(rows[0][1]),'head_bytes_sha256':p.sha(rows[1][1]),'stale_status':stale['status']}
                else:
                    rec=data(record(c))['record'];art=artifact(c);x=backup(c);bak=output(x);verify_job(c,x);bakdir=st.root/bak['id'];manifest=json.loads(query(db,'SELECT body FROM handles WHERE id=?',(bak['id'],))[0][0]);native=st.recovery_inventory(bakdir);records=query(bakdir/'records.sqlite3','SELECT id,body,sha256 FROM records');raw=(bakdir/'artifacts'/art['id']).read_bytes();need(len(records)==1 and json.loads(records[0][1])==rec['record'] and records[0][2]==rec['sha256'] and raw==b'abc','BACKUP_CONTENT_MISMATCH')
                    if eid=='E95':
                        values={'record_count':len(records),'artifact_count':len(list((bakdir/'artifacts').iterdir())),'consistent_cut':native==manifest['inventory'] and {z['id']:z['sha256'] for z in manifest['objects']}=={rec['id']:rec['sha256'],art['id']:art['sha256']},'artifact_digest_matches':p.sha(raw)==art['sha256']}
                    elif eid=='S16':
                        target=st.provision_target();dest=st.root/target['id'];dest.mkdir();(dest/'sentinel').write_bytes(b'preserve');before=inventory(dest);x=c.invoke('S16',{'backup':bak,'target':target});conflicts=data(x)['conflicts'];values={'conflict_detected':any(z['kind']=='target-exists' and z['target']==target['id'] for z in conflicts),'target_mutations':int(before!=inventory(dest))}
                    else:
                        req=restore_setup(c,st,bak);dest=st.root/req['target']['id'];need(not dest.exists(),'TARGET_ALREADY_EXISTS')
                        if eid=='E96':
                            # Destruction is explicitly confined to the fixture
                            # dataset. Never touch any user's real original.
                            with st.transaction() as conn:conn.execute('DELETE FROM objects')
                            original_absent=not query(db,'SELECT id FROM objects')
                            need(read(c,art)['status']==404,'ORIGINAL_STILL_VISIBLE')
                        x=restore(c,req);verify_job(c,x);restored=query(dest/'records.sqlite3','SELECT id,body FROM records');actual=(dest/'artifacts'/art['id']).read_bytes();need(st.recovery_inventory(dest)==native,'RESTORE_INVENTORY_MISMATCH')
                        if eid=='E96':values={'originals_destroyed':original_absent,'restored_record_count':len(restored),'restored_sha256':p.sha(actual)}
                        else:
                            vr={'backup':bak,'restored':req['target']};x=c.invoke('E97',vr);verify_job(c,x);(dest/'artifacts'/art['id']).write_bytes(b'corrupt');den=c.invoke('E97',vr);integrity=query(dest/'records.sqlite3','PRAGMA integrity_check');values={'valid_restore_accepted':data(x)['job']['state']=='succeeded','corrupt_restore_accepted':den['status']<300,'database_consistent':integrity==[('ok',)]};detail['corruption_status']=den['status']
                    detail.update(backup_inventory=native,backup_record_count=len(records),backup_artifact_sha256=p.sha(raw))
                bc.validate_success(e,x,'live');before=inventory(root)
                # E86 and E85 used a replacement surface which is now closed;
                # x carries the real route and request for the same authority.
                negatives={k:c.invoke(eid,x['request'],x['actual_path'],**kw) for k,kw in [('malformed',{'malformed':True}),('unauthenticated',{'principal':'anonymous'}),('forbidden',{'principal':'denied'})]}
                after=inventory(root);need(before==after,'DENIAL_MUTATED_STATE');values['negative_request_effect_count']=int(before!=after);protocol={'valid':x,**negatives}
            evidence={'scope':'isolated_disposable','endpoint_id':eid,'protocol':protocol,'observations':values,'native_observation':detail,'limitations':'Fixture SQLite, native Executor staging and native cold recovery primitives; not production storage or installer restore.'}
        need(not root.exists(),'DISPOSABLE_CLEANUP_FAILED');out=ROOT/'runtime/reports/backend-discovery/BC02D3'/self.run_id/(eid+'.json');out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(evidence,indent=2),encoding='utf-8')
        return {'endpoint_id':eid,'mode':'live','scope':'isolated_disposable','production_changes':False,'cleanup_verified':True,'protocol':protocol,'observations':{k:{'value':v,'source':'ledger_reader' if eid in {'E85','E88','E89'} else 'artifact_reader','evidence':out.relative_to(ROOT).as_posix()} for k,v in values.items()}}

def create_driver():return Driver()
