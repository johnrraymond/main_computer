import hashlib
import json
import shutil
import subprocess
from pathlib import Path
import pytest
from tools.python3_to_bend2 import b03v8_selective_emission as b
from tools.python3_to_bend2 import b03v7_bend_perf_smoke as v7

# Anchors from the pinned upstream emitter after V7 instrumentation. The
# production patch refuses any count/anchor drift. These tests exercise the
# inserted TypeScript itself, not a Python reimplementation of its algorithm.
FIXTURE='''
function fact(kind: string, k = ""): boolean {
  return FL.facts.has(kind + " " + k);
}
function fact_add(kind: string, k = ""): boolean {
  const key = kind + " " + k;
  if (FL.facts.has(key)) {
    return false;
  }
  FL.facts.add(key);
  return true;
}
function c_units(): Unit[] {
  let was;
  do {
    was = FL.facts.size;
    v7Pass++;
    FL.units.forEach(unit_emit);
    graph();
    v7("PASS_END", {pass: v7Pass, facts_after: FL.facts.size});
  } while (was !== FL.facts.size);
  return [...FL.units.values()];
}
'''

@pytest.mark.parametrize('warmup',[1,2])
def test_selective_preserves_closure_and_anchors(warmup):
    s=b.selective(FIXTURE,warmup)
    assert f'const V8_WARMUP = {warmup};' in s
    assert 'FL.units.forEach(v8Emit)' in s
    assert 'graph();' in s and 'while (was !== FL.facts.size)' in s
    assert 'return v8Has(kind + " " + k);' in s and 'if (v8Has(key))' in s
    assert 'FL.facts.add(key);' in s

@pytest.mark.parametrize('bad',[FIXTURE.replace('FL.units.forEach(unit_emit);','other();'),FIXTURE+'\nFL.facts.has("untracked");',FIXTURE.replace('FL.facts.add(key);','FL.facts.delete(key);')])
def test_refuse_drift(bad):
    with pytest.raises(ValueError):b.selective(bad)

# Deterministic same-pass and graph-closure mutations, add-membership reads,
# positive/negative reads, duplicate reads, dynamically added unit identity.
# Stock and selective converge to identical output while stable units skip.
PRELUDE='''
type Unit = {name:string, emit:()=>void, text:string};
let v7Pass=0, v7Units=0;
const FL={facts:new Set<string>(),units:new Map<string,Unit>()};
const events:any[]=[];
const process={env:{B03V8_TRACE_PATH:"fixture"}};
const fs={appendFileSync:(_:string,row:string)=>events.push({event:"TRACE",...JSON.parse(row)})};
function v7(event:string,data:any){events.push({event,...data});}
function unit_emit(u:Unit){v7Units++;u.emit();}
function unit(name:string,go:()=>string){const u:Unit={name,text:"",emit:()=>{u.text=go()}};FL.units.set(name,u);return u;}
function graph(){if(v7Pass===1)fact_add("own","late");if(v7Pass===2)fact_add("own","later");}
'''
PROGRAM='''
unit("stable",()=>"fixed");
unit("first",()=>String(fact("own","late"))+String(fact("own","later")));
unit("samepass",()=>String(fact("own","inpass")));
unit("adds",()=>{fact_add("own","inpass");return "added"});
unit("dynamic",()=>{if(!FL.units.has("new"))unit("new",()=>String(fact("own","later")));return "dynamic"});
unit("both",()=>{const x=fact("own","both");fact_add("own","both");return String(x)+String(fact("own","both"))});
unit("add-result",()=>String(fact_add("own","addresult")));
const result=c_units();
console.log(JSON.stringify({text:result.map(u=>[u.name,u.text]),facts:[...FL.facts],passes:v7Pass,emissions:v7Units,events}));
'''

def run_ts(tmp_path,name,code):
    node=shutil.which('node');tsc=shutil.which('tsc')
    if not node or not tsc:pytest.skip('Node and TypeScript required for local TS execution')
    f=tmp_path/(name+'.ts');f.write_text(code,encoding='utf8')
    r=subprocess.run([tsc,'--target','ES2020','--module','commonjs','--skipLibCheck',str(f)],capture_output=True,text=True,timeout=30)
    assert r.returncode==0,r.stdout+r.stderr
    r=subprocess.run([node,str(f.with_suffix('.js'))],capture_output=True,text=True,timeout=10)
    assert r.returncode==0,r.stderr
    return json.loads(r.stdout)

@pytest.mark.parametrize('warmup',[1,2])
def test_actual_inserted_typescript(tmp_path,warmup):
    base=run_ts(tmp_path,'stock',PRELUDE+FIXTURE+PROGRAM)
    new=run_ts(tmp_path,'selective',PRELUDE+b.selective(FIXTURE,warmup)+PROGRAM)
    assert base['text']==new['text'] and base['facts']==new['facts'] and base['passes']==new['passes']==3
    assert new['emissions']<base['emissions']
    assert sum(x['skipped'] for x in new['events'] if x['event']=='SELECTIVE_PASS')==base['emissions']-new['emissions']
    trace=[x for x in new['events'] if x['event']=='TRACE'];assert len(trace)==3
    assert any(d['unit']=='samepass' and 'own inpass' in d.get('changed',[]) for p in trace for d in p['decisions'])
    assert any(d['unit']=='stable' and d['decision']=='reuse' for p in trace for d in p['decisions'])
    assert dict(new['text'])['both']=='truetrue' and dict(new['text'])['add-result']=='false'


def test_byte_comparison_diagnostic(tmp_path,capsys):
    a=tmp_path/'a.c';c=tmp_path/'b.c';a.write_bytes(b'hello\nworld\n');c.write_bytes(b'hello\nwOrld\n')
    d=b.compare(a,c);assert not d['byte_identical'] and d['first_difference_byte']==7 and d['expected_line']==2
    assert 'wOrld' in capsys.readouterr().out
    c.write_bytes(a.read_bytes());assert b.compare(a,c)['byte_identical']


def test_profile_metrics():
    stock={'status':'PASS','seconds':80,'profile':[{'event':'PASS_END','units_emitted':9000,'facts_after':22}]}
    e={'status':'PASS','seconds':40,'profile':[{'event':'SELECTIVE_PASS','skipped':5000},{'event':'PASS_END','units_emitted':4000,'facts_after':22,'emit_ms':35000,'ownership_ms':100}]}
    s=b.profile(e,stock);assert s['speedup']==2 and s['skipped']==5000 and s['facts_final']==s['baseline_facts_final']==22 and s['candidate_unit_emissions']==4000


def test_retained_baseline_integrity(tmp_path,monkeypatch):
    reports=tmp_path/'runtime/reports';monkeypatch.setattr(v7,'ROOT',tmp_path);monkeypatch.setattr(v7,'REPORTS',reports)
    run=reports/'python3_to_bend2_b03v6/run';part=run/'full/part056';probe=run/'scheduler/monolithic/input/program.bend';part.mkdir(parents=True);probe.parent.mkdir(parents=True)
    src=part/'program.bend';src.write_text('source');probe.write_text('probe');v7.save(part/'build.json',{'status':'PASS','stages':{'BEND_TO_C':{'seconds':80}}});v7.save(run/'full/manifest.json',{'parts':[{'id':56,'source_sha256':v7.digest(src)}]})
    f=reports/'python3_to_bend2_b03v7/run-1';paths=['fuel-8192/production/program.c','stock_probe/program.c','fuel-8192/probe/program.c'];
    for p in paths:
        q=f/p;q.parent.mkdir(parents=True,exist_ok=True);q.write_text('same')
    (f/'invalid.bend').write_text('import Base\n\ndef bad(x: U32) -> U32:\n  U32.add(x,x)\n\ndef main() -> U32:\n  bad(7)\n')
    sha=v7.digest(f/paths[0]);r={'schema':'py2bend.b03v7.performance.v1','status':'MEASURED_SCOPED_NOT_CERTIFIED','tool_source':{'commit':b.COMMIT},'arms':{'8192':{'status':'PASS','native':{'status':'PASS'},'negative_pass':True,'production':{'c_sha256':sha},'probe':{'c_sha256':sha}}},'stock_probe':{'c_sha256':sha},'selection':{'part':'part056','source_sha256':v7.digest(src)},'input_run':str(run),'probe_source':str(probe),'probe_source_sha256':v7.digest(probe)}
    v7.save(f/'report.json',r);assert b.baseline()[3]==src
    (f/paths[0]).write_text('changed')
    with pytest.raises(ValueError,match='changed baseline'):b.baseline()
