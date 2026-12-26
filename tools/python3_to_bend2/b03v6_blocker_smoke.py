"""Isolated complete-body compilation and proof blocker campaign.
No production promotion; complete ELF is built only when the structural and
functional prerequisites pass (or explicitly requested for compile-only diagnosis).
The separate evaluators' schedulers and whole-binary refinement are not proven.
"""
from __future__ import annotations
import argparse, json, os, re, shutil, subprocess, sys, tempfile, uuid
from pathlib import Path
from collections import Counter
from . import b03v6_partition as part
from . import partition_affinity as affinity
from . import b03v_link_acceptance as link
from . import b03v_native_bakeoff as bake
from . import b03v_split_native_smoke as split
from . import proof_effects_lean as proof
from . import proof_adversarial_lean as adversarial
from . import b03_acceptance as b03
from . import b03_native_bindings as fdb
from . import b03d_records as records
from .service_objects import Compiler
from .service_objects_gate import ORACLE
from .docker_guest import atomic_json
from .docker_toolchain import route_campaign

ROOT=split.ROOT
DRIVER=Path(__file__).with_name('b03v6_mailbox_driver.c')
LEGACY_DRIVER=DRIVER.with_name('b03v6_mailbox_driver_v1.c')
LEGACY_DRIVER_SHA256='9325abe63425f12adeb65243bdffb9389a3d90a6486aaaa797ead47aae50699c'
RTS=['+RTS','--threads','1','--gpu','off','-RTS']
CYCLE='''
def cycle_a(items, n):
    items.append(n)
    if n == 0:
        return items
    return cycle_b(items,n-1)

def cycle_b(items, n):
    items.append(n)
    if n == 0:
        return items
    return cycle_a(items,n-1)

def cycle_probe():
    a = []
    b = cycle_a(a,5)
    return (a is b,a)
'''
ASYNC='''import threading

def setter(go, done):
    if go.wait(timeout=2):
        done.set()

def remote_wait(go, done):
    go.set()
    return done.wait(timeout=2)

def scheduler_probe():
    go = threading.Event()
    done = threading.Event()
    t = threading.Thread(target=setter,args=(go,done),daemon=True)
    t.start()
    result = remote_wait(go,done)
    t.join(timeout=3)
    return result
'''

CONCURRENT='''import threading

def remote_echo(value, gate, entered):
    entered.set()
    if not gate.wait(timeout=2):
        return -1
    return value

def requester(values, value, gate, entered, done):
    values.append(remote_echo(value, gate, entered))
    done.set()

def concurrent_probe():
    gate = threading.Event()
    first = threading.Event()
    second = threading.Event()
    entered_a = threading.Event()
    entered_b = threading.Event()
    values = []
    a = threading.Thread(target=requester,args=(values,17,gate,entered_a,first),daemon=True)
    b = threading.Thread(target=requester,args=(values,29,gate,entered_b,second),daemon=True)
    a.start()
    b.start()
    ea = entered_a.wait(timeout=2)
    eb = entered_b.wait(timeout=2)
    gate.set()
    x = first.wait(timeout=2)
    y = second.wait(timeout=2)
    a.join(timeout=2)
    b.join(timeout=2)
    return ea and eb and x and y and len(values)==2 and 17 in values and 29 in values
'''


def localize(obj, i):
    with obj.open('rb') as f:head=f.read(20)
    if len(head)!=20 or head[:4]!=b'\x7fELF' or head[5] not in (1,2) or int.from_bytes(head[16:18],'little' if head[5]==1 else 'big')!=1:raise ValueError('expected relocatable ELF object')
    exports={f'b03v6_part{i}'}|({'b03v_shared_scalar'} if not i else set())
    before=link.symbols(obj)
    if 'main' not in before or not (exports-{f'b03v6_part{i}'})<=before:raise ValueError('missing ELF exports')
    subprocess.run(['objcopy','--redefine-sym',f'main=b03v6_part{i}',str(obj)],check=True)
    rest=link.symbols(obj)-exports
    path=obj.with_suffix('.localize.txt');path.write_text('\n'.join(sorted(rest))+'\n')
    if rest:subprocess.run(['objcopy','--localize-symbols='+str(path),str(obj)],check=True)
    if link.symbols(obj)!=exports:raise ValueError('ELF exports drift')
    return sorted(exports)

def plan_files(folder,source,*,forced=None,max_decls=2400,strategy=None,weights=None,promoted=None):
    policy=None
    if forced is None:
        forced,policy=affinity.build_policy(source,strategy or affinity.DEFAULT_BUILD_STRATEGY,max_decls=max_decls,weights=weights)
    elif strategy is not None or weights is not None:
        raise ValueError('forced ownership cannot be combined with a partition strategy')
    folder.mkdir(parents=True,exist_ok=True);prefix,blocks,specs,parts=part.plan(source,forced=forced,max_decls=max_decls,promoted=promoted)
    owners=Counter(n for p in parts for n in p['owned'])
    if set(owners)!=set(specs) or set(owners.values())!={1}:raise ValueError('ownership incomplete or duplicate')
    for p in parts:
        d=folder/f'part{p["id"]:03}';d.mkdir(exist_ok=True)
        code=part.part_source(prefix,blocks,specs,p);row=part.check_part(code,blocks,specs,p)
        (d/'program.bend').write_bytes(code.encode());assets=link.scalar_assets(code,p['id']!=0);assets['b03v6_bridge.c']=part.bridge(p['imports'],specs,p['id']).encode()
        for n,data in assets.items():(d/n).write_bytes(data)
        p.update(row,asset_sha256={n:part.sha(data) for n,data in assets.items()},generated_declarations=len(bake.parse(code)[1]))
    (folder/'b03v6_parts.h').write_text(part.header(specs,parts),encoding='utf8')
    manifest={'schema':'py2bend.b03v6-partitions.v2','abi':'scheduler-mailbox-v1','source_sha256':part.sha(source),'original_declarations':len(blocks),'functions':len(specs),'specs':specs,'parts':parts,'driver_sha256':split.digest(DRIVER),'header_sha256':split.digest(folder/'b03v6_parts.h'),'scope':'ALL_ORIGINAL_BODIES_ACCOUNTED_FOR; ROOT_ENTRY_RENAMED_AND_WRAPPED; HELPERS_MAY_BE_CLONED; PROMOTED_HELPERS_OWNED_ONCE; NO_PROOF_OF_RUNTIME_REFINEMENT','promoted':sorted(promoted or ())}
    if policy is not None:manifest['partition_policy']=policy
    affinity.verify_policy(source,manifest)
    atomic_json(folder/'manifest.json',manifest)
    print('B03V6 PLAN',len(blocks),'declarations',len(specs),'functions',len(parts),'parts','max_generated',max(p['generated_declarations'] for p in parts),'additional_unsafe_annotations',sum(len(p['unsafe_annotations_added']) for p in parts),flush=True)
    return manifest

def verify_plan(folder,source,manifest):
    return _verify_plan(folder,source,manifest,historical_runtime=False)


def verify_historical_emitter_plan(folder,source,manifest):
    """Verify immutable reference inputs for emitter comparison only.

    The caller must independently bind the manifest to historical certification.
    Never use this mode to admit a current build or reusable object recipe.
    Only the root scalar runtime and the exact frozen v1 mailbox driver
    may differ from the installed runtime.
    """
    return _verify_plan(folder,source,manifest,historical_runtime=True)


def _verify_plan(folder,source,manifest,*,historical_runtime):
    # Reparse actual files, independently reconcile body and owner inventories;
    # verify all bridge/dispatcher inputs rather than relying on claimed counts.
    prefix,blocks=bake.parse(source);specs=manifest['specs'];parts=manifest['parts'];seen=Counter();covered=set();observed=[]
    if part.sha(source)!=manifest['source_sha256'] or split.digest(folder/'b03v6_parts.h')!=manifest['header_sha256'] or (folder/'b03v6_parts.h').read_text()!=part.header(specs,parts):raise ValueError('plan/header drift')
    if split.digest(DRIVER)!=manifest['driver_sha256']:
        # Old driver bytes are an emitter reference, never a current link
        # recipe. Do not accept an arbitrary or rehashed historical driver.
        if not (historical_runtime and manifest['driver_sha256']==LEGACY_DRIVER_SHA256
                and LEGACY_DRIVER.is_file() and split.digest(LEGACY_DRIVER)==LEGACY_DRIVER_SHA256):
            raise ValueError('driver drift')
    methods=sorted(specs)
    if not {n for n in blocks if part.METHOD.fullmatch(n)}<=set(specs) or not set(specs)<=set(blocks) or [p['id'] for p in parts]!=list(range(len(parts))):raise ValueError('original symbol inventory mismatch')
    for i,n in enumerate(methods,2):
        expected=part.spec_any(n,blocks[n],i)
        if any(specs[n].get(k)!=v for k,v in expected.items()):raise ValueError('original signature mismatch: '+n)
    deps=bake.graph(blocks)
    for n,ds in deps.items():
        if 'main' in ds and not any(t[0]=='main' for t in bake.TOK.finditer(blocks[n])):ds.discard('main')
    for p in parts:
        body=set(p['bodies']);imports=set(p['imports']);owned=set(p['owned'])
        if body&imports or body&set(specs)!=owned or not imports<=set(specs) or any(deps[n]-body-imports for n in body):raise ValueError('body ownership or dependency mismatch')
        if any(specs[n]['owner']==p['id'] for n in imports):raise ValueError('local function replaced with import')
        d=folder/f'part{p["id"]:03}';code=(d/'program.bend').read_text();row=part.check_part(code,blocks,specs,p)
        if any(row[k]!=p[k] for k in row):raise ValueError('part receipt drift')
        expected_code=part.part_source(prefix,blocks,specs,p)
        if code!=expected_code:raise ValueError('dispatch/entry recipe drift')
        expected_assets=link.scalar_assets(code,p['id']!=0);expected_assets['b03v6_bridge.c']=part.bridge(p['imports'],specs,p['id']).encode()
        recorded=p['asset_sha256']
        if set(recorded)!=set(expected_assets):raise ValueError('bridge/runtime asset inventory drift')
        for n,data in expected_assets.items():
            asset=d/n
            if not asset.is_file() or asset.is_symlink() or not asset.resolve().is_relative_to(d.resolve()):raise ValueError('invalid companion asset: '+str(asset))
            retained=asset.read_bytes()
            if part.sha(retained)!=recorded[n]:raise ValueError('retained companion hash drift: '+str(asset))
            if retained!=data:
                if not (historical_runtime and p['id']==0 and n=='native_scalar_effects.c'):
                    raise ValueError('bridge/runtime drift: '+str(asset))
        for n in p['owned']:
            if specs[n]['owner']!=p['id'] or specs[n]['body_sha256']!=part.sha(blocks[n].strip()):raise ValueError('owner mismatch')
            seen[n]+=1
        covered.update(p['bodies']);observed.append(row)
    if covered!=set(blocks) or set(seen)!=set(specs) or any(v!=1 for v in seen.values()):raise ValueError('coverage mismatch')
    if 'partition_policy' in manifest:
        affinity.verify_policy(source,manifest,prepared=affinity.inventory_from_graph(blocks,deps))
    return observed

def lean_manifest(folder,source,manifest,timeout=300):
    _,blocks=bake.parse(source);parts=manifest['parts'];specs=manifest['specs'];observed=verify_plan(folder,source,manifest)
    # Finite structural witness, NOT a proof that SHA256 is injective or that
    # C/Bend/bridge semantics are correct. Actual artifact observations and
    # expected originals are separately derived. The existing source-law
    # proof campaigns below remain separate obligations.
    # Owner-inventory theorems list every spec id; elaboration recursion and
    # heartbeats scale with the inventory, so size both from the plan.
    depth=max(8192,64*len(specs));beats=max(4000000,16000*len(specs))
    lines=['import Lean','set_option autoImplicit false',f'set_option maxRecDepth {depth}',f'set_option maxHeartbeats {beats}','namespace B03V6Manifest'];names=[]
    def theorem(name,left,right,neq=False):
        names.append('B03V6Manifest.'+name);lines.append(f'theorem {name} : {left} {"≠" if neq else "="} {right} := by '+('decide' if neq else 'rfl'))
    def q(s):return json.dumps(s,ensure_ascii=True)
    def nums(items):return '(['+','.join(map(str,items))+'] : List Nat)'
    theorem('unique_owner_inventory',q(part.sha(','.join(map(str,sorted(s['id'] for s in specs.values()))))),q(part.sha(','.join(map(str,sorted(specs[n]['id'] for p in parts for n in p['owned']))))))
    for p,row in zip(parts,observed):
        exp=part.sha('\n'.join(n+' '+part.sha(blocks[n].strip()) for n in sorted(p['bodies'])))
        theorem(f'body_inventory_{p["id"]}',q(exp),q(row['body_digest']))
    # Mutate actual emitted source, not merely a boolean in the report.
    p=next(p for p in parts if p['imports']);n=p['imports'][0];d=folder/f'part{p["id"]:03}'
    code=(d/'program.bend').read_text();sid=specs[n]['id'];mut=code.replace(f'Link.req{sid}(',f'Link.req{sid+100000}(',1)
    if mut==code:raise ValueError('negative not applied')
    try:part.check_part(mut,blocks,specs,p)
    except ValueError:pass
    else:raise ValueError('corrupt import accepted')
    (folder/'mutated-import.bend').write_text(mut)
    theorem('wrong_target_artifact',q(part.sha(code)),q(part.sha(mut)),True)
    owner_ids=sorted(s['id'] for s in specs.values());theorem('duplicate_owner',q(part.sha(','.join(map(str,owner_ids)))),q(part.sha(','.join(map(str,owner_ids+[owner_ids[0]])))),True)
    theorem('missing_owner',q(part.sha(','.join(map(str,owner_ids)))),q(part.sha(','.join(map(str,owner_ids[:-1])))),True)
    lines += ['#print axioms '+n.split('.')[-1] for n in names]+['end B03V6Manifest','']
    book=folder/'PartitionManifest.lean';book.write_text('\n'.join(lines))
    result=proof.kernel(book,names,timeout);result['scope']='FINITE_BODY_HASH_EQUALITY_AND_OWNER_INVENTORY_NOT_SEMANTIC_REFINEMENT';result['negative_import_rejected']=True;result['annotations_added']=sum(len(p['unsafe_annotations_added']) for p in parts)
    return result

def build_object(folder,p,bend,cc,env,budget,cache,native_emitter=None):
    d=folder/f'part{p["id"]:03}';artifact=d/'part.o';recipe={'source_sha256':p['source_sha256'],'asset_sha256':p['asset_sha256'],'bend':split.digest(bend),'cc':split.digest(cc),'localizer':split.digest(shutil.which('objcopy')),'part_id':p['id'],'image_id':env.get('PY2BEND_IMAGE_ID'),'flags':['-std=c11','-O0','-fno-lto','-c']}
    # Stock cache entries remain valid. New optimized objects have their own
    # explicit compiler provenance and are reusable only by the same emitter.
    stock_recipe=recipe
    if native_emitter is not None:
        recipe={**stock_recipe,'native_emitter':native_emitter.identity}
    caches=cache if isinstance(cache,(tuple,list)) else ([cache] if cache else [])
    for root in caches:
        old=root/folder.name/d.name
        if not (old/'build.json').is_file():continue
        prev=json.loads((old/'build.json').read_text());obj=old/'part.o';c=old/'program.c'
        compatible=prev.get('recipe') in (stock_recipe,recipe)
        if not compatible and native_emitter is not None and prev.get('status')=='PASS':
            compatible=native_emitter.accepts_prior(prev,stock_recipe)
        if prev.get('status')=='PASS' and compatible and obj.is_file() and c.is_file() and split.digest(obj)==prev['object']['sha256'] and split.digest(c)==prev['c_sha256']:
            # Reuse only hash-verified, matching source and companion inputs.
            for n,h in {'program.bend':p['source_sha256'],**p['asset_sha256']}.items():
                if not (old/n).is_file() or split.digest(old/n)!=h:raise ValueError('cached input drift: '+str(old/n))
            if native_emitter is not None:native_emitter.check_output(p,c)
            shutil.copy2(obj,artifact);shutil.copy2(c,d/'program.c')
            prev['reused_from']=str(old);prev['object']=split.elf_record(artifact)
            if link.symbols(artifact)!={f'b03v6_part{p["id"]}'}|({'b03v_shared_scalar'} if not p['id'] else set()):raise ValueError('cached ELF symbol drift')
            atomic_json(d/'build.json',prev);print('B03V6 PART',p['id'],'REUSED',str(old),flush=True);return prev
    row={'recipe':recipe,'stages':{},'status':'FAILED'}
    if native_emitter is not None:
        row['emitter_validation_report']=str(native_emitter.validation_report)
        native_emitter.check_ready()
    # Native compiler scratch lives on the guest filesystem rather than the
    # Windows bind mount; inputs and all completed outputs are retained.
    with tempfile.TemporaryDirectory(prefix='b03v6-object-') as td:
        scratch=Path(td)
        for n in ('program.bend',*p['asset_sha256']):shutil.copy2(d/n,scratch/n)
        if split.digest(scratch/'program.bend')!=p['source_sha256'] or any(split.digest(scratch/n)!=h for n,h in p['asset_sha256'].items()):raise ValueError('compiler input drift')
        emitter_cmd=[bend] if native_emitter is None else list(native_emitter.command)
        for label,command in [('BEND_TO_C',[*emitter_cmd,'program.bend','-o','program.c']),('CLANG_OBJECT',[cc,'-std=c11','-O0','-fno-lto','-c','program.c','-o','part.o'])]:
            r=bake.budget_stage(d,row,label,command,cwd=scratch,env=env,budget=budget)
            if label=='BEND_TO_C' and r['status']=='PASS':
                if not (scratch/'program.c').is_file() or not (scratch/'program.c').stat().st_size:raise ValueError('Bend emitted no C for part '+str(p['id']))
                shutil.copy2(scratch/'program.c',d/'program.c')
                if native_emitter is not None:native_emitter.check_output(p,d/'program.c')
            if r['status']!='PASS':
                row['status']=label+'_'+r['status']
                error=(d/(label+'.stderr.log')).read_text(encoding='utf8',errors='replace')
                row['diagnostic']=error[-12000:]
                row['stderr_path']=str(d/(label+'.stderr.log'));row['stdout_path']=str(d/(label+'.stdout.log'));row['actual_exit']=r.get('exit_code')
                print('B03V6 PART STDERR',folder.name,p['id'],label,row['diagnostic'],flush=True)
                atomic_json(d/'build.json',row);return row
        row['exports']=localize(scratch/'part.o',p['id']);shutil.copy2(scratch/'part.o',artifact)
    row.update(status='PASS',object=split.elf_record(artifact),c_sha256=split.digest(d/'program.c'));atomic_json(d/'build.json',row);return row

def build_all(folder,manifest,bend,cc,env,budget,cache=None,native_emitter=None):
    result={'status':'INCOMPLETE','parts':{},'stages':{}}
    if native_emitter is not None:native_emitter.check_plan(manifest)
    # Largest units first: expose peak compiler memory blockers early.
    for p in sorted(manifest['parts'],key=lambda p:(-p['generated_declarations'],p['id'])):
        print('B03V6 PART',folder.name,p['id'],p['generated_declarations'],'BEGIN',flush=True)
        r=build_object(folder,p,bend,cc,env,budget,cache) if native_emitter is None else build_object(folder,p,bend,cc,env,budget,cache,native_emitter)
        result['parts'][str(p['id'])]=r;atomic_json(folder/'build.json',result)
        if r['status']!='PASS':result['status']=f'PART_{p["id"]}_{r["status"]}';atomic_json(folder/'build.json',result);return result
    driver=folder/'driver.c';shutil.copy2(DRIVER,driver)
    cc_cmd=[cc,'-std=c11','-O0','-fno-lto','-c',str(driver),'-o',str(folder/'driver.o')]
    if bake.budget_stage(folder,result,'DRIVER_OBJECT',cc_cmd,cwd=folder,env=env,budget=budget)['status']!='PASS':
        result['status']='DRIVER_OBJECT_FAILED';result['logs']=retained_logs(folder);atomic_json(folder/'build.json',result);return result
    objects=[str(folder/f'part{p["id"]:03}'/'part.o') for p in manifest['parts']]
    elf=folder/'linked.bin';cmd=[cc,'-fno-lto',str(folder/'driver.o'),*objects,'-lpthread','-lm','-ldl','-o',str(elf)]
    if bake.budget_stage(folder,result,'ELF_LINK',cmd,cwd=folder,env=env,budget=budget)['status']!='PASS':
        result['status']='ELF_LINK_FAILED';result['logs']=retained_logs(folder);atomic_json(folder/'build.json',result);return result
    result.update(status='COMPLETE_ELF_BUILT_NOT_CERTIFIED',linked=split.elf_record(elf),driver_object=split.elf_record(folder/'driver.o'))
    # A missing object must break linking, not silently dispatch to a fallback.
    if len(objects)>1:
        missing_cmd=[x for x in cmd if x!=objects[-1]][:-1]+[str(folder/'missing.bin')]
        neg=subprocess.run(missing_cmd,cwd=folder,env=env,capture_output=True,text=True,timeout=1800)
        result['missing_component']={'exit':neg.returncode,'stderr':neg.stderr[-4000:]}
        if neg.returncode==0 or f'b03v6_part{len(objects)-1}' not in neg.stderr:result['status']='MISSING_COMPONENT_CONTROL_FAILED'
    atomic_json(folder/'build.json',result);return result

def execute(folder,env,budget,expected,*,stderr=None,minimum_pending=0,fault=False):
    d=folder/('negative' if fault else 'execution');d.mkdir(exist_ok=True);runenv=dict(env)
    if fault:runenv['B03V6_REFUSE_REPLY']='1'
    row={'stages':{}};r=bake.budget_stage(d,row,'EXECUTE',['timeout','--kill-after=5','120',str(folder/'linked.bin'),*RTS],cwd=d,env=runenv,budget=budget)
    out=(d/'EXECUTE.stdout.log').read_text().splitlines();err=(d/'EXECUTE.stderr.log').read_text().splitlines();receipt=d/'bridge-receipt.txt'
    calls=dict(line.split() for line in receipt.read_text().splitlines()) if receipt.is_file() else {}
    good=(r['exit_code']==97 and any('injected reply failure' in l for l in err)) if fault else (r['status']=='PASS' and out==expected and err==(stderr or []) and int(calls.get('peak_pending',0))>=minimum_pending and bool(calls))
    trace=d/'bridge-trace.jsonl'
    result={'status':'PASS' if good else 'FAIL','actual':out,'expected':None if fault else expected,'stderr':err,'expected_stderr_contains':['injected reply failure'] if fault else [],'expected_stderr':stderr or [],'expected_exit':97 if fault else 0,'actual_exit':r['exit_code'],'bridge':calls,'minimum_peak_pending':minimum_pending,'fault_injected':fault,'failed_assertions':([] if good else ([x for x,ok in [('exit code 97',r['exit_code']==97),('injected reply failure',any('injected reply failure' in l for l in err))] if not ok] if fault else [x for x,ok in [('execution status PASS',r['status']=='PASS'),('stdout equals Python oracle',out==expected),('stderr equals expected',err==(stderr or [])),('minimum pending request count',int(calls.get('peak_pending',0))>=minimum_pending),('bridge receipt present',bool(calls))] if not ok])),'stage':r,'binary':str(folder/'linked.bin'),'stdout_path':str(d/'EXECUTE.stdout.log'),'stderr_path':str(d/'EXECUTE.stderr.log'),'bridge_trace_path':str(trace),'bridge_trace_tail':trace.read_text().splitlines()[-40:] if trace.is_file() else []}
    if not good:print('B03V6 DIFFERENTIAL_FAILURE',json.dumps(result,default=str),flush=True)
    else:print('B03V6 EXECUTION_EVIDENCE',json.dumps({k:result[k] for k in ('status','actual','expected','stderr','actual_exit','bridge','fault_injected','bridge_trace_path')},default=str),flush=True)
    return result

def financial_source(folder):
    project=folder/'project';project.mkdir(parents=True)
    for n in records.FILES:
        q=project/n;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes((ROOT/n).read_bytes())
    src=records.PROBE+link.EXTRA+CYCLE;cases=link.CASES+[('cycle_probe',[])];entry=project/'entry.py';entry.write_text(src);casefile=folder/'cases.json';casefile.write_text(json.dumps({'probes':'','cases':cases}))
    reference=ORACLE.replace('ns=runpy.run_path','sys.path.insert(0,str(path.parent))\nns=runpy.run_path',1)
    pr=subprocess.run([sys.executable,'-I','-c',reference,str(entry),str(casefile)],cwd=folder,capture_output=True,text=True,timeout=60)
    if pr.returncode or pr.stderr or len(pr.stdout.splitlines())!=len(cases):raise ValueError('financial oracle '+pr.stderr)
    code=Compiler(src,'entry.py',project_root=project).compile(cases=cases)
    selected={link.name(m,n):1 for m,n in link.TARGETS};selected[link.name('entry','cycle_a')]=1;selected[link.name('entry','cycle_b')]=2
    return code,selected,pr.stdout.splitlines()

def async_source(folder):
    code=Compiler(ASYNC,'async_probe.py').compile(cases=[('scheduler_probe',[])])
    # Python oracle: remote call must wake a task resident in caller evaluator.
    scope={};exec(ASYNC,scope);assert scope['scheduler_probe']() is True
    return code,{link.name('async_probe','remote_wait'):1},['OK:B1;']

def concurrent_source(folder):
    code=Compiler(CONCURRENT,'concurrent_probe.py').compile(cases=[('concurrent_probe',[])])
    scope={};exec(CONCURRENT,scope);assert scope['concurrent_probe']() is True
    return code,{link.name('concurrent_probe','remote_echo'):1},['OK:B1;']


def flow_codec_source():
    from .service_objects import RUNTIME
    flow=RUNTIME[RUNTIME.index('type ServiceFlow is Data:'):RUNTIME.index('def PyNative.scalar')]
    codec=part.COMMON[part.COMMON.index('def Link.pack('):]
    wires=['n','rH123','eH456','b','c','r','e']
    code='import Base\n\n'+flow+codec+'\ndef main() -> IO(Unit):\n  do IO<Unit>:\n'
    for i,wire in enumerate(wires):
        code+=f'    f{i} : ServiceFlow <- Link.unpack({json.dumps(wire)})\n    IO.write(Link.pack(f{i}) ++ "\\n")\n'
    return code,wires


def retained_logs(folder):
    logs=[]
    for p in sorted(folder.rglob('*.log')):
        if not p.is_file():continue
        content=p.read_text(encoding='utf8',errors='replace')
        if content.strip():logs.append({'path':str(p),'tail':content[-12000:]})
    return logs


def compile_control(folder,code,cc,bend,env,budget,expected,*,native_emitter=None):
    if native_emitter is not None:native_emitter.check_ready()
    result=bake.compile_arm(folder,code,cc,bend,env,budget,None,**({"native_command":native_emitter.command} if native_emitter is not None else {}))
    if native_emitter is not None:native_emitter.check_ready()
    if result['status']!='FULL_ELF_BUILT_NOT_CERTIFIED':
        result['logs']=retained_logs(folder);return result
    elf=folder/'input'/'program.bin';elf.chmod(0o700)
    row={'stages':{}};stage=bake.budget_stage(folder,row,'CONTROL_EXECUTE',['timeout','--kill-after=5','120',str(elf),*RTS],cwd=folder,env=env,budget=budget)
    actual=(folder/'CONTROL_EXECUTE.stdout.log').read_text().splitlines();err=(folder/'CONTROL_EXECUTE.stderr.log').read_text().splitlines()
    result.update(expected=expected,actual=actual,stderr=err,expected_exit=0,actual_exit=stage['exit_code'],execution=stage,logs=retained_logs(folder))
    result['status']='PROBE_DIFFERENTIAL_PASS' if actual==expected and not err and stage['exit_code']==0 and stage['status']=='PASS' else 'CONTROL_DIFFERENTIAL_FAILED'
    atomic_json(folder/'report.json',result);return result


def run_flow_codec(folder,bend,cc,env,budget):
    code,wires=flow_codec_source()
    result=compile_control(folder,code,cc,bend,env,budget,wires)
    result['status']='PASS' if result['status']=='PROBE_DIFFERENTIAL_PASS' else result['status']
    if result['status']!='PASS':
        for label in ('BEND_TO_C','CLANG_O0'):
            path=folder/(label+'.stderr.log')
            if path.is_file() and path.stat().st_size:
                print('B03V6 FLOW CODEC STDERR',label,path.read_text(encoding='utf8',errors='replace')[-12000:],flush=True)
    return result


def run_probe(folder,make,bend,cc,env,budget,cache,*,min_pending=1,emitter_factory=None,planner=None):
    folder.mkdir(parents=True,exist_ok=True);code,forced,expected=make(folder)
    m=planner(folder,code,forced) if planner is not None else plan_files(folder,code,forced=forced)
    native_emitter=emitter_factory(m) if emitter_factory is not None else None
    build=build_all(folder,m,bend,cc,env,budget,cache,**({"native_emitter":native_emitter} if native_emitter is not None else {}))
    if build['status']!='COMPLETE_ELF_BUILT_NOT_CERTIFIED':return {'status':build['status'],'build':str(folder/'build.json'),'logs':retained_logs(folder)}
    base=compile_control(folder/'monolithic',code,cc,bend,env,budget,expected,**({"native_emitter":native_emitter} if native_emitter is not None else {}))
    if base['status']!='PROBE_DIFFERENTIAL_PASS':return {'status':'MONOLITHIC_CONTROL_FAILED','baseline':base}
    positive=execute(folder,env,budget,expected,minimum_pending=min_pending);negative=execute(folder,env,budget,expected,fault=True) if positive['status']=='PASS' else {'status':'NOT_RUN'}
    verify_plan(folder,code,m)
    return {'status':'PASS' if positive['status']==negative['status']=='PASS' else 'NATIVE_DIFFERENTIAL_OR_CONTROL_FAILED','positive':positive,'negative':negative,'baseline':base,'linked':build['linked']}

def run_fdb(folder,bend,cc,env,budget,cache,*,emitter_factory=None,planner=None):
    folder.mkdir(parents=True,exist_ok=True);src,h,linked=fdb.transaction_source(ROOT)
    code=Compiler(src,'probe.py').compile(service_entry=True)
    _,blocks=bake.parse(code);target=link.name('probe','_configure_fdb_transaction_safety')
    if target not in blocks:raise ValueError('FDB safety boundary unresolved: '+target)
    m=planner(folder,code,{target:1}) if planner is not None else plan_files(folder,code,forced={target:1})
    native_emitter=emitter_factory(m) if emitter_factory is not None else None
    build=build_all(folder,m,bend,cc,env,budget,cache,**({"native_emitter":native_emitter} if native_emitter is not None else {}))
    if build['status']!='COMPLETE_ELF_BUILT_NOT_CERTIFIED':return {'status':build['status'],'build':str(folder/'build.json'),'logs':retained_logs(folder)}
    fixture=ROOT/fdb.SDK_FIXTURE;lib=folder/'libfdb_c.so';subprocess.run([cc,'-std=c11','-shared','-fPIC','-pthread',str(fixture),'-o',str(lib)],check=True)
    runtime=dict(env);runtime['LD_LIBRARY_PATH']=str(folder)
    for k in ('MAIN_COMPUTER_STABLE_HUB_FDB_TIMEOUT_MS','MAIN_COMPUTER_STABLE_HUB_FDB_RETRY_LIMIT'):runtime.pop(k,None)
    row=execute(folder,runtime,budget,['B03_FDB_CALLBACK_ABI_PASS'],stderr=fdb.EXPECTED_TRACE,minimum_pending=1);row['scope']='INJECTED_SDK_NOT_LIVE_FDB';row['fixture_sha256']=split.digest(fixture);verify_plan(folder,code,m);return row

def actual_entry_guard(folder,env,budget):
    # This invokes the exact full linked service ELF, but forces refusal before
    # module initialization or network/ledger operations. No production start.
    work=folder/'guard';work.mkdir(exist_ok=True);runtime=dict(env);runtime['MAIN_COMPUTER_STABLE_TEMPORAL_ADDRESS']='disposable.invalid:7233'
    row={'stages':{}};stage=bake.budget_stage(work,row,'EXECUTE',['timeout','--kill-after=5','60',str(folder/'linked.bin'),*RTS],cwd=work,env=runtime,budget=budget)
    err=(work/'EXECUTE.stderr.log').read_text();out=(work/'EXECUTE.stdout.log').read_text()
    return {'status':'PASS' if stage['exit_code']==1 and 'Temporal configured but excluded from native deployment profile' in err and not out else 'FAIL','stage':stage,'stderr':err,'stdout':out,'binary_sha256':split.digest(folder/'linked.bin'),'scope':'ACTUAL_SERVICE_ENTRY_TEMPORAL_EXCLUSION_NEGATIVE_ONLY'}

def run(folder,previous,budget,cache,max_decls,compile_despite_blockers=False,*,native_emitter=None,full_caches=None,partition_strategy=affinity.DEFAULT_BUILD_STRATEGY,partition_weights=None,partition_profile=None):
    folder.mkdir(parents=True,exist_ok=False);r={'schema':'py2bend.b03v6-blocker-smoke.v1','status':'INCOMPLETE','production_promotion':False,'whole_service_proof':'NOT_ESTABLISHED','whole_service_execution':'NOT_RUN','abi':'scheduler-mailbox-v1','stages':{}}
    def save():atomic_json(folder/'report.json',r)
    def stage(name,fn):
        print('B03V6',name,'BEGIN',flush=True)
        try:row=fn()
        except Exception as exc:row={'status':'ERROR','diagnostic':f'{type(exc).__name__}: {exc}'}
        r['stages'][name]=row;save();print('B03V6',name,row['status'],row.get('diagnostic',''),flush=True)
        if row['status'] not in ('PASS','KERNEL_OK','B03_SCOPED_SOURCE_LAWS_VERIFIED','LEAN_ADVERSARIAL_LAWS_SCOPED_OK','COMPLETE_ELF_BUILT_NOT_CERTIFIED'):
            if name=='FULL_BINARY':
                failures={k:v for k,v in row.get('parts',{}).items() if v.get('status')!='PASS'}
                print('B03V6 STAGE_DIAGNOSTIC',name,json.dumps({'status':row['status'],'failed_parts':failures,'completed':sum(v.get('status')=='PASS' for v in row.get('parts',{}).values()),'diagnostic':row.get('diagnostic'),'logs':row.get('logs'),'build_report':str(folder/'full/build.json')},default=str),flush=True)
            else:print('B03V6 STAGE_DIAGNOSTIC',name,json.dumps(row,default=str),flush=True)
        return row
    env=dict(os.environ)
    for k in ('BENDTT','PY3_SERVICE_SOURCE_ROOT','B03V6_REFUSE_REPLY','LD_LIBRARY_PATH'):env.pop(k,None)
    env['BENDRTS']='';env['BEND_NO_TELEMETRY']='1';bend=shutil.which('bend');cc='/usr/bin/clang-19'
    try:
        if not bend or subprocess.check_output([bend,'version'],text=True).strip()!='bend 2.0.40' or env.get('CC')!=cc:raise ValueError('certified toolchain required')
        raw,entry,verify=split.retained(ROOT,previous);source=raw.decode();r['input_sha256']=entry['bend_sha256'];r['source_sha256']=entry['source_sha256'];save()
        if partition_profile is not None:
            if partition_weights is not None:raise ValueError('duplicate partition profile input')
            partition_weights=affinity.load_weights(partition_profile,source)
        r['partition_strategy']=partition_strategy;save()
        full=folder/'full';manifest=None
        def make_full():
            nonlocal manifest
            manifest=plan_files(full,source,max_decls=max_decls,strategy=partition_strategy,weights=partition_weights);return {'status':'PASS','parts':len(manifest['parts']),'original_declarations':manifest['original_declarations'],'functions':manifest['functions'],'max_generated_declarations':max(p['generated_declarations'] for p in manifest['parts']),'unsafe_annotations_added':sum(len(p['unsafe_annotations_added']) for p in manifest['parts']),'manifest_sha256':split.digest(full/'manifest.json')}
        native_wanted={'FLOW_CODEC_NATIVE':'PASS','SCHEDULER_NATIVE':'PASS','CONCURRENT_MAILBOX_NATIVE':'PASS','NESTED_FINANCIAL_NATIVE':'PASS','FDB_CALLBACK_NATIVE':'PASS'}
        codec=stage('FLOW_CODEC_NATIVE',lambda:run_flow_codec(folder/'flow_codec',bend,cc,env,budget))
        if codec['status']=='PASS':
            scheduler=stage('SCHEDULER_NATIVE',lambda:run_probe(folder/'scheduler',async_source,bend,cc,env,budget,cache))
            if scheduler['status']=='PASS':
                concurrent=stage('CONCURRENT_MAILBOX_NATIVE',lambda:run_probe(folder/'concurrent',concurrent_source,bend,cc,env,budget,cache,min_pending=2))
                if concurrent['status']=='PASS':
                    stage('NESTED_FINANCIAL_NATIVE',lambda:run_probe(folder/'financial',financial_source,bend,cc,env,budget,cache,min_pending=6))
                    stage('FDB_CALLBACK_NATIVE',lambda:run_fdb(folder/'fdb',bend,cc,env,budget,cache))
                else:
                    for name in ('NESTED_FINANCIAL_NATIVE','FDB_CALLBACK_NATIVE'):r['stages'][name]={'status':'BLOCKED_BY_CONCURRENT_MAILBOX'}
            else:
                for name in ('CONCURRENT_MAILBOX_NATIVE','NESTED_FINANCIAL_NATIVE','FDB_CALLBACK_NATIVE'):r['stages'][name]={'status':'BLOCKED_BY_SCHEDULER'}
        else:
            for name in native_wanted:
                if name!='FLOW_CODEC_NATIVE':r['stages'][name]={'status':'BLOCKED_BY_FLOW_CODEC'}
        native_ok=all(r['stages'].get(n,{}).get('status')==s for n,s in native_wanted.items())
        proof_wanted={'FULL_CLOSURE':'PASS','LEAN_PARTITION_MANIFEST':'KERNEL_OK','SOURCE_LAWS':'B03_SCOPED_SOURCE_LAWS_VERIFIED','ADVERSARIAL_LAWS':'LEAN_ADVERSARIAL_LAWS_SCOPED_OK'}
        if native_ok or compile_despite_blockers:
            stage('FULL_CLOSURE',make_full)
            if manifest is not None:stage('LEAN_PARTITION_MANIFEST',lambda:lean_manifest(full,source,manifest))
            # Fresh proof verification is mandatory before normal full ELF generation.
            stage('SOURCE_LAWS',lambda:b03.run(ROOT,folder/'source_laws',argparse.Namespace(wsl=False,bend='bend',lean='auto',timeout=600,source_only=False,proof_only=True,skip_reference_tests=False,without_temporal=True)))
            stage('ADVERSARIAL_LAWS',lambda:adversarial.run(ROOT,folder/'adversarial_laws',False,300))
        else:
            for name in proof_wanted:r['stages'][name]={'status':'DEFERRED_NATIVE_BLOCKERS'}
            print('B03V6 PROOF_RECHECK_DEFERRED_NATIVE_BLOCKERS',flush=True)
        wanted={**native_wanted,**proof_wanted}
        r['blockers']=[n for n,s in wanted.items() if r['stages'].get(n,{}).get('status')!=s];save()
        if native_emitter is not None and compile_despite_blockers:raise ValueError('selective full build cannot bypass blockers')
        if manifest is not None and (not r['blockers'] or compile_despite_blockers):
            if native_emitter is None:
                stage('FULL_BINARY',lambda:build_all(full,manifest,bend,cc,env,budget,cache))
            else:
                stage('FULL_BINARY',lambda:build_all(full,manifest,bend,cc,env,budget,full_caches if full_caches is not None else cache,native_emitter))
            verify_plan(full,source,manifest)
            if r['stages']['FULL_BINARY']['status']=='COMPLETE_ELF_BUILT_NOT_CERTIFIED':
                guard=stage('ACTUAL_BINARY_ENTRY_GUARD',lambda:actual_entry_guard(full,env,budget))
                if guard['status']!='PASS':r['blockers'].append('ACTUAL_BINARY_ENTRY_GUARD')
        else:r['stages']['FULL_BINARY']={'status':'BLOCKED_BY_PRECONDITIONS'}
        if r['stages']['FULL_BINARY']['status']!='COMPLETE_ELF_BUILT_NOT_CERTIFIED' and 'FULL_BINARY' not in r['blockers']:r['blockers'].append('FULL_BINARY:'+r['stages']['FULL_BINARY']['status'])
        verify();r['source_integrity']='PASS';r['full_binary_status']=r['stages']['FULL_BINARY']['status'];r['status']='FULL_ELF_BUILT_SCOPED_GATES_PASS_NOT_SERVICE_CERTIFIED' if not r['blockers'] and r['full_binary_status']=='COMPLETE_ELF_BUILT_NOT_CERTIFIED' else 'BLOCKERS_RECORDED'
        # Deliberately do not start a resident Stable Hub with unknown
        # credentials/configuration; full native endpoint acceptance is a
        # remaining gate. Extra unsafe annotations are not proved here.
        r['remaining']=['FULL_NATIVE_SERVICE_ADVERSARIAL_EXECUTION_NOT_RUN','UNIVERSAL_PARTITION_REFINEMENT_NOT_ESTABLISHED','ADDED_UNSAFE_ANNOTATIONS_REQUIRE_REVIEW','LIVE_FDB_NOT_TESTED']
    except Exception as exc:r['diagnostic']=f'{type(exc).__name__}: {exc}'
    save();return r

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',type=Path,required=True);p.add_argument('--resume',type=Path);p.add_argument('--budget-gib',type=float,default=16);p.add_argument('--max-declarations',type=int,default=2400);p.add_argument('--compile-despite-blockers',action='store_true',help='Generate complete experimental ELF even if semantic probes fail; never execute the service');p.add_argument('--partition-strategy',choices=affinity.BUILD_STRATEGIES,default=affinity.DEFAULT_BUILD_STRATEGY);p.add_argument('--partition-profile',type=Path);a=p.parse_args(argv)
    if (a.partition_strategy=='profile') != (a.partition_profile is not None):p.error('profile strategy requires --partition-profile, other strategies forbid it')
    if not 1<=a.budget_gib<=19 or not 500<=a.max_declarations<=8000:p.error('invalid resource bounds')
    routed=route_campaign('b03v6_blocker_smoke',argv)
    if routed is not None:return routed
    base=ROOT/'runtime/reports/python3_to_bend2_b03v6';cache=a.resume.resolve() if a.resume else None
    if cache and not cache.is_relative_to(base.resolve()):p.error('resume must be a B03V6 report directory')
    folder=base/uuid.uuid4().hex[:16];r=run(folder,a.run.resolve(),int(a.budget_gib*2**30),cache,a.max_declarations,a.compile_despite_blockers,partition_strategy=a.partition_strategy,partition_profile=a.partition_profile);print('B03V6',r['status'],r.get('diagnostic',''),flush=True);print('REPORT',folder/'report.json',flush=True);return 0 if r['status']=='FULL_ELF_BUILT_SCOPED_GATES_PASS_NOT_SERVICE_CERTIFIED' else 2

if __name__=='__main__':raise SystemExit(main())
