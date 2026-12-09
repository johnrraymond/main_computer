"""Plan/build/test a local SLH candidate. Never publish or change the receiver."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re
import shutil
import uuid

from . import run as lab
from main_computer.revision_service import native_incremental as inc
from tools.python3_to_bend2 import docker_toolchain as docker

ROOT=lab.ROOT
BASE='runtime/reports/native-managed/candidates'
MODULE='slh_local_candidate'
SCHEMA='mc.native-managed.slh-local-candidate.v1'
BUILT='LOCAL_ELF_BUILT_NOT_SERVICE_CERTIFIED'
MSK_DIAGNOSTIC='MSK_EXTENDED_DEADLINE_180S_NOT_CERTIFICATION'
DIAGNOSTIC_PASS='LOCAL_CANDIDATE_EXTENDED_DEADLINE_DIAGNOSTIC_PASS_NOT_CERTIFIED'


def folder_for(root,run_id):
    lab.require(re.fullmatch(r'[a-f0-9]{32}',run_id),'Invalid candidate run ID')
    base=root/BASE;folder=base/run_id
    lab.require(not base.is_symlink() and not folder.is_symlink() and folder.resolve().is_relative_to(root.resolve()),'Unsafe candidate path')
    return folder


def args_for(action,run_id):return [action,'--run-id',run_id]


def read(path):return json.loads(path.read_bytes())


def sealed_report(root,run_id,action):
    folder=folder_for(root,run_id);path=folder/'report.json';row=read(path)
    expected=BUILT if action=='build' else 'PLAN_VERIFIED_NO_COMPILATION'
    lab.require(row.get('schema')==SCHEMA and row.get('run_id')==run_id and row.get('action')==action and row.get('status')==expected and row.get('production_promotion') is False and row.get('publication') is False,'Candidate build/plan receipt not successful')
    matches=[];expected_args=args_for(action,run_id)
    for receipt in (root/'runtime/reports/py2bend_docker').glob('run-*/report.json'):
        try:r=read(receipt)
        except (OSError,ValueError):continue
        if r.get('module')==MODULE and r.get('arguments')==expected_args:matches.append((receipt,r))
    lab.require(len(matches)==1,'Missing or ambiguous local candidate Docker receipt')
    receipt,r=matches[0];g=r.get('guest',{});state=r.get('container_state',{})
    lab.require(r.get('status')=='COMMAND_PASS' and r.get('image_id')==row.get('image_id') and r.get('production_promotion') is False and g.get('status')=='COMMAND_EXITED' and g.get('module')==MODULE and g.get('args')==expected_args and g.get('image_id')==row.get('image_id') and g.get('exit_code')==0 and state.get('ExitCode')==0 and state.get('OOMKilled') is False,'Compiler Docker execution not admitted')
    seal='SLH LOCAL SEAL '+run_id+' '+lab.fingerprint(path)[1]
    with (receipt.parent/'console.log').open(encoding='utf8',errors='replace') as f:
        lab.require(sum(line.rstrip('\r\n')==seal for line in f)==1,'Local candidate report seal mismatch')
    plan=read(inc.output_path(root,row['plan']))
    lab.require(plan.get('image_id')==row['image_id'] and plan.get('historical_elf')==lab.ASSETS['slh-linux-x86_64'][1] and plan.get('rebuild')==[0] and plan.get('reuse_count')==len(plan['parts'])-1,'Candidate plan scope mismatch')
    if action=='build':
        lab.require(row.get('rebuilt')==1 and row.get('reused')==plan['reuse_count'] and row.get('linked_objects')==len(plan['parts']) and row.get('missing_component_control',{}).get('exit') not in (None,0),'Candidate link evidence incomplete')
        inc.output_path(root,row['candidate']);inc.output_path(root,row['root_object'])
    return row,plan,inc.output_record(root,receipt)


def build(action,run_id):
    lab.require(not folder_for(ROOT,run_id).exists(),'Run ID already used; use a new ID for compilation')
    image=docker.certified_image(ROOT,'docker',docker.IMAGE)
    # The incumbent runner supplies a read-only checkout, isolated network and
    # reports-only write mount. Preflight refuses a missing certified image.
    code=docker.main(['--memory','20g','--cpus','2','run','module',MODULE,*args_for(action,run_id)])
    lab.require(code==0,'Compiler campaign failed; inspect candidate and Docker reports')
    row,plan,_=sealed_report(ROOT,run_id,action)
    lab.require(row['image_id']==image,'Certified image changed during the campaign')
    print('SLH CANDIDATE',run_id,row['status'],'rebuild',plan['rebuild'],'reuse',plan['reuse_count'],flush=True)
    return row


def local_assets(root,folder,row):
    candidate=inc.output_path(root,row['candidate'])
    lab.require(candidate==folder/'artifacts/slh-linux-x86_64','Unexpected local candidate artifact path')
    lab.require(row['candidate']['sha256']!=lab.ASSETS['slh-linux-x86_64'][1],'Published failing SLH substituted')
    return candidate,pinned_seh(root)


def pinned_seh(root):
    # Read the existing, pinned lab cache directly; no receiver initialization,
    # remote discovery, policy write, or GitHub request is performed.
    cache=root/'runtime/reports/native-managed'/lab.TAG/'receiver-state/binary-revisions/official/releases'/lab.DIGEST
    seh=cache/'seh-linux-x86_64'
    lab.require(not seh.is_symlink() and seh.is_file() and lab.fingerprint(seh)==lab.ASSETS[seh.name],'Verified published SEH cache missing or changed; run receiver separately')
    return seh


def stage_pair(dest,candidate,seh,*,candidate_name=None):
    dest.mkdir()
    # Use a read-only Docker bind of just the two files. Hardlink avoids a
    # second 588 MB copy when the filesystem supports it; otherwise copy.
    for source in (candidate,seh):
        target=dest/((candidate_name or source.name) if source==candidate else source.name)
        if source==candidate:
            try:target.hardlink_to(source)
            except OSError:shutil.copyfile(source,target)
        else:shutil.copyfile(source,target)
    assets={p.name:lab.fingerprint(p) for p in dest.iterdir()}
    lab.require(assets=={candidate_name or candidate.name:lab.fingerprint(candidate),seh.name:lab.fingerprint(seh)},'Local candidate staging hash mismatch')
    return assets


def admit_guest(lane,row,assets,provenance,*,diagnostic=False):
    guest=row.get('guest',{});expected={n.removesuffix('-linux-x86_64'):v[1] for n,v in assets.items()}
    if lane=='slh':expected.pop('seh')
    profile=MSK_DIAGNOSTIC if diagnostic else None
    return (guest.get('diagnostic_profile')==profile and (not diagnostic or guest.get('msk_timeout_seconds')==180)
            and row.get('status')=='PASS' and lab.guest_passed(lane,guest) and guest.get('executable_sha256')==expected
            and guest.get('release_assets')=={n:list(v) for n,v in assets.items()} and guest.get('artifact_provenance')==provenance)


def accept(run_id,lane='combined',*,full_admission=None,diagnostic=False):
    lab.require(not diagnostic or (full_admission is not None and lane=='combined'),'Diagnostic requires full combined candidate')
    if full_admission is None:
        folder=folder_for(ROOT,run_id);row,plan,receipt=sealed_report(ROOT,run_id,'build')
        build_record=inc.output_record(ROOT,folder/'report.json')
    else:
        folder=folder_for(ROOT,run_id);row=full_admission['row'];receipt=full_admission['compiler_receipt']
        build_record=full_admission['law_report']
    report_folder=folder/'acceptance'/uuid.uuid4().hex;report_folder.mkdir(parents=True)
    report={'schema':'mc.native-managed.local-candidate-acceptance.v1','status':'FAIL','run_id':run_id,'lane':lane,'production_promotion':False,'publication':False,'receiver_modified':False,'gates':{},'compiler_receipt':receipt,'candidate_build':build_record,
            'remaining':['Temporal excluded','organization-SLH TLS service not exercised','installer integration and production promotion not established']}
    if diagnostic:report.update(diagnostic_profile=MSK_DIAGNOSTIC,msk_timeout_seconds=180,operational_certification=False)
    lab.log('LOCAL CANDIDATE ACCEPTANCE REPORT',report_folder/'report.json');lab.save(report_folder/'report.json',report)
    release=report_folder/'artifacts';guest_attempted=False
    try:
        if full_admission is None:
            candidate,seh=local_assets(ROOT,folder,row)
        else:
            candidate=inc.output_path(ROOT,row['candidate']);seh=pinned_seh(ROOT)
            report['full_build_evidence']=full_admission['evidence']
        slh_name='slh-linux-x86_64'
        assets=stage_pair(release,candidate,seh,candidate_name=slh_name)
        lab.require(assets[slh_name]==(row['candidate']['size'],row['candidate']['sha256']) and assets[seh.name]==lab.ASSETS[seh.name],'Candidate or SEH changed before staging')
        staged=report_folder/'inputs';report['inputs']=lab.stage_inputs(ROOT,staged,lane)
        data=read(staged/'input-manifest.json')
        # The incremental lane verifies unchanged emitted source; the full
        # lane verifies the current-source receipt chain. Both use the original
        # approved independent Python peer, not the candidate ELF.
        provenance={'kind':'LOCAL_UNPUBLISHED_SLH_CANDIDATE','build_run_id':run_id,'build_report_sha256':report['candidate_build']['sha256'],'slh_sha256':assets[slh_name][1],'seh_origin':lab.TAG,'peer_source_revision':lab.SOURCE}
        if full_admission is not None:
            provenance.update(kind='LOCAL_UNPUBLISHED_FULL_SLH_CANDIDATE',full_build_report_sha256=full_admission['evidence']['full_report']['sha256'],law_run_id=full_admission['law_run_id'])
        data['release_assets']=assets;data['artifact_provenance']=provenance
        if diagnostic:data['diagnostic_profile']=MSK_DIAGNOSTIC
        lab.save(staged/'input-manifest.json',data);report['inputs']['input_manifest_sha256']=lab.fingerprint(staged/'input-manifest.json')[1]
        report['artifact_provenance']=provenance;report['assets']=assets
        lab.require(lab.command(['docker','info','--format','{{.OSType}}'],timeout=30).decode().strip()=='linux','Docker Linux engine required')
        image=lab.build_image(report_folder);report['image']=image;lab.save(report_folder/'report.json',report)
        guest_attempted=True
        result=lab.run_guest(report_folder,image,staged,release,lane);report['gates'][lane]=result
        lab.require(admit_guest(lane,result,assets,provenance,diagnostic=diagnostic),'Local candidate native acceptance not passed or artifact evidence mismatch')
        lab.require(lab.fingerprint(candidate)==assets[slh_name] and lab.fingerprint(seh)==assets[seh.name],'Candidate or published SEH changed during acceptance')
        if full_admission is not None:
            for record in (build_record,receipt,*full_admission['evidence'].values()):inc.output_path(ROOT,record)
        report['status']=DIAGNOSTIC_PASS if diagnostic else 'LOCAL_CANDIDATE_REQUESTED_GATES_PASS'
    except (Exception,KeyboardInterrupt) as exc:report['diagnostic']=f'{type(exc).__name__}: {exc}'
    finally:
        # Delete only private staged copies/hardlinks after the owned guest
        # cleanup. Keep staging if Docker cleanup was uncertain.
        result=report['gates'].get(lane,{})
        if release.exists() and (not guest_attempted or result.get('cleanup_exit')==0):
            try:shutil.rmtree(release)
            except OSError as exc:report['staging_cleanup_diagnostic']=str(exc);report['status']='FAIL'
        lab.save(report_folder/'report.json',report);lab.log(report['status'],report_folder/'report.json')
    return 0 if report['status'] in ('LOCAL_CANDIDATE_REQUESTED_GATES_PASS',DIAGNOSTIC_PASS) else 1


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=('plan','build','accept','all'));p.add_argument('--run-id');p.add_argument('--lane',choices=('slh','combined'),default='combined');a=p.parse_args(argv)
    if a.action=='accept' and not a.run_id:p.error('accept requires --run-id of a successful local build')
    run_id=a.run_id or uuid.uuid4().hex
    print('SLH CANDIDATE RUN',run_id,flush=True)
    try:
        if a.action in ('plan','build','all'):build('build' if a.action=='all' else a.action,run_id)
        if a.action in ('accept','all'):return accept(run_id,a.lane)
        return 0
    except (Exception,KeyboardInterrupt) as exc:print('SLH CANDIDATE REFUSED',type(exc).__name__,str(exc),flush=True);return 2

if __name__=='__main__':raise SystemExit(main())
