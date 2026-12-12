import shutil
import subprocess
import pytest
from tools.python3_to_bend2 import elf05_metadata as m
from tools.python3_to_bend2 import elf04_accounting as q


def test_relr_decoding_and_invalid_streams():
    assert list(m.relr_addresses([0x1000,1|(1<<1)|(1<<63),3,0x3000]))==[0x1000,0x1008,0x11f8,0x1200,0x3000]
    with pytest.raises(ValueError):list(m.relr_addresses([3]))
    with pytest.raises(ValueError):list(m.relr_addresses([0x1000,0x1000]))


@pytest.fixture
def cc():
    x=shutil.which('clang')
    if not x or not shutil.which('strip'):pytest.skip('Linux clang and strip required')
    return x


def test_real_packed_relink_and_execution(cc,tmp_path):
    src=tmp_path/'fixture.c';src.write_text('static int value=7; static int *volatile pointers[8192]={'+','.join(['&value']*8192)+'}; int main(void){return *pointers[8191]!=7;}')
    obj=tmp_path/'part.o';subprocess.run([cc,'-Oz','-fPIE','-c',str(src),'-o',str(obj)],check=True);orig=q.digest(obj)
    results={}
    for name,flags in [('plain',[]),('packed',['-Wl,-z,pack-relative-relocs'])]:
        elf=tmp_path/name;subprocess.run([cc,'-pie',str(obj),*flags,'-o',str(elf)],check=True)
        stripped=tmp_path/(name+'-strip');r=q.probe(elf,stripped,'strip_all',shutil.which('strip'));assert r['load_image_identical'];subprocess.run([str(stripped)],check=True);results[name]=m.measure(stripped)
    a,b=results.values();m.check_packed(a,b);assert b['relocations']['relative_relr']>=8192 and b['bytes']<a['bytes'];assert q.digest(obj)==orig
    altered={**b,'relocations':{**b['relocations'],'relative_total':1}}
    with pytest.raises(ValueError,match='inventory'):m.check_packed(a,altered)
    altered={**b,'security':{**b['security'],'pie':False}}
    with pytest.raises(ValueError,match='security'):m.check_packed(a,altered)


def test_object_unwind_section_measurement(cc,tmp_path):
    src=tmp_path/'f.c';src.write_text('extern int f(int); int main(void){return f(7);}')
    variants={}
    for name,flags in [('baseline',[]),*m.UNWIND_ARMS.items()]:
        p=tmp_path/(name+'.o');subprocess.run([cc,'-Oz',*flags,'-c',str(src),'-o',str(p)],check=True);variants[name]=m.object_sections(p)
    assert variants['baseline']['eh_frame_bytes']>0 and variants['baseline']['eh_frame_relocation_bytes']>0
    assert variants['no_tables_frame_pointer']['eh_frame_bytes']==0


def test_real_stack_diagnostics(cc,tmp_path):
    r=m.diagnostic_fixture(cc,tmp_path/'fixture');assert r['reference']['status']=='PASS';assert r['sync_tables']['status']=='PASS';assert r['no_tables_frame_pointer']['status']=='DIAGNOSTIC_REGRESSION';assert r['no_header']['status']=='DIAGNOSTIC_REGRESSION';assert r['no_header']['metadata']['eh_frame_bytes']>0 and r['no_header']['metadata']['eh_frame_hdr_bytes']==0


def test_hash_verified_source_inventory(tmp_path):
    part=tmp_path/'part019';part.mkdir();p=part/'program.c';p.write_text('void f(void){pthread_cancel(t);}\n/* backtrace */\n');spec={'partition':19,'inputs':{'program.c':q.digest(p)}}
    r=m.source_inventory(tmp_path,[spec,spec]);assert r['distinct_source_files']==1 and r['lexical_occurrences']=={'pthread_cancel':1,'backtrace':1}
    p.write_text('changed')
    with pytest.raises(ValueError,match='identity'):m.source_inventory(tmp_path,[spec])
