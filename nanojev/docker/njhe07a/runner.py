"""Shared host execution for NJHE06A and NJHE07A, no Docker rebuild."""
import importlib.util,json,shutil,subprocess,sys,time,uuid
from datetime import datetime,timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent;NANO=HERE.parents[1];BASE=HERE.parent/'njhe05';REPORTS=NANO.parent/'runtime/reports/nanojev-he'
sys.path[:0]=[str(BASE),str(HERE.parent/'njhe05e1'),str(HERE.parent/'njhe05e10')]
from bench_common import require,save,load
from telemetry import Tail
from gpu_samples import sample_gpu,summarize
spec=importlib.util.spec_from_file_location('njhe05_host',BASE/'host.py');h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)

def root_for(tag):
    p=REPORTS/tag/('run-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]);p.mkdir(parents=True);return p

def qualify(a,root):
    qp,q=h.select_qualification(REPORTS,a.qualification);h.checked(['docker','image','inspect',q['image']],root/'image-inspect.log');h.checked(['docker','volume','inspect',q['source_volume']],root/'source-volume-inspect.log');return qp,q

def arguments(p):
    p.add_argument('--qualification');p.add_argument('--threads',type=int,default=2);p.add_argument('--reserve-gib',type=int,default=12);p.add_argument('--stage-seconds',type=int,default=1800);p.add_argument('--trial-seconds',type=int,default=3600);p.add_argument('--memory',default='18g')

def limits(a):require(a.trial_seconds>=a.stage_seconds>=30 and 12<=a.reserve_gib<=128 and 1<=a.threads<=8,'RESOURCE_GUARDS')

def trial(a,q,root,tag,case,script,extra,fixture=None,kernel_trace=False):
    dest=root/case;dest.mkdir();name='nanojev-'+tag.lower()+'-'+uuid.uuid4().hex;vol=name+'-work';proc=None;created=False;data={};reason=None;tail=Tail();start=time.monotonic()
    print(tag,'CASE',case,flush=True)
    try:
        require(shutil.disk_usage(NANO).free>=a.reserve_gib*1024**3,'HOST_DISK_RESERVE');h.checked(['docker','volume','create','--label','nanojev.experiment='+tag,vol],dest/'volume-create.log');created=True
        cmd=['docker','run','--rm','--init','--name',name,'--gpus','device=0','--network','none','--memory',a.memory,'--memory-swap',a.memory,'--mount',f'type=volume,source={q["source_volume"]},target=/cerium,readonly','--mount',f'type=volume,source={vol},target=/work','--mount',f'type=bind,source={NANO},target=/repo,readonly','--mount',f'type=bind,source={BASE},target=/baseline,readonly','--mount',f'type=bind,source={HERE},target=/profile,readonly','-w','/work','-e','PYTHONPATH=/cerium:/cerium/build/cerium/python','-e','LD_LIBRARY_PATH=/cerium/build/cerium/runtime']
        if fixture:cmd+=['--mount',f'type=bind,source={fixture},target=/fixture,readonly']
        worker=['/cerium/venv_cerium/bin/python3','-u',script,'--case',case,'--threads',str(a.threads),'--reserve-gib',str(a.reserve_gib),*extra]
        cmd += [q['image'],*(['bash','/profile/trace.sh',*worker] if kernel_trace else worker)]
        heartbeat=time.monotonic();prev=None
        with (dest/'run.log').open('wb') as log,(dest/'gpu.jsonl').open('w',encoding='utf-8') as samples:
            proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT)
            while proc.poll() is None:
                now=time.monotonic();tail.poll(dest/'run.log');data=dict(tail.progress);stamp=(data.get('current_node'),data.get('phase'),data.get('completed_nodes'))
                if stamp!=prev:prev=stamp;heartbeat=now;print(tag,'FRONTIER',case,stamp,flush=True)
                samples.write(json.dumps(dict(sample_gpu(),case=case,node=stamp[0],phase=stamp[1],host_elapsed_seconds=now-start))+'\n');samples.flush()
                if shutil.disk_usage(NANO).free<a.reserve_gib*1024**3:reason='HOST_DISK_RESERVE'
                elif now-start>=a.trial_seconds:reason='TRIAL_TIME_BUDGET'
                elif now-heartbeat>=a.stage_seconds:reason='STAGE_TIME_BUDGET'
                if reason:break
                time.sleep(1)
            if reason:subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False)
            try:proc.wait(timeout=30)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
        tail.poll(dest/'run.log');data=tail.final if tail.final is not None else dict(tail.progress);data['container_exit']=proc.returncode
        if reason:data.update(status='LIMIT',reason=reason)
        elif tail.final is None:data.update(status='FRONTIER_TELEMETRY',error='FINAL_REPORT_MISSING')
        elif proc.returncode:data['status']='FRONTIER_CONTAINER' if str(data.get('status')).startswith('PASS') else data.get('status','FRONTIER_CONTAINER')
        data['gpu_telemetry']=summarize(dest/'gpu.jsonl')
        if kernel_trace:
            raw=(dest/'run.log').read_text(errors='replace');data['kernel_trace_status']='AVAILABLE_IN_RUN_LOG' if 'NJHE07A_TRACE_STATS_PASS' in raw else 'UNAVAILABLE_OR_FAILED';data['trace_log']=str(dest/'run.log')
    except Exception as exc:data.update(status='FRONTIER_HOST',error=repr(exc))
    finally:
        if proc is not None and proc.poll() is None:
            try:subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False)
            except (OSError,subprocess.SubprocessError):pass
            try:proc.wait(timeout=30)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
        if created:
            try:
                if subprocess.run(['docker','volume','rm',vol],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False).returncode:data['cleanup_warning']=vol
            except (OSError,subprocess.SubprocessError):data['cleanup_warning']=vol
    data.update(case=case,host_trial_seconds=time.monotonic()-start);save(dest/'trial.json',data);print(tag,'RESULT',case,data.get('status'),flush=True);return data
