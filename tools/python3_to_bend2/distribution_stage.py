"""Execute one exact native distribution stage inside the certified container.

The preparation authority owns orchestration; this adapter uses the existing
law, emitter and native gate functions. No service deployment or publication.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace
from .docker_guest import atomic_json

ROOT=Path(__file__).resolve().parents[2]


def _api():
    from main_computer.revision_service import native_incremental as inc
    from main_computer.revision_service import native_preparation as p
    from main_computer.revision_service import native_retained_audit as audit
    from main_computer.revision_service.binaries import fingerprint
    return inc,p,audit,fingerprint


def check_source_pins(root,r,pins):
    inc,p,_,fingerprint=_api()
    inc.require(isinstance(pins,dict) and pins,'Missing actual service source pins.')
    for rel,h in pins.items():
        inc.require(r['inputs'].get(rel,{}).get('sha256')==h and fingerprint(root/rel)[1]==h,'Actual service source pin not in stage graph: '+rel)


def proof_args():
    return SimpleNamespace(wsl=False,bend='bend',lean='auto',timeout=600,
        source_only=False,proof_only=True,skip_reference_tests=False,without_temporal=True)


def native_compiler_pins(root,old,current):
    """Keep the historical native compiler/probe contract exact.

    The outer law orchestration and independent law-only models are refreshed
    separately. Do not replace missing native compiler pins with today's bytes.
    """
    inc,p,_,fingerprint=_api()
    from . import b03_native_bindings as fdb
    prefix='tools/python3_to_bend2/'
    for rel,entry in current.items():
        if not rel.startswith(prefix) or '/' in rel[len(prefix):] or Path(rel).suffix not in ('.py','.lean','.bend','.c','.h','.js'):continue
        if rel in inc.PROOF_ONLY|inc.ORCHESTRATION:continue
        inc.require(old.get(rel)==entry['sha256'],'Retained native compiler/probe input is missing or changed: '+rel)
        inc.require(fingerprint(root/rel)[1]==entry['sha256'],'Current native compiler/probe input changed: '+rel)
    # Guard against a historical compiler dependency being deleted rather than
    # merely edited. The old campaign recorded every immediate compiler input.
    for rel in old:
        if rel.startswith(prefix) and '/' not in rel[len(prefix):] and Path(rel).suffix in ('.py','.lean','.bend','.c','.h','.js') and rel not in inc.PROOF_ONLY|inc.ORCHESTRATION:
            inc.require(rel in current,'Historical native compiler input is no longer present: '+rel)
    inc.require(fdb.SDK_FIXTURE in current,'FDB SDK fixture absent from current input graph.')


FULL_STATUS='FULL_ELF_BUILT_SCOPED_GATES_PASS_NOT_SERVICE_CERTIFIED'
FULL_GATES={'FLOW_CODEC_NATIVE':'PASS','SCHEDULER_NATIVE':'PASS','CONCURRENT_MAILBOX_NATIVE':'PASS',
    'NESTED_FINANCIAL_NATIVE':'PASS','FDB_CALLBACK_NATIVE':'PASS','FULL_CLOSURE':'PASS',
    'LEAN_PARTITION_MANIFEST':'KERNEL_OK','SOURCE_LAWS':'B03_SCOPED_SOURCE_LAWS_VERIFIED',
    'ADVERSARIAL_LAWS':'LEAN_ADVERSARIAL_LAWS_SCOPED_OK','FULL_BINARY':'COMPLETE_ELF_BUILT_NOT_CERTIFIED',
    'ACTUAL_BINARY_ENTRY_GUARD':'PASS'}


def full_stable_hub(root,v9path,emission,image,*,historical_law=None,old_pins=None,current_inputs=None):
    """Validate the exact retained build, without executing a compiler/linker.

    The incumbent verifier regenerates every partition/runtime recipe from the
    current Bend input; the original same-image build supplied machine-code
    evidence. This is not a fresh compiler execution or a service proof.
    """
    inc,p,audit,fingerprint=_api();from . import b03_native_bindings as fdb
    v9path=p.report_path(root,v9path);v9=p.json_read(v9path)
    inc.require(v9.get('status')==FULL_STATUS and v9.get('blockers')==[] and v9.get('production_promotion') is False,'Retained V9 full build was not successful.')
    target=p.report_path(root,v9['target_run']);emitted=p.json_read(target/'report.json');entry=emitted['actual_entry']
    inc.require(emitted.get('status')=='SERVICE_ENTRY_EMITTED_NOT_CERTIFIED' and emitted.get('source_integrity')=='PASS' and entry.get('profile')=='STABLE_HUB_WITHOUT_TEMPORAL' and entry.get('entry_abi')=='service-none-return-v1','Retained Stable Hub emission profile differs.')
    if historical_law is not None:
        law=p.json_read(historical_law);n=law['stages']['native']
        inc.require(law.get('status')=='LAW_STABLE_HUB_CURRENT_ELF_SCOPED_GATES_PASS_SUFFICIENCY_OPEN' and law.get('source_integrity')=='PASS' and law.get('production_promotion') is False and law.get('blockers')==[] and n.get('status')==FULL_STATUS and n.get('exit')==0 and n.get('details')==v9 and law['stages']['current_source']==emitted,'Retained law/native receipt disagreement.')
    old=target/'actual_hub/program.bend';compare=audit.compare_emission(emission,old,entry['bend_sha256'])
    inc.require(compare['status']=='BYTE_IDENTICAL' and v9['target_source_sha256']==entry['bend_sha256'],'EMITTED_SOURCE_CHANGED: retained Stable Hub executable inputs differ.')
    fullpath=p.report_path(root,v9['full_build_report']);full=p.json_read(fullpath);stages=full['stages']
    inc.require(full.get('status')==FULL_STATUS and full.get('source_integrity')=='PASS' and full.get('production_promotion') is False and full.get('blockers')==[] and full.get('input_sha256')==entry['bend_sha256'] and full.get('source_sha256')==entry['source_sha256'],'Retained full-build receipt differs from emitted source.')
    for name,wanted in FULL_GATES.items():inc.require(stages.get(name,{}).get('status')==wanted,'Retained full-build gate did not pass: '+name)
    if old_pins is not None:native_compiler_pins(root,old_pins,current_inputs)
    inc.require(stages['FDB_CALLBACK_NATIVE'].get('fixture_sha256')==fingerprint(root/fdb.SDK_FIXTURE)[1],'Retained SDK fixture changed.')
    folder=fullpath.parent/'full';binary=folder/'linked.bin';row=stages['FULL_BINARY'];guard=stages['ACTUAL_BINARY_ENTRY_GUARD']
    inc.require(p.report_path(root,row['linked']['file'])==binary and guard.get('binary_sha256')==row['linked']['sha256'] and guard.get('scope')=='ACTUAL_SERVICE_ENTRY_TEMPORAL_EXCLUSION_NEGATIVE_ONLY','Retained actual entry guard differs.')
    component=audit.check_stable_hub_components(root,fullpath,full,emission,image)
    # The source-only host audit already checks retained recipes; the guest
    # independently compares actual certified-image compiler executables.
    tools={'bend':fingerprint(Path(shutil.which('bend')).resolve())[1],
           'clang':fingerprint(Path('/usr/bin/clang-19').resolve())[1],
           'objcopy':fingerprint(Path(shutil.which('objcopy')).resolve())[1]}
    inc.require(component['recorded_stock_tools']==[tools],'Current stock compiler or localizer differs from retained recipe.')
    # Exact link ordering, flags and negative missing-component control.
    manifest=p.json_read(folder/'manifest.json');objects=[str(folder/f'part{x["id"]:03}'/'part.o') for x in manifest['parts']]
    expected_driver=['/usr/bin/clang-19','-std=c11','-O0','-fno-lto','-c',str(folder/'driver.c'),'-o',str(folder/'driver.o')]
    expected_link=['/usr/bin/clang-19','-fno-lto',str(folder/'driver.o'),*objects,'-lpthread','-lm','-ldl','-o',str(binary)]
    for name,cmd in (('DRIVER_OBJECT',expected_driver),('ELF_LINK',expected_link)):
        gate=row['stages'][name];inc.require(gate.get('status')=='PASS' and gate.get('command')==cmd,'Retained '+name+' recipe differs.')
    if len(objects)>1:
        neg=row.get('missing_component',{});inc.require(type(neg.get('exit')) is int and neg['exit']!=0 and f'b03v6_part{len(objects)-1}' in neg.get('stderr',''),'Missing-component link control not established.')
    size,digest=fingerprint(binary);p.verify_blob(binary,{'size':size,'blob_sha256':digest,'platform':p.PLATFORM});inc.require(digest==row['linked']['sha256'],'Retained ELF changed.')
    outputs={'report':fullpath,'binary':binary,'v9_report':v9path,'partition_manifest':folder/'manifest.json','retained_emission':old,'retained_emission_report':target/'report.json'}
    if historical_law is not None:outputs['historical_law']=historical_law
    return outputs,{'emission':compare,'components':component,'native_compilation_executed':False,'link_executed':False,'native_acceptance':'RETAINED_SAME_IMAGE_SCOPED_GATES'}


def retained_stable_hub(root,emission,r):
    inc,p,_,fingerprint=_api();image=r['toolchain']['image_id'];errors=[]
    native=next(n for n in p.REGISTRY if n.name=='stable-hub');reports=root/'runtime/reports'
    # Reuse an earlier successful incremental full build too. Historical source
    # equality is determined by bytes/recipes, not by its old Git HEAD.
    for path in sorted((reports/'native-distribution/stage-runs').glob('*/*/stage.json'),reverse=True):
        try:
            req=p.json_read(path.parent/'request.json');old=req['recipe']
            if old.get('stage')!='stable-hub_build' or old.get('toolchain')!=r['toolchain']:continue
            ref=inc.make_ref(root,old,path.parent.name);hit=inc.inspect_stage(root,ref,old)
            outputs,detail=full_stable_hub(root,hit['files']['v9_report'],emission,image,old_pins={k:v['sha256'] for k,v in old['inputs'].items()},current_inputs=r['inputs'])
            outputs.update(prior_stage_receipt=path,prior_stage_request=path.parent/'request.json',prior_stage_docker=p.report_path(root,ref['docker']['path']))
            return outputs,detail
        except (OSError,ValueError,TypeError,KeyError,p.RevisionError) as exc:errors.append({'candidate':str(path),'reason':str(exc)})
    for lawpath in sorted((reports/'law-stable-hub').glob('run-*/report.json'),key=lambda q:q.stat().st_mtime,reverse=True):
        try:
            law=p.json_read(lawpath);docker_hash=p.legacy_docker_receipt(root,native,lawpath,image)
            n=law['stages']['native'];outputs,detail=full_stable_hub(root,n['report_path'],emission,image,historical_law=lawpath,old_pins=law['input_sha256'],current_inputs=r['inputs'])
            matches=[q for q in (reports/'py2bend_docker').glob('run-*/report.json') if fingerprint(q)[1]==docker_hash]
            inc.require(len(matches)==1,'Historical Docker receipt unavailable or ambiguous.')
            outputs['historical_docker']=matches[0];return outputs,detail
        except (OSError,ValueError,TypeError,KeyError,p.RevisionError) as exc:errors.append({'candidate':str(lawpath),'reason':str(exc)})
    raise ValueError('No equivalent retained Stable Hub native build; '+json.dumps(errors[-15:],ensure_ascii=True))


def execute(root,folder,r):
    inc,p,audit,fingerprint=_api();stage=r['stage'];payload=folder/'payload';detail={};files={}
    if stage=='seh_new_laws':
        from . import law_seh
        row=law_seh.run(root,payload,new_laws_only=True,timeout=600)
        inc.require(row.get('source_integrity')=='PASS' and row.get('blockers')==[] and row.get('stages',{}).get('new_laws',{}).get('status')=='SCOPED_LAWS_PASS','SEH new-law stage incomplete.')
        files={'report':payload/'report.json','new_laws':payload/'new_laws/report.json'}
    elif stage=='seh_current':
        from . import proof_current_seh
        row=proof_current_seh.run(root,payload,SimpleNamespace(source_only=False,systematic=True,wsl=False,bend='bend',timeout=600,resume=None,no_monitor=True));files={'report':payload/'report.json'}
    elif stage=='adversarial':
        from . import proof_adversarial_lean as adv
        row=adv.run(root,payload,False,600);inc.require(row.get('kernel_certified') is True and row.get('source_integrity')=='PASS','Adversarial kernel/source integrity failed.');files={'report':payload/'report.json','prior_effects':payload/'prior_effects/report.json'}
    elif stage=='seh_wire':
        from . import law_seh
        row=law_seh.python_wire(payload);files={'report':payload/'report.json'}
    elif stage=='seh_native':
        from . import b01_b02_acceptance as native
        row=native.run(root,payload,timeout=600);entry=row['stages']['actual_seh_service_entry'];binary=payload/'actual_seh/program.bin'
        inc.require(row.get('source_integrity')=='PASS' and row.get('production_promotion') is False and entry.get('status')=='SERVICE_ENTRY_NATIVE_BUILT_NOT_CERTIFIED' and entry.get('binary_sha256')==fingerprint(binary)[1] and entry.get('bend_sha256')==fingerprint(payload/'actual_seh/program.bend')[1],'SEH native receipt/binary mismatch.')
        check_source_pins(root,r,row['deployment_namespace']['original_sha256'])
        files={'report':payload/'report.json','binary':binary,'emission':payload/'actual_seh/program.bend'};detail={'native_compilation_executed':True,'link_executed':True}
    elif stage=='stable-hub_new_laws':
        from . import law_stable_hub
        row=law_stable_hub.new_laws(root,payload,False,600);files={'report':payload/'report.json'}
    elif stage=='stable-hub_source_laws':
        from . import b03_acceptance as b03
        row=b03.run(root,payload,proof_args());inc.require(row.get('stages',{}).get('source_integrity',{}).get('status')=='PASS' and row.get('stages',{}).get('reference_tests',{}).get('status')=='PYTHON_REFERENCE_PASS','Stable Hub proof/source integrity failed.');files={'report':payload/'report.json'}
    elif stage=='stable-hub_emission':
        from . import b03d_compile
        # The incumbent native builder accepts only its canonical B03D directory.
        target=root/'runtime/reports/python3_to_bend2_b03d'/('distribution-'+folder.name)
        row=b03d_compile.run(root,target,source_only=True,without_temporal=True,timeout=600);inc.require(row.get('source_integrity')=='PASS','Stable Hub source-only emission integrity failed.')
        check_source_pins(root,r,row['actual_entry']['source_sha256'])
        inc.require(fingerprint(target/'actual_hub/program.bend')[1]==row['actual_entry']['bend_sha256'],'Current Stable Hub emitted source differs from receipt.')
        files={'report':target/'report.json','emission':target/'actual_hub/program.bend'};detail={'native_compilation_executed':False,'link_executed':False}
    elif stage in ('stable-hub_retain','stable-hub_build'):
        expected={'stable-hub_emission'}|(set(inc.STABLE_HUB_PROOFS) if stage=='stable-hub_build' else set());inc.require(set(r['dependencies'])==expected,'Incomplete Stable Hub build dependencies.')
        deps={name:inc.inspect_stage(root,ref) for name,ref in r['dependencies'].items()}
        inc.require(all(hit['recipe']['stage']==name and hit['recipe']['toolchain']==r['toolchain'] for name,hit in deps.items()),'Stable Hub prerequisite stage differs.')
        emission=deps['stable-hub_emission']['files']['emission']
        if stage=='stable-hub_retain':files,detail=retained_stable_hub(root,emission,r)
        else:
            from . import law_stable_hub, b03v9_certify_and_build as v9
            target=deps['stable-hub_emission']['files']['report'].parent
            code=v9.guest(SimpleNamespace(run=str(root/law_stable_hub.HISTORICAL),resume=None,target_run=str(target),components=3,part_seconds=600,validation_seconds=3600,budget_gib=16,max_declarations=2400,validate_only=False))
            inc.require(code==0,'Incumbent Stable Hub native build did not pass.')
            files,detail=full_stable_hub(root,v9.ACTIVE,emission,r['toolchain']['image_id']);detail.update(native_compilation_executed=True,link_executed=True,native_acceptance='CURRENT_SCOPED_GATES')
        row=p.json_read(files['report'])
    else:raise ValueError('Unknown stage')
    inc.require(row.get('status')==r['expected'],'Expected '+r['expected']+'; observed '+str(row.get('status')))
    return row['status'],{name:inc.output_record(root,path) for name,path in files.items()},detail


def main(argv=None):
    inc,p,_,fingerprint=_api();parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--key',required=True);parser.add_argument('--run-id',required=True);a=parser.parse_args(argv)
    image=os.environ.get('PY2BEND_IMAGE_ID','')
    if sys.platform!='linux' or os.environ.get('PY2BEND_EXECUTION_BACKEND')!='docker-v1' or not p.IMAGE.fullmatch(image):parser.error('Certified Py2Bend Docker stage only.')
    folder=inc.stage_dir(ROOT,a.key,a.run_id);request_path=folder/'request.json';request=p.json_read(request_path);r=request['recipe'];request_hash=fingerprint(request_path)[1]
    if request!={'run_id':a.run_id,'key':a.key,'recipe':r} or inc.key_for(r)!=a.key or r['toolchain']['image_id']!=image:parser.error('Stage request identity mismatch.')
    if (folder/'stage.json').exists() or (folder/'payload').exists():parser.error('Stage run directory has already been used.')
    result={'schema':inc.SCHEMA,'key':a.key,'run_id':a.run_id,'request_sha256':request_hash,'stage':r['stage'],'image_id':image,'production_promotion':False,'status':'RUNNING'}
    atomic_json(folder/'stage.json',result)
    try:
        inc.verify_inputs(ROOT,r);observed,outputs,detail=execute(ROOT,folder,r);inc.verify_inputs(ROOT,r)
        inc.require(fingerprint(request_path)[1]==request_hash,'Stage request changed during execution.')
        proof_outputs=[]
        if r['stage'] in (*inc.STABLE_HUB_PROOFS,'seh_new_laws','seh_current'):
            # Hash retained proof/model inputs and verdicts in the stage's own
            # work tree; volatile resource logs are diagnostic, not authority.
            for path in sorted((folder/'payload').rglob('*')):
                if path.is_file() and path.suffix in ('.lean','.bend','.json') and path.stat().st_size:
                    proof_outputs.append(inc.output_record(ROOT,path))
        result.update(status='PASS',observed=observed,source_integrity='PASS',outputs=outputs,detail=detail,proof_outputs=proof_outputs)
    except Exception as exc:
        result.update(status='BLOCKED',diagnostic=f'{type(exc).__name__}: {exc}')
    atomic_json(folder/'stage.json',result);print('BIN03A4B STAGE_RESULT',r['stage'],result['status'],str(folder/'stage.json'),result.get('diagnostic',''),flush=True)
    if result['status']=='PASS':print('BIN03A4B STAGE_SEAL',a.key,a.run_id,fingerprint(folder/'stage.json')[1],flush=True)
    return 0 if result['status']=='PASS' else 2


if __name__=='__main__':raise SystemExit(main())
