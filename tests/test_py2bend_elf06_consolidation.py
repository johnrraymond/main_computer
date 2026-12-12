import shutil
import subprocess
from pathlib import Path
import pytest
from tools.python3_to_bend2 import elf06_consolidation as e

CC=shutil.which('clang')
pytestmark=pytest.mark.skipif(not CC,reason='native clang fixture')

def assemble(tmp_path,body,name='test'):
    s=tmp_path/(name+'.s');p=tmp_path/(name+'.o');s.write_text(body)
    subprocess.run([CC,'-c',str(s),'-o',str(p)],check=True);return p

ASM='''
.text
.type f,@function
f: call ext_a; ret
.size f,.-f
.type g,@function
g: call ext_b; ret
.size g,.-g
.type h,@function
h: call ext_a; ret
.size h,.-h
.type i,@function
i: mov $1,%eax; ret
.size i,.-i
.type j,@function
j: mov $2,%eax; ret
.size j,.-j
.section .data.rel.ro,"aw"
.quad f
.quad g
'''

def test_targets_and_shape(tmp_path):
    p=assemble(tmp_path,ASM);rows,stats=e.scan(p,0);r={x['names'][0]:x for x in rows}
    assert stats['function_ranges']==stats['normalized_ranges']==5
    assert r['f']['shape']==r['g']['shape']==r['h']['shape']
    assert r['f']['named']!=r['g']['named'] and r['f']['named']==r['h']['named']
    assert r['i']['shape']!=r['j']['shape']
    assert r['f']['data_address_refs']==r['g']['data_address_refs']==1
    assert r['h']['data_address_refs']==0
    assert e.summarize(rows,'shape')['additional_pattern_bytes']==12
    assert e.summarize(rows,'named')['additional_pattern_bytes']==6
    assert e.summarize(rows,'shape')['groups_with_address_or_visibility_flags_bytes']==12

def test_local_target_identity(tmp_path):
    asm='''
.section .text.f,"ax"
.type f,@function
f: call g; ret
.size f,.-f
.section .text.g,"ax"
.type g,@function
g: ret
.size g,.-g
'''
    p=assemble(tmp_path,asm);a,_=e.scan(p,0);b,_=e.scan(p,1)
    a={r['names'][0]:r for r in a};b={r['names'][0]:r for r in b}
    assert a['f']['named']==b['f']['named']
    assert a['f']['object_target']!=b['f']['object_target']
    assert a['g']['direct_branch_like_refs']==1

def test_alias_overlap(tmp_path):
    p=assemble(tmp_path,'''
.text
.type f,@function
.type alias,@function
f: alias: nop; ret
.size f,.-f
.size alias,.-alias
.type g,@function
g: nop
.type h,@function
h: ret
.size h,.-h
.size g,.-g
''')
    rows,stats=e.scan(p,0);assert len(rows)==1 and rows[0]['names']==['alias','f']
    assert stats['overlap_ranges_excluded']==2

def test_unsupported_reloc(tmp_path,monkeypatch):
    p=assemble(tmp_path,ASM);monkeypatch.setattr(e,'WIDTH',{})
    rows,stats=e.scan(p,0);assert stats['normalized_ranges']==1  # Unknown preceding field may cross the next range.
    assert all('shape' not in r for r in rows if r['names'][0] in ('f','g','h'))

def test_invalid_object(tmp_path):
    p=tmp_path/'bad.o';p.write_bytes(b'invalid')
    with pytest.raises(ValueError,match='Expected ELF64'):e.scan(p,0)

def test_icf_address_identity(tmp_path):
    if not shutil.which('ld.lld'):pytest.skip('lld unavailable')
    result=e.fixture(Path(CC),tmp_path/'fixture')['lld']['arms']
    assert result['none']['status']==result['safe']['status']=='PASS'
    assert result['safe']['text_bytes']<result['none']['text_bytes']
    assert result['all']['status']=='IDENTITY_OR_VALUE_REGRESSION'
    assert 'distinct=0' in result['all']['stdout']

def test_cross_partition_group(tmp_path):
    p=assemble(tmp_path,ASM);a,_=e.scan(p,0);b,_=e.scan(p,1)
    r=e.summarize(a+b,'named');assert r['cross_partition_group_bytes']>0
    assert r['groups_without_observed_flags_bytes']>0

def test_addrsig_localization_detected(tmp_path):
    s=tmp_path/'fixture.c';s.write_text(e.FIXTURE);obj=tmp_path/'fixture.o'
    subprocess.run([CC,'-Oz','-ffunction-sections','-fdata-sections','-c',str(s),'-o',str(obj)],check=True)
    before=e.addrsig_report(obj)
    assert before['status']=='STRUCTURALLY_VALID_NOT_PROVEN_COMPLETE'
    assert before['entries']>0
    # Corrupt the metadata section's symtab link deterministically.
    import struct
    with e.Object(obj) as x:
        i=next(s['index'] for s in x.sections if s['name']=='.llvm_addrsig')
        shoff=x.unpack('<Q',40)[0]
    data=bytearray(obj.read_bytes());struct.pack_into('<I',data,shoff+i*64+40,0);obj.write_bytes(data)
    assert e.addrsig_report(obj)['status']=='INVALID_SYMBOL_TABLE_LINK'
