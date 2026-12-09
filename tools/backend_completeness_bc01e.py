"""Complete approved-scope catalog and unified qualification coordinator.
No production writes; BC01C/D retain execution and evidence authority.
"""
from __future__ import annotations
import argparse
import datetime as dt
import json
import secrets
from pathlib import Path
from tools import backend_completeness as bc
from tools import backend_completeness_bc01c as c
from tools import backend_completeness_bc01d as d
from tools import backend_completeness_bc01f as f
from tools import backend_completeness_bc01g as g
from tools import backend_completeness_bc01h as h

CONTRACTS = bc.CATALOG.with_name('backend_completeness_bc01e_contracts.json')
RUNNABLE = {**{n: 'BC01C' for n in (*c.SPECS, *c.EXTENDED)}, **{n: 'BC01D' for n in d.CASES}}
COMPOSITIONS = {
    'comp01': {'members':['nats','node-red','postgresql'],'objective':'Persistent reactive workflow','checks':['Publish persistent event','Transform actual event','Commit resulting data','Recover and independently retrieve result']},
    'comp02': {'members':['dask','seaweedfs','clickhouse'],'objective':'Distributed analytical computation','checks':['Execute remote task','Store actual artifact','Analyze independently retrieved artifact','Verify artifact after restart']},
    'comp03': {'members':['browserless','meilisearch','qdrant'],'objective':'Information acquisition and retrieval','checks':['Retrieve local deterministic web fixture with browser','Index extracted text with provenance','Retrieve by text and vector query','Reject mismatched source identity']},
    'comp04': {'members':['oxigraph','neo4j','qdrant'],'objective':'Semantic and associative knowledge','checks':['Store graph and vector representations of same entities','Resolve identities across stores','Verify graph and similarity results against known fixture','Detect divergent or stale representation']},
    'comp05': {'members':['openbao','nats','postgresql'],'objective':'Authorized distributed execution','checks':['Issue scoped credential','Submit authorized request and persist result','Revoke credential','Reject subsequent request without state mutation']},
    'comp06': {'members':['mosquitto','node-red','prometheus'],'objective':'Instrument telemetry and reactive control','checks':['Publish simulated measurement','Transform event in flow','Expose result as metric','Verify metric and duplicate-event policy']},
    'comp07': {'members':['postgresql','seaweedfs','restic'],'objective':'Recoverable computational artifacts','checks':['Persist artifact and metadata with identity','Back up both under consistent recovery point','Destroy isolated source data','Restore and verify identity and bytes']},
}

def proposed_contracts():
    return {k:v for k,v in json.loads(CONTRACTS.read_text(encoding='utf-8')).items() if k not in f.CASES and k not in h.CASES}

def existing_checks(name):
    if name in d.CASES: return [*d.CASES[name][1], 'cleanup']
    if name in c.EXTENDED:
        checks=list(c.EXT)
        if name in ('redis','valkey'): checks.insert(checks.index('concurrent_producers'),'atomic_state_transition')
    else:
        checks=list(c.BASE)
        if c.SPECS[name][-1]=='authenticated': checks.insert(3,'unauthorized_read')
        checks={
            'prometheus':['cold_ready','query_evaluation','independent_read'],
            'dask':['cold_ready','remote_task','independent_task'],
            'openbao':['cold_ready','write','independent_read','unauthorized_read','scoped_token_revocation'],
            'browserless':['cold_ready','browser_execution','independent_execution','unauthorized_read'],
            'restic':['backup','restore_independent','wrong_password_denied'],
        }.get(name,checks)
    return checks+['cleanup']

def build_catalog(root):
    result=d.coverage(root); plans=proposed_contracts(); ids={r['id'] for r in result['candidates']}
    if len(ids)!=len(result['candidates']) or set(plans)&set(RUNNABLE) or set(plans)|set(RUNNABLE)!=ids:
        raise ValueError('CATALOG_CONTRACT_DRIFT')
    # Historical PASS is not current qualification after a later failure or interrupted run.
    for row in result['candidates']:
        name=row['id']; latest=row['latest_observation']; implemented=name in RUNNABLE
        row['runner']=RUNNABLE.get(name)
        if name in h.CASES:
            row['original_proposed_contract']=json.loads(CONTRACTS.read_text(encoding='utf-8'))[name]
            row['requested_image']=h.IMAGES.get(name)
            row['requested_sdk']=h.SDK.get(name)
            row['qualification']='IMPLEMENTED_BC01H'
            row['qualification_scope']='Local workload contract; compare original proposed contract before claiming full capability coverage.'
            if name=='vllm': row['prerequisite']='MC_BC01H_VLLM_CPU=1; CPU inference image, disk/image budget and memory admission required.'
        elif name in h.DEFERRED:
            row['implementation_blocker']=h.DEFERRED[name]
        elif name in f.CASES:
            row['original_proposed_contract']=json.loads(CONTRACTS.read_text(encoding='utf-8'))[name]
            row['requested_image']=f.IMAGES.get(name)
            row['requested_sdk']=f.SDK.get(name)
            row['qualification']='IMPLEMENTED_BC01F'
        row['contract'] = ({'contract_status':'IMPLEMENTED','required_checks':existing_checks(name),
                            'dependency_state':'CAPTURED_BY_EXISTING_RUNNER'} if implemented else plans[name])
        if latest and latest['status']=='PASS' and implemented and set(existing_checks(name))<= {k for k,v in latest['checks'].items() if v=='PASS'}:
            state='LOCAL_PASS_CURRENT_CONTRACT'
        elif latest and latest['status']=='PASS': state='LOCAL_PASS_PARTIAL_OR_OLDER_CONTRACT'
        elif latest: state='LOCAL_'+latest['status']
        elif implemented: state='READY_NOT_RUN'
        else: state='PROBE_NOT_IMPLEMENTED'
        row['catalog_state']=state
        # Retained baseline includes challengers NATS and Valkey; do not equate registry label with release admission.
        row['release_admission']='NOT_AUTHORIZED_BY_BC01E'
        row['managed_certification']='NOT_RUN' # this coordinator does not issue managed certification
        row['managed_bakein_requirements']=['Resolve exact versions and dependencies; review license and security scope','Use isolated Coolify target and dedicated test identity, never incumbent data','Repeat functional contract from independent network client','Verify restart/recovery as applicable and preserve existing authorities','Retain managed deployment and removal evidence; explicit admission decision']
    weaknesses={w['id']:w for w in json.loads(bc.CATALOG.read_text(encoding='utf-8'))['weaknesses']}
    for w in result['weaknesses']:
        w.update({k:v for k,v in weaknesses[w['id']].items() if k!='id'})
        w['closure']='NOT_AUTHORIZED'
    observed={x['id']:x for x in result['compositions']}
    result['compositions']=[{**COMPOSITIONS[n],**observed.get(n,{'id':n,'observations':[],'local_pass_observed':False,'managed_certification':'NOT_RUN'}),'qualification':'IMPLEMENTED' if n in d.COMPOSITIONS else 'PROBE_NOT_IMPLEMENTED'} for n in COMPOSITIONS]
    counts={}
    for row in result['candidates']: counts[row['catalog_state']]=counts.get(row['catalog_state'],0)+1
    result.update(schema='mc.backend-completeness.bc01e.catalog.v1',catalog_scope='All approved BC01C candidates and retained baseline mechanisms; not an exhaustive catalog of all software',summary={'registered':len(ids),'executable':len(RUNNABLE),'planned_only':len(plans),'historical_local_pass':sum(r['local_pass_observed'] for r in result['candidates']),'states':counts,'incumbent_resources':len(result['incumbent_entries']),'weaknesses':len(result['weaknesses']),'composition_contracts':len(COMPOSITIONS),'executable_compositions':len(d.COMPOSITIONS)},production_changes=False,promotion_authorized=False,weakness_closure_authorized=False)
    return result

def report_path(root,phase,filename):
    rid=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+secrets.token_hex(5)
    path=root/'runtime'/'reports'/'backend-discovery'/phase/rid/filename
    path.parent.mkdir(parents=True,exist_ok=False)
    return rid,path

def save(path,value):
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8'); tmp.replace(path)

def choose(catalog,candidates=None,all_cases=False,compositions=False):
    if compositions: rows=catalog['compositions']; key='id'; runnable=set(d.COMPOSITIONS)
    else: rows=catalog['candidates']; key='id'; runnable=set(RUNNABLE)
    known={r[key] for r in rows}
    if candidates and not set(candidates)<=known: raise ValueError('UNKNOWN_CANDIDATE')
    out=[]
    for r in rows:
        name=r[key]
        if candidates and name not in candidates: continue
        if name not in runnable: decision='PROBE_NOT_IMPLEMENTED'
        elif candidates or all_cases: decision='RUN'
        elif ((r['observations'] and r['observations'][-1]['status']=='PASS' and set((*d.COMPOSITIONS[name][1], 'cleanup')) <= {k for k,v in r['observations'][-1]['checks'].items() if v=='PASS'}) if compositions else r['catalog_state']=='LOCAL_PASS_CURRENT_CONTRACT'): decision='RETAIN_CURRENT_PASS'
        else: decision='RUN'
        out.append({'id':name,'decision':decision})
    return out

def guard_c(name,pull,min_free,max_images):
    # Apply the newer BC01D guards to the older BC01C runner. The base probe must be cached.
    lab=d.Lab({'images':{}},False,min_free,max_images)
    lab.disk()
    try:
        lab.docker_disk()
        tags=[bc.CANDIDATES[name] if name in c.EXTENDED else c.SPECS[name][0]]
        if name not in ('postgresql','restic','dask'): tags.append(bc.PROBE_IMAGE)
        for tag in dict.fromkeys(tags):
            lab.disk(); lab.docker_disk()
            try: ident=bc.image_id(tag,False)
            except bc.Blocked:
                if not pull: raise
                ident=bc.image_id(tag,True)
            lab.account(tag,tag,ident)
    finally:
        # Probe containers normally remove themselves. Verify only our own disposable label.
        if lab.cleanup(): raise bc.Failed('GUARD_CLEANUP_FAILED')

def run_one(root,name,pull,min_free,max_images,composition=False):
    phase='BC01D' if composition else RUNNABLE[name]
    extended=name in c.EXTENDED
    mode='compose' if composition else 'extended' if extended else 'qualify'
    rid,path=report_path(root,phase,'report.json')
    report={'schema':'mc.backend-completeness.'+phase.lower()+'.v1','mode':mode,'run_id':rid,'status':'INCOMPLETE','candidates':{},'not_run_candidates':[name],'production_changes':False,'promotion_authorized':False,'weakness_closure_authorized':False}
    save(path,report)
    def publish(r): report['candidates'][name]=r; save(path,report)
    if phase=='BC01D': r=d.execute(name,pull,min_free,max_images,publish)
    else:
        try: guard_c(name,pull,min_free,max_images)
        except (bc.Blocked,bc.Failed,ValueError) as e:
            code=str(e) if str(e) in ('HOST_DISK_RESERVE','DOCKER_DISK_RESERVE','IMAGE_FOOTPRINT_BUDGET','GUARD_CLEANUP_FAILED') else c.safe_reason(e)
            checks={k:{'status':'NOT_RUN'} for k in existing_checks(name)}
            checks[existing_checks(name)[0]]={'status':'BLOCKED','reason':code}
            if code=='GUARD_CLEANUP_FAILED': checks['cleanup']={'status':'FAIL','reason':code}
            r={'candidate':name,'status':'FAIL' if code=='GUARD_CLEANUP_FAILED' else 'BLOCKED','checks':checks,'blocker':code,'scope':'preflight only; no functional workload','images':{},'promotion_authorized':False,'weakness_closure_authorized':False}
            publish(r)
        else: r=c.run_candidate(name,False,publish,extended)
    report['status']=r['status']; report['not_run_candidates']=[]; save(path,report)
    stop=r['checks'].get('cleanup',{}).get('status')=='FAIL' or any(x.get('reason') in ('HOST_DISK_RESERVE','DOCKER_DISK_RESERVE','GUARD_CLEANUP_FAILED') for x in r['checks'].values())
    return {'id':name,'status':r['status'],'report':str(path.relative_to(root)),'stop':stop}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('mode',choices=['catalog','list','sweep','compose']); p.add_argument('--candidate',action='append'); p.add_argument('--new-tranche',action='store_true',help='Select latest composition tranche (BC01G) or BC01H candidate tranche (includes unimplemented entries); retain existing pass evidence unless --all is given'); p.add_argument('--all',action='store_true'); p.add_argument('--pull',action='store_true'); p.add_argument('--min-free-gib',type=int,default=20); p.add_argument('--max-image-gib',type=int,default=4); a=p.parse_args(argv)
    if a.min_free_gib<1 or a.max_image_gib<1: p.error('positive budgets required')
    if a.mode in ('catalog','list') and (a.candidate or a.all or a.pull or a.new_tranche): p.error('execution options require sweep or compose')
    catalog=build_catalog(bc.ROOT)
    if a.mode=='list':
        for row in catalog['candidates']: print(f"{row['id']:20} {row['family']:18} {row['catalog_state']}")
        print(json.dumps(catalog['summary'],indent=2)); return 0
    if a.mode=='catalog':
        rid,path=report_path(bc.ROOT,'BC01E','catalog.json'); catalog['run_id']=rid; save(path,catalog); print('BC01E CATALOG',path); print(json.dumps(catalog['summary'],indent=2)); return 0 if catalog['unreadable_reports']==0 else 1
    try: plan=choose(catalog,a.candidate,a.all,a.mode=='compose')
    except ValueError: p.error('unknown candidate for this mode')
    if a.new_tranche:
        if a.candidate: p.error('Choose --candidate or --new-tranche')
        plan=[x for x in plan if x['id'] in (g.COMPOSITIONS if a.mode=='compose' else h.TRANCHE)]
    rid,path=report_path(bc.ROOT,'BC01E','sweep.json')
    result={'schema':'mc.backend-completeness.bc01e.sweep.v1','run_id':rid,'mode':a.mode,'plan':plan,'outcomes':[],'status':'INCOMPLETE','production_changes':False,'promotion_authorized':False,'weakness_closure_authorized':False}
    save(path,result); print('BC01E SWEEP',path,flush=True)
    for item in plan:
        if item['decision']!='RUN': continue
        print('BC01E START',item['id'],flush=True)
        obs=run_one(bc.ROOT,item['id'],a.pull,a.min_free_gib,a.max_image_gib,a.mode=='compose'); result['outcomes'].append(obs); save(path,result); print('BC01E',obs['id'],obs['status'],flush=True)
        if obs['stop']: break
    done={x['id'] for x in result['outcomes']}; result['unexecuted']=[x['id'] for x in plan if x['decision']=='RUN' and x['id'] not in done]
    result['not_implemented']=[x['id'] for x in plan if x['decision']=='PROBE_NOT_IMPLEMENTED']
    statuses={x['status'] for x in result['outcomes']}
    result['status']='FAIL' if 'FAIL' in statuses else 'INCOMPLETE' if result['unexecuted'] or result['not_implemented'] or statuses-{'PASS'} else 'PASS'
    save(path,result); print('BC01E',result['status'],path,flush=True); return 0 if result['status']=='PASS' else 1

if __name__=='__main__': raise SystemExit(main())
