"""Appended to the independent production probe. No server implementation here."""


def ws(port,path='/v1/seh/slh'):
    # Equal wire treatment: the reference normally negotiates compression,
    # while the native candidate doesn't. Neither may compress this workload.
    options={'proxy':None} if 'proxy' in inspect.signature(connect).parameters else {}
    return connect(f'ws://127.0.0.1:{port}{path}',open_timeout=5,close_timeout=2,
                   max_size=2*1024*1024+8192,compression=None,**options)


def profile_probe(port,private_pem,size,streams,rounds):
    import random
    import statistics
    import threading
    from contextlib import ExitStack
    key=serialization.load_pem_private_key(private_pem.encode('ascii'),password=None)
    eventually(port,False)
    # Deterministic, noncompressible, stream/sequence-specific bytes. All
    # payload preparation is outside the measured interval.
    rng=random.Random(53917)
    payloads=[[rng.randbytes(size) for _ in range(rounds+1)] for _ in range(streams)]
    encoded=[[base64.b64encode(p).decode('ascii') for p in items] for items in payloads]
    with ws(port) as tunnel, ExitStack() as stack:
        tunnel.send(proof(key,challenge(tunnel,set()))); accepted(tunnel)
        eventually(port,True)
        connections=[]; ids=[]
        for _ in range(streams):
            client,sid=relay_open(tunnel,port,stack)
            require(sid not in ids,'duplicate stream ID')
            connections.append(client); ids.append(sid)
            relay_send(tunnel,op='authenticated',id=sid)
        # Warm up and prove routing on every stream before timing. This also
        # avoids counting authentication and stream creation in RTT.
        for i,client in enumerate(connections):
            client.send(payloads[i][0])
            require(relay_receive(tunnel)=={'op':'data','id':ids[i],'data':encoded[i][0]},'warmup upstream mismatch')
            relay_send(tunnel,op='data',id=ids[i],data=encoded[i][0])
            require(client.recv(timeout=20)==payloads[i][0],'warmup downstream mismatch')
        index={sid:i for i,sid in enumerate(ids)}
        sequence=[1]*streams
        barrier=threading.Barrier(streams+1,timeout=15)
        def worker(i):
            samples=[]; client=connections[i]
            barrier.wait()
            for n in range(1,rounds+1):
                tick=time.perf_counter_ns()
                client.send(payloads[i][n])
                require(client.recv(timeout=20)==payloads[i][n],'downstream mismatch')
                samples.append((time.perf_counter_ns()-tick)/1e6)
            return samples
        with ThreadPoolExecutor(max_workers=streams) as pool:
            futures=[pool.submit(worker,i) for i in range(streams)]
            start=time.perf_counter_ns(); barrier.wait()
            for _ in range(streams*rounds):
                frame=relay_receive(tunnel)
                require(frame.get('id') in index,'unknown stream')
                i=index[frame['id']]; n=sequence[i]
                require(n<=rounds and frame=={'op':'data','id':ids[i],'data':encoded[i][n]},'upstream mismatch or FIFO violation')
                relay_send(tunnel,op='data',id=ids[i],data=encoded[i][n]); sequence[i]+=1
            timings=[t for f in futures for t in f.result(timeout=25)]
            elapsed=(time.perf_counter_ns()-start)/1e9
        require(sequence==[rounds+1]*streams,'missing messages')
        for client,sid in zip(connections,ids):
            client.close()
            require(relay_receive(tunnel)=={'op':'close','id':sid},'missing stream close')
    eventually(port,False)
    count=streams*rounds
    return {'payload_bytes':size,'streams':streams,'rounds_per_stream':rounds,'verified_roundtrips':count,
            'payload_bytes_total':2*size*count,'seconds':elapsed,
            'aggregate_payload_bytes_per_second':2*size*count/max(elapsed,1e-9),
            'median_roundtrip_ms':statistics.median(timings),
            'p95_roundtrip_ms':sorted(timings)[(95*len(timings)+99)//100-1],
            'max_roundtrip_ms':max(timings),'compression':False}


def profile_idle_probe(port,private_pem,release_path=None):
    # Keep both sides of the alternating poll loops alive, without sending
    # application traffic during the actual sampling interval.
    from contextlib import ExitStack
    key=serialization.load_pem_private_key(private_pem.encode('ascii'),password=None)
    eventually(port,False)
    with ws(port) as tunnel, ExitStack() as stack:
        tunnel.send(proof(key,challenge(tunnel,set()))); accepted(tunnel)
        eventually(port,True)
        client,sid=relay_open(tunnel,port,stack)
        relay_send(tunnel,op='authenticated',id=sid)
        relay_send(tunnel,op='data',id=sid,data='eA==')
        require(client.recv(timeout=8)==b'x','idle stream not active')
        print('PROFILE_IDLE_READY',flush=True)
        if release_path is None:
            time.sleep(8)
        else:
            # Host releases the authenticated idle window only after sampling.
            # Bounded waiting also ensures a dead harness cannot hang the probe.
            from pathlib import Path
            deadline=time.monotonic()+60
            while not Path(release_path).exists():
                if time.monotonic()>=deadline:raise RuntimeError('idle release deadline')
                time.sleep(.05)
        print('PROFILE_IDLE_END',flush=True)
        client.close()
        require(relay_receive(tunnel)=={'op':'close','id':sid},'idle stream close missing')
    eventually(port,False)
    print('PROFILE_IDLE_COMPLETE',flush=True)
