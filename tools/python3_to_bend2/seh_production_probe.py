"""Appended to bound/relay probes. One independent case per disposable server."""


def ws(port,path='/v1/seh/slh'):
    # The Python relay allows tunnel messages larger than 1 MiB after
    # base64 expansion. Do not confuse a probe's own receive cap with a
    # server failure. The fixed oracle supports up to 2 MiB + 8192 bytes.
    options={'proxy':None} if 'proxy' in inspect.signature(connect).parameters else {}
    return connect(f'ws://127.0.0.1:{port}{path}',open_timeout=5,close_timeout=2,max_size=2*1024*1024+8192,**options)


def require_upstream(tunnel,sid,payload):
    import hashlib
    actual=relay_receive(tunnel)
    expected=base64.b64encode(payload).decode('ascii')
    if actual=={'op':'data','id':sid,'data':expected}:return
    data=actual.get('data') if isinstance(actual,dict) else None
    # Diagnostic only: preserve the exact equality gate and avoid dumping
    # large payloads or private application content into a report.
    detail={'op':actual.get('op') if isinstance(actual,dict) else None,
            'id_matches':isinstance(actual,dict) and actual.get('id')==sid,
            'expected_length':len(expected),'actual_length':len(data) if isinstance(data,str) else None,
            'expected_sha256':hashlib.sha256(expected.encode('ascii')).hexdigest(),
            'actual_sha256':hashlib.sha256(data.encode('utf-8')).hexdigest() if isinstance(data,str) else None}
    raise RuntimeError('upstream mismatch: '+json.dumps(detail,sort_keys=True))


def bound_endurance(port,key,rounds):
    """Keep one authenticated tunnel and two streams live through repeated
    large allocations, HTTP churn and bidirectional transfers. A candidate
    must demonstrate active GC separately, not just pass these payload tests.
    """
    from contextlib import ExitStack
    size=1024*1024
    with ws(port) as tunnel, ExitStack() as stack:
        tunnel.send(proof(key,challenge(tunnel,set())));accepted(tunnel)
        eventually(port,True)
        clients=[relay_open(tunnel,port,stack) for _ in range(2)]
        require(clients[0][1]!=clients[1][1],'duplicate persistent stream')
        for _,sid in clients:relay_send(tunnel,op='authenticated',id=sid)
        # Separate the persistent stream from transient stream churn, and
        # verify both streams still carry their own data after every burst.
        for i in range(rounds):
            for j in range(24):
                status,body=http(port,'/readyz')
                require(status==200 and json.loads(body)['slh_connected'],'bound readiness lost during endurance')
            client,sid=clients[i%2]
            payload=(bytes(range(256))*4096) if i%2==0 else (bytes(reversed(range(256)))*4096)
            client.send([payload[:size//2],payload[size//2:]] if i%3==0 else payload)
            require_upstream(tunnel,sid,payload)
            relay_send(tunnel,op='data',id=sid,data=base64.b64encode(payload).decode('ascii'))
            require(client.recv(timeout=20)==payload,'bound endurance downstream mismatch')
            other,oid=clients[1-i%2];marker=('survivor-'+str(i)).encode('ascii')
            other.send(marker);require_upstream(tunnel,oid,marker)
            relay_send(tunnel,op='data',id=oid,data=base64.b64encode(marker).decode('ascii'))
            require(other.recv(timeout=8)==marker,'persistent survivor corrupted')
            with ExitStack() as transient:
                peer,pid=relay_open(tunnel,port,transient)
                relay_send(tunnel,op='authenticated',id=pid)
                peer.send(b'churn');require_upstream(tunnel,pid,b'churn')
                peer.close();require(relay_receive(tunnel)=={'op':'close','id':pid},'transient stream cleanup failed')
        for client,sid in clients:
            client.close();require(relay_receive(tunnel)=={'op':'close','id':sid},'persistent stream cleanup failed')
        eventually(port,True)
    eventually(port,False)
    return {'rounds':rounds,'max_payload_bytes':size,'health_requests':rounds*24,
            'bidirectional_payload_roundtrips':rounds*2,'transient_streams':rounds,'persistent_streams':2,
            'tunnel_continuity':True,'cleanup':True}


def oversized_frame(port,key):
    from contextlib import ExitStack
    with ws(port) as tunnel, ExitStack() as stack:
        tunnel.send(proof(key,challenge(tunnel,set())));accepted(tunnel);eventually(port,True)
        bad,sid=relay_open(tunnel,port,stack);good,oid=relay_open(tunnel,port,stack)
        for ident in (sid,oid):relay_send(tunnel,op='authenticated',id=ident)
        # A decoded payload larger than MAX_FRAME must retire only its stream.
        relay_send(tunnel,op='data',id=sid,data=base64.b64encode(b'x'*(1024*1024+1)).decode('ascii'))
        require(closed(bad)==[1008,'INVALID_STREAM_FRAME'],'oversize refusal mismatch')
        require(relay_receive(tunnel)=={'op':'close','id':sid},'oversize cleanup mismatch')
        good.send(b'survive');require_upstream(tunnel,oid,b'survive')
        relay_send(tunnel,op='data',id=oid,data='c3Vydml2ZQ==')
        require(good.recv(timeout=8)==b'survive','oversize contaminated another stream')
        eventually(port,True)
    return {'oversize_refused':True,'survivor':True,'isolated':True}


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
            require_upstream(tunnel,sid,payload)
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


def capacity_reuse(port,key,count,rounds=3):
    """Exercise full admission repeatedly on the same authenticated tunnel.

    This distinguishes reclaimed capacity from a one-time larger allocation.
    Preserve the application's refusal boundary and test every admitted stream.
    """
    from contextlib import ExitStack
    seen=set()
    with ws(port) as tunnel:
        tunnel.send(proof(key,challenge(tunnel,set())));accepted(tunnel)
        eventually(port,True)
        for cycle in range(rounds):
            with ExitStack() as stack:
                clients=[]
                for index in range(count):
                    try:
                        client,sid=relay_open(tunnel,port,stack)
                        require(sid not in seen,'stream ID reused');seen.add(sid)
                        clients.append((client,sid))
                        relay_send(tunnel,op='authenticated',id=sid)
                    except Exception as exc:
                        raise RuntimeError(f'capacity cycle {cycle+1}, admission {index+1}/{count}: {exc}') from exc
                with ws(port,'/v1/seh/client') as extra:
                    require(closed(extra)==[1013,'SLH_UNAVAILABLE_OR_BUSY'],'active admission limit changed')
                for index,(client,sid) in enumerate(clients):
                    marker=f'{cycle}:{index}'.encode('ascii')
                    client.send(marker);require_upstream(tunnel,sid,marker)
                    relay_send(tunnel,op='data',id=sid,data=base64.b64encode(marker).decode('ascii'))
                    require(client.recv(timeout=8)==marker,'full-capacity downstream mismatch')
                for client,sid in clients:
                    client.close();require(relay_receive(tunnel)=={'op':'close','id':sid},'full-capacity cleanup mismatch')
                eventually(port,True)
    eventually(port,False)
    return {'streams':count,'rounds':rounds,'unique_streams':len(seen),
            'overflow_refused':True,'bidirectional_routing':True,'cleanup':True,'tunnel_continuity':True}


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
    if case=='bound_endurance': return bound_endurance(port,key,limit)
    if case=='oversized_frame': return oversized_frame(port,key)
    if case=='extended_frame': roundtrip(port,key,65536); return {'matched':True,'bytes':65536}
    if case=='pending_capacity': return capacity(port,key,limit,pending=True)
    if case=='stream_capacity': return capacity(port,key,limit)
    if case=='lab_isolation': return lab_isolation(port,key)
    if case=='listener_endurance':
        for _ in range(limit): require(http(port,'/healthz')[0]==200,'listener stopped')
        return {'requests':limit}
    raise ValueError('unknown case')
