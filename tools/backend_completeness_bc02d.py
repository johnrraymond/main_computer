"""BC02D: explicit incumbent bindings in disposable scope, never production mounting.

Native authorities are called directly. No mock fallback, no production credentials,
no external URLs, no shell/worker invocation. The catalog accounts for the full API.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from datetime import datetime, timezone
import uuid
from tools import backend_completeness_bc02b as b
from tools import backend_completeness_bc02c as bc

ROOT=b.ROOT
BINDINGS={
 'E30':('main_computer/executor_backend.py','resolve_executor_artifact','Pinned executor outputs only; source version grant is supplied by the fixture owner.'),
 'E87':('main_computer/executor_backend.py','resolve_executor_artifact','Immutable pinned output metadata; reject digest drift.'),
 'S10':('main_computer/executor_backend.py','resolve_executor_artifact','Byte-exact pinned output read.'),
 'S08':('main_computer/docker_executor.py','DockerExecutor.save_upload','Bounded upload declaration; isolated adapter reservation, not artifact publication.'),
 'S09':('main_computer/docker_executor.py','DockerExecutor.save_upload','Digest-checked native upload, no command execution.'),
 'P01':('main_computer/conductor.py','ConductorWorker.SUPPORTED_ACTIONS','Discover declared action types and native script catalog; no execution approval issued.'),
 'P02':('main_computer/conductor.py','ConductorWorker._action_dns_record','Native DNS plan only, confirm=False; no provider call.'),
 'S14':('main_computer/ai_control.py','ai_control_profile_catalog','Native profile/prompt/composable catalog with safe version references.'),
 'P32':('main_computer/ai_control.py','ai_control_calls_snapshot','Scoped call metadata; no raw prompts, response text or errors returned.'),
 'P08':('main_computer/viewport_routes_game.py','ViewportGameRoutesMixin._game_projects_payload','Native project list; game runtime import prerequisite.'),
 'P10':('main_computer/viewport_routes_game.py','ViewportGameRoutesMixin._game_project_payload','Canonical document fingerprint, not rendered/project migration view.'),
 'P15':('main_computer/viewport_routes_game.py','ViewportGameRoutesMixin._game_files_payload','Native file inventory filtered to requested entry kind.'),
 'E132':('main_computer/main_log_service.py','MainLogStore.recent_after','Scoped structured log metadata from native store; no raw messages.'),
 'E114':('tools/backend_completeness_bc02d.py','catalog','Actual contract/binding inventory; no managed admission inferred.'),
}
GAME={'P08','P10','P15'}
# No general absence claim based solely on the source inventory. Explicit gaps
# in the original plan are distinguished from ordinary semantic reconciliation.
GAPS={'O08','O09','O51','O60','O62','O65','O81'}

def ref(id,kind,authority,version,**extra):
    return {'id':str(id),'kind':kind,'authority':authority,'version':str(version),**extra}

def hash_bytes(raw): return hashlib.sha256(raw).hexdigest()
def stable(value): return b.digest(value)

def gap(e):
    eid=e['id'];group=e['group'];result=e['result'];req=e['request']
    if e['internal']: return 'Existing authority must issue and verify the internal record; no public bridge or synthetic receipt.'
    if eid in {'E55','E52'}: return 'Persist principal-scoped job/call correlation and tool receipt links; existing diagnostics do not prove this association.'
    if eid in {'P03','P04','P05','P06','P07'}: return 'Bind server-owned approval and durable intention/attempt/receipt lifecycle; native Conductor action exists, do not forward confirm blindly.'
    if eid in {'E01','E02','E03','S01','S02','S03','S04','E13','E16'}: return 'Reconcile incumbent job/schedule identifiers, versions, ownership, durable intention/receipt and restart semantics.'
    if eid in {'E57','E58','E59','E61','E63','E64','E66','E67','E68','S11','S12','S25','P30'}: return 'Native browser/session lifecycle exists; bind scoped session ownership, versioning, resource policy and frame/artifact authority before exposing controls.'
    if group.startswith('construction.') or group.startswith('simulation.'):
        return 'Reconcile canonical project/renderer/simulation state and hash revisions with contract handles, explicit limits and required receipts; preserve incumbent engine.'
    if 'Job' in result: return 'Bind native work to the existing durable job authority, scoped input resolution, resource limits and independent terminal result observation.'
    if 'Receipt' in result: return 'Reconcile native effect evidence with authoritative intention/idempotency/receipt semantics; do not synthesize a commit.'
    if group.startswith('governance.') or group.startswith('infrastructure.') or group.startswith('recovery.'):
        return 'Reconcile existing controller/identity authority, scoped resource reference and explicit approval; verify actual effects independently.'
    if group.startswith('knowledge.') or group.startswith('intelligence.'):
        return 'Resolve scoped versioned inputs and provider/index identity; verify independent provenance, capability and result semantics.'
    if group.startswith('events.') or group.startswith('observability.'):
        return 'Bind owner-scoped event/evidence identity, cursor and independent observation; no assumed durable delivery or correlation.'
    return 'Reconcile incumbent callable inputs, authorization, versioned references and the endpoint-specific acceptance scenario.'

# Inspected source entry points for the reconciliation work. These are
# navigation anchors, not claims that every endpoint can use each source.
SOURCE_DOMAINS={
 'execution':['conductor.py','task_manager.py','executor_backend.py','stable_hub_recovery.py'],
 'compute':['executor_backend.py','docker_executor.py','wsl_executor.py','astrometric_renderer_service.py'],
 'knowledge':['ai_web_search.py','rag_retriever.py','executor_backend.py'],
 'intelligence':['ai_control.py','rag_retriever.py','executor_service.py'],
 'session':['mcel_backend_browser.py','mcel_backend_browser_route.py'],
 'construction':['viewport_routes_game.py','revision.py','executor_backend.py'],
 'simulation':['viewport_routes_game.py','astrometric_renderer_service.py'],
 'persistence':['executor_backend.py','docker_executor.py','revision.py'],
 'events':['main_log_service.py','stable_hub_recovery.py'],
 'verification':['mcel_app_compile.py','mcel_application_ir.py','mcel_app_prove.py','mcel_app_promote.py'],
 'application':['viewport_routes_game.py','mcel_app_project.py','mcel_app_promote.py'],
 'conductor':['conductor.py','viewport_routes_conductor.py'],
 'infrastructure':['local_platform_compose.py','deployment_controllers.py','service_supervisor.py'],
 'governance':['task_http_authority.py','hub_resource_limits.py','stable_hub_recovery.py'],
 'observability':['main_log_service.py','level1_telemetry.py','ai_control.py'],
 'recovery':['bootstrap/data_recovery.py','stable_hub_recovery.py'],
}

def catalog(registry=None):
    r=registry or b.Registry(); rows=[]
    ops={o['id']:o for o in r.ledger['operations']}
    for e in r.endpoints.values():
        eid=e['id'];binding=BINDINGS.get(eid)
        if binding: status='BOUND_UNVERIFIED'; reason=binding[2]
        elif e['conditional_only']: status='DEFERRED_CONDITIONAL';reason='Conditional; activate only on concrete application requirement.'
        elif set(e['operations']) & GAPS: status='EXTENSION_REQUIRED';reason='General contract not established. '+gap(e)
        elif e['incumbent_candidates']: status='RECONCILIATION_REQUIRED';reason=gap(e)
        else: status='STUBBED';reason='No inspected incumbent candidate; mechanism decision outstanding.'
        rows.append({'endpoint_id':eid,'method':e['method'],'path':e['path'],'operations':e['operations'],'function':e['function'],'owner':e['owner'],'status':status,'production_status':'NOT_MOUNTED','admission_status':'NOT_ADMITTED','incumbent_candidates':e['incumbent_candidates'],'operation_inventory':{o:ops[o]['disposition'] for o in e['operations']},'native_binding':{'file':binding[0],'symbol':binding[1], 'source_sha256':hash_bytes((ROOT/binding[0]).read_bytes()) if (ROOT/binding[0]).is_file() else None} if binding else None,'next_requirement':reason,'source_navigation':[{'path':'main_computer/'+n,'present':(ROOT/'main_computer'/n).is_file()} for n in SOURCE_DOMAINS.get(e['group'].split('.')[0],[])],'acceptance_scenario':r.cases[eid]['scenario'],'conditional':e['conditional_only'],'internal':e['internal']})
    return rows

class Incumbents:
    """Only created in a private TemporaryDirectory by disposable().

    Server-created artifact grants and per-principal directories are fixture
    authority, not substitutes for production identity or durable receipts.
    """
    def __init__(self, root, registry):
        self.root=Path(root);self.registry=registry;self.grants={};self.uploads={};self.replays={};self.executors={};self.logs={};self.games={};self.plans={};self.diagnostics=[]
        for p in ('alice','bob'):
            (self.root/p/'game_projects').mkdir(parents=True,exist_ok=True)
    def scope(self,p):
        b.check(p in ('alice','bob'),403,'FORBIDDEN');return self.root/p
    def executor(self,p):
        if p not in self.executors:
            from main_computer.docker_executor import DockerExecutor
            self.executors[p]=DockerExecutor(image='unused-bc02d',runtime_root=self.scope(p)/'executor',enabled=False,max_upload_bytes=b.MAX_BODY)
        return self.executors[p]
    def grant(self,p,object_id,version,job_id,relative_path):
        # Trusted fixture provisioning only; no HTTP endpoint can grant access.
        from main_computer.executor_backend import resolve_executor_artifact
        path=resolve_executor_artifact(self.executor(p).outputs_root,job_id,relative_path)
        b.check(path.stat().st_size<=b.MAX_BODY,413,'PAYLOAD_TOO_LARGE')
        raw=path.read_bytes();key=(p,object_id,version)
        b.check(key not in self.grants,409,'CONFLICT')
        self.grants[key]=(job_id,relative_path,hash_bytes(raw),len(raw))
        return ref(object_id,'artifact','executor',version,sha256=hash_bytes(raw),size=len(raw))
    def read_grant(self,p,id,version):
        from main_computer.executor_backend import resolve_executor_artifact
        key=p,id,version;b.check(key in self.grants,404,'NOT_FOUND')
        job,path,digest,size=self.grants[key]
        try: f=resolve_executor_artifact(self.executor(p).outputs_root,job,path)
        except (ValueError,OSError,RuntimeError):raise b.Problem(404,'NOT_FOUND')
        b.check(f.stat().st_size==size,409,'CONFLICT');raw=f.read_bytes()
        b.check(len(raw)==size and hash_bytes(raw)==digest,409,'CONFLICT')
        return raw,ref(id,'artifact','executor',version,sha256=digest,size=size),job
    def game(self,p):
        if p not in self.games:
            from main_computer.viewport_routes_game import ViewportGameRoutesMixin
            class Reader(ViewportGameRoutesMixin): pass
            reader=Reader();reader.server=SimpleNamespace(debug_root=self.scope(p));self.games[p]=reader
        return self.games[p]
    def log(self,p):
        if p not in self.logs:
            from main_computer.main_log_service import MainLogStore
            service=MainLogStore(root=self.scope(p),recent_limit=8);service.start(host='127.0.0.1',port=0);self.logs[p]=service
        return self.logs[p]
    def close(self):
        for service in self.logs.values():
            service.stop(host='127.0.0.1',port=0)
            if service._writer.is_alive(): raise RuntimeError('Native log writer did not stop')
    def observe(self):
        # Independent byte inventory; no raw secret content retained in reports.
        return {'files':{f.relative_to(self.root).as_posix():hash_bytes(f.read_bytes()) for f in sorted(self.root.rglob('*')) if f.is_file()},'uploads':deepcopy(self.uploads),'grants':len(self.grants),'plans':len(self.plans),'replays':len(self.replays)}
    def invoke(self,e,p,params,d,raw,key):
        self.scope(p);eid=e['id'];b.check(eid in BINDINGS,501,'CAPABILITY_NOT_IMPLEMENTED')
        replay=(p,eid,key) if e['method']!='GET' else None
        sig=stable({'params':params,'data':d})
        if replay in self.replays:
            old,data=self.replays[replay];b.check(old==sig,409,'IDEMPOTENCY_CONFLICT');return deepcopy(data)
        if replay: b.check(len(self.replays)<b.MAX_OBJECTS,429,'RESOURCE_LIMIT')
        try: data=self.dispatch(eid,p,params,d,raw)
        except b.Problem: raise
        except (ImportError,ModuleNotFoundError) as exc:
            self.diagnostics.append({'endpoint':eid,'type':type(exc).__name__});raise b.Problem(503,'DEPENDENCY_UNAVAILABLE')
        except (ValueError,TypeError): raise b.Problem(422,'INVALID_SCHEMA')
        except Exception as exc:
            self.diagnostics.append({'endpoint':eid,'type':type(exc).__name__});raise b.Problem(503,'DEPENDENCY_UNAVAILABLE')
        if replay: self.replays[replay]=(sig,deepcopy(data))
        return data
    def dispatch(self,eid,p,params,d,raw):
        root=self.scope(p)
        if eid=='E114':
            b.check(d['scope'] in ('backend','all'),422,'INVALID_SCHEMA')
            return {'capabilities':[{'operation_id':x['endpoint_id'],'contract_version':'1','binding_status':x['status'],'admission_status':'NOT_ADMITTED','owner':x['owner'],'reason':x['next_requirement'],'availability':'unverified' if x['native_binding'] else 'unavailable'} for x in catalog(self.registry)]}
        if eid=='P01':
            from main_computer.conductor import ConductorWorker,discover_conductor_scripts
            b.check(d['scope']=='conductor',422,'INVALID_SCHEMA')
            fields={'dns.record.plan':['zone','record_name','record_type','record_value','provider_mode','ttl','proxied'], 'dns.record.upsert':['zone','record_name','record_type','record_value','provider_mode','ttl','proxied'], 'local.secret.generate':['name','purpose','bytes'], 'ssl.key.generate':['name','common_name','days'], 'script.run':['script','args','cwd','timeout_s']}
            actions=[ref(a,'action','conductor','1',payload_fields=fields[a],confirmation_required=a!='dns.record.plan',schedule_requires_confirmation=True,execution_approval=False) for a in sorted(ConductorWorker.SUPPORTED_ACTIONS)]
            for s in discover_conductor_scripts(root):
                actions.append(ref(s['id'],'script','conductor',hash_bytes((root/s['path']).read_bytes()),confirmation_required=s['confirm_required'],schedule_requires_confirmation=True,execution_approval=False))
            return {'actions':actions}
        if eid=='P02':
            from main_computer.conductor import ConductorWorker,ConductorPaths,normalize_dns_record_payload
            paths=ConductorPaths.from_repo_root(root)
            normalized=normalize_dns_record_payload(d['record'])
            # Only RFC-reserved disposable DNS names; no actual zone adapter.
            b.check(normalized['zone'].endswith('.test') or normalized['zone']=='test',403,'FORBIDDEN')
            planned=ConductorWorker(state_path=paths.state_path,private_root=paths.private_root,repo_root=root)._action_dns_record(d['record'],confirm=False)
            b.check(planned['applied'] is False,409,'CONFLICT')
            version=stable(normalized);r=ref('plan-'+version,'dns-plan','conductor',version)
            self.plans[p,r['id']]=normalized
            return {'plan':r,'changes':[{'action':'upsert','record':normalized,'applied':False,'requires':planned['requires']}]}
        if eid=='S14':
            from main_computer import ai_control
            from main_computer.ai_control import ai_control_profile_catalog,ai_control_prompt_catalog
            b.check(d['scope']=='personal',403,'FORBIDDEN');kind=d['kind']
            if kind=='prompt':
                rows=ai_control_prompt_catalog(root/'runtime',repo_root=Path(ai_control.__file__).resolve().parents[1])['prompts'];active=None
            else:
                cat=ai_control_profile_catalog(root/'runtime');rows=cat['profiles' if kind=='profile' else 'composables'];active=cat['active_profile_id'] if kind=='profile' else None
            return {'configurations':[ref(x['id'],kind,'ai-control',stable(x),active=x['id']==active) for x in rows]}
        if eid=='P32':
            from main_computer.ai_control import ai_control_calls_snapshot
            rows=ai_control_calls_snapshot(root/'runtime')['calls'];item=next((x for x in rows if x.get('id')==params['call_id']),None)
            b.check(item is not None,404,'NOT_FOUND')
            meta={k:item.get(k) for k in ('id','status','message_count','duration_ms')}
            version=stable(meta);r=ref(item['id'],'ai-call','ai-control',version,**{k:v for k,v in meta.items() if k!='id'})
            return {'call':r,'evidence':[ref(item['id']+'-metadata','call-metadata','ai-control',version)]}
        if eid=='S08':
            b.check(len(self.uploads)<64 and sum(x['size'] for x in self.uploads.values())+d['size']<=b.MAX_FIXTURE_BYTES,429,'RESOURCE_LIMIT')
            id='stage-'+uuid.uuid4().hex;self.uploads[p,id]={**d,'native_id':None}
            return {'upload':ref(id,'upload','executor-staging','declared',size=d['size'],sha256=d['sha256'])}
        if eid=='S09':
            id=params['upload_id'];u=self.uploads.get((p,id));b.check(u is not None,404,'NOT_FOUND')
            b.check((len(raw),hash_bytes(raw))==(u['size'],u['sha256']),422,'INVALID_SCHEMA')
            if u['native_id'] is None:
                rec=self.executor(p).save_upload(filename='payload.bin',stream=io.BytesIO(raw),content_length=len(raw),mime_type=u['media_type'])
                b.check(rec.sha256==u['sha256'] and rec.size==u['size'],409,'CONFLICT');u['native_id']=rec.id
            return {'upload':ref(id,'upload','executor-staging','stored',size=u['size'],sha256=u['sha256'],native_id=u['native_id'])}
        if eid in ('E30','E87','S10'):
            if eid=='E30':
                src=d['source'];b.check(src['authority']=='executor' and src['kind']=='artifact' and src['version']==d['version'],422,'INVALID_SCHEMA');id=src['id']
            else:id=params['object_id']
            raw,r,job=self.read_grant(p,id,d['version'])
            if eid=='S10':return raw
            if eid=='E87':return {'object':r}
            if 'sha256' in src:b.check(src['sha256']==r['sha256'],409,'CONFLICT')
            return {'content':r,'provenance':ref(job,'executor-output-provenance','executor',r['version'],sha256=r['sha256'],source_id=id)}
        if eid in GAME:
            g=self.game(p);project_root=root/'game_projects'
            b.check(project_root.resolve()==project_root.absolute() and all(f.resolve()==f.absolute() for f in project_root.rglob('*')),403,'FORBIDDEN')
            if eid=='P08':
                rows=g._game_projects_payload()['projects'];out=[]
                for x in rows:
                    f=project_root/x['id']/'project.json'
                    if f.resolve()!=f.absolute():continue
                    out.append(ref(x['id'],'game-project','game-editor',x['content_hash'],name=x['name']))
                offset=int(d.get('cursor') or 0);b.check(0<=offset<=len(out));end=offset+d['limit']
                return {'projects':out[offset:end],'cursor':str(end) if end<len(out) else None}
            id=params['project_id'];f=project_root/id/'project.json'
            b.check(f.is_file() and f.resolve()==f.absolute(),404,'NOT_FOUND')
            canonical=g._game_project_root(id);b.check(canonical==f.parent,404,'NOT_FOUND')
            if eid=='P10':
                x=g._game_project_payload(canonical);return {'project':ref(id,'game-project','game-editor',x['content_hash'],name=x['name']),'document':ref(id+'-document','game-document','game-editor',x['content_hash'])}
            rows=g._game_files_payload(id)['files'];kind=d['kind'];out=[]
            for x in rows:
                if x['kind']!=kind:continue
                f=canonical/x['path']
                if f.resolve()!=f.absolute():continue
                out.append(ref(x['path'],'game-'+kind,'game-editor',x['content_hash'],size=x['bytes']))
            offset=int(d.get('cursor') or 0);b.check(0<=offset<=len(out));end=offset+100
            return {'entries':out[offset:end],'cursor':str(end) if end<len(out) else None}
        if eid=='E132':
            # A target is provisioned by the fixture owner; no log reader for arbitrary targets.
            b.check(d['target_id']=='fixture-target' and p in self.logs,404,'NOT_FOUND')
            cursor=int(d.get('cursor') or 0);b.check(cursor>=0)
            rows=self.logs[p].recent_after(since_seq=cursor)
            rows=[x for x in rows if x.get('target_id')==d['target_id']]
            entries=[{k:x[k] for k in ('ingest_seq','target_id','event_code') if k in x} for x in rows]
            return {'entries':entries,'cursor':str(entries[-1]['ingest_seq']) if entries else None}
        raise b.Problem(501,'CAPABILITY_NOT_IMPLEMENTED')

@contextmanager
def disposable(registry=None):
    r=registry or b.Registry()
    with tempfile.TemporaryDirectory(prefix='bc02d-') as td:
        adapter=Incumbents(td,r)
        try:
            with b.isolated_server('incumbent',r,incumbent=adapter) as (surface,url):yield adapter,surface,url
        finally:adapter.close()


def write_catalog(*,qualify=False):
    rows=catalog();counts={s:sum(x['status']==s for x in rows) for s in sorted({x['status'] for x in rows})}
    if qualify:
        from tools.backend_completeness_bc02d_driver import Driver
        driver=Driver();registry=driver.registry
        for row in rows:
            eid=row['endpoint_id'];row['acceptance_status']='DEFERRED_CONDITIONAL' if row['conditional'] else 'BLOCKED';row['acceptance_reason']='NO_BINDING' if eid not in BINDINGS else 'NO_SCENARIO_DRIVER'
            if eid not in BINDINGS:continue
            try:
                result=driver.run_case(registry.endpoints[eid],registry.cases[eid],'live')
                if result.get('driver_status')=='BLOCKED':
                    row['acceptance_reason']=result.get('reason','SCENARIO_DRIVER_NOT_IMPLEMENTED');continue
                bc.evaluate(registry.endpoints[eid],registry.cases[eid],result,'live')
                row['evidence_refs']=bc.retained_evidence(result,ROOT);row['acceptance_status']='LIVE_PASS';row['acceptance_reason']='Disposable native scenario verified';row['status']='BOUND_ACCEPTED_ISOLATED'
            except bc.ContractError as exc:row['acceptance_status']='FAIL';row['acceptance_reason']=str(exc)
            except Exception as exc:row['acceptance_status']='FAIL';row['acceptance_reason']='DRIVER_EXCEPTION:'+type(exc).__name__
            print('BC02D',eid,row['acceptance_status'],row['acceptance_reason'],flush=True)
    counts={s:sum(x['status']==s for x in rows) for s in sorted({x['status'] for x in rows})}
    acceptance={s:sum(x.get('acceptance_status')==s for x in rows) for s in sorted({x['acceptance_status'] for x in rows if 'acceptance_status' in x})}
    report={'schema':'mc.backend-completeness.bc02d.bindings.v1','summary':{'endpoints':len(rows),'bindings_defined':len(BINDINGS),'statuses':counts,'acceptance':acceptance,'production_bound':0,'isolated_live_accepted':acceptance.get('LIVE_PASS',0),'all_mandatory_accepted':False},'endpoints':rows,'production_admission_authorized':False}
    out=ROOT/'runtime/reports/backend-discovery/BC02D'/uuid.uuid4().hex/'catalog.json';out.parent.mkdir(parents=True);out.write_text(json.dumps(report,indent=2),encoding='utf-8');print('BC02D CATALOG',out);print(json.dumps(report['summary'],indent=2));return int(acceptance.get('FAIL',0)>0)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['catalog','qualify']);parser.add_argument('--admit-disposable',action='store_true');args=parser.parse_args();
    if args.command=='qualify' and not args.admit_disposable:parser.error('qualify requires --admit-disposable')
    raise SystemExit(write_catalog(qualify=args.command=='qualify'))
