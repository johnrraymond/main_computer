"""Read-only proof-run telemetry. No Docker/WSL reset, service change or global kills.

Host and guest samples are independently durable. A single guest process samples
/proc; its stdin is also its lifetime lease. A failed proof is never certified by
telemetry. Missing heartbeat is an interruption, not a mathematical verdict.
"""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

# Run using Linux's Python 3 in the same default distro as the proof launcher.
# Only constant source is executed; the interval and run token are argv values.
GUEST = r'''
import json, os, select, shutil, subprocess, sys, time
from pathlib import Path
interval = float(sys.argv[1]); token = sys.argv[2]
# A private Linux-side copy survives a Windows launcher failure if the guest
# filesystem survives. The host also receives a separate copy of every sample.
p = Path('/var/tmp') / ('mc-seh-proof-watch-' + token + '.jsonl')
try:
    fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    logfile = os.fdopen(fd, 'w', encoding='utf-8', buffering=1)
except OSError:
    logfile = None

def read(path):
    try: return Path(path).read_text().strip()
    except OSError as e: return 'UNAVAILABLE: ' + str(e)

def command(argv, full=False):
    try:
        q = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors='replace', timeout=3)
        return {'exit':q.returncode, 'stdout':q.stdout if full else q.stdout[-16000:], 'stderr':q.stderr[-2000:]}
    except (OSError, subprocess.TimeoutExpired) as e: return {'error':str(e)}

def emit(data):
    data.update(epoch=time.time(), monotonic=time.monotonic())
    line=json.dumps(data, ensure_ascii=True, separators=(',',':'))
    if logfile is not None:
        logfile.write(line+'\n'); logfile.flush(); os.fsync(logfile.fileno())
    print('SEH_GUEST '+line, flush=True)

def cg(pid):
    base=Path('/sys/fs/cgroup')
    path=read('/proc/%s/cgroup'%pid)
    for l in path.splitlines():
        if l.startswith('0::'):
            target=base/l[3:].lstrip('/')
            return {'path':l[3:], **{k:read(target/k) for k in ('memory.current','memory.max','memory.events','memory.swap.current','memory.swap.max','pids.current','pids.max')}}
    return {'path':path, 'note':'cgroup v2 unavailable'}

emit({'kind':'ready','linux_log':str(p) if logfile else None,'boot_id':read('/proc/sys/kernel/random/boot_id'),'kernel':os.uname().release,'pid':os.getpid()})
start=time.monotonic(); next_due=start; last_kernel=0
while time.monotonic()-start < 24*3600:
    now=time.monotonic(); requested=False
    ready,_,_=select.select([sys.stdin.buffer],[],[],max(0,next_due-now))
    if ready:
        # All requests are one-byte triggers, never executable code.
        data=os.read(sys.stdin.fileno(),4096)
        if not data: break
        requested=True
    mem={}
    for line in read('/proc/meminfo').splitlines():
        key,sep,val=line.partition(':')
        if sep and key in ('MemTotal','MemAvailable','MemFree','SwapTotal','SwapFree','Committed_AS','CommitLimit','Slab','SReclaimable','PageTables','KernelStack','Dirty','Writeback'):
            mem[key]=val.strip()
    vm={}
    for line in read('/proc/vmstat').splitlines():
        key,_,val=line.partition(' ')
        if key in ('oom_kill','pswpin','pswpout','pgmajfault','pgscan_direct','pgscan_kswapd','allocstall_normal','allocstall_movable'): vm[key]=val
    processes=command(['ps','-eo','pid,ppid,etime,time,pcpu,rss,vsz,stat,comm','--sort=-rss'], full=True)
    rows=processes.get('stdout','').splitlines()
    # Preserve top memory users plus all compiler/toolchain processes, including
    # ones left behind by earlier invocations. Do not log command arguments.
    selected=[]; groups={}
    for i,line in enumerate(rows):
        fields=line.split(None,8)
        if i==0 or len(fields)!=9: continue
        comm=fields[-1].lower()
        if any(x in comm for x in ('bend','lean','clang','gcc','node','hvm','rustc','cc1')):
            selected.append(line)
            groups[fields[0]]=cg(fields[0])
    report={'kind':'sample','triggered':requested,'meminfo':mem,'vmstat':vm,
            'pressure':{n:read('/proc/pressure/'+n) for n in ('memory','cpu','io')},
            'loadavg':read('/proc/loadavg'),'uptime':read('/proc/uptime'),
            'processes_top':rows[:21],'compiler_processes':selected,
            'ps_error':processes.get('error') or processes.get('stderr'),
            'monitor_cgroup':cg(os.getpid()),'compiler_cgroups':groups,
            'disk_free_bytes':{x:shutil.disk_usage(x).free for x in ('/','/tmp','/var/tmp')}}
    if now-last_kernel>=30 or last_kernel==0:
        report['kernel_tail']=command(['dmesg','--level=err,warn','--color=never'])
        last_kernel=now
    emit(report); next_due=time.monotonic()+interval
emit({'kind':'stopped'})
if logfile is not None: logfile.close()
'''


def host_commit():
    """Windows commit accounting, distinct from physical memory and RSS."""
    if sys.platform != 'win32': return None
    from ctypes import wintypes
    class PERFORMANCE_INFORMATION(ctypes.Structure):
        _fields_ = [('cb',wintypes.DWORD)]+[(n,ctypes.c_size_t) for n in (
            'CommitTotal','CommitLimit','CommitPeak','PhysicalTotal','PhysicalAvailable',
            'SystemCache','KernelTotal','KernelPaged','KernelNonpaged','PageSize')]+[
            (n,wintypes.DWORD) for n in ('HandleCount','ProcessCount','ThreadCount')]
    info=PERFORMANCE_INFORMATION(); info.cb=ctypes.sizeof(info)
    if not ctypes.WinDLL('psapi',use_last_error=True).GetPerformanceInfo(ctypes.byref(info),info.cb):
        raise OSError(ctypes.get_last_error(),'GetPerformanceInfo failed')
    return {n:getattr(info,n)*info.PageSize for n in ('CommitTotal','CommitLimit','CommitPeak')}


def host_snapshot():
    import psutil  # already a Main Computer requirement
    mem=psutil.virtual_memory(); swap=psutil.swap_memory()
    result={'physical_total_bytes':mem.total,'physical_available_bytes':mem.available,
            'swap_total_bytes':swap.total,'swap_free_bytes':swap.free,'processes':[]}
    try: result['windows_commit_bytes']=host_commit()
    except Exception as exc: result['commit_error']=str(exc)
    for p in psutil.process_iter(['pid','ppid','name','memory_info','cpu_times','num_threads']):
        try:
            a=p.info; name=(a['name'] or '').lower()
            if not (name.startswith(('wsl','vmmem','docker','com.docker','vmcompute','vmwp','bend','lean')) or a['pid']==os.getpid()): continue
            m=a['memory_info']; c=a['cpu_times']
            result['processes'].append({'pid':a['pid'],'ppid':a['ppid'],'name':a['name'],
                    'rss_bytes':m.rss if m else None,'private_bytes':getattr(m,'private',None),
                    'cpu_seconds':c.user+c.system if c else None,'threads':a['num_threads']})
        except (psutil.NoSuchProcess,psutil.AccessDenied): continue
    return result


# Windows event collection is independent of the WSL launcher. Restricted time
# window and relevant providers only; no Docker API calls or service actions.
EVENTS = r'''
$ErrorActionPreference='SilentlyContinue'
$since=(Get-Date).AddMinutes(-30)
$providers='Lxss|WSL|Hyper-V|Host.Compute|Resource-Exhaustion|Docker|Service Control Manager'
$logs=@('System','Application')
$logs+=@(Get-WinEvent -ListLog '*Lxss*','*WSL*','*Hyper-V-Compute*' | Where-Object IsEnabled | Select-Object -ExpandProperty LogName)
foreach($log in ($logs | Select-Object -Unique)) {
  Get-WinEvent -FilterHashtable @{LogName=$log;StartTime=$since} -MaxEvents 250 |
    Where-Object { $_.ProviderName -match $providers -or $log -notin @('System','Application') } |
    Select-Object -First 40 TimeCreated,Id,LevelDisplayName,ProviderName,Message |
    ConvertTo-Json -Depth 3 -Compress
}
Get-Service WslService,LxssManager,vmcompute,com.docker.service | Select-Object Name,Status | ConvertTo-Json -Compress
'''


class ProofWatchdog:
    def __init__(self, folder, *, interval=5, heartbeat_timeout=30):
        self.folder=Path(folder); self.interval=interval; self.heartbeat_timeout=heartbeat_timeout
        import uuid
        self.token=uuid.uuid4().hex; self.stop_event=threading.Event(); self.ready=threading.Event()
        self.failure=threading.Event(); self.lock=threading.RLock(); self.last=time.monotonic(); self.case='START'
        self.proc=None; self.threads=[]; self.reason=None; self.linux_log=None; self.count=0; self.host_count=0
        self.events_started=False; self.started=time.monotonic(); self.last_request=0.0
        self.path=self.folder/'watchdog.jsonl'

    def log(self, kind, **data):
        with self.lock:
            record={'kind':kind,'epoch':time.time(),'elapsed_seconds':round(time.monotonic()-self.started,3),'case':self.case,**data}
            with self.path.open('a',encoding='utf-8') as f:
                f.write(json.dumps(record,ensure_ascii=True,default=str)+'\n'); f.flush(); os.fsync(f.fileno())

    def _thread(self, target):
        t=threading.Thread(target=target,daemon=True); self.threads.append(t); t.start(); return t

    def _fail(self, reason):
        if self.stop_event.is_set(): return
        with self.lock:
            if self.failure.is_set(): return
            self.reason=reason; self.failure.set(); self.ready.set()
            self.log('heartbeat_failure',reason=reason)
            print('SEH_MONITOR INFRASTRUCTURE',reason,flush=True)
        self.capture_events()

    def capture_events(self):
        with self.lock:
            if self.events_started: return
            self.events_started=True
        self._thread(self._events)

    def _events(self):
        if sys.platform!='win32': return
        try:
            p=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',EVENTS],capture_output=True,timeout=15)
            from .native_execution import _decode
            self.log('windows_events',exit=p.returncode,stdout=_decode(p.stdout),stderr=_decode(p.stderr))
        except (OSError,subprocess.TimeoutExpired) as exc: self.log('windows_events_error',detail=str(exc))
        # Read only the bounded tail of the existing Docker backend log.
        base=os.environ.get('LOCALAPPDATA')
        if base:
            path=Path(base)/'Docker/log/host/com.docker.backend.exe.log'
            try:
                with path.open('rb') as f:
                    f.seek(max(0,path.stat().st_size-65536)); data=f.read(65536)
                self.log('docker_backend_log_tail',path=str(path),text=data.decode('utf-8',errors='replace'))
            except OSError as exc:self.log('docker_backend_log_unavailable',detail=str(exc))

    def _guest(self):
        from .native_execution import _decode
        try:
            for raw in iter(self.proc.stdout.readline,b''):
                line=_decode(raw).strip()
                if not line.startswith('SEH_GUEST '):
                    self.log('guest_launcher_output',text=line);continue
                try: record=json.loads(line[len('SEH_GUEST '):])
                except ValueError:
                    self.log('guest_bad_sample',text=line);continue
                self.last=time.monotonic()
                if record.get('kind')=='ready':
                    self.linux_log=record.get('linux_log');self.ready.set()
                if record.get('kind')=='sample':
                    self.count+=1
                    mem=record.get('meminfo',{});vm=record.get('vmstat',{})
                    print(f"SEH_MONITOR GUEST case={self.case} available={mem.get('MemAvailable','?')} swap_free={mem.get('SwapFree','?')} oom_kill={vm.get('oom_kill','?')} compiler_processes={len(record.get('compiler_processes',[]))}",flush=True)
                self.log('guest',sample=record)
        except Exception as exc:
            self.log('guest_reader_error',detail=str(exc)); self._fail('GUEST_READER_ERROR')
        finally:
            if not self.stop_event.is_set(): self._fail('GUEST_MONITOR_STREAM_CLOSED exit='+str(self.proc.poll()))

    def _host(self):
        while not self.stop_event.is_set():
            self.sample_host()
            self.stop_event.wait(self.interval)

    def _heartbeat(self):
        # Separate from host collection and from the blocked proof call.
        while not self.stop_event.wait(min(1,self.interval)):
            if time.monotonic()-self.last>self.heartbeat_timeout:
                self._fail('GUEST_HEARTBEAT_TIMEOUT')

    def sample_host(self):
        try:
            sample=host_snapshot(); self.host_count+=1; self.log('host',sample=sample)
            print(f"SEH_MONITOR HOST case={self.case} available_GiB={sample['physical_available_bytes']/2**30:.2f}",flush=True)
        except Exception as exc: self.log('host_sample_error',detail=str(exc))

    def start(self):
        # Retained only for historical callers. Docker has a single container
        # monitor and independent host telemetry; no host Linux session is opened.
        self._fail('DIRECT_WSL_RETIRED: use the Py2Bend Docker toolchain')
        return False

    def boundary(self, case, phase):
        self.case=case; self.log('boundary',phase=phase)
        # Before/after host measurements, plus a guest sample request via the
        # existing session. No extra WSL launches. Never block on a dead pipe.
        self.sample_host()
        if self.proc and not self.failure.is_set() and self.proc.poll() is None and self.last>=self.last_request:
            self.last_request=time.monotonic()
            try: self.proc.stdin.write(b'!'); self.proc.stdin.flush()
            except (OSError,ValueError) as exc: self._fail('GUEST_SAMPLE_REQUEST_FAILED '+str(exc))

    def finish(self):
        self.stop_event.set()
        if self.proc:
            try: self.proc.stdin.close()
            except OSError: pass
            try: self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                # Only our own Windows launcher; no wsl --shutdown or VM kill.
                self.proc.terminate()
                try: self.proc.wait(timeout=3)
                except subprocess.TimeoutExpired: self.proc.kill(); self.proc.wait(timeout=3)
        for t in list(self.threads): t.join(timeout=16 if self.events_started else 2)
        self.log('finish',failure=self.reason,guest_samples=self.count,host_samples=self.host_count)
        return {'status':'INTERRUPTED' if self.failure.is_set() else 'COMPLETED',
                'failure':self.reason,'host_samples':self.host_count,'guest_samples':self.count,
                'log':str(self.path),'linux_log':self.linux_log,'windows_event_capture_requested':self.events_started}
