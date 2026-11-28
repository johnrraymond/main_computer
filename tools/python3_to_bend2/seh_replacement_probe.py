"""Append to the existing independent probes; never imported by the service.

All results are observations of the wire, with volatile IDs/timings excluded
from equality comparisons. Test only disposable identities and connections.
"""


def replacement_connect(tunnel,key):
    tunnel.send(proof(key,challenge(tunnel,set())))
    accepted(tunnel)


def replacement_open_authenticated(tunnel,port,stack,purpose='worker'):
    client,sid=relay_open(tunnel,port,stack,purpose)
    # The ordered downstream data frame is a barrier: the server must process
    # the preceding authenticated frame before it can deliver this byte.
    # Do not open the next stream while the pending counter is still in flight.
    relay_send(tunnel,op='authenticated',id=sid)
    relay_send(tunnel,op='data',id=sid,data='eA==')
    require(client.recv(timeout=8)==b'x','authentication barrier failed')
    return client,sid


def replacement_capacity(port,key,count,purpose):
    from contextlib import ExitStack
    with ws(port) as tunnel, ExitStack() as stack:
        replacement_connect(tunnel,key); eventually(port,True)
        connections=[]
        for i in range(count):
            try:
                conn,sid=replacement_open_authenticated(tunnel,port,stack,purpose)
                require(sid not in {s for _,s in connections},'duplicate stream ID')
                connections.append((conn,sid))
            except Exception as exc:
                raise RuntimeError(f'{purpose} capacity: admitted {len(connections)}/{count}: {exc}') from None
        path='/v1/seh/admin' if purpose=='admin' else '/v1/seh/client'
        with ws(port,path) as extra:
            require(closed(extra)==[1013,'SLH_UNAVAILABLE_OR_BUSY'],'over-limit stream not refused')
        # Every stream must still be routable, not merely the last stream.
        for i,(conn,sid) in enumerate(connections):
            payload=bytes([i%256,255,0]); encoded=base64.b64encode(payload).decode('ascii')
            conn.send(payload)
            require(relay_receive(tunnel)=={'op':'data','id':sid,'data':encoded},'capacity upstream mismatch')
            relay_send(tunnel,op='data',id=sid,data=encoded)
            require(conn.recv(timeout=8)==payload,'capacity downstream mismatch')
        for conn,sid in connections:
            conn.close(); require(relay_receive(tunnel)=={'op':'close','id':sid},'capacity close missing')
        conn,sid=replacement_open_authenticated(tunnel,port,stack,purpose)
        conn.close(); require(relay_receive(tunnel)=={'op':'close','id':sid},'capacity reuse failed')
    eventually(port,False)
    return {'admitted':count,'over_limit_refused':True,'all_routed':True,'slot_reused':True}


def replacement_unbound(port):
    eventually(port,False)
    health=http(port,'/healthz'); ready=http(port,'/readyz')
    expected={'service':'main_computer.seh','live':True,'bound':False,'ready':False}
    require(health[0]==200 and json.loads(health[1])==expected,'unbound health mismatch')
    require(ready[0]==503 and json.loads(ready[1])==expected,'unbound readiness mismatch')
    for path in ('/v1/seh/slh','/v1/seh/client','/v1/seh/admin','/unknown','/v1/seh/lab/slh/id/'+'a'*32):
        with ws(port,path) as conn:
            require(closed(conn)==[1008,'SEH_NOT_BOUND'],'unbound accepted '+path)
    require(http(port,'/healthz')==health,'unbound listener not healthy after refusals')
    return {'health':health,'ready':ready,'refused_routes':5}


def replacement_lab_capacity(port,key,count):
    from contextlib import ExitStack
    with ExitStack() as stack:
        labs=[]
        for i in range(count+1):
            lid=f'{i+1:032x}'
            tunnel=stack.enter_context(ws(port,'/v1/seh/lab/slh/id/'+lid))
            raw=tunnel.recv(timeout=5); msg=json.loads(raw); st=msg['statement']
            require(msg.get('type')=='seh.auth.challenge' and st.get('lab_id')==lid and st.get('version')==2 and st.get('action')=='seh.slh.connect','lab challenge scope mismatch')
            tunnel.send(proof(key,st))
            if i==count:
                require(closed(tunnel)==[1008,'LAB_TUNNEL_UNAVAILABLE'],'lab limit not enforced')
            else:
                accepted(tunnel); labs.append((lid,tunnel))
        # Lab-only availability must not advertise primary readiness.
        eventually(port,False)
        for i,(lid,tunnel) in enumerate(labs):
            conn=stack.enter_context(ws(port,'/v1/seh/lab/client/id/'+lid))
            opened=relay_receive(tunnel); require(opened.get('op')=='open','lab open missing')
            sid=opened['id']; payload=bytes([i+1,0,255]); encoded=base64.b64encode(payload).decode('ascii')
            relay_send(tunnel,op='authenticated',id=sid)
            conn.send(payload); require(relay_receive(tunnel)=={'op':'data','id':sid,'data':encoded},'lab upstream mismatch')
            relay_send(tunnel,op='data',id=sid,data=encoded)
            require(conn.recv(timeout=8)==payload,'lab downstream mismatch')
            for other_lid,other in labs:
                if other_lid!=lid:
                    try: other.recv(timeout=.15)
                    except TimeoutError: pass
                    else: raise RuntimeError('cross-lab traffic')
            conn.close(); require(relay_receive(tunnel)=={'op':'close','id':sid},'lab cleanup missing')
    return {'lab_tunnels':count,'over_limit_refused':True,'isolated':True,'primary_not_ready':True}


def replacement_expiry(port,key,seconds,purpose):
    from contextlib import ExitStack
    with ws(port) as tunnel, ExitStack() as stack:
        replacement_connect(tunnel,key); eventually(port,True)
        survivor,sid=replacement_open_authenticated(tunnel,port,stack)
        start=time.monotonic(); pending,pid=relay_open(tunnel,port,stack,purpose)
        try:
            pending.recv(timeout=seconds+12)
        except ConnectionClosed as exc:
            require(exc.rcvd is not None and [exc.rcvd.code,exc.rcvd.reason]==[1008,'AUTH_TIMEOUT'],'wrong preauth expiry')
        else: raise RuntimeError('pending stream did not expire')
        require(seconds-2<=time.monotonic()-start<=seconds+12,'preauth deadline mismatch')
        require(relay_receive(tunnel)=={'op':'close','id':pid},'expiry did not retire stream')
        relay_send(tunnel,op='data',id=sid,data='eA==')
        require(survivor.recv(timeout=8)==b'x','expiry affected authenticated survivor')
        survivor.close(); require(relay_receive(tunnel)=={'op':'close','id':sid},'survivor cleanup missing')
    return {'expiry_seconds':seconds,'survivor':True,'retired':True}


def replacement_oversize(port,key,limit):
    from contextlib import ExitStack
    with ws(port) as tunnel, ExitStack() as stack:
        replacement_connect(tunnel,key); eventually(port,True)
        bad,a=replacement_open_authenticated(tunnel,port,stack)
        good,b=replacement_open_authenticated(tunnel,port,stack)
        relay_send(tunnel,op='data',id=a,data=base64.b64encode(b'x'*(limit+1)).decode('ascii'))
        require(closed(bad)==[1008,'INVALID_STREAM_FRAME'],'oversize payload not refused')
        require(relay_receive(tunnel)=={'op':'close','id':a},'oversize stream not retired')
        relay_send(tunnel,op='data',id=b,data='eA==')
        require(good.recv(timeout=8)==b'x','oversize affected another stream')
        good.close(); require(relay_receive(tunnel)=={'op':'close','id':b},'survivor cleanup missing')
    return {'oversize_rejected':True,'survivor':True}


def replacement_probe(port,private_pem,case,limit):
    if case=='unbound': return replacement_unbound(port)
    key=serialization.load_pem_private_key(private_pem.encode('ascii'),password=None)
    eventually(port,False)
    if case=='stream_capacity': return replacement_capacity(port,key,limit,'worker')
    if case=='admin_capacity': return replacement_capacity(port,key,limit,'admin')
    if case=='lab_capacity': return replacement_lab_capacity(port,key,limit)
    if case=='lab_capabilities':
        result=http(port,'/lab-capabilities')
        require(result[0]==200 and json.loads(result[1])=={'service':'main_computer.seh','isolated_lab_channels':True,'production_tunnel_untouched':True},'lab capability contract mismatch')
        return {'lab_capabilities':True}
    if case=='worker_expiry': return replacement_expiry(port,key,limit,'worker')
    if case=='admin_expiry': return replacement_expiry(port,key,limit,'admin')
    if case=='oversize_downstream': return replacement_oversize(port,key,limit)
    if case=='runtime_port':
        with ws(port) as tunnel:
            replacement_connect(tunnel,key); eventually(port,True)
        eventually(port,False)
        return {'port':port,'bound':True}
    if case=='large_frame_endurance':
        # Real payloads under a continuous connection, not just open/close.
        data=profile_probe(port,private_pem,limit,1,24)
        return {'verified_roundtrips':data['verified_roundtrips'],'bytes':data['payload_bytes']}
    return production_probe(port,private_pem,case,limit)
