import shutil
import subprocess
from pathlib import Path
import pytest
from tools.python3_to_bend2 import b03v_link_acceptance as link
from tools.python3_to_bend2 import b03v_native_bakeoff as bake


def test_production_source_partition(tmp_path):
    full,caller,worker,specs,expected,raw=link.prepare(tmp_path)
    assert len(specs)==3 and len(expected)==11
    assert 'OK:T[B1;L[I1;I7;I7;]S22:cross-boundary failure]' in expected
    assert expected.count('ERR:ValueError:Unsupported credit hold status: invalid')==2
    assert '0.000000000000000001' in expected[-2] and '1234567.890123456789012345' in expected[-1]
    f=bake.parse(full)[1];a=bake.parse(caller)[1];b=bake.parse(worker)[1]
    for s in specs:
        n=s['symbol'];assert a[n].strip().endswith('import "./b03v_bridge.c"')
        assert b[n].strip()==f[n].strip()
    assert len(worker)<len(caller)<len(full)
    assert 'BAKEOFF ONLY' not in caller+worker
    main=link.scalar_assets(caller,False)['native_scalar_effects.c']; remote=link.scalar_assets(worker,True)['native_scalar_effects.c']
    assert b'static SOValue *so_values' in main and b'static SOValue *so_values' not in remote
    assert b'b03v_shared_scalar' in main and b'b03v_shared_scalar' in remote


@pytest.mark.skipif(not all(shutil.which(x) for x in ('clang','nm','objcopy')),reason='Linux native tools required')
def test_real_elf_coroutine_shared_state_and_fail_closed(tmp_path):
    # C-only ABI witness exercises the exact driver and object isolation.
    # Not a substitute for Bend-generated linked execution.
    cc=shutil.which('clang');driver=Path(link.__file__).with_name('b03v_link_driver.c')
    common='''#include <stddef.h>\n#include <stdlib.h>\n#include <string.h>\n#include <pthread.h>\n'''
    sources={
      'caller':common+'''extern char *b03v_call(unsigned,unsigned,const char **,const size_t *,size_t *);
int private_runtime=31; static pthread_t same; static int shared;
int b03v_shared_scalar(unsigned x){ if(!pthread_equal(same,pthread_self())) abort(); return shared+=x; }
int main(int argc,char **argv){(void)argc;(void)argv;same=pthread_self();const char *a[]={"x"};size_t n[]={1},rlen; for(unsigned i=1;i<=3;i++){char *r=b03v_call(i,1,a,n,&rlen);if(rlen!=1 || *r!='x' || shared!=(int)(i*(i+1)/2) || private_runtime!=31)abort();free(r);}return 0;}''',
      'worker':common+'''extern unsigned b03v_wait(void);extern const char *b03v_arg(unsigned,size_t *);extern void b03v_reply(const char *,size_t);extern int b03v_shared_scalar(unsigned);
int private_runtime=93; int main(int argc,char **argv){(void)argc;(void)argv;unsigned id;while((id=b03v_wait())){size_t n;const char *p=b03v_arg(0,&n);if(private_runtime!=93)abort();b03v_shared_scalar(id);b03v_reply(p,n);}return 0;}'''}
    objs=[]
    for role,src in sources.items():
        c=tmp_path/(role+'.c');c.write_text(src);o=c.with_suffix('.o');subprocess.run([cc,'-O0','-c',str(c),'-o',str(o)],check=True);link.localize(o,role);objs.append(o)
    exe=tmp_path/'linked';subprocess.run([cc,str(driver),*map(str,objs),'-lpthread','-o',str(exe)],check=True)
    subprocess.run([str(exe)],cwd=tmp_path,check=True,timeout=10)
    assert (tmp_path/'bridge-receipt.txt').read_text()=='1 1\n2 1\n3 1\n'
    import os
    p=subprocess.run([str(exe)],cwd=tmp_path,env=dict(os.environ,B03V_LINK_REFUSE_REPLY='1'),capture_output=True,timeout=10)
    assert p.returncode==97 and b'negative-control reply refused' in p.stderr
    p=subprocess.run([cc,str(driver),str(objs[0]),'-lpthread','-o',str(tmp_path/'bad')],capture_output=True)
    assert p.returncode and b'b03v_worker_main' in p.stderr


def test_scale_receipt_binds_previous_objects(tmp_path,monkeypatch):
    import hashlib,json
    monkeypatch.setattr(link,'ROOT',tmp_path)
    root=tmp_path/'runtime/reports/python3_to_bend2_b03v_bakeoff/r';root.mkdir(parents=True)
    receipt={'schema':'py2bend.b03v-native-bakeoff.v1','retained_sha256':'full','source_integrity':'PASS','production_promotion':False,'components':{}}
    sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    for label in ('create_hold','spend_request_credit','settle_worker_settlement_batch'):
        folder=root/('component_cut_'+label)/'input';folder.mkdir(parents=True)
        for n in ('program.bend','program.c','component.o'):(folder/n).write_bytes((label+n).encode())
        status='COMPONENT_OBJECT_BUILT_NOT_LINKED'
        receipt['components']['cut_'+label]={'status':status,'scope':'trap-only','declarations':952,'build':{'status':status,'source_sha256':sha(folder/'program.bend'),'c_sha256':sha(folder/'program.c'),'object':{'sha256':sha(folder/'component.o')},'stages':{'BEND_TO_C':{'max_rss_kib':1000}}}}
    (root/'report.json').write_text(json.dumps(receipt));assert len(link.verify_bakeoff(root,'full'))==3
    with pytest.raises(ValueError,match='source receipt mismatch'):link.verify_bakeoff(root,'wrong')
    (folder/'component.o').write_bytes(b'changed')
    with pytest.raises(ValueError,match='artifact drift'):link.verify_bakeoff(root,'full')


def test_dispatch_matches_only_parameters_and_preserves_routes(tmp_path):
    import re
    _,_,worker,specs,_,_=link.prepare(tmp_path)
    blocks=bake.parse(worker)[1]
    for i,s in enumerate(specs):
        dispatch=blocks[f'Link.dispatch{i}'];choose=blocks[f'Link.choose{i}']
        assert f'Link.choose{i}(String.eq(tag,"{s["id"]}"),tag)' in dispatch
        assert 'match ok:' in choose and s['symbol']+'(' in choose
        assert f'Link.dispatch{i+1}(tag)' in choose
    assert 'Link.stop(String.eq(tag,"0"))' in blocks[f'Link.dispatch{len(specs)}']
    assert 'match ok:' in blocks['Link.stop'] and 'IO.die' in blocks['Link.stop']
    for name,body in blocks.items():
        if name.startswith('Link.'):
            assert all(re.fullmatch(r'\w+',x) for x in re.findall(r'^\s*match (.*):$',body,re.M))


@pytest.mark.skipif(not all(shutil.which(x) for x in ('clang','nm','objcopy')),reason='Linux native tools required')
def test_resume_reuses_exact_objects_and_rejects_drift(tmp_path,monkeypatch):
    import hashlib,json,os
    code,caller,specs='base','caller',[]
    monkeypatch.setattr(link,'ROOT',tmp_path)
    monkeypatch.setattr(link,'assets',lambda _: {'runtime.c':b'baseline'})
    monkeypatch.setattr(link,'scalar_assets',lambda *_: {'runtime.c':b'caller'})
    monkeypatch.setattr(link,'caller_bridge',lambda _: 'bridge')
    root=tmp_path/'runtime/reports/python3_to_bend2_b03v_link/old';root.mkdir(parents=True)
    receipt=dict(schema='py2bend.b03v-linked-experiment.v1',production_promotion=False,toolchain={'bend_sha256':'x','cc_sha256':'y'},retained_sha256='full',scale_evidence={},targets=specs,oracle=['hello'],source_sha256={})
    old=dict(receipt);old['parts']={}
    sha=lambda b:hashlib.sha256(b).hexdigest()
    for role,src,files,artifact,c in [('baseline',code,link.assets(code),'program.bin','#include <stdio.h>\nint main(void){puts("hello");return 0;}'),('caller',caller,{'runtime.c':b'caller','b03v_bridge.c':b'bridge'},'part.o','int b03v_shared_scalar(void){return 0;} int main(void){return 0;}')]:
        d=root/role/'input';d.mkdir(parents=True)
        (d/'program.bend').write_text(src);(d/'program.c').write_text(c)
        for n,b in files.items():(d/n).write_bytes(b)
        subprocess.run([shutil.which('clang'),str(d/'program.c'),*(['-c'] if role=='caller' else []),'-o',str(d/artifact)],check=True)
        if role=='caller':link.localize(d/artifact,role)
        row={'source_sha256':sha(src.encode()),'stages':{'BEND_TO_C':{'status':'PASS'},('CLANG_O0' if role=='baseline' else 'CLANG_OBJECT'):{'status':'PASS'}}}
        if role=='baseline':row.update(status='PROBE_DIFFERENTIAL_PASS',runtime_sha256={n:sha(b) for n,b in files.items()},binary=link.split.elf_record(d/artifact),c_sha256=link.split.digest(d/'program.c'));old['baseline']=row
        else:row.update(companion_sha256={n:sha(b) for n,b in files.items()},object=link.split.elf_record(d/artifact));old['parts']['caller']=row
    (root/'report.json').write_text(json.dumps(old))
    base,part=link.reuse_builds(root,tmp_path/'resumed',receipt,code,caller,specs,['hello'],dict(os.environ))
    assert receipt['resume']['baseline_reexecuted'] and receipt['resume']['caller_object_reused']
    assert part['object']['sha256']==old['parts']['caller']['object']['sha256']
    assert not (tmp_path/'resumed/caller/input/program.c').exists()
    (root/'caller/input/part.o').write_bytes(b'changed')
    with pytest.raises(ValueError,match='resume artifact drift'):link.reuse_builds(root,tmp_path/'bad',receipt,code,caller,specs,['hello'],dict(os.environ))
