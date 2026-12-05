"""B03V8: bounded experimental selective native emission, never production promotion.
Reuses completed B03V7 stock-budget C and the pinned staged compiler. The
checker and whole-program ownership closure remain unchanged. Exact output
comparison is a scoped acceptance gate, NOT a proof for arbitrary programs.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from . import b03v7_bend_perf_smoke as v7

COMMIT='624dd9f4607cd29b0871a9b96d413bfb11e92f52'
COMP_SHA='078699d307485cf8fa01260b0590832aff2ff90755fe3d8af55d28a90e33e188'
MAIN_SHA='1aabcfdf921a7a0fc971f1982787cbd385afe3441d3e2cc640c8f0e5c0b5630e'
ACTIVE=None

# False observations are essential: a fact absent during the last emission
# can become true in a later unit or during graph closure. Keep them even if
# the same key is later observed true in the same emission. Fact additions
# also consult membership and can branch on the result. Positive observations
# cannot change (the pinned compiler only adds facts). WeakMap keys are actual
# unit identities, so dynamically added/replaced units are never skipped on
# first visit. Retain the stock map traversal and closure after each pass.
TRACKER=r'''
type V8Reads = { all: Set<string>, missing: Set<string> };
let v8Reads: V8Reads | null = null;
let v8Memo = new WeakMap<Unit, V8Reads>();
let v8Skipped = 0, v8PassSkipped = 0, v8PassDirty = 0;
let v8PassCold = 0, v8PassWarm = 0, v8PassReads = 0;
let v8TraceRows: object[] = [];
let v8StartFacts = new Set<string>();
function v8Has(key: string): boolean {
  const present = FL.facts.has(key);
  if (v8Reads !== null) {
    v8Reads.all.add(key);
    if (!present) v8Reads.missing.add(key);
  }
  return present;
}
function v8Emit(u: Unit): void {
  const previous = v8Memo.get(u);
  const changed = previous === undefined ? [] : [...previous.missing].filter(k => FL.facts.has(k));
  let decision: string;
  if (previous === undefined) { v8PassCold++; decision = "cold"; }
  else if (changed.length > 0) { v8PassDirty++; decision = "dirty"; }
  else if (v7Pass <= V8_WARMUP) { v8PassWarm++; decision = "warmup"; }
  else {
    v8PassSkipped++; v8Skipped++;
    v8TraceRows.push({unit: u.name, decision: "reuse"});
    return;
  }
  const reads: V8Reads = {all: new Set(), missing: new Set()};
  if (v8Reads !== null) throw new Error("B03V8 unexpected nested unit emission");
  v8Reads = reads;
  try { unit_emit(u); }
  finally { v8Reads = null; }
  v8Memo.set(u, reads);
  v8PassReads += reads.all.size;
  v8TraceRows.push({unit: u.name, decision, changed,
    consulted: [...reads.all], absent: [...reads.missing]});
}
'''

def selective(comp,warmup=1):
    if warmup not in (1,2):raise ValueError('warmup must be 1 or 2')
    # v7 instrumentation is deliberately reused verbatim; exact anchors fail
    # closed on drift. No semantic change to checker/main, fuel or closure.
    if comp.count('FL.facts.has(')!=2 or comp.count('FL.facts.add(')!=1:
        raise ValueError('unexpected fact access inventory; selective experiment refused')
    comp=v7.once(comp,'return FL.facts.has(kind + " " + k);','return v8Has(kind + " " + k);')
    comp=v7.once(comp,'if (FL.facts.has(key)) {','if (v8Has(key)) {')
    comp=v7.once(comp,'function fact(kind: string, k = ""): boolean {',f'const V8_WARMUP = {warmup};\n'+TRACKER+'\nfunction fact(kind: string, k = ""): boolean {')
    comp=v7.once(comp,'    FL.units.forEach(unit_emit);','''    v8PassSkipped = v8PassDirty = v8PassCold = v8PassWarm = v8PassReads = 0;
    v8TraceRows = []; v8StartFacts = new Set(FL.facts);
    FL.units.forEach(v8Emit);''')
    comp=v7.once(comp,'    v7("PASS_END", {pass: v7Pass,','''    v7("SELECTIVE_PASS", {pass: v7Pass, skipped: v8PassSkipped,
      skipped_total: v8Skipped, dirty: v8PassDirty, cold: v8PassCold,
      warmup: v8PassWarm, fact_reads: v8PassReads,
      facts: FL.facts.size, units: FL.units.size});
    const v8TracePath = process.env.B03V8_TRACE_PATH;
    if (v8TracePath) fs.appendFileSync(v8TracePath, JSON.stringify({
      pass: v7Pass, facts_added: [...FL.facts].filter(k => !v8StartFacts.has(k)),
      decisions: v8TraceRows}) + "\\n");
    v7("PASS_END", {pass: v7Pass,''')
    # Make the byte equality gate independent of selective code. The original
    # graph_close and ownership loop run even for an all-skipped iteration.
    return comp


def report_path(p):
    p=(v7.ROOT/Path(p)).resolve()
    if not p.is_relative_to(v7.REPORTS.resolve()):raise ValueError('expected path under runtime/reports: '+str(p))
    return p


def checked_file(p,sha):
    p=report_path(p)
    if not p.is_file() or not isinstance(sha,str) or v7.digest(p)!=sha:
        raise ValueError('missing or changed baseline/input: '+str(p)+' expected sha256='+str(sha))
    return p


def baseline(requested=None):
    root=v7.REPORTS/'python3_to_bend2_b03v7'
    if requested:
        p=report_path(requested);p=p/'report.json' if p.is_dir() else p
    else:
        candidates=sorted(root.glob('run-*/report.json'),key=lambda x:x.stat().st_mtime,reverse=True)
        p=next((x for x in candidates if v7.read(x).get('status')=='MEASURED_SCOPED_NOT_CERTIFIED'),None)
        if p is None:raise ValueError('no completed V7 baseline report')
    r=v7.read(p);a=r.get('arms',{}).get('8192',{})
    if r.get('schema')!='py2bend.b03v7.performance.v1' or r.get('status')!='MEASURED_SCOPED_NOT_CERTIFIED' or a.get('status')!='PASS' or a.get('native',{}).get('status')!='PASS' or a.get('negative_pass') is not True:
        raise ValueError('completed stock-budget V7 baseline with native and rejection controls required: '+str(p))
    if r.get('tool_source',{}).get('commit')!=COMMIT:raise ValueError('baseline upstream commit mismatch')
    folder=p.parent;part=r['selection']['part']
    if not re.fullmatch(r'part[0-9]+',part):raise ValueError('invalid part name')
    source=checked_file(report_path(r['input_run'])/'full'/part/'program.bend',r['selection']['source_sha256'])
    selected_dir,selected=v7.select_part(report_path(r['input_run']),int(part[4:]))
    if selected_dir/'program.bend'!=source or selected['source_sha256']!=r['selection']['source_sha256']:raise ValueError('retained component manifest/receipt mismatch')
    probe=checked_file(r['probe_source'],r['probe_source_sha256'])
    prod_c=checked_file(folder/'fuel-8192/production/program.c',a['production']['c_sha256'])
    stock_c=checked_file(folder/'stock_probe/program.c',r['stock_probe']['c_sha256'])
    checked_file(folder/'fuel-8192/probe/program.c',a['probe']['c_sha256'])
    if a['probe']['c_sha256']!=r['stock_probe']['c_sha256']:raise ValueError('stock/instrumented probe baseline mismatch')
    bad=report_path(folder/'invalid.bend')
    expected_bad='import Base\n\ndef bad(x: U32) -> U32:\n  U32.add(x,x)\n\ndef main() -> U32:\n  bad(7)\n'
    if bad.read_text(encoding='utf8')!=expected_bad:raise ValueError('negative source drift')
    # V7 source-derived C is the timed baseline. If V7 recorded a native
    # installed-compiler C file, check it too rather than silently ignoring drift.
    retained=a.get('retained_c_comparison')
    stock_prod=None
    if retained:
        stock_prod=checked_file(retained['path'],retained['sha256'])
        if v7.digest(stock_prod)!=v7.digest(prod_c):raise ValueError('retained installed stock C differs from V7 baseline: '+str(stock_prod))
    return p,r,a,source,probe,bad,prod_c,stock_c,stock_prod


def compare(expected,actual):
    x=Path(expected).read_bytes();y=Path(actual).read_bytes()
    row={'expected_path':str(expected),'actual_path':str(actual),'expected_sha256':hashlib.sha256(x).hexdigest(),'actual_sha256':hashlib.sha256(y).hexdigest(),'expected_bytes':len(x),'actual_bytes':len(y),'byte_identical':x==y}
    if x!=y:
        at=next((i for i,(a,b) in enumerate(zip(x,y)) if a!=b),min(len(x),len(y)))
        row.update(first_difference_byte=at,expected_line=x[:at].count(b'\n')+1,actual_line=y[:at].count(b'\n')+1,expected_context=x[max(0,at-100):at+180].decode('utf8','replace'),actual_context=y[max(0,at-100):at+180].decode('utf8','replace'))
    print('B03V8 C_COMPARISON',json.dumps(row),flush=True)
    return row


def profile(e,stock):
    p=e.get('profile',[]);passes=[x for x in p if x['event']=='PASS_END'];select=[x for x in p if x['event']=='SELECTIVE_PASS'];old=next((x for x in reversed(stock.get('profile',[])) if x['event']=='PASS_END'),{})
    last=passes[-1] if passes else {};n=last.get('units_emitted');old_n=old.get('units_emitted');s=e.get('seconds');old_s=stock.get('seconds')
    return {'status':e['status'],'baseline_seconds':old_s,'candidate_seconds':s,'speedup':round(old_s/s,3) if old_s and s and e['status']=='PASS' else None,'baseline_peak_rss_bytes':stock.get('peak_rss_bytes'),'candidate_peak_rss_bytes':e.get('peak_rss_bytes'),'baseline_unit_emissions':old_n,'candidate_unit_emissions':n,'unit_reduction_pct':round(100*(1-n/old_n),2) if n is not None and old_n else None,'skipped':sum(x['skipped'] for x in select),'passes':len(passes),'facts_final':last.get('facts_after'),'baseline_facts_final':old.get('facts_after'),'per_pass':select,'emit_seconds':round(sum(x['emit_ms'] for x in passes)/1000,3),'ownership_seconds':round(sum(x['ownership_ms'] for x in passes)/1000,3)}


def emit_with_trace(folder,cmd,src,seconds,budget):
    folder.mkdir(parents=True,exist_ok=True)
    trace=folder/'unit-dependencies.jsonl';trace.touch(exist_ok=False)
    old=os.environ.get('B03V8_TRACE_PATH');os.environ['B03V8_TRACE_PATH']=str(trace)
    try:
        e=v7.emit(folder,cmd,src,seconds,budget)
    finally:
        if old is None:os.environ.pop('B03V8_TRACE_PATH',None)
        else:os.environ['B03V8_TRACE_PATH']=old
    e['unit_trace_path']=str(trace);e['unit_trace_sha256']=v7.digest(trace)
    e['unit_trace_bytes']=trace.stat().st_size
    v7.save(folder/'BEND_TO_C.json',e)
    print('B03V8 UNIT_TRACE',str(trace),'bytes',e['unit_trace_bytes'],flush=True)
    return e


def guest(a):
    global ACTIVE
    v7.DEADLINE=time.monotonic()+a.max_total_seconds
    out=v7.REPORTS/'python3_to_bend2_b03v8'/('run-'+uuid.uuid4().hex[:16]);out.mkdir(parents=True);ACTIVE=out/'report.json'
    r={'schema':'py2bend.b03v8.selective-emission.v1','status':'INCOMPLETE','production_promotion':False,'scope':'isolated byte identity and scoped native control; no universal emitter correctness proof','warmup_passes':a.warmup_passes,'failed_assertions':[]}
    def save():v7.save(ACTIVE,r)
    def require(ok,why):
        if not ok:
            r['failed_assertions'].append(why);save();raise ValueError(why)
    save();print('B03V8 REPORT',str(ACTIVE),flush=True)
    p,b,arm,src,probe,bad,base_c,probe_c,stock_prod=baseline(a.baseline)
    r.update(baseline=str(p),selection=b['selection'],probe_source=str(probe),source=str(src),baseline_production_c_sha256=v7.digest(base_c),stock_production_c_available=stock_prod is not None);save()
    cache=v7.CACHE;receipt=v7.verify_effects(cache,v7.enrolled(cache))
    require(receipt['commit']==COMMIT,'pinned tool commit mismatch')
    require(receipt['files']==b['tool_source']['files'],'staged tool differs from completed baseline')
    require(v7.digest(cache/'bend2/comp.ts')==COMP_SHA and v7.digest(cache/'bend2/main.ts')==MAIN_SHA,'pinned compiler bytes mismatch')
    stock=shutil.which('bend');require(bool(stock) and v7.digest(Path(stock).resolve())==b['stock_sha256'],'certified installed compiler differs from baseline')
    budget=int(a.memory_gib*2**30)
    with tempfile.TemporaryDirectory(prefix='b03v8-') as tmp:
        scratch=Path(tmp);tool=scratch/'bend2';shutil.copytree(cache/'bend2',tool)
        bun=scratch/'bun';shutil.copyfile(cache/'bun',bun);bun.chmod(0o700)
        require(subprocess.check_output([str(bun),'--version'],text=True).strip()=='1.3.14','Bun version mismatch')
        comp,main=v7.instrument((tool/'comp.ts').read_text(encoding='utf8'),(tool/'main.ts').read_text(encoding='utf8'),8192)
        # Verify instrumented stock source reproduces the previously executed V7 source.
        require(hashlib.sha256(comp.encode()).hexdigest()==arm['comp_sha256'] and hashlib.sha256(main.encode()).hexdigest()==arm['main_sha256'],'V7 instrumentation changed since baseline')
        comp=selective(comp,a.warmup_passes)
        (tool/'comp.ts').write_text(comp,encoding='utf8');(tool/'main.ts').write_text(main,encoding='utf8')
        for name,sha in receipt['files'].items():
            if name in ('bend2/comp.ts','bend2/main.ts','bun'):continue
            require(v7.digest(scratch/name)==sha,'checker/Base/Lean/effect file changed: '+name)
        shutil.copyfile(tool/'comp.ts',out/'comp.selective.ts');shutil.copyfile(tool/'main.ts',out/'main.instrumented.ts')
        r['candidate_comp_sha256']=v7.digest(tool/'comp.ts');r['candidate_main_sha256']=v7.digest(tool/'main.ts');save()
        cmd=[bun,tool/'main.ts'];seconds=a.max_seconds
        e=emit_with_trace(out/'probe',cmd,probe,min(seconds,60),budget);r['probe']=e;save();require(e['status']=='PASS','candidate probe emission failed')
        r['probe_comparison']=compare(probe_c,out/'probe/program.c');save();require(r['probe_comparison']['byte_identical'],'candidate scheduler C differs from installed stock')
        n=v7.native(out/'probe',probe,min(seconds,60),budget,b['expected_probe']);r['native']=n;save();require(n['status']=='PASS','candidate native scheduler differential failed')
        neg=v7.emit(out/'negative',cmd,bad,20,budget);r['negative']=neg;save()
        require(neg['status']=='FAILED' and neg['exit_code'] not in (None,0) and 'consumed more than once' in neg['stderr_tail'] and not (out/'negative/program.c').exists(),'invalid ownership case was not rejected as expected')
        r['negative_pass']=True;save()
        e=emit_with_trace(out/'production',cmd,src,seconds,budget);r['production']=e;r['summary']=profile(e,arm['production']);save()
        print('B03V8 MEASUREMENTS',json.dumps(r['summary']),flush=True)
        require(e['status']=='PASS','candidate production component emission failed')
        require(e['unit_trace_bytes']>0,'production unit dependency trace missing')
        r['production_comparison']=compare(base_c,out/'production/program.c');save();require(r['production_comparison']['byte_identical'],'candidate production C differs from retained stock-budget baseline')
        # Require the same final number of facts, and require evidence that the
        # optimized loop actually skipped units (not merely matching by fallback).
        s=r['summary'];require(s['passes']>0 and s['facts_final']==s['baseline_facts_final'],'fixed-point fact count differs from baseline')
        require(s['skipped']>0 and s['candidate_unit_emissions']<s['baseline_unit_emissions'],'no selective emission work reduction observed')
        require(v7.digest(src)==b['selection']['source_sha256'] and v7.digest(probe)==b['probe_source_sha256'] and v7.digest(base_c)==arm['production']['c_sha256'],'retained input/baseline changed during run')
        r['status']='BYTE_IDENTICAL_SCOPED_REDUCTION' if s['candidate_seconds']<s['baseline_seconds'] else 'BYTE_IDENTICAL_NO_WALL_TIME_SPEEDUP';save();print('B03V8 SUMMARY',json.dumps({**s,'status':r['status'],'byte_identical':True,'negative_pass':True,'native':n['status'],'report':str(ACTIVE)}),flush=True)
    return 0


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--baseline');p.add_argument('--warmup-passes',type=int,choices=[1,2],default=1);p.add_argument('--max-seconds',type=int,default=120);p.add_argument('--max-total-seconds',type=int,default=240);p.add_argument('--memory-gib',type=float,default=7);a=p.parse_args(argv)
    if not 15<=a.max_seconds<=300 or not 60<=a.max_total_seconds<=600 or not 1<=a.memory_gib<=14:p.error('bounded budgets required')
    try:
        if os.environ.get('PY2BEND_EXECUTION_BACKEND')=='docker-v1' and sys.platform=='linux':return guest(a)
        docker=shutil.which('docker')
        if not docker:raise ValueError('Docker CLI not found')
        active=subprocess.check_output([docker,'ps','--filter','name=py2bend-','--format','{{.Names}}'],text=True).strip()
        if active:raise ValueError('existing Py2Bend campaign active: '+active)
        # No new downloads. V7A tool source is already enrolled.
        receipt=v7.verify_effects(v7.CACHE,v7.enrolled(v7.CACHE))
        if receipt['commit']!=COMMIT:raise ValueError('pinned tool commit mismatch')
        from . import docker_toolchain
        return docker_toolchain.main(['--memory',f'{int(a.memory_gib)+2}g','--cpus','2','run','module','b03v8_selective_emission',*(sys.argv[1:] if argv is None else argv)])
    except Exception as exc:
        if ACTIVE and ACTIVE.is_file():
            r=v7.read(ACTIVE);r.update(status='BLOCKERS_RECORDED',error=str(exc),error_type=type(exc).__name__);v7.save(ACTIVE,r)
        print('B03V8 BLOCKED',type(exc).__name__,str(exc),'report',str(ACTIVE),flush=True);return 2

if __name__=='__main__':raise SystemExit(main())
