"""Independent MQTT publishers and HTTP metric verifiers."""
mode,nonce=sys.argv[1:]
if mode=='deploy':
    assert isinstance(js('flow',1880,'/flows'),list)
    fn='''let p=msg.payload;
if (typeof p === 'string' || Buffer.isBuffer(p)) { try {p=JSON.parse(p.toString());} catch(e){return null;} }
if (!p || p.nonce !== NONCE) return null;
// A retained control message traverses the exact measurement subscription without changing metrics.
if (p.kind === 'ready') {flow.set('bc_mqtt_ready',true); return null;}
if (!Number.isInteger(p.seq) || !Number.isInteger(p.value)) return null;
let s=flow.get('bc_state') || {seen:{},count:0,duplicates:0,total:0,last:0};
if (s.seen[p.seq]) { s.duplicates++; } else { s.seen[p.seq]=true; s.count++; s.total+=p.value*2; s.last=p.value*2; }
flow.set('bc_state',s); return null;'''.replace('NONCE',json.dumps(nonce))
    metrics='''let s=flow.get('bc_state') || {count:0,duplicates:0,total:0,last:0};
msg.headers={'Content-Type':'text/plain; version=0.0.4'};
msg.payload='bc_measurements_total '+s.count+'\\n'+'bc_duplicates_total '+s.duplicates+'\\n'+'bc_transformed_sum '+s.total+'\\n'+'bc_transformed_last '+s.last+'\\n';return msg;'''
    ready='''msg.payload={ready:flow.get('bc_mqtt_ready')===true}; return msg;'''
    nodes=[{'id':'tab','type':'tab','label':'BC telemetry'},
           {'id':'bc_mqtt_config','type':'mqtt-broker','name':'fixture','broker':'mqtt','port':'1883','clientid':'bc-flow-'+nonce,'autoConnect':True,'usetls':False,'protocolVersion':'4','keepalive':30,'cleansession':True,'birthTopic':'','closeTopic':'','willTopic':''},
           {'id':'input','type':'mqtt in','z':'tab','topic':'bc/measurement/'+nonce,'qos':'1','datatype':'json','inputs':0,'broker':'bc_mqtt_config','nl':False,'rap':True,'rh':0,'wires':[['transform']]},
           {'id':'transform','type':'function','z':'tab','func':fn,'outputs':1,'wires':[[]]},
           {'id':'metrics_in','type':'http in','z':'tab','url':'/metrics','method':'get','wires':[['metrics']]},
           {'id':'metrics','type':'function','z':'tab','func':metrics,'outputs':1,'wires':[['response']]},
           {'id':'ready_in','type':'http in','z':'tab','url':'/bc-ready','method':'get','wires':[['ready_fn']]},
           {'id':'ready_fn','type':'function','z':'tab','func':ready,'outputs':1,'wires':[['response']]},
           {'id':'response','type':'http response','z':'tab','wires':[]}]
    # Explicit visual/runtime node shape; config nodes remain global.
    for i,node in enumerate(nodes):
        if node.get('z')=='tab': node.update(x=120+120*(i%4),y=80+80*(i//4))
    http('flow',1880,'/flows','POST',nodes,{'Node-RED-Deployment-Type':'full'},(200,204))
elif mode=='ready_flow':
    assert js('flow',1880,'/bc-ready')=={'ready':True}, 'COMP06_MQTT_HANDSHAKE_MISSING'
elif mode in ('ready','first','duplicate','second'):
    seq,val=(2,8) if mode=='second' else (1,7)
    payload={'nonce':nonce,'kind':'ready'} if mode=='ready' else {'nonce':nonce,'seq':seq,'value':val}
    with socket.create_connection(('mqtt',1883),5) as sock:
        sock.settimeout(5)
        with sock.makefile('rb') as f:
            mqtt_packet(sock,0x10,b'\x00\x04MQTT\x04\x02\x00\x1e'+mqtt_text(uuid.uuid4().hex.encode()))
            assert mqtt_read(f)==(0x20,b'\x00\x00')
            mqtt_packet(sock,0x33 if mode=='ready' else 0x32,mqtt_text(('bc/measurement/'+nonce).encode())+b'\x00\x01'+json.dumps(payload).encode())
            assert mqtt_read(f)==(0x40,b'\x00\x01')
            mqtt_packet(sock,0xe0,b'')
elif mode in ('zero','first_flow','duplicate_flow','final_flow','first_metrics','final_metrics'):
    expected=(0,0,0,0) if mode=='zero' else (1,0,14,14) if mode.startswith('first') else (1,1,14,14) if mode=='duplicate_flow' else (2,1,30,16)
    names=('bc_measurements_total','bc_duplicates_total','bc_transformed_sum','bc_transformed_last')
    if mode.endswith('metrics'):
        # All four values must be from one evaluation, not four independent scrape times.
        query='{__name__=~"'+ '|'.join(names)+'",job="bc-flow"}'
        r=js('prom',9090,'/api/v1/query?'+urllib.parse.urlencode({'query':query}))
        assert r['status']=='success'
        observed={x['metric']['__name__']:float(x['value'][1]) for x in r['data']['result']}
        assert len(r['data']['result'])==4, 'COMP06_PROMETHEUS_SERIES_MISSING'
    else:
        observed={k:float(v) for k,v in (line.split() for line in http('flow',1880,'/metrics').decode().splitlines())}
    assert set(observed)==set(names), 'COMP06_METRIC_SERIES_MISMATCH'
    if mode=='first_flow':
        assert observed[names[0]]!=0, 'COMP06_MEASUREMENT_NOT_RECEIVED'
    for name,value,code in zip(names,expected,('COMP06_COUNT_MISMATCH','COMP06_DUPLICATE_MISMATCH','COMP06_SUM_MISMATCH','COMP06_LAST_MISMATCH')):
        assert observed[name]==value, code
else: raise ValueError('unknown mode')
print('BC01D_PASS')
