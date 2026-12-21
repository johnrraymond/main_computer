"""Experimental Bend-to-C bakeoff. Never starts the production service.
Every full-program variant must pass a native differential probe first.
Component closures are compile-only diagnostics, NOT linkable service objects.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import time
import uuid
from collections import defaultdict

from . import b03v_split_native_smoke as split
from .declaration_order import _HEADER, _CONSTRUCTOR
from .docker_guest import atomic_json
from .docker_toolchain import route_campaign

ROOT = split.ROOT
GENERATED = re.compile(r'(?:SOG\.(?:f|loop)\d+|SOF\.f[0-9a-f]{20})\Z')
HELPER = re.compile(r'SOG\.f\d+\Z')
WORD = re.compile(r'[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*')
# Tokenize quoted text before identifiers, preserving exact source spans.
TOK = re.compile(r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\#[^\n]*|(?<![\w.])[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|[(),{}\[\]]''')
PARAM = re.compile(r'\s*\+([A-Za-z_]\w*)\s*:\s*String\s*\Z')
ARMS = ('baseline','entry_prune','capture_trim','combined')
DEFAULT = ('check_only','entry_prune','capture_trim','combined','components')


def parse(source):
    matches = list(_HEADER.finditer(source))
    if not matches: raise ValueError('no declarations')
    blocks = {}
    for i,m in enumerate(matches):
        name=m[2] or m[3]
        if name in blocks: raise ValueError('duplicate declaration '+name)
        blocks[name]=source[m.start():matches[i+1].start() if i+1<len(matches) else len(source)]
    if 'main' not in blocks: raise ValueError('no main')
    return source[:matches[0].start()], blocks


def graph(blocks):
    names=set(blocks); constructors={}
    for n,b in blocks.items():
        if b.startswith('type '):
            for c in _CONSTRUCTOR.findall(b):
                if c in constructors: raise ValueError('duplicate constructor '+c)
                constructors[c]=n
    deps={}
    for n,b in blocks.items():
        # Overapproximation: text/comment references also retain definitions.
        tokens=set(WORD.findall(b)); refs=(tokens & names)|{constructors[t] for t in tokens if t in constructors}
        refs.discard(n);deps[n]=refs
    return deps


def closure(deps, roots):
    seen=set(); todo=list(roots)
    while todo:
        n=todo.pop()
        if n not in seen:
            seen.add(n);todo.extend(deps[n]-seen)
    return seen


def check_ffi(companions):
    # Closed-world experimental pruning only: do not touch generated symbols
    # if foreign source names them (including common C-mangled forms).
    for name,data in companions.items():
        if re.search(rb'\b(?:SOG|SOF)[._$]',data):
            raise ValueError('opaque generated-symbol reference in '+name)


def prune(source, companions, generated=GENERATED):
    check_ffi(companions)
    prefix,blocks=parse(source);deps=graph(blocks)
    # Preserve every runtime declaration, foreign entry, and datatype. Only
    # compiler-generated Python functions and continuations may be discarded.
    roots={n for n in blocks if not generated.fullmatch(n)}
    keep=closure(deps,roots)
    removed=set(blocks)-keep
    result=prefix+''.join(b for n,b in blocks.items() if n in keep)
    if any(deps[n]&removed for n in keep):raise ValueError('dangling closure')
    return result,{'removed_declarations':len(removed),'roots':len(roots),'removed_names':sorted(removed)}


def header(block):
    # Only simple, single-line signatures with String/Bool/ServiceFlow etc.
    line=block.split('\n',1)[0]
    m=re.match(r'^(?:@unsafe )?def [\w.]+\(([^()]*)\) -> ',line)
    if not m:return None
    return m, m[1].split(',') if m[1].strip() else []


def arg_spans(text, opening):
    """Direct call arguments; refuse unbalanced syntax or uncertain arity."""
    stack=['(']; start=opening+1; spans=[]
    for m in TOK.finditer(text,opening+1):
        t=m[0]
        if t in ('(','{','['):stack.append(t)
        elif t in (')','}',']'):
            if not stack or stack[-1]!={')':'(', '}':'{', ']':'['}[t]:return None
            stack.pop()
            if not stack:
                if spans or text[start:m.start()].strip():spans.append((start,m.start()))
                return spans
        elif t==',' and len(stack)==1:
            spans.append((start,m.start()));start=m.end()
    return None


def remove_spans(spans, indices):
    """Remove contiguous argument groups with their separator, no reformat."""
    idx=sorted(indices); groups=[]
    for i in idx:
        if groups and i==groups[-1][-1]+1:groups[-1].append(i)
        else:groups.append([i])
    edits=[]
    for g in groups:
        a,b=g[0],g[-1]
        if b+1<len(spans):edits.append((spans[a][0],spans[b+1][0]))
        elif a>0:edits.append((spans[a-1][1],spans[b][1]))
        else:edits.append((spans[0][0],spans[-1][1]))
    return edits


def trim(source, companions):
    """Remove unused unrestricted String captures, only at direct calls
    passing a bare, unshadowed unrestricted String parameter of the caller.
    No expression evaluation, linear argument, local binder, or GC rewrite.
    This is intentionally conservative and remains experimental.
    """
    check_ffi(companions)
    prefix,blocks=parse(source); candidates={}; heads={}; sites=defaultdict(list)
    for n,b in blocks.items():
        h=header(b)
        if not h:continue
        m,params=h; heads[n]=(m,params)
        if not HELPER.fullmatch(n) or not b.startswith('def '):continue
        body=b[m.end():]; words=set(WORD.findall(body))
        unused={i for i,p in enumerate(params) if (pm:=PARAM.fullmatch(p)) and pm[1] not in words}
        if unused:candidates[n]=unused
    initial=sum(map(len,candidates.values())); pinned=set()
    for n,b in blocks.items():
        h=heads.get(n); start=b.find('\n')+1 if h else 0
        safe=set()
        if h and GENERATED.fullmatch(n):
            safe={m[1] for p in h[1] if (m:=PARAM.fullmatch(p))}
            body=b[start:]
            # No shadowing by local/match binders, even if scope would allow it.
            for line in body.splitlines():
                if line.lstrip().startswith('case '):safe.difference_update(WORD.findall(line))
                bind=re.match(r'\s*\+?([A-Za-z_]\w*)\s*:',line)
                if bind:safe.discard(bind[1])
        for m in TOK.finditer(b):
            t=m[0]
            if t.startswith(('"',"'",'#')):
                pinned.update(x for x in WORD.findall(t) if x in candidates);continue
            if t not in candidates:continue
            if h and m.start()<start and t==n:continue # own declaration
            if m.start()<start or t==n:
                pinned.add(t);continue
            pos=m.end()
            while pos<len(b) and b[pos].isspace():pos+=1
            spans=arg_spans(b,pos) if pos<len(b) and b[pos]=='(' else None
            if spans is None or len(spans)!=len(heads[t][1]):pinned.add(t);continue
            for i in tuple(candidates[t]):
                if b[slice(*spans[i])].strip() not in safe:candidates[t].discard(i)
            sites[t].append((n,spans))
    edits=defaultdict(list);removed=0;rewrites=0
    for n,idx in candidates.items():
        if n in pinned or not idx or not sites[n]:continue
        m,params=heads[n];pos=m.start(1);spans=[]
        for p in params:spans.append((pos,pos+len(p)));pos+=len(p)+1
        edits[n].extend(remove_spans(spans,idx));removed+=len(idx)
        for caller,args in sites[n]:edits[caller].extend(remove_spans(args,idx));rewrites+=1
    out={}
    for n,b in blocks.items():
        last=len(b)
        for a,z in sorted(edits[n],reverse=True):
            if not 0<=a<=z<=last:raise ValueError('overlapping capture edits')
            b=b[:a]+b[z:];last=a
        out[n]=b
    return prefix+''.join(out.values()),{'candidate_unused_parameters':initial,'removed_parameters':removed,'rewritten_calls':rewrites}


def variant(name,source,companions):
    stats={}
    if name in ('entry_prune','combined'):source,stats['prune']=prune(source,companions)
    if name in ('capture_trim','combined'):source,stats['trim']=trim(source,companions)
    if name not in ARMS:raise ValueError(name)
    stats.update(bytes=len(source.encode()),declarations=len(parse(source)[1]))
    return source,stats


def component_sources(source,companions,*,cut=False):
    """Actual dependency closures of selected ledger methods, with synthetic
    compile-only roots. They are not a partition of the full program or an ABI.
    """
    check_ffi(companions);prefix,blocks=parse(source);deps=graph(blocks)
    roots={n for n,b in blocks.items() if b.startswith('type ') or 'import "./' in b}
    for label in ('create_hold','spend_request_credit','settle_worker_settlement_batch'):
        # Class method labels use the qualified name. Discover exact names
        # from the Python AST rather than guessing the owner's class.
        import ast
        path=ROOT/'main_computer/stable_hub_worker_sessions.py'
        tree=ast.parse(path.read_text(encoding='utf-8-sig'))
        choices=[n.name+'.'+label for n in ast.walk(tree) if isinstance(n,ast.ClassDef) and any(isinstance(f,ast.FunctionDef) and f.name==label for f in n.body)] + [label]
        keys=['SOF.f'+hashlib.sha256(('main_computer.stable_hub_worker_sessions:'+s).encode()).hexdigest()[:20] for s in choices]
        found=[k for k in keys if k in blocks]
        if len(found)!=1:
            yield label,None,{'status':'ROOT_NOT_RESOLVED','candidates':keys};continue
        name=found[0];h=header(blocks[name])
        if not h or not all(PARAM.fullmatch(p) for p in h[1]) or ' -> IO(String):' not in h[0].string:
            yield label,None,{'status':'UNSUPPORTED_ROOT_SIGNATURE','root':name};continue
        # Never execute this synthetic program: its placeholders are not a
        # legitimate production call. They only force codegen of the closure.
        local=blocks; local_deps=deps; boundary=set()
        if cut:
            # A separate experiment: replace only other method boundaries with
            # a fail-closed typed trap. These are NOT implementations and never
            # qualify as full builds. Measure feasibility of a future real ABI.
            local=dict(blocks)
            for key,block in blocks.items():
                if key==name or not re.fullmatch(r'SOF\.f[0-9a-f]{20}',key):continue
                signature=header(block)
                if not signature or not all(PARAM.fullmatch(p) for p in signature[1]):continue
                line=block.split('\n',1)[0];ret=re.search(r' -> IO\((String|ServiceFlow|Unit)\):$',line)
                if not ret:continue
                local[key]=line+'\n  IO.die('+ret[1]+',1,"BAKEOFF ONLY: unresolved component boundary")\n\n';boundary.add(key)
            local_deps=graph(local)
        keep=closure(local_deps,roots|{name})
        args=','.join('""' for _ in h[1]);main='def main() -> IO(Unit):\n  do IO<Unit>:\n    value : String <- '+name+'('+args+')\n    IO.print(value)\n'
        code=prefix+''.join(b for n,b in local.items() if n in keep and n!='main')+'\n'+main
        yield label,code,{'root':name,'declarations':len(keep-{'main'})+1,'bytes':len(code.encode()),'boundary_traps':sorted(boundary & keep),'scope':'SYNTHETIC_TRAP_BOUNDARIES_NOT_LINKABLE_SERVICE' if cut else 'COMPILE_ONLY_DEPENDENCY_CLOSURE_NOT_SEPARATE_LINKAGE'}


def budget_stage(folder,report,label,cmd,*,cwd,env,budget):
    """Bound aggregate charged memory+swap; no wall-clock deadline."""
    before=split.counters();row={'status':'RUNNING','command':list(map(str,cmd)),'before':before,'budget_bytes':budget}
    report['stages'][label]=row;atomic_json(folder/'report.json',report)
    print('B03V_BAKEOFF',label,'BEGIN',flush=True);start=time.monotonic();peak=0;stopped=False
    def number(c,k):
        v=c.get(k);return int(v) if v is not None and str(v).isdigit() else None
    with (folder/(label+'.stdout.log')).open('wb') as out,(folder/(label+'.stderr.log')).open('wb') as err:
        p=subprocess.Popen(row['command'],cwd=cwd,env=env,stdout=out,stderr=err,start_new_session=True)
        def kill():
            try:os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
        def interrupt(signum,frame):raise KeyboardInterrupt
        old={s:signal.signal(s,interrupt) for s in (signal.SIGINT,signal.SIGTERM)}
        try:
            while True:
                pid,status,usage=os.wait4(p.pid,os.WNOHANG)
                if pid: p.returncode=os.waitstatus_to_exitcode(status);break
                c=split.counters();mem=number(c,'memory.current');swap=number(c,'memory.swap.current')
                if mem is None or swap is None:raise RuntimeError('cgroup telemetry unavailable')
                peak=max(peak,mem+swap)
                if mem+swap>=budget and not stopped:stopped=True;kill()
                time.sleep(.25)
        except BaseException:
            kill();p.wait();raise
        finally:
            for s,handler in old.items():signal.signal(s,handler)
    after=split.counters();oom=split.oom_count(after)>split.oom_count(before)
    row.update(status='OOM' if oom else 'MEMORY_BUDGET_STOP' if stopped else 'PASS' if p.returncode==0 else 'FAILED',exit_code=p.returncode,elapsed_seconds=round(time.monotonic()-start,3),max_rss_kib=usage.ru_maxrss,peak_sampled_combined_bytes=peak,cpu_seconds=usage.ru_utime+usage.ru_stime,after=after)
    atomic_json(folder/'report.json',report);print('B03V_BAKEOFF',label,row['status'],'rss_KiB='+str(usage.ru_maxrss),'seconds='+str(row['elapsed_seconds']),flush=True)
    return row


def compile_arm(folder,code,cc,bend,env,budget,expected=None,emit_only=False,*,native_command=None):
    folder.mkdir(parents=True,exist_ok=False);r={'stages':{},'source_sha256':hashlib.sha256(code.encode()).hexdigest(),'status':'FAILED'}
    try:
        r['runtime_sha256']=split.stage_assets(code.encode(),folder/'input');dest=folder/'input'
        def run(label,cmd):return budget_stage(folder,r,label,cmd,cwd=dest,env=env,budget=budget)
        row=run('BEND_TO_C',[*(native_command if native_command is not None else [bend]),'program.bend','-o','program.c'])
        if row['status']!='PASS':r['status']='BEND_TO_C_'+row['status'];return r
        c=dest/'program.c'
        if not c.is_file() or not c.stat().st_size:raise ValueError('missing C output')
        r['c_bytes']=c.stat().st_size;r['c_sha256']=split.digest(c)
        if emit_only:
            obj=dest/'component.o'
            row=run('CLANG_OBJECT_O0',[cc,'-std=c11','-O0','-fno-lto','-c',str(c),'-o',str(obj)])
            if row['status']!='PASS':r['status']='CLANG_OBJECT_O0_'+row['status'];return r
            with obj.open('rb') as f: head=f.read(20)
            if len(head)<20 or head[:4]!=b'\x7fELF' or head[5] not in (1,2) or int.from_bytes(head[16:18],'little' if head[5]==1 else 'big')!=1:raise ValueError('not a relocatable ELF object')
            r['object']=split.elf_record(obj);r['status']='COMPONENT_OBJECT_BUILT_NOT_LINKED';return r
        elf=dest/'program.bin';row=run('CLANG_O0',split.c_command(cc,c,elf))
        if row['status']!='PASS':r['status']='CLANG_O0_'+row['status'];return r
        r['binary']=split.elf_record(elf)
        if split.digest(dest/'program.bend')!=r['source_sha256'] or any(split.digest(dest/n)!=h for n,h in r['runtime_sha256'].items()):raise ValueError('staged source changed')
        if expected is not None:
            elf.chmod(0o700)
            with tempfile.TemporaryDirectory(prefix='b03v-bakeoff-probe-') as td:
                p=subprocess.run([str(elf)],cwd=td,env=env,capture_output=True,text=True,timeout=60)
            if p.returncode or p.stderr or p.stdout.splitlines()!=expected:raise ValueError('Python/native differential mismatch')
            r['status']='PROBE_DIFFERENTIAL_PASS'
        else:r['status']='FULL_ELF_BUILT_NOT_CERTIFIED'
    except Exception as e:r['diagnostic']=f'{type(e).__name__}: {e}'
    finally:atomic_json(folder/'report.json',r)
    return r


def run(previous,folder,arms,budget,force_large_components=False):
    from .native_scalar import assets
    from .service_objects import Compiler
    from .service_objects_gate import oracle
    from .b03v_sharing_acceptance import EXTRA
    from .b03_incremental import PROBE,CASES
    folder.mkdir(parents=True,exist_ok=False)
    r={'schema':'py2bend.b03v-native-bakeoff.v1','status':'FAILED','production_promotion':False,'whole_service_equivalence':'NOT_ESTABLISHED','image_id':os.environ.get('PY2BEND_IMAGE_ID'),'budget_bytes':budget,'arms':{},'components':{}}
    def save():atomic_json(folder/'report.json',r)
    try:
        raw,entry,verify=split.retained(ROOT,previous);source=raw.decode();companions=assets(source)
        r['retained_sha256']=entry['bend_sha256'];r['runtime_sha256']={n:hashlib.sha256(b).hexdigest() for n,b in companions.items()}
        bend=shutil.which('bend');cc='/usr/bin/clang-19';env=dict(os.environ);env.pop('BENDTT',None);env.pop('PY3_SERVICE_SOURCE_ROOT',None);env['BENDRTS']=''
        if not bend or subprocess.check_output([bend,'version'],text=True).strip()!='bend 2.0.40' or env.get('CC')!=cc:raise ValueError('certified toolchain required')
        r['toolchain']={'bend_sha256':split.digest(bend),'cc_sha256':split.digest(cc)};save()
        probe_py=PROBE+EXTRA;cases=[*CASES,('effect_order',[4]),('effects_on_error',[True]),('effects_on_error',[False]),('literal_helper_name',[])]
        probe=Compiler(probe_py,'bakeoff-probe.py').compile(cases=cases);pc=assets(probe);pdir=folder/'oracle';pdir.mkdir();p=pdir/'probe.py';p.write_text(probe_py,encoding='utf8');expected=oracle(p,'',cases,pdir,60)
        # Baseline probe mandatory, but full baseline is opt-in (already failed
        # in earlier runs, not directly comparable with this guarded budget).
        ref=compile_arm(folder/'probe_baseline',probe,cc,bend,env,budget,expected);r['baseline_probe']=ref;save()
        if ref['status']!='PROBE_DIFFERENTIAL_PASS':raise ValueError('baseline probe failed')
        for name in arms:
            if name=='components':continue
            if name=='check_only':
                dest=folder/'check_only';dest.mkdir();row={'stages':{},'scope':'CHECK_ONLY_INCLUDES_FOREIGN_PROOF_PROMISE_AUDIT_NOT_PURE_TYPECHECK'};r['arms'][name]=row
                try:
                    split.stage_assets(raw,dest/'input')
                    result=budget_stage(dest,row,'CHECK_ONLY',[bend,'program.bend','--check-only'],cwd=dest/'input',env=env,budget=budget)
                    row['status']='CHECK_ONLY_'+result['status']
                except Exception as e:row.update(status='FAILED',diagnostic=f'{type(e).__name__}: {e}')
                print('B03V_BAKEOFF ARM',name,row['status'],flush=True);save();continue
            row={};r['arms'][name]=row
            try:
                code,stats=variant(name,source,companions);row['transform']=stats
                small,pstats=variant(name,probe,pc);row['probe_transform']=pstats
                row['probe']=ref if name=='baseline' else compile_arm(folder/('probe_'+name),small,cc,bend,env,budget,expected)
                if row['probe']['status']!='PROBE_DIFFERENTIAL_PASS':row['status']='PROBE_REJECTED'
                elif name!='baseline' and code==source:row['status']='NO_CHANGE'
                elif name!='baseline' and small==probe:row['status']='PROBE_TRANSFORMATION_NOT_EXERCISED'
                else:
                    row['full']=compile_arm(folder/('full_'+name),code,cc,bend,env,budget);row['status']=row['full']['status']
            except Exception as e:row.update(status='FAILED',diagnostic=f'{type(e).__name__}: {e}')
            print('B03V_BAKEOFF ARM',name,row['status'],flush=True);save()
        if 'components' in arms:
            for cut in (False,True):
                for name,code,stats in component_sources(source,companions,cut=cut):
                    tag=('cut_' if cut else 'closed_')+name
                    row=dict(stats);r['components'][tag]=row
                    if code is not None:
                        row['fraction_of_full_bytes']=len(code.encode())/len(raw)
                        if row['fraction_of_full_bytes']>=0.80 and not force_large_components:
                            row['status']='NEAR_MONOLITHIC_CLOSURE_SKIPPED'
                        else:
                            row['build']=compile_arm(folder/('component_'+tag),code,cc,bend,env,budget,emit_only=True);row['status']=row['build']['status']
                    print('B03V_BAKEOFF COMPONENT',tag,row['status'],flush=True);save()
        verify()
        if r['toolchain']!={'bend_sha256':split.digest(bend),'cc_sha256':split.digest(cc)}:raise ValueError('toolchain changed')
        r['source_integrity']='PASS'
        winners=[n for n,a in r['arms'].items() if a['status']=='FULL_ELF_BUILT_NOT_CERTIFIED']
        r['full_build_candidates']=winners
        r['status']='FULL_BUILD_CANDIDATE_NOT_CERTIFIED' if winners else 'BAKEOFF_COMPLETE_NO_FULL_BUILD'
    except Exception as e:r['diagnostic']=f'{type(e).__name__}: {e}'
    finally:save()
    return r


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',type=Path,required=True);p.add_argument('--arms',nargs='+',choices=(*ARMS,'components','check_only'),default=list(DEFAULT));p.add_argument('--budget-gib',type=float,default=16);p.add_argument('--force-large-components',action='store_true')
    a=p.parse_args(argv)
    if not 1<=a.budget_gib<=19:p.error('budget must be between 1 and 19 GiB')
    if len(set(a.arms))!=len(a.arms):p.error('duplicate arm')
    routed=route_campaign('b03v_native_bakeoff',argv)
    if routed is not None:return routed
    folder=ROOT/'runtime/reports/python3_to_bend2_b03v_bakeoff'/uuid.uuid4().hex[:16]
    r=run(a.run.resolve(),folder,a.arms,int(a.budget_gib*2**30),a.force_large_components);print('B03V_BAKEOFF',r['status'],r.get('diagnostic',''),flush=True);print('REPORT',folder/'report.json',flush=True)
    return 0 if r['status']=='FULL_BUILD_CANDIDATE_NOT_CERTIFIED' else 2

if __name__=='__main__':raise SystemExit(main())
