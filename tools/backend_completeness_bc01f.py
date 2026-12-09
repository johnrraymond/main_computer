"""BC01F workloads. All inputs synthetic; use BC01D's isolated Lab and cleanup.
Library cases certify the library in a disposable runtime, not a managed service.
"""
from __future__ import annotations
import json
from pathlib import Path

FIX=Path(__file__).with_name('backend_completeness_bc01f_fixtures')
IMAGES={'pgvector':'pgvector/pgvector:0.8.7-pg17-trixie','loki':'grafana/loki:3.4.2'}
SDK={
 'arrow-flight':('python','RUN pip install --no-cache-dir pyarrow==19.0.1'),
 'automerge':('node','WORKDIR /app\nRUN npm install --no-audit --no-fund --save-exact @automerge/automerge@3.0.0'),
 'einsteinpy':('python','RUN pip install --no-cache-dir einsteinpy==0.4.0 numpy==1.26.4 sympy==1.13.3'),
 'langgraph':('python','RUN pip install --no-cache-dir langgraph==0.3.34 langgraph-checkpoint-sqlite==2.0.6'),
}
CASES={
 'pgvector':('knowledge',('vector_insert','nearest_order_distance','filtered_search','restart_search','unauthorized_sql')),
 'arrow-flight':('analytics',('typed_upload','independent_stream','invalid_ticket')),
 'automerge':('collaboration',('divergent_edits','merge_ab','merge_ba','duplicate_and_reopen')),
 'loki':('observability',('labelled_ingestion','exact_query','time_filter','tenant_isolation','restart_query')),
 'einsteinpy':('simulation',('analytic_reference','parameter_change','invalid_input_guard')),
 'langgraph':('intelligence',('interrupt_persist','independent_resume','idempotent_effect_fixture','thread_isolation')),
}

def fixture(name): return (FIX/name).read_text(encoding='utf-8')

def pgvector(l,step):
    img=l.image('pgvector'); l.service('db',img,env={'POSTGRES_USER':'bc','POSTGRES_PASSWORD':l.pw,'POSTGRES_DB':'bc'},mounts=[l.volume('db')+':/var/lib/postgresql/data'],mem='768m')
    def sql(q,pw=None):
        return l.run(img,['-h','db','-U','bc','-d','bc','-v','ON_ERROR_STOP=1','-At','-c',q],entry='psql',env={'PGPASSWORD':l.pw if pw is None else pw,'PGCONNECT_TIMEOUT':'5'})
    def seed():
        l.wait(lambda:sql('SELECT 1'))
        sql("CREATE EXTENSION vector; CREATE TABLE fixture (id text PRIMARY KEY, category text, embedding vector(3)); INSERT INTO fixture VALUES ('a','x','[1,0,0]'),('b','y','[2,0,0]'),('c','x','[4,0,0]');")
    query="SELECT id || ':' || round((embedding <-> '[1,0,0]')::numeric, 2) FROM fixture"
    def order(): assert sql(query+" ORDER BY embedding <-> '[1,0,0]' ").splitlines()==['a:0.00','b:1.00','c:3.00']
    def filtered(): assert sql(query+" WHERE category='x' ORDER BY embedding <-> '[1,0,0]'").splitlines()==['a:0.00','c:3.00']
    def restart(): l.restart('db',True); l.wait(lambda:sql('SELECT 1')); order(); filtered()
    def denied():
        # Independent client captures stderr only inside the disposable container;
        # test specific authentication failure, never arbitrary command failure.
        # The postgres image has psql and shell, but no Python. Use shell with fixed grep predicates.
        out=l.run(img,['-ec',"if PGPASSWORD=wrong-fixture-password PGCONNECT_TIMEOUT=5 psql -h db -U bc -d bc -At -c 'SELECT id FROM fixture' >/tmp/bc-out 2>/tmp/bc-err; then exit 1; fi; test ! -s /tmp/bc-out; grep -qi 'password authentication failed' /tmp/bc-err; echo BC01D_PASS"],entry='/bin/sh')
        assert out.splitlines()[-1]=='BC01D_PASS'; order()
    for n,f in [('vector_insert',seed),('nearest_order_distance',order),('filtered_search',filtered),('restart_search',restart),('unauthorized_sql',denied)]: step(n,f)

def arrow_flight(l,step):
    l.r['transport_scope']='Anonymous isolated Flight transport; ticket validation is not authentication; server memory is not durable storage'
    img=l.sdk('arrow-flight'); code=fixture('arrow_fixture.py'); l.service('flight',img,['-c',code,'serve',l.nonce],entry='python',mem='512m')
    def op(mode): l.check(code,[mode,l.nonce],image=img)
    step('typed_upload',lambda:l.wait(lambda:op('put'))); step('independent_stream',lambda:op('get')); step('invalid_ticket',lambda:op('invalid'))

def automerge(l,step):
    img=l.sdk('automerge'); v=l.volume('docs'); code=fixture('automerge.cjs')
    def op(mode):
        out=l.run(img,['-e',code,mode,l.nonce],entry='node',mounts=[v+':/data']); assert out.splitlines()[-1]=='BC01D_PASS'
    step('divergent_edits',lambda:[op(m) for m in ('seed','left','right')]);
    for check,mode in [('merge_ab','ab'),('merge_ba','ba'),('duplicate_and_reopen','duplicate')]: step(check,lambda m=mode:op(m))

def loki(l,step):
    img=l.image('loki'); data=l.volume('data'); conf=l.volume('config'); l.config(conf,'loki.yaml',fixture('loki.yaml'))
    # Default image uses non-root UID; make just our empty disposable volume writable.
    l.py('import os; os.chmod("/data",0o777)',mounts=[data+':/data'])
    l.service('loki',img,['-config.file=/fixture/loki.yaml'],mounts=[conf+':/fixture:ro',data+':/loki'],mem='768m',pids='512')
    code=fixture('loki_fixture.py'); ts=l.py('import time; print(time.time_ns()-5_000_000_000)')
    l.r['observability_scope']='Tenant-header separation and persisted logs on one node; tenant headers are not authenticated identities'
    def op(mode): l.check(code,[mode,l.nonce,ts])
    step('labelled_ingestion',lambda:l.wait(lambda:op('write')))
    step('exact_query',lambda:l.wait(lambda:op('query')))
    step('time_filter',lambda:op('time'))
    step('tenant_isolation',lambda:op('tenant'))
    def restart(): l.restart('loki'); l.wait(lambda:op('query'),180)
    step('restart_query',restart)

def einsteinpy(l,step):
    img=l.sdk('einsteinpy'); code=fixture('einsteinpy_fixture.py')
    for check,mode in [('analytic_reference','reference'),('parameter_change','change'),('invalid_input_guard','invalid')]: step(check,lambda m=mode:l.check(code,[m],image=img,timeout=120))
    l.r['scientific_scope']='Schwarzschild exterior in geometric units; fixture domain guard, not a claim of library-wide input validation'

def langgraph(l,step):
    img=l.sdk('langgraph'); v=l.volume('checkpoint'); code=fixture('langgraph_fixture.py')
    for check,mode in [('interrupt_persist','start'),('independent_resume','resume'),('idempotent_effect_fixture','retry'),('thread_isolation','isolate')]: step(check,lambda m=mode:l.check(code,[m,l.nonce],image=img,mounts=[v+':/data']))
    l.r['execution_scope']='SQLite checkpointer; deterministic graph; idempotency supplied by explicit unique-key effect fixture, not a universal exactly-once guarantee'

FUNCTIONS={name:globals()[name.replace('-','_')] for name in CASES}

COMPOSITIONS={'comp03':('browser_to_search_to_vector',('browser_acquire','index_with_provenance','independent_retrieval','mismatched_identity_rejected'))}

def comp03(l,step):
    from tools import backend_completeness_bc01c as c
    py=l.image('python'); browser=l.image('browserless'); meili=l.image('meilisearch'); qdrant=l.image('qdrant')
    l.service('source',py,['-c',fixture('web_fixture.py'),l.nonce],entry='python')
    for key,img,alias in [('browserless',browser,'browser'),('meilisearch',meili,'meili'),('qdrant',qdrant,'qdrant')]:
        _,_,mem,mount,args,env,_=c.SPECS[key]
        l.service(alias,img,[x.format(password=l.pw,engine=alias) for x in args],env={k:v.format(password=l.pw,engine=alias) for k,v in env.items()},mounts=[l.volume(alias)+':'+mount],mem=mem,extra=['--shm-size','512m'] if alias=='browser' else ())
    code=fixture('comp03_fixture.py')
    def acquire():
        l.wait(lambda:l.check(code,['ready',l.pw,l.nonce,'{}']))
        l.acquired=json.loads(l.py(code,['acquire',l.pw,l.nonce,'{}'],timeout=90)); assert l.acquired['source']=='http://source:8000/' and l.nonce in l.acquired['text']
    def run(mode): l.check(code,[mode,l.pw,l.nonce,json.dumps(l.acquired)],timeout=90)
    step('browser_acquire',acquire); step('index_with_provenance',lambda:run('index')); step('independent_retrieval',lambda:run('retrieve')); step('mismatched_identity_rejected',lambda:run('mismatch'))
    l.r['composition_scope']='Deterministic three-dimensional term-count vectors; provenance checked by bridge fixture; no neural embedding or global internet claim'

FUNCTIONS['comp03']=comp03
IMAGES.update(browserless='ghcr.io/browserless/chromium:latest',meilisearch='getmeili/meilisearch:v1.15.2',qdrant='qdrant/qdrant:v1.14.1')
