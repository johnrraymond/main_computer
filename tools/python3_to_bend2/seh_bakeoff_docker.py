"""Native runtime bake-off: standalone prototypes, Bend primitive benchmarks,
then correctness-gated, end-to-end generated relay combinations.

Only disposable Docker resources and generated reports are used. No deployment,
no production source mutation, no opaque handle ABI or security waiver.
"""
from __future__ import annotations
import hashlib
import json
import math
from pathlib import Path
import statistics
import time

from .bakeoff_lowering import BASELINE_SHA, effect_files, lower_variant
from .bakeoff_micro import VARIANTS, micro_program, verify_micro
from .production_lowering import lower_production
from .experimental_baseline import (NAME as BASELINE_NAME, POLICY as BASELINE_POLICY,
    lower_experimental_baseline, verify_experimental_runtime, baseline_record)
from .seh_bound_docker import RECIPE, disposable_identity
from .seh_production_docker import PORT, RESOURCE_ARGS, resource_snapshot
from .seh_profile_docker import (PROBE_FILES, WORKLOADS, connected_idle, idle_sample,
    launch, remove, probe, safe_error, delta)

DIRECTORY=Path(__file__).parent
POLICIES=('poll_10','poll_1','poll_0','adaptive','event_ready')
C_KERNELS={'contiguous_mask':'native_mask','refcount_mask':'native_mask','slice_mask':'native_mask',
           'native_b64_encode_kernel':'native_b64_encode','openssl_b64_encode':'native_b64_encode',
           'native_b64_decode_kernel':'native_b64_decode','openssl_b64_decode':'native_b64_decode',
           'native_json_decode':'bend_json_decode','native_json_encode':'bend_json_encode'}
SCHEDULERS=('poll_ready','epoll_ready','split_readers')
MICRO_RECIPE=r'''ARG BASE_IMAGE
FROM ${BASE_IMAGE}
COPY service.bend bakeoff_effects.c bakeoff_effects.js /tmp/
RUN bend /tmp/service.bend -o /usr/local/bin/bakeoff-micro && \
    test -x /usr/local/bin/bakeoff-micro && \
    test "$(od -An -tx1 -N4 /usr/local/bin/bakeoff-micro | tr -d ' \n')" = 7f454c46
USER 65534:65534
ENTRYPOINT ["/usr/local/bin/bakeoff-micro"]
'''
NATIVE_RECIPE=r'''ARG BASE_IMAGE
FROM ${BASE_IMAGE}
RUN apt-get update && apt-get install -y --no-install-recommends libssl-dev libjson-c-dev && rm -rf /var/lib/apt/lists/*
COPY bakeoff_native_micro.c bakeoff_primitives.h /tmp/
RUN cc -std=c11 -O3 -Wall -Wextra -Werror /tmp/bakeoff_native_micro.c -o /usr/local/bin/bakeoff-micro -lcrypto -ljson-c -lpthread
USER 65534:65534
ENTRYPOINT ["/usr/local/bin/bakeoff-micro"]
'''
SERVICE_RECIPE=RECIPE.replace('COPY service.bend /tmp/service.bend','COPY service.bend bakeoff_effects.c bakeoff_effects.js /tmp/')


def safe_metrics(row):
    # Metric must be finite and positive. Never rank an incomplete sample.
    return (row.get('status')=='MEASURED' and
            all(isinstance(row.get('result',{}).get(k),(float,int)) and math.isfinite(row['result'][k]) and row['result'][k]>0
                for k in ('median_roundtrip_ms','p95_roundtrip_ms','aggregate_payload_bytes_per_second')))


def run_micros(docker,work,base,code,report,repeats):
    for variant in VARIANTS:
        row={'variant':variant,'scope':'BEND_CONVERSION_INCLUSIVE','status':'BUILD_FAILED','samples':[]}
        report['primitive_cases'].append(row)
        try:
            context=work/('micro-'+variant);context.mkdir()
            generated=micro_program(code,variant)
            effect_files(context,generated)
            (context/'service.bend').write_text(generated,encoding='utf-8')
            (context/'Dockerfile').write_text(MICRO_RECIPE,encoding='utf-8')
            row['generated_sha256']=hashlib.sha256(generated.encode()).hexdigest()
            image=docker.build(context,'bake-micro-'+variant.replace('_','-'),extra=('--build-arg',f'BASE_IMAGE={base}'))
            row['status']='EXECUTION_FAILED'
            for rep in range(1,repeats+1):
                name=f'py3-bake-micro-{variant}-{rep}-{docker.token}'
                try:
                    result=docker.call(*docker.run_args(name),*RESOURCE_ARGS,'--pull=never',image,timeout=180,check=False)
                    if result.returncode:raise RuntimeError(f'micro exit={result.returncode}: {result.stderr[-2000:]}')
                    row['samples'].append({'repeat':rep,'measurements':verify_micro(variant,result.stdout)})
                finally:remove(docker,name)
            row['status']='VERIFIED'
        except Exception as exc:row['detail']=str(exc)[-5000:]
        print(f"SEH_BAKEOFF_PRIMITIVE {variant} {row['status']}",flush=True)
    for row in report['primitive_cases']:
        if row['status']=='VERIFIED':
            row['median_usec_by_size']={str(s['bytes']):statistics.median(x['measurements'][i]['elapsed_usec'] for x in row['samples']) for i,s in enumerate(row['samples'][0]['measurements'])}


def run_native_prototypes(docker,work,base,report,repeats):
    context=work/'native-prototypes';context.mkdir()
    for f in ('bakeoff_native_micro.c','bakeoff_primitives.h'):(context/f).write_bytes((DIRECTORY/f).read_bytes())
    (context/'Dockerfile').write_text(NATIVE_RECIPE,encoding='utf-8')
    try:image=docker.build(context,'bake-native-prototypes',extra=('--build-arg',f'BASE_IMAGE={base}'))
    except Exception as exc:
        report['prototype_build_error']=str(exc);return
    for mode in (*SCHEDULERS,*C_KERNELS):
        row={'variant':mode,'scope':'NATIVE_ONLY_NOT_BEND_INTEGRATED','status':'FAIL','samples':[]}
        report['prototype_cases'].append(row)
        try:
            for rep in range(1,repeats+1):
                name=f'py3-bake-prototype-{mode}-{rep}-{docker.token}'
                try:
                    result=docker.call(*docker.run_args(name),*RESOURCE_ARGS,'--pull=never',image,mode,timeout=45,check=False)
                    if result.returncode:raise RuntimeError(f'prototype exit={result.returncode}: {result.stderr[-1000:]}')
                    if mode in SCHEDULERS:
                        data=json.loads(result.stdout)
                        if data['verified_events']!=200:raise ValueError('missing wakeup events')
                        row['samples'].append({'repeat':rep,**data})
                    else:row['samples'].append({'repeat':rep,'measurements':verify_micro(C_KERNELS[mode],result.stdout)})
                finally:remove(docker,name)
            row['status']='VERIFIED'
        except Exception as exc:row['detail']=str(exc)[-4000:]
        print(f"SEH_BAKEOFF_PROTOTYPE {mode} {row['status']}",flush=True)


def build_service(docker,work,base,code,variant,policy,receive,b64,report):
    row={'variant':variant,'policy':policy,'native_receive':receive,'native_base64':b64,'status':'BUILD_FAILED'}
    report['service_builds'].append(row)
    try:
        if variant==BASELINE_NAME:
            if (policy,receive,b64)!=(BASELINE_POLICY,True,True):raise ValueError('pinned baseline configuration mismatch')
            generated=lower_experimental_baseline(code)
        else:generated=lower_variant(code,policy,receive,b64)
        row['generated_sha256']=hashlib.sha256(generated.encode()).hexdigest()
        context=work/('service-'+variant);context.mkdir();effect_files(context,generated)
        (context/'service.bend').write_text(generated,encoding='utf-8')
        (context/'native_crypto.c').write_bytes((DIRECTORY/'native_crypto.c').read_bytes())
        if variant==BASELINE_NAME:row['runtime_sha256']=verify_experimental_runtime(context)
        (context/'Dockerfile').write_text(SERVICE_RECIPE if receive or b64 or policy=='event_ready' else RECIPE,encoding='utf-8')
        image=docker.build(context,'bake-service-'+variant.replace('_','-'),extra=('--build-arg',f'BASE_IMAGE={base}'))
        row['status']='PASS'
        return image
    except Exception as exc:row['detail']=str(exc)[-5000:];return None
    finally:print(f"SEH_BAKEOFF_BUILD {variant} {row['status']}",flush=True)


def run_regression(docker,reference,image,variant,source,report,expected):
    private,public=disposable_identity();server=f'py3-bake-{variant}-reg-{docker.token}';client=server+'-probe'
    row={'variant':variant,'status':'FAIL'};report['service_regressions'].append(row)
    try:
        launch(docker,server,image,public)
        if variant!='python' and docker.call('exec',server,'readlink','/proc/1/exe').stdout.strip()!='/usr/local/bin/seh-native':raise RuntimeError('unexpected executable')
        args=docker.run_args(client);args[args.index('--network')+1]=f'container:{server}'
        script=source+f'\nprint(json.dumps(production_probe({PORT},{private!r},"regression",0),sort_keys=True))\n'
        result=docker.call(*args,'-i','--pull=never',reference,'python','-',input=script,timeout=180,check=False)
        if result.returncode:raise RuntimeError(f'regression exit={result.returncode}: {result.stderr[-2000:]}')
        actual=json.loads(result.stdout)
        if len(actual)!=40:raise RuntimeError('wrong regression observation count')
        if expected is not None and actual!=expected:
            row['mismatches']=[k for k in sorted(set(actual)|set(expected)) if actual.get(k)!=expected.get(k)]
            raise RuntimeError('regression differential mismatch')
        row.update(status='VERIFIED',observations=40,result=actual)
        return actual
    except Exception as exc:row['detail']=safe_error(exc,private);return None
    finally:
        remove(docker,client);remove(docker,server)
        print(f"SEH_BAKEOFF_REGRESSION {variant} {row['status']}",flush=True)


def run_idle(docker,reference,image,variant,rep,source,report):
    private,public=disposable_identity();server=f'py3-bake-{variant}-{rep}-idle-{docker.token}'
    scope='authenticated_tunnel_and_one_idle_stream';row={'variant':variant,'repeat':rep,'scope':scope,'status':'FAIL'}
    try:
        launch(docker,server,image,public);time.sleep(1)
        row.update(connected_idle(docker,reference,server,server+'-probe',source,private))
        if row.get('average_cpu_cores') is None:raise RuntimeError('idle CPU accounting unavailable')
        row['status']='MEASURED'
    except Exception as exc:row['detail']=safe_error(exc,private)
    finally:remove(docker,server);report['service_idle'].append(row)


def run_workload(docker,reference,image,variant,rep,workload,source,report):
    label=workload[0];private,public=disposable_identity();server=f'py3-bake-{variant}-{rep}-{label}-{docker.token}';client=server+'-probe'
    row={'variant':variant,'repeat':rep,'workload':label,'status':'FAIL'}
    try:
        launch(docker,server,image,public)
        if variant!='python' and docker.call('exec',server,'readlink','/proc/1/exe').stdout.strip()!='/usr/local/bin/seh-native':raise RuntimeError('unexpected executable')
        before=resource_snapshot(docker,server);data=probe(docker,reference,server,client,source,private,workload);after=resource_snapshot(docker,server)
        row.update(status='MEASURED',result=data,resource_before=before,resource_after=after,cpu_usage_delta_usec=delta(before,after))
        if not safe_metrics(row):raise RuntimeError('invalid timing evidence')
    except Exception as exc:row.update(status='FAIL',detail=safe_error(exc,private))
    finally:
        remove(docker,client);remove(docker,server);report['service_cases'].append(row)
    print(f"SEH_BAKEOFF_RELAY {variant} r{rep} {label} {row['status']}"+(f" rtt50_ms={data['median_roundtrip_ms']:.3f} bytes_per_sec={data['aggregate_payload_bytes_per_second']:.0f}" if row['status']=='MEASURED' else ''),flush=True)


def run_matrix(docker,reference,images,source,report,repeats):
    # Fresh server for every workload; peak memory is workload-specific.
    # Alternate order between repetitions to reduce order bias.
    variants=list(images)
    for rep in range(1,repeats+1):
        for variant in (variants if rep%2 else variants[::-1]):
            run_idle(docker,reference,images[variant],variant,rep,source,report)
            for workload in WORKLOADS:run_workload(docker,reference,images[variant],variant,rep,workload,source,report)


def summarize(report,repeats):
    names=sorted({r['variant'] for r in report['service_regressions']});out={}
    for name in names:
        regs=[r for r in report['service_regressions'] if r['variant']==name]
        idle=[r for r in report['service_idle'] if r['variant']==name and r['status']=='MEASURED' and isinstance(r.get('average_cpu_cores'),(int,float))]
        row={'regression_verified':len(regs)==1 and regs[0]['status']=='VERIFIED','workloads':{},'idle_cpu_cores':None,'eligible':False}
        if len(idle)==repeats and all(math.isfinite(x['average_cpu_cores']) and x['average_cpu_cores']>=0 for x in idle):row['idle_cpu_cores']=statistics.median(x['average_cpu_cores'] for x in idle)
        for label,*_ in WORKLOADS:
            selected=[r for r in report['service_cases'] if r['variant']==name and r['workload']==label]
            if len(selected)!=repeats or not all(safe_metrics(x) for x in selected):continue
            measurements={k:statistics.median(x['result'][k] for x in selected) for k in ('median_roundtrip_ms','p95_roundtrip_ms','aggregate_payload_bytes_per_second')}
            peaks=[x['resource_after'].get('memory_peak_bytes') for x in selected]
            if all(isinstance(x,int) and x>0 for x in peaks):measurements['peak_bytes']=max(peaks)
            row['workloads'][label]=measurements
        row['eligible']=row['regression_verified'] and len(row['workloads'])==len(WORKLOADS) and row['idle_cpu_cores'] is not None and all('peak_bytes' in w for w in row['workloads'].values())
        out[name]=row
    return out


def select_policy(summary):
    eligible=[p for p in POLICIES if p!='poll_0' and summary.get(p,{}).get('eligible')]
    if not eligible:return None,'NO_CORRECT_POSITIVE_OR_ADAPTIVE_CANDIDATE'
    cap=[p for p in eligible if summary[p]['idle_cpu_cores']<=.03]
    return min(cap or eligible,key=lambda p:summary[p]['workloads']['baseline']['median_roundtrip_ms']),('IDLE_TARGET_MET' if cap else 'EXPLORATORY_ONLY_IDLE_TARGET_NOT_MET')


def assess(summary,policy):
    reference=summary.get('python',{});out={}
    # Reference idle CPU is not used in relative throughput/memory checks.
    if (not reference.get('regression_verified',reference.get('eligible',False)) or
        set(reference.get('workloads',{}))!={w[0] for w in WORKLOADS} or
        not all('peak_bytes' in w for w in reference['workloads'].values())):return out
    for name,row in summary.items():
        if not row['eligible'] or name in ('python','poll_0'):continue
        workloads=row['workloads'];r=reference['workloads']
        gates={'latency':workloads['baseline']['median_roundtrip_ms']<=1.5,'idle_cpu':row['idle_cpu_cores']<=.03,
               'extended_throughput':workloads['extended']['aggregate_payload_bytes_per_second']>=r['extended']['aggregate_payload_bytes_per_second'],
               'max_throughput':workloads['max_frame']['aggregate_payload_bytes_per_second']>=r['max_frame']['aggregate_payload_bytes_per_second'],
               'concurrent_throughput':all(workloads[x]['aggregate_payload_bytes_per_second']>=r[x]['aggregate_payload_bytes_per_second'] for x in ('four_streams','eight_streams')),
               'peak_memory':all(workloads[x]['peak_bytes']<=r[x]['peak_bytes'] for x in workloads)}
        ratios={x:workloads[x]['aggregate_payload_bytes_per_second']/r[x]['aggregate_payload_bytes_per_second'] for x in workloads}
        out[name]={'targets':gates,'all_targets_met':all(gates.values()),'throughput_relative_to_python':ratios,'min_throughput_ratio':min(ratios.values())}
    return out


def compare_experimental_baseline(summary):
    baseline=summary.get(BASELINE_NAME,{})
    if not baseline.get('eligible'):return {}
    out={}
    for name,row in summary.items():
        if not row.get('eligible'):continue
        workloads={}
        for label,*_ in WORKLOADS:
            measured=row['workloads'][label];control=baseline['workloads'][label]
            workloads[label]={
                'throughput_ratio':measured['aggregate_payload_bytes_per_second']/control['aggregate_payload_bytes_per_second'],
                'median_latency_ratio':measured['median_roundtrip_ms']/control['median_roundtrip_ms'],
                'p95_latency_ratio':measured['p95_roundtrip_ms']/control['p95_roundtrip_ms'],
                'peak_memory_ratio':measured['peak_bytes']/control['peak_bytes']}
        out[name]={'workloads':workloads,'idle_cpu_cores_delta':row['idle_cpu_cores']-baseline['idle_cpu_cores']}
    return out


def run_bakeoff(docker,root,work,native,report,*,repeats=2,baseline_only=False):
    report.update(bakeoff_gate='INCOMPLETE',bakeoff_scope='ISOLATED_NOT_DEPLOYABLE',primitive_cases=[],prototype_cases=[],service_builds=[],service_regressions=[],service_cases=[],service_idle=[])
    if report.get('bend_version')!='bend 2.0.40':raise RuntimeError('native effect ABI requires exact Bend 2.0.40')
    sources=[(root/p).read_text(encoding='utf-8') for p in ('main_computer/seh/relay.py','main_computer/slh/authenticator.py','main_computer/seh/stream_writer.py')]
    code=lower_production(*sources,port=PORT);sha=hashlib.sha256(code.encode()).hexdigest()
    if sha!=BASELINE_SHA:raise RuntimeError('historical control source drift; refuse experimental rewrites')
    baseline=lower_experimental_baseline(code)
    report['bakeoff_baseline_sha256']=hashlib.sha256(baseline.encode()).hexdigest()
    report['bakeoff_historical_control_sha256']=sha
    report['experimental_baseline']=baseline_record()
    report['production_promotion']=False
    report['bakeoff_design']={'repeats':repeats,'workloads':WORKLOADS,'resources':RESOURCE_ARGS,'compression':False,'peak_scope':'fresh server per workload',
        'primitive_scope':'full output oracle, timing includes conversion in Bend; native-only prototypes not ranked against integrated service',
        'adaptive_scope':'zero poll immediately after successful write; 1 ms when waiting; not exponential backoff',
        'zero_poll_scope':'diagnostic only','event_driven_scope':'native socketpair/eventfd prototypes and pinned Bend single-owner epoll/channel readiness candidate',
        'packed_storage_scope':'isolated array/chunk/word and C storage prototypes; no opaque handle ABI',
        'production_blockers':['whole module linking','unbound runtime mode','isolated lab channels','fragmentation','aggregate resource budgets','runtime configuration','Coolify deployment','security/endurance certification']}
    base=docker.call('inspect','--format','{{.Config.Image}}',native).stdout.strip()
    if not base:raise RuntimeError('missing toolchain image')
    reference=f'py3-bend2-seh-reference:{docker.token}'
    source='\n'.join((DIRECTORY/p).read_text(encoding='utf-8') for p in PROBE_FILES)
    # Prototype and micro failures never hide end-to-end evidence.
    if not baseline_only:
        run_native_prototypes(docker,work,base,report,repeats)
        run_micros(docker,work,base,code,report,repeats)
    expected=run_regression(docker,reference,reference,'python',source,report,None)
    if expected is None:
        report['bakeoff_gate']='REFERENCE_FAILED'
        if baseline_only:report['baseline_gate']='REFERENCE_FAILED'
        return
    images={'python':reference}
    if baseline_only:
        for name,policy,receive,b64 in [('poll_10','poll_10',False,False),(BASELINE_NAME,BASELINE_POLICY,True,True)]:
            image=build_service(docker,work,base,code,name,policy,receive,b64,report)
            if image and run_regression(docker,reference,image,name,source,report,expected) is not None:images[name]=image
        run_matrix(docker,reference,images,source,report,repeats)
        summary=summarize(report,repeats)
        report['service_summary']=summary
        report['performance_relative_to_experimental_baseline']=compare_experimental_baseline(summary)
        report['performance_targets']=assess(summary,BASELINE_POLICY)
        report['baseline_correctness_gate']='VERIFIED' if summary.get(BASELINE_NAME,{}).get('regression_verified') else 'FAIL'
        complete=set(summary)=={'python','poll_10',BASELINE_NAME} and all(r['eligible'] for r in summary.values())
        report['baseline_gate']='VERIFIED' if complete else 'EXPERIMENTS_INCOMPLETE'
        report['bakeoff_gate']='NOT_RUN_BASELINE_ONLY'
        report['bakeoff_target_gate']='MET_EXPERIMENTALLY' if report['performance_targets'].get(BASELINE_NAME,{}).get('all_targets_met') else 'NOT_MET'
        return
    for policy in POLICIES:
        image=build_service(docker,work,base,code,policy,policy,False,False,report)
        if image and run_regression(docker,reference,image,policy,source,report,expected) is not None:images[policy]=image
    run_matrix(docker,reference,images,source,report,repeats)
    summary=summarize(report,repeats);observed,reason=select_policy(summary)
    report['observed_scheduling_policy']=observed;report['observed_policy_selection_status']=reason
    policy=BASELINE_POLICY
    report['selected_experimental_policy']=policy;report['policy_selection_status']='PINNED_EXPERIMENTAL_BASELINE'
    if policy:
        combos={}
        # Full factorial on the pinned baseline policy. A primitive's isolated speed
        # does not automatically qualify it for combination.
        for name,receive,b64 in [('native_receive',True,False),('native_base64',False,True),('native_combined',True,True)]:
            image=build_service(docker,work,base,code,name,policy,receive,b64,report)
            if image and run_regression(docker,reference,image,name,source,report,expected) is not None:combos[name]=image
        run_matrix(docker,reference,combos,source,report,repeats)
    summary=summarize(report,repeats);report['service_summary']=summary;targets=assess(summary,policy);report['performance_targets']=targets
    report['performance_relative_to_experimental_baseline']=compare_experimental_baseline(summary)
    winners=[n for n,r in targets.items() if r['all_targets_met']]
    report['experimental_target_winner']=max(winners,key=lambda n:targets[n]['min_throughput_ratio']) if winners else None
    report['production_promotion']=False
    expected_service={'python',*POLICIES,'native_receive','native_base64','native_combined'}
    full=(set(summary)==expected_service and all(r['eligible'] for r in summary.values()) and
          len(report['primitive_cases'])==len(VARIANTS) and all(r['status']=='VERIFIED' for r in report['primitive_cases']) and
          len(report['prototype_cases'])==len(SCHEDULERS)+len(C_KERNELS) and all(r['status']=='VERIFIED' for r in report['prototype_cases']))
    report['baseline_correctness_gate']='VERIFIED' if summary.get(BASELINE_NAME,{}).get('regression_verified') else 'FAIL'
    report['bakeoff_gate']='MEASURED' if full else 'EXPERIMENTS_INCOMPLETE'
    report['bakeoff_target_gate']='MET_EXPERIMENTALLY' if winners else 'NOT_MET'
