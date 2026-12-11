import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from tools.python3_to_bend2 import elf01_accounting as e


def test_interval_conservation_and_aliases():
    rows=list(e.sweep(0,10,[(1,5,'a'),(3,7,'b'),(7,9,'b')]))
    assert rows==[(0,1,()),(1,3,('a',)),(3,5,('a','b')),(5,7,('b',)),(7,9,('b',)),(9,10,())]
    assert sum(b-a for a,b,_ in rows)==10
    with pytest.raises(ValueError):list(e.sweep(0,10,[(0,11,'bad')]))


def test_source_label_and_shared_helpers(tmp_path):
    p=tmp_path/'sample.py';p.write_text('def a():\n    return 1\n\ndef b():\n    return 2\n')
    matches,gaps=e.python_roots(tmp_path,{'sample.py':e.digest(p)})
    assert not gaps
    label=lambda n:'SOF.f'+hashlib.sha256(('sample:'+n).encode()).hexdigest()[:20]
    a,b=label('a'),label('b')
    bend=tmp_path/'program.bend';bend.write_text(f'def SOG.f1():\n  1\ndef {a}():\n  SOG.f1()\ndef {b}():\n  SOG.f1()\ndef main():\n  "{a}"\n')
    ds=e.declarations(bend);owners=e.helper_owners(ds,[a,b])
    assert owners['SOG.f1']=={a,b}
    assert ds['main']['references']==set()
    assert matches[a][0]['line']==1 and matches[b][0]['line']==4
    assert e.symbol_label('native_'+a.replace('.','_'),ds)==a
    assert e.symbol_label('xSOF_f'+a[-20:],ds)==''
    p.write_text('changed')
    assert e.python_roots(tmp_path,{'sample.py':matches[a][0]['source_sha256']})==({},['sample.py'])


@pytest.mark.skipif(not shutil.which('gcc'),reason='Linux C fixture compiler unavailable')
def test_exact_elf_map_object_symbols_and_source_witness(tmp_path):
    out=tmp_path/'out';out.mkdir();folder=tmp_path/'full';folder.mkdir()
    py=tmp_path/'sample.py';py.write_text('def a():\n    return 1\n')
    label='SOF.f'+hashlib.sha256(b'sample:a').hexdigest()[:20];sym=label.replace('.','_')
    d=folder/'part000';d.mkdir();(d/'program.c').write_text(f'int {sym}(void) {{return 1;}}\nint big_bss[9000];\n')
    (d/'program.bend').write_text(f'def {label}():\n  1\ndef main():\n  0\n')
    driver=folder/'driver.c';driver.write_text(f'extern int {sym}(void); int main(void) {{return {sym}();}}\n')
    for c,o in [(d/'program.c',d/'part.o'),(driver,folder/'driver.o')]:subprocess.run(['gcc','-O0','-c',str(c),'-o',str(o)],check=True)
    elfpath=folder/'linked.bin';cmd=['gcc',str(d/'part.o'),str(folder/'driver.o'),'-o',str(elfpath)]
    subprocess.run(cmd,check=True); replay=out/'replay.bin';mp=out/'link.map'
    subprocess.run(cmd[:-1]+[str(replay),'-Wl,-Map,'+str(mp)],check=True)
    assert e.digest(elfpath)==e.digest(replay)
    elf=e.ELF(elfpath);assert sum(b-a for a,b,_,_ in e.file_ranges(elf))==elf.size
    assert sum(s['size'] for s in elf.sections if s['type']==8)>=36000
    rows=e.parse_map(mp,elf,folder,{d/'part.o':'part000',folder/'driver.o':'driver'})
    counts,index=e.map_ledger(elf,rows,out);assert counts['part000']>0 and counts['driver']>0
    native=next(s for s in elf.symbols if s['name']==sym);assert e.one_segment(index,native)==('part000','.text')
    roots,_=e.python_roots(tmp_path,{'sample.py':e.digest(py)})
    result=e.source_and_symbols(tmp_path,out,elf,{0:(d,{'owned':[label],'bodies':[label,'main'],'imports':[]})},e.declarations(d/'program.bend'),roots,rows,index)
    assert result['exclusive_source_root_candidate_bytes']==native['size']
    assert sum(result['allocated_symbol_range_bytes'].values())==sum(s['size'] for s in elf.sections if s['flags']&2 and s['type']!=8)
    with (out/'native_symbols.tsv').open() as f:
        row=next(r for r in csv.DictReader(f,delimiter='\t') if r['symbol']==sym)
    assert row['verified_object_partition']=='part000' and row['c_identifier_first_line']=='1' and row['bend_line']=='1'
    assert json.loads(row['python_source_candidates'])[0]['file']=='sample.py'
    # No map, no invented attribution.
    _,empty=e.map_ledger(elf,{},out)
    result=e.source_and_symbols(tmp_path,out,elf,{0:(d,{'owned':[label],'bodies':[label,'main'],'imports':[]})},e.declarations(d/'program.bend'),roots,{},empty)
    assert result['verified_object_symbols']==0 and result['exclusive_source_root_candidate_bytes']==0


def test_hash_refusal(tmp_path):
    p=tmp_path/'x';p.write_bytes(b'original');h=e.digest(p);assert e.verify(p,h,8)==p
    p.write_bytes(b'modified')
    with pytest.raises(ValueError,match='missing or changed'):e.verify(p,h)
    with pytest.raises(ValueError,match='outside repository'):e.resolve(tmp_path,'../x')


def test_acceptance_binds_exact_binary_and_refuses_diagnostic(tmp_path):
    def write(name,data):
        p=tmp_path/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data if isinstance(data,bytes) else json.dumps(data).encode());return p
    def rec(p):return {'path':p.relative_to(tmp_path).as_posix(),'size':p.stat().st_size,'sha256':e.digest(p)}
    elf=write('runtime/reports/build/full/linked.bin',b'fixture elf');sha=e.digest(elf)
    bend=write('runtime/reports/source/program.bend',b'fixture bend')
    manifest=write('runtime/reports/build/full/manifest.json',{'schema':'py2bend.b03v6-partitions.v2','source_sha256':e.digest(bend),'parts':[{'id':0}]})
    full=write('runtime/reports/build/report.json',{'stages':{'FULL_BINARY':{'status':'COMPLETE_ELF_BUILT_NOT_CERTIFIED','linked':{'sha256':sha,'bytes':elf.stat().st_size,'file':elf.relative_to(tmp_path).as_posix()},'parts':{'0':{}}},'FULL_CLOSURE':{'manifest_sha256':e.digest(manifest)}}})
    law=write('runtime/reports/law/report.json',{});docker=write('runtime/reports/docker/report.json',{})
    gates={n:{'status':'PASS'} for n in ('NATIVE_PAIR_OPAQUE_HTTP','SLH_CONCURRENT_HTTP','SLH_CROSS_HUB_MSK','SLH_FDB_RESTART_PERSISTENCE','SLH_HUB_RESTART_PERSISTENCE','SLH_NATIVE_START','SLH_REAL_FDB','SLH_WORKER_SESSION')}
    a={'schema':'mc.native-managed.local-candidate-acceptance.v1','status':'LOCAL_CANDIDATE_REQUESTED_GATES_PASS','lane':'combined','gates':{'combined':{'status':'PASS','guest':{'gates':gates,'executable_sha256':{'slh':sha}}}},'assets':{'slh-linux-x86_64':[elf.stat().st_size,sha]},'artifact_provenance':{'slh_sha256':sha,'full_build_report_sha256':e.digest(full)},'full_build_evidence':{'full_report':rec(full),'partition_manifest':rec(manifest),'bend_source':rec(bend)},'candidate_build':rec(law),'compiler_receipt':rec(docker)}
    path=write('runtime/reports/acceptance/report.json',a)
    assert e.accept(tmp_path,path,sha)[-1]==elf
    with pytest.raises(ValueError):e.accept(tmp_path,path,'0'*64)
    a['diagnostic_profile']='extended';write(path.relative_to(tmp_path),a)
    with pytest.raises(ValueError,match='Normal combined'):e.accept(tmp_path,path,sha)
