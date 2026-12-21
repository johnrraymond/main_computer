"""B03V5 experimental native linkage gate: real financial source, two independently
emitted Bend evaluators, one native Py2Bend object store. No production startup.
The same-thread coroutine bridge is an experiment, not a production ABI.
"""
from __future__ import annotations
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tempfile, uuid
from pathlib import Path
from . import b03v_split_native_smoke as split
from . import b03v_native_bakeoff as bake
from . import b03d_records as records
from .declaration_order import reorder_bend_declarations
from .docker_guest import atomic_json
from .docker_toolchain import route_campaign
from .native_scalar import assets
from .service_objects import Compiler
from .service_objects_gate import ORACLE

ROOT=split.ROOT
EXTRA='''

def boundary_mutate(items, fail):
    items.append(7)
    if fail:
        raise ValueError("cross-boundary failure")
    return items

def alias_and_error():
    a = [1]
    b = boundary_mutate(a, False)
    same = b is a
    try:
        boundary_mutate(b, True)
    except ValueError as exc:
        return (same, a, str(exc))
    return (False, a, "uncaught")

def hold_twice(status):
    a = HubCreditHold("hold2", " A ", " req ", 2, status=status, created_at="fixed")
    return (a.as_dict(), a.as_dict())

def hold_exact(amount):
    a = HubCreditHold("hold-exact", " A ", " req ", 0, credit_wei=amount, created_at="fixed")
    return a.as_dict()
'''
CASES=[*records.CASES,('alias_and_error',[]),('alias_and_error',[]),('hold_twice',['held']),('hold_twice',['invalid']),('hold_exact',['1']),('hold_exact',['1234567890123456789012345'])]
TARGETS=(('entry','boundary_mutate'),('main_computer.hub_credit_models','HubCreditHold.__post_init__'),('main_computer.hub_credit_models','HubCreditHold.as_dict'))

def name(module,label):return 'SOF.f'+hashlib.sha256((module+':'+label).encode()).hexdigest()[:20]

def foreign(decl):return decl+'\n  import "./b03v_bridge.c"\n\n'

def partition(source, targets):
    prefix,blocks=bake.parse(source); deps=bake.graph(blocks)
    specs=[]; modified=dict(blocks)
    for i,(label,symbol) in enumerate(targets,1):
        block=blocks[symbol]; h=bake.header(block)
        if not h or not h[1] or not all(bake.PARAM.fullmatch(p) for p in h[1]) or not block.splitlines()[0].endswith(' -> IO(String):'):
            raise ValueError('unsupported boundary '+symbol)
        specs.append(dict(id=i,label=label,symbol=symbol,arity=len(h[1]),body_sha256=hashlib.sha256(block.encode()).hexdigest()))
        modified[symbol]=foreign(block.splitlines()[0])
    # Preserve types and foreign roots; only original dependency-closed bodies
    # in the worker. No traps, no duplicate selected body in caller.
    roots={n for n,b in blocks.items() if b.startswith('type ') or 'import "./' in b}
    caller_keep=bake.closure(bake.graph(modified),roots|{'main'})
    if not {x['symbol'] for x in specs}<=caller_keep:raise ValueError('boundary not statically reached')
    worker_keep=bake.closure(deps,roots|{x['symbol'] for x in specs})
    worker_keep.discard('main')
    if any('main' in deps[n] for n in worker_keep):raise ValueError('worker depends on caller entry')
    # Reject application callbacks or concurrent service execution in this
    # witness: it supports synchronous calls into a dependency-closed worker.
    caller=prefix+''.join(b for n,b in modified.items() if n in caller_keep)
    worker=prefix+''.join(b for n,b in blocks.items() if n in worker_keep)
    worker+='\n'+foreign('def Link.wait() -> IO(String):')+foreign('def Link.arg(index: U32) -> IO(String):')+foreign('def Link.reply(value: String) -> IO(Unit):')
    worker+='@unsafe def Link.loop() -> IO(Unit):\n  do IO<Unit>:\n    tag : String <- Link.wait()\n    Link.dispatch0(tag)\n\n'
    for i,s in enumerate(specs):
        worker+=f'@unsafe def Link.dispatch{i}(+tag: String) -> IO(Unit):\n  Link.choose{i}(String.eq(tag,"{s["id"]}"),tag)\n\n'
        worker+=f'@unsafe def Link.choose{i}(ok: Bool, tag: String) -> IO(Unit):\n  match ok:\n    case True{{}}:\n      do IO<Unit>:\n'
        worker+=''.join(f'        a{k} : String <- Link.arg({k})\n' for k in range(s['arity']))
        worker+=f'        result : String <- {s["symbol"]}('+','.join('a'+str(k) for k in range(s['arity']))+')\n        Link.reply(result)\n        Link.loop()\n'
        worker+=f'    case False{{}}:\n      Link.dispatch{i+1}(tag)\n\n'
    worker+=f'def Link.dispatch{len(specs)}(tag: String) -> IO(Unit):\n  Link.stop(String.eq(tag,"0"))\n\ndef Link.stop(ok: Bool) -> IO(Unit):\n  match ok:\n    case True{{}}:\n      IO.pure(Unit,Unit{{}})\n    case False{{}}:\n      IO.die(Unit,1,"invalid link request")\n\ndef main() -> IO(Unit):\n  Link.loop()\n'
    # Do not reorder the original source bodies except ordering of declarations.
    worker=reorder_bend_declarations(worker)
    return caller,worker,specs


def scalar_assets(code,worker):
    files=assets(code); text=files['native_scalar_effects.c'].decode()
    signature='int b03v_shared_scalar(unsigned op,const char *a,size_t n,const char *b,size_t m,char **r,size_t *len)'
    if worker:
        # Reconstruct only the Bend adapter; all object and scalar primitives
        # execute in the ONE caller-owned runtime via a normal ELF symbol.
        start=text.index('static Term py3_scalar_run(')
        text='extern '+signature+';\n'+text[start:]
        old='((u32)f[0]==100?py3_service_objects(a,(size_t)n,b,(size_t)m,&r,&len):py3_scalar((u32)f[0],a,(size_t)n,b,(size_t)m,&r,&len))'
        plain='py3_scalar((u32)f[0],a,(size_t)n,b,(size_t)m,&r,&len)'
        # Parts whose closure never reaches service-object op 100 carry the
        # plain scalar adapter; both forms must route to the shared runtime.
        if text.count(old)==1:
            text=text.replace(old,'b03v_shared_scalar((unsigned)f[0],a,(size_t)n,b,(size_t)m,&r,&len)')
        elif text.count(plain)==1:
            text=text.replace(plain,'b03v_shared_scalar((unsigned)f[0],a,(size_t)n,b,(size_t)m,&r,&len)')
        else:raise ValueError('scalar adapter drift')
    else:
        text+='\n'+signature+' { return op==100 ? py3_service_objects(a,n,b,m,r,len) : py3_scalar(op,a,n,b,m,r,len); }\n'
    files['native_scalar_effects.c']=text.encode();return files


def caller_bridge(specs):
    out=['extern char *b03v_call(unsigned,unsigned,const char **,const size_t *,size_t *);']
    for s in specs:
        i,n,sym=s['id'],s['arity'],s['symbol']
        out.append(f'static Term b03v_request_{i}(Env e,Term *f,IoWork *w){{ (void)w; const char *a[{n}]; size_t lens[{n}]; u64 len; size_t rn;')
        out.append(f'for(unsigned k=0;k<{n};k++){{ a[k]=io_cstr(e,f[k],&len); if(!a[k]) abort(); lens[k]=(size_t)len; }}')
        out.append(f'char *r=b03v_call({i},{n},a,lens,&rn); Term result=io_str(e,r,rn); free(r); for(unsigned k=0;k<{n};k++) free((void*)a[k]); return result; }}')
        out.append(f'static void __attribute__((constructor)) b03v_reg_{i}(void){{io_eff(CID({sym}),b03v_request_{i});}}')
    return '\n'.join(out)+'\n'

WORKER_BRIDGE=r'''
extern unsigned b03v_wait(void);
extern const char *b03v_arg(unsigned,size_t *);
extern void b03v_reply(const char *,size_t);
static Term b03v_next(Env e,Term *f,IoWork *w){ (void)f;(void)w;char b[16];int n=snprintf(b,sizeof b,"%u",b03v_wait());return io_str(e,b,(u64)n); }
static Term b03v_get(Env e,Term *f,IoWork *w){ (void)w;size_t n;const char *p=b03v_arg((unsigned)f[0],&n);return io_str(e,p,n); }
static Term b03v_return(Env e,Term *f,IoWork *w){ (void)w;u64 n;char *p=io_cstr(e,f[0],&n);if(!p)abort();b03v_reply(p,(size_t)n);free(p);return term_pak(CID(Unit),0); }
static void __attribute__((constructor)) b03v_register(void){ io_eff(CID(Link.wait),b03v_next);io_eff(CID(Link.arg),b03v_get);io_eff(CID(Link.reply),b03v_return); }
'''

def symbols(path):
    out=subprocess.check_output(['nm','-g','--defined-only','--format=posix',str(path)],text=True)
    return {line.split()[0] for line in out.splitlines() if line.strip()}


def localize(obj,role):
    # Each Bend evaluator owns its own local constructor/FID tables and heap.
    # Only explicit ABI symbols remain global; libc undefined symbols untouched.
    exports={'b03v_'+role+'_main'}|({'b03v_shared_scalar'} if role=='caller' else set())
    before=symbols(obj)
    if 'main' not in before or not (exports-{'b03v_'+role+'_main'})<=before:raise ValueError('expected ELF exports absent')
    subprocess.run(['objcopy','--redefine-sym','main=b03v_'+role+'_main',str(obj)],check=True)
    rest=symbols(obj)-exports
    spec=obj.with_suffix('.localize.txt');spec.write_text('\n'.join(sorted(rest))+'\n',encoding='utf8')
    if rest:subprocess.run(['objcopy','--localize-symbols='+str(spec),str(obj)],check=True)
    if symbols(obj)!=exports:raise ValueError('ELF export isolation failed')
    return sorted(exports)


def build_part(folder,role,code,specs,bend,cc,env,budget):
    dest=folder/role;dest.mkdir();d=dest/'input';d.mkdir()
    (d/'program.bend').write_text(code,encoding='utf8');files=scalar_assets(code,role=='worker');files['b03v_bridge.c']=(WORKER_BRIDGE if role=='worker' else caller_bridge(specs)).encode()
    for n,data in files.items():(d/n).write_bytes(data)
    row={'stages':{},'declarations':len(bake.parse(code)[1]),'bend_bytes':len(code.encode()),'source_sha256':split.digest(d/'program.bend'),'companion_sha256':{n:split.digest(d/n) for n in files}}
    def stage(label,cmd):
        result=bake.budget_stage(dest,row,label,cmd,cwd=d,env=env,budget=budget)
        if result['status']!='PASS':raise RuntimeError(role+' '+label+' '+result['status'])
    stage('BEND_TO_C',[bend,'program.bend','-o','program.c']);c=d/'program.c';obj=d/'part.o'
    stage('CLANG_OBJECT',[cc,'-std=c11','-O0','-fno-lto','-c',str(c),'-o',str(obj)])
    row['exports']=localize(obj,role);row['object']=split.elf_record(obj);row['c_bytes']=c.stat().st_size;row['c_sha256']=split.digest(c)
    if split.digest(d/'program.bend')!=row['source_sha256'] or any(split.digest(d/n)!=h for n,h in row['companion_sha256'].items()):raise ValueError('staged input changed')
    atomic_json(dest/'report.json',row);return obj,row


def prepare(folder):
    p=folder/'project';p.mkdir();raw={n:(ROOT/n).read_bytes() for n in records.FILES}
    for n,data in raw.items():q=p/n;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(data)
    src=records.PROBE+EXTRA;entry=p/'entry.py';entry.write_text(src,encoding='utf8');manifest=folder/'cases.json';manifest.write_text(json.dumps({'probes':'','cases':CASES}),encoding='utf8')
    reference=ORACLE.replace('ns=runpy.run_path','sys.path.insert(0,str(path.parent))\nns=runpy.run_path',1)
    proc=subprocess.run([sys.executable,'-I','-c',reference,str(entry),str(manifest)],cwd=folder,capture_output=True,text=True,timeout=60)
    if proc.returncode or proc.stderr or len(proc.stdout.splitlines())!=len(CASES):raise ValueError('Python oracle failed: '+proc.stderr)
    expected=proc.stdout.splitlines();code=Compiler(src,'entry.py',project_root=p).compile(cases=CASES)
    targets=[(m+':'+n,name(m,n)) for m,n in TARGETS]
    caller,worker,specs=partition(code,targets)
    return code,caller,worker,specs,expected,raw


def verify_bakeoff(path,source_hash):
    path=Path(path).resolve()
    if not path.is_relative_to(ROOT/'runtime/reports/python3_to_bend2_b03v_bakeoff'):
        raise ValueError('bakeoff receipt must be under runtime/reports')
    old=json.loads((path/'report.json').read_text(encoding='utf8'))
    if (old.get('schema')!='py2bend.b03v-native-bakeoff.v1' or old.get('retained_sha256')!=source_hash
        or old.get('source_integrity')!='PASS' or old.get('production_promotion') is not False):
        raise ValueError('bakeoff source receipt mismatch')
    evidence={}
    for label in ('create_hold','spend_request_credit','settle_worker_settlement_batch'):
        item=old['components']['cut_'+label]; build=item['build']
        if item['status']!='COMPONENT_OBJECT_BUILT_NOT_LINKED' or build['status']!=item['status']:
            raise ValueError('missing component scale witness '+label)
        dest=path/('component_cut_'+label)/'input'; obj=dest/'component.o'
        if split.digest(obj)!=build['object']['sha256'] or split.digest(dest/'program.bend')!=build['source_sha256'] or split.digest(dest/'program.c')!=build['c_sha256']:
            raise ValueError('component artifact drift '+label)
        evidence[label]={'scope':item['scope'],'declarations':item['declarations'],'bend_rss_kib':build['stages']['BEND_TO_C']['max_rss_kib'],'object_sha256':build['object']['sha256'],'status':item['status']}
    return evidence


def reuse_builds(resume, folder, receipt, code, caller, specs, expected, env):
    """Reuse only verified, completed build artifacts; execute baseline again.

    The old caller receipt did not pin the generated C hash. Only its
    recorded inputs and final localized object are eligible for reuse.
    """
    resume=Path(resume).resolve()
    if not resume.is_relative_to(ROOT/'runtime/reports/python3_to_bend2_b03v_link'):
        raise ValueError('resume receipt must be under runtime/reports')
    old=json.loads((resume/'report.json').read_text(encoding='utf8'))
    if old.get('schema')!=receipt['schema'] or old.get('production_promotion') is not False:
        raise ValueError('resume schema or scope mismatch')
    for key in ('toolchain','retained_sha256','scale_evidence','targets','oracle','source_sha256'):
        if old.get(key)!=receipt[key]:raise ValueError('resume mismatch: '+key)
    base=old['baseline'];part=old['parts']['caller']
    if base.get('status')!='PROBE_DIFFERENTIAL_PASS' or any(base['stages'][k]['status']!='PASS' for k in ('BEND_TO_C','CLANG_O0')) or any(part['stages'][k]['status']!='PASS' for k in ('BEND_TO_C','CLANG_OBJECT')):
        raise ValueError('resume requires completed baseline and caller')
    def verify_input(role,src,files,hashes,row,artifact,record):
        d=resume/role/'input'
        wanted={n:hashlib.sha256(data).hexdigest() for n,data in files.items()}
        if hashes!=wanted or row['source_sha256']!=hashlib.sha256(src.encode()).hexdigest():raise ValueError('resume input recipe drift: '+role)
        for n,h in {'program.bend':row['source_sha256'],**wanted,artifact:record['sha256']}.items():
            if split.digest(d/n)!=h:raise ValueError('resume artifact drift: '+role+'/'+n)
        if split.elf_record(d/artifact)['bytes']!=record['bytes']:raise ValueError('resume ELF size drift')
        return d
    base_d=verify_input('baseline',code,assets(code),base['runtime_sha256'],base,'program.bin',base['binary'])
    if split.digest(base_d/'program.c')!=base['c_sha256']:raise ValueError('resume baseline C drift')
    files=scalar_assets(caller,False);files['b03v_bridge.c']=caller_bridge(specs).encode()
    caller_d=verify_input('caller',caller,files,part['companion_sha256'],part,'part.o',part['object'])
    if symbols(caller_d/'part.o')!={'b03v_caller_main','b03v_shared_scalar'}:raise ValueError('resume caller ELF exports drift')
    for role, d, names in [('baseline',base_d,['program.bend','program.c','program.bin',*base['runtime_sha256']]),('caller',caller_d,['program.bend','part.o',*part['companion_sha256']])]:
        dst=folder/role/'input';dst.mkdir(parents=True)
        for n in names:
            shutil.copy2(d/n,dst/n)
            if split.digest(dst/n)!=split.digest(d/n):raise ValueError('resume copy drift: '+role+'/'+n)
    base['binary']=split.elf_record(folder/'baseline/input/program.bin')
    part['object']=split.elf_record(folder/'caller/input/part.o')
    with tempfile.TemporaryDirectory(prefix='b03v-resume-baseline-') as td:
        exe=folder/'baseline/input/program.bin';exe.chmod(0o700)
        proc=subprocess.run([str(exe)],cwd=td,env=env,capture_output=True,text=True,timeout=60)
    if proc.returncode or proc.stderr or proc.stdout.splitlines()!=expected:raise ValueError('resumed baseline differential mismatch')
    receipt['resume']={'from':str(resume),'receipt_sha256':split.digest(resume/'report.json'),'baseline_reexecuted':True,'caller_object_reused':True,'historical_caller_c_sha256':'NOT_RECORDED_NOT_REUSED'}
    atomic_json(folder/'baseline/report.json',base);atomic_json(folder/'caller/report.json',part)
    print('B03V_LINK BASELINE_AND_CALLER_REUSED_VERIFIED',flush=True)
    return base,part


def run(folder,budget,previous,bakeoff,resume=None):
    folder.mkdir(parents=True,exist_ok=False);r={'schema':'py2bend.b03v-linked-experiment.v1','status':'FAILED','production_promotion':False,'whole_service_equivalence':'NOT_ESTABLISHED','stages':{},'parts':{},'scope':'TWO_PRIVATE_BEND_EVALUATORS_ONE_PY2BEND_OBJECT_STORE_SAME_THREAD_SYNCHRONOUS_NO_CYCLES'}
    def save():atomic_json(folder/'report.json',r)
    try:
        env=dict(os.environ);env.pop('BENDTT',None);env.pop('PY3_SERVICE_SOURCE_ROOT',None);env.pop('B03V_LINK_REFUSE_REPLY',None);env['BENDRTS']=''
        bend=shutil.which('bend');cc='/usr/bin/clang-19'
        if not bend or subprocess.check_output([bend,'version'],text=True).strip()!='bend 2.0.40' or env.get('CC')!=cc:raise ValueError('certified toolchain required')
        r['toolchain']={'bend_sha256':split.digest(bend),'cc_sha256':split.digest(cc)}
        # Reuse the full retained source only to audit the proven scale scope;
        # no attempt to execute trap objects or claim full ledger linkage.
        raw,entry,verify=split.retained(ROOT,previous);r['retained_sha256']=entry['bend_sha256']
        r['scale_evidence']=verify_bakeoff(bakeoff,entry['bend_sha256']);verify();del raw
        code,caller,worker,specs,expected,inputs=prepare(folder);r['targets']=specs;r['oracle']=expected;r['source_sha256']={n:hashlib.sha256(b).hexdigest() for n,b in inputs.items()};save()
        if resume is not None:
            base,part=reuse_builds(resume,folder,r,code,caller,specs,expected,env)
            r['baseline']=base;r['parts']['caller']=part;save()
            pending=[('worker',worker)]
        else:
            # Try the previously failing worker first to avoid wasting time.
            print('B03V_LINK worker BEGIN',flush=True)
            obj,row=build_part(folder,'worker',worker,specs,bend,cc,env,budget);r['parts']['worker']=row;save()
            base=bake.compile_arm(folder/'baseline',code,cc,bend,env,budget,expected);r['baseline']=base;save()
            if base['status']!='PROBE_DIFFERENTIAL_PASS':raise ValueError('monolithic oracle mismatch')
            pending=[('caller',caller)]
        for role,src in pending:
            print('B03V_LINK',role,'BEGIN',flush=True);obj,row=build_part(folder,role,src,specs,bend,cc,env,budget);r['parts'][role]=row;save()
        a=folder/'caller/input/part.o';b=folder/'worker/input/part.o';driver=Path(__file__).with_name('b03v_link_driver.c');elf=folder/'linked.bin'
        r['driver_sha256']=split.digest(driver);driver_o=folder/'driver.o'
        result=bake.budget_stage(folder,r,'DRIVER_OBJECT',[cc,'-std=c11','-O0','-fno-lto','-c',str(driver),'-o',str(driver_o)],cwd=folder,env=env,budget=budget)
        if result['status']!='PASS':raise ValueError('driver compilation failed')
        command=[cc,'-fno-lto',str(driver_o),str(a),str(b),'-lpthread','-lm','-ldl','-o',str(elf)]
        result=bake.budget_stage(folder,r,'ELF_LINK',command,cwd=folder,env=env,budget=budget)
        if result['status']!='PASS':raise ValueError('link failed')
        r['linked']=split.elf_record(elf)
        r['bend_rss_kib']={'monolithic':base['stages']['BEND_TO_C']['max_rss_kib'], **{role:row['stages']['BEND_TO_C']['max_rss_kib'] for role,row in r['parts'].items()}}
        r['bend_peak_reduction_fraction']=1-max(r['bend_rss_kib'][role] for role in ('caller','worker'))/max(1,r['bend_rss_kib']['monolithic'])
        print('B03V_LINK BEND_RSS_KIB',json.dumps(r['bend_rss_kib']),flush=True)
        # Missing component must be a link error, not a fallback.
        neg=subprocess.run([x for x in command if x!=str(b)][:-1]+[str(folder/'missing.bin')],cwd=folder,env=env,capture_output=True,text=True,timeout=60)
        r['missing_component']={'exit':neg.returncode,'stderr':neg.stderr[-4000:]}
        if neg.returncode==0 or 'b03v_worker_main' not in neg.stderr:raise ValueError('missing component negative control failed')
        print('B03V_LINK MISSING_COMPONENT_REJECTED',flush=True)
        # Exact Python/native equality, repeated calls and fail-closed reply.
        for label,fault in [('linked',False),('negative',True)]:
            work=folder/('execute_'+label);work.mkdir();runtime=dict(env)
            if fault:runtime['B03V_LINK_REFUSE_REPLY']='1'
            result=bake.budget_stage(work,{'stages':{}},'EXECUTE',['timeout','--kill-after=5','120',str(elf)],cwd=work,env=runtime,budget=budget)
            actual=(work/'EXECUTE.stdout.log').read_text().splitlines();err=(work/'EXECUTE.stderr.log').read_text()
            r[label+'_execution']={'stage':result,'actual':actual,'stderr':err}
            if fault:
                if result['exit_code']!=97 or 'negative-control reply refused' not in err:raise ValueError('reply negative control failed')
                print('B03V_LINK REPLY_FAILURE_REJECTED',flush=True)
            else:
                if result['status']!='PASS' or err or actual!=expected:raise ValueError('linked differential mismatch')
                counts={int(k):int(v) for k,v in (line.split() for line in (work/'bridge-receipt.txt').read_text().splitlines())};r['boundary_calls']=counts
                if set(counts)!={s['id'] for s in specs} or counts[1]!=4 or any(v<2 for v in counts.values()):raise ValueError('all boundaries not repeatedly exercised')
                print('B03V_LINK PYTHON_NATIVE_MATCH',len(expected),'BOUNDARY_CALLS',json.dumps(counts),flush=True)
            save()
        verify()
        if any((ROOT/n).read_bytes()!=data for n,data in inputs.items()):raise ValueError('production fixture drift')
        if r['toolchain']!={'bend_sha256':split.digest(bend),'cc_sha256':split.digest(cc)} or r['driver_sha256']!=split.digest(driver):raise ValueError('build tool or driver drift')
        r['status']='FUNCTIONAL_SEPARATE_LINKAGE_SCOPED_PASS';r['source_integrity']='PASS'
    except Exception as exc:
        r['diagnostic']=f'{type(exc).__name__}: {exc}'
        # Show the failing compiler/runtime diagnostic, not only a generic exit.
        for log in sorted(folder.rglob('*.stderr.log')):
            if log.stat().st_size:
                with log.open('rb') as f:
                    f.seek(max(0,log.stat().st_size-2500)); print('B03V_LINK STDERR',log.relative_to(folder),f.read().decode('utf8','replace'),flush=True)
    finally:save()
    return r


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',type=Path,required=True);p.add_argument('--bakeoff',type=Path,required=True);p.add_argument('--budget-gib',type=float,default=16);p.add_argument('--resume',type=Path,help='reuse verified baseline and caller from prior B03V5 report directory');a=p.parse_args(argv)
    if not 1<=a.budget_gib<=19:p.error('budget must be between 1 and 19 GiB')
    routed=route_campaign('b03v_link_acceptance',argv)
    if routed is not None:return routed
    folder=ROOT/'runtime/reports/python3_to_bend2_b03v_link'/uuid.uuid4().hex[:16];r=run(folder,int(a.budget_gib*2**30),a.run.resolve(),a.bakeoff.resolve(),a.resume);print('B03V_LINK',r['status'],r.get('diagnostic',''),flush=True);print('REPORT',folder/'report.json',flush=True);return 0 if r['status']=='FUNCTIONAL_SEPARATE_LINKAGE_SCOPED_PASS' else 2

if __name__=='__main__':raise SystemExit(main())
