"""Windows Docker runner; one isolated disposable work volume per case."""
import argparse, importlib.util, os, shutil, subprocess, sys, time, uuid
from datetime import datetime, timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent; BASE=HERE.parent/'njhe05'
sys.path.insert(0,str(BASE))
from bench_common import *
from diagnostic_math import CASES
spec=importlib.util.spec_from_file_location('njhe05_host',BASE/'host.py'); h=importlib.util.module_from_spec(spec); spec.loader.exec_module(h)

class Run:
    def __init__(self,a):
        self.a=a; self.root=Path(a.root).resolve(); self.base=self.root/'runtime/reports/nanojev-he'; self.report=self.base/'NJHE05B'/('diagnose-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]); self.report.mkdir(parents=True); self.scratch=self.report/'_scratch'; self.scratch.mkdir()
        self.r=dict(schema='nanojev.he05b.diagnostics.v1',status='RUNNING',scope='independent encrypted numerical diagnostics on first Qwen operations; no production admission',production_modified=False,security_audit='NOT_PERFORMED',native=None,trials=[],full_model_percentages=None,historical_unaccepted_norm=dict(worker_seconds=507.742289677,bootstraps=128,accuracy_status='NOT_INDEPENDENTLY_DECRYPTED'))
    def persist(self): save(self.report/'report.json',self.r)
    def trial(self,case):
        a=self.a; q=self.q; dest=self.report/case; dest.mkdir(); name='nanojev-njhe05b-'+uuid.uuid4().hex; volume=name+'-work'; reason=None; peak=None; data={}; proc=None; created=False
        print('NJHE05B CASE',case,flush=True)
        try:
            h.checked(['docker','volume','create','--label','nanojev.experiment=NJHE05B',volume],dest/'volume-create.log'); created=True
            cmd=['docker','run','--rm','--init','--name',name,'--gpus','device=0','--network','none','--memory',a.memory,'--memory-swap',a.memory,
                 '--mount',f'type=volume,source={q["source_volume"]},target=/cerium,readonly','--mount',f'type=volume,source={volume},target=/work','--mount',f'type=bind,source={HERE},target=/bench,readonly','--mount',f'type=bind,source={BASE},target=/baseline,readonly','--mount',f'type=bind,source={self.root/"nanojev"},target=/repo,readonly','--mount',f'type=bind,source={self.scratch},target=/fixture,readonly','--mount',f'type=bind,source={dest},target=/reports','-w','/work','-e','PYTHONPATH=/cerium:/cerium/build/cerium/python','-e','LD_LIBRARY_PATH=/cerium/build/cerium/runtime',q['image'],'/cerium/venv_cerium/bin/python3','-u','/bench/diagnose.py','--case',case,'--offset',str(a.offset),'--threads',str(a.threads),'--reserve-gib',str(a.reserve_gib),'--chunk',str(a.chunk)]
            started=heartbeat=time.monotonic(); previous=None
            with (dest/'run.log').open('wb') as log:
                proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT)
                while proc.poll() is None:
                    now=time.monotonic()
                    try: data=load(dest/'trial.json')
                    except (OSError,ValueError): pass
                    stamp=(data.get('current_node'),data.get('phase'),data.get('completed_nodes'))
                    if stamp!=previous: previous=stamp; heartbeat=now; print('NJHE05B FRONTIER',case,stamp,flush=True)
                    used=h.sample_gpu()
                    if used is not None: peak=max(peak or 0,used)
                    if shutil.disk_usage(self.root).free<a.reserve_gib*1024**3: reason='HOST_DISK_RESERVE'
                    elif now-started>=a.trial_seconds: reason='TRIAL_TIME_BUDGET'
                    elif now-heartbeat>=a.stage_seconds: reason='STAGE_TIME_BUDGET'
                    if reason: break
                    time.sleep(1)
                if reason: subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False)
                try: proc.wait(timeout=30)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait()
            try: data=load(dest/'trial.json')
            except (OSError,ValueError): data={}
            data.update(case=case,offset=a.offset,container_exit=proc.returncode,peak_gpu_device_used_bytes=peak,host_trial_seconds=time.monotonic()-started)
            if reason: data.update(status='LIMIT',reason=reason)
            elif proc.returncode!=0 and data.get('status') not in ('FAIL_NODE_ACCURACY','FRONTIER_NODE','LIMIT_DISK'): data.update(status='FRONTIER_CONTAINER')
            elif proc.returncode==0 and data.get('status')!='PASS_NODE': data.update(status='FAIL_ADMISSION')
            if data.get('status')=='PASS_NODE' and (proc.returncode or not data.get('accuracy',{}).get('accepted') or data.get('completed_nodes')!=data.get('total_nodes')): data['status']='FAIL_ADMISSION'
        except Exception as exc: data.update(case=case,status='FRONTIER_HOST',error=repr(exc),comparison=None)
        finally:
            if proc is not None and proc.poll() is None:
                try: subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False)
                except (OSError,subprocess.SubprocessError): pass
                try: proc.wait(timeout=30)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait()
            if created:
                try:
                    result=subprocess.run(['docker','volume','rm',volume],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False)
                    if result.returncode: data['cleanup_warning']=volume
                except (OSError,subprocess.SubprocessError): data['cleanup_warning']=volume
        save(dest/'trial.json',data); self.r['trials'].append(data); self.persist(); print('NJHE05B RESULT',case,data['status'],data.get('bootstrap_calls'),flush=True); return data
    def execute(self):
        self.persist()
        try:
            a=self.a; require(shutil.disk_usage(self.root).free>=(a.reserve_gib+3)*1024**3,'HOST_DISK_RESERVE_FOR_FIXTURE'); qp,self.q=h.select_qualification(self.base,a.qualification); pp,digest=h.select_plan(self.base,a.plan)
            self.r.update(qualification=str(qp),plan=str(pp),accepted_plan_sha256=digest,cerium_commit=self.q['source_commit'],image=self.q['image']); self.persist()
            h.checked(['docker','image','inspect',self.q['image']],self.report/'image-inspect.log'); h.checked(['docker','volume','inspect',self.q['source_volume']],self.report/'source-volume-inspect.log')
            ck=Path(a.checkpoint).resolve() if a.checkpoint else h.try_model_cache(self.scratch,self.report,self.q['image'])
            print('NJHE05B NATIVE MATCHED BASELINES',flush=True)
            h.checked([sys.executable,'-u',str(HERE.parent/'njhe05a'/'prepare.py'),'--root',str(self.root),'--checkpoint',str(ck),'--plan',str(pp),'--scratch',str(self.scratch),'--report',str(self.report/'native.json')],self.report/'native.log',timeout=a.stage_seconds)
            self.r['native']=load(self.report/'native.json'); require(self.r['native']['status']=='PASS_NATIVE' and self.r['native']['plan_sha256']==digest,'NATIVE_PLAN_MISMATCH'); self.persist()
            for case in a.case or CASES:
                if shutil.disk_usage(self.root).free<a.reserve_gib*1024**3: self.r['disk_guard_stopped_remaining']=True; break
                data=self.trial(case)
                if data.get('reason')=='HOST_DISK_RESERVE' or data.get('cleanup_warning'): break
            self.r['case_results']={x['case']:dict(status=x['status'],first_bad_output=x.get('first_bad_output'),error=x.get('error')) for x in self.r['trials']}
            self.r['status']='DIAGNOSTICS_COMPLETE' if len(self.r['trials'])==len(a.case or CASES) and all(x['status'] in ('PASS_NODE','FAIL_NODE_ACCURACY','FRONTIER_NODE') for x in self.r['trials']) else 'DIAGNOSTICS_INCOMPLETE'
        except KeyboardInterrupt: self.r['status']='INTERRUPTED'
        except Exception as exc: self.r.update(status='BLOCKED',error=repr(exc)); print('NJHE05B',repr(exc),flush=True)
        finally:
            try: shutil.rmtree(self.scratch)
            except OSError as exc: self.r['scratch_cleanup_warning']=repr(exc)
            self.persist(); print('NJHE05B REPORT',self.report/'report.json',self.r['status'],flush=True)
        return 0 if self.r['status']=='DIAGNOSTICS_COMPLETE' else 1

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',required=True); p.add_argument('--qualification'); p.add_argument('--plan'); p.add_argument('--checkpoint'); p.add_argument('--case',action='append',choices=CASES); p.add_argument('--offset',type=int,choices=(0,1),default=0); p.add_argument('--chunk',type=int,choices=(64,128,256),default=128); p.add_argument('--stage-seconds',type=int,default=1800); p.add_argument('--trial-seconds',type=int,default=7200); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); p.add_argument('--memory',default='18g'); a=p.parse_args(); require(a.trial_seconds>=a.stage_seconds>=30 and a.reserve_gib>=8 and 1<=a.threads<=8 and (not a.case or len(a.case)==len(set(a.case))),'LIMITS'); return Run(a).execute()
if __name__=='__main__': raise SystemExit(main())
