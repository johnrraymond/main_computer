"""Focused SEH B01/B02 campaign. No Stable Hub, live credentials or deployment.

The actual source closure and a distinct service-entry executable ABI are
attempted separately from the bounded reference fixtures. A successful
fixture does not certify a service. Until continuation roots, production
transport and actual SEH equivalence pass, this campaign exits nonzero.
"""
from __future__ import annotations
import argparse
import base64
import sys
import json
from pathlib import Path
import subprocess
import tempfile
import time
import uuid
import os
import io
import tarfile
from . import native_execution as native, service_objects_gate as objects, service_transport_gate as transport
from .deployment import stage_seh, SEH_ENTRY
from .proof_gate import version_ready
from .service_objects import Compiler
from .service_binding_gate import STREAM, STREAM_PROBES, STREAM_CASES
from .consolidation_acceptance import run_fixture
from .compiler_semantics_gate import RUN_ELF

ROOT=Path(__file__).resolve().parents[2]
ENTRY_SOURCE='''import argparse
import os

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=int(os.getenv("B01_PORT", "4040")))
    args = p.parse_args()
    if args.port == 0:
        raise ValueError("disposable-entry-error")
    print(args.port, flush=True)

if __name__ == "__main__":
    main()
'''


def entry_gate(folder, *, bend, wsl, timeout, source_only):
    folder.mkdir(parents=True,exist_ok=True)
    (folder/'entry.py').write_text(ENTRY_SOURCE,encoding='utf-8')
    row=objects.project_attempt(folder,'entry.py',folder/'build',bend=bend,wsl=wsl,timeout=timeout,source_only=source_only,service_entry=True)
    if row['status']!='SERVICE_ENTRY_NATIVE_BUILT_NOT_CERTIFIED':return row
    binary=(folder/'build/program.bin').read_bytes();elf=folder/'build/program.bin'
    checks={};cases=[('environment',[],0,'4123\n'),('argv',['--port','4199'],0,'4199\n'),('error',['--port','0'],1,'')]
    for label,args,exitcode,stdout in cases:
        if wsl:
            script=RUN_ELF.replace('cd "$work"\n"$work/program"','cd "$work"\nexport B01_PORT=4123\nshift 2\n"$work/program" "$@"')
            p=native._wsl(script,bend,row['binary_sha256'],*args,source=binary,timeout=min(60,timeout))
        else:
            elf.chmod(0o700)
            with tempfile.TemporaryDirectory(prefix='b01-entry-') as td:
                p=subprocess.run([str(elf.resolve()),*args],cwd=td,env={**os.environ,'B01_PORT':'4123'},capture_output=True,text=True,timeout=min(60,timeout))
        ok=(p.returncode==exitcode and p.stdout.replace('\r\n','\n')==stdout and ('disposable-entry-error' in p.stderr if exitcode else not p.stderr))
        checks[label]={'pass':ok,'exit':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
    row.update(status='SERVICE_ENTRY_ABI_NATIVE_PASS' if all(r['pass'] for r in checks.values()) else 'SERVICE_ENTRY_ABI_NATIVE_FAIL',checks=checks)
    return row



# Reuse the existing independent wire codec. This probe executes the actual
# service-entry ELF, not the compiler transport fixture or a Python server.
UNBOUND_PEER=transport.PEER.split('\ndef run(binary):',1)[0]+r"""
import http.client as http_client
import tempfile

def get_http(port,path):
    c=http_client.HTTPConnection('127.0.0.1',port,timeout=3)
    try:
        c.request('GET',path);r=c.getresponse();return r.status,json.loads(r.read())
    finally:c.close()

def run_unbound(argv,requests=0):
    with socket.socket() as reserve:
        reserve.bind(('127.0.0.1',0));port=reserve.getsockname()[1]
    env=dict(os.environ);env.pop('SEH_SLH_PUBLIC_KEY_B64',None)
    gc_witness=bool(requests and env.pop('PY3_SEH_ACCEPT_GC_WITNESS',None)=='1')
    env.pop('PY3_SERVICE_GC_TRACE',None)
    if gc_witness:env['PY3_SERVICE_GC_TRACE']='1'
    with tempfile.TemporaryFile() as output,tempfile.TemporaryFile() as errors:
        p=subprocess.Popen([*argv,'--host','127.0.0.1','--port',str(port)],env=env,stdout=output,stderr=errors)
        try:
            deadline=time.monotonic()+12
            while time.monotonic()<deadline:
                if p.poll() is not None:raise RuntimeError(f'actual SEH exited before readiness: {p.returncode}')
                try:status,body=get_http(port,'/healthz');break
                except (OSError,http_client.HTTPException):time.sleep(.05)
            else:raise RuntimeError('actual SEH readiness deadline')
            expected={'service':'main_computer.seh','live':True,'bound':False,'ready':False}
            assert (status,body)==(200,expected),(status,body)
            assert get_http(port,'/readyz')==(503,expected)
            for path in ('/v1/seh/slh','/v1/seh/client','/v1/seh/admin','/unknown'):
                with upgrade(port,path) as s:
                    assert frame(s)==(8,b'\x03\xf0SEH_NOT_BOUND')
                    s.sendall(packet(8,b'\x03\xf0SEH_NOT_BOUND'))
                    assert s.recv(1)==b''
            assert get_http(port,'/healthz')==(200,expected)
            assert p.poll() is None
            checks={'health':True,'readiness':True,'unbound_refusals':True,'close_handshake':True,'continuity':True}
            if requests:
                for i in range(requests):
                    assert p.poll() is None,('service exited during endurance',i,p.returncode)
                    assert get_http(port,'/healthz')==(200,expected),('endurance HTTP mismatch',i)
                checks['endurance_requests']=requests
                if gc_witness:
                    errors.seek(0);lines=errors.read().decode('ascii').splitlines()
                    samples=[]
                    for line in lines:
                        parts=line.split()
                        assert len(parts)==5 and parts[0] in ('SEH_IDLE_GC','SEH_ACTIVE_GC'),('unexpected native stderr',line)
                        before,after,bytes_before,bytes_after=map(int,parts[1:])
                        assert 0<after<before and 0<bytes_after<bytes_before,line
                        samples.append((before,after,bytes_before,bytes_after))
                    assert samples,'no unbound collector witness'
                    checks['gc_collections']=len(samples)
                    checks['gc_peak_sampled_bytes']=max(x[2] for x in samples)
                    checks['gc_reclaimed_objects']=sum(x[0]-x[1] for x in samples)
            return checks
        except BaseException:
            output.seek(0);errors.seek(0);print('service stdout: '+repr(output.read()[-4096:]),file=sys.stderr);print('service stderr: '+repr(errors.read()[-4096:]),file=sys.stderr);raise
        finally:
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=3)
                except subprocess.TimeoutExpired:p.kill();p.wait(timeout=3)
if __name__=="__main__":
    print(json.dumps(run_unbound(sys.argv[2:],int(sys.argv[1])),sort_keys=True))
"""


def unbound_gate(folder,build,row,*,bend,wsl,timeout,source_only,requests=0):
    result={'status':'BLOCKED_BY_ACTUAL_SEH_LINK','scope':'ACTUAL_SEH_UNBOUND_LOOPBACK_ONLY','production_promotion':False}
    if row['status']!='SERVICE_ENTRY_NATIVE_BUILT_NOT_CERTIFIED':return result
    folder.mkdir(parents=True,exist_ok=True);elf=build/'program.bin';binary=elf.read_bytes()
    if objects.sha(binary)!=row['binary_sha256']:return {**result,'status':'BINARY_HASH_MISMATCH'}
    (folder/'peer.py').write_text(UNBOUND_PEER,encoding='utf-8')
    if wsl:
        script="""set -eu
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cat > "$work/program.bin"
chmod 700 "$work/program.bin"
printf '%s' "$2" | base64 -d > "$work/peer.py"
cd "$work"
PY3_SEH_ACCEPT_GC_WITNESS=1 python3 "$work/peer.py" "$3" "$work/program.bin"
"""
        p=native._wsl(script,bend,base64.b64encode(UNBOUND_PEER.encode()).decode(),str(requests),source=binary,timeout=min(timeout,240 if requests else 60))
    else:
        elf.chmod(0o700)
        with tempfile.TemporaryDirectory(prefix='b02-unbound-') as td:
            p=subprocess.run([sys.executable,str((folder/'peer.py').resolve()),str(requests),str(elf.resolve())],cwd=td,env={**os.environ,"PY3_SEH_ACCEPT_GC_WITNESS":"1"},capture_output=True,encoding='utf-8',timeout=min(timeout,240 if requests else 60))
    result.update(exit=p.returncode,stdout=p.stdout,stderr=p.stderr,binary_sha256=row['binary_sha256'],status='ACTUAL_SEH_UNBOUND_FAILED')
    if not p.returncode and not p.stderr:
        checks=json.loads(p.stdout);result['checks']=checks
        expected={'health':True,'readiness':True,'unbound_refusals':True,'close_handshake':True,'continuity':True}
        if requests:
            expected['endurance_requests']=requests
            metrics={'gc_collections','gc_peak_sampled_bytes','gc_reclaimed_objects'}
            if (set(checks)==set(expected)|metrics and all(checks[k]==v for k,v in expected.items())
                and all(type(checks[k]) is int and checks[k]>0 for k in metrics)):
                result['status']='ACTUAL_SEH_UNBOUND_ENDURANCE_PASS'
        elif checks==expected:result['status']='ACTUAL_SEH_UNBOUND_NATIVE_PASS'
    return result



# Run the established independent authentication/relay/production probes
# against the *actual linked ELF*, not any previous specialized candidate.
# Compare each deterministic result with the original source in the same
# Linux namespace. A missing peer dependency is reported, never installed
# automatically or confused with a candidate failure.
BOUND_DRIVER=r"""
import tempfile
from contextlib import contextmanager
import re

def valid_stream_id(sid):
    # Current relay._new_stream_id: 18-byte nonce + 64-bit process sequence.
    return (type(sid) is str and re.fullmatch(r'[A-Za-z0-9_-]{24}-[0-9a-f]{16}',sid) is not None
            and len(base64.urlsafe_b64decode(sid[:24]))==18 and int(sid[25:],16)>0)

@contextmanager
def candidate(port,encoded,binary,*,gc_witness=False):
    env=dict(os.environ,SEH_SLH_PUBLIC_KEY_B64=encoded)
    env.pop('PY3_SERVICE_GC_TRACE',None)
    if gc_witness:env['PY3_SERVICE_GC_TRACE']='1'
    with tempfile.TemporaryFile() as output,tempfile.TemporaryFile() as errors:
        p=subprocess.Popen([binary,'--host','127.0.0.1','--port',str(port)],env=env,stdout=output,stderr=errors)
        try:
            eventually(port,False,p)
            yield p,errors
            require(p.poll() is None,'candidate exited during probe')
        except BaseException:
            output.seek(0);errors.seek(0)
            print('candidate stdout: '+repr(output.read()[-4096:]),file=sys.stderr)
            print('candidate stderr: '+repr(errors.read()[-4096:]),file=sys.stderr)
            raise
        finally:
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=4)
                except subprocess.TimeoutExpired:p.kill();p.wait(timeout=4)

def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0));return s.getsockname()[1]

def drive(binary,case,limit):
    key,public=generate_identity()
    private=key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()).decode('ascii')
    encoded=base64.b64encode(public.encode('ascii')).decode('ascii')
    port=free_port()
    def run_case(port):
        if case=='auth_json_domain':return auth_json_domain(port,key)
        if case=='stream_capacity':return capacity_reuse(port,key,limit)
        return production_probe(port,private,case,limit)
    with reference(port,encoded):expected=run_case(port)
    port=free_port()
    witness={}
    with candidate(port,encoded,binary,gc_witness=case=='bound_endurance') as (process,errors):
        actual=run_case(port)
        if case=='bound_endurance':
            samples=[]
            trace=os.pread(errors.fileno(),os.fstat(errors.fileno()).st_size,0)
            for line in trace.decode('ascii').splitlines():
                parts=line.split()
                if parts and parts[0]=='SEH_ACTIVE_GC':
                    require(len(parts)==5,'invalid active GC trace')
                    before,after,bytes_before,bytes_after=map(int,parts[1:])
                    require(0<after<before and 0<bytes_after<=bytes_before<=64*1024*1024,'invalid active GC accounting')
                    samples.append((before,after,bytes_before,bytes_after))
                elif parts and parts[0]=='SEH_IDLE_GC':continue
                else:raise RuntimeError('unexpected candidate diagnostic: '+line[:512])
            require(len(samples)>=3,'insufficient active collector witness')
            witness={'active_gc_collections':len(samples),
                     'active_gc_reclaimed_objects':sum(x[0]-x[1] for x in samples),
                     'active_gc_peak_sampled_bytes':max(x[2] for x in samples)}
            with open('/proc/'+str(process.pid)+'/status') as f:
                rss=[int(line.split()[1])*1024 for line in f if line.startswith('VmHWM:')]
            require(len(rss)==1 and rss[0]>0,'missing process high-water RSS')
            witness['process_peak_rss_bytes']=rss[0]
    print(json.dumps({'reference':expected,'candidate':actual,'matched':expected==actual,'gc_witness':witness},sort_keys=True))

if __name__=='__main__':drive(sys.argv[1],sys.argv[2],int(sys.argv[3]))
"""

def bound_gate(folder,staged,build,row,*,bend,wsl,timeout,source_only):
    result={'status':'BLOCKED_BY_ACTUAL_SEH_LINK','scope':'ACTUAL_SEH_BOUND_REFERENCE_DIFFERENTIAL','production_promotion':False,'cases':[]}
    if row['status']!='SERVICE_ENTRY_NATIVE_BUILT_NOT_CERTIFIED':return result
    elf=build/'program.bin';binary=elf.read_bytes()
    if objects.sha(binary)!=row['binary_sha256']:return {**result,'status':'BINARY_HASH_MISMATCH'}
    folder.mkdir(parents=True,exist_ok=True)
    dependency_check='import cryptography; from websockets.sync.client import connect'
    if wsl:
        pre=native._wsl('python3 -c "$2"',bend,dependency_check,timeout=20)
    else:pre=subprocess.run([sys.executable,'-c',dependency_check],capture_output=True,text=True,timeout=20)
    if pre.returncode:return {**result,'status':'BOUND_PEER_DEPENDENCIES_UNAVAILABLE','detail':pre.stderr}
    probe='\n'.join((Path(__file__).parent/name).read_text(encoding='utf-8') for name in ('seh_bound_probe.py','seh_relay_probe.py','seh_production_probe.py'))+BOUND_DRIVER
    (folder/'peer.py').write_text(probe,encoding='utf-8')
    # Include exactly the reviewed deployment namespace. No credentials or
    # configuration from the host, and no application code in the candidate.
    pack=io.BytesIO()
    with tarfile.open(fileobj=pack,mode='w') as archive:
        for rel in row['source_sha256']:
            src=staged/rel
            if objects.sha(src.read_bytes())!=row['source_sha256'][rel]:return {**result,'status':'SOURCE_HASH_MISMATCH'}
            archive.add(src,arcname=rel,recursive=False)
        archive.add(elf,arcname='program.bin',recursive=False)
        archive.add(folder/'peer.py',arcname='peer.py',recursive=False)
    cases=[('regression',0),('extended_frame',0),('max_frame',1048576),('fragmentation',0),('lab_isolation',0),('oversized_frame',0),('pending_capacity',16),('stream_capacity',64),('bound_endurance',24),('auth_json_domain',0)]
    script="""set -eu
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
tar -xf - -C "$work"
chmod 700 "$work/program.bin"
cd "$work"
PYTHONPATH="$work" python3 "$work/peer.py" "$work/program.bin" "$2" "$3"
"""
    for name,limit in cases:
        witness={'name':name,'limit':limit,'status':'FAILED'};result['cases'].append(witness)
        try:
            if wsl:p=native._wsl(script,bend,name,str(limit),source=pack.getvalue(),timeout=min(timeout,360 if name=='bound_endurance' else 180))
            else:
                with tempfile.TemporaryDirectory(prefix='b02-bound-') as td:
                    with tarfile.open(fileobj=io.BytesIO(pack.getvalue()),mode='r') as archive:archive.extractall(td,filter='data')
                    target=Path(td)/'program.bin';target.chmod(0o700)
                    p=subprocess.run([sys.executable,str(Path(td)/'peer.py'),str(target),name,str(limit)],cwd=td,env={**os.environ,'PYTHONPATH':td},capture_output=True,text=True,timeout=min(timeout,360 if name=='bound_endurance' else 180))
            witness.update(exit=p.returncode,stderr=p.stderr[-12000:],stdout=p.stdout[-16000:])
            if p.returncode==0:
                data=json.loads(p.stdout);witness.update(data)
                if data.get('matched') is True and data['reference']==data['candidate']:
                    gc=data.get('gc_witness',{})
                    if name!='bound_endurance' or (gc.get('active_gc_collections',0)>=3 and gc.get('active_gc_reclaimed_objects',0)>0):witness['status']='PASS'
        except Exception as exc:witness['diagnostic']=f'{type(exc).__name__}: {exc}'
        print('B01_B02 bound '+name+' '+witness['status'],flush=True)
    result.update(status='ACTUAL_SEH_BOUND_DIFFERENTIAL_PASS' if all(x['status']=='PASS' for x in result['cases']) else 'ACTUAL_SEH_BOUND_DIFFERENTIAL_FAILED',binary_sha256=row['binary_sha256'])
    return result


def census(staged):
    """First diagnostic for EVERY original function, not just the first module failure.

    Independent compiler instances avoid partially emitted state from one
    failed function affecting another. These are source diagnostics only.
    """
    source=(staged/SEH_ENTRY).read_text(encoding='utf-8-sig')
    model=Compiler(source,SEH_ENTRY,project_root=staged)
    targets=[]
    for mod in model.modules.values():
        targets.extend((mod.name,'function',None,name) for name in mod.functions)
        for category,classes in [('method',mod.classes),('classmethod',mod.classmethods),('property',mod.properties)]:
            for cls,methods in classes.items():targets.extend((mod.name,category,cls,name) for name in methods)
    result=[]
    for modname,category,cls,name in targets:
        c=Compiler(source,SEH_ENTRY,project_root=staged);mod=c.modules[modname]
        if category=='function':fn=mod.functions[name];label=name
        elif category=='method':fn=mod.classes[cls][name];label=cls+'.'+name
        elif category=='classmethod':fn=mod.classmethods[cls][name];label=cls+'.@classmethod:'+name
        else:fn=mod.properties[cls][name];label=cls+'.@property:'+name
        row={'module':mod.path,'function':label,'line':fn.lineno}
        try:
            c.compile_function(mod,label,fn,cls if category in ('method','property') else None);row['status']='INDIVIDUAL_SOURCE_EMITTED_NOT_LINKED'
        except Exception as exc:row.update(status='REJECTED',diagnostic=f'{type(exc).__name__}: {exc}')
        result.append(row)
    return {'status':'SOURCE_CLOSURE_DIAGNOSTICS_ONLY','functions':len(result),'rejected':sum(r['status']=='REJECTED' for r in result),'rows':result}


def run(root, folder, *, bend='bend',wsl=False,timeout=600,source_only=False):
    root=Path(root).resolve();folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False)
    report={'schema':'py3-bend2.b01-b02-seh.v1','status':'B01_B02_INCOMPLETE','production_promotion':False,'scope':'DISPOSABLE_SEH_ONLY','service_functional_equivalence':'NOT_ESTABLISHED','stages':{},'remaining_gates':{'continuous_runtime_gc':'NOT_ESTABLISHED_ACTIVE_CONTINUATIONS','idle_entry_listener_gc':'NATIVE_ENDURANCE_PENDING','production_transport':'NOT_ESTABLISHED','actual_seh_functional_equivalence':'NOT_ESTABLISHED'}}
    def save():
        p=folder/'report.json.tmp';p.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',encoding='utf-8');p.replace(folder/'report.json')
    def stage(name,action):
        print('B01_B02 '+name+' BEGIN',flush=True)
        try:r=action()
        except Exception as exc:r={'status':'ERROR','diagnostic':f'{type(exc).__name__}: {exc}'}
        report['stages'][name]=r;save();print('B01_B02 '+name+' '+r['status'],flush=True)
        if r.get('diagnostic'):print(r['diagnostic'],flush=True)
        return r
    opts=dict(bend=bend,wsl=wsl,timeout=timeout,source_only=source_only)
    ready=False if source_only else version_ready(native.preflight(bend,wsl=wsl),wsl=wsl)
    stage('service_entry_abi',lambda:entry_gate(folder/'service_entry_abi',**opts))
    stage('transport',lambda:transport.run(folder/'transport',ready=ready,**opts))
    path=root/STREAM;raw=path.read_bytes()
    def stream():
        row=run_fixture(raw.decode('utf-8-sig')+STREAM_PROBES,STREAM_CASES,folder/'stream_writer',ready=ready,**opts)
        row['original_sha256']=objects.sha(raw)
        if path.read_bytes()!=raw:row['status']='INPUT_CHANGED'
        return row
    stage('actual_stream_writer',stream)
    try:
        with stage_seh(root) as (staged,manifest,check):
            report['deployment_namespace']=manifest
            entry=stage('actual_seh_service_entry',lambda:objects.project_attempt(staged,SEH_ENTRY,folder/'actual_seh',service_entry=True,**opts))
            unbound=stage('actual_seh_unbound',lambda:unbound_gate(folder/'actual_seh_unbound',folder/'actual_seh',entry,**opts))
            if unbound['status']=='ACTUAL_SEH_UNBOUND_NATIVE_PASS':
                stage('actual_seh_unbound_endurance',lambda:unbound_gate(folder/'actual_seh_unbound_endurance',folder/'actual_seh',entry,requests=4100,**opts))
            else:
                stage('actual_seh_unbound_endurance',lambda:{'status':'BLOCKED_BY_UNBOUND_ACCEPTANCE'})
            stage('actual_seh_bound',lambda:bound_gate(folder/'actual_seh_bound',staged,folder/'actual_seh',entry,**opts))
            stage('actual_seh_closure_census',lambda:census(staged));check();report['source_integrity']='PASS'
    except Exception as exc:report.update(source_integrity='FAILED_OR_UNAVAILABLE',error=f'{type(exc).__name__}: {exc}')
    if report['stages'].get('actual_seh_unbound_endurance',{}).get('status')=='ACTUAL_SEH_UNBOUND_ENDURANCE_PASS':report['remaining_gates']['idle_entry_listener_gc']='SCOPED_4100_REQUEST_UNBOUND_ENDURANCE_PASS'
    bound=report['stages'].get('actual_seh_bound',{})
    cases={c['name']:c for c in bound.get('cases',[])}
    if cases.get('bound_endurance',{}).get('status')=='PASS':
        report['remaining_gates']['continuous_runtime_gc']='SCOPED_BOUND_ACTIVE_RENDEZVOUS_ENDURANCE_PASS'
    if bound.get('status')=='ACTUAL_SEH_BOUND_DIFFERENTIAL_PASS':
        report['remaining_gates']['actual_seh_functional_equivalence']='SCOPED_BOUND_REFERENCE_DIFFERENTIAL_PASS'
        report['remaining_gates']['production_transport']='SCOPED_LOOPBACK_CAPACITY_AND_ENDURANCE_PASS_DOCKER_PENDING'
    expected_stages={'service_entry_abi':'SERVICE_ENTRY_ABI_NATIVE_PASS',
                     'transport':'SCOPED_NATIVE_TRANSPORT_PASS',
                     'actual_stream_writer':'NATIVE_DIFFERENTIAL_PASS',
                     'actual_seh_service_entry':'SERVICE_ENTRY_NATIVE_BUILT_NOT_CERTIFIED',
                     'actual_seh_unbound':'ACTUAL_SEH_UNBOUND_NATIVE_PASS',
                     'actual_seh_unbound_endurance':'ACTUAL_SEH_UNBOUND_ENDURANCE_PASS',
                     'actual_seh_bound':'ACTUAL_SEH_BOUND_DIFFERENTIAL_PASS'}
    if (report.get('source_integrity')=='PASS' and report['stages'].get('actual_seh_closure_census',{}).get('rejected')==0
        and cases.get('bound_endurance',{}).get('status')=='PASS'
        and all(report['stages'].get(name,{}).get('status')==status for name,status in expected_stages.items())):
        report['status']='B01_B02_SCOPED_NATIVE_PASS'
        report['service_functional_equivalence']='SCOPED_LOOPBACK_REFERENCE_DIFFERENTIAL_PASS'
        report['remaining_gates']['production_deployment']='B04_B05_DOCKER_AND_FULL_ACCEPTANCE_PENDING'
    save();print('B01_B02 '+report['status'],flush=True);print('REPORT '+str(folder/'report.json'),flush=True);return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--project-root',type=Path,default=ROOT);p.add_argument('--bend',default='bend');p.add_argument('--wsl',action='store_true');p.add_argument('--source-only',action='store_true');p.add_argument('--timeout',type=int,default=600);a=p.parse_args(argv)
    if a.timeout<1:p.error('positive timeout required')
    folder=a.project_root/'runtime/reports/python3_to_bend2_b01_b02'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    report=run(a.project_root,folder,bend=a.bend,wsl=a.wsl,timeout=a.timeout,source_only=a.source_only)
    return 0 if report['status']=='B01_B02_SCOPED_NATIVE_PASS' else 2

if __name__=='__main__':raise SystemExit(main())
