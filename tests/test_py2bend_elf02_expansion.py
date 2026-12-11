import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import mmap

import pytest

from tools.python3_to_bend2 import elf01_accounting as e
from tools.python3_to_bend2 import elf02_expansion as x


def test_c_definition_not_call_or_prototype(tmp_path):
    p=tmp_path/'program.c'
    p.write_text('''#define BAD() { bogus(); }\n/* int fake(void) {return 1;} */\nint f(int n);\nstatic int f(\n int n\n) { const char *s="}"; if(n) {return f(0);} return 2; }\nint g(void) {return f(1);}\n''')
    rows=x.c_definitions(p,{'f','g','fake','bogus'})
    assert set(rows)=={'f','g'} and len(rows['f'])==1
    assert rows['f'][0]['line']==4 and rows['f'][0]['end_line']==6
    assert rows['g'][0]['line']==7


def test_relocation_fingerprints_are_distinct_from_equivalence():
    a=b'\xe8\x11\x22\x33\x44\xc3';b=b'\xe8\xff\xff\xff\xff\xc3'
    r=[(1,4,('a',0,-4))];s=[(1,4,('b',0,-4))]
    an=x.normalized(a,0,r,[1]);bn=x.normalized(b,0,r,[1]);cn=x.normalized(b,0,s,[1])
    assert an==bn and an[0]!=cn[0] and an[1]==cn[1] and an[2]==1
    assert x.normalized(a,0,[(1,999,())],[1]) is None
    assert x.normalized(a,0,[(4,4,())],[4]) is None


@pytest.mark.skipif(not shutil.which('gcc'),reason='Linux C fixture compiler unavailable')
def test_real_object_relocation_and_link_account(tmp_path,monkeypatch):
    folder=tmp_path/'full';folder.mkdir();out=tmp_path/'out';out.mkdir()
    py=tmp_path/'sample.py';py.write_text('def a():\n    return 1\n')
    label='SOF.f'+hashlib.sha256(b'sample:a').hexdigest()[:20];sym=label.replace('.','_')
    bend=tmp_path/'original.bend';bend.write_text(f'def {label}():\n  1\ndef SOG.f1():\n  1\n')
    source=tmp_path/'source.json';e.save(source,{'actual_entry':{'source_sha256':{'sample.py':e.digest(py)}}})
    driver=folder/'driver.c';driver.write_text('int external(int x){return x+1;} int main(void){return 0;}')
    subprocess.run(['gcc','-O0','-c',str(driver),'-o',str(folder/'driver.o')],check=True)
    parts={};objects={folder/'driver.o':e.digest(folder/'driver.o')}
    for i in range(2):
        d=folder/f'part{i:03}';d.mkdir();(d/'program.bend').write_bytes(bend.read_bytes())
        (d/'program.c').write_text(f'extern int external(int); static int {sym}(int n) {{return external(n);}}\nint entry{i}(void) {{return {sym}(2);}}\n')
        obj=d/'part.o';subprocess.run(['gcc','-O0','-c',str(d/'program.c'),'-o',str(obj)],check=True)
        parts[i]=(d,{'owned':[label],'bodies':[label,'SOG.f1'],'imports':[],'asset_sha256':{}});objects[obj]=e.digest(obj)
        o=e.ELF(obj)
        with obj.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as mm:
            rr,bad=x.relocations(o,mm);assert not bad and any(v[2][0]=='external' for values in rr.values() for v in values)
    elf=folder/'linked.bin';cmd=['gcc',*map(str,objects),'-o',str(elf)];subprocess.run(cmd,check=True)
    accept=tmp_path/'acceptance.json';accept.write_text('{}');receipt=tmp_path/'compiler.json';e.save(receipt,{'image_id':'fixture'})
    compiler=Path(shutil.which('gcc'));binary={'stages':{'ELF_LINK':{'command':[str(compiler)]}},'parts':{'0':{'recipe':{'cc':e.digest(compiler)}}}}
    monkeypatch.setenv('PY2BEND_IMAGE_ID','fixture')
    monkeypatch.setattr(e,'accept',lambda *args:({'compiler_receipt':{'path':str(receipt)}},{'bend_source':bend,'source_report':source},binary,{},elf))
    monkeypatch.setattr(e,'inventory',lambda *args:(parts,objects,[]))
    def replay(*args):
        dest=out/'replay';subprocess.run(cmd[:-1]+[str(dest),'-Wl,-Map,'+str(out/'link.map')],check=True)
        assert e.digest(dest)==e.digest(elf)
        return {'status':'IDENTICAL','sha256':e.digest(dest)}
    monkeypatch.setattr(e,'replay_link',replay)
    report=x.account(tmp_path,accept,e.digest(elf),out)
    assert report['text_bytes']==report['text_bytes_reconciled']
    assert report['text_attribution_bytes']['c_and_bend_name_witness']>0
    assert report['symbolic_relocation_groups']['groups']>=1
    assert report['relocation_shape_groups']['groups']>=1
    assert report['partition_declaration_instances']==4
    assert report['identical_bend_body_role_groups_repeated']==2
    assert report['code_compilation_invocations']==0 and report['source_attribution_complete'] is False
    assert report['exclusive_python_root_candidate_bytes']>0
    assert e.digest(elf)==report['sha256']


@pytest.mark.skipif(not all(shutil.which(x) for x in ('gcc','objcopy','nm')),reason='Linux tools unavailable')
def test_size_probe_preserves_original_and_repeats_baseline(tmp_path,monkeypatch):
    folder=tmp_path/'full';folder.mkdir();d=folder/'part001';d.mkdir();out=tmp_path/'out';out.mkdir()
    c=d/'program.c';c.write_text('static int f(int n){return n*n+2*n;} int main(void){return f(2);}\n')
    bend=d/'program.bend';bend.write_text('def main():\n  0\n')
    obj=d/'part.o';cc=Path(shutil.which('gcc'));oc=Path(shutil.which('objcopy'))
    subprocess.run([str(cc),'-std=c11','-O0','-fno-lto','-c','program.c','-o','part.o'],cwd=d,check=True)
    subprocess.run([str(oc),'--redefine-sym','main=b03v6_part1',str(obj)],check=True)
    before=e.digest(obj);elf=folder/'linked.bin';elf.write_bytes(b'accepted fixture');sha=e.digest(elf)
    p={'id':1,'asset_sha256':{},'source_sha256':e.digest(bend)};row={'recipe':{'flags':['-std=c11','-O0','-fno-lto','-c'],'cc':e.digest(cc),'localizer':e.digest(oc),'source_sha256':p['source_sha256'],'asset_sha256':{}},'c_sha256':e.digest(c),'object':{'sha256':before,'bytes':obj.stat().st_size}}
    receipt=tmp_path/'compiler.json';e.save(receipt,{'image_id':'fixture'})
    monkeypatch.setenv('PY2BEND_IMAGE_ID','fixture')
    monkeypatch.setattr(e,'accept',lambda *args:({'compiler_receipt':{'path':str(receipt)}},{},{'stages':{'ELF_LINK':{'command':[str(cc)]}},'parts':{'1':row}},{'parts':[p]},elf))
    r=x.probe(tmp_path,tmp_path/'acceptance.json',sha,out,[1],['-O0','-Os'],30,retain=True)
    assert r['status']=='ELF02_PROBES_MEASURED'
    assert r['partitions'][0]['variants'][0]['o0_byte_identical'] is True
    assert r['partitions'][0]['variants'][1]['status']=='SIZE_MEASURED_NOT_QUALIFIED'
    assert r['partitions'][0]['variants'][1]['text_delta_bytes']<0
    assert e.digest(obj)==before and e.digest(elf)==sha
    assert e.digest(out/'part001-O0.o')==before
    assert e.digest(out/'part001-Os.o')==r['partitions'][0]['variants'][1]['sha256']


@pytest.mark.skipif(not shutil.which('clang'),reason='clang unavailable')
def test_preprocess_real_conditional_braces_and_generated_names(tmp_path):
    from tools.python3_to_bend2 import elf02a_provenance as a
    # Raw brace counting sees BOTH alternative opening braces, precisely the
    # condition the original lexical approach cannot handle.
    h=tmp_path/'effects.h';h.write_text('static int effect(int n) { return n+1; }\n')
    p=tmp_path/'program.c';p.write_text('''#include "effects.h"
#define FID(X) WL_FID_##X
#if 1
int FID(SOG_genloop1_c19)(int n) {
#else
int discarded(int n) {
#endif
  return effect(n);
}
''')
    names={'WL_FID_SOG_genloop1_c19','discarded','effect'}
    with pytest.raises(ValueError,match='Unbalanced'):
        x.c_definitions(p,names)
    cc=shutil.which('clang');obj=tmp_path/'fixture.o'
    subprocess.run([cc,'-std=c11','-O0','-fno-lto','-c','program.c','-o',str(obj)],cwd=tmp_path,check=True)
    r,meta=a.preprocessed_definitions(cc,tmp_path,names,{'effects.h':e.digest(h)},x.c_definitions)
    assert set(r)=={'WL_FID_SOG_genloop1_c19','effect'}
    assert r['WL_FID_SOG_genloop1_c19'][0]['file']=='program.c'
    assert r['WL_FID_SOG_genloop1_c19'][0]['line']==4
    assert r['WL_FID_SOG_genloop1_c19'][0]['end_line']==9
    assert r['effect'][0]['file']=='effects.h' and r['effect'][0]['line']==1
    assert names.intersection(s['name'] for s in e.ELF(obj).symbols)==set(r)
    assert meta['unmapped_definitions']==0


def test_wlfid_exact_witness_collision_and_generator():
    decls={n:{} for n in ('SOG.genloop1','D.eq','SOG.f3','SOG.f3_c1')}
    index=x.bend_index(decls)
    assert x.bend_witness('WL_FID_SOG_genloop1_c19',decls,index)=='SOG.genloop1'
    assert x.bend_witness('WL_FID_D_eq',decls,index)=='D.eq'
    assert x.bend_witness('WL_FID_SOG_f3_c1',decls,index)==''
    assert x.bend_witness('WL_FID_SOG_f99_c1',decls,index)==''


def test_partition_retention_replays_planner_and_detects_drift(tmp_path):
    from tools.python3_to_bend2 import elf02a_provenance as a
    from tools.python3_to_bend2 import b03v6_partition as planner
    one='SOF.f'+'1'*20;two='SOF.f'+'2'*20
    source=tmp_path/'original.bend';source.write_text(f'''def {one}(+v: String) -> IO(String):
  SOG.genloop1(v)
def {two}(+v: String) -> IO(String):
  SOG.genloop1(v)
def SOG.genloop1(+v: String) -> IO(String):
  IO.pure(String,v)
def SOG.f99(+v: String) -> IO(String):
  IO.pure(String,v)
def main() -> IO(Unit):
  IO.pure(Unit,Unit{{}})
''')
    _,_,_,parts=planner.plan(source.read_text(),forced={one:1,two:2})
    data={p['id']:(tmp_path,p) for p in parts}
    r=a.retention(source,data,tmp_path)
    assert r['status']=='EXACT_MANIFEST_CLOSURE_REPLAY'
    assert r['additional_body_instances']==1 and r['original_unreachable_preserved']==1
    assert 'unreachable_preservation' in (tmp_path/'partition_retention.tsv').read_text()
    assert 'owned_root' in (tmp_path/'partition_retention.tsv').read_text()
    data[1][1]['bodies'].remove('SOG.genloop1')
    assert a.retention(source,data,tmp_path)['status']=='CLOSURE_MISMATCH'
