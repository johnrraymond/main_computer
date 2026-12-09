"""BC01H local functional workloads; no host mounts or production access.
Remaining contracts with unresolved topology are explicitly deferred, never scored PASS.
"""
from pathlib import Path
import json
from tools import backend_completeness as bc
FIX=Path(__file__).with_name('backend_completeness_bc01h_fixtures')
IMAGES={
 'kafka':'apache/kafka:4.0.0','redpanda':'docker.redpanda.com/redpandadata/redpanda:v25.1.9',
 'n8n':'n8nio/n8n:1.98.2','syncthing':'syncthing/syncthing:1.29.6',
 'keycloak':'quay.io/keycloak/keycloak:26.2.5','jaeger':'jaegertracing/all-in-one:1.67.0',
 'opentelemetry':'otel/opentelemetry-collector-contrib:0.127.0','kopia':'kopia/kopia:0.20.1',
 'matrix':'matrixdotorg/synapse:v1.130.0','directus':'directus/directus:11.5.1',
 'home-assistant':'ghcr.io/home-assistant/home-assistant:2025.6.0',
 'python311':'python:3.11-slim','prefect':'prefecthq/prefect:3.4.7-python3.12','garage':'dxflrs/garage:v1.1.0','fdb':'foundationdb/foundationdb:7.3.63','searxng':'searxng/searxng:latest','java':'maven:3.9.9-eclipse-temurin-21',
 'windmill':'ghcr.io/windmill-labs/windmill:1.496.0','steel':'ghcr.io/steel-dev/steel-browser:latest','langfuse':'langfuse/langfuse:2.95.9','nakama':'registry.heroiclabs.com/heroiclabs/nakama:3.25.0','esphome':'ghcr.io/esphome/esphome:2025.6.0','gazebo':'ghcr.io/openrobotics/gazebo:harmonic-full','ollama':'ollama/ollama:0.9.0','vllm':'vllm/vllm-openai-cpu:v0.32.0',
}
SDK={
 'kafka-client':('python','RUN pip install --no-cache-dir confluent-kafka==2.10.0'),
 'dagster':('python','RUN pip install --no-cache-dir dagster==1.10.18'),
 'schemathesis':('python','RUN pip install --no-cache-dir schemathesis==3.39.16'),
 'pocketbase':('python','RUN apt-get update && apt-get install -y --no-install-recommends curl unzip && curl -fsSL https://github.com/pocketbase/pocketbase/releases/download/v0.28.4/pocketbase_0.28.4_linux_amd64.zip -o /tmp/pb.zip && unzip /tmp/pb.zip pocketbase -d /usr/local/bin && rm /tmp/pb.zip && rm -rf /var/lib/apt/lists/*'),
 'godot':('python','RUN apt-get update && apt-get install -y --no-install-recommends curl unzip libfontconfig1 libx11-6 libxcursor1 libxinerama1 libxrandr2 libxi6 libgl1 libasound2 && curl -fsSL https://github.com/godotengine/godot/releases/download/4.4.1-stable/Godot_v4.4.1-stable_linux.x86_64.zip -o /tmp/g.zip && unzip /tmp/g.zip -d /usr/local/bin && mv /usr/local/bin/Godot_v4.4.1-stable_linux.x86_64 /usr/local/bin/godot && rm /tmp/g.zip && rm -rf /var/lib/apt/lists/*'),
 'blender':('python311','RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libgomp1 libx11-6 libxi6 libxrender1 libxxf86vm1 libxfixes3 libsm6 libice6 libxkbcommon0 libegl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir bpy==4.3.0 numpy==1.26.4 && python -c "import bpy; assert bpy.app.version[:2] == (4, 3)"'),
 'keycloak-client':('python','RUN pip install --no-cache-dir PyJWT[crypto]==2.10.1'),
 'gateway':('python','RUN pip install --no-cache-dir jupyter-enterprise-gateway==3.2.3 ipykernel==6.29.5 websocket-client==1.8.0'),
 's3':('python','RUN pip install --no-cache-dir boto3==1.38.36'),
 'fdb':('python','RUN apt-get update && apt-get install -y --no-install-recommends curl && curl -fsSL https://github.com/apple/foundationdb/releases/download/7.3.63/foundationdb-clients_7.3.63-1_amd64.deb -o /tmp/fdb.deb && dpkg -i /tmp/fdb.deb && rm /tmp/fdb.deb && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir foundationdb==7.3.63'),
 'browser-client':('python','RUN pip install --no-cache-dir playwright==1.52.0'),
 'nakama-client':('python','RUN pip install --no-cache-dir websocket-client==1.8.0'),
 'gguf':('python','RUN pip install --no-cache-dir gguf==0.16.3 numpy==2.2.6'),
 'gyoto':('python','RUN apt-get update && apt-get install -y --no-install-recommends python3-gyoto python3-numpy && rm -rf /var/lib/apt/lists/*'),
 'esphome-client':('python','RUN pip install --no-cache-dir aioesphomeapi==31.0.0'),
 'ha-client':('python','RUN pip install --no-cache-dir websocket-client==1.8.0'),
 'otel-client':('python','RUN pip install --no-cache-dir opentelemetry-sdk==1.34.1 opentelemetry-exporter-otlp-proto-http==1.34.1'),
}
CASES={
 'kafka':('event',('ordered_publish','independent_offsets','restart_replay','invalid_credentials')),
 'redpanda':('event',('ordered_publish','independent_offsets','consumer_group_resume','restart_replay','invalid_credentials')),
 'dagster':('execution',('dependent_assets','lineage','upstream_failure','rerun')),
 'pocketbase':('platform',('collection_rules','record_file','realtime','cross_user_denied','restart_retrieve')),
 'syncthing':('artifacts',('pair_peers','sync_file','independent_bytes','offline_change','resume_convergence','unapproved_peer_denied')),
 'godot':('simulation',('headless_simulation','deterministic_replay','save_reload')),
 'blender':('simulation',('mesh_export','independent_geometry','bounded_render','invalid_input')),
 'keycloak':('security',('issue_oidc','signature_issuer','scope_enforcement','invalid_expired_denied','revoke_session')),
 'opentelemetry':('observability',('correlated_signals','independent_sink','retry_after_interruption','secret_exclusion')),
 'jaeger':('observability',('trace_ingestion','independent_trace','boundary_denial')),
 'schemathesis':('observability',('bounded_conforming','seeded_violation','reproducible_counterexample')),
 'kopia':('recovery',('snapshot_versions','destroy_source','restore_both','wrong_password')),
 'matrix':('collaboration',('register_users','room_event_sync','outsider_denied','restart_history')),
 'directus':('retained_baseline',('collection_create','api_write_read','role_field_permissions','unauthorized_write','restart_read')),
 'n8n':('composition',('workflow_import','webhook_transform','restart_result','unauthorized_admin')),
 'jupyter-gateway':('compute',('launch_kernel','remote_execute','independent_state','interrupt','delete_and_deny')),
 'garage':('artifacts',('layout_bucket_key','write_list','independent_bytes','wrong_key_denied','restart_bytes')),
 'foundationdb':('retained_baseline',('transaction_write','independent_read','conflict_retry','restart_retain')),
 'prefect':('execution',('register_deployment','api_submit','remote_retry_result','independent_state','cancel_pending')),
 'searxng':('knowledge',('fixture_query','independent_query','upstream_failure','network_isolation')),
 'home-assistant':('physical',('simulated_state','subscribe_change','authorized_control','unauthorized_denied','restart_entity')),
 'windmill':('execution',('script_submission','independent_result','worker_interruption','cancel_queued','unauthorized_denied')),
 'steel':('sessions',('create_session','dom_interaction','reconnect_state','destroy_and_deny')),
 'langfuse':('intelligence',('trace_ingestion','independent_parent_child','invalid_project_denied','restart_trace')),
 'nakama':('simulation',('authenticate_two','join_match','legal_illegal_actions','independent_state','rejoin','unauthorized_match_denied')),
 'camel':('composition',('protocol_translation','headers_content','invalid_route','no_invalid_success')),
 'gyoto':('simulation',('null_ray','second_parameter','numerical_tolerance')),
 'gazebo':('simulation',('spawn_world','step_invariant','command_and_reset','repeatability')),
 'esphome':('physical',('config_validate','compiled_host','sensor_event','actuator_command','invalid_config')),
 'ollama':('intelligence',('model_import_identity','bounded_generation','independent_inference','embedding_and_unload','no_external_pull')),
 'vllm':('intelligence',('model_load_identity','bounded_inference','concurrent_inference','invalid_key_denied')),



}
def fixture(n): return (FIX/n).read_text(encoding='utf-8')
def modes(l,step,filename,pairs,img=None,args=(),mounts=(),timeout=90):
    for k,m in pairs: step(k,lambda m=m:l.check(fixture(filename),[m,*args],image=img,mounts=mounts,timeout=timeout,mem='2048m' if filename=='blender.py' else '768m'))

def kafka_common(l,step,red=False):
    key='redpanda' if red else 'kafka'; img=l.image(key); client=l.sdk('kafka-client'); data=l.volume('data'); conf=l.volume('conf')
    l.py('import os; os.chmod("/data",0o777)',mounts=[data+':/data'])
    if red:
        # Bootstrap credentials on a private internal network; only then enable SASL.
        l.service('broker',img,['redpanda','start','--mode','dev-container','--smp','1','--memory','768M','--reserve-memory','0M','--kafka-addr','0.0.0.0:9092','--advertise-kafka-addr','broker:9092'],mounts=[data+':/var/lib/redpanda/data'],mem='1536m',pids='512')
        def rpk(*args): return l.run(img,list(args),entry='rpk',timeout=45)
        l.wait(lambda:rpk('cluster','health','--api-urls','broker:9644'))
        rpk('security','user','create','bc','-p',l.pw,'--mechanism','SCRAM-SHA-256','--api-urls','broker:9644')
        rpk('cluster','config','set','superusers','["bc"]','--api-urls','broker:9644')
        rpk('cluster','config','set','enable_sasl','true','--api-urls','broker:9644')
        mechanism='SCRAM-SHA-256'
    else:
        l.config(conf,'jaas.conf',f'KafkaServer {{ org.apache.kafka.common.security.plain.PlainLoginModule required username="bc" password="{l.pw}" user_bc="{l.pw}"; }};')
        env={'KAFKA_NODE_ID':'1','KAFKA_PROCESS_ROLES':'broker,controller','KAFKA_LISTENERS':'SASL_PLAINTEXT://:9092,CONTROLLER://:9093','KAFKA_ADVERTISED_LISTENERS':'SASL_PLAINTEXT://broker:9092','KAFKA_CONTROLLER_LISTENER_NAMES':'CONTROLLER','KAFKA_CONTROLLER_QUORUM_VOTERS':'1@broker:9093','KAFKA_LISTENER_SECURITY_PROTOCOL_MAP':'CONTROLLER:PLAINTEXT,SASL_PLAINTEXT:SASL_PLAINTEXT','KAFKA_INTER_BROKER_LISTENER_NAME':'SASL_PLAINTEXT','KAFKA_SASL_ENABLED_MECHANISMS':'PLAIN','KAFKA_SASL_MECHANISM_INTER_BROKER_PROTOCOL':'PLAIN','KAFKA_OPTS':'-Djava.security.auth.login.config=/fixture/jaas.conf','KAFKA_LOG_DIRS':'/data','KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR':'1','KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR':'1','KAFKA_TRANSACTION_STATE_LOG_MIN_ISR':'1','KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS':'0','KAFKA_HEAP_OPTS':'-Xms256m -Xmx512m'}
        l.service('broker',img,env=env,mounts=[data+':/data',conf+':/fixture:ro'],mem='1536m',pids='1024'); mechanism='PLAIN'
    def op(m): l.check(fixture('kafka.py'),[m,l.pw,l.nonce,mechanism],image=client,timeout=90)
    def publish(): l.wait(lambda:op('ready'),180); op('publish')
    step('ordered_publish',publish); step('independent_offsets',lambda:op('read'))
    if red: step('consumer_group_resume',lambda:[op('group_first'),op('group_resume')])
    def restart(): l.restart('broker'); l.wait(lambda:op('ready'),180); op('read')
    step('restart_replay',restart); step('invalid_credentials',lambda:op('denied'))
def kafka(l,step): kafka_common(l,step)
def redpanda(l,step): kafka_common(l,step,True)

def dagster(l,step):
    img=l.sdk('dagster'); v=l.volume('instance'); modes(l,step,'dagster.py',[(k,k) for k in CASES['dagster'][1]],img,[l.nonce],[v+':/data'],180)

def godot(l,step):
    img=l.sdk('godot'); v=l.volume('project'); l.config(v,'project.godot','config_version=5\n[application]\nconfig/name="BC01H"\n'); l.config(v,'fixture.gd',fixture('godot.gd'))
    def op(m):
        out=l.run(img,['--headless','--path','/data','--script','fixture.gd','--',m,l.nonce],entry='godot',mounts=[v+':/data'],timeout=90); assert 'BC01D_PASS' in out.splitlines()
    for k,m in zip(CASES['godot'][1],('start','replay','reload')): step(k,lambda m=m:op(m))

def blender(l,step):
    img=l.sdk('blender'); v=l.volume('artifacts')
    def op(mode):
        # Native bpy writes independently of Python stdout; require an exact
        # completion record and a successful process, not its output position.
        out=l.run(img,['-u','-c',fixture('blender.py'),mode,l.nonce],entry='python',mounts=[v+':/data'],timeout=180,mem='2048m',env={'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1'})
        count=out.splitlines().count('BC01D_PASS')
        if count!=1:
            l.probe_failure={'operation':'blender_completion','marker_count':count,'output_present':bool(out.strip())}
            raise bc.Failed('PROBE_ASSERTION_FAILED')
    for k in CASES['blender'][1]: step(k,lambda k=k:op(k))

def schemathesis(l,step):
    img=l.sdk('schemathesis'); l.service('api',l.image('python'),['-c',fixture('schema_server.py')],entry='python'); v=l.volume('cases')
    l.wait(lambda:l.check('import urllib.request; assert urllib.request.urlopen("http://api:8000/ok/1").status==200; print("BC01D_PASS")'))
    modes(l,step,'schemathesis.py',[(k,k) for k in CASES['schemathesis'][1]],img,[],[v+':/data'],120)

def pocketbase(l,step):
    img=l.sdk('pocketbase'); v=l.volume('data'); l.run(img,['superuser','upsert','admin@example.test',l.pw,'--dir=/data'],entry='pocketbase',mounts=[v+':/data']); l.service('pb',img,['serve','--http=0.0.0.0:8090','--dir=/data'],entry='pocketbase',mounts=[v+':/data']); m=l.volume('meta')
    def op(mode): l.check(fixture('pocketbase.py'),[mode,l.pw,l.nonce],mounts=[m+':/data'],timeout=90)
    step('collection_rules',lambda:(l.wait(lambda:op('ready')),op('collection_rules')))
    for k in ('record_file','realtime','cross_user_denied'): step(k,lambda k=k:op(k))
    def restart(): l.restart('pb'); l.wait(lambda:op('ready')); op('restart_retrieve')
    step('restart_retrieve',restart)

def syncthing(l,step):
    img=l.image('syncthing'); vols={n:l.volume(n) for n in ('left','right','stranger')}; meta=l.volume('meta')
    for n,v in vols.items():
        l.py('import os; os.chmod("/data",0o777)',mounts=[v+':/data']); l.service(n,img,env={'PUID':'1000','PGID':'1000','STGUIADDRESS':'0.0.0.0:8384','STNODEFAULTFOLDER':'1','STGUIAPIKEY':l.pw},mounts=[v+':/var/syncthing'],mem='512m')
    def op(m): l.check(fixture('syncthing.py'),[m,l.pw,l.nonce],mounts=[meta+':/meta',*[v+':/'+n for n,v in vols.items()]],timeout=120)
    step('pair_peers',lambda:(l.wait(lambda:op('ready')),op('pair_peers')))
    for k in CASES['syncthing'][1][1:]: step(k,lambda k=k:op(k))

def keycloak(l,step):
    img=l.image('keycloak'); sdk=l.sdk('keycloak-client'); v=l.volume('realm'); meta=l.volume('meta'); l.service('idp',img,['start-dev','--http-port=8080'],env={'KC_BOOTSTRAP_ADMIN_USERNAME':'admin','KC_BOOTSTRAP_ADMIN_PASSWORD':l.pw},mounts=[v+':/opt/keycloak/data'],mem='1536m',pids='512')
    def op(m): l.check(fixture('keycloak.py'),[m,l.pw,l.nonce],image=sdk,mounts=[meta+':/data'],timeout=90)
    l.r['authorization_evidence']={'boundary':'Independent JWT verifier and realm-role permission; refresh revocation, not immediate revocation of already-issued offline JWTs.'}
    step('issue_oidc',lambda:(l.wait(lambda:op('ready'),180),op('issue_oidc')))
    for k in CASES['keycloak'][1][1:]: step(k,lambda k=k:op(k))

def jaeger(l,step):
    img=l.image('jaeger'); l.service('jaeger',img,env={'COLLECTOR_OTLP_ENABLED':'true'},mem='512m'); l.r['observability_scope']='In-memory trace store; no persistence claim. Authentication enforced by a separate fixture query gateway, not Jaeger.'
    l.service('gateway',l.image('python'),['-c',fixture('trace_gateway.py'),l.pw],entry='python')
    def op(m): l.check(fixture('trace.py'),[m,l.pw,l.nonce,'jaeger'],timeout=75)
    step('trace_ingestion',lambda:(l.wait(lambda:op('ready')),op('trace_ingestion'))); step('independent_trace',lambda:l.wait(lambda:op('independent_trace'))); step('boundary_denial',lambda:op('boundary_denial'))

def opentelemetry(l,step):
    img=l.image('opentelemetry'); sdk=l.sdk('otel-client'); v=l.volume('sink'); conf=l.volume('config'); l.config(conf,'config.yaml',fixture('otel.yaml'))
    l.service('sink',l.image('python'),['-c',fixture('otel_sink.py')],entry='python',mounts=[v+':/data']); l.service('collector',img,['--config=/fixture/config.yaml'],mounts=[conf+':/fixture:ro'],mem='512m')
    def op(m): l.check(fixture('otel.py'),[m,l.nonce],image=sdk,mounts=[v+':/data'],timeout=90)
    step('correlated_signals',lambda:l.wait(lambda:op('emit'))); step('independent_sink',lambda:l.wait(lambda:op('verify')))
    def retry(): l.remove('sink'); op('retry_emit'); l.service('sink',l.image('python'),['-c',fixture('otel_sink.py')],entry='python',mounts=[v+':/data']); l.wait(lambda:op('verify_retry'),120)
    step('retry_after_interruption',retry); step('secret_exclusion',lambda:op('secret_exclusion'))

def kopia(l,step):
    img=l.image('kopia'); repo=l.volume('repo'); src=l.volume('src'); dst=l.volume('dst'); cfg=l.volume('cfg'); mounts=[repo+':/repo',src+':/src',dst+':/dst',cfg+':/cfg']; ids=[]
    def cmd(*a,password=None,config='/cfg/repo.config'):
        return l.run(img,['--config-file='+config,*a],entry='/bin/kopia',env={'KOPIA_PASSWORD':l.pw if password is None else password,'KOPIA_CACHE_DIRECTORY':'/tmp/kopia-cache'},mounts=mounts,timeout=120)
    def snap():
        out=cmd('snapshot','create','/src','--json'); raw=json.loads(out); raw=raw[0] if isinstance(raw,list) else raw; return raw['rootEntry']['obj']
    def seed():
        cmd('repository','create','filesystem','--path=/repo'); l.config(src,'value',l.nonce+'-one'); ids.append(snap()); l.config(src,'value',l.nonce+'-two'); ids.append(snap()); assert ids[0]!=ids[1]
    step('snapshot_versions',seed)
    step('destroy_source',lambda:l.check('from pathlib import Path; p=Path("/src/value"); p.unlink(); assert not p.exists(); print("BC01D_PASS")',mounts=mounts))
    def restore():
        for i,obj in enumerate(ids): cmd('restore',obj,'/dst/v'+str(i))
        l.check('from pathlib import Path; import sys; assert [Path("/dst/v"+str(i)+"/value").read_text() for i in range(2)]==[sys.argv[1]+"-one",sys.argv[1]+"-two"]; assert not Path("/src/value").exists(); print("BC01D_PASS")',[l.nonce],mounts=mounts)
    step('restore_both',restore)
    def denied():
        from tools import backend_completeness as bc
        cmd('repository','connect','filesystem','--path=/repo',config='/tmp/control.config')
        try: cmd('repository','connect','filesystem','--path=/repo',password='wrong-fixture-password',config='/tmp/wrong.config')
        except bc.Failed: pass
        else: raise AssertionError('KOPIA_WRONG_PASSWORD_ACCEPTED')
        cmd('repository','status')
    step('wrong_password',denied)

def matrix(l,step):
    img=l.image('matrix'); data=l.volume('data'); meta=l.volume('meta'); l.run(img,['generate'],env={'SYNAPSE_SERVER_NAME':'matrix.test','SYNAPSE_REPORT_STATS':'no'},mounts=[data+':/data'],timeout=90)
    l.py('from pathlib import Path; p=Path("/data/homeserver.yaml"); p.write_text(p.read_text()+"\nenable_registration: true\nenable_registration_without_verification: true\n")',mounts=[data+':/data']); l.service('matrix',img,mounts=[data+':/data'],mem='768m',pids='512')
    def op(m): l.check(fixture('matrix.py'),[m,l.nonce,l.pw],mounts=[meta+':/data'])
    step('register_users',lambda:(l.wait(lambda:op('ready'),180),op('register_users'))); step('room_event_sync',lambda:op('room_event_sync')); step('outsider_denied',lambda:op('outsider_denied'))
    def restart(): l.restart('matrix'); l.wait(lambda:op('ready')); op('restart_history')
    step('restart_history',restart)

def directus(l,step):
    # Match the incumbent local_platform_compose._render_directus_service and
    # tools/local-prod/directus-blog-e2e-smoke.py. Never mount incumbent data.
    img=l.image('directus'); meta=l.volume('meta')
    db=l.volume('db'); uploads=l.volume('uploads')
    mounts=[db+':/directus/database',uploads+':/directus/uploads']
    env={'SECRET':l.nonce+l.pw,'ADMIN_EMAIL':'admin@example.com',
         'ADMIN_PASSWORD':l.pw,'DB_CLIENT':'sqlite3',
         'DB_FILENAME':'/directus/database/data.db','STORAGE_LOCATIONS':'local',
         'STORAGE_LOCAL_DRIVER':'local','STORAGE_LOCAL_ROOT':'/directus/uploads',
         'PUBLIC_URL':'http://directus:8055','TELEMETRY':'false'}
    def op(m): l.check(fixture('directus.py'),[m,l.nonce,l.pw],mounts=[meta+':/data'])
    def start():
        l.service('directus',img,env=env,mounts=mounts,mem='1024m',pids='512')
        l.wait(lambda:op('ready'),180)
    def create():
        # The versioned upstream image runs as node (uid/gid 1000). Prepare
        # only the two newly created, lab-owned named volumes for SQLite.
        l.py('import os; os.chown("/database",1000,1000); os.chmod("/database",0o750); os.chown("/uploads",1000,1000); os.chmod("/uploads",0o750)',mounts=[db+':/database',uploads+':/uploads'])
        start()
        op('collection_create')
    step('collection_create',create)
    for k in CASES['directus'][1][1:-1]: step(k,lambda k=k:op(k))
    def restart():
        # Replace the container, not merely restart its process. A row and its
        # permissions must survive through the named volume, without reseeding.
        l.remove('directus'); start(); op('restart_read')
    step('restart_read',restart)

def n8n(l,step):
    img=l.image('n8n'); l.service('source',l.image('python'),['-c',fixture('n8n_source.py'),l.nonce],entry='python'); data=l.volume('data'); conf=l.volume('conf'); meta=l.volume('meta'); l.py('import os; os.chmod("/data",0o777)',mounts=[data+':/data']); l.config(conf,'workflow.json',fixture('n8n_workflow.json')); env={'N8N_ENCRYPTION_KEY':l.pw,'N8N_DIAGNOSTICS_ENABLED':'false','N8N_VERSION_NOTIFICATIONS_ENABLED':'false','N8N_SECURE_COOKIE':'false','N8N_RUNNERS_ENABLED':'false'}; mounts=[data+':/home/node/.n8n',conf+':/fixture:ro']
    def op(m): l.check(fixture('n8n.py'),[m,l.nonce,l.pw],mounts=[meta+':/data'])
    def seed():
        l.service('flow',img,env=env,mounts=mounts,mem='1024m',pids='512'); l.wait(lambda:op('ready'),180); op('setup'); l.remove('flow'); l.run(img,['import:workflow','--input=/fixture/workflow.json'],entry='n8n',env=env,mounts=mounts,mem='768m'); l.run(img,['update:workflow','--id=bc01hfixture','--active=true'],entry='n8n',env=env,mounts=mounts,mem='768m'); l.service('flow',img,env=env,mounts=mounts,mem='1024m',pids='512'); l.wait(lambda:op('ready'),180)
    step('workflow_import',seed); step('webhook_transform',lambda:op('webhook_transform'))
    def restart(): l.restart('flow'); l.wait(lambda:op('ready')); op('webhook_transform')
    step('restart_result',restart); step('unauthorized_admin',lambda:op('unauthorized_admin'))



def jupyter_gateway(l,step):
    img=l.sdk('gateway'); v=l.volume('meta'); conf=l.volume('kernels'); spec={'display_name':'Python fixture','language':'python','argv':['python','-m','ipykernel_launcher','-f','{connection_file}'],'metadata':{'process_proxy':{'class_name':'enterprise_gateway.services.processproxies.processproxy.LocalProcessProxy'}}}
    l.py('import json,sys,pathlib; p=pathlib.Path("/kernels/fixture"); p.mkdir(); (p/"kernel.json").write_text(sys.argv[1])',[json.dumps(spec)],mounts=[conf+':/kernels']); l.service('gateway',img,['--ip=0.0.0.0','--port=8888'],entry='jupyter-enterprisegateway',env={'EG_AUTH_TOKEN':l.pw,'JUPYTER_PATH':'/fixture','EG_ALLOW_ORIGIN':'*','EG_LIST_KERNELS':'true'},mounts=[conf+':/fixture/kernels:ro'],mem='1024m',pids='512'); l.r['execution_scope']='Independent network client and separate kernel process on gateway; no Docker socket or cluster scheduler.'
    def op(m): l.check(fixture('gateway.py'),[m,l.pw,l.nonce],image=img,mounts=[v+':/data'],timeout=100)
    step('launch_kernel',lambda:(l.wait(lambda:op('ready')),op('launch_kernel')))
    for k in CASES['jupyter-gateway'][1][1:]: step(k,lambda k=k:op(k))

def garage(l,step):
    img=l.image('garage'); sdk=l.sdk('s3'); conf=l.volume('conf'); data=l.volume('data'); meta=l.volume('meta'); config='''metadata_dir = "/data/meta"
data_dir = "/data/blobs"
db_engine = "sqlite"
replication_factor = 1
rpc_bind_addr = "0.0.0.0:3901"
rpc_public_addr = "garage:3901"
rpc_secret = "''' + (l.pw+l.nonce)[:64] + '''"
[s3_api]
s3_region = "garage"
api_bind_addr = "0.0.0.0:3900"
root_domain = ".s3.garage.test"
[admin]
api_bind_addr = "0.0.0.0:3903"
admin_token = "''' + l.pw + '''"
'''; l.config(conf,'garage.toml',config); l.service('garage',img,['-c','/fixture/garage.toml','server'],mounts=[conf+':/fixture:ro',data+':/data'],mem='768m',entry='/garage')
    def cli(*a):
        # Garage CLI uses RPC configuration; the private volume is fixture-only.
        return l.run(img,['-c','/fixture/garage.toml',*a],entry='/garage',mounts=[conf+':/fixture:ro'],timeout=60)
    def setup():
        import re
        l.wait(lambda:cli('status')); status=cli('status'); ids=re.findall(r'(?m)^([0-9a-f]{16})\s',status); assert len(ids)==1,'GARAGE_NODE_ID'; cli('layout','assign','-z','fixture','-c','1G',ids[0]); cli('layout','apply','--version','1'); cli('bucket','create','bcfixture'); key=cli('key','create','fixture'); kid=re.search(r'GK[0-9a-f]+',key); secret=re.search(r'(?im)^\s*Secret key:\s*([0-9a-f]+)',key); assert kid and secret,'GARAGE_KEY_OUTPUT'; cli('bucket','allow','--read','--write','bcfixture','--key',kid[0]); l.config(meta,'credentials.json',json.dumps({'access':kid[0],'secret':secret[1]}))
    step('layout_bucket_key',setup)
    def op(m): l.check(fixture('garage.py'),[m,l.nonce],image=sdk,mounts=[meta+':/data'])
    for k in ('write_list','independent_bytes','wrong_key_denied'): step(k,lambda k=k:op(k))
    def restart(): l.restart('garage'); l.wait(lambda:op('independent_bytes'))
    step('restart_bytes',restart)

def foundationdb(l,step):
    img=l.image('fdb'); sdk=l.sdk('fdb'); data=l.volume('data'); conf=l.volume('cluster'); l.config(conf,'fdb.cluster','fixture:fixture@fdb:4500\n'); l.service('fdb',img,['--cluster-file=/fixture/fdb.cluster','--public-address=auto:4500','--listen-address=0.0.0.0:4500','--datadir=/data','--logdir=/data'],entry='fdbserver',mounts=[data+':/data',conf+':/fixture:ro'],mem='1024m',pids='512')
    def op(m): l.check(fixture('foundationdb.py'),[m,l.nonce],image=sdk,mounts=[conf+':/fixture:ro'],timeout=90)
    def init():
        l.wait(lambda:l.run(sdk,['-C','/fixture/fdb.cluster','--exec','configure new single ssd','--timeout','8'],entry='fdbcli',mounts=[conf+':/fixture:ro'])); op('transaction_write')
    step('transaction_write',init); step('independent_read',lambda:op('independent_read')); step('conflict_retry',lambda:op('conflict_retry'))
    def restart(): l.restart('fdb'); l.wait(lambda:op('restart_retain'),180)
    step('restart_retain',restart)

def prefect(l,step):
    img=l.image('prefect'); data=l.volume('data'); conf=l.volume('conf'); meta=l.volume('meta'); l.config(conf,'flow.py',fixture('prefect_flow.py')); env={'PREFECT_API_URL':'http://prefect:4200/api','PREFECT_HOME':'/data','PREFECT_SERVER_ANALYTICS_ENABLED':'false'}; l.service('prefect',img,['prefect','server','start','--host','0.0.0.0'],env=env,mounts=[data+':/data'],mem='1024m',pids='512')
    def op(m): l.check(fixture('prefect.py'),[m,l.nonce],image=img,mounts=[meta+':/data'],timeout=150)
    def register(): l.wait(lambda:op('ready'),150); l.service('worker',img,['python','/fixture/flow.py'],env={'PREFECT_API_URL':'http://prefect:4200/api','PREFECT_HOME':'/tmp/prefect'},mounts=[conf+':/fixture:ro',meta+':/data'],mem='1024m',pids='512'); l.wait(lambda:op('register_deployment'),150)
    step('register_deployment',register)
    for k in CASES['prefect'][1][1:]: step(k,lambda k=k:op(k))

def searxng(l,step):
    img=l.image('searxng'); l.r['version_scope']='Requested mutable tag, immutable image ID captured; pin release before managed bake-in.'; conf=l.volume('conf'); l.config(conf,'settings.yml',fixture('searxng.yml').replace('FIXTURE_SECRET',l.pw)); l.service('source',l.image('python'),['-c',fixture('search_source.py'),l.nonce],entry='python'); l.service('search',img,mounts=[conf+':/etc/searxng'],env={'SEARXNG_SECRET':l.pw},mem='768m',pids='512')
    def op(m): l.check(fixture('searxng.py'),[m,l.nonce],timeout=75)
    def first():
        l.wait(lambda:op('ready'),150)
        op('fixture_query')
    step('fixture_query',first); step('independent_query',lambda:op('independent_query')); step('upstream_failure',lambda:op('upstream_failure')); step('network_isolation',lambda:op('network_isolation'))

def home_assistant(l,step):
    img=l.image('home-assistant'); sdk=l.sdk('ha-client'); conf=l.volume('conf'); meta=l.volume('meta'); l.config(conf,'configuration.yaml','''homeassistant:
  name: Fixture
  auth_providers:
    - type: homeassistant
http:
api:
websocket_api:
input_boolean:
  fixture:
    name: Fixture switch
'''); l.service('ha',img,mounts=[conf+':/config'],mem='1024m',pids='512')
    def op(m): l.check(fixture('home_assistant.py'),[m,l.pw,l.nonce],image=sdk,mounts=[meta+':/data'],timeout=90)
    step('simulated_state',lambda:(l.wait(lambda:op('ready'),180),op('simulated_state')))
    for k in ('subscribe_change','authorized_control','unauthorized_denied'): step(k,lambda k=k:op(k))
    def restart(): l.restart('ha'); l.wait(lambda:op('restart_entity'),180)
    step('restart_entity',restart)



def windmill(l,step):
    img=l.image('windmill'); pg=l.image('postgres'); meta=l.volume('meta'); l.service('pg',pg,env={'POSTGRES_USER':'postgres','POSTGRES_PASSWORD':l.pw,'POSTGRES_DB':'windmill'},mounts=[l.volume('db')+':/var/lib/postgresql/data']); env={'DATABASE_URL':'postgres://postgres:'+l.pw+'@pg:5432/windmill','BASE_URL':'http://wm:8000','DISABLE_NSJAIL':'true','FAVOR_UNSHARE_PID':'false','DISABLE_TELEMETRY':'true'}; l.service('wm',img,env={**env,'MODE':'server'},mem='1024m',pids='512'); l.r['execution_scope']='Trusted deterministic Bash script only, private network, NSJAIL disabled; no untrusted execution certification.'
    def op(m): l.check(fixture('windmill.py'),[m,l.nonce],mounts=[meta+':/data'],timeout=150)
    def start_worker(): l.service('worker',img,env={**env,'MODE':'worker','WORKER_GROUP':'default'},mem='1536m',pids='512')
    def submit(): l.wait(lambda:op('ready'),180); op('setup'); start_worker(); op('script_submission')
    step('script_submission',submit); step('independent_result',lambda:op('independent_result'))
    def interrupt(): op('start_long'); op('wait_running'); l.remove('worker'); start_worker(); op('interruption_result')
    step('worker_interruption',interrupt)
    def cancel(): l.remove('worker'); op('cancel_queued')
    step('cancel_queued',cancel); step('unauthorized_denied',lambda:op('unauthorized_denied'))

def steel(l,step):
    img=l.image('steel'); sdk=l.sdk('browser-client'); meta=l.volume('meta'); l.service('source',l.image('python'),['-c',fixture('steel_source.py'),l.nonce],entry='python'); l.service('steel',img,mem='2048m',pids='1024',extra=['--shm-size','512m']); l.r['transport_scope']='Local self-hosted Steel only; no paid/cloud session. Released session identity rejection, not service-wide authentication.'
    def op(m): l.check(fixture('steel.py'),[m,l.nonce],image=sdk,mounts=[meta+':/data'],timeout=90,mem='768m')
    step('create_session',lambda:(l.wait(lambda:op('ready'),180),op('create_session')))
    for k in CASES['steel'][1][1:]: step(k,lambda k=k:op(k))

def langfuse(l,step):
    # V2 is intentionally selected as a compact self-hosted trace workload; not current-production admission.
    img=l.image('langfuse'); pg=l.image('postgres'); l.service('pg',pg,env={'POSTGRES_USER':'bc','POSTGRES_PASSWORD':l.pw,'POSTGRES_DB':'bc'},mounts=[l.volume('db')+':/var/lib/postgresql/data']); l.service('langfuse',img,env={'DATABASE_URL':'postgresql://bc:'+l.pw+'@pg:5432/bc','NEXTAUTH_URL':'http://langfuse:3000','NEXTAUTH_SECRET':l.pw,'SALT':l.nonce,'TELEMETRY_ENABLED':'false','LANGFUSE_INIT_ORG_ID':'bcorg','LANGFUSE_INIT_ORG_NAME':'Fixture org','LANGFUSE_INIT_PROJECT_ID':'bcproject','LANGFUSE_INIT_PROJECT_NAME':'Fixture project','LANGFUSE_INIT_PROJECT_PUBLIC_KEY':'lf_pk_'+l.nonce,'LANGFUSE_INIT_PROJECT_SECRET_KEY':'lf_sk_'+l.pw,'LANGFUSE_INIT_USER_EMAIL':'admin@example.test','LANGFUSE_INIT_USER_NAME':'Fixture','LANGFUSE_INIT_USER_PASSWORD':l.pw},mem='1536m',pids='512'); l.r['observability_scope']='Langfuse v2 PostgreSQL-backed trace contract only; v3 distributed storage and workers are not certified.'
    def op(m): l.check(fixture('langfuse.py'),[m,l.nonce,l.pw],timeout=90)
    step('trace_ingestion',lambda:(l.wait(lambda:op('ready'),180),op('trace_ingestion'))); step('independent_parent_child',lambda:l.wait(lambda:op('independent_parent_child'),120)); step('invalid_project_denied',lambda:op('invalid_project_denied'))
    def restart(): l.restart('langfuse'); l.wait(lambda:op('independent_parent_child'),180)
    step('restart_trace',restart)

def nakama(l,step):
    img=l.image('nakama'); pg=l.image('postgres'); sdk=l.sdk('nakama-client'); conf=l.volume('conf'); meta=l.volume('meta'); l.config(conf,'main.js',fixture('nakama.js')); l.service('pg',pg,env={'POSTGRES_USER':'bc','POSTGRES_PASSWORD':l.pw,'POSTGRES_DB':'nakama'},mounts=[l.volume('db')+':/var/lib/postgresql/data']); db='bc:'+l.pw+'@pg:5432/nakama'; l.wait(lambda:l.run(img,['migrate','up','--database.address',db],entry='/nakama/nakama',timeout=45)); l.service('nakama',img,['--database.address',db,'--runtime.path','/fixture','--runtime.js_entrypoint','main.js','--socket.server_key',l.pw,'--session.encryption_key',l.pw+'-access','--session.refresh_encryption_key',l.pw+'-refresh'],mounts=[conf+':/fixture:ro'],entry='/nakama/nakama',mem='1024m',pids='512')
    def op(m): l.check(fixture('nakama.py'),[m,l.nonce,l.pw],image=sdk,mounts=[meta+':/data'],timeout=90)
    step('authenticate_two',lambda:(l.wait(lambda:op('ready')),op('authenticate_two')))
    for k in CASES['nakama'][1][1:]: step(k,lambda k=k:op(k))

def camel(l,step):
    # Build Maven dependencies with explicit --pull admission; actual routes run offline.
    img=l.sdk('camel'); conf=l.volume('artifact'); code=fixture('CamelFixture.java'); l.config(conf,'CamelFixture.java',code)
    def op(m):
        out=l.run(img,['-cp','/opt/deps/*','/fixture/CamelFixture.java',m,l.nonce],entry='java',mounts=[conf+':/fixture:ro'],mem='768m',timeout=90); assert 'BC01D_PASS' in out.splitlines()
    for k in CASES['camel'][1]: step(k,lambda k=k:op(k))

# Resolve Maven artifacts in SDK image, not on the internal execution network.
SDK['camel']=('java','RUN mvn -q org.apache.maven.plugins:maven-dependency-plugin:3.8.1:get -Dartifact=org.apache.camel:camel-main:4.10.5 && mkdir -p /opt/deps && printf \'<project xmlns="http://maven.apache.org/POM/4.0.0"><modelVersion>4.0.0</modelVersion><groupId>bc</groupId><artifactId>fixture</artifactId><version>1</version><dependencies><dependency><groupId>org.apache.camel</groupId><artifactId>camel-main</artifactId><version>4.10.5</version></dependency><dependency><groupId>org.apache.camel</groupId><artifactId>camel-direct</artifactId><version>4.10.5</version></dependency><dependency><groupId>org.apache.camel</groupId><artifactId>camel-seda</artifactId><version>4.10.5</version></dependency><dependency><groupId>org.apache.camel</groupId><artifactId>camel-jetty</artifactId><version>4.10.5</version></dependency><dependency><groupId>org.apache.camel</groupId><artifactId>camel-jackson</artifactId><version>4.10.5</version></dependency></dependencies></project>\' >/tmp/pom.xml && mvn -q -f /tmp/pom.xml dependency:copy-dependencies -DoutputDirectory=/opt/deps && rm -rf /root/.m2 /tmp/pom.xml')


def gyoto(l,step):
    img=l.sdk('gyoto'); code=fixture('gyoto.py'); l.r['scientific_scope']='Null radial geodesic in Schwarzschild limit of KerrBL, geometric units G=c=M=1, coordinate-time tortoise relation absolute tolerance 2e-4.'
    for k in CASES['gyoto'][1]:
        def op(k=k):
            out=l.run(img,['-c',code,k],entry='/usr/bin/python3',timeout=90); assert out.splitlines()[-1:] == ['BC01D_PASS']
        step(k,op)

def gazebo(l,step):
    img=l.image('gazebo'); v=l.volume('world'); l.config(v,'fixture.sdf',fixture('gazebo.sdf')); env={'GZ_PARTITION':'bc'+l.nonce,'GZ_SIM_RESOURCE_PATH':'/fixture'}; l.service('sim',img,['sim','-s','-v','2','/fixture/fixture.sdf'],entry='gz',env=env,mounts=[v+':/fixture:ro'],mem='1536m',pids='512'); meta=l.volume('meta')
    # gz CLI is an independent process/container on the same isolated network.
    def op(m):
        out=l.run(img,['-c',fixture('gazebo.py'),m],entry='python3',env=env,mounts=[meta+':/data'],mem='512m',timeout=120); assert out.splitlines()[-1:] == ['BC01D_PASS']
    step('spawn_world',lambda:l.wait(lambda:op('spawn_world'),150))
    for k in CASES['gazebo'][1][1:]: step(k,lambda k=k:op(k))

def esphome(l,step):
    # Compile a host-target virtual device inside a bounded build image, not on a physical device.
    import base64
    config=fixture('esphome.yaml'); base=l.image('esphome'); v=l.volume('config'); l.config(v,'fixture.yaml',config)
    def config_check():
        l.run(base,['config','/fixture/fixture.yaml'],entry='esphome',mounts=[v+':/fixture'],timeout=90)
    step('config_validate',config_check)
    def compile_host():
        sdk=l.sdk('esphome-host'); l.service('device',sdk,[],entry='/opt/bc-device',mem='256m'); l.r['physical_scope']='Compiled ESPHome host simulator; no flash, physical hardware or host device access. Native API only on internal network.'
        l.wait(lambda:l.check(fixture('esphome.py'),['ready'],image=l.sdk('esphome-client')),120)
    step('compiled_host',compile_host)
    for k in ('sensor_event','actuator_command'): step(k,lambda k=k:l.check(fixture('esphome.py'),[k],image=l.sdk('esphome-client')))
    def invalid():
        l.config(v,'bad.yaml','esphome:\n  name: bad fixture with spaces\nhost:\n');
        # Specific validation failure, not arbitrary docker run failure.
        out=l.run(base,['-ec','if esphome config /fixture/bad.yaml >/tmp/o 2>&1; then exit 1; fi; grep -qi "Failed config" /tmp/o; echo BC01D_PASS'],entry='/bin/sh',mounts=[v+':/fixture']); assert out.splitlines()[-1]=='BC01D_PASS'
    step('invalid_config',invalid)

import base64 as _b64
SDK['esphome-host']=('esphome','RUN mkdir -p /fixture && printf %s '+_b64.b64encode(fixture('esphome.yaml').encode()).decode()+' | base64 -d >/fixture/fixture.yaml && esphome compile /fixture/fixture.yaml && p=$(find /fixture -path "*/.pioenvs/*/program" -type f | head -n 1) && test -n "$p" && cp "$p" /opt/bc-device && chmod 755 /opt/bc-device')

def ollama(l,step):
    img=l.image('ollama'); sdk=l.sdk('gguf'); v=l.volume('model'); l.service('ollama',img,['serve'],env={'OLLAMA_HOST':'0.0.0.0:11434','OLLAMA_NUM_PARALLEL':'1','OLLAMA_MAX_LOADED_MODELS':'1','OLLAMA_MODELS':'/models','OLLAMA_KEEP_ALIVE':'60s'},mounts=[l.volume('store')+':/models'],mem='1536m',pids='512'); l.r['execution_scope']='CPU-only synthetic random-weight Llama GGUF generated locally; no model quality claim, no public model pull.'
    def op(m): l.check(fixture('ollama.py'),[m,l.nonce],mounts=[v+':/data'],timeout=120)
    def setup():
        l.check(fixture('tiny_gguf.py'),image=sdk,mounts=[v+':/data']); l.wait(lambda:op('ready')); op('model_import_identity')
    step('model_import_identity',setup)
    for k in CASES['ollama'][1][1:]: step(k,lambda k=k:op(k))

def vllm(l,step):
    import os
    if os.environ.get('MC_BC01H_VLLM_CPU')!='1': raise bc.Blocked('VLLM_CPU_EXPLICIT_ADMISSION_REQUIRED')
    # Large CPU image is never acquired by the ordinary sweep. The normal disk/image budget still applies.
    img=l.image('vllm'); v=l.volume('model'); out=l.run(img,['-c',fixture('tiny_hf.py')],entry='python',mounts=[v+':/model'],mem='2048m',pids='512',timeout=120); assert out.splitlines()[-1]=='BC01D_PASS'; digest=l.py('from pathlib import Path; import hashlib; print(hashlib.sha256(Path("/model/model.safetensors").read_bytes()).hexdigest())',mounts=[v+':/model']); l.r['model_digest']=digest; l.r['execution_scope']='Synthetic CPU random-weight GPT2 fixture, bounded context; explicit opt-in; no external model retrieval or quality claim.'
    l.service('vllm',img,['--model','/model','--served-model-name','bcfixture','--api-key',l.pw,'--max-model-len','64','--max-num-seqs','4','--dtype','float32','--enforce-eager','--host','0.0.0.0'],env={'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','VLLM_CPU_KVCACHE_SPACE':'1','OMP_NUM_THREADS':'1'},mounts=[v+':/model:ro'],mem='6144m',pids='1024',extra=['--shm-size','512m'])
    def op(m): l.check(fixture('vllm.py'),[m,l.pw,l.nonce],timeout=120)
    step('model_load_identity',lambda:l.wait(lambda:op('model_load_identity'),240))
    for k in CASES['vllm'][1][1:]: step(k,lambda k=k:op(k))

FUNCTIONS={n:globals()[n.replace('-','_')] for n in CASES}

# These are unimplemented, not passing or merely awaiting execution.
DEFERRED = {
    'activepieces': 'Flow publication/execution API and worker ownership fixture not verified.',
    'supabase': 'Isolated multi-service auth, RLS, realtime and storage topology not implemented.',
    'appwrite': 'Multi-service worker, permission and file/function topology not implemented.',
    'nhost': 'Auth, Hasura permissions/subscriptions and storage topology not implemented.',
    'ceph': 'Multi-node recovery and disposable block-device topology not implemented; no host raw disks.',
    'guacamole': 'Authenticated guacd, virtual desktop and independent visible-input verification not implemented.',
    'kasm': 'Workspace orchestration and session isolation need an explicitly admitted disposable VM; no host Docker socket.',
    'selkies': 'Authenticated WebRTC video/input and independent reconnect fixture not implemented.',
    'authentik': 'Independent resource, identity-provider setup and revocation fixture not implemented.',
    'headscale': 'Isolated client networking, ACL and revocation fixture not implemented; no host route changes.',
    'gofer': 'Existing Email acceptance must be linked and validated; no automatic live mail or production credential use.',
}
TRANCHE = frozenset(CASES) | frozenset(DEFERRED)
CORRECTIVE_CASES = frozenset({'garage','kopia','godot','blender','gazebo','home-assistant','keycloak','prefect','gyoto','searxng','windmill','n8n','steel','nakama','matrix','jupyter-gateway','esphome'})

TARGETED_CASES = frozenset({"searxng", "blender", "directus"})
