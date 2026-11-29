"""Fail-closed replacement assessment of a separate parity candidate.

This is a local release-blocker inventory, not a deployment authorization.
The Python server, SLH, deployment files and frozen Bend baseline are unchanged.
"""
from __future__ import annotations
import ast
import hashlib
import json
from pathlib import Path
from .experimental_baseline import POLICY, baseline_record
from .production_lowering import limits, once
from .seh_bakeoff_docker import SERVICE_RECIPE, run_matrix, summarize, assess
from .replacement_lowering import NAME, lower_replacement, write_runtime
from .seh_bound_docker import disposable_identity
from .seh_production_docker import PORT, RESOURCE_ARGS, resource_snapshot
from .seh_profile_docker import PROBE_FILES, remove, safe_error

DIRECTORY=Path(__file__).parent
HEALTH_COMMAND='wget -q --no-proxy --timeout=3 -O /dev/null "http://127.0.0.1:${SEH_PORT:-8080}/healthz"'
REPLACEMENT_RECIPE=once(once(once(SERVICE_RECIPE,
    'COPY service.bend bakeoff_effects.c bakeoff_effects.js /tmp/',
    'COPY service.bend bakeoff_effects.c bakeoff_effects.js parity_effects.c parity_effects.js /tmp/'),
    'libssl3t64 &&','libssl3t64 wget ca-certificates &&'),
    'USER 65534:65534', 'USER 65534:65534\nEXPOSE 8080\nHEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD '+HEALTH_COMMAND)


def build_replacement(docker,work,base,sources,report):
    row={'variant':NAME,'policy':POLICY,'native_receive':True,'native_base64':True,'status':'BUILD_FAILED'}
    report['service_builds'].append(row)
    try:
        code=lower_replacement(*sources)
        row['generated_sha256']=hashlib.sha256(code.encode()).hexdigest()
        context=work/'replacement-candidate';context.mkdir()
        write_runtime(context,code,limits(sources[0]),sources[2])
        (context/'service.bend').write_text(code,encoding='utf-8')
        (context/'native_crypto.c').write_bytes((DIRECTORY/'native_crypto.c').read_bytes())
        (context/'Dockerfile').write_text(REPLACEMENT_RECIPE,encoding='utf-8')
        row['runtime_sha256']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in context.iterdir() if p.suffix in ('.c','.js')}
        image=docker.build(context,'replacement-candidate',extra=('--build-arg',f'BASE_IMAGE={base}'))
        row['status']='PASS';return image
    except Exception as exc:
        row['detail']=str(exc)[-10000:];return None
    finally:print(f"SEH_REPLACEMENT_BUILD {NAME} {row['status']}",flush=True)

SOURCE_FILES=('main_computer/seh/relay.py','main_computer/slh/authenticator.py','main_computer/seh/stream_writer.py')
# These are intentionally not asserted on the basis of black-box samples.
UNVERIFIED_REQUIREMENTS={
    'whole_module_linking':'General source-to-native service linking must be certified, not a restricted template.',
    'aggregate_resource_budgets':'Prove queue and in-flight byte accounting across all streams and labs, including stalled peers.',
    'full_websocket_security':'Malformed frames, fragmented control traffic, UTF-8, close semantics and adversarial resource use require broader conformance.',
    'runtime_host_configuration':'Binding to configured host, not only the default container loopback probe, requires verification.',
    'real_slh_interoperability':'Actual unmodified SLH and worker/admin end-to-end TLS/device-proof and reconnect must pass against this image.',
    'coolify_publication_and_deployment':'Existing publication validator expects Python sources/entrypoint; native-specific disposable publication, HTTPS/WSS proxy and rollback are unverified.',
    'sustained_security_and_resource_reclamation':'Repeated faults, long-running churn and resource reclamation under configured limits remain unverified.',
    'operational_performance_budget':'Production traffic distribution and approved latency, throughput and resource ceilings are not yet established.'}


def inventory(source):
    cfg=limits(source)
    assignments={n.targets[0].id:n.value.value for n in ast.parse(source).body if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and isinstance(n.value,ast.Constant)}
    return [('regression',0),('unbound',0),('invalid_config',0),('runtime_port',18082),
            ('extended_frame',0),('max_frame',cfg['MAX_FRAME']),('fragmentation',0),
            ('pending_capacity',cfg['MAX_PENDING_CLIENTS']),('stream_capacity',cfg['MAX_CLIENTS']),
            ('admin_capacity',cfg['MAX_ADMIN_CLIENTS']),('worker_expiry',assignments['PREAUTH_DEADLINE_SECONDS']),
            ('admin_expiry',assignments['ADMIN_STREAM_DEADLINE_SECONDS']),('oversize_downstream',cfg['MAX_FRAME']),
            ('lab_capabilities',0),('lab_isolation',0),('lab_capacity',cfg['MAX_LAB_TUNNELS']),
            ('listener_endurance',4100),('large_frame_endurance',cfg['MAX_FRAME'])]


def classify(row):
    r,c=row['reference'],row['candidate']
    if r['status']!='PASS':return 'REFERENCE_FAILED'
    if c['status']!='PASS':return 'CANDIDATE_FAILED'
    return 'VERIFIED' if r['result']==c['result'] else 'DIFFERENTIAL_FAILED'


def image_contract(docker,image):
    cfg=json.loads(docker.call('image','inspect','--format','{{json .Config}}',image).stdout)
    name=f'py3-seh-replace-image-{docker.token}'
    result={'checks':{},'status':'FAIL'}
    checks=result['checks']
    checks['nonroot']=cfg.get('User') in ('65534','65534:65534','nobody','nobody:nogroup','seh')
    checks['native_entrypoint']=cfg.get('Entrypoint')==['/usr/local/bin/seh-native']
    checks['exposed_port']='8080/tcp' in (cfg.get('ExposedPorts') or {})
    checks['healthcheck_declared']=bool((cfg.get('Healthcheck') or {}).get('Test')) and (cfg.get('Healthcheck') or {}).get('Test')!=['NONE']
    try:
        r=docker.call(*docker.run_args(name),'--pull=never','--entrypoint','/bin/sh',image,'-c',
            'for x in python python2 python3 bend clang cc; do if command -v "$x" >/dev/null 2>&1; then echo "$x"; fi; done; if command -v wget >/dev/null 2>&1; then echo WGET_AVAILABLE; fi',check=False,timeout=30)
        if r.returncode:raise RuntimeError('runtime inventory failed')
        lines=r.stdout.splitlines();checks['no_python_or_compiler_on_path']=not any(x in lines for x in ('python','python2','python3','bend','clang','cc'))
        checks['coolify_wget_available']='WGET_AVAILABLE' in lines
    finally:remove(docker,name)
    result['status']='VERIFIED' if all(checks.values()) else 'FAIL'
    return result


def case_run(docker,reference,image,source,case,limit,mode):
    name=f'py3-replace-{mode}-{case.replace("_","-")}-{docker.token}'; client=name+'-probe'
    private,public=disposable_identity(); port=limit if case=='runtime_port' else PORT
    args=[*docker.run_args(name),*RESOURCE_ARGS,'--pull=never','--no-healthcheck','-e',f'SEH_PORT={port}']
    # Python's threaded reference can require >256 tasks at 64 clients.
    # Use the same explicit finite ceiling for both sides of this test.
    if case=='stream_capacity': args[args.index('--pids-limit')+1]='768'
    if case!='unbound': args+=['-e','SEH_SLH_PUBLIC_KEY_B64='+('disposable-invalid' if case=='invalid_config' else public)]
    try:
        if case=='invalid_config':
            r=docker.call(*args,image,check=False,timeout=30)
            # Both CLI parser rejection and native guard may choose different
            # nonzero exit codes. Require an explicit configuration diagnostic.
            diagnostic=(r.stderr+'\n'+r.stdout).lower()
            if r.returncode==0 or not ('key' in diagnostic and ('invalid' in diagnostic or 'malformed' in diagnostic)):
                raise RuntimeError(f'invalid config did not explicitly refuse: exit={r.returncode}')
            return {'status':'PASS','result':{'invalid_key_refused':True}}
        docker.call(*args,'-d',image)
        if mode=='candidate' and docker.call('exec',name,'readlink','/proc/1/exe').stdout.strip()!='/usr/local/bin/seh-native':
            raise RuntimeError('candidate native process unavailable')
        before=resource_snapshot(docker,name)
        probe_args=docker.run_args(client);probe_args[probe_args.index('--network')+1]=f'container:{name}'
        script=source+f'\nprint(json.dumps(replacement_probe({port},{private!r},{case!r},{limit}),sort_keys=True))\n'
        r=docker.call(*probe_args,'-i','--pull=never',reference,'python','-',input=script,timeout=360,check=False)
        if r.returncode:raise RuntimeError(f'probe exit={r.returncode}: {r.stderr[-2500:]}')
        data=json.loads(r.stdout)
        if not isinstance(data,dict) or not data:raise RuntimeError('empty or invalid observation')
        if case=='regression' and len(data)!=40:raise RuntimeError('wrong regression observation count')
        record={'status':'PASS','result':data,'resource_before':before,'resource_after':resource_snapshot(docker,name)}
        if mode=='candidate' and case in ('unbound','runtime_port'):
            health=docker.call('exec',name,'/bin/sh','-c',HEALTH_COMMAND,check=False,timeout=15)
            record['image_health_command_verified']=health.returncode==0
            if health.returncode:raise RuntimeError('native image health command failed')
        return record
    except Exception as exc:
        failed={'status':'FAIL','detail':safe_error(exc,private)}
        try:
            state=docker.call('inspect','--format','{{.State.Status}} exit={{.State.ExitCode}}',name,check=False,timeout=10)
            if state.returncode==0:failed['container_state']=state.stdout.strip()
        except Exception:pass
        return failed
    finally:
        remove(docker,client);remove(docker,name)


def finalize_replacement(report):
    # Explicitly fail closed. No missing case or clean lab test can certify a
    # whole-module linker, real SLH interoperability or deployment by proxy.
    blockers=[]
    rows=report.get('replacement_cases',[])
    expected=report.get('replacement_inventory',[])
    if not expected or [x['name'] for x in rows]!=expected:blockers.append('incomplete differential inventory')
    blockers += [x['name']+': '+x['status'] for x in rows if x['status']!='VERIFIED']
    report['replacement_functional_verified']=sum(x['status']=='VERIFIED' for x in rows)
    report['replacement_functional_gate']='VERIFIED' if len(expected)==18 and [x['name'] for x in rows]==expected and all(x['status']=='VERIFIED' for x in rows) else 'INCOMPLETE'
    image_checks=report.get('replacement_image_contract',{}).get('checks',{})
    report['replacement_image_verified']=sum(v is True for v in image_checks.values())
    report['replacement_milestone_gate']='VERIFIED' if report['replacement_functional_gate']=='VERIFIED' and len(image_checks)==6 and all(v is True for v in image_checks.values()) and report.get('source_integrity')=='PASS' and not report.get('cleanup_errors') and not report.get('error') else 'INCOMPLETE'
    if report.get('replacement_image_contract',{}).get('status')!='VERIFIED':blockers.append('deployment image contract')
    if report.get('replacement_measurement_gate')!='MEASURED':blockers.append('incomplete performance measurements')
    if report.get('source_integrity')!='PASS' or report.get('cleanup_errors') or report.get('error'):blockers.append('integrity, cleanup or harness failure')
    # This stage cannot generate the required non-laboratory evidence.
    blockers.extend(UNVERIFIED_REQUIREMENTS)
    report['replacement_blockers']=blockers
    report['replacement_gate']='NOT_REPLACEABLE' if blockers else 'VERIFIED'
    report['production_promotion']=False


def run_replacement(docker,root,work,native,report,*,repeats=1,builder=None,measure=True):
    report.update(replacement_gate='INCOMPLETE',replacement_cases=[],replacement_measurement_gate='NOT_RUN',
                  replacement_unverified=dict(UNVERIFIED_REQUIREMENTS),service_builds=[],service_regressions=[],service_cases=[],service_idle=[],production_promotion=False)
    if report.get('bend_version')!='bend 2.0.40':raise RuntimeError('pinned native effect ABI requires Bend 2.0.40')
    sources=[(root/p).read_text(encoding='utf-8') for p in SOURCE_FILES]
    cases=inventory(sources[0]);report['replacement_inventory']=[c for c,_ in cases]
    report['experimental_baseline']=baseline_record()
    report['replacement_reference_limits']=limits(sources[0])
    report['replacement_resource_policy']={'server':list(RESOURCE_ARGS),'default_pids_limit':256,'stream_capacity_pids_limit':768,'network':'none; probe shares only disposable server network namespace'}
    base=docker.call('inspect','--format','{{.Config.Image}}',native).stdout.strip()
    if not base:raise RuntimeError('missing toolchain image')
    candidate=(builder or build_replacement)(docker,work,base,sources,report)
    report['replacement_candidate_scope']='SOURCE_PINNED_PARITY_CANDIDATE_NOT_DEPLOYABLE'
    if not candidate:
        report['replacement_build_gate']='BUILD_FAILED'
        report['replacement_measurement_gate']='NOT_RUN_BUILD_FAILED'
        detail=next((r.get('detail') for r in reversed(report['service_builds']) if r.get('detail')), 'native candidate unavailable')
        report['error']='Native candidate build failed: '+detail
        print('SEH_REPLACEMENT BUILD_FAILED; functional probes skipped',flush=True)
        return
    report['replacement_build_gate']='PASS'
    reference=f'py3-bend2-seh-reference:{docker.token}'
    source='\n'.join((DIRECTORY/p).read_text(encoding='utf-8') for p in (*PROBE_FILES,'seh_replacement_probe.py'))
    try:report['replacement_image_contract']=image_contract(docker,candidate)
    except Exception as exc:report['replacement_image_contract']={'status':'FAIL','detail':str(exc)}
    for case,limit in cases:
        row={'name':case,'limit':limit};report['replacement_cases'].append(row)
        row['reference']=case_run(docker,reference,reference,source,case,limit,'reference')
        row['candidate']=case_run(docker,reference,candidate,source,case,limit,'candidate')
        row['status']=classify(row)
        print(f"SEH_REPLACEMENT {case} {row['status']}",flush=True)
    reg=next(r for r in report['replacement_cases'] if r['name']=='regression')
    for mode,name in [('reference','python'),('candidate',NAME)]:
        report['service_regressions'].append({'variant':name,'status':'VERIFIED' if (reg['reference']['status']=='PASS' if mode=='reference' else reg['status']=='VERIFIED') else 'FAIL'})
    # Do not let a failed functional probe suppress the remaining functional
    # tests. Performance measurements require core regression correctness.
    if not measure:
        report['replacement_measurement_gate']='NOT_RUN_BY_DESIGN'
    if measure and candidate and reg['status']=='VERIFIED':
        run_matrix(docker,reference,{'python':reference,NAME:candidate},source,report,repeats)
        summary=summarize(report,repeats);report['service_summary']=summary
        report['performance_targets']=assess(summary,POLICY)
        report['replacement_measurement_gate']='MEASURED' if set(summary)=={'python',NAME} and all(x['eligible'] for x in summary.values()) else 'INCOMPLETE'
