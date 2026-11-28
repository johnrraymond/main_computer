"""Disposable production-equivalence experiments. No live deployment."""
import hashlib
import json
from pathlib import Path
from .production_lowering import lower_production, limits
from .seh_bound_docker import RECIPE, disposable_identity

PORT=8080
RESOURCE_ARGS=('--memory','1g','--memory-swap','1g','--cpus','2')


def resource_snapshot(docker,name):
    # cgroup v2 accounting is container-scoped. Missing metrics are not
    # zero; Docker's final instantaneous stats are supplemental only.
    paths={'cpu_usage_usec':'/sys/fs/cgroup/cpu.stat','memory_peak_bytes':'/sys/fs/cgroup/memory.peak','memory_current_bytes':'/sys/fs/cgroup/memory.current'}
    out={}
    for field,path in paths.items():
        try:
            r=docker.call('exec',name,'cat',path,check=False,timeout=10)
            if r.returncode: continue
            value=r.stdout.strip()
            if field=='cpu_usage_usec': value=dict(line.split() for line in value.splitlines())['usage_usec']
            out[field]=int(value)
        except (ValueError,KeyError,RuntimeError,OSError): pass
    return out


def run_production(docker,root,work,native,report):
    report['production_gate']='SOURCE_LOWERING_FAILED'
    directory=Path(__file__).parent
    sources=[(root/p).read_text(encoding='utf-8') for p in ('main_computer/seh/relay.py','main_computer/slh/authenticator.py','main_computer/seh/stream_writer.py')]
    cfg=limits(sources[0]); report['production_reference_limits']=cfg
    report['production_scope']='EXPERIMENTAL_PRIMARY_ONLY_NOT_DEPLOYABLE'
    report['production_blockers']=['whole-module linking','unbound runtime mode','isolated lab channels','full fragmentation','global byte and admission budgets','configurable runtime host and port','Coolify deployment','security and endurance certification']
    report['production_cases']=[]
    code=lower_production(*sources,port=PORT)
    report['production_generated_sha256']=hashlib.sha256(code.encode()).hexdigest()
    context=work/'production'; context.mkdir()
    (context/'service.bend').write_text(code,encoding='utf-8')
    (context/'native_crypto.c').write_bytes((directory/'native_crypto.c').read_bytes())
    (context/'Dockerfile').write_text(RECIPE,encoding='utf-8')
    base=docker.call('inspect','--format','{{.Config.Image}}',native).stdout.strip()
    if not base: raise RuntimeError('missing toolchain image')
    report['production_gate']='NATIVE_BUILD_FAILED'
    image=docker.build(context,'production',extra=('--build-arg',f'BASE_IMAGE={base}'))
    reference=f'py3-bend2-seh-reference:{docker.token}'
    probe='\n'.join((directory/p).read_text(encoding='utf-8') for p in ('seh_bound_probe.py','seh_relay_probe.py','seh_production_probe.py'))
    inventory=[('regression',0),('benchmark',0),('extended_frame',0),('max_frame',cfg['MAX_FRAME']),('fragmentation',0),('pending_capacity',cfg['MAX_PENDING_CLIENTS']),('stream_capacity',cfg['MAX_CLIENTS']),('lab_isolation',0),('listener_endurance',4100)]
    report['production_gate']='PROBE_FAILED'
    for case,limit in inventory:
        row={'name':case}; report['production_cases'].append(row)
        for mode,server_image in [('reference',reference),('candidate',image)]:
            private,public=disposable_identity()
            name=f'py3-bend2-seh-prod-{mode}-{case}-{docker.token}'
            probe_name=name+'-probe'
            try:
                docker.call(*docker.run_args(name),*RESOURCE_ARGS,'-d','--pull=never','-e','SEH_SLH_PUBLIC_KEY_B64='+public,'-e','SEH_PORT='+str(PORT),server_image)
                if mode=='candidate':
                    exe=docker.call('exec',name,'readlink','/proc/1/exe').stdout.strip()
                    if exe!='/usr/local/bin/seh-native': raise RuntimeError('unexpected candidate process')
                before=resource_snapshot(docker,name) if case=='benchmark' else {}
                args=docker.run_args(probe_name); args[args.index('--network')+1]=f'container:{name}'
                script=probe+'\nprint(json.dumps(production_probe('+str(PORT)+','+repr(private)+','+repr(case)+','+str(limit)+'),sort_keys=True))\n'
                result=docker.call(*args,'-i','--pull=never',reference,'python','-',input=script,timeout=240 if case=='listener_endurance' else 120,check=False)
                if result.returncode: raise RuntimeError(f'probe exit={result.returncode}: {result.stderr[-1000:]}')
                data=json.loads(result.stdout); row[mode]={'status':'PASS','result':data}
                if case=='benchmark':
                    after=resource_snapshot(docker,name)
                    row[mode]['resource_before']=before; row[mode]['resource_after']=after
                    if 'cpu_usage_usec' in before and 'cpu_usage_usec' in after:
                        row[mode]['cpu_usage_delta_usec']=after['cpu_usage_usec']-before['cpu_usage_usec']
                    stats=docker.call('stats','--no-stream','--format','{{json .}}',name,check=False,timeout=15)
                    if stats.returncode==0:
                        try: row[mode]['docker_stats_snapshot']=json.loads(stats.stdout)
                        except ValueError: pass
            except Exception as exc:
                row[mode]={'status':'FAIL','detail':str(exc).replace(private,'[REDACTED]')}
            finally:
                # Remove each server/probe before the next experiment. Global
                # cleanup remains authoritative and retries failed removals.
                for container in (probe_name,name):
                    try: docker.call('rm','-f',container,check=False,timeout=30)
                    except Exception: pass
        r,c=row['reference'],row['candidate']
        row['status']=('REFERENCE_FAILED' if r['status']!='PASS' else 'CANDIDATE_FAILED' if c['status']!='PASS' else 'MEASURED' if case=='benchmark' else 'VERIFIED' if r['result']==c['result'] else 'DIFFERENTIAL_FAILED')
        print(f"SEH_PRODUCTION {case} {row['status']}",flush=True)
    # A green inventory is still not a release gate: explicit blockers remain.
    report['production_gate']='EXPERIMENTS_PASS' if all(r['status'] in ('VERIFIED','MEASURED') for r in report['production_cases']) else 'EXPERIMENTS_INCOMPLETE'
