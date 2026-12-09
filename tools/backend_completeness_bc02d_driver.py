"""BC02C live-mode drivers for the *disposable* incumbent bindings only."""
from __future__ import annotations
from copy import deepcopy
import json
import time
import uuid
from pathlib import Path
from tools import backend_completeness_bc02b as b
from tools import backend_completeness_bc02c as bc
from tools import backend_completeness_bc02d as d

ROOT=b.ROOT
# E114 needs deployed availability and freshness evidence before claiming its full scenario.
SUPPORTED=set(d.BINDINGS)-{'E114'}
CANARY='BC02D-CANARY-DO-NOT-EXPOSE'

def data(x):
    bc.require(x['status']==200,'NATIVE_CALL_FAILED:'+x['endpoint_id']+':'+str(x['status']))
    return x['response']['data']

def clean(x): return {k:v for k,v in x.items() if k!='binary'}

class Scenario:
    def __init__(self,a,s,url):self.a=a;self.s=s;self.c=b.Client(s,url);self.other=b.Client(s,url,'bob')
    def path(self,eid,**params):return self.s.registry.endpoints[eid]['path'].format(**params)
    def call(self,eid,req=None,path=None,**kwargs):return self.c.invoke(eid,req,path,**kwargs)
    def artifact(self,version,raw):
        job={'v1':'a'*16,'v2':'b'*16}[version];f=self.a.executor('alice').outputs_root/job/'out.bin';f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(raw)
        return self.a.grant('alice','object',version,job,'out.bin'),f
    def stage(self):return data(self.call('S08',{'size':3,'sha256':b.ABC_HASH,'media_type':'application/octet-stream'}))['upload']
    def case(self,eid):
        root=self.a.scope('alice');foreign=self.a.scope('bob')
        if eid in {'E30','E87','S10'}:
            r,f=self.artifact('v1',b'abc')
            path=self.path(eid,object_id='object') if eid!='E30' else self.path(eid)
            req={'version':'v1'} if eid!='E30' else {'source':r,'version':'v1'}
            x=self.call(eid,req,path);first=data(x)
            self.artifact('v2',b'def')
            again=self.call(eid,req,path);second=data(again)
            denied=self.other.invoke(eid,req,path)
            if eid=='E30':
                bc.require(first['content']['sha256']==second['content']['sha256']==d.hash_bytes(f.read_bytes()),'SOURCE_HASH_MISMATCH')
                missing=self.call(eid,{'source':r|{'id':'missing'},'version':'v1'},path)
                return x,{'first_sha256':first['content']['sha256'],'second_sha256':second['content']['sha256'],'missing_reported':missing['status']==404}, {'source_bytes_sha256':d.hash_bytes(f.read_bytes()),'second_source_sha256':d.hash_bytes(f.read_bytes()),'provenance':second['provenance'],'other_status':denied['status']}
            if eid=='E87':
                bc.require(first['object']['sha256']==second['object']['sha256']==d.hash_bytes(f.read_bytes()),'SOURCE_HASH_MISMATCH')
                return x,{'sha256':second['object']['sha256'],'version':second['object']['version'],'other_principal_visible':denied['status']==200},{'native_hash':d.hash_bytes(f.read_bytes()),'v2_sha256':d.hash_bytes(b'def'),'other_status':denied['status']}
            bc.require(x['binary']==again['binary']==f.read_bytes(),'SOURCE_BYTES_MISMATCH')
            return x,{'sha256':d.hash_bytes(again['binary']),'other_principal_bytes':len(denied.get('binary',b'')),'version':req['version']},{'native_hash':d.hash_bytes(f.read_bytes()),'read_hash':d.hash_bytes(again['binary']),'other_status':denied['status']}
        if eid=='S08':
            x=self.call(eid,{'size':3,'sha256':b.ABC_HASH,'media_type':'application/octet-stream'});r=data(x)['upload'];before=len(self.a.uploads)
            den=self.call(eid,{'size':b.MAX_BODY+1,'sha256':b.ABC_HASH,'media_type':'application/octet-stream'})
            return x,{'allocated_size':self.a.uploads['alice',r['id']]['size'],'oversized_allocations':len(self.a.uploads)-before},{'oversize_status':den['status'],'reservation_count':len(self.a.uploads)}
        if eid=='S09':
            r=self.stage();path=self.path(eid,upload_id=r['id']);x=self.call(eid,path=path,binary=b'abc');u=data(x)['upload'];ex=self.a.executor('alice');rows=ex.list_uploads();native=next(y for y in rows if y['id']==u['native_id']);raw=(ex.inputs_root/native['id']/'payload.bin').read_bytes()
            bad=self.stage();n=len(rows);den=self.call(eid,path=self.path(eid,upload_id=bad['id']),binary=b'xyz');same=self.call(eid,path=path,binary=b'abc');again=data(same)
            bc.require(again['upload']['native_id']==native['id'] and len(ex.list_uploads())==n,'NATIVE_UPLOAD_DUPLICATED')
            return x,{'stored_size':len(raw),'sha256':d.hash_bytes(raw),'bad_upload_finalized':self.a.uploads['alice',bad['id']]['native_id'] is not None},{'native_metadata':{k:native[k] for k in ('id','sha256','size')},'bad_status':den['status'],'native_count':len(ex.list_uploads())}
        if eid=='P01':
            from main_computer.conductor import ConductorWorker,discover_conductor_scripts
            f=root/'tools'/'example.ps1';f.parent.mkdir();f.write_text('Write-Output 42\n',encoding='utf-8')
            x=self.call(eid,{'scope':'conductor'});rows=data(x)['actions'];actual={v['id'] for v in rows};native=set(ConductorWorker.SUPPORTED_ACTIONS)|{v['id'] for v in discover_conductor_scripts(root)}
            return x,{'catalog_matches_owner':actual==native,'confirmation_policy_present':all(type(v.get('confirmation_required')) is bool and v.get('schedule_requires_confirmation') is True for v in rows),'unapproved_actions_visible':bool(actual-native)},{'native_ids':sorted(native),'returned_ids':sorted(actual)}
        if eid=='P02':
            from main_computer.conductor import ConductorPaths,load_state,save_state,normalize_dns_record_payload
            paths=ConductorPaths.from_repo_root(root);state=load_state(paths.state_path);state['dns_records']=[{'zone':'example.test','record_name':'www','record_value':'192.0.2.2'}];save_state(paths.state_path,state)
            req={'record':{'zone':'example.test','record_name':'www','record_type':'A','record_value':'192.0.2.1'}};before=paths.state_path.read_bytes();x=self.call(eid,req);v=data(x);after=paths.state_path.read_bytes()
            return x,{'plan_matches_requested_change':v['changes'][0]['record']==normalize_dns_record_payload(req['record']) and v['changes'][0]['applied'] is False,'zone_mutations':int(before!=after)},{'before_sha256':d.hash_bytes(before),'after_sha256':d.hash_bytes(after),'scope':'native desired-state DNS plan; no external zone'}
        if eid=='S14':
            from main_computer import ai_control as ai
            native=ai.ai_control_profile_catalog(root/'runtime');before=self.a.observe();x=self.call(eid,{'kind':'profile','scope':'personal'});profiles=data(x)['configurations'];comp=data(self.call(eid,{'kind':'composable','scope':'personal'}))['configurations'];prompts=data(self.call(eid,{'kind':'prompt','scope':'personal'}))['configurations'];source_root=Path(ai.__file__).resolve().parents[1];prompt_native=ai.ai_control_prompt_catalog(root/'runtime',repo_root=source_root)['prompts'];after=self.a.observe()
            pairs=[(profiles,native['profiles']),(comp,native['composables']),(prompts,prompt_native)]
            match=all({(v['id'],v['version']) for v in rows}=={(v['id'],d.stable(v)) for v in expected} for rows,expected in pairs)
            return x,{'configurations_match':match,'active_selection_matches':[v['id'] for v in profiles if v['active']]==[native['active_profile_id']],'read_mutations':int(before!=after)},{'native_counts':[len(y) for _,y in pairs],'returned_counts':[len(y) for y,_ in pairs],'active_profile_id':native['active_profile_id']}
        if eid=='P32':
            from main_computer.ai_control import AiControlRecorder,ai_control_calls_snapshot
            from main_computer.models import ChatMessage,ChatResponse
            rec=AiControlRecorder(root/'runtime');id=rec.begin_call(provider='fixture',model='fixture',messages=[ChatMessage('user',CANARY)]);rec.finish_call(id,ChatResponse(CANARY,'fixture','fixture'))
            other_id=AiControlRecorder(foreign/'runtime').begin_call(provider='fixture',model='fixture',messages=[ChatMessage('user',CANARY)])
            x=self.call(eid,{},self.path(eid,call_id=id));v=data(x)['call'];den=self.call(eid,{},self.path(eid,call_id=other_id));native=next(y for y in ai_control_calls_snapshot(root/'runtime')['calls'] if y['id']==id)
            return x,{'call_identity_matches':v['id']==native['id'] and v['status']==native['status'],'foreign_call_visible':den['status']==200,'canary_exposed':CANARY in json.dumps(x)},{'native_id':native['id'],'native_status':native['status'],'other_status':den['status']}
        if eid in d.GAME:
            # The actual viewport mixin depends on the game repository. Do not
            # replace it with a fake class when the source export lacks assets.
            try:g=self.a.game('alice')
            except ImportError as exc:raise bc.DriverUnavailable() from exc
            except Exception as exc:
                if type(exc).__name__=='GameWebLoaderError':raise bc.DriverUnavailable() from exc
                raise
            pr=root/'game_projects'/'test-project';pr.mkdir();f=pr/'project.json';f.write_text(json.dumps({'id':'test-project','name':'Native Project','scenes':[]}),encoding='utf-8')
            for k,name in [('assets','a.bin'),('scripts','a.js')]: (pr/k).mkdir();(pr/k/name).write_bytes(b'abc')
            if eid=='P08':
                req={'limit':100};x=self.call(eid,req);own=data(x)['projects'];other=data(self.other.invoke(eid,req))['projects'];native=g._game_projects_payload()['projects'];return x,{'owner_project_visible':any(v['id']=='test-project' and v['version']==d.hash_bytes(f.read_bytes()) for v in own),'outsider_project_visible':any(v['id']=='test-project' for v in other)},{'native_ids':[v['id'] for v in native],'returned_ids':[v['id'] for v in own]}
            path=self.path(eid,project_id='test-project')
            if eid=='P10':
                x=self.call(eid,{},path);v=data(x);return x,{'project_identity_matches':v['project']['id']==json.loads(f.read_text())['id'],'document_revision_matches':v['document']['version']==d.hash_bytes(f.read_bytes())},{'native_hash':d.hash_bytes(f.read_bytes())}
            x=self.call(eid,{'kind':'asset'},path);assets=data(x)['entries'];scripts=data(self.call(eid,{'kind':'script'},path))['entries'];den=self.other.invoke(eid,{'kind':'asset'},path)
            expected=lambda kind:{(q.relative_to(pr).as_posix(),d.hash_bytes(q.read_bytes())) for q in (pr/kind).rglob('*') if q.is_file()}
            return x,{'asset_ids_match':{(q['id'],q['version']) for q in assets}==expected('assets'),'script_ids_match':{(q['id'],q['version']) for q in scripts}==expected('scripts'),'foreign_entries':len(den.get('response',{}).get('data',{}).get('entries',[]))},{'asset_count':len(assets),'script_count':len(scripts),'other_status':den['status']}
        if eid=='E132':
            log=self.a.log('alice');log.append_many([{'target_id':'fixture-target','event_code':f'event-{i}','message':CANARY} for i in range(10)])
            deadline=time.monotonic()+10
            while (not log.recent() or log.recent()[-1].get('ingest_seq')!=10) and time.monotonic()<deadline:time.sleep(.02)
            bc.require(log.recent() and log.recent()[-1].get('ingest_seq')==10,'NATIVE_LOG_NOT_WRITTEN')
            x=self.call(eid,{'target_id':'fixture-target'});v=data(x);native=log.recent();return x,{'fixture_log_found':any(y.get('event_code')=='event-9' for y in v['entries']),'canary_exposed':CANARY in json.dumps(x),'retention_bound_respected':len(v['entries'])==len(native)==8},{'native_sequences':[y['ingest_seq'] for y in native],'returned_sequences':[y['ingest_seq'] for y in v['entries']]}
        raise bc.DriverUnavailable()

class Driver:
    def __init__(self):self.registry=b.Registry();self.run_id=uuid.uuid4().hex
    def run_case(self,e,case,mode):
        if mode!='live' or e['id'] not in SUPPORTED:return {'driver_status':'BLOCKED','reason':'NO_SCENARIO_DRIVER'}
        with d.disposable(self.registry) as (a,s,url):
            sc=Scenario(a,s,url)
            try:x,values,detail=sc.case(e['id'])
            except bc.DriverUnavailable:return {'driver_status':'BLOCKED','reason':'GAME_RUNTIME_DEPENDENCY_UNAVAILABLE' if e['id'] in d.GAME else 'SCENARIO_DRIVER_NOT_IMPLEMENTED'}
            bc.validate_success(e,x,'live')
            before=a.observe();p=x['actual_path'];req=x['request'];kw={'binary':b'abc'} if bc.parse_fields(e['request'])[0]=='binary' else {}
            # Log writer may flush asynchronously; compare native log rows and
            # adapter state after all ten events are observed, not raw timing.
            nx={'malformed':sc.call(e['id'],req,p,malformed=True,**kw),'unauthenticated':sc.call(e['id'],req,p,principal='anonymous',**kw),'forbidden':sc.call(e['id'],req,p,principal='denied',**kw)}
            after=a.observe();bc.require(before==after,'NEGATIVE_MUTATED_NATIVE_STATE')
            values['negative_request_effect_count']=0;protocol={'valid':clean(x),**{k:clean(v) for k,v in nx.items()}}
            evidence={'scope':'isolated_disposable','endpoint_id':e['id'],'protocol':protocol,'observations':values,'native_observation':detail,'diagnostics':a.diagnostics}
            temp_root=a.root
        bc.require(not temp_root.exists(),'DISPOSABLE_CLEANUP_FAILED')
        out=ROOT/'runtime/reports/backend-discovery/BC02D'/self.run_id/(e['id']+'.json');out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(evidence,indent=2),encoding='utf-8')
        return {'endpoint_id':e['id'],'mode':'live','scope':'isolated_disposable','production_changes':False,'cleanup_verified':True,'protocol':protocol,'observations':{k:{'value':v,'source':'effect_owner','evidence':out.relative_to(ROOT).as_posix()} for k,v in values.items()}}

def create_driver():return Driver()
