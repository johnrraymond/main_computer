"""Differential admission for the shared object/effect backend on real source.

The configuration module is emitted in full. The SEH budget class is a
separately labeled source slice, never a complete SEH module certificate.
CPython runs only as the test oracle in a disposable directory.
"""
from __future__ import annotations
import argparse, ast, hashlib, json, os, subprocess, sys, tempfile, time, uuid
from pathlib import Path
from .service_objects import Compiler, translate_module
from .build import compile_native, unpack_native
from .compiler_semantics_gate import RUN_ELF
from . import native_execution as native

ROOT=Path(__file__).resolve().parents[2]
CONFIG='main_computer/contract_config.py'
STREAM='main_computer/seh/stream_writer.py'
AUTH='main_computer/slh/authenticator.py'
ADDR='0x'+'ab'*20
ADDR2='0x'+'12'*20
PROBES='''
def probe_default_path(network):
    return contract_config_path(network).name

def probe_write_load(payload, path, merge):
    p = write_contract_config(payload, path=path, merge_existing=merge)
    result = load_contract_config("dev", path=p, required=True)
    return (p.name, result[1], p.is_file())

def probe_read_bad(path, text):
    p = Path(path)
    p.write_text(text, encoding="utf-8")
    return load_contract_config("dev", path=p, required=True)

def probe_write_idempotent(payload, path):
    p = write_contract_config(payload, path=path)
    first = p.read_text(encoding="utf-8")
    write_contract_config(payload, path=path)
    return (first == p.read_text(encoding="utf-8"), p.is_file())
'''
BUDGET_PROBES='''
def probe_budget(limit, first, second, release):
    budget = SharedWriteBudget(limit)
    alias = budget
    a = budget.reserve(first)
    b = alias.reserve(second)
    alias.release(release)
    return (a, b, budget.snapshot(), alias is budget)

def probe_recover():
    budget = SharedWriteBudget(8)
    try:
        budget.release(1)
    except RuntimeError:
        pass
    a = budget.reserve(8)
    b = budget.reserve(1)
    budget.release(8)
    return (a, b, budget.snapshot())
'''
AUTH_PROBES='''
def probe_roundtrip(value):
    key, public = generate_identity()
    signature = sign_object(key, value)
    return (verify_object(public, value, signature), verify_object(public, {'wrong': True}, signature), len(public_key_fingerprint(public)))

def probe_b64(value):
    return (b64encode(value.encode('ascii')), b64decode(b64encode(value.encode('ascii'))))
'''
def auth_cases():
    # Fixed disposable test identities; randomized signatures are verified,
    # never compared byte-for-byte with the independent Python oracle.
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    import base64
    def pem(key):return key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode('ascii')
    key=ec.derive_private_key(1,ec.SECP256R1()); public=pem(key)
    wrong=pem(ec.derive_private_key(2,ec.SECP256R1()))
    wrong_curve=pem(ec.derive_private_key(1,ec.SECP384R1()))
    value={'z':2,'a':['hello',True,None]}
    data=json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
    sig=base64.urlsafe_b64encode(key.sign(data,ec.ECDSA(hashes.SHA256()))).rstrip(b'=').decode()
    return [('canonical_bytes',[value]),('public_key_fingerprint',[public]),('verify_object',[public,value,sig]),('verify_object',[wrong,value,sig]),('verify_object',[public,{'wrong':True},sig]),('verify_object',[public,value,'bad']),('verify_object',['not a key',value,sig]),('public_key_fingerprint',['not a key']),('public_key_fingerprint',[wrong_curve]),('probe_b64',['abc?']),('probe_b64',['']),('probe_roundtrip',[value])]
def config_cases():
    old={'schema':'main-computer.contracts.v1','network':'dev','contracts':{'HubCreditBridgeEscrow':{'address':ADDR},'ignored':{},' empty ':ADDR2}}
    new={'environment':'dev','network':'dev','z':ADDR,'a':ADDR2,'dry_run':True}
    return [
      ('clean_network_key',[' dev ']),('clean_network_key',['']),('clean_network_key',['../bad']),('clean_network_key',[None]),('clean_network_key',[False]),('clean_network_key',[123]),
      ('contract_config_path',['dev'],{'config_dir':'fixture'}),('contract_config_path',['dev'],{'repo_root':'repo'}),('probe_default_path',['dev']),
      ('is_evm_address',[ADDR]),('is_evm_address',['0x1234']),('is_evm_address',[None]),('is_evm_address',[' '+ADDR+' ']),
      ('_address_record',[ADDR]),('_address_record',[{'address':' '+ADDR+' '}]),('_address_record',[{'address':''}]),('_address_record',[None]),
      ('_raw_contract_container',[old]),('_raw_contract_container',[new]),('_raw_contract_container',[{'deployments':{'x':ADDR}}]),('_raw_contract_container',[None]),
      ('contract_records',[old]),('contract_records',[new]),('contract_records',[{' ':ADDR,'x':{'address':' '}}]),
      ('contract_address_map',[old]),('contract_address_map',[new]),('canonical_contract_key',[' HubCreditBridgeEscrow ']),('canonical_contract_key',['alpha_beta_lockout']),('canonical_contract_key',['other']),
      ('get_contract_record',[old,'hub_credit_bridge_escrow']),('get_contract_record',[old,'missing']),('get_contract_address',[old,'HubCreditBridgeEscrow']),('get_contract_address',[None,'unknown']),
      ('public_contract_config_payload',[new]),('public_contract_config_payload',[None]),('validate_contract_config',[old],{'expected_network':'dev'}),('validate_contract_config',[{'schema':'bad'}]),('validate_contract_config',[old],{'expected_network':'test'}),('validate_contract_config',[{'x':'bad'}]),('validate_contract_config',[{}]),
      ('load_contract_config',['dev'],{'path':'missing.json'}),('load_contract_config',['dev'],{'path':'missing.json','required':True}),
      ('probe_read_bad',['bad.json','{']),('probe_read_bad',['list.json','[]']),('probe_read_bad',['wrong.json','{"network":"test"}']),
      ('probe_write_load',[new,'work/dev.json',False]),('probe_write_load',[{'network':'dev','b':ADDR2},'work/dev.json',True]),('probe_write_load',[{'network':'dev','only':ADDR},'work/dev.json',False]),
      ('probe_write_idempotent',[new,'work/idem.json']),('write_contract_config',[None],{'path':'not_written.json'}),
    ]
def budget_cases():return [('probe_budget',[8,3,5,4]),('probe_budget',[8,6,3,6]),('probe_budget',[1,0,1,1]),('probe_budget',[0,0,0,0]),('probe_budget',[8,-1,2,0]),('probe_budget',[8,1,1,3]),('probe_recover',[])]

def sha(b):return hashlib.sha256(b).hexdigest()

def source_for(path,rel):
    raw=path.read_bytes();source=raw.decode('utf-8-sig')
    if rel==CONFIG:return source,PROBES,config_cases(),'ALL_SOURCE_FUNCTIONS_AND_INITIALIZATION',sha(raw)
    if rel==AUTH:return source,AUTH_PROBES,auth_cases(),'ALL_SOURCE_FUNCTIONS_AND_INITIALIZATION',sha(raw)
    if rel==STREAM:
        tree=ast.parse(source);cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='SharedWriteBudget')
        imports=[ast.get_source_segment(source,n) for n in tree.body if isinstance(n,(ast.Import,ast.ImportFrom))]
        segment=ast.get_source_segment(source,cls)
        return '\n'.join(imports)+'\n\n'+segment+'\n',BUDGET_PROBES,budget_cases(),'SOURCE_SLICE_SharedWriteBudget_NOT_COMPLETE_MODULE',sha(segment.encode())
    raise ValueError('no source-bound acceptance cases for '+rel)

ORACLE=r'''
import json,runpy,sys,struct
from pathlib import Path
path=Path(sys.argv[1]); data=json.loads(Path(sys.argv[2]).read_text(encoding='utf8'))
ns=runpy.run_path(str(path),run_name='source_bound_object_probe')
exec(compile(data['probes'],'<probes>','exec'),ns)
def enc(v):
    if v is None:return 'N;'
    if type(v) is bool:return 'B1;' if v else 'B0;'
    if type(v) is int:return 'I'+str(v)+';'
    if type(v) is float:return 'F'+struct.pack('>d',v).hex()+';'
    if type(v) is complex:return 'C'+struct.pack('>dd',v.real,v.imag).hex()+';'
    if isinstance(v,Path):
        s=v.as_posix();return 'P'+str(len(s))+':'+s
    if type(v) is str:return 'S'+str(len(v))+':'+v
    if type(v) is bytes:return 'Y'+str(len(v))+':'+v.hex()
    if type(v) in (list,tuple):return ('L' if type(v) is list else 'T')+'['+''.join(map(enc,v))+']'
    if type(v) is dict:return 'D['+''.join(enc(x) for kv in v.items() for x in kv)+']'
    raise RuntimeError('oracle unsupported result')
for case in data['cases']:
    try: v=ns[case[0]](*case[1],**(case[2] if len(case)==3 else {}))
    except Exception as e:print('ERR:'+type(e).__name__+':'+str(e))
    else:print('OK:'+enc(v))
'''

def oracle(path,probes,cases,folder,timeout):
    manifest=folder/'cases.json';manifest.write_text(json.dumps({'probes':probes,'cases':cases}),encoding='utf-8')
    with tempfile.TemporaryDirectory(prefix='py3-object-oracle-') as td:
        proc=subprocess.run([sys.executable,'-I','-c',ORACLE,str(path.resolve()),str(manifest.resolve())],cwd=td,capture_output=True,encoding='utf-8',timeout=min(timeout,60))
    if proc.returncode or proc.stderr:raise RuntimeError('oracle failed: '+proc.stderr[-4000:])
    lines=proc.stdout.splitlines()
    if len(lines)!=len(cases):raise RuntimeError('oracle output framing mismatch')
    return lines

def run_module(path,rel,folder,*,bend='bend',wsl=False,timeout=600,source_only=False,ready=True):
    path=Path(path).resolve();folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=True);raw=path.read_bytes()
    row={'backend':'service_objects','status':'INCOMPLETE','source_sha256':sha(raw),'native_matches':0,'cases':0,'production_promotion':False}
    try:
        source,probes,cases,scope,segment_hash=source_for(path,rel);row.update(scope=scope,cases=len(cases),compiled_source_sha256=segment_hash)
        code=translate_module(source,rel,cases=cases,probe_source=probes);data=code.encode('utf-8');(folder/'program.bend').write_bytes(data)
        row.update(status='EMITTED',bend_sha256=sha(data),oracle=oracle(path,probes,cases,folder,timeout))
        if not source_only and ready:
            result=compile_native(code,bend,wsl,timeout);(folder/'compiler.stderr.txt').write_text(result.stderr,encoding='utf-8');binary,compiler,h=unpack_native(result);elf=folder/'program.bin';elf.write_bytes(binary)
            row.update(status='LIBRARY_NATIVE_BUILT',binary_sha256=h,compiler_sha256=compiler)
            # Both runs use a fresh cwd, with only disposable relative paths.
            if wsl:proc=native._wsl(RUN_ELF.replace('cd "$work"\n','cd "$work"\nunset PY3_SERVICE_SOURCE_ROOT\n'),bend,h,source=binary,timeout=timeout)
            else:
                elf.chmod(0o700)
                env=os.environ.copy();env.pop('PY3_SERVICE_SOURCE_ROOT',None)
                with tempfile.TemporaryDirectory(prefix='py3-object-native-') as td:proc=subprocess.run([str(elf)],cwd=td,env=env,capture_output=True,encoding='utf-8',timeout=timeout)
            actual=proc.stdout.splitlines();expected=row['oracle'];row.update(actual=actual,exit=proc.returncode,stderr=proc.stderr,native_matches=sum(a==b for a,b in zip(expected,actual)))
            row['status']='LIBRARY_NATIVE_DIFFERENTIAL_PASS' if proc.returncode==0 and not proc.stderr and actual==expected else 'LIBRARY_NATIVE_DIFFERENTIAL_FAILED'
    except Exception as exc:row.update(status='LIBRARY_NATIVE_REJECTED' if 'bend_sha256' in row else 'REJECTED',error=f'{type(exc).__name__}: {exc}')
    if path.read_bytes()!=raw:row['status']='INPUT_CHANGED'
    (folder/'service_objects.json').write_text(json.dumps(row,indent=2)+'\n',encoding='utf-8')
    print('SERVICE_OBJECTS '+rel+' '+row['status']+' '+str(row['native_matches'])+'/'+str(row['cases']),flush=True)
    if row.get('error'):print(row['error'],flush=True)
    return row


def project_attempt(root,rel,folder,*,bend='bend',wsl=False,timeout=600,source_only=True,service_entry=False,without_temporal=False,progress=None):
    """Link the actual source closure; retain a fingerprinted ELF if possible.

    Entry mode is explicit. Neither the probe nor the service-entry ELF is
    certified for deployment; the latter still needs full runtime acceptance.
    """
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);root=Path(root);p=root/rel
    row={'status':'REJECTED','backend':'service_objects','production_promotion':False,'entry_abi':'service-none-return-v1' if service_entry else 'differential-probe-v1'}
    def phase(name, **details):
        if progress is not None:progress(name, **details)
    try:
        if without_temporal:row.update(profile='STABLE_HUB_WITHOUT_TEMPORAL',excluded_optional_subsystem='Temporal; configured runtime refuses startup')
        phase('LINK_BEGIN', entry=rel)
        compiler=Compiler(p.read_text(encoding='utf-8-sig'),rel,project_root=root,without_temporal=without_temporal,progress=progress)
        phase('LINK_END', modules=len(compiler.modules))
        code=compiler.compile(entry=not service_entry,service_entry=service_entry);data=code.encode('utf-8')
        row['continuation_interning']=compiler.helper_sharing
        phase('SOURCE_VERIFY_BEGIN', bytes=len(data))
        source_hashes={}
        for m in compiler.modules.values():
            raw=(root/m.path).read_bytes()
            text=raw.decode('utf-8-sig').replace('\r\n','\n').replace('\r','\n')
            if sha(text.encode('utf-8'))!=m.source_text_sha256:raise ValueError('linked source changed during emission: '+m.path)
            source_hashes[m.path]=sha(raw)
        (folder/'program.bend').write_bytes(data)
        phase('SOURCE_WRITTEN', path=str(folder/'program.bend'), bytes=len(data))
        row.update(status='SERVICE_ENTRY_EMITTED_NOT_CERTIFIED' if service_entry else 'ENTRY_PROBE_EMITTED_NOT_SERVICE_BUILD',modules=sorted(compiler.modules),bend_sha256=sha(data),source_sha256=source_hashes)
        if not source_only:
            from .proof_gate import version_ready
            phase('NATIVE_PREFLIGHT_BEGIN')
            pre=native.preflight(bend,wsl=wsl)
            phase('NATIVE_PREFLIGHT_END', ready=version_ready(pre,wsl=wsl))
            if not version_ready(pre,wsl=wsl):row.update(status='SERVICE_ENTRY_TOOLCHAIN_UNAVAILABLE' if service_entry else 'ENTRY_PROBE_TOOLCHAIN_UNAVAILABLE',toolchain=pre.detail)
            else:
                phase('NATIVE_BUILD_BEGIN', timeout_seconds=timeout)
                result=compile_native(code,bend,wsl,timeout);(folder/'compiler.stderr.txt').write_text(result.stderr,encoding='utf-8')
                phase('NATIVE_BUILD_END', exit_code=result.returncode)
                binary,compiler_hash,digest=unpack_native(result);(folder/'program.bin').write_bytes(binary)
                row.update(status='SERVICE_ENTRY_NATIVE_BUILT_NOT_CERTIFIED' if service_entry else 'ENTRY_PROBE_NATIVE_BUILT_NOT_SERVICE_BUILD',binary_sha256=digest,compiler_sha256=compiler_hash,binary_file='program.bin')
        if any(sha((root/path).read_bytes())!=digest for path,digest in row['source_sha256'].items()):row['status']='INPUT_CHANGED'
    except Exception as exc:row.update(status=('SERVICE_ENTRY_NATIVE_REJECTED' if service_entry else 'ENTRY_PROBE_NATIVE_REJECTED') if 'bend_sha256' in row else 'REJECTED',diagnostic=f'{type(exc).__name__}: {exc}')
    phase('PROJECT_ATTEMPT_END', status=row['status'], diagnostic=row.get('diagnostic',''))
    (folder/'report.json').write_text(json.dumps(row,indent=2)+'\n',encoding='utf-8');return row


def run(root,folder,**opts):
    root=Path(root).resolve();folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=True)
    rows={rel:run_module(root/rel,rel,folder/name,**opts) for rel,name in [(CONFIG,'contract_config'),(STREAM,'seh_budget'),(AUTH,'seh_authenticator')]}
    from .deployment import stage_seh, SEH_ENTRY
    from .stable_hub_compile import ENTRY
    try:
        with stage_seh(root) as (staged,manifest,check):
            seh=project_attempt(staged,SEH_ENTRY,folder/'seh_project',**opts);check();seh['deployment_namespace']=manifest
    except Exception as exc:seh={'status':'REJECTED','diagnostic':str(exc)}
    projects={'seh_project':seh,'hub_project':project_attempt(root,ENTRY,folder/'hub_project',**opts)}
    status='OBJECT_RUNTIME_DIAGNOSTICS_ONLY' if opts.get('source_only') else 'SOURCE_BOUND_GATES_PASS_NOT_FULL_SERVICES' if all(r['status']=='LIBRARY_NATIVE_DIFFERENTIAL_PASS' for r in rows.values()) else 'OBJECT_RUNTIME_ACCEPTANCE_INCOMPLETE'
    report={'status':status,'modules':rows,'project_attempts':projects,'production_promotion':False,'limitations':['bounded 128-digit integers, ASCII heap and queue waits; single closed Decimal library scalar ABI; quiescent-boundary GC and closed daemon task targets only; no general coroutine suspension or TLS/WebSocket/SDK integration','native object primitives and generated Bend control flow; no CPython fallback']}
    (folder/'report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--project-root',type=Path,default=ROOT);p.add_argument('--wsl',action='store_true');p.add_argument('--bend',default='bend');p.add_argument('--timeout',type=int,default=600);p.add_argument('--source-only',action='store_true');a=p.parse_args(argv)
    folder=a.project_root/'runtime/reports/python3_to_bend2_service_objects'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    r=run(a.project_root,folder,bend=a.bend,wsl=a.wsl,timeout=a.timeout,source_only=a.source_only);print('REPORT '+str(folder/'report.json'));return 0 if r['status']=='SOURCE_BOUND_GATES_PASS_NOT_FULL_SERVICES' else 2
if __name__=='__main__':raise SystemExit(main())
