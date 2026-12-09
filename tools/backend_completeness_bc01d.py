"""BC01D: second local qualification tranche and executable compositions.
All resources are disposable. No Coolify writes or authority promotion.
"""
from __future__ import annotations
import argparse, datetime as dt, hashlib, json, secrets, shutil, time
from pathlib import Path
from tools import backend_completeness as bc
from tools import backend_completeness_bc01c as c
from tools import backend_completeness_bc01f as f
from tools import backend_completeness_bc01g as g
from tools import backend_completeness_bc01h as h

FIX = Path(__file__).with_name('backend_completeness_bc01d_fixtures')
GIB = 1024**3
# These are requested images; resolved immutable IDs are reported.
IMAGES = {'python':bc.PROBE_IMAGE,'postgres':'postgres:17-alpine','redis':bc.CANDIDATES['redis'], 'valkey':bc.CANDIDATES['valkey'], 'nats':bc.CANDIDATES['nats'], 'node-red':c.SPECS['node-red'][0], 'seaweedfs':c.SPECS['seaweedfs'][0], 'clickhouse':c.SPECS['clickhouse'][0], 'dask':c.SPECS['dask'][0], 'restate':'docker.restate.dev/restatedev/restate:1.4.2','temporal':'temporalio/auto-setup:1.27.2','dapr':'daprio/daprd:1.15.8','zenoh':'eclipse/zenoh:1.4.0','ray':'rayproject/ray:2.46.0-py310-cpu','node':'node:22-alpine','litellm':'ghcr.io/berriai/litellm:v1.72.6-stable'}
# Only explicitly approved dependency acquisition builds these small SDK fixtures.
SDK = {'restate':('python','RUN pip install --no-cache-dir restate-sdk==0.14.1 hypercorn==0.17.3'), 'temporal':('python','RUN pip install --no-cache-dir temporalio==1.11.1'), 'zenoh':('python','RUN pip install --no-cache-dir eclipse-zenoh==1.4.0'), 'duckdb':('python','RUN pip install --no-cache-dir duckdb==1.3.2'), 'yjs':('node','WORKDIR /app\nRUN npm install --no-audit --no-fund --save-exact yjs@13.6.27')}
CASES = {
 'restate':('durable',('service_registration','stateful_invocation','independent_read','restart_state')),
 'temporal':('durable',('workflow_start','worker_interruption','workflow_resume','independent_result')),
 'dapr':('composition',('redis_state','independent_read','valkey_substitution','independent_substitute_read')),
 'zenoh':('event',('router_query','independent_query')),
 'ray':('compute',('remote_task','named_actor','independent_actor')),
 'duckdb':('analytics',('artifact_query','independent_reopen')),
 'yjs':('collaboration',('divergent_updates','merge_ab','merge_ba')),
 'litellm':('intelligence',('route_fixture','independent_route','unauthorized_denied')),
}
COMPOSITIONS = {'comp01':('event_to_flow_to_sql',('event_publish','flow_transform','sql_commit','independent_recovery')), 'comp02':('compute_to_artifact_to_analytics',('remote_compute','artifact_write','independent_analytics','restart_artifact_read'))}
DEFERRED = {'windmill':'multi-service execution fixture','supabase':'multi-service auth/storage/realtime fixture','steel':'session lifecycle and browser protocol fixture','searxng':'deterministic upstream search fixture','langfuse':'multi-service trace ingestion fixture','garage':'authenticated S3 and layout fixture','nakama':'authoritative match runtime fixture','home-assistant':'onboarding and simulated device fixture'}

class Lab:
    def __init__(self, result, pull, min_free, max_images):
        self.r=result; self.pull=pull; self.min_free=min_free*GIB; self.max_images=max_images*GIB
        self.prefix='mc-bc01d-'+secrets.token_hex(8); self.label='mc.bc01d='+self.prefix
        self.net=self.prefix+'-net'; self.pw=secrets.token_hex(24); self.nonce=secrets.token_hex(12)
        self.ids={}; self.sizes={}; self.started=[]; self.touched=False; self.probe_failure=None
    def disk(self):
        free=shutil.disk_usage(bc.ROOT).free
        self.r['host_free_bytes']=free
        if free<self.min_free: raise bc.Blocked('HOST_DISK_RESERVE')
    def docker_disk(self):
        # Measure the daemon-side filesystem using the already qualified cached probe.
        # This is a free-space guard, not a reservation or a hard download quota.
        ident=bc.image_id(bc.PROBE_IMAGE,False)
        out=bc.docker(['run','--rm','--network','none','--label',self.label,'--pull','never','--memory','64m','--cpus','1','--pids-limit','32','--security-opt','no-new-privileges','--entrypoint','python',ident,'-c','import shutil; print(shutil.disk_usage("/").free)'],timeout=30)
        free=int(out); self.r['docker_free_bytes']=free
        if free<self.min_free: raise bc.Blocked('DOCKER_DISK_RESERVE')
    def image(self,key):
        if key in self.ids: return self.ids[key]
        self.disk(); self.docker_disk(); tag=IMAGES[key]
        try:
            try: ident=bc.image_id(tag,False)
            except bc.Blocked:
                if not self.pull: raise
                ident=bc.image_id(tag,True)
        except bc.Failed: raise bc.Blocked("IMAGE_RESOLUTION_FAILED") from None
        self.account(key,tag,ident); return ident
    def account(self,key,tag,ident):
        size=int(bc.docker(['image','inspect','--format','{{.Size}}',ident])); self.ids[key]=ident; self.sizes[ident]=size
        self.r['images'][key]={'tag':tag,'id':ident,'bytes':size}
        self.r['distinct_image_bytes']=sum(self.sizes.values()); self.disk(); self.docker_disk()
        if sum(self.sizes.values())>self.max_images: raise bc.Blocked('IMAGE_FOOTPRINT_BUDGET')
    def sdk(self,key):
        name='sdk-'+key
        if name in self.ids: return self.ids[name]
        base,install=SDK[key]; base_id=self.image(base)
        # Tag includes base image identity and exact requested direct dependencies.
        token=hashlib.sha256((base_id+install).encode()).hexdigest()[:16]; tag='mc-bc01d-sdk-'+key+':'+token
        try: ident=bc.image_id(tag,False)
        except bc.Blocked:
            if not self.pull: raise bc.Blocked('SDK_FIXTURE_NOT_LOCAL') from None
            self.disk(); self.docker_disk()
            details={}
            try: bc.docker(['build','--tag',tag,'-'],stdin='FROM '+IMAGES[base]+'\n'+install+'\n',timeout=600,failure_details=details)
            except (bc.Failed,bc.Blocked):
                self.probe_failure={'operation':'sdk_build','sdk':key,**details}
                # Preserve reserve and timeout classifications; do not conceal blocking failures.
                raise bc.Blocked('SDK_FIXTURE_BUILD_FAILED') from None
            ident=bc.image_id(tag,False)
        self.account(name,tag,ident); return ident
    def start(self):
        self.disk(); self.touched=True; self.docker_disk(); bc.docker(['network','create','--internal','--label',self.label,self.net])
    def volume(self,suffix):
        name=self.prefix+'-'+suffix; bc.docker(['volume','create','--label',self.label,name]); return name
    def common(self,mem='512m',pids='256'):
        return ['--network',self.net,'--label',self.label,'--pull','never','--memory',mem,'--cpus','1','--pids-limit',pids,'--security-opt','no-new-privileges']
    def service(self,name,image,args=(),env=None,mounts=(),mem='512m',pids='256',extra=(),entry=None):
        cmd=['run','-d','--name',self.prefix+'-'+name,'--network-alias',name,'--hostname',name]+self.common(mem,pids)+list(extra)
        for k,v in (env or {}).items(): cmd+=['-e',k+'='+v]
        for v in mounts: cmd+=['-v',v]
        if entry: cmd+=['--entrypoint',entry]
        self.started.append(self.prefix+'-'+name)
        details={}
        try: bc.docker(cmd+[image]+list(args),timeout=60,failure_details=details)
        except (bc.Blocked,bc.Failed):
            self.probe_failure={'operation':'service_start','service':name,**details}
            raise
    def run(self,image,args,entry=None,env=None,mounts=(),mem='512m',pids='256',stdin=None,timeout=75):
        cmd=['run','--rm','-i','--name',self.prefix+'-probe']+self.common(mem,pids)
        for k,v in (env or {}).items(): cmd+=['-e',k+'='+v]
        for v in mounts: cmd+=['-v',v]
        if entry: cmd+=['--entrypoint',entry]
        details={}
        self.probe_failure=None
        try:
            return bc.docker(cmd+[image]+list(args),stdin=stdin,timeout=timeout,failure_details=details)
        except (bc.Blocked,bc.Failed):
            self.probe_failure=details or {'diagnostics_unavailable':True}
            raise
    def py(self,code,args=(),image=None,mounts=(),mem='512m',timeout=75):
        return self.run(image or self.image('python'),['-c',code,*args],entry='python',mounts=mounts,mem=mem,timeout=timeout)
    def check(self,code,args=(),**kw):
        if self.py(code,args,**kw).splitlines()[-1:]!=['BC01D_PASS']: raise bc.Failed('PROBE_ASSERTION_FAILED')
    def script(self,name): return (FIX/name).read_text(encoding='utf-8')
    def config(self,vol,filename,content):
        self.py('import sys,pathlib; pathlib.Path("/fixture",sys.argv[1]).write_text(sys.argv[2])',[filename,content],mounts=[vol+':/fixture'])
    def wait(self,fn,seconds=120):
        deadline=time.monotonic()+seconds
        while True:
            try: fn(); return
            except bc.Failed:
                if time.monotonic()>=deadline: raise
                time.sleep(2)
    def restart(self,name,abrupt=False):
        target=self.prefix+'-'+name
        if abrupt: bc.docker(['kill','--signal','KILL',target]); bc.docker(['start',target])
        else: bc.docker(['restart','--time','10',target],timeout=45)
    def remove(self,name): bc.docker(['rm','-f','-v',self.prefix+'-'+name])
    def cleanup(self):
        remaining=[]
        for kind in ('container','volume','network'):
            query=(['ps','-aq'] if kind=='container' else [kind,'ls','-q'])+['--filter','label='+self.label]
            try:
                for ident in bc.docker(query).splitlines():
                    try: bc.docker(['rm','-f','-v',ident] if kind=='container' else [kind,'rm',ident])
                    except (bc.Blocked,bc.Failed): pass
                if bc.docker(query).splitlines(): remaining.append(kind)
            except (bc.Blocked,bc.Failed): remaining.append(kind)
        return remaining

HTTP = '''import json,urllib.request,urllib.error,sys,time
def req(host,port,path,method="GET",data=None,headers=None,expected=(200,)):
 h=dict(headers or {}); body=None
 if data is not None:
  body=json.dumps(data).encode(); h.setdefault("Content-Type","application/json")
 try:
  with urllib.request.urlopen(urllib.request.Request(f"http://{host}:{port}{path}",data=body,headers=h,method=method),timeout=15) as r: status=r.status; raw=r.read()
 except urllib.error.HTTPError as e: status=e.code; raw=e.read()
 assert status in expected,(status,expected)
 return json.loads(raw) if raw else None
'''

def restate(l,step):
    engine=l.image('restate'); sdk=l.sdk('restate'); v=l.volume('restate'); code=l.script('restate_service.py'); conf=l.volume('app'); l.config(conf,'app.py',code)
    l.service('restate',engine,mounts=[v+':/restate-data'],mem='1024m',pids='512')
    l.service('app',sdk,['-m','hypercorn','app:app','--bind','0.0.0.0:9080'],mounts=[conf+':/fixture:ro'],extra=['--workdir','/fixture'],entry='python')
    step('service_registration',lambda:l.wait(lambda:l.check(HTTP+'''r=req('restate',9070,'/deployments','POST',{'uri':'http://app:9080'},expected=(200,201)); assert r; print('BC01D_PASS')''')))
    def invoke(action,value): l.check(HTTP+'''action,value=sys.argv[1:]; r=req('restate',8080,'/Counter/key/'+action,'POST',int(value) if action=='add' else None); assert r==int(value); print('BC01D_PASS')''',[action,str(value)])
    step('stateful_invocation',lambda:invoke('add',7)); step('independent_read',lambda:invoke('read',7))
    def again(): l.restart('restate',True); l.wait(lambda:invoke('read',7))
    step('restart_state',again)

def temporal(l,step):
    pg=l.image('postgres'); eng=l.image('temporal'); sdk=l.sdk('temporal'); v=l.volume('pg'); app=l.volume('app'); l.config(app,'fixture.py',l.script('temporal_fixture.py'))
    l.service('pg',pg,env={'POSTGRES_USER':'bc','POSTGRES_PASSWORD':l.pw},mounts=[v+':/var/lib/postgresql/data'])
    l.wait(lambda:l.run(pg,['-h','pg','-U','bc','-d','postgres','-Atc','SELECT 1'],entry='psql',env={'PGPASSWORD':l.pw}))
    l.service('temporal',eng,env={'DB':'postgres12','DB_PORT':'5432','POSTGRES_USER':'bc','POSTGRES_PWD':l.pw,'POSTGRES_SEEDS':'pg'},mem='1536m',pids='512')
    def client(action): l.check(l.script('temporal_fixture.py'),[action,l.nonce],image=sdk,timeout=60)
    def worker(): l.service('worker',sdk,['/fixture/fixture.py','worker',l.nonce],entry='python',mounts=[app+':/fixture:ro'])
    l.wait(lambda:client('ready'),180); worker()
    step('workflow_start',lambda:l.wait(lambda:client('start')))
    def interrupt(): l.remove('worker'); client('signal')
    step('worker_interruption',interrupt)
    def resume(): worker(); client('result')
    step('workflow_resume',resume); step('independent_result',lambda:client('result'))

def dapr(l,step):
    eng=l.image('dapr'); r=l.image('redis'); v=l.image('valkey'); conf=l.volume('components')
    for name,img in [('redis',r),('valkey',v)]: l.service(name,img,['--requirepass',l.pw,'--appendonly','yes'],mounts=[l.volume(name)+':/data'])
    def sidecar(host):
        l.config(conf,'state.yaml',f'apiVersion: dapr.io/v1alpha1\nkind: Component\nmetadata:\n  name: state\nspec:\n  type: state.redis\n  version: v1\n  metadata:\n  - name: redisHost\n    value: {host}:6379\n  - name: redisPassword\n    value: {l.pw}\n')
        l.service('dapr',eng,['--app-id','bc','--dapr-http-port','3500','--resources-path','/components','--dapr-listen-addresses','0.0.0.0'],mounts=[conf+':/components:ro'],env={'DAPR_API_TOKEN':l.pw},entry='./daprd')
    def op(action): l.check(HTTP+'''action,pw,nonce=sys.argv[1:]; h={'dapr-api-token':pw}; path='/v1.0/state/state';
if action=='write': req('dapr',3500,path,'POST',[{'key':'key','value':{'v':nonce}}],h,(204,))
else: assert req('dapr',3500,path+'/key',headers=h)=={'v':nonce}
print('BC01D_PASS')''',[action,l.pw,l.nonce])
    def first(): sidecar('redis'); l.wait(lambda:op('write'))
    step('redis_state',first); step('independent_read',lambda:op('read'))
    def substitute(): l.remove('dapr'); sidecar('valkey'); l.wait(lambda:op('write'))
    step('valkey_substitution',substitute); step('independent_substitute_read',lambda:op('read'))

def zenoh(l,step):
    eng=l.image('zenoh'); sdk=l.sdk('zenoh'); l.service('router',eng,['--listen','tcp/0.0.0.0:7447'])
    code=l.script('zenoh_fixture.py'); l.service('queryable',sdk,['-c',code,'serve',l.nonce],entry='python')
    step('router_query',lambda:l.wait(lambda:l.check(code,['query',l.nonce],image=sdk))); step('independent_query',lambda:l.check(code,['query',l.nonce],image=sdk))

def ray(l,step):
    img=l.image('ray')
    # Ray 2.46 derives RPC thread counts from host hardware concurrency, not logical Ray CPUs.
    thread_env={'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1','RAY_num_server_call_thread':'2'}
    l.r['ray_profile']={'connection':'ray-client','client_port':10001,'head_memory':'2048m','head_pids':1024,'client_memory':'1024m','client_pids':512,'worker_ports':[11000,11031],'rpc_threads':2,'actor_deadline_s':60,'client_deadline_s':150}
    l.service('head',img,['start','--head','--port=6379','--ray-client-server-port=10001','--min-worker-port=11000','--max-worker-port=11031','--num-cpus=1','--object-store-memory=100000000','--include-dashboard=false','--block'],entry='ray',mem='2048m',pids='1024',extra=['--shm-size','256m'],env=thread_env)
    code=l.script('ray_fixture.py')
    def op(action):
        out=l.run(img,['-c',code,action,l.nonce],entry='python',env=thread_env,mem='1024m',pids='512',timeout=150)
        if out.splitlines()[-1:]!=['BC01D_PASS']: raise bc.Failed('PROBE_ASSERTION_FAILED')
    def task():
        l.wait(lambda:l.check("import socket; socket.create_connection(('head',10001),3).close(); print('BC01D_PASS')"),120)
        l.wait(lambda:op('task'),180)
    step('remote_task',task); step('named_actor',lambda:op('create')); step('independent_actor',lambda:op('read'))

def duckdb(l,step):
    img=l.sdk('duckdb'); vol=l.volume('artifacts'); code=l.script('duckdb_fixture.py')
    step('artifact_query',lambda:l.check(code,['write',l.nonce],image=img,mounts=[vol+':/data'])); step('independent_reopen',lambda:l.check(code,['read',l.nonce],image=img,mounts=[vol+':/data']))

def yjs(l,step):
    img=l.sdk('yjs'); vol=l.volume('updates'); code=l.script('yjs_fixture.cjs')
    def op(action):
        out=l.run(img,['-e',code,action,l.nonce],entry='node',mounts=[vol+':/data'])
        if out.splitlines()[-1:]!=['BC01D_PASS']: raise bc.Failed('PROBE_ASSERTION_FAILED')
    for key,action in [('divergent_updates','write'),('merge_ab','ab'),('merge_ba','ba')]: step(key,lambda a=action:op(a))

def litellm(l,step):
    eng=l.image('litellm'); py=l.image('python'); cfg=l.volume('config')
    l.config(cfg,'config.yaml',f'model_list:\n  - model_name: bc-fixture\n    litellm_params:\n      model: openai/fixture\n      api_base: http://upstream:8000/v1\n      api_key: fixture-only\ngeneral_settings:\n  master_key: sk-{l.pw}\n')
    l.service('upstream',py,['-c',l.script('openai_fixture.py'),l.nonce],entry='python')
    l.service('gateway',eng,['--config','/fixture/config.yaml','--port','4000'],mounts=[cfg+':/fixture:ro'],mem='1536m',pids='512')
    code=l.script('litellm_auth_fixture.py')
    def op(): l.check(code,['route',l.pw,l.nonce])
    def denied():
        out=l.py(code,['deny',l.pw,l.nonce]); lines=out.splitlines()
        if lines[-1:]!=['BC01D_PASS'] or len(lines)<2: raise bc.Failed('PROBE_ASSERTION_FAILED')
        evidence=json.loads(lines[-2]); statuses=evidence.get('statuses',{})
        if set(statuses)!={'missing','wrong','wrong_prefixed'} or any(type(v) is not int or v not in (400,401,403) for v in statuses.values()) or evidence.get('upstream_calls_during_denial')!=0: raise bc.Failed('PROBE_ASSERTION_FAILED')
        l.r['authorization_evidence']={'statuses':statuses,'upstream_calls_during_denial':0,'nonstandard_400':any(v==400 for v in statuses.values())}
    step('route_fixture',lambda:l.wait(op,150)); step('independent_route',op); step('unauthorized_denied',denied)

def comp01(l,step):
    nats=l.image('nats'); nr=l.image('node-red'); pg=l.image('postgres')
    l.service('nats',nats,['-js','-sd','/data','--user','bc','--pass',l.pw],mounts=[l.volume('nats')+':/data'])
    l.service('node-red',nr,mounts=[l.volume('flow')+':/data'])
    l.service('pg',pg,env={'POSTGRES_USER':'bc','POSTGRES_PASSWORD':l.pw,'POSTGRES_DB':'bc'},mounts=[l.volume('pg')+':/var/lib/postgresql/data'])
    base=bc.PROBE.read_text(encoding='utf-8').split("if __name__ == '__main__':")[0]
    # A durable event is retrieved by a separate bridge client, delivered to Node-RED,
    # and the resulting value is committed by another client to PostgreSQL.
    def publish():
        l.wait(lambda:l.check(base+'''run('nats','nats',sys.argv[1],'ready',sys.argv[2]); print('BC01D_PASS')''',[l.pw,l.nonce]))
        l.check(base+'''c=NATS('nats',sys.argv[1]); assert c.request('$JS.API.STREAM.CREATE.BC',b'{"name":"BC","subjects":["bc.event"],"storage":"file"}')['config']['name']=='BC'; c.close(); c=NATS('nats',sys.argv[1]); assert c.request('bc.event',json.dumps({'nonce':sys.argv[2],'n':6}).encode())['seq']==1; c.close(); print('BC01D_PASS')''',[l.pw,l.nonce])
    step('event_publish',publish)
    def flow():
        l.wait(lambda:l.check(HTTP+'''assert isinstance(req('node-red',1880,'/flows'),list); print('BC01D_PASS')'''))
        l.check(HTTP+'''nodes=[{'id':'bc_tab','type':'tab','label':'BC fixture'},{'id':'bc_in','type':'http in','z':'bc_tab','url':'/bc','method':'post','wires':[['bc_fn']]},{'id':'bc_fn','type':'function','z':'bc_tab','func':'msg.payload = {nonce:msg.payload.nonce, result:msg.payload.n*7}; return msg;','outputs':1,'wires':[['bc_out']]},{'id':'bc_out','type':'http response','z':'bc_tab','wires':[]}]; req('node-red',1880,'/flows','POST',nodes,expected=(200,204)); print('BC01D_PASS')''')
        # Parse bridge output on the host but do not replace it with a hard-coded value.
        out=l.py(base+HTTP+'''c=NATS('nats',sys.argv[1]); m=c.request('$JS.API.STREAM.MSG.GET.BC',b'{"seq":1}')['message']; c.close(); body=json.loads(base64.b64decode(m['data'])); r=req('node-red',1880,'/bc','POST',body); assert r=={'nonce':sys.argv[2],'result':42}; print(json.dumps(r))''',[l.pw,l.nonce]); l.transformed=json.loads(out)
        assert l.transformed=={'nonce':l.nonce,'result':42}
    step('flow_transform',flow)
    def sql(q): return l.run(pg,['-h','pg','-U','bc','-d','bc','-v','ON_ERROR_STOP=1','-Atc',q],entry='psql',env={'PGPASSWORD':l.pw})
    def commit():
        l.wait(lambda:sql('SELECT 1')); x=l.transformed; sql(f"CREATE TABLE bc_result (id text PRIMARY KEY, n integer); INSERT INTO bc_result VALUES ('{x['nonce']}',{x['result']})")
    step('sql_commit',commit)
    def recover():
        l.restart('pg',True); l.wait(lambda:sql('SELECT 1')); assert sql('SELECT id,n FROM bc_result')==l.nonce+'|42'
    step('independent_recovery',recover)

def comp02(l,step):
    dask=l.image('dask'); sea=l.image('seaweedfs'); ch=l.image('clickhouse')
    l.service('scheduler',dask,['dask','scheduler','--host','0.0.0.0','--no-dashboard'],mem='768m')
    l.service('worker',dask,['dask','worker','tcp://scheduler:8786','--nworkers','1','--nthreads','1','--memory-limit','512MiB','--no-dashboard'],mem='768m')
    # SeaweedFS needs the resolvable advertised name for its single-node filer.
    l.service('sea',sea,['server','-dir=/data','-filer','-ip=sea','-ip.bind=0.0.0.0','-volume.max=1','-master.volumeSizeLimitMB=64'],mounts=[l.volume('sea')+':/data'],mem='768m')
    l.service('ch',ch,env={'CLICKHOUSE_USER':'bc','CLICKHOUSE_PASSWORD':l.pw,'CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT':'1'},mounts=[l.volume('ch')+':/var/lib/clickhouse'],mem='2048m',pids='1024')
    def compute():
        out=l.py('''from distributed import Client; import operator,json,sys; c=Client('tcp://scheduler:8786',timeout='10s',set_as_default=False); c.wait_for_workers(1,timeout=10); values=c.gather([c.submit(operator.mul,x,7,pure=False) for x in (2,3)]); c.close(); assert values==[14,21]; print(json.dumps({'nonce':sys.argv[1],'values':values}))''',[l.nonce],image=dask,mem='768m'); l.computed=json.loads(out); assert l.computed=={'nonce':l.nonce,'values':[14,21]}
    step('remote_compute',lambda:l.wait(compute))
    artifact_code='''import json,sys,urllib.request; path='http://sea:8888/bc/fixture.json'; mode=sys.argv[1];
if mode=='write':
 data=sys.argv[2].encode(); r=urllib.request.urlopen(urllib.request.Request(path,data=data,method='PUT'),timeout=15); assert r.status in (200,201,204)
else:
 with urllib.request.urlopen(path,timeout=15) as r: print(r.read().decode())
'''
    step('artifact_write',lambda:l.wait(lambda:l.py(artifact_code,['write',json.dumps(l.computed)])))
    def read():
        v=json.loads(l.py(artifact_code,['read'])); assert v=={'nonce':l.nonce,'values':[14,21]}; return v
    def analytics():
        vals=read()['values']; code='''import sys,urllib.request; pw=sys.argv[1]; sql=sys.argv[2]; req=urllib.request.Request('http://ch:8123/',data=sql.encode(),headers={'X-ClickHouse-User':'bc','X-ClickHouse-Key':pw}); print(urllib.request.urlopen(req,timeout=15).read().decode().strip())'''
        l.wait(lambda:l.py(code,[l.pw,'SELECT 1'])); assert l.py(code,[l.pw,'SELECT sum(arrayJoin(['+','.join(str(int(x)) for x in vals)+']))'])=='35'
    step('independent_analytics',analytics)
    def restart(): l.restart('sea',True); l.wait(read)
    step('restart_artifact_read',restart)

FUNCTIONS={n:globals()[n] for n in (*CASES,*COMPOSITIONS)}
IMAGES.update(f.IMAGES); SDK.update(f.SDK); CASES.update(f.CASES); COMPOSITIONS.update(f.COMPOSITIONS); FUNCTIONS.update(f.FUNCTIONS)
IMAGES.update(g.IMAGES); COMPOSITIONS.update(g.COMPOSITIONS); FUNCTIONS.update(g.FUNCTIONS)
IMAGES.update(h.IMAGES); SDK.update(h.SDK); CASES.update(h.CASES); FUNCTIONS.update(h.FUNCTIONS)
DEFERRED = dict(h.DEFERRED)

def execute(name,pull,min_free,max_images,publish):
    group,checks=(CASES|COMPOSITIONS)[name]; checks=(*checks,'cleanup')
    result={'candidate':name,'status':'INCOMPLETE','checks':{k:{'status':'NOT_RUN'} for k in checks},'scope':'isolated disposable local Docker; candidate-specific workload; no production certification','images':{},'managed_bakein':'NOT_RUN','promotion_authorized':False,'weakness_closure_authorized':False,'qualification_revision':'BC01K' if name=='directus' else 'BC01J' if name in h.TARGETED_CASES else 'BC01I' if name in h.CORRECTIVE_CASES else 'BC01H' if name in h.CASES else 'BC01G1' if name=='comp06' else 'BC01G' if name in g.COMPOSITIONS else 'BC01F2' if name in ('ray','langgraph') else 'BC01F' if name in f.FUNCTIONS else 'BC01D2','family':group}
    lab=Lab(result,pull,min_free,max_images); active=checks[0]
    def mark(k,status,**kw): result['checks'][k]={'status':status,**kw}; publish(result)
    def step(k,fn):
        nonlocal active
        active=k; lab.probe_failure=None; t=time.monotonic(); fn(); mark(k,'PASS',elapsed_s=round(time.monotonic()-t,3)); lab.probe_failure=None
    publish(result)
    try:
        lab.start(); FUNCTIONS[name](lab,step)
    except (bc.Blocked,bc.Failed,AssertionError,ValueError,KeyError,IndexError,OSError) as e:
        reason=str(e) if str(e) in {'HOST_DISK_RESERVE','DOCKER_DISK_RESERVE','IMAGE_FOOTPRINT_BUDGET','SDK_FIXTURE_NOT_LOCAL','IMAGE_RESOLUTION_FAILED','SDK_FIXTURE_BUILD_FAILED','VLLM_CPU_EXPLICIT_ADMISSION_REQUIRED'} else c.safe_reason(e)
        mark(active,'BLOCKED' if isinstance(e,bc.Blocked) else 'FAIL',reason=reason, **({'probe_diagnostic':lab.probe_failure} if lab.probe_failure else {}))
        # Only allowlisted state and log signals, never raw logs or credentials.
        result['diagnostics']={}
        for target in lab.started:
            try: result['diagnostics'][target.removeprefix(lab.prefix+'-')]=c.startup_diagnostics(target)
            except Exception: result['diagnostics'][target.removeprefix(lab.prefix+'-')]={'collection_failed':True}
    except Exception as e: mark(active,'BLOCKED',reason=type(e).__name__)
    finally:
        if lab.touched:
            rem=lab.cleanup(); mark('cleanup','FAIL' if rem else 'PASS',remaining=rem)
        states=[x['status'] for x in result['checks'].values()]; result['status']='PASS' if all(x=='PASS' for x in states) else 'FAIL' if 'FAIL' in states else 'BLOCKED'
        result['score']={'passed':states.count('PASS'),'total':len(states),'lower':round(100*states.count('PASS')/len(states),2),'upper':round(100*(len(states)-states.count('FAIL'))/len(states),2)}; publish(result)
    return result

def coverage(root):
    result=c.coverage(root); base=root/'runtime'/'reports'/'backend-discovery'/'BC01D'; rows={x['id']:x for x in result['candidates']}; comps={}
    for n in CASES:
        rows[n]['qualification']='IMPLEMENTED_BC01H' if n in h.CASES else 'IMPLEMENTED_BC01F' if n in f.CASES else 'IMPLEMENTED_BC01D'; rows[n]['next_evidence']='Execute candidate-specific workload'
    for p in sorted(base.glob('*/report.json')):
        try:
            r=json.loads(p.read_text(encoding='utf-8')); assert r['schema']=='mc.backend-completeness.bc01d.v1'
            for name,obs in r['candidates'].items():
                rec={'run_id':r['run_id'],'mode':r['mode'],'status':obs['status'],'checks':{k:v['status'] for k,v in obs['checks'].items()},'images':obs['images'],'scope':obs['scope']}
                rec['qualification_revision']=obs.get('qualification_revision','BC01D')
                rec['failure_reasons']={k:v['reason'] for k,v in obs['checks'].items() if v.get('reason') and v.get('status') in ('FAIL','BLOCKED')}
                rec['probe_diagnostics']={k:v['probe_diagnostic'] for k,v in obs['checks'].items() if 'probe_diagnostic' in v}
                for field in ('authorization_evidence','scientific_scope','execution_scope','composition_scope','observability_scope','transport_scope','ray_profile','physical_scope','model_digest'):
                    if field in obs: rec[field]=obs[field]
                if name in rows: rows[name]['observations'].append(rec)
                elif name in COMPOSITIONS: comps.setdefault(name,[]).append(rec)
            result['source_reports'].append(str(p.relative_to(root)))
        except (OSError,ValueError,KeyError,AssertionError,TypeError): result['unreadable_reports']+=1
    for row in rows.values():
        hist=sorted(row['observations'],key=lambda x:x['run_id']); row['observations']=hist; row['local_pass_observed']=any(x['status']=='PASS' for x in hist); row['latest_observation']=hist[-1] if hist else None
    for w in result['weaknesses']:
        w['potential_candidate_ids_with_any_local_pass']=[i for i in w['candidate_ids'] if rows[i]['local_pass_observed']]
    result['compositions']=[{'id':n,'family':v[0],'observations':comps.get(n,[]),'local_pass_observed':any(x['status']=='PASS' for x in comps.get(n,[])),'managed_certification':'NOT_RUN'} for n,v in COMPOSITIONS.items()]; result['deferred_bc01d']=DEFERRED
    return result

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('mode',choices=('qualify','compose','bakein','coverage','list')); p.add_argument('--candidate',action='append',choices=tuple(CASES)+tuple(COMPOSITIONS)); p.add_argument('--batch',choices=tuple(dict.fromkeys(x[0] for x in CASES.values()))); p.add_argument('--pull',action='store_true',help='Authorize image pulls and SDK fixture builds'); p.add_argument('--min-free-gib',type=int,default=20); p.add_argument('--max-image-gib',type=int,default=4); args=p.parse_args(argv)
    if args.min_free_gib<1 or args.max_image_gib<1: p.error('positive resource budgets required')
    if args.mode=='list': print(json.dumps({'implemented':CASES,'compositions':COMPOSITIONS,'deferred':DEFERRED},indent=2)); return 0
    rid=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+secrets.token_hex(5); path=bc.ROOT/'runtime'/'reports'/'backend-discovery'/'BC01D'/rid/('coverage.json' if args.mode=='coverage' else 'report.json'); path.parent.mkdir(parents=True,exist_ok=False)
    if args.mode=='coverage': result=coverage(bc.ROOT)
    else:
        if args.candidate and args.batch: p.error('Choose candidate or batch')
        pool=COMPOSITIONS if args.mode=='compose' else CASES if args.mode=='qualify' else CASES|COMPOSITIONS
        names=list(dict.fromkeys(args.candidate or [n for n,v in pool.items() if not args.batch or v[0]==args.batch]))
        if not names or any(n not in pool for n in names): p.error('Candidate does not belong to selected mode')
        result={'schema':'mc.backend-completeness.bc01d.v1','mode':args.mode,'status':'INCOMPLETE','candidates':{},'not_run_candidates':names[:],'production_changes':False,'promotion_authorized':False,'weakness_closure_authorized':False,'budgets':{'min_host_free_gib':args.min_free_gib,'max_distinct_image_gib_per_case':args.max_image_gib}}
    result['run_id']=rid
    def save():
        tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(result,indent=2),encoding='utf-8'); tmp.replace(path)
    save(); print('BC01D REPORT',path,flush=True)
    if args.mode=='coverage': print('BC01D COVERAGE',len(result['incumbent_entries']),'incumbents;',len(result['candidates']),'candidates;',sum(x['local_pass_observed'] for x in result['candidates']),'with local PASS evidence;',sum(x['local_pass_observed'] for x in result['compositions']),'compositions',flush=True); return 0
    for n in names:
        print('BC01D START',n,flush=True)
        def publish(r): result['candidates'][n]=r; save()
        r=execute(n,args.pull,args.min_free_gib,args.max_image_gib,publish); result['not_run_candidates'].remove(n); save(); print('BC01D',n,r['status'],r['score'],flush=True)
        if r['checks']['cleanup']['status']=='FAIL' or any(x.get('reason') in ('HOST_DISK_RESERVE','DOCKER_DISK_RESERVE') for x in r['checks'].values()): break
    outcomes=[r['status'] for r in result['candidates'].values()]; result['status']='FAIL' if 'FAIL' in outcomes else 'PASS' if not result['not_run_candidates'] and all(x=='PASS' for x in outcomes) else 'BLOCKED'; save(); print('BC01D',result['status'],path,flush=True); return 0 if result['status']=='PASS' else 1

if __name__=='__main__': raise SystemExit(main())
