"""Permanent consolidation gate: no legacy emission regression, scoped native
adapter differential acceptance, and source-bound service parser slices.
Does NOT certify a complete Python runtime or a complete service.
"""
from __future__ import annotations
import argparse
import ast
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid
from . import consolidation as inventory, native_execution as native
from .build import compile_native, unpack_native
from .compiler_semantics_gate import RUN_ELF
from .proof_gate import version_ready
from .service_objects import Compiler, translate_module
from . import consolidation_extended as extended
from .service_objects_gate import ORACLE

ROOT=inventory.ROOT
MISSING='PY3_CONSOLIDATION_ABSENT_9C2D4E'
ENV={'SEH_HOST':'127.0.0.1','SEH_PORT':'8080'}
ADAPTER_SOURCE='''from __future__ import annotations
import os
import argparse
import hashlib
import hmac
import base64
import secrets
import time
import queue
from collections import deque

def scalar_probe(value,key):
    encoded=base64.b64encode(value.encode('ascii')).decode('ascii')
    decoded=base64.b64decode(encoded,validate=True).decode('ascii')
    return (os.getenv('PY3_CONSOLIDATION_ABSENT_9C2D4E','fallback'),os.getenv('PY3_CONSOLIDATION_ABSENT_9C2D4E'),os.environ.get('SEH_HOST','other'),hashlib.sha256(value.encode('ascii')).hexdigest(),hmac.new(key.encode('ascii'),value.encode('ascii'),hashlib.sha256).hexdigest(),encoded,decoded,base64.urlsafe_b64encode(value.encode('ascii')).decode('ascii'))

def clock_probe():
    return (len(secrets.token_urlsafe(12)),time.time_ns()>0,time.monotonic_ns()>0)

def parser_probe(argv):
    p=argparse.ArgumentParser(description='fixture')
    p.add_argument('--host',default=os.getenv('SEH_HOST','other'))
    p.add_argument('--port',type=int,default=int(os.getenv('SEH_PORT','99')))
    p.add_argument('--optional',type=int,default=None)
    p.add_argument('--enabled',action='store_true')
    a=p.parse_args(argv)
    return (a.host,a.port,a.optional,a.enabled)

def queue_probe():
    q=queue.Queue(maxsize=1)
    item={'a':1}
    q.put_nowait(item)
    full=q.full()
    rejected=False
    try:
        q.put_nowait(item)
    except queue.Full:
        rejected=True
    item['a']=9
    out=q.get_nowait()
    q.task_done()
    empty=False
    try:
        q.get_nowait()
    except queue.Empty:
        empty=True
    return (full,rejected,out is item,out['a'],empty,q.qsize())

def deque_probe():
    q=deque(maxlen=2)
    q.append('a')
    q.append('b')
    q.append('c')
    size=len(q)
    left=q.popleft()
    q.appendleft('d')
    right=q.pop()
    return (size,left,right,q.popleft(),bool(q))
'''
ADAPTER_CASES=[('scalar_probe',['abc','key']),('scalar_probe',['','']),('scalar_probe',['hello world','secret']),('clock_probe',[]),('parser_probe',[None]),('parser_probe',[[]]),('parser_probe',[['--host','box','--port=-2','--optional','42','--enabled']]),('parser_probe',[['--port','1','--port','7']]),('queue_probe',[]),('deque_probe',[])]


def baseline_check(report):
    baseline=json.loads((inventory.HERE/'consolidation_baseline.json').read_text(encoding='utf8'))
    rows=report['cases'];failures=[];gains=[]
    if set(baseline)!=set(rows):failures.append('probe inventory changed')
    for name,b in baseline.items():
        row=rows.get(name,{})
        if row.get('source_sha256')!=b['source_sha256']:
            failures.append(name+': source fingerprint changed');continue
        for backend in ('legacy','objects'):
            status=row[backend]['status']
            if b[backend]=='EMITTED' and status!='EMITTED':failures.append(name+': '+backend+' regression')
            if b[backend]!='EMITTED' and status=='EMITTED':gains.append({'probe':name,'backend':backend})
    required=json.loads((inventory.HERE/'consolidation_required.json').read_text(encoding='utf8'))
    for name in required:
        if rows.get(name,{}).get('objects',{}).get('status')!='EMITTED':failures.append(name+': previously accepted object emission regressed')
    for name in inventory.HOST_PROBES:
        if rows.get(name,{}).get('objects',{}).get('status')!='EMITTED':failures.append(name+': missing required host adapter')
    missing=[p for family,owners in report['owners'].items() for p,h in owners.items() if h is None]
    failures.extend('missing source owner: '+p for p in missing)
    gaps=[name for name,row in rows.items() if row['legacy']['status']=='EMITTED' and row['objects']['status']!='EMITTED']
    return {'status':'SOURCE_COVERAGE_REGRESSION' if failures else 'SOURCE_COVERAGE_PASS_WITH_OPEN_GAPS','failures':failures,'gains':gains,'remaining_legacy_only_probes':gaps,'corpus_emission_complete':not gaps and not failures,'baseline':{k:sum(r[k]=='EMITTED' for r in baseline.values()) for k in ('legacy','objects')}}


def parser_slice(root,service):
    """Take the original parser statements/function, not a rewritten schema.
    Only a probe return is added. A changed source shape fails the slice gate.
    """
    rel='main_computer/seh/relay.py' if service=='seh' else 'main_computer/stable_hub.py'
    path=root/rel;raw=path.read_bytes();tree=ast.parse(raw.decode('utf-8-sig'))
    if service=='seh':
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
        i=next(i for i,n in enumerate(fn.body) if isinstance(n,ast.Assign) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Attribute) and n.value.func.attr=='parse_args')
        decl=copy.deepcopy(fn);decl.name='probe_parser';decl.body=decl.body[:i+1]
        assignment=decl.body[-1]
        if len(assignment.targets)!=1 or not isinstance(assignment.targets[0],ast.Name):raise ValueError('SEH parse result binding changed')
        namespace=assignment.targets[0].id
        decl.body.append(ast.parse(f'return ({namespace}.host,{namespace}.port)').body[0])
        source='from __future__ import annotations\nimport argparse\nimport os\n'+ast.unparse(ast.fix_missing_locations(decl))+'\n'
        cases=[('probe_parser',[[]]),('probe_parser',[None]),('probe_parser',[['--host','127.0.0.2','--port','9090']]),('probe_parser',[['--port=123','--port=456']])]
    else:
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_build_parser')
        source='from __future__ import annotations\nimport argparse\n'+ast.unparse(fn)+'''\ndef probe_parser(argv):
    p=_build_parser()
    a=p.parse_args(argv)
    return (a.topology,a.hub_id,a.bind_host,a.bind_port,a.print_identity)
'''
        cases=[('probe_parser',[['--topology','a.json','--hub-id','alpha']]),('probe_parser',[['--topology=a.json','--hub-id=alpha','--bind-port','8081']]),('probe_parser',[['--topology','a.json','--hub-id','alpha','--bind-host','127.0.0.1','--print-identity']]),('probe_parser',[['--hub-id','beta','--topology','other.json','--bind-port=-1','--print-identity']])]
    return source,cases,{'original_path':rel,'original_sha256':inventory.sha(raw),'scope':'ORIGINAL_PARSER_SOURCE_SLICE_NOT_COMPLETE_SERVICE'}


def run_fixture(source,cases,folder,*,bend,wsl,timeout,source_only,ready,linked_sources=None):
    folder.mkdir(parents=True,exist_ok=True);path=folder/'fixture.py';path.write_text(source,encoding='utf8');manifest=folder/'cases.json';manifest.write_text(json.dumps({'probes':'','cases':cases}),encoding='utf8')
    row={'status':'INCOMPLETE','cases':len(cases),'native_matches':0,'source_sha256':inventory.sha(source.encode()),'production_promotion':False}
    env=os.environ.copy();env.update(ENV);env.pop(MISSING,None)
    try:
        for name,raw in (linked_sources or {}).items():(folder/name).write_bytes(raw)
        code=(Compiler(source,'fixture.py',project_root=folder).compile(cases=cases) if linked_sources else translate_module(source,'fixture.py',cases=cases));(folder/'program.bend').write_bytes(code.encode());row.update(status='EMITTED',bend_sha256=inventory.sha(code.encode()))
        with tempfile.TemporaryDirectory(prefix='py3-consol-oracle-') as td:
            p=subprocess.run([sys.executable,'-I','-c',ORACLE.replace("ns=runpy.run_path","sys.argv=sys.argv[:1]\nsys.path.insert(0,str(path.parent))\nns=runpy.run_path",1),str(path.resolve()),str(manifest.resolve())],cwd=td,env=env,capture_output=True,encoding='utf8',timeout=min(timeout,60))
        if p.returncode or p.stderr or len(p.stdout.splitlines())!=len(cases):raise RuntimeError('oracle failed: '+p.stderr[-4000:])
        row['oracle']=p.stdout.splitlines()
        if not source_only and not ready:row['status']='NATIVE_UNAVAILABLE'
        if not source_only and ready:
            r=compile_native(code,bend,wsl,timeout);(folder/'compiler.stderr.txt').write_text(r.stderr,encoding='utf8');binary,compiler,h=unpack_native(r);elf=folder/'program.bin';elf.write_bytes(binary);row.update(binary_sha256=h,compiler_sha256=compiler)
            if wsl:
                script=RUN_ELF.replace('cd "$work"\n','cd "$work"\nexport SEH_HOST=127.0.0.1 SEH_PORT=8080\nunset '+MISSING+'\n')
                p=native._wsl(script,bend,h,source=binary,timeout=timeout)
            else:
                elf.chmod(0o700)
                with tempfile.TemporaryDirectory(prefix='py3-consol-native-') as td:p=subprocess.run([str(elf)],cwd=td,env=env,capture_output=True,encoding='utf8',timeout=timeout)
            lines=p.stdout.splitlines();row.update(actual=lines,exit=p.returncode,stderr=p.stderr,native_matches=sum(a==b for a,b in zip(lines,row['oracle'])))
            row['status']='NATIVE_DIFFERENTIAL_PASS' if p.returncode==0 and not p.stderr and lines==row['oracle'] else 'NATIVE_DIFFERENTIAL_FAILED'
    except subprocess.TimeoutExpired as exc:
        phase='NATIVE_EXECUTION' if 'binary_sha256' in row else 'COMPILATION' if 'oracle' in row else 'ORACLE'
        output=exc.stdout or ''
        if isinstance(output,bytes):output=output.decode('utf-8',errors='replace')
        lines=output.splitlines()
        row.update(status=phase+'_TIMEOUT',error=f'{type(exc).__name__}: {exc}',partial_actual=lines,native_matches=sum(a==b for a,b in zip(lines,row.get('oracle',[]))) if phase=='NATIVE_EXECUTION' else 0)
    except Exception as exc:row.update(status='REJECTED',error=f'{type(exc).__name__}: {exc}')
    (folder/'report.json').write_text(json.dumps(row,indent=2)+'\n',encoding='utf8');return row


def run(root,folder,*,bend='bend',wsl=False,timeout=600,source_only=False):
    root=Path(root).resolve();folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=True)
    report=inventory.audit();report['coverage']=baseline_check(report)
    ready=False if source_only else version_ready(native.preflight(bend,wsl=wsl),wsl=wsl)
    opts=dict(bend=bend,wsl=wsl,timeout=timeout,source_only=source_only,ready=ready)
    fixtures={}
    for label in ('adapters','seh_parser','hub_parser','extended_runtime','linked_credit','closed_tasks','consolidated_language',*extended.ADDITIONAL_FIXTURES):
        meta={};linked=None
        try:
            if label in extended.ADDITIONAL_FIXTURES:source,cases=extended.ADDITIONAL_FIXTURES[label];meta={'scope':'SHARED_NATIVE_LANGUAGE_AND_FILE_FIXTURE'}
            elif label=='adapters':source,cases=ADAPTER_SOURCE,ADAPTER_CASES;meta={'scope':'SHARED_NATIVE_ADAPTER_FIXTURE'}
            elif label=='extended_runtime':source,cases=extended.RUNTIME_SOURCE,extended.RUNTIME_CASES;meta={'scope':'EXTENDED_NATIVE_RUNTIME_FIXTURE'}
            elif label=='consolidated_language':source,cases=extended.LANGUAGE_SOURCE,extended.LANGUAGE_CASES;meta={'scope':'ADDITIONAL_NATIVE_LANGUAGE_DIFFERENTIAL_FIXTURE'}
            elif label=='closed_tasks':source,cases=extended.TASK_SOURCE,extended.TASK_CASES;meta={'scope':'CLOSED_DAEMON_TASK_AND_QUIESCENT_COLLECTION_FIXTURE'}
            elif label=='linked_credit':
                rel='main_computer/credit_units.py';raw=(root/rel).read_bytes();linked={'credit_library.py':raw}
                source,cases=extended.CREDIT_SOURCE,extended.CREDIT_CASES
                meta={'scope':'ORIGINAL_CREDIT_MODULE_LINKED_WITH_SCALAR_OBJECT_ABI','original_path':rel,'original_sha256':inventory.sha(raw)}
            else:source,cases,meta=parser_slice(root,label.split('_')[0])
            row=run_fixture(source,cases,folder/label,linked_sources=linked,**opts);row.update(meta)
            if 'original_path' in meta and inventory.sha((root/meta['original_path']).read_bytes())!=meta['original_sha256']:row['status']='INPUT_CHANGED'
        except Exception as exc:row={'status':'REJECTED','error':f'{type(exc).__name__}: {exc}',**meta}
        fixtures[label]=row;print('CONSOLIDATION '+label+' '+row['status']+' '+str(row.get('native_matches',0))+'/'+str(row.get('cases',0)),flush=True)
    report.update(fixtures=fixtures,production_promotion=False,limitations=['strict long-option argv subset; no argparse help/abbreviation/SystemExit parity','bounded queues with native timed waits; closed daemon task targets and quiescent GC only; no general suspended-frame roots or asynchronous IO contract','integer values up to 128 decimal digits; ASCII text; one closed Decimal library via scalar boundary; remaining legacy-only probes are open gaps','closed lifted callables and nonescaping shared cells; bounded pure range cursor generators; no arbitrary suspended frames, send/throw/close; C3 local method dispatch; read-only descriptors; dataclass field construction only; singleton handled exception group only','finite binary64 and complex add/subtract/multiply; bit-exact probe encoding; nonfinite arithmetic and general float string formatting not admitted','bounded POSIX regular-file reads and exclusive delete=False temporary files; no arbitrary file descriptors or complete filesystem exception formatting','parser slices are not full service builds'])
    success=not report['coverage']['failures'] and all(row['status']==('EMITTED' if source_only else 'NATIVE_DIFFERENTIAL_PASS') for row in fixtures.values())
    if not success:report['status']='CONSOLIDATION_INCOMPLETE'
    elif report['coverage']['corpus_emission_complete']:
        report['status']='SOURCE_CORPUS_EMISSION_COMPLETE' if source_only else 'SCOPED_NATIVE_CONSOLIDATION_PASS'
    else:report['status']='SOURCE_CONSOLIDATION_PASS_WITH_OPEN_GAPS' if source_only else 'SCOPED_NATIVE_CONSOLIDATION_PASS_WITH_OPEN_GAPS'
    report['native_equivalence']='SCOPED_ADAPTER_PARSER_AND_LINKED_LIBRARY_CASES_ONLY' if success and not source_only else 'NOT_ESTABLISHED'
    (folder/'report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8');print('CONSOLIDATION '+report['status']+' '+str(report['summary']),flush=True);return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--project-root',type=Path,default=ROOT);p.add_argument('--wsl',action='store_true');p.add_argument('--bend',default='bend');p.add_argument('--timeout',type=int,default=600);p.add_argument('--source-only',action='store_true');a=p.parse_args(argv)
    folder=a.project_root/'runtime/reports/python3_to_bend2_consolidation_acceptance'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    r=run(a.project_root,folder,bend=a.bend,wsl=a.wsl,timeout=a.timeout,source_only=a.source_only);print('REPORT '+str(folder/'report.json'));return 0 if r['status'] in ('SOURCE_CORPUS_EMISSION_COMPLETE','SCOPED_NATIVE_CONSOLIDATION_PASS','SOURCE_CONSOLIDATION_PASS_WITH_OPEN_GAPS','SCOPED_NATIVE_CONSOLIDATION_PASS_WITH_OPEN_GAPS') else 2
if __name__=='__main__':raise SystemExit(main())
