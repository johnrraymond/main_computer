# Executed after the BC01 wire clients in a disposable Python container.
import urllib.request, urllib.error, urllib.parse, time, struct, concurrent.futures
import base64, json, socket, sys, uuid

class HTTPStatusMismatch(AssertionError):
    def __init__(self, status): self.status = status

def http(host,port,path,method='GET',data=None,headers=None,expected=(200,)):
    h=dict(headers or {})
    if isinstance(data,(dict,list)):
        data=json.dumps(data).encode(); h.setdefault('Content-Type','application/json')
    elif isinstance(data,str): data=data.encode()
    req=urllib.request.Request(f'http://{host}:{port}'+path,data=data,headers=h,method=method)
    try:
        with urllib.request.urlopen(req,timeout=25 if port==3000 else 8) as r: status=r.status; body=r.read()
    except urllib.error.HTTPError as e: status=e.code; body=e.read()
    if status not in expected: raise HTTPStatusMismatch(status)
    return body

def js(*args,**kw): return json.loads(http(*args,**kw))
def basic(user,pw): return {'Authorization':'Basic '+base64.b64encode((user+':'+pw).encode()).decode()}
def wait_for(fn):
    deadline=time.monotonic()+12
    while time.monotonic()<deadline:
        if fn(): return
        time.sleep(.2)
    raise TimeoutError('asynchronous result not visible')

def web_work(kind,host,pw,action,nonce):
    if kind=='rabbitmq':
        h=basic('bc',pw)
        def api(path,method='GET',data=None,expected=(200,)): return http(host,15672,'/api'+path,method,data,h,expected)
        queue='/queues/%2F/bc_fixture'; get={'count':1,'ackmode':'ack_requeue_true','encoding':'auto','truncate':5000}
        if action=='ready': assert json.loads(api('/overview'))['rabbitmq_version']
        elif action=='write':
            api(queue,'PUT',{'durable':True,'auto_delete':False,'arguments':{}},(201,204))
            assert json.loads(api('/exchanges/%2F/amq.default/publish','POST',{'properties':{'delivery_mode':2},'routing_key':'bc_fixture','payload':nonce,'payload_encoding':'string'}))['routed'] is True
        elif action=='read':
            r=json.loads(api(queue+'/get','POST',get)); assert len(r)==1 and r[0]['payload']==nonce
        elif action=='deny': http(host,15672,'/api'+queue,'GET',headers=basic('bc','wrong'+pw),expected=(401,403))
    elif kind=='qdrant':
        h={'api-key':pw}; path='/collections/bc_fixture'
        def api(p,method='GET',data=None): return js(host,6333,p,method,data,h)
        if action=='ready': assert 'collections' in api('/collections')['result']
        elif action=='write':
            assert api(path,'PUT',{'vectors':{'size':3,'distance':'Cosine'}})['result'] is True
            assert api(path+'/points?wait=true','PUT',{'points':[{'id':1,'vector':[1,0,0],'payload':{'v':nonce}},{'id':2,'vector':[0,1,0],'payload':{'v':'other'}}]})['status']=='ok'
        elif action=='read':
            r=api(path+'/points/search','POST',{'vector':[1,0,0],'limit':1,'with_payload':True})['result']; assert len(r)==1 and r[0]['id']==1 and r[0]['payload']['v']==nonce
        elif action=='deny': http(host,6333,path,expected=(401,403))
    elif kind=='meilisearch':
        h={'Authorization':'Bearer '+pw}
        def api(p,method='GET',data=None,expected=(200,)): return js(host,7700,p,method,data,h,expected)
        def task(t):
            def done():
                r=api('/tasks/'+str(t['taskUid'])); assert r['status'] not in ('failed','canceled'); return r['status']=='succeeded'
            wait_for(done)
        if action=='ready': assert api('/indexes')['results'] is not None
        elif action=='write': task(api('/indexes/bc_fixture/documents?primaryKey=id','POST',[{'id':1,'text':'quasar '+nonce},{'id':2,'text':'pulsar other'}],(202,)))
        elif action=='read':
            r=api('/indexes/bc_fixture/search','POST',{'q':nonce})['hits']; assert len(r)==1 and r[0]['id']==1 and nonce in r[0]['text']
        elif action=='deny': http(host,7700,'/indexes/bc_fixture/documents',expected=(401,403))
    elif kind=='typesense':
        h={'X-TYPESENSE-API-KEY':pw}
        def api(p,method='GET',data=None,expected=(200,)): return js(host,8108,p,method,data,h,expected)
        p='/collections/bc_fixture'
        if action=='ready': assert isinstance(api('/collections'),list)
        elif action=='write':
            api('/collections','POST',{'name':'bc_fixture','fields':[{'name':'text','type':'string'}]},(201,))
            for i,t in [('1','quasar '+nonce),('2','pulsar other')]: api(p+'/documents','POST',{'id':i,'text':t},(201,))
        elif action=='read':
            r=api(p+'/documents/search?'+urllib.parse.urlencode({'q':nonce,'query_by':'text'})); assert r['found']==1 and r['hits'][0]['document']['id']=='1'
        elif action=='deny': http(host,8108,p+'/documents/1',expected=(401,403))
    elif kind=='neo4j':
        h=basic('neo4j',pw); path='/db/neo4j/tx/commit'
        def query(q,params=None):
            r=js(host,7474,path,'POST',{'statements':[{'statement':q,'parameters':params or {}}]},h); assert not r['errors']; return r['results'][0]['data']
        if action=='ready': assert query('RETURN 1 AS v')[0]['row']==[1]
        elif action=='write': query('CREATE (:BCFixture {v:$v})-[:RELATES_TO]->(:BCFixture {v:"target"})',{'v':nonce})
        elif action=='read': assert query('MATCH (a:BCFixture)-[:RELATES_TO]->(b:BCFixture) RETURN a.v,b.v')[0]['row']==[nonce,'target']
        elif action=='deny': http(host,7474,path,'POST',{'statements':[{'statement':'MATCH (n) RETURN n'}]},basic('neo4j','wrong'+pw),(401,403))
    elif kind=='oxigraph':
        def query(q): return js(host,7878,'/query','POST',q,{'Content-Type':'application/sparql-query','Accept':'application/sparql-results+json'})
        if action=='ready': assert query('ASK {}')['boolean'] is True
        elif action=='write': http(host,7878,'/update','POST',f'INSERT DATA {{ <urn:bc:a> <urn:bc:rel> <urn:bc:b> . <urn:bc:b> <urn:bc:value> "{nonce}" . }}',{'Content-Type':'application/sparql-update'},(200,204))
        elif action=='read': assert query('SELECT ?v WHERE { <urn:bc:a> <urn:bc:rel>/<urn:bc:value> ?v }')['results']['bindings'][0]['v']['value']==nonce
    elif kind=='clickhouse':
        h={'X-ClickHouse-User':'bc','X-ClickHouse-Key':pw}
        def sql(s): return http(host,8123,'/','POST',s,h).decode().strip()
        if action=='ready': assert sql('SELECT 1')=='1'
        elif action=='write':
            sql('CREATE TABLE bc_fixture (v String, n UInt32) ENGINE=MergeTree ORDER BY v'); sql(f"INSERT INTO bc_fixture VALUES ('{nonce}',2),('{nonce}',3),('other',10)")
        elif action=='read': assert sql(f"SELECT sum(n) FROM bc_fixture WHERE v='{nonce}'")=='5'
        elif action=='deny': http(host,8123,'/','POST','SELECT * FROM bc_fixture',{'X-ClickHouse-User':'bc','X-ClickHouse-Key':'wrong'+pw},(401,403))
    elif kind=='node-red':
        if action=='ready': assert isinstance(js(host,1880,'/flows'),list)
        elif action=='write':
            nodes=[{'id':'bc_tab','type':'tab','label':'BC fixture','disabled':False,'info':''},{'id':'bc_in','type':'http in','z':'bc_tab','name':'','url':'/bc-fixture','method':'get','wires':[['bc_fn']]},{'id':'bc_fn','type':'function','z':'bc_tab','name':'transform','func':f'msg.payload = {{nonce: "{nonce}", result: Number(msg.req.query.n) * 7}}; return msg;','outputs':1,'wires':[['bc_out']]},{'id':'bc_out','type':'http response','z':'bc_tab','name':'','statusCode':'','headers':{},'wires':[]}]
            http(host,1880,'/flows','POST',nodes,{'Node-RED-Deployment-Type':'full'},(200,204))
        elif action=='read':
            r=js(host,1880,'/bc-fixture?n=6'); assert r=={'nonce':nonce,'result':42}
    elif kind=='seaweedfs':
        path='/bc-fixture/fixture.txt'
        if action=='ready': assert isinstance(http(host,8888,'/?pretty=y',headers={'Accept':'application/json'}),bytes)
        elif action=='write': http(host,8888,path,'PUT',nonce,{'Content-Type':'text/plain'},(200,201,204))
        elif action=='read': assert http(host,8888,path).decode()==nonce
    elif kind=='openbao':
        h={'X-Vault-Token':pw}; path='/v1/secret/data/bc_fixture'
        if action=='ready': assert js(host,8200,'/v1/sys/health')['sealed'] is False
        elif action=='write': http(host,8200,path,'POST',{'data':{'v':nonce}},h,(200,204))
        elif action=='read': assert js(host,8200,path,headers=h)['data']['data']['v']==nonce
        elif action=='deny': http(host,8200,path,headers={'X-Vault-Token':'wrong'+pw},expected=(403,))
        elif action=='revoke':
            http(host,8200,'/v1/sys/policies/acl/bc_fixture','PUT',{'policy':'path "secret/data/bc_fixture" { capabilities = ["read"] }'},h,(200,204))
            t=js(host,8200,'/v1/auth/token/create','POST',{'policies':['bc_fixture'],'no_default_policy':True,'ttl':'5m'},h)['auth']['client_token']; th={'X-Vault-Token':t}
            assert js(host,8200,path,headers=th)['data']['data']['v']==nonce
            http(host,8200,path,'POST',{'data':{'v':'forbidden'}},th,(403,))
            http(host,8200,'/v1/auth/token/revoke','POST',{'token':t},h,(200,204)); http(host,8200,path,headers=th,expected=(403,))
    elif kind=='browserless':
        def execute(token,expected=(200,)):
            html=json.dumps('<div id="fixture">'+nonce+'</div>')
            code='export default async ({page}) => { await page.setContent('+html+'); const result = await page.evaluate(() => ({v: document.querySelector("#fixture").textContent,n:6*7})); return result; };' 
            return http(host,3000,'/chromium/function?'+urllib.parse.urlencode({'token':token}),'POST',code,{'Content-Type':'application/javascript'},expected)
        if action in ('ready','write','read'): assert json.loads(execute(pw))=={'v':nonce,'n':42}
        elif action=='deny': execute('wrong'+pw,(401,403))
    elif kind=='prometheus':
        def query(s): return js(host,9090,'/api/v1/query?'+urllib.parse.urlencode({'query':s}))
        if action=='ready': assert query('vector(1)')['status']=='success'
        elif action=='write': assert float(query('sum(vector(7) * 6)')['data']['result'][0]['value'][1])==42
        elif action=='read':
            # Independently query actual scrape telemetry, not just a health page.
            def observed(): return any(float(x['value'][1])==1 for x in query('up')['data']['result'])
            wait_for(observed)
    else: raise ValueError('Unknown web candidate')

def mqtt_packet(sock,typ,data):
    n=len(data); enc=b''
    while True:
        digit=n%128; n//=128; enc+=bytes([digit | (128 if n else 0)])
        if not n: break
    sock.sendall(bytes([typ])+enc+data)
def mqtt_read(f):
    def byte():
        v=f.read(1)
        if not v: raise EOFError()
        return v[0]
    typ=byte(); size=0; factor=1
    for _ in range(4):
        b=byte(); size+=(b&127)*factor
        if not b&128: break
        factor*=128
    else: raise ValueError('Malformed MQTT length')
    assert size<=1048576
    data=f.read(size); assert len(data)==size; return typ,data

def mqtt_text(s): return struct.pack('!H',len(s))+s

def mqtt_work(host,action,nonce):
    with socket.create_connection((host,1883),4) as sock:
        sock.settimeout(5)
        with sock.makefile('rb') as f:
            mqtt_packet(sock,0x10,b'\x00\x04MQTT\x04\x02\x00\x1e'+mqtt_text(uuid.uuid4().hex.encode()))
            assert mqtt_read(f)==(0x20,b'\x00\x00')
            topic=b'bc/fixture'
            if action=='write':
                mqtt_packet(sock,0x33,mqtt_text(topic)+b'\x00\x01'+nonce.encode()); assert mqtt_read(f)==(0x40,b'\x00\x01')
            elif action=='read':
                mqtt_packet(sock,0x82,b'\x00\x01'+mqtt_text(topic)+b'\x00'); assert mqtt_read(f)==(0x90,b'\x00\x01\x00')
                typ,data=mqtt_read(f); assert typ==0x31 and data==mqtt_text(topic)+nonce.encode()
            mqtt_packet(sock,0xe0,b'')

def nats_pub(c,subject,payload,reply=None):
    c.sock.sendall(f'PUB {subject}{" "+reply if reply else ""} {len(payload)}\r\n'.encode()+payload+b'\r\n')
def nats_sync(c):
    c.sock.sendall(b'PING\r\n'); assert c.line()==b'PONG'
def nats_sub(c,subject,sid=1):
    c.sock.sendall(f'SUB {subject} {sid}\r\n'.encode()); nats_sync(c)
def nats_msg(c):
    parts=c.line().split(); assert parts[0]==b'MSG'; n=int(parts[-1]); data=c.file.read(n); assert c.file.read(2)==b'\r\n'; return parts,data

def extended_work(kind,host,pw,action,nonce):
    if action in ('ready','append','read','deny'): return run(kind,host,pw,action,nonce)
    if kind=='nats':
        def req(s,d):
            c=NATS(host,pw)
            try: return c.request(s,json.dumps(d).encode())
            finally: c.close()
        if action in ('pubsub','request_reply'):
            a=NATS(host,pw); b=NATS(host,pw)
            try:
                nats_sub(a,'bc.live')
                if action=='request_reply': nats_sub(b,'bc.reply')
                nats_pub(b,'bc.live',nonce.encode(),'bc.reply' if action=='request_reply' else None); parts,body=nats_msg(a); assert body==nonce.encode()
                if action=='request_reply':
                    assert parts[3]==b'bc.reply'; nats_pub(a,'bc.reply',body+b':reply'); assert nats_msg(b)[1]==body+b':reply'
            finally: a.close(); b.close()
        elif action=='consumer_ack_redelivery':
            req('$JS.API.CONSUMER.DURABLE.CREATE.BC.C1',{'stream_name':'BC','config':{'durable_name':'C1','ack_policy':'explicit','ack_wait':200000000,'deliver_policy':'all'}})
            def pull(ack=False):
                c=NATS(host,pw)
                try:
                    nats_sub(c,'bc.pull'); nats_pub(c,'$JS.API.CONSUMER.MSG.NEXT.BC.C1',b'{"batch":1,"expires":3000000000}','bc.pull'); parts,data=nats_msg(c); assert data==(nonce+':1').encode()
                    reply=parts[3].decode(); assert reply.startswith('$JS.ACK.'); deliveries=int(reply.split('.')[-5]);
                    if ack: nats_pub(c,reply,b'+ACK'); nats_sync(c)
                    return deliveries
                finally: c.close()
            assert pull()==1; time.sleep(.35); assert pull(True)>=2
            def acked(): return req('$JS.API.CONSUMER.INFO.BC.C1',{})['num_ack_pending']==0
            wait_for(acked)
        elif action=='concurrent_producers':
            req('$JS.API.STREAM.CREATE.BC2',{'name':'BC2','subjects':['bc.parallel'],'storage':'file'})
            def send(i):
                c=NATS(host,pw)
                try: return c.request('bc.parallel',f'{nonce}:{i}'.encode())['seq']
                finally: c.close()
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool: seq=list(pool.map(send,range(10)))
            assert sorted(seq)==list(range(1,11)); payloads={base64.b64decode(req('$JS.API.STREAM.MSG.GET.BC2',{'seq':i})['message']['data']).decode() for i in seq}; assert payloads=={f'{nonce}:{i}' for i in range(10)}
        else: raise ValueError('Unsupported NATS check')
    else:
        def r(*args):
            c=RESP(host,pw)
            try: return c.call(*args)
            finally: c.close()
        if action in ('pubsub','request_reply'):
            a=RESP(host,pw); b=RESP(host,pw)
            try:
                assert a.call('SUBSCRIBE','bc.live')==['subscribe','bc.live',1]
                if action=='request_reply': assert b.call('SUBSCRIBE','bc.reply')==['subscribe','bc.reply',1]
                assert r('PUBLISH','bc.live',nonce)==1; assert a.read()==['message','bc.live',nonce]
                if action=='request_reply': assert r('PUBLISH','bc.reply',nonce+':reply')==1; assert b.read()==['message','bc.reply',nonce+':reply']
            finally: a.close(); b.close()
        elif action=='consumer_ack_redelivery':
            assert r('XGROUP','CREATE','bc.events','bcgroup','0')=='OK'
            x=r('XREADGROUP','GROUP','bcgroup','a','COUNT',1,'STREAMS','bc.events','>'); assert x==[['bc.events',[['1-0',['body',nonce+':1']]]]]
            assert r('XCLAIM','bc.events','bcgroup','b',0,'1-0')==[['1-0',['body',nonce+':1']]]; assert r('XACK','bc.events','bcgroup','1-0')==1; assert r('XPENDING','bc.events','bcgroup')[0]==0
        elif action=='atomic_state_transition':
            assert r('SET','bc.cas','old')=='OK'; a=RESP(host,pw)
            try:
                assert a.call('WATCH','bc.cas')=='OK'; assert r('SET','bc.cas','new')=='OK'; assert a.call('MULTI')=='OK'; assert a.call('SET','bc.cas','bad')=='QUEUED'; assert a.call('EXEC') is None; assert r('GET','bc.cas')=='new'
            finally: a.close()
        elif action=='concurrent_producers':
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool: ids=list(pool.map(lambda i:r('XADD','bc.parallel','*','body',f'{nonce}:{i}'),range(10)))
            assert len(set(ids))==10; assert {x[1][1] for x in r('XRANGE','bc.parallel','-','+')}=={f'{nonce}:{i}' for i in range(10)}
        else: raise ValueError('Unsupported Redis check')

if __name__=='__main__':
    try:
        kind,host,action,nonce=sys.argv[1:]; pw=sys.stdin.readline().strip()
        if kind in ('nats','redis','valkey'): extended_work(kind,host,pw,action,nonce)
        elif kind=='mosquitto': mqtt_work(host,action,nonce)
        else: web_work(kind,host,pw,action,nonce)
        print('BC01_PROBE_PASS')
    except Exception as e:
        reason={'TimeoutError':'TIMEOUT','ConnectionRefusedError':'CONNECTION_REFUSED','gaierror':'DNS_ERROR','EOFError':'TRUNCATED_PROTOCOL','AssertionError':'ASSERTION_FAILED','RuntimeError':'PROTOCOL_ERROR','JSONDecodeError':'INVALID_JSON','URLError':'CONNECTION_REFUSED'}.get(type(e).__name__,'OTHER_ERROR')
        if isinstance(e, HTTPStatusMismatch): reason='HTTP_STATUS_'+str(e.status)
        elif isinstance(e, urllib.error.URLError):
            reason = {ConnectionRefusedError:'CONNECTION_REFUSED', TimeoutError:'TIMEOUT', socket.gaierror:'DNS_ERROR'}.get(type(e.reason),'OTHER_ERROR')
        print('BC01_PROBE_FAIL '+reason); sys.exit(1)
