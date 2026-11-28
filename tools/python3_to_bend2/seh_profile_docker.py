"""Isolated one-variable SEH polling experiments and native diagnostics.

Never promotes an image or changes a service source. Profiled timings are not
included in the uninstrumented comparison. Profiling is best effort under the
existing sandbox; no elevated capabilities or host PID namespace are used.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import statistics
import time

from .production_lowering import lower_production, once
from .seh_bound_docker import RECIPE, disposable_identity
from .seh_production_docker import PORT, RESOURCE_ARGS, resource_snapshot

POLL_INTERVALS=(10,5,2,1,0)
WORKLOADS=(('small',64,1,80),('baseline',1024,1,100),('extended',65536,1,20),
           ('max_frame',1048576,1,3),('four_streams',1024,4,40),('eight_streams',1024,8,40))
REPEATS=2
POLL_CALL='TCP.try_recv_bytes(s,1,10)'
PROBE_FILES=('seh_bound_probe.py','seh_relay_probe.py','seh_production_probe.py','seh_profile_probe.py')
PROFILE_RECIPE='''ARG BASE_IMAGE
FROM ${BASE_IMAGE}
USER 0:0
RUN apt-get update && apt-get install -y --no-install-recommends strace && \\
    (apt-get install -y --no-install-recommends linux-tools-generic || true) && \\
    rm -rf /var/lib/apt/lists/*
USER 65534:65534
'''
# Native profiling runs use a separate wrapper as PID 1. No host PID or host
# mounts; trace only the child that this wrapper starts. It stays alive for
# collection even after the tracer exits and /tmp is still accessible.
TRACE_LAUNCH=r'''set -eu
case "$1" in
  strace) strace -I 1 -f -c -w -S time -o /tmp/syscalls.txt -- /usr/local/bin/seh-native & ;;
  perf) p=$(find /usr/lib/linux-tools -type f -name perf 2>/dev/null | head -n 1 || true)
        if [ -z "$p" ]; then p=$(command -v perf || true); fi
        if [ -z "$p" ]; then echo 'perf unavailable' >&2; exit 69; fi
        printf '%s\n' "$p" > /tmp/perf.path
        "$p" record -F 99 -e cpu-clock -g -o /tmp/perf.data -- /usr/local/bin/seh-native & ;;
  *) exit 64 ;;
esac
pid=$!
printf '%s\n' "$pid" > /tmp/tracer.pid
set +e
wait "$pid"
printf '%s\n' "$?" > /tmp/tracer.exit
while :; do sleep 1; done
'''


def poll_variant(code,ms):
    if ms not in POLL_INTERVALS: raise ValueError('unsupported poll interval')
    return once(code,POLL_CALL,f'TCP.try_recv_bytes(s,1,{ms})')


def delta(before,after):
    if 'cpu_usage_usec' in before and 'cpu_usage_usec' in after:
        value=after['cpu_usage_usec']-before['cpu_usage_usec']
        if value>=0: return value
    return None


def idle_sample(docker,name,seconds=2,*,scope='listener_without_authenticated_tunnel'):
    before=resource_snapshot(docker,name); start=time.monotonic()
    time.sleep(seconds)
    after=resource_snapshot(docker,name); elapsed=time.monotonic()-start
    cpu=delta(before,after)
    return {'seconds':elapsed,'cpu_usage_delta_usec':cpu,
            'average_cpu_cores':None if cpu is None else cpu/1e6/elapsed,
            'resource_before':before,'resource_after':after,'scope':scope}


def connected_idle(docker,reference,server,name,source,private):
    args=docker.run_args(name); args[args.index('--network')+1]=f'container:{server}'
    release='/tmp/seh-profile-idle-release'
    script=source+f'\nprofile_idle_probe({PORT},{private!r},{release!r})\n'
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(docker.call,*args,'-i','--pull=never',reference,'python','-',input=script,timeout=110,check=False)
        deadline=time.monotonic()+30; sample=None
        try:
            while time.monotonic()<deadline and not future.done():
                logs=docker.call('logs',name,check=False,timeout=5)
                if logs.returncode==0 and 'PROFILE_IDLE_READY' in logs.stdout and 'PROFILE_IDLE_END' not in logs.stdout:
                    sample=idle_sample(docker,server,scope='authenticated_tunnel_and_one_idle_stream')
                    # Reject a sample that could overlap teardown: both the
                    # readiness marker and explicit release delimit the
                    # CPU measurement. Verify the probe is still running.
                    if future.done() or 'PROFILE_IDLE_END' in docker.call('logs',name,check=False,timeout=5).stdout:
                        sample=None
                    else:
                        docker.call('exec',name,'touch',release,timeout=10)
                    break
                time.sleep(.2)
            if sample is None:
                remove(docker,name)
                raise RuntimeError('idle sample did not fit the authenticated hold window')
            result=future.result(timeout=20)
            if result.returncode or 'PROFILE_IDLE_COMPLETE' not in result.stdout:
                raise RuntimeError(f'idle probe exit={result.returncode}: {result.stderr[-1000:]}')
            return sample
        finally:
            remove(docker,name)


def launch(docker,name,image,public,*,profile=None):
    opts=[*docker.run_args(name),*RESOURCE_ARGS,'-d','--pull=never','--no-healthcheck',
          '-e','SEH_SLH_PUBLIC_KEY_B64='+public,'-e','SEH_PORT='+str(PORT)]
    if profile: opts+=['--entrypoint','/bin/sh',image,'-c',TRACE_LAUNCH,'profile',profile]
    else: opts+=[image]
    docker.call(*opts)


def remove(docker,name):
    # Global cleanup also retries every resource recorded in Docker.run_args.
    try: docker.call('rm','-f',name,check=False,timeout=30)
    except Exception: pass


def probe(docker,reference,server,name,source,private,workload):
    _,size,streams,rounds=workload
    args=docker.run_args(name); args[args.index('--network')+1]=f'container:{server}'
    script=source+f'\nprint(json.dumps(profile_probe({PORT},{private!r},{size},{streams},{rounds}),sort_keys=True))\n'
    result=docker.call(*args,'-i','--pull=never',reference,'python','-',input=script,timeout=240,check=False)
    if result.returncode: raise RuntimeError(f'probe exit={result.returncode}: {result.stderr[-1800:]}')
    data=json.loads(result.stdout)
    if (data.get('verified_roundtrips')!=streams*rounds or data.get('payload_bytes')!=size
        or data.get('streams')!=streams or data.get('compression') is not False):
        raise RuntimeError('incomplete benchmark evidence')
    return data


def safe_error(exc,private):
    # The ephemeral private PEM is sent via stdin only. Strip both literal and
    # escaped forms defensively if an error reports the submitted source line.
    return str(exc).replace(private,'[REDACTED]').replace(repr(private)[1:-1],'[REDACTED]')


def summarize(rows):
    out=[]
    for variant in ['python',*(f'poll_{ms}' for ms in POLL_INTERVALS)]:
        for workload,*_ in WORKLOADS:
            selected=[r for r in rows if r['variant']==variant and r['workload']==workload]
            good=[r for r in selected if r['status']=='MEASURED']
            if not selected: continue
            row={'variant':variant,'workload':workload,'measured':len(good),'attempted':len(selected)}
            if good:
                for metric in ('aggregate_payload_bytes_per_second','median_roundtrip_ms','p95_roundtrip_ms'):
                    row[metric]=statistics.median(r['result'][metric] for r in good)
                cpu=[r['cpu_usage_delta_usec'] for r in good if r.get('cpu_usage_delta_usec') is not None]
                if cpu: row['container_cpu_delta_usec_median']=statistics.median(cpu)
            out.append(row)
    return out


def run_trace(docker,reference,image,variant,kind,source,report):
    private,public=disposable_identity()
    server=f'py3-bend2-seh-profile-{variant}-{kind}-{docker.token}'; client=server+'-probe'
    row={'variant':variant,'tool':kind,'status':'UNAVAILABLE_OR_FAILED'}
    report['native_profiles'].append(row)
    try:
        launch(docker,server,image,public,profile=kind)
        # Warmup and loaded traffic are traced together. This run's timings
        # are diagnostic only and never enter the uninstrumented summary.
        row['workload']=probe(docker,reference,server,client,source,private,('trace',1024,1,100))
        signal='TERM' if kind=='strace' else 'INT'
        docker.call('exec',server,'sh','-c',f'kill -{signal} "$(cat /tmp/tracer.pid)"')
        docker.call('exec',server,'sh','-c','for i in $(seq 1 50); do test -f /tmp/tracer.exit && exit 0; sleep .2; done; exit 1',timeout=15)
        row['tracer_exit']=docker.call('exec',server,'cat','/tmp/tracer.exit').stdout.strip()
        if kind=='strace':
            result=docker.call('exec',server,'cat','/tmp/syscalls.txt')
            if 'syscall' not in result.stdout or 'total' not in result.stdout: raise RuntimeError('missing strace summary')
            row['syscall_wall_summary']=result.stdout
        else:
            result=docker.call('exec',server,'sh','-c','"$(cat /tmp/perf.path)" report --stdio --no-children -i /tmp/perf.data',timeout=40)
            if 'Samples:' not in result.stdout or 'Overhead' not in result.stdout: raise RuntimeError('missing perf sample report')
            row['cpu_samples']=result.stdout[:60000]
        row['status']='CAPTURED'
    except Exception as exc:
        row['detail']=safe_error(exc,private)
        try:
            logs=docker.call('logs','--tail','30',server,check=False,timeout=10)
            row['diagnostic']=safe_error(RuntimeError((logs.stdout+logs.stderr)[-3000:]),private)
        except Exception: pass
    finally:
        remove(docker,client); remove(docker,server)
    print(f"SEH_PROFILE_NATIVE {variant} {kind} {row['status']}",flush=True)


def run_profile(docker,root,work,native,report,*,repeats=REPEATS,profile=True):
    report.update(profile_gate='SOURCE_LOWERING_FAILED',profile_scope='ISOLATED_EXPERIMENT_NOT_DEPLOYABLE',
                  profile_cases=[],profile_idle=[],profile_builds=[],native_profiles=[])
    directory=Path(__file__).parent
    sources=[(root/p).read_text(encoding='utf-8') for p in ('main_computer/seh/relay.py','main_computer/slh/authenticator.py','main_computer/seh/stream_writer.py')]
    code=lower_production(*sources,port=PORT)
    report['profile_baseline_sha256']=hashlib.sha256(code.encode()).hexdigest()
    report['profile_design']={'poll_ms':list(POLL_INTERVALS),'repeats':repeats,'workloads':WORKLOADS,'compression':False,
                              'resource_args':RESOURCE_ARGS,'cpu_delta_scope':'whole probe incl setup and teardown; not timed interval',
                              'profiled_runs_excluded':True,'memory_peak_scope':'cumulative per server repetition, including earlier workloads','zero_poll':'diagnostic only; may busy-spin or fail'}
    base=docker.call('inspect','--format','{{.Config.Image}}',native).stdout.strip()
    if not base: raise RuntimeError('missing native toolchain image')
    reference=f'py3-bend2-seh-reference:{docker.token}'
    source='\n'.join((directory/p).read_text(encoding='utf-8') for p in PROBE_FILES)
    images={'python':reference}
    report['profile_gate']='BUILD_OR_WORKLOAD_INCOMPLETE'
    for ms in POLL_INTERVALS:
        variant=f'poll_{ms}'; row={'variant':variant,'poll_ms':ms}; report['profile_builds'].append(row)
        try:
            generated=poll_variant(code,ms)
            row['generated_sha256']=hashlib.sha256(generated.encode()).hexdigest()
            context=work/variant; context.mkdir()
            (context/'service.bend').write_text(generated,encoding='utf-8')
            (context/'native_crypto.c').write_bytes((directory/'native_crypto.c').read_bytes())
            (context/'Dockerfile').write_text(RECIPE,encoding='utf-8')
            images[variant]=docker.build(context,'profile-'+variant,extra=('--build-arg',f'BASE_IMAGE={base}'))
            row['status']='PASS'
        except Exception as exc: row.update(status='BUILD_FAILED',detail=str(exc))
        print(f"SEH_PROFILE_BUILD {variant} {row['status']}",flush=True)
    # Alternate order to reduce systematic warm-cache and time-of-run bias.
    variants=list(images)
    for rep in range(repeats):
        for variant in (variants if rep%2==0 else variants[::-1]):
            private,public=disposable_identity()
            server=f'py3-bend2-seh-profile-{variant}-{rep}-{docker.token}'
            try:
                launch(docker,server,images[variant],public)
                if variant!='python':
                    exe=docker.call('exec',server,'readlink','/proc/1/exe').stdout.strip()
                    if exe!='/usr/local/bin/seh-native': raise RuntimeError('unexpected candidate process')
                # Allow startup to settle before measuring listening-only idle.
                time.sleep(1)
                idle=idle_sample(docker,server); idle.update(variant=variant,repeat=rep+1,status='MEASURED')
                report['profile_idle'].append(idle)
                try:
                    idle=connected_idle(docker,reference,server,server+'-idle',source,private)
                    idle.update(variant=variant,repeat=rep+1,status='MEASURED')
                except Exception as exc:
                    idle={'variant':variant,'repeat':rep+1,'scope':'authenticated_tunnel_and_one_idle_stream','status':'FAIL','detail':safe_error(exc,private)}
                report['profile_idle'].append(idle)
                print(f"SEH_PROFILE_IDLE {variant} r{rep+1} {idle['status']}",flush=True)
                for workload in WORKLOADS:
                    label=workload[0]; client=server+'-'+label
                    row={'variant':variant,'repeat':rep+1,'workload':label,'status':'FAIL'}
                    report['profile_cases'].append(row)
                    try:
                        before=resource_snapshot(docker,server)
                        data=probe(docker,reference,server,client,source,private,workload)
                        after=resource_snapshot(docker,server)
                        row.update(status='MEASURED',result=data,resource_before=before,resource_after=after,
                                   cpu_usage_delta_usec=delta(before,after))
                    except Exception as exc: row['detail']=safe_error(exc,private)
                    finally: remove(docker,client)
                    metrics = (f" rtt50_ms={data['median_roundtrip_ms']:.3f} rtt95_ms={data['p95_roundtrip_ms']:.3f} bytes_per_sec={data['aggregate_payload_bytes_per_second']:.0f}" if row['status']=='MEASURED' else '')
                    print(f"SEH_PROFILE {variant} r{rep+1} {label} {row['status']}{metrics}",flush=True)
            except Exception as exc:
                report.setdefault('profile_start_errors',[]).append({'variant':variant,'repeat':rep+1,'detail':safe_error(exc,private)})
            finally: remove(docker,server)
    report['profile_summary']=summarize(report['profile_cases'])
    report['profile_idle_summary']=[]
    for variant in variants:
        for scope in ('listener_without_authenticated_tunnel','authenticated_tunnel_and_one_idle_stream'):
            samples=[r['average_cpu_cores'] for r in report['profile_idle'] if r['variant']==variant and r['scope']==scope and r.get('average_cpu_cores') is not None]
            if samples:
                report['profile_idle_summary'].append({'variant':variant,'scope':scope,'measured':len(samples),'average_cpu_cores_median':statistics.median(samples)})
    report['profile_gate']='MEASURED' if (len(report['profile_cases'])==6*repeats*len(WORKLOADS) and all(r['status']=='MEASURED' for r in report['profile_cases']) and len(report['profile_idle'])==12*repeats and all(r['status']=='MEASURED' and r.get('average_cpu_cores') is not None for r in report['profile_idle'])) else 'EXPERIMENTS_INCOMPLETE'
    # Profile baseline and fastest positive timeout with repeated 1 KiB
    # evidence. Zero is never chosen as a production recommendation.
    eligible=[r for r in report['profile_summary'] if r['variant'] not in ('python','poll_0') and r['workload']=='baseline' and r['measured']==repeats]
    best=min(eligible,key=lambda r:r['median_roundtrip_ms'])['variant'] if eligible else None
    report['profile_fastest_positive_poll_observed']=best
    if profile:
        for variant in dict.fromkeys(('poll_10',best)):
            if variant not in images: continue
            context=work/('diagnostics-'+variant); context.mkdir()
            (context/'Dockerfile').write_text(PROFILE_RECIPE,encoding='utf-8')
            try: image=docker.build(context,'diagnostics-'+variant,extra=('--build-arg',f'BASE_IMAGE={images[variant]}'))
            except Exception as exc:
                report['native_profiles'].append({'variant':variant,'status':'PROFILE_IMAGE_BUILD_FAILED','detail':str(exc)}); continue
            for kind in ('strace','perf'): run_trace(docker,reference,image,variant,kind,source,report)
    report['native_profile_gate']=('NOT_REQUESTED' if not profile else 'CAPTURED' if report['native_profiles'] and all(r['status']=='CAPTURED' for r in report['native_profiles']) else 'PARTIAL_OR_UNAVAILABLE')
