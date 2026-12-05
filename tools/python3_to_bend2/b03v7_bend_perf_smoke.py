"""Bounded, isolated Bend 2.0.40 compiler performance investigation.

Host stages pinned source and Bun in reports; only certified Docker executes them.
No live compiler, proof kernel, retained inputs, or production binaries are edited.
"""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from urllib.parse import quote
import uuid
import zipfile

ROOT=Path(__file__).resolve().parents[2]
REPORTS=ROOT/'runtime/reports'
CACHE=REPORTS/'python3_to_bend2_b03v7'/'tool-source'
TAG='v2.0.40'
BUN_TAG='bun-v1.3.14'
PREFIX='B03V7_PROFILE '
DEADLINE=None
ACTIVE_REPORT=None

def digest(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def save(p,v):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_name(p.name+'.tmp');t.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n',encoding='utf8');t.replace(p)

def read(p):return json.loads(Path(p).read_text(encoding='utf8'))

def fetch(url,limit=64*1024*1024):
    request=urllib.request.Request(url,headers={'User-Agent':'Py2Bend-B03V7-research','Accept':'application/vnd.github+json' if 'api.github.com' in url else '*/*'})
    with urllib.request.urlopen(request,timeout=60) as f:
        b=f.read(limit+1)
    if len(b)>limit:raise ValueError('download exceeds limit: '+url)
    return b

def api(path):return json.loads(fetch('https://api.github.com/'+path))

def enrolled(cache):
    receipt=read(cache/'receipt.json')
    if receipt['tag']!=TAG or receipt['bun_tag']!=BUN_TAG:raise ValueError('tool version mismatch')
    for name,sha in receipt['files'].items():
        p=cache/name
        if not p.is_file() or digest(p)!=sha:raise ValueError('staged tool integrity mismatch: '+name)
    return receipt

# The release's Base imports native implementations by relative path. The
# TypeScript modules alone are not a runnable source distribution.
EFFECT_PREFIX='bend2/effs/'

def effect_inventory(commit):
    if not re.fullmatch('[0-9a-f]{40}',commit):raise ValueError('invalid pinned source commit')
    tree_sha=api('repos/bendlang/bend/git/commits/'+commit)['tree']['sha']
    root=api('repos/bendlang/bend/git/trees/'+tree_sha)
    bend=next((x for x in root['tree'] if x['path']=='bend2' and x['type']=='tree'),None)
    if not bend:raise ValueError('pinned Bend source tree missing bend2')
    tree=api('repos/bendlang/bend/git/trees/'+bend['sha']+'?recursive=1')
    if tree.get('truncated'):raise ValueError('incomplete pinned Bend source tree inventory')
    result={}
    for x in tree['tree']:
        name=x['path']
        if not name.startswith('effs/') or x['type']=='tree':continue
        if x['type']!='blob' or x['mode'] not in ('100644','100755') or not re.fullmatch('[0-9a-f]{40}',x['sha']):raise ValueError('unsupported effect asset: '+name)
        if not re.fullmatch(r'effs/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+',name) or any(t in ('.','..') for t in name.split('/')):raise ValueError('invalid effect asset path: '+name)
        result['bend2/'+name]=x['sha']
    if 'bend2/effs/write.c' not in result:raise ValueError('pinned effect inventory missing required write.c')
    return result


def git_blob_sha(data):
    return hashlib.sha1(b'blob '+str(len(data)).encode('ascii')+b'\0'+data).hexdigest()


def verify_effects(cache,receipt):
    blobs=receipt.get('effect_git_blobs',{})
    if 'bend2/effs/write.c' not in blobs:raise ValueError('incomplete runtime assets; run host source preparation with B03V7A')
    if set(blobs)!={k for k in receipt['files'] if k.startswith(EFFECT_PREFIX)}:raise ValueError('effect inventory/receipt mismatch')
    for name,sha in blobs.items():
        if not name.startswith(EFFECT_PREFIX) or not (cache/name).resolve().is_relative_to((cache/'bend2/effs').resolve()):raise ValueError('invalid effect receipt path: '+name)
        if git_blob_sha((cache/name).read_bytes())!=sha:raise ValueError('effect blob integrity mismatch: '+name)
    # Check all literal local native imports in Base, not only the first one
    # reached by the probe. No fallback to files from a different release.
    base=(cache/'bend2/base.bend').read_text(encoding='utf8')
    for name in re.findall(r'["\']\./([^"\']+\.(?:c|js))["\']',base):
        target='bend2/'+name
        if target not in receipt['files'] or not (cache/target).is_file():raise ValueError('unstaged Base effect dependency: '+target)
    return receipt


def enroll_effects(cache,receipt):
    # Backward-compatible migration of the original source receipt. Keep the
    # existing checked Bun binary, checker, Base and Lean source unchanged.
    if receipt.get('effect_git_blobs'):return verify_effects(cache,receipt)
    commit=receipt['commit'];blobs=effect_inventory(commit)
    def acquire(item):
        name,sha=item;p=cache/name
        data=p.read_bytes() if p.is_file() else b''
        if git_blob_sha(data)!=sha:
            data=fetch(f'https://raw.githubusercontent.com/bendlang/bend/{commit}/'+quote(name,safe='/'))
        if git_blob_sha(data)!=sha:raise ValueError('upstream effect blob digest mismatch: '+name)
        p.parent.mkdir(parents=True,exist_ok=True)
        tmp=p.with_name(p.name+'.tmp');tmp.write_bytes(data);tmp.replace(p)
        return name,digest(p)
    with ThreadPoolExecutor(max_workers=6) as pool:
        hashes=dict(pool.map(acquire,sorted(blobs.items())))
    updated={**receipt,'files':{**receipt['files'],**hashes},'effect_git_blobs':blobs}
    verify_effects(cache,updated)
    save(cache/'receipt.json',updated)
    print('B03V7 RUNTIME_ASSETS_READY',json.dumps({'commit':commit,'effect_files':len(blobs),'directory':str(cache/'bend2/effs')}),flush=True)
    return verify_effects(cache,enrolled(cache))


def prepare(cache,arch='x64'):
    if (cache/'receipt.json').is_file():return enroll_effects(cache,enrolled(cache))
    cache.mkdir(parents=True,exist_ok=True)
    # Resolve the upstream release tag to a full immutable Git commit before fetching files.
    commit=api('repos/bendlang/bend/commits/'+TAG)['sha']
    if not re.fullmatch('[0-9a-f]{40}',commit):raise ValueError('invalid upstream commit')
    pending=['main.ts','comp.ts','bend.ts','safe.ts','base.bend','bendtt.lean'];seen=set()
    while pending:
        name=pending.pop()
        if name in seen:continue
        if not re.fullmatch(r'[A-Za-z0-9_.-]+',name):raise ValueError('unsupported upstream source dependency: '+name)
        data=fetch(f'https://raw.githubusercontent.com/bendlang/bend/{commit}/bend2/{name}')
        p=cache/'bend2'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);seen.add(name)
        if name.endswith('.ts'):
            pending.extend(re.findall(r'["\']\./([A-Za-z0-9_.-]+\.ts)["\']',data.decode('utf8')))
    if 'const VERSION = "2.0.40";' not in (cache/'bend2/main.ts').read_text(encoding='utf8'):raise ValueError('upstream CLI version mismatch')
    # Verify the published binary asset digest; do not execute an unchecked download.
    release=api('repos/oven-sh/bun/releases/tags/'+BUN_TAG)
    asset_name='bun-linux-'+('x64-baseline' if arch=='x64' else 'aarch64')+'.zip'
    asset=next((a for a in release['assets'] if a['name']==asset_name),None)
    if not asset or not re.fullmatch(r'sha256:[0-9a-f]{64}',asset.get('digest') or ''):raise ValueError('missing upstream Bun asset or published SHA256: '+asset_name)
    raw=fetch(asset['browser_download_url']);actual=hashlib.sha256(raw).hexdigest()
    if asset['digest']!='sha256:'+actual:raise ValueError('Bun release digest mismatch')
    archive=cache/'bun.zip';archive.write_bytes(raw)
    with zipfile.ZipFile(archive) as z:
        members=[n for n in z.namelist() if PurePosixPath(n).name=='bun' and not n.endswith('/')]
        if len(members)!=1:raise ValueError('unexpected Bun archive layout')
        (cache/'bun').write_bytes(z.read(members[0]))
    archive.unlink()
    files={p.relative_to(cache).as_posix():digest(p) for p in cache.rglob('*') if p.is_file() and p.name!='receipt.json'}
    receipt={'tag':TAG,'commit':commit,'bun_tag':BUN_TAG,'bun_asset':asset_name,'bun_archive_sha256':actual,'files':files,'production_promotion':False}
    save(cache/'receipt.json',receipt);return enroll_effects(cache,enrolled(cache))

def once(s,old,new):
    if s.count(old)!=1:raise ValueError('instrumentation anchor drift: '+old[:140])
    return s.replace(old,new,1)

# Instrument only the CLI and native emitter. bend.ts, Base and the Lean kernel
# are byte-for-byte untouched. Unit timers are aggregated, not logged per unit.
PROFILE_TS='''
let v7Pass = 0, v7Units = 0, v7Fold = 0, v7Unfold = 0, v7Expanded = 0;
let v7UnitTimes = new Map<string, number>();
function v7(event: string, data: object = {}) {
  process.stderr.write("B03V7_PROFILE " + JSON.stringify({event, ms: performance.now(), rss: process.memoryUsage().rss, ...data}) + "\\n");
}
'''

def instrument(comp,main,fuel):
    if fuel not in (8192,2048,512,64):raise ValueError('unsupported folding budget')
    comp=once(comp,'const FOLD_FUEL = 8192;',f'const FOLD_FUEL = {fuel};'+PROFILE_TS)
    comp=once(comp,'  FL.folds.clear();\n  FL.unit = Object.assign(u,','  const v7Start = performance.now();\n  FL.folds.clear();\n  FL.unit = Object.assign(u,')
    comp=once(comp,'  u.emit();\n  FL.unit = null;', '''  u.emit();
  FL.unit = null;
  v7Units++;
  v7UnitTimes.set(u.name, (v7UnitTimes.get(u.name) ?? 0) + performance.now() - v7Start);''')
    comp=once(comp,'    was = FL.facts.size;\n    FL.units.forEach(unit_emit);', '''    was = FL.facts.size;
    v7Pass++;
    v7("PASS_BEGIN", {pass: v7Pass, facts: was, units: FL.units.size});
    const v7Start = performance.now();
    FL.units.forEach(unit_emit);
    const v7EmitMs = performance.now() - v7Start;''')
    comp=once(comp,'  } while (was !== FL.facts.size);\n  return [...FL.units.values()];', '''    v7("PASS_END", {pass: v7Pass, facts_before: was, facts_after: FL.facts.size, emit_ms: v7EmitMs, ownership_ms: performance.now() - v7Start - v7EmitMs, units_emitted: v7Units, fold_calls: v7Fold, unfold_calls: v7Unfold, expanded_node_visits: v7Expanded});
  } while (was !== FL.facts.size);
  v7("UNIT_TOTALS", {top: [...v7UnitTimes.entries()].sort((a,b)=>b[1]-a[1]).slice(0,20)});
  return [...FL.units.values()];''')
    comp=once(comp,'function emit_fold(sc: Scope, t: HTerm): HTerm | null {','function emit_fold(sc: Scope, t: HTerm): HTerm | null {\n  v7Fold++;')
    comp=once(comp,'function emit_unfold(sc: Scope, m: Spine): HTerm | null {','function emit_unfold(sc: Scope, m: Spine): HTerm | null {\n  v7Unfold++;')
    comp=once(comp,'term_any(b, () => (sc.fuel.n--, false));','term_any(b, () => (v7Expanded++, sc.fuel.n--, false));')
    comp=once(comp,'  FL = file_new(main_pure(book), false);\n  file_book(["main", ...RUNTIME_ADTS]);\n  const us = c_units();','''  v7("EMIT_BEGIN", {fuel: FOLD_FUEL});
  FL = file_new(main_pure(book), false);
  v7("MAIN_PREPARED");
  file_book(["main", ...RUNTIME_ADTS]);
  v7("DEPENDENCIES_READY", {reachable: FL.srcs.size});
  const us = c_units();
  v7("UNITS_READY", {units: us.length, passes: v7Pass, emitted: v7Units});''')
    main=once(main,'    await Bend.book_load(book, file, "", seen);','''    const v7Load = performance.now();
    process.stderr.write("B03V7_PROFILE " + JSON.stringify({event:"LOAD_BEGIN",ms:v7Load}) + "\\n");
    await Bend.book_load(book, file, "", seen);
    process.stderr.write("B03V7_PROFILE " + JSON.stringify({event:"LOAD_END",ms:performance.now(),elapsed_ms:performance.now()-v7Load,definitions:book.order.length,rss:process.memoryUsage().rss}) + "\\n");''')
    main=once(main,'    Bend.book_valid(book, base?.order.length ?? 0);','''    const v7Check = performance.now();
    process.stderr.write("B03V7_PROFILE " + JSON.stringify({event:"CHECK_BEGIN",ms:v7Check}) + "\\n");
    Bend.book_valid(book, base?.order.length ?? 0);
    process.stderr.write("B03V7_PROFILE " + JSON.stringify({event:"CHECK_END",ms:performance.now(),elapsed_ms:performance.now()-v7Check,rss:process.memoryUsage().rss}) + "\\n");''')
    main=once(main,'    fs.writeFileSync(out, Comp.compile_book(book));','''    fs.writeFileSync(out, Comp.compile_book(book));
    process.stderr.write("B03V7_PROFILE " + JSON.stringify({event:"C_WRITTEN",ms:performance.now(),rss:process.memoryUsage().rss}) + "\\n");''')
    return comp,main

def stages(log):
    rows=[]
    for line in log.splitlines():
        if line.startswith(PREFIX):rows.append(json.loads(line[len(PREFIX):]))
    return rows

def stage(folder,label,cmd,cwd,seconds,budget):
    import psutil
    folder.mkdir(parents=True,exist_ok=True);out=folder/(label+'.stdout.log');err=folder/(label+'.stderr.log');start=time.monotonic();peak=0;reason=None
    if DEADLINE is not None:seconds=max(0,min(seconds,DEADLINE-start))
    if seconds<=0:
        row={'status':'TOTAL_TIME_BUDGET','exit_code':None,'expected_exit':0,'seconds':0,'peak_rss_bytes':0,'stdout_path':str(out),'stderr_path':str(err),'stdout_tail':'','stderr_tail':'total campaign budget exhausted','profile':[]}
        out.touch();err.write_text(row['stderr_tail'],encoding='utf8');save(folder/(label+'.json'),row);print('B03V7 FAILURE',json.dumps(row),flush=True);return row
    print('B03V7 BEGIN',label,str(folder),flush=True)
    with out.open('wb') as o,err.open('wb') as e:
        p=subprocess.Popen([str(x) for x in cmd],cwd=cwd,stdout=o,stderr=e,start_new_session=True)
        try:root=psutil.Process(p.pid)
        except psutil.NoSuchProcess:root=None
        last=-15;position=0;partial=''
        try:
            while p.poll() is None:
                try:mem=sum(x.memory_info().rss for x in ([root,*root.children(recursive=True)] if root is not None else []) if x.is_running());peak=max(peak,mem)
                except (psutil.NoSuchProcess,psutil.AccessDenied):pass
                with err.open('r',encoding='utf8',errors='replace') as live:
                    live.seek(position);chunk=live.read();position=live.tell()
                if chunk:
                    lines=(partial+chunk).split('\n');partial=lines.pop()
                    for line in lines:
                        if line.startswith(PREFIX):print(line,flush=True)
                elapsed=time.monotonic()-start
                if elapsed-last>=15:
                    print('B03V7 ACTIVE',label,'seconds',round(elapsed,1),'rss_MiB',round(peak/2**20,1),flush=True);last=elapsed
                if elapsed>seconds or peak>budget:
                    reason='TIME_BUDGET' if elapsed>seconds else 'MEMORY_BUDGET';break
                time.sleep(.25)
        finally:
            if p.poll() is None:
                try:os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError:pass
            p.wait()
    a=out.read_text(encoding='utf8',errors='replace');b=err.read_text(encoding='utf8',errors='replace');profile=stages(b)
    row={'status':reason or ('PASS' if p.returncode==0 else 'FAILED'),'exit_code':p.returncode,'expected_exit':0,'seconds':round(time.monotonic()-start,3),'peak_rss_bytes':peak,'time_budget_seconds':seconds,'rss_budget_bytes':budget,'command':[str(x) for x in cmd],'stdout_path':str(out),'stderr_path':str(err),'stdout_tail':a[-12000:],'stderr_tail':b[-12000:],'profile':profile}
    save(folder/(label+'.json'),row)
    print('B03V7 RESULT',label,json.dumps({k:row[k] for k in ('status','exit_code','seconds','peak_rss_bytes','stdout_path','stderr_path','profile')},separators=(',',':')),flush=True)
    if row['status']!='PASS':print('B03V7 FAILURE',json.dumps(row),flush=True)
    return row

def select_run(requested):
    if requested:
        p=(ROOT/requested).resolve()
        if not p.is_relative_to(REPORTS.resolve()):raise ValueError('run must be inside runtime/reports')
        return p
    roots=REPORTS/'python3_to_bend2_b03v6'
    candidates=[p.parent.parent for p in roots.glob('*/full/manifest.json')]
    if not candidates:raise ValueError('no retained B03V6 full manifest; supply --run repository-relative-path')
    return max(candidates,key=lambda p:(p/'full/manifest.json').stat().st_mtime)

def select_part(run,requested=None):
    full=run/'full';m=read(full/'manifest.json');parts=[]
    aggregate=read(full/'build.json').get('parts',{}) if (full/'build.json').is_file() else {}
    for d in sorted(full.glob('part[0-9]*')):
        src=d/'program.bend';receipt=d/'build.json'
        if not src.is_file():continue
        idx=int(d.name[4:])
        r=read(receipt) if receipt.is_file() else aggregate.get(str(idx),aggregate.get(d.name,{}))
        if not r:continue
        if r.get('status') not in ('PASS','REUSED_VERIFIED'):continue
        st=r.get('stages',{}).get('BEND_TO_C',{})
        secs=st.get('elapsed_seconds',st.get('seconds',0)) or 0
        rss=(st.get('max_rss_kib',0) or 0)*1024
        parts.append((d,secs,rss,src.stat().st_size))
    if not parts:raise ValueError('no matching completed part with PASS receipt; current run not modified')
    # Prefer a representative 45–120s part with modest memory; avoid another largest-first build.
    count=len(parts)
    if requested is not None:parts=[x for x in parts if int(x[0].name[4:])==requested]
    if not parts:raise ValueError('requested part has no completed PASS receipt')
    d,secs,rss,size=min(parts,key=lambda x:(x[2]>5*2**30,abs(x[1]-75) if x[1] else 1000,x[3]))
    selected=next((p for p in m['parts'] if p.get('id')==int(d.name[4:])),{})
    expected=selected.get('source_sha256')
    if expected and digest(d/'program.bend')!=expected:raise ValueError('retained part source hash mismatch: '+str(d))
    for name,sha in selected.get('asset_sha256',{}).items():
        asset=d/name
        if not asset.resolve().is_relative_to(d.resolve()) or not asset.is_file() or digest(asset)!=sha:raise ValueError('retained part asset hash mismatch: '+name)
    return d,{'source_sha256':digest(d/'program.bend'),'part':d.name,'prior_seconds':secs,'prior_rss_bytes':rss,'source_bytes':size,'full_parts':len(m['parts']),'completed_receipts':count}

def find_probe(run):
    for p in [run/'scheduler/monolithic/input/program.bend',run/'scheduler/monolithic/program.bend']:
        if p.is_file():return p
    raise ValueError('retained scheduler monolithic input unavailable: '+str(run))

def emit(folder,cmd,src,seconds,budget):
    folder.mkdir(parents=True,exist_ok=True);c=folder/'program.c';r=stage(folder,'BEND_TO_C',[*cmd,src,'-o',c],src.parent,seconds,budget)
    if r['status']=='PASS' and c.is_file():r.update(c_sha256=digest(c),c_bytes=c.stat().st_size)
    elif r['status']=='PASS':r['status']='NO_C_OUTPUT'
    save(folder/'BEND_TO_C.json',r);return r

def native(folder,src,seconds,budget,expected):
    cc=shutil.which('clang-19') or shutil.which('clang');binary=folder/'program.bin'
    if not cc:raise ValueError('clang unavailable in certified image')
    r=stage(folder,'CLANG',[cc,'-std=c11','-O0','-I',src.parent,folder/'program.c','-o',binary,'-pthread','-lm','-ldl'],src.parent,seconds,budget)
    if r['status']!='PASS':return {'status':'CLANG_FAILED','compile':r}
    e=stage(folder,'EXECUTE',[binary,'+RTS','--threads','1','--gpu','off','-RTS'],folder,20,budget)
    actual=Path(e['stdout_path']).read_text(encoding='utf8').splitlines();err=Path(e['stderr_path']).read_text(encoding='utf8')
    good=e['status']=='PASS' and actual==expected and not err
    result={'status':'PASS' if good else 'DIFFERENTIAL_FAILED','expected':expected,'actual':actual,'expected_exit':0,'actual_exit':e['exit_code'],'stderr':err,'failed_assertions':[] if good else ['native exit/stdout/stderr must match retained Python oracle'],'compile':r,'execution':e,'binary_sha256':digest(binary)}
    print('B03V7 NATIVE',json.dumps(result),flush=True);save(folder/'native.json',result);return result

def lexical(src):
    text=src.read_text(encoding='utf8');defs=re.findall(r'(?m)^(?:@unsafe )?def\s+([^\s(]+)',text)
    cases=re.findall(r'(?m)^\s*case\s+"',text)
    return {'definitions':len(defs),'string_literal_case_lines':len(cases),'continuation_definitions':sum(x.startswith('SOG.') for x in defs),'max_source_line_chars':max(map(len,text.splitlines()),default=0)}

def guest(a):
    global DEADLINE,ACTIVE_REPORT
    DEADLINE=time.monotonic()+a.max_total_seconds
    run=select_run(a.run);part,selection=select_part(run,a.part);probe=find_probe(run);selection['lexical']=lexical(part/'program.bend')
    folder=REPORTS/'python3_to_bend2_b03v7'/('run-'+uuid.uuid4().hex[:16]);folder.mkdir(parents=True)
    r={'schema':'py2bend.b03v7.performance.v1','status':'INCOMPLETE','production_promotion':False,'input_run':str(run),'selection':selection,'probe_source':str(probe),'probe_source_sha256':digest(probe),'expected_probe':['OK:B1;'],'arms':{},'scope':'bounded performance evidence; not proof of emitter equivalence or complete service'}
    ACTIVE_REPORT=folder/'report.json'
    def checkpoint():save(ACTIVE_REPORT,r)
    checkpoint();print('B03V7 REPORT',str(folder/'report.json'),'SELECTION',json.dumps(selection),flush=True)
    budget=int(a.memory_gib*2**30);seconds=a.max_seconds;probe_seconds=min(60,seconds)
    with tempfile.TemporaryDirectory(prefix='b03v7-') as t:
        scratch=Path(t);cache=CACHE;receipt=verify_effects(cache,enrolled(cache));r['tool_source']=receipt
        stock=shutil.which('bend')
        if not stock:raise ValueError('certified Bend executable not found')
        version=subprocess.check_output([stock,'version'],text=True).strip()
        if version!='bend 2.0.40':raise ValueError('wrong stock Bend: '+version)
        r['stock_sha256']=digest(Path(stock).resolve())
        bun=scratch/'bun';shutil.copyfile(cache/'bun',bun);bun.chmod(0o700)
        r['bun_version']=subprocess.check_output([str(bun),'--version'],text=True).strip()
        if r['bun_version']!='1.3.14':raise ValueError('Bun version mismatch')
        original_comp=(cache/'bend2/comp.ts').read_text(encoding='utf8');original_main=(cache/'bend2/main.ts').read_text(encoding='utf8')
        baseline=emit(folder/'stock_probe',[stock],probe,probe_seconds,budget);r['stock_probe']=baseline;checkpoint()
        if baseline['status']!='PASS':raise ValueError('stock probe compilation not established')
        ref=native(folder/'stock_probe',probe,probe_seconds,budget,['OK:B1;']);r['stock_native']=ref;checkpoint()
        if ref['status']!='PASS':raise ValueError('retained Python oracle not reproduced by stock compiler')
        bad=folder/'invalid.bend';bad.write_text('import Base\n\ndef bad(x: U32) -> U32:\n  U32.add(x,x)\n\ndef main() -> U32:\n  bad(7)\n',encoding='utf8')
        stock_bad=emit(folder/'stock_negative',[stock],bad,20,budget);r['stock_negative']=stock_bad;checkpoint()
        if not (stock_bad['exit_code'] not in (None,0) and 'consumed more than once' in stock_bad['stderr_tail'] and not (folder/'stock_negative/program.c').exists()):raise ValueError('stock ownership control not established')
        for fuel in a.fuels:
            arm=folder/f'fuel-{fuel}';arm.mkdir();r['arms'][str(fuel)]={};row=r['arms'][str(fuel)]
            tool=scratch/f'fuel-{fuel}';shutil.copytree(cache/'bend2',tool)
            comp,main=instrument(original_comp,original_main,fuel)
            (tool/'comp.ts').write_text(comp,encoding='utf8');(tool/'main.ts').write_text(main,encoding='utf8')
            assert digest(tool/'bend.ts')==receipt['files']['bend2/bend.ts'] and digest(tool/'base.bend')==receipt['files']['bend2/base.bend']
            row['comp_sha256']=digest(tool/'comp.ts');row['main_sha256']=digest(tool/'main.ts');cmd=[bun,tool/'main.ts']
            (arm/'comp.instrumented.ts').write_text(comp,encoding='utf8');(arm/'main.instrumented.ts').write_text(main,encoding='utf8')
            e=emit(arm/'probe',cmd,probe,probe_seconds,budget);row['probe']=e;checkpoint()
            if e['status']!='PASS':
                if fuel==8192:row['status']='STOCK_SOURCE_PROBE_FAILED';checkpoint();break
                continue
            if fuel==8192 and e['c_sha256']!=baseline['c_sha256']:
                row['status']='STOCK_C_MISMATCH';print('B03V7 STOCK_C_MISMATCH',baseline['c_sha256'],e['c_sha256'],flush=True);checkpoint();break
            n=native(arm/'probe',probe,probe_seconds,budget,['OK:B1;']);row['native']=n;checkpoint()
            if n['status']!='PASS':
                row['status']='NATIVE_PROBE_FAILED';checkpoint()
                if fuel==8192:break
                continue
            # Deliberately invalid ownership witness; no emitted C permitted.
            neg=emit(arm/'negative',cmd,bad,20,budget);row['negative']=neg
            valid_rejection=neg['exit_code'] not in (None,0) and 'consumed more than once' in neg['stderr_tail'] and not (arm/'negative/program.c').exists()
            row['negative_pass']=valid_rejection;checkpoint()
            if not valid_rejection:
                row['status']='OWNERSHIP_CONTROL_FAILED';print('B03V7 CONTROL_FAILURE',json.dumps(neg),flush=True);checkpoint()
                if fuel==8192:break
                continue
            full=emit(arm/'production',cmd,part/'program.bend',seconds,budget);row['production']=full;row['status']=full['status']
            if full['status']=='PASS' and fuel==8192:
                for candidate in (part/'program.c',part/'native.c',part/'input/program.c'):
                    if candidate.is_file():
                        row['retained_c_comparison']={'path':str(candidate),'sha256':digest(candidate),'byte_identical':digest(candidate)==full['c_sha256']};break
            checkpoint()
        base=r['arms'].get('8192',{}).get('production',{});base_seconds=base.get('seconds') if base.get('status')=='PASS' else None
        summary=[]
        for fuel,row in r['arms'].items():
            e=row.get('production',{});profile=e.get('profile',[]);last=next((x for x in reversed(profile) if x['event']=='PASS_END'),{})
            summary.append({'fuel':int(fuel),'status':row.get('status','PROBE_INCOMPLETE'),'seconds':e.get('seconds'),'speedup_vs_instrumented_8192':round(base_seconds/e['seconds'],3) if base_seconds and e.get('status')=='PASS' else None,'peak_rss_bytes':e.get('peak_rss_bytes'),'c_bytes':e.get('c_bytes'),'load_seconds':next((round(x['elapsed_ms']/1000,3) for x in profile if x['event']=='LOAD_END'),None),'check_seconds':next((round(x['elapsed_ms']/1000,3) for x in profile if x['event']=='CHECK_END'),None),'unit_emit_seconds':round(sum(x['emit_ms'] for x in profile if x['event']=='PASS_END')/1000,3),'ownership_seconds':round(sum(x['ownership_ms'] for x in profile if x['event']=='PASS_END')/1000,3),'passes':last.get('pass'),'units_emitted':last.get('units_emitted'),'expanded_node_visits':last.get('expanded_node_visits'),'native_probe':row.get('native',{}).get('status'),'negative_pass':row.get('negative_pass')})
        if digest(part/'program.bend')!=selection['source_sha256'] or digest(probe)!=r['probe_source_sha256']:raise ValueError('retained inputs changed during experiment')
        r['summary']=summary;r['status']='MEASURED_SCOPED_NOT_CERTIFIED' if sum(x['status']=='PASS' for x in summary)>=2 else 'PARTIAL_MEASUREMENT_OR_BLOCKERS';checkpoint()
        print('B03V7 SUMMARY',json.dumps(summary),flush=True)
        return 0 if r['status']=='MEASURED_SCOPED_NOT_CERTIFIED' else 2

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run');p.add_argument('--part',type=int);p.add_argument('--max-seconds',type=int,default=120);p.add_argument('--max-total-seconds',type=int,default=600);p.add_argument('--memory-gib',type=float,default=7);p.add_argument('--fuels',nargs='+',type=int,default=[8192,512,64]);p.add_argument('--prepare-only',action='store_true');a=p.parse_args(argv)
    if not 15<=a.max_seconds<=900 or not 60<=a.max_total_seconds<=3600 or not 1<=a.memory_gib<=14 or not a.fuels or a.fuels[0]!=8192 or len(set(a.fuels))!=len(a.fuels) or any(x not in (8192,2048,512,64) for x in a.fuels):p.error('bounded budgets and unique fuels starting with 8192 required')
    try:
        if os.environ.get('PY2BEND_EXECUTION_BACKEND')=='docker-v1' and sys.platform=='linux':return guest(a)
        # No second heavy compiler while the current campaign is live. No automatic stop.
        docker=shutil.which('docker')
        if not docker:raise ValueError('Docker CLI not found')
        active=subprocess.check_output([docker,'ps','--filter','name=py2bend-','--format','{{.Names}}'],text=True).strip()
        if active and not a.prepare_only:raise ValueError('existing Py2Bend campaign active; finish or stop it before running this experiment: '+active)
        print('B03V7 SOURCE_PREPARE',str(CACHE),flush=True)
        arch=subprocess.check_output([docker,'info','--format','{{.Architecture}}'],text=True).strip();arch='aarch64' if arch in ('aarch64','arm64') else 'x64'
        receipt=prepare(CACHE,arch);print('B03V7 SOURCE_READY',json.dumps(receipt),flush=True)
        if a.prepare_only:return 0
        from . import docker_toolchain
        args=list(sys.argv[1:] if argv is None else argv)
        return docker_toolchain.main(['--memory',f'{int(a.memory_gib)+2}g','--cpus','2','run','module','b03v7_bend_perf_smoke',*args])
    except Exception as exc:
        if ACTIVE_REPORT is not None and ACTIVE_REPORT.is_file():
            row=read(ACTIVE_REPORT);row.update(status='BLOCKERS_RECORDED',error_type=type(exc).__name__,error=str(exc));save(ACTIVE_REPORT,row)
        print('B03V7 BLOCKED',type(exc).__name__,str(exc),'report',str(ACTIVE_REPORT),flush=True);return 2

if __name__=='__main__':raise SystemExit(main())
