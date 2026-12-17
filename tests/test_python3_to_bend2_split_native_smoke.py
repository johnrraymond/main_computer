import hashlib
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
from tools.python3_to_bend2 import b03v_split_native_smoke as smoke
from tools.python3_to_bend2 import docker_toolchain as docker


def h(b):return hashlib.sha256(b).hexdigest()


def retained_fixture(root):
    src=root/'main_computer/stable_hub.py';src.parent.mkdir();src.write_bytes(b'pass\n')
    previous=root/'runtime/reports/python3_to_bend2_b03d/case';(previous/'actual_hub').mkdir(parents=True)
    code=b'def main():\n  0\n';(previous/'actual_hub/program.bend').write_bytes(code)
    report={'schema':'py3-bend2.b03d-compile.v1','source_integrity':'PASS','actual_entry':{
        'profile':'STABLE_HUB_WITHOUT_TEMPORAL','entry_abi':'service-none-return-v1',
        'source_sha256':{'main_computer/stable_hub.py':h(src.read_bytes())},'bend_sha256':h(code)}}
    (previous/'report.json').write_text(json.dumps(report));return previous,src,code


def test_retained_exact_source_and_drift(tmp_path):
    prior,src,code=retained_fixture(tmp_path)
    raw,entry,verify=smoke.retained(tmp_path,prior);assert raw==code;verify()
    src.write_text('changed')
    with pytest.raises(ValueError,match='Production source drift'):verify()


def test_retained_bend_tamper(tmp_path):
    prior,src,code=retained_fixture(tmp_path)
    (prior/'actual_hub/program.bend').write_bytes(code+b' ')
    with pytest.raises(ValueError,match='Bend source hash mismatch'):smoke.retained(tmp_path,prior)


def test_refuse_other_directory(tmp_path):
    with pytest.raises(ValueError,match='retained B03D'):smoke.retained(tmp_path,tmp_path)


def test_link_flags_and_chunk_boundary(tmp_path):
    c=tmp_path/'program.c';c.write_bytes(b'x'*(1024*1024-5)+b'#include <X11/Xlib.h>\n#include <alsa/asoundlib.h>')
    out=tmp_path/'program.bin';cmd=smoke.c_command('clang',c,out)
    assert cmd==['clang','-std=c11','-O0',str(c),'-lpthread','-lm','-lX11','-ldl','-lasound','-o',str(out)]
    c.write_text('int main(void) { return 0; }')
    assert smoke.c_command('clang',c,out)==['clang','-std=c11','-O0',str(c),'-lpthread','-lm','-o',str(out)]


@pytest.mark.skipif(sys.platform!='linux',reason='Linux guest wait4')
@pytest.mark.parametrize('exitcode,oom,expected',[(0,False,'PASS'),(7,False,'FAILED'),(137,True,'OOM')])
def test_stage_exit_accounting(tmp_path,monkeypatch,exitcode,oom,expected):
    values=iter([{'memory.events':'oom_kill 0'},{'memory.events':'oom_kill '+str(int(oom))}])
    monkeypatch.setattr(smoke,'counters',lambda:next(values))
    report={'stages':{}}
    row=smoke.stage(tmp_path,report,'test',[sys.executable,'-c',f'import sys; print("witness"); sys.exit({exitcode})'],cwd=tmp_path,env=os.environ.copy())
    assert row['status']==expected and row['exit_code']==exitcode and row['max_rss_kib']>0
    assert (tmp_path/'test.stdout.log').read_text().strip()=='witness'
    assert json.loads((tmp_path/'report.json').read_text())['stages']['test']['status']==expected


def test_docker_policy(tmp_path):
    folder=docker.run_folder(tmp_path,'run')
    args=SimpleNamespace(target='module',memory=None,cpus=4,pids=1024)
    cmd=docker.container_args(tmp_path,folder,'sha256:'+'1'*64,'b03v_split_native_smoke',['--run','runtime/reports/case'],args)
    assert cmd[cmd.index('--memory')+1]=='20g'
    assert cmd[cmd.index('--memory-swap')+1]=='28g'
    assert cmd[cmd.index('--network')+1]=='none'
    assert not any('docker.sock' in x for x in cmd)


def test_compiler_probe_and_native_assets(tmp_path):
    from tools.python3_to_bend2.service_objects import Compiler
    from tools.python3_to_bend2.b03v_sharing_acceptance import EXTRA
    from tools.python3_to_bend2.service_objects_gate import oracle
    cases=[('effect_order',[4]),('effects_on_error',[True]),('effects_on_error',[False])]
    c=Compiler(EXTRA,'split-probe.py').compile(cases=cases)
    dest=tmp_path/'probe'; hashes=smoke.stage_assets(c.encode(),dest)
    assert 'native_scalar_effects.c' in hashes
    assert smoke.digest(dest/'native_scalar_effects.c')==hashes['native_scalar_effects.c']
    (dest/'probe.py').write_text(EXTRA)
    assert len(oracle(dest/'probe.py','',cases,dest,60))==3


@pytest.mark.parametrize('tamper',[None,'source','bend','service','profile','entry','integrity','abi','manifest'])
def test_retained_slh(tmp_path,tamper):
    rel='main_computer/slh/organization_service.py'
    src=tmp_path/rel;src.parent.mkdir(parents=True);src.write_bytes(b'pass\n')
    prior=tmp_path/'runtime/reports/python3_to_bend2_b03d/slh';(prior/'actual_slh').mkdir(parents=True)
    code=b'def main():\n  0\n';bend=prior/'actual_slh/program.bend';bend.write_bytes(code)
    entry={'entry_abi':'service-none-return-v1','source_sha256':{rel:h(src.read_bytes())},'bend_sha256':h(code)}
    report={'schema':'py3-bend2.b03d-compile.v1','service':'slh','entry':rel,'source_integrity':'PASS','actual_entry':entry}
    if tamper=='source':src.write_bytes(b'changed')
    if tamper=='bend':bend.write_bytes(code+b' ')
    if tamper=='service':report['service']='unknown'
    if tamper=='profile':entry['profile']='STABLE_HUB_WITHOUT_TEMPORAL'
    if tamper=='entry':report['entry']='wrong.py'
    if tamper=='integrity':report['source_integrity']='FAIL'
    if tamper=='abi':entry['entry_abi']='differential-probe-v1'
    if tamper=='manifest':entry['source_sha256']={'wrong.py':h(b'pass\n')}
    (prior/'report.json').write_text(json.dumps(report))
    if tamper:
        with pytest.raises(ValueError):smoke.retained(tmp_path,prior)
    else:
        raw,actual,verify=smoke.retained(tmp_path,prior);assert raw==code;assert actual==entry;verify()
