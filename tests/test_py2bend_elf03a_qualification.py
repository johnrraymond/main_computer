import shutil
import subprocess
from pathlib import Path
import pytest
from tools.python3_to_bend2 import elf01_accounting as e
from tools.python3_to_bend2 import elf03a_qualification as q


@pytest.mark.skipif(not shutil.which('clang'),reason='clang required')
def test_derivative_link_only_one_object_and_no_overwrite(tmp_path):
    folder=tmp_path/'full';folder.mkdir();part=folder/'part019';part.mkdir()
    cc=tmp_path/'clang-19';cc.symlink_to(shutil.which('clang'))
    src=tmp_path/'source.c';src.write_text('int value(void){return 7;}')
    main=tmp_path/'main.c';main.write_text('int value(void);int main(void){return value()!=7;}')
    driver=folder/'driver.o';original=part/'part.o';replacement=tmp_path/'part019-Oz.o';base=folder/'linked.bin';dest=tmp_path/'derived'
    subprocess.run([str(cc),'-O0','-c',str(main),'-o',str(driver)],check=True)
    subprocess.run([str(cc),'-O0','-c',str(src),'-o',str(original)],check=True)
    subprocess.run([str(cc),'-Oz','-c',str(src),'-o',str(replacement)],check=True)
    cmd=[str(cc),'-fno-lto',str(driver),str(original),'-lm','-o',str(base)]
    subprocess.run(cmd,check=True);before=e.digest(base)
    binary={'stages':{'ELF_LINK':{'command':cmd}}};expected={driver:e.digest(driver),original:e.digest(original)}
    derived=q.link_command(folder,binary,expected,replacement,dest)
    assert derived==[str(cc),'-fno-lto',str(driver),str(replacement),'-lm','-o',str(dest)]
    subprocess.run(derived,check=True);subprocess.run([str(dest)],check=True)
    assert e.digest(base)==before and e.digest(original)==expected[original]
    with pytest.raises(ValueError):q.link_command(folder,binary,expected,replacement,base)
    with pytest.raises(ValueError):q.link_command(folder,binary,expected,replacement,dest)
    original.write_bytes(b'changed')
    with pytest.raises(ValueError,match='changed'):q.link_command(folder,binary,expected,replacement,tmp_path/'other')


def test_validate_build_rejects_modified_derivative(tmp_path,monkeypatch):
    elf=tmp_path/'linked.bin';elf.write_bytes(b'baseline long');sha=e.digest(elf)
    acc=tmp_path/'acceptance.json';acc.write_text('{}');obj=tmp_path/'part019-Oz.o';obj.write_bytes(b'obj');oh=e.digest(obj)
    dest=tmp_path/'slh-linux-x86_64';dest.write_bytes(b'new');dh=e.digest(dest)
    monkeypatch.setattr(q,'identity',lambda *a: ({},{},{},{},elf,{elf:sha}))
    e.save(tmp_path/'build.json',dict(schema='py2bend.elf03a.build.v1',status='DERIVATIVE_LINKED_NOT_QUALIFIED',baseline_sha256=sha,acceptance_sha256=e.digest(acc),object_sha256=oh,object_bytes=3,partition=19,level='-Oz',production_promotion=False,publication=False,sha256=dh,bytes=3,unchanged_objects=0))
    assert q.validate_build(tmp_path,acc,sha,oh,tmp_path)[1]==dest
    dest.write_bytes(b'bad')
    with pytest.raises(ValueError,match='changed'):q.validate_build(tmp_path,acc,sha,oh,tmp_path)
