"""Guest driver: Linux-only, no network beyond its disposable loopback.
Native binaries are direct subprocesses. Python is only the independent peer.
"""
from __future__ import annotations
import contextlib
from collections import Counter
import base64
import socket
import importlib.util
from concurrent.futures import ThreadPoolExecutor
import hashlib
from http import client as http_client
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import threading
import traceback
import uuid

OUT=Path('/out'); WORK=Path('/work'); INPUT=Path('/inputs'); RELEASE=Path('/release')
REPORT={'status':'INCOMPLETE','production_promotion':False,'gates':{},'processes':[]}
MSK_DIAGNOSTIC='MSK_EXTENDED_DEADLINE_180S_NOT_CERTIFICATION'

def msk_timeout():
    return 180 if REPORT.get('diagnostic_profile')==MSK_DIAGNOSTIC else 20



def log(*args):print('NATIVE LAB',*args,flush=True)
def require(cond,msg):
    if not cond:raise RuntimeError(msg)
def save():
    p=OUT/'report.tmp';p.write_text(json.dumps(REPORT,indent=2,sort_keys=True)+'\n',encoding='utf8');p.replace(OUT/'report.json')
def fingerprint(p):
    h=hashlib.sha256();size=0
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b);size+=len(b)
    return [size,h.hexdigest()]

def gate(name,fn):
    log(name,'BEGIN');t=time.monotonic();REPORT['gates'][name]={'status':'RUNNING'};save()
    try:
        data=fn();REPORT['gates'][name]={'status':'PASS','detail':data}
    except Exception as exc:
        REPORT['gates'][name]={'status':'FAIL','diagnostic':f'{type(exc).__name__}: {exc}','traceback':traceback.format_exc()[-12000:]}
    REPORT['gates'][name]['seconds']=round(time.monotonic()-t,3);save();log(name,REPORT['gates'][name]['status'])
    if REPORT['gates'][name]['status']=='FAIL':log(REPORT['gates'][name]['diagnostic'])
    return REPORT['gates'][name]['status']=='PASS'

def blocked(name,why):
    REPORT['gates'][name]={'status':'BLOCKED','reason':why};save();log(name,'BLOCKED',why)

def inputs(lane):
    data=json.loads((INPUT/'input-manifest.json').read_text())
    REPORT['source_revision']=data['source_revision'];REPORT['release_assets']=data['release_assets']
    if 'artifact_provenance' in data:REPORT['artifact_provenance']=data['artifact_provenance']
    if 'diagnostic_profile' in data:
        require(lane=='combined' and data['diagnostic_profile']==MSK_DIAGNOSTIC and data.get('artifact_provenance',{}).get('kind')=='LOCAL_UNPUBLISHED_FULL_SLH_CANDIDATE','Unexpected diagnostic profile')
        REPORT['diagnostic_profile']=MSK_DIAGNOSTIC
        REPORT['msk_timeout_seconds']=msk_timeout()
    for rel,digest in data['source_and_peer_sha256'].items():
        if rel.startswith('peer:'):continue # hashes of host-side original compiler probes, not mounted
        p=INPUT/rel.removeprefix('generated:') if rel.startswith('generated:') else INPUT/'source'/rel
        require(fingerprint(p)[1]==digest,'Source or peer input mismatch '+rel)
    for name,expected in data['release_assets'].items():
        require(fingerprint(RELEASE/name)==expected,'Published asset mismatch '+name)
    names=['seh','stable-hub'] if lane=='combined' else [lane]
    targets={}
    for service in names:
        name=service+'-linux-x86_64';target=WORK/name
        shutil.copyfile(RELEASE/name,target);target.chmod(0o500)
        require(fingerprint(target)==data['release_assets'][name],'Executable copy mismatch')
        targets[service]=target
    return targets


def clean_env():
    # Container environment only. No host env inheritance, proxies, credentials,
    # Temporal, or external runtime configuration. Exact peer source path.
    return {'PATH':os.environ['PATH'],'HOME':str(WORK),'PYTHONPATH':str(INPUT/'source'),
            'PYTHONDONTWRITEBYTECODE':'1','PYTHONUNBUFFERED':'1','LANG':'C.UTF-8',
            'LD_LIBRARY_PATH':'/usr/lib','FDB_API_VERSION':'740'}


def native_stable_hub_argv(binary, topology, hub_id, port):
    # The native argparse primitive reads /proc/self/cmdline, not Bend's
    # filtered argv. Runtime switches are not Stable Hub application flags.
    return [str(binary),'--topology',str(topology),'--hub-id',hub_id,
            '--bind-host','127.0.0.1','--bind-port',str(port)]


def native_stable_hub_env():
    env=clean_env()
    # Existing compiler runtime diagnostics; no changes to the ELF, limits,
    # or collector policy. Do not enable for peers or other services.
    env['PY3_SERVICE_FAILURE_TRACE']='1'
    env['PY3_SERVICE_EXCEPTION_TRACE']='1'
    if REPORT.get('diagnostic_profile')==MSK_DIAGNOSTIC:env['PY3_SERVICE_GC_TRACE']='1'
    return env


def native_failure_trace(path):
    # Retain only the runtime's failure marker, not arbitrary process output.
    # Bounded read even if a failing service has emitted large logs.
    with path.open('rb') as f:
        f.seek(max(0,path.stat().st_size-65536))
        tail=f.read(65536).decode('utf8',errors='replace')
    return [line[:2048] for line in tail.splitlines()
            if line.startswith(('PY3_SERVICE_PRIMITIVE_FAILURE ', 'PY3_SERVICE_PRIMITIVE_CONTEXT '))][-40:]


def native_exception_trace(path, offset):
    # Request-scoped metadata only; keep the raw logs in the existing run.
    # The native trace is bounded independently. Record if the excerpt is
    # truncated so absence of evidence is not mistaken for absence of errors.
    end=path.stat().st_size
    limit=262144
    start=max(offset,end-limit)
    with path.open('rb') as f:
        f.seek(start);tail=f.read(limit).decode('utf8',errors='replace')
    lines=[line[:2048] for line in tail.splitlines() if line.startswith((
        'PY3_SERVICE_EXCEPTION ', 'PY3_SERVICE_EXCEPTION_CONTEXT ',
        'PY3_SERVICE_EXCEPTION_TRACE_LIMIT '))]
    return {'lines':lines[-180:], 'truncated':start>offset or len(lines)>180}


# Only diagnostic mode changes the native cwd, so the driver cannot overwrite
# another hub's relative bridge-trace.jsonl. All service paths are absolute.
# No raw mailbox payload or signed request is copied into the report.
TRACE_LIMIT = 64 * 1024 * 1024

def thread_cpu(pid):
    rows={}
    for path in (Path('/proc')/str(pid)/'task').glob('*/stat'):
        try:
            fields=path.read_text().rsplit(')',1)[1].split()
            rows[path.parent.name]={'cpu_seconds':(int(fields[11])+int(fields[12]))/os.sysconf('SC_CLK_TCK'), 'state':fields[0]}
        except (OSError, ValueError, IndexError):continue
    return rows


def trace_size(path):
    try:return path.stat().st_size
    except FileNotFoundError:return 0


def bridge_summary(path, start, end):
    # Byte ranges come from gate boundary samples. Bound processing and report
    # any omitted bytes, malformed lines, or boundary partial records explicitly.
    events=Counter();targets={};bad=0;partial=0;peak=0;read=0
    if end<start:return {'error':'trace shrank','start':start,'end':end}
    if end==start:return {'bytes':0,'events':{},'targets':[],'truncated':False}
    cap=min(end-start,TRACE_LIMIT)
    try:
        with path.open('rb') as f:
            if start:
                f.seek(start-1);partial=int(f.read(1)!=b'\n')
            f.seek(start)
            while read<cap:
                line=f.readline(min(cap-read,4096));read+=len(line)
                if not line:break
                if partial and read==len(line):continue
                if not line.endswith(b'\n'):
                    partial+=1;continue
                try:
                    row=json.loads(line);event=row['event'];target=int(row['target']);owner=int(row['to']);source=int(row['from']);pending=int(row['pending'])
                    if event not in ('submit','claim','reply','collect'):raise ValueError('unknown event')
                    events[event]+=1;peak=max(peak,pending)
                    targets.setdefault((target,source,owner),Counter())[event]+=1
                except (ValueError, KeyError, TypeError):bad+=1
    except OSError as exc:return {'error':type(exc).__name__,'bytes':end-start}
    return {'bytes':end-start,'read_bytes':read,'truncated':read<end-start,'partial_records':partial,'malformed_records':bad,
            'events':dict(events),'peak_pending_observed':peak,
            'targets':[{'target':k[0],'from':k[1],'to':k[2],**dict(v)} for k,v in sorted(targets.items(),key=lambda kv:(-kv[1]['submit'],kv[0]))]}


def diagnostic_bridge(processes, samples):
    result={}
    for p in processes:
        a=samples[0]['hubs'].get(p.name,{});b=samples[-1]['hubs'].get(p.name,{})
        if 'bridge_bytes' not in a or 'bridge_bytes' not in b:continue
        result[p.name]=bridge_summary(p.cwd/'bridge-trace.jsonl',a['bridge_bytes'],b['bridge_bytes'])
    return result


def diagnostic_sample(processes, start):
    # Linux process-wide user/system ticks; no process arguments or secrets.
    sample={'elapsed_seconds':round(time.monotonic()-start,3),'hubs':{}}
    for p in processes:
        try:
            raw=(Path('/proc')/str(p.p.pid)/'stat').read_text()
            fields=raw.rsplit(')',1)[1].split()
            sample['hubs'][p.name]={'state':fields[0], 'cpu_seconds':(int(fields[11])+int(fields[12]))/os.sysconf('SC_CLK_TCK'),
                                  'stderr_bytes':(OUT/p.row['stderr']).stat().st_size,
                                  'threads':thread_cpu(p.p.pid),
                                  'bridge_bytes':trace_size(p.cwd/'bridge-trace.jsonl')}
        except (OSError, ValueError, IndexError, AttributeError) as exc:
            sample['hubs'][p.name]={'unavailable':type(exc).__name__}
    return sample


def sampled_gate(name,fn,processes):
    if REPORT.get('diagnostic_profile')!=MSK_DIAGNOSTIC:return gate(name,fn)
    start=time.monotonic();stop=threading.Event();samples=[diagnostic_sample(processes,start)]
    def monitor():
        while not stop.wait(2):
            samples.append(diagnostic_sample(processes,start))
    t=threading.Thread(target=monitor,daemon=True);t.start()
    try:return gate(name,fn)
    finally:
        stop.set();t.join();samples.append(diagnostic_sample(processes,start))
        REPORT['gates'][name]['diagnostic_samples']=samples
        REPORT['gates'][name]['bridge_activity']=diagnostic_bridge(processes,samples);save()


def traced_gate(name,fn,processes):
    offsets=[(p, (OUT/p.row['stderr']).stat().st_size) for p in processes]
    passed=sampled_gate(name,fn,processes)
    if not passed:
        evidence={}
        for p,offset in offsets:
            try:excerpt=native_exception_trace(OUT/p.row['stderr'],offset)
            except OSError as exc:excerpt={'lines':[], 'unavailable':type(exc).__name__}
            evidence[p.name]=excerpt
            for line in excerpt['lines']:log(p.name,line)
        REPORT['gates'][name]['native_exception_trace']=evidence;save()
    return passed


def peer(name,argv,timeout,extra=None):
    env=clean_env();env.update(extra or {})
    stdout=OUT/(name+'.stdout.log');stderr=OUT/(name+'.stderr.log')
    with stdout.open('wb') as out,stderr.open('wb') as err:
        p=subprocess.run([sys.executable,'-u',*map(str,argv)],cwd=WORK,env=env,stdout=out,stderr=err,timeout=timeout,check=False)
    require(p.returncode==0,f'Peer failed exit={p.returncode}; see {stderr.name}')
    return json.loads(stdout.read_text(encoding='utf8'))


def seh(binary):
    def unbound(requests):
        data=peer('seh-unbound-'+str(requests),[INPUT/'unbound.py',requests,binary],240 if requests else 60,
                  {'PY3_SEH_ACCEPT_GC_WITNESS':'1'} if requests else {})
        expected={'health':True,'readiness':True,'unbound_refusals':True,'close_handshake':True,'continuity':True}
        if requests:expected['endurance_requests']=requests
        require(all(data.get(k)==v for k,v in expected.items()),'Unbound probe contract failed')
        metrics={'gc_collections','gc_peak_sampled_bytes','gc_reclaimed_objects'} if requests else set()
        require(set(data)==set(expected)|metrics and all(type(data[k]) is int and data[k]>0 for k in metrics),'Unbound GC witness missing or unexpected result')
        return data
    gate('SEH_UNBOUND',lambda:unbound(0))
    gate('SEH_UNBOUND_ENDURANCE',lambda:unbound(4100))
    cases=[('regression',0),('extended_frame',0),('max_frame',1048576),('fragmentation',0),('lab_isolation',0),('oversized_frame',0),('pending_capacity',16),('stream_capacity',64),('bound_endurance',24),('auth_json_domain',0)]
    def bound(name,limit):
        data=peer('seh-'+name,[INPUT/'bound.py',binary,name,limit],360 if name=='bound_endurance' else 180)
        require(data.get('matched') is True and isinstance(data.get('reference'),dict) and data['reference']==data.get('candidate'),'Native/reference mismatch')
        if name=='bound_endurance':
            w=data.get('gc_witness',{});require(w.get('active_gc_collections',0)>=3 and w.get('active_gc_reclaimed_objects',0)>0,'Missing active collector evidence')
        return data
    for name,limit in cases:gate('SEH_'+name.upper(),lambda n=name,l=limit:bound(n,l))


class Owned:
    def __init__(self,name,args,env=None,expected=None):
        self.name=name;self.args=list(map(str,args));self.expected=expected;self.env=env or clean_env();self.p=None;self.files=[];self.cwd=WORK
    def start(self):
        log('START',self.name);seq=len(REPORT['processes']);name=f'{self.name}-{seq}'
        self.files=[(OUT/(name+'.stdout.log')).open('wb'),(OUT/(name+'.stderr.log')).open('wb')]
        if self.expected is not None and self.expected.name=='stable-hub-linux-x86_64' and REPORT.get('diagnostic_profile')==MSK_DIAGNOSTIC:
            self.cwd=WORK/'native-traces'/name;self.cwd.mkdir(parents=True,exist_ok=False)
        try:self.p=subprocess.Popen(self.args,cwd=self.cwd,env=self.env,stdout=self.files[0],stderr=self.files[1])
        except BaseException:
            for f in self.files:f.close()
            raise
        self.row={'name':self.name,'pid':self.p.pid,'argv':self.args,'stdout':name+'.stdout.log','stderr':name+'.stderr.log','cwd':str(self.cwd)};REPORT['processes'].append(self.row);save();return self
    def alive(self):
        if self.p is not None and self.p.poll() is not None and self.env.get('PY3_SERVICE_FAILURE_TRACE')=='1':
            try:
                trace=native_failure_trace(OUT/self.row['stderr'])
            except OSError:
                trace=[]
            self.row['native_primitive_failure_trace']=trace
            for line in trace:log(line)
            if not trace:log('NATIVE_PRIMITIVE_FAILURE_TRACE_NOT_OBSERVED',self.name)
            save()
        require(self.p is not None and self.p.poll() is None,f'{self.name} exited {self.p.returncode if self.p else "not started"}; see logs')
    def attest(self):
        self.alive();actual=Path('/proc')/str(self.p.pid)/'exe'
        require(actual.samefile(self.expected),'Serving process is not the reviewed ELF')
        expected=REPORT['release_assets'][self.expected.name]
        if 'native_executable_sha256' not in self.row:
            size,digest=fingerprint(actual)
            require([size,digest]==expected,'Serving process image differs')
            self.row['native_executable_sha256']=digest
        else:require(actual.stat().st_size==expected[0] and self.row['native_executable_sha256']==expected[1],'Serving process image differs')
        fields={'VmRSS','VmHWM','Threads'}
        self.row['proc_resource_sample']={k:v.strip() for line in (actual.parent/'status').read_text().splitlines() for k,sep,v in [line.partition(':')] if k in fields and sep}
        save()
        return self.row['native_executable_sha256']
    def stop(self):
        if self.p is not None:
            if self.p.poll() is None:
                self.p.terminate()
                try:self.p.wait(timeout=8)
                except subprocess.TimeoutExpired:self.p.kill();self.p.wait(timeout=5)
            self.row['exit']=self.p.returncode
            for f in self.files:f.close()
            self.p=None;save()


def http(port,path):
    c=http_client.HTTPConnection('127.0.0.1',port,timeout=5)
    try:c.request('GET',path);r=c.getresponse();return r.status,json.loads(r.read(2*1024*1024))
    finally:c.close()


def wait_hub(proc,port,hub_id,cluster):
    deadline=time.monotonic()+90;last='no response'
    while time.monotonic()<deadline:
        proc.alive()
        try:
            code,data=http(port,'/health');last=str((code,data))[:1000]
            if code==200 and data.get('ok') is True:
                require(data.get('service')=='main_computer.stable_hub' and data.get('hub_id')==hub_id and data.get('cluster_id')==cluster and data.get('temporal',{}).get('configured') is False,'Wrong Hub health identity')
                code,identity=http(port,'/api/hub/v1/hub-identity')
                require(code==200 and identity.get('hub_id')==hub_id and identity.get('cluster_id')==cluster and identity.get('network',{}).get('network_kind')=='smoke','Wrong Hub public identity')
                return {'health':data,'identity':identity,'native_sha256':proc.attest()}
        except (OSError,http_client.HTTPException,ValueError) as exc:last=str(exc)
        time.sleep(.5)
    raise RuntimeError(f'{hub_id} readiness timeout; last={last}')


def create_lab_cluster(cluster_file):
    # FDB description permits underscores; the ID permits only alphanumerics.
    # Generate once per disposable cluster, never rewrite on a restart.
    cluster_file.parent.mkdir(parents=True, exist_ok=True)
    connection = f'native_lab:{uuid.uuid4().hex[:8]}@127.0.0.1:4500\n'
    with cluster_file.open('x', encoding='ascii', newline='\n') as stream:
        stream.write(connection)
    (OUT/'fdb-initial-cluster.txt').write_bytes(cluster_file.read_bytes())
    return cluster_file


def fdb_start(cluster_file, fresh):
    root=cluster_file.parent;data=root/'data';logs=OUT/'fdb-trace';data.mkdir(exist_ok=True);logs.mkdir(exist_ok=True)
    p=Owned('fdbserver',['/usr/sbin/fdbserver','--cluster-file',cluster_file,'--public-address','127.0.0.1:4500','--listen-address','127.0.0.1:4500','--datadir',data,'--logdir',logs,'--class','storage','--knob_disable_posix_kernel_aio','1'])
    p.start()
    try:
        if fresh:
            # Same FoundationDB configure protocol as the incumbent disposable FDB lab.
            for _ in range(20):
                p.alive()
                r=subprocess.run(['/usr/bin/fdbcli','-C',str(cluster_file),'--exec','configure new single ssd','--timeout','5'],env=clean_env(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=10)
                with (OUT/'fdb-configure.log').open('ab') as f:f.write(r.stdout)
                if r.returncode==0:break
                time.sleep(1)
            else:raise RuntimeError('Real FoundationDB configuration failed')
        for _ in range(30):
            p.alive()
            r=subprocess.run(['/usr/bin/fdbcli','-C',str(cluster_file),'--exec','status json','--timeout','5'],env=clean_env(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10)
            if r.returncode==0:
                try:
                    status=json.loads(r.stdout)
                    if status.get('client',{}).get('database_status',{}).get('available') is True:
                        (OUT/'fdb-status.json').write_bytes(r.stdout);return p
                except ValueError:pass
            time.sleep(1)
        raise RuntimeError('Real FoundationDB unavailable')
    except BaseException:p.stop();raise


def combined_transport(seh_binary, stable_proc, stable_port, stable_id):
    # Reuse the independent B01/B02 wire oracle. The authenticated lab peer
    # deliberately forwards one opaque HTTP exchange into a real native Hub.
    # This is native-to-native transport, NOT organization TLS or paid work.
    spec=importlib.util.spec_from_file_location('managed_bound_peer',INPUT/'bound.py')
    oracle=importlib.util.module_from_spec(spec);spec.loader.exec_module(oracle)
    signer,public=oracle.generate_identity()
    encoded=base64.b64encode(public.encode('ascii')).decode('ascii')
    port=oracle.free_port();env=clean_env();env['SEH_SLH_PUBLIC_KEY_B64']=encoded
    relay=Owned('seh-combined',[seh_binary,'--host','127.0.0.1','--port',port],env=env,expected=seh_binary).start()
    try:
        oracle.eventually(port,False,relay.p);relay.attest();stable_proc.attest()
        with oracle.ws(port) as tunnel, contextlib.ExitStack() as stack:
            tunnel.send(oracle.proof(signer,oracle.challenge(tunnel,set())));oracle.accepted(tunnel);oracle.eventually(port,True)
            conn,sid=oracle.relay_open(tunnel,port,stack);oracle.relay_send(tunnel,op='authenticated',id=sid)
            request=b'GET /health HTTP/1.0\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n'
            conn.send(request);frame=oracle.relay_receive(tunnel)
            require(frame=={'op':'data','id':sid,'data':base64.b64encode(request).decode('ascii')},'Native SEH request bytes differ')
            with socket.create_connection(('127.0.0.1',stable_port),timeout=5) as upstream:
                upstream.sendall(base64.b64decode(frame['data'],validate=True));response=b''
                while True:
                    b=upstream.recv(65536)
                    if not b:break
                    response+=b;require(len(response)<=65536,'Native Hub response too large')
            headers,sep,body=response.partition(b'\r\n\r\n');require(sep and headers.splitlines()[0].split()[1]==b'200','Native Hub HTTP failure')
            value=json.loads(body);require(value.get('hub_id')==stable_id and value.get('service')=='main_computer.stable_hub' and value.get('ok') is True,'Unexpected native Hub response')
            oracle.relay_send(tunnel,op='data',id=sid,data=base64.b64encode(response).decode('ascii'))
            require(conn.recv(timeout=8)==response,'Native SEH response bytes differ')
            relay.attest();stable_proc.attest()
        oracle.eventually(port,False,relay.p)
        return {'request_bytes':len(request),'response_bytes':len(response),'opaque_roundtrip':True,'stable_hub_id':stable_id,'seh_sha256':relay.row['native_executable_sha256'],'stable_hub_sha256':stable_proc.row['native_executable_sha256'],'scope':'NATIVE_PAIR_OPAQUE_HTTP_WITH_INDEPENDENT_AUTHENTICATED_PEER_NOT_ORG_TLS'}
    finally:relay.stop()


def stable_hub(binary, seh_binary=None):
    # This lane is the remote Stable Hub entry, not the local SLH.
    # Source peer clients are taken from the exact approved revision.
    sys.path.insert(0,str(INPUT/'source'))
    from tools.stable_hub_lab import run_lab as oracle
    cluster=create_lab_cluster(WORK/'fdb'/'fdb.cluster')
    topology=WORK/'topology.json'
    raw=json.loads((INPUT/'source/deploy/hub-topology/smoke-topology.json').read_text())
    require(raw['network']['network_kind']=='smoke' and raw['network']['network_key']=='dev','Unexpected topology')
    require(raw['storage']['backend']=='foundationdb' and raw['storage']['namespace']=='main-computer-hub-smoke','Unexpected storage scope')
    raw['storage']['cluster_file']=str(cluster)
    # No host RPC or external addresses, even though the container has no network.
    raw['network']['chain_rpc_url']='http://127.0.0.1:18545'
    ids=[h['hub_id'] for h in raw['hubs']];ports=[8870,8871,8872]
    require(len(ids)==3 and raw['entry_urls']==[f'http://127.0.0.1:{p}' for p in ports] and all(h['hub_url']==h['public_url']==f'http://127.0.0.1:{p}' for h,p in zip(raw['hubs'],ports)),'Unexpected nonloopback or changed hub layout')
    topology.write_text(json.dumps(raw,indent=2)+'\n',encoding='utf8');shutil.copyfile(topology,OUT/'topology.json')
    fdb=None;hubs=[];msk={}
    gates=['STABLE_HUB_REAL_FDB','STABLE_HUB_NATIVE_START','STABLE_HUB_CROSS_HUB_MSK','STABLE_HUB_CONCURRENT_HTTP','STABLE_HUB_WORKER_SESSION','STABLE_HUB_HUB_RESTART_PERSISTENCE','STABLE_HUB_FDB_RESTART_PERSISTENCE']
    def init_db():
        nonlocal fdb
        fdb=fdb_start(cluster,True)
        # A real client transaction, not just a running process or fake SDK.
        import fdb as client
        client.api_version(740);db=client.open(str(cluster));db[b'bin05-isolated-witness']=b'foundationdb-real';require(db[b'bin05-isolated-witness']==b'foundationdb-real','FDB read/write witness failed')
        return {'api_version':740,'real_transaction':True,'storage':'single ssd'}
    def start_one(i):
        proc=Owned(ids[i],native_stable_hub_argv(binary,topology,ids[i],ports[i]),env=native_stable_hub_env(),expected=binary).start()
        hubs.append(proc);return wait_hub(proc,ports[i],ids[i],raw['cluster_id'])
    def start_all():return [start_one(i) for i in range(3)]
    def timed_peer(fn):
        if REPORT.get('diagnostic_profile')!=MSK_DIAGNOSTIC:return fn()
        original=oracle._post_json_url;timings=[]
        def measured(url,payload,*args,**kwargs):
            start=time.monotonic();status='ERROR'
            try:
                value=original(url,payload,*args,**kwargs);status='RETURNED';return value
            finally:
                timings.append({'endpoint':url.split('?',1)[0],'seconds':round(time.monotonic()-start,6),'status':status})
        oracle._post_json_url=measured
        try:return fn()
        finally:
            oracle._post_json_url=original
            REPORT.setdefault('diagnostic_http_timings',[]).append(timings);save()
    def msk_smoke():
        nonlocal msk
        msk=timed_peer(lambda:oracle.build_stable_msk_smoke_result(topology_path=topology,wallet_path=WORK/'msk-wallet.json',request_hub_id=ids[0],validate_hub_id=ids[2],origin='native-managed-isolated',timeout=msk_timeout()))
        require(msk.get('ok') is True and all(msk['proof'].values()),'Established MSK proof failed')
        return {'proof':msk['proof'],'request_hub':msk['request_hub'],'validate_hub':msk['validate_hub']}
    def concurrent():
        def one(i):
            idx=i%3;code,row=http(ports[idx],'/health');require(code==200 and row.get('hub_id')==ids[idx] and row.get('ok') is True,'Concurrent health mismatch');return True
        with ThreadPoolExecutor(max_workers=6) as pool:require(all(pool.map(one,range(60))),'Concurrent health failed')
        for proc in hubs:proc.attest()
        return {'requests':60,'workers':6}
    def worker():
        r=timed_peer(lambda:oracle.build_worker_live_session_smoke_result(topology_path=topology,wallet_path=WORK/'worker-wallet.json',request_hub_id=ids[0],validate_hub_id=ids[2],worker_hub_id=ids[2],owner_check_hub_id=ids[0],origin='native-managed-isolated-worker',timeout=msk_timeout()))
        require(r.get('ok') is True and all(r['proof'].values()) and all(r['msk'].get(k) for k in ('wallet_address','wallet_path')),'Established live worker proof failed')
        return {'proof':r['proof']}
    def existing_key():
        require(msk.get('ok') is True,'No admitted MSK witness')
        for port in (ports[0],ports[2]):
            r=oracle._post_json_url(f'http://127.0.0.1:{port}/api/hub/v1/credits/multisession-keys/validate',{'multisession_authorization':{'kind':'multisession_key','multisession_key_id':msk['multisession_key_id']}},timeout=20)
            require(r.get('valid') is True and str(r.get('wallet_address','')).lower()==str(msk['wallet_address']).lower(),'Durable MSK validation failed')
        return {'same_key_validated_on_two_hubs':True}
    def restart_hubs():
        for p in reversed(hubs):p.stop()
        hubs.clear();start_all();return existing_key()
    def restart_fdb():
        nonlocal fdb
        for p in reversed(hubs):p.stop()
        hubs.clear();fdb.stop();fdb=fdb_start(cluster,False);start_all();return existing_key()
    try:
        if not gate(gates[0],init_db):
            if seh_binary is not None:blocked('NATIVE_PAIR_OPAQUE_HTTP','Real FDB unavailable')
            for n in gates[1:]:blocked(n,'Real FDB unavailable')
            return
        if not gate(gates[1],start_all):
            if seh_binary is not None:blocked('NATIVE_PAIR_OPAQUE_HTTP','Native Stable Hub start not admitted')
            for n in gates[2:]:blocked(n,'Native start/identity not admitted')
            return
        if seh_binary is not None:gate('NATIVE_PAIR_OPAQUE_HTTP',lambda:combined_transport(seh_binary,hubs[0],ports[0],ids[0]))
        admitted=traced_gate(gates[2],msk_smoke,hubs)
        gate(gates[3],concurrent);traced_gate(gates[4],worker,hubs)
        if admitted:
            if gate(gates[5],restart_hubs):gate(gates[6],restart_fdb)
            else:blocked(gates[6],'Hub restart persistence failed')
        else:
            for n in gates[5:]:blocked(n,'MSK witness not admitted')
        # Existing full paid dispatch verification explicitly requires Temporal metadata.
        # It is intentionally NOT silently weakened for the without-Temporal release.
        REPORT['not_exercised']=['full paid dispatch/settlement (existing verifier requires Temporal metadata and live chain dependencies)','organization-SLH TLS service and full paid relay path','arbitrary concurrency and resource endurance beyond these probes']
    finally:
        for p in reversed(hubs):p.stop()
        if fdb:fdb.stop()
        save()


def main():
    lane=sys.argv[1];require(lane in ('seh','stable-hub','combined'),'Unknown lane');REPORT['lane']=lane;save()
    try:
        targets=inputs(lane);REPORT['executable_sha256']={name:fingerprint(p)[1] for name,p in targets.items()};save()
        if lane=='seh':seh(targets['seh'])
        else:stable_hub(targets['stable-hub'],targets.get('seh'))
        REPORT['status']='PASS' if REPORT['gates'] and all(x['status']=='PASS' for x in REPORT['gates'].values()) else 'FAIL'
    except BaseException as exc:
        REPORT['status']='FAIL';REPORT['diagnostic']=f'{type(exc).__name__}: {exc}';REPORT['traceback']=traceback.format_exc()[-12000:];log(REPORT['diagnostic'])
    finally:save()
    return 0 if REPORT['status']=='PASS' else 1

if __name__=='__main__':raise SystemExit(main())
