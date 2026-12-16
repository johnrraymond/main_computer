"""Source-only retained executable audit. Never compile, link, publish or admit.

This diagnostic is deliberately separate from the freshness cache. Comparing
current Bend and runtime/partition recipes establishes input equivalence, not
historical coverage of every proof/test or whole-service certification.
"""
from __future__ import annotations
import json
from pathlib import Path
import uuid
from . import native_preparation as p
from .binaries import atomic_write, fingerprint, raw_manifest
from .service import RevisionError


def reason(exc):
    return {'code':getattr(exc,'code',type(exc).__name__),'reason':str(exc)}


def compare_emission(current,old,expected):
    a=fingerprint(current);b=fingerprint(old)
    if b[1]!=expected:raise ValueError('Retained emitted program does not match its historical SHA-256.')
    # SHA-256 and byte count bind raw emitted bytes, not normalized text.
    return {'status':'BYTE_IDENTICAL' if a==b else 'EMITTED_SOURCE_CHANGED',
            'current_sha256':a[1],'retained_sha256':b[1],
            'current_bytes':a[0],'retained_bytes':b[0]}


def emit_current(root,name,folder):
    if name=='stable-hub':
        from tools.python3_to_bend2 import b03d_compile
        row=b03d_compile.run(root,folder,source_only=True,without_temporal=True)
        if row.get('status')!='SERVICE_ENTRY_EMITTED_NOT_CERTIFIED' or row.get('source_integrity')!='PASS':
            raise ValueError('Source-only Stable Hub emission failed: '+str(row.get('actual_entry',{}).get('diagnostic',row.get('status'))))
        return folder/'actual_hub/program.bend',row['actual_entry']
    if name!='seh':raise ValueError('No native source-emission adapter for '+name)
    from tools.python3_to_bend2.deployment import stage_seh,SEH_ENTRY
    from tools.python3_to_bend2.service_objects_gate import project_attempt
    with stage_seh(root) as (staged,manifest,check):
        row=project_attempt(staged,SEH_ENTRY,folder/'actual_seh',service_entry=True,source_only=True)
        check()
    if row.get('status')!='SERVICE_ENTRY_EMITTED_NOT_CERTIFIED':
        raise ValueError('Source-only SEH emission failed: '+str(row.get('diagnostic',row.get('status'))))
    return folder/'actual_seh/program.bend',row


def stage_summary(law):
    return {k:{'status':v.get('status'),'expected':v.get('expected'),
               **({'diagnostic':v['diagnostic']} if v.get('diagnostic') else {})}
            for k,v in law.get('stages',{}).items() if isinstance(v,dict)}


def check_stable_hub_components(root,fullpath,full,source,image):
    """Use incumbent structural verifier; bind retained objects to recipes.

    Not a new linker or a proof of machine-code refinement. Hash only retained
    artifacts, never invoke a toolchain executable.
    """
    from tools.python3_to_bend2 import b03v6_blocker_smoke as v6
    folder=fullpath.parent/'full';manifest_path=folder/'manifest.json'
    manifest=p.json_read(manifest_path)
    if fingerprint(manifest_path)[1]!=full['stages']['FULL_CLOSURE']['manifest_sha256']:
        raise ValueError('Historical partition manifest hash differs.')
    v6.verify_plan(folder,source.read_bytes().decode('utf-8'),manifest)
    row=full['stages']['FULL_BINARY'];parts=row['parts'];expected_ids={str(x['id']) for x in manifest['parts']}
    if set(parts)!=expected_ids:raise ValueError('Retained part coverage differs from partition manifest.')
    compilers=set();emitters=set();count=0
    for part in manifest['parts']:
        i=part['id'];record=parts[str(i)];recipe=record['recipe'];d=folder/f'part{i:03}'
        if (record.get('status')!='PASS' or recipe.get('image_id')!=image
            or recipe.get('source_sha256')!=part['source_sha256'] or recipe.get('asset_sha256')!=part['asset_sha256']
            or recipe.get('part_id')!=i or recipe.get('flags')!=['-std=c11','-O0','-fno-lto','-c']):
            raise ValueError('Retained component recipe differs: '+str(i))
        for field in ('bend','cc','localizer'):
            if not isinstance(recipe.get(field),str) or not p.DIGEST.fullmatch(recipe[field]):raise ValueError('Missing component tool identity: '+str(i))
        for filename,h in {'program.bend':part['source_sha256'],**part['asset_sha256'],'program.c':record['c_sha256'],'part.o':record['object']['sha256']}.items():
            path=d/filename
            if Path(filename).name!=filename or not path.resolve().is_relative_to(d.resolve()) or fingerprint(path)[1]!=h:
                raise ValueError('Retained component bytes differ: '+str(i)+'/'+filename)
        compilers.add((recipe['bend'],recipe['cc'],recipe['localizer']))
        if 'native_emitter' in recipe:
            certpath=p.report_path(root,record['emitter_validation_report']);cert=p.json_read(certpath)
            if cert.get('status')!='PAIRED_BYTE_IDENTICAL_SCOPE_PASS' or cert.get('identity')!=recipe['native_emitter'] or cert.get('production_promotion') is not False:
                raise ValueError('Retained optimized-emitter certificate differs: '+str(i))
            if 'historical_certification' in cert:
                parent=p.report_path(root,cert['historical_certification'])
                if fingerprint(parent)[1]!=cert['historical_certification_sha256'] or p.json_read(parent).get('status')!='PAIRED_BYTE_IDENTICAL_SCOPE_PASS':raise ValueError('Historical optimized-emitter certificate differs: '+str(i))
        emitters.add(json.dumps(recipe.get('native_emitter','stock'),sort_keys=True));count+=1
    if fingerprint(folder/'driver.c')[1]!=manifest['driver_sha256'] or fingerprint(folder/'driver.o')[1]!=row['driver_object']['sha256']:
        raise ValueError('Retained driver differs.')
    if fingerprint(folder/'linked.bin')[1]!=row['linked']['sha256']:
        raise ValueError('Retained linked ELF differs.')
    if len(compilers)!=1:raise ValueError('Inconsistent retained stock tool identities.')
    return {'status':'RETAINED_RECIPES_AND_BYTES_MATCH','parts_checked':count,'image_id':image,
            'recorded_stock_tools':[dict(zip(('bend','clang','objcopy'),x)) for x in sorted(compilers)],
            'recorded_emitter_recipes':[json.loads(x) for x in sorted(emitters)],
            'scope':'Current partition/runtime recipes and recorded retained bytes; not a new compiler execution or service proof.'}


def classify_gaps(paths):
    # Classification is diagnostic, not a permission to omit fingerprints.
    from tools.python3_to_bend2.b03_acceptance import REFERENCE_TESTS
    groups={'reference_tests':[],'other_proof_or_fixture_inputs':[],'deployment_or_runtime_configuration':[],'other_inputs':[]}
    for rel in paths:
        if rel in REFERENCE_TESTS:kind='reference_tests'
        elif rel.startswith('tests/') or '/proof_examples/' in rel or '/proof' in rel:kind='other_proof_or_fixture_inputs'
        elif rel.startswith('deploy/') or rel.startswith('Dockerfile') or rel.startswith('main_computer/config/') or rel in ('.dockerignore','pyproject.toml','run-stable-hub.py'):kind='deployment_or_runtime_configuration'
        else:kind='other_inputs'
        groups[kind].append(rel)
    return groups


def audit_standalone_seh(root,path,current):
    row=p.json_read(path);out={'report':path.relative_to(root).as_posix(),
         'native_status':row.get('status'),'native_stages':stage_summary(row),
         'admission':'DIAGNOSTIC_ONLY_NO_FULL_LAW_DOCKER_BINDING'}
    try:
        entry=row['stages']['actual_seh_service_entry'];binary=path.parent/'actual_seh/program.bin'
        size,digest=fingerprint(binary)
        if entry.get('status')!='SERVICE_ENTRY_NATIVE_BUILT_NOT_CERTIFIED' or digest!=entry['binary_sha256']:
            raise ValueError('Standalone SEH service ELF receipt does not match.')
        p.verify_blob(binary,{'size':size,'blob_sha256':digest,'platform':p.PLATFORM})
        out['binary_sha256']=digest
        out['emission']=compare_emission(current,path.parent/'actual_seh/program.bend',entry['bend_sha256'])
    except (OSError,ValueError,TypeError,KeyError,RevisionError) as exc:out['emission']={'status':'NOT_ESTABLISHED',**reason(exc)}
    return out


def audit_candidate(root,native,lawpath,current,toolchain):
    law=p.json_read(lawpath);out={'report':lawpath.relative_to(root).as_posix(),
        'law_status':law.get('status'),'source_integrity':law.get('source_integrity'),
        'not_executed':law.get('not_executed',[]),'stages':stage_summary(law),
        'blockers':law.get('blockers',[]),'production_promotion':False}
    try:
        # Inspect the native subreceipt even when outer proof campaign was
        # partial. It remains diagnostic until full admission succeeds.
        if native.name=='seh':
            nativepath=p.report_path(root,lawpath.parent/'native/report.json');full=p.json_read(nativepath)
            entry=full['stages']['actual_seh_service_entry'];old=nativepath.parent/'actual_seh/program.bend'
            binary=nativepath.parent/'actual_seh/program.bin';expected=entry['binary_sha256']
        else:
            n=law['stages']['native'];v9=p.json_read(p.report_path(root,n['report_path']))
            target=p.report_path(root,v9['target_run']);entry=p.json_read(target/'report.json')['actual_entry']
            old=target/'actual_hub/program.bend';nativepath=p.report_path(root,v9['full_build_report']);full=p.json_read(nativepath)
            binary=nativepath.parent/'full/linked.bin';expected=full['stages']['FULL_BINARY']['linked']['sha256']
            out['native_stages']=stage_summary(full)
        out['native_status']=full.get('status');out['binary_sha256']=fingerprint(binary)[1]
        if out['binary_sha256']!=expected:raise ValueError('Retained ELF differs from recorded hash.')
        p.verify_blob(binary,{'size':binary.stat().st_size,'blob_sha256':expected,'platform':p.PLATFORM})
        out['emission']=compare_emission(current,old,entry['bend_sha256'])
        if native.name=='stable-hub' and out['emission']['status']=='BYTE_IDENTICAL':
            try:out['components']=check_stable_hub_components(root,nativepath,full,current,toolchain['image_id'])
            except (OSError,ValueError,TypeError,KeyError,RevisionError) as exc:out['components']={'status':'NOT_ESTABLISHED',**reason(exc)}
        elif native.name=='seh':
            out['components']={'status':'NOT_ESTABLISHED','reason':'SEH native runtime recipe not independently reconstructed by this audit.'}
    except (OSError,ValueError,TypeError,KeyError,RevisionError) as exc:out['emission']={'status':'NOT_ESTABLISHED',**reason(exc)}
    try:
        out['docker_receipt_sha256']=p.legacy_docker_receipt(root,native,lawpath,toolchain['image_id'])
    except (OSError,ValueError,TypeError,KeyError,RevisionError) as exc:out['docker_receipt']={'status':'NOT_ESTABLISHED',**reason(exc)}
    return out


def audit(preparation):
    root=preparation.root
    # Read-only w.r.t. repository and publication; snapshot pre/post guards.
    snapshot,targets=p.source_snapshot(root,details=True);toolchain=p.certified_toolchain(root)
    folder=preparation.reports/'retained-audits'/('run-'+uuid.uuid4().hex)
    folder.mkdir(parents=True,exist_ok=False)
    result={'status':'AUDIT_RUNNING','production_promotion':False,'native_compilation_executed':False,
            'link_executed':False,'proof_gates_executed':False,'adoption_receipts_written':False,
            **snapshot,'toolchain':toolchain,'artifacts':{},'audit_report':str(folder/'report.json')}
    def save():atomic_write(folder/'report.json',raw_manifest(result))
    save()
    for native in p.REGISTRY:
        inputs=targets[native.name];snap=p.target_snapshot(snapshot,inputs)
        hit=preparation.cached(native,snap,toolchain,inputs)
        candidate,diagnostics=(None,[]) if hit else preparation.candidates(native,snap,inputs,toolchain)
        entry={'admission':'CURRENT' if hit else 'ADOPTABLE' if candidate else 'NOT_ADMITTED','historical_adoption':diagnostics,'candidates':[],'standalone_native_candidates':[]}
        for d in diagnostics:
            if 'missing_fingerprints' in d:d['fingerprint_gaps']=classify_gaps(d['missing_fingerprints'])
        result['artifacts'][native.name]=entry;save()
        if hit or candidate:continue
        paths=sorted((root/'runtime/reports'/('law-'+native.name)).glob('run-*/report.json'))
        standalone=sorted((root/'runtime/reports/python3_to_bend2_b01_b02').glob('*/report.json')) if native.name=='seh' else []
        if not paths and not standalone:continue
        print('BIN03A4A SOURCE_ONLY_EMISSION',native.name,flush=True)
        try:source,current=emit_current(root,native.name,folder/native.name)
        except (OSError,ValueError,TypeError,KeyError,RevisionError) as exc:
            entry['source_only']={'status':'NOT_ESTABLISHED',**reason(exc)};save();continue
        entry['source_only']={'status':current['status'],'bend_sha256':fingerprint(source)[1],'source_sha256':current.get('source_sha256',{})}
        for lawpath in paths:
            print('BIN03A4A RETAINED_RECEIPT',native.name,lawpath.parent.name,flush=True)
            try:entry['candidates'].append(audit_candidate(root,native,lawpath,source,toolchain))
            except (OSError,ValueError,TypeError,KeyError,RevisionError) as exc:entry['candidates'].append({'report':str(lawpath),'status':'NOT_ESTABLISHED',**reason(exc)})
            save()
        for path in standalone:
            try:entry['standalone_native_candidates'].append(audit_standalone_seh(root,path,source))
            except (OSError,ValueError,TypeError,KeyError,RevisionError) as exc:entry['standalone_native_candidates'].append({'report':str(path),'status':'NOT_ESTABLISHED',**reason(exc)})
            save()
        observed=entry['candidates']+entry['standalone_native_candidates']
        if any(x.get('emission',{}).get('status')=='BYTE_IDENTICAL' and x.get('components',{}).get('status')=='RETAINED_RECIPES_AND_BYTES_MATCH' and x.get('docker_receipt_sha256') for x in observed):
            entry['next_action']='RESOLVE_PROOF_ADMISSION_GAPS_BEFORE_ELF_REBUILD'
        elif any(x.get('emission',{}).get('status')=='BYTE_IDENTICAL' for x in observed):
            entry['next_action']='RESOLVE_RUNTIME_OR_PROOF_PROVENANCE_BEFORE_ELF_REBUILD'
        elif any(x.get('emission',{}).get('status')=='EMITTED_SOURCE_CHANGED' for x in observed):
            entry['next_action']='COMPARE_COMPONENT_RECIPES_BEFORE_SELECTIVE_REBUILD'
        else:entry['next_action']='LOCATE_RETAINED_NATIVE_EVIDENCE'
        save()
    if p.source_snapshot(root)!=snapshot or p.certified_toolchain(root)!=toolchain:
        result['status']='AUDIT_SOURCE_OR_TOOLCHAIN_CHANGED';save();p.refuse('PREPARATION_SOURCE_CHANGED','Source/toolchain changed during retained audit.')
    result['status']='RETAINED_AUDIT_COMPLETE';save();return result
