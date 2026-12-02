"""One cumulative, disposable acceptance battery for both actual services.

Native builds are strictly general-backend outputs. The SEH laboratory slices
are separate evidence, never a replacement or a full-service certificate.
No live endpoints, production credentials, deployment, or Python fallback.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import time
import uuid
import shutil
import tempfile

from . import compiler_semantics_gate, value_iteration_gate, stable_hub_compile, seh_docker
from .coolify import discover, HUB_CONTRACT, SEH_CONTRACT
from .stable_hub_compile import fingerprint, sha

ROOT=Path(__file__).resolve().parents[2]
SCHEMA='py3-bend2.dual-service-acceptance.v1'
IMAGE_RECIPE='''FROM ubuntu:24.04
COPY --chmod=0555 program.bin /usr/local/bin/compiled-service
USER 65534:65534
ENTRYPOINT ["/usr/local/bin/compiled-service"]
'''


def package_image(report, build_dir, docker_exe, timeout):
    """Package only a fingerprinted general-compiler ELF, never execute it.

    Offline local base only; no live config, mounts, Python or published ports.
    This gate verifies the image payload and dynamic linker, not service health.
    """
    if report.get('status')!='NATIVE_BUILT':return {'status':'BLOCKED_BY_WHOLE_SERVICE_BUILD'}
    if report.get('production_promotion') is not False:return {'status':'INVALID_BUILD_MANIFEST'}
    if report.get('binary_file')!='program.bin':return {'status':'INVALID_BUILD_MANIFEST'}
    path=build_dir/'program.bin'
    if not path.is_file() or path.is_symlink():return {'status':'INVALID_BUILD_ARTIFACT'}
    raw=path.read_bytes();expected=report.get('binary_sha256')
    if not raw.startswith(b'\x7fELF') or sha(raw)!=expected:return {'status':'INVALID_BUILD_ARTIFACT'}
    if not shutil.which(docker_exe):return {'status':'DOCKER_UNAVAILABLE'}
    docker=seh_docker.Docker(docker_exe,uuid.uuid4().hex[:16],timeout)
    row={'status':'INCOMPLETE','binary_sha256':expected,'scope':'GENERAL_ELF_IMAGE_PACKAGING_NOT_SERVICE_EXECUTION'}
    try:
        docker.call('image','inspect','ubuntu:24.04',timeout=30)
        with tempfile.TemporaryDirectory(prefix='py3-bend2-image-') as tmp:
            ctx=Path(tmp);(ctx/'program.bin').write_bytes(raw);(ctx/'Dockerfile').write_text(IMAGE_RECIPE,encoding='utf-8')
            image=docker.build(ctx,'general-service',extra=('--network=none','--pull=false'))
            identity=docker.call('image','inspect','--format','{{json .Config.Entrypoint}}',image).stdout.strip()
            if json.loads(identity)!=['/usr/local/bin/compiled-service']:raise ValueError('invalid image entrypoint')
            # `ldd` is applied only to our own fingerprint-checked generated ELF.
            out=docker.call(*docker.run_args('py3-bend2-image-check-'+docker.token),'--pull=never','--entrypoint','/bin/sh',image,'-ec',
                'test -x /usr/local/bin/compiled-service; sha256sum /usr/local/bin/compiled-service; ldd /usr/local/bin/compiled-service || true',timeout=30).stdout
            if not out.splitlines() or out.splitlines()[0].split()[0]!=expected or 'not found' in out:raise ValueError('image payload or native dependency mismatch')
            row.update(status='IMAGE_BUILT_NOT_EXECUTED',image_id=docker.call('image','inspect','--format','{{.Id}}',image).stdout.strip(),dependency_check=out)
    except Exception as exc:row.update(status='IMAGE_BUILD_OR_CHECK_FAILED',error=str(exc))
    finally:
        row['cleanup_errors']=docker.cleanup()
        if row['cleanup_errors']:row['status']='CLEANUP_FAILED'
    return row


def run(root,folder,*,bend='bend',wsl=False,timeout=600,source_only=False,docker='docker',toolchain_image=None,skip_docker=False,services_only=False):
    root=Path(root).resolve();folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False)
    report={'schema':SCHEMA,'status':'INCOMPLETE','production_promotion':False,'backend':'general',
            'source_integrity':'NOT_CHECKED','stages':{},'service_functional_equivalence':'NOT_ESTABLISHED',
            'services':{},'external_connections':'NO_LIVE_SERVICE_CONNECTIONS','services_only':services_only}
    def save():
        p=folder/'report.json.tmp';p.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',encoding='utf-8');p.replace(folder/'report.json')
    def stage(name, action):
        row={'status':'RUNNING'};report['stages'][name]=row;save()
        print('DUAL_SERVICE '+name+' BEGIN',flush=True)
        try:
            value=action()
            row.update(status=value.get('status','INCOMPLETE'),result=value)
        except Exception as exc:row.update(status='ERROR',error=f'{type(exc).__name__}: {exc}')
        save();print('DUAL_SERVICE '+name+' '+row['status'],flush=True)
        return row.get('result',{})
    before=None
    try:
        services=discover(root)
        paths={HUB_CONTRACT,SEH_CONTRACT}
        for svc in services:
            if svc.name in ('stable_hub','seh'):paths.update(svc.modules);paths.update(svc.required)
        paths.update(p.relative_to(root).as_posix() for p in (root/'tools/python3_to_bend2').iterdir() if p.is_file() and p.suffix in ('.py','.c','.h','.js','.bend'))
        before=fingerprint(root,paths);report['input_sha256']=before
    except Exception as exc:report['inventory_error']=f'{type(exc).__name__}: {exc}'
    opts=dict(bend=bend,wsl=wsl,timeout=timeout,source_only=source_only)
    try:
        if not services_only:
            stage('compiler_features',lambda:compiler_semantics_gate.run(folder/'compiler_features',**opts))
            stage('value_iteration',lambda:value_iteration_gate.run(folder/'value_iteration',**opts))
            from . import consolidation_acceptance
            stage('compiler_consolidation',lambda:consolidation_acceptance.run(root,folder/'compiler_consolidation',**opts))
        else:
            for name in ('compiler_features','value_iteration','compiler_consolidation'):
                stage(name,lambda:{'status':'NOT_RUN_SERVICES_ONLY'})
        for name in ('seh','stable_hub'):
            built=stage(name+'_compile',lambda name=name:stable_hub_compile.run(root,folder/name,service_name=name,**opts))
            whole=built.get('whole_service',{})
            modules=built.get('modules',[])
            verified=[r for r in modules if r.get('native',{}).get('status')=='LIBRARY_NATIVE_DIFFERENTIAL_PASS']
            report['services'][name]={'closure_modules':len(built.get('closure',{}).get('modules',[])),
                'module_attempts':len(modules),'native_verified_modules':[r['path'] for r in verified],
                'native_differential_cases':sum(r.get('library_gate',{}).get('native_matches',0) for r in verified),
                'whole_service':whole.get('status','NOT_RUN'),'first_blocker':whole.get('diagnostic') or whole.get('linker_error') or whole.get('error'),
                'functional_gate':'BLOCKED_BY_WHOLE_SERVICE_BUILD' if whole.get('status')!='NATIVE_BUILT' else 'NOT_RUN_NEEDS_DISPOSABLE_FULL_SERVICE_FIXTURES',
                'summary':built.get('summary',{})}
            save()
        # Probe the real source with the new integrated runtime, never substitute
        # a class slice for full-service compilation or a deployable binary.
        from . import service_binding_gate
        stage('service_bindings',lambda:service_binding_gate.run(root,folder/'service_bindings',**opts))
        from . import service_objects_gate
        from .deployment import stage_seh, SEH_ENTRY
        from .stable_hub_compile import ENTRY
        if not services_only:
            stage('seh_object_budget',lambda:service_objects_gate.run_module(root/service_objects_gate.STREAM,service_objects_gate.STREAM,folder/'seh_object_budget',**opts))
            stage('seh_object_authenticator',lambda:service_objects_gate.run_module(root/service_objects_gate.AUTH,service_objects_gate.AUTH,folder/'seh_object_authenticator',**opts))
        def seh_objects_project():
            with stage_seh(root) as (staged,manifest,check):
                result=service_objects_gate.project_attempt(staged,SEH_ENTRY,folder/'seh_object_project',**opts)
                check();result['deployment_namespace']=manifest;return result
        stage('seh_object_project',seh_objects_project)
        stage('stable_hub_object_project',lambda:service_objects_gate.project_attempt(root,ENTRY,folder/'stable_hub_object_project',**opts))
        # Do not run Docker at all in source-only mode. Otherwise independent
        # packaging and slice tests cannot mask failed general linking.
        for name in ('seh','stable_hub'):
            whole=report['stages'][name+'_compile'].get('result',{}).get('whole_service',{})
            stage(name+'_image',lambda name=name,whole=whole: {'status':'NOT_REQUESTED'} if source_only or skip_docker else package_image(whole,folder/name/'whole_service',docker,timeout))
        def lab():
            if services_only:return {'status':'NOT_RUN_SERVICES_ONLY'}
            if source_only or skip_docker:return {'status':'NOT_REQUESTED'}
            if not shutil.which(docker):return {'status':'DOCKER_UNAVAILABLE'}
            args=['all','--repo',str(root),'--docker',docker,'--timeout',str(timeout)]
            if toolchain_image:args+=['--toolchain-image',toolchain_image]
            rc=seh_docker.main(args,report_dir=folder/'seh_labs')
            result=json.loads((folder/'seh_labs/report.json').read_text(encoding='utf-8'))
            return {'status':'LAB_EXPERIMENTS_PASS_NOT_FULL_SERVICE' if rc==0 else 'LAB_EXPERIMENTS_FAILED_OR_BLOCKED','exit':rc,'report':result}
        stage('seh_independent_docker_labs',lab)
    finally:
        if before is not None:
            try:
                after=fingerprint(root,before)
                report['input_changes']={rel:{'before':digest,'after':after[rel]} for rel,digest in before.items() if after[rel]!=digest}
                report['source_integrity']='FAIL' if report['input_changes'] else 'PASS'
                for rel,change in report['input_changes'].items():
                    print('DUAL_SERVICE INPUT_CHANGED_PATH '+rel+' '+json.dumps(change,sort_keys=True),flush=True)
            except Exception as exc:report['source_integrity']='FAIL';report['integrity_error']=str(exc)
        report['status']='INPUT_CHANGED' if report['source_integrity']=='FAIL' else 'SOURCE_DIAGNOSTICS_ONLY' if source_only else 'FULL_SERVICE_ACCEPTANCE_INCOMPLETE'
        save();print('DUAL_SERVICE '+report['status'],flush=True);print('REPORT '+str(folder/'report.json'),flush=True)
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project-root',type=Path,default=ROOT);p.add_argument('--bend',default='bend');p.add_argument('--wsl',action='store_true')
    p.add_argument('--timeout',type=int,default=600);p.add_argument('--source-only',action='store_true')
    p.add_argument('--services-only',action='store_true',help='Skip independent corpus and laboratory reruns; never certifies service equivalence');p.add_argument('--docker',default='docker');p.add_argument('--toolchain-image');p.add_argument('--skip-docker',action='store_true')
    a=p.parse_args(argv)
    if a.timeout<1:p.error('positive timeout required')
    root=a.project_root.resolve()
    folder=root/'runtime/reports/python3_to_bend2_dual_service'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    run(root,folder,bend=a.bend,wsl=a.wsl,timeout=a.timeout,source_only=a.source_only,docker=a.docker,toolchain_image=a.toolchain_image,skip_docker=a.skip_docker,services_only=a.services_only)
    # No complete service functional acceptance gate exists yet. Never return
    # zero for a successful listener, an emitted library, or an unexecuted ELF.
    return 2

if __name__=='__main__':raise SystemExit(main())
