"""Single Linux campaign process and container-local, durable resource sampling."""
from __future__ import annotations
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time


def atomic_json(path, value):
    path = Path(path)
    tmp = path.with_name(path.name + '.tmp')
    with tmp.open('w', encoding='utf-8') as f:
        json.dump(value, f, indent=2, sort_keys=True)
        f.write('\n'); f.flush(); os.fsync(f.fileno())
    tmp.replace(path)


def read(path):
    try: return Path(path).read_text().strip()
    except OSError: return None


def append(path, value):
    with Path(path).open('a', encoding='utf-8') as f:
        f.write(json.dumps(value, sort_keys=True)+'\n'); f.flush(); os.fsync(f.fileno())


def sample():
    import psutil
    cg = Path('/sys/fs/cgroup')
    files = ('memory.current','memory.peak','memory.max','memory.events',
             'memory.swap.current','memory.swap.max','memory.swap.peak','memory.swap.events','pids.current','pids.max',
             'cpu.stat','cpu.max','memory.pressure','io.pressure','cpu.pressure')
    counters = {name:read(cg/name) for name in files}
    # Container's PID namespace, not other host applications; no process arguments.
    procs = []
    for p in psutil.process_iter(['pid','ppid','name','memory_info','cpu_times']):
        try:
            a = p.info; m = a['memory_info']; cpu = a['cpu_times']
            procs.append(dict(pid=a['pid'],ppid=a['ppid'],name=a['name'],
                              rss=m.rss if m else 0,cpu_seconds=cpu.user+cpu.system if cpu else None))
        except (psutil.NoSuchProcess, psutil.AccessDenied): pass
    return {'epoch':time.time(),'kind':'container_sample','cgroup':counters,
            'guest_meminfo':read('/proc/meminfo'),'processes':sorted(procs,key=lambda p:p['rss'],reverse=True)[:30]}


def record_sample(folder, stats):
    row=sample(); cg=row['cgroup']
    swap=cg.get('memory.swap.current')
    if swap is not None and swap.isdigit():
        stats['observed_swap_peak_bytes']=max(stats.get('observed_swap_peak_bytes',0),int(swap))
    row['observed_swap_peak_bytes']=stats.get('observed_swap_peak_bytes')
    append(folder/'container-resource.jsonl',row)
    def compact(value): return str(value).replace('\n',',')
    meminfo=dict(line.split(':',1) for line in (row.get('guest_meminfo') or '').splitlines() if ':' in line)
    # CPU time is cumulative per process; compare successive samples to measure progress.
    # Show the largest processes rather than mistaking the waiting Python parent's CPU for Bend's.
    active=';'.join(f"{p['name']}:{p['pid']}:rss={p['rss']}:cpu_s={p['cpu_seconds']}"
                    for p in row['processes'][:3])
    print('PY2BEND_DOCKER RESOURCE',
          'memory='+str(cg['memory.current']), 'peak='+str(cg['memory.peak']),
          'limit='+str(cg['memory.max']), 'events='+compact(cg['memory.events']),
          'swap='+str(swap), 'swap_limit='+str(cg.get('memory.swap.max')),
          'swap_peak_observed='+str(row['observed_swap_peak_bytes']),
          'swap_peak_kernel='+str(cg.get('memory.swap.peak')),
          'swap_events='+compact(cg.get('memory.swap.events')),
          'vm_swap_free='+meminfo.get('SwapFree','unknown').strip().replace(' ','_'),
          'memory_pressure='+compact(cg.get('memory.pressure')),
          'cpu='+compact(cg.get('cpu.stat')), 'processes='+active,flush=True)


def monitor(folder, stop, interval=5, stats=None):
    if stats is None: stats={}
    while not stop.is_set():
        try: record_sample(folder,stats)
        except Exception as exc:
            print('PY2BEND_DOCKER MONITOR_ERROR',str(exc),flush=True)
        stop.wait(interval)


def main(argv=None):
    args=list(sys.argv[1:] if argv is None else argv)
    if len(args)<2 or os.environ.get('PY2BEND_EXECUTION_BACKEND')!='docker-v1' or sys.platform!='linux':
        raise SystemExit('Container entrypoint only; use docker_toolchain on the host')
    folder=Path(args.pop(0)).resolve(); module=args.pop(0)
    if not folder.is_relative_to(Path('/workspace/runtime/reports').resolve()):
        raise SystemExit('Report directory outside designated evidence mount')
    folder.mkdir(parents=True,exist_ok=True)
    if any(a=='--wsl' or a.startswith('--wsl=') for a in args):
        raise SystemExit('Direct WSL execution retired for this backend')
    env=dict(os.environ); env.pop('BENDTT',None)
    # Actual entrypoint runs under Linux Python; existing native branches execute
    # Bend/Lean directly and preserve the original proof acceptance conditions.
    if module=='@smoke': command=['sh','/opt/py2bend/smoke.sh']
    else: command=[sys.executable,'-u','-m','tools.python3_to_bend2.'+module,*args]
    report={'schema':'py2bend.docker.guest.v1','status':'RUNNING','module':module,
            'args':args,'image_id':env.get('PY2BEND_IMAGE_ID'),'production_promotion':False,
            'started_epoch':time.time()}
    # Linux-only: record the inherited OS limit and requested JSC allowance.
    # The latter is a configuration value, not proof that Bun honors it.
    import resource
    soft,hard=resource.getrlimit(resource.RLIMIT_STACK)
    report['checker_stack']={'os_soft_bytes':soft,'os_hard_bytes':hard,
                             'jsc_requested_bytes':env.get('BUN_JSC_maxPerThreadStackUsage')}
    print('PY2BEND_DOCKER CHECKER_STACK',json.dumps(report['checker_stack'],sort_keys=True),flush=True)
    atomic_json(folder/'guest.json',report)
    stats={}; stop=threading.Event(); worker=threading.Thread(target=monitor,args=(folder,stop),kwargs={'stats':stats},daemon=True)
    worker.start(); child=None
    def terminate(signum, _frame):
        if child is not None and child.poll() is None:
            # Only the child process group inside this isolated container.
            try: os.killpg(child.pid, signum)
            except ProcessLookupError: pass
    signal.signal(signal.SIGTERM,terminate); signal.signal(signal.SIGINT,terminate)
    try:
        child=subprocess.Popen(command,cwd='/workspace',env=env,start_new_session=True)
        rc=child.wait()
        report.update(status='COMMAND_EXITED',exit_code=rc)
    except Exception as exc:
        report.update(status='GUEST_LAUNCH_FAILED',error=str(exc)); rc=125
    finally:
        stop.set(); worker.join(timeout=8)
        try: record_sample(folder,stats)
        except Exception as exc: print('PY2BEND_DOCKER MONITOR_ERROR',str(exc),flush=True)
        report.update(stats)
        report['finished_epoch']=time.time(); atomic_json(folder/'guest.json',report)
    return rc if rc>=0 else 128-rc


if __name__=='__main__':raise SystemExit(main())
