"""Host orchestration and actual generated context checks, not a native verdict."""
from pathlib import Path
from types import SimpleNamespace
import hashlib
import json
import shutil
from unittest.mock import Mock

import pytest
from tools.python3_to_bend2 import runnable_seh as run
from tools.python3_to_bend2.production_policy import compile_candidate
from tools.python3_to_bend2.syntax import TranslationError

ROOT = Path(__file__).resolve().parents[1]
ARGS = SimpleNamespace(docker='docker', timeout=600, deployment='auto', show_return=False,
                       gc_threshold=8, bend='bend', wsl=True, toolchain_image=None)
ID = 'sha256:' + 'a'*64


def test_real_source_and_generated_context(tmp_path):
    run.require_pins(ROOT, run.SOURCE_PINS)
    dest=tmp_path/'candidate'
    record=compile_candidate(ROOT,dest)
    run.require_pins(dest,run.CONTEXT_PINS)
    assert record['files']['service.bend']==run.CONTEXT_PINS['service.bend']
    assert len(record['sites'])==8 and record['proof_laws']==21
    assert record['whole_service_proof']=='NOT_ESTABLISHED'
    # Windows checkout line endings alone are not treated as source changes.
    p=dest/'parity_effects.c';p.write_bytes(p.read_bytes().replace(b'\r\n',b'\n').replace(b'\n',b'\r\n'))
    run.require_pins(dest,run.CONTEXT_PINS)
    p.write_bytes(p.read_bytes()+b'\n/* drift */\n')
    with pytest.raises(TranslationError,match='source drift'):run.require_pins(dest,run.CONTEXT_PINS)


def test_wrong_entry_no_docker(tmp_path, monkeypatch):
    docker=Mock();docker.cleanup.return_value=[];monkeypatch.setattr(run,'Docker',lambda *a:docker)
    r=run.build_runnable(ROOT/'main_computer/stable_hub.py',tmp_path/'out',root=ROOT,args=ARGS)
    assert r['status']=='FAILED' and 'restricted to' in r['error'];docker.call.assert_not_called()


def test_changed_source_no_docker(tmp_path,monkeypatch):
    for p in run.SOURCE_PINS:
        dst=tmp_path/p;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/p,dst)
    (tmp_path/run.SEH_ENTRY).write_text('def main(): pass\n')
    docker=Mock();docker.cleanup.return_value=[];monkeypatch.setattr(run,'Docker',lambda *a:docker)
    r=run.build_runnable(tmp_path/run.SEH_ENTRY,tmp_path/'out',root=tmp_path,args=ARGS)
    assert r['status']=='FAILED' and 'source drift' in r['error'];docker.call.assert_not_called()


@pytest.fixture
def simulated(monkeypatch):
    # Docker/kernel are not available in the host test environment. Every
    # positive runtime result here is explicitly mocked; generation is real.
    docker=Mock(token='1234');docker.cleanup.return_value=[]
    docker.call.return_value=SimpleNamespace(stdout=ID)
    docker.build.return_value='reference:1234'
    monkeypatch.setattr(run,'Docker',lambda *a:docker)
    monkeypatch.setattr(run.native,'preflight',lambda *a,**k:SimpleNamespace(detail='mock toolchain'))
    monkeypatch.setattr(run,'version_ready',lambda *a,**k:True)
    def toolchain(*a,**kw):
        kw['report']['dependency_gate']='PASS';return 'toolchain','bend 2.0.40'
    monkeypatch.setattr(run,'toolchain_run',toolchain)
    def live(docker,work,base,sources,report,*,root,folder,args):
        report['policy_linkage']=compile_candidate(root,folder/'candidate')
        report['policy_kernel']={'status':'KERNEL_VERIFIED'}
        binary=b'\x7fELFtest-only';(folder/'seh-native.bin').write_bytes(binary)
        report['policy_artifact']={'binary_file':'seh-native.bin','binary_sha256':hashlib.sha256(binary).hexdigest()}
        return ID
    monkeypatch.setattr(run,'build_live',live)
    monkeypatch.setattr(run,'image_contract',lambda *a:{'status':'VERIFIED'})
    probe=Mock(return_value={'status':'PASS','result':{'test_only':True}})
    monkeypatch.setattr(run,'case_run',probe)
    return docker,probe


def test_retains_exact_image_only_after_smokes(simulated,tmp_path):
    docker,probe=simulated
    r=run.build_runnable(ROOT/run.SEH_ENTRY,tmp_path/'out',root=ROOT,args=ARGS)
    assert r['status']=='NATIVE_SEH_CANDIDATE_VERIFIED',r.get('error')
    assert probe.call_count==4
    assert [x['name'] for x in r['smoke_cases']]==list(run.SMOKE_CASES)
    docker.call.assert_any_call('image','tag',ID,r['image'])
    assert r['image_id']==ID and r['general_whole_module_translation']=='NOT_ESTABLISHED'
    assert r['production_promotion'] is False
    assert json.loads((tmp_path/'out'/'report.json').read_text())==r


def test_failed_build_skips_smokes(simulated,tmp_path,monkeypatch):
    docker,probe=simulated
    def fail(docker,work,base,sources,report,**kw):
        report['service_builds'].append({'detail':'native compile failed'});return None
    monkeypatch.setattr(run,'build_live',fail)
    r=run.build_runnable(ROOT/run.SEH_ENTRY,tmp_path/'out',root=ROOT,args=ARGS)
    assert r['status']=='FAILED' and 'native compile failed' in r['error'];probe.assert_not_called()
    assert 'image' not in r


def test_differential_failure_refuses_retention(simulated,tmp_path):
    docker,probe=simulated
    probe.side_effect=[{'status':'PASS','result':{'x':1}},{'status':'PASS','result':{'x':2}}]
    r=run.build_runnable(ROOT/run.SEH_ENTRY,tmp_path/'out',root=ROOT,args=ARGS)
    assert r['status']=='FAILED' and 'differential failed' in r['error']
    assert not any(c.args[:2]==('image','tag') for c in docker.call.call_args_list)


def test_cleanup_failure_revokes_tag(simulated,tmp_path):
    docker,probe=simulated;docker.cleanup.return_value=['cleanup failed']
    r=run.build_runnable(ROOT/run.SEH_ENTRY,tmp_path/'out',root=ROOT,args=ARGS)
    assert r['status']=='FAILED' and 'image' not in r
    docker.call.assert_any_call('image','rm','py3-bend2-seh-runnable:1234',timeout=30)


def test_general_build_remains_default(monkeypatch,tmp_path):
    from tools.python3_to_bend2 import build
    monkeypatch.setattr(build,'ROOT',tmp_path)
    general=Mock(return_value={'status':'FAILED'})
    special=Mock(return_value={'status':'NATIVE_SEH_CANDIDATE_VERIFIED'})
    monkeypatch.setattr(build,'build',general);monkeypatch.setattr(run,'build_runnable',special)
    assert build.main([run.SEH_ENTRY,'--project-root','.'])==2
    general.assert_called_once();special.assert_not_called()
    assert build.main([run.SEH_ENTRY,'--project-root','.','--backend','seh-policy'])==0
    special.assert_called_once()
