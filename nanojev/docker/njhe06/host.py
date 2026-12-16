"""Bounded native/HE head differential; reuse qualified Cerium deployment."""
import argparse,importlib.util,shutil,subprocess,sys,time,uuid
from pathlib import Path
from datetime import datetime,timezone
HERE=Path(__file__).resolve().parent;NANO=HERE.parents[1];BASE=HERE.parent/'njhe05'
sys.path[:0]=[str(BASE),str(HERE.parent/'njhe05e1'),str(HERE)]
from bench_common import require,save,load,pct
from telemetry import Tail
from head_math import digest_file,acceptable,source_digest
spec=importlib.util.spec_from_file_location('njhe05_host',BASE/'host.py');h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)


def trial(a,q,root,fixture,manifest,offset,repeat):
    row=manifest['rows'][offset];case=f'{row["stage"]}-r{repeat}';dest=root/case;dest.mkdir();name='nanojev-njhe06-'+uuid.uuid4().hex;volume=name+'-work';proc=None;created=False;reason=None;data={};peak=None;start=time.monotonic()
    print('NJHE06 CASE',case,flush=True)
    try:
        h.checked(['docker','volume','create','--label','nanojev.experiment=NJHE06',volume],dest/'volume-create.log');created=True
        cmd=['docker','run','--rm','--init','--name',name,'--gpus','device=0','--network','none','--memory',a.memory,'--memory-swap',a.memory,'--mount',f'type=volume,source={q["source_volume"]},target=/cerium,readonly','--mount',f'type=volume,source={volume},target=/work','--mount',f'type=bind,source={HERE},target=/head,readonly','--mount',f'type=bind,source={BASE},target=/baseline,readonly','--mount',f'type=bind,source={NANO},target=/repo,readonly','--mount',f'type=bind,source={fixture},target=/fixture,readonly','-w','/work','-e','PYTHONPATH=/cerium:/cerium/build/cerium/python','-e','LD_LIBRARY_PATH=/cerium/build/cerium/runtime',q['image'],'/cerium/venv_cerium/bin/python3','-u','/head/probe_head.py','--case',case,'--offset',str(offset),'--threads',str(a.build_threads),'--reserve-gib',str(a.reserve_gib)]
        heartbeat=time.monotonic();prev=None;tail=Tail()
        with (dest/'run.log').open('wb') as log:
            proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT)
            while proc.poll() is None:
                now=time.monotonic();tail.poll(dest/'run.log');data=dict(tail.progress);stamp=(data.get('phase'),data.get('completed_nodes'))
                if stamp!=prev:prev=stamp;heartbeat=now;print('NJHE06 FRONTIER',case,stamp,flush=True)
                used=h.sample_gpu()
                if used is not None:peak=max(peak or 0,used)
                if shutil.disk_usage(NANO).free<a.reserve_gib*1024**3:reason='HOST_DISK_RESERVE'
                elif now-start>=a.trial_seconds:reason='TRIAL_TIME_BUDGET'
                elif now-heartbeat>=a.stage_seconds:reason='STAGE_TIME_BUDGET'
                if reason:break
                time.sleep(1)
            if reason:subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False)
            try:proc.wait(timeout=30)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
        tail.poll(dest/'run.log');data=tail.final if tail.final is not None else dict(tail.progress)
        if reason:data.update(status='LIMIT',reason=reason)
        elif tail.final is None:data.update(status='FRONTIER_TELEMETRY',error='FINAL_REPORT_MISSING')
        data['container_exit']=proc.returncode
        if data.get('status')=='PASS_NODE' and not acceptable(data,digest_file(fixture/'manifest.json'),row['sha256']):data['status']='FAIL_ADMISSION'
        if acceptable(data,digest_file(fixture/'manifest.json'),row['sha256']):
            t=data['timing'];n=row['native_projection_wall_seconds'];cycle=sum(t[k] for k in ('worker_seconds','worker_load_seconds','encrypt_seconds','decrypt_seconds'))
            data['comparison']=dict(native_projection_seconds=n,worker_latency_percent=pct(t['worker_seconds'],n),worker_throughput_percent=pct(n,t['worker_seconds']),cycle_latency_percent=pct(cycle,n),worker_readouts_per_second=6/t['worker_seconds'],cycle_readouts_per_second=6/cycle,scope='six matched selected-logit readouts only, not prompt inference or complete vocabulary mass')
    except Exception as exc:data.update(status='FRONTIER_HOST',error=repr(exc))
    finally:
        if proc is not None and proc.poll() is None:
            try:subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False)
            except (OSError,subprocess.SubprocessError):pass
            try:proc.wait(timeout=30)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
        if created:
            try:
                if subprocess.run(['docker','volume','rm',volume],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False).returncode:data['cleanup_warning']=volume
            except (OSError,subprocess.SubprocessError):data['cleanup_warning']=volume
    data.update(case=case,offset=offset,repeat=repeat,host_trial_seconds=time.monotonic()-start,peak_gpu_device_used_bytes=peak);save(dest/'trial.json',data);print('NJHE06 RESULT',case,data.get('status'),flush=True);return data


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--native-only',action='store_true');p.add_argument('--context',action='append',default=[]);p.add_argument('--seed',type=int,default=62028411);p.add_argument('--scenario',default='directed');p.add_argument('--qualification');p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4);p.add_argument('--build-threads',type=int,default=2);p.add_argument('--reserve-gib',type=int,default=12);p.add_argument('--stage-seconds',type=int,default=1800);p.add_argument('--trial-seconds',type=int,default=7200);p.add_argument('--native-seconds',type=int,default=3600);p.add_argument('--memory',default='18g');a=p.parse_args()
    if not (8<=a.reserve_gib<=128 and 1<=a.build_threads<=8 and a.threads>=1 and min(a.stage_seconds,a.trial_seconds,a.native_seconds)>=30):p.error('RESOURCE_GUARD_RANGE')
    base=NANO.parent/'runtime/reports/nanojev-he';root=base/'NJHE06'/('head-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]);root.mkdir(parents=True);fixture=root/'fixtures';fixture.mkdir();r=dict(schema='nanojev.he06.sc26a_head_smoke.v1',status='RUNNING',scope='actual SC26A native selected A/B head on full-prompt native hidden states; no encrypted backbone, intervention or vocabulary normalization',trials=[],production_modified=False,security_audit='NOT_PERFORMED',full_model_percentages=None)
    def persist():save(root/'report.json',r)
    persist()
    try:
        require(shutil.disk_usage(NANO).free>=a.reserve_gib*1024**3,'HOST_DISK_RESERVE')
        expected=load(HERE/'source_manifest.json');require({k:source_digest(NANO/k) for k in expected}==expected,'SC26A_OR_HE_SOURCE_DRIFT')
        cmd=[sys.executable,'-u',str(HERE/'capture.py'),'--out',str(fixture),'--seed',str(a.seed),'--scenario',a.scenario,'--device',a.device,'--threads',str(a.threads)]
        for context in a.context:cmd+=['--context',str(Path(context).resolve())]
        # Separate process releases the native model before Cerium takes VRAM.
        print('NJHE06 NATIVE HEAD CAPTURE',flush=True)
        result=subprocess.run(cmd,cwd=NANO,timeout=a.native_seconds,check=False);require(result.returncode==0,'NATIVE_HEAD_CAPTURE_FAILED')
        manifest=load(fixture/'manifest.json');r.update(native=manifest,manifest_sha256=digest_file(fixture/'manifest.json'));persist()
        if a.native_only:r['status']='PASS_NATIVE_SC26A_HEAD';return 0
        qp,q=h.select_qualification(base,a.qualification);r.update(qualification=str(qp),cerium_commit=q['source_commit'],image=q['image']);persist()
        h.checked(['docker','image','inspect',q['image']],root/'image-inspect.log');h.checked(['docker','volume','inspect',q['source_volume']],root/'source-volume-inspect.log')
        for offset in (0,1):
            for repeat in (1,2):
                require(shutil.disk_usage(NANO).free>=a.reserve_gib*1024**3,'HOST_DISK_RESERVE');data=trial(a,q,root,fixture,manifest,offset,repeat);r['trials'].append(data);persist()
                if not acceptable(data,r['manifest_sha256'],manifest['rows'][offset]['sha256']) or data.get('cleanup_warning'):
                    r['status']='FRONTIER_SC26A_HEAD';return 1
        r['status']='PASS_SC26A_ENCRYPTED_SELECTED_LOGITS';return 0
    except Exception as exc:r.update(status='BLOCKED_SC26A_HEAD',error=repr(exc));return 1
    finally:persist();print('NJHE06 REPORT',root/'report.json',r['status'],flush=True)

if __name__=='__main__':raise SystemExit(main())
