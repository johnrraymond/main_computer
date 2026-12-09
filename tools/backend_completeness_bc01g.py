"""COMP04–07: functional compositions on the BC01D disposable Lab.
No managed deployment, production data, network exposure, or new image dependencies.
"""
from __future__ import annotations
import hashlib
import json
import secrets
import time
from pathlib import Path
from tools import backend_completeness as bc
from tools import backend_completeness_bc01c as c

FIX=Path(__file__).with_name('backend_completeness_bc01g_fixtures')
COMPOSITIONS={
    'comp04':('semantic_graph_vector_identity',('shared_entity_seed','independent_identity_resolution','graph_similarity_oracle','stale_representation_rejected')),
    'comp05':('scoped_authorized_execution',('scoped_credential','authorized_submission','independent_sql_commit','revocation_no_mutation')),
    'comp06':('mqtt_reactive_metrics',('measurement_publish','flow_transform','prometheus_scrape','duplicate_policy')),
    'comp07':('artifact_metadata_recovery',('persist_identity','consistent_backup','destroy_source','restore_and_verify')),
}
IMAGES={key:c.SPECS[key][0] for key in ('oxigraph','neo4j','qdrant','openbao','mosquitto','prometheus','restic')}


def fixture(name): return (FIX/name).read_text(encoding='utf-8')


def helpers(wire=False,mqtt=False):
    # Reuse only the tested helper definitions, not their command-line entry points.
    text=c.SOURCE.read_text(encoding='utf-8')
    pre=text.split('def web_work(')[0]
    if wire: pre=bc.PROBE.read_text(encoding='utf-8').split("if __name__ == '__main__':")[0]+'\n'+pre
    if mqtt: pre+=text[text.index('def mqtt_packet('):text.index('def nats_pub(')]
    return pre+'\n'


def start_c(l,key,alias,**kw):
    _,_,mem,mount,args,env,_=c.SPECS[key]
    l.service(alias,l.image(key),[x.format(password=l.pw,engine=alias) for x in args],env={k:v.format(password=l.pw,engine=alias) for k,v in env.items()},mounts=[l.volume(alias)+':'+mount],mem=mem,**kw)


def postgres(l,password):
    img=l.image('postgres')
    l.service('pg',img,env={'POSTGRES_USER':'bc','POSTGRES_PASSWORD':password,'POSTGRES_DB':'bc'},mounts=[l.volume('pg')+':/var/lib/postgresql/data'])
    def sql(q):
        return l.run(img,['-h','pg','-U','bc','-d','bc','-v','ON_ERROR_STOP=1','-At','-c',q],entry='psql',env={'PGPASSWORD':password,'PGCONNECT_TIMEOUT':'5'})
    return img,sql


def comp04(l,step):
    l.r['composition_scope']='RDF-derived identifiers projected into property graph and deterministic cosine vectors; stale revision detected by explicit bridge; isolated anonymous RDF, authenticated graph and vector stores.'
    for key,alias in [('oxigraph','rdf'),('neo4j','graph'),('qdrant','vector')]: start_c(l,key,alias)
    code=helpers()+fixture('knowledge.py')
    def op(mode): l.check(code,[mode,l.pw,l.nonce])
    def seed(): l.wait(lambda:op('ready')); op('seed')
    step('shared_entity_seed',seed)
    step('independent_identity_resolution',lambda:op('resolve'))
    def oracle():
        # Prove persisted graph and vector representations survive independent restart.
        l.restart('graph',True); l.restart('vector',True); l.restart('rdf',True)
        l.wait(lambda:op('ready'),180); op('resolve')
    step('graph_similarity_oracle',oracle)
    step('stale_representation_rejected',lambda:op('stale'))


def comp05(l,step):
    l.r['composition_scope']='OpenBao dev-mode token checked at a trusted HTTP gateway for each request; distinct broker/SQL credentials remain with trusted fixture clients; revocation is sequential, not a concurrency or production security certification.'
    py=l.image('python'); broker_pw=secrets.token_hex(24); db_pw=secrets.token_hex(24)
    start_c(l,'openbao','bao')
    l.service('nats',l.image('nats'),['-js','-sd','/data','--user','bc','--pass',broker_pw],mounts=[l.volume('nats')+':/data'])
    _,sql=postgres(l,db_pw)
    h=helpers(wire=True)
    def credential():
        l.wait(lambda:l.check(h+"assert js('bao',8200,'/v1/sys/health')['sealed'] is False; print('BC01D_PASS')"))
        l.wait(lambda:l.check(h+"run('nats','nats',sys.argv[1],'ready','fixture'); print('BC01D_PASS')",[broker_pw]))
        l.wait(lambda:sql('SELECT 1'))
        sql('CREATE TABLE bc_results (id text PRIMARY KEY, value integer NOT NULL)')
        l.token=l.py(h+'''root,nonce=sys.argv[1:]; rh={'X-Vault-Token':root}
http('bao',8200,'/v1/secret/data/bc_command','POST',{'data':{'scope':'execute','nonce':nonce}},rh,(200,204))
http('bao',8200,'/v1/sys/policies/acl/bc_execute','PUT',{'policy':'path "secret/data/bc_command" { capabilities = ["read"] }'},rh,(200,204))
t=js('bao',8200,'/v1/auth/token/create','POST',{'policies':['bc_execute'],'no_default_policy':True,'ttl':'15m'},rh)['auth']['client_token']
th={'X-Vault-Token':t}
assert js('bao',8200,'/v1/secret/data/bc_command',headers=th)['data']['data']=={'scope':'execute','nonce':nonce}
http('bao',8200,'/v1/secret/data/bc_command','POST',{'data':{'scope':'admin'}},th,(403,)); print(t)''',[l.pw,l.nonce])
        assert l.token
        l.check(h+'''c=NATS('nats',sys.argv[1]); assert c.request('$JS.API.STREAM.CREATE.BC',b'{"name":"BC","subjects":["bc.command"],"storage":"file"}')['config']['name']=='BC'; c.close(); print('BC01D_PASS')''',[broker_pw])
        l.service('gateway',py,['-c',h+fixture('authorization.py')],entry='python',env={'BC_NONCE':l.nonce,'BC_NATS_PASSWORD':broker_pw})
        l.wait(lambda:l.check(h+"assert js('gateway',8000,'/health')['ready']; print('BC01D_PASS')"))
    step('scoped_credential',credential)
    def submit(token,suffix,value,code):
        l.check(h+'''token,nonce,suffix,value,code=sys.argv[1:]; code=int(code)
r=js('gateway',8000,'/execute','POST',{'id':nonce+suffix,'value':int(value)},{'X-Fixture-Token':token},(code,))
assert r==({'accepted':True,'seq':1} if code==202 else {'accepted':False}), 'COMP05_GATEWAY_RESPONSE'; print('BC01D_PASS')''',[token,l.nonce,suffix,str(value),str(code)])
    def authorized():
        submit('', '-missing', 7,403); submit('invalid-fixture-token','-invalid',7,403); submit(l.token,'-approved',7,202)
    step('authorized_submission',authorized)
    def commit():
        out=l.py(h+'''c=NATS('nats',sys.argv[1]); m=c.request('$JS.API.STREAM.MSG.GET.BC',b'{"seq":1}')['message']; c.close(); print(base64.b64decode(m['data']).decode())''',[broker_pw])
        event=json.loads(out); assert event=={'id':l.nonce+'-approved','value':7},'COMP05_EVENT_IDENTITY'
        sql(f"INSERT INTO bc_results VALUES ('{event['id']}',{event['value']*6})")
        assert sql('SELECT id,value FROM bc_results')==l.nonce+'-approved|42'
    step('independent_sql_commit',commit)
    def revoke():
        l.check(h+'''root,t=sys.argv[1:]; http('bao',8200,'/v1/auth/token/revoke','POST',{'token':t},{'X-Vault-Token':root},(200,204)); http('bao',8200,'/v1/secret/data/bc_command',headers={'X-Vault-Token':t},expected=(403,)); print('BC01D_PASS')''',[l.pw,l.token])
        submit(l.token,'-revoked',999,403)
        l.check(h+'''c=NATS('nats',sys.argv[1]); state=c.request('$JS.API.STREAM.INFO.BC',b'{}')['state']; c.close(); assert state['messages']==1 and state['last_seq']==1,'COMP05_UNAUTHORIZED_EVENT'; print('BC01D_PASS')''',[broker_pw])
        assert sql('SELECT id,value FROM bc_results')==l.nonce+'-approved|42','COMP05_UNAUTHORIZED_MUTATION'
    step('revocation_no_mutation',revoke)


def comp06(l,step):
    l.r['composition_scope']='Isolated anonymous MQTT and metrics; Node-RED flow-local in-memory deduplication by sequence; no claim of exactly-once delivery, durable deduplication or physical-device authentication.'
    l.service('mqtt',l.image('mosquitto'),['-ec',"printf 'listener 1883 0.0.0.0\nallow_anonymous true\n' >/tmp/bc.conf; exec mosquitto -c /tmp/bc.conf"],entry='/bin/sh',mem='128m')
    start_c(l,'node-red','flow')
    prom=l.image('prometheus'); conf=l.volume('prom-config'); l.config(conf,'prometheus.yml','global:\n  scrape_interval: 1s\n  scrape_timeout: 1s\nscrape_configs:\n  - job_name: bc-flow\n    static_configs:\n      - targets: ["flow:1880"]\n')
    l.service('prom',prom,['--config.file=/fixture/prometheus.yml','--storage.tsdb.path=/prometheus'],mounts=[conf+':/fixture:ro',l.volume('prom')+':/prometheus'],mem='384m')
    code=helpers(mqtt=True)+fixture('telemetry.py')
    def op(mode): l.check(code,[mode,l.nonce])
    def publish():
        l.wait(lambda:l.check(helpers()+"assert isinstance(js('flow',1880,'/flows'),list); print('BC01D_PASS')"))
        op('deploy'); l.wait(lambda:op('zero'))
        op('ready'); l.wait(lambda:op('ready_flow')); op('zero'); op('first')
    step('measurement_publish',publish)
    step('flow_transform',lambda:l.wait(lambda:op('first_flow')))
    step('prometheus_scrape',lambda:l.wait(lambda:op('first_metrics')))
    def duplicate():
        op('duplicate'); l.wait(lambda:op('duplicate_flow'))
        op('second'); l.wait(lambda:op('final_flow')); l.wait(lambda:op('final_metrics'))
    step('duplicate_policy',duplicate)


def comp07(l,step):
    l.r['composition_scope']='Quiescent single-writer logical recovery point; actual PostgreSQL dump plus fetched SeaweedFS bytes backed up by encrypted Restic repository; destructive test restricted to fresh labelled resources, not distributed atomic snapshot or disaster recovery certification.'
    pg,sql=postgres(l,l.pw); start_c(l,'seaweedfs','sea'); restic=l.image('restic')
    stage=l.volume('stage'); repo=l.volume('repo'); restore=l.volume('restore'); code=fixture('recovery.py'); password=secrets.token_hex(24)
    expected=(b'BC\x00\xff'+l.nonce.encode()+bytes(range(256)))*17
    digest=hashlib.sha256(expected).hexdigest(); row=f'{l.nonce}|{digest}|{len(expected)}'
    def artifact(mode,args=(),mounts=()): return l.py(code,[mode,l.nonce,*args],mounts=mounts)
    def rest(args,mounts=()): return l.run(restic,args,entry='restic',env={'RESTIC_REPOSITORY':'/repo','RESTIC_PASSWORD':password},mounts=[repo+':/repo',*mounts],timeout=120)
    def metadata(): return sql('SELECT id,sha256,bytes FROM bc_artifacts ORDER BY id')
    def persist():
        l.wait(lambda:artifact('ready')); l.wait(lambda:sql('SELECT 1'))
        assert artifact('write')==digest
        sql(f"CREATE TABLE bc_artifacts (id text PRIMARY KEY,sha256 text NOT NULL,bytes integer NOT NULL); INSERT INTO bc_artifacts VALUES ('{l.nonce}','{digest}',{len(expected)})")
        assert metadata()==row
    step('persist_identity',persist)
    def backup():
        assert metadata()==row
        dump=l.run(pg,['-h','pg','-U','bc','-d','bc','--no-owner','--no-privileges','--table','public.bc_artifacts'],entry='pg_dump',env={'PGPASSWORD':l.pw})
        assert 'CREATE TABLE public.bc_artifacts' in dump and l.nonce in dump
        artifact('stage',[digest,dump],mounts=[stage+':/work'])
        assert metadata()==row and artifact('read')==digest
        rest(['init']); rest(['backup','/work','--tag',l.nonce],mounts=[stage+':/work:ro'])
        snapshots=json.loads(rest(['snapshots','--json','--tag',l.nonce])); assert len(snapshots)==1 and snapshots[0]['paths']==['/work']
        l.snapshot=snapshots[0]['id']; rest(['check'])
    step('consistent_backup',backup)
    def destroy():
        sql('DROP TABLE bc_artifacts'); assert sql("SELECT to_regclass('public.bc_artifacts') IS NULL")=='t'
        artifact('delete')
        l.py('import pathlib; p=pathlib.Path("/work"); [x.unlink() for x in p.iterdir()]; assert not list(p.iterdir())',mounts=[stage+':/work'])
    step('destroy_source',destroy)
    def recover():
        rest(['restore',l.snapshot,'--target','/restore'],mounts=[restore+':/restore'])
        dump=artifact('rehydrate',mounts=[restore+':/restore:ro'])
        l.run(pg,['-h','pg','-U','bc','-d','bc','-v','ON_ERROR_STOP=1'],entry='psql',env={'PGPASSWORD':l.pw},stdin=dump+'\n')
        assert metadata()==row and artifact('read')==digest,'COMP07_RESTORE_MISMATCH'
    step('restore_and_verify',recover)


FUNCTIONS={n:globals()[n] for n in COMPOSITIONS}
