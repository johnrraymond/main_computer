"""Stage-scheduler integration: real Git, stage receipts and filesystem.

Expensive toolchain work is represented by a fake Docker completion, not a
claim that the fixture ELF is operational. Incumbent native gates remain live.
"""
from pathlib import Path
from types import SimpleNamespace
import json
import sys
import uuid
import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service import native_incremental as i
from main_computer.revision_service import native_preparation as p
from main_computer.revision_service.binaries import fingerprint,raw_manifest,sha
from test_native_distribution_bin03a import env,manual,write,commit,elf,IMAGE


@pytest.fixture
def stages(env,monkeypatch):
    root,svc,unused=env
    for rel in (i.HOST_RECIPE,i.GUEST_RECIPE,i.AUDIT_RECIPE):
        write(root/rel,b'# fixture recipe\n')
    for rel in i.PROOF_ONLY:write(root/rel,b'# fixture\n')
    commit(root);manual(svc);calls=[];blocked=set()
    def run(root,r):
        stage=r['stage'];calls.append(stage)
        if stage in blocked:p.refuse('PREPARATION_STAGE_FAILED','fixture stage failed: '+stage)
        key=i.key_for(r);run_id=uuid.uuid4().hex;folder=i.stage_dir(root,key,run_id);folder.mkdir(parents=True)
        req=write(folder/'request.json',{'run_id':run_id,'key':key,'recipe':r})
        report={'status':r['expected'],'production_promotion':False};outputs={}
        if stage in ('seh_native','stable-hub_retain','stable-hub_build'):
            name='seh' if stage=='seh_native' else 'stable-hub';binary=write(folder/'payload/elf',elf(name));digest=fingerprint(binary)[1];outputs['binary']=i.output_record(root,binary)
            report['stages']={'actual_seh_service_entry':{'status':'SERVICE_ENTRY_NATIVE_BUILT_NOT_CERTIFIED','binary_sha256':digest}} if name=='seh' else {'FULL_BINARY':{'status':'COMPLETE_ELF_BUILT_NOT_CERTIFIED','linked':{'sha256':digest}},'ACTUAL_BINARY_ENTRY_GUARD':{'status':'PASS','binary_sha256':digest,'scope':'fixture'}}
        if stage=='stable-hub_emission':outputs['emission']=i.output_record(root,write(folder/'payload/program.bend',b'fixture Bend'))
        outputs['report']=i.output_record(root,write(folder/'payload/report.json',report))
        receipt=write(folder/'stage.json',{'schema':i.SCHEMA,'run_id':run_id,'key':key,'request_sha256':fingerprint(req)[1],
            'status':'PASS','stage':stage,'observed':r['expected'],'source_integrity':'PASS','image_id':IMAGE['image_id'],
            'production_promotion':False,'outputs':outputs,'detail':{},'proof_outputs':[]})
        dr=root/'runtime/reports/py2bend_docker'/('run-'+run_id)
        args=i.args_for(key,run_id)
        write(dr/'report.json',{'module':i.MODULE,'arguments':args,'status':'COMMAND_PASS','image_id':IMAGE['image_id'],'production_promotion':False,
            'guest':{'status':'COMMAND_EXITED','module':i.MODULE,'args':args,'image_id':IMAGE['image_id'],'exit_code':0},'container_state':{'ExitCode':0,'OOMKilled':False}})
        write(dr/'console.log',f'BIN03A4B STAGE_SEAL {key} {run_id} {fingerprint(receipt)[1]}\n'.encode())
        return i.inspect_stage(root,i.make_ref(root,r,run_id),r)
    monkeypatch.setattr(p,'launch',i.complete);monkeypatch.setattr(i,'run_stage',run)
    return root,svc,calls,blocked


def test_incremental_prepare_retain_slh_and_zero_work_repeat(stages):
    root,s,calls,blocked=stages
    result=s.prepare();assert result['status']=='PREPARED_NOT_PUBLISHED';assert result['actions']['stable-hub']=='RETAINED_ELF_ADMITTED'
    assert calls.count('adversarial')==1 and calls.count('seh_native')==1 and 'stable-hub_build' not in calls
    assert result['work']['stable_hub_full_elf_build_executed'] is False and result['work']['native_build_stages_executed']==1
    assert s.verify()['digest']==result['digest'];before=list(calls);again=s.prepare(no_build=True)
    assert again['digest']==result['digest'] and again['work']['binaries_copied']==0 and again['work']['native_build_stages_executed']==0 and calls==before


def test_stage_failure_resume_and_retention_no_automatic_rebuild(stages):
    root,s,calls,blocked=stages;blocked.add('seh_wire')
    with pytest.raises(RevisionError,match='fixture stage failed'):s.prepare()
    assert calls==['seh_new_laws','seh_current','adversarial','seh_wire'];assert not (s.repo/'prepared.json').exists()
    blocked.clear();blocked.add('stable-hub_retain')
    with pytest.raises(RevisionError,match='Stable Hub native compilation not started'):s.prepare()
    assert calls.count('seh_new_laws')==calls.count('seh_current')==calls.count('adversarial')==calls.count('seh_native')==1
    assert 'stable-hub_build' not in calls and not (s.repo/'prepared.json').exists()
    blocked.clear();before=list(calls);r=s.prepare();assert calls[len(before):]==['stable-hub_retain'];assert r['status']=='PREPARED_NOT_PUBLISHED'


def test_explicit_rebuild_only_after_retention_refusal(stages):
    root,s,calls,blocked=stages;blocked.add('stable-hub_retain')
    r=s.prepare(allow_stable_hub_rebuild=True);assert calls[-2:]==['stable-hub_retain','stable-hub_build'];assert r['work']['stable_hub_full_elf_build_executed'] is True
    before=list(calls);assert s.prepare(no_build=True)['work']['binaries_copied']==0;assert calls==before


def test_tampered_report_and_seal_refuse_cached_stage(stages):
    root,s,calls,blocked=stages;s.prepare();snap,targets=p.source_snapshot(root,details=True)
    recipe=i.recipe(root,'seh_current',targets,IMAGE);hit=i.find_stage(root,recipe);assert hit
    path=hit['files']['report'];write(path,{'status':i.EXPECTED['seh_current'],'tampered':True});assert i.find_stage(root,recipe) is None
    # A rehashed stage JSON cannot resurrect the original successful Docker
    # exit: its console seal still binds the original result bytes.
    folder=i.stage_dir(root,hit['ref']['key'],hit['ref']['run_id']);row=p.json_read(folder/'stage.json');row['outputs']['report']=i.output_record(root,path);write(folder/'stage.json',row)
    assert i.find_stage(root,recipe) is None
    before=len(calls);s.prepare();assert calls[before:]==['seh_current']


def test_proof_model_change_does_not_recompile_service_or_reemit_slh(stages):
    root,s,calls,blocked=stages;s.prepare();rel='tools/python3_to_bend2/SEHGoverningLaws.lean';write(root/rel,b'# changed model\n');commit(root)
    before=len(calls);r=s.prepare();recent=calls[before:];assert 'seh_native' not in recent and 'stable-hub_emission' not in recent and 'stable-hub_build' not in recent
    assert 'seh_new_laws' in recent;assert r['work']['native_build_stages_executed']==0


def test_no_build_mode_starts_no_stage(stages):
    root,s,calls,blocked=stages
    with pytest.raises(RevisionError,match='No-build'):s.prepare(no_build=True)
    assert calls==[]


def test_emission_guest_uses_incumbent_b03d_location(tmp_path,monkeypatch):
    from tools.python3_to_bend2 import distribution_stage as guest,b03d_compile
    root=tmp_path;folder=root/'runtime/reports/native-distribution/stage-runs'/('a'*64)/('b'*32);folder.mkdir(parents=True)
    def emit(root,target,**opts):
        assert target.parent==root/'runtime/reports/python3_to_bend2_b03d';assert opts['source_only'] and opts['without_temporal']
        report={'status':i.EXPECTED['stable-hub_emission'],'source_integrity':'PASS','actual_entry':{'source_sha256':{'app.py':sha(b'app')},'bend_sha256':sha(b'program')}};write(root/'app.py',b'app');write(target/'report.json',report);write(target/'actual_hub/program.bend',b'program');return report
    monkeypatch.setattr(b03d_compile,'run',emit);observed,outputs,detail=guest.execute(root,folder,{'stage':'stable-hub_emission','expected':i.EXPECTED['stable-hub_emission'],'inputs':{'app.py':{'sha256':sha(b'app')}}})
    assert observed==i.EXPECTED['stable-hub_emission'] and detail['native_compilation_executed'] is False and detail['link_executed'] is False


def test_slh_source_change_does_not_rebuild_seh(stages):
    root,s,calls,blocked=stages;s.prepare();write(root/p.REGISTRY[1].entry,b'changed_hub\n');commit(root)
    before=len(calls);s.prepare();recent=calls[before:];assert 'seh_native' not in recent and 'stable-hub_emission' in recent and 'stable-hub_retain' in recent


def test_seh_source_change_does_not_reemit_or_retain_slh(stages):
    root,s,calls,blocked=stages;s.prepare();write(root/p.REGISTRY[0].entry,b'changed_relay\n');commit(root)
    before=len(calls);s.prepare();recent=calls[before:];assert 'seh_native' in recent and 'stable-hub_emission' not in recent and 'stable-hub_retain' not in recent


def test_retained_slh_verifies_actual_nested_contract(tmp_path,monkeypatch):
    from tools.python3_to_bend2 import distribution_stage as guest,b03_native_bindings as fdb
    from main_computer.revision_service import native_retained_audit as audit
    root=tmp_path;reports=root/'runtime/reports';target=reports/'python3_to_bend2_b03d/current';full=reports/'python3_to_bend2_b03v6/current';folder=full/'full'
    source=write(target/'actual_hub/program.bend',b'Bend source');h=fingerprint(source)[1];pins={'main_computer/stable_hub.py':'f'*64}
    emitted={'status':'SERVICE_ENTRY_EMITTED_NOT_CERTIFIED','source_integrity':'PASS','actual_entry':{'profile':'STABLE_HUB_WITHOUT_TEMPORAL','entry_abi':'service-none-return-v1','source_sha256':pins,'bend_sha256':h}}
    write(target/'report.json',emitted);binary=write(folder/'linked.bin',elf('stable-hub'));bh=fingerprint(binary)[1]
    write(folder/'manifest.json',{'parts':[{'id':0}]});fixture=write(root/fdb.SDK_FIXTURE,b'SDK fixture');fixture_hash=fingerprint(fixture)[1]
    cmds={'DRIVER_OBJECT':['/usr/bin/clang-19','-std=c11','-O0','-fno-lto','-c',str(folder/'driver.c'),'-o',str(folder/'driver.o')], 'ELF_LINK':['/usr/bin/clang-19','-fno-lto',str(folder/'driver.o'),str(folder/'part000/part.o'),'-lpthread','-lm','-ldl','-o',str(binary)]}
    stages={k:{'status':v} for k,v in guest.FULL_GATES.items()};stages['FDB_CALLBACK_NATIVE']['fixture_sha256']=fixture_hash
    stages['FULL_BINARY'].update(linked={'file':str(binary),'sha256':bh},stages={k:{'status':'PASS','command':v} for k,v in cmds.items()})
    stages['ACTUAL_BINARY_ENTRY_GUARD'].update(binary_sha256=bh,scope='ACTUAL_SERVICE_ENTRY_TEMPORAL_EXCLUSION_NEGATIVE_ONLY')
    fullpath=write(full/'report.json',{'status':guest.FULL_STATUS,'source_integrity':'PASS','production_promotion':False,'blockers':[],'input_sha256':h,'source_sha256':pins,'stages':stages})
    v9={'status':guest.FULL_STATUS,'blockers':[],'production_promotion':False,'target_run':str(target),'target_source_sha256':h,'full_build_report':str(fullpath)}
    v9path=write(reports/'python3_to_bend2_b03v9/current/report.json',v9)
    lawpath=write(reports/'law-stable-hub/current/report.json',{'status':p.REGISTRY[1].good,'source_integrity':'PASS','production_promotion':False,'blockers':[],'stages':{'current_source':emitted,'native':{'status':guest.FULL_STATUS,'exit':0,'details':v9}}})
    # Mock only the component/tool identity subcheck; the actual old outer,
    # nested build, link recipe, source comparison and ELF hash are validated.
    tool=write(root/'tool',b'tool');th=fingerprint(tool)[1]
    monkeypatch.setattr(guest.shutil,'which',lambda name:str(tool))
    # Path.resolve may follow an installed clang symlink; normalize fixture hash.
    clang=Path('/usr/bin/clang-19').resolve();monkeypatch.setattr(guest,'_api',lambda:(i,p,audit,lambda path:(4,th) if Path(path)==clang else fingerprint(path)))
    monkeypatch.setattr(audit,'check_stable_hub_components',lambda *args:{'status':'RETAINED_RECIPES_AND_BYTES_MATCH','parts_checked':1,'recorded_stock_tools':[{'bend':th,'clang':th,'objcopy':th}]})
    outputs,detail=guest.full_stable_hub(root,v9path,source,IMAGE['image_id'],historical_law=lawpath,old_pins={},current_inputs={fdb.SDK_FIXTURE:{'sha256':fixture_hash}})
    assert outputs['binary']==binary and detail['native_compilation_executed'] is False and detail['link_executed'] is False
    stages['FULL_BINARY']['stages']['ELF_LINK']['command'].append('-bad');row=p.json_read(fullpath);row['stages']=stages;write(fullpath,row)
    with pytest.raises(ValueError,match='ELF_LINK recipe differs'):guest.full_stable_hub(root,v9path,source,IMAGE['image_id'],historical_law=lawpath)


def test_guest_seals_actual_request_and_output(stages,monkeypatch,capsys):
    from tools.python3_to_bend2 import distribution_stage as guest
    root,s,calls,blocked=stages;snapshot,targets=p.source_snapshot(root,details=True)
    r=i.recipe(root,'seh_wire',targets,IMAGE);key=i.key_for(r);run_id='c'*32;folder=i.stage_dir(root,key,run_id);folder.mkdir(parents=True)
    write(folder/'request.json',{'run_id':run_id,'key':key,'recipe':r})
    monkeypatch.setattr(guest,'ROOT',root);monkeypatch.setenv('PY2BEND_EXECUTION_BACKEND','docker-v1');monkeypatch.setenv('PY2BEND_IMAGE_ID',IMAGE['image_id'])
    def execute(root,folder,recipe):
        report=write(folder/'payload/report.json',{'status':'PASS'});return 'PASS',{'report':i.output_record(root,report)},{}
    monkeypatch.setattr(guest,'execute',execute)
    # Simulate only the guest module's platform view, not the host interpreter.
    # Certified Docker execution is Linux-only even when pytest runs on Windows.
    monkeypatch.setattr(guest,'sys',SimpleNamespace(platform='win32'))
    with pytest.raises(SystemExit) as exc:
        guest.main(i.args_for(key,run_id))
    assert exc.value.code==2
    assert 'Certified Py2Bend Docker stage only.' in capsys.readouterr().err
    assert not (folder/'stage.json').exists() and not (folder/'payload').exists()
    monkeypatch.setattr(guest,'sys',SimpleNamespace(platform='linux'))
    assert guest.main(i.args_for(key,run_id))==0
    assert f'BIN03A4B STAGE_SEAL {key} {run_id} {fingerprint(folder/"stage.json")[1]}' in capsys.readouterr().out
    assert p.json_read(folder/'stage.json')['status']=='PASS'
