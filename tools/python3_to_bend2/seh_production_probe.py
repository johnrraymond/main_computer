"""Appended to bound/relay probes. One independent case per disposable server."""


def ws(port,path='/v1/seh/slh'):
    # The Python relay allows tunnel messages larger than 1 MiB after
    # base64 expansion. Do not confuse a probe's own receive cap with a
    # server failure. The fixed oracle supports up to 2 MiB + 8192 bytes.
    options={'proxy':None} if 'proxy' in inspect.signature(connect).parameters else {}
    return connect(f'ws://127.0.0.1:{port}{path}',open_timeout=5,close_timeout=2,max_size=2*1024*1024+8192,**options)


def roundtrip(port,key,size,*,fragmented=False,rounds=1):
    from contextlib import ExitStack
    import statistics
    payload=(bytes(range(256))*((size+255)//256))[:size]
    timings=[]
    with ws(port) as tunnel, ExitStack() as stack:
        tunnel.send(proof(key,challenge(tunnel,set()))); accepted(tunnel)
        eventually(port,True)
        client,sid=relay_open(tunnel,port,stack)
        relay_send(tunnel,op='authenticated',id=sid)
        start=time.monotonic()
        for _ in range(rounds):
            tick=time.monotonic()
            client.send([payload[:size//2],payload[size//2:]] if fragmented else payload)
            require(relay_receive(tunnel)=={'op':'data','id':sid,'data':base64.b64encode(payload).decode('ascii')},'upstream mismatch')
            reply=json.dumps({'op':'data','id':sid,'data':base64.b64encode(payload).decode('ascii')},sort_keys=True,separators=(',',':'))
            tunnel.send([reply[:len(reply)//2],reply[len(reply)//2:]] if fragmented else reply)
            require(client.recv(timeout=20)==payload,'downstream mismatch')
            timings.append(time.monotonic()-tick)
        elapsed=time.monotonic()-start
        client.close(); require(relay_receive(tunnel)=={'op':'close','id':sid},'missing close')
    return {'rounds':rounds,'payload_bytes':size,'seconds':elapsed,
            'aggregate_payload_bytes_per_second':2*size*rounds/max(elapsed,1e-9),
            'median_roundtrip_ms':statistics.median(timings)*1000,
            'p95_roundtrip_ms':sorted(timings)[max(0,(95*len(timings)+99)//100-1)]*1000}


def capacity(port,key,count,pending=False):
    from contextlib import ExitStack
    with ws(port) as tunnel, ExitStack() as stack:
        tunnel.send(proof(key,challenge(tunnel,set()))); accepted(tunnel)
        eventually(port,True)
        ids=set()
        for _ in range(count):
            client,sid=relay_open(tunnel,port,stack)
            require(sid not in ids,'duplicate id'); ids.add(sid)
            if not pending: relay_send(tunnel,op='authenticated',id=sid)
        if pending:
            with ws(port,'/v1/seh/client') as extra:
                require(closed(extra)==[1013,'SLH_UNAVAILABLE_OR_BUSY'],'pending admission mismatch')
        else:
            # Verify actual routing on the last stream, not only handshake count.
            relay_send(tunnel,op='data',id=sid,data='eA==')
            require(client.recv(timeout=8)==b'x','last stream unavailable')
    return {'streams':len(ids)}


def lab_isolation(port,key):
    from contextlib import ExitStack
    identifier='a'*32
    with ws(port) as primary, ExitStack() as stack:
        primary.send(proof(key,challenge(primary,set()))); accepted(primary)
        eventually(port,True)
        lab=stack.enter_context(ws(port,'/v1/seh/lab/slh/id/'+identifier))
        raw=lab.recv(timeout=5); msg=json.loads(raw)
        st=msg['statement']; require(st.get('lab_id')==identifier and st.get('action')=='seh.slh.connect','lab challenge mismatch')
        lab.send(proof(key,st)); accepted(lab)
        worker=stack.enter_context(ws(port,'/v1/seh/lab/client/id/'+identifier))
        opened=relay_receive(lab); require(opened['op']=='open','lab open missing')
        sid=opened['id']; relay_send(lab,op='authenticated',id=sid)
        worker.send(b'lab'); require(relay_receive(lab)=={'op':'data','id':sid,'data':'bGFi'},'lab upstream mismatch')
        relay_send(lab,op='data',id=sid,data='bGFi'); require(worker.recv(timeout=8)==b'lab','lab downstream mismatch')
        try: primary.recv(timeout=.25)
        except TimeoutError: pass
        else: raise RuntimeError('lab traffic leaked into primary')
        eventually(port,True)
    return {'isolated':True}


def production_probe(port,private_pem,case,limit):
    key=serialization.load_pem_private_key(private_pem.encode('ascii'),password=None)
    eventually(port,False)
    if case=='regression': return relay_observe(port,key)
    if case=='benchmark': return roundtrip(port,key,1024,rounds=40)
    if case=='fragmentation': roundtrip(port,key,2048,fragmented=True); return {'matched':True}
    if case=='max_frame': roundtrip(port,key,limit); return {'matched':True,'bytes':limit}
    if case=='extended_frame': roundtrip(port,key,65536); return {'matched':True,'bytes':65536}
    if case=='pending_capacity': return capacity(port,key,limit,pending=True)
    if case=='stream_capacity': return capacity(port,key,limit)
    if case=='lab_isolation': return lab_isolation(port,key)
    if case=='listener_endurance':
        for _ in range(limit): require(http(port,'/healthz')[0]==200,'listener stopped')
        return {'requests':limit}
    raise ValueError('unknown case')
