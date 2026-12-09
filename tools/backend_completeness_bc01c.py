"""BC01C additive disposable qualification, extended event checks and evidence coverage.
No Coolify writes or production promotion. See pretty_docs/backend-completeness-bc01c.md.
"""
from __future__ import annotations
import argparse, datetime as dt, json, secrets, time, sys, re
from pathlib import Path
from tools import backend_completeness as bc

CATALOG = bc.CATALOG.with_name('backend_completeness_bc01c.json')
SOURCE = Path(__file__).with_name('backend_completeness_bc01c_probe.py')
# Image tags are requested versions, not certification. Image IDs are captured before running.
# tuple: image, port, memory, volume mount, arguments, env, security scope
SPECS = {
 'rabbitmq': ('rabbitmq:4.1-management',15672,'768m','/var/lib/rabbitmq',[],{'RABBITMQ_DEFAULT_USER':'bc','RABBITMQ_DEFAULT_PASS':'{password}'},'authenticated'),
 'mosquitto': ('eclipse-mosquitto:2.0',1883,'128m','/mosquitto/data',[],{},'isolated anonymous MQTT fixture'),
 'qdrant': ('qdrant/qdrant:v1.14.1',6333,'512m','/qdrant/storage',[],{'QDRANT__SERVICE__API_KEY':'{password}'},'authenticated'),
 'meilisearch': ('getmeili/meilisearch:v1.15.2',7700,'512m','/meili_data',[],{'MEILI_MASTER_KEY':'{password}','MEILI_ENV':'production','MEILI_NO_ANALYTICS':'true','MEILI_MAX_INDEXING_MEMORY':'128Mb','MEILI_MAX_INDEXING_THREADS':'1'},'authenticated'),
 'typesense': ('typesense/typesense:28.0',8108,'1024m','/data',['--data-dir=/data','--api-key={password}','--thread-pool-size=4','--num-collections-parallel-load=1','--num-documents-parallel-load=100'],{},'authenticated'),
 'neo4j': ('neo4j:5.26-community',7474,'1200m','/data',[],{'NEO4J_AUTH':'neo4j/{password}','NEO4J_server_memory_heap_initial__size':'128m','NEO4J_server_memory_heap_max__size':'384m','NEO4J_server_memory_pagecache_size':'128m'},'authenticated'),
 'oxigraph': ('ghcr.io/oxigraph/oxigraph:0.4.11',7878,'512m','/data',['serve','--location','/data','--bind','0.0.0.0:7878'],{},'isolated anonymous SPARQL fixture'),
 'clickhouse': ('clickhouse/clickhouse-server:25.3',8123,'2048m','/var/lib/clickhouse',[],{'CLICKHOUSE_USER':'bc','CLICKHOUSE_PASSWORD':'{password}','CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT':'1'},'authenticated'),
 'node-red': ('nodered/node-red:4.0.9',1880,'512m','/data',[],{},'isolated anonymous flow fixture'),
 'prometheus': ('prom/prometheus:v3.4.1',9090,'384m','/prometheus',[],{},'isolated anonymous query fixture'),
 'postgresql': ('postgres:17-alpine',5432,'512m','/var/lib/postgresql/data',[],{'POSTGRES_USER':'bc','POSTGRES_PASSWORD':'{password}','POSTGRES_DB':'bc'},'authenticated'),
 'dask': ('daskdev/dask:latest',8786,'768m','/tmp/bc-data',['dask','scheduler','--host','0.0.0.0','--no-dashboard'],{},'isolated scheduler and independent worker fixture'),
 'openbao': ('openbao/openbao:latest',8200,'384m','/tmp/bc-data',['server','-dev','-dev-no-store-token','-dev-listen-address=0.0.0.0:8200'],{'BAO_DEV_ROOT_TOKEN_ID':'{password}'},'authenticated in-memory dev fixture, no production secrets'),
 'browserless': ('ghcr.io/browserless/chromium:latest',3000,'1536m','/tmp/bc-data',[],{'TOKEN':'{password}','CONCURRENT':'1','TIMEOUT':'20000','DISABLE_AUTO_SET_DOWNLOAD_BEHAVIOR':'true'},'authenticated disposable browser fixture'),
 'seaweedfs': ('chrislusf/seaweedfs:latest',8888,'768m','/data',['server','-dir=/data','-filer','-ip={engine}','-ip.bind=0.0.0.0','-volume.max=1','-master.volumeSizeLimitMB=64'],{},'isolated filer fixture; no S3 or distributed replication claim'),
 'restic': ('restic/restic:0.18.0',0,'256m','/work',[],{},'isolated encrypted repository fixture'),
}
# Bounded, candidate-specific qualification profiles; no changes to production limits.
PID_LIMITS = {'clickhouse': '1024'}
EXTENDED = ('nats','redis','valkey')
# Only checks actually executable in this release; omitted capabilities remain untested.
BASE = ('cold_ready','write','independent_read','restart_ready','restart_read')
EXT = ('cold_ready','append','independent_read','unauthorized_read','pubsub','request_reply','consumer_ack_redelivery','concurrent_producers','abrupt_restart','restart_replay')
BATCHES = {'event':('rabbitmq','mosquitto'), 'knowledge':('qdrant','meilisearch','typesense','neo4j','oxigraph'), 'analytics':('clickhouse',), 'composition':('node-red',), 'observability':('prometheus',), 'incumbent':('postgresql',), 'recovery':('restic',), 'compute':('dask',), 'security':('openbao',), 'sessions':('browserless',), 'artifacts':('seaweedfs',)}

def catalog(): return json.loads(CATALOG.read_text(encoding='utf-8'))

def safe_reason(e):
    s=str(e)
    # The base runner already sanitizes its errors. Do not accept arbitrary exception text.
    if s.startswith('docker ') and s.split()[-1].isdigit() and len(s.split())==4: return s
    if s.startswith('IMAGE_NOT_LOCAL'): return 'IMAGE_NOT_LOCAL'
    if s=='IMAGE_RESOLUTION_FAILED': return s
    if s.startswith('PROBE_') and s in {'PROBE_AUTH_REJECTED','PROBE_TIMEOUT','PROBE_CONNECTION_REFUSED','PROBE_DNS_ERROR','PROBE_TRUNCATED_PROTOCOL','PROBE_ASSERTION_FAILED','PROBE_PROTOCOL_ERROR','PROBE_INVALID_JSON','PROBE_OTHER_ERROR'}: return s
    if re.fullmatch(r'PROBE_HTTP_STATUS_[1-5][0-9][0-9]',s): return s
    return type(e).__name__

def startup_diagnostics(engine):
    """Report only allowlisted state and log classifications, never raw logs or config."""
    result={}
    try:
        state=json.loads(bc.docker(['inspect','--format','{{json .State}}',engine]))
        if not isinstance(state,dict): raise ValueError()
        status=state.get('Status')
        if status in ('created','running','paused','restarting','removing','exited','dead'): result['state']=status
        if type(state.get('ExitCode')) is int: result['exit_code']=state['ExitCode']
        if type(state.get('OOMKilled')) is bool: result['oom_killed']=state['OOMKilled']
        # Container create/start failures may never reach the service log.
        error=state.get('Error')
        if isinstance(error,str) and error:
            signals=bc.probe_failure_details('',error,0)['signals']
            if signals: result['state_error_signals']=signals
    except (bc.Blocked,bc.Failed,ValueError,TypeError): result['state_unavailable']=True
    try:
        logs=bc.docker(['logs','--tail','80',engine],include_stderr=True).lower()
        patterns={
            'THREAD_RESOURCE_LIMIT':r'cannot create thread|failed to create thread|couldn.t get [0-9]+ threads|pthread_create|resource temporarily unavailable|can.t create thread|cannot schedule a task',
            'MEMORY_LIMIT':r'out of memory|memory limit exceeded|std::bad_alloc|cannot allocate memory',
            'PERMISSION_DENIED':r'permission denied|operation not permitted',
            'INVALID_CONFIG':r'unknown option|unrecognized option|invalid configuration|unknown setting',
            'BROWSER_LAUNCH_FAILURE':r'failed to launch|browser process.*(?:failed|closed)|no usable sandbox',
            'DISK_SPACE':r'no space left on device',
            'SESSION_KEYS_MATCH':r'encryption key and refresh token encryption cannot match',
            'DEPENDENCY_RESOLUTION':r'resolutionimpossible|no matching distribution found|unable to locate package',
            'DEPENDENCY_IMPORT':r'no module named|cannot import name|cannot open shared object file',
            'READ_ONLY_FILESYSTEM':r'read-only file system',
            'SERVICE_PORT_IN_USE':r'address already in use',
            'DATABASE_UNAVAILABLE':r'database.*(?:connection refused|not ready)|failed to connect to database',
        }
        result['log_signals']=[name for name,pattern in patterns.items() if re.search(pattern,logs)]
    except (bc.Blocked,bc.Failed): result['logs_unavailable']=True
    return result

def run_candidate(name,pull,publish,extended=False):
    if extended:
        tag=bc.CANDIDATES[name]; memory='512m'; mount='/data'; args=[]; env={}; scope='authenticated'
        checks=list(EXT)
        if name in ('redis','valkey'): checks.insert(checks.index('concurrent_producers'),'atomic_state_transition')
    else:
        tag,port,memory,mount,args,env,scope=SPECS[name]
        checks=list(BASE)
        if scope=='authenticated': checks.insert(3,'unauthorized_read')
        if name=='prometheus': checks=['cold_ready','query_evaluation','independent_read']
        if name=='dask': checks=['cold_ready','remote_task','independent_task']
        if name=='openbao': checks=['cold_ready','write','independent_read','unauthorized_read','scoped_token_revocation']
        if name=='browserless': checks=['cold_ready','browser_execution','independent_execution','unauthorized_read']
        if name=='restic': checks=['backup','restore_independent','wrong_password_denied']
    checks.append('cleanup')
    result={'candidate':name,'status':'INCOMPLETE','checks':{c:{'status':'NOT_RUN'} for c in checks},'scope':'disposable single-node isolated Docker; '+scope,'promotion_authorized':False,'weakness_closure_authorized':False,'managed_bakein':'NOT_RUN','qualification_revision':'BC01C1'}
    prefix='mc-bc01c-'+secrets.token_hex(8); engine=prefix+'-engine'; net=prefix+'-net'; vol=prefix+'-data'
    label='mc.bc01c='+prefix; password=secrets.token_hex(24); nonce=secrets.token_hex(12)
    active=None; touched=False
    def mark(c,status,**kw): result['checks'][c]={'status':status,**kw}; publish(result)
    def call(action):
        common=['run','--rm','-i','--name',prefix+'-probe','--label',label,'--network',net,'--pull','never','--memory','256m','--cpus','1','--pids-limit','96','--security-opt','no-new-privileges']
        if name=='dask':
            code='from distributed import Client; import sys, operator; c=Client(sys.argv[1], timeout="10s",set_as_default=False); c.wait_for_workers(1,timeout=10); assert len(c.scheduler_info()["workers"]) == 1; assert c.submit(operator.mul,6,7,pure=False).result(timeout=10)==42; c.close(); print("BC01_PROBE_PASS")'
            out=bc.docker(common+['--entrypoint','python',image,'-c',code,'tcp://'+engine+':8786'],timeout=40)
            if out!='BC01_PROBE_PASS': raise bc.Failed('PROBE_ASSERTION_FAILED')
            return
        if name=='postgresql':
            sql={'ready':'SELECT 1','write':f"CREATE TABLE bc_fixture (v text PRIMARY KEY); INSERT INTO bc_fixture VALUES ('{nonce}')",'read':'SELECT v FROM bc_fixture','deny':'SELECT v FROM bc_fixture'}[action]
            # Secrets for the disposable client only; no production credential access.
            out=bc.docker(common+['-e','PGPASSWORD='+('wrong'+password if action=='deny' else password),image,'psql','-h',engine,'-U','bc','-d','bc','-At','-v','ON_ERROR_STOP=1','-c',sql],timeout=30) if action!='deny' else None
            if action=='deny':
                # psql exit 2 includes network failures; verify explicit auth failure in an isolated client via shell.
                out=bc.docker(common+['-e','PGPASSWORD=wrong'+password,image,'sh','-ec','if psql -h "$1" -U bc -d bc -At -c "SELECT v FROM bc_fixture" >/tmp/out 2>/tmp/err; then exit 1; fi; grep -q "password authentication failed" /tmp/err && echo BC01_PROBE_PASS','sh',engine],timeout=30)
                if out!='BC01_PROBE_PASS': raise bc.Failed('PROBE_ASSERTION_FAILED')
            elif action=='ready' and out!='1' or action=='read' and out!=nonce: raise bc.Failed('PROBE_ASSERTION_FAILED')
            return
        if name=='restic':
            scripts={'backup':'mkdir -p /work/source; printf %s "$1" >/work/source/fixture; restic init >/dev/null; restic backup /work/source >/dev/null; rm /work/source/fixture; echo BC01_PROBE_PASS', 'read':'restic restore latest --target /work/restore >/dev/null; test "$(cat /work/restore/work/source/fixture)" = "$1"; echo BC01_PROBE_PASS','deny':'if restic snapshots >/tmp/out 2>/tmp/err; then exit 1; fi; grep -Eqi "wrong password|no key found" /tmp/err; echo BC01_PROBE_PASS'}
            out=bc.docker(common+['-v',vol+':/work','-e','RESTIC_REPOSITORY=/work/repo','-e','RESTIC_PASSWORD='+('wrong'+password if action=='deny' else password),'--entrypoint','/bin/sh',image,'-ec',scripts[action],'sh',nonce],timeout=90)
        else:
            out=bc.docker(common+[probe_id,'python','-c',source,name,engine,action,nonce],timeout=45,stdin=password+'\n')
        if out!='BC01_PROBE_PASS': raise bc.Failed('PROBE_ASSERTION_FAILED')
    def ready():
        deadline=time.monotonic()+100
        while True:
            try: call('ready'); return
            except bc.Failed as e:
                if time.monotonic()>=deadline: raise bc.Failed(safe_reason(e)) from None
                time.sleep(2)
    def step(c,fn):
        nonlocal active
        active=c; start=time.monotonic()
        try: fn(); mark(c,'PASS',elapsed_s=round(time.monotonic()-start,3))
        except (bc.Blocked,bc.Failed) as e: mark(c,'BLOCKED' if isinstance(e,bc.Blocked) else 'FAIL',reason=safe_reason(e)); return False
        return True
    def restart(abrupt=False):
        if abrupt:
            bc.docker(['kill','--signal','KILL',engine]); bc.docker(['start',engine])
        else: bc.docker(['restart','--time','10',engine],timeout=45)
        ready()
    try:
        try:
            image=bc.image_id(tag,pull); probe_id=bc.image_id(bc.PROBE_IMAGE,pull) if name not in ('postgresql','restic','dask') else image
        except bc.Failed:
            raise bc.Blocked('IMAGE_RESOLUTION_FAILED') from None
        result['images']={'engine_tag':tag,'engine_id':image,'probe_id':probe_id}
        # Include local image footprint (not total shared Docker disk consumption).
        try: result['image_bytes']=int(bc.docker(['image','inspect','--format','{{.Size}}',image]))
        except (ValueError,bc.Blocked,bc.Failed): pass
        source=bc.PROBE.read_text(encoding='utf-8').split("if __name__ == '__main__':")[0]+ '\n'+ SOURCE.read_text(encoding='utf-8')
        touched=True
        bc.docker(['network','create','--internal','--label',label,net]); bc.docker(['volume','create','--label',label,vol])
        if name=='restic':
            if step('backup',lambda:call('backup')):
                step('restore_independent',lambda:call('read')); step('wrong_password_denied',lambda:call('deny'))
        else:
            cmd=['run','-d','--name',engine,'--hostname',engine,'--network',net,'--pull','never','--label',label,'--memory',memory,'--cpus','1','--pids-limit',PID_LIMITS.get(name,'256'),'--security-opt','no-new-privileges','-v',vol+':'+mount]
            if extended: args=['-js','-sd','/data','--user','bc','--pass',password] if name=='nats' else ['--appendonly','yes','--appendfsync','always','--requirepass',password]
            for k,v in env.items(): cmd+=['-e',k+'='+v.replace('{password}',password)]
            if name=='mosquitto':
                cmd+=['--entrypoint','/bin/sh']; args=['-ec',"printf 'listener 1883 0.0.0.0\nallow_anonymous true\npersistence true\npersistence_location /mosquitto/data/\n' >/tmp/bc.conf; exec mosquitto -c /tmp/bc.conf"]
            if name=='browserless': cmd+=['--shm-size','512m']
            result['resource_limits']={'memory':memory,'cpus':1,'pids':int(PID_LIMITS.get(name,'256'))}
            if name=='browserless': result['resource_limits']['shm']='512m'
            active='cold_ready'; bc.docker(cmd+[image]+[a.replace('{password}',password).replace('{engine}',engine) for a in args],timeout=45)
            if name=='dask':
                bc.docker(['run','-d','--name',prefix+'-worker','--network',net,'--pull','never','--label',label,'--memory','768m','--cpus','1','--pids-limit','128','--security-opt','no-new-privileges',image,'dask','worker','tcp://'+engine+':8786','--nworkers','1','--nthreads','1','--memory-limit','512MiB','--no-dashboard'],timeout=45)
            if step('cold_ready',ready):
                if extended:
                    if step('append',lambda:call('append')):
                        step('independent_read',lambda:call('read')); step('unauthorized_read',lambda:call('deny'))
                        for c in ('pubsub','request_reply','consumer_ack_redelivery','atomic_state_transition','concurrent_producers'):
                            if c in checks: step(c,lambda c=c:call(c))
                        if step('abrupt_restart',lambda:restart(True)): step('restart_replay',lambda:call('read'))
                elif name=='dask':
                    step('remote_task',lambda:call('write')); step('independent_task',lambda:call('read'))
                elif name=='browserless':
                    step('browser_execution',lambda:call('write')); step('independent_execution',lambda:call('read')); step('unauthorized_read',lambda:call('deny'))
                elif name=='openbao':
                    if step('write',lambda:call('write')): step('independent_read',lambda:call('read'))
                    step('unauthorized_read',lambda:call('deny')); step('scoped_token_revocation',lambda:call('revoke'))
                elif name=='prometheus':
                    step('query_evaluation',lambda:call('write')); step('independent_read',lambda:call('read'))
                else:
                    if step('write',lambda:call('write')):
                        step('independent_read',lambda:call('read'))
                        if 'unauthorized_read' in checks: step('unauthorized_read',lambda:call('deny'))
                        if step('restart_ready',restart): step('restart_read',lambda:call('read'))
    except (bc.Blocked,bc.Failed) as e:
        result['blocker']=safe_reason(e)
        if active and result['checks'][active]['status']=='NOT_RUN': mark(active,'BLOCKED' if isinstance(e,bc.Blocked) else 'FAIL',reason=safe_reason(e))
    except Exception as e:
        result['blocker']=type(e).__name__
        if active and result['checks'][active]['status']=='NOT_RUN': mark(active,'BLOCKED',reason=type(e).__name__)
    finally:
        if touched:
            if name in ('typesense','clickhouse','browserless') and any(v['status'] in ('FAIL','BLOCKED') for v in result['checks'].values()):
                try: result['diagnostics']=startup_diagnostics(engine)
                except Exception: result['diagnostics']={'collection_failed':True} # diagnostics must not block cleanup
            remaining=[]
            for kind in ('container','volume','network'):
                query=(['ps','-aq'] if kind=='container' else [kind,'ls','-q'])+['--filter','label='+label]
                try:
                    for ident in bc.docker(query).splitlines():
                        try: bc.docker(['rm','-f','-v',ident] if kind=='container' else [kind,'rm',ident])
                        except (bc.Failed,bc.Blocked): pass
                    if bc.docker(query).splitlines(): remaining.append(kind)
                except (bc.Failed,bc.Blocked): remaining.append(kind)
            mark('cleanup','FAIL' if remaining else 'PASS',remaining=remaining)
        statuses=[c['status'] for c in result['checks'].values()]; total=len(statuses)
        result['status']='PASS' if all(s=='PASS' for s in statuses) else 'FAIL' if 'FAIL' in statuses else 'BLOCKED'
        result['score']={'passed':statuses.count('PASS'),'total':total,'lower':round(100*statuses.count('PASS')/total,2),'upper':round(100*(total-statuses.count('FAIL'))/total,2)}
        publish(result)
    return result

def coverage(root):
    """Aggregate local evidence without promoting candidates or closing weaknesses."""
    data=catalog(); reports=[]; errors=0; entries={}; runs={}
    base=root/'runtime'/'reports'/'backend-discovery'
    for p in sorted(list((base/'BC01').glob('*/report.json'))+list((base/'BC01C').glob('*/report.json'))):
        try: r=json.loads(p.read_text(encoding='utf-8')); assert r['schema'] in ('mc.backend-completeness.bc01.v1','mc.backend-completeness.bc01c.v1')
        except (OSError,ValueError,KeyError,AssertionError): errors+=1; continue
        reports.append(str(p.relative_to(root))); rid=r['run_id'];
        for inc in r.get('incumbents',[]):
            for item in inc.get('finalists',[]): entries[(inc['target'],item['uuid'])]={'target':inc['target'],'name':item['name'],'kind':item['kind'],'admission':'INCUMBENT_FINALIST','last_seen':rid}
        for name,c in r.get('candidates',{}).items():
            runs.setdefault(name,[]).append({'run_id':rid,'mode':r['mode'],'status':c['status'],'checks':{k:v['status'] for k,v in c['checks'].items()},'images':c.get('images',{}),'scope':c.get('scope')})
    rows=[]
    for c in data['candidates']:
        hist=runs.get(c['id'],[]); hist.sort(key=lambda x:x['run_id'])
        rows.append({**c,'observations':hist,'local_pass_observed':any(h['status']=='PASS' for h in hist),'latest_observation':hist[-1] if hist else None,'managed_certification':'NOT_RUN'})
    return {'schema':'mc.backend-completeness.coverage.v1','source_reports':reports,'unreadable_reports':errors,'incumbent_entries':list(entries.values()),'candidates':rows,'weaknesses':[{'id':w['id'],'candidate_ids':[c['id'] for c in rows if w['id'] in c['weakness_relevance']], 'potential_candidate_ids_with_any_local_pass':[c['id'] for c in rows if w['id'] in c['weakness_relevance'] and c['local_pass_observed']], 'closure':'NOT_AUTHORIZED'} for w in json.loads(bc.CATALOG.read_text())['weaknesses']], 'production_changes':False,'promotion_authorized':False}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('mode',choices=('qualify','extended','coverage','candidates','qualification-bakein')); p.add_argument('--candidate',choices=tuple(SPECS)+EXTENDED,action='append'); p.add_argument('--batch',choices=tuple(BATCHES)); p.add_argument('--pull',action='store_true'); args=p.parse_args(argv)
    if args.mode=='candidates': print(json.dumps(catalog(),indent=2)); return 0
    if args.mode=='coverage':
        result=coverage(bc.ROOT); name='coverage.json'
    else:
        extended=args.mode=='extended' or (args.mode=='qualification-bakein' and args.candidate and all(x in EXTENDED for x in args.candidate))
        if args.candidate and args.batch: p.error('Choose --candidate or --batch')
        if extended and args.batch: p.error('Extended accepts only --candidate')
        names=list(dict.fromkeys(args.candidate or (EXTENDED if extended else BATCHES[args.batch or 'event'])))
        if any(n not in (EXTENDED if extended else SPECS) for n in names): p.error('Candidate does not belong to selected mode')
        result={'schema':'mc.backend-completeness.bc01c.v1','mode':args.mode,'status':'INCOMPLETE','candidates':{},'production_changes':False,'promotion_authorized':False,'weakness_closure_authorized':False}; name='report.json'
    rid=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+secrets.token_hex(5); result['run_id']=rid
    path=bc.ROOT/'runtime'/'reports'/'backend-discovery'/'BC01C'/rid/name; path.parent.mkdir(parents=True,exist_ok=False)
    def save():
        tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(result,indent=2),encoding='utf-8'); tmp.replace(path)
    save(); print('BC01C REPORT',path,flush=True)
    if args.mode=='coverage':
        print('BC01C COVERAGE',len(result['incumbent_entries']),'incumbents;',len(result['candidates']),'candidates;',sum(x['local_pass_observed'] for x in result['candidates']),'with local PASS evidence',flush=True); return 0
    for n in names:
        print('BC01C START',n,flush=True)
        def publish(r): result['candidates'][n]=r; save()
        r=run_candidate(n,args.pull,publish,extended); print('BC01C',n,r['status'],r['score'],flush=True)
        if r['checks']['cleanup']['status']=='FAIL': break # do not accumulate leaked fixtures
    statuses=[x['status'] for x in result['candidates'].values()]; result['status']='FAIL' if 'FAIL' in statuses else 'PASS' if len(statuses)==len(names) and all(s=='PASS' for s in statuses) else 'BLOCKED'
    result['not_run_candidates']=[n for n in names if n not in result['candidates']]; save(); print('BC01C',result['status'],path,flush=True); return 0 if result['status']=='PASS' else 1

if __name__=='__main__': raise SystemExit(main())
