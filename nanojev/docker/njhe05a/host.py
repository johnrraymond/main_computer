"""Windows Docker runner; one isolated disposable work volume per case."""
import argparse, importlib.util, os, shutil, subprocess, sys, time, uuid
from datetime import datetime, timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent; BASE=HERE.parent/'njhe05'
sys.path.insert(0,str(BASE))
from bench_common import *
from math_ops import CASES
spec=importlib.util.spec_from_file_location('njhe05_host',BASE/'host.py'); h=importlib.util.module_from_spec(spec); spec.loader.exec_module(h)

def ratios(native,trial):
    if trial.get('status')!='PASS_NODE' or trial.get('container_exit',0)!=0 or not trial.get('accuracy',{}).get('accepted') or trial.get('intermediate_decryptions')!=0 or trial.get('completed_nodes')!=trial.get('total_nodes') or trial.get('plan_sha256')!=native.get('plan_sha256'): return None
    n=native['rows'][trial['offset']]['norm' if trial['case'].startswith('norm') else 'q']; t=trial['timing']; worker=t['worker_seconds']; cold=sum(t.values()); cycle=worker+t['worker_load_seconds']+t['encrypt_seconds']+t['decrypt_seconds']
    return dict(native_wall_seconds=n['wall_seconds'],native_cuda_event_seconds=n['cuda_event_seconds'],worker_seconds=worker,worker_latency_percent_of_native_wall=pct(worker,n['wall_seconds']),worker_throughput_percent_of_native_wall=pct(n['wall_seconds'],worker),staged_with_load_latency_percent=pct(worker+t['worker_load_seconds'],n['wall_seconds']),requester_worker_cycle_percent=pct(cycle,n['wall_seconds']),cold_accounted_seconds=cold,peak_stage_artifacts_percent_of_full_checkpoint=pct(trial.get('peak_stage_runtime_bytes'),native['checkpoint_file_bytes']),gpu_device_used_percent_of_native=pct(trial.get('peak_gpu_device_used_bytes'),native['native_device_used_bytes']))

class Run:
    def __init__(self,a):
        self.a=a; self.root=Path(a.root).resolve(); self.base=self.root/'runtime/reports/nanojev-he'; self.report=self.base/'NJHE05A'/('bakeoff-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]); self.report.mkdir(parents=True); self.scratch=self.report/'_scratch'; self.scratch.mkdir()
        self.r=dict(schema='nanojev.he05a.bakeoff.v1',status='RUNNING',scope='actual first Qwen RMSNorm and complete query projection, four tokens, not full backbone',production_modified=False,security_audit='NOT_PERFORMED',native=None,trials=[],full_model_percentages=None,historical_unaccepted_norm=dict(worker_seconds=507.742289677,bootstraps=128,accuracy_status='NOT_INDEPENDENTLY_DECRYPTED'))
    def persist(self): save(self.report/'report.json',self.r)
    def trial(self,case):
        a=self.a; q=self.q; dest=self.report/case; dest.mkdir(); name='nanojev-njhe05a-'+uuid.uuid4().hex; volume=name+'-work'; reason=None; peak=None; data={}; proc=None; created=False
        print('NJHE05A CASE',case,flush=True)
        try:
            h.checked(['docker','volume','create','--label','nanojev.experiment=NJHE05A',volume],dest/'volume-create.log'); created=True
            cmd=['docker','run','--rm','--init','--name',name,'--gpus','device=0','--network','none','--memory',a.memory,'--memory-swap',a.memory,
                 '--mount',f'type=volume,source={q["source_volume"]},target=/cerium,readonly','--mount',f'type=volume,source={volume},target=/work','--mount',f'type=bind,source={HERE},target=/bench,readonly','--mount',f'type=bind,source={BASE},target=/baseline,readonly','--mount',f'type=bind,source={self.root/"nanojev"},target=/repo,readonly','--mount',f'type=bind,source={self.scratch},target=/fixture,readonly','--mount',f'type=bind,source={dest},target=/reports','-w','/work','-e','PYTHONPATH=/cerium:/cerium/build/cerium/python','-e','LD_LIBRARY_PATH=/cerium/build/cerium/runtime',q['image'],'/cerium/venv_cerium/bin/python3','-u','/bench/probe.py','--case',case,'--offset',str(a.offset),'--threads',str(a.threads),'--reserve-gib',str(a.reserve_gib),'--chunk',str(a.chunk)]
            started=heartbeat=time.monotonic(); previous=None
            with (dest/'run.log').open('wb') as log:
                proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT)
                while proc.poll() is None:
                    now=time.monotonic()
                    try: data=load(dest/'trial.json')
                    except (OSError,ValueError): pass
                    stamp=(data.get('current_node'),data.get('phase'),data.get('completed_nodes'))
                    if stamp!=previous: previous=stamp; heartbeat=now; print('NJHE05A FRONTIER',case,stamp,flush=True)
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
            data['comparison']=ratios(self.r['native'],data)
            if data.get('status')=='PASS_NODE' and data['comparison'] is None: data['status']='FAIL_ADMISSION'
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
        save(dest/'trial.json',data); self.r['trials'].append(data); self.persist(); print('NJHE05A RESULT',case,data['status'],data.get('bootstrap_calls'),flush=True); return data
    def execute(self):
        self.persist()
        try:
            a=self.a; require(shutil.disk_usage(self.root).free>=(a.reserve_gib+3)*1024**3,'HOST_DISK_RESERVE_FOR_FIXTURE'); qp,self.q=h.select_qualification(self.base,a.qualification); pp,digest=h.select_plan(self.base,a.plan)
            self.r.update(qualification=str(qp),plan=str(pp),accepted_plan_sha256=digest,cerium_commit=self.q['source_commit'],image=self.q['image']); self.persist()
            h.checked(['docker','image','inspect',self.q['image']],self.report/'image-inspect.log'); h.checked(['docker','volume','inspect',self.q['source_volume']],self.report/'source-volume-inspect.log')
            ck=Path(a.checkpoint).resolve() if a.checkpoint else h.try_model_cache(self.scratch,self.report,self.q['image'])
            print('NJHE05A NATIVE MATCHED BASELINES',flush=True)
            h.checked([sys.executable,'-u',str(HERE/'prepare.py'),'--root',str(self.root),'--checkpoint',str(ck),'--plan',str(pp),'--scratch',str(self.scratch),'--report',str(self.report/'native.json')],self.report/'native.log',timeout=a.stage_seconds)
            self.r['native']=load(self.report/'native.json'); require(self.r['native']['status']=='PASS_NATIVE' and self.r['native']['plan_sha256']==digest,'NATIVE_PLAN_MISMATCH'); self.persist()
            for case in a.case or CASES:
                if shutil.disk_usage(self.root).free<a.reserve_gib*1024**3: self.r['disk_guard_stopped_remaining']=True; break
                data=self.trial(case)
                if data.get('reason')=='HOST_DISK_RESERVE' or data.get('cleanup_warning'): break
            accepted=[x for x in self.r['trials'] if x.get('comparison') is not None]; winners={}
            for family in ('norm','q'):
                rows=[x for x in accepted if x['case'].startswith(family)]; control=next((x for x in rows if x['case']==family+'_control'),None)
                for x in rows:
                    x['comparison']['worker_latency_percent_of_accepted_encrypted_control']=pct(x['timing']['worker_seconds'],control['timing']['worker_seconds']) if control else None
                    if family=='norm': x['comparison']['worker_latency_percent_of_historical_unaccepted_norm']=pct(x['timing']['worker_seconds'],507.742289677); x['comparison']['bootstrap_percent_of_historical_norm']=pct(x['bootstrap_calls'],128)
                if rows: winners[family]=min(rows,key=lambda x:x['timing']['worker_seconds'])['case']
                for x in rows: save(self.report/x['case']/'trial.json',x)
            self.r['fastest_accuracy_accepted_cases']=winners
            self.r['status']='PASS_NODE_BAKEOFF_BOTH_OPERATIONS' if len(winners)==2 else 'PARTIAL_NODE_BAKEOFF' if winners else 'FRONTIER_NODE_BAKEOFF'
        except KeyboardInterrupt: self.r['status']='INTERRUPTED'
        except Exception as exc: self.r.update(status='BLOCKED',error=repr(exc)); print('NJHE05A',repr(exc),flush=True)
        finally:
            try: shutil.rmtree(self.scratch)
            except OSError as exc: self.r['scratch_cleanup_warning']=repr(exc)
            self.persist(); print('NJHE05A REPORT',self.report/'report.json',self.r['status'],flush=True)
        return 0 if self.r['status']=='PASS_NODE_BAKEOFF_BOTH_OPERATIONS' else 1

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',required=True); p.add_argument('--qualification'); p.add_argument('--plan'); p.add_argument('--checkpoint'); p.add_argument('--case',action='append',choices=CASES); p.add_argument('--offset',type=int,choices=(0,1),default=0); p.add_argument('--chunk',type=int,choices=(64,128,256),default=128); p.add_argument('--stage-seconds',type=int,default=1800); p.add_argument('--trial-seconds',type=int,default=7200); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); p.add_argument('--memory',default='18g'); a=p.parse_args(); require(a.trial_seconds>=a.stage_seconds>=30 and a.reserve_gib>=8 and 1<=a.threads<=8 and (not a.case or len(a.case)==len(set(a.case))),'LIMITS'); return Run(a).execute()
if __name__=='__main__': raise SystemExit(main())
