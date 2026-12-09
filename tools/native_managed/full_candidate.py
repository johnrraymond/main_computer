"""Admit a completed law_slh ELF into the existing isolated acceptance runner.
No compiler invocation, receiver changes, or publication. Historical law_slh
receipts have no report seal; require the operator's independently retained ELF
hash and an explicit successful Docker receipt with matching console markers.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re
import uuid
from . import candidate as c
from . import run as lab
from main_computer.revision_service import native_incremental as inc
from main_computer.revision_service import native_preparation as prep

LAW_GOOD='LAW_SLH_CURRENT_ELF_SCOPED_GATES_PASS_SUFFICIENCY_OPEN'
FULL_GOOD='FULL_ELF_BUILT_SCOPED_GATES_PASS_NOT_SERVICE_CERTIFIED'
GATES={'FLOW_CODEC_NATIVE':'PASS','SCHEDULER_NATIVE':'PASS','CONCURRENT_MAILBOX_NATIVE':'PASS',
       'NESTED_FINANCIAL_NATIVE':'PASS','FDB_CALLBACK_NATIVE':'PASS','FULL_CLOSURE':'PASS',
       'LEAN_PARTITION_MANIFEST':'KERNEL_OK','SOURCE_LAWS':'B03_SCOPED_SOURCE_LAWS_VERIFIED',
       'ADVERSARIAL_LAWS':'LEAN_ADVERSARIAL_LAWS_SCOPED_OK','FULL_BINARY':'COMPLETE_ELF_BUILT_NOT_CERTIFIED',
       'ACTUAL_BINARY_ENTRY_GUARD':'PASS'}


def report_path(root, value, parent, pattern):
    path=prep.report_path(root,value)
    lab.require(path.name=='report.json' and path.parent.parent==root/'runtime/reports'/parent
                and re.fullmatch(pattern,path.parent.name),'Unexpected report location: '+str(value))
    return path


def verify_inputs(root, inputs):
    lab.require(isinstance(inputs,dict) and inputs,'Missing source fingerprint map')
    for rel,digest in inputs.items():
        lab.require(isinstance(rel,str) and not Path(rel).is_absolute() and '\\' not in rel and '..' not in Path(rel).parts
                    and re.fullmatch(r'[a-f0-9]{64}',digest or ''),'Invalid source fingerprint')
        path=root/rel
        lab.require(path.is_file() and path.resolve().is_relative_to(root) and lab.fingerprint(path)[1]==digest,'Source drift: '+rel)


def console_record(lines,prefix,expected):
    matches=[]
    for line in lines:
        if line.startswith(prefix):
            row=json.loads(line[len(prefix):]);
            if all(row.get(k)==v for k,v in expected.items()):matches.append(row)
    lab.require(len(matches)==1,'Missing or ambiguous compiler console evidence: '+prefix)


def admit(root, law_id, docker_id, expected_sha):
    root=Path(root).resolve()
    lab.require(re.fullmatch(r'run-[a-f0-9]{16}',law_id) and re.fullmatch(r'run-[a-f0-9]{16}',docker_id)
                and re.fullmatch(r'[a-f0-9]{64}',expected_sha),'Invalid run identity or ELF hash')
    base=root/'runtime/reports'
    lp=report_path(root,base/'law-slh'/law_id/'report.json','law-slh',r'run-[a-f0-9]{16}')
    dp=report_path(root,base/'py2bend_docker'/docker_id/'report.json','py2bend_docker',r'run-[a-f0-9]{16}')
    law=c.read(lp);d=c.read(dp);g=d.get('guest',{});state=d.get('container_state',{});image=d.get('image_id')
    lab.require(d.get('schema')=='py2bend.docker.run.v1' and d.get('module')=='law_slh' and d.get('arguments')==[]
                and d.get('status')=='COMMAND_PASS' and d.get('production_promotion') is False and d.get('container_removed') is True
                and d.get('attach_exit')==0 and g.get('module')=='law_slh' and g.get('args')==[] and g.get('status')=='COMMAND_EXITED'
                and g.get('exit_code')==0 and g.get('image_id')==image and g.get('production_promotion') is False
                and state.get('ExitCode')==0 and state.get('OOMKilled') is False and state.get('Running') is False,
                'Full build Docker receipt not admitted')
    lab.require(law.get('schema')=='py2bend.law-slh.v1' and law.get('status')==LAW_GOOD and law.get('source_integrity')=='PASS'
                and law.get('production_promotion') is False and law.get('blockers')==[],'Governing law receipt not admitted')
    verify_inputs(root,law['input_sha256'])
    stages=law['stages'];native=stages['native'];v9=native['details']
    lab.require(stages['inventory']['status']=='PASS' and stages['new_laws']['status']=='SCOPED_LAWS_PASS'
                and stages['current_source']['status']=='SERVICE_ENTRY_EMITTED_NOT_CERTIFIED' and native['status']==FULL_GOOD
                and native['exit']==0 and v9.get('status')==FULL_GOOD and v9.get('full_status')==FULL_GOOD
                and v9.get('production_promotion') is False and v9.get('blockers')==[],'Full build stage chain incomplete')
    vp=report_path(root,native['report_path'],'python3_to_bend2_b03v9',r'run-[a-f0-9]{16}')
    lab.require(c.read(vp)==v9,'V9 report differs from law receipt')
    fp=report_path(root,v9['full_build_report'],'python3_to_bend2_b03v6',r'v9-[a-f0-9]{16}')
    full=c.read(fp);fs=full['stages'];binary=fs['FULL_BINARY'];guard=fs['ACTUAL_BINARY_ENTRY_GUARD']
    lab.require(full.get('schema')=='py2bend.b03v6-blocker-smoke.v1' and full.get('status')==FULL_GOOD
                and full.get('source_integrity')=='PASS' and full.get('production_promotion') is False and full.get('blockers')==[]
                and all(fs.get(k,{}).get('status')==s for k,s in GATES.items()),'Full ELF scoped gates incomplete')
    target=prep.report_path(root,v9['target_run'])
    sp=report_path(root,target/'report.json','python3_to_bend2_b03d',r'law-slh-[a-f0-9]{16}')
    source=c.read(sp);entry=source['actual_entry'];bend=target/'actual_hub/program.bend'
    lab.require(source==stages['current_source'] and source.get('source_integrity')=='PASS'
                and entry.get('profile')=='STABLE_HUB_WITHOUT_TEMPORAL' and entry.get('entry_abi')=='service-none-return-v1',
                'Current source receipt mismatch')
    verify_inputs(root,entry['source_sha256'])
    bend_sha=lab.fingerprint(bend)[1]
    lab.require(bend_sha==entry['bend_sha256']==full['input_sha256']==v9['target_source_sha256']
                and full['source_sha256']==entry['source_sha256'],'Full build source mismatch')
    manifest_path=fp.parent/'full/manifest.json';manifest=c.read(manifest_path)
    lab.require(manifest.get('schema')=='py2bend.b03v6-partitions.v2' and manifest.get('abi')=='scheduler-mailbox-v1'
                and manifest['source_sha256']==bend_sha and lab.fingerprint(manifest_path)[1]==fs['FULL_CLOSURE']['manifest_sha256'],
                'Full partition manifest mismatch')
    parts=manifest['parts'];records=binary['parts'];summary=v9['full_object_summary']
    lab.require(len(parts)>1 and len(parts)==summary['completed']==summary['total']==fs['FULL_CLOSURE']['parts']
                and set(records)=={str(p['id']) for p in parts} and all(r.get('status')=='PASS' for r in records.values())
                and binary['missing_component']['exit']!=0,'Full partition link evidence incomplete')
    linked=binary['linked'];elf=prep.report_path(root,linked['file'])
    lab.require(elf==fp.parent/'full/linked.bin' and linked['sha256']==guard['binary_sha256']==expected_sha
                and expected_sha!=lab.ASSETS['slh-linux-x86_64'][1] and lab.fingerprint(elf)==(linked['bytes'],expected_sha)
                and guard.get('scope')=='ACTUAL_SERVICE_ENTRY_TEMPORAL_EXCLUSION_NEGATIVE_ONLY'
                and guard['stage']['exit_code']==1 and not guard['stdout'] and 'Temporal configured but excluded from native deployment profile' in guard['stderr'],
                'Full ELF identity or entry guard mismatch')
    with elf.open('rb') as f:lab.require(f.read(4)==b'\x7fELF','Not an ELF')
    console=dp.parent/'console.log';lines=console.read_text(encoding='utf8',errors='replace').splitlines()
    console_record(lines,'LAW_SLH SUMMARY ',{'status':LAW_GOOD,'blockers':[],'report':'/workspace/'+lp.relative_to(root).as_posix()})
    console_record(lines,'B03V9 FULL_RESULT ',{'status':FULL_GOOD,'report':v9['full_build_report'],'objects':summary})
    return {'row':{'candidate':inc.output_record(root,elf)},'law_run_id':law_id,'law_report':inc.output_record(root,lp),
            'compiler_receipt':inc.output_record(root,dp),'evidence':{k:inc.output_record(root,p) for k,p in
            {'v9_report':vp,'full_report':fp,'source_report':sp,'bend_source':bend,'partition_manifest':manifest_path,'compiler_console':console}.items()}}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--law-run',required=True);p.add_argument('--docker-run',required=True);p.add_argument('--sha256',required=True)
    p.add_argument('--verify-only',action='store_true');p.add_argument('--msk-diagnostic',action='store_true',help='180s diagnostic, never operational certification');a=p.parse_args(argv)
    try:
        admission=admit(c.ROOT,a.law_run,a.docker_run,a.sha256)
        print('FULL SLH ELF ADMITTED',json.dumps(admission['row']),flush=True)
        if a.verify_only:return 0
        return c.accept(uuid.uuid4().hex,'combined',full_admission=admission,diagnostic=a.msk_diagnostic)
    except (Exception,KeyboardInterrupt) as exc:
        print('FULL SLH ADMISSION REFUSED',type(exc).__name__,str(exc),flush=True);return 2

if __name__=='__main__':raise SystemExit(main())
