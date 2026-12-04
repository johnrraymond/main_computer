"""Proof-only campaign for the reviewed lifetime-repaired Python SEH.

The historical native candidate remains separately pinned. No service build,
Docker, deployment, or live connectivity. Source-only never certifies kernels.
"""
from __future__ import annotations
import argparse
import os
import json
import re
import subprocess
import sys
from pathlib import Path
import uuid
from types import SimpleNamespace
from . import proof_gate, native_execution
from .proof_system import parse, python_evidence, ProofError
from .proof_stateful import replace_exact
from tools import seh_lifetime_certify as lifetime

ROOT = Path(__file__).resolve().parents[2]
SPEC_PINS = {
    'main_computer/seh/proof_current_coverage.py': '52a78da2f11926cc49a404387a018669e6fea1c6f32754fe01cdf8315cedde57',
    'main_computer/seh/proof_current_systematic.py': '3ff9053272ac3432924f2ae652510fbbd914fcddaa78ace6ee067775027c8571',
}
EXPECTED_SITES = 89


def reviewed_policy(root):
    root = Path(root).resolve()
    sources = lifetime.reviewed_sources(root)
    for rel, pin in SPEC_PINS.items():
        p = root / rel
        if not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(root):
            raise ProofError('Missing/unsafe current proof specification: '+rel)
        raw = p.read_bytes()
        if lifetime.sha(lifetime.normal(raw)) != pin:
            raise ProofError('Current proof specification drift: '+rel)
        sources[rel] = {'raw_sha256': lifetime.sha(raw), 'lf_sha256':pin}
    source, mapping = lifetime.policy_book(root)
    return source, {'scope':'CURRENT_REVIEWED_PYTHON_SEH_GUARDS_ONLY', 'source':sources,
                    'source_mapping':mapping, 'historical_native_correspondence':'NOT_ESTABLISHED',
                    'native_evidence_transferred':False, 'production_promotion':False}


def inventory(root, systematic=False):
    from . import proof_seh_coverage as coverage, proof_seh_systematic as sysproof
    source, meta = reviewed_policy(root)
    mutations = [
        ('auth', 'return wrong_type or not signature_ok', 'return wrong_type and not signature_ok'),
        ('routing', 'def client_registry(lab: bool, primary_present: bool, lab_present: bool) -> bool:\n    if lab:\n        return lab_present', 'def client_registry(lab: bool, primary_present: bool, lab_present: bool) -> bool:\n    if lab:\n        return primary_present'),
        ('budget', 'return (frame_limit_hit or stream_limit_hit) or aggregate_limit_hit', 'return (frame_limit_hit or stream_limit_hit) and aggregate_limit_hit'),
        ('outbound_owner', 'return missing or different', 'return missing and different'),
        ('inbound_owner', 'def inbound_refused(different: bool) -> bool:\n    return different', 'def inbound_refused(different: bool) -> bool:\n    return not different'),
    ]
    core = [('current_policy',source,'valid')]+[('current_mut_'+n,replace_exact(source,a,b),'false') for n,a,b in mutations]
    cov, cm = coverage.inventory(root,current_python=True)
    result = {'policy':meta,'coverage':cm,'allocator_source':lifetime.allocator_book(root)}
    work = core+cov
    if systematic:
        syswork, sm = sysproof.inventory(root,current_python=True)
        if sm['conditional_sites']!=EXPECTED_SITES or sm['linked_conditional_sites']!=EXPECTED_SITES:
            raise ProofError('Current systematic conditional inventory incomplete')
        result['systematic']=sm
        work += syswork
    if len({n for n,_,_ in work})!=len(work):raise ProofError('Duplicate proof cases')
    return work,result


def resume_rows(path, meta, args, work):
    """Reuse recorded local evidence only after current inventory and version checks.

    Legacy reports did not bind the checker binary hash. This is recorded historical
    evidence, not a claim that the same binary was executed in the resumed run.
    """
    path=Path(path).resolve()
    if path.is_dir():path=path/'report.json'
    prior=json.loads(path.read_text(encoding='utf-8-sig'))
    if os.environ.get('PY2BEND_EXECUTION_BACKEND')=='docker-v1':
        image=os.environ.get('PY2BEND_IMAGE_ID','')
        if (not image or prior.get('execution_backend')!='docker-v1' or
                prior.get('toolchain_image_id')!=image):
            raise ProofError('Docker resume requires evidence from the same certified image; start a fresh campaign')
    if (prior.get('schema')!='py3-bend2.current-seh-proof.v1' or prior.get('source_only') is not False
        or prior.get('systematic_requested')!=args.systematic or prior.get('source_integrity')=='FAIL'
        or prior.get('toolchain_ready') is not True
        or proof_gate.without_launcher_warning(prior.get('toolchain',''),wsl=args.wsl).strip()!=proof_gate.VERSION
        or proof_gate.canonical(prior.get('provenance'))!=proof_gate.canonical(meta)):
        raise ProofError('Resume report scope, source provenance or toolchain version mismatch')
    names={n for n,_,_ in work}; rows=prior.get('cases',[])
    if len({r['name'] for r in rows})!=len(rows) or any(r['name'] not in names for r in rows):
        raise ProofError('Resume report case inventory mismatch')
    return path,{r['name']:r for r in rows}


def replay_row(name, source, expectation, previous, prior_folder, folder, *, wsl):
    from .proof_seh_systematic import contradiction
    if previous is None or previous.get('status') not in ('VERIFIED_SUBSET','VERIFIED_REJECTION'):
        return None
    _,samples,laws,files=proof_gate.bundle_content(source)
    manifest={n:proof_gate.digest(data) for n,data in files.items()}
    if (previous.get('name')!=name or previous.get('expectation')!=expectation
        or previous.get('files')!=manifest or previous.get('python_samples')!=len(samples)
        or proof_gate.canonical(previous.get('laws'))!=proof_gate.canonical(laws)):
        raise ProofError('Resume evidence changed: '+name)
    # Verify the retained files as well as the newly generated bundle.
    proof_gate.verify_bundle(prior_folder/name,manifest)
    checker=previous.get('checker',{})
    result=subprocess.CompletedProcess([],checker.get('exit'),checker.get('stdout',''),checker.get('stderr',''))
    verdict=proof_gate.verdict(result,wsl=wsl)
    if expectation=='valid':
        native=previous.get('native_result',{})
        expected='\n'.join(str(v) for _,_,v,_ in samples)+'\n'
        actual=proof_gate.without_launcher_warning(native.get('stdout',''),wsl=wsl).replace('\r\n','\n')
        binary=previous.get('native_executable_sha256','') or ''
        if not (previous.get('status')=='VERIFIED_SUBSET' and previous.get('kernel')==verdict=='KERNEL_VERIFIED'
                and previous.get('native_execution')=='VERIFIED' and native.get('exit')==0
                and re.fullmatch(r'[0-9a-f]{64}',binary) and actual==expected
                and previous.get('actual_output_sha256')==previous.get('expected_output_sha256')==proof_gate.digest(expected)
                and all(l['nonvacuity_observed'] and not l['counterexamples'] for l in laws)):
            raise ProofError('Invalid retained positive verdict: '+name)
    elif not (expectation=='false' and previous.get('status')=='VERIFIED_REJECTION'
              and previous.get('kernel')==verdict=='PROOF_REJECTED'
              and any(l['counterexamples'] for l in laws)
              and contradiction(previous,[l['name'] for l in laws])):
        raise ProofError('Invalid retained negative verdict: '+name)
    proof_gate.make_bundle(source,folder)
    row=dict(previous)
    row['evidence_origin']=previous.get('evidence_origin',str(prior_folder))
    row['execution_this_run']='REUSED_RECORDED_VERDICT'
    return row


def infrastructure_failure(row):
    if row.get('kernel') in ('CHECK_FAILED_OR_UNAVAILABLE','KERNEL_INFRASTRUCTURE_FAILURE'):
        return True
    if row.get('status') in ('NATIVE_TOOLCHAIN_UNAVAILABLE','KERNEL_TOOLCHAIN_UNAVAILABLE',
                            'KERNEL_INFRASTRUCTURE_FAILURE','TOOL_OR_INTEGRITY_FAILURE'):
        return True
    text=' '.join(str(row.get(k,'')) for k in ('checker','native_result','detail'))
    return 'Wsl/Service/' in text or 'Catastrophic failure' in text


def run(root,folder,args):
    from .proof_seh_systematic import contradiction, systematic_result
    root=Path(root).resolve();folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False)
    report={'schema':'py3-bend2.current-seh-proof.v1','status':'NOT_VERIFIED','production_promotion':False,
            'native_evidence_transferred':False,'whole_service_proof':'NOT_ESTABLISHED','cases':[],
            'source_only':args.source_only,'systematic_requested':args.systematic,'allocator':{'status':'NOT_RUN'}}
    if os.environ.get('PY2BEND_EXECUTION_BACKEND')=='docker-v1':
        report.update(execution_backend='docker-v1',toolchain_image_id=os.environ.get('PY2BEND_IMAGE_ID'))
    def save(): lifetime.write_report(folder,report)
    watch=None
    try:
        print('SEH_CURRENT INVENTORY BEGIN',flush=True)
        work,meta=inventory(root,args.systematic); report['provenance']=meta
        save(); print('SEH_CURRENT INVENTORY READY',len(work),flush=True)
        ready=False
        if not args.source_only and args.wsl and sys.platform=='win32' and not getattr(args,'no_monitor',False):
            from .proof_watchdog import ProofWatchdog
            watch=ProofWatchdog(folder,interval=getattr(args,'monitor_interval',5),heartbeat_timeout=getattr(args,'heartbeat_timeout',30))
            if not watch.start():
                report['interruption']={'case':'PREFLIGHT','index':0,'remaining':len(work),'reason':watch.reason}
                raise ProofError('WSL telemetry unavailable before proof execution')
            watch.boundary('PREFLIGHT','BEGIN')
        if not args.source_only:
            pre=native_execution.preflight(args.bend,wsl=args.wsl)
            ready=proof_gate.version_ready(pre,wsl=args.wsl);report['toolchain']=pre.detail
            if watch:
                watch.boundary('PREFLIGHT','END')
                if not ready or watch.failure.is_set():
                    watch.capture_events()
                    report['interruption']={'case':'PREFLIGHT','index':0,'remaining':len(work),'reason':watch.reason or 'PREFLIGHT_UNAVAILABLE'}
                    raise ProofError('Proof toolchain or WSL monitor unavailable at preflight')
        report['toolchain_ready']=ready
        prior_path=None; prior_rows={}
        if getattr(args,'resume',None):
            if not ready or args.source_only:raise ProofError('Resume requires a live matching proof toolchain')
            prior_path,prior_rows=resume_rows(args.resume,meta,args,work)
            report['resume']={'prior_report':str(prior_path),'prior_report_sha256':proof_gate.digest(prior_path.read_bytes()),'scope':'recorded local verdicts; exact regenerated proof bundles and pinned version checked; historical checker binary identity not established','reused':0,'executed':0}
        if not ready and not args.source_only:raise ProofError('Proof toolchain unavailable at preflight')
        allocator=meta['allocator_source'];(folder/'Allocator.lean').write_bytes(allocator.encode())
        if not args.source_only:
            print('SEH_CURRENT ALLOCATOR BEGIN',flush=True)
            if watch:watch.boundary('ALLOCATOR','BEGIN')
            try:report['allocator']=lifetime.check_allocator(folder,allocator,args)
            except Exception as exc:report['allocator']={'status':'NOT_VERIFIED','detail':str(exc)}
            save();print('SEH_CURRENT ALLOCATOR',report['allocator']['status'],flush=True)
            if watch:
                watch.boundary('ALLOCATOR','END')
                if watch.failure.is_set() or infrastructure_failure(report['allocator']):
                    watch.capture_events()
                    report['interruption']={'case':'ALLOCATOR','index':0,'remaining':len(work),'reason':watch.reason or 'ALLOCATOR_INFRASTRUCTURE_UNAVAILABLE'}
                    raise ProofError('Interrupted allocator execution')
        else:report['allocator']={'status':'SOURCE_ONLY_PREPARED'}
        finite_ok=True
        for i,(name,source,expectation) in enumerate(work,1):
            if watch and watch.failure.is_set():
                report['interruption']={'case':name,'index':i,'remaining':len(work)-i+1,'reason':watch.reason}
                print('SEH_CURRENT PAUSED_INFRASTRUCTURE',name,flush=True)
                break
            print(f'SEH_CURRENT {i}/{len(work)} {name} BEGIN',flush=True)
            row=replay_row(name,source,expectation,prior_rows.get(name),prior_path.parent,folder/name,wsl=args.wsl) if prior_path else None
            if row is None:
                if watch:watch.boundary(name,'BEGIN')
                row=proof_gate.run_case(name,source,folder/name,bend=args.bend,wsl=args.wsl,timeout=args.timeout,ready=ready,expected=expectation)
                row['execution_this_run']='EXECUTED'
                if prior_path:report['resume']['executed']+=1
            else:
                report['resume']['reused']+=1
            laws=row.get('laws',[])
            finite=bool(laws) and (all(l['nonvacuity_observed'] and not l['counterexamples'] for l in laws) if expectation=='valid' else any(l['counterexamples'] for l in laws))
            finite_ok &= finite
            report['cases'].append(row);save();print('SEH_CURRENT',name,row['status'],row['execution_this_run'],flush=True)
            if watch and row['execution_this_run']=='EXECUTED':watch.boundary(name,'END')
            if not args.source_only and (infrastructure_failure(row) or (watch and watch.failure.is_set())):
                if watch:watch.capture_events()
                report['interruption']={'case':name,'index':i,'remaining':len(work)-i,'reason':(watch.reason if watch else None) or 'CHECKER_OR_EXECUTION_INFRASTRUCTURE_UNAVAILABLE'}
                print('SEH_CURRENT PAUSED_INFRASTRUCTURE',name,flush=True)
                break
        finite_ok &= len(report['cases'])==len(work)
        byname={c['name']:c for c in report['cases']}
        core=[c for c in report['cases'] if c['name'].startswith('current_')]
        core_ok=ready and len(core)==6 and all((c['status']=='VERIFIED_SUBSET' and c['kernel']=='KERNEL_VERIFIED' and c['native_execution']=='VERIFIED') if c['expectation']=='valid' else (c['status']=='VERIFIED_REJECTION' and contradiction(c,[l['name'] for l in c['laws']])) for c in core)
        report['policy_gate']='VERIFIED_SOURCE_GUARDS' if core_ok else 'NOT_VERIFIED'
        cov=[w for w in work if w[0].startswith('seh_cov_')]
        report['coverage']=proof_gate.coverage_result(cov,meta['coverage'],{n:byname[n] for n,_,_ in cov if n in byname},ready)
        # Require mathematical contradiction, not a generic rejected proof.
        for n,_,e in cov:
            if e=='false' and not contradiction(byname.get(n,{}),[l['name'] for l in byname.get(n,{}).get('laws',[])]):
                report['coverage']['gate']='NOT_VERIFIED'
        sys_ok=True
        if args.systematic:
            sw=[w for w in work if w[0].startswith('seh_sys_')]
            report['systematic']=systematic_result(sw,meta['systematic'],{n:byname[n] for n,_,_ in sw if n in byname},ready,expected_sites=EXPECTED_SITES)
            sys_ok=report['systematic']['gate']=='VERIFIED_PROJECTED_SUBSET'
        else: report['systematic']={'gate':'NOT_REQUESTED'}
        same=inventory(root,args.systematic)==(work,meta)
        report['source_integrity']='PASS' if same else 'FAIL';report['finite_evidence_pass']=finite_ok
        ok=not report.get('interruption') and core_ok and sys_ok and report['coverage']['gate']=='VERIFIED_SOURCE_SUBSET' and report['allocator']['status']=='KERNEL_VERIFIED_SERIAL_ALLOCATOR_MODEL' and same and finite_ok
        if ok:report['status']='SEH_CURRENT_SCOPED_LAWS_VERIFIED'
        elif args.source_only and same and finite_ok:report['status']='SEH_CURRENT_SOURCE_ONLY_PREPARED'
        elif report.get('interruption'):report['status']='PAUSED_INFRASTRUCTURE'
    except Exception as exc:
        report['detail']=f'{type(exc).__name__}: {exc}'
        if report.get('interruption'):report['status']='PAUSED_INFRASTRUCTURE'
    finally:
        save()
        if watch:
            try:report['watchdog']=watch.finish()
            except Exception as exc:report['watchdog']={'status':'TELEMETRY_CLEANUP_ERROR','detail':str(exc)}
        else:report['watchdog']={'status':'DISABLED_OR_NOT_WSL_WINDOWS'}
        save()
    save();print('SEH_CURRENT',report['status'],flush=True); print('REPORT',folder/'report.json',flush=True);return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--wsl',action='store_true');p.add_argument('--bend',default='bend');p.add_argument('--timeout',type=int,default=180);p.add_argument('--source-only',action='store_true');p.add_argument('--systematic',action='store_true',help='Additionally run every supported systematic mutation case')
    p.add_argument('--resume',type=Path,help='Reuse validated recorded local verdicts from a previous report (same source, proof inventory and pinned version)')
    p.add_argument('--no-monitor',action='store_true',help='Disable live Windows/WSL telemetry (proof rules unchanged)')
    p.add_argument('--monitor-interval',type=float,default=5,help='Guest/host sample interval in seconds')
    p.add_argument('--heartbeat-timeout',type=float,default=30,help='Pause after loss of guest telemetry for this many seconds')
    a=p.parse_args(argv)
    if a.wsl:p.error('DIRECT_WSL_RETIRED: use python -m tools.python3_to_bend2 docker run seh')
    if not 1<=a.monitor_interval<=60 or not max(15,3*a.monitor_interval)<=a.heartbeat_timeout<=300:p.error('monitor interval 1..60 seconds; heartbeat timeout >= max(15, 3*interval) and <=300')
    if a.resume and a.source_only:p.error('--resume requires live verification')
    if a.timeout<=0:p.error('timeout must be positive')
    if not a.source_only:
        from .docker_toolchain import route_campaign
        routed=route_campaign('proof_current_seh',argv)
        if routed is not None:return routed
    r=run(a.root,a.root/'runtime/reports/python3_to_bend2_current_seh'/uuid.uuid4().hex[:16],a)
    return 0 if r['status']=='SEH_CURRENT_SCOPED_LAWS_VERIFIED' else 2


if __name__=='__main__':raise SystemExit(main())
