"""Windows Docker runner; one isolated disposable work volume per case."""
import argparse, importlib.util, os, shutil, subprocess, sys, time, uuid
from datetime import datetime, timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent; BASE=HERE.parent/'njhe05'
sys.path.insert(0,str(BASE))
from bench_common import *
from scale_math import CASES, CONTROL, REQUIRED, MODEL, Q_REQUIRED, NORM_REQUIRED, gate, admitted, model_admitted
spec=importlib.util.spec_from_file_location('njhe05_host',BASE/'host.py'); h=importlib.util.module_from_spec(spec); spec.loader.exec_module(h)

class Run:
    def __init__(self,a):
        self.a=a; self.root=Path(a.root).resolve(); self.base=self.root/'runtime/reports/nanojev-he'; self.report=self.base/'NJHE05D'/('diagnose-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]); self.report.mkdir(parents=True); self.scratch=self.report/'_scratch'; self.scratch.mkdir()
        self.r=dict(schema='nanojev.he05d.scale_recovery.v1',status='RUNNING',scope='public arithmetic gate followed by first Qwen RMSNorm and complete query projection on two fixtures; not full backbone',production_modified=False,security_audit='NOT_PERFORMED',trials=[],full_model_percentages=None)
    def persist(self): save(self.report/'report.json',self.r)
    def trial(self,case):
        a=self.a; q=self.q; dest=self.report/case; dest.mkdir(); name='nanojev-njhe05d-'+uuid.uuid4().hex; volume=name+'-work'; reason=None; peak=None; data={}; proc=None; created=False
        print('NJHE05D CASE',case,flush=True)
        try:
            h.checked(['docker','volume','create','--label','nanojev.experiment=NJHE05D',volume],dest/'volume-create.log'); created=True
            cmd=['docker','run','--rm','--init','--name',name,'--gpus','device=0','--network','none','--memory',a.memory,'--memory-swap',a.memory,
                 '--mount',f'type=volume,source={q["source_volume"]},target=/cerium,readonly','--mount',f'type=volume,source={volume},target=/work','--mount',f'type=bind,source={HERE},target=/bench,readonly','--mount',f'type=bind,source={BASE},target=/baseline,readonly','--mount',f'type=bind,source={self.root/"nanojev"},target=/repo,readonly','--mount',f'type=bind,source={self.scratch},target=/fixture,readonly','--mount',f'type=bind,source={dest},target=/reports','-w','/work','-e','PYTHONPATH=/cerium:/cerium/build/cerium/python','-e','LD_LIBRARY_PATH=/cerium/build/cerium/runtime',q['image'],'/cerium/venv_cerium/bin/python3','-u','/bench/probe_scale.py','--case',case,'--threads',str(a.threads),'--reserve-gib',str(a.reserve_gib)]
            started=heartbeat=time.monotonic(); previous=None
            with (dest/'run.log').open('wb') as log:
                proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT)
                while proc.poll() is None:
                    now=time.monotonic()
                    try: data=load(dest/'trial.json')
                    except (OSError,ValueError): pass
                    stamp=(data.get('current_node'),data.get('phase'),data.get('completed_nodes'))
                    if stamp!=previous: previous=stamp; heartbeat=now; print('NJHE05D FRONTIER',case,stamp,flush=True)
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
            data.update(case=case,container_exit=proc.returncode,peak_gpu_device_used_bytes=peak,host_trial_seconds=time.monotonic()-started)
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
        data['comparison']=self.comparison(data); save(dest/'trial.json',data); self.r['trials'].append(data); self.persist(); print('NJHE05D RESULT',case,data['status'],data.get('bootstrap_calls'),flush=True); return data
    def comparison(self,trial):
        native=self.r.get('native')
        if not native or trial['case'] not in MODEL or not admitted(trial) or trial.get('plan_sha256')!=native.get('plan_sha256'): return None
        offset=int(trial['case'][-1]); family='norm' if trial['case'].startswith('norm') else 'q'; n=native['rows'][offset][family]; t=trial['timing']
        return dict(native_wall_seconds=n['wall_seconds'],encrypted_worker_seconds=t['worker_seconds'],worker_latency_percent=pct(t['worker_seconds'],n['wall_seconds']),worker_throughput_percent=pct(n['wall_seconds'],t['worker_seconds']),worker_with_load_latency_percent=pct(t['worker_seconds']+t['worker_load_seconds'],n['wall_seconds']),cycle_latency_percent=pct(sum(t[k] for k in ('worker_seconds','worker_load_seconds','encrypt_seconds','decrypt_seconds')),n['wall_seconds']),peak_stage_runtime_percent_of_checkpoint=pct(trial['peak_stage_runtime_bytes'],native['checkpoint_file_bytes']),generated_runtime_bytes=trial['sum_generated_runtime_bytes'],gpu_device_used_percent=pct(trial.get('peak_gpu_device_used_bytes'),native['native_device_used_bytes']),note='node only; not full model; device usage sampled and includes other processes')
    def execute(self):
        self.persist()
        try:
            a=self.a; require(shutil.disk_usage(self.root).free>=a.reserve_gib*1024**3,'HOST_DISK_RESERVE'); qp,self.q=h.select_qualification(self.base,a.qualification)
            self.r.update(qualification=str(qp),cerium_commit=self.q['source_commit'],image=self.q['image']); self.persist()
            h.checked(['docker','image','inspect',self.q['image']],self.report/'image-inspect.log'); h.checked(['docker','volume','inspect',self.q['source_volume']],self.report/'source-volume-inspect.log')
            selected=a.case or CASES; stopped=False
            for case in [c for c in selected if c not in MODEL]:
                if shutil.disk_usage(self.root).free<a.reserve_gib*1024**3: stopped=True; break
                data=self.trial(case)
                if data.get('reason')=='HOST_DISK_RESERVE' or data.get('cleanup_warning'): stopped=True; break
            self.r['corrected_arithmetic_gate']=gate(self.r['trials']); self.persist()
            models=[c for c in selected if c in MODEL]
            self.r['family_gates']={'norm':gate(self.r['trials'],NORM_REQUIRED),'q':gate(self.r['trials'],Q_REQUIRED)}
            eligible=[c for c in models if self.r['family_gates'][c.split('_')[0]]]
            self.r['model_cases_skipped']={c:'RESOURCE_GUARD' if stopped else 'FAMILY_ARITHMETIC_GATE_NOT_PASSED' for c in models if stopped or c not in eligible}
            if eligible and not stopped:
                require(shutil.disk_usage(self.root).free>=(a.reserve_gib+3)*1024**3,'HOST_DISK_RESERVE_FOR_FIXTURE')
                pp,digest=h.select_plan(self.base,a.plan); self.r.update(plan=str(pp),accepted_plan_sha256=digest); self.persist()
                ck=Path(a.checkpoint).resolve() if a.checkpoint else h.try_model_cache(self.scratch,self.report,self.q['image'])
                print('NJHE05D NATIVE MATCHED BASELINES',flush=True)
                h.checked([sys.executable,'-u',str(HERE.parent/'njhe05a'/'prepare.py'),'--root',str(self.root),'--checkpoint',str(ck),'--plan',str(pp),'--scratch',str(self.scratch),'--report',str(self.report/'native.json')],self.report/'native.log',timeout=a.stage_seconds)
                self.r['native']=load(self.report/'native.json'); require(self.r['native']['status']=='PASS_NATIVE' and self.r['native']['plan_sha256']==digest,'NATIVE_PLAN_MISMATCH'); self.persist()
                for case in eligible:
                    if shutil.disk_usage(self.root).free<a.reserve_gib*1024**3: stopped=True; break
                    data=self.trial(case)
                    if data.get('reason')=='HOST_DISK_RESERVE' or data.get('cleanup_warning'): stopped=True; break
            self.r['case_results']={x['case']:dict(status=x['status'],first_bad_output=x.get('first_bad_output'),error=x.get('error'),worst_relative_l2=x.get('accuracy',{}).get('worst_relative_l2',x.get('accuracy',{}).get('worst_token_relative_l2'))) for x in self.r['trials']}
            self.r['resource_guard_stopped']=stopped
            self.r['status']='PASS_CORRECTED_QWEN_NODES' if not stopped and model_admitted(self.r['trials'],self.r.get('accepted_plan_sha256')) else 'DIAGNOSTICS_INCOMPLETE' if stopped else 'PASS_CORRECTED_ARITHMETIC_ONLY' if self.r['corrected_arithmetic_gate'] and not models else 'FRONTIER_QWEN_NODES' if eligible else 'FRONTIER_CORRECTED_ARITHMETIC'
        except KeyboardInterrupt: self.r['status']='INTERRUPTED'
        except Exception as exc: self.r.update(status='BLOCKED',error=repr(exc)); print('NJHE05D',repr(exc),flush=True)
        finally:
            try: shutil.rmtree(self.scratch)
            except OSError as exc: self.r['scratch_cleanup_warning']=repr(exc)
            self.persist(); print('NJHE05D REPORT',self.report/'report.json',self.r['status'],flush=True)
        return 0 if self.r['status'] in ('PASS_CORRECTED_QWEN_NODES','PASS_CORRECTED_ARITHMETIC_ONLY') else 1

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',required=True); p.add_argument('--qualification'); p.add_argument('--plan'); p.add_argument('--checkpoint'); p.add_argument('--case',action='append',choices=CASES); p.add_argument('--stage-seconds',type=int,default=1800); p.add_argument('--trial-seconds',type=int,default=7200); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); p.add_argument('--memory',default='18g'); a=p.parse_args(); require(a.trial_seconds>=a.stage_seconds>=30 and a.reserve_gib>=8 and 1<=a.threads<=8 and (not a.case or len(a.case)==len(set(a.case))),'LIMITS'); return Run(a).execute()
if __name__=='__main__': raise SystemExit(main())
