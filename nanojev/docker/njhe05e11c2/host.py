"""Host-only isolated runner. Reuses NJHE05 discovery and safety contracts."""
import argparse, importlib.util, shutil, subprocess, sys, time, uuid, statistics
from datetime import datetime, timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent; E=HERE.parent/'njhe05e'; E1=HERE.parent/'njhe05e1'; E2=HERE.parent/'njhe05e2'; E3=HERE.parent/'njhe05e3'; E4=HERE.parent/'njhe05e4'; BASE=HERE.parent/'njhe05'; sys.path[:0]=[str(HERE),str(HERE.parent/'njhe05e11c1'),str(HERE.parent/'njhe05e11c'),str(E),str(E1),str(E2),str(E3),str(E4),str(HERE.parent/'njhe05e5'),str(HERE.parent/'njhe05e6'),str(BASE)]
from bench_common import require, save, load, pct
from attention_math import schedule
from depth_evidence import validate_prior
from joint_evidence import acceptable, comparison, gain, admit_history, calibrate, baseline_rows
from joint_planner import build
from joint_guard import identity
from source_guard import verify

from telemetry import Tail
from cache_audit import cache_audit
from reuse import source_check
from source_manifest import EXPECTED
spec=importlib.util.spec_from_file_location('njhe05_host',BASE/'host.py'); h=importlib.util.module_from_spec(spec); spec.loader.exec_module(h)

E2_EXPECTED={'evidence.py': '5c8d82e0a977789cba8e812031f8460427af4e2be3ab420ae1b40301d0398b64', 'host.py': '081a4f2c956e13e601e3c8990b7e550eefaf1a12c6b0f23d38669e4a0de0756d', 'attention_probe.py': '417cd0722cf75975bb95aab1222849787daf1b9fc135808f29b9bb393d52df6f', 'attention_math.py': '8040a2c6632a46e7e5e3bd77869203779adf16e407870547c10b0130c3195ae9', 'attention_algebra.py': '1ba5a6368b89804932913b3bb54fb5b010ce277d06910f18f7adee8e5dc28dfa'}

E3_EXPECTED={'recovery.py': '3161418cb136e02bcedae71d67ff39ed350946e1ec77580767fc732057c47bcb', 'attention_probe.py': '6b5087cacb94dfd32123844a09d1bde6e99fbb561b99851079618ee52b50e284', 'ingress_algebra.py': '360515fdf28cb5d6804c484f0f2dd73699b85fd1e48656ddd940dea3b81b00f9', 'host.py': '554110a2ee4363afa29ad4c76065387ec4df28936c62f4a641516e7564354c96'}

E4_EXPECTED={'speed_probe.py': '4fb0f81add1118e667e5b4d3e24b5ae59cad4939b3c79c80c0771cd2bd75ad3b', 'speed_algebra.py': '14d5f87fa49424ebd1304b81bcd91a0e07bb3b3d2237978ed6073ce9c071796f', 'speed_evidence.py': 'a8d9699cbc2bbcc5299fe7fc49cf07e990d70fa3a7f2267e15f8e8977278b14f', 'native_attention.py': '2dd76c2c5565c36bed3e3c67f0c7e85dfffc87507e077c284fa78b8e1080cd37', 'host.py': 'c98d9e7ceec260062ff853a6d8ac9659e5e0195c7dd771b7ec773521bf0065d7', 'speed_math.py': '9353efda6626a5a7fb93d69ef7bfebf3cbc00b67b3dc9f7c2beab42d364e028e'}

class Run:
    def __init__(self,a):
        self.a=a; self.root=Path(a.root).resolve(); self.base=self.root/'runtime/reports/nanojev-he'; self.report=self.base/'NJHE05E11C2'/('resume-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]); self.report.mkdir(parents=True); self.scratch=self.report/'_scratch'; self.scratch.mkdir()
        self.r=dict(schema='nanojev.he05e11c1.global_refresh.v1',status='RUNNING',scope='global refresh schedule search and live confirmation; isolated encrypted attention; not full block or backbone',production_modified=False,telemetry_transport='linux_local_atomic_json_and_stdout',security_audit='NOT_PERFORMED',trials=[],full_model_percentages=None,prefix_repeats=2,chunk=128)
    def persist(self): save(self.report/'report.json',self.r)
    def trial(self,kind,offset,rep,main,boot,rounds=6,method="control"):
        a=self.a; q=self.q; case=f'{kind}_{main}_{boot}_{rounds}_{method}_{offset}_r{rep}'; dest=self.report/case; dest.mkdir(); name='nanojev-njhe05e11c2-'+uuid.uuid4().hex; volume=name+'-work'; reason=None; peak=None; data={}; proc=None; created=False; start=time.monotonic()
        print('NJHE05E11C2 CASE',case,'stages',len(schedule(kind,rounds,a.cycles)),flush=True)
        try:
            h.checked(['docker','volume','create','--label','nanojev.experiment=NJHE05E11C2',volume],dest/'volume-create.log'); created=True
            cmd=['docker','run','--rm','--init','--name',name,'--gpus','device=0','--network','none','--memory',a.memory,'--memory-swap',a.memory,'--mount',f'type=volume,source={q["source_volume"]},target=/cerium,readonly','--mount',f'type=volume,source={volume},target=/work','--mount',f'type=bind,source={E},target=/bench,readonly','--mount',f'type=bind,source={HERE},target=/repair,readonly','--mount',f'type=bind,source={BASE},target=/baseline,readonly','--mount',f'type=bind,source={self.root/"nanojev"},target=/repo,readonly','--mount',f'type=bind,source={self.scratch},target=/fixture,readonly','-w','/work','-e','PYTHONPATH=/cerium:/cerium/build/cerium/python','-e','LD_LIBRARY_PATH=/cerium/build/cerium/runtime',q['image'],'/cerium/venv_cerium/bin/python3','-u','/repair/schedule_probe.py','--case',case,'--kind',kind,'--offset',str(offset),'--threads',str(a.threads),'--reserve-gib',str(a.reserve_gib),'--main-vregs',str(main),'--bootstrap-vregs',str(boot),'--rounds',str(rounds),'--method',method,'--cycles',str(a.cycles)]
            start=heartbeat=time.monotonic(); prev=None; tail=Tail()
            with (dest/'run.log').open('wb') as log:
                proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT)
                while proc.poll() is None:
                    now=time.monotonic()
                    tail.poll(dest/'run.log'); data=dict(tail.progress)
                    stamp=(data.get('current_node'),data.get('phase'),data.get('completed_nodes'))
                    if stamp!=prev: prev=stamp; heartbeat=now; print('NJHE05E11C2 FRONTIER',case,stamp,flush=True)
                    used=h.sample_gpu()
                    if used is not None: peak=max(peak or 0,used)
                    if shutil.disk_usage(self.root).free<a.reserve_gib*1024**3: reason='HOST_DISK_RESERVE'
                    elif now-start>=a.trial_seconds: reason='TRIAL_TIME_BUDGET'
                    elif now-heartbeat>=a.stage_seconds: reason='STAGE_TIME_BUDGET'
                    if reason: break
                    time.sleep(1)
                if reason: subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False)
                try: proc.wait(timeout=30)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait()
            tail.poll(dest/'run.log'); data=tail.final if tail.final is not None else dict(tail.progress)
            if tail.final is None and not reason: data.update(status='FRONTIER_TELEMETRY',error='FINAL_REPORT_MISSING')
            with (dest/'run.log').open('rb') as f:
                f.seek(max(0,(dest/'run.log').stat().st_size-65536)); tail_text=f.read().decode(errors='replace')
            if 'CUDA Runtime Error' in tail_text and 'out of memory' in tail_text: data.update(status='LIMIT_GPU',reason='CUDA_OUT_OF_MEMORY')
            data.update(container_exit=proc.returncode,peak_gpu_device_used_bytes=peak)
            if reason: data.update(status='LIMIT',reason=reason)
            elif proc.returncode!=0 and data.get('status') not in ('FAIL_NODE_ACCURACY','FRONTIER_NODE','LIMIT_DISK','FRONTIER_TELEMETRY','LIMIT_GPU'): data.update(status='FRONTIER_CONTAINER')
            elif proc.returncode==0 and not acceptable(data): data.update(status='FAIL_ADMISSION')
        except Exception as exc: data.update(status='FRONTIER_HOST',error=repr(exc))
        finally:
            if proc is not None and proc.poll() is None:
                try: subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False)
                except (OSError,subprocess.SubprocessError): pass
                try: proc.wait(timeout=30)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait()
            if created:
                try:
                    if subprocess.run(['docker','volume','rm',volume],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False).returncode: data['cleanup_warning']=volume
                except (OSError,subprocess.SubprocessError): data['cleanup_warning']=volume
        data.update(case=case,kind=kind,offset=offset,repeat=rep,main_vregs=main,bootstrap_vregs=boot,rounds=rounds,method=method,host_trial_seconds=time.monotonic()-start)
        if data.get('status')=='PASS_NODE':
            if data.get('input_sha256')!=next(x['input_sha256'] for x in self.r['native_attention']['rows'] if x['offset']==offset) or data.get('plan_sha256')!=self.r['accepted_plan_sha256'] or data.get('total_nodes')!=len(schedule(kind,rounds,a.cycles)) or data.get('source_identity')!=self.r['source_identity'] or data.get('schedule_source_identity')!=self.r['schedule_source_identity'] or data.get('global_schedule')!=self.r['symbolic_search']['candidates'][method] or not acceptable(data): data['status']='FAIL_ADMISSION'
        if acceptable(data): data['comparison']=comparison(data,self.r['native_attention'])
        save(dest/'trial.json',data); self.r['trials'].append(data); self.persist(); print('NJHE05E11C2 RESULT',case,data['status'],data.get('completed_nodes'), '/',data.get('total_nodes'),flush=True); return data
    def execute(self):
        self.persist(); a=self.a
        try:
            self.r['source_identity']=verify(HERE.parent); self.r['schedule_source_identity']=identity(HERE.parent); source_check(E,EXPECTED); source_check(E2,E2_EXPECTED); source_check(E3,E3_EXPECTED); source_check(E4,E4_EXPECTED)
            history=Path(a.ledger_report).resolve() if a.ledger_report else max((self.base/'NJHE05E11C').glob('resume-*/report.json'),key=lambda p:p.stat().st_mtime)
            calibrate(load(history)); baseline=Path(a.baseline_report).resolve() if a.baseline_report else max((self.base/'NJHE05E11C1').glob('resume-*/report.json'),key=lambda p:p.stat().st_mtime); baseline_rows(load(baseline)); self.r['baseline_report']=str(baseline); self.r['symbolic_search']=build(); self.persist(); print('NJHE05E11C2 SYMBOLIC',[(k,v['predicted_bootstraps']) for k,v in self.r['symbolic_search']['candidates'].items()],flush=True)
            if not self.r['symbolic_search']['candidates']:
                self.r['status']='FRONTIER_NO_SYMBOLIC_GAIN'; return 1
            if a.plan_only:
                self.r['status']='PASS_SYMBOLIC_SCHEDULE'; return 0
            require(shutil.disk_usage(self.root).free>=(a.reserve_gib+3)*1024**3,'HOST_DISK_RESERVE_FOR_FIXTURE')
            for sub,fn in [('njhe05','encrypted.py'),('njhe05a','probe.py'),('njhe05b','diagnostic_math.py'),('njhe05c','probe_arithmetic.py'),('njhe05d','probe_scale.py')]: require((HERE.parent/sub/fn).is_file(),'PREREQUISITE_MISSING:'+sub+'/'+fn)
            qp,self.q=h.select_qualification(self.base,a.qualification); pp,digest=h.select_plan(self.base,a.plan)
            self.r.update(qualification=str(qp),plan=str(pp),accepted_plan_sha256=digest,cerium_commit=self.q['source_commit'],image=self.q['image']); self.persist()
            h.checked(['docker','image','inspect',self.q['image']],self.report/'image-inspect.log'); h.checked(['docker','volume','inspect',self.q['source_volume']],self.report/'source-volume-inspect.log')
            ck=Path(a.checkpoint).resolve() if a.checkpoint else h.try_model_cache(self.scratch,self.report,self.q['image'])
            print('NJHE05E11C2 NATIVE FIXTURES AND PUBLIC DOMAIN PREFLIGHT',flush=True)
            h.checked([sys.executable,'-u',str(E/'prepare.py'),'--root',str(self.root),'--checkpoint',str(ck),'--plan',str(pp),'--scratch',str(self.scratch),'--report',str(self.report/'native.json')],self.report/'native.log',timeout=a.stage_seconds)
            self.r['native']=load(self.report/'native.json'); require(self.r['native']['status']=='PASS_NATIVE' and self.r['native']['plan_sha256']==digest,'NATIVE_PLAN_MISMATCH'); self.persist()
            prior=Path(a.prior_report).resolve() if a.prior_report else max((self.base/'NJHE05E4').glob('resume-*/report.json'),key=lambda p:p.stat().st_mtime)
            self.r['prior_evidence']=validate_prior(prior,self.r,self.r['native']); self.r['prior_qkv_evidence']=self.r['prior_evidence']['prior_qkv_evidence']; self.persist()
            h.checked([sys.executable,'-u',str(E4/'native_attention.py'),'--fixture',str(self.scratch),'--report',str(self.report/'native-attention.json')],self.report/'native-attention.log',timeout=a.stage_seconds)
            self.r['native_attention']=load(self.report/'native-attention.json'); require(self.r['native_attention']['status']=='PASS_NATIVE_ATTENTION','NATIVE_ATTENTION_TIMING'); require(all(x['input_sha256']==next(y['input_sha256'] for y in self.r['prior_evidence']['control'] if y['offset']==x['offset']) for x in self.r['native_attention']['rows']),'CONTROL_INPUT_DRIFT'); self.r['cache_audit']=cache_audit(HERE.parent,self.r['prior_evidence']['control']); self.persist()
            def launch(method,o,rep):
                require(shutil.disk_usage(self.root).free>=a.reserve_gib*1024**3,'HOST_DISK_RESERVE'); row=self.trial('packed',o,rep,2048,2048,6,method)
                require(not row.get('cleanup_warning') and row.get('reason')!='HOST_DISK_RESERVE' and row.get('status')!='LIMIT_DISK','RESOURCE_GUARD_OR_CLEANUP'); return row
            # Reuse the four recent, exact E11C controls; do not expend GPU
            # time re-running a schedule that the ledger already qualified.
            controls,self.r['historical_controls']=admit_history(baseline,self.r,HERE.parent)
            save(self.scratch/'schedules.json',self.r['symbolic_search']); self.persist()
            candidates=[]; accepted_rows={}
            for method in self.r['symbolic_search']['candidates']:
                rows=[launch(method,o,1) for o in (0,1)]
                if all(acceptable(x) for x in rows):
                    accepted_rows[method]=rows
                    candidates.append(dict(method=method,max_bootstraps=max(x['bootstrap_calls'] for x in rows),median_worker_seconds=statistics.median(x['timing']['worker_seconds'] for x in rows),cases=[x['case'] for x in rows],screening_speed_gain=gain(rows,controls)))
                self.r['accepted_candidates']=candidates; self.persist()
                if not a.all_candidates and candidates and candidates[-1]['method']==method and candidates[-1]['screening_speed_gain'] and candidates[-1]['max_bootstraps']<10: break
            faster=[x for x in candidates if x['screening_speed_gain']]
            if not faster:
                self.r['status']='FRONTIER_JOINT_REFRESH'; return 1
            winner=min(faster,key=lambda x:(x['median_worker_seconds'],x['max_bootstraps'])); self.r['selected_candidate']=winner; self.persist()
            confirmed=[launch(winner['method'],o,2) for o in (0,1)]
            rows=accepted_rows[winner['method']]+confirmed
            self.r['confirmation_cases']=[x['case'] for x in confirmed]
            if gain(rows,controls):
                self.r['confirmed_worker_median_seconds']=statistics.median(x['timing']['worker_seconds'] for x in rows)
                self.r['confirmed_max_bootstraps']=max(x['bootstrap_calls'] for x in rows)
                self.r['target_under_10_bootstraps']=self.r['confirmed_max_bootstraps']<10
                self.r['target_at_most_5_bootstraps']=self.r['confirmed_max_bootstraps']<=5
                self.r['status']='PASS_JOINT_BOOTSTRAP_REDUCTION'
            else: self.r['status']='FRONTIER_BOOTSTRAP_CONFIRMATION'
        except KeyboardInterrupt: self.r['status']='INTERRUPTED'
        except Exception as exc: self.r.update(status='BLOCKED',error=repr(exc)); print('NJHE05E11C2',repr(exc),flush=True)
        finally:
            try: shutil.rmtree(self.scratch)
            except OSError as exc: self.r['scratch_cleanup_warning']=repr(exc)
            self.persist(); print('NJHE05E11C2 REPORT',self.report/'report.json',self.r['status'],flush=True)
        return 0 if self.r['status']=='PASS_JOINT_BOOTSTRAP_REDUCTION' else 1

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',required=True); p.add_argument('--all-candidates',action='store_true'); p.add_argument('--prior-report'); p.add_argument('--ledger-report'); p.add_argument('--baseline-report'); p.add_argument('--plan-only',action='store_true'); p.add_argument('--qualification'); p.add_argument('--plan'); p.add_argument('--checkpoint'); p.add_argument('--cycles',type=int,default=3); p.add_argument('--stage-seconds',type=int,default=1800); p.add_argument('--trial-seconds',type=int,default=2700); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); p.add_argument('--memory',default='18g'); a=p.parse_args(); require(a.trial_seconds>=a.stage_seconds>=30 and a.reserve_gib>=12 and 1<=a.threads<=8 and 3<=a.cycles<=8,'LIMITS'); return Run(a).execute()
if __name__=='__main__': raise SystemExit(main())
