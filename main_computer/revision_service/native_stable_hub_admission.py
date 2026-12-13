"""BIN06C: admit the selected *retained bytes*, for scoped native testing only.
No compilation, relink, current proof promotion, SEH release admission or staging.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path

from . import native_preparation as p
from . import native_fingerprint_review as review
from .binaries import atomic_write, fingerprint, raw_manifest
from tools import native_distribution_fingerprint_audit as audit

RECEIPT = Path('runtime/reports/native-distribution/retained-stable-hub/admission.json')
STATUS = 'BIN06C_STABLE_HUB_RETAINED_SCOPED_ADMITTED'
SCOPE = 'scoped-native-testing-only'
# Exact known reviewed paths. These are not wildcard exemptions for future input.
SHARED = {
    'tools/__init__.py': 'Package initializer (source snapshot bound; generated Bend identical).',
    'tools/python3_to_bend2/consolidation_baseline.json': 'Consolidation acceptance reference data, not a historical source pin.',
    'tools/python3_to_bend2/consolidation_required.json': 'Consolidation acceptance requirements, not a historical source pin.',
    'tools/python3_to_bend2/partition_affinity_profile.json': 'Partition planning input: retained partition recipes and original objects checked; current profile not a historical pin.',
    'tools/python3_to_bend2/patches/B03E-validation.json': 'Historical compiler patch validation record; not proof of current patch execution.',
    'tools/python3_to_bend2/patches/B03E2-validation.json': 'Historical compiler patch validation record; not proof of current patch execution.',
    'tools/seh_control/git_deployment.py': 'SEH deployment authority; original release review deferred to BIN06D.',
    'tools/seh_lifetime_certify.py': 'SEH proof/qualification authority; current coverage not certified by this Stable Hub admission.',
}


def require(ok, msg):
    if not ok:
        p.refuse('PREPARATION_STABLE_HUB_ADMISSION_REFUSED', msg)


def pair_receipt(root, path, digest, build, candidate, marker):
    """Verify both arms and the exact recorded peer manifests, without running them."""
    a, observed = audit.read_report(root, path, digest)
    require(a['status']==marker and a['build_sha256']==build and (a['bytes'],a['sha256'])==candidate
            and a['source_sha256']==audit.PACKED and a['production_promotion'] is a['publication'] is False
            and a['gate_comparison']=={k:{'candidate':'PASS','reference':'PASS'} for k in audit.GATES}, 'Two-arm receipt identity mismatch: '+str(path))
    witnesses = []
    for arm, identity in [('reference',(118331472,audit.PACKED)),('candidate',candidate)]:
        r=a['arms'][arm]; gate=r['gate']; guest=gate['guest']; provenance=r['artifact_provenance']
        assets={'slh-linux-x86_64':list(identity),'seh-linux-x86_64':list(audit.SEH)}
        require(r['status']==gate['status']==guest['status']=='PASS' and guest['lane']=='combined'
                and gate['image']==a['image'] and gate['network']=='none' and all(gate[k]==0 for k in ('exit','cleanup_exit','report_copy_exit'))
                and r['assets']==guest['release_assets']==assets and guest['artifact_provenance']==provenance
                and guest['executable_sha256']=={'slh':identity[1],'seh':audit.SEH[1]}
                and set(guest['gates'])==audit.GATES and all(g['status']=='PASS' for g in guest['gates'].values()), 'Recorded native arm differs: '+arm)
        manifest, mh=audit.read_report(root,Path(path).parent/arm/'inputs/input-manifest.json',r['inputs']['input_manifest_sha256'])
        require(manifest['release_assets']==assets and manifest['artifact_provenance']==provenance
                and manifest['source_revision']==r['inputs']['source_revision'], 'Peer manifest differs: '+arm)
        peer={k:manifest[k] for k in ('source_revision','source_and_peer_sha256')}
        require(len(peer['source_and_peer_sha256'])==r['inputs']['files'], 'Peer manifest count differs')
        witnesses.append(peer)
    require(witnesses[0]==witnesses[1] and hashlib.sha256(json.dumps(witnesses[0],sort_keys=True,separators=(',',':')).encode()).hexdigest()==a['peer_witness_sha256'], 'Two-arm peer witness differs')
    return {'receipt':Path(path).as_posix(),'sha256':observed,'gates':sorted(audit.GATES),'peer_witness_sha256':a['peer_witness_sha256']}


def object_inventory(root, rows, expected, checkpoint, original, folder):
    """Use established checkpoint validation and verify final link input identities."""
    chosen=dict(original); seen=set()
    for row in rows:
        i=row['partition']; require(type(i) is int and i in original and i not in seen,'Duplicate/unknown partition')
        seen.add(i); part=folder/f'part{i:03}'
        audit.read_report(root,part/'report.json',row['report_sha256'])
        r=checkpoint(part,i)
        require(r['status']==row['status'],'Partition checkpoint status differs')
        if r['status']=='ADMITTED_OBJECT':
            candidate=r['candidate_object']; obj=p.report_path(root,part/'part.o')
            require(fingerprint(obj)==(candidate['bytes'],candidate['sha256']),'Candidate object differs')
            chosen[i]=obj
    require(seen==set(range(61)),'Incomplete partition inventory')
    actual={str(i):dict(zip(('bytes','sha256'),fingerprint(obj))) for i,obj in chosen.items()}
    require(actual==expected,'Final linked object inventory differs')
    return chosen


def lineage(root):
    # These existing authority/checkpoint functions parse retained files only.
    # Do not call verified_link (requires guest), build, accept, or link.
    from tools.python3_to_bend2 import elf04_accounting as q, elf05_metadata as m, elf06_consolidation as pack
    from tools.python3_to_bend2 import elf07e_campaign as e, elf07f_correlated as f
    _, auth=pack.packed_authority(root)
    fb,_=audit.read_report(root,audit.F/'report.json',audit.F_BUILD)
    eb,_=audit.read_report(root,audit.E/'report.json',audit.E_BUILD)
    require(auth==fb['identity']['authority']==eb['identity']['authority'],'Packed/optimized authority differs')
    identity, prior, erows, census, _=f.identity_for(root,auth,f.PRIOR)
    require(identity==fb['identity'] and prior==eb,'F/E/D2/census identity differs')
    require(fb['schema']==f.SCHEMA and fb['status']==f.LINKED and fb['completed_partitions']==61 and fb['admitted_partitions']==60 and fb['phase']=='COMPLETE' and fb['release_candidate'] is False,'Selected F campaign incomplete')
    # Every original -Oz object is independently bound by the pinned census;
    # F's final object vector is then reconstructed from E/F checkpoints.
    oz=root/'runtime/reports/elf03b'/q.CAMPAIGN/'Oz'; original={}
    for row in census['partitions']:
        i=row['partition']; require(type(i) is int and i in range(61) and i not in original,'Invalid original optimized partition')
        original[i]=q.verify(p.report_path(root,oz/f'part{i:03}/part.o'),row['object_sha256'])
    require(set(original)==set(range(61)),'Incomplete optimized object inventory')
    chosen=f.prior_objects(root,original,f.PRIOR,erows)
    final=object_inventory(root,fb['partitions'],fb['objects'],lambda part,i:f.checkpoint(part,identity,i,erows[i]),chosen,root/audit.F)
    require(all(final[i]==root/audit.F/f'part{i:03}/part.o' for i in range(1,61)) and final[0]==original[0],'Unexpected final F object selection')
    # Check the recorded link actually names these objects in order, and the
    # already-verified original driver. Do not recreate the linker output.
    driver=root/m.ORIGINAL_FULL/'driver.o'
    def guest_path(path): return '/workspace/'+path.relative_to(root).as_posix()
    expected=['/usr/bin/clang-19','-fno-lto',guest_path(driver)]+[guest_path(final[i]) for i in range(61)]+['-lpthread','-lm','-ldl','-Wl,-z,pack-relative-relocs','-o']
    require(fb['link'][:-1]==expected and fb['link'][-1].startswith('/workspace/'+audit.F.as_posix()+'/link-attempts/') and fb['link'][-1].endswith('/slh-linux-x86_64-unstripped'),'Final link recipe differs')
    dest=p.report_path(root,audit.F/'slh-linux-x86_64'); a,z=fb['baseline'],fb['candidate']
    require(fingerprint(dest)==audit.SELECTED and m.measure(dest)==z and a==eb['candidate']
            and a['bytes']-z['bytes']==fb['saved_bytes']>0 and a['security']==z['security']
            and a['relocations']['relative_total']==z['relocations']['relative_total']
            and a['relocations']['rela_types']==z['relocations']['rela_types'] and z['unwind']['gnu_eh_frame_segment'],'Final accounting/ELF contract differs')
    prior=identity['prior']; epath=audit.E/'acceptance'/prior['acceptance_run']/'report.json'
    pilot=identity['e_identity']['pilot']
    dp=pair_receipt(root,Path(e.d.BASE)/e.PILOT/'acceptance'/e.PILOT_ACCEPT/'report.json',pilot['acceptance_sha256'],pilot['build_sha256'],(pilot['bytes'],pilot['sha256']),'ELF07D_EXPERIMENT_REQUESTED_GATES_PASS')
    ep=pair_receipt(root,epath,prior['acceptance_sha256'],audit.E_BUILD,(f.PRIOR_SIZE,f.PRIOR_SHA),e.PASS)
    fp=pair_receipt(root,audit.F_ACCEPT,audit.F_ACCEPT_SHA,audit.F_BUILD,audit.SELECTED,f.PASS)
    return {'optimized_authority':auth,'pilot':identity['e_identity']['pilot'],'census':identity['e_identity']['census'],
            'e_build_sha256':audit.E_BUILD,'f_build_sha256':audit.F_BUILD,'d2_acceptance':dp,'e_acceptance':ep,'f_acceptance':fp,
            'original_optimized_objects_verified':61,'e_checkpoints_verified':61,'f_checkpoints_verified':61,
            'final_link_object_vector_verified':True,'final_elf':z}


def scope_review(root, reviewed):
    """Separate exact-byte eligibility from unavailable wider qualification.

    Missing historical source hashes are never filled with current hashes.
    All paths remain bound to B2's exact reviewed source snapshot.
    """
    from main_computer.contract_config import load_contract_config
    result=[]; shared=set(); runtime=set()
    for row in reviewed['missing_original_pins']:
        d=row['disposition']; rel=row['path']; item=dict(row)
        if d=='HISTORICAL_COMPILER_PIN_UNRECORDED':
            require(rel==audit.COMPILER+'elf03b_campaign.py','Unexpected compiler pin gap')
            item.update(adjudication='RETAINED_OUTPUT_LINEAGE_ONLY', limitation='Historical compiler driver script hash unknown; no reproducibility or historical script identity claim.')
        elif d=='SHARED_INPUT_REVIEW_REQUIRED':
            require(rel in SHARED,'Unadjudicated shared input: '+rel);shared.add(rel)
            item.update(adjudication='SNAPSHOT_BOUND_SCOPE_LIMITED',limitation=SHARED[rel])
        elif d=='RUNTIME_CONFIGURATION_REVIEW_REQUIRED':
            network=Path(rel).name.removesuffix('_contracts.json')
            require(network in ('dev','mainnet','testnet') and rel==f'main_computer/config/{network}_contracts.json','Unexpected runtime configuration')
            loaded,_=load_contract_config(network,repo_root=root,required=True)
            require(loaded.resolve()==(root/rel).resolve() and fingerprint(loaded)[1]==row['current_sha256'],'Runtime configuration differs')
            runtime.add(network);item.update(adjudication='CURRENT_SCHEMA_VALID_RUNTIME_ONLY',limitation='Not historical pin or paid/settlement/deployed-address validation.')
        elif d=='QUALIFICATION_COVERAGE_REVIEW_REQUIRED':
            item.update(adjudication='NOT_EXECUTABLE_PROVENANCE_SCOPE',limitation='Current proof/fixture/test coverage not asserted by retained eight-gate admission.')
        elif d=='SEH_DEPLOYMENT_REVIEW_REQUIRED':
            item.update(adjudication='DEFERRED_BIN06D',limitation='Original SEH release/deployment evidence is a separate gate.')
        elif d in ('CERTIFIED_CONTEXT_BOUND_NOT_ORIGINAL_PIN','NONSELECTED_RESEARCH_REVIEWED','SELECTED_LINEAGE_PIN_MATCH'):
            item.update(adjudication=d)
        else: require(False,'Unrecognized disposition: '+d)
        result.append(item)
    require(shared==set(SHARED) and runtime=={'dev','mainnet','testnet'},'Reviewed shared/configuration membership differs')
    return result


def evaluate(root,snapshot,inputs,toolchain):
    root=Path(root).resolve()
    reviewed=review.review(root,snapshot,inputs,toolchain)
    evidence=lineage(root)
    gaps=scope_review(root,reviewed)
    end,targets=p.source_snapshot(root,details=True)
    require(end==snapshot and targets['stable-hub']==inputs and p.certified_toolchain(root)==toolchain,'Source/toolchain changed during admission')
    require(audit.read_report(root,review.AUDIT_REPORT)[1]==reviewed['audit_sha256'] and fingerprint(p.report_path(root,audit.F/'slh-linux-x86_64'))==audit.SELECTED,'Selected review or executable changed')
    return {'schema':'mc.native-distribution.retained-stable-hub-admission.v1','status':STATUS,'admission':SCOPE,'service':'stable-hub','entry':p.SERVICE_ENTRIES['stable-hub'],
            'source_revision':snapshot['source_revision'],'input_sha256':snapshot['input_sha256'],'input_count':snapshot['input_count'],
            'toolchain':toolchain,'audit_sha256':reviewed['audit_sha256'],'source_correspondence':reviewed['source_correspondence'],
            'executable':{'path':(audit.F/'slh-linux-x86_64').as_posix(),'bytes':audit.SELECTED[0],'sha256':audit.SELECTED[1]},
            'lineage':evidence,'gap_adjudication':gaps,'historical_compiler_pin':'UNRECORDED_NOT_RECONSTRUCTED',
            'remaining':['Original SEH release and pair admission (BIN06D)','Broader current proof/test coverage not established','Runtime/deployment configuration operational qualification not established','Temporal, organization TLS, paid settlement and production endurance not qualified','Exact historical compiler-script identity not recorded'],
            'native_compilation_executed':False,'link_executed':False,'proof_gates_executed':False,'production_promotion':False,'publication':False}


def receipt_matches(root,saved,current):
    # The commit of admission tooling or documentation can move HEAD without
    # changing the native input snapshot. Preserve the original recorded HEAD;
    # do not falsely describe it as the current commit.
    require(p.OID.fullmatch(saved.get('source_revision','')) is not None and
            p.git(root,'cat-file','-t',saved['source_revision'],check=False).stdout.strip()==b'commit',
            'Recorded admission source revision missing')
    require({k:v for k,v in saved.items() if k!='source_revision'}==
            {k:v for k,v in current.items() if k!='source_revision'},'Retained admission evidence differs')


def admit(service):
    root=service.root
    with p.preparation_lock(root):
        snapshot,targets=p.source_snapshot(root,details=True);tc=p.certified_toolchain(root)
        result=evaluate(root,snapshot,targets['stable-hub'],tc)
        path=p.report_path(root,RECEIPT)
        if path.exists():
            receipt_matches(root,p.json_read(path),result)
        else: atomic_write(path,raw_manifest(result))
        return {'status':STATUS,'admission':SCOPE,'admission_receipt':RECEIPT.as_posix(),'receipt_sha256':fingerprint(path)[1],
                'executable':result['executable'],'source_correspondence':result['source_correspondence'],'remaining':result['remaining'],
                'native_compilation_executed':False,'publication':False,'production_promotion':False}


def verify(root,snapshot,inputs,toolchain,*,receipt=RECEIPT):
    path=p.report_path(root,receipt); before=fingerprint(path); saved=p.json_read(path)
    receipt_matches(root,saved,evaluate(root,snapshot,inputs,toolchain))
    require(fingerprint(path)==before,'Retained admission receipt changed while verifying')
    return {'status':STATUS,'admission':SCOPE,'admission_receipt':path.relative_to(Path(root).resolve()).as_posix(),'receipt_sha256':before[1],
            'executable':saved['executable'],'remaining':saved['remaining']}


def artifact(root,native,snapshot,inputs,toolchain,receipt):
    """Trusted adapter: validated receipt to common retained artifact contract."""
    require(native.name=='stable-hub' and native.entry==p.SERVICE_ENTRIES['stable-hub'],'Stable Hub receipt cannot admit another service')
    reviewed=verify(root,snapshot,inputs,toolchain,receipt=receipt)
    saved=p.json_read(p.report_path(root,receipt))
    require(fingerprint(p.report_path(root,receipt))[1]==reviewed['receipt_sha256'], 'Admission receipt changed')
    exe=reviewed['executable']
    binary=p.report_path(root,exe['path'])
    evidence={'schema':'mc.native-distribution.retained-evidence.v1','name':native.name,'entry':native.entry,
              'status':STATUS,'admission':SCOPE,'production_promotion':False,
              'blob_sha256':exe['sha256'],'size':exe['bytes'],
              'admission_receipt_sha256':reviewed['receipt_sha256'],
              'source_correspondence':saved['source_correspondence'],
              'image_id':toolchain['image_id'],
              'acceptance_sha256':saved['lineage']['f_acceptance']['sha256'],
              'gates':saved['lineage']['f_acceptance']['gates'],
              'qualified_peer':{'name':'seh','size':audit.SEH[0],'blob_sha256':audit.SEH[1]},
              'remaining':saved['remaining']}
    return saved['source_revision'],binary,evidence
