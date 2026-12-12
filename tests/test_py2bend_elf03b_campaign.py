import os
from pathlib import Path
import shutil
import subprocess
import pytest
from tools.python3_to_bend2 import elf01_accounting as e
from tools.python3_to_bend2 import elf03b_campaign as q

needs_tools=pytest.mark.skipif(not all(shutil.which(k) for k in ('clang','objcopy','nm')),reason='native toolchain required')

@needs_tools
def test_actual_compile_and_checkpoint_tamper(tmp_path):
    cc=Path(shutil.which('clang'));localizer=Path(shutil.which('objcopy'));nm=shutil.which('nm')
    source=tmp_path/'source';source.mkdir();out=tmp_path/'out';out.mkdir()
    (source/'program.c').write_text('int helper(int x){return x+1;} int main(void){return helper(6);}')
    (source/'program.bend').write_text('def main(): 7\n')
    subprocess.run([str(cc),'-std=c11','-O0','-fno-lto','-c','program.c','-o','part.o'],cwd=source,check=True)
    subprocess.run([str(localizer),'--redefine-sym','main=b03v6_part1','--localize-symbol','helper',str(source/'part.o')],check=True)
    original=e.digest(source/'part.o')
    spec=dict(partition=1,level='Oz',baseline_sha256='a'*64,baseline_object_sha256=original,baseline_object_bytes=(source/'part.o').stat().st_size,inputs={n:e.digest(source/n) for n in ('program.c','program.bend')},compiler_sha256=e.digest(cc),localizer_sha256=e.digest(localizer),image_id='fixture',flags=['-std=c11','-Oz','-fno-lto','-c'])
    r,obj=q.compile_part(out/'part001',source,spec,cc,localizer,nm,30)
    assert r['exports']==['b03v6_part1'] and q.exports(nm,obj)==r['exports']
    assert q.validate_checkpoint(obj.parent,spec)[0]==r and e.digest(source/'part.o')==original
    with pytest.raises(ValueError,match='identity'):q.validate_checkpoint(obj.parent,{**spec,'level':'O2'})
    obj.write_bytes(b'changed')
    with pytest.raises(ValueError,match='changed'):q.validate_checkpoint(obj.parent,spec)

@needs_tools
def test_full_link_replaces_every_partition_and_preserves_driver(tmp_path):
    folder=tmp_path/'full';folder.mkdir();cc=tmp_path/'clang-19';cc.symlink_to(shutil.which('clang'))
    driver=folder/'driver.o';main=folder/'driver.c';main.write_text('int f0(void);int f1(void);int main(void){return f0()+f1()!=3;}')
    subprocess.run([str(cc),'-c',str(main),'-o',str(driver)],check=True)
    expected={driver:e.digest(driver)};replacements={}
    for i in range(2):
        d=folder/f'part{i:03}';d.mkdir();src=d/'program.c';src.write_text(f'int f{i}(void){{return {i+1};}}')
        orig=d/'part.o';new=tmp_path/f'optimized{i}.o'
        subprocess.run([str(cc),'-O0','-c',str(src),'-o',str(orig)],check=True)
        subprocess.run([str(cc),'-Oz','-c',str(src),'-o',str(new)],check=True)
        expected[orig]=e.digest(orig);replacements[orig]=new
    base=folder/'linked.bin';cmd=[str(cc),'-fno-lto',*map(str,expected),'-lm','-o',str(base)];subprocess.run(cmd,check=True);old=e.digest(base)
    binary={'stages':{'ELF_LINK':{'command':cmd}}};dest=tmp_path/'derivative'
    new=q.link_command(folder,binary,expected,replacements,dest);assert str(driver) in new and not any(str(p) in new for p in replacements)
    subprocess.run(new,check=True);subprocess.run([str(dest)],check=True);assert e.digest(base)==old
    with pytest.raises(ValueError,match='Every partition'):q.link_command(folder,binary,expected,{next(iter(replacements)):next(iter(replacements.values()))},tmp_path/'bad')
    with pytest.raises(ValueError,match='destination'):q.link_command(folder,binary,expected,replacements,base)


@pytest.mark.skipif(os.name!='posix',reason='compiler build runs in Linux guest')
def test_resumption_skips_completed_checkpoints(tmp_path,monkeypatch):
    baseline=tmp_path/'linked.bin';baseline.write_bytes(b'baseline');specs=[dict(partition=i) for i in range(61)];out=tmp_path/'Oz'
    monkeypatch.setattr(q,'context',lambda *args: ({'stages':{'ELF_LINK':{'command':['clang-19']}}},baseline,{},'test-image',specs))
    monkeypatch.setenv('PY2BEND_IMAGE_ID','test-image');monkeypatch.setattr(q.shutil,'which',lambda x:x)
    calls=[]
    def compile(folder,source,spec,*args):
        folder.mkdir();calls.append(spec['partition']);return dict(object_bytes=1,sha256='a'*64),folder/'part.o'
    monkeypatch.setattr(q,'compile_part',compile);monkeypatch.setattr(q,'validate_checkpoint',lambda folder,spec:(dict(object_bytes=1,sha256='a'*64),folder/'part.o'))
    assert q.build(tmp_path,tmp_path/'acceptance','b'*64,'Oz',out,30,2)==0
    assert calls==[19,0]
    assert q.build(tmp_path,tmp_path/'acceptance','b'*64,'Oz',out,30,1)==0
    assert calls==[19,0,1] and e.read(out/'progress.json')['completed']==3


def sample(level,t):
    return dict(level=level,status='PASS',image='same',peer_input_identity={'peer':'same'},assets={'seh-linux-x86_64':[100,'same']},sha256=level,bytes={'baseline':500,'O2':100,'Oz':75}[level],wall_seconds=t*10,gates={'combined':{'guest':{'gates':{k:dict(status='PASS',seconds=t) for k in q.GATES}}}})


def test_comparison_requires_all_rounds_same_inputs_and_hashes():
    data=[sample(l,t) for l,t in [('baseline',2),('O2',1),('Oz',3),('Oz',4),('O2',2),('baseline',3)]]
    r=q.summarize(data,2);assert r['status']=='ELF03B_COMPARISON_REQUESTED_GATES_PASS' and r['variants']['Oz']['size_delta_bytes']==-425 and r['variants']['O2']['gate_total_ratio']==0.6
    assert q.summarize(data[:-1],2)['status']=='FAIL_OR_INCOMPLETE'
    data[-1]['image']='changed';assert q.summarize(data,2)['status']=='COMPARISON_INPUT_DRIFT'
    data[-1]['image']='same';data[-1]['status']='FAIL';assert q.summarize(data,2)['status']=='FAIL_OR_INCOMPLETE'


def test_spec_verifies_original_sources(tmp_path):
    part=tmp_path/'part004';part.mkdir()
    for n in ('program.c','program.bend','asset.h','part.o'):(part/n).write_text(n)
    p=dict(id=4,source_sha256=e.digest(part/'program.bend'),asset_sha256={'asset.h':e.digest(part/'asset.h')})
    b={'parts':{'4':dict(recipe=dict(flags=['-std=c11','-O0','-fno-lto','-c'],source_sha256=p['source_sha256'],asset_sha256=p['asset_sha256'],cc='a'*64,localizer='b'*64),c_sha256=e.digest(part/'program.c'),object=dict(sha256=e.digest(part/'part.o'),bytes=(part/'part.o').stat().st_size))}}
    spec=q.part_spec(b,p,tmp_path,'O2','c'*64,'image');assert spec['flags']==['-std=c11','-O2','-fno-lto','-c']
    (part/'asset.h').write_text('modified')
    with pytest.raises(ValueError,match='changed'):q.part_spec(b,p,tmp_path,'O2','c'*64,'image')

@needs_tools
@pytest.mark.skipif(os.name!='posix',reason='compiler build runs in Linux guest')
def test_full_61_part_fixture_build_resume_and_execute(tmp_path,monkeypatch):
    # Actual 61 ELF objects, actual compilation/localization/link, mocked only
    # the historical production receipt admission. No live service inference.
    cc=tmp_path/'clang-19';cc.symlink_to(shutil.which('clang'));localizer=Path(shutil.which('objcopy'));nm=shutil.which('nm')
    folder=tmp_path/'full';folder.mkdir();out=tmp_path/'campaign'/'Oz';acc=tmp_path/'acceptance.json';acc.write_text('{}')
    driver=folder/'driver.o';src=folder/'driver.c';src.write_text(''.join(f'int b03v6_part{i}(void);\n' for i in range(61))+'int main(void){return ('+'+'.join(f'b03v6_part{i}()' for i in range(61))+')!=1891;}')
    subprocess.run([str(cc),'-O0','-c',str(src),'-o',str(driver)],check=True)
    expected={driver:e.digest(driver)};specs=[];cch=e.digest(cc);lh=e.digest(localizer)
    for i in range(61):
        d=folder/f'part{i:03}';d.mkdir();(d/'program.bend').write_text('def main(): 0\n');(d/'program.c').write_text(('int b03v_shared_scalar(void){return 1;}\n' if i==0 else '')+f'int main(void){{int v={i+1};'+''.join('v+=2;v-=2;' for _ in range(40))+'return v;}')
        subprocess.run([str(cc),'-std=c11','-O0','-fno-lto','-c','program.c','-o','part.o'],cwd=d,check=True)
        orig=d/'part.o';subprocess.run([str(localizer),'--redefine-sym',f'main=b03v6_part{i}',str(orig)],check=True);expected[orig]=e.digest(orig)
        specs.append(dict(partition=i,level='Oz',baseline_object_sha256=expected[orig],baseline_object_bytes=orig.stat().st_size,inputs={n:e.digest(d/n) for n in ('program.c','program.bend')},compiler_sha256=cch,localizer_sha256=lh,image_id='fixture',flags=['-std=c11','-Oz','-fno-lto','-c']))
    elf=folder/'linked.bin';cmd=[str(cc),'-fno-lto',*map(str,expected),'-lm','-o',str(elf)];subprocess.run(cmd,check=True);sha=e.digest(elf)
    for s in specs:s['baseline_sha256']=sha
    binary={'stages':{'ELF_LINK':{'command':cmd}}};ctx=(binary,elf,expected,'fixture',specs)
    monkeypatch.setenv('PY2BEND_IMAGE_ID','fixture');monkeypatch.setattr(q,'context',lambda *args:ctx)
    assert q.build(tmp_path,acc,sha,'Oz',out,30,2)==0
    before=e.digest(out/'part019'/'receipt.json')
    assert q.build(tmp_path,acc,sha,'Oz',out,30,None)==0
    r,dest=q.validate_build(tmp_path,acc,sha,'Oz',out)
    assert len(r['objects'])==61 and r['bytes']<r['baseline_bytes'] and e.digest(out/'part019'/'receipt.json')==before
    subprocess.run([str(dest)],check=True)
    assert q.build(tmp_path,acc,sha,'Oz',out,30,None)==0
    assert e.digest(elf)==sha and all(e.digest(p)==h for p,h in expected.items())
