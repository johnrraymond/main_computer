from pathlib import Path
import shutil
import subprocess
from collections import Counter
import io
import json
import pytest
from tools.python3_to_bend2 import elf07_specialization as e
from tools.python3_to_bend2 import elf06_consolidation as prev


def test_lexical_definitions_and_references():
    code=b'''static int WL_FID_SOG_f1_c2(int x);
    const char *s="WL_FID_fake(int x) { }";
    static int WL_FID_SOG_f1_c2(int x) { /* } */ if(x) { return '\x7b'; } return 2; }
    static int (*table[])(int)={WL_FID_SOG_f1_c2};
    int other(int x) {return WL_FID_SOG_f1_c2(x);}
    '''
    rows=list(e.functions(code));defs=[r for r in rows if r[0]=='definition'];assert len(defs)==1
    assert defs[0][1]==b'WL_FID_SOG_f1_c2';assert defs[0][4][0]==b'static int';assert defs[0][4][2].endswith(b'return 2; }')
    assert Counter(r[0] for r in rows)=={'definition':1,'declaration_or_call':2,'reference':1}


def norm(s):return e.normalize(b'static int',b'(int x)',s)


def test_integer_and_target_masking():
    a=norm(b'{return SOG_f123(x+3U);}')
    b=norm(b'{return SOG_f456(x+8U);}')
    assert a[0]!=b[0] and a[1]!=b[1] and a[2]==b[2]
    assert a[3]==(b'SOG_f123',b'3U') and a[4]==('target','int')
    assert norm(b'{return SOG_f123(x+8U);}') [1]==a[1]
    assert norm(b'{return SOG_f123(x+8);}') [2]!=a[2]
    assert norm(b'{return SOG_f123(x+0x8U);}') [2]!=a[2]


def test_operators_strings_and_non_generated_dependencies_preserved():
    assert norm(b'{return foo(x+1);}') [2]!=norm(b'{return bar(x+1);}') [2]
    assert norm(b'{return x+1;}')[2]!=norm(b'{return x-1;}')[2]
    assert norm(b'{return f("1");}')[2]!=norm(b'{return f("2");}')[2]
    assert norm(b'{return 1.25;}')[2]!=norm(b'{return 1.26;}')[2]
    assert norm(b'{return x + +1;}')[2]!=norm(b'{return x++ +1;}')[2]


def test_family_statistics_do_not_double_count():
    g=e.Groups();g.add(norm(b'{return SOG_f123(x+3U);}'),0,'a',100,0);g.add(norm(b'{return SOG_f456(x+8U);}'),1,'b',120,20);g.add(norm(b'{return SOG_f456(x+8U);}'),1,'c',None,40)
    r=g.summarize();p=r['integer_and_target_masked_tokens'];assert p['native_bytes_in_varying_groups']==220 and p['definitions_in_varying_groups']==3 and p['matched_ranges_in_varying_groups']==2
    x=p['largest_varying_groups'][0];assert (x['varying_integer_slots'],x['varying_target_slots'],x['partitions'])==(1,1,2)
    assert r['exact_tokens']['native_bytes_in_repeated_groups']==120


def test_alias_and_duplicate_refusal():
    rows=[{'names':['WL_FID_a','alias'],'bytes':12},{'names':['WL_FID_b'],'bytes':15},{'names':['WL_FID_b'],'bytes':16}]
    assert e.native_lookup(rows)==({}, {'WL_FID_a','WL_FID_b'})
    g=e.Groups();r=e.inspect(b'int WL_FID_a(int x){return x;} int WL_FID_a(int x){return x;}',0,[],g,None,{'tables':[]})
    assert r['coverage']['duplicate_source_definitions']==1 and r['coverage']['definitions']==1


def test_preprocessed_real_object_and_dispatch_table(tmp_path):
    cc=shutil.which('clang')
    if not cc:pytest.skip('clang not available')
    src=tmp_path/'program.c';src.write_text('''
#define FN(i) WL_FID_SOG_f##i##_c2
#if 0
{{ broken
#endif
static __attribute__((noinline)) int FN(1)(int x) {return x + 17;}
static __attribute__((noinline)) int FN(2)(int x) {return x + 19;}
static int (*volatile table[])(int)={FN(1),FN(2)};
int work_loop(int n, int x){return table[n](x);}
int main(int argc,char **argv){return work_loop(argc&1,1)==20?0:1;}
''')
    obj=tmp_path/'part.o';pp=tmp_path/'program.i';base=[cc,'-std=c11','-Oz','-fno-lto']
    subprocess.run([*base,'-c',str(src),'-o',str(obj)],check=True)
    subprocess.run([*base,'-E','-P',str(src),'-o',str(pp)],check=True)
    exe=tmp_path/'run';subprocess.run([cc,str(obj),'-o',str(exe)],check=True);subprocess.run([str(exe)],check=True)
    rows,_=prev.scan(obj,0);tables=e.table_witness(obj);assert tables['explicit_absolute_data_refs']==2
    assert tables['distinct_named_targets']==2 and tables['tables'][0]['symbol']=='table'
    stream=io.StringIO();groups=e.Groups();r=e.inspect(pp.read_bytes(),0,rows,groups,stream,tables)
    assert r['coverage']['matched_native_ranges']==2 and r['coverage']['unmatched_native_ranges']==0
    assert r['dispatch_symbol_witnesses'] and r['runtime_witnesses']
    assert len(stream.getvalue().splitlines())==2
    assert groups.summarize()['integer_and_target_masked_tokens']['varying_groups']==1


def test_no_unbalanced_body_silently_accepted():
    with pytest.raises(ValueError,match='Unterminated'):list(e.functions(b'int WL_FID_a(int x){ if(x){ return x;}'))


def test_compiler_source_missing_and_verified(tmp_path):
    assert e.compiler_witness(tmp_path)['status']=='STAGED_SOURCE_UNAVAILABLE'
    cache=tmp_path/'runtime/reports/python3_to_bend2_b03v7/tool-source';(cache/'bend2').mkdir(parents=True)
    f=cache/'bend2/comp.ts';f.write_text('function unit_emit() { /* WL_FID */ }')
    (cache/'receipt.json').write_text(json.dumps({'tag':'v2.0.40','files':{'bend2/comp.ts':e.q.digest(f)}}))
    assert e.compiler_witness(tmp_path)['files'][0]['lexical_hits']==1
    f.write_text('changed')
    with pytest.raises(ValueError,match='identity mismatch'):e.compiler_witness(tmp_path)
